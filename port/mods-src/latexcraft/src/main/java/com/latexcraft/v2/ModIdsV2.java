package com.latexcraft.v2;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry paths and grouped collections for LatexCraft v2.0 + v1.0.56.
 *
 * <p>Kept strictly separate from v1 {@link ModIds} (62 canonical IDs) and free of static Minecraft
 * registry initialization so pure-Java JUnit tests can validate all v2/v1.0.56 paths directly.
 */
public final class ModIdsV2 {
    public static final String MOD_ID = ModIds.MOD_ID;

    // -------------------------------------------------------------------------
    // Blocks (63)
    // -------------------------------------------------------------------------

    // Interactive apparatus & fixtures (8)
    public static final String LATEX_VACBED = "latex_vacbed";
    public static final String LATEX_TANK_SMALL = "latex_tank_small";
    public static final String LATEX_TANK_MEDIUM = "latex_tank_medium";
    public static final String LATEX_TANK_LARGE = "latex_tank_large";
    public static final String LATEX_TANK_GIANT = "latex_tank_giant";
    public static final String ST_ANDREWS_CROSS = "st_andrews_cross";
    public static final String PET_BOWL = "pet_bowl";
    public static final String LATEX_SHOWER = "latex_shower";

    // Containment & industrial architecture (14)
    public static final String PADDED_CELL_WALL = "padded_cell_wall";
    public static final String PADDED_CELL_FLOOR = "padded_cell_floor";
    public static final String PADDED_CELL_DOOR = "padded_cell_door";
    public static final String LATEX_PRISON_BARS = "latex_prison_bars";
    public static final String RUBBER_PRISON_BARS = "rubber_prison_bars";
    public static final String STEEL_PRISON_BARS = "steel_prison_bars";
    public static final String REINFORCED_PRISON_WALL = "reinforced_prison_wall";
    public static final String REINFORCED_PRISON_DOOR = "reinforced_prison_door";
    public static final String CONTAINMENT_GLASS = "containment_glass";
    public static final String INDUSTRIAL_STEEL_PILLAR = "industrial_steel_pillar";
    public static final String INDUSTRIAL_CATWALK = "industrial_catwalk";
    public static final String CAUTION_TRIM_BLOCK = "caution_trim_block";
    public static final String DRAIN_GRATE = "drain_grate";
    public static final String CELL_LIGHT_STRIP = "cell_light_strip";

    // Portal, boss altar & restraint blocks (5)
    public static final String VULCANIZED_PORTAL_FRAME = "vulcanized_portal_frame";
    public static final String LATEX_PORTAL = "latex_portal";
    public static final String LEVIATHAN_ALTAR = "leviathan_altar";
    public static final String RUBBER_CAGE = "rubber_cage";
    public static final String RUBBER_STAKE = "rubber_stake";

    // Latex Tree & Dimension terrain / flora (15 v2.0 + 4 v1.0.56 terrain + 14 v1.0.56 flora = 33)
    public static final String LATEX_TREE_LOG = "latex_tree_log";
    public static final String LATEX_TREE_LEAVES = "latex_tree_leaves";
    public static final String LATEX_TREE_SAPLING = "latex_tree_sapling";
    public static final String LATEX_TREE_FRUIT_BLOCK = "latex_tree_fruit_block";
    public static final String DIM_RUBBER_GRASS = "dim_rubber_grass";
    public static final String LATEX_BASIN_MUD = "latex_basin_mud";
    public static final String VULCANIZED_COBBLE = "vulcanized_cobble";
    public static final String RUBBER_WASTE_ROCK = "rubber_waste_rock";
    public static final String CITADEL_SLATE_BLOCK = "citadel_slate_block";
    public static final String GLOSSY_OBSIDIAN_TURF = "glossy_obsidian_turf";
    public static final String CRIMSON_RESIN_STONE = "crimson_resin_stone";
    public static final String VULCANIZED_BASALT = "vulcanized_basalt";
    public static final String METALLIC_RUBBER_SHALE = "metallic_rubber_shale";
    public static final String GOO_REED = "goo_reed";
    public static final String LATEX_BULB_PLANT = "latex_bulb_plant";
    public static final String RUBBER_FERN = "rubber_fern";
    public static final String BLACK_LATEX_MUSHROOM = "black_latex_mushroom";
    public static final String OBSIDIAN_LATEX_CRYSTAL = "obsidian_latex_crystal";
    public static final String CONTAINMENT_SPIRE_CAP = "containment_spire_cap";
    public static final String CHROME_LATEX_LOG = "chrome_latex_log";
    public static final String CHROME_LATEX_LEAVES = "chrome_latex_leaves";
    public static final String CRIMSON_RESIN_LOG = "crimson_resin_log";
    public static final String CRIMSON_RESIN_LEAVES = "crimson_resin_leaves";
    public static final String RUBBER_BUSH = "rubber_bush";
    public static final String GLOWING_RESIN_BUSH = "glowing_resin_bush";
    public static final String GIANT_LATEX_MUSHROOM_STEM = "giant_latex_mushroom_stem";
    public static final String GIANT_LATEX_MUSHROOM_CAP = "giant_latex_mushroom_cap";
    public static final String HANGING_GOO_TENDRIL = "hanging_goo_tendril";
    public static final String METALLIC_FERN = "metallic_fern";
    public static final String GLOSSY_TALL_GRASS = "glossy_tall_grass";
    public static final String RESIN_LOTUS = "resin_lotus";
    public static final String ROSE_CRYSTAL_SPIRE = "rose_crystal_spire";
    public static final String RUBBER_BOULDER = "rubber_boulder";

    // Fluid source blocks (3)
    public static final String BLACK_LIQUID_LATEX_BLOCK = "black_liquid_latex_block";
    public static final String WHITE_LIQUID_LATEX_BLOCK = "white_liquid_latex_block";
    public static final String LIQUID_GOO_BLOCK = "liquid_goo_block";

    // Phase 2 Basalt & Citadel Masonry (12)
    public static final String POLISHED_VULCANIZED_BASALT = "polished_vulcanized_basalt";
    public static final String VULCANIZED_BASALT_BRICKS = "vulcanized_basalt_bricks";
    public static final String CRACKED_VULCANIZED_BASALT_BRICKS = "cracked_vulcanized_basalt_bricks";
    public static final String CHISELED_VULCANIZED_BASALT = "chiseled_vulcanized_basalt";
    public static final String VULCANIZED_BASALT_PILLAR = "vulcanized_basalt_pillar";
    public static final String VULCANIZED_BASALT_STAIRS = "vulcanized_basalt_stairs";
    public static final String VULCANIZED_BASALT_SLAB = "vulcanized_basalt_slab";
    public static final String VULCANIZED_BASALT_WALL = "vulcanized_basalt_wall";
    public static final String POLISHED_CITADEL_SLATE = "polished_citadel_slate";
    public static final String CITADEL_SLATE_TILES = "citadel_slate_tiles";
    public static final String CITADEL_SLATE_STAIRS = "citadel_slate_stairs";
    public static final String CITADEL_SLATE_SLAB = "citadel_slate_slab";

    // Phase 2 Glossy Latex & Ribbed Rubber Architecture (12)
    public static final String RIBBED_BLACK_LATEX_PANEL = "ribbed_black_latex_panel";
    public static final String RIBBED_WHITE_LATEX_PANEL = "ribbed_white_latex_panel";
    public static final String QUILTED_OBSIDIAN_LATEX = "quilted_obsidian_latex";
    public static final String GLOSSY_LATEX_TILE = "glossy_latex_tile";
    public static final String CRIMSON_LATEX_PANEL = "crimson_latex_panel";
    public static final String AMETHYST_LATEX_PANEL = "amethyst_latex_panel";
    public static final String LATEX_TRIM_MOLDING = "latex_trim_molding";
    public static final String VULCANIZED_RUBBER_STAIRS = "vulcanized_rubber_stairs";
    public static final String VULCANIZED_RUBBER_SLAB = "vulcanized_rubber_slab";
    public static final String RUBBER_BUMPER_BLOCK = "rubber_bumper_block";
    public static final String REINFORCED_LATEX_GLASS_PANE = "reinforced_latex_glass_pane";
    public static final String TINTED_CONTAINMENT_GLASS = "tinted_containment_glass";

    // Phase 2 Industrial Lab, Pipeline, Terminal & Neon Lighting (12)
    public static final String INDUSTRIAL_VENT_BLOCK = "industrial_vent_block";
    public static final String HAZARD_STRIPED_CONCRETE = "hazard_striped_concrete";
    public static final String INDUSTRIAL_STEEL_STAIRS = "industrial_steel_stairs";
    public static final String INDUSTRIAL_STEEL_SLAB = "industrial_steel_slab";
    public static final String INDUSTRIAL_STEEL_RAILING = "industrial_steel_railing";
    public static final String PRESSURIZED_LATEX_PIPE = "pressurized_latex_pipe";
    public static final String LATEX_VALVE_WHEEL = "latex_valve_wheel";
    public static final String ROSE_NEON_TUBE = "rose_neon_tube";
    public static final String CYAN_NEON_TUBE = "cyan_neon_tube";
    public static final String VIOLET_NEON_TUBE = "violet_neon_tube";
    public static final String CONTAINMENT_MONITOR_TERMINAL = "containment_monitor_terminal";
    public static final String LATEX_SPECIMEN_JAR = "latex_specimen_jar";

    // Phase 2 Latex Timber & Woodwork Sets (9)
    public static final String LATEX_TREE_PLANKS = "latex_tree_planks";
    public static final String LATEX_TREE_STAIRS = "latex_tree_stairs";
    public static final String LATEX_TREE_SLAB = "latex_tree_slab";
    public static final String CHROME_LATEX_PLANKS = "chrome_latex_planks";
    public static final String CHROME_LATEX_STAIRS = "chrome_latex_stairs";
    public static final String CHROME_LATEX_SLAB = "chrome_latex_slab";
    public static final String CRIMSON_RESIN_PLANKS = "crimson_resin_planks";
    public static final String CRIMSON_RESIN_STAIRS = "crimson_resin_stairs";
    public static final String CRIMSON_RESIN_SLAB = "crimson_resin_slab";

    // Phase 3 Geology, Rocks, Geodes & Crystals (12)
    public static final String STRIATED_RUBBER_STRATA = "striated_rubber_strata";
    public static final String MOSSY_VULCANIZED_COBBLE = "mossy_vulcanized_cobble";
    public static final String RESIN_VEINED_SLATE = "resin_veined_slate";
    public static final String PEARLESCENT_LATEX_SHALE = "pearlescent_latex_shale";
    public static final String CURED_RESIN_AMBER_BLOCK = "cured_resin_amber_block";
    public static final String AMETHYST_LATEX_GEODE_CORE = "amethyst_latex_geode_core";
    public static final String GOO_INFUSED_BASALT = "goo_infused_basalt";
    public static final String CRACKED_GOO_VENT = "cracked_goo_vent";
    public static final String DRIPPING_LATEX_STALACTITE = "dripping_latex_stalactite";
    public static final String GLOSSY_PEBBLE_CLUSTER = "glossy_pebble_cluster";
    public static final String CHROME_MINERAL_CLUSTER = "chrome_mineral_cluster";
    public static final String CRIMSON_CRYSTAL_CLUSTER = "crimson_crystal_cluster";

    // Phase 3 Exotic Flora, Bioluminescent Plants, Saplings & Giant Rose Mushroom (14)
    public static final String GIANT_ROSE_MUSHROOM_STEM = "giant_rose_mushroom_stem";
    public static final String GIANT_ROSE_MUSHROOM_CAP = "giant_rose_mushroom_cap";
    public static final String VELVET_RUBBER_BLOSSOM = "velvet_rubber_blossom";
    public static final String CHROME_ORCHID = "chrome_orchid";
    public static final String LUMINOUS_GOO_BELL = "luminous_goo_bell";
    public static final String SPIRAL_LATEX_VINE = "spiral_latex_vine";
    public static final String RUBBER_CLOVER_CARPET = "rubber_clover_carpet";
    public static final String METALLIC_BRAMBLE = "metallic_bramble";
    public static final String CRIMSON_SPORE_CAP = "crimson_spore_cap";
    public static final String BIOLUMINESCENT_SHELF_FUNGUS = "bioluminescent_shelf_fungus";
    public static final String CHROME_LATEX_SAPLING = "chrome_latex_sapling";
    public static final String CRIMSON_RESIN_SAPLING = "crimson_resin_sapling";
    public static final String RUBBER_LILY_CLUSTER = "rubber_lily_cluster";
    public static final String LATEX_PITCHER_PLANT = "latex_pitcher_plant";

    // Wave v1.0.61 Track G Sculpted 3D Boss Trophy Pedestals (5)
    public static final String OBSIDIAN_RELIC_PEDESTAL = "obsidian_relic_pedestal";
    public static final String SOVEREIGN_CROWN_PEDESTAL = "sovereign_crown_pedestal";
    public static final String BROODMOTHER_HEART_PEDESTAL = "broodmother_heart_pedestal";
    public static final String ARCHITECT_CORE_PEDESTAL = "architect_core_pedestal";
    public static final String SERAPH_HALO_PEDESTAL = "seraph_halo_pedestal";

    // Wave v1.0.61 Track H Gothic & Cathedral 3D Decor (8)
    public static final String ROSE_STAINED_GLASS_WINDOW = "rose_stained_glass_window";
    public static final String VIOLET_STAINED_GLASS_WINDOW = "violet_stained_glass_window";
    public static final String OBSIDIAN_GARGOYLE_STATUE = "obsidian_gargoyle_statue";
    public static final String LATEX_CRYSTAL_CHANDELIER = "latex_crystal_chandelier";
    public static final String CRIMSON_CRYSTAL_BRAZIER = "crimson_crystal_brazier";
    public static final String AMETHYST_CRYSTAL_BRAZIER = "amethyst_crystal_brazier";
    public static final String CARVED_OBSIDIAN_ARCH_TRIM = "carved_obsidian_arch_trim";
    public static final String GILDED_BASALT_CANDELABRA = "gilded_basalt_candelabra";

    // Wave v1.0.61 Track H Lab, Containment & Lounge 3D Furniture (8)
    public static final String BUBBLING_SPECIMEN_TUBE = "bubbling_specimen_tube";
    public static final String LATEX_HOLO_PROJECTOR = "latex_holo_projector";
    public static final String INDUSTRIAL_PRESSURE_GAUGE = "industrial_pressure_gauge";
    public static final String NEON_CONTAINMENT_SIGN = "neon_containment_sign";
    public static final String VELVET_LOUNGE_SOFA = "velvet_lounge_sofa";
    public static final String OBSIDIAN_SOVEREIGN_THRONE = "obsidian_sovereign_throne";
    public static final String CHROME_LAB_DESK = "chrome_lab_desk";
    public static final String GLOSSY_DISPLAY_PLINTH = "glossy_display_plinth";

    // Wave v1.0.61 Track H Aquatic & Exotic Dimension Flora/Geology (8)
    public static final String GLOWING_LATEX_CORAL_FAN = "glowing_latex_coral_fan";
    public static final String BIOLUMINESCENT_SEA_ANEMONE = "bioluminescent_sea_anemone";
    public static final String WEEPING_CRYSTAL_CURTAIN = "weeping_crystal_curtain";
    public static final String FLOATING_LOTUS_LANTERN = "floating_lotus_lantern";
    public static final String ABYSSAL_KELP_FROND = "abyssal_kelp_frond";
    public static final String PEARLESCENT_SHELL_CLUSTER = "pearlescent_shell_cluster";
    public static final String VOLCANIC_OBSIDIAN_VENT_CAP = "volcanic_obsidian_vent_cap";
    public static final String LUMINOUS_AMBER_STALAGMITE = "luminous_amber_stalagmite";

