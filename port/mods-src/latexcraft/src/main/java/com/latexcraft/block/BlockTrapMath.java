package com.latexcraft.block;

import com.latexcraft.ModIds;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Pure-Java math and rule constants for all LatexCraft blocks, bounce physics, traps, and tether
 * anchors. Intentionally avoids extending {@code Block} or triggering Minecraft registry bootstrap
 * so JUnit 5 tests can exercise every invariant directly and deterministically.
 */
public final class BlockTrapMath {
    // PaddedLatexBlock (-80% fall damage, damped movement & jump)
    public static final float PADDED_FALL_DAMAGE_MULTIPLIER = 0.2F;
    public static final float PADDED_FALL_DAMAGE_ABSORPTION = 0.8F;
    public static final float PADDED_SPEED_FACTOR = 0.85F;
    public static final float PADDED_JUMP_FACTOR = 0.85F;

    // BounceRubberBlock (0 fall damage, super-elastic rebound, sneaking cancels bounce)
    public static final float BOUNCE_RESTITUTION = 1.05F;
    public static final float BOUNCE_FALL_DAMAGE_MULTIPLIER = 0.0F;
    public static final float BOUNCE_FRICTION = 0.8F;
    public static final double MIN_IMPACT_SPEED_FOR_BOUNCE = 0.05;
    public static final double MIN_REBOUND_VELOCITY = 0.45;
    public static final double MAX_REBOUND_VELOCITY = 2.6;

    // LatexGooTrapBlock (heavy snare vs footwear immunity)
    public static final double GOO_SNARE_HORIZONTAL_DAMPING = 0.25;
    public static final double GOO_SNARE_VERTICAL_DAMPING = 0.55;
    public static final int GOO_SLOWNESS_AMPLIFIER = 3; // Slowness IV
    public static final int GOO_MINING_FATIGUE_AMPLIFIER = 0; // Mining Fatigue I (-70% dig speed)
    public static final int GOO_EFFECT_DURATION_TICKS = 40;

    // PressureGooMineBlock (3x3 goo splat + pop knockback)
    public static final int MINE_SPLAT_RADIUS = 1;
    public static final double MINE_POP_VELOCITY_Y = 0.48;
    public static final double MINE_KNOCKBACK_HORIZONTAL = 0.25;

    // SolidGooBlock (viscous quicksand sinking vs footwear immunity / jump escape)
    public static final double SOLID_GOO_SINK_HORIZONTAL_FACTOR = 0.35;
    public static final double SOLID_GOO_SINK_VERTICAL_FACTOR = 0.25;
    public static final double SOLID_GOO_DOWNWARD_PULL = -0.025;
    public static final double SOLID_GOO_MAX_SINK_SPEED = -0.08;
    public static final double SOLID_GOO_JUMP_ESCAPE_BOOST_Y = 0.22;
    public static final float SOLID_GOO_FALL_DAMAGE_MULTIPLIER = 0.1F;

    // TetherPostBlock D-ring anchor offset within block
    public static final double TETHER_ANCHOR_OFFSET_X = 0.5;
    public static final double TETHER_ANCHOR_OFFSET_Y = 0.90625;
    public static final double TETHER_ANCHOR_OFFSET_Z = 0.5;

    /** Canonical list of the 17 block IDs registered by {@link BlockRegistry}. */
    public static final List<String> BLOCK_SUITE_IDS = List.of(
            ModIds.BLACK_LATEX_BLOCK,
            ModIds.CRIMSON_LATEX_BLOCK,
            ModIds.PINK_LATEX_BLOCK,
            ModIds.CYAN_LATEX_BLOCK,
            ModIds.WHITE_LATEX_BLOCK,
            ModIds.SMOKED_LATEX_BLOCK,
            ModIds.LATEX_PANEL,
            ModIds.LATEX_TILES,
            ModIds.HAZARD_RUBBER_BLOCK,
            ModIds.PADDED_LATEX_BLOCK,
            ModIds.RUBBER_BLOCK,
            ModIds.RUBBER_STEEL_BLOCK,
            ModIds.RUBBER_STEEL_GRATE,
            ModIds.LATEX_GOO_TRAP,
            ModIds.PRESSURE_GOO_MINE,
            ModIds.SOLID_GOO_BLOCK,
            ModIds.TETHER_POST
    );

    private BlockTrapMath() {}

    /** Padded latex cushion fall damage (-80%). */
    public static double computeCushionedFallDamage(double rawFallDamage) {
        if (rawFallDamage <= 0.0 || Double.isNaN(rawFallDamage)) {
            return 0.0;
        }
        return rawFallDamage * PADDED_FALL_DAMAGE_MULTIPLIER;
    }

    /** Super-elastic rubber block rebound upward velocity (0 when sneaking or negligible impact). */
    public static double computeBounceReboundVelocity(double downwardImpactSpeed, boolean sneaking) {
        if (sneaking || Double.isNaN(downwardImpactSpeed) || downwardImpactSpeed <= MIN_IMPACT_SPEED_FOR_BOUNCE) {
            return 0.0;
        }
        double scaled = downwardImpactSpeed * BOUNCE_RESTITUTION;
        return Math.min(MAX_REBOUND_VELOCITY, Math.max(MIN_REBOUND_VELOCITY, scaled));
    }

