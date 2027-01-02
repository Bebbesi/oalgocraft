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
import com.latexcraft.book.LatexCodexData;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java verification suite for all LatexCraft v1/v2/v1.0.56 advancements, crafting recipes
 * (pattern/shapeless collision freedom &amp; Codex grid parity), EN/IT translation quality &amp;
 * format-specifier parity, and {@code sounds.json} loudness, attenuation, and OGG Vorbis integrity.
 */
class LatexAdvancementsAndAudioTest {

    private static final List<String> V56_ADVANCEMENTS = List.of(
            "v2/visit_all_latex_biomes",
            "v2/discover_bio_dome",
            "v2/discover_resin_shrine",
            "v2/discover_refinery_tower",
            "v2/discover_all_latex_structures",
            "v2/slay_latex_predators",
            "v2/giant_latex_tank",
            "v2/vacuum_sealed",
            "v2/rose_crystal_artisan"
    );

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

    private static final Set<String> GENTLE_AMBIENT_SOUNDS = Set.of(
            ModIdsV2.DIM_AMBIENT_WIND,
            ModIdsV2.DIM_AMBIENT_DRIP,
            ModIdsV2.DIM_CRYSTAL_CHIME,
            ModIdsV2.TANK_HUM,
            ModIdsV2.VACBED_PUMP,
            ModIdsV2.PORTAL_HUM
    );

    private static final Set<String> EPIC_REACH_SOUNDS = Set.of(
            ModIdsV2.LEVIATHAN_ROAR,
            ModIdsV2.LEVIATHAN_TENTACLE_SLAM,
            ModIdsV2.JUGGERNAUT_SLAM,
            ModIdsV2.JUGGERNAUT_DEATH,
            ModIdsV2.SENTINEL_BEAM,
            ModIdsV2.SWOOPER_SWOOP
    );

    private static final Set<String> VALID_EFFECT_IDS = Set.of(
            ModIdsV2.GOO_COATED_BLACK,
            ModIdsV2.GOO_COATED_WHITE,
            ModIdsV2.RUBBERSCREEN,
            ModIdsV2.RUBBER_BOUND,
            ModIdsV2.RUBBER_CAGED
    );

    /** Explicit allowlist of EN==IT keys that are proper brand names, color loanwords, or pure format templates. */
    private static final Set<String> ALLOWED_IDENTICAL_EN_IT_KEYS = Set.of(
            "advancement.latexcraft.root.title",
            "creativetab.latexcraft.main",
            "gui.latexcraft.codex.page_range",
            "itemGroup.latexcraft",
            "itemGroup.latexcraft.main",
            "jei.latexcraft.autoclave.pressure_req",
            "jei.latexcraft.bio_synthesis.byproduct_short",
            "jei.latexcraft.bio_synthesis.time",
            "jei.latexcraft.industrial_vulcanizer.min_heat",
            "jei.latexcraft.latex_infusion.pressure",
            "jei.latexcraft.latex_infusion.time",
            "jei.latexcraft.molten_foundry.experience",
            "jei.latexcraft.molten_foundry.fluid_cost",
            "jei.latexcraft.molten_foundry.time",
            "jei.latexcraft.polymer_extruder.min_pressure",
            "jei.latexcraft.refinery.experience",
            "jei.latexcraft.refinery.time_fe",
            "jei.latexcraft.steel_laminator.experience",
            "jei.latexcraft.steel_laminator.fluid_cost",
            "jei.latexcraft.steel_laminator.time",
            "jei.latexcraft.tap.drip_rate",
            "jei.latexcraft.vulcanizer.experience",
            "jei.latexcraft.vulcanizer.fluid_cost",
            "jei.latexcraft.vulcanizer.time",
            "tooltip.latexcraft.badge.curios",
            "tooltip.latexcraft.color.magenta"
    );

    private static final Pattern FORMAT_SPEC_PATTERN =
            Pattern.compile("%(?:\\d+\\$)?[-#+ 0,(]*(?:\\d+)?(?:\\.\\d+)?[a-zA-Z%]");

