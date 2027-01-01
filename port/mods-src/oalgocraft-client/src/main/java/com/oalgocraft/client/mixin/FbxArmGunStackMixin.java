package com.oalgocraft.client.mixin;

import com.oalgocraft.client.fbx.FbxArms;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** FBX Skins knows only the guns of TaCZ: with others it added a second hand, and bent the arms in third person. */
@Pseudo
@Mixin(targets = "dev.fbxskins.client.OalgoTaczCompat")
public abstract class FbxArmGunStackMixin {
    @Inject(method = "isGunStack", at = @At("RETURN"), cancellable = true, remap = false)
    private static void oalgocraft$otherGuns(ItemStack stack, CallbackInfoReturnable<Boolean> cir) {
        if (!cir.getReturnValueZ() && stack != null && !stack.isEmpty() && FbxArms.drawsOwnArms(stack.getItem())) cir.setReturnValue(true);
    }
}