    // Wave v1.0.62 Track L Exploration Obelisk (1), Interactive Statues/Banners (4) & Flora/Geology (8) = 13
    public static final String OBSIDIAN_RESONANCE_OBELISK = "obsidian_resonance_obelisk";
    public static final String VELVET_BANNER_PILLAR = "velvet_banner_pillar";
    public static final String CHROME_EAGLE_BANNER = "chrome_eagle_banner";
    public static final String ABYSSAL_TENTACLE_FOUNTAIN = "abyssal_tentacle_fountain";
    public static final String CRYSTAL_RESONANCE_BELL = "crystal_resonance_bell";
    public static final String IRIDESCENT_OBSIDIAN_PILLAR = "iridescent_obsidian_pillar";
    public static final String CRACKED_ROSE_QUARTZ_BASALT = "cracked_rose_quartz_basalt";
    public static final String LUMINOUS_CRYSTAL_LANTERN_POST = "luminous_crystal_lantern_post";
    public static final String VELVET_MOSS_CARPET = "velvet_moss_carpet";
    public static final String CRIMSON_HANGING_LANTERN_VINE = "crimson_hanging_lantern_vine";
    public static final String BIOLUMINESCENT_LILY_PAD = "bioluminescent_lily_pad";
    public static final String GLOWING_RESIN_GEODE_BUD = "glowing_resin_geode_bud";
    public static final String OBSIDIAN_CRYSTAL_STEP_STONE = "obsidian_crystal_step_stone";

    // Wave v1.0.63 Apex Boss Altar (1), Apex Boss Trophy Pedestals (2) & Grand Architectural Blocks (10) = 13
    public static final String SOVEREIGN_SUMMON_ALTAR = "sovereign_summon_altar";
    public static final String EMPRESS_DIADEM_PEDESTAL = "empress_diadem_pedestal";
    public static final String COLOSSUS_HEART_PEDESTAL = "colossus_heart_pedestal";
    public static final String GILDED_OBSIDIAN_BRICKS = "gilded_obsidian_bricks";
    public static final String GILDED_OBSIDIAN_PILLAR = "gilded_obsidian_pillar";
    public static final String CHISELED_SOVEREIGN_BASALT = "chiseled_sovereign_basalt";
    public static final String ROSE_CRYSTAL_MOSAIC_TILE = "rose_crystal_mosaic_tile";
    public static final String CYAN_CIRCUIT_PANEL_BLOCK = "cyan_circuit_panel_block";
    public static final String GLOWING_GOO_GLASS_TANK_BLOCK = "glowing_goo_glass_tank_block";
    public static final String VELVET_CURTAIN_DRAPE = "velvet_curtain_drape";
    public static final String OBSIDIAN_BALUSTRADE_RAILING = "obsidian_balustrade_railing";
    public static final String SCULPTED_ROSE_URN = "sculpted_rose_urn";
    public static final String OBSIDIAN_BRAZIER_OBELISK = "obsidian_brazier_obelisk";

    // Wave v1.0.64 Centennial Sovereign: 2 Boss Pedestals + 12 Nature/Flora/Geology + 8 Interactive Decor = 22
    public static final String BEHEMOTH_FANG_PEDESTAL = "behemoth_fang_pedestal";
    public static final String MATRIARCH_CROWN_PEDESTAL = "matriarch_crown_pedestal";
    public static final String IRIDESCENT_OBSIDIAN_PILLAR_ROCK = "iridescent_obsidian_pillar_rock";
    public static final String CRACKED_AMETHYST_BASALT = "cracked_amethyst_basalt";
    public static final String MOSSY_RUBBER_SLATE = "mossy_rubber_slate";
    public static final String GLOWING_MYCELIUM_TURF = "glowing_mycelium_turf";
    public static final String PEARLESCENT_RIVER_PEBBLES = "pearlescent_river_pebbles";
    public static final String WEEPING_ROSE_WILLOW_VINES = "weeping_rose_willow_vines";
    public static final String VELVET_ORCHID_CLUSTER = "velvet_orchid_cluster";
    public static final String GIANT_CRYSTAL_ANEMONE = "giant_crystal_anemone";
    public static final String BIOLUMINESCENT_TALL_FERN = "bioluminescent_tall_fern";
    public static final String CRIMSON_RESIN_SAPLING_CLUSTER = "crimson_resin_sapling_cluster";
    public static final String ABYSSAL_TUBE_WORM_COLONY = "abyssal_tube_worm_colony";
    public static final String LUMINOUS_JELLY_CAP_MUSHROOM = "luminous_jelly_cap_mushroom";
    public static final String VELVET_CANOPY_BED = "velvet_canopy_bed";
    public static final String CHROME_JUKEBOX_CONSOLE = "chrome_jukebox_console";
    public static final String OBSIDIAN_FIREPLACE_HEARTH = "obsidian_fireplace_hearth";
    public static final String CRYSTAL_PRISM_LAMP = "crystal_prism_lamp";
    public static final String LATEX_FOUNTAIN_BASIN = "latex_fountain_basin";
    public static final String GILDED_BOOKSHELF_ARCHIVE = "gilded_bookshelf_archive";
    public static final String CHROME_OBSERVATION_MONITOR = "chrome_observation_monitor";
    public static final String HANGING_VELVET_DRAPE_ARCH = "hanging_velvet_drape_arch";

    // Wave v1.0.65 Primordial Pantheon: 12 Arch Family + 4 Functional Machines + 4 Exotic Trees = 20
    public static final String GILDED_OBSIDIAN_STAIRS = "gilded_obsidian_stairs";
    public static final String GILDED_OBSIDIAN_SLAB = "gilded_obsidian_slab";
    public static final String GILDED_OBSIDIAN_WALL = "gilded_obsidian_wall";
    public static final String GILDED_OBSIDIAN_DOOR = "gilded_obsidian_door";
    public static final String GILDED_OBSIDIAN_TRAPDOOR = "gilded_obsidian_trapdoor";
    public static final String VELVET_OBSIDIAN_STAIRS = "velvet_obsidian_stairs";
    public static final String VELVET_OBSIDIAN_SLAB = "velvet_obsidian_slab";
    public static final String AMETHYST_CRYSTAL_STAIRS = "amethyst_crystal_stairs";
    public static final String AMETHYST_CRYSTAL_SLAB = "amethyst_crystal_slab";
    public static final String AMETHYST_CRYSTAL_WALL = "amethyst_crystal_wall";
    public static final String CHROME_AIRLOCK_DOOR = "chrome_airlock_door";
    public static final String BIOLUMINESCENT_HANGING_LANTERN = "bioluminescent_hanging_lantern";
    public static final String LATEX_RESONANCE_BEACON = "latex_resonance_beacon";
    public static final String AMETHYST_CRYSTAL_ANVIL = "amethyst_crystal_anvil";
    public static final String OBSIDIAN_PORTAL_WAYSTONE = "obsidian_portal_waystone";
    public static final String VELVET_ALCHEMY_CAULDRON = "velvet_alchemy_cauldron";
    public static final String AMETHYST_BARK_LOG = "amethyst_bark_log";
    public static final String AMETHYST_CRYSTAL_LEAVES = "amethyst_crystal_leaves";
    public static final String GLOWING_BANYAN_ROOTS = "glowing_banyan_roots";
    public static final String HYDROTHERMAL_VENT_CHIMNEY = "hydrothermal_vent_chimney";

    // Wave v1.0.66 Grand Sovereign Apotheosis: 2 Boss Pedestals + 10 Sculpted 3D Decor + 8 Nature/Flora = 20
    public static final String ARCHON_HALO_PEDESTAL = "archon_halo_pedestal";
    public static final String HYDRA_CROWN_PEDESTAL = "hydra_crown_pedestal";
    public static final String OBSIDIAN_PIPE_ORGAN = "obsidian_pipe_organ";
    public static final String VELVET_ROYAL_RUG_CARPET = "velvet_royal_rug_carpet";
    public static final String AMETHYST_CRYSTAL_GLOBE = "amethyst_crystal_globe";
    public static final String CHROME_SPECIMEN_DISPLAY_CASE = "chrome_specimen_display_case";
    public static final String GILDED_WALL_SCONCE = "gilded_wall_sconce";
    public static final String OBSIDIAN_ARCHED_WINDOW_FRAME = "obsidian_arched_window_frame";
    public static final String BIOLUMINESCENT_BONSAI_POT = "bioluminescent_bonsai_pot";
    public static final String VELVET_CUSHION_OTTOMAN = "velvet_cushion_ottoman";
    public static final String CHROME_CONTROL_CONSOLE_DESK = "chrome_control_console_desk";
    public static final String ROSE_QUARTZ_PEDESTAL_TABLE = "rose_quartz_pedestal_table";
    public static final String VELVET_MOSSY_OBSIDIAN = "velvet_mossy_obsidian";
    public static final String ROSE_QUARTZ_VEINED_SLATE = "rose_quartz_veined_slate";
    public static final String AMETHYST_GEODE_BRICKS = "amethyst_geode_bricks";
    public static final String GLOWING_SPORE_BLOSSOM_HANGING = "glowing_spore_blossom_hanging";
    public static final String ABYSSAL_SEA_FAN_TALL = "abyssal_sea_fan_tall";
    public static final String CRYSTAL_REED_STALK = "crystal_reed_stalk";
    public static final String OBSIDIAN_CRYSTAL_CLUSTER_TALL = "obsidian_crystal_cluster_tall";
    public static final String CRIMSON_VELVET_CAP_FUNGUS = "crimson_velvet_cap_fungus";

    // Wave v1.0.67 Eternal Sovereign Masterpiece: 10 Final Grand Decorative, Lighting & Display Blocks
    public static final String OBSIDIAN_ROSE_CHANDELIER_GRAND = "obsidian_rose_chandelier_grand";
    public static final String AMETHYST_STAINED_GLASS_PANE = "amethyst_stained_glass_pane";
    public static final String ROSE_STAINED_GLASS_PANE = "rose_stained_glass_pane";
    public static final String GILDED_OBSIDIAN_FENCE = "gilded_obsidian_fence";
    public static final String GILDED_OBSIDIAN_FENCE_GATE = "gilded_obsidian_fence_gate";
    public static final String VELVET_CARPET_RUNNER = "velvet_carpet_runner";
    public static final String OBSIDIAN_TROPHY_DISPLAY_SHELF = "obsidian_trophy_display_shelf";
    public static final String BIOLUMINESCENT_FLOOR_GRATE = "bioluminescent_floor_grate";
    public static final String CHROME_HOLOGRAM_GLOBE = "chrome_hologram_globe";
    public static final String OBSIDIAN_INCENSE_CENSER = "obsidian_incense_censer";

    // -------------------------------------------------------------------------
    // Fluids (6 fluid entries: 3 still + 3 flowing)
    // -------------------------------------------------------------------------
    public static final String BLACK_LIQUID_LATEX = "black_liquid_latex";
    public static final String BLACK_LIQUID_LATEX_FLOWING = "black_liquid_latex_flowing";
    public static final String WHITE_LIQUID_LATEX = "white_liquid_latex";
    public static final String WHITE_LIQUID_LATEX_FLOWING = "white_liquid_latex_flowing";
    public static final String LIQUID_GOO = "liquid_goo";
    public static final String LIQUID_GOO_FLOWING = "liquid_goo_flowing";

