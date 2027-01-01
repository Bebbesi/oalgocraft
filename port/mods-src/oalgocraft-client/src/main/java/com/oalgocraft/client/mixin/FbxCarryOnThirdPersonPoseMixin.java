package com.oalgocraft.client.mixin;

import com.oalgocraft.client.fbx.CarryOnFbxPoseAdapter;
import dev.fbxskins.client.SkinRenderer;
import dev.fbxskins.model.SkinPose;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Locks FBX Skins' third-person arms to CarryOn's posed carrying angles so idle/walk arm-swing
 * motion does not pull the FBX avatar's arms away from a carried block, entity, or player.
 */
@Pseudo
@Mixin(targets = "dev.fbxskins.client.SkinRenderer")
public abstract class FbxCarryOnThirdPersonPoseMixin {
    @Inject(method = "read", at = @At("RETURN"), remap = false)
    private static void oalgo$lockCarryOnArms(
            AvatarRenderState state,
            PlayerModel model,
            SkinRenderer.Worn worn,
            CallbackInfoReturnable<SkinPose.Input> cir) {
        CarryOnFbxPoseAdapter.adjustThirdPersonCarryPose(state, cir.getReturnValue());
    }
}
