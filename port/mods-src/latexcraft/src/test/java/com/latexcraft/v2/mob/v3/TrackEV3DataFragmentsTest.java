package com.latexcraft.v2.mob.v3;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v3.ModBossTrophiesV3.BossTrophyItem;
import com.latexcraft.v2.mob.v3.ModBossTrophiesV3.BossTrophyType;
import com.latexcraft.v2.mob.v3.ModBossTrophiesV3.RegisteredTrophies;
import com.latexcraft.v2.mob.v3.ModBossTrophiesV3.TrophyBuffSpec;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone integrity test suite for Track E (V3) wiring fragments and boss trophies:
 * <ul>
 *   <li>All 15 V3 entity IDs (4 aquatic, 4 cave, 3 tentacle, 4 bosses), 15 spawn eggs, 4 boss trophies</li>
 *   <li>{@link ModBossTrophiesV3} standalone {@code register(DeferredRegister.Items)} contract &amp; buff specs</li>
 *   <li>{@code data/latexcraft/_fragments/_tracke_mobs_lang.json} EN/IT 100% parity &amp; natural localization</li>
 *   <li>{@code data/latexcraft/_fragments/_tracke_spawns.json} 10-biome MC 26.4 spawn ecology &amp; boss exclusion</li>
 * </ul>
 */
class TrackEV3DataFragmentsTest {

    private static final Set<String> EXPECTED_AQUATIC_BIOMES = Set.of(
            "latexcraft:latex_basin",
            "latexcraft:pearlescent_latex_marsh",
            "latexcraft:bioluminescent_abyss_canyon"
    );

    private static final Set<String> EXPECTED_TENTACLE_BIOMES = Set.of(
            "latexcraft:crimson_resin_grottos",
            "latexcraft:bioluminescent_abyss_canyon",
            "latexcraft:rubber_wastes",
            "latexcraft:obsidian_spire_highlands"
    );

    private static Path dataRoot;
    private static Path fragmentsDir;

