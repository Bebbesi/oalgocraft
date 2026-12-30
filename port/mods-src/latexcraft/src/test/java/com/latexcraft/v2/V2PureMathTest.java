package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.ModIds;
import com.latexcraft.v2.LatexV2Contracts.BossPhase;
import com.latexcraft.v2.LatexV2Contracts.TankLiquidType;
import com.latexcraft.v2.LatexV2Contracts.TankSize;
import com.latexcraft.v2.client.fx.CoatingFxState;
import com.latexcraft.v2.client.fx.CoatingFxState.CoatingKind;
import com.latexcraft.v2.cross.CrossPose;
import com.latexcraft.v2.cross.CrossPoseMath;
import com.latexcraft.v2.cross.CrossPoseMath.DismountOffset;
import com.latexcraft.v2.cross.CrossPoseMath.PoseTransform;
import com.latexcraft.v2.dimension.PortalFrameMath;
import com.latexcraft.v2.dimension.PortalFrameMath.DetectedFrame;
import com.latexcraft.v2.dimension.PortalFrameMath.IntPos;
import com.latexcraft.v2.dimension.PortalFrameMath.PortalAxis;
import com.latexcraft.v2.dimension.PortalFrameMath.SafeLandingPlan;
import com.latexcraft.v2.effect.EffectMathV2;
import com.latexcraft.v2.effect.EffectMathV2.DamageCategory;
import com.latexcraft.v2.entity.boss.LeviathanPhaseMath;
import com.latexcraft.v2.tank.LatexTankTier;
import com.latexcraft.v2.tree.LatexTreeMath;
import com.latexcraft.v2.utility.ShowerBowlLogic;
import com.latexcraft.v2.utility.ShowerBowlLogic.BowlFillType;
import com.latexcraft.v2.utility.ShowerBowlLogic.BowlTransition;
import com.latexcraft.v2.utility.ShowerBowlLogic.IntOffset;
import com.latexcraft.v2.utility.ShowerBowlLogic.ShowerLiquidType;
import com.latexcraft.v2.vacbed.VacbedLogic;
import com.latexcraft.v2.weapon.bolas.BolasCageMath;
import com.latexcraft.v2.weapon.bolas.BolasCageMath.CageDimensions;
import com.latexcraft.v2.weapon.rope.RopeStakeMath;
import com.latexcraft.v2.weapon.rope.RopeStakeMath.StakePlacement;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import net.minecraft.core.Direction;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive pure-Java JUnit 5 suite exercising all 12 LatexCraft v2.0 deterministic math,
 * state-machine, and contract helpers without booting Minecraft registries.
 */
class V2PureMathTest {

    // -------------------------------------------------------------------------
    // 1. ModIdsV2 & LatexV2Contracts
    // -------------------------------------------------------------------------

    @Test
    void modIdsV2CountsUniquenessAndDisjointFromV1() {
        assertEquals(45, ModIdsV2.ARCH_EXPANSION_BLOCK_IDS.size(), "Expected 45 Phase-2 architectural expansion block IDs");
        assertEquals(26, ModIdsV2.NATURE_EXPANSION_BLOCK_IDS.size(), "Expected 26 Phase-3 natural expansion block IDs");
        assertEquals(29, ModIdsV2.V61_EXPANSION_BLOCK_IDS.size(), "Expected 29 Wave v1.0.61 block IDs");
        assertEquals(13, ModIdsV2.V62_EXPANSION_BLOCK_IDS.size(), "Expected 13 Wave v1.0.62 block IDs");
        assertEquals(13, ModIdsV2.V63_EXPANSION_BLOCK_IDS.size(), "Expected 13 Wave v1.0.63 block IDs");
        assertEquals(22, ModIdsV2.V64_EXPANSION_BLOCK_IDS.size(), "Expected 22 Wave v1.0.64 block IDs");
        assertEquals(20, ModIdsV2.V65_EXPANSION_BLOCK_IDS.size(), "Expected 20 Wave v1.0.65 block IDs");
        assertEquals(20, ModIdsV2.V66_EXPANSION_BLOCK_IDS.size(), "Expected 20 Wave v1.0.66 block IDs");
        assertEquals(10, ModIdsV2.V67_EXPANSION_BLOCK_IDS.size(), "Expected 10 Wave v1.0.67 block IDs");
        assertEquals(261, ModIdsV2.BLOCK_IDS.size(), "Expected 261 v2..v9 block IDs");
        assertEquals(257, ModIdsV2.PLACEABLE_BLOCK_ITEM_IDS.size(), "Expected 257 placeable v2..v9 block-item IDs");
        assertEquals(6, ModIdsV2.FLUID_IDS.size(), "Expected 6 v2 fluid IDs");
        assertEquals(135, ModIdsV2.STANDALONE_ITEM_IDS.size(), "Expected 135 v2..v9 standalone item IDs");
        assertEquals(66, ModIdsV2.ENTITY_IDS.size(), "Expected 66 v2..v9 entity IDs");
        assertEquals(5, ModIdsV2.MOB_EFFECT_IDS.size(), "Expected 5 v2 MobEffect IDs");
        assertEquals(153, ModIdsV2.WORLDGEN_IDS.size(), "Expected 153 v2..v9 worldgen IDs (1 dim + 12 biomes + 140 structures)");
        assertEquals(131, ModIdsV2.SOUND_IDS.size(), "Expected 131 v2..v9 sound IDs");
        assertEquals(392, ModIdsV2.ALL_V2_ITEM_IDS.size(), "Expected 392 total v2..v9 item IDs");

        Set<String> v1Ids = Set.copyOf(ModIds.ALL_CANONICAL_IDS);
        Set<String> seen = new HashSet<>();
        for (String id : ModIdsV2.ALL_V2_CANONICAL_IDS) {
            assertTrue(ModIdsV2.isValidPath(id), "Invalid v2 path: " + id);
            assertTrue(seen.add(id), "Duplicate v2 canonical ID: " + id);
            assertFalse(v1Ids.contains(id), "v2 ID collides with v1 ModIds: " + id);
            assertEquals(ModIdsV2.MOD_ID + ":" + id, ModIdsV2.full(id));
            assertEquals(id, ModIdsV2.id(id).getPath());
        }
        assertFalse(ModIdsV2.isValidPath(null));
        assertFalse(ModIdsV2.isValidPath("Bad-Path"));
    }

