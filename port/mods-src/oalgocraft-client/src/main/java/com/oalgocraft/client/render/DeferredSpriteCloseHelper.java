package com.oalgocraft.client.render;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import java.util.function.Function;
import java.util.function.ToIntFunction;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.LoadingOverlay;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.client.resources.model.sprite.AtlasManager;
import net.minecraft.resources.Identifier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Defers closing old {@link TextureAtlasSprite} CPU backing buffers across live in-world resource
 * reloads until after {@link LoadingOverlay} completes plus a short grace window, preventing
 * {@code NativeImage} {@code "Image is not allocated."} errors in readers still referencing old
 * baked models (such as FallingLeaves and Distant Horizons) while {@code ModelManager.apply()}
 * finishes swapping models.
 *
 * <p>GPU resources in {@code TextureAtlas.clearTextureData()} ({@code mipViews},
 * {@code TextureResources}, {@code animatedTexturesStates}, {@code spriteUbos}) are still freed
 * immediately so VRAM usage is unaffected. Configurable via
 * {@code -Doalgocraft.client.deferSpriteClose=true|false} (default {@code true}).
 */
public final class DeferredSpriteCloseHelper {
    public static final String PROPERTY_NAME = "oalgocraft.client.deferSpriteClose";
    public static final int DEFAULT_GRACE_TICKS = 120;
    public static final int MAX_PENDING_BATCHES = 128;

    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-atlas");
    private static final boolean ENABLED = resolveEnabled(System.getProperty(PROPERTY_NAME));
    private static final DeferredBatchQueue QUEUE = new DeferredBatchQueue(MAX_PENDING_BATCHES, DEFAULT_GRACE_TICKS);

    private DeferredSpriteCloseHelper() {}

    @FunctionalInterface
    public interface PixelReader<T> {
        int read(T sprite, int frameIndex, int x, int y);
    }

    static boolean resolveEnabled(String rawProperty) {
        if (rawProperty == null || rawProperty.isBlank()) {
            return true;
        }
        String trimmed = rawProperty.trim();
        return !("false".equalsIgnoreCase(trimmed)
                || "off".equalsIgnoreCase(trimmed)
                || "0".equals(trimmed));
    }

    public static boolean isEnabled() {
        return ENABLED;
    }

