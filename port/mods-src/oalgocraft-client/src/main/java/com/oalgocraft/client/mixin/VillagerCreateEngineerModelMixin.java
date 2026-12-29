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
 * Keeps crossed villager {@code bone_arms} visible and hides the overlapping
 * {@code bone_right_arm}/{@code bone_left_arm} on Create Aeronautics Structures'
 * {@code VillagerCreateEngineerModel}.
 */
@Pseudo
@Mixin(targets = "com.example.cr_aero_structures.client.model.VillagerCreateEngineerModel", remap = false)
public abstract class VillagerCreateEngineerModelMixin {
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
    private void oalgocraft$hideUnusedVillagerEngineerArms(LivingEntityRenderState state, CallbackInfo ci) {
        CreateEngineerArmPoseHelper.applyVillagerEngineerArms(
                this.bone_arms,
                this.bone_right_arm,
                this.bone_left_arm);
    }
}
