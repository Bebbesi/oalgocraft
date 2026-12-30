package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java verification suite for all 7 V10 Definitive MC 26.4 Advancements under
 * {@code data/latexcraft/advancement/v67/} (completing 100/100 total advancements)
 * and their bilingual EN/IT localization fragment {@code src/test/resources/_fragments/_v67_adv_v10_lang.json}.
 */
class TrackV67AdvancementsV10Test {

    private static final List<String> EXPECTED_V67_ADVANCEMENTS = List.of(
            "discover_geode_basilica",
            "discover_sovereign_colosseum",
            "enter_geode_caverns",
            "enter_magma_abyss",
            "explore_140_monuments_legend",
            "master_of_the_latex_realm",
            "visit_all_12_latex_biomes"
    );

    private static final Map<String, String> EXPECTED_V67_PARENTS = Map.of(
            "enter_geode_caverns", "v2/p5_deep_cavern_descent",
            "enter_magma_abyss", "v2/p5_deep_cavern_descent",
            "visit_all_12_latex_biomes", "v2/visit_all_latex_biomes",
            "discover_geode_basilica", "v67/enter_geode_caverns",
            "discover_sovereign_colosseum", "v3/mega_dungeon_delver",
            "explore_140_monuments_legend", "v5/grand_explorer_76",
            "master_of_the_latex_realm", "v66/supreme_pantheon_10"
    );

    private static final Set<String> ALL_12_BIOME_IDS = Set.of(
            "velvet_rubber_forest",
            "latex_basin",
            "rubber_wastes",
            "crimson_resin_grottos",
            "metallic_canopy_glades",
            "containment_citadel_grounds",
            "bioluminescent_abyss_canyon",
            "obsidian_spire_highlands",
            "amethyst_crystal_savanna",
            "pearlescent_latex_marsh",
            "bioluminescent_geode_caverns",
            "obsidian_magma_abyss"
    );

    private static final Set<String> ALL_10_BOSS_TROPHY_IDS = Set.of(
            "sovereign_abyssal_crown",
            "broodmother_crystal_heart",
            "architect_prime_core",
            "crimson_seraph_halo",
            "empress_obsidian_diadem",
            "colossus_vulcan_heart",
            "behemoth_abyssal_fang",
            "matriarch_prismatic_crown",
            "archon_eclipse_halo",
            "hydra_velvet_crown"
    );

    private static final Map<String, String> SOVEREIGN_ARMOR_SLOTS = Map.of(
            "head", "sovereign_abyssal_helmet",
            "chest", "sovereign_abyssal_chestplate",
            "legs", "sovereign_abyssal_leggings",
            "feet", "sovereign_abyssal_boots"
    );

    private static final Set<String> V67_MEGA_STRUCTURES = Set.of(
            "mega_bioluminescent_geode_basilica",
            "mega_obsidian_sovereign_colosseum"
    );

    private static final Set<String> V67_DEEP_CAVERN_WONDERS = Set.of(
            "cave_bioluminescent_mushroom_sanctum",
            "cave_magma_abyss_forge_bridge",
            "cave_obsidian_geode_vault",
            "cave_subterranean_waterfall_shrine",
            "cave_crystal_organ_cloister",
            "cave_abyssal_bathhouse_oasis"
    );

    private static final Set<String> V67_SURFACE_SKY_WONDERS = Set.of(
            "velvet_royal_stables_pavilion",
            "abyssal_manta_harbor_pier",
            "obsidian_sky_citadel_gate",
            "amethyst_crystal_botanical_dome",
            "crimson_obsidian_bathhouse",
            "pearlescent_grand_pagoda_bridge",
            "citadel_pantheon_hall_of_heroes"
    );

    private static final Set<String> V67_NEW_DECOR_IDS = Set.of(
            "obsidian_rose_chandelier_grand",
            "obsidian_trophy_display_shelf",
            "chrome_hologram_globe"
    );

    private static final Set<String> VALID_FRAMES = Set.of("task", "goal", "challenge");

