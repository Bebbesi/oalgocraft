package com.latexcraft.v2.dim;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Regression test locking in MC 26.4 heightmap motion-blocking tag coverage
 * ({@code data/minecraft/tags/block/blocks_motion_no_leaves.json}) so {@code OCEAN_FLOOR},
 * {@code MOTION_BLOCKING}, and {@code MOTION_BLOCKING_NO_LEAVES} recognize all solid
 * {@code latexcraft:*} terrain, log, mushroom, and structural blocks (preventing
 * {@code SurfaceWaterDepthFilter} from rejecting trees and giant mushrooms in the Latex Dimension).
 */
class LatexDimensionHeightmapTagTest {

    private static final List<String> REQUIRED_TERRAIN_BLOCKS = List.of(
            ModIdsV2.DIM_RUBBER_GRASS,
            ModIdsV2.GLOSSY_OBSIDIAN_TURF,
            ModIdsV2.LATEX_BASIN_MUD,
            ModIdsV2.VULCANIZED_COBBLE,
            ModIdsV2.RUBBER_WASTE_ROCK,
            ModIdsV2.CITADEL_SLATE_BLOCK,
            ModIdsV2.CRIMSON_RESIN_STONE,
            ModIdsV2.VULCANIZED_BASALT,
            ModIdsV2.METALLIC_RUBBER_SHALE,
            ModIdsV2.STRIATED_RUBBER_STRATA,
            ModIdsV2.MOSSY_VULCANIZED_COBBLE,
            ModIdsV2.RESIN_VEINED_SLATE,
            ModIdsV2.PEARLESCENT_LATEX_SHALE,
            ModIdsV2.CURED_RESIN_AMBER_BLOCK,
            ModIdsV2.AMETHYST_LATEX_GEODE_CORE,
            ModIdsV2.GOO_INFUSED_BASALT,
            ModIdsV2.CRACKED_GOO_VENT
    );

    private static final List<String> REQUIRED_TREE_AND_NATURAL_SOLIDS = List.of(
            ModIdsV2.LATEX_TREE_LOG,
            ModIdsV2.CHROME_LATEX_LOG,
            ModIdsV2.CRIMSON_RESIN_LOG,
            ModIdsV2.GIANT_LATEX_MUSHROOM_STEM,
            ModIdsV2.GIANT_LATEX_MUSHROOM_CAP,
            ModIdsV2.GIANT_ROSE_MUSHROOM_STEM,
            ModIdsV2.GIANT_ROSE_MUSHROOM_CAP,
            ModIdsV2.RUBBER_BOULDER
    );

    private static final List<String> REQUIRED_ARCHITECTURAL_AND_APPARATUS_SOLIDS = List.of(
            ModIds.BLACK_LATEX_BLOCK,
            ModIds.CRIMSON_LATEX_BLOCK,
            ModIds.PINK_LATEX_BLOCK,
            ModIds.CYAN_LATEX_BLOCK,
            ModIds.WHITE_LATEX_BLOCK,
            ModIds.SMOKED_LATEX_BLOCK,
            ModIds.LATEX_PANEL,
            ModIds.LATEX_TILES,
            ModIds.PADDED_LATEX_BLOCK,
            ModIds.RUBBER_BLOCK,
            ModIds.RUBBER_STEEL_BLOCK,
            ModIds.RUBBER_STEEL_GRATE,
            ModIds.HAZARD_RUBBER_BLOCK,
            ModIds.SOLID_GOO_BLOCK,
            ModIds.LATEX_TAP,
            ModIds.LATEX_VAT,
            ModIds.VULCANIZER,
            ModIds.TETHER_POST,
            ModIdsV2.PADDED_CELL_WALL,
            ModIdsV2.PADDED_CELL_FLOOR,
            ModIdsV2.PADDED_CELL_DOOR,
            ModIdsV2.LATEX_PRISON_BARS,
            ModIdsV2.RUBBER_PRISON_BARS,
            ModIdsV2.STEEL_PRISON_BARS,
            ModIdsV2.REINFORCED_PRISON_WALL,
            ModIdsV2.REINFORCED_PRISON_DOOR,
            ModIdsV2.CONTAINMENT_GLASS,
            ModIdsV2.INDUSTRIAL_STEEL_PILLAR,
            ModIdsV2.INDUSTRIAL_CATWALK,
            ModIdsV2.CAUTION_TRIM_BLOCK,
            ModIdsV2.DRAIN_GRATE,
            ModIdsV2.VULCANIZED_PORTAL_FRAME,
            ModIdsV2.LEVIATHAN_ALTAR,
            ModIdsV2.RUBBER_CAGE,
            ModIdsV2.CONTAINMENT_SPIRE_CAP,
            ModIdsV2.LATEX_VACBED,
            ModIdsV2.LATEX_TANK_SMALL,
            ModIdsV2.LATEX_TANK_MEDIUM,
            ModIdsV2.LATEX_TANK_LARGE,
            ModIdsV2.LATEX_TANK_GIANT,
            ModIdsV2.ST_ANDREWS_CROSS,
            ModIdsV2.LATEX_SHOWER,
            ModIdsV2.PET_BOWL
    );

