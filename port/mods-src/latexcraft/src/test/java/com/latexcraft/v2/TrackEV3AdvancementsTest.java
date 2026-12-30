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
import com.latexcraft.v2.mob.v3.ModBossTrophiesV3;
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
 * Pure-Java verification suite for all 8 Track-E / Track-F V3 MC 26.4 Advancements under
 * {@code data/latexcraft/advancement/v3/} and their bilingual EN/IT localization fragment
 * {@code src/test/resources/_fragments/_mc_adv_v3_lang.json}.
 */
class TrackEV3AdvancementsTest {

    private static final List<String> EXPECTED_V3_ADVANCEMENTS = List.of(
            "aquatic_depths_explorer",
            "mega_dungeon_delver",
            "slay_abyssal_sovereign",
            "slay_cavern_brood_mother",
            "slay_chrome_architect_warden",
            "slay_crimson_seraph_hydra",
            "sovereign_of_the_abyss",
            "tentacle_survivor"
    );

    private static final Map<String, String> BOSS_ADVANCEMENT_TO_ENTITY = Map.of(
            "slay_abyssal_sovereign", ModBossTrophiesV3.ABYSSAL_TENTACLE_SOVEREIGN,
            "slay_cavern_brood_mother", ModBossTrophiesV3.CAVERN_BROOD_MOTHER,
            "slay_chrome_architect_warden", ModBossTrophiesV3.CHROME_ARCHITECT_WARDEN,
            "slay_crimson_seraph_hydra", ModBossTrophiesV3.CRIMSON_SERAPH_HYDRA
    );

    private static final Set<String> EXPECTED_MEGA_DUNGEONS = Set.of(
            ModIdsV2.MEGA_SUNKEN_SOVEREIGN_BASILICA,
            ModIdsV2.MEGA_ABYSSAL_BROOD_HIVE,
            ModIdsV2.MEGA_PRIME_CONTAINMENT_NEXUS,
            ModIdsV2.MEGA_CRIMSON_SERAPH_SANCTUARY,
            ModIdsV2.MEGA_GRAND_LATEX_REFINERY_COMPLEX,
            ModIdsV2.MEGA_ABYSSAL_LABYRINTH_VAULT
    );

    private static final Set<String> EXPECTED_AQUATIC_BIOMES = Set.of(
            ModIdsV2.PEARLESCENT_LATEX_MARSH,
            ModIdsV2.LATEX_BASIN
    );

    private static final Set<String> VALID_FRAMES = Set.of("task", "goal", "challenge");

    private static final Set<String> VALID_TRIGGERS = Set.of(
            "minecraft:player_killed_entity",
            "minecraft:inventory_changed",
            "minecraft:location"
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
    private static Path v3AdvDir;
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
        v3AdvDir = advRoot.resolve("v3");
        langFragmentPath = moduleRoot.resolve("src/test/resources/_fragments/_mc_adv_v3_lang.json");
    }

