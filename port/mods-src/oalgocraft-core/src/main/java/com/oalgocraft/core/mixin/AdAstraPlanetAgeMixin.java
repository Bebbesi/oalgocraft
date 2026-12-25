package com.oalgocraft.core.mixin;

import com.oalgocraft.core.events.CoreEvents;
import earth.terrarium.adastra.api.planets.Planet;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Ad Astra takes the player out of the rocket before the trip to a planet. A player whose Age is too low for the planet
 * then fell from the sky, because {@link CoreEvents} stopped the trip after that. Now the answer comes first, and the
 * player stays in the rocket.
 */
@Pseudo
@Mixin(targets = "earth.terrarium.adastra.common.utils.ModUtils", remap = false)
public abstract class AdAstraPlanetAgeMixin {
    @Inject(method = "canTeleportToPlanet", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$checkAge(Player player, Planet planet, CallbackInfoReturnable<Boolean> result) {
        if (player instanceof ServerPlayer server && CoreEvents.isDimensionLocked(server, planet.dimension())) {
            result.setReturnValue(false);
        }
    }
}
