package com.oalgocraft.core.mixin.client;

import com.mojang.logging.LogUtils;
import com.oalgocraft.core.cache.atlas.AtlasStitchCache;
import com.oalgocraft.core.client.CachedLayoutStitcher;
import com.oalgocraft.core.client.ParallelMipmapRunner;
import com.oalgocraft.core.client.perf.ClientReloadPerfHelper;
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

    @Shadow
    protected abstract Map<Identifier, TextureAtlasSprite> getStitchedSprites(
            Stitcher<SpriteContents> stitcher, int atlasWidth, int atlasHeight
    );

    @Shadow
    @Final
    private Identifier location;

    @Shadow
    @Final
    private int maxSupportedTextureSize;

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
        if (!AtlasStitchCache.isEnabled() || sprites == null || sprites.isEmpty()) {
            return;
        }
        long startNanos = System.nanoTime();
        try {
            int mipLevel = oalgo$computeMipLevel(sprites, maxMipmapLevels);
            Options options = Minecraft.getInstance().options;
            int rawAnisotropyBit = options.textureFiltering().get() != TextureFilteringMethod.ANISOTROPIC
                    ? 0
                    : options.maxAnisotropyBit().get();
            boolean atlasPaddingOpt = Boolean.parseBoolean(System.getProperty("oalgocraft.perf.atlas_padding", "true"));
            String atlasLocationStr = this.location.toString();
            int anisotropyBit = ClientReloadPerfHelper.computeEffectiveAtlasAnisotropyBit(
                    atlasLocationStr, mipLevel, rawAnisotropyBit, atlasPaddingOpt);
            int padding = ClientReloadPerfHelper.computeEffectiveAtlasPadding(
                    atlasLocationStr, mipLevel, rawAnisotropyBit, atlasPaddingOpt);

            int spriteCount = sprites.size();
            String[] spriteIds = new String[spriteCount];
            List<AtlasStitchCache.SpriteDim> dims = new ArrayList<>(spriteCount);
            for (int i = 0; i < spriteCount; i++) {
                SpriteContents sc = sprites.get(i);
                String id = sc.name().toString();
                spriteIds[i] = id;
                dims.add(new AtlasStitchCache.SpriteDim(id, sc.width(), sc.height()));
            }
            AtlasStitchCache.Request request = AtlasStitchCache.buildRequest(
                    atlasLocationStr,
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

            SpriteContents[] matchedSprites = new SpriteContents[spriteCount];
            int[] xs = new int[spriteCount];
            int[] ys = new int[spriteCount];
            for (int i = 0; i < spriteCount; i++) {
                SpriteContents sc = sprites.get(i);
                AtlasStitchCache.Placement p = layout.placements().get(spriteIds[i]);
                if (p == null) {
                    OALGO_PENDING_SAVE.set(new OalgoPendingStitchSave(cacheDir, request, startNanos));
                    return;
                }
                matchedSprites[i] = sc;
                xs[i] = p.x();
                ys[i] = p.y();
            }

            int effectiveMipLevel = Math.max(0, Math.min(layout.mipLevel(), mipLevel));
            // Pass a CachedLayoutStitcher into vanilla getStitchedSprites so the method runs
            // cleanly to its real RETURN and fires all mod @Inject(RETURN) hooks (e.g. Fusion's
            // TextureCreationHandler.afterLoadSprites replacing 1x1 DummyTextureSpriteContents).
            Stitcher<SpriteContents> cachedStitcher = new CachedLayoutStitcher(
                    layout.atlasWidth(),
                    layout.atlasHeight(),
                    effectiveMipLevel,
                    anisotropyBit,
                    layout.padding(),
                    matchedSprites,
                    xs,
                    ys
            );
            Map<Identifier, TextureAtlasSprite> result = this.getStitchedSprites(
                    cachedStitcher, layout.atlasWidth(), layout.atlasHeight()
            );

            TextureAtlasSprite missingSprite = result.get(MissingTextureAtlasSprite.getLocation());
            if (missingSprite == null) {
                OALGO_PENDING_SAVE.set(new OalgoPendingStitchSave(cacheDir, request, startNanos));
                return;
            }

            final Map<Identifier, TextureAtlasSprite> finalResult = result;
            CompletableFuture<Void> readyForUpload = CompletableFuture.runAsync(() -> {
                if (!ParallelMipmapRunner.generateMipmaps(finalResult, effectiveMipLevel)) {
                    finalResult.values().forEach(s -> {
                        int safeMip = ParallelMipmapRunner.safeMipLevelForSprite(s.contents(), effectiveMipLevel);
                        s.contents().increaseMipLevel(safeMip);
                    });
                }
            }, executor);

            long elapsedMs = (System.nanoTime() - startNanos) / 1_000_000L;
            OALGO_ATLAS_LOGGER.info(
                    "[oalgocraft-cache] AtlasStitchCache: HIT atlas={} sprites={} size={}x{} mip={} pad={} in {}ms",
                    this.location,
                    sprites.size(),
                    layout.atlasWidth(),
                    layout.atlasHeight(),
                    effectiveMipLevel,
                    layout.padding(),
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
            int actualPadding = -1;
            for (Map.Entry<Identifier, TextureAtlasSprite> entry : prep.regions().entrySet()) {
                TextureAtlasSprite sprite = entry.getValue();
                SpriteContents sc = sprite.contents();
                int spritePadding = ((TextureAtlasSpritePaddingAccessor) sprite).oalgo$getPadding();
                if (actualPadding < 0) {
                    actualPadding = spritePadding;
                } else if (actualPadding != spritePadding) {
                    OALGO_ATLAS_LOGGER.info(
                            "[oalgocraft-cache] AtlasStitchCache: SAVE_SKIP atlas={} reason=mixed_padding first={} sprite={} pad={}",
                            this.location, actualPadding, entry.getKey(), spritePadding
                    );
                    return;
                }
                placements.put(
                        entry.getKey().toString(),
                        new AtlasStitchCache.Placement(sprite.getX(), sprite.getY(), sc.width(), sc.height())
                );
            }
            if (actualPadding < 0) {
                return;
            }
            int actualMipLevel = prep.mipLevel();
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
                    "[oalgocraft-cache] AtlasStitchCache: MISS atlas={} sprites={} size={}x{} mip={} pad={} saved={} in {}ms",
                    this.location,
                    prep.regions().size(),
                    prep.width(),
                    prep.height(),
                    actualMipLevel,
                    actualPadding,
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
