package com.latexcraft.v3.blocks.flora;

import com.latexcraft.ModIds;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSet;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * LatexCraft V3 Botanical Expansion Registry — 38 distinct plant, bush, fern, spore-cap, mushroom,
 * hanging vine, volcanic spire flora, and PR #1380 multi-fluid-logged bioluminescent aquatic flora
 * blocks across 6 botanical families.
 *
 * <p>Strictly dedicated-server safe (zero {@code net.minecraft.client.*} imports). All 38 blocks
 * implement {@link com.latexcraft.v2.nature.LatexFluidLoggable} ({@code waterlogged} +
 * {@code latex_fluid}) so shoreline, flooded-cavern, and deep-ocean/lagoon placements never create
 * underwater air-pocket boxes.
 */
public final class ModFloraV3 {

    public static final String MOD_ID = ModIds.MOD_ID;

    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(MOD_ID);

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    // -------------------------------------------------------------------------
    // Family 1: Glossy Rubber Ferns & Grasses (6)
    // -------------------------------------------------------------------------
    public static final String FERN_SHORT_ID = "v3_flora_fern_short";
    public static final String FERN_TALL_ID = "v3_flora_fern_tall";
    public static final String FERN_CURLED_ID = "v3_flora_fern_curled";
    public static final String FERN_CRIMSON_ID = "v3_flora_fern_crimson";
    public static final String FERN_IVORY_ID = "v3_flora_fern_ivory";
    public static final String FERN_DEWY_ID = "v3_flora_fern_dewy";

    // -------------------------------------------------------------------------
    // Family 2: Latex Bushes & Berry Shrubs (6)
    // -------------------------------------------------------------------------
    public static final String BUSH_RUBBER_BERRY_ID = "v3_flora_bush_rubber_berry";
    public static final String BUSH_GLOSSY_THORN_ID = "v3_flora_bush_glossy_thorn";
    public static final String BUSH_WEEPING_SAP_ID = "v3_flora_bush_weeping_sap";
    public static final String BUSH_VOLCANIC_CINDER_ID = "v3_flora_bush_volcanic_cinder";
    public static final String BUSH_AMBER_BUD_ID = "v3_flora_bush_amber_bud";
    public static final String BUSH_VELVET_HEDGEROW_ID = "v3_flora_bush_velvet_hedgerow";

    // -------------------------------------------------------------------------
    // Family 3: Luminous Spore Caps & Giant Fungi (6)
    // -------------------------------------------------------------------------
    public static final String FUNGI_CYAN_LANTERN_ID = "v3_flora_fungi_cyan_lantern";
    public static final String FUNGI_VIOLET_PARASOL_ID = "v3_flora_fungi_violet_parasol";
    public static final String FUNGI_CRIMSON_SHELF_ID = "v3_flora_fungi_crimson_shelf";
    public static final String FUNGI_BIOLUM_CLUSTER_ID = "v3_flora_fungi_biolum_cluster";
    public static final String FUNGI_CAVE_UMBRELLA_ID = "v3_flora_fungi_cave_umbrella";
    public static final String FUNGI_MOLTEN_CAP_ID = "v3_flora_fungi_molten_cap";

    // -------------------------------------------------------------------------
    // Family 4: Hanging Cave & Canopy Vines (6)
    // -------------------------------------------------------------------------
    public static final String VINE_DRIPPING_BLACK_ID = "v3_flora_vine_dripping_black";
    public static final String VINE_WHITE_SILK_ID = "v3_flora_vine_white_silk";
    public static final String VINE_GLOWING_SPORE_ID = "v3_flora_vine_glowing_spore";
    public static final String VINE_CRYSTAL_BEADED_ID = "v3_flora_vine_crystal_beaded";
    public static final String VINE_THORNY_RUBBER_ID = "v3_flora_vine_thorny_rubber";
    public static final String VINE_BIOLUM_CURTAIN_ID = "v3_flora_vine_biolum_curtain";

    // -------------------------------------------------------------------------
    // Family 5: Surreal Spire & Volcanic Flora (6)
    // -------------------------------------------------------------------------
    public static final String SPIRE_OBSIDIAN_THORN_ID = "v3_flora_spire_obsidian_thorn";
    public static final String SPIRE_MAGMA_BLOOM_ID = "v3_flora_spire_magma_bloom";
    public static final String SPIRE_SULFUR_REED_ID = "v3_flora_spire_sulfur_reed";
    public static final String SPIRE_ASH_SUCCULENT_ID = "v3_flora_spire_ash_succulent";
    public static final String SPIRE_EMBER_THISTLE_ID = "v3_flora_spire_ember_thistle";
    public static final String SPIRE_GLASS_ORCHID_ID = "v3_flora_spire_glass_orchid";