    private static final Pattern ENGLISH_STOPWORD_PATTERN = Pattern.compile(
            "\\b(the|with|from|into|when|your|that|through|right-click|left-click|crafted|wearing|"
                    + "summoned|defeat|discover|visit|predators|structures|biomes|holding|sneak|antigaz)\\b",
            Pattern.CASE_INSENSITIVE
    );

    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateResources() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void allAdvancementsHaveValidMc264SchemasParentsIconsAndBilingualEnItKeys() throws IOException {
        Path advDir = dataRoot.resolve("advancement");
        List<Path> advFiles;
        try (Stream<Path> walk = Files.walk(advDir)) {
            advFiles = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json")).sorted().toList();
        }
        assertTrue(advFiles.size() >= 27, "Expected >=27 total advancements (18 existing + 9 new), found " + advFiles.size());

        JsonObject enUs = parseNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject itIt = parseNoBom(assetsRoot.resolve("lang/it_it.json"));
        assertEquals(enUs.keySet(), itIt.keySet(), "en_us.json and it_it.json must have 100% key parity");

        Set<String> validItems = allValidLatexIds();

        Map<String, String> parentOf = new HashMap<>();
        Set<String> allIds = new HashSet<>();
        for (Path p : advFiles) {
            String rel = advDir.relativize(p).toString().replace('\\', '/');
            String stem = rel.substring(0, rel.length() - ".json".length());
            allIds.add(stem);
            JsonObject adv = parseNoBom(p);

            // Display & icon validation
            assertTrue(adv.has("display") && adv.get("display").isJsonObject(), "Missing display in " + stem);
            JsonObject disp = adv.getAsJsonObject("display");
            JsonObject icon = disp.getAsJsonObject("icon");
            assertNotNull(icon, "Missing icon in " + stem);
            String iconId = icon.get("id").getAsString();
            assertTrue(iconId.startsWith("latexcraft:"), "Expected latexcraft icon in " + stem + ", got " + iconId);
            assertTrue(validItems.contains(iconId.substring("latexcraft:".length())),
                    "Unknown icon item ID in " + stem + ": " + iconId);

            // Bilingual title & description resolution
            String titleKey = disp.getAsJsonObject("title").get("translate").getAsString();
            String descKey = disp.getAsJsonObject("description").get("translate").getAsString();
            for (String key : List.of(titleKey, descKey)) {
                assertTrue(enUs.has(key) && !enUs.get(key).getAsString().isBlank(),
                        "Missing en_us translation '" + key + "' for advancement " + stem);
                assertTrue(itIt.has(key) && !itIt.get(key).getAsString().isBlank(),
                        "Missing it_it translation '" + key + "' for advancement " + stem);
            }

            if (adv.has("parent")) {
                String parent = adv.get("parent").getAsString();
                assertTrue(parent.startsWith("latexcraft:"), "Unexpected parent namespace in " + stem + ": " + parent);
                parentOf.put(stem, parent.substring("latexcraft:".length()));
            }

            // Criteria & MC 26.4 trigger validation
            assertTrue(adv.has("criteria") && adv.get("criteria").isJsonObject(), "Missing criteria in " + stem);
            JsonObject criteria = adv.getAsJsonObject("criteria");
            assertFalse(criteria.isEmpty(), "Empty criteria in " + stem);
            for (Map.Entry<String, JsonElement> ce : criteria.entrySet()) {
                JsonObject cObj = ce.getValue().getAsJsonObject();
                String trigger = cObj.get("trigger").getAsString();
                assertTrue(VALID_TRIGGERS.contains(trigger), "Unexpected trigger '" + trigger + "' in " + stem);
                if ("minecraft:location".equals(trigger)) {
                    JsonObject cond = cObj.getAsJsonObject("conditions");
                    JsonObject player = cond.getAsJsonObject("player");
                    assertEquals("minecraft:entity_properties", player.get("type").getAsString(),
                            "MC 26.4 location trigger must wrap player in minecraft:entity_properties in " + stem);
                    JsonObject pred = player.getAsJsonObject("predicate");
                    assertTrue(pred.has("minecraft:location") || pred.has("minecraft:equipment"),
                            "Missing predicate.minecraft:location or predicate.minecraft:equipment in " + stem);
                } else if ("minecraft:player_killed_entity".equals(trigger)) {
                    JsonObject entity = cObj.getAsJsonObject("conditions").getAsJsonObject("entity");
                    assertEquals("minecraft:entity_properties", entity.get("type").getAsString(),
                            "MC 26.4 player_killed_entity must wrap entity in minecraft:entity_properties in " + stem);
                    assertTrue(entity.getAsJsonObject("predicate").has("minecraft:entity_type"),
                            "Missing predicate.minecraft:entity_type in " + stem);
                }
            }
        }

        // Verify all 9 new v1.0.56 advancements exist & parent DAG is acyclic with zero broken parents
        for (String req : V56_ADVANCEMENTS) {
            assertTrue(allIds.contains(req), "Missing required v1.0.56 advancement: " + req);
        }
        for (Map.Entry<String, String> pe : parentOf.entrySet()) {
            assertTrue(allIds.contains(pe.getValue()),
                    "Advancement '" + pe.getKey() + "' points to missing parent '" + pe.getValue() + "'");
            Set<String> visited = new HashSet<>();
            String cur = pe.getKey();
            while (cur != null) {
                assertTrue(visited.add(cur), "Cycle in advancement parent chain at " + cur);
                cur = parentOf.get(cur);
            }
        }

        // Verify v2/visit_all_latex_biomes covers all 10 surface biomes, v67/visit_all_12_latex_biomes covers all 12 biomes,
        // & slay_latex_predators covers all 6 predators
        Set<String> surfaceBiomes = new HashSet<>(ModIdsV2.BIOME_IDS);
        surfaceBiomes.remove("bioluminescent_geode_caverns");
        surfaceBiomes.remove("obsidian_magma_abyss");
        JsonObject biomesAdv = parseNoBom(advDir.resolve("v2/visit_all_latex_biomes.json"));
        assertEquals(surfaceBiomes, biomesAdv.getAsJsonObject("criteria").keySet(),
                "visit_all_latex_biomes must cover all 10 surface biomes");
        JsonObject biomes12Adv = parseNoBom(advDir.resolve("v67/visit_all_12_latex_biomes.json"));
        assertEquals(Set.copyOf(ModIdsV2.BIOME_IDS), biomes12Adv.getAsJsonObject("criteria").keySet(),
                "v67/visit_all_12_latex_biomes must cover all 12 Latex Dimension biomes");

        JsonObject predatorsAdv = parseNoBom(advDir.resolve("v2/slay_latex_predators.json"));
        assertEquals(Set.of(
                ModIdsV2.LATEX_PROWLER,
                ModIdsV2.RUBBER_WEAVER,
                ModIdsV2.GOO_SWOOPER,
                ModIdsV2.VULCANIZED_JUGGERNAUT,
                ModIdsV2.SPIRE_SENTINEL,
                ModIdsV2.ABYSSAL_GOO_HOUND
        ), predatorsAdv.getAsJsonObject("criteria").keySet(),
                "slay_latex_predators must cover all 6 new predators");
    }

