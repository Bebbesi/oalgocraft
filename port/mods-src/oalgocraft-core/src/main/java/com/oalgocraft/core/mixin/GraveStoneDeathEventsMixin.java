package com.oalgocraft.core.mixin;

import com.oalgocraft.core.commands.DeathBackCommand;
import com.oalgocraft.core.compat.GravestoneCuriosSupport;
import de.maxhenkel.gravestone.corelib.death.Death;
import de.maxhenkel.gravestone.corelib.death.PlayerDeathEvent;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Records Curios slot placement hints for each stored Gravestone death so Curios items can be restored into their
 * exact slots when the player breaks their gravestone, and refines {@code /back} coordinates to the placed gravestone.
 * Gated by {@code OalgoMixinPlugin} when Gravestone is absent.
 */
@Pseudo
@Mixin(targets = "de.maxhenkel.gravestone.events.DeathEvents", remap = false)
public abstract class GraveStoneDeathEventsMixin {
    @Inject(
            method = "playerDeath(Lde/maxhenkel/gravestone/corelib/death/PlayerDeathEvent;)V",
            at = @At("RETURN"),
            remap = false,
            require = 1)
    private void oalgocraft$recordCuriosSlots(PlayerDeathEvent event, CallbackInfo ci) {
        if (event == null) return;
        Death death = event.getDeath();
        if (death == null) return;
        GravestoneCuriosSupport.onGravestoneDeathStored(
                event.getPlayer(), death.getId(), death.getAdditionalItems());
        DeathBackCommand.onGravestoneDeathStored(
                event.getPlayer(), death.getId(), death.getDimension(), death.getBlockPos());
    }
}