    private static final List<String> FORBIDDEN_IN_BLOCKS_MOTION_NO_LEAVES = List.of(
            // Leaves belong strictly in #minecraft:leaves so MOTION_BLOCKING_NO_LEAVES passes through canopies
            ModIdsV2.LATEX_TREE_LEAVES,
            ModIdsV2.CHROME_LATEX_LEAVES,
            ModIdsV2.CRIMSON_RESIN_LEAVES,
            // Fluids & portal must NEVER block OCEAN_FLOOR heightmap
            ModIds.LIQUID_LATEX_BLOCK,
            ModIdsV2.BLACK_LIQUID_LATEX_BLOCK,
            ModIdsV2.WHITE_LIQUID_LATEX_BLOCK,
            ModIdsV2.LIQUID_GOO_BLOCK,
            ModIdsV2.LATEX_PORTAL,
            // Plants, bushes, mushrooms, vines, sapling, fruit, lotus
            ModIdsV2.LATEX_TREE_SAPLING,
            ModIdsV2.LATEX_TREE_FRUIT_BLOCK,
            ModIdsV2.GOO_REED,
            ModIdsV2.LATEX_BULB_PLANT,
            ModIdsV2.RUBBER_FERN,
            ModIdsV2.BLACK_LATEX_MUSHROOM,
            ModIdsV2.RUBBER_BUSH,
            ModIdsV2.GLOWING_RESIN_BUSH,
            ModIdsV2.HANGING_GOO_TENDRIL,
            ModIdsV2.METALLIC_FERN,
            ModIdsV2.GLOSSY_TALL_GRASS,
            ModIdsV2.RESIN_LOTUS,
            // Thin non-solid traps, crystals, light strips & stakes
            ModIds.LATEX_GOO_TRAP,
            ModIds.PRESSURE_GOO_MINE,
            ModIdsV2.OBSIDIAN_LATEX_CRYSTAL,
            ModIdsV2.ROSE_CRYSTAL_SPIRE,
            ModIdsV2.CELL_LIGHT_STRIP,
            ModIdsV2.RUBBER_STAKE,
            // Phase 3 non-solid crystals, formations, flora & saplings
            ModIdsV2.DRIPPING_LATEX_STALACTITE,
            ModIdsV2.GLOSSY_PEBBLE_CLUSTER,
            ModIdsV2.CHROME_MINERAL_CLUSTER,
            ModIdsV2.CRIMSON_CRYSTAL_CLUSTER,
            ModIdsV2.VELVET_RUBBER_BLOSSOM,
            ModIdsV2.CHROME_ORCHID,
            ModIdsV2.LUMINOUS_GOO_BELL,
            ModIdsV2.SPIRAL_LATEX_VINE,
            ModIdsV2.RUBBER_CLOVER_CARPET,
            ModIdsV2.METALLIC_BRAMBLE,
            ModIdsV2.CRIMSON_SPORE_CAP,
            ModIdsV2.BIOLUMINESCENT_SHELF_FUNGUS,
            ModIdsV2.CHROME_LATEX_SAPLING,
            ModIdsV2.CRIMSON_RESIN_SAPLING,
            ModIdsV2.RUBBER_LILY_CLUSTER,
            ModIdsV2.LATEX_PITCHER_PLANT,
            // Wave v1.0.61 non-solid aquatic flora, coral, anemones, curtains, kelp, shells & vents
            ModIdsV2.GLOWING_LATEX_CORAL_FAN,
            ModIdsV2.BIOLUMINESCENT_SEA_ANEMONE,
            ModIdsV2.WEEPING_CRYSTAL_CURTAIN,
            ModIdsV2.FLOATING_LOTUS_LANTERN,
            ModIdsV2.ABYSSAL_KELP_FROND,
            ModIdsV2.PEARLESCENT_SHELL_CLUSTER,
            ModIdsV2.VOLCANIC_OBSIDIAN_VENT_CAP,
            ModIdsV2.LUMINOUS_AMBER_STALAGMITE,
            // Wave v1.0.62 non-solid flora, moss, vines, lily pad, geode bud & step stone
            ModIdsV2.VELVET_MOSS_CARPET,
            ModIdsV2.CRIMSON_HANGING_LANTERN_VINE,
            ModIdsV2.BIOLUMINESCENT_LILY_PAD,
            ModIdsV2.GLOWING_RESIN_GEODE_BUD,
            ModIdsV2.OBSIDIAN_CRYSTAL_STEP_STONE,
            // Wave v1.0.64 non-solid waterlogged flora, vines, ferns, orchids, anemones & mushrooms
            ModIdsV2.PEARLESCENT_RIVER_PEBBLES,
            ModIdsV2.WEEPING_ROSE_WILLOW_VINES,
            ModIdsV2.VELVET_ORCHID_CLUSTER,
            ModIdsV2.GIANT_CRYSTAL_ANEMONE,
            ModIdsV2.BIOLUMINESCENT_TALL_FERN,
            ModIdsV2.CRIMSON_RESIN_SAPLING_CLUSTER,
            ModIdsV2.ABYSSAL_TUBE_WORM_COLONY,
            ModIdsV2.LUMINOUS_JELLY_CAP_MUSHROOM,
            // Wave v1.0.65 non-solid amethyst crystal leaves & hanging climbable banyan roots
            ModIdsV2.AMETHYST_CRYSTAL_LEAVES,
            ModIdsV2.GLOWING_BANYAN_ROOTS,
            // Wave v1.0.66 non-solid royal carpet rug & 5 waterlogged sculpted flora/crystal clusters
            ModIdsV2.VELVET_ROYAL_RUG_CARPET,
            ModIdsV2.GLOWING_SPORE_BLOSSOM_HANGING,
            ModIdsV2.ABYSSAL_SEA_FAN_TALL,
            ModIdsV2.CRYSTAL_REED_STALK,
            ModIdsV2.OBSIDIAN_CRYSTAL_CLUSTER_TALL,
            ModIdsV2.CRIMSON_VELVET_CAP_FUNGUS,
            // Wave v1.0.67 non-solid royal carpet runner
            ModIdsV2.VELVET_CARPET_RUNNER
    );