    @Test
    void contractsTankCapacitiesEnumsAndHelpers() {
        assertEquals(4_000, LatexV2Contracts.TANK_CAPACITY_SMALL_MB);
        assertEquals(16_000, LatexV2Contracts.TANK_CAPACITY_MEDIUM_MB);
        assertEquals(64_000, LatexV2Contracts.TANK_CAPACITY_LARGE_MB);
        assertEquals(256_000, LatexV2Contracts.TANK_CAPACITY_GIANT_MB);
        assertEquals(30, LatexV2Contracts.LATEX_TREE_TAP_MULTIPLIER);

        // TankSize capacities match constants
        assertEquals(4_000, TankSize.SMALL.capacityMb());
        assertEquals(16_000, TankSize.MEDIUM.capacityMb());
        assertEquals(64_000, TankSize.LARGE.capacityMb());
        assertEquals(256_000, TankSize.GIANT.capacityMb());

        // TankLiquidType lookup & fill status
        assertFalse(TankLiquidType.EMPTY.isFilled());
        assertTrue(TankLiquidType.BLACK_LATEX.isFilled());
        assertTrue(TankLiquidType.WHITE_LATEX.isFilled());
        assertTrue(TankLiquidType.GOO.isFilled());
        assertEquals(TankLiquidType.BLACK_LATEX, TankLiquidType.fromName("black_latex"));
        assertEquals(TankLiquidType.WHITE_LATEX, TankLiquidType.fromName(ModIdsV2.WHITE_LIQUID_LATEX));
        assertEquals(TankLiquidType.GOO, TankLiquidType.fromName("GOO"));
        assertEquals(TankLiquidType.EMPTY, TankLiquidType.fromName(null));

        // Contract CrossPose cycle
        LatexV2Contracts.CrossPose p = LatexV2Contracts.CrossPose.X_SPREAD;
        for (int i = 0; i < 4; i++) {
            p = p.next();
        }
        assertEquals(LatexV2Contracts.CrossPose.X_SPREAD, p);
        assertEquals(LatexV2Contracts.CrossPose.KNEELING, LatexV2Contracts.CrossPose.fromName("kneeling"));
        assertEquals(LatexV2Contracts.CrossPose.X_SPREAD, LatexV2Contracts.CrossPose.fromName("unknown"));

        // BossPhase thresholds
        assertEquals(BossPhase.PHASE_1_AWAKENED, BossPhase.fromHealthFraction(1.0f));
        assertEquals(BossPhase.PHASE_1_AWAKENED, BossPhase.fromHealthFraction(0.67f));
        assertEquals(BossPhase.PHASE_2_SURGE, BossPhase.fromHealthFraction(0.66f));
        assertEquals(BossPhase.PHASE_2_SURGE, BossPhase.fromHealthFraction(0.34f));
        assertEquals(BossPhase.PHASE_3_ABYSSAL_APEX, BossPhase.fromHealthFraction(0.33f));
        assertEquals(BossPhase.PHASE_3_ABYSSAL_APEX, BossPhase.fromHealthFraction(0.0f));

        // Clamps & fill stages
        assertEquals(4, LatexV2Contracts.clampRopeStakeCount(1));
        assertEquals(5, LatexV2Contracts.clampRopeStakeCount(5));
        assertEquals(6, LatexV2Contracts.clampRopeStakeCount(99));

        assertEquals(0.0f, LatexV2Contracts.tankFillFraction(0, 4000), 1e-6f);
        assertEquals(0.5f, LatexV2Contracts.tankFillFraction(2000, 4000), 1e-6f);
        assertEquals(1.0f, LatexV2Contracts.tankFillFraction(9999, 4000), 1e-6f);
        assertEquals(0, LatexV2Contracts.tankFillStage4(0, 4000));
        assertEquals(1, LatexV2Contracts.tankFillStage4(1, 4000));
        assertEquals(2, LatexV2Contracts.tankFillStage4(2000, 4000));
        assertEquals(4, LatexV2Contracts.tankFillStage4(4000, 4000));
    }

    // -------------------------------------------------------------------------
    // 2. EffectMathV2
    // -------------------------------------------------------------------------

    @Test
    void effectMathCoatingDurationIntensityAndDamageMitigation() {
        assertEquals(900, EffectMathV2.stackCoatingDuration(400, 500));
        assertEquals(EffectMathV2.MAX_COATING_DURATION_TICKS,
                EffectMathV2.stackCoatingDuration(Integer.MAX_VALUE, 500));
        assertEquals(0, EffectMathV2.stackCoatingDuration(-50, -10));

        assertEquals(0.0f, EffectMathV2.coatingIntensity(0, 100), 1e-6f);
        assertEquals(1.0f, EffectMathV2.coatingIntensity(100, 100), 1e-6f);
        assertEquals(1.0f, EffectMathV2.coatingIntensity(25, 100), 1e-6f);
        assertEquals(0.5f, EffectMathV2.coatingIntensity(12, 96), 1e-4f);

        // Mitigation scales with amplifier and respects floors
        assertTrue(EffectMathV2.computeBlackGooDamageMultiplier(2)
                < EffectMathV2.computeBlackGooDamageMultiplier(0));
        assertTrue(EffectMathV2.computeWhiteGooDamageMultiplier(0, DamageCategory.LIGHTNING)
                < EffectMathV2.computeWhiteGooDamageMultiplier(0, DamageCategory.GENERIC));
        assertTrue(EffectMathV2.computeRubberscreenDamageMultiplier(0, DamageCategory.GOO_HAZARD)
                < EffectMathV2.computeRubberscreenDamageMultiplier(0, DamageCategory.GENERIC));

        float stacked = EffectMathV2.combineDamageMultipliers(0.3f, 0.3f, 0.3f);
        assertEquals(EffectMathV2.MIN_COMBINED_DAMAGE_MULTIPLIER, stacked, 1e-6f);
        assertEquals(1.0f, EffectMathV2.combineDamageMultipliers(), 1e-6f);

        // Rubberscreen bonuses & shimmer
        assertEquals(4.0f, EffectMathV2.computeRubberscreenAbsorption(0), 1e-6f);
        assertEquals(12.0f, EffectMathV2.computeRubberscreenAbsorption(99), 1e-6f);
        assertEquals(2.0, EffectMathV2.computeRubberscreenArmorBonus(0), 1e-6);
        assertTrue(EffectMathV2.computeRubberscreenSpeedBonus(1) > EffectMathV2.computeRubberscreenSpeedBonus(0));
        float shimmer = EffectMathV2.computeRubberscreenShimmerAlpha(200, 400, 1.0f);
        assertTrue(shimmer > 0.0f && shimmer <= LatexV2Contracts.RUBBERSCREEN_MAX_OVERLAY_ALPHA);
        assertEquals(0.0f, EffectMathV2.computeRubberscreenShimmerAlpha(0, 400, 1.0f), 1e-6f);
        assertTrue(EffectMathV2.computeCoatingHealIntervalTicks(4) >= 15);
    }

