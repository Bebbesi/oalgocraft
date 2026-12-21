package com.oalgocraft.core.rules;

import org.junit.jupiter.api.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.*;

class AgeRulesTest {

    private static final String JSON = """
            {
              "ages": [ {"id":1,"key":"primitive","name":"Primitive Age","color":"#8B5A2B"},
                        {"id":2,"key":"stone","name":"Stone Age","color":"#8E8E8E"},
                        {"id":16,"key":"singularity","name":"Age of Singularity","color":"#FFFFFF"} ],
              "fallback_age": 16,
              "exempt_creative": true,
              "exempt_items": ["ftbquests:book", "minecraft:*_bed"],
              "items": { "minecraft:diamond_pickaxe": 10, "stick": 1 },
              "patterns": [ {"pattern":"minecraft:diamond_*","age":9}, ["minecraft:*_pickaxe", 3], {"glob":"minecraft:diamond_block","age":2} ],
              "tags": { "#c:ingots/steel": 8, "c:ingots": 5 },
              "namespaces": { "minecraft": 1, "create": 8 },
              "dimensions": { "minecraft:overworld": 1, "minecraft:the_nether": 6 }
            }
            """;

    private final AgeRules r = AgeRules.parse(JSON);

    @Test
    void exemptWinsOverEverything() {
        AgeRules.Resolution res = r.resolve("ftbquests:book", Set.of());
        assertEquals(0, res.age());
        assertEquals(AgeRules.Source.EXEMPT, res.source());
        // glob exemption beats the namespace rule
        assertEquals(AgeRules.Source.EXEMPT, r.resolve("minecraft:red_bed", Set.of()).source());
    }

    @Test
    void exactItemBeatsPattern() {
        AgeRules.Resolution res = r.resolve("minecraft:diamond_pickaxe", Set.of("c:tools"));
        assertEquals(10, res.age());
        assertEquals(AgeRules.Source.ITEM, res.source());
        // ids without namespace are normalised to minecraft:
        assertEquals(AgeRules.Source.ITEM, r.resolve("minecraft:stick", Set.of()).source());
        assertEquals(1, r.resolve("stick", Set.of()).age());
    }

    @Test
    void firstMatchingPatternInOrderWins() {
        // diamond_shovel matches "minecraft:diamond_*" first
        assertEquals(9, r.resolve("minecraft:diamond_shovel", Set.of()).age());
        // iron_pickaxe only matches the second pattern
        AgeRules.Resolution res = r.resolve("minecraft:iron_pickaxe", Set.of());
        assertEquals(3, res.age());
        assertEquals(AgeRules.Source.PATTERN, res.source());
        assertEquals("minecraft:*_pickaxe", res.rule());
        // diamond_block also matches the earlier, broader pattern -> 9 (order matters, not specificity)
        assertEquals(9, r.resolve("minecraft:diamond_block", Set.of()).age());
    }

    @Test
    void patternBeatsTag() {
        assertEquals(9, r.resolve("minecraft:diamond_ingot_fake", Set.of("c:ingots")).age());
    }

    @Test
    void tagsInFileOrderBeatNamespace() {
        AgeRules.Resolution res = r.resolve("create:steel_ingot", Set.of("c:ingots", "c:ingots/steel"));
        assertEquals(8, res.age());
        assertEquals(AgeRules.Source.TAG, res.source());
        assertEquals("c:ingots/steel", res.rule());
        assertEquals(5, r.resolve("minecraft:iron_ingot", List.of("c:ingots")).age());
    }

    @Test
    void namespaceThenFallback() {
        AgeRules.Resolution ns = r.resolve("create:cogwheel", Set.of());
        assertEquals(8, ns.age());
        assertEquals(AgeRules.Source.NAMESPACE, ns.source());
        AgeRules.Resolution fb = r.resolve("mekanism:digital_miner", Set.of());
        assertEquals(16, fb.age());
        assertEquals(AgeRules.Source.FALLBACK, fb.source());
    }

    @Test
    void dimensionsUseFallbackWhenUnlisted() {
        assertEquals(6, r.dimensionAge("minecraft:the_nether"));
        assertEquals(1, r.dimensionAge("minecraft:overworld"));
        assertEquals(16, r.dimensionAge("some_mod:unknown_dim"));
    }

    @Test
    void agesAndNames() {
        assertEquals(16, r.maxAge());
        assertEquals("Stone Age", r.ageName(2));
        assertEquals(0x8B5A2B, r.age(1).color());
        assertTrue(r.exemptCreative());
    }

    @Test
    void outOfRangeAgesAreClampedWithWarning() {
        AgeRules x = AgeRules.parse("{\"items\":{\"a:b\":99},\"fallback_age\":3}");
        assertEquals(16, x.resolve("a:b", Set.of()).age());
        assertFalse(x.warnings().isEmpty());
        assertEquals(3, x.resolve("a:c", Set.of()).age());
    }

    @Test
    void invalidJsonThrows() {
        assertThrows(IllegalArgumentException.class, () -> AgeRules.parse("{ not json"));
        assertThrows(IllegalArgumentException.class, () -> AgeRules.parse("[1,2]"));
    }

    @Test
    void globEscapesRegexCharacters() {
        assertTrue(AgeRules.globToRegex("a.b:c+*").matcher("a.b:c+anything").matches());
        assertFalse(AgeRules.globToRegex("a.b:c").matcher("aXb:c").matches());
        assertTrue(AgeRules.globToRegex("mod:item_?").matcher("mod:item_1").matches());
    }

