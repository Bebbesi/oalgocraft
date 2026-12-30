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
 * Pure-Java verification suite for all 6 Track-G / Track-H V4 MC 26.4 Advancements under
 * {@code data/latexcraft/advancement/v4/} and their bilingual EN/IT localization fragment
 * {@code src/test/resources/_fragments/_v61_adv_lang.json}.
 */
class TrackGV4AdvancementsTest {

    private static final List<String> EXPECTED_V4_ADVANCEMENTS = List.of(
            "complete_relic_arsenal",
            "forge_abyssal_whip",
            "forge_arc_lance",
            "forge_crimson_glaive",
            "forge_crystal_fang",
            "master_architect_decor"
    );

    private static final Map<String, String> WEAPON_ADVANCEMENT_TO_ITEM = Map.of(
            "forge_abyssal_whip", "sovereign_abyssal_whip",
            "forge_crystal_fang", "broodmother_crystal_fang",
            "forge_arc_lance", "architect_arc_lance",
            "forge_crimson_glaive", "seraph_crimson_glaive"
    );

    private static final Map<String, String> EXPECTED_V4_PARENTS = Map.of(
            "forge_abyssal_whip", "v3/slay_abyssal_sovereign",
            "forge_crystal_fang", "v3/slay_cavern_brood_mother",
            "forge_arc_lance", "v3/slay_chrome_architect_warden",
            "forge_crimson_glaive", "v3/slay_crimson_seraph_hydra",
            "complete_relic_arsenal", "v3/sovereign_of_the_abyss",
            "master_architect_decor", "v2/p5_containment_lab_architect"
    );

    private static final Set<String> TRACK_G_WEAPON_IDS = Set.of(
            "sovereign_abyssal_whip",
            "broodmother_crystal_fang",
            "architect_arc_lance",
            "seraph_crimson_glaive"
    );

    private static final Set<String> TRACK_G_PEDESTAL_IDS = Set.of(
            "obsidian_relic_pedestal",
            "sovereign_crown_pedestal",
            "broodmother_heart_pedestal",
            "architect_core_pedestal",
            "seraph_halo_pedestal"
    );

    private static final Set<String> TRACK_H_GOTHIC_DECOR_IDS = Set.of(
            "rose_stained_glass_window",
            "violet_stained_glass_window",
            "obsidian_gargoyle_statue",
            "latex_crystal_chandelier",
            "crimson_crystal_brazier",
            "amethyst_crystal_brazier",
            "carved_obsidian_arch_trim",
            "gilded_basalt_candelabra"
    );

    private static final Set<String> TRACK_H_LAB_FURNITURE_IDS = Set.of(
            "bubbling_specimen_tube",
            "latex_holo_projector",
            "industrial_pressure_gauge",
            "neon_containment_sign",
            "velvet_lounge_sofa",
            "obsidian_sovereign_throne",
            "chrome_lab_desk",
            "glossy_display_plinth"
    );

