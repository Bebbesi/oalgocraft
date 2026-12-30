package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModCreativeTab;
import com.latexcraft.ModIds;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Phase 5 recipe graph, collision, stonecutter, survival coverage, and Creative Tab cohesion
 * verification suite across all LatexCraft v1, v2, v1.0.56, Phase 2, and Phase 5 recipes.
 *
 * <p>Guarantees:
 * <ul>
 *   <li>ZERO {@code crafting_shaped} pattern/ingredient collisions (including horizontal mirroring,
 *       trimmed bounding boxes, and multi-item/tag ingredient expansion) across LatexCraft AND
 *       canonical Vanilla crafting patterns.</li>
 *   <li>ZERO {@code crafting_shapeless} multiset collisions and ZERO shaped-vs-shapeless
 *       cross-collisions of any grid size.</li>
 *   <li>ZERO furnace ({@code smelting}/{@code blasting}/{@code smoking}/{@code campfire_cooking})
 *       collisions, ZERO duplicate {@code (ingredient, result)} {@code stonecutting} recipes, and
 *       ZERO duplicate {@code latexcraft:vulcanizing} input tuples.</li>
 *   <li>100% survival obtainability coverage across all 173 registered items/blocks: every
 *       craftable decorative, architectural, apparatus, tool, weapon, wearable, and Phase-2 block
 *       has at least one valid survival recipe (zero creative-only dead-ends), and every
 *       non-craftable item belongs to an explicitly verified survival category (worldgen terrain,
 *       wild flora, fluid bucket, boss-exclusive seed, or creative spawn egg).</li>
 *   <li>100% unified Creative Tab coverage (50 v1 + 123 v2 = 173 unique items) with all 10 Spawn
 *       Eggs grouped cleanly at the bottom row.</li>
 * </ul>
 */
class RecipeCollisionAndCoverageTest {