    @Test
    void effectMathBoundPullCagedVelocityAndTeleportBlocking() {
        // Inside slack radius -> zero pull
        EffectMathV2.Vec3d inside = EffectMathV2.computeBoundPullVector(
                1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.75, 0);
        assertEquals(0.0, inside.length(), 1e-9);

        // Outside slack radius -> pulls inward toward anchor (negative X)
        EffectMathV2.Vec3d outside = EffectMathV2.computeBoundPullVector(
                5.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.75, 1);
        assertTrue(outside.x() < 0.0, "Pull must point toward anchor");
        assertTrue(outside.length() > 0.0 && outside.length() <= EffectMathV2.MAX_BOUND_PULL_SPEED + 1e-6);

        // Tension damage & tick cadence
        assertEquals(0.0f, EffectMathV2.computeBoundTensionDamage(1.5, 1.75, 0), 1e-6f);
        float dmg = EffectMathV2.computeBoundTensionDamage(4.0, 1.75, 1);
        assertTrue(dmg > 0.0f && dmg <= 4.0f);
        assertFalse(EffectMathV2.shouldTickBoundTension(0, 0));
        assertTrue(EffectMathV2.shouldTickBoundTension(40, 0));

        // Caged velocity locks X/Z and upward jump, preserves downward settle
        EffectMathV2.Vec3d jumpLocked = EffectMathV2.computeCagedVelocity(0.42);
        assertEquals(0.0, jumpLocked.x(), 1e-9);
        assertEquals(0.0, jumpLocked.y(), 1e-9);
        assertEquals(0.0, jumpLocked.z(), 1e-9);
        EffectMathV2.Vec3d falling = EffectMathV2.computeCagedVelocity(-0.25);
        assertEquals(-0.25, falling.y(), 1e-9);

        // Teleport block preserves admin commands
        assertTrue(EffectMathV2.shouldBlockTeleport(true, false));
        assertFalse(EffectMathV2.shouldBlockTeleport(true, true));
        assertFalse(EffectMathV2.shouldBlockTeleport(false, false));
    }

    // -------------------------------------------------------------------------
    // 3. LatexTankTier
    // -------------------------------------------------------------------------

    @Test
    void latexTankTierCapacitiesFallInBoundsFillRatioAndIo() {
        assertEquals(4_000, LatexTankTier.SMALL.capacityMb());
        assertEquals(16_000, LatexTankTier.MEDIUM.capacityMb());
        assertEquals(64_000, LatexTankTier.LARGE.capacityMb());
        assertEquals(256_000, LatexTankTier.GIANT.capacityMb());

        for (LatexTankTier tier : LatexTankTier.values()) {
            assertEquals(tier, LatexTankTier.fromBlockId(tier.blockId()));
            assertEquals(0.0f, tier.fillRatio(0), 1e-6f);
            assertEquals(0.5f, tier.fillRatio(tier.capacityMb() / 2), 1e-5f);
            assertEquals(1.0f, tier.fillRatio(tier.capacityMb()), 1e-6f);
            assertEquals(0, tier.fillStage4(0));
            assertEquals(4, tier.fillStage4(tier.capacityMb()));

            // Liquid surface height & fall-in bounds
            assertEquals(0.0, tier.liquidSurfaceY(0), 1e-9);
            double halfY = tier.liquidSurfaceY(tier.capacityMb() / 2);
            double fullY = tier.liquidSurfaceY(tier.capacityMb());
            assertTrue(halfY > tier.minLiquidY() && halfY < fullY);
            assertEquals(tier.maxLiquidY(), fullY, 1e-6);

            assertFalse(tier.isInsideLiquidColumn(0.5, 0.3, 0.5, 0), "Empty tank cannot submerge");
            assertTrue(tier.isInsideLiquidColumn(0.5, 0.3, 0.5, tier.capacityMb()), "Center inside full tank");
            assertFalse(tier.isInsideLiquidColumn(0.5, 1.5, 0.5, tier.capacityMb()), "Above surface is outside");
            assertFalse(tier.isInsideLiquidColumn(0.01, 0.3, 0.01, tier.capacityMb()), "Corner outside cylinder");

            // Bucket I/O & comparator
            assertTrue(tier.canAcceptBucket(TankLiquidType.EMPTY, 0, TankLiquidType.BLACK_LATEX));
            assertTrue(tier.canAcceptBucket(TankLiquidType.BLACK_LATEX, 1000, TankLiquidType.BLACK_LATEX));
            assertFalse(tier.canAcceptBucket(TankLiquidType.BLACK_LATEX, 1000, TankLiquidType.WHITE_LATEX));
            assertFalse(tier.canAcceptBucket(TankLiquidType.BLACK_LATEX, tier.capacityMb(), TankLiquidType.BLACK_LATEX));

            assertFalse(tier.canFillEmptyBucket(TankLiquidType.EMPTY, 0));
            assertFalse(tier.canFillEmptyBucket(TankLiquidType.BLACK_LATEX, 500));
            assertTrue(tier.canFillEmptyBucket(TankLiquidType.BLACK_LATEX, 1000));

            assertEquals(0, tier.computeComparatorSignal(0));
            assertEquals(15, tier.computeComparatorSignal(tier.capacityMb()));
        }

        // Viscous buoyancy prevents soft-lock sink
        double dampedSink = LatexTankTier.applyViscousBuoyancyY(-0.5, true);
        assertTrue(dampedSink >= LatexTankTier.MAX_SINK_SPEED && dampedSink <= LatexTankTier.MAX_FLOAT_SPEED);
        assertEquals(-0.5, LatexTankTier.applyViscousBuoyancyY(-0.5, false), 1e-9);
    }