    @Test
    void allAdvancementsResolveEveryModIdsV2BiomeStructureEntityItemAndEffect() throws IOException {
        Path advDir = dataRoot.resolve("advancement");
        List<Path> advFiles;
        try (Stream<Path> walk = Files.walk(advDir)) {
            advFiles = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json")).sorted().toList();
        }
        Set<String> validItems = allValidLatexIds();
        Set<String> validBiomes = Set.copyOf(ModIdsV2.BIOME_IDS);
        Set<String> validStructures = Set.copyOf(ModIdsV2.STRUCTURE_IDS);
        Set<String> validEntities = Set.copyOf(ModIdsV2.ENTITY_IDS);

        for (Path p : advFiles) {
            String stem = advDir.relativize(p).toString().replace('\\', '/');
            JsonObject adv = parseNoBom(p);
            JsonObject criteria = adv.getAsJsonObject("criteria");
            for (Map.Entry<String, JsonElement> ce : criteria.entrySet()) {
                JsonObject cObj = ce.getValue().getAsJsonObject();
                String trigger = cObj.get("trigger").getAsString();
                if (!cObj.has("conditions") || !cObj.get("conditions").isJsonObject()) {
                    continue;
                }
                JsonObject cond = cObj.getAsJsonObject("conditions");

                if ("minecraft:location".equals(trigger)) {
                    JsonObject pred = cond.getAsJsonObject("player").getAsJsonObject("predicate");
                    JsonObject loc = pred.has("minecraft:location") ? pred.getAsJsonObject("minecraft:location") : null;
                    if (loc != null && loc.has("biomes")) {
                        String b = loc.get("biomes").getAsString();
                        assertTrue(b.startsWith("latexcraft:") && validBiomes.contains(b.substring("latexcraft:".length())),
                                "Unknown biome '" + b + "' in " + stem);
                    }
                    if (loc != null && loc.has("structures")) {
                        String s = loc.get("structures").getAsString();
                        assertTrue(s.startsWith("latexcraft:") && validStructures.contains(s.substring("latexcraft:".length())),
                                "Unknown structure '" + s + "' in " + stem);
                    }
                } else if ("minecraft:player_killed_entity".equals(trigger)) {
                    String ent = cond.getAsJsonObject("entity")
                            .getAsJsonObject("predicate")
                            .get("minecraft:entity_type").getAsString();
                    assertTrue(ent.startsWith("latexcraft:") && validEntities.contains(ent.substring("latexcraft:".length())),
                            "Unknown entity '" + ent + "' in " + stem);
                } else if ("minecraft:inventory_changed".equals(trigger) && cond.has("items")) {
                    for (JsonElement itemEl : cond.getAsJsonArray("items")) {
                        JsonElement itemsField = itemEl.getAsJsonObject().get("items");
                        if (itemsField == null) {
                            continue;
                        }
                        List<String> ids = new ArrayList<>();
                        if (itemsField.isJsonArray()) {
                            for (JsonElement e : itemsField.getAsJsonArray()) {
                                ids.add(e.getAsString());
                            }
                        } else {
                            ids.add(itemsField.getAsString());
                        }
                        for (String id : ids) {
                            if (id.startsWith("latexcraft:")) {
                                assertTrue(validItems.contains(id.substring("latexcraft:".length())),
                                        "Unknown item '" + id + "' in " + stem);
                            }
                        }
                    }
                } else if ("minecraft:placed_block".equals(trigger) && cond.has("location")) {
                    JsonElement locEl = cond.get("location");
                    List<JsonObject> locObjs = new ArrayList<>();
                    if (locEl.isJsonArray()) {
                        for (JsonElement e : locEl.getAsJsonArray()) {
                            locObjs.add(e.getAsJsonObject());
                        }
                    } else if (locEl.isJsonObject()) {
                        locObjs.add(locEl.getAsJsonObject());
                    }
                    for (JsonObject lo : locObjs) {
                        if (lo.has("blocks")) {
                            String blk = lo.get("blocks").getAsString();
                            if (blk.startsWith("latexcraft:")) {
                                assertTrue(validItems.contains(blk.substring("latexcraft:".length())),
                                        "Unknown placed block '" + blk + "' in " + stem);
                            }
                        }
                    }
                } else if ("minecraft:effects_changed".equals(trigger) && cond.has("effects")) {
                    for (String effId : cond.getAsJsonObject("effects").keySet()) {
                        if (effId.startsWith("latexcraft:")) {
                            assertTrue(VALID_EFFECT_IDS.contains(effId.substring("latexcraft:".length())),
                                    "Unknown effect '" + effId + "' in " + stem);
                        }
                    }
                } else if ("minecraft:changed_dimension".equals(trigger) && cond.has("to")) {
                    String to = cond.get("to").getAsString();
                    if (to.startsWith("latexcraft:")) {
                        assertEquals("latexcraft:latex_dimension", to, "Unexpected dimension target in " + stem);
                    }
                }
            }
        }
    }