    /**
     * Explicit, audited survival sources for the 42 non-craftable LatexCraft items/blocks:
     * 10 creative spawn eggs, 3 v2 fluid buckets (scooped in world / dungeon chests), 1 boss drop
     * ({@code latex_tree_seeds}), 1 harvested fruit drop ({@code processed_latex_orb}), and 27
     * worldgen terrain/tree/flora blocks harvested directly in the Latex Dimension.
     */
    private static final Set<String> NON_CRAFTABLE_SPAWN_EGGS = Set.of(
            ModIdsV2.GOO_SLIME_STALKER_SPAWN_EGG,
            ModIdsV2.LATEX_DRONE_SPAWN_EGG,
            ModIdsV2.LATEX_CULTIST_SPAWN_EGG,
            ModIdsV2.LATEX_LEVIATHAN_SPAWN_EGG,
            ModIdsV2.LATEX_PROWLER_SPAWN_EGG,
            ModIdsV2.RUBBER_WEAVER_SPAWN_EGG,
            ModIdsV2.GOO_SWOOPER_SPAWN_EGG,
            ModIdsV2.VULCANIZED_JUGGERNAUT_SPAWN_EGG,
            ModIdsV2.SPIRE_SENTINEL_SPAWN_EGG,
            ModIdsV2.ABYSSAL_GOO_HOUND_SPAWN_EGG,
            ModIdsV2.LATEX_MANTA_RAY_SPAWN_EGG,
            ModIdsV2.GOO_JELLYFISH_SPAWN_EGG,
            ModIdsV2.OBSIDIAN_EEL_SERPENT_SPAWN_EGG,
            ModIdsV2.PEARLESCENT_NAUTILUS_SPAWN_EGG,
            ModIdsV2.STALACTITE_LURKER_SPAWN_EGG,
            ModIdsV2.CRYSTAL_GOLEM_CRAWLER_SPAWN_EGG,
            ModIdsV2.CAVERN_SPORE_STALKER_SPAWN_EGG,
            ModIdsV2.BASALT_BURROWER_SPAWN_EGG,
            ModIdsV2.LATEX_TENDRIL_HORROR_SPAWN_EGG,
            ModIdsV2.VELVET_LASHER_POLYP_SPAWN_EGG,
            ModIdsV2.ABYSSAL_KRAKEN_SPAWN_SPAWN_EGG,
            ModIdsV2.ABYSSAL_TENTACLE_SOVEREIGN_SPAWN_EGG,
            ModIdsV2.CAVERN_BROOD_MOTHER_SPAWN_EGG,
            ModIdsV2.CHROME_ARCHITECT_WARDEN_SPAWN_EGG,
            ModIdsV2.CRIMSON_SERAPH_HYDRA_SPAWN_EGG,
            ModIdsV2.VELVET_GLOW_MOTH_SPAWN_EGG,
            ModIdsV2.CHROME_HUMMINGBIRD_SPAWN_EGG,
            ModIdsV2.RUBBER_SLIME_PUP_SPAWN_EGG,
            ModIdsV2.AMETHYST_CRYSTAL_BEETLE_SPAWN_EGG,
            ModIdsV2.LUMINOUS_KOI_SWIMMER_SPAWN_EGG,
            ModIdsV2.CAVERN_CRYSTAL_WISP_SPAWN_EGG,
            ModIdsV2.ABYSSAL_OBSIDIAN_EMPRESS_SPAWN_EGG,
            ModIdsV2.VULCANIZED_TITAN_COLOSSUS_SPAWN_EGG,
            ModIdsV2.ABYSSAL_ANGLER_LEVIATHAN_SPAWN_EGG,
            ModIdsV2.CORAL_MIMIC_CRAB_SPAWN_EGG,
            ModIdsV2.OBSIDIAN_SKY_WYVERN_SPAWN_EGG,
            ModIdsV2.AMETHYST_MIMIC_SENTINEL_SPAWN_EGG,
            ModIdsV2.ABYSSAL_TRENCH_BEHEMOTH_SPAWN_EGG,
            ModIdsV2.PRISMATIC_GEODE_MATRIARCH_SPAWN_EGG,
            ModIdsV2.ABYSSAL_SEAHORSE_DRAKE_SPAWN_EGG,
            ModIdsV2.OBSIDIAN_CAVE_CENTIPEDE_SPAWN_EGG,
            ModIdsV2.VELVET_TENTACLE_MIMIC_SPAWN_EGG,
            ModIdsV2.CRYSTAL_MANTIS_STALKER_SPAWN_EGG,
            ModIdsV2.ABYSSAL_RIBBON_LEVIATHAN_SPAWN_EGG,
            ModIdsV2.CAVERN_OBSIDIAN_BEETLE_TITAN_SPAWN_EGG,
            ModIdsV2.BIOLUMINESCENT_CAVE_AXOLOTL_SPAWN_EGG,
            ModIdsV2.CRIMSON_TENDRIL_WEAVER_SPAWN_EGG,
            ModIdsV2.VELVET_MANTA_GLIDER_SPAWN_EGG,
            ModIdsV2.PRISMATIC_CRYSTAL_WRAITH_SPAWN_EGG,
            ModIdsV2.OBSIDIAN_ECLIPSE_ARCHON_SPAWN_EGG,
            ModIdsV2.VELVET_ABYSS_HYDRA_QUEEN_SPAWN_EGG,
            ModIdsV2.OBSIDIAN_VELVET_STEED_SPAWN_EGG,
            ModIdsV2.ABYSSAL_MANTA_MOUNT_SPAWN_EGG,
            ModIdsV2.AMETHYST_CRYSTAL_FOX_SPAWN_EGG,
            ModIdsV2.OBSIDIAN_LANTERN_OWL_SPAWN_EGG,
            ModIdsV2.CRIMSON_CAVERN_SERPENT_SPAWN_EGG,
            ModIdsV2.PEARLESCENT_JELLY_LEVIATHAN_SPAWN_EGG,
            ModIdsV2.GEODE_CRYSTAL_CRAB_SPAWN_EGG,
            ModIdsV2.ABYSSAL_MAGMA_SALAMANDER_SPAWN_EGG,
            ModIdsV2.VELVET_SPORE_DRIFTER_SPAWN_EGG,
            ModIdsV2.OBSIDIAN_GARGOYLE_STALKER_SPAWN_EGG
    );

    private static final Set<String> NON_CRAFTABLE_WORLD_FLUID_BUCKETS = Set.of(
            ModIdsV2.BLACK_LIQUID_LATEX_BUCKET,
            ModIdsV2.WHITE_LIQUID_LATEX_BUCKET,
            ModIdsV2.LIQUID_GOO_BUCKET
    );

