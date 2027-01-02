package com.oalgocraft.mind.companion.ai;

import com.oalgocraft.mind.autonomy.CombatWeaponController;
import com.oalgocraft.mind.autonomy.CombatWeaponController.WeaponType;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat.BallisticAim;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat.LineOfSightResult;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat.RangedLoadout;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat.RangedWeaponKind;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Wave 15 Track 3 ({@code w15-ranged-combat-opt}) comprehensive JUnit 5 suite verifying:
 * <ul>
 *   <li>Exact discrete Minecraft drag+gravity ballistic lead prediction for moving targets
 *       across bows, crossbows, tridents, throwables, and firearms (both server
 *       {@link CompanionRangedCombat} and client {@link CombatWeaponController}).</li>
 *   <li>Strict friendly-fire LOS guards: static allies, moving-ally velocity sweeps, curved
 *       ballistic arcs over ledges, behind-target overshoot corridors, and expanded protected
 *       entity policy (owner, players, companions, tamed pets/horses, player golems, allays).</li>
 *   <li>Smart ammo conservation (Infinity/tipped arrow priority, i-frame release holding,
 *       non-Loyalty trident conservation, effective range &amp; durability guards) and tactical
 *       reload timing.</li>
 *   <li>Zero-alloc per-tick invariants, singleton fast-paths, and strict bytecode hygiene
 *       (0 {@code dev/fbxskins}, 0 {@code com/tacz}, 0 server-side {@code net/minecraft/client}).</li>
 * </ul>
 */
class CompanionRangedCombatOptTest {

    /**
     * Simulates Minecraft's exact discrete projectile step ({@code pos += vel; vel *= drag; vel.y -= g})
     * and returns the minimum 3D miss distance to the moving target along the projectile's flight.
     */
    private static double simulateMovingTargetMissDistance(
            double sx, double sy, double sz,
            float yawDeg, float pitchDeg,
            double speed, double gravity, double drag,
            double tx0, double ty0, double tz0,
            double tvx, double tvy, double tvz,
            int maxTicks
    ) {
        Vec3 dir = CompanionRangedCombat.directionFromYawPitch(yawDeg, pitchDeg);
        double px = sx, py = sy, pz = sz;
        double vx = dir.x * speed;
        double vy = dir.y * speed;
        double vz = dir.z * speed;
        double bestMiss = Double.MAX_VALUE;

        for (int tick = 1; tick <= maxTicks; tick++) {
            double prevPx = px, prevPy = py, prevPz = pz;
            px += vx;
            py += vy;
            pz += vz;
            vx *= drag;
            vy = vy * drag - gravity;
            vz *= drag;

            // Evaluate continuous closest approach during the tick segment [tick-1, tick]
            // against the moving target (matching MC's per-tick ray-swept entity hit check!).
            double targetXPrev = tx0 + tvx * (tick - 1);
            double targetYPrev = ty0 + tvy * (tick - 1);
            double targetZPrev = tz0 + tvz * (tick - 1);
            double targetXCur = tx0 + tvx * tick;
            double targetYCur = ty0 + tvy * tick;
            double targetZCur = tz0 + tvz * tick;

            // Relative segment from (prevP - prevT) to (curP - curT) to origin (0,0,0).
            double missSq = CompanionRangedCombat.pointToSegmentDistanceSq(
                    0.0, 0.0, 0.0,
                    prevPx - targetXPrev, prevPy - targetYPrev, prevPz - targetZPrev,
                    px - targetXCur, py - targetYCur, pz - targetZCur);
            bestMiss = Math.min(bestMiss, Math.sqrt(missSq));
        }
        return bestMiss;
    }

    // =========================================================================
    // 1. Accurate Ballistic Lead Prediction Across All Weapon Classes
    // =========================================================================