    private static final List<String> CANOPY_AND_SPIRE_PLACED_FEATURES = List.of(
            "giant_latex_sequoia",
            "latex_tree_wild",
            "weeping_goo_willow",
            "crimson_resin_tree",
            "giant_latex_mushroom_patch",
            "containment_spire_cluster"
    );

    private static Path resourcesRoot;
    private static Path minecraftBlockTagsDir;
    private static Path latexDataDir;

    @BeforeAll
    static void locateResources() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        resourcesRoot = candidate.resolve("src/main/resources");
        minecraftBlockTagsDir = resourcesRoot.resolve("data/minecraft/tags/block");
        latexDataDir = resourcesRoot.resolve("data/latexcraft");
    }

    @Test
    void blocksMotionNoLeavesTagCoversEverySolidBlockAndZeroInvalidOrNonSolidEntries() throws IOException {
        Path tagPath = minecraftBlockTagsDir.resolve("blocks_motion_no_leaves.json");
        assertTrue(Files.isRegularFile(tagPath), "Missing MC 26.4 heightmap tag: " + tagPath);

        byte[] rawBytes = Files.readAllBytes(tagPath);
        assertFalse(rawBytes.length >= 3
                        && rawBytes[0] == (byte) 0xEF
                        && rawBytes[1] == (byte) 0xBB
                        && rawBytes[2] == (byte) 0xBF,
                "blocks_motion_no_leaves.json must not have UTF-8 BOM");

        JsonObject obj = parseObject(tagPath);
        assertTrue(obj.has("replace") && !obj.get("replace").getAsBoolean(),
                "blocks_motion_no_leaves.json must set \"replace\": false so vanilla blocks remain intact");
        assertTrue(obj.has("values") && obj.get("values").isJsonArray(),
                "blocks_motion_no_leaves.json must contain a 'values' array");

        Set<String> v1v2RegisteredBlocks = new HashSet<>();
        v1v2RegisteredBlocks.addAll(ModIds.BLOCK_IDS);
        v1v2RegisteredBlocks.add(ModIds.LIQUID_LATEX_BLOCK);
        v1v2RegisteredBlocks.addAll(ModIdsV2.BLOCK_IDS);

        Set<String> registeredBlocks = new HashSet<>(v1v2RegisteredBlocks);
        registeredBlocks.addAll(com.latexcraft.v3.V3TestRegistrySupport.allV3BlockIds());

        Set<String> tagPaths = new HashSet<>();
        Set<String> v1v2TagPaths = new HashSet<>();
        JsonArray values = obj.getAsJsonArray("values");
        for (JsonElement el : values) {
            String entry = el.getAsString();
            assertTrue(entry.startsWith("latexcraft:"),
                    "Expected latexcraft:<id> entry in blocks_motion_no_leaves.json, got: " + entry);
            String path = entry.substring("latexcraft:".length());
            assertTrue(registeredBlocks.contains(path),
                    "Unregistered or typo block ID in blocks_motion_no_leaves.json: " + entry);
            assertTrue(tagPaths.add(path),
                    "Duplicate block ID in blocks_motion_no_leaves.json: " + entry);
            if (v1v2RegisteredBlocks.contains(path)) {
                v1v2TagPaths.add(path);
            }
            // V3 safety: leaves, saplings, flora, fluids, and hanging vines must never block heightmap
            assertFalse(path.endsWith("_leaves") || path.endsWith("_sapling")
                            || path.startsWith("v3_flora_") || "molten_latex_block".equals(path)
                            || "weeping_white_latex_vine".equals(path),
                    "Non-solid V3 leaf/sapling/flora/fluid must NOT be in blocks_motion_no_leaves.json: " + entry);
        }

        for (String id : REQUIRED_TERRAIN_BLOCKS) {
            assertTrue(tagPaths.contains(id), "Missing terrain block in blocks_motion_no_leaves.json: " + id);
        }
        for (String id : REQUIRED_TREE_AND_NATURAL_SOLIDS) {
            assertTrue(tagPaths.contains(id), "Missing tree/natural solid in blocks_motion_no_leaves.json: " + id);
        }
        for (String id : REQUIRED_ARCHITECTURAL_AND_APPARATUS_SOLIDS) {
            assertTrue(tagPaths.contains(id), "Missing solid architectural/machine/tank block in blocks_motion_no_leaves.json: " + id);
        }
        for (String id : FORBIDDEN_IN_BLOCKS_MOTION_NO_LEAVES) {
            assertFalse(tagPaths.contains(id), "Non-solid/leaf/fluid block must NOT be in blocks_motion_no_leaves.json: " + id);
        }

        assertEquals(v1v2RegisteredBlocks.size(), v1v2TagPaths.size() + FORBIDDEN_IN_BLOCKS_MOTION_NO_LEAVES.size(),
                "Every registered v1/v2 LatexCraft block must be explicitly classified as solid-included or non-solid-excluded");
    }

    @Test
    void leavesTagIncludesAllThreeLatexDimensionCanopyLeaves() throws IOException {
        Path leavesPath = minecraftBlockTagsDir.resolve("leaves.json");
        assertTrue(Files.isRegularFile(leavesPath), "Missing data/minecraft/tags/block/leaves.json");
        JsonObject obj = parseObject(leavesPath);
        assertTrue(obj.has("replace") && !obj.get("replace").getAsBoolean(),
                "leaves.json must set \"replace\": false");

        Set<String> leaves = new HashSet<>();
        for (JsonElement el : obj.getAsJsonArray("values")) {
            leaves.add(el.getAsString());
        }
        assertTrue(leaves.contains("latexcraft:" + ModIdsV2.LATEX_TREE_LEAVES));
        assertTrue(leaves.contains("latexcraft:" + ModIdsV2.CHROME_LATEX_LEAVES));
        assertTrue(leaves.contains("latexcraft:" + ModIdsV2.CRIMSON_RESIN_LEAVES));
    }

    @Test
    void allTreeMushroomAndSpirePlacedFeaturesUseHeightmapBackedTerrainBlocks() throws IOException {
        JsonObject heightmapTag = parseObject(minecraftBlockTagsDir.resolve("blocks_motion_no_leaves.json"));
        Set<String> solidHeightmapIds = new HashSet<>();
        for (JsonElement el : heightmapTag.getAsJsonArray("values")) {
            solidHeightmapIds.add(el.getAsString());
        }

        for (String id : CANOPY_AND_SPIRE_PLACED_FEATURES) {
            Path placedPath = latexDataDir.resolve("worldgen/placed_feature/" + id + ".json");
            assertTrue(Files.isRegularFile(placedPath), "Missing placed_feature: " + id);
            JsonObject placed = parseObject(placedPath);

            String featRef = placed.get("feature").getAsString();
            assertTrue(featRef.startsWith("latexcraft:"), "Expected latexcraft feature in " + id);
            Path featPath = latexDataDir.resolve("worldgen/feature/" + featRef.substring("latexcraft:".length()) + ".json");
            assertTrue(Files.isRegularFile(featPath), "Missing feature target for " + id + ": " + featRef);

            boolean hasHeightmap = false;
            boolean hasSoilPredicate = false;
            for (JsonElement modEl : placed.getAsJsonArray("placement")) {
                JsonObject mod = modEl.getAsJsonObject();
                String type = mod.get("type").getAsString();
                if ("minecraft:heightmap".equals(type)) {
                    String hm = mod.get("heightmap").getAsString();
                    assertTrue("OCEAN_FLOOR".equals(hm) || "MOTION_BLOCKING_NO_LEAVES".equals(hm),
                            "Unexpected heightmap '" + hm + "' in " + id);
                    hasHeightmap = true;
                } else if ("minecraft:block_predicate_filter".equals(type)) {
                    JsonObject pred = mod.getAsJsonObject("predicate");
                    if (pred.has("predicates")) {
                        for (JsonElement pEl : pred.getAsJsonArray("predicates")) {
                            JsonObject sub = pEl.getAsJsonObject();
                            if ("minecraft:matching_blocks".equals(sub.get("type").getAsString())) {
                                hasSoilPredicate = true;
                                for (JsonElement blkEl : sub.getAsJsonArray("blocks")) {
                                    String blkId = blkEl.getAsString();
                                    assertTrue(solidHeightmapIds.contains(blkId),
                                            "Placed feature " + id + " matches ground block '" + blkId
                                                    + "' that is missing from blocks_motion_no_leaves.json!");
                                }
                            }
                        }
                    }
                }
            }
            assertTrue(hasHeightmap, id + " must specify a heightmap placement modifier");
            assertTrue(hasSoilPredicate, id + " must check valid terrain soils beneath origin");
        }
    }

    private static JsonObject parseObject(Path path) throws IOException {
        JsonElement el = JsonParser.parseString(Files.readString(path, StandardCharsets.UTF_8));
        assertTrue(el.isJsonObject(), "Expected JSON object in " + path);
        return el.getAsJsonObject();
    }
}
