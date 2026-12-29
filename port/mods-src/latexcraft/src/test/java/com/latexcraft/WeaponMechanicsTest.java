package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.item.weapon.WeaponMechanics;
import com.latexcraft.item.weapon.WeaponRegistry;
import org.junit.jupiter.api.Test;

/**
 * Unit tests for LatexCraft weapon formulas, balance invariants, and bounds checking:
 * whip reach (5.5), +50% goo-snared bonus damage, baton shockwave knockback/cooldown,
 * maul AoE radius & bounce vector, blade parry mitigation/rebound, and goo sprayer spread/speed.
 */
class WeaponMechanicsTest {

    @Test
    void whipReachAndGooSnaredBonusDamageMatchSpec() {
        assertEquals(5.5, WeaponMechanics.getWhipTotalReach(), 1.0e-6);
        assertEquals(5.5, WeaponRegistry.getWhipTotalReach(), 1.0e-6);
        assertEquals(0.50f, WeaponMechanics.WHIP_GOO_BONUS_RATIO, 1.0e-6f);

        // Non-goo target gets zero bonus and 1.0x total damage
        assertEquals(0.0f, WeaponMechanics.computeWhipGooBonusDamage(6.5f, false), 1.0e-6f);
        assertEquals(6.5f, WeaponMechanics.computeWhipTotalDamage(6.5f, false), 1.0e-6f);

        // Goo-snared target gets exact +50% bonus (1.5x total)
        assertEquals(3.25f, WeaponMechanics.computeWhipGooBonusDamage(6.5f, true), 1.0e-6f);
        assertEquals(9.75f, WeaponMechanics.computeWhipTotalDamage(6.5f, true), 1.0e-6f);
        assertEquals(WeaponMechanics.computeWhipTotalDamage(8.0f, true),
                WeaponRegistry.computeWhipTotalDamage(8.0f, true), 1.0e-6f);

        // Degenerate/invalid base damage safely returns 0
        assertEquals(0.0f, WeaponMechanics.computeWhipGooBonusDamage(0.0f, true));
        assertEquals(0.0f, WeaponMechanics.computeWhipGooBonusDamage(-5.0f, true));
        assertEquals(0.0f, WeaponMechanics.computeWhipGooBonusDamage(Float.NaN, true));
        assertEquals(0.0f, WeaponMechanics.computeWhipTotalDamage(Float.POSITIVE_INFINITY, true));
    }

    @Test
    void whipPullTargetGatingAndPullVectorAreBoundedAndFinite() {
        assertTrue(WeaponMechanics.isWhipPullableTarget(0.0, 0.6, 1.8));
        assertTrue(WeaponMechanics.isWhipPullableTarget(0.75, 1.45, 2.35));
        assertFalse(WeaponMechanics.isWhipPullableTarget(0.80, 0.6, 1.8));
        assertFalse(WeaponMechanics.isWhipPullableTarget(0.0, 2.0, 1.8));
        assertFalse(WeaponMechanics.isWhipPullableTarget(0.0, 0.6, 3.0));
        assertFalse(WeaponMechanics.isWhipPullableTarget(Double.NaN, 0.6, 1.8));

        WeaponMechanics.Vec3d pull = WeaponMechanics.computeWhipPullVector(4.0, 0.0, 0.0);
        assertTrue(pull.isFinite());
        assertTrue(pull.x() > 0.0, "Pull vector should point toward player (+X)");
        assertEquals(WeaponMechanics.WHIP_PULL_STRENGTH, pull.x(), 1.0e-6);
        assertEquals(WeaponMechanics.WHIP_PULL_VERTICAL_LIFT, pull.y(), 1.0e-6);
        assertEquals(0.0, pull.z(), 1.0e-6);

        // Full knockback resistance cancels pull completely
        assertEquals(WeaponMechanics.Vec3d.ZERO, WeaponMechanics.computeWhipPullVector(4.0, 3.0, 1.0));
        // Non-finite delta yields ZERO safely
        assertEquals(WeaponMechanics.Vec3d.ZERO, WeaponMechanics.computeWhipPullVector(Double.NaN, 1.0, 0.0));
    }