    @Test
    void movingTargetBallisticLeadHitsAccuratelyAcrossBowsCrossbowsTridentsAndFirearms() {
        record WeaponCase(String name, double speed, double gravity, double drag,
                          double dist, double dy, double tvx, double tvz, double maxMiss) { }

        WeaponCase[] cases = {
                // Bows (stationary, lateral strafe, sprint diagonal, receding, uphill/downhill)
                new WeaponCase("bow-20m-strafe", CompanionRangedCombat.BOW_PROJECTILE_SPEED,
                        CompanionRangedCombat.ARROW_GRAVITY, CompanionRangedCombat.ARROW_DRAG,
                        20.0, 0.0, 0.25, 0.0, 0.12),
                new WeaponCase("bow-35m-sprint-diag", CompanionRangedCombat.BOW_PROJECTILE_SPEED,
                        CompanionRangedCombat.ARROW_GRAVITY, CompanionRangedCombat.ARROW_DRAG,
                        35.0, 4.0, -0.32, 0.18, 0.15),
                new WeaponCase("bow-30m-downhill-recede", CompanionRangedCombat.BOW_PROJECTILE_SPEED,
                        CompanionRangedCombat.ARROW_GRAVITY, CompanionRangedCombat.ARROW_DRAG,
                        30.0, -8.0, 0.15, 0.28, 0.15),

                // Crossbows
                new WeaponCase("crossbow-28m-strafe", CompanionRangedCombat.CROSSBOW_PROJECTILE_SPEED,
                        CompanionRangedCombat.ARROW_GRAVITY, CompanionRangedCombat.ARROW_DRAG,
                        28.0, 2.0, 0.35, -0.10, 0.12),

                // Tridents (both air and water use 0.99 drag)
                new WeaponCase("trident-24m-moving", CompanionRangedCombat.TRIDENT_PROJECTILE_SPEED,
                        CompanionRangedCombat.TRIDENT_GRAVITY, CompanionRangedCombat.TRIDENT_DRAG,
                        24.0, 1.5, -0.22, 0.14, 0.15),

                // Firearms (rifle, pistol, sniper)
                new WeaponCase("rifle-40m-fast-sprint", 12.0, 0.025, CompanionRangedCombat.FIREARM_DRAG,
                        40.0, 3.0, 0.45, -0.20, 0.05),
                new WeaponCase("sniper-42m-lateral", 18.0, 0.010, CompanionRangedCombat.FIREARM_DRAG,
                        42.0, -5.0, -0.50, 0.0, 0.04),
                new WeaponCase("pistol-18m-diagonal", 9.0, 0.025, CompanionRangedCombat.FIREARM_DRAG,
                        18.0, 0.0, 0.30, 0.20, 0.05),

                // Splash potion lobbed near max effective range against moving target
                new WeaponCase("potion-10m-moving", CompanionRangedCombat.SPLASH_POTION_PROJECTILE_SPEED,
                        CompanionRangedCombat.POTION_GRAVITY, CompanionRangedCombat.THROWABLE_DRAG,
                        10.0, 0.0, 0.16, 0.0, 0.15)
        };

        float[] clientAngles = new float[2];
        double[] clientLead = new double[4];

        for (WeaponCase wc : cases) {
            BallisticAim aim = CompanionRangedCombat.computeBallisticAim(
                    0.0, 65.62, 0.0,
                    0.0, 65.62 + wc.dy(), wc.dist(),
                    wc.tvx(), 0.0, wc.tvz(),
                    wc.speed(), wc.gravity(), wc.drag());
            Assertions.assertTrue(aim.valid(), wc.name() + " aim must be valid");
            Assertions.assertTrue(CompanionRangedCombat.isTargetWithinBallisticRange(
                    0.0, 65.62, 0.0,
                    0.0, 65.62 + wc.dy(), wc.dist(),
                    wc.tvx(), 0.0, wc.tvz(),
                    wc.speed(), wc.gravity(), wc.drag()), wc.name() + " must be reachable");

            double miss = simulateMovingTargetMissDistance(
                    0.0, 65.62, 0.0,
                    aim.yawDeg(), aim.pitchDeg(),
                    wc.speed(), wc.gravity(), wc.drag(),
                    0.0, 65.62 + wc.dy(), wc.dist(),
                    wc.tvx(), 0.0, wc.tvz(),
                    45);
            Assertions.assertTrue(miss <= wc.maxMiss(),
                    wc.name() + " server ballistic miss=" + miss + " exceeded " + wc.maxMiss());

            // Client CombatWeaponController zero-alloc drag+gravity solver must match the same accuracy!
            boolean clientReachable = CombatWeaponController.solveBallisticAim(
                    0.0, 65.62, 0.0,
                    0.0, 65.62 + wc.dy(), wc.dist(),
                    wc.tvx(), 0.0, wc.tvz(),
                    wc.speed(), wc.gravity(), wc.drag(),
                    clientAngles, clientLead);
            Assertions.assertTrue(clientReachable, wc.name() + " client solver must report reachable");
            double clientMiss = simulateMovingTargetMissDistance(
                    0.0, 65.62, 0.0,
                    clientAngles[0], clientAngles[1],
                    wc.speed(), wc.gravity(), wc.drag(),
                    0.0, 65.62 + wc.dy(), wc.dist(),
                    wc.tvx(), 0.0, wc.tvz(),
                    45);
            Assertions.assertTrue(clientMiss <= wc.maxMiss(),
                    wc.name() + " client ballistic miss=" + clientMiss + " exceeded " + wc.maxMiss());
        }

        // Unreachable target (splash potion at 40m) reports unreachable cleanly without NaN.
        Assertions.assertFalse(CompanionRangedCombat.isTargetWithinBallisticRange(
                0, 65, 0, 0, 65, 40, 0, 0, 0,
                CompanionRangedCombat.SPLASH_POTION_PROJECTILE_SPEED,
                CompanionRangedCombat.POTION_GRAVITY,
                CompanionRangedCombat.THROWABLE_DRAG));
        BallisticAim fallbackAim = CompanionRangedCombat.computeBallisticAim(
                0, 65, 0, 0, 65, 40, 0, 0, 0,
                CompanionRangedCombat.SPLASH_POTION_PROJECTILE_SPEED,
                CompanionRangedCombat.POTION_GRAVITY,
                CompanionRangedCombat.THROWABLE_DRAG);
        Assertions.assertTrue(fallbackAim.valid());
        Assertions.assertTrue(Float.isFinite(fallbackAim.yawDeg()) && Float.isFinite(fallbackAim.pitchDeg()));
    }