    // -------------------------------------------------------------------------
    // Standalone Items (19: 13 v2.0 + 6 v1.0.56 spawn eggs)
    // -------------------------------------------------------------------------
    public static final String LATEX_CODEX = "latex_codex";
    public static final String RUBBER_ROPE_LAUNCHER = "rubber_rope_launcher";
    public static final String CHAIN_BOLAS = "chain_bolas";
    public static final String LATEX_TREE_SEEDS = "latex_tree_seeds";
    public static final String PROCESSED_LATEX_ORB = "processed_latex_orb";
    public static final String CULT_GOO_GLAIVE = "cult_goo_glaive";
    public static final String BLACK_LIQUID_LATEX_BUCKET = "black_liquid_latex_bucket";
    public static final String WHITE_LIQUID_LATEX_BUCKET = "white_liquid_latex_bucket";
    public static final String LIQUID_GOO_BUCKET = "liquid_goo_bucket";
    public static final String GOO_SLIME_STALKER_SPAWN_EGG = "goo_slime_stalker_spawn_egg";
    public static final String LATEX_DRONE_SPAWN_EGG = "latex_drone_spawn_egg";
    public static final String LATEX_CULTIST_SPAWN_EGG = "latex_cultist_spawn_egg";
    public static final String LATEX_LEVIATHAN_SPAWN_EGG = "latex_leviathan_spawn_egg";
    public static final String LATEX_PROWLER_SPAWN_EGG = "latex_prowler_spawn_egg";
    public static final String RUBBER_WEAVER_SPAWN_EGG = "rubber_weaver_spawn_egg";
    public static final String GOO_SWOOPER_SPAWN_EGG = "goo_swooper_spawn_egg";
    public static final String VULCANIZED_JUGGERNAUT_SPAWN_EGG = "vulcanized_juggernaut_spawn_egg";
    public static final String SPIRE_SENTINEL_SPAWN_EGG = "spire_sentinel_spawn_egg";
    public static final String ABYSSAL_GOO_HOUND_SPAWN_EGG = "abyssal_goo_hound_spawn_egg";
    // Track E (V3) 4 Boss Trophies + 15 Spawn Eggs
    public static final String SOVEREIGN_ABYSSAL_CROWN = "sovereign_abyssal_crown";
    public static final String BROODMOTHER_CRYSTAL_HEART = "broodmother_crystal_heart";
    public static final String ARCHITECT_PRIME_CORE = "architect_prime_core";
    public static final String CRIMSON_SERAPH_HALO = "crimson_seraph_halo";
    // Wave v1.0.61 Track G: 4 Signature Boss Weapons
    public static final String SOVEREIGN_ABYSSAL_WHIP = "sovereign_abyssal_whip";
    public static final String BROODMOTHER_CRYSTAL_FANG = "broodmother_crystal_fang";
    public static final String ARCHITECT_ARC_LANCE = "architect_arc_lance";
    public static final String SERAPH_CRIMSON_GLAIVE = "seraph_crimson_glaive";
    // Wave v1.0.62 Track L: 4 Boss Relic Charms + 2 Exploration Tools
    public static final String ABYSSAL_TIDE_AMULET = "abyssal_tide_amulet";
    public static final String BROODMOTHER_CHITIN_SIGIL = "broodmother_chitin_sigil";
    public static final String ARCHITECT_KINETIC_CAPACITOR = "architect_kinetic_capacitor";
    public static final String SERAPH_RADIANT_SIGNET = "seraph_radiant_signet";
    public static final String ABYSSAL_STRUCTURE_COMPASS = "abyssal_structure_compass";
    public static final String RESONANCE_RETURN_SHARD = "resonance_return_shard";
    // Wave v1.0.63: 6 Boss Catalysts, 2 Apex Boss Trophies, 4 Sovereign Abyssal Armor & 6 Alchemy Elixirs/Delicacies
    public static final String ABYSSAL_SOVEREIGN_IDOL = "abyssal_sovereign_idol";
    public static final String BROODMOTHER_EGG_CATALYST = "broodmother_egg_catalyst";
    public static final String ARCHITECT_OVERRIDE_KEY = "architect_override_key";
    public static final String SERAPH_CRIMSON_CHALICE = "seraph_crimson_chalice";
    public static final String EMPRESS_OBSIDIAN_SEAL = "empress_obsidian_seal";
    public static final String COLOSSUS_VULCAN_CORE = "colossus_vulcan_core";
    public static final String EMPRESS_OBSIDIAN_DIADEM = "empress_obsidian_diadem";
    public static final String COLOSSUS_VULCAN_HEART = "colossus_vulcan_heart";
    public static final String SOVEREIGN_ABYSSAL_HELMET = "sovereign_abyssal_helmet";
    public static final String SOVEREIGN_ABYSSAL_CHESTPLATE = "sovereign_abyssal_chestplate";
    public static final String SOVEREIGN_ABYSSAL_LEGGINGS = "sovereign_abyssal_leggings";
    public static final String SOVEREIGN_ABYSSAL_BOOTS = "sovereign_abyssal_boots";
    public static final String ELIXIR_VELVET_SWIFTNESS = "elixir_velvet_swiftness";
    public static final String ELIXIR_ABYSSAL_DEPTHS = "elixir_abyssal_depths";
    public static final String ELIXIR_OBSIDIAN_AEGIS = "elixir_obsidian_aegis";
    public static final String ELIXIR_SERAPH_LEVITATION = "elixir_seraph_levitation";
    public static final String CANDIED_RESIN_AMBER = "candied_resin_amber";
    public static final String LUMINOUS_LOTUS_TEA = "luminous_lotus_tea";
    // Wave v1.0.64: 2 Boss Weapons, 2 Boss Charms, 5 Sovereign Tools, 2 Apex Trophies & 2 Boss Catalysts
    public static final String EMPRESS_OBSIDIAN_SCEPTER = "empress_obsidian_scepter";
    public static final String COLOSSUS_VULCAN_HAMMER = "colossus_vulcan_hammer";
    public static final String EMPRESS_VELVET_VEIL_CHARM = "empress_velvet_veil_charm";
    public static final String COLOSSUS_MAGMA_CORE_CHARM = "colossus_magma_core_charm";
    public static final String SOVEREIGN_ABYSSAL_PICKAXE = "sovereign_abyssal_pickaxe";
    public static final String SOVEREIGN_ABYSSAL_AXE = "sovereign_abyssal_axe";
    public static final String SOVEREIGN_ABYSSAL_SHOVEL = "sovereign_abyssal_shovel";
    public static final String SOVEREIGN_ABYSSAL_HOE = "sovereign_abyssal_hoe";
    public static final String SOVEREIGN_CRYSTAL_BOW = "sovereign_crystal_bow";
    public static final String BEHEMOTH_ABYSSAL_FANG = "behemoth_abyssal_fang";
    public static final String MATRIARCH_PRISMATIC_CROWN = "matriarch_prismatic_crown";
    public static final String BEHEMOTH_TRENCH_CONCH = "behemoth_trench_conch";
    public static final String MATRIARCH_PRISM_CORE = "matriarch_prism_core";
    // Wave v1.0.65: 2 Boss Weapons (8/8), 2 Boss Charms (8/8) & 4 Playable Music Discs
    public static final String BEHEMOTH_ABYSSAL_TRIDENT = "behemoth_abyssal_trident";
    public static final String MATRIARCH_PRISMATIC_STAFF = "matriarch_prismatic_staff";
    public static final String BEHEMOTH_HADAL_GILL_CHARM = "behemoth_hadal_gill_charm";
    public static final String MATRIARCH_PRISM_FOCUS_CHARM = "matriarch_prism_focus_charm";
    public static final String MUSIC_DISC_VELVET_TWILIGHT = "music_disc_velvet_twilight";
    public static final String MUSIC_DISC_ABYSSAL_DEPTHS = "music_disc_abyssal_depths";
    public static final String MUSIC_DISC_OBSIDIAN_CITADEL = "music_disc_obsidian_citadel";
    public static final String MUSIC_DISC_BOSS_SOVEREIGNS = "music_disc_boss_sovereigns";
    // Wave v1.0.66: 2 Boss Weapons (10/10), 2 Boss Charms (10/10), 2 Trophies, 2 Catalysts, 2 Mount Tools & 2 Music Discs (6/6)
    public static final String ARCHON_ECLIPSE_SCYTHE = "archon_eclipse_scythe";
    public static final String HYDRA_VELVET_GLAIVE = "hydra_velvet_glaive";
    public static final String ARCHON_ECLIPSE_CHARM = "archon_eclipse_charm";
    public static final String HYDRA_REGENERATION_CHARM = "hydra_regeneration_charm";
    public static final String ARCHON_ECLIPSE_HALO = "archon_eclipse_halo";
    public static final String HYDRA_VELVET_CROWN = "hydra_velvet_crown";
    public static final String ARCHON_ECLIPSE_SEAL = "archon_eclipse_seal";
    public static final String HYDRA_ABYSS_CHALICE = "hydra_abyss_chalice";
    public static final String VELVET_BRIDLE_WHISTLE = "velvet_bridle_whistle";
    public static final String ABYSSAL_MANTA_LURE = "abyssal_manta_lure";
    public static final String MUSIC_DISC_CRYSTAL_CAVERNS = "music_disc_crystal_caverns";
    public static final String MUSIC_DISC_ECLIPSE_PANTHEON = "music_disc_eclipse_pantheon";
    public static final String LATEX_MANTA_RAY_SPAWN_EGG = "latex_manta_ray_spawn_egg";
    public static final String GOO_JELLYFISH_SPAWN_EGG = "goo_jellyfish_spawn_egg";
    public static final String OBSIDIAN_EEL_SERPENT_SPAWN_EGG = "obsidian_eel_serpent_spawn_egg";
    public static final String PEARLESCENT_NAUTILUS_SPAWN_EGG = "pearlescent_nautilus_spawn_egg";
    public static final String STALACTITE_LURKER_SPAWN_EGG = "stalactite_lurker_spawn_egg";
    public static final String CRYSTAL_GOLEM_CRAWLER_SPAWN_EGG = "crystal_golem_crawler_spawn_egg";
    public static final String CAVERN_SPORE_STALKER_SPAWN_EGG = "cavern_spore_stalker_spawn_egg";
    public static final String BASALT_BURROWER_SPAWN_EGG = "basalt_burrower_spawn_egg";
    public static final String LATEX_TENDRIL_HORROR_SPAWN_EGG = "latex_tendril_horror_spawn_egg";
    public static final String VELVET_LASHER_POLYP_SPAWN_EGG = "velvet_lasher_polyp_spawn_egg";
    public static final String ABYSSAL_KRAKEN_SPAWN_SPAWN_EGG = "abyssal_kraken_spawn_spawn_egg";
    public static final String ABYSSAL_TENTACLE_SOVEREIGN_SPAWN_EGG = "abyssal_tentacle_sovereign_spawn_egg";
    public static final String CAVERN_BROOD_MOTHER_SPAWN_EGG = "cavern_brood_mother_spawn_egg";
    public static final String CHROME_ARCHITECT_WARDEN_SPAWN_EGG = "chrome_architect_warden_spawn_egg";
    public static final String CRIMSON_SERAPH_HYDRA_SPAWN_EGG = "crimson_seraph_hydra_spawn_egg";
    // Wave v1.0.62 Track K: 6 Living Wildlife Spawn Eggs
    public static final String VELVET_GLOW_MOTH_SPAWN_EGG = "velvet_glow_moth_spawn_egg";
    public static final String CHROME_HUMMINGBIRD_SPAWN_EGG = "chrome_hummingbird_spawn_egg";
    public static final String RUBBER_SLIME_PUP_SPAWN_EGG = "rubber_slime_pup_spawn_egg";
    public static final String AMETHYST_CRYSTAL_BEETLE_SPAWN_EGG = "amethyst_crystal_beetle_spawn_egg";
    public static final String LUMINOUS_KOI_SWIMMER_SPAWN_EGG = "luminous_koi_swimmer_spawn_egg";
    public static final String CAVERN_CRYSTAL_WISP_SPAWN_EGG = "cavern_crystal_wisp_spawn_egg";
    // Wave v1.0.63: 6 Apex Boss & V5 Predator Spawn Eggs
    public static final String ABYSSAL_OBSIDIAN_EMPRESS_SPAWN_EGG = "abyssal_obsidian_empress_spawn_egg";
    public static final String VULCANIZED_TITAN_COLOSSUS_SPAWN_EGG = "vulcanized_titan_colossus_spawn_egg";
    public static final String ABYSSAL_ANGLER_LEVIATHAN_SPAWN_EGG = "abyssal_angler_leviathan_spawn_egg";
    public static final String CORAL_MIMIC_CRAB_SPAWN_EGG = "coral_mimic_crab_spawn_egg";
    public static final String OBSIDIAN_SKY_WYVERN_SPAWN_EGG = "obsidian_sky_wyvern_spawn_egg";
    public static final String AMETHYST_MIMIC_SENTINEL_SPAWN_EGG = "amethyst_mimic_sentinel_spawn_egg";
    // Wave v1.0.64: 6 Centennial Boss & V6 Creature Spawn Eggs
    public static final String ABYSSAL_TRENCH_BEHEMOTH_SPAWN_EGG = "abyssal_trench_behemoth_spawn_egg";
    public static final String PRISMATIC_GEODE_MATRIARCH_SPAWN_EGG = "prismatic_geode_matriarch_spawn_egg";
    public static final String ABYSSAL_SEAHORSE_DRAKE_SPAWN_EGG = "abyssal_seahorse_drake_spawn_egg";
    public static final String OBSIDIAN_CAVE_CENTIPEDE_SPAWN_EGG = "obsidian_cave_centipede_spawn_egg";
    public static final String VELVET_TENTACLE_MIMIC_SPAWN_EGG = "velvet_tentacle_mimic_spawn_egg";
    public static final String CRYSTAL_MANTIS_STALKER_SPAWN_EGG = "crystal_mantis_stalker_spawn_egg";
    // Wave v1.0.65: 6 V7 Creature Spawn Eggs (49 total)
    public static final String ABYSSAL_RIBBON_LEVIATHAN_SPAWN_EGG = "abyssal_ribbon_leviathan_spawn_egg";
    public static final String CAVERN_OBSIDIAN_BEETLE_TITAN_SPAWN_EGG = "cavern_obsidian_beetle_titan_spawn_egg";
    public static final String BIOLUMINESCENT_CAVE_AXOLOTL_SPAWN_EGG = "bioluminescent_cave_axolotl_spawn_egg";
    public static final String CRIMSON_TENDRIL_WEAVER_SPAWN_EGG = "crimson_tendril_weaver_spawn_egg";
    public static final String VELVET_MANTA_GLIDER_SPAWN_EGG = "velvet_manta_glider_spawn_egg";
    public static final String PRISMATIC_CRYSTAL_WRAITH_SPAWN_EGG = "prismatic_crystal_wraith_spawn_egg";
    // Wave v1.0.66: 8 V8 Boss, Mount & Creature Spawn Eggs (57 total)
    public static final String OBSIDIAN_ECLIPSE_ARCHON_SPAWN_EGG = "obsidian_eclipse_archon_spawn_egg";
    public static final String VELVET_ABYSS_HYDRA_QUEEN_SPAWN_EGG = "velvet_abyss_hydra_queen_spawn_egg";
    public static final String OBSIDIAN_VELVET_STEED_SPAWN_EGG = "obsidian_velvet_steed_spawn_egg";
    public static final String ABYSSAL_MANTA_MOUNT_SPAWN_EGG = "abyssal_manta_mount_spawn_egg";
    public static final String AMETHYST_CRYSTAL_FOX_SPAWN_EGG = "amethyst_crystal_fox_spawn_egg";
    public static final String OBSIDIAN_LANTERN_OWL_SPAWN_EGG = "obsidian_lantern_owl_spawn_egg";
    public static final String CRIMSON_CAVERN_SERPENT_SPAWN_EGG = "crimson_cavern_serpent_spawn_egg";
    public static final String PEARLESCENT_JELLY_LEVIATHAN_SPAWN_EGG = "pearlescent_jelly_leviathan_spawn_egg";
    // Wave v1.0.67: 4 V9 Deep-Cavern & Citadel Creature Spawn Eggs (61 total)
    public static final String GEODE_CRYSTAL_CRAB_SPAWN_EGG = "geode_crystal_crab_spawn_egg";
    public static final String ABYSSAL_MAGMA_SALAMANDER_SPAWN_EGG = "abyssal_magma_salamander_spawn_egg";
    public static final String VELVET_SPORE_DRIFTER_SPAWN_EGG = "velvet_spore_drifter_spawn_egg";
    public static final String OBSIDIAN_GARGOYLE_STALKER_SPAWN_EGG = "obsidian_gargoyle_stalker_spawn_egg";

    // -------------------------------------------------------------------------
    // Entities (29: 8 v2.0 + 6 v1.0.56 predators + 15 Track-E species/bosses)
    // -------------------------------------------------------------------------
    public static final String RUBBER_ROPE_PROJECTILE = "rubber_rope_projectile";
    public static final String CHAIN_BOLAS_PROJECTILE = "chain_bolas_projectile";
    public static final String RUBBER_STAKE_ENTITY = "rubber_stake_entity";
    public static final String RUBBER_CAGE_ENTITY = "rubber_cage_entity";
    public static final String GOO_SLIME_STALKER = "goo_slime_stalker";
    public static final String LATEX_DRONE = "latex_drone";
    public static final String LATEX_CULTIST = "latex_cultist";
    public static final String LATEX_LEVIATHAN = "latex_leviathan";
    public static final String LATEX_PROWLER = "latex_prowler";
    public static final String RUBBER_WEAVER = "rubber_weaver";
    public static final String GOO_SWOOPER = "goo_swooper";
    public static final String VULCANIZED_JUGGERNAUT = "vulcanized_juggernaut";
    public static final String SPIRE_SENTINEL = "spire_sentinel";
    public static final String ABYSSAL_GOO_HOUND = "abyssal_goo_hound";
    public static final String LATEX_MANTA_RAY = "latex_manta_ray";
    public static final String GOO_JELLYFISH = "goo_jellyfish";
    public static final String OBSIDIAN_EEL_SERPENT = "obsidian_eel_serpent";
    public static final String PEARLESCENT_NAUTILUS = "pearlescent_nautilus";
    public static final String STALACTITE_LURKER = "stalactite_lurker";
    public static final String CRYSTAL_GOLEM_CRAWLER = "crystal_golem_crawler";
    public static final String CAVERN_SPORE_STALKER = "cavern_spore_stalker";
    public static final String BASALT_BURROWER = "basalt_burrower";
    public static final String LATEX_TENDRIL_HORROR = "latex_tendril_horror";
    public static final String VELVET_LASHER_POLYP = "velvet_lasher_polyp";
    public static final String ABYSSAL_KRAKEN_SPAWN = "abyssal_kraken_spawn";
    public static final String ABYSSAL_TENTACLE_SOVEREIGN = "abyssal_tentacle_sovereign";
    public static final String CAVERN_BROOD_MOTHER = "cavern_brood_mother";
    public static final String CHROME_ARCHITECT_WARDEN = "chrome_architect_warden";
    public static final String CRIMSON_SERAPH_HYDRA = "crimson_seraph_hydra";
    // Wave v1.0.62 Track K & L: 6 Living Wildlife + 1 Interactive Furniture Seat Entity
    public static final String VELVET_GLOW_MOTH = "velvet_glow_moth";
    public static final String CHROME_HUMMINGBIRD = "chrome_hummingbird";
    public static final String RUBBER_SLIME_PUP = "rubber_slime_pup";
    public static final String AMETHYST_CRYSTAL_BEETLE = "amethyst_crystal_beetle";
    public static final String LUMINOUS_KOI_SWIMMER = "luminous_koi_swimmer";
    public static final String CAVERN_CRYSTAL_WISP = "cavern_crystal_wisp";
    public static final String DECOR_SEAT = "decor_seat";
    // Wave v1.0.63: 2 Apex Bosses (#5 & #6) + 4 V5 Predators (37 living species total)
    public static final String ABYSSAL_OBSIDIAN_EMPRESS = "abyssal_obsidian_empress";
    public static final String VULCANIZED_TITAN_COLOSSUS = "vulcanized_titan_colossus";
    public static final String ABYSSAL_ANGLER_LEVIATHAN = "abyssal_angler_leviathan";
    public static final String CORAL_MIMIC_CRAB = "coral_mimic_crab";
    public static final String OBSIDIAN_SKY_WYVERN = "obsidian_sky_wyvern";
    public static final String AMETHYST_MIMIC_SENTINEL = "amethyst_mimic_sentinel";
    // Wave v1.0.64: 2 Centennial Bosses (#7 & #8) + 4 V6 Creatures (43 living species total)
    public static final String ABYSSAL_TRENCH_BEHEMOTH = "abyssal_trench_behemoth";
    public static final String PRISMATIC_GEODE_MATRIARCH = "prismatic_geode_matriarch";
    public static final String ABYSSAL_SEAHORSE_DRAKE = "abyssal_seahorse_drake";
    public static final String OBSIDIAN_CAVE_CENTIPEDE = "obsidian_cave_centipede";
    public static final String VELVET_TENTACLE_MIMIC = "velvet_tentacle_mimic";
    public static final String CRYSTAL_MANTIS_STALKER = "crystal_mantis_stalker";
    // Wave v1.0.65: 6 V7 Depth & Canopy Creatures (49 living species total)
    public static final String ABYSSAL_RIBBON_LEVIATHAN = "abyssal_ribbon_leviathan";
    public static final String CAVERN_OBSIDIAN_BEETLE_TITAN = "cavern_obsidian_beetle_titan";
    public static final String BIOLUMINESCENT_CAVE_AXOLOTL = "bioluminescent_cave_axolotl";
    public static final String CRIMSON_TENDRIL_WEAVER = "crimson_tendril_weaver";
    public static final String VELVET_MANTA_GLIDER = "velvet_manta_glider";
    public static final String PRISMATIC_CRYSTAL_WRAITH = "prismatic_crystal_wraith";
    // Wave v1.0.66: Boss 9 & 10, 2 Rideable Mounts & 4 V8 Creatures (57 living entities / 62 total)
    public static final String OBSIDIAN_ECLIPSE_ARCHON = "obsidian_eclipse_archon";
    public static final String VELVET_ABYSS_HYDRA_QUEEN = "velvet_abyss_hydra_queen";
    public static final String OBSIDIAN_VELVET_STEED = "obsidian_velvet_steed";
    public static final String ABYSSAL_MANTA_MOUNT = "abyssal_manta_mount";
    public static final String AMETHYST_CRYSTAL_FOX = "amethyst_crystal_fox";
    public static final String OBSIDIAN_LANTERN_OWL = "obsidian_lantern_owl";
    public static final String CRIMSON_CAVERN_SERPENT = "crimson_cavern_serpent";
    public static final String PEARLESCENT_JELLY_LEVIATHAN = "pearlescent_jelly_leviathan";
    // Wave v1.0.67: 4 V9 Deep-Cavern & Citadel Creatures (61 living species / 66 total)
    public static final String GEODE_CRYSTAL_CRAB = "geode_crystal_crab";
    public static final String ABYSSAL_MAGMA_SALAMANDER = "abyssal_magma_salamander";
    public static final String VELVET_SPORE_DRIFTER = "velvet_spore_drifter";
    public static final String OBSIDIAN_GARGOYLE_STALKER = "obsidian_gargoyle_stalker";