    @Test
    void batonShockwaveKnockbackFalloffAndCooldownInvariants() {
        assertEquals(4.5, WeaponMechanics.BATON_SHOCKWAVE_RADIUS, 1.0e-6);
        assertEquals(100, WeaponMechanics.BATON_COOLDOWN_TICKS);
        assertTrue(WeaponMechanics.BATON_STUN_DURATION_TICKS > 0);

        // Monotonic falloff inside radius [0..4.5], 0 outside or negative
        assertEquals(1.0, WeaponMechanics.computeBatonShockwaveFalloff(0.0), 1.0e-6);
        assertEquals(0.35, WeaponMechanics.computeBatonShockwaveFalloff(WeaponMechanics.BATON_SHOCKWAVE_RADIUS), 1.0e-6);
        assertTrue(WeaponMechanics.computeBatonShockwaveFalloff(1.0)
                > WeaponMechanics.computeBatonShockwaveFalloff(3.0));
        assertEquals(0.0, WeaponMechanics.computeBatonShockwaveFalloff(-0.1));
        assertEquals(0.0, WeaponMechanics.computeBatonShockwaveFalloff(4.51));
        assertEquals(0.0, WeaponMechanics.computeBatonShockwaveFalloff(Double.NaN));

        // Shockwave pushes radially away from wielder with upward lift
        WeaponMechanics.Vec3d near = WeaponMechanics.computeBatonShockwaveVector(2.0, 0.0, 2.0, 0.0);
        WeaponMechanics.Vec3d far = WeaponMechanics.computeBatonShockwaveVector(4.0, 0.0, 4.0, 0.0);
        WeaponMechanics.Vec3d resisted = WeaponMechanics.computeBatonShockwaveVector(2.0, 0.0, 2.0, 0.8);
        assertTrue(near.isFinite() && far.isFinite() && resisted.isFinite());
        assertTrue(near.x() > far.x(), "Closer targets must receive stronger shockwave knockback");
        assertTrue(near.y() > 0.0, "Shockwave should lift targets slightly upward");
        assertTrue(resisted.x() < near.x(), "Knockback resistance must dampen shockwave push");

        // Out of range produces ZERO
        assertEquals(WeaponMechanics.Vec3d.ZERO,
                WeaponRegistry.computeBatonShockwaveVector(5.0, 0.0, 5.0, 0.0));
    }

    @Test
    void maulAoeRadiusSlamDamageAndBounceVectorAreValid() {
        assertEquals(5.0, WeaponMechanics.MAUL_AOE_RADIUS, 1.0e-6);
        assertEquals(140, WeaponMechanics.MAUL_SLAM_COOLDOWN_TICKS);

        // Falling bonus kicks in strictly at/above MAUL_FALL_THRESHOLD and caps cleanly
        assertEquals(0.0f, WeaponMechanics.computeMaulFallingBonusDamage(1.0));
        assertEquals(0.0f, WeaponMechanics.computeMaulFallingBonusDamage(1.5), 1.0e-6f);
        assertEquals(5.0f, WeaponMechanics.computeMaulFallingBonusDamage(4.0), 1.0e-6f);
        assertEquals(WeaponMechanics.MAUL_FALL_BONUS_CAP,
                WeaponMechanics.computeMaulFallingBonusDamage(100.0), 1.0e-6f);

        // Slam damage decreases with distance, increases with fall, and is zero outside AoE radius
        float centerStanding = WeaponMechanics.computeMaulSlamDamage(0.0, 0.0);
        float edgeStanding = WeaponMechanics.computeMaulSlamDamage(0.0, WeaponMechanics.MAUL_AOE_RADIUS);
        float centerFalling = WeaponMechanics.computeMaulSlamDamage(6.0, 0.0);
        assertEquals(WeaponMechanics.MAUL_SLAM_BASE_DAMAGE, centerStanding, 1.0e-5f);
        assertTrue(centerStanding > edgeStanding && edgeStanding > 0.0f);
        assertTrue(centerFalling > centerStanding);
        assertTrue(centerFalling <= WeaponMechanics.MAUL_SLAM_MAX_DAMAGE + 1.0e-5f);
        assertEquals(0.0f, WeaponRegistry.computeMaulSlamDamage(5.0, 5.1));

        // Bounce vector launches hostiles upward and outward, capped at MAUL_BOUNCE_VERTICAL_MAX
        WeaponMechanics.Vec3d bounce = WeaponMechanics.computeMaulBounceVector(3.0, 4.0, 2.0, 0.0);
        WeaponMechanics.Vec3d highFallBounce = WeaponRegistry.computeMaulBounceVector(0.0, 1.0, 0.0, 50.0);
        assertTrue(bounce.isFinite() && highFallBounce.isFinite());
        assertTrue(bounce.y() > 0.0, "Maul slam must launch targets upward");
        assertTrue(bounce.horizontalLength() > 0.0, "Maul slam must push off-center targets outward");
        assertTrue(highFallBounce.y() <= WeaponMechanics.MAUL_BOUNCE_VERTICAL_MAX + 1.0e-6);
        assertEquals(WeaponMechanics.Vec3d.ZERO, WeaponMechanics.computeMaulBounceVector(1.0, 1.0, 6.0, 3.0));
    }

