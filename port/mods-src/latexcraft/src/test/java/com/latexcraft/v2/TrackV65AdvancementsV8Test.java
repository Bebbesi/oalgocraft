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
 * Pure-Java verification suite for all 8 V8 MC 26.4 Advancements under
 * {@code data/latexcraft/advancement/v65/} (bringing LatexCraft to 83 total advancements)
 * and their bilingual EN/IT localization fragment {@code src/test/resources/_fragments/_v65_adv_v8_lang.json}.
 */
class TrackV65AdvancementsV8Test {

    private static final List<String> EXPECTED_V65_ADVANCEMENTS = List.of(
            "activate_resonance_beacon",
            "brew_velvet_cauldron",
            "collect_latex_music_discs",
            "discover_velvet_imperial_palace",
            "eight_boss_charms",
            "eight_boss_weapons",
            "place_portal_waystone",
            "repair_amethyst_anvil"
    );

    private static final Map<String, String> EXPECTED_V65_PARENTS = Map.of(
            "eight_boss_weapons", "v64/six_boss_weapons",
            "eight_boss_charms", "v64/six_boss_charms",
            "collect_latex_music_discs", "v64/tune_chrome_jukebox",
            "discover_velvet_imperial_palace", "v3/mega_dungeon_delver",
            "activate_resonance_beacon", "v5/bind_resonance_obelisk",
            "brew_velvet_cauldron", "v6/master_latex_alchemist",
            "repair_amethyst_anvil", "v4/master_architect_decor",
            "place_portal_waystone", "v5/bind_resonance_obelisk"
    );

    private static final Set<String> ALL_8_BOSS_WEAPON_IDS = Set.of(
            "sovereign_abyssal_whip",
            "broodmother_crystal_fang",
            "architect_arc_lance",
            "seraph_crimson_glaive",
            "empress_obsidian_scepter",
            "colossus_vulcan_hammer",
            "behemoth_abyssal_trident",
            "matriarch_prismatic_staff"
    );

    private static final Set<String> ALL_8_BOSS_CHARM_IDS = Set.of(
            "abyssal_tide_amulet",
            "broodmother_chitin_sigil",
            "architect_kinetic_capacitor",
            "seraph_radiant_signet",
            "empress_velvet_veil_charm",
            "colossus_magma_core_charm",
            "behemoth_hadal_gill_charm",
            "matriarch_prism_focus_charm"
    );

    private static final Set<String> ALL_4_MUSIC_DISC_IDS = Set.of(
            "music_disc_velvet_twilight",
            "music_disc_abyssal_depths",
            "music_disc_obsidian_citadel",
            "music_disc_boss_sovereigns"
    );

    private static final Set<String> V65_MACHINE_AND_ARCH_IDS = Set.of(
            "latex_resonance_beacon",
            "amethyst_crystal_anvil",
            "obsidian_portal_waystone",
            "velvet_alchemy_cauldron",
            "gilded_obsidian_door"
    );

    private static final Set<String> CAULDRON_ELIXIR_IDS = Set.of(
            "elixir_velvet_swiftness",
            "elixir_abyssal_depths",
            "elixir_obsidian_aegis",
            "elixir_seraph_levitation",
            "luminous_lotus_tea"
    );

    private static final Set<String> ANVIL_REPAIR_MATERIAL_IDS = Set.of(
            "rubber_steel_ingot",
            "obsidian_latex_crystal"
    );

    private static final Set<String> V65_MEGA_STRUCTURES = Set.of(
            "mega_velvet_imperial_palace"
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
    private static Path v65AdvDir;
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
        v65AdvDir = advRoot.resolve("v65");
        langFragmentPath = moduleRoot.resolve("src/test/resources/_fragments/_v65_adv_v8_lang.json");
    }