    @Test
    void globMatchesMatchesGlobToRegexAcrossEdgeCasesAndPackPatterns() throws Exception {
        List<String> globs = new java.util.ArrayList<>(List.of(
                "*", "**", "?", "??", "*:*", "minecraft:*_pickaxe", "minecraft:diamond_*",
                "a.b:c+*", "a.b:c", "mod:item_?", "*:*_ingot*", "*:copper_?_block", "exact:id"
        ));
        Path p = Path.of("../../../config/oalgocraft/ages.json");
        if (!Files.exists(p)) p = Path.of("../../config/oalgocraft/ages.json");
        if (Files.exists(p)) {
            var root = com.google.gson.JsonParser.parseString(Files.readString(p)).getAsJsonObject();
            for (String key : List.of("patterns", "exempt_items")) {
                var el = root.get(key);
                if (el != null && el.isJsonObject()) {
                    for (String k : el.getAsJsonObject().keySet()) globs.add(AgeRules.normalizeGlob(k));
                } else if (el != null && el.isJsonArray()) {
                    for (var item : el.getAsJsonArray()) {
                        if (item.isJsonPrimitive()) globs.add(AgeRules.normalizeId(item.getAsString()));
                        else if (item.isJsonObject() && item.getAsJsonObject().has("pattern")) {
                            globs.add(AgeRules.normalizeGlob(item.getAsJsonObject().get("pattern").getAsString()));
                        }
                    }
                }
            }
        }
        List<String> samples = List.of(
                "", "a", "ab", "exact:id", "a.b:c+anything", "aXb:c", "mod:item_1", "mod:item_12",
                "minecraft:diamond_pickaxe", "minecraft:diamond_sword", "minecraft:iron_pickaxe",
                "create:copper_a_block", "create:copper_ab_block", "mekanism:ingot_steel",
                "oalgocraft:singularity_core", "minecraft:red_bed", "ftbquests:book"
        );
        for (String glob : globs) {
            var regex = AgeRules.globToRegex(glob);
            for (String sample : samples) {
                assertEquals(
                        regex.matcher(sample).matches(),
                        AgeRules.globMatches(glob, sample),
                        "Mismatch for glob=" + glob + " sample=" + sample
                );
            }
        }
    }

    @Test
    void globWithoutNamespaceMatchesAnyNamespace() {
        AgeRules x = AgeRules.parse("{\"patterns\":{\"*_hammer\":7, \"steel_*\":6},\"fallback_age\":1}");
        assertEquals(7, x.resolve("anymod:iron_hammer", Set.of()).age());
        assertEquals(6, x.resolve("othermod:steel_plate", Set.of()).age());
    }

    @Test
    void parsesThePackAgesJsonIfPresent() throws Exception {
        Path p = Path.of("../../config/oalgocraft/ages.json");
        if (!Files.exists(p)) return;
        AgeRules pack = AgeRules.parse(Files.readString(p));
        assertEquals(16, pack.maxAge());
        assertEquals(16, pack.ages().size());
        assertEquals(1, pack.dimensionAge("minecraft:overworld"));
    }

    @Test
    void namespaceAgeForSpawnsTreatsUnmappedModsAsAgeOne() {
        assertEquals(8, r.namespaceAge("create"));
        assertEquals(1, r.namespaceAge("minecraft"));
        assertEquals(1, r.namespaceAge("mob_only_mod"));   // fallback_age (16) is for items only
    }

    @Test
    void spawnGateDefaultsOnAndCanBeTurnedOff() {
        assertTrue(r.gateNaturalMonsterSpawns());
        assertFalse(AgeRules.parse("{\"gate_natural_monster_spawns\": false}").gateNaturalMonsterSpawns());
        assertFalse(AgeRules.permissiveDefaults().gateNaturalMonsterSpawns());
    }

    @Test
    void lazyTagSupplierSkippedWhenMatchedBeforeTags() {
        AtomicInteger calls = new AtomicInteger();
        assertEquals(AgeRules.Source.EXEMPT, r.resolve("ftbquests:book", () -> {
            calls.incrementAndGet();
            return Set.of("c:ingots");
        }).source());
        assertEquals(AgeRules.Source.EXEMPT, r.resolve("minecraft:red_bed", () -> {
            calls.incrementAndGet();
            return Set.of("c:ingots");
        }).source());
        assertEquals(AgeRules.Source.ITEM, r.resolve("minecraft:diamond_pickaxe", () -> {
            calls.incrementAndGet();
            return Set.of("c:ingots");
        }).source());
        assertEquals(AgeRules.Source.PATTERN, r.resolve("minecraft:iron_pickaxe", () -> {
            calls.incrementAndGet();
            return Set.of("c:ingots");
        }).source());
        assertEquals(0, calls.get(), "Tag supplier must not be invoked when matched prior to tag stage");

        AgeRules.Resolution tagRes = r.resolve("create:steel_ingot", () -> {
            calls.incrementAndGet();
            return Set.of("c:ingots/steel");
        });
        assertEquals(AgeRules.Source.TAG, tagRes.source());
        assertEquals(1, calls.get());

        AgeRules.Resolution nsRes = r.resolve("create:cogwheel", () -> {
            calls.incrementAndGet();
            return Set.of();
        });
        assertEquals(AgeRules.Source.NAMESPACE, nsRes.source());
        assertEquals(2, calls.get());
    }
}
