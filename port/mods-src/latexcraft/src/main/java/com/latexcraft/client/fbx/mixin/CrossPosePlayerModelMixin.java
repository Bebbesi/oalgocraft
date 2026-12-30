package com.latexcraft.client.fbx.mixin;

import com.latexcraft.v2.cross.CrossPoseMath;
import com.latexcraft.v2.cross.client.CrossPoseClientHandler;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import org.jetbrains.annotations.Nullable;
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
            @Nullable CrossPoseClientHandler.CrossPoseRenderData data =
                    state.getRenderData(CrossPoseClientHandler.RENDER_DATA_KEY);
            if (data == null || data.limbPose() == null) {
                return;
            }

            PlayerModel self = (PlayerModel) (Object) this;
            CrossPoseMath.LimbPose pose = data.limbPose();

            // Clear residual vanilla sitting/crouching/walking offsets before applying the cross pose.
            self.head.resetPose();
            self.body.resetPose();
            self.leftArm.resetPose();
            self.rightArm.resetPose();
            self.leftLeg.resetPose();
            self.rightLeg.resetPose();

            float dropY = pose.verticalModelDropPx();
            if (dropY != 0.0F) {
                self.head.y += dropY;
                self.body.y += dropY;
                self.leftArm.y += dropY;
                self.rightArm.y += dropY;
                self.leftLeg.y += dropY;
                self.rightLeg.y += dropY;
            }

            // Head: preset pitch/yaw/roll plus subtle clamped player camera look so avatars stay alive.
            float lookPitch = CrossPoseMath.clampLookPitchRad(state.xRot);
            float lookYaw = CrossPoseMath.clampLookYawRad(state.yRot);
            self.head.xRot = pose.headXRot() + lookPitch;
            self.head.yRot = pose.headYRot() + lookYaw;
            self.head.zRot = pose.headZRot();

            // Torso
            self.body.xRot = pose.bodyXRot();
            self.body.yRot = pose.bodyYRot();
            self.body.zRot = pose.bodyZRot();

            // Arms (+zRot raises rightArm outward/up, -zRot raises leftArm outward/up)
            self.leftArm.xRot = pose.leftArmXRot();
            self.leftArm.yRot = pose.leftArmYRot();
            self.leftArm.zRot = pose.leftArmZRot();

            self.rightArm.xRot = pose.rightArmXRot();
            self.rightArm.yRot = pose.rightArmYRot();
            self.rightArm.zRot = pose.rightArmZRot();

            // Legs (+zRot spreads rightLeg outward, -zRot spreads leftLeg outward)
            self.leftLeg.xRot = pose.leftLegXRot();
            self.leftLeg.yRot = pose.leftLegYRot();
            self.leftLeg.zRot = pose.leftLegZRot();

            self.rightLeg.xRot = pose.rightLegXRot();
            self.rightLeg.yRot = pose.rightLegYRot();
            self.rightLeg.zRot = pose.rightLegZRot();

            // Keep all 6 outer-layer child parts synced at local PartPose.ZERO so they inherit their
            // parent limb transforms 1:1 without double-rotation.
            self.leftSleeve.resetPose();
            self.rightSleeve.resetPose();
            self.leftPants.resetPose();
            self.rightPants.resetPose();
            self.jacket.resetPose();
            self.hat.resetPose();
        } catch (Throwable ignored) {
            // Zero-crash guarantee if another mod wraps or replaces PlayerModel parts.
        }
    }
}
