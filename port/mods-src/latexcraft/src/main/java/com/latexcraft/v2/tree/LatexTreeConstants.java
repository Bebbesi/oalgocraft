package com.latexcraft.v2.tree;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModIdsV2;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Shared constants and lightweight blockstate hooks for the unique Latex Tree system.
 *
 * <p>Exposes {@link #TAP_YIELD_MULTIPLIER} ({@code 30}) and {@link #getTapYieldMultiplier(BlockState)}
 * for the surgical 1-line hook in {@code LatexTapBlockEntity.java}.
 */
public final class LatexTreeConstants {
    /** Tapping {@code latexcraft:latex_tree_log} yields 30x liquid latex compared to normal logs. */
    public static final int TAP_YIELD_MULTIPLIER = LatexV2Contracts.LATEX_TREE_TAP_MULTIPLIER;

    /** Default liquid latex yield multiplier for non-Latex-Tree logs. */
    public static final int NORMAL_TAP_YIELD_MULTIPLIER = 1;

    /** Ticks standing beneath a Latex Tree canopy before the restorative aura engages (~4s). */
    public static final int CANOPY_AURA_REQUIRED_TICKS = 80;

    /** Server tick cadence for canopy detection to keep per-tick world scans lightweight. */
    public static final int CANOPY_AURA_SCAN_INTERVAL_TICKS = 10;

    /** Interval (ticks) between restorative heal/feed/coating pulses while aura is active (2s). */
    public static final int CANOPY_AURA_PULSE_INTERVAL_TICKS = 40;

    /** Vertical scan bounds above the player's feet to detect overhead {@code latex_tree_leaves}. */
    public static final int CANOPY_OVERHEAD_MIN_Y = 2;
    public static final int CANOPY_OVERHEAD_MAX_Y = 12;

    /** Horizontal and vertical search radii around the player for a nearby {@code latex_tree_log}. */
    public static final int CANOPY_LOG_SEARCH_RADIUS_XZ = 5;
    public static final int CANOPY_LOG_SEARCH_RADIUS_Y = 6;

    /** Restorative aura pulse output: HP healed, hunger points restored, saturation modifier. */
    public static final float CANOPY_HEAL_AMOUNT = 2.0f;
    public static final int CANOPY_FOOD_RESTORE = 3;
    public static final float CANOPY_SATURATION_RESTORE = 0.6f;

    /** Duration (ticks) of {@code goo_coated_black} refreshed by each canopy aura pulse (15s). */
    public static final int CANOPY_GOO_COAT_DURATION_TICKS = 15 * LatexV2Contracts.TICKS_PER_SECOND;

    /** Hanging fruit age bounds (`age=0..2`, ripe at `age=2`). */
    public static final int FRUIT_MIN_AGE = 0;
    public static final int FRUIT_MAX_AGE = 2;

    /** Random-tick probabilities for hanging fruit spawning under leaves and maturing. */
    public static final double FRUIT_SPAWN_CHANCE = 0.12;
    public static final double FRUIT_MATURE_CHANCE = 0.28;

    /** Edible emergency snack stats for {@code processed_latex_orb}. */
    public static final int ORB_FOOD_NUTRITION = 4;
    public static final float ORB_FOOD_SATURATION = 0.5f;
    public static final float ORB_CONSUME_HEAL = 2.0f;

    private static final Identifier DIM_RUBBER_GRASS_ID = ModIdsV2.id(ModIdsV2.DIM_RUBBER_GRASS);
    private static final Identifier LATEX_BASIN_MUD_ID = ModIdsV2.id(ModIdsV2.LATEX_BASIN_MUD);

    private LatexTreeConstants() {}

    /**
     * Returns {@code true} if {@code state} is {@code latexcraft:latex_tree_log}.
     */
    public static boolean isLatexTreeLog(BlockState state) {
        return state != null && state.is(ModLatexTreeV2.LATEX_TREE_LOG.get());
    }

    /**
     * Returns {@link #TAP_YIELD_MULTIPLIER} ({@code 30}) when tapping {@code latex_tree_log},
     * or {@code 1} for all other logs.
     */
    public static int getTapYieldMultiplier(BlockState logState) {
        return LatexTreeMath.tapMultiplierFor(isLatexTreeLog(logState));
    }

    /**
     * Returns {@code true} if {@code soilState} can host a planted {@code latex_tree_sapling}
     * (vanilla dirt/grass via {@code #minecraft:dirt}, or Latex Dimension {@code dim_rubber_grass}
     * / {@code latex_basin_mud}).
     */
    public static boolean isValidPlantingSoil(BlockState soilState) {
        if (soilState == null || soilState.isAir()) {
            return false;
        }
        if (soilState.is(BlockTags.DIRT)) {
            return true;
        }
        Identifier blockId = BuiltInRegistries.BLOCK.getKey(soilState.getBlock());
        return DIM_RUBBER_GRASS_ID.equals(blockId) || LATEX_BASIN_MUD_ID.equals(blockId);
    }
}
