package com.latexcraft.v2;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry paths and grouped collections for LatexCraft v2.0.
 *
 * <p>Kept strictly separate from v1 {@link ModIds} (62 canonical IDs) and free of static Minecraft
 * registry initialization so pure-Java JUnit tests can validate all v2 paths directly.
 */
public final class ModIdsV2 {
    public static final String MOD_ID = ModIds.MOD_ID;

    // -------------------------------------------------------------------------
    // Blocks (45)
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

    // Latex Tree & Dimension terrain / flora (15)
    public static final String LATEX_TREE_LOG = "latex_tree_log";
    public static final String LATEX_TREE_LEAVES = "latex_tree_leaves";
    public static final String LATEX_TREE_SAPLING = "latex_tree_sapling";
    public static final String LATEX_TREE_FRUIT_BLOCK = "latex_tree_fruit_block";
    public static final String DIM_RUBBER_GRASS = "dim_rubber_grass";
    public static final String LATEX_BASIN_MUD = "latex_basin_mud";
    public static final String VULCANIZED_COBBLE = "vulcanized_cobble";
    public static final String RUBBER_WASTE_ROCK = "rubber_waste_rock";
    public static final String CITADEL_SLATE_BLOCK = "citadel_slate_block";
    public static final String GOO_REED = "goo_reed";
    public static final String LATEX_BULB_PLANT = "latex_bulb_plant";
    public static final String RUBBER_FERN = "rubber_fern";
    public static final String BLACK_LATEX_MUSHROOM = "black_latex_mushroom";
    public static final String OBSIDIAN_LATEX_CRYSTAL = "obsidian_latex_crystal";
    public static final String CONTAINMENT_SPIRE_CAP = "containment_spire_cap";

    // Fluid source blocks (3)
    public static final String BLACK_LIQUID_LATEX_BLOCK = "black_liquid_latex_block";
    public static final String WHITE_LIQUID_LATEX_BLOCK = "white_liquid_latex_block";
    public static final String LIQUID_GOO_BLOCK = "liquid_goo_block";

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
    // Standalone Items (13)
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

    // -------------------------------------------------------------------------
    // Entities (8)
    // -------------------------------------------------------------------------
    public static final String RUBBER_ROPE_PROJECTILE = "rubber_rope_projectile";
    public static final String CHAIN_BOLAS_PROJECTILE = "chain_bolas_projectile";
    public static final String RUBBER_STAKE_ENTITY = "rubber_stake_entity";
    public static final String RUBBER_CAGE_ENTITY = "rubber_cage_entity";
    public static final String GOO_SLIME_STALKER = "goo_slime_stalker";
    public static final String LATEX_DRONE = "latex_drone";
    public static final String LATEX_CULTIST = "latex_cultist";
    public static final String LATEX_LEVIATHAN = "latex_leviathan";

    // -------------------------------------------------------------------------
    // MobEffects (5)
    // -------------------------------------------------------------------------
    public static final String GOO_COATED_BLACK = "goo_coated_black";
    public static final String GOO_COATED_WHITE = "goo_coated_white";
    public static final String RUBBERSCREEN = "rubberscreen";
    public static final String RUBBER_BOUND = "rubber_bound";
    public static final String RUBBER_CAGED = "rubber_caged";

    // -------------------------------------------------------------------------
    // Dimension, Biomes & Structures (7)
    // -------------------------------------------------------------------------
    public static final String LATEX_DIMENSION = "latex_dimension";
    public static final String LATEX_BASIN = "latex_basin";
    public static final String RUBBER_WASTES = "rubber_wastes";
    public static final String CONTAINMENT_CITADEL_GROUNDS = "containment_citadel_grounds";
    public static final String LATEX_PRISON_FORTRESS = "latex_prison_fortress";
    public static final String LATEX_CULT_OUTPOST = "latex_cult_outpost";
    public static final String LEVIATHAN_CITADEL = "leviathan_citadel";

    // -------------------------------------------------------------------------
    // Sounds (18)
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
    public static final List<String> BLOCK_IDS = List.of(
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
            GOO_REED,
            LATEX_BULB_PLANT,
            RUBBER_FERN,
            BLACK_LATEX_MUSHROOM,
            OBSIDIAN_LATEX_CRYSTAL,
            CONTAINMENT_SPIRE_CAP,
            BLACK_LIQUID_LATEX_BLOCK,
            WHITE_LIQUID_LATEX_BLOCK,
            LIQUID_GOO_BLOCK
    );

    /** Non-fluid, non-portal blocks that carry a placeable BlockItem in the v2 creative tab. */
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
            GOO_SLIME_STALKER_SPAWN_EGG,
            LATEX_DRONE_SPAWN_EGG,
            LATEX_CULTIST_SPAWN_EGG,
            LATEX_LEVIATHAN_SPAWN_EGG
    );

    public static final List<String> ENTITY_IDS = List.of(
            RUBBER_ROPE_PROJECTILE,
            CHAIN_BOLAS_PROJECTILE,
            RUBBER_STAKE_ENTITY,
            RUBBER_CAGE_ENTITY,
            GOO_SLIME_STALKER,
            LATEX_DRONE,
            LATEX_CULTIST,
            LATEX_LEVIATHAN
    );

    public static final List<String> MOB_EFFECT_IDS = List.of(
            GOO_COATED_BLACK,
            GOO_COATED_WHITE,
            RUBBERSCREEN,
            RUBBER_BOUND,
            RUBBER_CAGED
    );

    public static final List<String> WORLDGEN_IDS = List.of(
            LATEX_DIMENSION,
            LATEX_BASIN,
            RUBBER_WASTES,
            CONTAINMENT_CITADEL_GROUNDS,
            LATEX_PRISON_FORTRESS,
            LATEX_CULT_OUTPOST,
            LEVIATHAN_CITADEL
    );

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
            GOO_HEAL_PULSE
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
