package com.oalgocraft.mind.autonomy;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine.DrowningAction;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine.FallSaveAction;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine.LavaFireAction;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine.OffhandChoice;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine.PotionRole;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine.ReflexDecision;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine.ReflexInput;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine.ReflexKind;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine.SuffocationAction;
import java.io.InputStream;
import java.lang.management.ManagementFactory;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Unit, zero-GC allocation, and sub-tick latency regression tests for Wave 15 Track 5
 * ({@code w15-survival-reflex-opt}) in {@link SurvivalReflexEngine}.
 */
class SurvivalReflexEngineOptimizationTest {
    private static final double EPS = 1e-4;

    @BeforeEach
    void setUp() {
        MindContext.get().resetForTests();
        SurvivalReflexEngine.clearRegistryCaches();
    }

    @AfterEach
    void tearDown() {
        SurvivalReflexEngine.clearRegistryCaches();
        MindContext.get().resetForTests();
    }

    // -------------------------------------------------------------------------
    // 1. Fall Save: MLG Water / Elytra / Feather Falling / Nether / Pre-arm
    // -------------------------------------------------------------------------

    @Test
    void fallDamageCalculationRespectsFeatherFallingProtectionCapSlowFallingAndBlocks() {
        // Raw unenchanted 10-block fall -> 7.0 HP
        assertEquals(7.0f, SurvivalReflexEngine.estimateFallDamage(10.0, 0, 0, false, 1.0), EPS);
        // Safe 3-block fall -> 0.0 HP
        assertEquals(0.0f, SurvivalReflexEngine.estimateFallDamage(3.0, 0, 0, false, 1.0), EPS);
        // Slow Falling -> 0.0 HP from any height
        assertEquals(0.0f, SurvivalReflexEngine.estimateFallDamage(250.0, 0, 0, true, 1.0), EPS);
        // Feather Falling IV (12 EPF = 48% reduction) on 13-block fall (raw 10) -> 5.2 HP
        assertEquals(5.2f, SurvivalReflexEngine.estimateFallDamage(13.0, 4, 0, false, 1.0), EPS);
        // Feather Falling IV + Protection IV x4 (12+16=28 -> capped at 20 EPF = 80% reduction)
        assertEquals(2.0f, SurvivalReflexEngine.estimateFallDamage(13.0, 4, 16, false, 1.0), EPS);
        // Hay bale reduces fall damage by 80% (multiplier 0.2)
        assertEquals(0.2, SurvivalReflexEngine.landingBlockMitigationFactor("minecraft:hay_block"), EPS);
        assertEquals(0.2, SurvivalReflexEngine.landingBlockMitigationFactor("MINECRAFT:HONEY_BLOCK"), EPS);
        assertEquals(0.5, SurvivalReflexEngine.landingBlockMitigationFactor("minecraft:red_bed"), EPS);
        assertEquals(0.0, SurvivalReflexEngine.landingBlockMitigationFactor("minecraft:water"), EPS);
        assertEquals(0.0, SurvivalReflexEngine.landingBlockMitigationFactor("minecraft:slime_block"), EPS);
        assertEquals(0.0, SurvivalReflexEngine.landingBlockMitigationFactor("minecraft:cobweb"), EPS);
        assertEquals(0.0, SurvivalReflexEngine.landingBlockMitigationFactor("minecraft:powder_snow"), EPS);
        assertEquals(1.0, SurvivalReflexEngine.landingBlockMitigationFactor("minecraft:stone"), EPS);
        // 13-block fall onto hay bale (raw 10 * 0.2 = 2.0) with FF IV (48% red) -> 1.04 HP
        assertEquals(1.04f, SurvivalReflexEngine.estimateFallDamage(13.0, 4, 0, false, 0.2), EPS);

        // Velocity-aware ticks-to-impact: terminal velocity hits much sooner than fresh fall
        int slowTicks = SurvivalReflexEngine.estimateTicksToGround(6.0, -0.2);
        int fastTicks = SurvivalReflexEngine.estimateTicksToGround(6.0, -2.5);
        assertTrue(fastTicks < slowTicks && fastTicks <= 3,
                "Fast fall must report urgent impact ticks (fast=" + fastTicks + ", slow=" + slowTicks + ")");
        assertEquals(0, SurvivalReflexEngine.estimateTicksToGround(0.0, -1.0));
    }