    // -------------------------------------------------------------------------
    // 4. VacbedLogic
    // -------------------------------------------------------------------------

    @Test
    void vacbedLogicPartnerCoordsMountCenterDismountAndIntervals() {
        // Facing NORTH (0, -1): foot at (10, 64, 20) -> head at (10, 64, 19)
        int[] head = VacbedLogic.headPos(10, 64, 20, 0, -1, false);
        assertEquals(10, head[0]);
        assertEquals(64, head[1]);
        assertEquals(19, head[2]);

        int[] foot = VacbedLogic.footPos(10, 64, 19, 0, -1, true);
        assertEquals(10, foot[0]);
        assertEquals(64, foot[1]);
        assertEquals(20, foot[2]);

        int[] offsetFromHead = VacbedLogic.partnerOffset(0, -1, true);
        assertEquals(0, offsetFromHead[0]);
        assertEquals(1, offsetFromHead[1]);

        double[] mount = VacbedLogic.mountCenter(10, 64, 19, 10, 64, 20);
        assertEquals(10.5, mount[0], 1e-9);
        assertEquals(64.0 + VacbedLogic.MOUNT_Y_OFFSET, mount[1], 1e-9);
        assertEquals(20.0, mount[2], 1e-9);

        // Facing yaw degrees across all 4 cardinals
        assertEquals(180.0f, VacbedLogic.facingYawDegrees(0, -1), 1e-6f);
        assertEquals(0.0f, VacbedLogic.facingYawDegrees(0, 1), 1e-6f);
        assertEquals(-90.0f, VacbedLogic.facingYawDegrees(1, 0), 1e-6f);
        assertEquals(90.0f, VacbedLogic.facingYawDegrees(-1, 0), 1e-6f);

        // 6 distinct dismount candidates + safe overhead fallback
        int[][] candidates = VacbedLogic.dismountCandidateOffsets(0, -1);
        assertEquals(6, candidates.length);
        Set<String> unique = new HashSet<>();
        for (int[] c : candidates) {
            assertTrue(unique.add(c[0] + "," + c[1]), "Duplicate dismount offset");
        }
        assertEquals(64.0 + VacbedLogic.DISMOUNT_Y_OFFSET, VacbedLogic.computeSafeDismountY(64.0), 1e-9);

        // Tick intervals
        assertFalse(VacbedLogic.shouldHealThisTick(0));
        assertTrue(VacbedLogic.shouldHealThisTick(VacbedLogic.HEAL_INTERVAL_TICKS));
        assertTrue(VacbedLogic.shouldFeedThisTick(VacbedLogic.FEED_INTERVAL_TICKS));
        assertTrue(VacbedLogic.shouldRefreshCoatingThisTick(1));
        assertTrue(VacbedLogic.shouldRefreshCoatingThisTick(VacbedLogic.COATING_REFRESH_INTERVAL_TICKS));
        assertTrue(VacbedLogic.shouldSpawnParticlesThisTick(VacbedLogic.PARTICLE_INTERVAL_TICKS));
    }

    // -------------------------------------------------------------------------
    // 5. CrossPose & CrossPoseMath (ALL 4 POSES!)
    // -------------------------------------------------------------------------

    @Test
    void crossPoseMathCoversAllFourPosesFacingsAndSafeDismount() {
        assertEquals(4, CrossPose.values().length, "St. Andrew's Cross must support exactly 4 poses");

        // Full 4-pose cycle + contract roundtrip
        CrossPose cur = CrossPose.X_SPREAD;
        Set<String> serialized = new HashSet<>();
        for (int i = 0; i < 4; i++) {
            assertTrue(serialized.add(cur.getSerializedName()));
            assertEquals(cur, CrossPose.byName(cur.getSerializedName()));
            assertEquals(cur, CrossPose.byOrdinal(cur.ordinal()));
            assertEquals(cur, CrossPose.fromContractPose(cur.toContractPose()));
            assertTrue(cur.translationKey().startsWith("block.latexcraft.st_andrews_cross.pose."));
            cur = CrossPoseMath.nextPose(cur);
        }
        assertEquals(CrossPose.X_SPREAD, cur);

        // Verify all 4 poses produce distinct geometric transforms
        PoseTransform xSpread = CrossPoseMath.computePoseTransform(CrossPose.X_SPREAD, Direction.NORTH);
        PoseTransform highSuspend = CrossPoseMath.computePoseTransform(CrossPose.HIGH_SUSPEND, Direction.NORTH);
        PoseTransform kneel = CrossPoseMath.computePoseTransform(CrossPose.KNEEL_RESTRAINT, Direction.NORTH);
        PoseTransform sideLean = CrossPoseMath.computePoseTransform(CrossPose.SIDE_LEAN, Direction.NORTH);

        assertTrue(highSuspend.offsetY() > xSpread.offsetY(), "HIGH_SUSPEND must sit higher than X_SPREAD");
        assertTrue(kneel.offsetY() < xSpread.offsetY(), "KNEEL_RESTRAINT must sit lower than X_SPREAD");
        assertTrue(kneel.crouchingVisual(), "KNEEL_RESTRAINT must enable crouching visual");
        assertFalse(xSpread.crouchingVisual());
        assertTrue(Math.abs(sideLean.bodyTiltRollDeg()) > 10.0f, "SIDE_LEAN must have visible roll tilt");
        assertNotEquals(xSpread.offsetX(), sideLean.offsetX(), "SIDE_LEAN must offset laterally");
        assertTrue(highSuspend.armSpreadDeg() > xSpread.armSpreadDeg());

        // Facing directions & wrapDegrees
        for (Direction dir : List.of(Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST)) {
            PoseTransform t = CrossPoseMath.computePoseTransform(CrossPose.X_SPREAD, dir);
            assertTrue(t.bodyYawDeg() >= -180.0f && t.bodyYawDeg() < 180.0f);
            List<DismountOffset> dismounts = CrossPoseMath.computeDismountCandidates(dir);
            assertEquals(6, dismounts.size());
            DismountOffset primary = CrossPoseMath.primaryDismountOffset(dir);
            assertEquals(dismounts.get(0), primary);
            // Primary dismount moves forward along facing vector
            assertEquals(0.5 + dir.getStepX() * CrossPoseMath.DISMOUNT_FORWARD_BLOCKS, primary.dx(), 1e-6);
            assertEquals(0.5 + dir.getStepZ() * CrossPoseMath.DISMOUNT_FORWARD_BLOCKS, primary.dz(), 1e-6);
        }
        assertEquals(Direction.NORTH, CrossPoseMath.normalizeHorizontal(Direction.UP));
        assertEquals(-180.0f, CrossPoseMath.wrapDegrees(180.0f), 1e-6f);
    }

