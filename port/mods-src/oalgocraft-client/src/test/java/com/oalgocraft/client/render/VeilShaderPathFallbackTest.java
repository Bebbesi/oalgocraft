package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

import java.util.Set;
import net.minecraft.resources.Identifier;
import org.junit.jupiter.api.Test;

final class VeilShaderPathFallbackTest {
    @Test
    void returnsDirectPathWhenPresent() {
        Identifier direct = Identifier.fromNamespaceAndPath("simulated", "shaders/native/end_sea.vsh");
        assertEquals(direct, VeilShaderPathFallback.resolve(direct, Set.of(direct)::contains));
    }

    @Test
    void fallsBackToShadersPrefixWhenDirectMissing() {
        Identifier bare = Identifier.fromNamespaceAndPath("simulated", "native/end_sea_shadow.vsh");
        Identifier prefixed = Identifier.fromNamespaceAndPath("simulated", "shaders/native/end_sea_shadow.vsh");
        assertEquals(prefixed, VeilShaderPathFallback.resolve(bare, Set.of(prefixed)::contains));
    }

    @Test
    void doesNotDoublePrefixAlreadyPrefixedMissingPath() {
        Identifier prefixed = Identifier.fromNamespaceAndPath("simulated", "shaders/native/missing.vsh");
        Identifier doublePrefixed = Identifier.fromNamespaceAndPath("simulated", "shaders/shaders/native/missing.vsh");
        assertEquals(prefixed, VeilShaderPathFallback.resolve(prefixed, Set.of(doublePrefixed)::contains));
    }

    @Test
    void returnsOriginalWhenFallbackAlsoMissingOrNull() {
        Identifier bare = Identifier.fromNamespaceAndPath("simulated", "native/unknown.vsh");
        assertEquals(bare, VeilShaderPathFallback.resolve(bare, id -> false));
        assertNull(VeilShaderPathFallback.resolve(null, id -> true));
    }
}
