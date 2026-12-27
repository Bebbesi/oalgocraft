package com.techoptimizer.config;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Arrays;
import java.util.Set;
import org.junit.jupiter.api.Test;

class ConfigManagerTest {

    @Test
    void normalizeListAndMatchAreCaseInsensitiveAndTrimmed() {
        Set<String> normalized = ConfigManager.normalizeList(
            Arrays.asList(" Create:Cogwheel ", "MEKANISM", null, "   ", "minecraft:Beacon")
        );

        assertEquals(Set.of("create:cogwheel", "mekanism", "minecraft:beacon"), normalized);
        assertTrue(ConfigManager.matchesNormalized(normalized, "create:cogwheel"));
        assertTrue(ConfigManager.matchesNormalized(normalized, "CREATE:COGWHEEL"));
        assertTrue(ConfigManager.matchesNormalized(normalized, " Mekanism "));
        assertFalse(ConfigManager.matchesNormalized(normalized, null));
        assertFalse(ConfigManager.matchesNormalized(normalized, "   "));
        assertFalse(ConfigManager.matchesNormalized(normalized, "ae2:drive"));
    }
}
