package com.latexcraft.client.fbx.mixin;

import com.latexcraft.v2.cross.client.CrossPoseClientHandler;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Client-only mixin applying St. Andrew's Cross limb poses directly to {@link PlayerModel} at the
 * tail of {@link PlayerModel#setupAnim(AvatarRenderState)}.
 *
 * <p><strong>Priority 900 ordering:</strong> {@code fbxskins}'s {@code PlayerModelMixin} runs at
 * default priority {@code 1000} and later calls {@code SkinRenderer.read(state, model, worn)} which
 * reads {@code model.head}, {@code model.body}, {@code model.leftArm}, {@code model.rightArm},
 * {@code model.leftLeg}, and {@code model.rightLeg}. Running at {@code priority = 900} poses BOTH
 * vanilla players AND {@code fbxskins} avatars seamlessly with ZERO direct references to
 * {@code dev.fbxskins.*}.
 *
 * <p><strong>MC 26.4 outer layer hierarchy:</strong> In MC 26.4 (post-1.21.2), {@code leftSleeve},
 * {@code rightSleeve}, {@code leftPants}, {@code rightPants}, {@code jacket}, and {@code hat} are
 * direct child {@code ModelPart}s of their respective limb/torso/head parts anchored at
 * {@code PartPose.ZERO} (and {@code ModelPart.copyFrom} no longer exists). Resetting those 6 child
 * parts via {@code resetPose()} keeps them locked 1:1 to their posed parent limbs with zero drift
 * and zero double-rotation.
 */
@Mixin(value = PlayerModel.class, priority = 900)
public abstract class CrossPosePlayerModelMixin {

    @Inject(
            method = "setupAnim(Lnet/minecraft/client/renderer/entity/state/AvatarRenderState;)V",
            at = @At("TAIL")
    )
    private void latexcraft$applyCrossPose(AvatarRenderState state, CallbackInfo ci) {
        if (state == null) {
            return;
        }
        try {
            PlayerModel self = (PlayerModel) (Object) this;
            if (!CrossPoseClientHandler.applyHumanoidCrossPose(self, state)) {
                return;
            }

            // Keep the 5 PlayerModel-specific outer-layer child parts synced at local PartPose.ZERO
            // (hat is already reset inside applyHumanoidCrossPose) so they inherit their parent
            // limb transforms 1:1 without double-rotation.
            self.leftSleeve.resetPose();
            self.rightSleeve.resetPose();
            self.leftPants.resetPose();
            self.rightPants.resetPose();
            self.jacket.resetPose();
        } catch (Throwable ignored) {
            // Zero-crash guarantee if another mod wraps or replaces PlayerModel parts.
        }
    }
}