    @Test
    void allRecipesHaveZeroPatternOrShapelessCollisionsValidIdsAndCodexGridParity() throws IOException {
        Path recipeDir = dataRoot.resolve("recipe");
        List<Path> recipeFiles;
        try (Stream<Path> walk = Files.walk(recipeDir)) {
            recipeFiles = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json")).sorted().toList();
        }
        assertTrue(recipeFiles.size() >= 119, "Expected >=119 recipes, found " + recipeFiles.size());

        Set<String> validItems = allValidLatexIds();
        Set<String> validLatexTags = new HashSet<>();
        Path itemTagDir = dataRoot.resolve("tags/item");
        if (Files.isDirectory(itemTagDir)) {
            try (Stream<Path> walk = Files.walk(itemTagDir)) {
                walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json")).forEach(p -> {
                    String rel = itemTagDir.relativize(p).toString().replace('\\', '/');
                    validLatexTags.add("#latexcraft:" + rel.substring(0, rel.length() - ".json".length()));
                });
            }
        }

        // Canonical vanilla cauldron (7x iron_ingot U-shape) must never collide with any shaped recipe
        String vanillaCauldronSig = normalizeShapedPattern(
                List.of("I I", "I I", "III"),
                Map.of('I', "minecraft:iron_ingot")
        );

        Map<String, String> shapedBySig = new HashMap<>();
        Map<String, String> shapelessBySig = new HashMap<>();
        Map<String, String> smeltBySig = new HashMap<>();
        List<ShapedRecipeRecord> allShapedRecords = new ArrayList<>();

        for (Path rf : recipeFiles) {
            String rel = recipeDir.relativize(rf).toString().replace('\\', '/');
            String recipeId = rel.substring(0, rel.length() - ".json".length());
            JsonObject obj = parseNoBom(rf);
            assertTrue(obj.has("type"), "Recipe missing type: " + recipeId);
            String type = obj.get("type").getAsString();
            boolean hasIfModCondition = hasModLoadedCondition(obj, "industrialforegoing");

            // Validate result ID if present
            if (obj.has("result") && obj.get("result").isJsonObject()) {
                String resId = obj.getAsJsonObject("result").get("id").getAsString();
                if (resId.startsWith("latexcraft:")) {
                    assertTrue(validItems.contains(resId.substring("latexcraft:".length())),
                            "Unknown latexcraft result '" + resId + "' in recipe " + recipeId);
                }
            }

            if ("minecraft:crafting_shaped".equals(type)) {
                JsonArray patArr = obj.getAsJsonArray("pattern");
                JsonObject keyObj = obj.getAsJsonObject("key");
                List<String> pattern = new ArrayList<>();
                Set<Character> usedChars = new HashSet<>();
                for (JsonElement rowEl : patArr) {
                    String row = rowEl.getAsString();
                    pattern.add(row);
                    for (int i = 0; i < row.length(); i++) {
                        char c = row.charAt(i);
                        if (c != ' ') {
                            usedChars.add(c);
                        }
                    }
                }
                Map<Character, String> keyMap = new HashMap<>();
                for (Map.Entry<String, JsonElement> ke : keyObj.entrySet()) {
                    assertEquals(1, ke.getKey().length(), "Key symbol must be 1 char in " + recipeId);
                    char sym = ke.getKey().charAt(0);
                    String canon = canonicalizeIngredient(ke.getValue(), recipeId, validItems, validLatexTags, hasIfModCondition);
                    keyMap.put(sym, canon);
                }
                assertEquals(usedChars, keyMap.keySet(),
                        "Pattern symbols and key definitions mismatch in shaped recipe " + recipeId);

                String sig = normalizeShapedPattern(pattern, keyMap);
                assertFalse(sig.equals(vanillaCauldronSig),
                        "Shaped recipe '" + recipeId + "' collides with vanilla minecraft:cauldron!");
                String existing = shapedBySig.putIfAbsent(sig, recipeId);
                assertTrue(existing == null,
                        "Duplicate crafting_shaped pattern collision between '" + existing + "' and '" + recipeId + "'");

                String resId = obj.getAsJsonObject("result").get("id").getAsString();
                int resCnt = obj.getAsJsonObject("result").has("count")
                        ? obj.getAsJsonObject("result").get("count").getAsInt() : 1;
                allShapedRecords.add(new ShapedRecipeRecord(recipeId, resId, resCnt, trimmedGrid(pattern, keyMap)));
            } else if ("minecraft:crafting_shapeless".equals(type)) {
                JsonArray ings = obj.getAsJsonArray("ingredients");
                assertFalse(ings.isEmpty(), "Empty ingredients in shapeless recipe " + recipeId);
                List<String> canonList = new ArrayList<>();
                for (JsonElement ingEl : ings) {
                    canonList.add(canonicalizeIngredient(ingEl, recipeId, validItems, validLatexTags, hasIfModCondition));
                }
                Collections.sort(canonList);
                String sig = String.join("+", canonList);
                String existing = shapelessBySig.putIfAbsent(sig, recipeId);
                assertTrue(existing == null,
                        "Duplicate crafting_shapeless collision between '" + existing + "' and '" + recipeId + "'");
            } else if ("minecraft:smelting".equals(type) || "minecraft:blasting".equals(type) || "minecraft:smoking".equals(type)) {
                String canon = canonicalizeIngredient(obj.get("ingredient"), recipeId, validItems, validLatexTags, hasIfModCondition);
                String sig = type + "|" + canon;
                String existing = smeltBySig.putIfAbsent(sig, recipeId);
                assertTrue(existing == null,
                        "Duplicate furnace recipe collision between '" + existing + "' and '" + recipeId + "'");
            } else if ("minecraft:stonecutting".equals(type)) {
                canonicalizeIngredient(obj.get("ingredient"), recipeId, validItems, validLatexTags, hasIfModCondition);
            }
        }

        // Verify all 16 LatexCodexData RecipeGrids match an actual shaped JSON recipe verbatim!
        int codexGridCount = 0;
        for (LatexCodexData.Spread sp : LatexCodexData.spreads()) {
            for (LatexCodexData.PageSpec page : List.of(sp.left(), sp.right())) {
                LatexCodexData.RecipeGrid rg = page.recipe();
                if (rg == null) {
                    continue;
                }
                codexGridCount++;
                List<List<String>> codexTrimmed = trimmedCodexGrid(rg.slots9());
                boolean matched = false;
                for (ShapedRecipeRecord rec : allShapedRecords) {
                    if (rec.resultId.equals(rg.resultItemId())
                            && rec.resultCount == rg.resultCount()
                            && gridsMatchWithTagDisplay(rec.trimmedGrid, codexTrimmed)) {
                        matched = true;
                        break;
                    }
                }
                assertTrue(matched, "Codex RecipeGrid '" + rg.labelKey() + "' (" + rg.resultItemId()
                        + " x" + rg.resultCount() + ") does not match any shaped JSON recipe!");
            }
        }
        assertEquals(20, codexGridCount, "Expected 20 live Codex crafting grids");
    }

    @Test
    void italianLocalizationHasFullParityFormatConsistencyAndZeroEnglishLeftovers() throws IOException {
        JsonObject enUs = parseNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject itIt = parseNoBom(assetsRoot.resolve("lang/it_it.json"));

        assertEquals(enUs.keySet(), itIt.keySet(), "en_us.json and it_it.json must have 100% key parity");
        assertTrue(enUs.size() >= 618, "Expected >=618 localized keys (incl. all 8/8 structures), found " + enUs.size());

        // Verify all 6/6 biomes and 8/8 structures are localized in both EN & IT
        for (String biome : ModIdsV2.BIOME_IDS) {
            String key = "biome.latexcraft." + biome;
            assertTrue(enUs.has(key) && itIt.has(key), "Missing biome localization: " + key);
        }
        for (String structure : ModIdsV2.STRUCTURE_IDS) {
            String key = "structure.latexcraft." + structure;
            assertTrue(enUs.has(key) && itIt.has(key), "Missing structure localization: " + key);
        }

        for (String key : enUs.keySet()) {
            String enVal = enUs.get(key).getAsString();
            String itVal = itIt.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank en_us value for " + key);
            assertFalse(itVal.isBlank(), "Blank it_it value for " + key);

            // Format specifier parity & zero malformed lone '%' characters
            List<String> enSpecs = extractFormatSpecs(enVal, "en_us:" + key);
            List<String> itSpecs = extractFormatSpecs(itVal, "it_it:" + key);
            assertEquals(enSpecs, itSpecs, "Format specifier mismatch between en_us and it_it for key: " + key);

            // Italian quality checks
            assertFalse(itVal.startsWith("Crafting:"),
                    "Untranslated 'Crafting:' prefix in it_it for key " + key + ": " + itVal);
            assertFalse(ENGLISH_STOPWORD_PATTERN.matcher(itVal).find(),
                    "English leftover or typo in it_it for key " + key + ": " + itVal);
            if (enVal.equals(itVal)) {
                assertTrue(ALLOWED_IDENTICAL_EN_IT_KEYS.contains(key),
                        "Unexpected untranslated EN==IT value for key " + key + ": '" + itVal + "'");
            }
        }
    }

    @Test
    void soundsJsonHasValidOggVorbisFilesSubtitlesAndStudioVolumeAttenuationCalibration() throws IOException {
        JsonObject soundsJson = parseNoBom(assetsRoot.resolve("sounds.json"));
        JsonObject enUs = parseNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject itIt = parseNoBom(assetsRoot.resolve("lang/it_it.json"));

        int expectedSoundEvents = 8 + ModIdsV2.SOUND_IDS.size()
                + com.latexcraft.v3.V3TestRegistrySupport.allV3SoundIds().size();
        assertEquals(expectedSoundEvents, soundsJson.size(),
                "Expected exact " + expectedSoundEvents + " sound events (8 v1 + 131 v2..v9 + V3)");

        Set<String> v2Ids = Set.copyOf(ModIdsV2.SOUND_IDS);
        for (Map.Entry<String, JsonElement> entry : soundsJson.entrySet()) {
            String soundId = entry.getKey();
            JsonObject obj = entry.getValue().getAsJsonObject();

            String subKey = obj.get("subtitle").getAsString();
            assertEquals("subtitles.latexcraft." + soundId, subKey);
            assertTrue(enUs.has(subKey) && !enUs.get(subKey).getAsString().isBlank(), "Missing en_us subtitle: " + subKey);
            assertTrue(itIt.has(subKey) && !itIt.get(subKey).getAsString().isBlank(), "Missing it_it subtitle: " + subKey);

            JsonArray sounds = obj.getAsJsonArray("sounds");
            assertFalse(sounds.isEmpty(), "Empty sounds array for " + soundId);

            for (JsonElement sEl : sounds) {
                String ref;
                double volume = 1.0;
                double pitch = 1.0;
                int atten = 16;
                if (sEl.isJsonObject()) {
                    JsonObject sObj = sEl.getAsJsonObject();
                    ref = sObj.get("name").getAsString();
                    if (sObj.has("volume")) {
                        volume = sObj.get("volume").getAsDouble();
                    }
                    if (sObj.has("pitch")) {
                        pitch = sObj.get("pitch").getAsDouble();
                    }
                    if (sObj.has("attenuation_distance")) {
                        atten = sObj.get("attenuation_distance").getAsInt();
                    }
                } else {
                    ref = sEl.getAsString();
                }

                assertTrue(ref.startsWith("latexcraft:"), "Unexpected sound namespace: " + ref);
                Path ogg = assetsRoot.resolve("sounds/" + ref.substring("latexcraft:".length()) + ".ogg");
                assertTrue(Files.isRegularFile(ogg), "Missing OGG file: " + ogg);
                byte[] bytes = Files.readAllBytes(ogg);
                assertTrue(bytes.length > 256, "OGG unexpectedly tiny: " + ogg);
                assertEquals('O', (char) bytes[0]);
                assertEquals('g', (char) bytes[1]);
                assertEquals('g', (char) bytes[2]);
                assertEquals('S', (char) bytes[3]);

                assertTrue(volume > 0.0 && volume <= 1.0, "Out-of-bounds volume " + volume + " for " + soundId);
                assertTrue(pitch >= 0.5 && pitch <= 2.0, "Out-of-bounds pitch " + pitch + " for " + soundId);
                assertTrue(atten >= 4 && atten <= 64, "Out-of-bounds attenuation_distance " + atten + " for " + soundId);

                if (v2Ids.contains(soundId)) {
                    assertTrue(sEl.isJsonObject(), "All 51 v2 sounds must carry explicit volume & attenuation_distance: " + soundId);
                }
                if (GENTLE_AMBIENT_SOUNDS.contains(soundId)) {
                    assertTrue(volume >= 0.45 && volume <= 0.70,
                            "Ambient loop/FX " + soundId + " volume must sit in [0.45, 0.70], got " + volume);
                }
                if (EPIC_REACH_SOUNDS.contains(soundId)) {
                    assertTrue(atten >= 24 && atten <= 32,
                            "Epic boss/elite SFX " + soundId + " attenuation_distance must sit in [24, 32], got " + atten);
                }
            }
        }
    }

    private record ShapedRecipeRecord(String id, String resultId, int resultCount, List<List<String>> trimmedGrid) {}

    private static Set<String> allValidLatexIds() {
        Set<String> ids = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        ids.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);
        ids.addAll(com.latexcraft.v3.V3TestRegistrySupport.allV3CanonicalIds());
        return ids;
    }

    private static boolean hasModLoadedCondition(JsonObject recipe, String modId) {
        if (!recipe.has("neoforge:conditions") || !recipe.get("neoforge:conditions").isJsonArray()) {
            return false;
        }
        for (JsonElement el : recipe.getAsJsonArray("neoforge:conditions")) {
            JsonObject c = el.getAsJsonObject();
            if ("neoforge:mod_loaded".equals(c.get("type").getAsString())
                    && modId.equals(c.get("modid").getAsString())) {
                return true;
            }
        }
        return false;
    }

    private static String canonicalizeIngredient(
            JsonElement el,
            String recipeId,
            Set<String> validLatexItems,
            Set<String> validLatexTags,
            boolean hasIfModCondition
    ) {
        if (el.isJsonArray()) {
            List<String> parts = new ArrayList<>();
            for (JsonElement child : el.getAsJsonArray()) {
                parts.add(canonicalizeIngredient(child, recipeId, validLatexItems, validLatexTags, hasIfModCondition));
            }
            Collections.sort(parts);
            return "(" + String.join("|", parts) + ")";
        }
        assertTrue(el.isJsonPrimitive() && el.getAsJsonPrimitive().isString(),
                "Expected MC 26.4 string/array ingredient in recipe " + recipeId + ", got " + el);
        String s = el.getAsString();
        if (s.startsWith("#latexcraft:")) {
            assertTrue(validLatexTags.contains(s), "Unknown latexcraft item tag '" + s + "' in " + recipeId);
        } else if (s.startsWith("latexcraft:")) {
            assertTrue(validLatexItems.contains(s.substring("latexcraft:".length())),
                    "Unknown latexcraft item '" + s + "' in " + recipeId);
        } else if (s.startsWith("industrialforegoing:")) {
            assertTrue(hasIfModCondition,
                    "External industrialforegoing ingredient '" + s + "' in " + recipeId
                            + " must be guarded by neoforge:mod_loaded");
        } else {
            assertTrue(s.startsWith("minecraft:") || s.startsWith("#minecraft:") || s.startsWith("#c:"),
                    "Unexpected external ingredient '" + s + "' in " + recipeId);
        }
        return s;
    }

    private static List<List<String>> trimmedGrid(List<String> pattern, Map<Character, String> keyMap) {
        int maxW = pattern.stream().mapToInt(String::length).max().orElse(0);
        List<List<String>> rows = new ArrayList<>();
        for (String r : pattern) {
            List<String> row = new ArrayList<>();
            for (int i = 0; i < maxW; i++) {
                char c = i < r.length() ? r.charAt(i) : ' ';
                row.add(c == ' ' ? "" : keyMap.get(c));
            }
            rows.add(row);
        }
        return trim2d(rows);
    }

    private static List<List<String>> trimmedCodexGrid(List<String> slots9) {
        List<List<String>> rows = new ArrayList<>();
        for (int r = 0; r < 3; r++) {
            List<String> row = new ArrayList<>();
            for (int c = 0; c < 3; c++) {
                row.add(slots9.get(r * 3 + c));
            }
            rows.add(row);
        }
        return trim2d(rows);
    }

    private static List<List<String>> trim2d(List<List<String>> rows) {
        int top = 0;
        int bot = rows.size() - 1;
        while (top <= bot && rows.get(top).stream().allMatch(String::isEmpty)) {
            top++;
        }
        while (bot >= top && rows.get(bot).stream().allMatch(String::isEmpty)) {
            bot--;
        }
        if (top > bot) {
            return List.of();
        }
        int left = 0;
        int right = rows.get(top).size() - 1;
        while (left <= right) {
            int col = left;
            boolean empty = true;
            for (int r = top; r <= bot; r++) {
                if (!rows.get(r).get(col).isEmpty()) {
                    empty = false;
                    break;
                }
            }
            if (!empty) {
                break;
            }
            left++;
        }
        while (right >= left) {
            int col = right;
            boolean empty = true;
            for (int r = top; r <= bot; r++) {
                if (!rows.get(r).get(col).isEmpty()) {
                    empty = false;
                    break;
                }
            }
            if (!empty) {
                break;
            }
            right--;
        }
        List<List<String>> out = new ArrayList<>();
        for (int r = top; r <= bot; r++) {
            out.add(new ArrayList<>(rows.get(r).subList(left, right + 1)));
        }
        return out;
    }

    private static String normalizeShapedPattern(List<String> pattern, Map<Character, String> keyMap) {
        List<List<String>> grid = trimmedGrid(pattern, keyMap);
        String fwd = serializeGrid(grid, false);
        String rev = serializeGrid(grid, true);
        return fwd.compareTo(rev) <= 0 ? fwd : rev;
    }

    private static String serializeGrid(List<List<String>> grid, boolean mirror) {
        StringBuilder sb = new StringBuilder();
        for (int r = 0; r < grid.size(); r++) {
            if (r > 0) {
                sb.append('/');
            }
            List<String> row = grid.get(r);
            for (int c = 0; c < row.size(); c++) {
                if (c > 0) {
                    sb.append(',');
                }
                String v = row.get(mirror ? (row.size() - 1 - c) : c);
                sb.append(v.isEmpty() ? "_" : v);
            }
        }
        return sb.toString();
    }

    private static boolean gridsMatchWithTagDisplay(List<List<String>> jsonGrid, List<List<String>> codexGrid) {
        if (jsonGrid.size() != codexGrid.size()) {
            return false;
        }
        for (int r = 0; r < jsonGrid.size(); r++) {
            List<String> jr = jsonGrid.get(r);
            List<String> cr = codexGrid.get(r);
            if (jr.size() != cr.size()) {
                return false;
            }
            for (int c = 0; c < jr.size(); c++) {
                String jv = jr.get(c);
                String cv = cr.get(c);
                if (jv.equals(cv)) {
                    continue;
                }
                // Codex displays a concrete oak_planks ItemStack for #minecraft:planks
                if ("#minecraft:planks".equals(jv) && "minecraft:oak_planks".equals(cv)) {
                    continue;
                }
                return false;
            }
        }
        return true;
    }

    private static List<String> extractFormatSpecs(String value, String label) {
        List<String> specs = new ArrayList<>();
        Matcher m = FORMAT_SPEC_PATTERN.matcher(value);
        int lastEnd = 0;
        while (m.find()) {
            assertFalse(value.substring(lastEnd, m.start()).contains("%"),
                    "Unescaped lone '%' in " + label + ": " + value);
            specs.add(m.group().toLowerCase(Locale.ROOT));
            lastEnd = m.end();
        }
        assertFalse(value.substring(lastEnd).contains("%"),
                "Trailing unescaped '%' in " + label + ": " + value);
        Collections.sort(specs);
        return specs;
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        String raw = Files.readString(path, StandardCharsets.UTF_8);
        assertFalse(raw.startsWith("\uFEFF"), "Unexpected UTF-8 BOM in " + path);
        return JsonParser.parseString(raw).getAsJsonObject();
    }
}