    @Test
    void fallSaveElevatesElytraFeatherFallPreArmAndNetherFallbacks() {
        ReflexInput in = new ReflexInput();
        ReflexDecision out = new ReflexDecision();

        // 1. Feather Falling IV + Protection IV on a short 5.5-block total fall -> 0.5 HP -> skip MLG!
        in.reset();
        in.onGround = false;
        in.fallDistance = 4.5;
        in.distanceToGround = 1.0;
        in.velocityY = -0.6;
        in.featherFallingLevel = 4;
        in.generalProtectionLevels = 16;
        in.hasWaterBucket = true;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(FallSaveAction.NONE, out.fallAction, "Feather Falling IV + Prot IV should skip wasteful MLG on tiny fall");

        // 2. Same Feather Falling IV + Prot IV on a 25-block fall -> 4.4 HP -> DOES trigger MLG water!
        in.fallDistance = 22.0;
        in.distanceToGround = 3.0;
        in.velocityY = -1.6;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(FallSaveAction.WATER_BUCKET, out.fallAction);
        assertEquals(ReflexKind.FALL_MLG_PLACE, out.primaryReflex);

        // 3. Two-phase pre-arm: 7.5 blocks above ground at moderate speed -> PRE_ARM_MLG before impact tick!
        in.reset();
        in.onGround = false;
        in.fallDistance = 6.0;
        in.distanceToGround = 7.5;
        in.velocityY = -0.9;
        in.hasWaterBucket = true;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(FallSaveAction.PRE_ARM_MLG, out.fallAction);
        assertEquals(ReflexKind.FALL_PRE_ARM_MLG, out.primaryReflex);

        // 4. Equipped Elytra saves deep drop / void even with no ground below (distanceToGround = -1)
        in.reset();
        in.onGround = false;
        in.fallDistance = 8.0;
        in.distanceToGround = -1.0;
        in.velocityY = -1.2;
        in.hasEquippedElytra = true;
        in.hasWaterBucket = true;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(FallSaveAction.ELYTRA_DEPLOY, out.fallAction);
        assertEquals(ReflexKind.FALL_ELYTRA_SAVE, out.primaryReflex);

        // 5. Inventory Elytra swaps in and deploys on high drop >= 10 blocks
        in.hasEquippedElytra = false;
        in.hasInventoryElytra = true;
        in.fallDistance = 12.0;
        in.distanceToGround = -1.0;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(FallSaveAction.ELYTRA_SWAP_AND_DEPLOY, out.fallAction);
        assertEquals(ReflexKind.FALL_ELYTRA_SAVE, out.primaryReflex);

        // 6. Nether skips water bucket (evaporates!) and uses Powder Snow / Hay / Cobweb
        in.reset();
        in.onGround = false;
        in.isNether = true;
        in.fallDistance = 9.0;
        in.distanceToGround = 3.0;
        in.velocityY = -1.1;
        in.hasWaterBucket = true;
        in.hasPowderSnow = true;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(FallSaveAction.POWDER_SNOW, out.fallAction, "Nether must not pick water bucket");

        // 7. Slow Falling potion fallback when no ground MLG or Elytra is available
        in.hasWaterBucket = false;
        in.hasPowderSnow = false;
        in.hasSlowFallingPotion = true;
        in.distanceToGround = 8.0;
        in.fallDistance = 10.0;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(FallSaveAction.SLOW_FALLING_POTION, out.fallAction);
        assertEquals(ReflexKind.FALL_SLOW_FALLING_POTION, out.primaryReflex);

        // 8. Active Slow Falling effect suppresses fall save completely
        in.hasSlowFalling = true;
        in.hasWaterBucket = true;
        in.isNether = false;
        in.distanceToGround = 2.0;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(FallSaveAction.NONE, out.fallAction);
    }

