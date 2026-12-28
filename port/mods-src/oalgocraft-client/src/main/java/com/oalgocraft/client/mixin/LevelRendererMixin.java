package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.util.PoseStackGuard;
import net.minecraft.client.renderer.LevelRenderer;
import net.minecraft.client.renderer.ViewArea;
import net.minecraft.client.renderer.chunk.SectionRenderDispatcher;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import org.jspecify.annotations.Nullable;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Guards {@link LevelRenderer}:
 * <ul>
 *   <li>Skips {@link LevelRenderer#repositionCamera(CameraRenderState)} when {@code viewArea} or
 *       {@code sectionRenderDispatcher} is transiently null after F3+T resource reloads.</li>
 *   <li>Unwinds any leaked {@link PoseStack} entries in {@code checkPoseStack(PoseStack)} instead
 *       of crashing the client to desktop when a modded renderer or {@code SubmitCustomGeometryEvent}
 *       listener forgets a {@code popPose()}.</li>
 * </ul>
 */
@Mixin(LevelRenderer.class)
public abstract class LevelRendererMixin {
    @Shadow
    @Nullable
    private ViewArea viewArea;

    @Shadow
    @Nullable
    private SectionRenderDispatcher sectionRenderDispatcher;

    @Inject(method = "repositionCamera", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$guardNullViewArea(CameraRenderState cameraRenderState, CallbackInfo ci) {
        if (this.viewArea == null || this.sectionRenderDispatcher == null) {
            ci.cancel();
        }
    }

    @Inject(method = "checkPoseStack", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$unwindLeakedPoseStack(PoseStack poseStack, CallbackInfo ci) {
        if (poseStack != null && !poseStack.isEmpty()) {
            PoseStackGuard.unwindTo(poseStack, 0, "LevelRenderer.submitFeatures", "post-submit");
            ci.cancel();
        }
    }
}