    // -------------------------------------------------------------------------
    // MobEffects (5)
    // -------------------------------------------------------------------------
    public static final String GOO_COATED_BLACK = "goo_coated_black";
    public static final String GOO_COATED_WHITE = "goo_coated_white";
    public static final String RUBBERSCREEN = "rubberscreen";
    public static final String RUBBER_BOUND = "rubber_bound";
    public static final String RUBBER_CAGED = "rubber_caged";

    // -------------------------------------------------------------------------
    // Dimension, Biomes & Structures (31: 1 dim + 10 biomes + 20 structures)
    // -------------------------------------------------------------------------
    public static final String LATEX_DIMENSION = "latex_dimension";
    public static final String VELVET_RUBBER_FOREST = "velvet_rubber_forest";
    public static final String LATEX_BASIN = "latex_basin";
    public static final String RUBBER_WASTES = "rubber_wastes";
    public static final String CRIMSON_RESIN_GROTTOS = "crimson_resin_grottos";
    public static final String METALLIC_CANOPY_GLADES = "metallic_canopy_glades";
    public static final String CONTAINMENT_CITADEL_GROUNDS = "containment_citadel_grounds";
    public static final String BIOLUMINESCENT_ABYSS_CANYON = "bioluminescent_abyss_canyon";
    public static final String OBSIDIAN_SPIRE_HIGHLANDS = "obsidian_spire_highlands";
    public static final String AMETHYST_CRYSTAL_SAVANNA = "amethyst_crystal_savanna";
    public static final String PEARLESCENT_LATEX_MARSH = "pearlescent_latex_marsh";
    // Wave v1.0.67: +2 Subterranean Deep-Cavern Biomes (12/12 total!)
    public static final String BIOLUMINESCENT_GEODE_CAVERNS = "bioluminescent_geode_caverns";
    public static final String OBSIDIAN_MAGMA_ABYSS = "obsidian_magma_abyss";
    public static final String LATEX_PRISON_FORTRESS = "latex_prison_fortress";
    public static final String LATEX_CULT_OUTPOST = "latex_cult_outpost";
    public static final String LEVIATHAN_CITADEL = "leviathan_citadel";
    public static final String EXTRACTION_REFINERY_TOWER = "extraction_refinery_tower";
    public static final String RUINED_CONTAINMENT_LAB = "ruined_containment_lab";
    public static final String RESIN_SANCTUARY_SHRINE = "resin_sanctuary_shrine";
    public static final String BIO_DOME_CONSERVATORY = "bio_dome_conservatory";
    public static final String CONDUIT_BRIDGE_OUTPOST = "conduit_bridge_outpost";
    public static final String CHROME_BOTANICAL_ATRIUM = "chrome_botanical_atrium";
    public static final String VULCANIZED_WATCHTOWER = "vulcanized_watchtower";
    public static final String SUBTERRANEAN_VULCANIZER_BUNKER = "subterranean_vulcanizer_bunker";
    public static final String SUNKEN_RESIN_TEMPLE = "sunken_resin_temple";
    public static final String CRIMSON_GROTTO_CATHEDRAL = "crimson_grotto_cathedral";
    public static final String ABANDONED_PIPELINE_PUMPSTATION = "abandoned_pipeline_pumpstation";
    public static final String SKYBRIDGE_MONORAIL_RUIN = "skybridge_monorail_ruin";
    public static final String OBSIDIAN_OBELISK_MONOLITH = "obsidian_obelisk_monolith";
    public static final String DEEP_CAVERN_EXTRACTION_VAULT = "deep_cavern_extraction_vault";
    public static final String ABYSSAL_GOO_SANCTUM = "abyssal_goo_sanctum";
    public static final String CRYSTAL_RESONANCE_OBSERVATORY = "crystal_resonance_observatory";
    public static final String COLLAPSED_GOO_AQUEDUCT = "collapsed_goo_aqueduct";
    // Track F: 6 Mega-Dungeons & 26 Random Variety Landmarks (32 -> 52 total structures)
    public static final String MEGA_SUNKEN_SOVEREIGN_BASILICA = "mega_sunken_sovereign_basilica";
    public static final String MEGA_ABYSSAL_BROOD_HIVE = "mega_abyssal_brood_hive";
    public static final String MEGA_PRIME_CONTAINMENT_NEXUS = "mega_prime_containment_nexus";
    public static final String MEGA_CRIMSON_SERAPH_SANCTUARY = "mega_crimson_seraph_sanctuary";
    public static final String MEGA_GRAND_LATEX_REFINERY_COMPLEX = "mega_grand_latex_refinery_complex";
    public static final String MEGA_ABYSSAL_LABYRINTH_VAULT = "mega_abyssal_labyrinth_vault";
    public static final String VELVET_CANOPY_TREEHOUSE = "velvet_canopy_treehouse";
    public static final String CHROME_ARBOR_GAZEBO = "chrome_arbor_gazebo";
    public static final String RESIN_SAP_COLLECTOR_SHRINE = "resin_sap_collector_shrine";
    public static final String OVERGROWN_BOTANICAL_GREENHOUSE = "overgrown_botanical_greenhouse";
    public static final String MOSSY_LATEX_WAYSTONE_ARCH = "mossy_latex_waystone_arch";
    public static final String SUNKEN_LATEX_LIGHTHOUSE = "sunken_latex_lighthouse";
    public static final String PEARLESCENT_STILT_OUTPOST = "pearlescent_stilt_outpost";
    public static final String FLOODED_RESIN_LOCKGATE = "flooded_resin_lockgate";
    public static final String FLOATING_GOO_RESEARCH_BARGE = "floating_goo_research_barge";
    public static final String BIOLUMINESCENT_TIDE_SHRINE = "bioluminescent_tide_shrine";
    public static final String OBSIDIAN_SPIRE_BEACON_TOWER = "obsidian_spire_beacon_tower";
    public static final String AMETHYST_CRYSTAL_OBSERVATORY_DOME = "amethyst_crystal_observatory_dome";
    public static final String VULCANIZED_SMELTER_FOUNDRY = "vulcanized_smelter_foundry";
    public static final String SHATTERED_CITADEL_GATEHOUSE = "shattered_citadel_gatehouse";
    public static final String CHROME_WIND_TURBINE_PYLON = "chrome_wind_turbine_pylon";
    public static final String RUBBER_WASTES_SUPPLY_BUNKER = "rubber_wastes_supply_bunker";
    public static final String CRIMSON_GROTTO_BELL_TOWER = "crimson_grotto_bell_tower";
    public static final String ABYSS_CANYON_SUSPENSION_BRIDGE = "abyss_canyon_suspension_bridge";
    public static final String GLOWING_RESIN_ALCHEMIST_HUT = "glowing_resin_alchemist_hut";
    public static final String ROSE_CRYSTAL_MONOLITH_CIRCLE = "rose_crystal_monolith_circle";
    public static final String ABYSSAL_OVERLOOK_BALCONY = "abyssal_overlook_balcony";
    public static final String CAVE_SUBTERRANEAN_PUMP_ROOM = "cave_subterranean_pump_room";
    public static final String CAVE_CRYSTAL_GEODE_CHAPEL = "cave_crystal_geode_chapel";
    public static final String CAVE_ABANDONED_DRILL_CAMP = "cave_abandoned_drill_camp";
    public static final String CAVE_UNDERGROUND_RESIN_CISTERN = "cave_underground_resin_cistern";
    public static final String CAVE_OBSIDIAN_GUARDIAN_CRYPT = "cave_obsidian_guardian_crypt";
    // Wave v1.0.61 Track I: +12 Native MC 26.4 Structures (4 Villages + 4 Scenic Wonders + 4 Deep-Cave Ruins -> 64 total)
    public static final String RUBBER_HARVESTER_HAMLET = "rubber_harvester_hamlet";
    public static final String CHROME_ALCHEMIST_GUILDHALL = "chrome_alchemist_guildhall";
    public static final String OBSIDIAN_MONASTERY_CLOISTER = "obsidian_monastery_cloister";
    public static final String MARSH_LANTERN_PIER_VILLAGE = "marsh_lantern_pier_village";
    public static final String GRAND_OBSIDIAN_VIADUCT_BRIDGE = "grand_obsidian_viaduct_bridge";
    public static final String FLOATING_AMETHYST_OBELISK_SPIRE = "floating_amethyst_obelisk_spire";
    public static final String SUNKEN_AMPHITHEATER_RUINS = "sunken_amphitheater_ruins";
    public static final String VOLCANIC_GEYSER_COLISEUM = "volcanic_geyser_coliseum";
    public static final String CAVE_SUNKEN_AQUEDUCT_CHAMBER = "cave_sunken_aqueduct_chamber";
    public static final String CAVE_BIOLUMINESCENT_ARBORETUM = "cave_bioluminescent_arboretum";
    public static final String CAVE_ANCIENT_RELIC_FORGE = "cave_ancient_relic_forge";
    public static final String CAVE_CRYSTALLINE_CATACOMB_HALL = "cave_crystalline_catacomb_hall";
    // Wave v1.0.62 Track M: +12 Native MC 26.4 Structures (4 Sanctuaries + 4 Industrial + 4 Aquatic/Deep-Cave -> 76 total)
    public static final String VELVET_MOONLIGHT_PAGODA = "velvet_moonlight_pagoda";
    public static final String CHROME_CLOCKWORK_BELLTOWER = "chrome_clockwork_belltower";
    public static final String CRIMSON_ROSE_BASILICA_RUIN = "crimson_rose_basilica_ruin";
    public static final String AMETHYST_ASTRAL_ORRERY = "amethyst_astral_orrery";
    public static final String RUBBER_HYDRO_DAM_SPILLWAY = "rubber_hydro_dam_spillway";
    public static final String OBSIDIAN_RAIL_DEPOT_STATION = "obsidian_rail_depot_station";
    public static final String CITADEL_RESEARCH_OBSERVATORY = "citadel_research_observatory";
    public static final String LATEX_FILTRATION_TOWER = "latex_filtration_tower";
    public static final String SUNKEN_CORAL_ATLANTIS_ARCH = "sunken_coral_atlantis_arch";
    public static final String ABYSSAL_TRENCH_LISTENING_POST = "abyssal_trench_listening_post";
    public static final String CAVE_GLOWING_MUSHROOM_GROTTO = "cave_glowing_mushroom_grotto";
    public static final String CAVE_SUBTERRANEAN_OBSIDIAN_PALACE = "cave_subterranean_obsidian_palace";
    // Wave v1.0.63: +2 Apex Boss Mega-Dungeons (#7 & #8) + 10 Sky/Highland/Marsh/Cave Landmarks -> 88 total
    public static final String MEGA_OBSIDIAN_EMPRESS_PALACE = "mega_obsidian_empress_palace";
    public static final String MEGA_VULCANIZED_TITAN_FOUNDRY = "mega_vulcanized_titan_foundry";
    public static final String AMETHYST_SKY_SANCTUM = "amethyst_sky_sanctum";
    public static final String OBSIDIAN_WYVERN_ROOST = "obsidian_wyvern_roost";
    public static final String CRIMSON_ARCHWAY_VIADUCT = "crimson_archway_viaduct";
    public static final String CHROME_MIRROR_PAVILION = "chrome_mirror_pavilion";
    public static final String ROSE_CRYSTAL_WIND_CHIME_TOWER = "rose_crystal_wind_chime_tower";
    public static final String PEARLESCENT_LOTUS_MONASTERY = "pearlescent_lotus_monastery";
    public static final String ABYSSAL_CANYON_WATCH_BRIDGE = "abyssal_canyon_watch_bridge";
    public static final String CAVE_OBSIDIAN_EMPRESS_CRYPT = "cave_obsidian_empress_crypt";
    public static final String CAVE_MOLTEN_RESIN_CRUCIBLE = "cave_molten_resin_crucible";
    public static final String CAVE_LUMINOUS_CORAL_VAULT = "cave_luminous_coral_vault";
    // Wave v1.0.64: +2 Immense Mega-Dungeons (#9 & #10) + 10 Centennial Landmarks (#91-#100) -> 100/100 total!
    public static final String MEGA_ABYSSAL_TRENCH_CATHEDRAL = "mega_abyssal_trench_cathedral";
    public static final String MEGA_PRISMATIC_GEODE_NEXUS = "mega_prismatic_geode_nexus";
    public static final String VELVET_ROYAL_CONSERVATORY = "velvet_royal_conservatory";
    public static final String OBSIDIAN_LIGHTHOUSE_BEACON = "obsidian_lighthouse_beacon";
    public static final String CHROME_AIRSHIP_DOCKYARD = "chrome_airship_dockyard";
    public static final String CRIMSON_RESIN_AQUEDUCT = "crimson_resin_aqueduct";
    public static final String AMETHYST_CRYSTAL_AMPHITHEATER = "amethyst_crystal_amphitheater";
    public static final String CAVE_SUBTERRANEAN_FUNGUS_VILLAGE = "cave_subterranean_fungus_village";
    public static final String CAVE_OBSIDIAN_CATACOMB_VAULT = "cave_obsidian_catacomb_vault";
    public static final String ABYSSAL_CORAL_SHIPWRECK_TITAN = "abyssal_coral_shipwreck_titan";
    public static final String WASTES_VULCANIZED_DRILL_RIG = "wastes_vulcanized_drill_rig";
    public static final String CITADEL_GRAND_OBSERVATORY_DOME = "citadel_grand_observatory_dome";
    // Wave v1.0.65: +1 Mega-Monument #11 + 5 Surface/Sky + 6 Cavern/Aquatic Wonders -> 112/112 total!
    public static final String MEGA_VELVET_IMPERIAL_PALACE = "mega_velvet_imperial_palace";
    public static final String OBSIDIAN_SKY_COLOSSUS_STATUE = "obsidian_sky_colossus_statue";
    public static final String CRIMSON_ALCHEMIST_GREENHOUSE = "crimson_alchemist_greenhouse";
    public static final String PEARLESCENT_FLOATING_MARKET = "pearlescent_floating_market";
    public static final String AMETHYST_BELL_TOWER_MONASTERY = "amethyst_bell_tower_monastery";
    public static final String RUBBER_WASTES_MONORAIL_VIADUCT = "rubber_wastes_monorail_viaduct";
    public static final String CAVE_SUBTERRANEAN_CRYSTAL_HARBOR = "cave_subterranean_crystal_harbor";
    public static final String CAVE_MOLTEN_VULCAN_SMITHY = "cave_molten_vulcan_smithy";
    public static final String CAVE_BIOLUMINESCENT_LIBRARY = "cave_bioluminescent_library";
    public static final String ABYSSAL_SUNKEN_AQUARIUM_DOME = "abyssal_sunken_aquarium_dome";
    public static final String ABYSSAL_LEVIATHAN_RIBCAGE_SHRINE = "abyssal_leviathan_ribcage_shrine";
    public static final String MARSH_WEEPING_WILLOW_PAGODA = "marsh_weeping_willow_pagoda";
    // Wave v1.0.66: +2 Grand Apotheosis Mega-Dungeons (#12 & #13) + 5 Surface + 6 Cavern/Abyss Monuments -> 125/125 total!
    public static final String MEGA_OBSIDIAN_ECLIPSE_CITADEL = "mega_obsidian_eclipse_citadel";
    public static final String MEGA_VELVET_ABYSS_SANCTUM = "mega_velvet_abyss_sanctum";
    public static final String VELVET_OPERA_PAVILION = "velvet_opera_pavilion";
    public static final String OBSIDIAN_ECLIPSE_BRIDGE_FORTRESS = "obsidian_eclipse_bridge_fortress";
    public static final String AMETHYST_SKY_WIND_SPIRE = "amethyst_sky_wind_spire";
    public static final String CRIMSON_RESIN_DISTILLERY_TOWER = "crimson_resin_distillery_tower";
    public static final String CITADEL_HOVER_PAD_COMPLEX = "citadel_hover_pad_complex";
    public static final String CAVE_PRISMATIC_ORGAN_CATHEDRAL = "cave_prismatic_organ_cathedral";
    public static final String CAVE_OBSIDIAN_ALCHEMY_LABORATORY = "cave_obsidian_alchemy_laboratory";
    public static final String CAVE_SUBTERRANEAN_AQUEDUCT_NEXUS = "cave_subterranean_aqueduct_nexus";
    public static final String ABYSSAL_SUNKEN_BELL_SANCTUARY = "abyssal_sunken_bell_sanctuary";
    public static final String ABYSSAL_HYDROTHERMAL_RESEARCH_POD = "abyssal_hydrothermal_research_pod";
    public static final String MARSH_BIOLUMINESCENT_LANTERN_BRIDGE = "marsh_bioluminescent_lantern_bridge";
    // Wave v1.0.67: +2 Grand Monuments (#14 & #15) + 6 Deep-Cavern + 7 Pantheon Surface Wonders -> 140/140 total!
    public static final String MEGA_BIOLUMINESCENT_GEODE_BASILICA = "mega_bioluminescent_geode_basilica";
    public static final String MEGA_OBSIDIAN_SOVEREIGN_COLOSSEUM = "mega_obsidian_sovereign_colosseum";
    public static final String CAVE_BIOLUMINESCENT_MUSHROOM_SANCTUM = "cave_bioluminescent_mushroom_sanctum";
    public static final String CAVE_MAGMA_ABYSS_FORGE_BRIDGE = "cave_magma_abyss_forge_bridge";
    public static final String CAVE_OBSIDIAN_GEODE_VAULT = "cave_obsidian_geode_vault";
    public static final String CAVE_SUBTERRANEAN_WATERFALL_SHRINE = "cave_subterranean_waterfall_shrine";
    public static final String CAVE_CRYSTAL_ORGAN_CLOISTER = "cave_crystal_organ_cloister";
    public static final String CAVE_ABYSSAL_BATHHOUSE_OASIS = "cave_abyssal_bathhouse_oasis";
    public static final String VELVET_ROYAL_STABLES_PAVILION = "velvet_royal_stables_pavilion";
    public static final String ABYSSAL_MANTA_HARBOR_PIER = "abyssal_manta_harbor_pier";
    public static final String OBSIDIAN_SKY_CITADEL_GATE = "obsidian_sky_citadel_gate";
    public static final String AMETHYST_CRYSTAL_BOTANICAL_DOME = "amethyst_crystal_botanical_dome";
    public static final String CRIMSON_OBSIDIAN_BATHHOUSE = "crimson_obsidian_bathhouse";
    public static final String PEARLESCENT_GRAND_PAGODA_BRIDGE = "pearlescent_grand_pagoda_bridge";
    public static final String CITADEL_PANTHEON_HALL_OF_HEROES = "citadel_pantheon_hall_of_heroes";