    @Test
    void all8V65AdvancementsExistReaching83TotalWithZeroBomValidDisplayAndAcyclicParentChain() throws IOException {
        assertTrue(Files.isDirectory(v65AdvDir), "Missing v65 advancement directory: " + v65AdvDir);
        List<Path> v65Files;
        try (Stream<Path> walk = Files.walk(v65AdvDir)) {
            v65Files = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }

        List<String> actualNames = v65Files.stream()
                .map(p -> stripJson(v65AdvDir.relativize(p).toString().replace('\\', '/')))
                .toList();
        assertEquals(EXPECTED_V65_ADVANCEMENTS, actualNames,
                "Expected exact 8 V8 advancements under data/latexcraft/advancement/v65/");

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
        assertTrue(allAdvIds.size() >= 83,
                "Expected >= 83 total LatexCraft advancements (75 + 8 V8), found " + allAdvIds.size());

        Set<String> validItems = allValidContractItemIds();
        for (Path p : v65Files) {
            String name = stripJson(p.getFileName().toString());
            String fullStem = "v65/" + name;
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

            assertEquals(EXPECTED_V65_PARENTS.get(name), parentOf.get(fullStem),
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
    void all8V65AdvancementsHaveValidMc264TriggersPredicatesRequirementsAndContractRefs() throws IOException {
        Set<String> validItems = allValidContractItemIds();
        Set<String> validStructures = allValidContractStructureIds();

        for (String name : EXPECTED_V65_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v65AdvDir.resolve(name + ".json"));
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
                    }
                    default -> throw new AssertionError("Unhandled V65 trigger: " + trigger);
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
    void v65CoverageMatches8Weapons8Charms4MusicDiscsMega11And4FunctionalMachines() throws IOException {
        // 1. 8/8 Boss Weapons (8 AND groups)
        JsonObject weapons = parseNoBom(v65AdvDir.resolve("eight_boss_weapons.json"));
        assertEquals("challenge", weapons.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(ALL_8_BOSS_WEAPON_IDS, extractInventoryItemPaths(weapons));
        assertEquals(8, weapons.getAsJsonArray("requirements").size());

        // 2. 8/8 Boss Charms (8 AND groups)
        JsonObject charms = parseNoBom(v65AdvDir.resolve("eight_boss_charms.json"));
        assertEquals("challenge", charms.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(ALL_8_BOSS_CHARM_IDS, extractInventoryItemPaths(charms));
        assertEquals(8, charms.getAsJsonArray("requirements").size());

        // 3. 4/4 Music Discs (4 AND groups)
        JsonObject discs = parseNoBom(v65AdvDir.resolve("collect_latex_music_discs.json"));
        assertEquals("challenge", discs.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(ALL_4_MUSIC_DISC_IDS, extractInventoryItemPaths(discs));
        assertEquals(4, discs.getAsJsonArray("requirements").size());

        // 4. Mega-Monument #11 Velvet Imperial Palace
        JsonObject palace = parseNoBom(v65AdvDir.resolve("discover_velvet_imperial_palace.json"));
        assertEquals(Set.of("mega_velvet_imperial_palace"), extractStructurePaths(palace));

        // 5. Functional Machine 1: Resonance Beacon (OR placed/inventory)
        JsonObject beacon = parseNoBom(v65AdvDir.resolve("activate_resonance_beacon.json"));
        assertEquals(Set.of("latex_resonance_beacon"), extractPlacedBlockPaths(beacon));
        assertEquals(Set.of("latex_resonance_beacon"), extractInventoryItemPaths(beacon));
        assertEquals(1, beacon.getAsJsonArray("requirements").size());

        // 6. Functional Machine 2: Velvet Alchemy Cauldron (AND cauldron + any elixir/tea)
        JsonObject cauldron = parseNoBom(v65AdvDir.resolve("brew_velvet_cauldron.json"));
        assertEquals(Set.of("velvet_alchemy_cauldron"), extractPlacedBlockPaths(cauldron));
        assertEquals(CAULDRON_ELIXIR_IDS, extractInventoryItemPaths(cauldron));
        assertEquals(2, cauldron.getAsJsonArray("requirements").size());

        // 7. Functional Machine 3: Amethyst Crystal Anvil (AND anvil + repair material)
        JsonObject anvil = parseNoBom(v65AdvDir.resolve("repair_amethyst_anvil.json"));
        assertEquals(Set.of("amethyst_crystal_anvil"), extractPlacedBlockPaths(anvil));
        assertEquals(ANVIL_REPAIR_MATERIAL_IDS, extractInventoryItemPaths(anvil));
        assertEquals(2, anvil.getAsJsonArray("requirements").size());

        // 8. Functional Machine 4: Obsidian Portal Waystone
        JsonObject waystone = parseNoBom(v65AdvDir.resolve("place_portal_waystone.json"));
        assertEquals(Set.of("obsidian_portal_waystone"), extractPlacedBlockPaths(waystone));
        assertEquals(1, waystone.getAsJsonArray("requirements").size());
    }

    @Test
    void langFragmentHasZeroBomFullEnItParityAndNaturalItalianForAll16Keys() throws IOException {
        assertTrue(Files.isRegularFile(langFragmentPath), "Missing lang fragment: " + langFragmentPath);
        JsonObject fragment = parseNoBom(langFragmentPath);
        assertTrue(fragment.has("en_us") && fragment.get("en_us").isJsonObject(), "Missing en_us object in fragment");
        assertTrue(fragment.has("it_it") && fragment.get("it_it").isJsonObject(), "Missing it_it object in fragment");

        JsonObject enUs = fragment.getAsJsonObject("en_us");
        JsonObject itIt = fragment.getAsJsonObject("it_it");
        assertEquals(enUs.keySet(), itIt.keySet(), "Fragment en_us and it_it must have 100% key parity");

        Set<String> expectedKeys = new LinkedHashSet<>();
        for (String name : EXPECTED_V65_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v65AdvDir.resolve(name + ".json"));
            JsonObject display = adv.getAsJsonObject("display");
            expectedKeys.add(display.getAsJsonObject("title").get("translate").getAsString());
            expectedKeys.add(display.getAsJsonObject("description").get("translate").getAsString());
        }
        assertEquals(16, expectedKeys.size());
        assertEquals(expectedKeys, enUs.keySet(),
                "Fragment must contain exact 16 title/description keys for all 8 V8 advancements");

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
        ids.addAll(ALL_8_BOSS_WEAPON_IDS);
        ids.addAll(ALL_8_BOSS_CHARM_IDS);
        ids.addAll(ALL_4_MUSIC_DISC_IDS);
        ids.addAll(V65_MACHINE_AND_ARCH_IDS);
        return ids;
    }

    private static Set<String> allValidContractStructureIds() {
        Set<String> ids = new HashSet<>(ModIdsV2.STRUCTURE_IDS);
        ids.addAll(V65_MEGA_STRUCTURES);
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
