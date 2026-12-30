package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.alchemy.ModLatexAlchemyV5;
import java.util.List;

/**
 * Pure-Java, bootstrap-free tuning constants and math helpers for Wave v1.0.65's 4 Interactive
 * Functional Dimension Machines ({@link ModMachinesV7}).
 */
public final class FunctionalMachineV7Math {

    public static final String LATEX_RESONANCE_BEACON_ID = "latex_resonance_beacon";
    public static final String AMETHYST_CRYSTAL_ANVIL_ID = "amethyst_crystal_anvil";
    public static final String OBSIDIAN_PORTAL_WAYSTONE_ID = "obsidian_portal_waystone";
    public static final String VELVET_ALCHEMY_CAULDRON_ID = "velvet_alchemy_cauldron";

    /** Light levels emitted by each machine block. */
    public static final int BEACON_ACTIVE_LIGHT = 15;
    public static final int BEACON_STANDBY_LIGHT = 8;
    public static final int ANVIL_LIGHT = 6;
    public static final int WAYSTONE_LIGHT = 12;
    public static final int CAULDRON_LIGHT = 10;

    /** Latex Resonance Beacon Sanctuary Aura tuning. */
    public static final double BEACON_AURA_RADIUS = 24.0;
    public static final int BEACON_PULSE_INTERVAL_TICKS = 40;
    public static final int BEACON_SPEED_DURATION_TICKS = 100;
    public static final int BEACON_SPEED_REFRESH_THRESHOLD = 50;
    public static final int BEACON_NIGHT_VISION_DURATION_TICKS = 260;
    public static final int BEACON_NIGHT_VISION_REFRESH_THRESHOLD = 220;
    public static final int BEACON_REGEN_DURATION_TICKS = 105;
    public static final int BEACON_REGEN_REFRESH_THRESHOLD = 20;

    /** Amethyst Crystal Anvil zero-XP repair fraction (35% max durability per reagent). */
    public static final double ANVIL_REPAIR_FRACTION = 0.35;

    /** Ordered list of the 5 brewable Latex Dimension elixirs & teas in Velvet Alchemy Cauldron. */
    public static final List<String> CAULDRON_BREW_FORMULAS = List.of(
            ModLatexAlchemyV5.LUMINOUS_LOTUS_TEA_ID,
            ModLatexAlchemyV5.ELIXIR_VELVET_SWIFTNESS_ID,
            ModLatexAlchemyV5.ELIXIR_ABYSSAL_DEPTHS_ID,
            ModLatexAlchemyV5.ELIXIR_OBSIDIAN_AEGIS_ID,
            ModLatexAlchemyV5.ELIXIR_SERAPH_LEVITATION_ID
    );

    public static final int CAULDRON_FORMULA_COUNT = CAULDRON_BREW_FORMULAS.size();

    private FunctionalMachineV7Math() {}

    /** Computes new damage value after repairing 35% of {@code maxDamage} (minimum 1 point). */
    public static int computeRepairedDamageValue(int currentDamage, int maxDamage) {
        if (currentDamage <= 0 || maxDamage <= 0) {
            return Math.max(0, currentDamage);
        }
        int restored = Math.max(1, (int) Math.ceil(maxDamage * ANVIL_REPAIR_FRACTION));
        return Math.max(0, currentDamage - restored);
    }

    /** Computes exact durability points restored by a single Crystal Anvil strike. */
    public static int computeRestoredDurabilityPoints(int currentDamage, int maxDamage) {
        if (currentDamage <= 0 || maxDamage <= 0) {
            return 0;
        }
        return currentDamage - computeRepairedDamageValue(currentDamage, maxDamage);
    }

    /** Returns {@code true} if an item belongs to {@code latexcraft} and currently has damage. */
    public static boolean isRepairableLatexCraftItem(String namespace, boolean damageable, int currentDamage) {
        return ModIdsV2.MOD_ID.equals(namespace) && damageable && currentDamage > 0;
    }

    /** Returns {@code true} if the reagent is {@code rubber_steel_ingot} or {@code obsidian_latex_crystal}. */
    public static boolean isCrystalAnvilReagent(String namespace, String path) {
        if (!ModIdsV2.MOD_ID.equals(namespace) || path == null) {
            return false;
        }
        return "rubber_steel_ingot".equals(path) || ModIdsV2.OBSIDIAN_LATEX_CRYSTAL.equals(path);
    }

    /** Returns {@code true} if a player is within the Beacon's spherical Sanctuary Aura radius. */
    public static boolean isWithinBeaconAura(double dx, double dy, double dz) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)) {
            return false;
        }
        return (dx * dx + dy * dy + dz * dz) <= (BEACON_AURA_RADIUS * BEACON_AURA_RADIUS);
    }

    /** Returns {@code true} if a beacon aura effect should refresh without downgrading stronger buffs. */
    public static boolean shouldRefreshAuraEffect(
            int currentDurationTicks,
            int currentAmplifier,
            int targetAmplifier,
            int refreshThresholdTicks
    ) {
        if (currentDurationTicks < 0) {
            return true;
        }
        if (currentAmplifier > targetAmplifier) {
            return false;
        }
        return currentDurationTicks < Math.max(1, refreshThresholdTicks);
    }

    /** Cycles cauldron brew formula index cleanly in {@code [0 .. CAULDRON_FORMULA_COUNT - 1]}. */
    public static int nextBrewFormulaIndex(int currentIndex) {
        return Math.floorMod(currentIndex + 1, CAULDRON_FORMULA_COUNT);
    }

    /** Returns the canonical item path brewed for {@code formulaIndex}. */
    public static String brewFormulaItemId(int formulaIndex) {
        return CAULDRON_BREW_FORMULAS.get(Math.floorMod(formulaIndex, CAULDRON_FORMULA_COUNT));
    }
}
