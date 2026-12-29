package com.oalgocraft.core.rules;

import org.junit.jupiter.api.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.*;

class StructureRulesTest {

    private static final String JSON = """
            {
              "ages": [ {"id":1}, {"id":2}, {"id":6}, {"id":16} ],
              "namespaces": { "minecraft": 1 },
              "structures": {
                "fallback_age": 1,
                "ids": { "minecraft:ancient_city": 11, "mansion": 2 },
                "patterns": [ {"pattern": "repurposed_structures:ancient_city_*", "age": 11},
                              {"pattern": "*:*pirate*", "age": 6} ],
                "tags": { "#minecraft:village": 1, "c:dungeons": 4 },
                "namespaces": { "dungeons_arise_seven_seas": 6, "minecraft": 1, "cataclysm": 15 }
              }
            }
            """;

    private final StructureRules r = AgeRules.parse(JSON).structures();

    @Test
    void resolutionOrder() {
        AgeRules.Resolution exact = r.resolve("minecraft:ancient_city", Set.of());
        assertEquals(11, exact.age());
        assertEquals(AgeRules.Source.ID, exact.source());
        assertEquals("ids", exact.describe());
        assertEquals(2, r.age("minecraft:mansion", Set.of()));                         // id without namespace normalised
        assertEquals(11, r.age("repurposed_structures:ancient_city_ocean", Set.of())); // pattern
        assertEquals(6, r.age("aquamirae:pirate_ship", Set.of()));                     // second pattern, any namespace
        AgeRules.Resolution tag = r.resolve("trek:dungeon", Set.of("c:dungeons"));
        assertEquals(4, tag.age());
        assertEquals(AgeRules.Source.TAG, tag.source());
        assertEquals(6, r.age("dungeons_arise_seven_seas:victory_frigate", Set.of())); // namespace
        AgeRules.Resolution fb = r.resolve("unknownmod:hut", Set.of());
        assertEquals(1, fb.age());
        assertEquals(AgeRules.Source.FALLBACK, fb.source());
    }

    @Test
    void agesAreClampedToTheHighestAge() {
        assertEquals(15, r.age("cataclysm:burning_arena", Set.of()));   // 15 <= 16 kept
        assertEquals(15, r.highestAge());
    }

    @Test
    void flagsDefaultOnAndCanBeSwitchedOff() {
        assertTrue(r.enabled() && r.blockEntry() && r.blockLocate() && r.blockInteraction());
        StructureRules off = AgeRules.parse("""
                {"structures": {"enabled": false, "namespaces": {"cataclysm": 15}}}""").structures();
        assertFalse(off.enabled() || off.blockEntry() || off.blockLocate() || off.blockInteraction());
        assertEquals(0, off.highestAge());
        StructureRules noEntry = AgeRules.parse("""
                {"structures": {"block_entry": false, "namespaces": {"cataclysm": 15}}}""").structures();
        assertFalse(noEntry.blockEntry());
        assertTrue(noEntry.blockLocate());
    }

    @Test
    void missingSectionGatesNothing() {
        StructureRules none = AgeRules.parse("{}").structures();
        assertFalse(none.enabled());
        assertEquals(0, none.highestAge());
        assertEquals(1, none.age("cataclysm:burning_arena", List.of()));
    }

    /** The shipped config: the anchors the Age bosses and the pirate example depend on. */
    @Test
    void shippedConfigKeepsBossStructuresReachable() throws Exception {
        Path p = Path.of("..", "..", "config", "oalgocraft", "ages.json");
        if (!Files.isRegularFile(p)) return; // module built outside the pack
        StructureRules s = AgeRules.parse(Files.readString(p)).structures();
        assertTrue(s.enabled());
        assertTrue(s.age("dungeons_arise_seven_seas:victory_frigate", Set.of()) > 2, "pirate ships must not be open in the Stone Age");
        assertTrue(s.age("block_factorys_bosses:yeti_hideout", Set.of()) <= 4);
        assertTrue(s.age("mowziesmobs:frostmaw_spawn", Set.of()) <= 5);
        assertTrue(s.age("mowziesmobs:wrought_chamber", Set.of()) <= 8);
        assertTrue(s.age("legendary_monsters:mossy_temple", Set.of()) <= 9);
        assertTrue(s.age("minecraft:stronghold", Set.of()) <= 10);
        assertTrue(s.age("minecraft:ancient_city", Set.of()) <= 11);
        assertTrue(s.age("bosses_of_mass_destruction:lich_tower", Set.of()) <= 13);
        assertTrue(s.age("cataclysm:burning_arena", Set.of()) <= 15);
    }

    @Test
    void structureGateClearCacheIsSynchronized() throws Exception {
        var method = StructureGate.class.getDeclaredMethod("clearCache");
        assertTrue(java.lang.reflect.Modifier.isSynchronized(method.getModifiers()),
                "StructureGate.clearCache must synchronize on StructureGate.class to avoid racing resolve()");
    }

    @Test
    void lazyTagSupplierSkippedWhenMatchedByIdOrPattern() {
        java.util.concurrent.atomic.AtomicInteger calls = new java.util.concurrent.atomic.AtomicInteger();
        assertEquals(AgeRules.Source.ID, r.resolve("minecraft:ancient_city", () -> {
            calls.incrementAndGet();
            return Set.of("c:dungeons");
        }).source());
        assertEquals(AgeRules.Source.PATTERN, r.resolve("aquamirae:pirate_ship", () -> {
            calls.incrementAndGet();
            return Set.of("c:dungeons");
        }).source());
        assertEquals(0, calls.get(), "Tag supplier must not be invoked when exact id or pattern matches");

        AgeRules.Resolution tagRes = r.resolve("trek:dungeon", () -> {
            calls.incrementAndGet();
            return Set.of("c:dungeons");
        });
        assertEquals(AgeRules.Source.TAG, tagRes.source());
        assertEquals(1, calls.get());
    }
}
