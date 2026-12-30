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
 * Pure-Java verification suite for all 10 Centennial V7 MC 26.4 Advancements under
 * {@code data/latexcraft/advancement/v64/} (bringing LatexCraft to 75 total advancements)
 * and their bilingual EN/IT localization fragment {@code src/test/resources/_fragments/_v64_adv_v7_lang.json}.
 */
class TrackV64AdvancementsV7Test {

    private static final List<String> EXPECTED_V64_ADVANCEMENTS = List.of(
            "discover_geode_nexus",
            "discover_trench_cathedral",
            "hang_dimension_painting",
            "pantheon_conqueror",
            "six_boss_charms",
            "six_boss_weapons",
            "slay_geode_matriarch",
            "slay_trench_behemoth",
            "sovereign_arsenal_mastery",
            "tune_chrome_jukebox"
    );

    private static final Map<String, String> EXPECTED_V64_PARENTS = Map.of(
            "slay_trench_behemoth", "v2_defeat_leviathan",
            "slay_geode_matriarch", "v2_defeat_leviathan",
            "pantheon_conqueror", "v6/conqueror_of_all_sovereigns",
            "six_boss_weapons", "v4/complete_relic_arsenal",
            "six_boss_charms", "v5/collect_boss_charms",
            "sovereign_arsenal_mastery", "v6/equip_sovereign_armor",
            "discover_trench_cathedral", "v3/mega_dungeon_delver",
            "discover_geode_nexus", "v3/mega_dungeon_delver",
            "hang_dimension_painting", "v4/master_architect_decor",
            "tune_chrome_jukebox", "v4/master_architect_decor"
    );

    private static final Set<String> ALL_8_BOSS_ENTITY_IDS = Set.of(
            "abyssal_tentacle_sovereign",
            "cavern_brood_mother",
            "chrome_architect_warden",
            "crimson_seraph_hydra",
            "abyssal_obsidian_empress",
            "vulcanized_titan_colossus",
            "abyssal_trench_behemoth",
            "prismatic_geode_matriarch"
    );

    private static final Set<String> ALL_6_BOSS_WEAPON_IDS = Set.of(
            "sovereign_abyssal_whip",
            "broodmother_crystal_fang",
            "architect_arc_lance",
            "seraph_crimson_glaive",
            "empress_obsidian_scepter",
            "colossus_vulcan_hammer"
    );

    private static final Set<String> ALL_6_BOSS_CHARM_IDS = Set.of(
            "abyssal_tide_amulet",
            "broodmother_chitin_sigil",
            "architect_kinetic_capacitor",
            "seraph_radiant_signet",
            "empress_velvet_veil_charm",
            "colossus_magma_core_charm"
    );

    private static final Set<String> V64_SOVEREIGN_TOOL_IDS = Set.of(
            "sovereign_abyssal_pickaxe",
            "sovereign_abyssal_axe",
            "sovereign_abyssal_shovel",
            "sovereign_abyssal_hoe",
            "sovereign_crystal_bow"
    );

    private static final Map<String, String> SOVEREIGN_ARMOR_SLOTS = Map.of(
            "head", "sovereign_abyssal_helmet",
            "chest", "sovereign_abyssal_chestplate",
            "legs", "sovereign_abyssal_leggings",
            "feet", "sovereign_abyssal_boots"
    );

    private static final Set<String> V64_NEW_TROPHY_PEDESTAL_CATALYST_DECOR_IDS = Set.of(
            "behemoth_abyssal_fang",
            "matriarch_prismatic_crown",
            "behemoth_fang_pedestal",
            "matriarch_crown_pedestal",
            "behemoth_trench_conch",
            "matriarch_prism_core",
            "hanging_velvet_drape_arch",
            "chrome_jukebox_console"
    );

    private static final Set<String> V64_MEGA_STRUCTURES = Set.of(
            "mega_abyssal_trench_cathedral",
            "mega_prismatic_geode_nexus"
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
    private static Path v64AdvDir;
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
        v64AdvDir = advRoot.resolve("v64");
        langFragmentPath = moduleRoot.resolve("src/test/resources/_fragments/_v64_adv_v7_lang.json");
    }