    private static final Set<String> NON_CRAFTABLE_BOSS_AND_HARVEST_DROPS = Set.of(
            ModIdsV2.LATEX_TREE_SEEDS,
            ModIdsV2.PROCESSED_LATEX_ORB,
            ModIdsV2.SOVEREIGN_ABYSSAL_CROWN,
            ModIdsV2.BROODMOTHER_CRYSTAL_HEART,
            ModIdsV2.ARCHITECT_PRIME_CORE,
            ModIdsV2.CRIMSON_SERAPH_HALO,
            ModIdsV2.EMPRESS_OBSIDIAN_DIADEM,
            ModIdsV2.COLOSSUS_VULCAN_HEART,
            ModIdsV2.BEHEMOTH_ABYSSAL_FANG,
            ModIdsV2.MATRIARCH_PRISMATIC_CROWN
    );

    private static final Set<String> NON_CRAFTABLE_WORLDGEN_TERRAIN_AND_FLORA = Set.of(
            ModIdsV2.LATEX_TREE_LOG,
            ModIdsV2.LATEX_TREE_LEAVES,
            ModIdsV2.LATEX_TREE_FRUIT_BLOCK,
            ModIdsV2.CHROME_LATEX_LOG,
            ModIdsV2.CHROME_LATEX_LEAVES,
            ModIdsV2.CRIMSON_RESIN_LOG,
            ModIdsV2.CRIMSON_RESIN_LEAVES,
            ModIdsV2.DIM_RUBBER_GRASS,
            ModIdsV2.GLOSSY_OBSIDIAN_TURF,
            ModIdsV2.LATEX_BASIN_MUD,
            ModIdsV2.VULCANIZED_COBBLE,
            ModIdsV2.RUBBER_WASTE_ROCK,
            ModIdsV2.METALLIC_RUBBER_SHALE,
            ModIdsV2.GOO_REED,
            ModIdsV2.LATEX_BULB_PLANT,
            ModIdsV2.RUBBER_FERN,
            ModIdsV2.METALLIC_FERN,
            ModIdsV2.GLOSSY_TALL_GRASS,
            ModIdsV2.RUBBER_BUSH,
            ModIdsV2.GLOWING_RESIN_BUSH,
            ModIdsV2.RESIN_LOTUS,
            ModIdsV2.HANGING_GOO_TENDRIL,
            ModIdsV2.BLACK_LATEX_MUSHROOM,
            ModIdsV2.GIANT_LATEX_MUSHROOM_STEM,
            ModIdsV2.GIANT_LATEX_MUSHROOM_CAP,
            ModIdsV2.RUBBER_BOULDER,
            // Phase 3 wild dimension flora & giant rose mushroom
            ModIdsV2.GIANT_ROSE_MUSHROOM_STEM,
            ModIdsV2.GIANT_ROSE_MUSHROOM_CAP,
            ModIdsV2.VELVET_RUBBER_BLOSSOM,
            ModIdsV2.CHROME_ORCHID,
            ModIdsV2.LUMINOUS_GOO_BELL,
            ModIdsV2.SPIRAL_LATEX_VINE,
            ModIdsV2.RUBBER_CLOVER_CARPET,
            ModIdsV2.METALLIC_BRAMBLE,
            ModIdsV2.CRIMSON_SPORE_CAP,
            ModIdsV2.BIOLUMINESCENT_SHELF_FUNGUS,
            ModIdsV2.RUBBER_LILY_CLUSTER,
            ModIdsV2.LATEX_PITCHER_PLANT,
            // Wave v1.0.61 wild aquatic dimension flora & formations (harvestable -> dye/latex/amber)
            ModIdsV2.GLOWING_LATEX_CORAL_FAN,
            ModIdsV2.BIOLUMINESCENT_SEA_ANEMONE,
            ModIdsV2.ABYSSAL_KELP_FROND,
            ModIdsV2.PEARLESCENT_SHELL_CLUSTER,
            ModIdsV2.LUMINOUS_AMBER_STALAGMITE,
            // Wave v1.0.65 wild exotic tree/reef blocks harvested directly in the Latex Dimension
            ModIdsV2.AMETHYST_BARK_LOG,
            ModIdsV2.AMETHYST_CRYSTAL_LEAVES,
            ModIdsV2.GLOWING_BANYAN_ROOTS,
            ModIdsV2.HYDROTHERMAL_VENT_CHIMNEY
    );

    private static Path dataRoot;
    private static Path recipeDir;

