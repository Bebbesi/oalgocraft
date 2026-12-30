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
 * Pure-Java verification suite for all 8 Track-P V6 MC 26.4 Advancements under
 * {@code data/latexcraft/advancement/v6/} and their bilingual EN/IT localization fragment
 * {@code src/test/resources/_fragments/_v63_adv_lang.json}.
 */
class TrackPV6AdvancementsTest {

    private static final List<String> EXPECTED_V6_ADVANCEMENTS = List.of(
            "conqueror_of_all_sovereigns",
            "discover_empress_palace",
            "discover_titan_foundry",
            "equip_sovereign_armor",
            "invoke_boss_altar",
            "master_latex_alchemist",
            "slay_obsidian_empress",
            "slay_titan_colossus"
    );

    private static final Map<String, String> EXPECTED_V6_PARENTS = Map.of(
            "slay_obsidian_empress", "v2_defeat_leviathan",
            "slay_titan_colossus", "v2_defeat_leviathan",
            "invoke_boss_altar", "v2_defeat_leviathan",
            "equip_sovereign_armor", "armored_rubber_steel",
            "master_latex_alchemist", "v2_enter_dimension",
            "conqueror_of_all_sovereigns", "v3/sovereign_of_the_abyss",
            "discover_empress_palace", "v3/mega_dungeon_delver",
            "discover_titan_foundry", "v3/mega_dungeon_delver"
    );

    private static final Set<String> V63_BOSS_ENTITY_IDS = Set.of(
            "abyssal_obsidian_empress",
            "vulcanized_titan_colossus"
    );

    private static final Set<String> V63_NEW_TROPHY_IDS = Set.of(
            "empress_obsidian_diadem",
            "colossus_vulcan_heart"
    );

    private static final Set<String> V63_CATALYST_IDS = Set.of(
            "abyssal_sovereign_idol",
            "broodmother_egg_catalyst",
            "architect_override_key",
            "seraph_crimson_chalice",
            "empress_obsidian_seal",
            "colossus_vulcan_core"
    );

    private static final Map<String, String> V63_ARMOR_SLOTS = Map.of(
            "head", "sovereign_abyssal_helmet",
            "chest", "sovereign_abyssal_chestplate",
            "legs", "sovereign_abyssal_leggings",
            "feet", "sovereign_abyssal_boots"
    );

    private static final Set<String> V63_ALCHEMY_IDS = Set.of(
            "elixir_velvet_swiftness",
            "elixir_abyssal_depths",
            "elixir_obsidian_aegis",
            "elixir_seraph_levitation",
            "candied_resin_amber",
            "luminous_lotus_tea"
    );

    private static final Set<String> V63_MEGA_PALACE_STRUCTURES = Set.of(
            "mega_obsidian_empress_palace",
            "mega_vulcanized_titan_foundry"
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
    private static Path v6AdvDir;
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
        v6AdvDir = advRoot.resolve("v6");
        langFragmentPath = moduleRoot.resolve("src/test/resources/_fragments/_v63_adv_lang.json");
    }

