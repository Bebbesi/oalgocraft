package com.oalgocraft.core.mixin.client;

import com.mojang.logging.LogUtils;
import com.oalgocraft.core.cache.atlas.AtlasStitchCache;
import com.oalgocraft.core.client.ParallelMipmapRunner;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Options;
import net.minecraft.client.TextureFilteringMethod;
import net.minecraft.client.renderer.texture.MissingTextureAtlasSprite;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.SpriteLoader;
import net.minecraft.client.renderer.texture.Stitcher;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;
import net.neoforged.fml.loading.FMLPaths;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

import java.lang.reflect.Constructor;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;

/**
 * Persistent texture atlas stitch layout disk cache hook on {@link SpriteLoader#stitch}.
 *
 * <p>On warm boots with an unchanged sprite set, reconstructs {@link TextureAtlasSprite}
 * placements in O(N) and bypasses bin-packing completely. On a cache miss, lets vanilla
 * {@code SpriteLoader.stitch} run untouched and atomically persists the resulting layout
 * on return.</p>
 */
@Mixin(value = SpriteLoader.class, priority = 1100)
public abstract class AtlasStitchCacheMixin {
    @Unique
    private static final Logger OALGO_ATLAS_LOGGER = LogUtils.getLogger();

    @Unique
    private static final ThreadLocal<OalgoPendingStitchSave> OALGO_PENDING_SAVE = new ThreadLocal<>();

    @Unique
    private static final ThreadLocal<Map<Identifier, TextureAtlasSprite>> OALGO_CACHED_STITCH_RESULT = new ThreadLocal<>();

    @Shadow
    protected abstract Map<Identifier, TextureAtlasSprite> getStitchedSprites(
            Stitcher<SpriteContents> stitcher, int atlasWidth, int atlasHeight
    );

    @Inject(method = "getStitchedSprites", at = @At("HEAD"), cancellable = true)
    private void oalgo$returnCachedStitchedSprites(
            Stitcher<SpriteContents> stitcher,
            int atlasWidth,
            int atlasHeight,
            CallbackInfoReturnable<Map<Identifier, TextureAtlasSprite>> cir
    ) {
        Map<Identifier, TextureAtlasSprite> cached = OALGO_CACHED_STITCH_RESULT.get();
        if (cached != null) {
            cir.setReturnValue(cached);
        }
    }

    @Unique
    private static final Constructor<TextureAtlasSprite> OALGO_SPRITE_CTOR = oalgo$resolveSpriteCtor();

    @Shadow
    @Final
    private Identifier location;

    @Shadow
    @Final
    private int maxSupportedTextureSize;

    @Unique
    private static Constructor<TextureAtlasSprite> oalgo$resolveSpriteCtor() {
        try {
            Constructor<TextureAtlasSprite> ctor = TextureAtlasSprite.class.getDeclaredConstructor(
                    Identifier.class,
                    SpriteContents.class,
                    int.class,
                    int.class,
                    int.class,
                    int.class,
                    int.class
            );
            ctor.setAccessible(true);
            return ctor;
        } catch (Throwable t) {
            OALGO_ATLAS_LOGGER.warn("[oalgocraft-cache] AtlasStitchCache: unable to access TextureAtlasSprite ctor: {}", t.toString());
            return null;
        }
    }

    @Unique
    private static Path oalgo$resolveCacheDir() {
        try {
            return FMLPaths.GAMEDIR.get().resolve(AtlasStitchCache.CACHE_DIR_NAME);
        } catch (Throwable t) {
            return Path.of(AtlasStitchCache.CACHE_DIR_NAME);
        }
    }