    // -------------------------------------------------------------------------
    // 6. ShowerBowlLogic
    // -------------------------------------------------------------------------

    @Test
    void showerBowlLogicTankSearchPacingNozzleRotationAndBowlLifecycle() {
        List<IntOffset> offsets = ShowerBowlLogic.defaultTankSearchOffsets();
        assertEquals(ShowerBowlLogic.TANK_SEARCH_RANGE * 6, offsets.size());
        // Nearest-first monotonic Manhattan distance
        int prevDist = 0;
        for (IntOffset off : offsets) {
            assertTrue(off.manhattanDistance() >= prevDist);
            assertTrue(off.manhattanDistance() <= ShowerBowlLogic.TANK_SEARCH_RANGE);
            prevDist = off.manhattanDistance();
        }

        // Shower activation & pacing
        assertFalse(ShowerBowlLogic.isShowerEnabled(false, false));
        assertTrue(ShowerBowlLogic.isShowerEnabled(true, false));
        assertTrue(ShowerBowlLogic.isShowerEnabled(false, true));
        assertFalse(ShowerBowlLogic.isActivelySpraying(true, ShowerLiquidType.EMPTY));
        assertTrue(ShowerBowlLogic.isActivelySpraying(true, ShowerLiquidType.BLACK));
        assertTrue(ShowerBowlLogic.usesWhiteCoating(ShowerLiquidType.WHITE));
        assertFalse(ShowerBowlLogic.usesWhiteCoating(ShowerLiquidType.BLACK));
        assertEquals(ShowerLiquidType.GOO, ShowerLiquidType.fromTankLiquid(TankLiquidType.GOO));

        assertTrue(ShowerBowlLogic.shouldPulseHeal(ShowerBowlLogic.SHOWER_HEAL_INTERVAL_TICKS));
        assertFalse(ShowerBowlLogic.shouldPulseHeal(0));
        assertTrue(ShowerBowlLogic.shouldPlaySpraySound(0));
        assertTrue(ShowerBowlLogic.shouldRefreshEffects(ShowerBowlLogic.SHOWER_EFFECT_REFRESH_TICKS));

        // Nozzle rotation matches w5-bb-shower bounds
        double[] north = ShowerBowlLogic.rotateNozzlePxToBlockLocal(8.0, 10.15, 5.5, "north");
        double[] south = ShowerBowlLogic.rotateNozzlePxToBlockLocal(8.0, 10.15, 5.5, "south");
        double[] east = ShowerBowlLogic.rotateNozzlePxToBlockLocal(8.0, 10.15, 5.5, "east");
        double[] west = ShowerBowlLogic.rotateNozzlePxToBlockLocal(8.0, 10.15, 5.5, "west");
        assertEquals(0.5, north[0], 1e-6);
        assertEquals(5.5 / 16.0, north[2], 1e-6);
        assertEquals(1.0 - 5.5 / 16.0, south[2], 1e-6);
        assertEquals(1.0 - 5.5 / 16.0, east[0], 1e-6);
        assertEquals(5.5 / 16.0, west[0], 1e-6);

        // Pet bowl fill -> 4 sips -> empty
        assertEquals(6, BowlFillType.values().length);
        assertTrue(BowlFillType.BLACK_LATEX.isLatex());
        assertTrue(BowlFillType.WHITE_LATEX.isLatex());
        assertFalse(BowlFillType.KIBBLE.isLatex());

        BowlTransition filled = ShowerBowlLogic.tryFillBowl(BowlFillType.EMPTY, 0, BowlFillType.BLACK_LATEX);
        assertTrue(filled.changed());
        assertEquals(BowlFillType.BLACK_LATEX, filled.fill());
        assertEquals(ShowerBowlLogic.PET_BOWL_MAX_USES, filled.usesRemaining());

        // Cannot overwrite full bowl with different fill
        BowlTransition rejected = ShowerBowlLogic.tryFillBowl(filled.fill(), filled.usesRemaining(), BowlFillType.MILK);
        assertFalse(rejected.changed());

        BowlTransition state = filled;
        for (int i = 0; i < ShowerBowlLogic.PET_BOWL_MAX_USES; i++) {
            state = ShowerBowlLogic.trySipBowl(state.fill(), state.usesRemaining());
            assertTrue(state.changed());
        }
        assertEquals(BowlFillType.EMPTY, state.fill());
        assertEquals(0, state.usesRemaining());
        assertFalse(ShowerBowlLogic.trySipBowl(state.fill(), state.usesRemaining()).changed());
    }

    // -------------------------------------------------------------------------
    // 7. RopeStakeMath (4-6 radial steel stakes)
    // -------------------------------------------------------------------------

