package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.logging.LogUtils;
import com.oalgocraft.client.util.PotatoMode;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.SpriteLoader;
import net.minecraft.client.renderer.texture.Stitcher;
import net.minecraft.resources.Identifier;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

/**
 * Prevents MC 26.4 Stitcher mipmap/anisotropy padding from exploding modded blocks.png to
 * 16384x16384x4 (1,365 MiB VRAM).
 *
 * <p>In MC 26.4, Stitcher pads every sprite on each side by {@code (1 << mipLevel) << clamp(aniso - 1, 0, 4)}.
 * At {@code mipLevel = 4}, every 16x16 tile becomes 48x48 (9x area), making it mathematically impossible
 * to pack ~40K modded block sprites inside 8192x8192. Clamping {@code blocks.png} to {@code mipLevel = 2}
 * and {@code anisotropyBit = 0} (4 px/side padding, 24x24 per 16x16 tile) preserves crisp mipmapping with
 * zero SpriteLoader warnings while keeping {@code blocks.png} at 8192x8192x2 (~1 GiB VRAM saved).
 */
@Mixin(SpriteLoader.class)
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

    @ModifyVariable(
            method = "stitch(Ljava/util/List;ILjava/util/concurrent/Executor;)Lnet/minecraft/client/renderer/texture/SpriteLoader$Preparations;",
            at = @At("HEAD"),
            argsOnly = true,
            ordinal = 0)
    private int oalgocraft$capBlocksAtlasMipLevel(int mipLevel) {
        if (!OALGOCRAFT$BLOCKS_ATLAS.equals(this.location)) {
            return mipLevel;
        }
        if (PotatoMode.isEnabled() && mipLevel > 0) {
            OALGOCRAFT$LOGGER.info(
                    "[oalgocraft-client] Potato Mode: clamped {} miplevel {} -> 0",
                    this.location, mipLevel);
            return 0;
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
        int effectiveAniso = (OALGOCRAFT$ATLAS_OPT_ENABLED
                && mipLevel > 0
                && OALGOCRAFT$BLOCKS_ATLAS.equals(this.location))
                ? 0
                : maxAnisotropyBit;
        return original.call(maxWidth, maxHeight, mipLevel, effectiveAniso);
    }
}