    // -------------------------------------------------------------------------
    // Sounds (51: 18 upgraded v2.0 + 33 brand-new v1.0.56 Studio DSP SFX)
    // -------------------------------------------------------------------------
    public static final String VACBED_HISS = "vacbed_hiss";
    public static final String VACBED_SEAL = "vacbed_seal";
    public static final String TANK_SPLASH_BLACK = "tank_splash_black";
    public static final String TANK_SPLASH_WHITE = "tank_splash_white";
    public static final String ROPE_LAUNCH = "rope_launch";
    public static final String ROPE_STAKE_PLANT = "rope_stake_plant";
    public static final String ROPE_SNAP = "rope_snap";
    public static final String BOLAS_THROW = "bolas_throw";
    public static final String BOLAS_CAGE_SLAM = "bolas_cage_slam";
    public static final String CROSS_LATCH = "cross_latch";
    public static final String SHOWER_SPRAY = "shower_spray";
    public static final String PET_BOWL_LAP = "pet_bowl_lap";
    public static final String PORTAL_HUM = "portal_hum";
    public static final String CULTIST_CHANT = "cultist_chant";
    public static final String LEVIATHAN_ROAR = "leviathan_roar";
    public static final String LEVIATHAN_TENTACLE_SLAM = "leviathan_tentacle_slam";
    public static final String LATEX_TREE_FRUIT_POP = "latex_tree_fruit_pop";
    public static final String GOO_HEAL_PULSE = "goo_heal_pulse";
    // Night Goo-Orb Rain FX (2)
    public static final String GOO_RAIN_WHISTLE = "goo_rain_whistle";
    public static final String GOO_RAIN_SPLASH = "goo_rain_splash";
    // Dimension Ambience (3)
    public static final String DIM_AMBIENT_WIND = "dim_ambient_wind";
    public static final String DIM_AMBIENT_DRIP = "dim_ambient_drip";
    public static final String DIM_CRYSTAL_CHIME = "dim_crystal_chime";
    // Predators Pack A (12)
    public static final String PROWLER_IDLE = "prowler_idle";
    public static final String PROWLER_POUNCE = "prowler_pounce";
    public static final String PROWLER_HURT = "prowler_hurt";
    public static final String PROWLER_DEATH = "prowler_death";
    public static final String WEAVER_IDLE = "weaver_idle";
    public static final String WEAVER_SPIT = "weaver_spit";
    public static final String WEAVER_HURT = "weaver_hurt";
    public static final String WEAVER_DEATH = "weaver_death";
    public static final String SWOOPER_IDLE = "swooper_idle";
    public static final String SWOOPER_SWOOP = "swooper_swoop";
    public static final String SWOOPER_HURT = "swooper_hurt";
    public static final String SWOOPER_DEATH = "swooper_death";
    // Predators Pack B (12)
    public static final String JUGGERNAUT_IDLE = "juggernaut_idle";
    public static final String JUGGERNAUT_SLAM = "juggernaut_slam";
    public static final String JUGGERNAUT_HURT = "juggernaut_hurt";
    public static final String JUGGERNAUT_DEATH = "juggernaut_death";
    public static final String SENTINEL_IDLE = "sentinel_idle";
    public static final String SENTINEL_BEAM = "sentinel_beam";
    public static final String SENTINEL_HURT = "sentinel_hurt";
    public static final String SENTINEL_DEATH = "sentinel_death";
    public static final String HOUND_IDLE = "hound_idle";
    public static final String HOUND_BARK = "hound_bark";
    public static final String HOUND_HURT = "hound_hurt";
    public static final String HOUND_DEATH = "hound_death";
    // Upgraded Apparatus & Architecture (4)
    public static final String VACBED_PUMP = "vacbed_pump";
    public static final String TANK_DIVE_SPLASH = "tank_dive_splash";
    public static final String TANK_HUM = "tank_hum";
    public static final String GRATE_CLANK = "grate_clank";
    // Phase 5 Studio Soundscape Expansion (6)
    public static final String VALVE_WHEEL_TURN = "valve_wheel_turn";
    public static final String MONITOR_TERMINAL_HUM = "monitor_terminal_hum";
    public static final String SPECIMEN_JAR_PULSE = "specimen_jar_pulse";
    public static final String GOO_VENT_HISS = "goo_vent_hiss";
    public static final String CAVE_DEEP_RESONANCE = "cave_deep_resonance";
    public static final String CRYSTAL_CLUSTER_CHIME = "crystal_cluster_chime";
    // Track E (V3) Studio Audio Expansion (12)
    public static final String V3_AQUATIC_GLIDE_BUBBLE = "v3_aquatic_glide_bubble";
    public static final String V3_TENTACLE_WHIP_SLITHER = "v3_tentacle_whip_slither";
    public static final String V3_CAVE_LURKER_SCREECH = "v3_cave_lurker_screech";
    public static final String V3_SOVEREIGN_ROAR = "v3_sovereign_roar";
    public static final String V3_BROODMOTHER_ROAR = "v3_broodmother_roar";
    public static final String V3_WARDEN_ROAR = "v3_warden_roar";
    public static final String V3_HYDRA_ROAR = "v3_hydra_roar";
    public static final String V3_SOVEREIGN_PHASE_TRANSITION = "v3_sovereign_phase_transition";
    public static final String V3_BROODMOTHER_PHASE_TRANSITION = "v3_broodmother_phase_transition";
    public static final String V3_WARDEN_PHASE_TRANSITION = "v3_warden_phase_transition";
    public static final String V3_HYDRA_PHASE_TRANSITION = "v3_hydra_phase_transition";
    public static final String V3_BOSS_DEFEAT_FANFARE = "v3_boss_defeat_fanfare";
    // Wave v1.0.61 Track G/H Studio Audio Expansion (8)
    public static final String V3_WHIP_LASH = "v3_whip_lash";
    public static final String V3_CRYSTAL_SHATTER = "v3_crystal_shatter";
    public static final String V3_ARC_LANCE_BEAM = "v3_arc_lance_beam";
    public static final String V3_SERAPH_DASH = "v3_seraph_dash";
    public static final String V3_PEDESTAL_PLACE = "v3_pedestal_place";
    public static final String V3_THRONE_CHIME = "v3_throne_chime";
    public static final String V3_HOLO_HUM = "v3_holo_hum";
    public static final String V3_CORAL_CHIME = "v3_coral_chime";
    // Wave v1.0.62 Track K/L: 6 Living Wildlife SFX + 4 Looping Dimension Music Tracks
    public static final String V4_MOTH_FLUTTER = "v4_moth_flutter";
    public static final String V4_HUMMINGBIRD_CHIRP = "v4_hummingbird_chirp";
    public static final String V4_PUP_SQUEAK = "v4_pup_squeak";
    public static final String V4_BEETLE_CHITTER = "v4_beetle_chitter";
    public static final String V4_KOI_SPLASH = "v4_koi_splash";
    public static final String V4_WISP_CHIME = "v4_wisp_chime";
    public static final String MUSIC_VELVET_TWILIGHT = "music_velvet_twilight";
    public static final String MUSIC_ABYSSAL_DEPTHS = "music_abyssal_depths";
    public static final String MUSIC_OBSIDIAN_CITADEL = "music_obsidian_citadel";
    public static final String MUSIC_BOSS_SOVEREIGNS = "music_boss_sovereigns";
    // Wave v1.0.63: 8 Apex Bosses, Predators, Altar Ritual & Alchemy SFX
    public static final String V5_EMPRESS_ROAR = "v5_empress_roar";
    public static final String V5_EMPRESS_PHASE = "v5_empress_phase";
    public static final String V5_COLOSSUS_ROAR = "v5_colossus_roar";
    public static final String V5_COLOSSUS_SLAM = "v5_colossus_slam";
    public static final String V5_WYVERN_SCREECH = "v5_wyvern_screech";
    public static final String V5_ANGLER_SNAP = "v5_angler_snap";
    public static final String V5_ALTAR_RITUAL = "v5_altar_ritual";
    public static final String V5_ELIXIR_DRINK = "v5_elixir_drink";
    // Wave v1.0.64: 10 Centennial Boss 7/8 & V6 Creature Studio SFX
    public static final String V6_BEHEMOTH_ROAR = "v6_behemoth_roar";
    public static final String V6_BEHEMOTH_SONAR = "v6_behemoth_sonar";
    public static final String V6_BEHEMOTH_WHIRLPOOL = "v6_behemoth_whirlpool";
    public static final String V6_MATRIARCH_ROAR = "v6_matriarch_roar";
    public static final String V6_MATRIARCH_BEAM = "v6_matriarch_beam";
    public static final String V6_MATRIARCH_SPIKES = "v6_matriarch_spikes";
    public static final String V6_SEAHORSE_CHIME = "v6_seahorse_chime";
    public static final String V6_CENTIPEDE_SKITTER = "v6_centipede_skitter";
    public static final String V6_MIMIC_AMBUSH = "v6_mimic_ambush";
    public static final String V6_MANTIS_SLASH = "v6_mantis_slash";
    // Wave v1.0.65: 8 V7 Creature & Functional Machine Studio SFX
    public static final String V7_RIBBON_CALL = "v7_ribbon_call";
    public static final String V7_BEETLE_RUMBLE = "v7_beetle_rumble";
    public static final String V7_AXOLOTL_CHIRP = "v7_axolotl_chirp";
    public static final String V7_WEAVER_SNARE = "v7_weaver_snare";
    public static final String V7_MANTA_GLIDE = "v7_manta_glide";
    public static final String V7_WRAITH_CHIME = "v7_wraith_chime";
    public static final String V7_BEACON_HUM = "v7_beacon_hum";
    public static final String V7_CAULDRON_BREW = "v7_cauldron_brew";
    // Wave v1.0.66: 10 V8 Boss, Mount & Creature Studio SFX + 2 Looping Dimension Music OSTs (12)
    public static final String V8_ARCHON_ROAR = "v8_archon_roar";
    public static final String V8_ARCHON_VORTEX = "v8_archon_vortex";
    public static final String V8_HYDRA_ROAR = "v8_hydra_roar";
    public static final String V8_HYDRA_SURGE = "v8_hydra_surge";
    public static final String V8_STEED_NEIGH = "v8_steed_neigh";
    public static final String V8_MANTA_MOUNT_CALL = "v8_manta_mount_call";
    public static final String V8_FOX_CHIRP = "v8_fox_chirp";
    public static final String V8_OWL_HOOT = "v8_owl_hoot";
    public static final String V8_SERPENT_HISS = "v8_serpent_hiss";
    public static final String V8_JELLY_PULSE = "v8_jelly_pulse";
    public static final String MUSIC_CRYSTAL_CAVERNS = "music_crystal_caverns";
    public static final String MUSIC_ECLIPSE_PANTHEON = "music_eclipse_pantheon";
    // Wave v1.0.67: 6 V9 Deep-Cavern Creature & Celestial FX Studio SFX
    public static final String V9_GEODE_CRAB_CLACK = "v9_geode_crab_clack";
    public static final String V9_MAGMA_SALAMANDER_HISS = "v9_magma_salamander_hiss";
    public static final String V9_SPORE_DRIFTER_HUM = "v9_spore_drifter_hum";
    public static final String V9_GARGOYLE_SCREECH = "v9_gargoyle_screech";
    public static final String V9_SHOOTING_STAR_CHIME = "v9_shooting_star_chime";
    public static final String V9_GOO_RAIN_SPLASH = "v9_goo_rain_splash";

