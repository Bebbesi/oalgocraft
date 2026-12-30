package com.latexcraft.v2;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Dedicated 2nd CreativeModeTab ({@code latexcraft:expansion}) for all LatexCraft v2.0 content.
 *
 * <p>Do NOT register directly from v1 {@code ModRegistries}; {@code w5-int-registries} wires
 * {@link #register(IEventBus)} into mod startup once all v2 feature modules land.
 */
public final class ModCreativeTabV2 {
    public static final DeferredRegister<CreativeModeTab> CREATIVE_TABS =
            DeferredRegister.create(Registries.CREATIVE_MODE_TAB, ModIdsV2.MOD_ID);

    /** Curated row order for all v2 items and placeable blocks. */
    public static final List<String> CURATED_V2_ITEM_ORDER = List.of(
            // Row 1: Guidebook, Apparatus & Cylindrical Tanks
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

            // Row 2: Tools, Restraints, Fluids & Progression
            ModIdsV2.RUBBER_ROPE_LAUNCHER,
            ModIdsV2.CHAIN_BOLAS,
            ModIdsV2.CULT_GOO_GLAIVE,
            ModIdsV2.BLACK_LIQUID_LATEX_BUCKET,
            ModIdsV2.WHITE_LIQUID_LATEX_BUCKET,
            ModIdsV2.LIQUID_GOO_BUCKET,
            ModIdsV2.LATEX_TREE_SEEDS,
            ModIdsV2.PROCESSED_LATEX_ORB,
            ModIdsV2.RUBBER_CAGE,
            ModIdsV2.RUBBER_STAKE,
            // Boss Trophies (4 Mega-Dungeon Relics), 4 Signature Boss Weapons & 5 Sculpted 3D Pedestals
            ModIdsV2.SOVEREIGN_ABYSSAL_CROWN,
            ModIdsV2.BROODMOTHER_CRYSTAL_HEART,
            ModIdsV2.ARCHITECT_PRIME_CORE,
            ModIdsV2.CRIMSON_SERAPH_HALO,
            ModIdsV2.EMPRESS_OBSIDIAN_DIADEM,
            ModIdsV2.COLOSSUS_VULCAN_HEART,
            ModIdsV2.BEHEMOTH_ABYSSAL_FANG,
            ModIdsV2.MATRIARCH_PRISMATIC_CROWN,
            ModIdsV2.ARCHON_ECLIPSE_HALO,
            ModIdsV2.HYDRA_VELVET_CROWN,
            ModIdsV2.SOVEREIGN_ABYSSAL_WHIP,
            ModIdsV2.BROODMOTHER_CRYSTAL_FANG,
            ModIdsV2.ARCHITECT_ARC_LANCE,
            ModIdsV2.SERAPH_CRIMSON_GLAIVE,
            ModIdsV2.EMPRESS_OBSIDIAN_SCEPTER,
            ModIdsV2.COLOSSUS_VULCAN_HAMMER,
            ModIdsV2.BEHEMOTH_ABYSSAL_TRIDENT,
            ModIdsV2.MATRIARCH_PRISMATIC_STAFF,
            ModIdsV2.ARCHON_ECLIPSE_SCYTHE,
            ModIdsV2.HYDRA_VELVET_GLAIVE,
            ModIdsV2.OBSIDIAN_RELIC_PEDESTAL,
            ModIdsV2.SOVEREIGN_CROWN_PEDESTAL,
            ModIdsV2.BROODMOTHER_HEART_PEDESTAL,
            ModIdsV2.ARCHITECT_CORE_PEDESTAL,
            ModIdsV2.SERAPH_HALO_PEDESTAL,
            ModIdsV2.EMPRESS_DIADEM_PEDESTAL,
            ModIdsV2.COLOSSUS_HEART_PEDESTAL,
            ModIdsV2.BEHEMOTH_FANG_PEDESTAL,
            ModIdsV2.MATRIARCH_CROWN_PEDESTAL,
            ModIdsV2.ARCHON_HALO_PEDESTAL,
            ModIdsV2.HYDRA_CROWN_PEDESTAL,
            // Boss Summon Altar (1) & 10 Boss Catalysts
            ModIdsV2.SOVEREIGN_SUMMON_ALTAR,
            ModIdsV2.ABYSSAL_SOVEREIGN_IDOL,
            ModIdsV2.BROODMOTHER_EGG_CATALYST,
            ModIdsV2.ARCHITECT_OVERRIDE_KEY,
            ModIdsV2.SERAPH_CRIMSON_CHALICE,
            ModIdsV2.EMPRESS_OBSIDIAN_SEAL,
            ModIdsV2.COLOSSUS_VULCAN_CORE,
            ModIdsV2.BEHEMOTH_TRENCH_CONCH,
            ModIdsV2.MATRIARCH_PRISM_CORE,
            ModIdsV2.ARCHON_ECLIPSE_SEAL,
            ModIdsV2.HYDRA_ABYSS_CHALICE,
            // Sovereign Abyssal Armor (4), Sovereign Tools & Bow (5) & Latex Alchemy Elixirs/Delicacies (6)
            ModIdsV2.SOVEREIGN_ABYSSAL_HELMET,
            ModIdsV2.SOVEREIGN_ABYSSAL_CHESTPLATE,
            ModIdsV2.SOVEREIGN_ABYSSAL_LEGGINGS,
            ModIdsV2.SOVEREIGN_ABYSSAL_BOOTS,
            ModIdsV2.SOVEREIGN_ABYSSAL_PICKAXE,
            ModIdsV2.SOVEREIGN_ABYSSAL_AXE,
            ModIdsV2.SOVEREIGN_ABYSSAL_SHOVEL,
            ModIdsV2.SOVEREIGN_ABYSSAL_HOE,
            ModIdsV2.SOVEREIGN_CRYSTAL_BOW,
            ModIdsV2.ELIXIR_VELVET_SWIFTNESS,
            ModIdsV2.ELIXIR_ABYSSAL_DEPTHS,
            ModIdsV2.ELIXIR_OBSIDIAN_AEGIS,
            ModIdsV2.ELIXIR_SERAPH_LEVITATION,
            ModIdsV2.CANDIED_RESIN_AMBER,
            ModIdsV2.LUMINOUS_LOTUS_TEA,
            // Boss Relic Charms (10), Playable Music Discs (6), Mount Summon Tools (2) & Exploration Tools (3)
            ModIdsV2.ABYSSAL_TIDE_AMULET,
            ModIdsV2.BROODMOTHER_CHITIN_SIGIL,
            ModIdsV2.ARCHITECT_KINETIC_CAPACITOR,
            ModIdsV2.SERAPH_RADIANT_SIGNET,
            ModIdsV2.EMPRESS_VELVET_VEIL_CHARM,
            ModIdsV2.COLOSSUS_MAGMA_CORE_CHARM,
            ModIdsV2.BEHEMOTH_HADAL_GILL_CHARM,
            ModIdsV2.MATRIARCH_PRISM_FOCUS_CHARM,
            ModIdsV2.ARCHON_ECLIPSE_CHARM,
            ModIdsV2.HYDRA_REGENERATION_CHARM,
            ModIdsV2.MUSIC_DISC_VELVET_TWILIGHT,
            ModIdsV2.MUSIC_DISC_ABYSSAL_DEPTHS,
            ModIdsV2.MUSIC_DISC_OBSIDIAN_CITADEL,
            ModIdsV2.MUSIC_DISC_BOSS_SOVEREIGNS,
            ModIdsV2.MUSIC_DISC_CRYSTAL_CAVERNS,
            ModIdsV2.MUSIC_DISC_ECLIPSE_PANTHEON,
            ModIdsV2.VELVET_BRIDLE_WHISTLE,
            ModIdsV2.ABYSSAL_MANTA_LURE,
            ModIdsV2.ABYSSAL_STRUCTURE_COMPASS,
            ModIdsV2.OBSIDIAN_RESONANCE_OBELISK,
            ModIdsV2.RESONANCE_RETURN_SHARD,
            // Wave v1.0.65 Functional Dimension Machines (4)
            ModIdsV2.LATEX_RESONANCE_BEACON,
            ModIdsV2.AMETHYST_CRYSTAL_ANVIL,
            ModIdsV2.OBSIDIAN_PORTAL_WAYSTONE,
            ModIdsV2.VELVET_ALCHEMY_CAULDRON,

            // Row 3: Containment & Prison Architecture
            ModIdsV2.PADDED_CELL_WALL,
            ModIdsV2.PADDED_CELL_FLOOR,
            ModIdsV2.PADDED_CELL_DOOR,
            ModIdsV2.LATEX_PRISON_BARS,
            ModIdsV2.RUBBER_PRISON_BARS,
            ModIdsV2.STEEL_PRISON_BARS,
            ModIdsV2.REINFORCED_PRISON_WALL,
            ModIdsV2.REINFORCED_PRISON_DOOR,
            ModIdsV2.CONTAINMENT_GLASS,

            // Row 4: Industrial & Portal Blocks
            ModIdsV2.INDUSTRIAL_STEEL_PILLAR,
            ModIdsV2.INDUSTRIAL_CATWALK,
            ModIdsV2.CAUTION_TRIM_BLOCK,
            ModIdsV2.DRAIN_GRATE,
            ModIdsV2.CELL_LIGHT_STRIP,
            ModIdsV2.VULCANIZED_PORTAL_FRAME,
            ModIdsV2.CONTAINMENT_SPIRE_CAP,
            ModIdsV2.OBSIDIAN_LATEX_CRYSTAL,

            // Row 5: Industrial Lab, Pipeline, Terminal & Neon Lighting (12)
            ModIdsV2.INDUSTRIAL_VENT_BLOCK,
            ModIdsV2.HAZARD_STRIPED_CONCRETE,
            ModIdsV2.INDUSTRIAL_STEEL_STAIRS,
            ModIdsV2.INDUSTRIAL_STEEL_SLAB,
            ModIdsV2.INDUSTRIAL_STEEL_RAILING,
            ModIdsV2.PRESSURIZED_LATEX_PIPE,
            ModIdsV2.LATEX_VALVE_WHEEL,
            ModIdsV2.ROSE_NEON_TUBE,
            ModIdsV2.CYAN_NEON_TUBE,
            ModIdsV2.VIOLET_NEON_TUBE,
            ModIdsV2.CONTAINMENT_MONITOR_TERMINAL,
            ModIdsV2.LATEX_SPECIMEN_JAR,

            // Row 6: Glossy Latex & Ribbed Rubber Architecture (12)
            ModIdsV2.RIBBED_BLACK_LATEX_PANEL,
            ModIdsV2.RIBBED_WHITE_LATEX_PANEL,
            ModIdsV2.QUILTED_OBSIDIAN_LATEX,
            ModIdsV2.GLOSSY_LATEX_TILE,
            ModIdsV2.CRIMSON_LATEX_PANEL,
            ModIdsV2.AMETHYST_LATEX_PANEL,
            ModIdsV2.LATEX_TRIM_MOLDING,
            ModIdsV2.VULCANIZED_RUBBER_STAIRS,
            ModIdsV2.VULCANIZED_RUBBER_SLAB,
            ModIdsV2.RUBBER_BUMPER_BLOCK,
            ModIdsV2.REINFORCED_LATEX_GLASS_PANE,
            ModIdsV2.TINTED_CONTAINMENT_GLASS,

            // Row 7: Basalt & Citadel Masonry (12)
            ModIdsV2.POLISHED_VULCANIZED_BASALT,
            ModIdsV2.VULCANIZED_BASALT_BRICKS,
            ModIdsV2.CRACKED_VULCANIZED_BASALT_BRICKS,
            ModIdsV2.CHISELED_VULCANIZED_BASALT,
            ModIdsV2.VULCANIZED_BASALT_PILLAR,
            ModIdsV2.VULCANIZED_BASALT_STAIRS,
            ModIdsV2.VULCANIZED_BASALT_SLAB,
            ModIdsV2.VULCANIZED_BASALT_WALL,
            ModIdsV2.POLISHED_CITADEL_SLATE,
            ModIdsV2.CITADEL_SLATE_TILES,
            ModIdsV2.CITADEL_SLATE_STAIRS,
            ModIdsV2.CITADEL_SLATE_SLAB,

            // Row 8: Latex Timber & Woodwork Sets (9)
            ModIdsV2.LATEX_TREE_PLANKS,
            ModIdsV2.LATEX_TREE_STAIRS,
            ModIdsV2.LATEX_TREE_SLAB,
            ModIdsV2.CHROME_LATEX_PLANKS,
            ModIdsV2.CHROME_LATEX_STAIRS,
            ModIdsV2.CHROME_LATEX_SLAB,
            ModIdsV2.CRIMSON_RESIN_PLANKS,
            ModIdsV2.CRIMSON_RESIN_STAIRS,
            ModIdsV2.CRIMSON_RESIN_SLAB,

            // Row 8B: Wave v1.0.61 Gothic Cathedral 3D Decor (8) & Lab / Lounge 3D Furniture (8)
            ModIdsV2.ROSE_STAINED_GLASS_WINDOW,
            ModIdsV2.VIOLET_STAINED_GLASS_WINDOW,
            ModIdsV2.OBSIDIAN_GARGOYLE_STATUE,
            ModIdsV2.LATEX_CRYSTAL_CHANDELIER,
            ModIdsV2.CRIMSON_CRYSTAL_BRAZIER,
            ModIdsV2.AMETHYST_CRYSTAL_BRAZIER,
            ModIdsV2.CARVED_OBSIDIAN_ARCH_TRIM,
            ModIdsV2.GILDED_BASALT_CANDELABRA,
            ModIdsV2.BUBBLING_SPECIMEN_TUBE,
            ModIdsV2.LATEX_HOLO_PROJECTOR,
            ModIdsV2.INDUSTRIAL_PRESSURE_GAUGE,
            ModIdsV2.NEON_CONTAINMENT_SIGN,
            ModIdsV2.VELVET_LOUNGE_SOFA,
            ModIdsV2.OBSIDIAN_SOVEREIGN_THRONE,
            ModIdsV2.CHROME_LAB_DESK,
            ModIdsV2.GLOSSY_DISPLAY_PLINTH,
            // Wave v1.0.62 Interactive Statues & Banners (4)
            ModIdsV2.VELVET_BANNER_PILLAR,
            ModIdsV2.CHROME_EAGLE_BANNER,
            ModIdsV2.ABYSSAL_TENTACLE_FOUNTAIN,
            ModIdsV2.CRYSTAL_RESONANCE_BELL,
            // Wave v1.0.63 Grand Architectural Blocks (10)
            ModIdsV2.GILDED_OBSIDIAN_BRICKS,
            ModIdsV2.GILDED_OBSIDIAN_PILLAR,
            ModIdsV2.CHISELED_SOVEREIGN_BASALT,
            ModIdsV2.ROSE_CRYSTAL_MOSAIC_TILE,
            ModIdsV2.CYAN_CIRCUIT_PANEL_BLOCK,
            ModIdsV2.GLOWING_GOO_GLASS_TANK_BLOCK,
            ModIdsV2.VELVET_CURTAIN_DRAPE,
            ModIdsV2.OBSIDIAN_BALUSTRADE_RAILING,
            ModIdsV2.SCULPTED_ROSE_URN,
            ModIdsV2.OBSIDIAN_BRAZIER_OBELISK,
            // Wave v1.0.64 Interactive Luxury, Lab & Gothic 3D Decor Blocks (8)
            ModIdsV2.VELVET_CANOPY_BED,
            ModIdsV2.CHROME_JUKEBOX_CONSOLE,
            ModIdsV2.OBSIDIAN_FIREPLACE_HEARTH,
            ModIdsV2.CRYSTAL_PRISM_LAMP,
            ModIdsV2.LATEX_FOUNTAIN_BASIN,
            ModIdsV2.GILDED_BOOKSHELF_ARCHIVE,
            ModIdsV2.CHROME_OBSERVATION_MONITOR,
            ModIdsV2.HANGING_VELVET_DRAPE_ARCH,
            // Wave v1.0.65 Matching Architectural Family Pieces (12)
            ModIdsV2.GILDED_OBSIDIAN_STAIRS,
            ModIdsV2.GILDED_OBSIDIAN_SLAB,
            ModIdsV2.GILDED_OBSIDIAN_WALL,
            ModIdsV2.GILDED_OBSIDIAN_DOOR,
            ModIdsV2.GILDED_OBSIDIAN_TRAPDOOR,
            ModIdsV2.VELVET_OBSIDIAN_STAIRS,
            ModIdsV2.VELVET_OBSIDIAN_SLAB,
            ModIdsV2.AMETHYST_CRYSTAL_STAIRS,
            ModIdsV2.AMETHYST_CRYSTAL_SLAB,
            ModIdsV2.AMETHYST_CRYSTAL_WALL,
            ModIdsV2.CHROME_AIRLOCK_DOOR,
            ModIdsV2.BIOLUMINESCENT_HANGING_LANTERN,
            // Wave v1.0.66 Luxury, Cathedral & Lab 3D Decor Blocks (10)
            ModIdsV2.OBSIDIAN_PIPE_ORGAN,
            ModIdsV2.VELVET_ROYAL_RUG_CARPET,
            ModIdsV2.AMETHYST_CRYSTAL_GLOBE,
            ModIdsV2.CHROME_SPECIMEN_DISPLAY_CASE,
            ModIdsV2.GILDED_WALL_SCONCE,
            ModIdsV2.OBSIDIAN_ARCHED_WINDOW_FRAME,
            ModIdsV2.BIOLUMINESCENT_BONSAI_POT,
            ModIdsV2.VELVET_CUSHION_OTTOMAN,
            ModIdsV2.CHROME_CONTROL_CONSOLE_DESK,
            ModIdsV2.ROSE_QUARTZ_PEDESTAL_TABLE,
            // Wave v1.0.67 Eternal Sovereign Grand Decorative, Lighting & Display Blocks (10)
            ModIdsV2.OBSIDIAN_ROSE_CHANDELIER_GRAND,
            ModIdsV2.AMETHYST_STAINED_GLASS_PANE,
            ModIdsV2.ROSE_STAINED_GLASS_PANE,
            ModIdsV2.GILDED_OBSIDIAN_FENCE,
            ModIdsV2.GILDED_OBSIDIAN_FENCE_GATE,
            ModIdsV2.VELVET_CARPET_RUNNER,
            ModIdsV2.OBSIDIAN_TROPHY_DISPLAY_SHELF,
            ModIdsV2.BIOLUMINESCENT_FLOOR_GRATE,
            ModIdsV2.CHROME_HOLOGRAM_GLOBE,
            ModIdsV2.OBSIDIAN_INCENSE_CENSER,

            // Row 9: Latex Tree, Giant Trees & Dimension Terrain
            ModIdsV2.LATEX_TREE_LOG,
            ModIdsV2.LATEX_TREE_LEAVES,
            ModIdsV2.LATEX_TREE_SAPLING,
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
            ModIdsV2.CRIMSON_RESIN_STONE,
            ModIdsV2.VULCANIZED_BASALT,
            ModIdsV2.METALLIC_RUBBER_SHALE,
            ModIdsV2.CITADEL_SLATE_BLOCK,

            // Row 10: Surreal Dimension Flora, Mushrooms, Vines, Crystals & Rocks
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
            ModIdsV2.ROSE_CRYSTAL_SPIRE,
            ModIdsV2.RUBBER_BOULDER,

            // Row 11: Phase 3 Geology, Rocks, Geodes & Crystals (12)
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
            ModIdsV2.CRIMSON_CRYSTAL_CLUSTER,

            // Row 12: Phase 3 Exotic Flora, Bioluminescent Plants, Saplings & Giant Rose Mushroom (14)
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
            ModIdsV2.CHROME_LATEX_SAPLING,
            ModIdsV2.CRIMSON_RESIN_SAPLING,
            ModIdsV2.RUBBER_LILY_CLUSTER,
            ModIdsV2.LATEX_PITCHER_PLANT,

            // Row 12B: Wave v1.0.61 Aquatic & Exotic Dimension Flora / Geology (8)
            ModIdsV2.GLOWING_LATEX_CORAL_FAN,
            ModIdsV2.BIOLUMINESCENT_SEA_ANEMONE,
            ModIdsV2.WEEPING_CRYSTAL_CURTAIN,
            ModIdsV2.FLOATING_LOTUS_LANTERN,
            ModIdsV2.ABYSSAL_KELP_FROND,
            ModIdsV2.PEARLESCENT_SHELL_CLUSTER,
            ModIdsV2.VOLCANIC_OBSIDIAN_VENT_CAP,
            ModIdsV2.LUMINOUS_AMBER_STALAGMITE,
            // Wave v1.0.62 Living Dimension Flora & Geology (8)
            ModIdsV2.IRIDESCENT_OBSIDIAN_PILLAR,
            ModIdsV2.CRACKED_ROSE_QUARTZ_BASALT,
            ModIdsV2.LUMINOUS_CRYSTAL_LANTERN_POST,
            ModIdsV2.VELVET_MOSS_CARPET,
            ModIdsV2.CRIMSON_HANGING_LANTERN_VINE,
            ModIdsV2.BIOLUMINESCENT_LILY_PAD,
            ModIdsV2.GLOWING_RESIN_GEODE_BUD,
            ModIdsV2.OBSIDIAN_CRYSTAL_STEP_STONE,
            // Wave v1.0.64 Centennial Nature, Flora & Geology Blocks (12)
            ModIdsV2.IRIDESCENT_OBSIDIAN_PILLAR_ROCK,
            ModIdsV2.CRACKED_AMETHYST_BASALT,
            ModIdsV2.MOSSY_RUBBER_SLATE,
            ModIdsV2.GLOWING_MYCELIUM_TURF,
            ModIdsV2.PEARLESCENT_RIVER_PEBBLES,
            ModIdsV2.WEEPING_ROSE_WILLOW_VINES,
            ModIdsV2.VELVET_ORCHID_CLUSTER,
            ModIdsV2.GIANT_CRYSTAL_ANEMONE,
            ModIdsV2.BIOLUMINESCENT_TALL_FERN,
            ModIdsV2.CRIMSON_RESIN_SAPLING_CLUSTER,
            ModIdsV2.ABYSSAL_TUBE_WORM_COLONY,
            ModIdsV2.LUMINOUS_JELLY_CAP_MUSHROOM,
            // Wave v1.0.65 Exotic Tree & Reef Blocks (4)
            ModIdsV2.AMETHYST_BARK_LOG,
            ModIdsV2.AMETHYST_CRYSTAL_LEAVES,
            ModIdsV2.GLOWING_BANYAN_ROOTS,
            ModIdsV2.HYDROTHERMAL_VENT_CHIMNEY,
            // Wave v1.0.66 Natural Flora, Crystal & Geology Blocks (8)
            ModIdsV2.VELVET_MOSSY_OBSIDIAN,
            ModIdsV2.ROSE_QUARTZ_VEINED_SLATE,
            ModIdsV2.AMETHYST_GEODE_BRICKS,
            ModIdsV2.GLOWING_SPORE_BLOSSOM_HANGING,
            ModIdsV2.ABYSSAL_SEA_FAN_TALL,
            ModIdsV2.CRYSTAL_REED_STALK,
            ModIdsV2.OBSIDIAN_CRYSTAL_CLUSTER_TALL,
            ModIdsV2.CRIMSON_VELVET_CAP_FUNGUS,

            // Row 13: Spawn Eggs (61 Dimension Mobs, Mounts & Bosses — grouped cleanly at bottom)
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

    public static final DeferredHolder<CreativeModeTab, CreativeModeTab> EXPANSION_TAB =
            CREATIVE_TABS.register(
                    ModIdsV2.CREATIVE_TAB_EXPANSION,
                    () -> CreativeModeTab.builder()
                            .title(Component.translatable(
                                    "itemGroup." + ModIdsV2.MOD_ID + "." + ModIdsV2.CREATIVE_TAB_EXPANSION))
                            .icon(ModCreativeTabV2::resolveIcon)
                            .displayItems(ModCreativeTabV2::populateDisplayItems)
                            .build()
            );

    private ModCreativeTabV2() {}

    /**
     * Pure-Java ordering resolver for JUnit and display population: emits curated v2 paths first,
     * then appends any remaining v2 paths with zero duplicates.
     */
    public static List<String> resolveOrderedV2ItemPaths(Collection<String> availablePaths) {
        if (availablePaths == null || availablePaths.isEmpty()) {
            return List.of();
        }
        Set<String> available = new LinkedHashSet<>(availablePaths);
        List<String> ordered = new ArrayList<>(available.size());
        Set<String> emitted = new HashSet<>(available.size());

        for (String curated : CURATED_V2_ITEM_ORDER) {
            if (available.contains(curated) && emitted.add(curated)) {
                ordered.add(curated);
            }
        }
        for (String fallback : available) {
            if (fallback != null && emitted.add(fallback)) {
                ordered.add(fallback);
            }
        }
        return List.copyOf(ordered);
    }

    private static void populateDisplayItems(
            CreativeModeTab.ItemDisplayParameters parameters,
            CreativeModeTab.Output output
    ) {
        // Intentionally empty: all 168 v2/v3 items/blocks (including The Latex Codex & Boss Trophies)
        // are unified directly into ModCreativeTab.MAIN_TAB ("LatexCraft") so players see all 218
        // v1 + v2 + v3 items in one tab without hunting for a second Expansion tab. Keeping EXPANSION_TAB
        // registered preserves 100% registry parity while vanilla CreativeModeTab.shouldDisplay() hides it.
    }

    private static ItemStack resolveIcon() {
        Item icon = BuiltInRegistries.ITEM.getOptional(ModIdsV2.id(ModIdsV2.LATEX_VACBED))
                .or(() -> BuiltInRegistries.ITEM.getOptional(ModIdsV2.id(ModIdsV2.PROCESSED_LATEX_ORB)))
                .orElse(Items.SLIME_BALL);
        return new ItemStack(icon);
    }

    /** Attaches the v2 creative tab register to the mod event bus (wired by w5-int-registries). */
    public static void register(IEventBus modEventBus) {
        CREATIVE_TABS.register(modEventBus);
    }

    /** Ensures static tab registration executes during mod init. */
    public static void init() {}
}
