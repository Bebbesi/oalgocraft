package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.llamalad7.mixinextras.sugar.Local;
import com.mojang.logging.LogUtils;
import com.oalgocraft.client.render.PotatoSpriteOptimizer;
import com.oalgocraft.client.render.RuntimeTextureCap;
import com.oalgocraft.client.util.PotatoMode;
import java.util.List;
import java.util.Set;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.SpriteLoader;
import net.minecraft.client.renderer.texture.Stitcher;
import net.minecraft.client.renderer.texture.atlas.SpriteResourceLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.metadata.MetadataSectionType;
import net.minecraft.server.packs.resources.ResourceManager;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

/**
 * Prevents MC 26.4 Stitcher mipmap/anisotropy padding from exploding modded blocks.png to
 * 16384x16384x4 (1,365 MiB VRAM), and applies Extreme Potato Mode low-VRAM sprite compaction
 * (zero mipmaps across all atlases, frame-0 animation freezing eliminating tens of thousands
 * of per-frame Vulkan textures, 1x1 particle atlas stubbing, and HD block/item sprite capping).
 */
// Explicit priority 900 ensures @ModifyVariable(HEAD) runs before oalgocraft-core's
// AtlasStitchCacheMixin (priority 1100, @Inject(HEAD)) so AtlasStitchCache always receives
// the capped mipLevel (2 normal / 0 Potato) when building its cache key.
@Mixin(value = SpriteLoader.class, priority = 900)
public abstract class SpriteLoaderMixin {
    @Unique
    private static final Logger OALGOCRAFT$LOGGER = LogUtils.getLogger();
    @Unique
    private static final Identifier OALGOCRAFT$BLOCKS_ATLAS =
            Identifier.withDefaultNamespace("textures/atlas/blocks.png");
    @Unique
    private static final boolean OALGOCRAFT$ATLAS_OPT_ENABLED =
            Boolean.parseBoolean(System.getProperty("oalgocraft.perf.atlas_padding", "true"));
    @Unique
    private static final int OALGOCRAFT$MAX_BLOCKS_MIP = 2;

    @Shadow
    @Final
    private Identifier location;

    @Unique
    private volatile SpriteResourceLoader oalgocraft$potatoLoader;
    @Unique
    private volatile SpriteResourceLoader oalgocraft$runtimeCapLoader;

    @ModifyVariable(
            method = "stitch(Ljava/util/List;ILjava/util/concurrent/Executor;)Lnet/minecraft/client/renderer/texture/SpriteLoader$Preparations;",
            at = @At("HEAD"),
            argsOnly = true,
            ordinal = 0)
    private List<SpriteContents> oalgocraft$capOversizedSpritesForStitch(List<SpriteContents> sprites) {
        RuntimeTextureCap.logStatsIfTracked(this.oalgocraft$runtimeCapLoader);
        this.oalgocraft$runtimeCapLoader = null;
        if (PotatoMode.isEnabled()) {
            return sprites;
        }
        return RuntimeTextureCap.capOversizedSpritesForStitch(this.location, sprites);
    }

    @ModifyVariable(
            method = "stitch(Ljava/util/List;ILjava/util/concurrent/Executor;)Lnet/minecraft/client/renderer/texture/SpriteLoader$Preparations;",
            at = @At("HEAD"),
            argsOnly = true,
            ordinal = 0)
    private int oalgocraft$capBlocksAtlasMipLevel(int mipLevel) {
        if (PotatoMode.isEnabled()) {
            PotatoSpriteOptimizer.logStatsIfTracked(this.oalgocraft$potatoLoader);
            this.oalgocraft$potatoLoader = null;
            if (mipLevel > 0) {
                OALGOCRAFT$LOGGER.info(
                        "[oalgocraft-client] Potato Mode: clamped {} miplevel {} -> 0",
                        this.location, mipLevel);
                return 0;
            }
            return mipLevel;
        }
        if (!OALGOCRAFT$BLOCKS_ATLAS.equals(this.location)) {
            return mipLevel;
        }
        if (OALGOCRAFT$ATLAS_OPT_ENABLED && mipLevel > OALGOCRAFT$MAX_BLOCKS_MIP) {
            OALGOCRAFT$LOGGER.info(
                    "[oalgocraft-client] Capped {} miplevel {} -> {} to prevent 16384x16384 padded atlas bloat",
                    this.location, mipLevel, OALGOCRAFT$MAX_BLOCKS_MIP);
            return OALGOCRAFT$MAX_BLOCKS_MIP;
        }
        return mipLevel;
    }

    @WrapOperation(
            method = "loadAndStitch(Lnet/minecraft/server/packs/resources/ResourceManager;Lnet/minecraft/resources/Identifier;ILjava/util/concurrent/Executor;Ljava/util/Set;)Ljava/util/concurrent/CompletableFuture;",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/texture/atlas/SpriteResourceLoader;create(Ljava/util/Set;)Lnet/minecraft/client/renderer/texture/atlas/SpriteResourceLoader;"))
    private SpriteResourceLoader oalgocraft$wrapPotatoSpriteLoader(
            Set<MetadataSectionType<?>> additionalMetadata,
            Operation<SpriteResourceLoader> original,
            @Local(argsOnly = true) ResourceManager resourceManager) {
        SpriteResourceLoader delegate = original.call(additionalMetadata);
        if (!PotatoMode.isEnabled()) {
            SpriteResourceLoader capped = RuntimeTextureCap.wrapSpriteLoader(this.location, delegate);
            this.oalgocraft$runtimeCapLoader = capped == delegate ? null : capped;
            return capped;
        }
        this.oalgocraft$runtimeCapLoader = null;
        SpriteResourceLoader wrapped = PotatoSpriteOptimizer.wrapLoader(
                this.location, additionalMetadata, delegate, resourceManager);
        this.oalgocraft$potatoLoader = wrapped;
        return wrapped;
    }

    @WrapOperation(
            method = "stitch(Ljava/util/List;ILjava/util/concurrent/Executor;)Lnet/minecraft/client/renderer/texture/SpriteLoader$Preparations;",
            at = @At(
                    value = "NEW",
                    target = "(IIII)Lnet/minecraft/client/renderer/texture/Stitcher;"))
    private Stitcher<SpriteContents> oalgocraft$createCompactStitcher(
            int maxWidth,
            int maxHeight,
            int mipLevel,
            int maxAnisotropyBit,
            Operation<Stitcher<SpriteContents>> original) {
        int effectiveAniso = (PotatoMode.isEnabled()
                || (OALGOCRAFT$ATLAS_OPT_ENABLED
                        && mipLevel > 0
                        && OALGOCRAFT$BLOCKS_ATLAS.equals(this.location)))
                ? 0
                : maxAnisotropyBit;
        return original.call(maxWidth, maxHeight, mipLevel, effectiveAniso);
    }
}