    // -------------------------------------------------------------------------
    // Family 6: Bioluminescent Aquatic Flora (8 — strictly PR #1380 fluid-logged!)
    // -------------------------------------------------------------------------
    public static final String AQUA_NEON_KELP_ID = "v3_flora_aqua_neon_kelp";
    public static final String AQUA_PHOSPHOR_SEA_FAN_ID = "v3_flora_aqua_phosphor_sea_fan";
    public static final String AQUA_ABYSSAL_ANEMONE_ID = "v3_flora_aqua_abyssal_anemone";
    public static final String AQUA_GLOWING_CORAL_BRANCH_ID = "v3_flora_aqua_glowing_coral_branch";
    public static final String AQUA_OPALESCENT_SEAGRASS_ID = "v3_flora_aqua_opalescent_seagrass";
    public static final String AQUA_THERMAL_TUBE_WORM_ID = "v3_flora_aqua_thermal_tube_worm";
    public static final String AQUA_JELLY_BLOOM_ID = "v3_flora_aqua_jelly_bloom";
    public static final String AQUA_STAR_POLYP_MAT_ID = "v3_flora_aqua_star_polyp_mat";

    public static final List<String> FERN_IDS = List.of(
            FERN_SHORT_ID,
            FERN_TALL_ID,
            FERN_CURLED_ID,
            FERN_CRIMSON_ID,
            FERN_IVORY_ID,
            FERN_DEWY_ID
    );

    public static final List<String> BUSH_IDS = List.of(
            BUSH_RUBBER_BERRY_ID,
            BUSH_GLOSSY_THORN_ID,
            BUSH_WEEPING_SAP_ID,
            BUSH_VOLCANIC_CINDER_ID,
            BUSH_AMBER_BUD_ID,
            BUSH_VELVET_HEDGEROW_ID
    );

    public static final List<String> FUNGI_IDS = List.of(
            FUNGI_CYAN_LANTERN_ID,
            FUNGI_VIOLET_PARASOL_ID,
            FUNGI_CRIMSON_SHELF_ID,
            FUNGI_BIOLUM_CLUSTER_ID,
            FUNGI_CAVE_UMBRELLA_ID,
            FUNGI_MOLTEN_CAP_ID
    );

    public static final List<String> VINE_IDS = List.of(
            VINE_DRIPPING_BLACK_ID,
            VINE_WHITE_SILK_ID,
            VINE_GLOWING_SPORE_ID,
            VINE_CRYSTAL_BEADED_ID,
            VINE_THORNY_RUBBER_ID,
            VINE_BIOLUM_CURTAIN_ID
    );

    public static final List<String> SPIRE_IDS = List.of(
            SPIRE_OBSIDIAN_THORN_ID,
            SPIRE_MAGMA_BLOOM_ID,
            SPIRE_SULFUR_REED_ID,
            SPIRE_ASH_SUCCULENT_ID,
            SPIRE_EMBER_THISTLE_ID,
            SPIRE_GLASS_ORCHID_ID
    );

    public static final List<String> AQUATIC_IDS = List.of(
            AQUA_NEON_KELP_ID,
            AQUA_PHOSPHOR_SEA_FAN_ID,
            AQUA_ABYSSAL_ANEMONE_ID,
            AQUA_GLOWING_CORAL_BRANCH_ID,
            AQUA_OPALESCENT_SEAGRASS_ID,
            AQUA_THERMAL_TUBE_WORM_ID,
            AQUA_JELLY_BLOOM_ID,
            AQUA_STAR_POLYP_MAT_ID
    );

