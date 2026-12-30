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
 * Pure-Java verification suite for all 6 Track-N V5 MC 26.4 Advancements under
 * {@code data/latexcraft/advancement/v5/} and their bilingual EN/IT localization fragment
 * {@code src/test/resources/_fragments/_v62_adv_lang.json}.
 */
class TrackNV5AdvancementsTest {

    private static final List<String> EXPECTED_V5_ADVANCEMENTS = List.of(
            "befriend_rubber_pup",
            "bind_resonance_obelisk",
            "collect_boss_charms",
            "craft_abyssal_compass",
            "grand_explorer_76",
            "sit_sovereign_throne"
    );

    private static final Map<String, String> EXPECTED_V5_PARENTS = Map.of(
            "craft_abyssal_compass", "v2/discover_all_latex_structures",
            "bind_resonance_obelisk", "v5/craft_abyssal_compass",
            "befriend_rubber_pup", "v2_enter_dimension",
            "collect_boss_charms", "v3/sovereign_of_the_abyss",
            "sit_sovereign_throne", "v4/master_architect_decor",
            "grand_explorer_76", "v3/mega_dungeon_delver"
    );

    private static final Set<String> TRACK_L_CHARM_IDS = Set.of(
            "abyssal_tide_amulet",
            "broodmother_chitin_sigil",
            "architect_kinetic_capacitor",
            "seraph_radiant_signet"
    );

    private static final Set<String> TRACK_L_TOOL_AND_DECOR_IDS = Set.of(
            "abyssal_structure_compass",
            "obsidian_resonance_obelisk",
            "resonance_return_shard",
            "velvet_banner_pillar",
            "chrome_eagle_banner",
            "abyssal_tentacle_fountain",
            "crystal_resonance_bell"
    );

    private static final Set<String> TRACK_M_SANCTUARY_STRUCTURES = Set.of(
            "velvet_moonlight_pagoda",
            "chrome_clockwork_belltower",
            "crimson_rose_basilica_ruin",
            "amethyst_astral_orrery"
    );

    private static final Set<String> TRACK_M_INDUSTRIAL_STRUCTURES = Set.of(
            "rubber_hydro_dam_spillway",
            "obsidian_rail_depot_station",
            "citadel_research_observatory",
            "latex_filtration_tower"
    );

    private static final Set<String> TRACK_M_AQUATIC_CAVE_STRUCTURES = Set.of(
            "sunken_coral_atlantis_arch",
            "abyssal_trench_listening_post",
            "cave_glowing_mushroom_grotto",
            "cave_subterranean_obsidian_palace"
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
    private static Path v5AdvDir;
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
        v5AdvDir = advRoot.resolve("v5");
        langFragmentPath = moduleRoot.resolve("src/test/resources/_fragments/_v62_adv_lang.json");
    }