    @Test
    void all10V64AdvancementsExistReaching75TotalWithZeroBomValidDisplayAndAcyclicParentChain() throws IOException {
        assertTrue(Files.isDirectory(v64AdvDir), "Missing v64 advancement directory: " + v64AdvDir);
        List<Path> v64Files;
        try (Stream<Path> walk = Files.walk(v64AdvDir)) {
            v64Files = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }

        List<String> actualNames = v64Files.stream()
                .map(p -> stripJson(v64AdvDir.relativize(p).toString().replace('\\', '/')))
                .toList();
        assertEquals(EXPECTED_V64_ADVANCEMENTS, actualNames,
                "Expected exact 10 V7 Centennial advancements under data/latexcraft/advancement/v64/");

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
        assertTrue(allAdvIds.size() >= 75,
                "Expected >= 75 total LatexCraft advancements (65 + 10 V7), found " + allAdvIds.size());

        Set<String> validItems = allValidContractItemIds();
        for (Path p : v64Files) {
            String name = stripJson(p.getFileName().toString());
            String fullStem = "v64/" + name;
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

            assertEquals(EXPECTED_V64_PARENTS.get(name), parentOf.get(fullStem),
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
    void all10V64AdvancementsHaveValidMc264TriggersPredicatesRequirementsAndContractRefs() throws IOException {
        Set<String> validItems = allValidContractItemIds();
        Set<String> validEntities = allValidContractEntityIds();
        Set<String> validStructures = allValidContractStructureIds();

        for (String name : EXPECTED_V64_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v64AdvDir.resolve(name + ".json"));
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
                    case "minecraft:player_killed_entity" -> {
                        JsonObject entity = cond.getAsJsonObject("entity");
                        assertEquals("minecraft:entity_properties", entity.get("type").getAsString());
                        assertEquals("this", entity.get("entity").getAsString());
                        String entityType = entity.getAsJsonObject("predicate")
                                .get("minecraft:entity_type").getAsString();
                        assertTrue(entityType.startsWith("latexcraft:"));
                        String entityPath = entityType.substring("latexcraft:".length());
                        assertTrue(ModIdsV2.isValidPath(entityPath) && validEntities.contains(entityPath),
                                "Unknown entity ID '" + entityType + "' in " + name);
                    }
                    case "minecraft:inventory_changed" -> {
                        JsonArray itemsArr = cond.getAsJsonArray("items");
                        assertFalse(itemsArr.isEmpty(), "Empty items array in " + name + "/" + critKey);
                        for (JsonElement itemPredEl : itemsArr) {
                            for (String itemId : extractPredicateItems(itemPredEl.getAsJsonObject().get("items"))) {
                                if (itemId.startsWith("latexcraft:")) {
                                    String path = itemId.substring("latexcraft:".length());
                                    assertTrue(ModIdsV2.isValidPath(path) && validItems.contains(path),
                                            "Unknown item ID '" + itemId + "' in " + name + "/" + critKey);
                                }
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
                        }
                        if (pred.has("minecraft:equipment")) {
                            JsonObject eq = pred.getAsJsonObject("minecraft:equipment");
                            assertFalse(eq.isEmpty());
                            for (Map.Entry<String, JsonElement> slot : eq.entrySet()) {
                                for (String itemId : extractPredicateItems(slot.getValue().getAsJsonObject().get("items"))) {
                                    if (itemId.startsWith("latexcraft:")) {
                                        assertTrue(validItems.contains(itemId.substring("latexcraft:".length())),
                                                "Unknown equipment item '" + itemId + "' in " + name);
                                    } else {
                                        assertEquals("minecraft:painting", itemId);
                                    }
                                }
                            }
                        }
                    }
                    default -> throw new AssertionError("Unhandled V64 trigger: " + trigger);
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
    void v64CoverageMatchesBosses78Pantheon8Weapons6Charms6ToolsArmorMegas910PaintingAndJukebox() throws IOException {
        // 1. Boss 7 & Boss 8 kills
        JsonObject behemoth = parseNoBom(v64AdvDir.resolve("slay_trench_behemoth.json"));
        assertEquals(Set.of("abyssal_trench_behemoth"), extractKilledEntityPaths(behemoth));

        JsonObject matriarch = parseNoBom(v64AdvDir.resolve("slay_geode_matriarch.json"));
        assertEquals(Set.of("prismatic_geode_matriarch"), extractKilledEntityPaths(matriarch));

        // 2. Pantheon Conqueror: ALL 8/8 Bosses (8 AND groups)
        JsonObject pantheon = parseNoBom(v64AdvDir.resolve("pantheon_conqueror.json"));
        assertEquals("challenge", pantheon.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(ALL_8_BOSS_ENTITY_IDS, extractKilledEntityPaths(pantheon));
        assertEquals(8, pantheon.getAsJsonArray("requirements").size());

        // 3. 6/6 Signature Boss Weapons (6 AND groups)
        JsonObject weapons = parseNoBom(v64AdvDir.resolve("six_boss_weapons.json"));
        assertEquals("challenge", weapons.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(ALL_6_BOSS_WEAPON_IDS, extractInventoryItemPaths(weapons));
        assertEquals(6, weapons.getAsJsonArray("requirements").size());

        // 4. 6/6 Boss Relic Charms (6 AND groups)
        JsonObject charms = parseNoBom(v64AdvDir.resolve("six_boss_charms.json"));
        assertEquals("challenge", charms.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(ALL_6_BOSS_CHARM_IDS, extractInventoryItemPaths(charms));
        assertEquals(6, charms.getAsJsonArray("requirements").size());

        // 5. Sovereign Armor (4 slots) + all 5 Sovereign Tools (6 AND groups)
        JsonObject mastery = parseNoBom(v64AdvDir.resolve("sovereign_arsenal_mastery.json"));
        assertEquals("challenge", mastery.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(V64_SOVEREIGN_TOOL_IDS, extractInventoryItemPaths(mastery));
        JsonObject armorEq = mastery.getAsJsonObject("criteria")
                .getAsJsonObject("wearing_sovereign_armor")
                .getAsJsonObject("conditions")
                .getAsJsonObject("player")
                .getAsJsonObject("predicate")
                .getAsJsonObject("minecraft:equipment");
        assertEquals(SOVEREIGN_ARMOR_SLOTS.keySet(), armorEq.keySet());
        for (Map.Entry<String, String> slot : SOVEREIGN_ARMOR_SLOTS.entrySet()) {
            assertEquals("latexcraft:" + slot.getValue(),
                    armorEq.getAsJsonObject(slot.getKey()).get("items").getAsString());
        }
        assertEquals(6, mastery.getAsJsonArray("requirements").size());

        // 6. Mega-Dungeons #9 & #10
        JsonObject cathedral = parseNoBom(v64AdvDir.resolve("discover_trench_cathedral.json"));
        assertEquals(Set.of("mega_abyssal_trench_cathedral"), extractStructurePaths(cathedral));

        JsonObject nexus = parseNoBom(v64AdvDir.resolve("discover_geode_nexus.json"));
        assertEquals(Set.of("mega_prismatic_geode_nexus"), extractStructurePaths(nexus));

        // 7. Painting in Latex Dimension (OR mainhand/offhand)
        JsonObject painting = parseNoBom(v64AdvDir.resolve("hang_dimension_painting.json"));
        assertEquals(1, painting.getAsJsonArray("requirements").size());
        assertEquals(2, painting.getAsJsonArray("requirements").get(0).getAsJsonArray().size());

        // 8. Chrome Jukebox Console (OR placed/inventory)
        JsonObject jukebox = parseNoBom(v64AdvDir.resolve("tune_chrome_jukebox.json"));
        assertEquals(Set.of("chrome_jukebox_console"), extractPlacedBlockPaths(jukebox));
        assertEquals(Set.of("chrome_jukebox_console"), extractInventoryItemPaths(jukebox));
        assertEquals(1, jukebox.getAsJsonArray("requirements").size());
        assertEquals(2, jukebox.getAsJsonArray("requirements").get(0).getAsJsonArray().size());
    }

    @Test
    void langFragmentHasZeroBomFullEnItParityAndNaturalItalianForAll20Keys() throws IOException {
        assertTrue(Files.isRegularFile(langFragmentPath), "Missing lang fragment: " + langFragmentPath);
        JsonObject fragment = parseNoBom(langFragmentPath);
        assertTrue(fragment.has("en_us") && fragment.get("en_us").isJsonObject(), "Missing en_us object in fragment");
        assertTrue(fragment.has("it_it") && fragment.get("it_it").isJsonObject(), "Missing it_it object in fragment");

        JsonObject enUs = fragment.getAsJsonObject("en_us");
        JsonObject itIt = fragment.getAsJsonObject("it_it");
        assertEquals(enUs.keySet(), itIt.keySet(), "Fragment en_us and it_it must have 100% key parity");

        Set<String> expectedKeys = new LinkedHashSet<>();
        for (String name : EXPECTED_V64_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v64AdvDir.resolve(name + ".json"));
            JsonObject display = adv.getAsJsonObject("display");
            expectedKeys.add(display.getAsJsonObject("title").get("translate").getAsString());
            expectedKeys.add(display.getAsJsonObject("description").get("translate").getAsString());
        }
        assertEquals(20, expectedKeys.size());
        assertEquals(expectedKeys, enUs.keySet(),
                "Fragment must contain exact 20 title/description keys for all 10 V7 Centennial advancements");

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
        ids.addAll(ALL_6_BOSS_WEAPON_IDS);
        ids.addAll(ALL_6_BOSS_CHARM_IDS);
        ids.addAll(V64_SOVEREIGN_TOOL_IDS);
        ids.addAll(SOVEREIGN_ARMOR_SLOTS.values());
        ids.addAll(V64_NEW_TROPHY_PEDESTAL_CATALYST_DECOR_IDS);
        return ids;
    }

    private static Set<String> allValidContractEntityIds() {
        Set<String> ids = new HashSet<>(ModIdsV2.ENTITY_IDS);
        ids.addAll(ALL_8_BOSS_ENTITY_IDS);
        return ids;
    }

    private static Set<String> allValidContractStructureIds() {
        Set<String> ids = new HashSet<>(ModIdsV2.STRUCTURE_IDS);
        ids.addAll(V64_MEGA_STRUCTURES);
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

    private static Set<String> extractKilledEntityPaths(JsonObject adv) {
        Set<String> out = new LinkedHashSet<>();
        for (Map.Entry<String, JsonElement> e : adv.getAsJsonObject("criteria").entrySet()) {
            JsonObject c = e.getValue().getAsJsonObject();
            if ("minecraft:player_killed_entity".equals(c.get("trigger").getAsString())) {
                String full = c.getAsJsonObject("conditions")
                        .getAsJsonObject("entity")
                        .getAsJsonObject("predicate")
                        .get("minecraft:entity_type").getAsString();
                out.add(full.substring("latexcraft:".length()));
            }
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
