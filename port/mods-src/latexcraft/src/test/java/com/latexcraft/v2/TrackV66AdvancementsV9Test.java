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
 * Pure-Java verification suite for all 10 V9 Apotheosis MC 26.4 Advancements under
 * {@code data/latexcraft/advancement/v66/} (bringing LatexCraft to 93 total advancements)
 * and their bilingual EN/IT localization fragment {@code src/test/resources/_fragments/_v66_adv_v9_lang.json}.
 */
class TrackV66AdvancementsV9Test {

    private static final List<String> EXPECTED_V66_ADVANCEMENTS = List.of(
            "collect_six_music_discs",
            "discover_apotheosis_sanctums",
            "play_obsidian_pipe_organ",
            "ride_abyssal_manta",
            "ride_velvet_steed",
            "slay_eclipse_archon",
            "slay_hydra_queen",
            "supreme_pantheon_10",
            "ten_boss_charms",
            "ten_boss_weapons"
    );

    private static final Map<String, String> EXPECTED_V66_PARENTS = Map.of(
            "slay_eclipse_archon", "v2_defeat_leviathan",
            "slay_hydra_queen", "v2_defeat_leviathan",
            "supreme_pantheon_10", "v64/pantheon_conqueror",
            "ten_boss_weapons", "v65/eight_boss_weapons",
            "ten_boss_charms", "v65/eight_boss_charms",
            "ride_velvet_steed", "v5/befriend_rubber_pup",
            "ride_abyssal_manta", "v3/aquatic_depths_explorer",
            "collect_six_music_discs", "v65/collect_latex_music_discs",
            "discover_apotheosis_sanctums", "v3/mega_dungeon_delver",
            "play_obsidian_pipe_organ", "v64/tune_chrome_jukebox"
    );

    private static final Set<String> ALL_10_BOSS_ENTITY_IDS = Set.of(
            "abyssal_tentacle_sovereign",
            "cavern_brood_mother",
            "chrome_architect_warden",
            "crimson_seraph_hydra",
            "abyssal_obsidian_empress",
            "vulcanized_titan_colossus",
            "abyssal_trench_behemoth",
            "prismatic_geode_matriarch",
            "obsidian_eclipse_archon",
            "velvet_abyss_hydra_queen"
    );

    private static final Set<String> V66_MOUNT_ENTITY_IDS = Set.of(
            "obsidian_velvet_steed",
            "abyssal_manta_mount"
    );

    private static final Set<String> ALL_10_BOSS_WEAPON_IDS = Set.of(
            "sovereign_abyssal_whip",
            "broodmother_crystal_fang",
            "architect_arc_lance",
            "seraph_crimson_glaive",
            "empress_obsidian_scepter",
            "colossus_vulcan_hammer",
            "behemoth_abyssal_trident",
            "matriarch_prismatic_staff",
            "archon_eclipse_scythe",
            "hydra_velvet_glaive"
    );

    private static final Set<String> ALL_10_BOSS_CHARM_IDS = Set.of(
            "abyssal_tide_amulet",
            "broodmother_chitin_sigil",
            "architect_kinetic_capacitor",
            "seraph_radiant_signet",
            "empress_velvet_veil_charm",
            "colossus_magma_core_charm",
            "behemoth_hadal_gill_charm",
            "matriarch_prism_focus_charm",
            "archon_eclipse_charm",
            "hydra_regeneration_charm"
    );

    private static final Set<String> ALL_6_MUSIC_DISC_IDS = Set.of(
            "music_disc_velvet_twilight",
            "music_disc_abyssal_depths",
            "music_disc_obsidian_citadel",
            "music_disc_boss_sovereigns",
            "music_disc_crystal_caverns",
            "music_disc_eclipse_pantheon"
    );

    private static final Set<String> V66_NEW_ITEM_AND_BLOCK_IDS = Set.of(
            "archon_eclipse_halo",
            "hydra_velvet_crown",
            "archon_halo_pedestal",
            "hydra_crown_pedestal",
            "archon_eclipse_seal",
            "hydra_abyss_chalice",
            "velvet_bridle_whistle",
            "abyssal_manta_lure",
            "obsidian_pipe_organ"
    );

