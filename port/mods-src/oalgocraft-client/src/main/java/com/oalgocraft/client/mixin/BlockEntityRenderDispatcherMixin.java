package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.util.PoseStackGuard;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderDispatcher;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderer;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Wraps each {@link BlockEntityRenderer#submit} call with a zero-allocation stack-local depth
 * guard so an unbalanced {@link PoseStack#pushPose()} in one modded block entity is unwound
 * immediately (even on exception) and cannot corrupt subsequent block entities or crash
 * {@code LevelRenderer.checkPoseStack}.
 */
@Mixin(BlockEntityRenderDispatcher.class)
public abstract class BlockEntityRenderDispatcherMixin {
    @WrapOperation(
            method = "submit",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/blockentity/BlockEntityRenderer;submit("
                            + "Lnet/minecraft/client/renderer/blockentity/state/BlockEntityRenderState;"
                            + "Lcom/mojang/blaze3d/vertex/PoseStack;"
                            + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
                            + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V"))
    private <S extends BlockEntityRenderState> void oalgo$guardBlockEntityPoseStack(
            BlockEntityRenderer<?, S> renderer,
            S renderState,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState camera,
            Operation<Void> original) {
        int savedDepth = PoseStackGuard.depth(poseStack);
        try {
            original.call(renderer, renderState, poseStack, collector, camera);
        } finally {
            if (PoseStackGuard.depth(poseStack) > savedDepth) {
                String detail = renderState == null
                        ? "null"
                        : renderState.getClass().getName() + "/" + renderState.blockEntityType;
                PoseStackGuard.unwindTo(poseStack, savedDepth, "block_entity", detail);
            }
        }
    }
}
