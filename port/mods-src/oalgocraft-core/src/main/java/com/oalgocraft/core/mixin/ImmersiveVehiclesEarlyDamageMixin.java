package com.oalgocraft.core.mixin;

import mcinterface261.WrapperAABBCollective;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.damagesource.DamageSource;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Immersive Vehicles sets the hitboxes of a vehicle in its first tick, but reads them on every hit. An explosion near a
 * vehicle that was loaded in the same tick crashed the server. The world then crashed again on every start, because
 * the entity that explodes is saved with it. A vehicle without hitboxes takes no damage now.
 */
@Pseudo
@Mixin(targets = "mcinterface261.BuilderEntityExisting", remap = false)
public abstract class ImmersiveVehiclesEarlyDamageMixin {
    @Shadow(remap = false)
    private WrapperAABBCollective interactAttackBoxes;

    @Inject(method = "hurtServer", at = @At("HEAD"), cancellable = true, require = 0)
    private void oalgocraft$waitForHitboxes(ServerLevel level, DamageSource source, float amount,
                                            CallbackInfoReturnable<Boolean> result) {
        if (this.interactAttackBoxes == null) result.setReturnValue(false);
    }
}