    // -------------------------------------------------------------------------
    // Auxiliary v2 IDs (Creative Tab, BlockEntities)
    // -------------------------------------------------------------------------
    public static final String CREATIVE_TAB_EXPANSION = "expansion";
    public static final String BE_LATEX_VACBED = "latex_vacbed_be";
    public static final String BE_LATEX_TANK = "latex_tank_be";
    public static final String BE_ST_ANDREWS_CROSS = "st_andrews_cross_be";
    public static final String BE_PET_BOWL = "pet_bowl_be";
    public static final String BE_LATEX_SHOWER = "latex_shower_be";
    public static final String BE_LEVIATHAN_ALTAR = "leviathan_altar_be";
    public static final String BE_RUBBER_CAGE = "rubber_cage_be";

    // -------------------------------------------------------------------------
    // Canonical grouped lists
    // -------------------------------------------------------------------------
    /** All 45 Phase-2 architectural, industrial lab, neon lighting, and timber expansion blocks. */
    public static final List<String> ARCH_EXPANSION_BLOCK_IDS = List.of(
            POLISHED_VULCANIZED_BASALT,
            VULCANIZED_BASALT_BRICKS,
            CRACKED_VULCANIZED_BASALT_BRICKS,
            CHISELED_VULCANIZED_BASALT,
            VULCANIZED_BASALT_PILLAR,
            VULCANIZED_BASALT_STAIRS,
            VULCANIZED_BASALT_SLAB,
            VULCANIZED_BASALT_WALL,
            POLISHED_CITADEL_SLATE,
            CITADEL_SLATE_TILES,
            CITADEL_SLATE_STAIRS,
            CITADEL_SLATE_SLAB,
            RIBBED_BLACK_LATEX_PANEL,
            RIBBED_WHITE_LATEX_PANEL,
            QUILTED_OBSIDIAN_LATEX,
            GLOSSY_LATEX_TILE,
            CRIMSON_LATEX_PANEL,
            AMETHYST_LATEX_PANEL,
            LATEX_TRIM_MOLDING,
            VULCANIZED_RUBBER_STAIRS,
            VULCANIZED_RUBBER_SLAB,
            RUBBER_BUMPER_BLOCK,
            REINFORCED_LATEX_GLASS_PANE,
            TINTED_CONTAINMENT_GLASS,
            INDUSTRIAL_VENT_BLOCK,
            HAZARD_STRIPED_CONCRETE,
            INDUSTRIAL_STEEL_STAIRS,
            INDUSTRIAL_STEEL_SLAB,
            INDUSTRIAL_STEEL_RAILING,
            PRESSURIZED_LATEX_PIPE,
            LATEX_VALVE_WHEEL,
            ROSE_NEON_TUBE,
            CYAN_NEON_TUBE,
            VIOLET_NEON_TUBE,
            CONTAINMENT_MONITOR_TERMINAL,
            LATEX_SPECIMEN_JAR,
            LATEX_TREE_PLANKS,
            LATEX_TREE_STAIRS,
            LATEX_TREE_SLAB,
            CHROME_LATEX_PLANKS,
            CHROME_LATEX_STAIRS,
            CHROME_LATEX_SLAB,
            CRIMSON_RESIN_PLANKS,
            CRIMSON_RESIN_STAIRS,
            CRIMSON_RESIN_SLAB
    );

    /** All 26 Phase-3 Latex Dimension natural geology, crystal, exotic flora, and sapling blocks. */
    public static final List<String> NATURE_EXPANSION_BLOCK_IDS = List.of(
            STRIATED_RUBBER_STRATA,
            MOSSY_VULCANIZED_COBBLE,
            RESIN_VEINED_SLATE,
            PEARLESCENT_LATEX_SHALE,
            CURED_RESIN_AMBER_BLOCK,
            AMETHYST_LATEX_GEODE_CORE,
            GOO_INFUSED_BASALT,
            CRACKED_GOO_VENT,
            DRIPPING_LATEX_STALACTITE,
            GLOSSY_PEBBLE_CLUSTER,
            CHROME_MINERAL_CLUSTER,
            CRIMSON_CRYSTAL_CLUSTER,
            GIANT_ROSE_MUSHROOM_STEM,
            GIANT_ROSE_MUSHROOM_CAP,
            VELVET_RUBBER_BLOSSOM,
            CHROME_ORCHID,
            LUMINOUS_GOO_BELL,
            SPIRAL_LATEX_VINE,
            RUBBER_CLOVER_CARPET,
            METALLIC_BRAMBLE,
            CRIMSON_SPORE_CAP,
            BIOLUMINESCENT_SHELF_FUNGUS,
            CHROME_LATEX_SAPLING,
            CRIMSON_RESIN_SAPLING,
            RUBBER_LILY_CLUSTER,
            LATEX_PITCHER_PLANT
    );

    /** All 29 Wave v1.0.61 Track G/H Pedestals, Gothic Decor, Lab Furniture & Aquatic Flora blocks. */
    public static final List<String> V61_EXPANSION_BLOCK_IDS = List.of(
            OBSIDIAN_RELIC_PEDESTAL,
            SOVEREIGN_CROWN_PEDESTAL,
            BROODMOTHER_HEART_PEDESTAL,
            ARCHITECT_CORE_PEDESTAL,
            SERAPH_HALO_PEDESTAL,
            ROSE_STAINED_GLASS_WINDOW,
            VIOLET_STAINED_GLASS_WINDOW,
            OBSIDIAN_GARGOYLE_STATUE,
            LATEX_CRYSTAL_CHANDELIER,
            CRIMSON_CRYSTAL_BRAZIER,
            AMETHYST_CRYSTAL_BRAZIER,
            CARVED_OBSIDIAN_ARCH_TRIM,
            GILDED_BASALT_CANDELABRA,
            BUBBLING_SPECIMEN_TUBE,
            LATEX_HOLO_PROJECTOR,
            INDUSTRIAL_PRESSURE_GAUGE,
            NEON_CONTAINMENT_SIGN,
            VELVET_LOUNGE_SOFA,
            OBSIDIAN_SOVEREIGN_THRONE,
            CHROME_LAB_DESK,
            GLOSSY_DISPLAY_PLINTH,
            GLOWING_LATEX_CORAL_FAN,
            BIOLUMINESCENT_SEA_ANEMONE,
            WEEPING_CRYSTAL_CURTAIN,
            FLOATING_LOTUS_LANTERN,
            ABYSSAL_KELP_FROND,
            PEARLESCENT_SHELL_CLUSTER,
            VOLCANIC_OBSIDIAN_VENT_CAP,
            LUMINOUS_AMBER_STALAGMITE
    );

    /** All 13 Wave v1.0.62 Track L Exploration Obelisk, Interactive Statues/Banners & Flora/Geology blocks. */
    public static final List<String> V62_EXPANSION_BLOCK_IDS = List.of(
            OBSIDIAN_RESONANCE_OBELISK,
            VELVET_BANNER_PILLAR,
            CHROME_EAGLE_BANNER,
            ABYSSAL_TENTACLE_FOUNTAIN,
            CRYSTAL_RESONANCE_BELL,
            IRIDESCENT_OBSIDIAN_PILLAR,
            CRACKED_ROSE_QUARTZ_BASALT,
            LUMINOUS_CRYSTAL_LANTERN_POST,
            VELVET_MOSS_CARPET,
            CRIMSON_HANGING_LANTERN_VINE,
            BIOLUMINESCENT_LILY_PAD,
            GLOWING_RESIN_GEODE_BUD,
            OBSIDIAN_CRYSTAL_STEP_STONE
    );

    /** All 13 Wave v1.0.63 Apex Boss Altar, Apex Pedestals & Grand Architectural blocks. */
    public static final List<String> V63_EXPANSION_BLOCK_IDS = List.of(
            SOVEREIGN_SUMMON_ALTAR,
            EMPRESS_DIADEM_PEDESTAL,
            COLOSSUS_HEART_PEDESTAL,
            GILDED_OBSIDIAN_BRICKS,
            GILDED_OBSIDIAN_PILLAR,
            CHISELED_SOVEREIGN_BASALT,
            ROSE_CRYSTAL_MOSAIC_TILE,
            CYAN_CIRCUIT_PANEL_BLOCK,
            GLOWING_GOO_GLASS_TANK_BLOCK,
            VELVET_CURTAIN_DRAPE,
            OBSIDIAN_BALUSTRADE_RAILING,
            SCULPTED_ROSE_URN,
            OBSIDIAN_BRAZIER_OBELISK
    );

    /** All 22 Wave v1.0.64 Centennial Sovereign Pedestal, Nature/Flora & Interactive Decor blocks. */
    public static final List<String> V64_EXPANSION_BLOCK_IDS = List.of(
            BEHEMOTH_FANG_PEDESTAL,
            MATRIARCH_CROWN_PEDESTAL,
            IRIDESCENT_OBSIDIAN_PILLAR_ROCK,
            CRACKED_AMETHYST_BASALT,
            MOSSY_RUBBER_SLATE,
            GLOWING_MYCELIUM_TURF,
            PEARLESCENT_RIVER_PEBBLES,
            WEEPING_ROSE_WILLOW_VINES,
            VELVET_ORCHID_CLUSTER,
            GIANT_CRYSTAL_ANEMONE,
            BIOLUMINESCENT_TALL_FERN,
            CRIMSON_RESIN_SAPLING_CLUSTER,
            ABYSSAL_TUBE_WORM_COLONY,
            LUMINOUS_JELLY_CAP_MUSHROOM,
            VELVET_CANOPY_BED,
            CHROME_JUKEBOX_CONSOLE,
            OBSIDIAN_FIREPLACE_HEARTH,
            CRYSTAL_PRISM_LAMP,
            LATEX_FOUNTAIN_BASIN,
            GILDED_BOOKSHELF_ARCHIVE,
            CHROME_OBSERVATION_MONITOR,
            HANGING_VELVET_DRAPE_ARCH
    );

    /** All 20 Wave v1.0.65 Primordial Pantheon Arch Family, Functional Machines & Exotic Tree blocks. */
    public static final List<String> V65_EXPANSION_BLOCK_IDS = List.of(
            GILDED_OBSIDIAN_STAIRS,
            GILDED_OBSIDIAN_SLAB,
            GILDED_OBSIDIAN_WALL,
            GILDED_OBSIDIAN_DOOR,
            GILDED_OBSIDIAN_TRAPDOOR,
            VELVET_OBSIDIAN_STAIRS,
            VELVET_OBSIDIAN_SLAB,
            AMETHYST_CRYSTAL_STAIRS,
            AMETHYST_CRYSTAL_SLAB,
            AMETHYST_CRYSTAL_WALL,
            CHROME_AIRLOCK_DOOR,
            BIOLUMINESCENT_HANGING_LANTERN,
            LATEX_RESONANCE_BEACON,
            AMETHYST_CRYSTAL_ANVIL,
            OBSIDIAN_PORTAL_WAYSTONE,
            VELVET_ALCHEMY_CAULDRON,
            AMETHYST_BARK_LOG,
            AMETHYST_CRYSTAL_LEAVES,
            GLOWING_BANYAN_ROOTS,
            HYDROTHERMAL_VENT_CHIMNEY
    );

    /** All 20 Wave v1.0.66 Grand Sovereign Apotheosis Pedestal, Decor & Nature/Flora blocks. */
    public static final List<String> V66_EXPANSION_BLOCK_IDS = List.of(
            ARCHON_HALO_PEDESTAL,
            HYDRA_CROWN_PEDESTAL,
            OBSIDIAN_PIPE_ORGAN,
            VELVET_ROYAL_RUG_CARPET,
            AMETHYST_CRYSTAL_GLOBE,
            CHROME_SPECIMEN_DISPLAY_CASE,
            GILDED_WALL_SCONCE,
            OBSIDIAN_ARCHED_WINDOW_FRAME,
            BIOLUMINESCENT_BONSAI_POT,
            VELVET_CUSHION_OTTOMAN,
            CHROME_CONTROL_CONSOLE_DESK,
            ROSE_QUARTZ_PEDESTAL_TABLE,
            VELVET_MOSSY_OBSIDIAN,
            ROSE_QUARTZ_VEINED_SLATE,
            AMETHYST_GEODE_BRICKS,
            GLOWING_SPORE_BLOSSOM_HANGING,
            ABYSSAL_SEA_FAN_TALL,
            CRYSTAL_REED_STALK,
            OBSIDIAN_CRYSTAL_CLUSTER_TALL,
            CRIMSON_VELVET_CAP_FUNGUS
    );

    /** All 10 Wave v1.0.67 Eternal Sovereign Masterpiece Grand Decorative, Lighting & Display blocks. */
    public static final List<String> V67_EXPANSION_BLOCK_IDS = List.of(
            OBSIDIAN_ROSE_CHANDELIER_GRAND,
            AMETHYST_STAINED_GLASS_PANE,
            ROSE_STAINED_GLASS_PANE,
            GILDED_OBSIDIAN_FENCE,
            GILDED_OBSIDIAN_FENCE_GATE,
            VELVET_CARPET_RUNNER,
            OBSIDIAN_TROPHY_DISPLAY_SHELF,
            BIOLUMINESCENT_FLOOR_GRATE,
            CHROME_HOLOGRAM_GLOBE,
            OBSIDIAN_INCENSE_CENSER
    );