    /** Canonical ordered list of all 38 V3 Flora block/item IDs. */
    public static final List<String> ALL_BLOCK_IDS = List.of(
            FERN_SHORT_ID,
            FERN_TALL_ID,
            FERN_CURLED_ID,
            FERN_CRIMSON_ID,
            FERN_IVORY_ID,
            FERN_DEWY_ID,
            BUSH_RUBBER_BERRY_ID,
            BUSH_GLOSSY_THORN_ID,
            BUSH_WEEPING_SAP_ID,
            BUSH_VOLCANIC_CINDER_ID,
            BUSH_AMBER_BUD_ID,
            BUSH_VELVET_HEDGEROW_ID,
            FUNGI_CYAN_LANTERN_ID,
            FUNGI_VIOLET_PARASOL_ID,
            FUNGI_CRIMSON_SHELF_ID,
            FUNGI_BIOLUM_CLUSTER_ID,
            FUNGI_CAVE_UMBRELLA_ID,
            FUNGI_MOLTEN_CAP_ID,
            VINE_DRIPPING_BLACK_ID,
            VINE_WHITE_SILK_ID,
            VINE_GLOWING_SPORE_ID,
            VINE_CRYSTAL_BEADED_ID,
            VINE_THORNY_RUBBER_ID,
            VINE_BIOLUM_CURTAIN_ID,
            SPIRE_OBSIDIAN_THORN_ID,
            SPIRE_MAGMA_BLOOM_ID,
            SPIRE_SULFUR_REED_ID,
            SPIRE_ASH_SUCCULENT_ID,
            SPIRE_EMBER_THISTLE_ID,
            SPIRE_GLASS_ORCHID_ID,
            AQUA_NEON_KELP_ID,
            AQUA_PHOSPHOR_SEA_FAN_ID,
            AQUA_ABYSSAL_ANEMONE_ID,
            AQUA_GLOWING_CORAL_BRANCH_ID,
            AQUA_OPALESCENT_SEAGRASS_ID,
            AQUA_THERMAL_TUBE_WORM_ID,
            AQUA_JELLY_BLOOM_ID,
            AQUA_STAR_POLYP_MAT_ID
    );

    public static final List<String> STACKABLE_IDS = List.of(
            VINE_DRIPPING_BLACK_ID,
            VINE_WHITE_SILK_ID,
            VINE_GLOWING_SPORE_ID,
            VINE_CRYSTAL_BEADED_ID,
            VINE_THORNY_RUBBER_ID,
            VINE_BIOLUM_CURTAIN_ID,
            SPIRE_SULFUR_REED_ID,
            AQUA_NEON_KELP_ID,
            AQUA_PHOSPHOR_SEA_FAN_ID
    );

    public static final List<String> WALL_MOUNTED_IDS = List.of(
            FUNGI_CRIMSON_SHELF_ID
    );

    /** Canonical ordered list of all 18 V3 Flora worldgen feature / placed_feature IDs. */
    public static final List<String> WORLDGEN_FEATURE_IDS = List.of(
            "v3_flora_lush_rubber_fern_carpet",
            "v3_flora_meadow_ivory_dewy_grass",
            "v3_flora_crimson_fern_understory",
            "v3_flora_lush_latex_shrubbery",
            "v3_flora_thorn_hedgerow_thicket",
            "v3_flora_volcanic_cinder_scrub",
            "v3_flora_biolum_spore_grove",
            "v3_flora_cavern_fungal_hollow",
            "v3_flora_crimson_shelf_trunks",
            "v3_flora_canopy_dripping_vines",
            "v3_flora_cavern_biolum_curtains",
            "v3_flora_spire_volcanic_outcrop",
            "v3_flora_crystal_glass_orchids",
            "v3_flora_sulfur_reed_vents",
            "v3_flora_aqua_neon_kelp_forest",
            "v3_flora_aqua_phosphor_fan_garden",
            "v3_flora_aqua_biolum_reef_bed",
            "v3_flora_aqua_thermal_worm_colony"
    );

    public static final List<String> AQUATIC_WORLDGEN_FEATURE_IDS = List.of(
            "v3_flora_aqua_neon_kelp_forest",
            "v3_flora_aqua_phosphor_fan_garden",
            "v3_flora_aqua_biolum_reef_bed",
            "v3_flora_aqua_thermal_worm_colony"
    );

