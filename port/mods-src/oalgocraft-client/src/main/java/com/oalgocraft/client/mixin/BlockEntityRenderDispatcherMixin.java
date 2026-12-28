package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.sugar.Share;
import com.llamalad7.mixinextras.sugar.ref.LocalIntRef;
import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.util.PoseStackGuard;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderDispatcher;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Isolates each block-entity renderer submission so an unbalanced {@link PoseStack#pushPose()}
 * in one modded block entity cannot corrupt subsequent block entities or crash
 * {@code LevelRenderer.checkPoseStack}.
 */
@Mixin(BlockEntityRenderDispatcher.class)
public abstract class BlockEntityRenderDispatcherMixin {
    @Inject(method = "submit", at = @At("HEAD"))
    private <S extends BlockEntityRenderState> void oalgo$capturePoseDepth(
            S renderState,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState camera,
            CallbackInfo ci,
            @Share("oalgoPoseDepth") LocalIntRef depthRef) {
        depthRef.set(PoseStackGuard.depth(poseStack));
    }

    @Inject(method = "submit", at = @At("RETURN"))
    private <S extends BlockEntityRenderState> void oalgo$restorePoseDepth(
            S renderState,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState camera,
            CallbackInfo ci,
            @Share("oalgoPoseDepth") LocalIntRef depthRef) {
        if (PoseStackGuard.depth(poseStack) > depthRef.get()) {
            String detail = renderState == null
                    ? "null"
                    : renderState.getClass().getName() + "/" + renderState.blockEntityType;
            PoseStackGuard.unwindTo(poseStack, depthRef.get(), "block_entity", detail);
        }
    }
}