    @Unique
    private static int oalgo$computeMipLevel(List<SpriteContents> sprites, int maxMipmapLevels) {
        int minTexelSize = Integer.MAX_VALUE;
        int lowestOneBit = 1 << maxMipmapLevels;
        for (SpriteContents spriteInfo : sprites) {
            minTexelSize = Math.min(minTexelSize, Math.min(spriteInfo.width(), spriteInfo.height()));
            int lowestTextureBit = Math.min(
                    Integer.lowestOneBit(spriteInfo.width()),
                    Integer.lowestOneBit(spriteInfo.height())
            );
            if (lowestTextureBit < lowestOneBit) {
                lowestOneBit = lowestTextureBit;
            }
        }
        int minSize = Math.min(minTexelSize, lowestOneBit);
        int minPowerOfTwo = Mth.log2(minSize);
        return Math.min(minPowerOfTwo, maxMipmapLevels);
    }

    @Inject(method = "stitch", at = @At("HEAD"), cancellable = true)
    private void oalgo$tryLoadCachedStitch(
            List<SpriteContents> sprites,
            int maxMipmapLevels,
            Executor executor,
            CallbackInfoReturnable<SpriteLoader.Preparations> cir
    ) {
        OALGO_PENDING_SAVE.remove();
        if (!AtlasStitchCache.isEnabled() || OALGO_SPRITE_CTOR == null || sprites == null || sprites.isEmpty()) {
            return;
        }
        long startNanos = System.nanoTime();
        try {
            int mipLevel = oalgo$computeMipLevel(sprites, maxMipmapLevels);
            Options options = Minecraft.getInstance().options;
            int anisotropyBit = options.textureFiltering().get() != TextureFilteringMethod.ANISOTROPIC
                    ? 0
                    : options.maxAnisotropyBit().get();
            int padding = 1 << mipLevel << (int) Math.clamp((long) (anisotropyBit - 1), 0L, 4L);

            List<AtlasStitchCache.SpriteDim> dims = new ArrayList<>(sprites.size());
            for (SpriteContents sc : sprites) {
                dims.add(new AtlasStitchCache.SpriteDim(sc.name().toString(), sc.width(), sc.height()));
            }
            AtlasStitchCache.Request request = AtlasStitchCache.buildRequest(
                    this.location.toString(),
                    this.maxSupportedTextureSize,
                    mipLevel,
                    anisotropyBit,
                    padding,
                    dims
            );
            if (request == null) {
                return;
            }

            Path cacheDir = oalgo$resolveCacheDir();
            AtlasStitchCache.CachedLayout layout = AtlasStitchCache.tryLoad(cacheDir, request);
            if (layout == null) {
                OALGO_PENDING_SAVE.set(new OalgoPendingStitchSave(cacheDir, request, startNanos));
                return;
            }

            Map<Identifier, TextureAtlasSprite> result = new HashMap<>(sprites.size() * 2);
            for (SpriteContents sc : sprites) {
                AtlasStitchCache.Placement p = layout.placements().get(sc.name().toString());
                if (p == null) {
                    OALGO_PENDING_SAVE.set(new OalgoPendingStitchSave(cacheDir, request, startNanos));
                    return;
                }
                TextureAtlasSprite sprite = OALGO_SPRITE_CTOR.newInstance(
                        this.location,
                        sc,
                        layout.atlasWidth(),
                        layout.atlasHeight(),
                        p.x(),
                        p.y(),
                        layout.padding()
                );
                result.put(sc.name(), sprite);
            }

            TextureAtlasSprite missingSprite = result.get(MissingTextureAtlasSprite.getLocation());
            if (missingSprite == null) {
                OALGO_PENDING_SAVE.set(new OalgoPendingStitchSave(cacheDir, request, startNanos));
                return;
            }

            int effectiveMipLevel = Math.max(0, Math.min(layout.mipLevel(), mipLevel));
            // Route through getStitchedSprites so mod @Inject(RETURN) hooks (e.g. Fusion's
            // TextureCreationHandler.afterLoadSprites replacing 1x1 DummyTextureSpriteContents)
            // run identically to a vanilla stitch before mipmap generation.
            Stitcher<SpriteContents> stubStitcher = new Stitcher<>(
                    layout.atlasWidth(), layout.atlasHeight(), effectiveMipLevel, anisotropyBit);
            OALGO_CACHED_STITCH_RESULT.set(result);
            try {
                result = this.getStitchedSprites(stubStitcher, layout.atlasWidth(), layout.atlasHeight());
            } finally {
                OALGO_CACHED_STITCH_RESULT.remove();
            }

            final Map<Identifier, TextureAtlasSprite> finalResult = result;
            CompletableFuture<Void> readyForUpload = CompletableFuture.runAsync(() -> {
                if (!ParallelMipmapRunner.generateMipmaps(finalResult, effectiveMipLevel)) {
                    finalResult.values().forEach(s -> {
                        int safeMip = ParallelMipmapRunner.safeMipLevelForDimensions(
                                s.contents().width(), s.contents().height(), effectiveMipLevel);
                        s.contents().increaseMipLevel(safeMip);
                    });
                }
            }, executor);

            long elapsedMs = (System.nanoTime() - startNanos) / 1_000_000L;
            OALGO_ATLAS_LOGGER.info(
                    "[oalgocraft-cache] AtlasStitchCache: HIT atlas={} sprites={} size={}x{} mip={} in {}ms",
                    this.location,
                    sprites.size(),
                    layout.atlasWidth(),
                    layout.atlasHeight(),
                    effectiveMipLevel,
                    elapsedMs
            );
            cir.setReturnValue(new SpriteLoader.Preparations(
                    layout.atlasWidth(),
                    layout.atlasHeight(),
                    effectiveMipLevel,
                    missingSprite,
                    finalResult,
                    readyForUpload
            ));
        } catch (Throwable t) {
            OALGO_PENDING_SAVE.remove();
            OALGO_ATLAS_LOGGER.warn("[oalgocraft-cache] AtlasStitchCache: fallback to vanilla for {}: {}", this.location, t.toString());
        }
    }

