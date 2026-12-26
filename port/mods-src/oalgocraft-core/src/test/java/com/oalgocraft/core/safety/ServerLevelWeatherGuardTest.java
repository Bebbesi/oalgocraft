package com.oalgocraft.core.safety;

import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class ServerLevelWeatherGuardTest {
    @Test
    void overworldAdvancesSharedWeather() {
        assertTrue(ServerLevelWeatherGuard.shouldAdvanceSharedWeather(Level.OVERWORLD, true));
        ResourceKey<Level> recreatedOverworld = ResourceKey.create(
                Registries.DIMENSION,
                Identifier.withDefaultNamespace("overworld")
        );
        assertTrue(ServerLevelWeatherGuard.shouldAdvanceSharedWeather(recreatedOverworld, true));
    }

    @Test
    void nonOverworldDimensionsDoNotAdvanceSharedWeather() {
        assertFalse(ServerLevelWeatherGuard.shouldAdvanceSharedWeather(Level.NETHER, true));
        assertFalse(ServerLevelWeatherGuard.shouldAdvanceSharedWeather(Level.END, true));
        ResourceKey<Level> twilight = ResourceKey.create(
                Registries.DIMENSION,
                Identifier.parse("twilightforest:twilight_forest")
        );
        ResourceKey<Level> aether = ResourceKey.create(
                Registries.DIMENSION,
                Identifier.parse("aether:the_aether")
        );
        assertFalse(ServerLevelWeatherGuard.shouldAdvanceSharedWeather(twilight, true));
        assertFalse(ServerLevelWeatherGuard.shouldAdvanceSharedWeather(aether, true));
        assertFalse(ServerLevelWeatherGuard.shouldAdvanceSharedWeather(null, true));
    }

    @Test
    void nonWeatherRulesPassThroughUnchanged() {
        assertTrue(ServerLevelWeatherGuard.shouldAdvanceSharedWeather(Level.NETHER, false));
        assertTrue(ServerLevelWeatherGuard.shouldAdvanceSharedWeather(null, false));
    }
}