    private static final Set<String> V66_MEGA_STRUCTURES = Set.of(
            "mega_obsidian_eclipse_citadel",
            "mega_velvet_abyss_sanctum"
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
    private static Path v66AdvDir;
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
        v66AdvDir = advRoot.resolve("v66");
        langFragmentPath = moduleRoot.resolve("src/test/resources/_fragments/_v66_adv_v9_lang.json");
    }

    @Test
    void all10V66AdvancementsExistReaching93TotalWithZeroBomValidDisplayAndAcyclicParentChain() throws IOException {
        assertTrue(Files.isDirectory(v66AdvDir), "Missing v66 advancement directory: " + v66AdvDir);
        List<Path> v66Files;
        try (Stream<Path> walk = Files.walk(v66AdvDir)) {
            v66Files = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }

        List<String> actualNames = v66Files.stream()
                .map(p -> stripJson(v66AdvDir.relativize(p).toString().replace('\\', '/')))
                .toList();
        assertEquals(EXPECTED_V66_ADVANCEMENTS, actualNames,
                "Expected exact 10 V9 Apotheosis advancements under data/latexcraft/advancement/v66/");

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
        assertTrue(allAdvIds.size() >= 93,
                "Expected >= 93 total LatexCraft advancements (83 + 10 V9), found " + allAdvIds.size());

        Set<String> validItems = allValidContractItemIds();
        for (Path p : v66Files) {
            String name = stripJson(p.getFileName().toString());
            String fullStem = "v66/" + name;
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

            assertEquals(EXPECTED_V66_PARENTS.get(name), parentOf.get(fullStem),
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
    void all10V66AdvancementsHaveValidMc264TriggersPredicatesRequirementsAndContractRefs() throws IOException {
        Set<String> validItems = allValidContractItemIds();
        Set<String> validEntities = allValidContractEntityIds();
        Set<String> validStructures = allValidContractStructureIds();

        for (String name : EXPECTED_V66_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v66AdvDir.resolve(name + ".json"));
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
                                assertTrue(itemId.startsWith("latexcraft:"));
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
                        }
                        if (pred.has("minecraft:vehicle")) {
                            String vehType = pred.getAsJsonObject("minecraft:vehicle")
                                    .get("minecraft:entity_type").getAsString();
                            assertTrue(vehType.startsWith("latexcraft:"));
                            String vehPath = vehType.substring("latexcraft:".length());
                            assertTrue(ModIdsV2.isValidPath(vehPath) && validEntities.contains(vehPath),
                                    "Unknown vehicle entity ID '" + vehType + "' in " + name);
                        }
                    }
                    default -> throw new AssertionError("Unhandled V66 trigger: " + trigger);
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
    void v66CoverageMatchesBosses910Pantheon10Weapons10Charms10MountsDiscs6Megas1213AndPipeOrgan() throws IOException {
        // 1. Boss 9 & Boss 10 kills
        JsonObject archon = parseNoBom(v66AdvDir.resolve("slay_eclipse_archon.json"));
        assertEquals(Set.of("obsidian_eclipse_archon"), extractKilledEntityPaths(archon));

        JsonObject hydra = parseNoBom(v66AdvDir.resolve("slay_hydra_queen.json"));
        assertEquals(Set.of("velvet_abyss_hydra_queen"), extractKilledEntityPaths(hydra));

        // 2. Supreme Pantheon 10/10 Bosses (10 AND groups)
        JsonObject pantheon = parseNoBom(v66AdvDir.resolve("supreme_pantheon_10.json"));
        assertEquals("challenge", pantheon.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(ALL_10_BOSS_ENTITY_IDS, extractKilledEntityPaths(pantheon));
        assertEquals(10, pantheon.getAsJsonArray("requirements").size());

        // 3. 10/10 Boss Weapons (10 AND groups)
        JsonObject weapons = parseNoBom(v66AdvDir.resolve("ten_boss_weapons.json"));
        assertEquals("challenge", weapons.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(ALL_10_BOSS_WEAPON_IDS, extractInventoryItemPaths(weapons));
        assertEquals(10, weapons.getAsJsonArray("requirements").size());

        // 4. 10/10 Boss Charms (10 AND groups)
        JsonObject charms = parseNoBom(v66AdvDir.resolve("ten_boss_charms.json"));
        assertEquals("challenge", charms.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(ALL_10_BOSS_CHARM_IDS, extractInventoryItemPaths(charms));
        assertEquals(10, charms.getAsJsonArray("requirements").size());

        // 5. Ride Velvet Steed & Ride Abyssal Manta (exact MC 26.4 minecraft:vehicle predicate)
        JsonObject steed = parseNoBom(v66AdvDir.resolve("ride_velvet_steed.json"));
        assertEquals(Set.of("obsidian_velvet_steed"), extractVehicleEntityPaths(steed));

        JsonObject manta = parseNoBom(v66AdvDir.resolve("ride_abyssal_manta.json"));
        assertEquals(Set.of("abyssal_manta_mount"), extractVehicleEntityPaths(manta));

        // 6. 6/6 Music Discs (6 AND groups)
        JsonObject discs = parseNoBom(v66AdvDir.resolve("collect_six_music_discs.json"));
        assertEquals("challenge", discs.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(ALL_6_MUSIC_DISC_IDS, extractInventoryItemPaths(discs));
        assertEquals(6, discs.getAsJsonArray("requirements").size());

        // 7. Discover Mega #12 & Mega #13 (2 AND groups)
        JsonObject sanctums = parseNoBom(v66AdvDir.resolve("discover_apotheosis_sanctums.json"));
        assertEquals("challenge", sanctums.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(V66_MEGA_STRUCTURES, extractStructurePaths(sanctums));
        assertEquals(2, sanctums.getAsJsonArray("requirements").size());

        // 8. Play Obsidian Pipe Organ (OR placed/inventory)
        JsonObject organ = parseNoBom(v66AdvDir.resolve("play_obsidian_pipe_organ.json"));
        assertEquals(Set.of("obsidian_pipe_organ"), extractPlacedBlockPaths(organ));
        assertEquals(Set.of("obsidian_pipe_organ"), extractInventoryItemPaths(organ));
        assertEquals(1, organ.getAsJsonArray("requirements").size());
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
        for (String name : EXPECTED_V66_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v66AdvDir.resolve(name + ".json"));
            JsonObject display = adv.getAsJsonObject("display");
            expectedKeys.add(display.getAsJsonObject("title").get("translate").getAsString());
            expectedKeys.add(display.getAsJsonObject("description").get("translate").getAsString());
        }
        assertEquals(20, expectedKeys.size());
        assertEquals(expectedKeys, enUs.keySet(),
                "Fragment must contain exact 20 title/description keys for all 10 V9 Apotheosis advancements");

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
        ids.addAll(ALL_10_BOSS_WEAPON_IDS);
        ids.addAll(ALL_10_BOSS_CHARM_IDS);
        ids.addAll(ALL_6_MUSIC_DISC_IDS);
        ids.addAll(V66_NEW_ITEM_AND_BLOCK_IDS);
        return ids;
    }

    private static Set<String> allValidContractEntityIds() {
        Set<String> ids = new HashSet<>(ModIdsV2.ENTITY_IDS);
        ids.addAll(ALL_10_BOSS_ENTITY_IDS);
        ids.addAll(V66_MOUNT_ENTITY_IDS);
        return ids;
    }

    private static Set<String> allValidContractStructureIds() {
        Set<String> ids = new HashSet<>(ModIdsV2.STRUCTURE_IDS);
        ids.addAll(V66_MEGA_STRUCTURES);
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

    private static Set<String> extractVehicleEntityPaths(JsonObject adv) {
        Set<String> out = new LinkedHashSet<>();
        for (Map.Entry<String, JsonElement> e : adv.getAsJsonObject("criteria").entrySet()) {
            JsonObject c = e.getValue().getAsJsonObject();
            if ("minecraft:location".equals(c.get("trigger").getAsString())) {
                JsonObject pred = c.getAsJsonObject("conditions")
                        .getAsJsonObject("player")
                        .getAsJsonObject("predicate");
                if (pred.has("minecraft:vehicle")) {
                    String full = pred.getAsJsonObject("minecraft:vehicle")
                            .get("minecraft:entity_type").getAsString();
                    out.add(full.substring("latexcraft:".length()));
                }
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
