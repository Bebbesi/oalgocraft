package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.render.MtsRiderPoseStackGuard;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.LivingEntityRenderer;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Runs after Immersive Vehicles' priority-1000 {@code LivingEntityRendererMixin.inject_submitReturn}
 * to restore the outer {@code MtsRiderRenderState.pushed} flag so an outer
 * {@code AvatarRenderer#submit} still pops its pushed rider pose after a nested living render.
 */
@Mixin(value = LivingEntityRenderer.class, priority = 1100)
public abstract class MtsRiderPoseStackPostMixin {
    @Inject(
            method = "submit(Lnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;"
                    + "Lcom/mojang/blaze3d/vertex/PoseStack;"
                    + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
                    + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V",
            at = @At("RETURN"))
    private void oalgo$restoreMtsRiderPushed(
            LivingEntityRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState camera,
            CallbackInfo ci) {
        MtsRiderPoseStackGuard.exitLivingSubmit();
    }
}