    @Test
    void ropeStakeMathRadialRingCountClampCordSagAndPinPull() {
        assertEquals(4, RopeStakeMath.clampStakeCount(2));
        assertEquals(4, RopeStakeMath.clampStakeCount(4));
        assertEquals(5, RopeStakeMath.clampStakeCount(5));
        assertEquals(6, RopeStakeMath.clampStakeCount(6));
        assertEquals(6, RopeStakeMath.clampStakeCount(12));

        for (int count : new int[]{4, 5, 6}) {
            List<StakePlacement> ring = RopeStakeMath.computeStakeRing(10.0, -4.0, count, 2.5, 0.25);
            assertEquals(count, ring.size());
            for (int i = 0; i < count; i++) {
                StakePlacement s = ring.get(i);
                assertEquals(i, s.index());
                double dist = Math.hypot(s.x() - 10.0, s.z() - (-4.0));
                assertEquals(2.5, dist, 1e-6, "Stake must sit on exact ring radius");
                assertEquals(RopeStakeMath.STAKE_OUTWARD_TILT_DEGREES, s.outwardTiltDeg(), 1e-6f);
            }
        }

        // Ground scan deltas start at 0 and cover +up / -down
        int[] deltas = RopeStakeMath.groundScanDeltas(2, 4);
        assertEquals(7, deltas.length);
        assertEquals(0, deltas[0]);
        assertEquals(1, deltas[1]);
        assertEquals(-1, deltas[2]);

        // Cord endpoints locked at t=0 and t=1, sags slightly at midpoint
        double sag = RopeStakeMath.computeTautCordSag(2.5, 2.5);
        assertTrue(sag >= 0.012 && sag <= 0.11);
        double amp = RopeStakeMath.computeQuiverAmplitude(1.0);
        assertTrue(amp > 0.0);
        assertEquals(1.0, RopeStakeMath.sampleTautCordY(1.0, 2.0, 0.0, sag, 0.5, amp), 1e-9);
        assertEquals(2.0, RopeStakeMath.sampleTautCordY(1.0, 2.0, 1.0, sag, 0.5, amp), 1e-9);
        assertTrue(RopeStakeMath.sampleTautCordY(1.5, 1.5, 0.5, sag, 0.0, 0.0) < 1.5);

        // Pin pull vector
        double[] inside = RopeStakeMath.computePinPullVector(0.5, 0.0, 0.0, 0.0, 0.0, 0.0, 1.35);
        assertEquals(0.0, inside[0], 1e-9);
        double[] outside = RopeStakeMath.computePinPullVector(4.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.35);
        assertTrue(outside[0] < 0.0, "Pin pull must pull target back toward anchor");
    }

    // -------------------------------------------------------------------------
    // 8. BolasCageMath
    // -------------------------------------------------------------------------

    @Test
    void bolasCageMathScalingTrajectorySlamPulseAndRescueBreak() {
        CageDimensions playerCage = BolasCageMath.computeCageDimensions(0.6f, 1.8f);
        assertTrue(playerCage.width() > 0.6f && playerCage.width() <= BolasCageMath.MAX_CAGE_WIDTH);
        assertTrue(playerCage.height() > 1.8f && playerCage.height() <= BolasCageMath.MAX_CAGE_HEIGHT);
        assertEquals(playerCage.scaleX(), playerCage.scaleZ(), 1e-6f);

        CageDimensions tinyCage = BolasCageMath.computeCageDimensions(0.1f, 0.2f);
        assertEquals(BolasCageMath.MIN_CAGE_WIDTH, tinyCage.width(), 1e-6f);
        assertEquals(BolasCageMath.MIN_CAGE_HEIGHT, tinyCage.height(), 1e-6f);

        CageDimensions hugeCage = BolasCageMath.computeCageDimensions(10.0f, 12.0f);
        assertEquals(BolasCageMath.MAX_CAGE_WIDTH, hugeCage.width(), 1e-6f);
        assertEquals(BolasCageMath.MAX_CAGE_HEIGHT, hugeCage.height(), 1e-6f);

        // Throw arc & spin
        BolasCageMath.Vec3d vel = BolasCageMath.computeArcVelocity(0.0f, 0.0f, BolasCageMath.BOLAS_THROW_SPEED, 0.1f);
        assertTrue(vel.z() > 0.0);
        BolasCageMath.Vec3d p5 = BolasCageMath.sampleArcPosition(vel, 5);
        BolasCageMath.Vec3d p20 = BolasCageMath.sampleArcPosition(vel, 20);
        assertTrue(p20.z() > p5.z());
        assertTrue(p20.y() < p5.y() + 1.0, "Gravity must curve trajectory downward");
        assertTrue(BolasCageMath.computeSpinAngleRad(10.0f) > BolasCageMath.computeSpinAngleRad(1.0f));

        // Duration, slam pulse, and rescue break
        assertEquals(BolasCageMath.DEFAULT_CAGE_DURATION_TICKS, BolasCageMath.clampCageDurationTicks(0));
        assertEquals(BolasCageMath.MIN_CAGE_DURATION_TICKS, BolasCageMath.clampCageDurationTicks(5));
        assertEquals(BolasCageMath.MAX_CAGE_DURATION_TICKS, BolasCageMath.clampCageDurationTicks(999));
        assertEquals(1.0f, BolasCageMath.computeRemainingFraction(0, 100), 1e-6f);
        assertEquals(0.0f, BolasCageMath.computeRemainingFraction(100, 100), 1e-6f);

        assertEquals(1.18f, BolasCageMath.computeSlamScalePulse(0.0f), 1e-6f);
        assertEquals(1.0f, BolasCageMath.computeSlamScalePulse(BolasCageMath.SLAM_PULSE_TICKS), 1e-6f);

        assertFalse(BolasCageMath.shouldSnapOnDamage(14.0f, 7.0f));
        assertTrue(BolasCageMath.shouldSnapOnDamage(14.0f, 14.0f));
        assertEquals(0.5f, BolasCageMath.computeCageDamageFraction(7.0f, 14.0f), 1e-6f);
    }

    // -------------------------------------------------------------------------
    // 9. LatexTreeMath (30x tap multiplier, canopy aura, fruit maturation)
    // -------------------------------------------------------------------------