    @Test
    void all6V5AdvancementsExistWithZeroBomValidDisplayAndAcyclicParentChain() throws IOException {
        assertTrue(Files.isDirectory(v5AdvDir), "Missing v5 advancement directory: " + v5AdvDir);
        List<Path> v5Files;
        try (Stream<Path> walk = Files.walk(v5AdvDir)) {
            v5Files = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }

        List<String> actualNames = v5Files.stream()
                .map(p -> stripJson(v5AdvDir.relativize(p).toString().replace('\\', '/')))
                .toList();
        assertEquals(EXPECTED_V5_ADVANCEMENTS, actualNames,
                "Expected exact 6 V5 advancements under data/latexcraft/advancement/v5/");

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

        Set<String> validItems = allValidContractItemIds();
        for (Path p : v5Files) {
            String name = stripJson(p.getFileName().toString());
            String fullStem = "v5/" + name;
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

            assertEquals(EXPECTED_V5_PARENTS.get(name), parentOf.get(fullStem),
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
    void all6V5AdvancementsHaveValidMc264TriggersPredicatesRequirementsAndContractRefs() throws IOException {
        Set<String> validItems = allValidContractItemIds();
        Set<String> validStructures = allValidContractStructureIds();

        for (String name : EXPECTED_V5_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v5AdvDir.resolve(name + ".json"));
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
                                assertTrue(itemId.startsWith("latexcraft:"), "Expected latexcraft:* in " + name);
                                String path = itemId.substring("latexcraft:".length());
                                assertTrue(ModIdsV2.isValidPath(path) && validItems.contains(path),
                                        "Unknown item ID '" + itemId + "' in " + name + "/" + critKey);
                            }
                        }
                    }
                    case "minecraft:placed_block" -> {
                        JsonObject loc = cond.getAsJsonObject("location");
                        assertEquals("minecraft:match_block", loc.get("type").getAsString());
                        String blockId = loc.get("blocks").getAsString();
                        assertTrue(blockId.startsWith("latexcraft:"));
                        String blockPath = blockId.substring("latexcraft:".length());
                        assertTrue(ModIdsV2.isValidPath(blockPath) && validItems.contains(blockPath),
                                "Unknown placed block '" + blockId + "' in " + name + "/" + critKey);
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
                            if (loc.has("structures")) {
                                String structId = loc.get("structures").getAsString();
                                assertTrue(structId.startsWith("latexcraft:"));
                                String structPath = structId.substring("latexcraft:".length());
                                assertTrue(ModIdsV2.isValidPath(structPath) && validStructures.contains(structPath),
                                        "Unknown structure ID '" + structId + "' in " + name);
                            }
                            if (loc.has("dimension")) {
                                assertEquals("latexcraft:latex_dimension", loc.get("dimension").getAsString());
                            }
                            if (loc.has("block")) {
                                String blockId = loc.getAsJsonObject("block").get("blocks").getAsString();
                                assertTrue(blockId.startsWith("latexcraft:"));
                                String blockPath = blockId.substring("latexcraft:".length());
                                assertTrue(validItems.contains(blockPath),
                                        "Unknown location block '" + blockId + "' in " + name);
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
                    default -> throw new AssertionError("Unhandled V5 trigger: " + trigger);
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
    void v5CoverageMatchesTrackLToolsCharmsThronePupAndTrackM76StructuresContracts() throws IOException {
        // 1. craft_abyssal_compass targets abyssal_structure_compass
        JsonObject compass = parseNoBom(v5AdvDir.resolve("craft_abyssal_compass.json"));
        assertEquals(Set.of("abyssal_structure_compass"), extractInventoryItemPaths(compass));

        // 2. bind_resonance_obelisk requires placing obsidian_resonance_obelisk + crafting resonance_return_shard
        JsonObject obelisk = parseNoBom(v5AdvDir.resolve("bind_resonance_obelisk.json"));
        assertEquals(Set.of("obsidian_resonance_obelisk"), extractPlacedBlockPaths(obelisk));
        assertEquals(Set.of("resonance_return_shard"), extractInventoryItemPaths(obelisk));
        assertEquals(2, obelisk.getAsJsonArray("requirements").size());

        // 3. befriend_rubber_pup checks holding latex_goo_ball (mainhand OR offhand) in latex_dimension
        JsonObject pup = parseNoBom(v5AdvDir.resolve("befriend_rubber_pup.json"));
        JsonArray pupReqs = pup.getAsJsonArray("requirements");
        assertEquals(1, pupReqs.size());
        assertEquals(2, pupReqs.get(0).getAsJsonArray().size());

        // 4. collect_boss_charms is a challenge requiring ALL 4 Track-L Boss Relic Charms (4 AND groups)
        JsonObject charms = parseNoBom(v5AdvDir.resolve("collect_boss_charms.json"));
        assertEquals("challenge", charms.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(TRACK_L_CHARM_IDS, extractInventoryItemPaths(charms));
        JsonArray charmReqs = charms.getAsJsonArray("requirements");
        assertEquals(4, charmReqs.size());
        for (JsonElement g : charmReqs) {
            assertEquals(1, g.getAsJsonArray().size());
        }

        // 5. sit_sovereign_throne triggers on seating at OR placing obsidian_sovereign_throne
        JsonObject throne = parseNoBom(v5AdvDir.resolve("sit_sovereign_throne.json"));
        assertEquals(Set.of("obsidian_sovereign_throne"), extractPlacedBlockPaths(throne));
        JsonArray throneReqs = throne.getAsJsonArray("requirements");
        assertEquals(1, throneReqs.size());
        assertEquals(2, throneReqs.get(0).getAsJsonArray().size());

        // 6. grand_explorer_76 is a challenge covering all 12 new Track-M structures in 3 balanced tier groups
        JsonObject explorer = parseNoBom(v5AdvDir.resolve("grand_explorer_76.json"));
        assertEquals("challenge", explorer.getAsJsonObject("display").get("frame").getAsString());
        Set<String> expected12 = new LinkedHashSet<>();
        expected12.addAll(TRACK_M_SANCTUARY_STRUCTURES);
        expected12.addAll(TRACK_M_INDUSTRIAL_STRUCTURES);
        expected12.addAll(TRACK_M_AQUATIC_CAVE_STRUCTURES);
        assertEquals(12, expected12.size());
        assertEquals(expected12, extractStructurePaths(explorer),
                "grand_explorer_76 must cover all 12 new Track-M structures completing 76/76");
        JsonArray expReqs = explorer.getAsJsonArray("requirements");
        assertEquals(3, expReqs.size(), "grand_explorer_76 must require 1 Sanctuary + 1 Industrial + 1 Aquatic/Cave");
        for (JsonElement g : expReqs) {
            assertEquals(4, g.getAsJsonArray().size());
        }
    }

    @Test
    void langFragmentHasZeroBomFullEnItParityAndNaturalItalianForAll12Keys() throws IOException {
        assertTrue(Files.isRegularFile(langFragmentPath), "Missing lang fragment: " + langFragmentPath);
        JsonObject fragment = parseNoBom(langFragmentPath);
        assertTrue(fragment.has("en_us") && fragment.get("en_us").isJsonObject(), "Missing en_us object in fragment");
        assertTrue(fragment.has("it_it") && fragment.get("it_it").isJsonObject(), "Missing it_it object in fragment");

        JsonObject enUs = fragment.getAsJsonObject("en_us");
        JsonObject itIt = fragment.getAsJsonObject("it_it");
        assertEquals(enUs.keySet(), itIt.keySet(), "Fragment en_us and it_it must have 100% key parity");

        Set<String> expectedKeys = new LinkedHashSet<>();
        for (String name : EXPECTED_V5_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v5AdvDir.resolve(name + ".json"));
            JsonObject display = adv.getAsJsonObject("display");
            expectedKeys.add(display.getAsJsonObject("title").get("translate").getAsString());
            expectedKeys.add(display.getAsJsonObject("description").get("translate").getAsString());
        }
        assertEquals(12, expectedKeys.size());
        assertEquals(expectedKeys, enUs.keySet(),
                "Fragment must contain exact 12 title/description keys for all 6 V5 advancements");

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
        ids.addAll(TRACK_L_CHARM_IDS);
        ids.addAll(TRACK_L_TOOL_AND_DECOR_IDS);
        return ids;
    }

    private static Set<String> allValidContractStructureIds() {
        Set<String> ids = new HashSet<>(ModIdsV2.STRUCTURE_IDS);
        ids.addAll(TRACK_M_SANCTUARY_STRUCTURES);
        ids.addAll(TRACK_M_INDUSTRIAL_STRUCTURES);
        ids.addAll(TRACK_M_AQUATIC_CAVE_STRUCTURES);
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
                        out.add(full.substring("latexcraft:".length()));
                    }
                }
            }
        }
        return out;
    }

    private static Set<String> extractPlacedBlockPaths(JsonObject adv) {
        Set<String> out = new LinkedHashSet<>();
        for (Map.Entry<String, JsonElement> e : adv.getAsJsonObject("criteria").entrySet()) {
            JsonObject c = e.getValue().getAsJsonObject();
            if ("minecraft:placed_block".equals(c.get("trigger").getAsString())) {
                String full = c.getAsJsonObject("conditions").getAsJsonObject("location").get("blocks").getAsString();
                out.add(full.substring("latexcraft:".length()));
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
