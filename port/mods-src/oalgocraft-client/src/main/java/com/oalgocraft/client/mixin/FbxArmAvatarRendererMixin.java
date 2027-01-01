package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.fbx.CarryOnFbxCompat;
import com.oalgocraft.client.fbx.FbxArms;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.player.AvatarRenderer;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Create's Extendo Grip and potato cannon, among others, ask the game for an arm without the event FBX Skins listens to. */
@Mixin(AvatarRenderer.class)
public abstract class FbxArmAvatarRendererMixin {
    @Inject(method = "submitHand", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$avatarArm(PoseStack poseStack, SubmitNodeCollector collector, int light, Identifier skin,
            ModelPart arm, boolean sleeve, CallbackInfo ci) {
        if (CarryOnFbxCompat.shouldCancelDirectAvatarHand()) {
            ci.cancel();
            return;
        }
        boolean right = arm == ((PlayerModel) ((AvatarRenderer<?>) (Object) this).getModel()).rightArm;
        if (FbxArms.draw(poseStack, collector, light, right)) ci.cancel();
    }
}