    public static final List<String> BLOCK_IDS = Stream.of(
            List.of(
                    LATEX_VACBED,
                    LATEX_TANK_SMALL,
                    LATEX_TANK_MEDIUM,
                    LATEX_TANK_LARGE,
                    LATEX_TANK_GIANT,
                    ST_ANDREWS_CROSS,
                    PET_BOWL,
                    LATEX_SHOWER,
                    PADDED_CELL_WALL,
                    PADDED_CELL_FLOOR,
                    PADDED_CELL_DOOR,
                    LATEX_PRISON_BARS,
                    RUBBER_PRISON_BARS,
                    STEEL_PRISON_BARS,
                    REINFORCED_PRISON_WALL,
                    REINFORCED_PRISON_DOOR,
                    CONTAINMENT_GLASS,
                    INDUSTRIAL_STEEL_PILLAR,
                    INDUSTRIAL_CATWALK,
                    CAUTION_TRIM_BLOCK,
                    DRAIN_GRATE,
                    CELL_LIGHT_STRIP,
                    VULCANIZED_PORTAL_FRAME,
                    LATEX_PORTAL,
                    LEVIATHAN_ALTAR,
                    RUBBER_CAGE,
                    RUBBER_STAKE,
                    LATEX_TREE_LOG,
                    LATEX_TREE_LEAVES,
                    LATEX_TREE_SAPLING,
                    LATEX_TREE_FRUIT_BLOCK,
                    DIM_RUBBER_GRASS,
                    LATEX_BASIN_MUD,
                    VULCANIZED_COBBLE,
                    RUBBER_WASTE_ROCK,
                    CITADEL_SLATE_BLOCK,
                    GLOSSY_OBSIDIAN_TURF,
                    CRIMSON_RESIN_STONE,
                    VULCANIZED_BASALT,
                    METALLIC_RUBBER_SHALE,
                    GOO_REED,
                    LATEX_BULB_PLANT,
                    RUBBER_FERN,
                    BLACK_LATEX_MUSHROOM,
                    OBSIDIAN_LATEX_CRYSTAL,
                    CONTAINMENT_SPIRE_CAP,
                    CHROME_LATEX_LOG,
                    CHROME_LATEX_LEAVES,
                    CRIMSON_RESIN_LOG,
                    CRIMSON_RESIN_LEAVES,
                    RUBBER_BUSH,
                    GLOWING_RESIN_BUSH,
                    GIANT_LATEX_MUSHROOM_STEM,
                    GIANT_LATEX_MUSHROOM_CAP,
                    HANGING_GOO_TENDRIL,
                    METALLIC_FERN,
                    GLOSSY_TALL_GRASS,
                    RESIN_LOTUS,
                    ROSE_CRYSTAL_SPIRE,
                    RUBBER_BOULDER,
                    BLACK_LIQUID_LATEX_BLOCK,
                    WHITE_LIQUID_LATEX_BLOCK,
                    LIQUID_GOO_BLOCK
            ),
            ARCH_EXPANSION_BLOCK_IDS,
            NATURE_EXPANSION_BLOCK_IDS,
            V61_EXPANSION_BLOCK_IDS,
            V62_EXPANSION_BLOCK_IDS,
            V63_EXPANSION_BLOCK_IDS,
            V64_EXPANSION_BLOCK_IDS,
            V65_EXPANSION_BLOCK_IDS,
            V66_EXPANSION_BLOCK_IDS,
            V67_EXPANSION_BLOCK_IDS
    ).flatMap(List::stream).toList();

    /** Non-fluid, non-portal blocks that carry a placeable BlockItem in the unified Creative tab. */
    public static final List<String> PLACEABLE_BLOCK_ITEM_IDS = BLOCK_IDS.stream()
            .filter(id -> !id.equals(LATEX_PORTAL)
                    && !id.equals(BLACK_LIQUID_LATEX_BLOCK)
                    && !id.equals(WHITE_LIQUID_LATEX_BLOCK)
                    && !id.equals(LIQUID_GOO_BLOCK))
            .toList();

    public static final List<String> FLUID_IDS = List.of(
            BLACK_LIQUID_LATEX,
            BLACK_LIQUID_LATEX_FLOWING,
            WHITE_LIQUID_LATEX,
            WHITE_LIQUID_LATEX_FLOWING,
            LIQUID_GOO,
            LIQUID_GOO_FLOWING
    );

    public static final List<String> STANDALONE_ITEM_IDS = List.of(
            LATEX_CODEX,
            RUBBER_ROPE_LAUNCHER,
            CHAIN_BOLAS,
            LATEX_TREE_SEEDS,
            PROCESSED_LATEX_ORB,
            CULT_GOO_GLAIVE,
            BLACK_LIQUID_LATEX_BUCKET,
            WHITE_LIQUID_LATEX_BUCKET,
            LIQUID_GOO_BUCKET,
            SOVEREIGN_ABYSSAL_CROWN,
            BROODMOTHER_CRYSTAL_HEART,
            ARCHITECT_PRIME_CORE,
            CRIMSON_SERAPH_HALO,
            SOVEREIGN_ABYSSAL_WHIP,
            BROODMOTHER_CRYSTAL_FANG,
            ARCHITECT_ARC_LANCE,
            SERAPH_CRIMSON_GLAIVE,
            ABYSSAL_TIDE_AMULET,
            BROODMOTHER_CHITIN_SIGIL,
            ARCHITECT_KINETIC_CAPACITOR,
            SERAPH_RADIANT_SIGNET,
            ABYSSAL_STRUCTURE_COMPASS,
            RESONANCE_RETURN_SHARD,
            ABYSSAL_SOVEREIGN_IDOL,
            BROODMOTHER_EGG_CATALYST,
            ARCHITECT_OVERRIDE_KEY,
            SERAPH_CRIMSON_CHALICE,
            EMPRESS_OBSIDIAN_SEAL,
            COLOSSUS_VULCAN_CORE,
            EMPRESS_OBSIDIAN_DIADEM,
            COLOSSUS_VULCAN_HEART,
            SOVEREIGN_ABYSSAL_HELMET,
            SOVEREIGN_ABYSSAL_CHESTPLATE,
            SOVEREIGN_ABYSSAL_LEGGINGS,
            SOVEREIGN_ABYSSAL_BOOTS,
            ELIXIR_VELVET_SWIFTNESS,
            ELIXIR_ABYSSAL_DEPTHS,
            ELIXIR_OBSIDIAN_AEGIS,
            ELIXIR_SERAPH_LEVITATION,
            CANDIED_RESIN_AMBER,
            LUMINOUS_LOTUS_TEA,
            EMPRESS_OBSIDIAN_SCEPTER,
            COLOSSUS_VULCAN_HAMMER,
            EMPRESS_VELVET_VEIL_CHARM,
            COLOSSUS_MAGMA_CORE_CHARM,
            SOVEREIGN_ABYSSAL_PICKAXE,
            SOVEREIGN_ABYSSAL_AXE,
            SOVEREIGN_ABYSSAL_SHOVEL,
            SOVEREIGN_ABYSSAL_HOE,
            SOVEREIGN_CRYSTAL_BOW,
            BEHEMOTH_ABYSSAL_FANG,
            MATRIARCH_PRISMATIC_CROWN,
            BEHEMOTH_TRENCH_CONCH,
            MATRIARCH_PRISM_CORE,
            BEHEMOTH_ABYSSAL_TRIDENT,
            MATRIARCH_PRISMATIC_STAFF,
            BEHEMOTH_HADAL_GILL_CHARM,
            MATRIARCH_PRISM_FOCUS_CHARM,
            MUSIC_DISC_VELVET_TWILIGHT,
            MUSIC_DISC_ABYSSAL_DEPTHS,
            MUSIC_DISC_OBSIDIAN_CITADEL,
            MUSIC_DISC_BOSS_SOVEREIGNS,
            ARCHON_ECLIPSE_SCYTHE,
            HYDRA_VELVET_GLAIVE,
            ARCHON_ECLIPSE_CHARM,
            HYDRA_REGENERATION_CHARM,
            ARCHON_ECLIPSE_HALO,
            HYDRA_VELVET_CROWN,
            ARCHON_ECLIPSE_SEAL,
            HYDRA_ABYSS_CHALICE,
            VELVET_BRIDLE_WHISTLE,
            ABYSSAL_MANTA_LURE,
            MUSIC_DISC_CRYSTAL_CAVERNS,
            MUSIC_DISC_ECLIPSE_PANTHEON,
            GOO_SLIME_STALKER_SPAWN_EGG,
            LATEX_DRONE_SPAWN_EGG,
            LATEX_CULTIST_SPAWN_EGG,
            LATEX_LEVIATHAN_SPAWN_EGG,
            LATEX_PROWLER_SPAWN_EGG,
            RUBBER_WEAVER_SPAWN_EGG,
            GOO_SWOOPER_SPAWN_EGG,
            VULCANIZED_JUGGERNAUT_SPAWN_EGG,
            SPIRE_SENTINEL_SPAWN_EGG,
            ABYSSAL_GOO_HOUND_SPAWN_EGG,
            LATEX_MANTA_RAY_SPAWN_EGG,
            GOO_JELLYFISH_SPAWN_EGG,
            OBSIDIAN_EEL_SERPENT_SPAWN_EGG,
            PEARLESCENT_NAUTILUS_SPAWN_EGG,
            STALACTITE_LURKER_SPAWN_EGG,
            CRYSTAL_GOLEM_CRAWLER_SPAWN_EGG,
            CAVERN_SPORE_STALKER_SPAWN_EGG,
            BASALT_BURROWER_SPAWN_EGG,
            LATEX_TENDRIL_HORROR_SPAWN_EGG,
            VELVET_LASHER_POLYP_SPAWN_EGG,
            ABYSSAL_KRAKEN_SPAWN_SPAWN_EGG,
            ABYSSAL_TENTACLE_SOVEREIGN_SPAWN_EGG,
            CAVERN_BROOD_MOTHER_SPAWN_EGG,
            CHROME_ARCHITECT_WARDEN_SPAWN_EGG,
            CRIMSON_SERAPH_HYDRA_SPAWN_EGG,
            VELVET_GLOW_MOTH_SPAWN_EGG,
            CHROME_HUMMINGBIRD_SPAWN_EGG,
            RUBBER_SLIME_PUP_SPAWN_EGG,
            AMETHYST_CRYSTAL_BEETLE_SPAWN_EGG,
            LUMINOUS_KOI_SWIMMER_SPAWN_EGG,
            CAVERN_CRYSTAL_WISP_SPAWN_EGG,
            ABYSSAL_OBSIDIAN_EMPRESS_SPAWN_EGG,
            VULCANIZED_TITAN_COLOSSUS_SPAWN_EGG,
            ABYSSAL_ANGLER_LEVIATHAN_SPAWN_EGG,
            CORAL_MIMIC_CRAB_SPAWN_EGG,
            OBSIDIAN_SKY_WYVERN_SPAWN_EGG,
            AMETHYST_MIMIC_SENTINEL_SPAWN_EGG,
            ABYSSAL_TRENCH_BEHEMOTH_SPAWN_EGG,
            PRISMATIC_GEODE_MATRIARCH_SPAWN_EGG,
            ABYSSAL_SEAHORSE_DRAKE_SPAWN_EGG,
            OBSIDIAN_CAVE_CENTIPEDE_SPAWN_EGG,
            VELVET_TENTACLE_MIMIC_SPAWN_EGG,
            CRYSTAL_MANTIS_STALKER_SPAWN_EGG,
            ABYSSAL_RIBBON_LEVIATHAN_SPAWN_EGG,
            CAVERN_OBSIDIAN_BEETLE_TITAN_SPAWN_EGG,
            BIOLUMINESCENT_CAVE_AXOLOTL_SPAWN_EGG,
            CRIMSON_TENDRIL_WEAVER_SPAWN_EGG,
            VELVET_MANTA_GLIDER_SPAWN_EGG,
            PRISMATIC_CRYSTAL_WRAITH_SPAWN_EGG,
            OBSIDIAN_ECLIPSE_ARCHON_SPAWN_EGG,
            VELVET_ABYSS_HYDRA_QUEEN_SPAWN_EGG,
            OBSIDIAN_VELVET_STEED_SPAWN_EGG,
            ABYSSAL_MANTA_MOUNT_SPAWN_EGG,
            AMETHYST_CRYSTAL_FOX_SPAWN_EGG,
            OBSIDIAN_LANTERN_OWL_SPAWN_EGG,
            CRIMSON_CAVERN_SERPENT_SPAWN_EGG,
            PEARLESCENT_JELLY_LEVIATHAN_SPAWN_EGG,
            GEODE_CRYSTAL_CRAB_SPAWN_EGG,
            ABYSSAL_MAGMA_SALAMANDER_SPAWN_EGG,
            VELVET_SPORE_DRIFTER_SPAWN_EGG,
            OBSIDIAN_GARGOYLE_STALKER_SPAWN_EGG
    );

    public static final List<String> ENTITY_IDS = List.of(
            RUBBER_ROPE_PROJECTILE,
            CHAIN_BOLAS_PROJECTILE,
            RUBBER_STAKE_ENTITY,
            RUBBER_CAGE_ENTITY,
            GOO_SLIME_STALKER,
            LATEX_DRONE,
            LATEX_CULTIST,
            LATEX_LEVIATHAN,
            LATEX_PROWLER,
            RUBBER_WEAVER,
            GOO_SWOOPER,
            VULCANIZED_JUGGERNAUT,
            SPIRE_SENTINEL,
            ABYSSAL_GOO_HOUND,
            LATEX_MANTA_RAY,
            GOO_JELLYFISH,
            OBSIDIAN_EEL_SERPENT,
            PEARLESCENT_NAUTILUS,
            STALACTITE_LURKER,
            CRYSTAL_GOLEM_CRAWLER,
            CAVERN_SPORE_STALKER,
            BASALT_BURROWER,
            LATEX_TENDRIL_HORROR,
            VELVET_LASHER_POLYP,
            ABYSSAL_KRAKEN_SPAWN,
            ABYSSAL_TENTACLE_SOVEREIGN,
            CAVERN_BROOD_MOTHER,
            CHROME_ARCHITECT_WARDEN,
            CRIMSON_SERAPH_HYDRA,
            VELVET_GLOW_MOTH,
            CHROME_HUMMINGBIRD,
            RUBBER_SLIME_PUP,
            AMETHYST_CRYSTAL_BEETLE,
            LUMINOUS_KOI_SWIMMER,
            CAVERN_CRYSTAL_WISP,
            DECOR_SEAT,
            ABYSSAL_OBSIDIAN_EMPRESS,
            VULCANIZED_TITAN_COLOSSUS,
            ABYSSAL_ANGLER_LEVIATHAN,
            CORAL_MIMIC_CRAB,
            OBSIDIAN_SKY_WYVERN,
            AMETHYST_MIMIC_SENTINEL,
            ABYSSAL_TRENCH_BEHEMOTH,
            PRISMATIC_GEODE_MATRIARCH,
            ABYSSAL_SEAHORSE_DRAKE,
            OBSIDIAN_CAVE_CENTIPEDE,
            VELVET_TENTACLE_MIMIC,
            CRYSTAL_MANTIS_STALKER,
            ABYSSAL_RIBBON_LEVIATHAN,
            CAVERN_OBSIDIAN_BEETLE_TITAN,
            BIOLUMINESCENT_CAVE_AXOLOTL,
            CRIMSON_TENDRIL_WEAVER,
            VELVET_MANTA_GLIDER,
            PRISMATIC_CRYSTAL_WRAITH,
            OBSIDIAN_ECLIPSE_ARCHON,
            VELVET_ABYSS_HYDRA_QUEEN,
            OBSIDIAN_VELVET_STEED,
            ABYSSAL_MANTA_MOUNT,
            AMETHYST_CRYSTAL_FOX,
            OBSIDIAN_LANTERN_OWL,
            CRIMSON_CAVERN_SERPENT,
            PEARLESCENT_JELLY_LEVIATHAN,
            GEODE_CRYSTAL_CRAB,
            ABYSSAL_MAGMA_SALAMANDER,
            VELVET_SPORE_DRIFTER,
            OBSIDIAN_GARGOYLE_STALKER
    );

    public static final List<String> MOB_EFFECT_IDS = List.of(
            GOO_COATED_BLACK,
            GOO_COATED_WHITE,
            RUBBERSCREEN,
            RUBBER_BOUND,
            RUBBER_CAGED
    );

    public static final List<String> BIOME_IDS = List.of(
            VELVET_RUBBER_FOREST,
            LATEX_BASIN,
            RUBBER_WASTES,
            CRIMSON_RESIN_GROTTOS,
            METALLIC_CANOPY_GLADES,
            CONTAINMENT_CITADEL_GROUNDS,
            BIOLUMINESCENT_ABYSS_CANYON,
            OBSIDIAN_SPIRE_HIGHLANDS,
            AMETHYST_CRYSTAL_SAVANNA,
            PEARLESCENT_LATEX_MARSH,
            BIOLUMINESCENT_GEODE_CAVERNS,
            OBSIDIAN_MAGMA_ABYSS
    );

