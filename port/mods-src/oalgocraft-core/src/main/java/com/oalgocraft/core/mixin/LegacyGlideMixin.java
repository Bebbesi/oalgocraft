package com.oalgocraft.core.mixin;

import com.oalgocraft.core.compat.LegacyCallbacks;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * The jet suit of Ad Astra flies in the gliding pose. The game asks an attribute now instead of the item, so it
 * ended the pose in every tick while the suit started it again.
 */
@Mixin(LivingEntity.class)
public abstract class LegacyGlideMixin {
    @Inject(method = "canGlide(Z)Z", at = @At("RETURN"), cancellable = true)
    private void oalgocraft$askTheChestItem(boolean neoForgeConnection, CallbackInfoReturnable<Boolean> cir) {
        LivingEntity self = (LivingEntity) (Object) this;
        if (!cir.getReturnValueZ()
                && !self.onGround()
                && !self.isPassenger()
                && !self.hasEffect(MobEffects.LEVITATION)
                && LegacyCallbacks.canElytraFly(self.getItemBySlot(EquipmentSlot.CHEST), self)) {
            cir.setReturnValue(true);
        }
    }
}
