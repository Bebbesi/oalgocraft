package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.llamalad7.mixinextras.sugar.Local;
import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.sable.SableSubLevelOutlineHelper;
import dev.ryanhcode.sable.mixinterface.BlockEntityRenderStateExtension;
import dev.ryanhcode.sable.mixinterface.PlotBlockRenderStateExtension;
import net.minecraft.client.renderer.LevelRenderer;
import net.minecraft.client.renderer.state.level.BlockOutlineRenderState;
import net.minecraft.client.renderer.state.level.LevelRenderState;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Applies Sable's snapshotted {@link BlockEntityRenderStateExtension.PlotTransform} during
 * {@link LevelRenderer#submitBlockOutline}.
 *
 * <p>Sable's {@code LevelExtractorMixin} populates {@link PlotBlockRenderStateExtension} on
 * {@link BlockOutlineRenderState}, and its {@code LevelRendererMixin} consumes that transform in
 * {@code submitBlockDestroyAnimation}, but omits {@code submitBlockOutline}. Without this hook,
 * the vanilla block selection wireframe for Create Aeronautics / Sable subgrid blocks renders at
 * raw remote plot coordinates instead of at the projected contraption position and orientation.
 */
@Mixin(LevelRenderer.class)
public abstract class SableBlockOutlineMixin {
    @WrapOperation(
            method = "submitBlockOutline",
            at = @At(
                    value = "INVOKE",
                    target = "Lcom/mojang/blaze3d/vertex/PoseStack;translate(DDD)V"
            )
    )
    private void oalgo$applySablePlotOutlineTransform(
            PoseStack poseStack,
            double x,
            double y,
            double z,
            Operation<Void> original,
            @Local(argsOnly = true) LevelRenderState levelRenderState) {
        if (levelRenderState == null || levelRenderState.cameraRenderState == null) {
            original.call(poseStack, x, y, z);
            return;
        }
        BlockOutlineRenderState outlineState = levelRenderState.blockOutlineRenderState;
        if (!((Object) outlineState instanceof PlotBlockRenderStateExtension ext)) {
            original.call(poseStack, x, y, z);
            return;
        }
        BlockEntityRenderStateExtension.PlotTransform transform = ext.sable$getPlotBlockTransform();
        if (transform == null) {
            original.call(poseStack, x, y, z);
            return;
        }
        Vec3 rel = SableSubLevelOutlineHelper.resolveCameraRelativeOrigin(
                x, y, z, transform.globalOrigin(), levelRenderState.cameraRenderState.pos);
        original.call(poseStack, rel.x, rel.y, rel.z);
        if (transform.orientation() != null) {
            poseStack.rotate(transform.orientation());
        }
    }
}