    // -------------------------------------------------------------------------
    // 2. Suffocation, Lava/Fire & Drowning Recovery
    // -------------------------------------------------------------------------

    @Test
    void suffocationRecoveryFollowsFastestEscapePriority() {
        // 0-tick crouch clearance beats everything
        assertEquals(SuffocationAction.CROUCH_ESCAPE,
                SurvivalReflexEngine.evaluateSuffocationRecovery(true, false, true, true, true));
        // Adjacent open exit beats breaking block
        assertEquals(SuffocationAction.STEP_OUT,
                SurvivalReflexEngine.evaluateSuffocationRecovery(true, false, false, true, true));
        // Buried in gravel/sand with no open exit -> break head block
        assertEquals(SuffocationAction.BREAK_HEAD_BLOCK,
                SurvivalReflexEngine.evaluateSuffocationRecovery(true, false, false, false, true));
        // Unbreakable block -> jump escape
        assertEquals(SuffocationAction.JUMP_ESCAPE,
                SurvivalReflexEngine.evaluateSuffocationRecovery(true, false, false, false, false));
        // Creative/Spectator or not in wall -> NONE
        assertEquals(SuffocationAction.NONE,
                SurvivalReflexEngine.evaluateSuffocationRecovery(true, true, true, true, true));
        assertEquals(SuffocationAction.NONE,
                SurvivalReflexEngine.evaluateSuffocationRecovery(false, false, true, true, true));
    }

    @Test
    void lavaFireAndDrowningRespectStatusEffectsAndNetherRules() {
        // Cosmetic fire with Fire Resistance active -> NONE (no water waste or movement hijack)
        assertEquals(LavaFireAction.NONE,
                SurvivalReflexEngine.evaluateLavaFireEscape(
                        false, true, false, true, false, true, 20f, 20f, true, true, true, true));
        // In lava WITH Fire Resistance -> still evacuate to solid bank without wasting water/potions
        assertEquals(LavaFireAction.EVACUATE_TO_SOLID,
                SurvivalReflexEngine.evaluateLavaFireEscape(
                        true, true, false, true, false, true, 20f, 20f, true, true, false, true));
        // Overworld lava without Fire Res -> water bucket first
        assertEquals(LavaFireAction.PLACE_WATER,
                SurvivalReflexEngine.evaluateLavaFireEscape(
                        true, true, false, true, false, false, 16f, 20f, true, true, true, true));
        // Nether lava without Fire Res -> skips water, uses Fire Resistance potion immediately!
        assertEquals(LavaFireAction.USE_FIRE_RES_POTION,
                SurvivalReflexEngine.evaluateLavaFireEscape(
                        true, true, false, true, true, false, 16f, 20f, true, true, false, true));

        // Drowning skipped when Water Breathing / Conduit Power active
        assertEquals(DrowningAction.NONE,
                SurvivalReflexEngine.evaluateDrowningRecovery(
                        20, 300, 80, true, false, true, false, true, true, true, true));
        // Ceiling blocked with open column -> seek open column
        assertEquals(DrowningAction.SEEK_OPEN_COLUMN,
                SurvivalReflexEngine.evaluateDrowningRecovery(
                        60, 300, 80, true, false, false, false, true, true, false, true));
        // Critically low air & sealed ceiling -> Water Breathing potion, or break ceiling if no potion
        assertEquals(DrowningAction.USE_WATER_BREATHING_POTION,
                SurvivalReflexEngine.evaluateDrowningRecovery(
                        30, 300, 80, true, false, false, true, true, false, true, true));
        assertEquals(DrowningAction.BREAK_CEILING,
                SurvivalReflexEngine.evaluateDrowningRecovery(
                        30, 300, 80, true, false, false, true, true, false, false, true));
    }

