package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.ModifyExpressionValue;
import com.mojang.blaze3d.pipeline.RenderPipeline;
import net.minecraft.client.renderer.pipeline.RenderPipelines;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Draws mirrored images in screens.
 *
 * <p>Some mods flip an image with a negative scale. That turns its back to the player, and Minecraft 26.4 leaves such
 * images out. The right pages of the Book of Shadows had no paper for that reason. Nothing in a screen has a back, so
 * there is no need to leave anything out.
 */
@Mixin(RenderPipelines.class)
public abstract class RenderPipelinesMixin {
    @ModifyExpressionValue(method = "lambda$gui$0", at = @At(value = "INVOKE", target =
            "Lcom/mojang/blaze3d/pipeline/RenderPipeline$Builder;withPrimitiveTopology("
                    + "Lcom/mojang/renderpearl/api/pipeline/PrimitiveTopology;)"
                    + "Lcom/mojang/blaze3d/pipeline/RenderPipeline$Builder;"))
    private static RenderPipeline.Builder oalgocraft$showBothSides(RenderPipeline.Builder builder) {
        return builder.withCull(false);
    }
}