    @Inject(method = "stitch", at = @At("RETURN"))
    private void oalgo$saveStitchedLayout(
            List<SpriteContents> sprites,
            int maxMipmapLevels,
            Executor executor,
            CallbackInfoReturnable<SpriteLoader.Preparations> cir
    ) {
        OalgoPendingStitchSave pending = OALGO_PENDING_SAVE.get();
        if (pending == null) {
            return;
        }
        OALGO_PENDING_SAVE.remove();
        SpriteLoader.Preparations prep = cir.getReturnValue();
        if (prep == null || prep.regions() == null) {
            return;
        }
        try {
            Map<String, AtlasStitchCache.Placement> placements = new HashMap<>(prep.regions().size() * 2);
            for (Map.Entry<Identifier, TextureAtlasSprite> entry : prep.regions().entrySet()) {
                TextureAtlasSprite sprite = entry.getValue();
                SpriteContents sc = sprite.contents();
                placements.put(
                        entry.getKey().toString(),
                        new AtlasStitchCache.Placement(sprite.getX(), sprite.getY(), sc.width(), sc.height())
                );
            }
            int actualMipLevel = prep.mipLevel();
            int actualPadding = 1 << actualMipLevel << (int) Math.clamp((long) (pending.request().anisotropyBit() - 1), 0L, 4L);
            boolean saved = AtlasStitchCache.save(
                    pending.cacheDir(),
                    pending.request(),
                    prep.width(),
                    prep.height(),
                    actualMipLevel,
                    actualPadding,
                    placements
            );
            long elapsedMs = (System.nanoTime() - pending.startNanos()) / 1_000_000L;
            OALGO_ATLAS_LOGGER.info(
                    "[oalgocraft-cache] AtlasStitchCache: MISS atlas={} sprites={} size={}x{} mip={} saved={} in {}ms",
                    this.location,
                    prep.regions().size(),
                    prep.width(),
                    prep.height(),
                    actualMipLevel,
                    saved,
                    elapsedMs
            );
        } catch (Throwable t) {
            OALGO_ATLAS_LOGGER.warn("[oalgocraft-cache] AtlasStitchCache: save error for {}: {}", this.location, t.toString());
        }
    }

    @Unique
    private record OalgoPendingStitchSave(Path cacheDir, AtlasStitchCache.Request request, long startNanos) {
    }
}