    // -------------------------------------------------------------------------
    // 3. Smart Food & Potion Priority (Never Waste Golden Apples / Potions)
    // -------------------------------------------------------------------------

    @Test
    void smartFoodAndPotionPriorityNeverWastesGapplesOrPotionsOnMinorScrapes() {
        // Regular foods (even apple & melon slice) strictly outrank Golden Apple when healthy
        double apple = SurvivalReflexEngine.chooseBestFoodScore("minecraft:apple", 4, 2.4f, false, false);
        double melon = SurvivalReflexEngine.chooseBestFoodScore("minecraft:melon_slice", 2, 1.2f, false, false);
        double gappleHealthy = SurvivalReflexEngine.chooseBestFoodScore("minecraft:golden_apple", 4, 9.6f, false, false);
        double notchHealthy = SurvivalReflexEngine.chooseBestFoodScore("minecraft:enchanted_golden_apple", 4, 9.6f, false, false);
        double rotten = SurvivalReflexEngine.chooseBestFoodScore("minecraft:rotten_flesh", 4, 0.8f, false, false);
        assertTrue(apple > melon && melon > gappleHealthy && gappleHealthy > notchHealthy && notchHealthy > rotten,
                "Expected apple > melon > gapple > enchanted_gapple > rotten when healthy");

        // Minor scrapes (16/20 or 12/20 HP, safe) strictly conserve Golden Apple & Enchanted Golden Apple
        assertTrue(SurvivalReflexEngine.shouldConservePremiumFood(
                "minecraft:golden_apple", 16f, 20f, 12, false, false, false, false));
        assertTrue(SurvivalReflexEngine.shouldConservePremiumFood(
                "minecraft:golden_apple", 12f, 20f, 12, false, false, false, false));
        assertTrue(SurvivalReflexEngine.shouldConservePremiumFood(
                "minecraft:enchanted_golden_apple", 9f, 20f, 14, true, false, false, false));
        // Already regenerating at 8/20 HP -> conserve second Golden Apple
        assertTrue(SurvivalReflexEngine.shouldConservePremiumFood(
                "minecraft:golden_apple", 8f, 20f, 14, true, false, false, true));
        // Genuine critical danger (5/20 HP in combat) -> unleash Golden Apple & Enchanted Golden Apple!
        assertFalse(SurvivalReflexEngine.shouldConservePremiumFood(
                "minecraft:golden_apple", 5f, 20f, 18, true, false, false, false));
        assertFalse(SurvivalReflexEngine.shouldConservePremiumFood(
                "minecraft:enchanted_golden_apple", 4f, 20f, 18, true, false, false, false));

        // Context-aware food scorer: minor scrape chooses bread over gapple; critical HP chooses gapple over steak
        double breadMinor = SurvivalReflexEngine.chooseBestFoodScore(
                "minecraft:bread", 5, 6.0f, false, 14f, 20f, 12, false, false, false, false);
        double gappleMinor = SurvivalReflexEngine.chooseBestFoodScore(
                "minecraft:golden_apple", 4, 9.6f, false, 14f, 20f, 12, false, false, false, false);
        assertTrue(breadMinor > gappleMinor, "Minor scrape must choose bread over Golden Apple");

        double steakCrit = SurvivalReflexEngine.chooseBestFoodScore(
                "minecraft:cooked_beef", 8, 12.8f, false, 5f, 20f, 14, true, false, false, false);
        double gappleCrit = SurvivalReflexEngine.chooseBestFoodScore(
                "minecraft:golden_apple", 4, 9.6f, false, 5f, 20f, 14, true, false, false, false);
        assertTrue(gappleCrit > steakCrit, "Critical low HP in danger must prioritize Golden Apple");

        // Emergency potion classification & anti-waste guards
        assertEquals(PotionRole.FIRE_RESISTANCE,
                SurvivalReflexEngine.classifyPotionRole("minecraft:splash_potion", "minecraft:long_fire_resistance"));
        assertEquals(PotionRole.INSTANT_HEALTH,
                SurvivalReflexEngine.classifyPotionRole("minecraft:potion", "minecraft:strong_healing"));
        assertEquals(PotionRole.MILK_CURE,
                SurvivalReflexEngine.classifyPotionRole("minecraft:milk_bucket", ""));

        // Never waste Instant Health / Regen on minor scrape (16/20 or 14/20 HP)
        assertTrue(SurvivalReflexEngine.scoreEmergencyPotion(
                PotionRole.INSTANT_HEALTH, true, 16f, 20f, true, false, false, false, false, false, false, false, false, false) <= 0.0);
        assertTrue(SurvivalReflexEngine.scoreEmergencyPotion(
                PotionRole.REGENERATION, false, 15f, 20f, true, false, false, false, false, false, false, false, false, false) <= 0.0);
        // Never drink Milk in lava while Fire Resistance is active!
        assertTrue(SurvivalReflexEngine.scoreEmergencyPotion(
                PotionRole.MILK_CURE, false, 8f, 20f, true, true, true, true, false, false, false, false, false, true) <= 0.0);
        // Splash healing beats drinkable healing at critical HP
        double splashHeal = SurvivalReflexEngine.scoreEmergencyPotion(
                PotionRole.INSTANT_HEALTH, true, 5f, 20f, true, false, false, false, false, false, false, false, false, false);
        double drinkHeal = SurvivalReflexEngine.scoreEmergencyPotion(
                PotionRole.INSTANT_HEALTH, false, 5f, 20f, true, false, false, false, false, false, false, false, false, false);
        assertTrue(splashHeal > drinkHeal && drinkHeal > 0.0);
    }