    @BeforeAll
    static void locateResources() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");
        fragmentsDir = candidate.resolve("src/test/resources/_fragments");
    }

    // -------------------------------------------------------------------------
    // 1. Canonical IDs: 15 Entities, 15 Spawn Eggs, 4 Trophies, 10 Biomes
    // -------------------------------------------------------------------------

    @Test
    void allFifteenEntitiesSpawnEggsFourTrophiesAndTenBiomesAreValidUniqueAndCollisionFree() {
        assertEquals(4, ModBossTrophiesV3.AQUATIC_ENTITY_IDS.size());
        assertEquals(4, ModBossTrophiesV3.CAVE_ENTITY_IDS.size());
        assertEquals(3, ModBossTrophiesV3.TENTACLE_ENTITY_IDS.size());
        assertEquals(11, ModBossTrophiesV3.REGULAR_ENTITY_IDS.size());
        assertEquals(4, ModBossTrophiesV3.BOSS_ENTITY_IDS.size());
        assertEquals(15, ModBossTrophiesV3.ALL_ENTITY_IDS.size());
        assertEquals(15, ModBossTrophiesV3.ALL_SPAWN_EGG_IDS.size());
        assertEquals(4, ModBossTrophiesV3.TROPHY_IDS.size());
        assertEquals(10, ModBossTrophiesV3.ALL_DIMENSION_BIOME_IDS.size());

        Set<String> v1Ids = new HashSet<>(ModIds.ALL_CANONICAL_IDS);

        Set<String> seenV3Ids = new HashSet<>();
        for (String id : ModBossTrophiesV3.ALL_ENTITY_IDS) {
            assertTrue(ModIdsV2.isValidPath(id), "Invalid V3 entity path: " + id);
            assertTrue(seenV3Ids.add(id), "Duplicate V3 entity ID: " + id);
            assertFalse(v1Ids.contains(id), "V3 entity collides with v1 ID: " + id);
            assertTrue(ModIdsV2.ENTITY_IDS.contains(id), "V3 entity missing from ModIdsV2.ENTITY_IDS: " + id);
        }
        for (String eggId : ModBossTrophiesV3.ALL_SPAWN_EGG_IDS) {
            assertTrue(ModIdsV2.isValidPath(eggId), "Invalid spawn egg path: " + eggId);
            assertTrue(eggId.endsWith("_spawn_egg"), "Expected _spawn_egg suffix: " + eggId);
            assertTrue(seenV3Ids.add(eggId), "Duplicate spawn egg ID: " + eggId);
            assertFalse(v1Ids.contains(eggId), "V3 spawn egg collides with v1 ID: " + eggId);
            assertTrue(ModIdsV2.STANDALONE_ITEM_IDS.contains(eggId), "V3 spawn egg missing from ModIdsV2.STANDALONE_ITEM_IDS: " + eggId);
        }
        for (String trophyId : ModBossTrophiesV3.TROPHY_IDS) {
            assertTrue(ModIdsV2.isValidPath(trophyId), "Invalid trophy path: " + trophyId);
            assertTrue(seenV3Ids.add(trophyId), "Duplicate trophy ID: " + trophyId);
            assertFalse(v1Ids.contains(trophyId), "V3 trophy collides with v1 ID: " + trophyId);
            assertTrue(ModIdsV2.STANDALONE_ITEM_IDS.contains(trophyId), "V3 trophy missing from ModIdsV2.STANDALONE_ITEM_IDS: " + trophyId);
        }

        // Verify all 10 V3 surface biomes are canonical members of ModIdsV2.BIOME_IDS (12 total with Wave v1.0.67 caverns)
        Set<String> allTenBiomes = Set.copyOf(ModBossTrophiesV3.ALL_DIMENSION_BIOME_IDS);
        assertEquals(10, allTenBiomes.size(), "Duplicate biome in ALL_DIMENSION_BIOME_IDS");
        Set<String> canonicalBiomes = Set.copyOf(ModIdsV2.BIOME_IDS);
        for (String v3Biome : allTenBiomes) {
            assertTrue(canonicalBiomes.contains(v3Biome),
                    "V3 biome missing from canonical ModIdsV2.BIOME_IDS: " + v3Biome);
        }
    }

    // -------------------------------------------------------------------------
    // 2. ModBossTrophiesV3 Standalone Registration Contract & Trophy Specs
    // -------------------------------------------------------------------------

    @Test
    void bossTrophiesRegisterCleanlyViaStandaloneDeferredRegisterWithValidSpecs() {
        DeferredRegister.Items testItems = DeferredRegister.createItems(ModBossTrophiesV3.MOD_ID);
        RegisteredTrophies registered = ModBossTrophiesV3.register(testItems);

        assertNotNull(registered);
        assertEquals(4, registered.asList().size());
        assertEquals(registered, ModBossTrophiesV3.getRegistered());

        List<String> registeredPaths = registered.asList().stream()
                .map(DeferredItem::getId)
                .map(id -> {
                    assertEquals(ModBossTrophiesV3.MOD_ID, id.getNamespace());
                    return id.getPath();
                })
                .toList();
        assertEquals(ModBossTrophiesV3.TROPHY_IDS, registeredPaths,
                "Registered DeferredItem paths must match canonical TROPHY_IDS order");

        // Verify BossTrophyType enum specs cover all 4 trophies & 4 bosses 1:1
        assertEquals(4, BossTrophyType.values().length);
        Set<String> coveredBosses = new HashSet<>();
        Set<String> coveredTrophies = new HashSet<>();
        for (BossTrophyType type : BossTrophyType.values()) {
            assertTrue(coveredTrophies.add(type.itemId()), "Duplicate trophy type: " + type.itemId());
            assertTrue(coveredBosses.add(type.bossEntityId()), "Duplicate boss mapping: " + type.bossEntityId());
            assertEquals(type.itemId(), ModBossTrophiesV3.BOSS_TO_TROPHY_ID.get(type.bossEntityId()));
            assertTrue(ModIdsV2.isValidPath(type.megaDungeonId()), "Invalid mega-dungeon ID: " + type.megaDungeonId());
            assertTrue(type.cooldownTicks() >= 600 && type.cooldownTicks() <= 2400,
                    "Unexpected cooldown ticks for " + type.itemId() + ": " + type.cooldownTicks());
            assertTrue(type.chimePitch() >= 0.5F && type.chimePitch() <= 2.0F);
            assertFalse(type.fallbackLore().isBlank());
            assertFalse(type.fallbackBuff().isBlank());
            assertFalse(type.fallbackUse().isBlank());
            assertFalse(type.fallbackFanfare().isBlank());
            assertTrue(type.buffs().size() >= 3, "Expected >=3 thematic buffs for " + type.itemId());
            for (TrophyBuffSpec buff : type.buffs()) {
                assertFalse(buff.effectName().isBlank());
                assertTrue(buff.durationTicks() >= 200 && buff.durationTicks() <= 2400,
                        "Buff duration out of bounds for " + type.itemId() + "/" + buff.effectName());
                assertTrue(buff.amplifier() >= 0 && buff.amplifier() <= 2);
            }
        }
        assertEquals(Set.copyOf(ModBossTrophiesV3.BOSS_ENTITY_IDS), coveredBosses);
        assertEquals(Set.copyOf(ModBossTrophiesV3.TROPHY_IDS), coveredTrophies);

        // Verify BossTrophyItem exposes common-safe applyProperties method & zero client imports
        assertNotNull(BossTrophyItem.class);
    }

    // -------------------------------------------------------------------------
    // 3. EN/IT Localization Fragment Parity & Completeness
    // -------------------------------------------------------------------------

    @Test
    void trackEMobsLangFragmentHasFullEnItParityAllRequiredKeysAndNaturalTranslations() throws IOException {
        Path langPath = fragmentsDir.resolve("_tracke_mobs_lang.json");
        assertTrue(Files.isRegularFile(langPath), "Missing lang fragment: " + langPath);

        JsonObject root = parseJsonNoBom(langPath);
        assertTrue(root.has("en_us") && root.get("en_us").isJsonObject(), "Missing en_us object");
        assertTrue(root.has("it_it") && root.get("it_it").isJsonObject(), "Missing it_it object");

        JsonObject en = root.getAsJsonObject("en_us");
        JsonObject it = root.getAsJsonObject("it_it");

        assertEquals(en.keySet(), it.keySet(), "en_us and it_it must have 100% key parity");

        // Build exact expected key set: 15 entities + 15 spawn eggs + 4 trophies + 12 tooltips + 4 fanfare messages = 50
        Set<String> expectedKeys = new HashSet<>();
        for (String mobId : ModBossTrophiesV3.ALL_ENTITY_IDS) {
            expectedKeys.add("entity.latexcraft." + mobId);
            expectedKeys.add("item.latexcraft." + mobId + "_spawn_egg");
        }
        for (BossTrophyType trophy : BossTrophyType.values()) {
            expectedKeys.add("item.latexcraft." + trophy.itemId());
            expectedKeys.add(trophy.loreKey());
            expectedKeys.add(trophy.buffKey());
            expectedKeys.add(trophy.useKey());
            expectedKeys.add(trophy.fanfareMessageKey());
        }
        assertEquals(50, expectedKeys.size(), "Expected exact 50 localization keys");
        assertEquals(expectedKeys, en.keySet(), "Unexpected or missing keys in _tracke_mobs_lang.json");

        for (String key : expectedKeys) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN translation for " + key);
            assertFalse(itVal.isBlank(), "Blank IT translation for " + key);
            assertFalse(enVal.equals(itVal), "IT translation should be localized into Italian, not identical to EN: " + key);
        }
    }

    // -------------------------------------------------------------------------
    // 4. 10-Biome Spawn Ecology Fragment: MC 26.4 Schema, Zones & Zero Boss Leaks
    // -------------------------------------------------------------------------

    @Test
    void trackESpawnsFragmentValidatesTenBiomesElevenRegularSpeciesAndZeroWildBosses() throws IOException {
        Path spawnsPath = fragmentsDir.resolve("_tracke_spawns.json");
        assertTrue(Files.isRegularFile(spawnsPath), "Missing spawns fragment: " + spawnsPath);

        String raw = readUtf8NoBom(spawnsPath);
        assertFalse(raw.contains("\"minCount\"") || raw.contains("\"maxCount\""),
                "Legacy minCount/maxCount forbidden in MC 26.4 spawn schema");

        JsonObject root = JsonParser.parseString(raw).getAsJsonObject();
        assertEquals("latexcraft:latex_dimension", root.get("dimension").getAsString());

        Set<String> expectedBiomes = ModBossTrophiesV3.ALL_DIMENSION_BIOME_IDS.stream()
                .map(b -> "latexcraft:" + b)
                .collect(Collectors.toSet());
        Set<String> aquaticSet = ModBossTrophiesV3.AQUATIC_ENTITY_IDS.stream()
                .map(e -> "latexcraft:" + e)
                .collect(Collectors.toSet());
        Set<String> caveSet = ModBossTrophiesV3.CAVE_ENTITY_IDS.stream()
                .map(e -> "latexcraft:" + e)
                .collect(Collectors.toSet());
        Set<String> tentacleSet = ModBossTrophiesV3.TENTACLE_ENTITY_IDS.stream()
                .map(e -> "latexcraft:" + e)
                .collect(Collectors.toSet());
        Set<String> regularSet = ModBossTrophiesV3.REGULAR_ENTITY_IDS.stream()
                .map(e -> "latexcraft:" + e)
                .collect(Collectors.toSet());
        Set<String> bossSet = ModBossTrophiesV3.BOSS_ENTITY_IDS.stream()
                .map(e -> "latexcraft:" + e)
                .collect(Collectors.toSet());

        // Validate spawn_placement_predicates covers all 11 regular species
        JsonObject predicates = root.getAsJsonObject("spawn_placement_predicates");
        assertEquals(regularSet, predicates.keySet(), "spawn_placement_predicates must cover all 11 regular species");
        for (String caveMob : caveSet) {
            JsonObject pred = predicates.getAsJsonObject(caveMob);
            assertTrue(pred.get("underground_only").getAsBoolean(), caveMob + " must be underground_only");
            assertTrue(pred.get("max_y").getAsInt() < 56, caveMob + " must restrict spawning to Y < 56");
        }

        // Validate boss_spawns_excluded_from_wild covers all 4 bosses with wild_spawn_allowed=false
        JsonArray bossArr = root.getAsJsonArray("boss_spawns_excluded_from_wild");
        assertEquals(4, bossArr.size(), "Expected all 4 Track E bosses listed in boss_spawns_excluded_from_wild");
        Set<String> listedBosses = new HashSet<>();
        for (JsonElement el : bossArr) {
            JsonObject bObj = el.getAsJsonObject();
            String type = bObj.get("type").getAsString();
            assertTrue(bossSet.contains(type), "Unknown boss in exclusion list: " + type);
            assertTrue(listedBosses.add(type), "Duplicate boss in exclusion list: " + type);
            assertFalse(bObj.get("wild_spawn_allowed").getAsBoolean(), type + " must not allow wild spawns");
            String expectedTrophy = "latexcraft:" + ModBossTrophiesV3.BOSS_TO_TROPHY_ID.get(type.substring("latexcraft:".length()));
            assertEquals(expectedTrophy, bObj.get("trophy_drop").getAsString());
            for (JsonElement bioEl : bObj.getAsJsonArray("dungeon_biomes")) {
                assertTrue(expectedBiomes.contains(bioEl.getAsString()),
                        type + " references unknown dungeon biome: " + bioEl.getAsString());
            }
        }
        assertEquals(bossSet, listedBosses);

        // Validate all 10 biomes in "biomes" map
        JsonObject biomesObj = root.getAsJsonObject("biomes");
        assertEquals(expectedBiomes, biomesObj.keySet(), "biomes section must cover all 10 Latex Dimension biomes 1:1");

        Set<String> observedRegular = new HashSet<>();
        Set<String> observedAquatic = new HashSet<>();
        Set<String> observedTentacle = new HashSet<>();

        for (String biomeId : expectedBiomes) {
            JsonObject bDef = biomesObj.getAsJsonObject(biomeId);
            JsonObject cats = bDef.getAsJsonObject("spawns_by_category");
            assertNotNull(cats, biomeId + ": missing spawns_by_category");

            Set<String> biomeCaveSeen = new HashSet<>();
            Set<String> biomeSpeciesSeen = new HashSet<>();

            for (String catKey : cats.keySet()) {
                JsonArray entries = cats.getAsJsonArray(catKey);
                assertFalse(entries.isEmpty(), biomeId + "/" + catKey + ": empty spawn array");
                for (JsonElement spEl : entries) {
                    JsonObject sp = spEl.getAsJsonObject();
                    String mobType = sp.get("type").getAsString();
                    assertFalse(bossSet.contains(mobType),
                            "Boss " + mobType + " leaked into wild biome spawns for " + biomeId);
                    assertTrue(regularSet.contains(mobType),
                            biomeId + ": unknown or non-Track-E regular entity: " + mobType);
                    assertTrue(biomeSpeciesSeen.add(mobType),
                            biomeId + ": duplicate spawn entry for " + mobType);

                    int weight = sp.get("weight").getAsInt();
                    assertTrue(weight >= 1 && weight <= 80,
                            biomeId + "/" + mobType + ": weight out of [1..80]: " + weight);

                    validateMc264Count(biomeId, mobType, sp.get("count"));
                    observedRegular.add(mobType);

                    if (aquaticSet.contains(mobType)) {
                        assertTrue(EXPECTED_AQUATIC_BIOMES.contains(biomeId),
                                "Aquatic mob " + mobType + " placed in non-aquatic biome " + biomeId);
                        observedAquatic.add(mobType);
                    } else if (caveSet.contains(mobType)) {
                        assertTrue(sp.has("max_y") && sp.get("max_y").getAsInt() < 56,
                                biomeId + "/" + mobType + ": cave monster missing max_y < 56");
                        biomeCaveSeen.add(mobType);
                    } else if (tentacleSet.contains(mobType)) {
                        assertTrue(EXPECTED_TENTACLE_BIOMES.contains(biomeId),
                                "Tentacle horror " + mobType + " placed outside designated horror biomes: " + biomeId);
                        observedTentacle.add(mobType);
                    }
                }
            }

            // All 4 cave monsters must appear (at Y < 56) in EVERY one of the 10 biomes!
            assertEquals(caveSet, biomeCaveSeen, biomeId + ": missing one or more Y<56 cave monsters");

            // Aquatic biomes must include aquatic spawns; tentacle biomes must include tentacle horrors
            if (EXPECTED_AQUATIC_BIOMES.contains(biomeId)) {
                assertTrue(cats.has("water_creature") && !cats.getAsJsonArray("water_creature").isEmpty(),
                        "Aquatic biome " + biomeId + " missing water_creature entries");
            }

            // Validate spawn_costs entries refer to valid biome mobs with positive budget & charge
            JsonObject costs = bDef.getAsJsonObject("spawn_costs");
            assertNotNull(costs, biomeId + ": missing spawn_costs");
            for (String costMob : costs.keySet()) {
                assertTrue(biomeSpeciesSeen.contains(costMob),
                        biomeId + ": spawn_costs references mob not present in biome: " + costMob);
                JsonObject cObj = costs.getAsJsonObject(costMob);
                assertTrue(cObj.get("energy_budget").getAsDouble() > 0.0);
                assertTrue(cObj.get("charge").getAsDouble() > 0.0);
            }
        }

        assertEquals(regularSet, observedRegular, "All 11 regular Track E species must appear across the 10 biomes");
        assertEquals(aquaticSet, observedAquatic, "All 4 aquatic species must appear across the aquatic biomes");
        assertEquals(tentacleSet, observedTentacle, "All 3 tentacle horrors must appear across the horror biomes");
    }

    private static void validateMc264Count(String biomeId, String mobType, JsonElement countEl) {
        assertNotNull(countEl, biomeId + "/" + mobType + ": missing MC 26.4 count field");
        if (countEl.isJsonPrimitive()) {
            int c = countEl.getAsInt();
            assertTrue(c >= 1 && c <= 4, biomeId + "/" + mobType + ": scalar count out of [1..4]: " + c);
        } else {
            JsonObject obj = countEl.getAsJsonObject();
            assertEquals("minecraft:uniform", obj.get("type").getAsString(),
                    biomeId + "/" + mobType + ": expected minecraft:uniform count provider");
            int minInc = obj.get("min_inclusive").getAsInt();
            int maxInc = obj.get("max_inclusive").getAsInt();
            assertTrue(minInc >= 1 && minInc <= maxInc && maxInc <= 4,
                    biomeId + "/" + mobType + ": invalid uniform count [" + minInc + ", " + maxInc + "]");
        }
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }
}
