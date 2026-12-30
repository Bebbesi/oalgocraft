package com.oalgocraft.client.render;

import com.mojang.blaze3d.platform.NativeImage;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.resources.Identifier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Releases CPU-side base {@link NativeImage} buffers ({@code byMipLevel[0]} / {@code originalImage})
 * immediately after {@code TextureAtlas.upload()} completes GPU upload and fires
 * {@code TextureAtlasStitchedEvent}, strictly for an explicit allowlist of atlases verified to have
 * zero post-upload CPU pixel readers.
 *
 * <p>{@code blocks.png}, {@code items.png}, and {@code paintings.png} are strictly excluded because
 * Distant Horizons, FallingLeaves, JourneyMap, JEI, Jade, MoreCulling, Eternal Starlight, Sodium,
 * and other mods sample their CPU pixels at runtime. Animated sprites on allowlisted atlases are
 * safe because {@code SpriteContents.AnimatedTexture.createAnimationState()} uploads all animation
 * frames to GPU textures before {@code TextureAtlas.upload()} returns, and
 * {@code NativeImage.close()} is idempotent so subsequent {@code SpriteContents.close()} calls
 * remain safe no-ops.
 *
 * <p>Configurable via {@code -Doalgocraft.client.releaseNonReaderBaseImages=true|false} (default
 * {@code true}).
 */
public final class AtlasBaseImageReleaser {
    public static final String PROPERTY_NAME = "oalgocraft.client.releaseNonReaderBaseImages";

    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-atlas");

    private static final Set<Identifier> SAFE_NON_READER_ATLASES = Set.of(
            Identifier.withDefaultNamespace("textures/atlas/gui.png"),
            Identifier.withDefaultNamespace("textures/atlas/particles.png"),
            Identifier.withDefaultNamespace("textures/atlas/shield_patterns.png"),
            Identifier.withDefaultNamespace("textures/atlas/chest.png"),
            Identifier.withDefaultNamespace("textures/atlas/banner_patterns.png"),
            Identifier.withDefaultNamespace("textures/atlas/shulker_boxes.png"),
            Identifier.withDefaultNamespace("textures/atlas/decorated_pot.png"),
            Identifier.withDefaultNamespace("textures/atlas/celestials.png"),
            Identifier.withDefaultNamespace("textures/atlas/map_decorations.png"),
            Identifier.withDefaultNamespace("textures/atlas/beds.png"),
            Identifier.withDefaultNamespace("textures/atlas/signs.png"),
            Identifier.withDefaultNamespace("textures/atlas/armor_trims.png"),
            Identifier.fromNamespaceAndPath("draconicevolution", "textures/atlas/gui.png"),
            Identifier.fromNamespaceAndPath("draconicevolution", "textures/atlas/module.png"),
            Identifier.fromNamespaceAndPath("brandonscore", "textures/atlas/gui.png"),
            Identifier.fromNamespaceAndPath("codechickenlib", "textures/atlas/gui.png"),
            Identifier.fromNamespaceAndPath("mekanism", "textures/atlas/robit.png"),
            Identifier.fromNamespaceAndPath("environmental", "textures/atlas/slabfish.png"),
            Identifier.fromNamespaceAndPath("neapolitan", "textures/atlas/chillbox.png"),
            Identifier.fromNamespaceAndPath("twilightforest", "textures/atlas/magic_paintings.png"),
            Identifier.fromNamespaceAndPath("upgrade_aquatic", "textures/atlas/glow_squid.png"),
            Identifier.fromNamespaceAndPath("deeperdarker", "textures/atlas/gloomslate_pot.png"),
            Identifier.fromNamespaceAndPath("avaritia", "textures/atlas/halo.png"),
            Identifier.fromNamespaceAndPath("fallingleaves", "textures/atlas/leaves.png"));

    private AtlasBaseImageReleaser() {}

    public static boolean isEnabled() {
        return resolveEnabled(System.getProperty(PROPERTY_NAME));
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

    public static boolean isSafeToReleaseBaseImages(Identifier atlasLocation) {
        return atlasLocation != null && SAFE_NON_READER_ATLASES.contains(atlasLocation);
    }

    static Set<Identifier> safeNonReaderAtlases() {
        return SAFE_NON_READER_ATLASES;
    }

    /**
     * Closes CPU-side {@link NativeImage} allocations on sprites belonging to an allowlisted
     * non-reader atlas after GPU upload completes. Keeps array slots non-null so vanilla
     * {@code SpriteContents.close()} remains a safe idempotent no-op.
     *
     * @return number of unique open {@link NativeImage} buffers released
     */
    public static int releaseBaseImagesAfterUpload(
            Identifier atlasLocation, List<TextureAtlasSprite> sprites) {
        if (!isEnabled()
                || !isSafeToReleaseBaseImages(atlasLocation)
                || sprites == null
                || sprites.isEmpty()) {
            return 0;
        }
        int releasedImages = 0;
        long releasedBytes = 0L;
        for (int i = 0, n = sprites.size(); i < n; i++) {
            TextureAtlasSprite sprite = sprites.get(i);
            if (sprite == null) {
                continue;
            }
            SpriteContents contents = sprite.contents();
            if (contents == null) {
                continue;
            }
            NativeImage[] levels = contents.byMipLevel;
            if (levels != null) {
                for (int lvl = 0; lvl < levels.length; lvl++) {
                    NativeImage img = levels[lvl];
                    if (img == null || img.isClosed()) {
                        continue;
                    }
                    releasedBytes += imageByteSize(img);
                    if (closeQuietly(img, contents.name())) {
                        releasedImages++;
                    }
                }
            }
            NativeImage original = contents.getOriginalImage();
            if (original != null && !original.isClosed()) {
                releasedBytes += imageByteSize(original);
                if (closeQuietly(original, contents.name())) {
                    releasedImages++;
                }
            }
        }
        if (releasedImages > 0) {
            LOGGER.info(
                    "[oalgocraft-atlas] Released {} post-upload base NativeImages for {} ({} MiB native RAM freed)",
                    releasedImages,
                    atlasLocation,
                    String.format(Locale.ROOT, "%.2f", releasedBytes / (1024.0 * 1024.0)));
        }
        return releasedImages;
    }

    private static long imageByteSize(NativeImage img) {
        return (long) img.getWidth() * img.getHeight() * img.format().components();
    }

    private static boolean closeQuietly(NativeImage img, Identifier spriteName) {
        try {
            img.close();
            return true;
        } catch (Throwable t) {
            LOGGER.debug("[oalgocraft-atlas] Ignoring error releasing base image for {}", spriteName, t);
            return false;
        }
    }

    /**
     * Pure deduplicating close helper for headless unit tests without LWJGL native allocations.
     */
    static <T extends AutoCloseable> int closeAllUniqueForTest(T[] levels, T original) {
        Set<T> seen = Collections.newSetFromMap(new IdentityHashMap<>());
        int closed = 0;
        if (levels != null) {
            for (T img : levels) {
                if (img != null && seen.add(img)) {
                    try {
                        img.close();
                        closed++;
                    } catch (Throwable ignored) {
                    }
                }
            }
        }
        if (original != null && seen.add(original)) {
            try {
                original.close();
                closed++;
            } catch (Throwable ignored) {
            }
        }
        return closed;
    }
}
