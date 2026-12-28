package com.oalgocraft.core.util;

import static org.junit.jupiter.api.Assertions.assertEquals;

import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.storage.loot.providers.number.ints.ResolvableInt;
import org.junit.jupiter.api.Test;

class SimulatedBurnTimeGuardTest {
    @Test
    void nullResolvableIntReturnsZero() {
        assertEquals(0, SimulatedBurnTimeGuard.resolveResolvableInt(null, null));
    }

    @Test
    void constantResolvableIntReturnsExactValueWithoutServerLevel() {
        assertEquals(1600, SimulatedBurnTimeGuard.resolveResolvableInt(null, new ResolvableInt.Constant(1600)));
        assertEquals(0, SimulatedBurnTimeGuard.resolveResolvableInt(null, new ResolvableInt.Constant(-10)));
    }

    @Test
    void referenceResolvableIntFallsBackSafelyWithoutServerLevel() {
        var key = ResourceKey.create(Registries.CONTEXT_INT_PROVIDER, Identifier.withDefaultNamespace("coal_burn_time"));
        ResolvableInt reference = ResolvableInt.fromKey(key);
        assertEquals(
                SimulatedBurnTimeGuard.CLIENT_REFERENCE_FALLBACK_TICKS,
                SimulatedBurnTimeGuard.resolveResolvableInt(null, reference));
    }
}