    // -------------------------------------------------------------------------
    // VoxelShapes
    // -------------------------------------------------------------------------
    private static final VoxelShape FERN_SHORT_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 10.5, 14.0);
    private static final VoxelShape FERN_TALL_SHAPE = Block.box(1.5, 0.0, 1.5, 14.5, 15.5, 14.5);
    private static final VoxelShape FERN_MID_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 13.0, 14.0);
    private static final VoxelShape BUSH_FULL_SHAPE = Block.box(1.5, 0.0, 1.5, 14.5, 14.5, 14.5);
    private static final VoxelShape BUSH_LOW_SHAPE = Block.box(1.0, 0.0, 1.0, 15.0, 11.5, 15.0);
    private static final VoxelShape FUNGI_TALL_SHAPE = Block.box(2.5, 0.0, 2.5, 13.5, 15.0, 13.5);
    private static final VoxelShape FUNGI_CLUSTER_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 12.5, 14.0);
    private static final VoxelShape VINE_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 16.0, 14.0);
    private static final VoxelShape SPIRE_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 14.5, 14.0);
    private static final VoxelShape SUCCULENT_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 8.5, 14.0);
    private static final VoxelShape REED_TIP_SHAPE = Block.box(3.0, 0.0, 3.0, 13.0, 15.5, 13.0);
    private static final VoxelShape REED_BODY_SHAPE = Block.box(3.0, 0.0, 3.0, 13.0, 16.0, 13.0);
    private static final VoxelShape AQUA_KELP_SHAPE = Block.box(1.5, 0.0, 1.5, 14.5, 16.0, 14.5);
    private static final VoxelShape AQUA_FAN_SHAPE = Block.box(1.5, 0.0, 1.5, 14.5, 15.5, 14.5);
    private static final VoxelShape AQUA_ANEMONE_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 12.0, 14.0);
    private static final VoxelShape AQUA_CORAL_SHAPE = Block.box(1.5, 0.0, 1.5, 14.5, 14.5, 14.5);
    private static final VoxelShape AQUA_SEAGRASS_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 13.5, 14.0);
    private static final VoxelShape AQUA_WORM_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 15.0, 14.0);
    private static final VoxelShape AQUA_MAT_SHAPE = Block.box(1.0, 0.0, 1.0, 15.0, 4.5, 15.0);

    // -------------------------------------------------------------------------
    // Metadata Maps (populated during static init)
    // -------------------------------------------------------------------------
    private static final Map<String, DeferredBlock<? extends Block>> BLOCK_REGISTRY_MAP = new LinkedHashMap<>();
    private static final Map<String, DeferredItem<BlockItem>> ITEM_REGISTRY_MAP = new LinkedHashMap<>();
    private static final Map<String, V3FloraFamily> FAMILY_REGISTRY_MAP = new LinkedHashMap<>();
    private static final Map<String, Integer> LIGHT_REGISTRY_MAP = new LinkedHashMap<>();

    // -------------------------------------------------------------------------
    // Registered Blocks (38)
    // -------------------------------------------------------------------------
    // Family 1: Glossy Rubber Ferns & Grasses (6)
    public static final DeferredBlock<V3GroundFloraBlock> FERN_SHORT = registerGround(
            FERN_SHORT_ID, V3FloraFamily.FERNS_AND_GRASSES, FERN_SHORT_SHAPE,
            false, false, 0, 24, 0, MapColor.COLOR_GREEN, BlockSoundSets.GRASS);
    public static final DeferredBlock<V3GroundFloraBlock> FERN_TALL = registerGround(
            FERN_TALL_ID, V3FloraFamily.FERNS_AND_GRASSES, FERN_TALL_SHAPE,
            false, false, 0, 24, 0, MapColor.COLOR_GREEN, BlockSoundSets.GRASS);
    public static final DeferredBlock<V3GroundFloraBlock> FERN_CURLED = registerGround(
            FERN_CURLED_ID, V3FloraFamily.FERNS_AND_GRASSES, FERN_MID_SHAPE,
            false, true, 0x9AF7D8, 22, 2, MapColor.COLOR_CYAN, BlockSoundSets.WET_GRASS);
    public static final DeferredBlock<V3GroundFloraBlock> FERN_CRIMSON = registerGround(
            FERN_CRIMSON_ID, V3FloraFamily.FERNS_AND_GRASSES, FERN_MID_SHAPE,
            true, false, 0xF05E82, 22, 3, MapColor.COLOR_RED, BlockSoundSets.GRASS);
    public static final DeferredBlock<V3GroundFloraBlock> FERN_IVORY = registerGround(
            FERN_IVORY_ID, V3FloraFamily.FERNS_AND_GRASSES, FERN_MID_SHAPE,
            false, false, 0xF2EEF8, 24, 2, MapColor.QUARTZ, BlockSoundSets.GRASS);
    public static final DeferredBlock<V3GroundFloraBlock> FERN_DEWY = registerGround(
            FERN_DEWY_ID, V3FloraFamily.FERNS_AND_GRASSES, FERN_MID_SHAPE,
            false, false, 0x62F5E8, 18, 6, MapColor.COLOR_CYAN, BlockSoundSets.WET_GRASS);

    // Family 2: Latex Bushes & Berry Shrubs (6)
    public static final DeferredBlock<V3GroundFloraBlock> BUSH_RUBBER_BERRY = registerGround(
            BUSH_RUBBER_BERRY_ID, V3FloraFamily.BUSHES_AND_SHRUBS, BUSH_FULL_SHAPE,
            false, false, 0xF25C9C, 22, 3, MapColor.COLOR_MAGENTA, BlockSoundSets.SWEET_BERRY_BUSH);
    public static final DeferredBlock<V3GroundFloraBlock> BUSH_GLOSSY_THORN = registerGround(
            BUSH_GLOSSY_THORN_ID, V3FloraFamily.BUSHES_AND_SHRUBS, BUSH_FULL_SHAPE,
            true, false, 0, 24, 0, MapColor.COLOR_BLACK, BlockSoundSets.AZALEA);
    public static final DeferredBlock<V3GroundFloraBlock> BUSH_WEEPING_SAP = registerGround(
            BUSH_WEEPING_SAP_ID, V3FloraFamily.BUSHES_AND_SHRUBS, BUSH_FULL_SHAPE,
            false, false, 0xFFE6B8, 18, 4, MapColor.QUARTZ, BlockSoundSets.FLOWERING_AZALEA);
    public static final DeferredBlock<V3GroundFloraBlock> BUSH_VOLCANIC_CINDER = registerGround(
            BUSH_VOLCANIC_CINDER_ID, V3FloraFamily.BUSHES_AND_SHRUBS, BUSH_FULL_SHAPE,
            true, false, 0xFF6B36, 16, 7, MapColor.COLOR_RED, BlockSoundSets.BASALT);
    public static final DeferredBlock<V3GroundFloraBlock> BUSH_AMBER_BUD = registerGround(
            BUSH_AMBER_BUD_ID, V3FloraFamily.BUSHES_AND_SHRUBS, BUSH_FULL_SHAPE,
            true, false, 0xFFB84C, 16, 8, MapColor.COLOR_ORANGE, BlockSoundSets.FLOWERING_AZALEA);
    public static final DeferredBlock<V3GroundFloraBlock> BUSH_VELVET_HEDGEROW = registerGround(
            BUSH_VELVET_HEDGEROW_ID, V3FloraFamily.BUSHES_AND_SHRUBS, BUSH_LOW_SHAPE,
            false, false, 0xB870FF, 24, 2, MapColor.COLOR_PURPLE, BlockSoundSets.AZALEA);

    // Family 3: Luminous Spore Caps & Giant Fungi (6)
    public static final DeferredBlock<V3GroundFloraBlock> FUNGI_CYAN_LANTERN = registerGround(
            FUNGI_CYAN_LANTERN_ID, V3FloraFamily.SPORE_CAPS_AND_FUNGI, FUNGI_TALL_SHAPE,
            true, true, 0x4CF5FF, 14, 12, MapColor.COLOR_CYAN, BlockSoundSets.FUNGUS);
    public static final DeferredBlock<V3GroundFloraBlock> FUNGI_VIOLET_PARASOL = registerGround(
            FUNGI_VIOLET_PARASOL_ID, V3FloraFamily.SPORE_CAPS_AND_FUNGI, FUNGI_TALL_SHAPE,
            true, true, 0xC678FF, 16, 10, MapColor.COLOR_PURPLE, BlockSoundSets.FUNGUS);
    public static final DeferredBlock<V3ShelfFungusBlock> FUNGI_CRIMSON_SHELF = registerShelf(
            FUNGI_CRIMSON_SHELF_ID, 0xFF627E, 9, MapColor.COLOR_RED);
    public static final DeferredBlock<V3GroundFloraBlock> FUNGI_BIOLUM_CLUSTER = registerGround(
            FUNGI_BIOLUM_CLUSTER_ID, V3FloraFamily.SPORE_CAPS_AND_FUNGI, FUNGI_CLUSTER_SHAPE,
            true, true, 0x52FFCE, 14, 13, MapColor.COLOR_CYAN, BlockSoundSets.SHROOMLIGHT);
    public static final DeferredBlock<V3GroundFloraBlock> FUNGI_CAVE_UMBRELLA = registerGround(
            FUNGI_CAVE_UMBRELLA_ID, V3FloraFamily.SPORE_CAPS_AND_FUNGI, FUNGI_TALL_SHAPE,
            true, true, 0x72E4E8, 16, 11, MapColor.COLOR_LIGHT_BLUE, BlockSoundSets.FUNGUS);
    public static final DeferredBlock<V3GroundFloraBlock> FUNGI_MOLTEN_CAP = registerGround(
            FUNGI_MOLTEN_CAP_ID, V3FloraFamily.SPORE_CAPS_AND_FUNGI, FUNGI_CLUSTER_SHAPE,
            true, false, 0xFF5630, 14, 12, MapColor.COLOR_ORANGE, BlockSoundSets.SHROOMLIGHT);

    // Family 4: Hanging Cave & Canopy Vines (6)
    public static final DeferredBlock<V3HangingVineBlock> VINE_DRIPPING_BLACK = registerVine(
            VINE_DRIPPING_BLACK_ID, 0x4E3868, 18, 2, MapColor.COLOR_BLACK, BlockSoundSets.WEEPING_VINES);
    public static final DeferredBlock<V3HangingVineBlock> VINE_WHITE_SILK = registerVine(
            VINE_WHITE_SILK_ID, 0xF5EEFF, 18, 5, MapColor.QUARTZ, BlockSoundSets.WEEPING_VINES);
    public static final DeferredBlock<V3HangingVineBlock> VINE_GLOWING_SPORE = registerVine(
            VINE_GLOWING_SPORE_ID, 0x58FFC8, 14, 12, MapColor.COLOR_CYAN, BlockSoundSets.WEEPING_VINES);
    public static final DeferredBlock<V3HangingVineBlock> VINE_CRYSTAL_BEADED = registerVine(
            VINE_CRYSTAL_BEADED_ID, 0xE688FF, 14, 10, MapColor.COLOR_PURPLE, BlockSoundSets.AMETHYST_CLUSTER);
    public static final DeferredBlock<V3HangingVineBlock> VINE_THORNY_RUBBER = registerVine(
            VINE_THORNY_RUBBER_ID, 0xB83254, 22, 3, MapColor.COLOR_RED, BlockSoundSets.WEEPING_VINES);
    public static final DeferredBlock<V3HangingVineBlock> VINE_BIOLUM_CURTAIN = registerVine(
            VINE_BIOLUM_CURTAIN_ID, 0x62E6FF, 12, 13, MapColor.COLOR_CYAN, BlockSoundSets.WEEPING_VINES);

    // Family 5: Surreal Spire & Volcanic Flora (6)
    public static final DeferredBlock<V3GroundFloraBlock> SPIRE_OBSIDIAN_THORN = registerGround(
            SPIRE_OBSIDIAN_THORN_ID, V3FloraFamily.SPIRE_AND_VOLCANIC, SPIRE_SHAPE,
            true, false, 0x8F52D8, 20, 4, MapColor.COLOR_BLACK, BlockSoundSets.BASALT);
    public static final DeferredBlock<V3GroundFloraBlock> SPIRE_MAGMA_BLOOM = registerGround(
            SPIRE_MAGMA_BLOOM_ID, V3FloraFamily.SPIRE_AND_VOLCANIC, SPIRE_SHAPE,
            true, false, 0xFF642E, 14, 13, MapColor.COLOR_ORANGE, BlockSoundSets.SHROOMLIGHT);
    public static final DeferredBlock<V3StackedFloraBlock> SPIRE_SULFUR_REED = registerStackedGround(
            SPIRE_SULFUR_REED_ID, V3FloraFamily.SPIRE_AND_VOLCANIC, REED_TIP_SHAPE, REED_BODY_SHAPE,
            true, 0xFFE65C, 16, 8, MapColor.COLOR_YELLOW, BlockSoundSets.WET_GRASS);
    public static final DeferredBlock<V3GroundFloraBlock> SPIRE_ASH_SUCCULENT = registerGround(
            SPIRE_ASH_SUCCULENT_ID, V3FloraFamily.SPIRE_AND_VOLCANIC, SUCCULENT_SHAPE,
            true, false, 0xFFD478, 20, 5, MapColor.COLOR_GRAY, BlockSoundSets.AZALEA);
    public static final DeferredBlock<V3GroundFloraBlock> SPIRE_EMBER_THISTLE = registerGround(
            SPIRE_EMBER_THISTLE_ID, V3FloraFamily.SPIRE_AND_VOLCANIC, SPIRE_SHAPE,
            true, false, 0xFF5238, 16, 10, MapColor.COLOR_RED, BlockSoundSets.SWEET_BERRY_BUSH);
    public static final DeferredBlock<V3GroundFloraBlock> SPIRE_GLASS_ORCHID = registerGround(
            SPIRE_GLASS_ORCHID_ID, V3FloraFamily.SPIRE_AND_VOLCANIC, SPIRE_SHAPE,
            true, false, 0xA8F0FF, 14, 11, MapColor.COLOR_LIGHT_BLUE, BlockSoundSets.AMETHYST_CLUSTER);

    // Family 6: Bioluminescent Aquatic Flora (8 — ALL strictly PR #1380 LatexFluidLoggable!)
    public static final DeferredBlock<V3StackedAquaticFloraBlock> AQUA_NEON_KELP = registerStackedAquatic(
            AQUA_NEON_KELP_ID, AQUA_KELP_SHAPE, AQUA_KELP_SHAPE,
            0x44F2FF, 10, MapColor.COLOR_CYAN, BlockSoundSets.WET_GRASS);
    public static final DeferredBlock<V3StackedAquaticFloraBlock> AQUA_PHOSPHOR_SEA_FAN = registerStackedAquatic(
            AQUA_PHOSPHOR_SEA_FAN_ID, AQUA_FAN_SHAPE, AQUA_KELP_SHAPE,
            0x56FFB8, 12, MapColor.COLOR_CYAN, BlockSoundSets.CORAL_BLOCK);
    public static final DeferredBlock<V3AquaticFloraBlock> AQUA_ABYSSAL_ANEMONE = registerAquatic(
            AQUA_ABYSSAL_ANEMONE_ID, AQUA_ANEMONE_SHAPE,
            0xF068FF, 13, MapColor.COLOR_MAGENTA, BlockSoundSets.WET_SPONGE);
    public static final DeferredBlock<V3AquaticFloraBlock> AQUA_GLOWING_CORAL_BRANCH = registerAquatic(
            AQUA_GLOWING_CORAL_BRANCH_ID, AQUA_CORAL_SHAPE,
            0xFF6EC8, 12, MapColor.COLOR_PINK, BlockSoundSets.CORAL_BLOCK);
    public static final DeferredBlock<V3AquaticFloraBlock> AQUA_OPALESCENT_SEAGRASS = registerAquatic(
            AQUA_OPALESCENT_SEAGRASS_ID, AQUA_SEAGRASS_SHAPE,
            0xA4F4FF, 7, MapColor.COLOR_LIGHT_BLUE, BlockSoundSets.WET_GRASS);
    public static final DeferredBlock<V3AquaticFloraBlock> AQUA_THERMAL_TUBE_WORM = registerAquatic(
            AQUA_THERMAL_TUBE_WORM_ID, AQUA_WORM_SHAPE,
            0xFF7244, 12, MapColor.COLOR_ORANGE, BlockSoundSets.CORAL_BLOCK);
    public static final DeferredBlock<V3AquaticFloraBlock> AQUA_JELLY_BLOOM = registerAquatic(
            AQUA_JELLY_BLOOM_ID, AQUA_CORAL_SHAPE,
            0x78C8FF, 13, MapColor.COLOR_LIGHT_BLUE, BlockSoundSets.WET_SPONGE);
    public static final DeferredBlock<V3AquaticFloraBlock> AQUA_STAR_POLYP_MAT = registerAquatic(
            AQUA_STAR_POLYP_MAT_ID, AQUA_MAT_SHAPE,
            0x5CFFE0, 9, MapColor.COLOR_CYAN, BlockSoundSets.MOSS_CARPET);

    public static final Map<String, DeferredBlock<? extends Block>> BLOCKS_BY_ID =
            Collections.unmodifiableMap(BLOCK_REGISTRY_MAP);
    public static final Map<String, DeferredItem<BlockItem>> ITEMS_BY_ID =
            Collections.unmodifiableMap(ITEM_REGISTRY_MAP);
    public static final Map<String, V3FloraFamily> FAMILY_BY_ID =
            Collections.unmodifiableMap(FAMILY_REGISTRY_MAP);
    public static final Map<String, Integer> LIGHT_LEVELS =
            Collections.unmodifiableMap(LIGHT_REGISTRY_MAP);

    private ModFloraV3() {}

    /**
     * Attaches the V3 Flora block and item {@link DeferredRegister}s to the mod event bus
     * (idempotent; safe to invoke from {@code ModV3Bootstrap}).
     */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
    }

    private static DeferredBlock<V3GroundFloraBlock> registerGround(
            String id,
            V3FloraFamily family,
            VoxelShape shape,
            boolean allowSturdyRock,
            boolean allowLogs,
            int particleRgb,
            int particleChance,
            int lightLevel,
            MapColor mapColor,
            ResourceKey<BlockSoundSet> sound
    ) {
        DeferredBlock<V3GroundFloraBlock> block = BLOCKS.registerBlock(
                id,
                props -> new V3GroundFloraBlock(shape, allowSturdyRock, allowLogs, particleRgb, particleChance, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(mapColor)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> lightLevel)
                        .pushReaction(PushReaction.POPPED)
                        .sound(sound)
        );
        track(id, family, lightLevel, block);
        return block;
    }

    private static DeferredBlock<V3StackedFloraBlock> registerStackedGround(
            String id,
            V3FloraFamily family,
            VoxelShape tipShape,
            VoxelShape bodyShape,
            boolean allowSturdyRock,
            int particleRgb,
            int particleChance,
            int lightLevel,
            MapColor mapColor,
            ResourceKey<BlockSoundSet> sound
    ) {
        DeferredBlock<V3StackedFloraBlock> block = BLOCKS.registerBlock(
                id,
                props -> new V3StackedFloraBlock(
                        tipShape, bodyShape, allowSturdyRock, particleRgb, particleChance, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(mapColor)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> lightLevel)
                        .pushReaction(PushReaction.POPPED)
                        .sound(sound)
        );
        track(id, family, lightLevel, block);
        return block;
    }

    private static DeferredBlock<V3ShelfFungusBlock> registerShelf(
            String id,
            int sporeRgb,
            int lightLevel,
            MapColor mapColor
    ) {
        DeferredBlock<V3ShelfFungusBlock> block = BLOCKS.registerBlock(
                id,
                props -> new V3ShelfFungusBlock(sporeRgb, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(mapColor)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> lightLevel)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.FUNGUS)
        );
        track(id, V3FloraFamily.SPORE_CAPS_AND_FUNGI, lightLevel, block);
        return block;
    }

    private static DeferredBlock<V3HangingVineBlock> registerVine(
            String id,
            int particleRgb,
            int particleChance,
            int lightLevel,
            MapColor mapColor,
            ResourceKey<BlockSoundSet> sound
    ) {
        DeferredBlock<V3HangingVineBlock> block = BLOCKS.registerBlock(
                id,
                props -> new V3HangingVineBlock(VINE_SHAPE, particleRgb, particleChance, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(mapColor)
                        .noCollision()
                        .noOcclusion()
                        .strength(0.25F)
                        .lightLevel(state -> lightLevel)
                        .pushReaction(PushReaction.POPPED)
                        .sound(sound)
        );
        track(id, V3FloraFamily.HANGING_VINES, lightLevel, block);
        return block;
    }

    private static DeferredBlock<V3AquaticFloraBlock> registerAquatic(
            String id,
            VoxelShape shape,
            int shimmerRgb,
            int lightLevel,
            MapColor mapColor,
            ResourceKey<BlockSoundSet> sound
    ) {
        DeferredBlock<V3AquaticFloraBlock> block = BLOCKS.registerBlock(
                id,
                props -> new V3AquaticFloraBlock(shape, false, shimmerRgb, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(mapColor)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> lightLevel)
                        .pushReaction(PushReaction.POPPED)
                        .sound(sound)
        );
        track(id, V3FloraFamily.BIOLUMINESCENT_AQUATIC, lightLevel, block);
        return block;
    }

    private static DeferredBlock<V3StackedAquaticFloraBlock> registerStackedAquatic(
            String id,
            VoxelShape tipShape,
            VoxelShape bodyShape,
            int shimmerRgb,
            int lightLevel,
            MapColor mapColor,
            ResourceKey<BlockSoundSet> sound
    ) {
        DeferredBlock<V3StackedAquaticFloraBlock> block = BLOCKS.registerBlock(
                id,
                props -> new V3StackedAquaticFloraBlock(tipShape, bodyShape, shimmerRgb, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(mapColor)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> lightLevel)
                        .pushReaction(PushReaction.POPPED)
                        .sound(sound)
        );
        track(id, V3FloraFamily.BIOLUMINESCENT_AQUATIC, lightLevel, block);
        return block;
    }

    private static void track(
            String id,
            V3FloraFamily family,
            int lightLevel,
            DeferredBlock<? extends Block> block
    ) {
        DeferredItem<BlockItem> item = ITEMS.registerSimpleBlockItem(block);
        BLOCK_REGISTRY_MAP.put(id, block);
        ITEM_REGISTRY_MAP.put(id, item);
        FAMILY_REGISTRY_MAP.put(id, family);
        LIGHT_REGISTRY_MAP.put(id, lightLevel);
    }
}
