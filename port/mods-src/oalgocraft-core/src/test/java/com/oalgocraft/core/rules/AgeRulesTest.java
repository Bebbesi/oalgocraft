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

    @Test
    void compiledPatternIndexMatchesLinearGlobResolutionAcrossRealPackRulesAndInterleavedWildcards() throws Exception {
        // 1. Interleaved wildcard vs concrete namespace priority: wildcard at index 1 must beat concrete at index 2.
        AgeRules interleaved = AgeRules.parse("""
                {
                  "fallback_age": 16,
                  "patterns": [
                    ["create:brass_*", 5],
                    ["*:creative_*", 16],
                    ["create:creative_motor", 8],
                    ["create:*_casing", 4],
                    ["*:*_debug*", 15],
                    ["minecraft:a*b", 3],
                    ["minecraft:exact_item", 2]
                  ],
                  "tags": [ ["#c:first", 6], ["#c:second", 9], ["#c:first", 12] ],
                  "namespaces": { "create": 7, "minecraft": 1 }
                }
                """);
        assertEquals(5, interleaved.resolve("create:brass_ingot", Set.of()).age());
        assertEquals("create:brass_*", interleaved.resolve("create:brass_ingot", Set.of()).rule());
        assertEquals(16, interleaved.resolve("create:creative_motor", Set.of()).age());
        assertEquals("*:creative_*", interleaved.resolve("create:creative_motor", Set.of()).rule());
        assertEquals(4, interleaved.resolve("create:andesite_casing", Set.of()).age());
        assertEquals(15, interleaved.resolve("other:my_debug_tool", Set.of()).age());
        assertEquals(3, interleaved.resolve("minecraft:axxxb", Set.of()).age());
        assertEquals(2, interleaved.resolve("minecraft:exact_item", Set.of()).age());
        // Duplicate tag entry keeps first file-order occurrence (6), and tag order beats Set iteration order.
        assertEquals(6, interleaved.resolve("create:something", List.of("c:second", "c:first")).age());
        assertEquals("c:first", interleaved.resolve("create:something", List.of("c:second", "c:first")).rule());

        // 2. Client parse drops rawJson while server parse retains it.
        String sampleJson = "{\"fallback_age\":3,\"items\":{\"minecraft:stone\":1}}";
        assertEquals(sampleJson, AgeRules.parse(sampleJson, true).rawJson());
        assertEquals("", AgeRules.parse(sampleJson, false).rawJson());
        assertEquals(1, AgeRules.parse(sampleJson, false).resolve("minecraft:stone", Set.of()).age());

        // 3. Differential check against real config/oalgocraft/ages.json (all 394 patterns & 150 tags).
        Path p = Path.of("../../../config/oalgocraft/ages.json");
        if (!Files.exists(p)) p = Path.of("../../config/oalgocraft/ages.json");
        if (!Files.exists(p)) return;
        String json = Files.readString(p);
        AgeRules pack = AgeRules.parse(json);
        var root = com.google.gson.JsonParser.parseString(json).getAsJsonObject();
        var rawPatterns = new java.util.ArrayList<java.util.Map.Entry<String, Integer>>();
        for (var entry : AgeRules.readAgeMap(root.get("patterns"), pack.maxAge(), new java.util.ArrayList<>(), "patterns").entrySet()) {
            rawPatterns.add(java.util.Map.entry(AgeRules.normalizeGlob(entry.getKey()), entry.getValue()));
        }
        var rawItems = AgeRules.readAgeMap(root.get("items"), pack.maxAge(), new java.util.ArrayList<>(), "items");
        var rawExempt = new java.util.HashSet<String>();
        for (var el : root.getAsJsonArray("exempt_items")) {
            if (el.isJsonPrimitive()) rawExempt.add(AgeRules.normalizeId(el.getAsString()));
        }
        var testIds = new java.util.ArrayList<String>(List.of(
                "minecraft:stone", "minecraft:diamond_pickaxe", "minecraft:creative_tab", "create:creative_motor",
                "create:brass_casing", "create:andesite_alloy", "mekanism:digital_miner", "ae2:controller",
                "oalgocraft:singularity_core", "unknown_mod:debug_stick", "unknown_mod:module_creative_flight",
                "unknown_mod:vertical_creative_gearbox", "ad_astra:steel_ingot", "ironfurnaces:diamond_furnace",
                "farmersdelight:rice", "biomesoplenty:rose_quartz_block", "ceramics:clay_bucket"
        ));
        for (var entry : rawPatterns) {
            String concrete = entry.getKey().replace("*", "test").replace("?", "a");
            testIds.add(concrete);
            testIds.add(entry.getKey().replace("*", "").replace("?", "x"));
        }
        int checked = 0;
        for (String id : testIds) {
            String norm = AgeRules.normalizeId(id);
            if (rawExempt.contains(norm) || rawItems.containsKey(norm)) continue;
            int expectedAge = -1;
            String expectedRule = null;
            for (var rp : rawPatterns) {
                if (AgeRules.globMatches(rp.getKey(), norm)) {
                    expectedAge = rp.getValue();
                    expectedRule = rp.getKey();
                    break;
                }
            }
            AgeRules.Resolution actual = pack.resolve(norm, Set.of());
            if (expectedRule != null) {
                assertEquals(AgeRules.Source.PATTERN, actual.source(), "Expected PATTERN for " + norm);
                assertEquals(expectedRule, actual.rule(), "Pattern rule mismatch for " + norm);
                assertEquals(expectedAge, actual.age(), "Pattern age mismatch for " + norm);
            } else {
                assertNotEquals(AgeRules.Source.PATTERN, actual.source(), "Unexpected PATTERN match for " + norm + ": " + actual.rule());
            }
            checked++;
        }
        assertTrue(checked > 300, "Expected >300 differential checks against real ages.json, got " + checked);

        // 4. resolveNormalizedWithTagIndex parity with resolve().
        int tagCount = pack.tagRuleCount();
        assertTrue(tagCount > 0);
        String firstTag = pack.tagRuleId(0);
        AgeRules.Resolution viaTagList = pack.resolve("unmapped_xyz:item_999", List.of(firstTag));
        AgeRules.Resolution viaTagIdx = pack.resolveNormalizedWithTagIndex(
                "unmapped_xyz:item_999", "unmapped_xyz", "item_999", () -> 0);
        assertEquals(viaTagList, viaTagIdx);
        assertEquals(AgeRules.Source.TAG, viaTagIdx.source());
    }
}
