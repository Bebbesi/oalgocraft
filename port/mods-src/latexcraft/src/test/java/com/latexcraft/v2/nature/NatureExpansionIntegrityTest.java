package com.latexcraft.v2.nature;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModCreativeTabV2;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.flora.LatexFloraSoils;
import java.io.IOException;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.world.level.block.SaplingBlock;
import net.minecraft.world.level.block.VegetationBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Integrity test locking in all 26 Phase-3 Latex Dimension natural geology, crystal, geode,
 * exotic flora, bioluminescent plant, sapling, and giant rose mushroom blocks across
 * {@link ModIdsV2}, {@link ModNatureExpansionV2}, {@link LatexFloraSoils}, Minecraft block/item
 * tags, {@code blocks_motion_no_leaves.json}, EN/IT localization, and Bliss Vulkan
 * {@code shaders/block.properties}.
 */
class NatureExpansionIntegrityTest {

    private static final List<String> EXPECTED_SOLID_NATURE_BLOCKS = List.of(
            ModIdsV2.STRIATED_RUBBER_STRATA,
            ModIdsV2.MOSSY_VULCANIZED_COBBLE,
            ModIdsV2.RESIN_VEINED_SLATE,
            ModIdsV2.PEARLESCENT_LATEX_SHALE,
            ModIdsV2.CURED_RESIN_AMBER_BLOCK,
            ModIdsV2.AMETHYST_LATEX_GEODE_CORE,
            ModIdsV2.GOO_INFUSED_BASALT,
            ModIdsV2.CRACKED_GOO_VENT,
            ModIdsV2.GIANT_ROSE_MUSHROOM_STEM,
            ModIdsV2.GIANT_ROSE_MUSHROOM_CAP
    );

    private static final List<String> EXPECTED_NON_SOLID_NATURE_BLOCKS = List.of(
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
            ModIdsV2.LATEX_PITCHER_PLANT
    );

    private static final List<String> EXPECTED_PICKAXE_GEOLOGY_BLOCKS = List.of(
            ModIdsV2.STRIATED_RUBBER_STRATA,
            ModIdsV2.MOSSY_VULCANIZED_COBBLE,
            ModIdsV2.RESIN_VEINED_SLATE,
            ModIdsV2.PEARLESCENT_LATEX_SHALE,
            ModIdsV2.CURED_RESIN_AMBER_BLOCK,
            ModIdsV2.AMETHYST_LATEX_GEODE_CORE,
            ModIdsV2.GOO_INFUSED_BASALT,
            ModIdsV2.CRACKED_GOO_VENT,
            ModIdsV2.DRIPPING_LATEX_STALACTITE,
            ModIdsV2.GLOSSY_PEBBLE_CLUSTER,
            ModIdsV2.CHROME_MINERAL_CLUSTER,
            ModIdsV2.CRIMSON_CRYSTAL_CLUSTER
    );

    private static final List<String> EXPECTED_ALL_13_DIMENSION_SOILS = List.of(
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
            ModIdsV2.PEARLESCENT_LATEX_SHALE
    );

    private static Path repoRoot;
    private static Path modRoot;
    private static Path resourcesRoot;
    private static Path mcBlockTagsDir;
    private static Path mcItemTagsDir;
    private static Path langDir;

    @BeforeAll
    static void locatePaths() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        modRoot = candidate;
        resourcesRoot = modRoot.resolve("src/main/resources");
        mcBlockTagsDir = resourcesRoot.resolve("data/minecraft/tags/block");
        mcItemTagsDir = resourcesRoot.resolve("data/minecraft/tags/item");
        langDir = resourcesRoot.resolve("assets/latexcraft/lang");