    @Test
    void all8V3AdvancementsExistWithZeroBomValidDisplayAndAcyclicParentChain() throws IOException {
        assertTrue(Files.isDirectory(v3AdvDir), "Missing v3 advancement directory: " + v3AdvDir);
        List<Path> v3Files;
        try (Stream<Path> walk = Files.walk(v3AdvDir)) {
            v3Files = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }

        List<String> actualNames = v3Files.stream()
                .map(p -> stripJson(v3AdvDir.relativize(p).toString().replace('\\', '/')))
                .toList();
        assertEquals(EXPECTED_V3_ADVANCEMENTS, actualNames,
                "Expected exact 8 V3 advancements under data/latexcraft/advancement/v3/");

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

        Set<String> validItems = allValidItemIds();
        for (Path p : v3Files) {
            String name = stripJson(p.getFileName().toString());
            String fullStem = "v3/" + name;
            JsonObject adv = parseNoBom(p);

            // Display, icon, frame, title & description keys
            assertTrue(adv.has("display") && adv.get("display").isJsonObject(), "Missing display in " + fullStem);
            JsonObject display = adv.getAsJsonObject("display");
            JsonObject icon = display.getAsJsonObject("icon");
            assertNotNull(icon, "Missing display.icon in " + fullStem);
            String iconId = icon.get("id").getAsString();
            assertTrue(iconId.startsWith("latexcraft:"), "Icon must be latexcraft:* in " + fullStem + ", got " + iconId);
            assertTrue(validItems.contains(iconId.substring("latexcraft:".length())),
                    "Unknown icon item ID in " + fullStem + ": " + iconId);

            String frame = display.get("frame").getAsString();
            assertTrue(VALID_FRAMES.contains(frame), "Invalid display.frame '" + frame + "' in " + fullStem);

            String titleKey = display.getAsJsonObject("title").get("translate").getAsString();
            String descKey = display.getAsJsonObject("description").get("translate").getAsString();
            assertEquals("advancement.latexcraft." + name + ".title", titleKey);
            assertEquals("advancement.latexcraft." + name + ".description", descKey);

            // Non-null parent reaching latexcraft:root without cycles
            assertTrue(parentOf.containsKey(fullStem), "V3 advancement must declare a parent: " + fullStem);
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
    void all8V3AdvancementsHaveValidMc264PredicatesRequirementsAndRegistryReferences() throws IOException {
        Set<String> validItems = allValidItemIds();
        Set<String> validEntities = Set.copyOf(ModIdsV2.ENTITY_IDS);
        Set<String> validStructures = Set.copyOf(ModIdsV2.STRUCTURE_IDS);
        Set<String> validBiomes = Set.copyOf(ModIdsV2.BIOME_IDS);

        for (String name : EXPECTED_V3_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v3AdvDir.resolve(name + ".json"));
            assertTrue(adv.has("criteria") && adv.get("criteria").isJsonObject(), "Missing criteria in " + name);
            JsonObject criteria = adv.getAsJsonObject("criteria");
            assertFalse(criteria.isEmpty(), "Empty criteria in " + name);

            for (Map.Entry<String, JsonElement> entry : criteria.entrySet()) {
                String critKey = entry.getKey();
                JsonObject critObj = entry.getValue().getAsJsonObject();
                String trigger = critObj.get("trigger").getAsString();
                assertTrue(VALID_TRIGGERS.contains(trigger),
                        "Unexpected trigger '" + trigger + "' in " + name + "/" + critKey);
                JsonObject cond = critObj.getAsJsonObject("conditions");
                assertNotNull(cond, "Missing conditions in " + name + "/" + critKey);

                switch (trigger) {
                    case "minecraft:player_killed_entity" -> {
                        JsonObject entity = cond.getAsJsonObject("entity");
                        assertEquals("minecraft:entity_properties", entity.get("type").getAsString());
                        assertEquals("this", entity.get("entity").getAsString());
                        String entityType = entity.getAsJsonObject("predicate")
                                .get("minecraft:entity_type").getAsString();
                        assertTrue(entityType.startsWith("latexcraft:"),
                                "Expected latexcraft entity in " + name + "/" + critKey + ", got " + entityType);
                        String entityPath = entityType.substring("latexcraft:".length());
                        assertTrue(validEntities.contains(entityPath),
                                "Unknown entity ID '" + entityType + "' in " + name);
                    }
                    case "minecraft:inventory_changed" -> {
                        JsonArray items = cond.getAsJsonArray("items");
                        assertFalse(items.isEmpty(), "Empty items array in " + name + "/" + critKey);
                        for (JsonElement itemPred : items) {
                            String itemId = itemPred.getAsJsonObject().get("items").getAsString();
                            assertTrue(itemId.startsWith("latexcraft:"),
                                    "Expected latexcraft item in " + name + "/" + critKey + ", got " + itemId);
                            String itemPath = itemId.substring("latexcraft:".length());
                            assertTrue(validItems.contains(itemPath),
                                    "Unknown item ID '" + itemId + "' in " + name);
                        }
                    }
                    case "minecraft:location" -> {
                        JsonObject player = cond.getAsJsonObject("player");
                        assertEquals("minecraft:entity_properties", player.get("type").getAsString());
                        assertEquals("this", player.get("entity").getAsString());
                        JsonObject loc = player.getAsJsonObject("predicate").getAsJsonObject("minecraft:location");
                        assertNotNull(loc, "Missing predicate.minecraft:location in " + name + "/" + critKey);
                        assertTrue(loc.has("structures") || loc.has("biomes"),
                                "Location predicate must specify structures or biomes in " + name + "/" + critKey);
                        if (loc.has("structures")) {
                            String structId = loc.get("structures").getAsString();
                            assertTrue(structId.startsWith("latexcraft:"));
                            String structPath = structId.substring("latexcraft:".length());
                            assertTrue(validStructures.contains(structPath),
                                    "Unknown structure ID '" + structId + "' in " + name);
                            assertTrue(Files.isRegularFile(dataRoot.resolve("worldgen/structure/" + structPath + ".json")),
                                    "Missing worldgen structure JSON for " + structId);
                        }
                        if (loc.has("biomes")) {
                            String biomeId = loc.get("biomes").getAsString();
                            assertTrue(biomeId.startsWith("latexcraft:"));
                            String biomePath = biomeId.substring("latexcraft:".length());
                            assertTrue(validBiomes.contains(biomePath),
                                    "Unknown biome ID '" + biomeId + "' in " + name);
                            assertTrue(Files.isRegularFile(dataRoot.resolve("worldgen/biome/" + biomePath + ".json")),
                                    "Missing worldgen biome JSON for " + biomeId);
                        }
                    }
                    default -> throw new AssertionError("Unhandled trigger " + trigger);
                }
            }

            // Requirements must reference every defined criterion cleanly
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
    void bossTrophyAquaticTentacleAndMegaDungeonCoverageMatchesTrackEAndTrackFContracts() throws IOException {
        // 1. All 4 dedicated multi-phase boss kill advancements match BOSS_ENTITY_IDS & BOSS_TO_TROPHY_ID
        Set<String> coveredBosses = new HashSet<>();
        for (Map.Entry<String, String> entry : BOSS_ADVANCEMENT_TO_ENTITY.entrySet()) {
            JsonObject adv = parseNoBom(v3AdvDir.resolve(entry.getKey() + ".json"));
            assertEquals("challenge", adv.getAsJsonObject("display").get("frame").getAsString());
            String expectedIcon = "latexcraft:" + ModBossTrophiesV3.BOSS_TO_TROPHY_ID.get(entry.getValue());
            assertEquals(expectedIcon, adv.getAsJsonObject("display").getAsJsonObject("icon").get("id").getAsString());
            Set<String> killedEntities = extractKilledEntityPaths(adv);
            assertEquals(Set.of(entry.getValue()), killedEntities,
                    "Boss advancement " + entry.getKey() + " must target exact boss " + entry.getValue());
            coveredBosses.addAll(killedEntities);
        }
        assertEquals(Set.copyOf(ModBossTrophiesV3.BOSS_ENTITY_IDS), coveredBosses,
                "4 boss-kill advancements must cover all 4 ModBossTrophiesV3.BOSS_ENTITY_IDS");

        // 2. sovereign_of_the_abyss requires ALL 4 Epic Boss Trophies (AND semantics: 4 singleton groups)
        JsonObject sovereign = parseNoBom(v3AdvDir.resolve("sovereign_of_the_abyss.json"));
        assertEquals("challenge", sovereign.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(Set.copyOf(ModBossTrophiesV3.TROPHY_IDS), extractInventoryItemPaths(sovereign),
                "sovereign_of_the_abyss must require all 4 boss trophies");
        JsonArray sovReqs = sovereign.getAsJsonArray("requirements");
        assertEquals(4, sovReqs.size(), "sovereign_of_the_abyss must require ALL 4 trophies (4 AND groups)");
        for (JsonElement g : sovReqs) {
            assertEquals(1, g.getAsJsonArray().size());
        }

        // 3. aquatic_depths_explorer covers all 4 aquatic species OR both aquatic biomes (1 OR group of 6)
        JsonObject aquatic = parseNoBom(v3AdvDir.resolve("aquatic_depths_explorer.json"));
        assertEquals(Set.copyOf(ModBossTrophiesV3.AQUATIC_ENTITY_IDS), extractKilledEntityPaths(aquatic),
                "aquatic_depths_explorer must include all 4 aquatic species");
        assertEquals(EXPECTED_AQUATIC_BIOMES, extractLocationPaths(aquatic, "biomes"),
                "aquatic_depths_explorer must include pearlescent_latex_marsh and latex_basin");
        JsonArray aqReqs = aquatic.getAsJsonArray("requirements");
        assertEquals(1, aqReqs.size(), "aquatic_depths_explorer must use OR semantics (single requirement group)");
        assertEquals(6, aqReqs.get(0).getAsJsonArray().size());

        // 4. tentacle_survivor covers all 3 tentacle horrors (1 OR group of 3)
        JsonObject tentacle = parseNoBom(v3AdvDir.resolve("tentacle_survivor.json"));
        assertEquals(Set.copyOf(ModBossTrophiesV3.TENTACLE_ENTITY_IDS), extractKilledEntityPaths(tentacle),
                "tentacle_survivor must include all 3 tentacle horror species");
        JsonArray tentReqs = tentacle.getAsJsonArray("requirements");
        assertEquals(1, tentReqs.size(), "tentacle_survivor must use OR semantics (single requirement group)");
        assertEquals(3, tentReqs.get(0).getAsJsonArray().size());

        // 5. mega_dungeon_delver covers all 6 Track-F Mega-Dungeons (1 OR group of 6)
        JsonObject mega = parseNoBom(v3AdvDir.resolve("mega_dungeon_delver.json"));
        assertEquals(EXPECTED_MEGA_DUNGEONS, extractLocationPaths(mega, "structures"),
                "mega_dungeon_delver must include all 6 Mega-Dungeons");
        JsonArray megaReqs = mega.getAsJsonArray("requirements");
        assertEquals(1, megaReqs.size(), "mega_dungeon_delver must use OR semantics (single requirement group)");
        assertEquals(6, megaReqs.get(0).getAsJsonArray().size());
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
        for (String name : EXPECTED_V3_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v3AdvDir.resolve(name + ".json"));
            JsonObject display = adv.getAsJsonObject("display");
            expectedKeys.add(display.getAsJsonObject("title").get("translate").getAsString());
            expectedKeys.add(display.getAsJsonObject("description").get("translate").getAsString());
        }
        assertEquals(16, expectedKeys.size());
        assertEquals(expectedKeys, enUs.keySet(),
                "Fragment must contain exact 16 title/description keys for all 8 V3 advancements");

        for (String key : expectedKeys) {
            String enVal = enUs.get(key).getAsString();
            String itVal = itIt.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank en_us value for " + key);
            assertFalse(itVal.isBlank(), "Blank it_it value for " + key);
            assertFalse(enVal.equals(itVal), "Untranslated identical EN==IT value for " + key + ": " + itVal);
            assertEquals(extractFormatSpecs(enVal), extractFormatSpecs(itVal),
                    "Format specifier mismatch for " + key);
            assertFalse(ENGLISH_STOPWORD_PATTERN.matcher(itVal).find(),
                    "English stopword leftover in it_it for " + key + ": " + itVal);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static Set<String> allValidItemIds() {
        Set<String> ids = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        ids.addAll(ModIdsV2.ALL_V2_ITEM_ID_SET);
        return ids;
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
                    String full = itemPred.getAsJsonObject().get("items").getAsString();
                    out.add(full.substring("latexcraft:".length()));
                }
            }
        }
        return out;
    }

    private static Set<String> extractLocationPaths(JsonObject adv, String field) {
        Set<String> out = new LinkedHashSet<>();
        for (Map.Entry<String, JsonElement> e : adv.getAsJsonObject("criteria").entrySet()) {
            JsonObject c = e.getValue().getAsJsonObject();
            if ("minecraft:location".equals(c.get("trigger").getAsString())) {
                JsonObject loc = c.getAsJsonObject("conditions")
                        .getAsJsonObject("player")
                        .getAsJsonObject("predicate")
                        .getAsJsonObject("minecraft:location");
                if (loc.has(field)) {
                    String full = loc.get(field).getAsString();
                    out.add(full.substring("latexcraft:".length()));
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