    // -------------------------------------------------------------------------
    // 4. Clean, Oscillation-Free Shield / Totem Offhand Management
    // -------------------------------------------------------------------------

    @Test
    void offhandManagementConservesTotemsOnMinorScrapesAndNeverOscillates() {
        // 1. Healthy / minor scrape (16/20 HP) facing skeleton with BOTH Shield & Totem -> SHIELD!
        assertEquals(OffhandChoice.SHIELD, SurvivalReflexEngine.chooseOffhandItem(
                16f, 20f, 10f, 6f, true, true, true, false, false, false,
                true, true, false, false, true, false));
        // Even if holding Totem at healthy HP (18/20) facing skeleton -> switch to SHIELD to block!
        assertEquals(OffhandChoice.SHIELD, SurvivalReflexEngine.chooseOffhandItem(
                18f, 20f, 10f, 6f, true, true, true, false, false, false,
                true, true, true, false, false, false));

        // 2. Minor scrape safe (15/20 HP, no danger, only Totem available, empty offhand) -> KEEP (don't equip totem!)
        assertEquals(OffhandChoice.KEEP, SurvivalReflexEngine.chooseOffhandItem(
                15f, 20f, 10f, 6f, true, false, false, false, false, false,
                true, false, false, false, true, false));

        // 3. Critical HP (5/20) -> TOTEM immediately even when holding Shield!
        assertEquals(OffhandChoice.TOTEM, SurvivalReflexEngine.chooseOffhandItem(
                5f, 20f, 10f, 6f, true, true, true, false, false, false,
                true, true, false, true, false, false));

        // 4. Fatal fall imminent -> TOTEM immediately!
        ReflexInput in = new ReflexInput().reset();
        ReflexDecision out = new ReflexDecision();
        in.onGround = false;
        in.fallDistance = 26.0;
        in.distanceToGround = 2.5;
        in.velocityY = -2.2;
        in.health = 14.0f;
        in.hasTotem = true;
        in.hasShield = true;
        in.holdingShieldInOffhand = true;
        in.offhandEmpty = false;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(OffhandChoice.TOTEM, out.offhandChoice, "Fatal fall without MLG must urgently equip Totem");
        assertTrue(out.urgentOffhandSwap, "Emergency Totem swap must bypass periodic cooldown (<1 tick)");

        // 5. Mathematical fixed-point / zero-oscillation check across full HP x threat x offhand matrix
        float[] hps = {2f, 5f, 6f, 8f, 10f, 14f, 20f};
        boolean[] bools = {false, true};
        for (float hp : hps) {
            for (boolean danger : bools) {
                for (boolean shieldBlock : bools) {
                    for (boolean lethal : bools) {
                        for (boolean lava : bools) {
                            for (boolean preferTotem : bools) {
                                boolean holdTotem = false;
                                boolean holdShield = false;
                                boolean empty = true;
                                OffhandChoice first = SurvivalReflexEngine.chooseOffhandItem(
                                        hp, 20f, 10f, 6f, preferTotem, danger, shieldBlock, lethal, lava, false,
                                        true, true, holdTotem, holdShield, empty, false);
                                if (first == OffhandChoice.TOTEM) {
                                    holdTotem = true;
                                    empty = false;
                                } else if (first == OffhandChoice.SHIELD) {
                                    holdShield = true;
                                    empty = false;
                                }
                                OffhandChoice second = SurvivalReflexEngine.chooseOffhandItem(
                                        hp, 20f, 10f, 6f, preferTotem, danger, shieldBlock, lethal, lava, false,
                                        true, true, holdTotem, holdShield, empty, false);
                                assertEquals(OffhandChoice.KEEP, second,
                                        "Offhand choice oscillated (first=" + first + ", second=" + second
                                                + ") for hp=" + hp + ", danger=" + danger + ", shieldBlock=" + shieldBlock
                                                + ", lethal=" + lethal + ", lava=" + lava + ", preferTotem=" + preferTotem);
                            }
                        }
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 5. Unified Priority, Zero-GC Allocation Proof & <1 Tick Latency Bound
    // -------------------------------------------------------------------------

    @Test
    void unifiedReflexPriorityAndZeroAllocSubTickEvaluation() {
        ReflexInput in = new ReflexInput();
        ReflexDecision out = new ReflexDecision();

        // Priority test: Fall > Suffocation > Lava > Drowning > Combat > Potion > Eat > Torch
        in.reset();
        in.onGround = false;
        in.fallDistance = 12.0;
        in.distanceToGround = 2.0;
        in.velocityY = -1.2;
        in.hasWaterBucket = true;
        in.inWall = true;
        in.headBlockBreakable = true;
        in.onFire = true;
        in.hasActiveThreat = true;
        in.threatDistance = 3.0;
        in.health = 5.0f;
        in.hasTotem = true;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(ReflexKind.FALL_MLG_PLACE, out.primaryReflex);
        assertEquals(OffhandChoice.TOTEM, out.offhandChoice);

        // Remove fall -> Suffocation wins over Lava/Fire/Combat
        in.onGround = true;
        in.fallDistance = 0.0;
        in.velocityY = 0.0;
        in.inLava = true;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(ReflexKind.SUFFOCATION_RECOVERY, out.primaryReflex);

        // Remove suffocation -> Lava/Fire wins over Drowning/Combat
        in.inWall = false;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(ReflexKind.LAVA_FIRE_ESCAPE, out.primaryReflex);

        // Remove lava/fire, enter water with low air -> Drowning wins over Combat
        in.inLava = false;
        in.onFire = false;
        in.inWater = true;
        in.airSupply = 25;
        SurvivalReflexEngine.evaluateReflexes(in, out);
        assertEquals(ReflexKind.DROWNING_RESCUE, out.primaryReflex);

        // Zero-GC & <1 tick latency proof via ThreadMXBean
        java.lang.management.ThreadMXBean base = ManagementFactory.getThreadMXBean();
        boolean canMeasureAlloc = (base instanceof com.sun.management.ThreadMXBean sunBean)
                && sunBean.isThreadAllocatedMemorySupported();
        com.sun.management.ThreadMXBean sun = canMeasureAlloc ? (com.sun.management.ThreadMXBean) base : null;
        if (sun != null && !sun.isThreadAllocatedMemoryEnabled()) {
            sun.setThreadAllocatedMemoryEnabled(true);
        }

        // Warmup past C2 compile threshold
        long sink = 0L;
        for (int i = 0; i < 20_000; i++) {
            sink += runZeroGcKernelIteration(in, out, i);
        }

        long minAllocated = Long.MAX_VALUE;
        long bestWindowNanos = Long.MAX_VALUE;
        final int iterations = 10_000;
        for (int w = 0; w < 5; w++) {
            long allocBefore = sun != null ? sun.getCurrentThreadAllocatedBytes() : 0L;
            long t0 = System.nanoTime();
            for (int i = 0; i < iterations; i++) {
                sink += runZeroGcKernelIteration(in, out, i);
            }
            long elapsed = System.nanoTime() - t0;
            long allocDelta = sun != null ? (sun.getCurrentThreadAllocatedBytes() - allocBefore) : 0L;
            if (allocDelta < minAllocated) minAllocated = allocDelta;
            if (elapsed < bestWindowNanos) bestWindowNanos = elapsed;
        }
        assertNotEquals(Long.MIN_VALUE, sink);
        if (sun != null) {
            assertEquals(0L, minAllocated,
                    "Expected strictly 0 B allocated across 10,000 reflex evaluations + policy checks, got " + minAllocated);
        }
        // Even 10,000 full evaluations must finish well inside ONE single 50 ms game tick!
        double perEvalMicros = (bestWindowNanos / 1000.0) / iterations;
        assertTrue(bestWindowNanos < 50_000_000L,
                "10,000 reflex evaluations exceeded 1 tick (50 ms): elapsed=" + (bestWindowNanos / 1e6) + " ms");
        assertTrue(perEvalMicros < 50.0,
                "Single reflex evaluation must be << 1 tick (50,000 us), got " + perEvalMicros + " us");
    }

    private static long runZeroGcKernelIteration(ReflexInput in, ReflexDecision out, int i) {
        int mode = i & 7;
        in.reset();
        switch (mode) {
            case 0 -> { // Falling MLG
                in.onGround = false;
                in.fallDistance = 12.0;
                in.distanceToGround = 2.5;
                in.velocityY = -1.4;
                in.hasWaterBucket = true;
                in.hasTotem = true;
            }
            case 1 -> { // Elytra over void
                in.onGround = false;
                in.fallDistance = 10.0;
                in.distanceToGround = -1.0;
                in.velocityY = -1.5;
                in.hasEquippedElytra = true;
            }
            case 2 -> { // Suffocation
                in.inWall = true;
                in.headBlockBreakable = true;
            }
            case 3 -> { // Nether lava + Fire Res potion
                in.isNether = true;
                in.inLava = true;
                in.onFire = true;
                in.health = 11.0f;
                in.hasFireResSplash = true;
                in.hasTotem = true;
            }
            case 4 -> { // Drowning with ceiling blocked
                in.inWater = true;
                in.airSupply = 35;
                in.drowningCeilingBlocked = true;
                in.hasOpenWaterColumn = true;
            }
            case 5 -> { // Minor scrape with skeleton threat + shield + totem + gapple + steak
                in.health = 16.0f;
                in.foodLevel = 13;
                in.hasActiveThreat = true;
                in.threatDistance = 5.0;
                in.threatShieldable = true;
                in.hasShield = true;
                in.hasTotem = true;
                in.hasNormalFood = true;
                in.hasPremiumFood = true;
            }
            case 6 -> { // Critical HP healing potion + totem
                in.health = 4.5f;
                in.hasActiveThreat = true;
                in.threatDistance = 3.5;
                in.hasInstantHealthSplash = true;
                in.hasTotem = true;
            }
            default -> { // Idle dark cave torch
                in.blockLight = 0;
                in.hasTorches = true;
                in.allowAutoTorch = true;
            }
        }
        SurvivalReflexEngine.evaluateReflexes(in, out);
        // Also exercise zero-GC ASCII string classifiers in the hot loop
        boolean harmful = SurvivalReflexEngine.isHarmfulFoodId("MINECRAFT:ROTTEN_FLESH");
        boolean drink = SurvivalReflexEngine.isDrinkItemId("ToughAsNails:Purified_Water_Bottle");
        boolean torch = SurvivalReflexEngine.isTorchItemId("minecraft:soul_torch");
        double score = SurvivalReflexEngine.chooseBestFoodScore("MINECRAFT:GOLDEN_APPLE", 4, 9.6f, false, 16f, 20f, 14, false, false, false, false);
        boolean shield = SurvivalReflexEngine.shouldRaiseShield("SKELETON", 6.0, 8.0, false, false);
        boolean danger = SurvivalReflexEngine.isDangerAudioSound("minecraft:entity.creeper.primed", "DANGER");
        return out.primaryReflex.ordinal()
                + out.offhandChoice.ordinal()
                + (harmful ? 1 : 0)
                + (drink ? 2 : 0)
                + (torch ? 4 : 0)
                + (shield ? 8 : 0)
                + (danger ? 16 : 0)
                + (long) score;
    }

    // -------------------------------------------------------------------------
    // 6. RPC Config Parity & Bytecode Hygiene
    // -------------------------------------------------------------------------

    @Test
    void configureAndStatusRpcsExposeNewTogglesAndPreserveDefaults() throws Exception {
        SurvivalReflexEngine engine = new SurvivalReflexEngine();
        MindContext ctx = MindContext.get();
        engine.registerRpcs(ctx);

        JsonObject status = ctx.getRpc("survival.status").orElseThrow().handle(new JsonObject());
        assertTrue(status.get("ok").getAsBoolean());
        JsonObject cfg = status.getAsJsonObject("config");
        assertTrue(cfg.get("elytraSave").getAsBoolean());
        assertTrue(cfg.get("suffocationRescue").getAsBoolean());
        assertTrue(cfg.get("potionReflex").getAsBoolean());
        assertEquals(SurvivalReflexEngine.DEFAULT_FOOD_THRESHOLD, cfg.get("foodThreshold").getAsInt());

        JsonObject update = new JsonObject();
        update.addProperty("elytraSave", false);
        update.addProperty("suffocationRescue", false);
        update.addProperty("potionReflex", false);
        JsonObject updated = ctx.getRpc("survival.configure").orElseThrow().handle(update);
        assertTrue(updated.get("ok").getAsBoolean());
        JsonObject updatedCfg = updated.getAsJsonObject("config");
        assertFalse(updatedCfg.get("elytraSave").getAsBoolean());
        assertFalse(updatedCfg.get("suffocationRescue").getAsBoolean());
        assertFalse(updatedCfg.get("potionReflex").getAsBoolean());
    }

    @Test
    void survivalReflexBytecodeHasZeroFbxSkinsOrTaczDependencies() throws Exception {
        String resource = SurvivalReflexEngine.class.getName().replace('.', '/') + ".class";
        try (InputStream is = SurvivalReflexEngine.class.getClassLoader().getResourceAsStream(resource)) {
            assertNotNull(is, "Missing SurvivalReflexEngine.class bytecode");
            String raw = new String(is.readAllBytes(), StandardCharsets.ISO_8859_1);
            assertFalse(raw.contains("dev/fbxskins/"), "SurvivalReflexEngine must have ZERO dev/fbxskins/ refs");
            assertFalse(raw.contains("com/tacz/"), "SurvivalReflexEngine must have ZERO com/tacz/ refs");
        }
    }
}
