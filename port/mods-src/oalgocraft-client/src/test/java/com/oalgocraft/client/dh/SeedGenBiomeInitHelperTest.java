package com.oalgocraft.client.dh;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.HashSet;
import java.util.Set;
import org.junit.jupiter.api.Test;

class SeedGenBiomeInitHelperTest {

    private record FakeKey(String registry, String id) {}

    @Test
    void matchesDimensionAcceptsResourceKeyIdentifierAndCrossRegistryKey() {
        FakeKey overworld = new FakeKey("minecraft:dimension", "minecraft:overworld");
        FakeKey nether = new FakeKey("minecraft:dimension", "minecraft:the_nether");
        String owId = "minecraft:overworld";

        HashSet<FakeKey> levelKeys = new HashSet<>();
        levelKeys.add(overworld);
        assertTrue(SeedGenBiomeInitHelper.matchesDimension(levelKeys, overworld, owId, k -> k instanceof FakeKey fk ? fk.id() : null));
        assertFalse(SeedGenBiomeInitHelper.matchesDimension(levelKeys, nether, "minecraft:the_nether", k -> k instanceof FakeKey fk ? fk.id() : null));

        HashSet<String> idSet = new HashSet<>();
        idSet.add(owId);
        assertTrue(SeedGenBiomeInitHelper.matchesDimension(idSet, overworld, owId, k -> k instanceof FakeKey fk ? fk.id() : null));

        HashSet<FakeKey> stemSet = new HashSet<>();
        stemSet.add(new FakeKey("minecraft:level_stem", owId));
        assertTrue(SeedGenBiomeInitHelper.matchesDimension(stemSet, overworld, owId, k -> k instanceof FakeKey fk ? fk.id() : null));

        assertFalse(SeedGenBiomeInitHelper.matchesDimension(null, overworld, owId, k -> null));
        assertFalse(SeedGenBiomeInitHelper.matchesDimension(Set.of(), overworld, owId, k -> null));
    }
}