    @Test
    void latexTreeMathThirtyXTapMultiplierCanopyAuraAndFruitGrowth() {
        assertEquals(30, LatexTreeMath.TAP_MULTIPLIER);
        assertEquals(30, LatexTreeMath.tapMultiplierFor(true));
        assertEquals(1, LatexTreeMath.tapMultiplierFor(false));
        assertEquals(750, LatexTreeMath.computeTapYieldMb(25, true));
        assertEquals(25, LatexTreeMath.computeTapYieldMb(25, false));
        assertEquals(0, LatexTreeMath.computeTapYieldMb(-10, true));
        assertEquals(Integer.MAX_VALUE, LatexTreeMath.computeTapYieldMb(Integer.MAX_VALUE, true));

        // Canopy detection requires both overhead leaves and nearby log
        assertTrue(LatexTreeMath.isUnderLatexCanopy(1, 1));
        assertFalse(LatexTreeMath.isUnderLatexCanopy(0, 3));
        assertFalse(LatexTreeMath.isUnderLatexCanopy(3, 0));

        // Aura charge & 2x decay
        int charged = LatexTreeMath.advanceAuraProgress(0, true, 80, 80);
        assertEquals(80, charged);
        assertTrue(LatexTreeMath.isAuraCharged(charged, 80));
        assertEquals(1.0f, LatexTreeMath.auraProgressFraction(charged, 80), 1e-6f);
        assertTrue(LatexTreeMath.shouldTriggerAuraPulse(80, 80, 40, 40));
        assertFalse(LatexTreeMath.shouldTriggerAuraPulse(40, 80, 40, 40));

        int decayed = LatexTreeMath.advanceAuraProgress(80, false, 15, 80);
        assertEquals(50, decayed, "Aura should decay at 2x speed outside canopy");

        // Fruit growth & spawning
        assertEquals(1, LatexTreeMath.computeNextFruitAge(0, 2, 0.1, 0.5));
        assertEquals(0, LatexTreeMath.computeNextFruitAge(0, 2, 0.8, 0.5));
        assertEquals(2, LatexTreeMath.computeNextFruitAge(2, 2, 0.0, 1.0));
        assertFalse(LatexTreeMath.isFruitRipe(1));
        assertTrue(LatexTreeMath.isFruitRipe(2));

        assertTrue(LatexTreeMath.shouldSpawnFruitUnderLeaf(true, false, 0.05, 0.2));
        assertFalse(LatexTreeMath.shouldSpawnFruitUnderLeaf(true, true, 0.05, 0.2));
        assertFalse(LatexTreeMath.shouldSpawnFruitUnderLeaf(false, false, 0.05, 0.2));
    }

    // -------------------------------------------------------------------------
    // 10. LeviathanPhaseMath (3 phases + guaranteed latex_tree_seeds drop!)
    // -------------------------------------------------------------------------

    @Test
    void leviathanPhaseMathThreePhasesEscalationAndGuaranteedSeedDrops() {
        BossPhase p1 = LeviathanPhaseMath.phaseForHealth(350.0, 350.0);
        BossPhase p2 = LeviathanPhaseMath.phaseForHealth(200.0, 350.0);
        BossPhase p3 = LeviathanPhaseMath.phaseForHealth(80.0, 350.0);
        assertEquals(BossPhase.PHASE_1_AWAKENED, p1);
        assertEquals(BossPhase.PHASE_2_SURGE, p2);
        assertEquals(BossPhase.PHASE_3_ABYSSAL_APEX, p3);
        assertTrue(LeviathanPhaseMath.didPhaseEscalate(p1, p2));
        assertTrue(LeviathanPhaseMath.didPhaseEscalate(p2, p3));
        assertFalse(LeviathanPhaseMath.didPhaseEscalate(p3, p2));

        // Escalating slam damage, radius, knockback, and faster cooldowns
        assertTrue(LeviathanPhaseMath.slamDamage(p3) > LeviathanPhaseMath.slamDamage(p2));
        assertTrue(LeviathanPhaseMath.slamDamage(p2) > LeviathanPhaseMath.slamDamage(p1));
        assertTrue(LeviathanPhaseMath.slamRadius(p3) > LeviathanPhaseMath.slamRadius(p1));
        assertTrue(LeviathanPhaseMath.slamCooldownTicks(p3) < LeviathanPhaseMath.slamCooldownTicks(p1));

        // Phase-gated special attacks
        assertEquals(0, LeviathanPhaseMath.snareBurstCooldownTicks(p1));
        assertTrue(LeviathanPhaseMath.snareBurstCooldownTicks(p2) > 0);
        assertEquals(0, LeviathanPhaseMath.shockwaveCooldownTicks(p2));
        assertTrue(LeviathanPhaseMath.shockwaveCooldownTicks(p3) > 0);
        assertTrue(LeviathanPhaseMath.gooRainRadius(p3) > 0.0);
        assertEquals(0.0, LeviathanPhaseMath.gooRainRadius(p1), 1e-9);

        // Add summon caps
        assertEquals(0, LeviathanPhaseMath.addsToSummon(p1, 0));
        assertEquals(2, LeviathanPhaseMath.addsToSummon(p2, 0));
        assertEquals(1, LeviathanPhaseMath.addsToSummon(p2, 1));
        assertEquals(0, LeviathanPhaseMath.addsToSummon(p2, 2));
        assertEquals(2, LeviathanPhaseMath.addsToSummon(p3, 1));

        // Radial falloff
        assertEquals(12.0f, LeviathanPhaseMath.falloffDamage(12.0f, 0.0, 5.0), 1e-5f);
        assertEquals(12.0f * 0.45f, LeviathanPhaseMath.falloffDamage(12.0f, 5.0, 5.0), 1e-4f);
        assertEquals(0.0f, LeviathanPhaseMath.falloffDamage(12.0f, 5.1, 5.0), 1e-6f);

        // Guaranteed latex_tree_seeds (2..4) and processed_latex_orb (4..8) drops across entire [0,1) range
        for (double r : new double[]{-0.1, 0.0, 0.25, 0.5, 0.75, 0.999, 1.5}) {
            int seeds = LeviathanPhaseMath.computeSeedDropCount(r);
            int orbs = LeviathanPhaseMath.computeOrbDropCount(r);
            assertTrue(seeds >= LeviathanPhaseMath.SEED_DROP_MIN && seeds <= LeviathanPhaseMath.SEED_DROP_MAX,
                    "Guaranteed latex_tree_seeds drop out of range [2..4]: " + seeds);
            assertTrue(orbs >= LeviathanPhaseMath.ORB_DROP_MIN && orbs <= LeviathanPhaseMath.ORB_DROP_MAX,
                    "Guaranteed processed_latex_orb drop out of range [4..8]: " + orbs);
        }
    }

    // -------------------------------------------------------------------------
    // 11. PortalFrameMath
    // -------------------------------------------------------------------------

