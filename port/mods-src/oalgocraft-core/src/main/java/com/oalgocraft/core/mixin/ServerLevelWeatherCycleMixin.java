package com.oalgocraft.core.mixin;

import com.oalgocraft.core.safety.ServerLevelWeatherGuard;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.gamerules.GameRule;
import net.minecraft.world.level.gamerules.GameRules;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Restricts {@link ServerLevel#advanceWeatherCycle()} timer mutation of the server-global
 * {@link net.minecraft.world.level.saveddata.WeatherData} to {@link net.minecraft.world.level.Level#OVERWORLD}.
 *
 * <p>Non-Overworld skylight dimensions still execute the second half of {@code advanceWeatherCycle()}
 * so their local {@code rainLevel}/{@code thunderLevel} and client weather packets remain synchronized
 * with the shared {@code WeatherData}.
 */
@Mixin(ServerLevel.class)
public abstract class ServerLevelWeatherCycleMixin {
    @Redirect(
            method = "advanceWeatherCycle()V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/gamerules/GameRules;get(Lnet/minecraft/world/level/gamerules/GameRule;)Ljava/lang/Object;"
            )
    )
    private Object oalgocraft$advanceSharedWeatherOnlyInOverworld(GameRules rules, GameRule<?> rule) {
        ServerLevel self = (ServerLevel) (Object) this;
        if (!ServerLevelWeatherGuard.shouldAdvanceSharedWeather(self.dimension(), rule == GameRules.ADVANCE_WEATHER)) {
            return Boolean.FALSE;
        }
        return rules.get(rule);
    }
}