    @Test
    void bladeParryReductionWindowAndReboundVectors() {
        assertTrue(WeaponMechanics.isPerfectParry(0));
        assertTrue(WeaponMechanics.isPerfectParry(WeaponMechanics.BLADE_PERFECT_PARRY_WINDOW_TICKS));
        assertFalse(WeaponMechanics.isPerfectParry(-1));
        assertFalse(WeaponMechanics.isPerfectParry(WeaponMechanics.BLADE_PERFECT_PARRY_WINDOW_TICKS + 1));

        // Standard parry reduces incoming damage by 60% (40% remaining); perfect parry by 80% (20% remaining)
        assertEquals(4.0f, WeaponMechanics.computeBladeParryDamage(10.0f, false), 1.0e-5f);
        assertEquals(2.0f, WeaponRegistry.computeBladeParryDamage(10.0f, true), 1.0e-5f);
        assertEquals(0.0f, WeaponMechanics.computeBladeParryDamage(-3.0f, false));
        assertEquals(0.0f, WeaponMechanics.computeBladeParryDamage(Float.NaN, true));

        // Rebound vector pushes attacker away and stronger on perfect parry
        WeaponMechanics.Vec3d standardRebound = WeaponMechanics.computeBladeReboundVector(0.0, 5.0, false);
        WeaponMechanics.Vec3d perfectRebound = WeaponRegistry.computeBladeReboundVector(0.0, 5.0, true);
        assertTrue(standardRebound.isFinite() && perfectRebound.isFinite());
        assertTrue(perfectRebound.horizontalLength() > standardRebound.horizontalLength());
        assertTrue(perfectRebound.y() > standardRebound.y());
        assertEquals(WeaponMechanics.Vec3d.ZERO, WeaponMechanics.computeBladeReboundVector(Double.NaN, 1.0, false));
    }

    @Test
    void gooSprayerSpreadSpeedBoundsAndRepairItemContract() {
        // Spread clamped to [0.0, 8.0], non-finite falls back to default
        assertEquals(0.0f, WeaponMechanics.clampGooSprayerSpread(-2.0f), 1.0e-6f);
        assertEquals(3.25f, WeaponMechanics.clampGooSprayerSpread(3.25f), 1.0e-6f);
        assertEquals(8.0f, WeaponRegistry.clampGooSprayerSpread(25.0f), 1.0e-6f);
        assertEquals(WeaponMechanics.SPRAYER_DEFAULT_SPREAD,
                WeaponMechanics.clampGooSprayerSpread(Float.NaN), 1.0e-6f);
        assertEquals(WeaponMechanics.SPRAYER_DEFAULT_SPREAD,
                WeaponMechanics.clampGooSprayerSpread(Float.POSITIVE_INFINITY), 1.0e-6f);

        // Speed clamped to [0.6, 2.5], non-finite falls back to default
        assertEquals(0.6f, WeaponMechanics.clampGooSprayerSpeed(0.1f), 1.0e-6f);
        assertEquals(1.8f, WeaponMechanics.clampGooSprayerSpeed(1.8f), 1.0e-6f);
        assertEquals(2.5f, WeaponRegistry.clampGooSprayerSpeed(10.0f), 1.0e-6f);
        assertEquals(WeaponMechanics.SPRAYER_DEFAULT_SPEED,
                WeaponMechanics.clampGooSprayerSpeed(Float.NaN), 1.0e-6f);

        // Repair item matches canonical rubber_steel_ingot
        assertTrue(WeaponMechanics.isRubberSteelRepairItemPath(ModIds.RUBBER_STEEL_INGOT));
        assertFalse(WeaponMechanics.isRubberSteelRepairItemPath("iron_ingot"));
        assertFalse(WeaponMechanics.isRubberSteelRepairItemPath(null));
    }
}
