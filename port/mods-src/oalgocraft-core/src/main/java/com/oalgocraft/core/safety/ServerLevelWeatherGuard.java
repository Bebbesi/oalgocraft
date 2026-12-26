package com.oalgocraft.core.safety;

import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;

/**
 * Pure guard for {@link com.oalgocraft.core.mixin.ServerLevelWeatherCycleMixin}.
 *
 * <p>In Minecraft 26.4, {@link net.minecraft.world.level.saveddata.WeatherData} is a single
 * server-wide singleton shared by all dimensions via {@code MinecraftServer#getWeatherData()}.
 * However, {@code ServerLevel#advanceWeatherCycle()} decrements the shared weather timers in
 * every dimension where {@code canHaveWeather()} is {@code true} ({@code hasSkyLight && !hasCeiling && != END}).
 * On a modded server with 24 skylight dimensions, this accelerates {@code rain_time},
 * {@code thunder_time}, and {@code clear_weather_time} by 24x.
 *
 * <p>Only {@link Level#OVERWORLD} should advance the shared weather timers; all other dimensions
 * still interpolate their local {@code rainLevel}/{@code thunderLevel} and broadcast weather
 * packets from the shared {@code WeatherData}.
 */
public final class ServerLevelWeatherGuard {
    private ServerLevelWeatherGuard() {
    }

    public static boolean shouldAdvanceSharedWeather(
            ResourceKey<Level> dimension,
            boolean isAdvanceWeatherRule
    ) {
        if (!isAdvanceWeatherRule) {
            return true;
        }
        return Level.OVERWORLD.equals(dimension);
    }
}