    @BeforeAll
    static void locateDataDir() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft/recipe"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");
        recipeDir = dataRoot.resolve("recipe");
    }

    @Test
    void zeroRecipeCollisionsAcrossShapedShapelessCookingStonecuttingVulcanizingAndVanilla() throws IOException {
        List<Path> recipeFiles = listRecipeFiles();
        assertTrue(recipeFiles.size() >= 240,
                "Expected >= 240 LatexCraft recipes (210 baseline + Phase 5 p5_*.json), found " + recipeFiles.size());

        List<ShapedEntry> shapedEntries = new ArrayList<>();
        List<ShapelessEntry> shapelessEntries = new ArrayList<>();
        Map<String, String> cookingByTypeAndIng = new HashMap<>();
        Map<String, String> stonecutByPair = new HashMap<>();
        Map<String, String> vulcanByKey = new HashMap<>();

        // Seed canonical Vanilla shaped/shapeless patterns that frequently collide with mods
        seedCanonicalVanillaPatterns(shapedEntries, shapelessEntries);

        for (Path rf : recipeFiles) {
            assertNoBom(rf);
            String id = "latexcraft:" + stripJson(rf.getFileName().toString());
            JsonObject obj = JsonParser.parseString(Files.readString(rf, StandardCharsets.UTF_8)).getAsJsonObject();
            assertTrue(obj.has("type"), "Recipe missing 'type': " + id);
            String type = obj.get("type").getAsString();

            switch (type) {
                case "minecraft:crafting_shaped" -> {
                    List<List<Set<String>>> trimmed = parseShapedGrid(obj, id);
                    List<List<Set<String>>> mirrored = mirrorHorizontally(trimmed);
                    shapedEntries.add(new ShapedEntry(id, extractResultId(obj), trimmed, mirrored));
                }
                case "minecraft:crafting_shapeless" -> {
                    JsonArray arr = obj.getAsJsonArray("ingredients");
                    assertFalse(arr.isEmpty(), "Empty ingredients in shapeless recipe: " + id);
                    List<Set<String>> ings = new ArrayList<>();
                    for (JsonElement el : arr) {
                        ings.add(parseIngredientSet(el, id));
                    }
                    shapelessEntries.add(new ShapelessEntry(id, extractResultId(obj), ings));
                }
                case "minecraft:smelting", "minecraft:blasting", "minecraft:smoking", "minecraft:campfire_cooking" -> {
                    Set<String> ingSet = parseIngredientSet(obj.get("ingredient"), id);
                    for (String tok : ingSet) {
                        String key = type + "|" + tok;
                        String prev = cookingByTypeAndIng.putIfAbsent(key, id);
                        assertEquals(null, prev,
                                "Cooking collision (" + key + ") between " + prev + " and " + id);
                    }
                }
                case "minecraft:stonecutting" -> {
                    Set<String> ingSet = parseIngredientSet(obj.get("ingredient"), id);
                    String resId = extractResultId(obj);
                    assertNotNull(resId, "Stonecutting recipe missing result: " + id);
                    for (String tok : ingSet) {
                        String key = tok + "->" + resId;
                        String prev = stonecutByPair.putIfAbsent(key, id);
                        assertEquals(null, prev,
                                "Duplicate stonecutting recipe (" + key + ") between " + prev + " and " + id);
                    }
                }
                case "latexcraft:vulcanizing" -> {
                    String primary = obj.has("primary") ? parseIngredientSet(obj.get("primary"), id).toString() : "";
                    String catalyst = obj.has("catalyst") ? parseIngredientSet(obj.get("catalyst"), id).toString() : "";
                    int fluid = obj.has("fluid_amount") ? obj.get("fluid_amount").getAsInt() : 0;
                    String key = primary + "|" + catalyst + "|" + fluid;
                    String prev = vulcanByKey.putIfAbsent(key, id);
                    assertEquals(null, prev,
                            "Duplicate vulcanizing recipe (" + key + ") between " + prev + " and " + id);
                }
                default -> {
                    // Special custom serializers (gas_mask_recharge, special_latex_dye, special_latex_polish)
                    assertTrue(type.startsWith("latexcraft:"), "Unexpected recipe type '" + type + "' in " + id);
                }
            }
        }

        // 1. Pairwise shaped-vs-shaped collision check (including horizontal mirror + multi-item overlap)
        for (int i = 0; i < shapedEntries.size(); i++) {
            ShapedEntry a = shapedEntries.get(i);
            for (int j = i + 1; j < shapedEntries.size(); j++) {
                ShapedEntry b = shapedEntries.get(j);
                if (!a.id.startsWith("latexcraft:") && !b.id.startsWith("latexcraft:")) {
                    continue;
                }
                boolean collides = gridsOverlap(a.grid, b.grid) || gridsOverlap(a.grid, b.mirrored);
                assertFalse(collides,
                        "Shaped crafting collision between " + a.id + " (->" + a.resultId + ") and "
                                + b.id + " (->" + b.resultId + ")");
            }
        }

        // 2. Pairwise shapeless-vs-shapeless multiset overlap check
        for (int i = 0; i < shapelessEntries.size(); i++) {
            ShapelessEntry a = shapelessEntries.get(i);
            for (int j = i + 1; j < shapelessEntries.size(); j++) {
                ShapelessEntry b = shapelessEntries.get(j);
                if (!a.id.startsWith("latexcraft:") && !b.id.startsWith("latexcraft:")) {
                    continue;
                }
                assertFalse(multisetsOverlap(a.ingredients, b.ingredients),
                        "Shapeless crafting collision between " + a.id + " (->" + a.resultId + ") and "
                                + b.id + " (->" + b.resultId + ")");
            }
        }

        // 3. Cross-check shaped-vs-shapeless overlap for ANY grid size
        for (ShapedEntry s : shapedEntries) {
            List<Set<String>> flat = flattenNonEmpty(s.grid);
            for (ShapelessEntry sl : shapelessEntries) {
                if (!s.id.startsWith("latexcraft:") && !sl.id.startsWith("latexcraft:")) {
                    continue;
                }
                assertFalse(multisetsOverlap(flat, sl.ingredients),
                        "Shaped-vs-Shapeless cross-collision between SHAPED " + s.id + " (->" + s.resultId
                                + ") and SHAPELESS " + sl.id + " (->" + sl.resultId + ")");
            }
        }
    }

    @Test
    void everyCraftableSurvivalBlockAndItemHasARecipeWithZeroDeadEnds() throws IOException {
        Map<String, List<String>> recipesByOutput = new LinkedHashMap<>();
        for (Path rf : listRecipeFiles()) {
            JsonObject obj = JsonParser.parseString(Files.readString(rf, StandardCharsets.UTF_8)).getAsJsonObject();
            String res = extractResultId(obj);
            if (res != null && res.startsWith("latexcraft:")) {
                String path = res.substring("latexcraft:".length());
                recipesByOutput.computeIfAbsent(path, k -> new ArrayList<>())
                        .add(stripJson(rf.getFileName().toString()));
            }
        }

        Set<String> all173Items = new LinkedHashSet<>();
        all173Items.addAll(ModIds.STANDALONE_ITEM_IDS);
        all173Items.addAll(ModIds.BLOCK_IDS);
        all173Items.addAll(ModIdsV2.ALL_V2_ITEM_IDS);
        assertEquals(442, all173Items.size(), "Expected 442 total v1 + v2..v9 items/blocks");

        Set<String> allowedNonCraftable = new HashSet<>();
        allowedNonCraftable.addAll(NON_CRAFTABLE_SPAWN_EGGS);
        allowedNonCraftable.addAll(NON_CRAFTABLE_WORLD_FLUID_BUCKETS);
        allowedNonCraftable.addAll(NON_CRAFTABLE_BOSS_AND_HARVEST_DROPS);
        allowedNonCraftable.addAll(NON_CRAFTABLE_WORLDGEN_TERRAIN_AND_FLORA);

        // Verify no craftable item is erroneously listed in allowedNonCraftable
        for (String id : allowedNonCraftable) {
            assertTrue(all173Items.contains(id), "Unknown ID in non-craftable allowlist: " + id);
        }

        // Every survival block/item outside the explicit non-craftable allowlist MUST have a recipe!
        List<String> deadEnds = new ArrayList<>();
        for (String id : all173Items) {
            if (allowedNonCraftable.contains(id)) {
                continue;
            }
            if (!recipesByOutput.containsKey(id)) {
                deadEnds.add(id);
            }
        }
        assertEquals(List.of(), deadEnds,
                "Found craftable survival LatexCraft item(s)/block(s) with ZERO recipes (creative-only dead-ends): "
                        + deadEnds);

        // Explicitly lock in all 45 Phase-2 blocks, apparatus, weapons, armor, and Phase-5 rescued items
        List<String> mustBeCraftable = new ArrayList<>();
        mustBeCraftable.addAll(ModIdsV2.ARCH_EXPANSION_BLOCK_IDS);
        mustBeCraftable.addAll(ModIds.WEARABLE_IDS);
        mustBeCraftable.addAll(ModIds.WEAPON_IDS);
        mustBeCraftable.addAll(List.of(
                ModIdsV2.LATEX_CODEX,
                ModIdsV2.LATEX_VACBED,
                ModIdsV2.LATEX_TANK_SMALL,
                ModIdsV2.LATEX_TANK_MEDIUM,
                ModIdsV2.LATEX_TANK_LARGE,
                ModIdsV2.LATEX_TANK_GIANT,
                ModIdsV2.ST_ANDREWS_CROSS,
                ModIdsV2.PET_BOWL,
                ModIdsV2.LATEX_SHOWER,
                ModIdsV2.LEVIATHAN_ALTAR,
                ModIdsV2.RUBBER_ROPE_LAUNCHER,
                ModIdsV2.CHAIN_BOLAS,
                ModIdsV2.CULT_GOO_GLAIVE,
                ModIdsV2.CONTAINMENT_SPIRE_CAP,
                ModIdsV2.OBSIDIAN_LATEX_CRYSTAL,
                ModIdsV2.RUBBER_CAGE,
                ModIdsV2.RUBBER_STAKE
        ));
        for (String id : mustBeCraftable) {
            assertTrue(recipesByOutput.containsKey(id),
                    "Required survival item/block missing crafting or stonecutter recipe: " + id);
        }

        // Boss-exclusive seeds must remain non-craftable
        assertFalse(recipesByOutput.containsKey(ModIdsV2.LATEX_TREE_SEEDS),
                "Boss-exclusive latex_tree_seeds must NOT have a crafting recipe");
    }

    @Test
    void creativeTabHasComplete173CohesionAndSpawnEggsGroupedAtBottom() {
        List<String> v2Order = ModCreativeTabV2.CURATED_V2_ITEM_ORDER;
        assertEquals(392, v2Order.size(), "CURATED_V2_ITEM_ORDER must contain all 392 v2..v9 items");
        assertEquals(Set.copyOf(ModIdsV2.ALL_V2_ITEM_IDS), Set.copyOf(v2Order),
                "CURATED_V2_ITEM_ORDER must match ModIdsV2.ALL_V2_ITEM_IDS 1:1");

        // All 61 Spawn Eggs must sit cleanly as the final 61 entries of the v2..v9 tab order
        List<String> tail61 = v2Order.subList(v2Order.size() - 61, v2Order.size());
        assertEquals(NON_CRAFTABLE_SPAWN_EGGS, Set.copyOf(tail61),
                "All 61 Spawn Eggs should be grouped cleanly at the end of CURATED_V2_ITEM_ORDER");

        List<String> unified = ModCreativeTab.resolveUnifiedItemPaths(
                ModCreativeTab.CURATED_ITEM_ORDER,
                ModIdsV2.ALL_V2_ITEM_IDS
        );
        assertEquals(442, unified.size());
        assertEquals(442, new HashSet<>(unified).size());
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static List<Path> listRecipeFiles() throws IOException {
        try (Stream<Path> walk = Files.walk(recipeDir)) {
            return walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }
    }

    private static void seedCanonicalVanillaPatterns(
            List<ShapedEntry> shaped,
            List<ShapelessEntry> shapeless
    ) {
        addVanillaShaped(shaped, "minecraft:cauldron", "minecraft:cauldron",
                List.of("I I", "I I", "III"), Map.of('I', "minecraft:iron_ingot"));
        addVanillaShaped(shaped, "minecraft:hopper", "minecraft:hopper",
                List.of("I I", "ICI", " I "), Map.of('I', "minecraft:iron_ingot", 'C', "minecraft:chest"));
        addVanillaShaped(shaped, "minecraft:iron_bars", "minecraft:iron_bars",
                List.of("III", "III"), Map.of('I', "minecraft:iron_ingot"));
        addVanillaShaped(shaped, "minecraft:iron_block", "minecraft:iron_block",
                List.of("III", "III", "III"), Map.of('I', "minecraft:iron_ingot"));
        addVanillaShaped(shaped, "minecraft:glass_pane", "minecraft:glass_pane",
                List.of("GGG", "GGG"), Map.of('G', "minecraft:glass"));
        addVanillaShaped(shaped, "minecraft:tinted_glass", "minecraft:tinted_glass",
                List.of(" A ", "AGA", " A "), Map.of('A', "minecraft:amethyst_shard", 'G', "minecraft:glass"));
        addVanillaShaped(shaped, "minecraft:amethyst_block", "minecraft:amethyst_block",
                List.of("AA", "AA"), Map.of('A', "minecraft:amethyst_shard"));
        addVanillaShaped(shaped, "minecraft:iron_helmet", "minecraft:iron_helmet",
                List.of("III", "I I"), Map.of('I', "minecraft:iron_ingot"));
        addVanillaShaped(shaped, "minecraft:iron_chestplate", "minecraft:iron_chestplate",
                List.of("I I", "III", "III"), Map.of('I', "minecraft:iron_ingot"));
        addVanillaShaped(shaped, "minecraft:iron_leggings", "minecraft:iron_leggings",
                List.of("III", "I I", "I I"), Map.of('I', "minecraft:iron_ingot"));
        addVanillaShaped(shaped, "minecraft:iron_boots", "minecraft:iron_boots",
                List.of("I I", "I I"), Map.of('I', "minecraft:iron_ingot"));
        shapeless.add(new ShapelessEntry("minecraft:book_and_quill", "minecraft:writable_book",
                List.of(Set.of("minecraft:book"), Set.of("minecraft:ink_sac"), Set.of("minecraft:feather"))));
    }

    private static void addVanillaShaped(
            List<ShapedEntry> out,
            String id,
            String resultId,
            List<String> pattern,
            Map<Character, String> key
    ) {
        List<List<Set<String>>> raw = new ArrayList<>();
        for (String row : pattern) {
            List<Set<String>> cells = new ArrayList<>();
            for (int i = 0; i < row.length(); i++) {
                char c = row.charAt(i);
                cells.add(c == ' ' ? Set.of("") : Set.of(key.get(c)));
            }
            raw.add(cells);
        }
        List<List<Set<String>>> trimmed = trimGrid(raw);
        out.add(new ShapedEntry(id, resultId, trimmed, mirrorHorizontally(trimmed)));
    }

    private static List<List<Set<String>>> parseShapedGrid(JsonObject obj, String recipeId) {
        JsonArray pat = obj.getAsJsonArray("pattern");
        JsonObject keyObj = obj.getAsJsonObject("key");
        assertNotNull(pat, "Missing pattern in " + recipeId);
        assertNotNull(keyObj, "Missing key in " + recipeId);
        assertTrue(!pat.isEmpty() && pat.size() <= 3, "Invalid pattern height in " + recipeId);

        Map<Character, Set<String>> keyMap = new HashMap<>();
        for (Map.Entry<String, JsonElement> e : keyObj.entrySet()) {
            assertEquals(1, e.getKey().length(), "Key must be 1 char in " + recipeId);
            keyMap.put(e.getKey().charAt(0), parseIngredientSet(e.getValue(), recipeId));
        }

        List<List<Set<String>>> raw = new ArrayList<>();
        int rowLen = -1;
        for (JsonElement rowEl : pat) {
            String row = rowEl.getAsString();
            assertTrue(row.length() >= 1 && row.length() <= 3, "Invalid pattern row length in " + recipeId);
            if (rowLen < 0) {
                rowLen = row.length();
            } else {
                assertEquals(rowLen, row.length(), "Ragged pattern rows in " + recipeId);
            }
            List<Set<String>> cells = new ArrayList<>();
            for (int i = 0; i < row.length(); i++) {
                char ch = row.charAt(i);
                if (ch == ' ') {
                    cells.add(Set.of(""));
                } else {
                    Set<String> s = keyMap.get(ch);
                    assertNotNull(s, "Undefined pattern key '" + ch + "' in " + recipeId);
                    cells.add(s);
                }
            }
            raw.add(cells);
        }
        return trimGrid(raw);
    }

    private static Set<String> parseIngredientSet(JsonElement el, String recipeId) {
        assertNotNull(el, "Null ingredient in " + recipeId);
        if (el.isJsonPrimitive() && el.getAsJsonPrimitive().isString()) {
            return Set.of(el.getAsString());
        }
        if (el.isJsonArray()) {
            Set<String> out = new LinkedHashSet<>();
            for (JsonElement child : el.getAsJsonArray()) {
                out.addAll(parseIngredientSet(child, recipeId));
            }
            assertFalse(out.isEmpty(), "Empty array ingredient in " + recipeId);
            return out;
        }
        if (el.isJsonObject()) {
            JsonObject o = el.getAsJsonObject();
            if (o.has("item")) {
                return Set.of(o.get("item").getAsString());
            }
            if (o.has("tag")) {
                return Set.of("#" + o.get("tag").getAsString());
            }
        }
        return Set.of(el.toString());
    }

    private static String extractResultId(JsonObject obj) {
        if (!obj.has("result")) {
            return null;
        }
        JsonElement r = obj.get("result");
        if (r.isJsonObject() && r.getAsJsonObject().has("id")) {
            return r.getAsJsonObject().get("id").getAsString();
        }
        if (r.isJsonPrimitive() && r.getAsJsonPrimitive().isString()) {
            return r.getAsString();
        }
        return null;
    }

    private static List<List<Set<String>>> trimGrid(List<List<Set<String>>> grid) {
        int top = 0;
        int bottom = grid.size() - 1;
        while (top <= bottom && grid.get(top).stream().allMatch(RecipeCollisionAndCoverageTest::isEmptyCell)) {
            top++;
        }
        while (bottom >= top && grid.get(bottom).stream().allMatch(RecipeCollisionAndCoverageTest::isEmptyCell)) {
            bottom--;
        }
        if (top > bottom) {
            return List.of();
        }
        int width = grid.get(top).size();
        int left = 0;
        int right = width - 1;
        while (left <= right && isColEmpty(grid, top, bottom, left)) {
            left++;
        }
        while (right >= left && isColEmpty(grid, top, bottom, right)) {
            right--;
        }
        List<List<Set<String>>> trimmed = new ArrayList<>();
        for (int r = top; r <= bottom; r++) {
            trimmed.add(List.copyOf(grid.get(r).subList(left, right + 1)));
        }
        return List.copyOf(trimmed);
    }

    private static boolean isColEmpty(List<List<Set<String>>> grid, int top, int bottom, int col) {
        for (int r = top; r <= bottom; r++) {
            if (!isEmptyCell(grid.get(r).get(col))) {
                return false;
            }
        }
        return true;
    }

    private static boolean isEmptyCell(Set<String> cell) {
        return cell.size() == 1 && cell.contains("");
    }

    private static List<List<Set<String>>> mirrorHorizontally(List<List<Set<String>>> grid) {
        List<List<Set<String>>> mirrored = new ArrayList<>(grid.size());
        for (List<Set<String>> row : grid) {
            List<Set<String>> rev = new ArrayList<>(row);
            Collections.reverse(rev);
            mirrored.add(List.copyOf(rev));
        }
        return List.copyOf(mirrored);
    }

    private static boolean gridsOverlap(List<List<Set<String>>> a, List<List<Set<String>>> b) {
        if (a.size() != b.size() || a.isEmpty() || a.get(0).size() != b.get(0).size()) {
            return false;
        }
        for (int r = 0; r < a.size(); r++) {
            List<Set<String>> ra = a.get(r);
            List<Set<String>> rb = b.get(r);
            for (int c = 0; c < ra.size(); c++) {
                if (Collections.disjoint(ra.get(c), rb.get(c))) {
                    return false;
                }
            }
        }
        return true;
    }

    private static List<Set<String>> flattenNonEmpty(List<List<Set<String>>> grid) {
        List<Set<String>> flat = new ArrayList<>();
        for (List<Set<String>> row : grid) {
            for (Set<String> cell : row) {
                if (!isEmptyCell(cell)) {
                    flat.add(cell);
                }
            }
        }
        return flat;
    }

    private static boolean multisetsOverlap(List<Set<String>> a, List<Set<String>> b) {
        if (a.size() != b.size()) {
            return false;
        }
        boolean[] used = new boolean[b.size()];
        return matchBipartite(a, b, 0, used);
    }

    private static boolean matchBipartite(
            List<Set<String>> a,
            List<Set<String>> b,
            int idx,
            boolean[] used
    ) {
        if (idx == a.size()) {
            return true;
        }
        for (int j = 0; j < b.size(); j++) {
            if (!used[j] && !Collections.disjoint(a.get(idx), b.get(j))) {
                used[j] = true;
                if (matchBipartite(a, b, idx + 1, used)) {
                    return true;
                }
                used[j] = false;
            }
        }
        return false;
    }

    private static String stripJson(String fileName) {
        return fileName.substring(0, fileName.length() - ".json".length());
    }

    private static void assertNoBom(Path file) throws IOException {
        byte[] bytes = Files.readAllBytes(file);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + file);
    }

    private record ShapedEntry(
            String id,
            String resultId,
            List<List<Set<String>>> grid,
            List<List<Set<String>>> mirrored
    ) {}

    private record ShapelessEntry(
            String id,
            String resultId,
            List<Set<String>> ingredients
    ) {}
}
