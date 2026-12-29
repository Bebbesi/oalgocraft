package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.CreateEngineerArmPoseHelper;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Hides the crossed villager {@code bone_arms} and raises {@code bone_right_arm}/{@code bone_left_arm}
 * into the outstretched zombie pose on Create Aeronautics Structures'
 * {@code ZombieVillagerCreateEngineerModel}.
 */
@Pseudo
@Mixin(targets = "com.example.cr_aero_structures.client.model.ZombieVillagerCreateEngineerModel", remap = false)
public abstract class ZombieCreateEngineerModelMixin {
    @Shadow(remap = false)
    @Final
    private ModelPart bone_arms;

    @Shadow(remap = false)
    @Final
    private ModelPart bone_right_arm;

    @Shadow(remap = false)
    @Final
    private ModelPart bone_left_arm;

    @Inject(
            method = "setupAnim(Lnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;)V",
            at = @At("TAIL"),
            remap = false)
    private void oalgocraft$poseZombieEngineerArms(LivingEntityRenderState state, CallbackInfo ci) {
        CreateEngineerArmPoseHelper.applyZombieEngineerArms(
                this.bone_arms,
                this.bone_right_arm,
                this.bone_left_arm,
                state != null ? state.walkAnimationPos : 0.0F,
                state != null ? state.walkAnimationSpeed : 0.0F);
    }
}