    @Test
    void all8V6AdvancementsExistWithZeroBomValidDisplayAndAcyclicParentChain() throws IOException {
        assertTrue(Files.isDirectory(v6AdvDir), "Missing v6 advancement directory: " + v6AdvDir);
        List<Path> v6Files;
        try (Stream<Path> walk = Files.walk(v6AdvDir)) {
            v6Files = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }

        List<String> actualNames = v6Files.stream()
                .map(p -> stripJson(v6AdvDir.relativize(p).toString().replace('\\', '/')))
                .toList();
        assertEquals(EXPECTED_V6_ADVANCEMENTS, actualNames,
                "Expected exact 8 V6 advancements under data/latexcraft/advancement/v6/");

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
        for (Path p : v6Files) {
            String name = stripJson(p.getFileName().toString());
            String fullStem = "v6/" + name;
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

            assertEquals(EXPECTED_V6_PARENTS.get(name), parentOf.get(fullStem),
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
    void all8V6AdvancementsHaveValidMc264TriggersPredicatesRequirementsAndContractRefs() throws IOException {
        Set<String> validItems = allValidContractItemIds();
        Set<String> validEntities = allValidContractEntityIds();
        Set<String> validStructures = allValidContractStructureIds();

        for (String name : EXPECTED_V6_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v6AdvDir.resolve(name + ".json"));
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
                    default -> throw new AssertionError("Unhandled V6 trigger: " + trigger);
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
    void v6CoverageMatchesBosses56AltarArmorAlchemySixTrophiesAndMegaPalacesContracts() throws IOException {
        // 1. Boss 5 & Boss 6 kill advancements
        JsonObject empress = parseNoBom(v6AdvDir.resolve("slay_obsidian_empress.json"));
        assertEquals("challenge", empress.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(Set.of("abyssal_obsidian_empress"), extractKilledEntityPaths(empress));

        JsonObject colossus = parseNoBom(v6AdvDir.resolve("slay_titan_colossus.json"));
        assertEquals("challenge", colossus.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(Set.of("vulcanized_titan_colossus"), extractKilledEntityPaths(colossus));

        // 2. invoke_boss_altar covers sovereign_summon_altar + all 6 Boss Summoning Catalysts
        JsonObject altar = parseNoBom(v6AdvDir.resolve("invoke_boss_altar.json"));
        assertEquals(Set.of("sovereign_summon_altar"), extractPlacedBlockPaths(altar));
        assertEquals(V63_CATALYST_IDS, extractInventoryItemPaths(altar));
        assertEquals(2, altar.getAsJsonArray("requirements").size());

        // 3. equip_sovereign_armor checks all 4 armor slots simultaneously via minecraft:equipment
        JsonObject armor = parseNoBom(v6AdvDir.resolve("equip_sovereign_armor.json"));
        assertEquals("challenge", armor.getAsJsonObject("display").get("frame").getAsString());
        JsonObject eq = armor.getAsJsonObject("criteria")
                .getAsJsonObject("wearing_sovereign_abyssal_set")
                .getAsJsonObject("conditions")
                .getAsJsonObject("player")
                .getAsJsonObject("predicate")
                .getAsJsonObject("minecraft:equipment");
        assertEquals(V63_ARMOR_SLOTS.keySet(), eq.keySet());
        for (Map.Entry<String, String> slot : V63_ARMOR_SLOTS.entrySet()) {
            assertEquals("latexcraft:" + slot.getValue(),
                    eq.getAsJsonObject(slot.getKey()).get("items").getAsString());
        }

        // 4. master_latex_alchemist requires all 6 elixirs & delicacies (6 AND groups)
        JsonObject alchemy = parseNoBom(v6AdvDir.resolve("master_latex_alchemist.json"));
        assertEquals("challenge", alchemy.getAsJsonObject("display").get("frame").getAsString());
        assertEquals(V63_ALCHEMY_IDS, extractInventoryItemPaths(alchemy));
        assertEquals(6, alchemy.getAsJsonArray("requirements").size());

        // 5. conqueror_of_all_sovereigns requires all 6 Boss Trophies (4 V3 + 2 V5 -> 6 AND groups)
        JsonObject conqueror = parseNoBom(v6AdvDir.resolve("conqueror_of_all_sovereigns.json"));
        assertEquals("challenge", conqueror.getAsJsonObject("display").get("frame").getAsString());
        Set<String> all6Trophies = new LinkedHashSet<>(ModBossTrophiesV3.TROPHY_IDS);
        all6Trophies.addAll(V63_NEW_TROPHY_IDS);
        assertEquals(6, all6Trophies.size());
        assertEquals(all6Trophies, extractInventoryItemPaths(conqueror));
        assertEquals(6, conqueror.getAsJsonArray("requirements").size());

        // 6. discover_empress_palace & discover_titan_foundry target exact Mega-Dungeons #7 & #8
        JsonObject palace = parseNoBom(v6AdvDir.resolve("discover_empress_palace.json"));
        assertEquals(Set.of("mega_obsidian_empress_palace"), extractStructurePaths(palace));

        JsonObject foundry = parseNoBom(v6AdvDir.resolve("discover_titan_foundry.json"));
        assertEquals(Set.of("mega_vulcanized_titan_foundry"), extractStructurePaths(foundry));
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
        for (String name : EXPECTED_V6_ADVANCEMENTS) {
            JsonObject adv = parseNoBom(v6AdvDir.resolve(name + ".json"));
            JsonObject display = adv.getAsJsonObject("display");
            expectedKeys.add(display.getAsJsonObject("title").get("translate").getAsString());
            expectedKeys.add(display.getAsJsonObject("description").get("translate").getAsString());
        }
        assertEquals(16, expectedKeys.size());
        assertEquals(expectedKeys, enUs.keySet(),
                "Fragment must contain exact 16 title/description keys for all 8 V6 advancements");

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
        ids.add("sovereign_summon_altar");
        ids.addAll(V63_NEW_TROPHY_IDS);
        ids.addAll(V63_CATALYST_IDS);
        ids.addAll(V63_ARMOR_SLOTS.values());
        ids.addAll(V63_ALCHEMY_IDS);
        return ids;
    }

    private static Set<String> allValidContractEntityIds() {
        Set<String> ids = new HashSet<>(ModIdsV2.ENTITY_IDS);
        ids.addAll(V63_BOSS_ENTITY_IDS);
        return ids;
    }

    private static Set<String> allValidContractStructureIds() {
        Set<String> ids = new HashSet<>(ModIdsV2.STRUCTURE_IDS);
        ids.addAll(V63_MEGA_PALACE_STRUCTURES);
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