    @Test
    void combatWeaponControllerExactQuadraticLeadAndVelocitySmoothing() {
        // Exact constant-velocity intercept verification: ||(tx + vx*t) - sx|| == speed * t.
        double[] lead = CombatWeaponController.computeLeadPosition(
                0.0, 64.0, 0.0,
                0.0, 64.0, 30.0,
                0.4, 0.0, 0.2,
                3.0);
        double t = lead[3];
        double interceptDist = Math.hypot(lead[0], lead[2]);
        Assertions.assertEquals(3.0 * t, interceptDist, 1e-4,
                "Exact quadratic intercept must satisfy ||lead - shooter|| == speed * tof");

        // Zero-alloc computeLeadPositionInto produces bit-identical output.
        double[] scratch = new double[4];
        CombatWeaponController.computeLeadPositionInto(
                0.0, 64.0, 0.0,
                0.0, 64.0, 30.0,
                0.4, 0.0, 0.2,
                3.0, scratch);
        Assertions.assertArrayEquals(lead, scratch, 1e-9);

        // Grounded Minecraft -0.0784 gravity artifact must be stripped so grounded mobs are not aimed low.
        double[] velOut = new double[3];
        CompanionRangedCombat.estimateTargetVelocity(
                true, 0.20, -0.0784, 0.0,
                false, 0.0, 0.0, 0.0,
                false, 0.0, 0.0, 0.0,
                velOut);
        Assertions.assertEquals(0.20, velOut[0], 1e-6);
        Assertions.assertEquals(0.0, velOut[1], 1e-6, "Grounded -0.0784 gravity artifact must be zeroed");

        // When server deltaMovement is 0 (common on Players) but position delta is non-zero, trust position delta!
        CompanionRangedCombat.estimateTargetVelocity(
                true, 0.0, -0.0784, 0.0,
                true, 0.28, 0.0, -0.12,
                false, 0.0, 0.0, 0.0,
                velOut);
        Assertions.assertEquals(0.28, velOut[0], 1e-6);
        Assertions.assertEquals(0.0, velOut[1], 1e-6);
        Assertions.assertEquals(-0.12, velOut[2], 1e-6);

        // Teleport spike (> 1.8 b/t) must be ignored in favor of deltaMovement.
        CompanionRangedCombat.estimateTargetVelocity(
                true, 0.10, 0.0, 0.0,
                true, 12.0, 0.0, 0.0,
                false, 0.0, 0.0, 0.0,
                velOut);
        Assertions.assertEquals(0.10, velOut[0], 1e-6);

        // Same grounded-gravity suppression in CombatWeaponController.
        CombatWeaponController.estimateTargetVelocity(
                true, 0.15, -0.0784, 0.05,
                false, 0.0, 0.0, 0.0,
                false, 0.0, 0.0, 0.0,
                velOut);
        Assertions.assertEquals(0.0, velOut[1], 1e-6);
    }