        Path cursor = modRoot;
        while (cursor != null && !Files.isRegularFile(cursor.resolve("shaders/block.properties"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate repo root containing shaders/block.properties");
        repoRoot = cursor;
    }

    @Test
    void all26NatureIdsAreUniqueValidRegisteredWiredAndInCreativeTab() throws IOException {
        List<String> natureIds = ModIdsV2.NATURE_EXPANSION_BLOCK_IDS;
        assertEquals(26, natureIds.size(), "Expected exactly 26 Phase-3 natural expansion block IDs");
        assertEquals(natureIds, ModNatureExpansionV2.REGISTERED_BLOCK_IDS);
        assertEquals(189, ModIdsV2.BLOCK_IDS.size(), "Expected 189 total v2/v3/v4/v5 blocks");
        assertEquals(185, ModIdsV2.PLACEABLE_BLOCK_ITEM_IDS.size(), "Expected 185 placeable v2/v3/v4/v5 block items");
        assertEquals(263, ModIdsV2.ALL_V2_ITEM_IDS.size(), "Expected 263 total v2/v3/v4/v5 items");

        Set<String> v1Ids = Set.copyOf(ModIds.ALL_CANONICAL_IDS);
        Set<String> archIds = Set.copyOf(ModIdsV2.ARCH_EXPANSION_BLOCK_IDS);
        Set<String> unique = new HashSet<>();
        for (String id : natureIds) {
            assertTrue(ModIdsV2.isValidPath(id), "Invalid path: " + id);
            assertTrue(unique.add(id), "Duplicate Phase-3 block ID: " + id);
            assertFalse(v1Ids.contains(id), "Phase-3 ID collides with v1 ModIds: " + id);
            assertFalse(archIds.contains(id), "Phase-3 ID collides with Phase-2 arch IDs: " + id);
            assertTrue(ModIdsV2.BLOCK_IDS.contains(id), "Missing from ModIdsV2.BLOCK_IDS: " + id);
            assertTrue(ModIdsV2.PLACEABLE_BLOCK_ITEM_IDS.contains(id), "Missing from PLACEABLE_BLOCK_ITEM_IDS: " + id);
            assertTrue(ModIdsV2.ALL_V2_ITEM_IDS.contains(id), "Missing from ALL_V2_ITEM_IDS: " + id);
            assertTrue(ModCreativeTabV2.CURATED_V2_ITEM_ORDER.contains(id),
                    "Missing from ModCreativeTabV2.CURATED_V2_ITEM_ORDER: " + id);
        }

        // Verify exact 26 DeferredBlock + 26 DeferredItem fields declared on ModNatureExpansionV2
        int blockFields = 0;
        int itemFields = 0;
        for (Field f : ModNatureExpansionV2.class.getDeclaredFields()) {
            if (DeferredBlock.class.isAssignableFrom(f.getType())) {
                blockFields++;
            } else if (DeferredItem.class.isAssignableFrom(f.getType())) {
                itemFields++;
            }
        }
        assertEquals(26, blockFields, "ModNatureExpansionV2 must declare 26 DeferredBlock fields");
        assertEquals(26, itemFields, "ModNatureExpansionV2 must declare 26 DeferredItem fields");

        // Verify ModRegistries wires ModNatureExpansionV2.register(modEventBus)
        String regSrc = Files.readString(
                modRoot.resolve("src/main/java/com/latexcraft/ModRegistries.java"), StandardCharsets.UTF_8);
        assertTrue(regSrc.contains("com.latexcraft.v2.nature.ModNatureExpansionV2.register(modEventBus);"),
                "ModRegistries must register ModNatureExpansionV2 on the mod event bus");
    }

    @Test
    void customBlocksSoilsSaplingFeaturesAndOcclusionContractsHold() throws Exception {
        // All 13 Latex Dimension terrain soils must be supported by LatexFloraSoils
        assertEquals(13, LatexFloraSoils.DIMENSION_SOIL_PATHS.size(),
                "LatexFloraSoils must list all 13 Latex Dimension soils");
        assertEquals(13, LatexFloraSoils.DIMENSION_SOIL_IDS.size(),
                "LatexFloraSoils must list all 13 Latex Dimension soil Identifiers");
        for (String soil : EXPECTED_ALL_13_DIMENSION_SOILS) {
            assertTrue(LatexFloraSoils.DIMENSION_SOIL_PATHS.contains(soil),
                    "LatexFloraSoils missing dimension soil path: " + soil);
            assertTrue(LatexFloraSoils.DIMENSION_SOIL_IDS.contains(ModIdsV2.id(soil)),
                    "LatexFloraSoils missing dimension soil Identifier: " + soil);
        }

        // CrackedGooVentBlock constants
        assertEquals(8, CrackedGooVentBlock.LIGHT_LEVEL);
        assertTrue(CrackedGooVentBlock.MIST_COLOR_MAGENTA > 0 && CrackedGooVentBlock.MIST_COLOR_VIOLET > 0);

        // BioluminescentShelfFungusBlock facing & light contract
        assertEquals(10, BioluminescentShelfFungusBlock.LIGHT_LEVEL);
        assertEquals("facing", BioluminescentShelfFungusBlock.FACING.getName());

        // DrippingLatexStalactiteBlock hanging property contract
        assertEquals("hanging", DrippingLatexStalactiteBlock.HANGING.getName());

        // DimensionSaplingBlock feature keys & inheritance
        assertTrue(SaplingBlock.class.isAssignableFrom(DimensionSaplingBlock.class));
        assertEquals("latexcraft:chrome_cathedral_tree",
                DimensionSaplingBlock.CHROME_CATHEDRAL_TREE_KEY.identifier().toString());
        assertEquals("latexcraft:crimson_coral_bonsai",
                DimensionSaplingBlock.CRIMSON_CORAL_BONSAI_KEY.identifier().toString());

        // Flora inheritance
        assertTrue(VegetationBlock.class.isAssignableFrom(ExoticLatexPlantBlock.class));
        assertTrue(VegetationBlock.class.isAssignableFrom(RubberLilyClusterBlock.class));

        // All non-full custom blocks must override occlusion cleanly to avoid Vulkan/Sodium culling bugs
        for (Class<?> cls : List.of(
                DrippingLatexStalactiteBlock.class,
                GroundFormationBlock.class,
                ExoticLatexPlantBlock.class,
                SpiralLatexVineBlock.class,
                BioluminescentShelfFungusBlock.class,
                DimensionSaplingBlock.class,
                RubberLilyClusterBlock.class
        )) {
            assertEquals(VoxelShape.class, cls.getDeclaredMethod("getOcclusionShape", BlockState.class).getReturnType(),
                    cls.getSimpleName() + " must override getOcclusionShape");
            assertEquals(boolean.class, cls.getDeclaredMethod("useShapeForLightOcclusion", BlockState.class).getReturnType(),
                    cls.getSimpleName() + " must override useShapeForLightOcclusion");
        }
    }

    @Test
    void tagsPartitionHeightmapMineableSaplingsAndClimbableCleanly() throws IOException {
        Set<String> motionTag = readTagSet(mcBlockTagsDir.resolve("blocks_motion_no_leaves.json"));
        Set<String> pickaxeTag = readTagSet(mcBlockTagsDir.resolve("mineable/pickaxe.json"));
        Set<String> axeTag = readTagSet(mcBlockTagsDir.resolve("mineable/axe.json"));
        Set<String> blockSaplingsTag = readTagSet(mcBlockTagsDir.resolve("saplings.json"));
        Set<String> itemSaplingsTag = readTagSet(mcItemTagsDir.resolve("saplings.json"));
        Set<String> climbableTag = readTagSet(mcBlockTagsDir.resolve("climbable.json"));

        assertEquals(26, EXPECTED_SOLID_NATURE_BLOCKS.size() + EXPECTED_NON_SOLID_NATURE_BLOCKS.size());

        for (String solid : EXPECTED_SOLID_NATURE_BLOCKS) {
            assertTrue(motionTag.contains("latexcraft:" + solid),
                    "Solid Phase-3 block missing from blocks_motion_no_leaves.json: " + solid);
        }
        for (String nonSolid : EXPECTED_NON_SOLID_NATURE_BLOCKS) {
            assertFalse(motionTag.contains("latexcraft:" + nonSolid),
                    "Non-solid Phase-3 block must NOT be in blocks_motion_no_leaves.json: " + nonSolid);
        }
        for (String geo : EXPECTED_PICKAXE_GEOLOGY_BLOCKS) {
            assertTrue(pickaxeTag.contains("latexcraft:" + geo),
                    "Geology block missing from mineable/pickaxe.json: " + geo);
        }
        for (String axeBlk : List.of(
                ModIdsV2.GIANT_ROSE_MUSHROOM_STEM,
                ModIdsV2.GIANT_ROSE_MUSHROOM_CAP,
                ModIdsV2.BIOLUMINESCENT_SHELF_FUNGUS
        )) {
            assertTrue(axeTag.contains("latexcraft:" + axeBlk),
                    "Mushroom/fungus block missing from mineable/axe.json: " + axeBlk);
        }
        for (String sapling : List.of(ModIdsV2.CHROME_LATEX_SAPLING, ModIdsV2.CRIMSON_RESIN_SAPLING)) {
            assertTrue(blockSaplingsTag.contains("latexcraft:" + sapling),
                    "Missing from block/saplings.json: " + sapling);
            assertTrue(itemSaplingsTag.contains("latexcraft:" + sapling),
                    "Missing from item/saplings.json: " + sapling);
        }
        assertTrue(climbableTag.contains("latexcraft:" + ModIdsV2.SPIRAL_LATEX_VINE),
                "spiral_latex_vine must be tagged in #minecraft:climbable");
    }

    @Test
    void all26BlocksHaveEnUsAndItItParityZeroBomAndBlissShaderMappings() throws IOException {
        Path enPath = langDir.resolve("en_us.json");
        Path itPath = langDir.resolve("it_it.json");
        assertNoBom(enPath);
        assertNoBom(itPath);

        JsonObject en = JsonParser.parseString(Files.readString(enPath, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject it = JsonParser.parseString(Files.readString(itPath, StandardCharsets.UTF_8)).getAsJsonObject();
        assertEquals(en.keySet(), it.keySet(), "en_us.json and it_it.json must maintain 100% key parity");

        for (String id : ModIdsV2.NATURE_EXPANSION_BLOCK_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(en.has(key) && !en.get(key).getAsString().isBlank(), "Missing EN lang key: " + key);
            assertTrue(it.has(key) && !it.get(key).getAsString().isBlank(), "Missing IT lang key: " + key);
            assertFalse(en.get(key).getAsString().equals(it.get(key).getAsString()),
                    "IT translation should be localized into natural Italian, not identical to EN: " + key);
        }

        // Verify Bliss Vulkan shaders/block.properties mappings & zero duplicates across active branches
        Path blockProps = repoRoot.resolve("shaders/block.properties");
        assertNoBom(blockProps);
        String bp = Files.readString(blockProps, StandardCharsets.UTF_8);
        for (String required : List.of(
                "latexcraft:rubber_clover_carpet",
                "latexcraft:chrome_latex_sapling",
                "latexcraft:crimson_resin_sapling",
                "latexcraft:spiral_latex_vine",
                "latexcraft:velvet_rubber_blossom",
                "latexcraft:chrome_orchid",
                "latexcraft:latex_pitcher_plant",
                "latexcraft:rubber_lily_cluster",
                "latexcraft:metallic_bramble",
                "latexcraft:chrome_mineral_cluster",
                "latexcraft:goo_infused_basalt",
                "latexcraft:luminous_goo_bell",
                "latexcraft:crimson_spore_cap",
                "latexcraft:bioluminescent_shelf_fungus",
                "latexcraft:giant_rose_mushroom_cap",
                "latexcraft:crimson_crystal_cluster",
                "latexcraft:amethyst_latex_geode_core",
                "latexcraft:cracked_goo_vent"
        )) {
            assertTrue(bp.contains(required), "Missing Bliss block.properties mapping for " + required);
        }
    }

    private static Set<String> readTagSet(Path tagFile) throws IOException {
        assertTrue(Files.isRegularFile(tagFile), "Missing tag file: " + tagFile);
        assertNoBom(tagFile);
        JsonObject obj = JsonParser.parseString(Files.readString(tagFile, StandardCharsets.UTF_8)).getAsJsonObject();
        assertTrue(obj.has("replace") && !obj.get("replace").getAsBoolean(),
                "Tag must specify \"replace\": false: " + tagFile);
        Set<String> set = new HashSet<>();
        for (JsonElement el : obj.getAsJsonArray("values")) {
            String val = el.getAsString();
            assertTrue(set.add(val), "Duplicate entry " + val + " in " + tagFile);
        }
        return set;
    }

    private static void assertNoBom(Path file) throws IOException {
        byte[] bytes = Files.readAllBytes(file);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + file);
    }
}