    public static boolean isReloadingInWorld() {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return false;
        }
        return mc.level != null || (mc.gui != null && mc.gui.overlay() instanceof LoadingOverlay);
    }

    /**
     * Defers closing {@code oldSprites} when enabled and a live reload is occurring.
     *
     * @return {@code true} if ownership of closing {@code oldSprites} was accepted (caller should
     *     replace {@code TextureAtlas.sprites} with {@code List.of()} before calling
     *     {@code clearTextureData()}), {@code false} to let vanilla close them immediately.
     */
    public static boolean deferIfReloading(List<TextureAtlasSprite> oldSprites, boolean reloadingInWorld) {
        boolean deferred = QUEUE.defer(oldSprites, ENABLED, reloadingInWorld);
        if (deferred) {
            LOGGER.debug(
                    "[oalgocraft-atlas] Deferred closing {} old atlas sprites across live reload (pending batches={})",
                    oldSprites.size(),
                    QUEUE.pendingBatchCount());
        }
        return deferred;
    }

    public static void onClientTick(boolean overlayActive) {
        if (!ENABLED && QUEUE.pendingBatchCount() == 0) {
            return;
        }
        int closed = QUEUE.onTick(overlayActive);
        if (closed > 0) {
            LOGGER.info(
                    "[oalgocraft-atlas] Closed {} deferred atlas sprites after reload grace period ({} ticks)",
                    closed,
                    DEFAULT_GRACE_TICKS);
        }
    }

    public static void flushAllImmediate() {
        int closed = QUEUE.flushAllImmediate();
        if (closed > 0) {
            LOGGER.info("[oalgocraft-atlas] Flushed {} deferred atlas sprites on shutdown", closed);
        }
    }

    public static TextureAtlasSprite resolveLiveSprite(TextureAtlasSprite staleSprite) {
        if (staleSprite == null) {
            return null;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return null;
        }
        AtlasManager atlasManager = mc.getAtlasManager();
        if (atlasManager == null) {
            return null;
        }
        Identifier atlasId = staleSprite.atlasLocation();
        SpriteContents contents = staleSprite.contents();
        if (atlasId == null || contents == null || contents.name() == null) {
            return null;
        }
        TextureAtlas atlas = atlasManager.getAtlasOrThrow(atlasId);
        return atlas != null ? atlas.getSprite(contents.name()) : null;
    }

    public static TextureAtlasSprite resolveInBoundsLiveSprite(TextureAtlasSprite staleSprite, int x, int y) {
        return resolveInBoundsLive(
                staleSprite,
                x,
                y,
                DeferredSpriteCloseHelper::resolveLiveSprite,
                sprite -> {
                    SpriteContents contents = sprite.contents();
                    return contents != null ? contents.width() : 0;
                },
                sprite -> {
                    SpriteContents contents = sprite.contents();
                    return contents != null ? contents.height() : 0;
                });
    }

    static <T> T resolveInBoundsLive(
            T staleSprite,
            int x,
            int y,
            Function<T, T> liveLookup,
            ToIntFunction<T> widthFn,
            ToIntFunction<T> heightFn) {
        if (staleSprite == null || liveLookup == null) {
            return null;
        }
        try {
            T live = liveLookup.apply(staleSprite);
            if (live == null || live == staleSprite) {
                return null;
            }
            int width = widthFn.applyAsInt(live);
            int height = heightFn.applyAsInt(live);
            if (x < 0 || y < 0 || x >= width || y >= height) {
                return null;
            }
            return live;
        } catch (RuntimeException ignored) {
            return null;
        }
    }

    static <T> int retryPixelReadOnLive(
            T staleSprite,
            int frameIndex,
            int x,
            int y,
            PixelReader<T> reader,
            Function<T, T> liveLookup,
            ToIntFunction<T> widthFn,
            ToIntFunction<T> heightFn) {
        if (reader == null) {
            return 0;
        }
        T live = resolveInBoundsLive(staleSprite, x, y, liveLookup, widthFn, heightFn);
        if (live == null) {
            return 0;
        }
        try {
            return reader.read(live, frameIndex, x, y);
        } catch (RuntimeException ignored) {
            return 0;
        }
    }

    /**
     * Bounded, thread-safe deferred-close queue with overlay-aware grace countdown.
     * Package-private so unit tests can exercise all lifecycle transitions without booting MC.
     */
    static final class DeferredBatchQueue {
        private final int maxPendingBatches;
        private final int graceTicks;
        private final Deque<List<? extends AutoCloseable>> pending = new ArrayDeque<>();
        private int remainingGraceTicks;
        private int pendingItems;

        DeferredBatchQueue(int maxPendingBatches, int graceTicks) {
            if (maxPendingBatches < 1) {
                throw new IllegalArgumentException("maxPendingBatches must be >= 1");
            }
            if (graceTicks < 1) {
                throw new IllegalArgumentException("graceTicks must be >= 1");
            }
            this.maxPendingBatches = maxPendingBatches;
            this.graceTicks = graceTicks;
        }

        boolean defer(
                List<? extends AutoCloseable> batch, boolean enabled, boolean reloadingInWorld) {
            if (!enabled || !reloadingInWorld || batch == null || batch.isEmpty()) {
                return false;
            }
            List<List<? extends AutoCloseable>> evicted = null;
            synchronized (this) {
                while (pending.size() >= maxPendingBatches) {
                    List<? extends AutoCloseable> oldest = pending.pollFirst();
                    if (oldest != null) {
                        pendingItems = Math.max(0, pendingItems - oldest.size());
                        if (evicted == null) {
                            evicted = new ArrayList<>(1);
                        }
                        evicted.add(oldest);
                    }
                }
                pending.addLast(batch);
                pendingItems += batch.size();
                remainingGraceTicks = graceTicks;
            }
            if (evicted != null) {
                int closed = closeBatches(evicted);
                LOGGER.warn(
                        "[oalgocraft-atlas] Deferred sprite queue hit cap ({}); evicted and closed {} oldest sprites",
                        maxPendingBatches,
                        closed);
            }
            return true;
        }

        synchronized int onTick(boolean overlayActive) {
            if (pending.isEmpty()) {
                remainingGraceTicks = 0;
                return 0;
            }
            if (overlayActive) {
                remainingGraceTicks = graceTicks;
                return 0;
            }
            if (remainingGraceTicks > 0) {
                remainingGraceTicks--;
                if (remainingGraceTicks > 0) {
                    return 0;
                }
            }
            return drainAndCloseAll();
        }

        synchronized int flushAllImmediate() {
            remainingGraceTicks = 0;
            return drainAndCloseAll();
        }

        synchronized int pendingBatchCount() {
            return pending.size();
        }

        synchronized int pendingItemCount() {
            return pendingItems;
        }

        synchronized int remainingGraceTicks() {
            return remainingGraceTicks;
        }

        private int drainAndCloseAll() {
            if (pending.isEmpty()) {
                return 0;
            }
            List<List<? extends AutoCloseable>> batches = new ArrayList<>(pending);
            pending.clear();
            pendingItems = 0;
            return closeBatches(batches);
        }

        private static int closeBatches(List<List<? extends AutoCloseable>> batches) {
            int closed = 0;
            for (List<? extends AutoCloseable> batch : batches) {
                if (batch == null) {
                    continue;
                }
                for (AutoCloseable item : batch) {
                    if (item == null) {
                        continue;
                    }
                    try {
                        item.close();
                        closed++;
                    } catch (Throwable t) {
                        LOGGER.debug("[oalgocraft-atlas] Ignoring exception while closing deferred sprite", t);
                    }
                }
            }
            return closed;
        }
    }
}