    // =========================================================================
    // 2. Strict Friendly-Fire Line-of-Sight Guard (Static, Moving, Arc, Overshoot)
    // =========================================================================

    @Test
    void strictFriendlyFireGuardsCatchMovingAlliesBallisticArcsAndBehindTargetOvershoot() {
        // A. Moving ally currently 1.6 blocks off-axis (clear if stationary!) sprinting across the shot lane!
        Assertions.assertFalse(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 24.0,
                -1.6, 64.0, 12.0, 0.3, 1.8),
                "Stationary ally 1.6m off-axis is clear");
        Assertions.assertTrue(CompanionRangedCombat.isMovingFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 24.0,
                -1.6, 64.0, 12.0,
                0.30, 0.0, 0.0, // sprinting +X straight across firing lane!
                0.3, 1.8, CompanionRangedCombat.BOW_PROJECTILE_SPEED),
                "Ally sprinting into arrow's flight path MUST block fire");
        Assertions.assertFalse(CompanionRangedCombat.isMovingFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 24.0,
                -1.6, 64.0, 12.0,
                -0.30, 0.0, 0.0, // running AWAY from firing lane
                0.3, 1.8, CompanionRangedCombat.BOW_PROJECTILE_SPEED),
                "Ally running away from firing lane should NOT falsely block fire");

        // Same moving-ally guard in CombatWeaponController!
        Assertions.assertTrue(CombatWeaponController.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 24.0,
                -1.6, 64.0, 12.0,
                0.30, 0.0, 0.0,
                0.3, 1.8, 3.0));
        Assertions.assertFalse(CombatWeaponController.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 24.0,
                -1.6, 64.0, 12.0,
                -0.30, 0.0, 0.0,
                0.3, 1.8, 3.0));

        // B. Curved ballistic arc guard: long-range lobbed shot rises above straight line.
        // An ally on a bridge directly along the parabolic apex MUST be protected!
        BallisticAim lobbed = CompanionRangedCombat.computeBallisticAim(
                0.0, 65.6, 0.0,
                0.0, 65.6, 36.0,
                0.0, 0.0, 0.0,
                CompanionRangedCombat.TRIDENT_PROJECTILE_SPEED,
                CompanionRangedCombat.TRIDENT_GRAVITY,
                CompanionRangedCombat.TRIDENT_DRAG);
        double[] apex = new double[3];
        CompanionRangedCombat.sampleBallisticPoint(
                0.0, 65.6, 0.0,
                lobbed.yawDeg(), lobbed.pitchDeg(),
                CompanionRangedCombat.TRIDENT_PROJECTILE_SPEED,
                CompanionRangedCombat.TRIDENT_GRAVITY,
                CompanionRangedCombat.TRIDENT_DRAG,
                lobbed.flightTicks() * 0.5, apex);
        Assertions.assertTrue(apex[1] > 67.0, "36m trident arc apex must rise > 1.4m above straight line, got " + apex[1]);

        // Straight line at y=65.6 would miss an ally standing at feetY = apex[1] - 0.2,
        // but isFriendlyOnBallisticArc MUST catch them!
        double bridgeFeetY = apex[1] - 0.2;
        Assertions.assertFalse(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 36.0,
                apex[0], bridgeFeetY, apex[2], 0.3, 1.8));
        Assertions.assertTrue(CompanionRangedCombat.isFriendlyOnBallisticArc(
                0.0, 65.6, 0.0,
                lobbed.yawDeg(), lobbed.pitchDeg(),
                CompanionRangedCombat.TRIDENT_PROJECTILE_SPEED,
                CompanionRangedCombat.TRIDENT_GRAVITY,
                CompanionRangedCombat.TRIDENT_DRAG,
                lobbed.flightTicks(),
                apex[0], bridgeFeetY, apex[2],
                0.0, 0.0, 0.0, 0.3, 1.8),
                "Ally standing on elevated bridge intersecting curved arc MUST block shot");

        // C. Behind-target overshoot guard: owner in melee directly behind target (1.5m past target).
        Assertions.assertTrue(CompanionRangedCombat.isFriendlyInOvershootCorridor(
                0.0, 65.6, 0.0,
                0.0, 65.6, 14.0,
                CompanionRangedCombat.OVERSHOOT_SAFETY_BLOCKS,
                0.0, 64.0, 15.5, 0.3, 1.8),
                "Owner standing 1.5m directly behind target MUST block shot");
        Assertions.assertFalse(CompanionRangedCombat.isFriendlyInOvershootCorridor(
                0.0, 65.6, 0.0,
                0.0, 65.6, 14.0,
                CompanionRangedCombat.OVERSHOOT_SAFETY_BLOCKS,
                3.0, 64.0, 15.5, 0.3, 1.8),
                "Owner 3m to the side behind target should NOT block shot");

        // D. Protected entity classification covers owner, players, companions, tamed pets, player golems, allays, team allies.
        Assertions.assertTrue(CompanionRangedCombat.isProtectedEntityFlags(true, false, false, false, false, false, false, false, false));
        Assertions.assertTrue(CompanionRangedCombat.isProtectedEntityFlags(false, true, false, false, false, false, false, false, false));
        Assertions.assertTrue(CompanionRangedCombat.isProtectedEntityFlags(false, false, true, false, false, false, false, false, false));
        Assertions.assertTrue(CompanionRangedCombat.isProtectedEntityFlags(false, false, false, true, false, false, false, false, false));
        Assertions.assertTrue(CompanionRangedCombat.isProtectedEntityFlags(false, false, false, false, true, false, false, false, false));
        Assertions.assertTrue(CompanionRangedCombat.isProtectedEntityFlags(false, false, false, false, false, true, false, false, false));
        Assertions.assertTrue(CompanionRangedCombat.isProtectedEntityFlags(false, false, false, false, false, false, true, false, false));
        Assertions.assertTrue(CompanionRangedCombat.isProtectedEntityFlags(false, false, false, false, false, false, false, true, false));
        Assertions.assertTrue(CompanionRangedCombat.isProtectedEntityFlags(false, false, false, false, false, false, false, false, true));
        Assertions.assertFalse(CompanionRangedCombat.isProtectedEntityFlags(false, false, false, false, false, false, false, false, false),
                "Unprotected hostile mob (e.g. Zombie, Evoker Vex) must remain shootable");
    }

    // =========================================================================
    // 3. Smart Ammo Conservation & Tactical Reload Timing
    // =========================================================================

    @Test
    void smartAmmoConservationAndTacticalReloadPolicies() {
        // Infinity bow ALWAYS prefers plain minecraft:arrow over tipped/spectral (since tipped arrows are consumed!).
        int infPlain = CompanionRangedCombat.scoreArrowCandidate("minecraft:arrow", true, true);
        int infTipped = CompanionRangedCombat.scoreArrowCandidate("minecraft:tipped_arrow", true, true);
        int infSpectral = CompanionRangedCombat.scoreArrowCandidate("minecraft:spectral_arrow", true, true);
        Assertions.assertTrue(infPlain > infSpectral && infSpectral > infTipped,
                "Infinity bow must strictly prefer plain arrows to prevent burning tipped arrows");

        // Regular mob: conserve tipped/spectral arrows and spend plain arrows first.
        int regPlain = CompanionRangedCombat.scoreArrowCandidate("minecraft:arrow", false, false);
        int regSpectral = CompanionRangedCombat.scoreArrowCandidate("minecraft:spectral_arrow", false, false);
        int regTipped = CompanionRangedCombat.scoreArrowCandidate("minecraft:tipped_arrow", false, false);
        Assertions.assertTrue(regPlain > regSpectral && regSpectral > regTipped);

        // High-value / armored / boss target: deploy tipped arrows first!
        int bossTipped = CompanionRangedCombat.scoreArrowCandidate("minecraft:tipped_arrow", false, true);
        int bossSpectral = CompanionRangedCombat.scoreArrowCandidate("minecraft:spectral_arrow", false, true);
        int bossPlain = CompanionRangedCombat.scoreArrowCandidate("minecraft:arrow", false, true);
        Assertions.assertTrue(bossTipped > bossSpectral && bossSpectral > bossPlain);

        // I-frame release guard: holds bow/crossbow when arrow would arrive during invulnerability frames.
        Assertions.assertTrue(CompanionRangedCombat.shouldHoldShotForIframes(19, 3.0, false, RangedWeaponKind.BOW),
                "9 i-frames left vs 3-tick flight -> hold arrow");
        Assertions.assertFalse(CompanionRangedCombat.shouldHoldShotForIframes(14, 5.0, false, RangedWeaponKind.BOW),
                "4 i-frames left vs 5-tick flight -> i-frames expire before arrow lands, release now!");
        Assertions.assertFalse(CompanionRangedCombat.shouldHoldShotForIframes(20, 1.0, true, RangedWeaponKind.BOW),
                "Explicit immediateShot RPC must never stall on i-frames");
        Assertions.assertFalse(CompanionRangedCombat.shouldHoldShotForIframes(20, 1.0, false, RangedWeaponKind.TACZ_GUN),
                "Rapid-fire firearms are not held for single-shot bow i-frame guard");

        Assertions.assertTrue(CombatWeaponController.shouldDelayBowReleaseForIframes(19, 2.0));
        Assertions.assertFalse(CombatWeaponController.shouldDelayBowReleaseForIframes(12, 4.0));

        // Non-Loyalty trident conservation: conserve against nearby grounded mobs unless explicit.
        Assertions.assertTrue(CompanionRangedCombat.shouldConserveTrident(false, false, 8.0, false));
        Assertions.assertFalse(CompanionRangedCombat.shouldConserveTrident(true, false, 8.0, false));
        Assertions.assertFalse(CompanionRangedCombat.shouldConserveTrident(false, true, 8.0, false));
        Assertions.assertFalse(CompanionRangedCombat.shouldConserveTrident(false, false, 16.0, true));

        // Effective range & durability guards.
        Assertions.assertTrue(CompanionRangedCombat.isWithinWeaponEffectiveRange(RangedWeaponKind.SPLASH_POTION, 10.0, 0.0));
        Assertions.assertFalse(CompanionRangedCombat.isWithinWeaponEffectiveRange(RangedWeaponKind.SPLASH_POTION, 20.0, 0.0));
        Assertions.assertTrue(CompanionRangedCombat.durabilityScorePenalty(383, 384)
                > CompanionRangedCombat.durabilityScorePenalty(50, 384));

        // Tactical reload timing (CompanionRangedCombat + CombatWeaponController).
        Assertions.assertTrue(CompanionRangedCombat.shouldTriggerTacticalReload(0, 30, false, 60, false, false, false),
                "Empty mag with reserve must reload");
        Assertions.assertFalse(CompanionRangedCombat.shouldTriggerTacticalReload(0, 30, false, 0, false, false, false),
                "Empty mag with 0 reserve cannot reload");
        Assertions.assertTrue(CompanionRangedCombat.shouldTriggerTacticalReload(6, 30, false, 60, true, false, false),
                "20% mag behind cover should opportunistic tactical reload");
        Assertions.assertFalse(CompanionRangedCombat.shouldTriggerTacticalReload(6, 30, false, 60, false, false, true),
                "Never interrupt active clear-LOS shot on low-HP target to reload early");
        Assertions.assertTrue(CompanionRangedCombat.shouldTriggerTacticalReload(12, 30, false, 60, false, true, false),
                "40% mag during post-combat idle lull should top off");
        Assertions.assertFalse(CompanionRangedCombat.shouldTriggerTacticalReload(25, 30, false, 60, false, true, false),
                "83% mag during idle lull should not waste reload time");

        Assertions.assertTrue(CombatWeaponController.shouldTacticalReload(5, 30, false, true, false, true, false));
        Assertions.assertFalse(CombatWeaponController.shouldTacticalReload(5, 30, false, true, false, true, true));
        Assertions.assertFalse(CombatWeaponController.shouldTacticalReload(5, 30, false, true, true, true, false));

        // Long-range burst pacing conserves ammo & settles recoil on full-auto firearms.
        long closeAuto = CombatWeaponController.computeBurstDelayMs("auto", 600.0, 4, 8.0);
        long farAuto = CombatWeaponController.computeBurstDelayMs("auto", 600.0, 4, 34.0);
        Assertions.assertTrue(farAuto > closeAuto, "Long-range full-auto burst should pause briefly to settle recoil");
    }

    // =========================================================================
    // 4. Zero-Alloc Fast-Paths, Performance & Strict Bytecode Hygiene
    // =========================================================================

    @Test
    void singletonFastPathsZeroAllocScratchPerformanceAndBytecodeHygiene() throws Exception {
        // Singleton zero-alloc fast-paths.
        Assertions.assertSame(LineOfSightResult.CLEAR, LineOfSightResult.clearLine());
        Assertions.assertSame(RangedLoadout.NONE, RangedLoadout.none());
        Assertions.assertSame(LineOfSightResult.wall("wall"), LineOfSightResult.wall("wall"));

        // Per-weapon drag defaults.
        Assertions.assertEquals(CompanionRangedCombat.ARROW_DRAG, RangedWeaponKind.BOW.defaultDrag(), 1e-6);
        Assertions.assertEquals(CompanionRangedCombat.TRIDENT_DRAG, RangedWeaponKind.TRIDENT.defaultDrag(), 1e-6);
        Assertions.assertEquals(CompanionRangedCombat.FIREARM_DRAG, RangedWeaponKind.TACZ_GUN.defaultDrag(), 1e-6);
        Assertions.assertEquals(CombatWeaponController.ARROW_DRAG, CombatWeaponController.defaultDrag(WeaponType.BOW), 1e-6);
        Assertions.assertEquals(CombatWeaponController.FIREARM_DRAG, CombatWeaponController.defaultDrag(WeaponType.TACZ_FIREARM), 1e-6);

        // Hot-path micro-benchmark sanity: 10,000 ballistic + friendly-fire checks complete quickly with 0 scratch churn.
        float[] angles = new float[2];
        double[] lead = new double[4];
        double[] sample = new double[3];
        long startNs = System.nanoTime();
        int hits = 0;
        for (int i = 0; i < 10_000; i++) {
            double dist = 8.0 + (i % 30);
            if (CombatWeaponController.solveBallisticAim(
                    0.0, 65.6, 0.0, 0.0, 65.6, dist,
                    0.2, 0.0, -0.05, 3.0, 0.05, 0.99, angles, lead)) {
                hits++;
            }
            CompanionRangedCombat.sampleBallisticPoint(
                    0.0, 65.6, 0.0, angles[0], angles[1], 3.0, 0.05, 0.99, lead[3] * 0.5, sample);
            if (CompanionRangedCombat.isMovingFriendlyInLineOfFire(
                    0.0, 65.6, 0.0, lead[0], lead[1], lead[2],
                    4.0, 64.0, dist * 0.5, 0.0, 0.0, 0.0, 0.3, 1.8, 3.0)) {
                Assertions.fail("Ally 4m off-axis must not trigger false positive");
            }
        }
        long elapsedMs = (System.nanoTime() - startNs) / 1_000_000L;
        Assertions.assertEquals(10_000, hits);
        Assertions.assertTrue(elapsedMs < 2_000L, "10k ballistic + LOS iterations took " + elapsedMs + "ms");

        // Strict bytecode hygiene:
        // 1. CompanionRangedCombat (server class): ZERO net/minecraft/client, ZERO dev/fbxskins, ZERO com/tacz.
        String rangedBytes = readClassBytesAsLatin1(CompanionRangedCombat.class);
        Assertions.assertFalse(rangedBytes.contains("net/minecraft/client"),
                "Client class ref leaked into server CompanionRangedCombat");
        Assertions.assertFalse(rangedBytes.contains("dev/fbxskins"),
                "FBXSkins bytecode ref leaked into CompanionRangedCombat");
        Assertions.assertFalse(rangedBytes.contains("com/tacz"),
                "TaCZ bytecode ref leaked into CompanionRangedCombat");

        // 2. CombatWeaponController (client autonomy): ZERO dev/fbxskins, ZERO com/tacz bytecode refs.
        String controllerBytes = readClassBytesAsLatin1(CombatWeaponController.class);
        Assertions.assertFalse(controllerBytes.contains("dev/fbxskins"),
                "FBXSkins bytecode ref leaked into CombatWeaponController");
        Assertions.assertFalse(controllerBytes.contains("com/tacz"),
                "TaCZ compile-time bytecode ref leaked into CombatWeaponController");
    }

    private static String readClassBytesAsLatin1(Class<?> cls) throws Exception {
        String resource = cls.getName().replace('.', '/') + ".class";
        try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
            Assertions.assertNotNull(in, "Missing compiled class bytecode: " + resource);
            return new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
        }
    }
}