    private static final Set<String> VALID_FRAMES = Set.of("task", "goal", "challenge");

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
    private static Path v4AdvDir;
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
        v4AdvDir = advRoot.resolve("v4");
        langFragmentPath = moduleRoot.resolve("src/test/resources/_fragments/_v61_adv_lang.json");
    }

    @Test
    void all6V4AdvancementsExistWithZeroBomValidDisplayAndAcyclicParentChain() throws IOException {
        assertTrue(Files.isDirectory(v4AdvDir), "Missing v4 advancement directory: " + v4AdvDir);
        List<Path> v4Files;
        try (Stream<Path> walk = Files.walk(v4AdvDir)) {
            v4Files = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }

        List<String> actualNames = v4Files.stream()
                .map(p -> stripJson(v4AdvDir.relativize(p).toString().replace('\\', '/')))
                .toList();
        assertEquals(EXPECTED_V4_ADVANCEMENTS, actualNames,
                "Expected exact 6 V4 advancements under data/latexcraft/advancement/v4/");

        // Build complete parent map across all advancements in the mod to validate transitive ancestry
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
        for (Path p : v4Files) {
            String name = stripJson(p.getFileName().toString());
            String fullStem = "v4/" + name;
            JsonObject adv = parseNoBom(p);

            // Display, icon, frame, title & description keys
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

            // Expected parent and acyclic chain terminating at latexcraft:root
            assertEquals(EXPECTED_V4_PARENTS.get(name), parentOf.get(fullStem),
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

            // Positive XP reward
            assertTrue(adv.has("rewards") && adv.getAsJsonObject("rewards").get("experience").getAsInt() > 0,
                    "Expected positive experience reward in " + fullStem);
        }
    }

    @Test
    void all6V4AdvancementsHaveValidMc264InventoryPredicatesRequirementsAndItemContractRefs() throws IOException {
        Set<String> validItems = allValidContractItemIds();

        for (String name : EXPECTED_V4_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v4AdvDir.resolve(name + ".json"));
            assertTrue(adv.has("criteria") && adv.get("criteria").isJsonObject(), "Missing criteria in " + name);
            JsonObject criteria = adv.getAsJsonObject("criteria");
            assertFalse(criteria.isEmpty(), "Empty criteria in " + name);

            for (Map.Entry<String, JsonElement> entry : criteria.entrySet()) {
                String critKey = entry.getKey();
                JsonObject critObj = entry.getValue().getAsJsonObject();
                assertEquals("minecraft:inventory_changed", critObj.get("trigger").getAsString(),
                        "Expected minecraft:inventory_changed trigger in " + name + "/" + critKey);
                JsonObject cond = critObj.getAsJsonObject("conditions");
                assertNotNull(cond, "Missing conditions in " + name + "/" + critKey);
                JsonArray itemsArr = cond.getAsJsonArray("items");
                assertNotNull(itemsArr, "Missing conditions.items array in " + name + "/" + critKey);
                assertFalse(itemsArr.isEmpty(), "Empty conditions.items array in " + name + "/" + critKey);

                for (JsonElement itemPredEl : itemsArr) {
                    JsonObject itemPred = itemPredEl.getAsJsonObject();
                    assertTrue(itemPred.has("items"), "Missing predicate 'items' in " + name + "/" + critKey);
                    List<String> itemIds = extractPredicateItems(itemPred.get("items"));
                    assertFalse(itemIds.isEmpty(), "Empty item list in " + name + "/" + critKey);
                    for (String itemId : itemIds) {
                        assertTrue(itemId.startsWith("latexcraft:"),
                                "Expected latexcraft:* item in " + name + "/" + critKey + ", got " + itemId);
                        String path = itemId.substring("latexcraft:".length());
                        assertTrue(ModIdsV2.isValidPath(path) && validItems.contains(path),
                                "Unknown item ID '" + itemId + "' in " + name + "/" + critKey);
                    }
                }
            }

            // Requirements must cover every defined criterion cleanly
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
    void weaponArsenalAndPedestalDecorCoverageMatchesTrackGAndTrackHContracts() throws IOException {
        // 1. All 4 individual weapon advancements cover all 4 Signature Boss Weapons 1:1 with matching icons
        Set<String> coveredWeapons = new HashSet<>();
        for (Map.Entry<String, String> entry : WEAPON_ADVANCEMENT_TO_ITEM.entrySet()) {
            JsonObject adv = parseNoBom(v4AdvDir.resolve(entry.getKey() + ".json"));
            assertEquals("goal", adv.getAsJsonObject("display").get("frame").getAsString());
            assertEquals("latexcraft:" + entry.getValue(),
                    adv.getAsJsonObject("display").getAsJsonObject("icon").get("id").getAsString());
            Set<String> items = extractAllInventoryItemPaths(adv);
            assertEquals(Set.of(entry.getValue()), items,
                    "Weapon advancement " + entry.getKey() + " must target exact weapon " + entry.getValue());
            coveredWeapons.addAll(items);
        }
        assertEquals(TRACK_G_WEAPON_IDS, coveredWeapons,
                "4 forge_* advancements must cover all 4 Track-G Signature Boss Weapons");

        // 2. complete_relic_arsenal is a challenge requiring ALL 4 Signature Boss Weapons (AND: 4 singleton groups)
        JsonObject arsenal = parseNoBom(v4AdvDir.resolve("complete_relic_arsenal.json"));
        assertEquals("challenge", arsenal.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(TRACK_G_WEAPON_IDS, extractAllInventoryItemPaths(arsenal),
                "complete_relic_arsenal must require all 4 Signature Boss Weapons");
        JsonArray arsenalReqs = arsenal.getAsJsonArray("requirements");
        assertEquals(4, arsenalReqs.size(), "complete_relic_arsenal must use AND semantics across 4 weapons");
        for (JsonElement g : arsenalReqs) {
            assertEquals(1, g.getAsJsonArray().size());
        }

        // 3. master_architect_decor is a goal covering all 5 pedestals + 8 gothic + 8 lab decor (OR: 1 group of 3)
        JsonObject decor = parseNoBom(v4AdvDir.resolve("master_architect_decor.json"));
        assertEquals("goal", decor.getAsJsonObject("display").get("frame").getAsString());
        JsonObject decorCriteria = decor.getAsJsonObject("criteria");
        assertEquals(TRACK_G_PEDESTAL_IDS,
                extractCriterionItemPaths(decorCriteria.getAsJsonObject("any_boss_trophy_pedestal")));
        assertEquals(TRACK_H_GOTHIC_DECOR_IDS,
                extractCriterionItemPaths(decorCriteria.getAsJsonObject("any_gothic_cathedral_decor")));
        assertEquals(TRACK_H_LAB_FURNITURE_IDS,
                extractCriterionItemPaths(decorCriteria.getAsJsonObject("any_lab_lounge_furniture")));
        Set<String> expectedAll21Decor = new LinkedHashSet<>();
        expectedAll21Decor.addAll(TRACK_G_PEDESTAL_IDS);
        expectedAll21Decor.addAll(TRACK_H_GOTHIC_DECOR_IDS);
        expectedAll21Decor.addAll(TRACK_H_LAB_FURNITURE_IDS);
        assertEquals(21, expectedAll21Decor.size());
        assertEquals(expectedAll21Decor, extractAllInventoryItemPaths(decor),
                "master_architect_decor must cover all 21 pedestals + gothic + lab decor items");
        JsonArray decorReqs = decor.getAsJsonArray("requirements");
        assertEquals(1, decorReqs.size(), "master_architect_decor must use OR semantics (single requirement group)");
        assertEquals(3, decorReqs.get(0).getAsJsonArray().size());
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
        for (String name : EXPECTED_V4_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v4AdvDir.resolve(name + ".json"));
            JsonObject display = adv.getAsJsonObject("display");
            expectedKeys.add(display.getAsJsonObject("title").get("translate").getAsString());
            expectedKeys.add(display.getAsJsonObject("description").get("translate").getAsString());
        }
        assertEquals(12, expectedKeys.size());
        assertEquals(expectedKeys, enUs.keySet(),
                "Fragment must contain exact 12 title/description keys for all 6 V4 advancements");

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
        ids.addAll(TRACK_G_WEAPON_IDS);
        ids.addAll(TRACK_G_PEDESTAL_IDS);
        ids.addAll(TRACK_H_GOTHIC_DECOR_IDS);
        ids.addAll(TRACK_H_LAB_FURNITURE_IDS);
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

    private static Set<String> extractCriterionItemPaths(JsonObject criterion) {
        Set<String> out = new LinkedHashSet<>();
        for (JsonElement itemPred : criterion.getAsJsonObject("conditions").getAsJsonArray("items")) {
            for (String full : extractPredicateItems(itemPred.getAsJsonObject().get("items"))) {
                out.add(full.substring("latexcraft:".length()));
            }
        }
        return out;
    }

    private static Set<String> extractAllInventoryItemPaths(JsonObject adv) {
        Set<String> out = new LinkedHashSet<>();
        for (Map.Entry<String, JsonElement> e : adv.getAsJsonObject("criteria").entrySet()) {
            JsonObject c = e.getValue().getAsJsonObject();
            if ("minecraft:inventory_changed".equals(c.get("trigger").getAsString())) {
                out.addAll(extractCriterionItemPaths(c));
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