    public static final List<String> STRUCTURE_IDS = List.of(
            LATEX_PRISON_FORTRESS,
            LATEX_CULT_OUTPOST,
            LEVIATHAN_CITADEL,
            EXTRACTION_REFINERY_TOWER,
            RUINED_CONTAINMENT_LAB,
            RESIN_SANCTUARY_SHRINE,
            BIO_DOME_CONSERVATORY,
            CONDUIT_BRIDGE_OUTPOST,
            CHROME_BOTANICAL_ATRIUM,
            VULCANIZED_WATCHTOWER,
            SUBTERRANEAN_VULCANIZER_BUNKER,
            SUNKEN_RESIN_TEMPLE,
            CRIMSON_GROTTO_CATHEDRAL,
            ABANDONED_PIPELINE_PUMPSTATION,
            SKYBRIDGE_MONORAIL_RUIN,
            OBSIDIAN_OBELISK_MONOLITH,
            DEEP_CAVERN_EXTRACTION_VAULT,
            ABYSSAL_GOO_SANCTUM,
            CRYSTAL_RESONANCE_OBSERVATORY,
            COLLAPSED_GOO_AQUEDUCT,
            MEGA_SUNKEN_SOVEREIGN_BASILICA,
            MEGA_ABYSSAL_BROOD_HIVE,
            MEGA_PRIME_CONTAINMENT_NEXUS,
            MEGA_CRIMSON_SERAPH_SANCTUARY,
            MEGA_GRAND_LATEX_REFINERY_COMPLEX,
            MEGA_ABYSSAL_LABYRINTH_VAULT,
            VELVET_CANOPY_TREEHOUSE,
            CHROME_ARBOR_GAZEBO,
            RESIN_SAP_COLLECTOR_SHRINE,
            OVERGROWN_BOTANICAL_GREENHOUSE,
            MOSSY_LATEX_WAYSTONE_ARCH,
            SUNKEN_LATEX_LIGHTHOUSE,
            PEARLESCENT_STILT_OUTPOST,
            FLOODED_RESIN_LOCKGATE,
            FLOATING_GOO_RESEARCH_BARGE,
            BIOLUMINESCENT_TIDE_SHRINE,
            OBSIDIAN_SPIRE_BEACON_TOWER,
            AMETHYST_CRYSTAL_OBSERVATORY_DOME,
            VULCANIZED_SMELTER_FOUNDRY,
            SHATTERED_CITADEL_GATEHOUSE,
            CHROME_WIND_TURBINE_PYLON,
            RUBBER_WASTES_SUPPLY_BUNKER,
            CRIMSON_GROTTO_BELL_TOWER,
            ABYSS_CANYON_SUSPENSION_BRIDGE,
            GLOWING_RESIN_ALCHEMIST_HUT,
            ROSE_CRYSTAL_MONOLITH_CIRCLE,
            ABYSSAL_OVERLOOK_BALCONY,
            CAVE_SUBTERRANEAN_PUMP_ROOM,
            CAVE_CRYSTAL_GEODE_CHAPEL,
            CAVE_ABANDONED_DRILL_CAMP,
            CAVE_UNDERGROUND_RESIN_CISTERN,
            CAVE_OBSIDIAN_GUARDIAN_CRYPT,
            RUBBER_HARVESTER_HAMLET,
            CHROME_ALCHEMIST_GUILDHALL,
            OBSIDIAN_MONASTERY_CLOISTER,
            MARSH_LANTERN_PIER_VILLAGE,
            GRAND_OBSIDIAN_VIADUCT_BRIDGE,
            FLOATING_AMETHYST_OBELISK_SPIRE,
            SUNKEN_AMPHITHEATER_RUINS,
            VOLCANIC_GEYSER_COLISEUM,
            CAVE_SUNKEN_AQUEDUCT_CHAMBER,
            CAVE_BIOLUMINESCENT_ARBORETUM,
            CAVE_ANCIENT_RELIC_FORGE,
            CAVE_CRYSTALLINE_CATACOMB_HALL,
            VELVET_MOONLIGHT_PAGODA,
            CHROME_CLOCKWORK_BELLTOWER,
            CRIMSON_ROSE_BASILICA_RUIN,
            AMETHYST_ASTRAL_ORRERY,
            RUBBER_HYDRO_DAM_SPILLWAY,
            OBSIDIAN_RAIL_DEPOT_STATION,
            CITADEL_RESEARCH_OBSERVATORY,
            LATEX_FILTRATION_TOWER,
            SUNKEN_CORAL_ATLANTIS_ARCH,
            ABYSSAL_TRENCH_LISTENING_POST,
            CAVE_GLOWING_MUSHROOM_GROTTO,
            CAVE_SUBTERRANEAN_OBSIDIAN_PALACE,
            MEGA_OBSIDIAN_EMPRESS_PALACE,
            MEGA_VULCANIZED_TITAN_FOUNDRY,
            AMETHYST_SKY_SANCTUM,
            OBSIDIAN_WYVERN_ROOST,
            CRIMSON_ARCHWAY_VIADUCT,
            CHROME_MIRROR_PAVILION,
            ROSE_CRYSTAL_WIND_CHIME_TOWER,
            PEARLESCENT_LOTUS_MONASTERY,
            ABYSSAL_CANYON_WATCH_BRIDGE,
            CAVE_OBSIDIAN_EMPRESS_CRYPT,
            CAVE_MOLTEN_RESIN_CRUCIBLE,
            CAVE_LUMINOUS_CORAL_VAULT,
            MEGA_ABYSSAL_TRENCH_CATHEDRAL,
            MEGA_PRISMATIC_GEODE_NEXUS,
            VELVET_ROYAL_CONSERVATORY,
            OBSIDIAN_LIGHTHOUSE_BEACON,
            CHROME_AIRSHIP_DOCKYARD,
            CRIMSON_RESIN_AQUEDUCT,
            AMETHYST_CRYSTAL_AMPHITHEATER,
            CAVE_SUBTERRANEAN_FUNGUS_VILLAGE,
            CAVE_OBSIDIAN_CATACOMB_VAULT,
            ABYSSAL_CORAL_SHIPWRECK_TITAN,
            WASTES_VULCANIZED_DRILL_RIG,
            CITADEL_GRAND_OBSERVATORY_DOME,
            MEGA_VELVET_IMPERIAL_PALACE,
            OBSIDIAN_SKY_COLOSSUS_STATUE,
            CRIMSON_ALCHEMIST_GREENHOUSE,
            PEARLESCENT_FLOATING_MARKET,
            AMETHYST_BELL_TOWER_MONASTERY,
            RUBBER_WASTES_MONORAIL_VIADUCT,
            CAVE_SUBTERRANEAN_CRYSTAL_HARBOR,
            CAVE_MOLTEN_VULCAN_SMITHY,
            CAVE_BIOLUMINESCENT_LIBRARY,
            ABYSSAL_SUNKEN_AQUARIUM_DOME,
            ABYSSAL_LEVIATHAN_RIBCAGE_SHRINE,
            MARSH_WEEPING_WILLOW_PAGODA,
            MEGA_OBSIDIAN_ECLIPSE_CITADEL,
            MEGA_VELVET_ABYSS_SANCTUM,
            VELVET_OPERA_PAVILION,
            OBSIDIAN_ECLIPSE_BRIDGE_FORTRESS,
            AMETHYST_SKY_WIND_SPIRE,
            CRIMSON_RESIN_DISTILLERY_TOWER,
            CITADEL_HOVER_PAD_COMPLEX,
            CAVE_PRISMATIC_ORGAN_CATHEDRAL,
            CAVE_OBSIDIAN_ALCHEMY_LABORATORY,
            CAVE_SUBTERRANEAN_AQUEDUCT_NEXUS,
            ABYSSAL_SUNKEN_BELL_SANCTUARY,
            ABYSSAL_HYDROTHERMAL_RESEARCH_POD,
            MARSH_BIOLUMINESCENT_LANTERN_BRIDGE,
            MEGA_BIOLUMINESCENT_GEODE_BASILICA,
            MEGA_OBSIDIAN_SOVEREIGN_COLOSSEUM,
            CAVE_BIOLUMINESCENT_MUSHROOM_SANCTUM,
            CAVE_MAGMA_ABYSS_FORGE_BRIDGE,
            CAVE_OBSIDIAN_GEODE_VAULT,
            CAVE_SUBTERRANEAN_WATERFALL_SHRINE,
            CAVE_CRYSTAL_ORGAN_CLOISTER,
            CAVE_ABYSSAL_BATHHOUSE_OASIS,
            VELVET_ROYAL_STABLES_PAVILION,
            ABYSSAL_MANTA_HARBOR_PIER,
            OBSIDIAN_SKY_CITADEL_GATE,
            AMETHYST_CRYSTAL_BOTANICAL_DOME,
            CRIMSON_OBSIDIAN_BATHHOUSE,
            PEARLESCENT_GRAND_PAGODA_BRIDGE,
            CITADEL_PANTHEON_HALL_OF_HEROES
    );

    public static final List<String> WORLDGEN_IDS = Stream.of(
            List.of(LATEX_DIMENSION),
            BIOME_IDS,
            STRUCTURE_IDS
    ).flatMap(List::stream).toList();

    public static final List<String> SOUND_IDS = List.of(
            VACBED_HISS,
            VACBED_SEAL,
            TANK_SPLASH_BLACK,
            TANK_SPLASH_WHITE,
            ROPE_LAUNCH,
            ROPE_STAKE_PLANT,
            ROPE_SNAP,
            BOLAS_THROW,
            BOLAS_CAGE_SLAM,
            CROSS_LATCH,
            SHOWER_SPRAY,
            PET_BOWL_LAP,
            PORTAL_HUM,
            CULTIST_CHANT,
            LEVIATHAN_ROAR,
            LEVIATHAN_TENTACLE_SLAM,
            LATEX_TREE_FRUIT_POP,
            GOO_HEAL_PULSE,
            GOO_RAIN_WHISTLE,
            GOO_RAIN_SPLASH,
            DIM_AMBIENT_WIND,
            DIM_AMBIENT_DRIP,
            DIM_CRYSTAL_CHIME,
            PROWLER_IDLE,
            PROWLER_POUNCE,
            PROWLER_HURT,
            PROWLER_DEATH,
            WEAVER_IDLE,
            WEAVER_SPIT,
            WEAVER_HURT,
            WEAVER_DEATH,
            SWOOPER_IDLE,
            SWOOPER_SWOOP,
            SWOOPER_HURT,
            SWOOPER_DEATH,
            JUGGERNAUT_IDLE,
            JUGGERNAUT_SLAM,
            JUGGERNAUT_HURT,
            JUGGERNAUT_DEATH,
            SENTINEL_IDLE,
            SENTINEL_BEAM,
            SENTINEL_HURT,
            SENTINEL_DEATH,
            HOUND_IDLE,
            HOUND_BARK,
            HOUND_HURT,
            HOUND_DEATH,
            VACBED_PUMP,
            TANK_DIVE_SPLASH,
            TANK_HUM,
            GRATE_CLANK,
            VALVE_WHEEL_TURN,
            MONITOR_TERMINAL_HUM,
            SPECIMEN_JAR_PULSE,
            GOO_VENT_HISS,
            CAVE_DEEP_RESONANCE,
            CRYSTAL_CLUSTER_CHIME,
            V3_AQUATIC_GLIDE_BUBBLE,
            V3_TENTACLE_WHIP_SLITHER,
            V3_CAVE_LURKER_SCREECH,
            V3_SOVEREIGN_ROAR,
            V3_BROODMOTHER_ROAR,
            V3_WARDEN_ROAR,
            V3_HYDRA_ROAR,
            V3_SOVEREIGN_PHASE_TRANSITION,
            V3_BROODMOTHER_PHASE_TRANSITION,
            V3_WARDEN_PHASE_TRANSITION,
            V3_HYDRA_PHASE_TRANSITION,
            V3_BOSS_DEFEAT_FANFARE,
            V3_WHIP_LASH,
            V3_CRYSTAL_SHATTER,
            V3_ARC_LANCE_BEAM,
            V3_SERAPH_DASH,
            V3_PEDESTAL_PLACE,
            V3_THRONE_CHIME,
            V3_HOLO_HUM,
            V3_CORAL_CHIME,
            V4_MOTH_FLUTTER,
            V4_HUMMINGBIRD_CHIRP,
            V4_PUP_SQUEAK,
            V4_BEETLE_CHITTER,
            V4_KOI_SPLASH,
            V4_WISP_CHIME,
            MUSIC_VELVET_TWILIGHT,
            MUSIC_ABYSSAL_DEPTHS,
            MUSIC_OBSIDIAN_CITADEL,
            MUSIC_BOSS_SOVEREIGNS,
            V5_EMPRESS_ROAR,
            V5_EMPRESS_PHASE,
            V5_COLOSSUS_ROAR,
            V5_COLOSSUS_SLAM,
            V5_WYVERN_SCREECH,
            V5_ANGLER_SNAP,
            V5_ALTAR_RITUAL,
            V5_ELIXIR_DRINK,
            V6_BEHEMOTH_ROAR,
            V6_BEHEMOTH_SONAR,
            V6_BEHEMOTH_WHIRLPOOL,
            V6_MATRIARCH_ROAR,
            V6_MATRIARCH_BEAM,
            V6_MATRIARCH_SPIKES,
            V6_SEAHORSE_CHIME,
            V6_CENTIPEDE_SKITTER,
            V6_MIMIC_AMBUSH,
            V6_MANTIS_SLASH,
            V7_RIBBON_CALL,
            V7_BEETLE_RUMBLE,
            V7_AXOLOTL_CHIRP,
            V7_WEAVER_SNARE,
            V7_MANTA_GLIDE,
            V7_WRAITH_CHIME,
            V7_BEACON_HUM,
            V7_CAULDRON_BREW,
            V8_ARCHON_ROAR,
            V8_ARCHON_VORTEX,
            V8_HYDRA_ROAR,
            V8_HYDRA_SURGE,
            V8_STEED_NEIGH,
            V8_MANTA_MOUNT_CALL,
            V8_FOX_CHIRP,
            V8_OWL_HOOT,
            V8_SERPENT_HISS,
            V8_JELLY_PULSE,
            MUSIC_CRYSTAL_CAVERNS,
            MUSIC_ECLIPSE_PANTHEON,
            V9_GEODE_CRAB_CLACK,
            V9_MAGMA_SALAMANDER_HISS,
            V9_SPORE_DRIFTER_HUM,
            V9_GARGOYLE_SCREECH,
            V9_SHOOTING_STAR_CHIME,
            V9_GOO_RAIN_SPLASH
    );

    public static final List<String> ALL_V2_ITEM_IDS = Stream.concat(
            STANDALONE_ITEM_IDS.stream(),
            PLACEABLE_BLOCK_ITEM_IDS.stream()
    ).toList();

    public static final Set<String> ALL_V2_ITEM_ID_SET = Set.copyOf(ALL_V2_ITEM_IDS);

    public static final List<String> ALL_V2_CANONICAL_IDS = Stream.of(
            BLOCK_IDS,
            FLUID_IDS,
            STANDALONE_ITEM_IDS,
            ENTITY_IDS,
            MOB_EFFECT_IDS,
            WORLDGEN_IDS,
            SOUND_IDS
    ).flatMap(List::stream).toList();

    private static final Pattern VALID_PATH_PATTERN = Pattern.compile("^[a-z0-9_]+$");

    private ModIdsV2() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }

    public static String full(String path) {
        return MOD_ID + ":" + path;
    }

    public static boolean isValidPath(String path) {
        return path != null && VALID_PATH_PATTERN.matcher(path).matches();
    }

    public static boolean isV2ItemPath(String path) {
        return path != null && ALL_V2_ITEM_ID_SET.contains(path);
    }
}