    /** Exact subset of triggers allowed by LatexAdvancementsAndAudioTest.VALID_TRIGGERS. */
    private static final Set<String> VALID_TRIGGERS = Set.of(
            "minecraft:location",
            "minecraft:player_killed_entity",
            "minecraft:player_hurt_entity",
            "minecraft:inventory_changed",
            "minecraft:placed_block",
            "minecraft:changed_dimension",
            "minecraft:effects_changed",
            "minecraft:tick",
            "minecraft:impossible"
    );

    private static final Pattern FORMAT_SPEC_PATTERN =
            Pattern.compile("%(?:\\d+\\$)?[-#+ 0,(]*(?:\\d+)?(?:\\.\\d+)?[a-zA-Z%]");

    private static final Pattern ENGLISH_STOPWORD_PATTERN = Pattern.compile(
            "\\b(the|with|from|into|when|your|that|through|right-click|left-click|crafted|wearing|"
                    + "summoned|defeat|discover|visit|predators|structures|biomes|holding|sneak|antigaz)\\b",
            Pattern.CASE_INSENSITIVE
    );

    private static Path moduleRoot;
    private static Path dataRoot;
    private static Path advRoot;
    private static Path v67AdvDir;
    private static Path langFragmentPath;

    @BeforeAll
    static void locateResources() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        moduleRoot = candidate;
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
        advRoot = dataRoot.resolve("advancement");
        v67AdvDir = advRoot.resolve("v67");
        langFragmentPath = moduleRoot.resolve("src/test/resources/_fragments/_v67_adv_v10_lang.json");
    }

    @Test
    void all7V67AdvancementsExistReaching100TotalWithZeroBomValidDisplayAndAcyclicParentChain() throws IOException {
        assertTrue(Files.isDirectory(v67AdvDir), "Missing v67 advancement directory: " + v67AdvDir);
        List<Path> v67Files;
        try (Stream<Path> walk = Files.walk(v67AdvDir)) {
            v67Files = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }

        List<String> actualNames = v67Files.stream()
                .map(p -> stripJson(v67AdvDir.relativize(p).toString().replace('\\', '/')))
                .toList();
        assertEquals(EXPECTED_V67_ADVANCEMENTS, actualNames,
                "Expected exact 7 V10 Definitive advancements under data/latexcraft/advancement/v67/");

        Map<String, String> parentOf = new HashMap<>();
        Set<String> allAdvIds = new HashSet<>();
        try (Stream<Path> walk = Files.walk(advRoot)) {
            for (Path p : walk.filter(f -> Files.isRegularFile(f) && f.toString().endsWith(".json")).toList()) {
                String stem = stripJson(advRoot.relativize(p).toString().replace('\\', '/'));
                allAdvIds.add(stem);
                JsonObject obj = parseNoBom(p);
                if (obj.has("parent")) {
                    String parent = obj.get("parent").getAsString();
                    assertTrue(parent.startsWith("latexcraft:"),
                            "Unexpected parent namespace in " + stem + ": " + parent);
                    parentOf.put(stem, parent.substring("latexcraft:".length()));
                }
            }
        }
        assertTrue(allAdvIds.size() >= 100,
                "Expected >= 100 total LatexCraft advancements (93 + 7 V10), found " + allAdvIds.size());

        Set<String> validItems = allValidContractItemIds();
        for (Path p : v67Files) {
            String name = stripJson(p.getFileName().toString());
            String fullStem = "v67/" + name;
            JsonObject adv = parseNoBom(p);

            assertTrue(adv.has("display") && adv.get("display").isJsonObject(), "Missing display in " + fullStem);
            JsonObject display = adv.getAsJsonObject("display");
            JsonObject icon = display.getAsJsonObject("icon");
            assertNotNull(icon, "Missing display.icon in " + fullStem);
            String iconId = icon.get("id").getAsString();
            assertTrue(iconId.startsWith("latexcraft:"), "Icon must be latexcraft:* in " + fullStem + ", got " + iconId);
            String iconPath = iconId.substring("latexcraft:".length());
            assertTrue(ModIdsV2.isValidPath(iconPath) && validItems.contains(iconPath),
                    "Unknown or invalid icon item ID in " + fullStem + ": " + iconId);

            String frame = display.get("frame").getAsString();
            assertTrue(VALID_FRAMES.contains(frame), "Invalid display.frame '" + frame + "' in " + fullStem);

            String titleKey = display.getAsJsonObject("title").get("translate").getAsString();
            String descKey = display.getAsJsonObject("description").get("translate").getAsString();
            assertEquals("advancement.latexcraft." + name + ".title", titleKey);
            assertEquals("advancement.latexcraft." + name + ".description", descKey);

            assertEquals(EXPECTED_V67_PARENTS.get(name), parentOf.get(fullStem),
                    "Unexpected parent for " + fullStem);
            Set<String> visited = new HashSet<>();
            String cur = fullStem;
            while (cur != null) {
                assertTrue(visited.add(cur), "Cycle in advancement parent chain at " + cur);
                assertTrue(allAdvIds.contains(cur), "Broken advancement parent reference: " + cur);
                cur = parentOf.get(cur);
            }
            assertTrue(visited.contains("root"),
                    "Parent chain for " + fullStem + " must terminate at latexcraft:root, got " + visited);

            assertTrue(adv.has("rewards") && adv.getAsJsonObject("rewards").get("experience").getAsInt() > 0,
                    "Expected positive experience reward in " + fullStem);
        }
    }

    @Test
    void all7V67AdvancementsHaveValidMc264TriggersPredicatesRequirementsAndContractRefs() throws IOException {
        Set<String> validItems = allValidContractItemIds();
        Set<String> validBiomes = allValidContractBiomeIds();
        Set<String> validStructures = allValidContractStructureIds();

        for (String name : EXPECTED_V67_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v67AdvDir.resolve(name + ".json"));
            assertTrue(adv.has("criteria") && adv.get("criteria").isJsonObject(), "Missing criteria in " + name);
            JsonObject criteria = adv.getAsJsonObject("criteria");
            assertFalse(criteria.isEmpty(), "Empty criteria in " + name);

            for (Map.Entry<String, JsonElement> entry : criteria.entrySet()) {
                String critKey = entry.getKey();
                JsonObject critObj = entry.getValue().getAsJsonObject();
                String trigger = critObj.get("trigger").getAsString();
                assertTrue(VALID_TRIGGERS.contains(trigger),
                        "Unsupported trigger '" + trigger + "' in " + name + "/" + critKey);
                JsonObject cond = critObj.getAsJsonObject("conditions");
                assertNotNull(cond, "Missing conditions in " + name + "/" + critKey);

                switch (trigger) {
                    case "minecraft:inventory_changed" -> {
                        JsonArray itemsArr = cond.getAsJsonArray("items");
                        assertFalse(itemsArr.isEmpty(), "Empty items array in " + name + "/" + critKey);
                        for (JsonElement itemPredEl : itemsArr) {
                            for (String itemId : extractPredicateItems(itemPredEl.getAsJsonObject().get("items"))) {
                                assertTrue(itemId.startsWith("latexcraft:"));
                                String path = itemId.substring("latexcraft:".length());
                                assertTrue(ModIdsV2.isValidPath(path) && validItems.contains(path),
                                        "Unknown item ID '" + itemId + "' in " + name + "/" + critKey);
                            }
                        }
                    }
                    case "minecraft:location" -> {
                        JsonObject player = cond.getAsJsonObject("player");
                        assertEquals("minecraft:entity_properties", player.get("type").getAsString());
                        assertEquals("this", player.get("entity").getAsString());
                        JsonObject pred = player.getAsJsonObject("predicate");
                        assertTrue(pred.has("minecraft:location") || pred.has("minecraft:equipment"),
                                "Missing minecraft:location or minecraft:equipment in " + name + "/" + critKey);
                        if (pred.has("minecraft:location")) {
                            JsonObject loc = pred.getAsJsonObject("minecraft:location");
                            if (loc.has("biomes")) {
                                String biomeId = loc.get("biomes").getAsString();
                                assertTrue(biomeId.startsWith("latexcraft:"));
                                String biomePath = biomeId.substring("latexcraft:".length());
                                assertTrue(ModIdsV2.isValidPath(biomePath) && validBiomes.contains(biomePath),
                                        "Unknown biome ID '" + biomeId + "' in " + name);
                            }
                            if (loc.has("structures")) {
                                String structId = loc.get("structures").getAsString();
                                assertTrue(structId.startsWith("latexcraft:"));
                                String structPath = structId.substring("latexcraft:".length());
                                assertTrue(ModIdsV2.isValidPath(structPath) && validStructures.contains(structPath),
                                        "Unknown structure ID '" + structId + "' in " + name);
                            }
                        }
                        if (pred.has("minecraft:equipment")) {
                            JsonObject eq = pred.getAsJsonObject("minecraft:equipment");
                            assertFalse(eq.isEmpty());
                            for (Map.Entry<String, JsonElement> slot : eq.entrySet()) {
                                for (String itemId : extractPredicateItems(slot.getValue().getAsJsonObject().get("items"))) {
                                    assertTrue(itemId.startsWith("latexcraft:"));
                                    assertTrue(validItems.contains(itemId.substring("latexcraft:".length())),
                                            "Unknown equipment item '" + itemId + "' in " + name);
                                }
                            }
                        }
                    }
                    default -> throw new AssertionError("Unhandled V67 trigger: " + trigger);
                }
            }

            JsonArray reqs = adv.getAsJsonArray("requirements");
            assertNotNull(reqs, "Missing requirements in " + name);
            assertFalse(reqs.isEmpty(), "Empty requirements in " + name);
            Set<String> referencedCriteria = new HashSet<>();
            for (JsonElement groupEl : reqs) {
                JsonArray group = groupEl.getAsJsonArray();
                assertFalse(group.isEmpty(), "Empty requirement OR-group in " + name);
                for (JsonElement critNameEl : group) {
                    String critName = critNameEl.getAsString();
                    assertTrue(criteria.has(critName),
                            "Requirement references unknown criterion '" + critName + "' in " + name);
                    referencedCriteria.add(critName);
                }
            }
            assertEquals(criteria.keySet(), referencedCriteria,
                    "Every criterion must appear in requirements for " + name);
        }
    }

    @Test
    void v67CoverageMatches12BiomesMegas1415All13NewWondersAndMasterOfTheLatexRealm() throws IOException {
        // 1. 2 New Subterranean Cavern Biomes
        JsonObject geode = parseNoBom(v67AdvDir.resolve("enter_geode_caverns.json"));
        assertEquals(Set.of("bioluminescent_geode_caverns"), extractBiomePaths(geode));

        JsonObject magma = parseNoBom(v67AdvDir.resolve("enter_magma_abyss.json"));
        assertEquals(Set.of("obsidian_magma_abyss"), extractBiomePaths(magma));

        // 2. Visit All 12 Biomes (12 AND groups)
        JsonObject all12 = parseNoBom(v67AdvDir.resolve("visit_all_12_latex_biomes.json"));
        assertEquals("challenge", all12.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(ALL_12_BIOME_IDS, extractBiomePaths(all12));
        assertEquals(12, all12.getAsJsonArray("requirements").size());

        // 3. Mega #14 Geode Basilica & Mega #15 Sovereign Colosseum
        JsonObject basilica = parseNoBom(v67AdvDir.resolve("discover_geode_basilica.json"));
        assertEquals(Set.of("mega_bioluminescent_geode_basilica"), extractStructurePaths(basilica));

        JsonObject colosseum = parseNoBom(v67AdvDir.resolve("discover_sovereign_colosseum.json"));
        assertEquals(Set.of("mega_obsidian_sovereign_colosseum"), extractStructurePaths(colosseum));

        // 4. Explore 140 Monuments Legend (all 13 new wonders across 2 balanced expedition tiers)
        JsonObject legend = parseNoBom(v67AdvDir.resolve("explore_140_monuments_legend.json"));
        assertEquals("challenge", legend.getAsJsonObject("display").get("frame").getAsString());
        Set<String> expected13 = new LinkedHashSet<>();
        expected13.addAll(V67_DEEP_CAVERN_WONDERS);
        expected13.addAll(V67_SURFACE_SKY_WONDERS);
        assertEquals(13, expected13.size());
        assertEquals(expected13, extractStructurePaths(legend));
        JsonArray legReqs = legend.getAsJsonArray("requirements");
        assertEquals(2, legReqs.size());
        assertEquals(6, legReqs.get(0).getAsJsonArray().size());
        assertEquals(7, legReqs.get(1).getAsJsonArray().size());

        // 5. Master of the Latex Realm (10/10 Trophies + 4-piece Sovereign Armor + Sovereign Colosseum -> 12 AND groups)
        JsonObject master = parseNoBom(v67AdvDir.resolve("master_of_the_latex_realm.json"));
        assertEquals("challenge", master.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(ALL_10_BOSS_TROPHY_IDS, extractInventoryItemPaths(master));
        assertEquals(Set.of("mega_obsidian_sovereign_colosseum"), extractStructurePaths(master));
        JsonObject eq = master.getAsJsonObject("criteria")
                .getAsJsonObject("wearing_sovereign_armor")
                .getAsJsonObject("conditions")
                .getAsJsonObject("player")
                .getAsJsonObject("predicate")
                .getAsJsonObject("minecraft:equipment");
        assertEquals(SOVEREIGN_ARMOR_SLOTS.keySet(), eq.keySet());
        for (Map.Entry<String, String> slot : SOVEREIGN_ARMOR_SLOTS.entrySet()) {
            assertEquals("latexcraft:" + slot.getValue(),
                    eq.getAsJsonObject(slot.getKey()).get("items").getAsString());
        }
        assertEquals(12, master.getAsJsonArray("requirements").size());
    }

    @Test
    void langFragmentHasZeroBomFullEnItParityAndNaturalItalianForAll14Keys() throws IOException {
        assertTrue(Files.isRegularFile(langFragmentPath), "Missing lang fragment: " + langFragmentPath);
        JsonObject fragment = parseNoBom(langFragmentPath);
        assertTrue(fragment.has("en_us") && fragment.get("en_us").isJsonObject(), "Missing en_us object in fragment");
        assertTrue(fragment.has("it_it") && fragment.get("it_it").isJsonObject(), "Missing it_it object in fragment");

        JsonObject enUs = fragment.getAsJsonObject("en_us");
        JsonObject itIt = fragment.getAsJsonObject("it_it");
        assertEquals(enUs.keySet(), itIt.keySet(), "Fragment en_us and it_it must have 100% key parity");

        Set<String> expectedKeys = new LinkedHashSet<>();
        for (String name : EXPECTED_V67_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v67AdvDir.resolve(name + ".json"));
            JsonObject display = adv.getAsJsonObject("display");
            expectedKeys.add(display.getAsJsonObject("title").get("translate").getAsString());
            expectedKeys.add(display.getAsJsonObject("description").get("translate").getAsString());
        }
        assertEquals(14, expectedKeys.size());
        assertEquals(expectedKeys, enUs.keySet(),
                "Fragment must contain exact 14 title/description keys for all 7 V10 Definitive advancements");

        for (String key : expectedKeys) {
            String enVal = enUs.get(key).getAsString();
            String itVal = itIt.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank en_us value for " + key);
            assertFalse(itVal.isBlank(), "Blank it_it value for " + key);
            assertFalse(enVal.equals(itVal), "Untranslated identical EN==IT value for " + key + ": " + itVal);
            assertEquals(extractFormatSpecs(enVal), extractFormatSpecs(itVal),
                    "Format specifier mismatch for " + key);
            assertFalse(hasBarePercent(enVal), "Unescaped '%' in en_us for " + key + ": " + enVal);
            assertFalse(hasBarePercent(itVal), "Unescaped '%' in it_it for " + key + ": " + itVal);
            assertFalse(ENGLISH_STOPWORD_PATTERN.matcher(itVal).find(),
                    "English stopword leftover in it_it for " + key + ": " + itVal);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static Set<String> allValidContractItemIds() {
        Set<String> ids = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        ids.addAll(ModIdsV2.ALL_V2_ITEM_ID_SET);
        ids.addAll(ALL_10_BOSS_TROPHY_IDS);
        ids.addAll(SOVEREIGN_ARMOR_SLOTS.values());
        ids.addAll(V67_NEW_DECOR_IDS);
        return ids;
    }

    private static Set<String> allValidContractBiomeIds() {
        Set<String> ids = new HashSet<>(ModIdsV2.BIOME_IDS);
        ids.addAll(ALL_12_BIOME_IDS);
        return ids;
    }

    private static Set<String> allValidContractStructureIds() {
        Set<String> ids = new HashSet<>(ModIdsV2.STRUCTURE_IDS);
        ids.addAll(V67_MEGA_STRUCTURES);
        ids.addAll(V67_DEEP_CAVERN_WONDERS);
        ids.addAll(V67_SURFACE_SKY_WONDERS);
        return ids;
    }

    private static List<String> extractPredicateItems(JsonElement itemsField) {
        List<String> out = new ArrayList<>();
        if (itemsField.isJsonArray()) {
            for (JsonElement e : itemsField.getAsJsonArray()) {
                out.add(e.getAsString());
            }
        } else {
            out.add(itemsField.getAsString());
        }
        return out;
    }

    private static Set<String> extractInventoryItemPaths(JsonObject adv) {
        Set<String> out = new LinkedHashSet<>();
        for (Map.Entry<String, JsonElement> e : adv.getAsJsonObject("criteria").entrySet()) {
            JsonObject c = e.getValue().getAsJsonObject();
            if ("minecraft:inventory_changed".equals(c.get("trigger").getAsString())) {
                for (JsonElement itemPred : c.getAsJsonObject("conditions").getAsJsonArray("items")) {
                    for (String full : extractPredicateItems(itemPred.getAsJsonObject().get("items"))) {
                        if (full.startsWith("latexcraft:")) {
                            out.add(full.substring("latexcraft:".length()));
                        }
                    }
                }
            }
        }
        return out;
    }

    private static Set<String> extractBiomePaths(JsonObject adv) {
        Set<String> out = new LinkedHashSet<>();
        for (Map.Entry<String, JsonElement> e : adv.getAsJsonObject("criteria").entrySet()) {
            JsonObject c = e.getValue().getAsJsonObject();
            if ("minecraft:location".equals(c.get("trigger").getAsString())) {
                JsonObject pred = c.getAsJsonObject("conditions")
                        .getAsJsonObject("player")
                        .getAsJsonObject("predicate");
                if (pred.has("minecraft:location")) {
                    JsonObject loc = pred.getAsJsonObject("minecraft:location");
                    if (loc.has("biomes")) {
                        out.add(loc.get("biomes").getAsString().substring("latexcraft:".length()));
                    }
                }
            }
        }
        return out;
    }

    private static Set<String> extractStructurePaths(JsonObject adv) {
        Set<String> out = new LinkedHashSet<>();
        for (Map.Entry<String, JsonElement> e : adv.getAsJsonObject("criteria").entrySet()) {
            JsonObject c = e.getValue().getAsJsonObject();
            if ("minecraft:location".equals(c.get("trigger").getAsString())) {
                JsonObject pred = c.getAsJsonObject("conditions")
                        .getAsJsonObject("player")
                        .getAsJsonObject("predicate");
                if (pred.has("minecraft:location")) {
                    JsonObject loc = pred.getAsJsonObject("minecraft:location");
                    if (loc.has("structures")) {
                        out.add(loc.get("structures").getAsString().substring("latexcraft:".length()));
                    }
                }
            }
        }
        return out;
    }

    private static List<String> extractFormatSpecs(String s) {
        List<String> specs = new ArrayList<>();
        Matcher m = FORMAT_SPEC_PATTERN.matcher(s);
        while (m.find()) {
            specs.add(m.group());
        }
        return specs;
    }

    private static boolean hasBarePercent(String s) {
        String stripped = FORMAT_SPEC_PATTERN.matcher(s).replaceAll("");
        return stripped.indexOf('%') >= 0;
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        JsonElement el = JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8));
        assertTrue(el.isJsonObject(), "Expected JSON object in " + path);
        return el.getAsJsonObject();
    }

    private static String stripJson(String name) {
        return name.substring(0, name.length() - ".json".length());
    }
}