    /** Rubber block fall damage is always zero. */
    public static double computeBounceFallDamage(double rawFallDamage) {
        return 0.0;
    }

    /** Goo trap horizontal damping factor: {@code 1.0} if immune, {@link #GOO_SNARE_HORIZONTAL_DAMPING} otherwise. */
    public static double getGooHorizontalDamping(boolean immune) {
        return immune ? 1.0 : GOO_SNARE_HORIZONTAL_DAMPING;
    }

    /** Goo trap vertical damping factor: {@code 1.0} if immune, {@link #GOO_SNARE_VERTICAL_DAMPING} otherwise. */
    public static double getGooVerticalDamping(boolean immune) {
        return immune ? 1.0 : GOO_SNARE_VERTICAL_DAMPING;
    }

    /** Applies goo snare horizontal damping to a velocity component. */
    public static double applyGooSnareVelocity(double velocityComponent, boolean immune) {
        return velocityComponent * getGooHorizontalDamping(immune);
    }

    /** Whether Slowness IV + Mining Fatigue should be applied in a goo trap. */
    public static boolean shouldApplyGooSnareEffects(boolean immune) {
        return !immune;
    }

    /** Pure-Java 3x3 (9-entry) {@code [dx, dz]} coordinate offsets for {@link PressureGooMineBlock}. */
    public static List<int[]> getPressureMineSplatOffsets() {
        List<int[]> offsets = new ArrayList<>((MINE_SPLAT_RADIUS * 2 + 1) * (MINE_SPLAT_RADIUS * 2 + 1));
        for (int dx = -MINE_SPLAT_RADIUS; dx <= MINE_SPLAT_RADIUS; dx++) {
            for (int dz = -MINE_SPLAT_RADIUS; dz <= MINE_SPLAT_RADIUS; dz++) {
                offsets.add(new int[]{dx, dz});
            }
        }
        return Collections.unmodifiableList(offsets);
    }

    /** Pure-Java 3x3 world coordinates {@code [x, y, z]} centered on {@code (cx, cy, cz)}. */
    public static List<int[]> getPressureMineSplatCoordinates(int cx, int cy, int cz) {
        List<int[]> coords = new ArrayList<>((MINE_SPLAT_RADIUS * 2 + 1) * (MINE_SPLAT_RADIUS * 2 + 1));
        for (int dx = -MINE_SPLAT_RADIUS; dx <= MINE_SPLAT_RADIUS; dx++) {
            for (int dz = -MINE_SPLAT_RADIUS; dz <= MINE_SPLAT_RADIUS; dz++) {
                coords.add(new int[]{cx + dx, cy, cz + dz});
            }
        }
        return Collections.unmodifiableList(coords);
    }

    /** Pressure goo mine detonation rule: non-sneaking living entities trigger. */
    public static boolean shouldPressureMineTrigger(boolean isLivingEntity, boolean isSneaking) {
        return isLivingEntity && !isSneaking;
    }

    /** Solid goo horizontal sink factor: {@code 1.0} if immune, {@link #SOLID_GOO_SINK_HORIZONTAL_FACTOR} otherwise. */
    public static double getSolidGooHorizontalFactor(boolean immune) {
        return immune ? 1.0 : SOLID_GOO_SINK_HORIZONTAL_FACTOR;
    }

    /** Solid goo vertical sink factor: {@code 1.0} if immune, {@link #SOLID_GOO_SINK_VERTICAL_FACTOR} otherwise. */
    public static double getSolidGooVerticalFactor(boolean immune) {
        return immune ? 1.0 : SOLID_GOO_SINK_VERTICAL_FACTOR;
    }

    /** Entities with goo-immune footwear walk on top of solid goo unless descending intentionally. */
    public static boolean canWalkOnSolidGoo(boolean immune, boolean descending) {
        return immune && !descending;
    }

    /** Vertical velocity step inside solid goo: viscous downward sink unless immune or actively jumping. */
    public static double computeSolidGooVerticalVelocity(double currentVy, boolean immune, boolean jumping) {
        if (immune) {
            return currentVy;
        }
        if (jumping) {
            return Math.max(currentVy, SOLID_GOO_JUMP_ESCAPE_BOOST_Y);
        }
        double damped = currentVy * SOLID_GOO_SINK_VERTICAL_FACTOR;
        return Math.max(SOLID_GOO_MAX_SINK_SPEED, Math.min(damped, SOLID_GOO_DOWNWARD_PULL));
    }

    /** World-space tether post D-ring anchor coordinates {@code [x, y, z]} for a block at {@code (bx, by, bz)}. */
    public static double[] getTetherAnchorCoordinates(int bx, int by, int bz) {
        return new double[]{
                bx + TETHER_ANCHOR_OFFSET_X,
                by + TETHER_ANCHOR_OFFSET_Y,
                bz + TETHER_ANCHOR_OFFSET_Z
        };
    }
}