    @Test
    void portalFrameMathDetectsValidFramesRejectsBrokenAndPlansSafeLanding() {
        // Build a 2x3 inner opening along X at origin (0, 64, 0), omitting corners (optional!)
        Set<IntPos> frame = new HashSet<>();
        Set<IntPos> interior = new HashSet<>();
        for (int w = 0; w < 2; w++) {
            frame.add(new IntPos(w, 63, 0));
            frame.add(new IntPos(w, 67, 0));
            for (int h = 0; h < 3; h++) {
                interior.add(new IntPos(w, 64 + h, 0));
            }
        }
        for (int h = 0; h < 3; h++) {
            frame.add(new IntPos(-1, 64 + h, 0));
            frame.add(new IntPos(2, 64 + h, 0));
        }

        Optional<DetectedFrame> detected = PortalFrameMath.detectAnyAxis(
                1, 65, 0,
                (x, y, z) -> frame.contains(new IntPos(x, y, z)),
                (x, y, z) -> interior.contains(new IntPos(x, y, z))
        );
        assertTrue(detected.isPresent(), "Valid 2x3 portal frame without corners must be detected");
        DetectedFrame df = detected.get();
        assertEquals(PortalAxis.X, df.axis());
        assertEquals(2, df.innerWidth());
        assertEquals(3, df.innerHeight());
        assertEquals(6, df.interiorCellCount());
        assertTrue(PortalFrameMath.isFrameStillIntact(
                df,
                (x, y, z) -> frame.contains(new IntPos(x, y, z)),
                (x, y, z) -> interior.contains(new IntPos(x, y, z))
        ));

        // Break one top frame block -> no longer intact & fails re-detection
        frame.remove(new IntPos(0, 67, 0));
        assertFalse(PortalFrameMath.isFrameStillIntact(
                df,
                (x, y, z) -> frame.contains(new IntPos(x, y, z)),
                (x, y, z) -> interior.contains(new IntPos(x, y, z))
        ));
        assertTrue(PortalFrameMath.detectAnyAxis(
                1, 65, 0,
                (x, y, z) -> frame.contains(new IntPos(x, y, z)),
                (x, y, z) -> interior.contains(new IntPos(x, y, z))
        ).isEmpty());

        // Safe landing Y finder & fallback
        int foundY = PortalFrameMath.calculateSafeLandingY(80, 0, 256, y -> y == 74, y -> y == 74);
        assertEquals(74, foundY);
        int fallbackY = PortalFrameMath.calculateSafeLandingY(80, 0, 256, y -> false, y -> false);
        assertEquals(PortalFrameMath.DEFAULT_FALLBACK_Y, fallbackY);

        // Safe landing plan generates solid floor, return portal, cleared air, and safe spawn
        SafeLandingPlan plan = PortalFrameMath.computeLandingPlan(10, 72, -5, PortalAxis.Z);
        assertNotNull(plan.returnPortal());
        assertEquals(PortalAxis.Z, plan.returnPortal().axis());
        assertTrue(plan.platformFloorCells().size() >= 25);
        assertEquals(6, plan.portalInteriorCells().size());
        assertFalse(plan.clearAirCells().isEmpty());
        assertEquals(72.0, plan.spawnY(), 1e-9);
    }

    // -------------------------------------------------------------------------
    // 12. CoatingFxState
    // -------------------------------------------------------------------------

    @Test
    void coatingFxStateVisualResolutionPriorityHudCapsAndDripCadence() {
        CoatingFxState none = CoatingFxState.resolve(false, false, false, false);
        assertSame(CoatingFxState.NONE, none);
        assertFalse(none.hasAnyVisual());
        assertFalse(none.hasShellOverlay());
        assertFalse(none.hasHudOverlay());
        assertFalse(none.shouldDrip(10));

        // Black latex coating
        CoatingFxState black = CoatingFxState.resolve(true, false, false, false);
        assertEquals(CoatingKind.BLACK_LATEX, black.primaryKind());
        assertTrue(black.hasShellOverlay());
        assertTrue(black.hasHudOverlay());
        assertTrue(black.dripIntervalTicks() >= CoatingFxState.MIN_DRIP_INTERVAL_TICKS
                && black.dripIntervalTicks() <= CoatingFxState.MAX_DRIP_INTERVAL_TICKS);
        assertTrue(black.shouldDrip(black.dripIntervalTicks()));

        // White latex coating
        CoatingFxState white = CoatingFxState.resolve(false, true, false, false);
        assertEquals(CoatingKind.WHITE_LATEX, white.primaryKind());
        assertTrue(white.hasShellOverlay());
        assertEquals(CoatingFxState.WHITE_DRIP_RGB, white.dripRgbColor());

        // Black takes priority over white; rubberscreen sheen layers cleanly on top
        CoatingFxState layered = CoatingFxState.resolve(true, true, true, true);
        assertEquals(CoatingKind.BLACK_LATEX, layered.primaryKind());
        assertTrue(layered.hasShellOverlay());
        assertTrue(layered.hasIridescentSheen());
        assertTrue(layered.hudVignetteAlpha() <= LatexV2Contracts.RUBBERSCREEN_MAX_OVERLAY_ALPHA + 1e-6f);

        // Standalone rubberscreen & caged rubber
        CoatingFxState screen = CoatingFxState.resolve(false, false, true, false);
        assertEquals(CoatingKind.IRIDESCENT_RUBBERSCREEN, screen.primaryKind());
        assertFalse(screen.hasShellOverlay());
        assertTrue(screen.hasIridescentSheen());

        CoatingFxState caged = CoatingFxState.resolve(false, false, false, true);
        assertEquals(CoatingKind.CAGED_RUBBER, caged.primaryKind());
        assertTrue(caged.hasHudOverlay());

        // ARGB helper sanity
        int irid = CoatingFxState.computeIridescentArgb(1.25f, 0.5f);
        assertTrue((irid >>> 24) > 0);
        assertEquals(0, CoatingFxState.computeHudBorderArgb(CoatingKind.NONE, 0.5f, 0.0f));
        assertNotEquals(0, CoatingFxState.computeHudBorderArgb(CoatingKind.BLACK_LATEX, 0.5f, 0.0f));
    }
}
