package com.oalgocraft.mind;

import com.oalgocraft.mind.companion.ai.CompanionAnimationController;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.AnimationEntry;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController.CompanionEmoteSnapshot;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController.EmoteDecision;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController.ExpressionWeightPlan;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController.Mood;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.CatalogItem;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.ModelCatalog;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for {@link CompanionAutoEmoteController}.
 *
 * <p>Verifies generic catalog expression lookup across different FBX avatars, combat/damage/low-HP/
 * praise/heal/task-complete emotion transitions with timed decay, contextual idle GoGoLoco poses
 * in STAY mode with smooth stand-up, and strict respect for {@code autoEmotes}, {@code autoIdlePose},
 * manual expression locks, and {@code poseLock}.
 */
class CompanionAutoEmoteControllerTest {

    private static final String FULL_AVATAR_JSON = """
            {
              "scale": 1.0,
              "menu": [
                {"path": "Expressions/Smile", "kind": "toggle", "group": "expr", "shapes": {"Smile": 1.0}},
                {"path": "Expressions/Happy", "kind": "toggle", "group": "expr", "shapes": {"Happy": 1.0}},
                {"path": "Expressions/Angry", "kind": "toggle", "group": "expr", "shapes": {"Angry": 1.0}},
                {"path": "Expressions/Sad", "kind": "toggle", "group": "expr", "shapes": {"Sad": 1.0}},
                {"path": "Expressions/Surprised", "kind": "toggle", "group": "expr", "shapes": {"Surprised": 1.0}},
                {"path": "Expressions/Blep", "kind": "toggle", "group": "expr", "shapes": {"Blep": 1.0}},
                {"path": "Expressions/Smirk", "kind": "toggle", "group": "expr", "shapes": {"Smirk": 1.0}},
                {"path": "Expressions/More/Blush", "kind": "toggle", "group": "expr", "shapes": {"Blush": 0.8}},
                {"path": "Expressions/More/Sleepy", "kind": "toggle", "group": "expr", "shapes": {"Sleepy": 0.9}},
                {"path": "Expressions/Eyes/Heart Eyes", "kind": "toggle", "shapes": {"HeartEyes": 1.0}},
                {"path": "Clothing/Top/Jacket", "kind": "toggle", "defaultOn": true, "show": ["JacketMesh"]}
              ]
            }
            """;

    private static final String MINIMAL_THIRD_PARTY_AVATAR_JSON = """
            {
              "scale": 1.0,
              "menu": [
                {"path": "Face/Mad", "kind": "toggle", "group": "face", "shapes": {"BrowsDown": 1.0}},
                {"path": "Face/Sad", "kind": "toggle", "group": "face", "shapes": {"BrowsUp": 1.0}},
                {"path": "Face/Smile", "kind": "toggle", "group": "face", "shapes": {"MouthSmile": 1.0}}
              ]
            }
            """;

    private static final String AZY_LIKE_AVATAR_JSON = """
            {
              "scale": 1.0,
              "menu": [
                {"path": "Expressions/Smile", "kind": "toggle", "group": "expr", "shapes": {"Smile": 1.0}},
                {"path": "Expressions/Happy", "kind": "toggle", "group": "expr", "shapes": {"Smile Some Teeth": 1.0}},
                {"path": "Expressions/Angry", "kind": "toggle", "group": "expr", "shapes": {"Angry": 1.0}},
                {"path": "Expressions/Sad", "kind": "toggle", "group": "expr", "shapes": {"Sad": 1.0}},
                {"path": "Expressions/Surprised", "kind": "toggle", "group": "expr", "shapes": {"Suprised": 1.0}},
                {"path": "Expressions/Blep", "kind": "toggle", "group": "expr", "shapes": {"Blep": 1.0}},
                {"path": "Expressions/OwO", "kind": "toggle", "group": "expr", "shapes": {"OwO": 1.0}},
                {"path": "Expressions/Smirk", "kind": "toggle", "group": "expr", "shapes": {"Spy Face": 1.0}},
                {"path": "Expressions/More/Laugh", "kind": "toggle", "group": "expr", "shapes": {"Laugh": 1.0}},
                {"path": "Expressions/More/Soft Smile", "kind": "toggle", "group": "expr", "shapes": {"Nagomi": 1.0}},
                {"path": "Expressions/More/Flirty (Ara)", "kind": "toggle", "group": "expr", "shapes": {"Ara": 1.0}},
                {"path": "Expressions/More/Pout", "kind": "toggle", "group": "expr", "shapes": {"CheekPuff": 1.0}},
                {"path": "Expressions/More/Blush", "kind": "toggle", "group": "expr", "shapes": {"Nagomi": 0.8, "EyeSquint": 0.25}},
                {"path": "Expressions/More/Sleepy", "kind": "toggle", "group": "expr", "shapes": {"Jitome": 0.9, "Nagomi": 0.35}},
                {"path": "Expressions/Eyes/Heart Eyes", "kind": "toggle", "shapes": {"Heart Eyes": 1.0}},
                {"path": "Expressions/Eyes/Wide Eyes", "kind": "toggle", "group": "expr_eyes", "shapes": {"EyeWide": 1.0}},
                {"path": "Expressions/Eyes/Squint", "kind": "toggle", "group": "expr_eyes", "shapes": {"EyeSquint": 1.0}},
                {"path": "Expressions/Eyes/Half-Lidded", "kind": "toggle", "group": "expr_eyes", "shapes": {"Jitome": 1.0}},
                {"path": "Expressions/Eyes/Fierce", "kind": "toggle", "group": "expr_eyes", "shapes": {"Fierce": 1.0}}
              ]
            }
            """;

    @AfterEach
    void tearDown() {
        CompanionAutoEmoteController.setExpressionWeightSink(null);
        CompanionAutoEmoteController.clearAllStates();
    }

    private static ModelCatalog fullCatalog() {
        return FbxModelCatalogReader.parseCatalog("demo_full", FULL_AVATAR_JSON, null);
    }

    private static ModelCatalog minimalCatalog() {
        return FbxModelCatalogReader.parseCatalog("demo_minimal", MINIMAL_THIRD_PARTY_AVATAR_JSON, null);
    }

    private static CompanionEmoteSnapshot baseSnapshot(UUID id) {
        return new CompanionEmoteSnapshot(
                id,
                CompanionProfile.ROLE_ASSISTANT,
                true,
                true,
                20,
                20.0f,
                20.0f,
                false,
                false,
                false,
                false,
                false,
                true,
                false,
                "",
                false,
                Map.of()
        );
    }

    @Test
    void genericCatalogLookupWorksAcrossDifferentAvatarsAndEmptyCatalog() {
        ModelCatalog full = fullCatalog();
        Assertions.assertEquals("Expressions/Angry",
                CompanionAutoEmoteController.resolveExpressionForMood(full, Mood.COMBAT).map(CatalogItem::path).orElse(""));
        Assertions.assertEquals("Expressions/Surprised",
                CompanionAutoEmoteController.resolveExpressionForMood(full, Mood.SURPRISED).map(CatalogItem::path).orElse(""));
        Assertions.assertEquals("Expressions/Sad",
                CompanionAutoEmoteController.resolveExpressionForMood(full, Mood.SAD).map(CatalogItem::path).orElse(""));
        Assertions.assertEquals("Expressions/Eyes/Heart Eyes",
                CompanionAutoEmoteController.resolveExpressionForMood(full, Mood.DELIGHTED).map(CatalogItem::path).orElse(""));
        Assertions.assertEquals("Expressions/Smile",
                CompanionAutoEmoteController.resolveExpressionForMood(full, Mood.HAPPY).map(CatalogItem::path).orElse(""));

        // Minimal third-party avatar using Face/Mad, Face/Sad, Face/Smile (no Heart Eyes / Surprised)
        ModelCatalog minimal = minimalCatalog();
        Assertions.assertEquals("Face/Mad",
                CompanionAutoEmoteController.resolveExpressionForMood(minimal, Mood.COMBAT).map(CatalogItem::path).orElse(""));
        Assertions.assertEquals("Face/Sad",
                CompanionAutoEmoteController.resolveExpressionForMood(minimal, Mood.SURPRISED).map(CatalogItem::path).orElse(""));
        Assertions.assertEquals("Face/Smile",
                CompanionAutoEmoteController.resolveExpressionForMood(minimal, Mood.DELIGHTED).map(CatalogItem::path).orElse(""));

        // Empty catalog gracefully returns empty
        Assertions.assertEquals(Optional.empty(),
                CompanionAutoEmoteController.resolveExpressionForMood(ModelCatalog.empty("none"), Mood.COMBAT));
    }

    @Test
    void combatTriggersAngryAndDecaysToNeutral() {
        UUID id = UUID.randomUUID();
        ModelCatalog catalog = fullCatalog();
        long t0 = 10_000L;

        CompanionEmoteSnapshot combatSnap = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_GUARD, true, true, 20,
                20.0f, 20.0f, true, false, true, false, false, true, false, "", false, Map.of());

        EmoteDecision d1 = CompanionAutoEmoteController.evaluate(combatSnap, catalog, t0);
        Assertions.assertEquals(Mood.COMBAT, d1.resolvedMood());
        Assertions.assertTrue(d1.expressionChanged());
        Assertions.assertEquals("Expressions/Angry", d1.expressionToEnable());
        Assertions.assertEquals("Expressions/Angry", CompanionAutoEmoteController.getActiveExpression(id));

        // Still within COMBAT_HOLD_MS after target disappears -> keeps Angry without redundant change
        CompanionEmoteSnapshot calmSnap = baseSnapshot(id);
        EmoteDecision d2 = CompanionAutoEmoteController.evaluate(calmSnap, catalog, t0 + 1_000L);
        Assertions.assertEquals(Mood.COMBAT, d2.resolvedMood());
        Assertions.assertFalse(d2.expressionChanged());

        // Past COMBAT_HOLD_MS -> cleanly decays back to neutral and clears Angry
        EmoteDecision d3 = CompanionAutoEmoteController.evaluate(
                calmSnap, catalog, t0 + CompanionAutoEmoteController.COMBAT_HOLD_MS + 500L);
        Assertions.assertEquals(Mood.NEUTRAL, d3.resolvedMood());
        Assertions.assertTrue(d3.expressionChanged());
        Assertions.assertEquals("Expressions/Angry", d3.expressionToClear());
        Assertions.assertEquals("", d3.expressionToEnable());
        Assertions.assertEquals("", CompanionAutoEmoteController.getActiveExpression(id));
    }

    @Test
    void damageTriggersSurprisedAndLowHealthSustainsSad() {
        UUID id = UUID.randomUUID();
        ModelCatalog catalog = fullCatalog();
        long t0 = 20_000L;

        CompanionAutoEmoteController.notifyDamaged(id, t0);
        CompanionEmoteSnapshot lowHpSnap = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_ASSISTANT, true, true, 20,
                6.0f, 20.0f, false, false, false, false, false, true, false, "", false, Map.of());

        // Acute damage burst -> Surprised first
        EmoteDecision d1 = CompanionAutoEmoteController.evaluate(lowHpSnap, catalog, t0 + 200L);
        Assertions.assertEquals(Mood.SURPRISED, d1.resolvedMood());
        Assertions.assertTrue(d1.expressionChanged());
        Assertions.assertEquals("Expressions/Surprised", d1.expressionToEnable());

        // After damage reaction expires while still < 35% HP -> transitions to Sad
        EmoteDecision d2 = CompanionAutoEmoteController.evaluate(
                lowHpSnap, catalog, t0 + CompanionAutoEmoteController.DAMAGE_REACTION_MS + 100L);
        Assertions.assertEquals(Mood.SAD, d2.resolvedMood());
        Assertions.assertTrue(d2.expressionChanged());
        Assertions.assertEquals("Expressions/Surprised", d2.expressionToClear());
        Assertions.assertEquals("Expressions/Sad", d2.expressionToEnable());

        // Healed back above 35% -> clears Sad and shows Smile
        long tHeal = t0 + CompanionAutoEmoteController.DAMAGE_REACTION_MS + 500L;
        CompanionAutoEmoteController.notifyHealed(id, tHeal);
        EmoteDecision d3 = CompanionAutoEmoteController.evaluate(baseSnapshot(id), catalog, tHeal + 50L);
        Assertions.assertEquals(Mood.HAPPY, d3.resolvedMood());
        Assertions.assertTrue(d3.expressionChanged());
        Assertions.assertEquals("Expressions/Sad", d3.expressionToClear());
        Assertions.assertEquals("Expressions/Smile", d3.expressionToEnable());
    }

    @Test
    void praiseGiftAndTaskCompleteDecayCleanlyToNeutral() {
        UUID id = UUID.randomUUID();
        ModelCatalog catalog = fullCatalog();
        long t0 = 30_000L;

        // Bilingual praise detection
        Assertions.assertTrue(CompanionAutoEmoteController.isPraiseMessage("Brava Kaira, ottimo lavoro!"));
        Assertions.assertTrue(CompanionAutoEmoteController.isPraiseMessage("Thank you so much, good job!"));
        Assertions.assertFalse(CompanionAutoEmoteController.isPraiseMessage("Mine 10 iron ore please"));

        // Gift / praise -> Heart Eyes (delighted)
        CompanionAutoEmoteController.notifyItemGifted(id, t0);
        EmoteDecision d1 = CompanionAutoEmoteController.evaluate(baseSnapshot(id), catalog, t0 + 100L);
        Assertions.assertEquals(Mood.DELIGHTED, d1.resolvedMood());
        Assertions.assertTrue(d1.expressionChanged());
        Assertions.assertEquals("Expressions/Eyes/Heart Eyes", d1.expressionToEnable());

        // Decay back to neutral after DELIGHTED_DECAY_MS
        EmoteDecision d2 = CompanionAutoEmoteController.evaluate(
                baseSnapshot(id), catalog, t0 + CompanionAutoEmoteController.DELIGHTED_DECAY_MS + 100L);
        Assertions.assertEquals(Mood.NEUTRAL, d2.resolvedMood());
        Assertions.assertTrue(d2.expressionChanged());
        Assertions.assertEquals("Expressions/Eyes/Heart Eyes", d2.expressionToClear());
        Assertions.assertEquals("", d2.expressionToEnable());

        // Task completed -> Smile (happy), then decays
        long tTask = t0 + 20_000L;
        CompanionAutoEmoteController.notifyTaskCompleted(id, tTask);
        EmoteDecision d3 = CompanionAutoEmoteController.evaluate(baseSnapshot(id), catalog, tTask + 100L);
        Assertions.assertEquals(Mood.HAPPY, d3.resolvedMood());
        Assertions.assertEquals("Expressions/Smile", d3.expressionToEnable());

        EmoteDecision d4 = CompanionAutoEmoteController.evaluate(
                baseSnapshot(id), catalog, tTask + CompanionAutoEmoteController.HAPPY_DECAY_MS + 100L);
        Assertions.assertEquals(Mood.NEUTRAL, d4.resolvedMood());
        Assertions.assertEquals("Expressions/Smile", d4.expressionToClear());
    }

    @Test
    void autoEmotesDisabledBlocksNewExpressionsAndClearsAutoAppliedOnce() {
        UUID id = UUID.randomUUID();
        ModelCatalog catalog = fullCatalog();
        long t0 = 40_000L;

        CompanionAutoEmoteController.notifyPraised(id, t0);
        EmoteDecision d1 = CompanionAutoEmoteController.evaluate(baseSnapshot(id), catalog, t0 + 100L);
        Assertions.assertEquals("Expressions/Eyes/Heart Eyes", d1.expressionToEnable());

        // Disable autoEmotes -> clears previously auto-applied expression once
        CompanionEmoteSnapshot disabledSnap = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_ASSISTANT, false, true, 20,
                5.0f, 20.0f, true, false, false, false, false, true, false, "", false, Map.of());
        EmoteDecision d2 = CompanionAutoEmoteController.evaluate(disabledSnap, catalog, t0 + 500L);
        Assertions.assertTrue(d2.expressionChanged());
        Assertions.assertEquals("Expressions/Eyes/Heart Eyes", d2.expressionToClear());
        Assertions.assertEquals("", d2.expressionToEnable());

        // Subsequent ticks while disabled -> zero changes even during combat/low HP
        EmoteDecision d3 = CompanionAutoEmoteController.evaluate(disabledSnap, catalog, t0 + 1_000L);
        Assertions.assertFalse(d3.expressionChanged());
    }

    @Test
    void manualExpressionLockAndTimedManualExpiryAreStrictlyRespected() {
        UUID id = UUID.randomUUID();
        ModelCatalog catalog = fullCatalog();
        long t0 = 50_000L;

        // Persistent manual lock
        CompanionAutoEmoteController.notifyManualExpression(id, "Expressions/Blep", 0, t0);
        Assertions.assertTrue(CompanionAutoEmoteController.isManualExpressionLocked(id, t0));
        Assertions.assertEquals("Expressions/Blep", CompanionAutoEmoteController.getActiveExpression(id));

        // Combat + low HP MUST NOT stomp manual lock
        CompanionEmoteSnapshot combatLowHp = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_ASSISTANT, true, true, 20,
                4.0f, 20.0f, true, false, false, false, false, true, false, "", false,
                Map.of("Expressions/Blep", 1.0f));
        EmoteDecision locked = CompanionAutoEmoteController.evaluate(combatLowHp, catalog, t0 + 1_000L);
        Assertions.assertFalse(locked.expressionChanged());
        Assertions.assertEquals("Expressions/Blep", CompanionAutoEmoteController.getActiveExpression(id));

        // Clearing manual lock allows auto-emotes to resume
        CompanionAutoEmoteController.clearManualExpression(id);
        Assertions.assertFalse(CompanionAutoEmoteController.isManualExpressionLocked(id, t0 + 1_500L));
        CompanionEmoteSnapshot clearedOverrides = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_ASSISTANT, true, true, 20,
                4.0f, 20.0f, true, false, false, false, false, true, false, "", false, Map.of());
        EmoteDecision resumed = CompanionAutoEmoteController.evaluate(clearedOverrides, catalog, t0 + 1_600L);
        Assertions.assertTrue(resumed.expressionChanged());
        Assertions.assertEquals("Expressions/Angry", resumed.expressionToEnable());

        // Timed manual expression (5s) holds then expires cleanly
        long tManual = t0 + 10_000L;
        CompanionAutoEmoteController.notifyManualExpression(id, "Expressions/Smirk", 5, tManual);
        EmoteDecision holding = CompanionAutoEmoteController.evaluate(baseSnapshot(id), catalog, tManual + 3_000L);
        Assertions.assertFalse(holding.expressionChanged());

        EmoteDecision expired = CompanionAutoEmoteController.evaluate(baseSnapshot(id), catalog, tManual + 5_500L);
        Assertions.assertTrue(expired.expressionChanged());
        Assertions.assertEquals("Expressions/Smirk", expired.expressionToClear());
        Assertions.assertFalse(CompanionAutoEmoteController.isManualExpressionLocked(id, tManual + 5_500L));
    }

    @Test
    void externalRadialWheelExpressionIsNeverStomped() {
        UUID id = UUID.randomUUID();
        ModelCatalog catalog = fullCatalog();
        long t0 = 60_000L;

        // Player toggled Expressions/Smirk directly via radial wheel without calling notifyManualExpression
        CompanionEmoteSnapshot radialSnap = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_ASSISTANT, true, true, 20,
                20.0f, 20.0f, true, false, false, false, false, true, false, "", false,
                Map.of("Expressions/Smirk", 1.0f));
        EmoteDecision d = CompanionAutoEmoteController.evaluate(radialSnap, catalog, t0);
        Assertions.assertFalse(d.expressionChanged());
    }

    @Test
    void contextualIdlePoseEntersAfterDelayAndStandsUpSmoothlyOnFollowOrCombat() {
        UUID id = UUID.randomUUID();
        ModelCatalog catalog = fullCatalog();
        long t0 = 70_000L;

        CompanionEmoteSnapshot staySnap = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_ASSISTANT, true, true, 15,
                20.0f, 20.0f, false, true, false, false, false, true, false, "", false, Map.of());

        // Start idle timer at t0
        EmoteDecision d0 = CompanionAutoEmoteController.evaluate(staySnap, catalog, t0);
        Assertions.assertFalse(d0.poseChanged());

        // 10s < 15s delay -> still standing
        EmoteDecision d1 = CompanionAutoEmoteController.evaluate(staySnap, catalog, t0 + 10_000L);
        Assertions.assertFalse(d1.poseChanged());

        // 15s reached -> enters contextual idle pose (sit_crossed for assistant cycle 0)
        EmoteDecision d2 = CompanionAutoEmoteController.evaluate(staySnap, catalog, t0 + 15_000L);
        Assertions.assertTrue(d2.poseChanged());
        Assertions.assertEquals("sit_crossed", d2.targetPose());
        Assertions.assertTrue(CompanionAutoEmoteController.isAutoIdlePoseActive(id));

        // Switch to FOLLOW mode -> smoothly stands up ("")
        CompanionEmoteSnapshot followSnap = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_ASSISTANT, true, true, 15,
                20.0f, 20.0f, false, false, true, false, false, true, false, "sit_crossed", false, Map.of());
        EmoteDecision d3 = CompanionAutoEmoteController.evaluate(followSnap, catalog, t0 + 18_000L);
        Assertions.assertTrue(d3.poseChanged());
        Assertions.assertEquals("", d3.targetPose());
        Assertions.assertFalse(CompanionAutoEmoteController.isAutoIdlePoseActive(id));

        // Second STAY cycle rotates to next contextual pose (stand_relaxed)
        CompanionAutoEmoteController.evaluate(staySnap, catalog, t0 + 20_000L);
        EmoteDecision d4 = CompanionAutoEmoteController.evaluate(staySnap, catalog, t0 + 35_000L);
        Assertions.assertTrue(d4.poseChanged());
        Assertions.assertEquals("stand_relaxed", d4.targetPose());
    }

    @Test
    void poseLockAndAutoIdleOffAndManualPoseAreStrictlyRespected() {
        UUID id = UUID.randomUUID();
        ModelCatalog catalog = fullCatalog();
        long t0 = 80_000L;

        // 1. poseLock=true prevents entering idle pose
        CompanionEmoteSnapshot lockedStay = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_GUARD, true, true, 10,
                20.0f, 20.0f, false, true, false, false, false, true, false, "", true, Map.of());
        CompanionAutoEmoteController.evaluate(lockedStay, catalog, t0);
        EmoteDecision dLocked = CompanionAutoEmoteController.evaluate(lockedStay, catalog, t0 + 20_000L);
        Assertions.assertFalse(dLocked.poseChanged());

        // 2. autoIdlePose=false prevents entering idle pose
        CompanionEmoteSnapshot idleOffStay = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_GUARD, true, false, 10,
                20.0f, 20.0f, false, true, false, false, false, true, false, "", false, Map.of());
        CompanionAutoEmoteController.evaluate(idleOffStay, catalog, t0 + 25_000L);
        EmoteDecision dOff = CompanionAutoEmoteController.evaluate(idleOffStay, catalog, t0 + 45_000L);
        Assertions.assertFalse(dOff.poseChanged());

        // 3. Enter auto idle pose (guard -> stand_relaxed), then player enables poseLock -> must NOT stand up on FOLLOW!
        CompanionEmoteSnapshot guardStay = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_GUARD, true, true, 10,
                20.0f, 20.0f, false, true, false, false, false, true, false, "", false, Map.of());
        CompanionAutoEmoteController.evaluate(guardStay, catalog, t0 + 50_000L);
        EmoteDecision entered = CompanionAutoEmoteController.evaluate(guardStay, catalog, t0 + 60_000L);
        Assertions.assertTrue(entered.poseChanged());
        Assertions.assertEquals("stand_relaxed", entered.targetPose());

        CompanionEmoteSnapshot lockedFollow = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_GUARD, true, true, 10,
                20.0f, 20.0f, false, false, true, true, false, true, false, "stand_relaxed", true, Map.of());
        EmoteDecision respectLock = CompanionAutoEmoteController.evaluate(lockedFollow, catalog, t0 + 62_000L);
        Assertions.assertFalse(respectLock.poseChanged());

        // 4. Manual pose notification prevents auto-idle from standing up a player-chosen pose
        CompanionAutoEmoteController.notifyManualPose(id, "lay_cozy");
        CompanionEmoteSnapshot manualMove = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_GUARD, true, true, 10,
                20.0f, 20.0f, false, false, true, true, false, true, false, "lay_cozy", false, Map.of());
        EmoteDecision respectManual = CompanionAutoEmoteController.evaluate(manualMove, catalog, t0 + 65_000L);
        Assertions.assertFalse(respectManual.poseChanged());
    }

    @Test
    void allSupportedExpressionHintsResolveToSmoothWeightMapsAcrossAvatars() {
        String richAvatarJson = """
                {
                  "scale": 1.0,
                  "menu": [
                    {"path": "Expressions/Happy", "kind": "toggle", "group": "expr", "shapes": {"Happy": 1.0}},
                    {"path": "Expressions/Smile", "kind": "toggle", "group": "expr", "shapes": {"Smile": 1.0}},
                    {"path": "Expressions/Soft Smile", "kind": "toggle", "group": "expr", "shapes": {"SoftSmile": 0.7}},
                    {"path": "Expressions/Laugh", "kind": "toggle", "group": "expr", "shapes": {"Laugh": 1.0}},
                    {"path": "Expressions/Blush", "kind": "toggle", "shapes": {"Blush": 0.8}},
                    {"path": "Expressions/Heart Eyes", "kind": "toggle", "shapes": {"HeartEyes": 1.0}},
                    {"path": "Expressions/Surprised", "kind": "toggle", "group": "expr", "shapes": {"Surprised": 1.0}},
                    {"path": "Expressions/Angry", "kind": "toggle", "group": "expr", "shapes": {"Angry": 1.0}},
                    {"path": "Expressions/Sad", "kind": "toggle", "group": "expr", "shapes": {"Sad": 1.0}},
                    {"path": "Expressions/Smirk", "kind": "toggle", "group": "expr", "shapes": {"Smirk": 1.0}},
                    {"path": "Expressions/Blep", "kind": "toggle", "group": "expr", "shapes": {"Blep": 1.0}},
                    {"path": "Expressions/OwO", "kind": "toggle", "group": "expr", "shapes": {"OwO": 1.0}},
                    {"path": "Expressions/Sleepy", "kind": "toggle", "group": "expr", "shapes": {"Sleepy": 1.0}},
                    {"path": "Expressions/Pout", "kind": "toggle", "group": "expr", "shapes": {"Pout": 1.0}},
                    {"path": "Expressions/Flirty", "kind": "toggle", "group": "expr", "shapes": {"Flirty": 1.0}},
                    {"path": "Expressions/Focused", "kind": "toggle", "group": "expr", "shapes": {"Focused": 1.0}},
                    {"path": "Expressions/Curious", "kind": "toggle", "group": "expr", "shapes": {"Curious": 1.0}},
                    {"path": "Expressions/Excited", "kind": "toggle", "group": "expr", "shapes": {"Excited": 1.0}},
                    {"path": "Expressions/Determined", "kind": "toggle", "group": "expr", "shapes": {"Determined": 1.0}},
                    {"path": "Expressions/Tired", "kind": "toggle", "group": "expr", "shapes": {"Tired": 1.0}},
                    {"path": "Expressions/Scared", "kind": "toggle", "group": "expr", "shapes": {"Scared": 1.0}},
                    {"path": "Expressions/Wink", "kind": "toggle", "group": "expr", "shapes": {"Wink": 1.0}}
                  ]
                }
                """;
        ModelCatalog rich = FbxModelCatalogReader.parseCatalog("demo_rich", richAvatarJson, null);
        ModelCatalog full = fullCatalog();
        ModelCatalog minimal = minimalCatalog();

        List<String> requiredHints = List.of(
                "Happy", "Smile", "Soft Smile", "Laugh", "Blush", "Heart Eyes",
                "Surprised", "Angry", "Sad", "Smirk", "Blep", "OwO",
                "Sleepy", "Pout", "Flirty", "Focused", "Curious", "Excited",
                "Determined", "Tired", "Scared", "Wink"
        );
        Assertions.assertTrue(CompanionAutoEmoteController.SUPPORTED_EXPRESSION_HINTS.containsAll(requiredHints));

        for (String hint : requiredHints) {
            for (ModelCatalog cat : List.of(rich, full, minimal)) {
                ExpressionWeightPlan plan = CompanionAutoEmoteController.resolveExpressionWeightsForHint(cat, hint);
                Assertions.assertFalse(plan.isNeutral(),
                        "Expected non-empty smooth weight plan for hint=" + hint + " catalog=" + cat.modelKey());
                Assertions.assertFalse(plan.primaryExpressionPath().isEmpty(),
                        "Expected primaryExpressionPath for hint=" + hint);
                Assertions.assertTrue(plan.blendSec() >= CompanionAutoEmoteController.MIN_EXPRESSION_BLEND_SEC
                        && plan.blendSec() <= CompanionAutoEmoteController.MAX_EXPRESSION_BLEND_SEC,
                        "blendSec out of range for hint=" + hint + ": " + plan.blendSec());
                for (Map.Entry<String, Float> entry : plan.weights().entrySet()) {
                    Assertions.assertTrue(entry.getValue() > 0.0f && entry.getValue() <= 1.0f,
                            "Weight out of (0,1] for hint=" + hint + " key=" + entry.getKey() + " val=" + entry.getValue());
                }
                Assertions.assertTrue(CompanionAutoEmoteController.resolveExpressionHint(cat, hint).isPresent(),
                        "Expected resolveExpressionHint match for hint=" + hint);
            }
            // Exact match on rich avatar binds its dedicated primary path.
            ExpressionWeightPlan richPlan = CompanionAutoEmoteController.resolveExpressionWeightsForHint(rich, hint);
            Assertions.assertEquals("Expressions/" + hint, richPlan.primaryExpressionPath(),
                    "Rich catalog should resolve exact hint path for " + hint);
        }

        // Neutral / clear / empty catalog return clean NEUTRAL plan.
        Assertions.assertTrue(CompanionAutoEmoteController.resolveExpressionWeightsForHint(full, "").isNeutral());
        Assertions.assertTrue(CompanionAutoEmoteController.resolveExpressionWeightsForHint(full, "neutral").isNeutral());
        Assertions.assertTrue(CompanionAutoEmoteController.resolveExpressionWeightsForHint(full, "off").isNeutral());
        Assertions.assertTrue(CompanionAutoEmoteController.resolveExpressionWeightsForHint(
                ModelCatalog.empty("empty"), "Happy").isNeutral());
    }

    @Test
    void activeAnimationExpressionHintCrossfadesAndRespectsUrgentCombatAndManualLock() {
        UUID id = UUID.randomUUID();
        ModelCatalog catalog = fullCatalog();
        long t0 = 90_000L;

        // Active animation hint "Blush" produces smooth weights + primary fallback path.
        CompanionEmoteSnapshot blushAnim = baseSnapshot(id).withExpressionHint("Blush");
        EmoteDecision d1 = CompanionAutoEmoteController.evaluate(blushAnim, catalog, t0);
        Assertions.assertTrue(d1.weightsChanged());
        Assertions.assertTrue(d1.expressionChanged());
        Assertions.assertEquals("Expressions/More/Blush", d1.expressionToEnable());
        Assertions.assertTrue(d1.expressionWeights().getOrDefault("Expressions/More/Blush", 0.0f) >= 0.85f);
        Assertions.assertTrue(d1.expressionWeights().getOrDefault("Expressions/Smile", 0.0f) > 0.0f,
                "Expected subtle warm secondary accent for Blush");
        Assertions.assertEquals(d1.expressionWeights(), CompanionAutoEmoteController.getActiveExpressionWeights(id));

        // Combat overrides passive "Blush" animation hint with "Angry".
        CompanionEmoteSnapshot combatWithBlush = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_GUARD, true, true, 20,
                20.0f, 20.0f, true, false, true, false, false, true, false, "", false, Map.of(),
                false, -1.0f, "Blush");
        EmoteDecision d2 = CompanionAutoEmoteController.evaluate(combatWithBlush, catalog, t0 + 500L);
        Assertions.assertEquals(Mood.COMBAT, d2.resolvedMood());
        Assertions.assertEquals("Expressions/Angry", d2.expressionToEnable());
        Assertions.assertTrue(d2.expressionWeights().containsKey("Expressions/Angry"));

        // Manual expression lock is NEVER overridden by animation expressionHint.
        CompanionAutoEmoteController.notifyManualExpression(id, "Expressions/Blep", 0, t0 + 1_000L);
        EmoteDecision dLocked = CompanionAutoEmoteController.evaluate(
                baseSnapshot(id).withExpressionHint("Excited"), catalog, t0 + 1_500L);
        Assertions.assertFalse(dLocked.expressionChanged());
        Assertions.assertFalse(dLocked.weightsChanged());
        Assertions.assertEquals("Expressions/Blep", CompanionAutoEmoteController.getActiveExpression(id));
    }

    @Test
    void speakingPulsesWarmConversationalWeightsAndSettlesSmoothlyBackToIdle() {
        UUID id = UUID.randomUUID();
        ModelCatalog catalog = fullCatalog();
        long t0 = 100_000L;

        // Idle neutral baseline.
        EmoteDecision idle0 = CompanionAutoEmoteController.evaluate(baseSnapshot(id), catalog, t0);
        Assertions.assertTrue(idle0.expressionWeights().isEmpty());

        // Speaking starts -> gently pulses warm conversational weights (never static/frozen across speech).
        List<Float> smileSamples = new ArrayList<>();
        float[] amplitudes = {0.25f, 0.75f, 0.10f, 0.90f, 0.40f};
        for (int i = 0; i < amplitudes.length; i++) {
            long ts = t0 + 250L + i * 350L;
            EmoteDecision d = CompanionAutoEmoteController.evaluate(
                    baseSnapshot(id).withSpeaking(true, amplitudes[i]), catalog, ts);
            Assertions.assertFalse(d.expressionWeights().isEmpty(),
                    "Expected warm conversational weights while speaking");
            float smileW = d.expressionWeights().getOrDefault("Expressions/Smile", 0.0f);
            Assertions.assertTrue(smileW >= 0.20f && smileW <= 0.70f,
                    "Conversational smile weight should stay subtle and natural, got " + smileW);
            smileSamples.add(smileW);
        }
        float minSmile = smileSamples.stream().min(Float::compareTo).orElse(0.0f);
        float maxSmile = smileSamples.stream().max(Float::compareTo).orElse(0.0f);
        Assertions.assertTrue(maxSmile - minSmile > 0.08f,
                "Speaking expression weights should gently breathe rather than stay frozen: " + smileSamples);

        // Speech ends -> smooth settle-back starts immediately, softens midway, and returns cleanly to idle.
        long tEnd = t0 + 2_500L;
        EmoteDecision endStart = CompanionAutoEmoteController.evaluate(
                baseSnapshot(id).withSpeaking(false, 0.0f), catalog, tEnd);
        Assertions.assertEquals(CompanionAutoEmoteController.SPEAKING_SETTLE_BLEND_SEC,
                endStart.expressionBlendSec(), 1e-4f);
        float startSettleW = endStart.expressionWeights().getOrDefault("Expressions/Smile", 0.0f);

        EmoteDecision midSettle = CompanionAutoEmoteController.evaluate(
                baseSnapshot(id).withSpeaking(false, 0.0f), catalog, tEnd + 325L);
        float midSettleW = midSettle.expressionWeights().getOrDefault("Expressions/Smile", 0.0f);
        Assertions.assertTrue(midSettleW < startSettleW && midSettleW > 0.0f,
                "Expected smooth partial decay mid-settle: start=" + startSettleW + " mid=" + midSettleW);

        EmoteDecision settled = CompanionAutoEmoteController.evaluate(
                baseSnapshot(id).withSpeaking(false, 0.0f),
                catalog,
                tEnd + CompanionAutoEmoteController.SPEAKING_SETTLE_MS + 50L);
        Assertions.assertTrue(settled.expressionWeights().isEmpty(),
                "Expected clean settle back to neutral idle, got " + settled.expressionWeights());
        Assertions.assertEquals("", CompanionAutoEmoteController.getActiveExpression(id));
        Assertions.assertTrue(CompanionAutoEmoteController.getActiveExpressionWeights(id).isEmpty());
    }

    @Test
    void speakingDuringCombatModulatesAngryWithoutSmilingAndRespectsAutoEmotesOff() {
        UUID id = UUID.randomUUID();
        ModelCatalog catalog = fullCatalog();
        long t0 = 120_000L;

        CompanionEmoteSnapshot speakingCombat = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_GUARD, true, true, 20,
                20.0f, 20.0f, true, false, true, false, false, true, false, "", false, Map.of(),
                true, 0.85f, "");
        EmoteDecision dCombat = CompanionAutoEmoteController.evaluate(speakingCombat, catalog, t0);
        Assertions.assertEquals(Mood.COMBAT, dCombat.resolvedMood());
        Assertions.assertTrue(dCombat.expressionWeights().containsKey("Expressions/Angry"));
        Assertions.assertFalse(dCombat.expressionWeights().containsKey("Expressions/Smile"),
                "Speaking during combat must not inject Smile over Angry");

        // autoEmotes=false prevents speaking facial weights completely.
        CompanionEmoteSnapshot autoOffSpeaking = new CompanionEmoteSnapshot(
                id, CompanionProfile.ROLE_ASSISTANT, false, true, 20,
                20.0f, 20.0f, false, false, false, false, false, true, false, "", false, Map.of(),
                true, 0.80f, "Happy");
        EmoteDecision dOff = CompanionAutoEmoteController.evaluate(autoOffSpeaking, catalog, t0 + 500L);
        Assertions.assertTrue(dOff.expressionWeights().isEmpty());
    }

    @Test
    void v5ExpressionWeightSinkDispatchAndZeroFbxBytecodeLeaks() throws Exception {
        UUID id = UUID.randomUUID();
        AtomicReference<Map<String, Float>> capturedWeights = new AtomicReference<>();
        AtomicReference<Float> capturedBlend = new AtomicReference<>();

        // Without sink (non-client headless env), pushExpressionWeights returns false for clean fbxMenu fallback.
        Assertions.assertFalse(CompanionAutoEmoteController.pushExpressionWeights(
                id, Map.of("Expressions/Smile", 0.5f), 0.30f));

        // With v5 sink wired, sanitized weights and clamped blendSec flow through cleanly.
        CompanionAutoEmoteController.setExpressionWeightSink((entityId, weights, blendSec) -> {
            capturedWeights.set(weights);
            capturedBlend.set(blendSec);
            return true;
        });
        Assertions.assertTrue(CompanionAutoEmoteController.pushExpressionWeights(
                id, Map.of("Expressions/Smile", 1.4f, "Expressions/More/Blush", 0.25f), 5.0f));
        Assertions.assertEquals(1.0f, capturedWeights.get().get("Expressions/Smile"), 1e-4f);
        Assertions.assertEquals(0.25f, capturedWeights.get().get("Expressions/More/Blush"), 1e-4f);
        Assertions.assertEquals(CompanionAutoEmoteController.MAX_EXPRESSION_BLEND_SEC, capturedBlend.get(), 1e-4f);

        // Verify zero dev/fbxskins bytecode leaks in CompanionAutoEmoteController.
        String resource = CompanionAutoEmoteController.class.getName().replace('.', '/') + ".class";
        try (InputStream in = CompanionAutoEmoteController.class.getClassLoader().getResourceAsStream(resource)) {
            Assertions.assertNotNull(in, "Missing compiled class: " + resource);
            String raw = new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
            Assertions.assertFalse(raw.contains("dev/fbxskins"),
                    "FBXCraft bytecode leak in CompanionAutoEmoteController");
        }
    }

    private static void assertNoClosedEyeExpression(String context, String primaryPath, Map<String, Float> weights) {
        Assertions.assertFalse(CompanionAutoEmoteController.isClosedEyeExpression(primaryPath),
                context + ": primary expression must keep eyes open, got " + primaryPath);
        if (weights != null) {
            for (String key : weights.keySet()) {
                Assertions.assertFalse(CompanionAutoEmoteController.isClosedEyeExpression(key),
                        context + ": expression weight key must keep eyes open, got " + key + " in " + weights);
            }
        }
    }

    @Test
    void restingIdleCalmCuriousFocusedFriendlyAndSpeakingMoodsNeverEmitClosedEyeExpressions() {
        ModelCatalog azy = FbxModelCatalogReader.parseCatalog("azy_like", AZY_LIKE_AVATAR_JSON, null);
        ModelCatalog full = fullCatalog();
        ModelCatalog minimal = minimalCatalog();

        // 1. All autonomous Mood values must resolve exclusively to open-eyed expressions & accents.
        for (ModelCatalog cat : List.of(azy, full, minimal)) {
            for (Mood mood : Mood.values()) {
                ExpressionWeightPlan moodPlan = CompanionAutoEmoteController.resolveMoodExpressionPlan(cat, mood);
                assertNoClosedEyeExpression("Mood." + mood + " on " + cat.modelKey(),
                        moodPlan.primaryExpressionPath(), moodPlan.weights());
            }
        }

        // 2. Resting/calm/friendly/curious/focused/happy/excited/tired/unknown hints must NEVER pick
        //    Soft Smile, Sleepy, Laugh, or Blush on an avatar that defines those toggles.
        List<String> openEyeHints = List.of(
                "Smile", "Happy", "Calm", "Idle", "Relaxed", "Friendly", "Warm", "Gentle",
                "Curious", "Focused", "Determined", "Excited", "Heart Eyes", "Smirk",
                "Blep", "OwO", "Surprised", "Angry", "Sad", "Pout", "Tired", "Scared",
                "UnknownCustomMood"
        );
        for (String hint : openEyeHints) {
            ExpressionWeightPlan plan = CompanionAutoEmoteController.resolveExpressionWeightsForHint(azy, hint);
            assertNoClosedEyeExpression("hint=" + hint, plan.primaryExpressionPath(), plan.weights());
        }

        // 3. Conversational speaking in neutral idle must pulse open-eyed Smile/Happy, NEVER Soft Smile/Blush.
        UUID speakId = UUID.randomUUID();
        long t0 = 200_000L;
        for (int i = 0; i < 6; i++) {
            EmoteDecision d = CompanionAutoEmoteController.evaluate(
                    baseSnapshot(speakId).withSpeaking(true, 0.25f + 0.12f * i), azy, t0 + i * 350L);
            assertNoClosedEyeExpression("speaking tick " + i, d.expressionToEnable(), d.expressionWeights());
            Assertions.assertTrue(d.expressionWeights().containsKey("Expressions/Smile"),
                    "Speaking in neutral idle should use open-eyed Expressions/Smile, got " + d.expressionWeights());
        }

        // 4. Resting, idle, walking, and survival clips in CompanionAnimationController must keep eyes open.
        List<String> restingClips = List.of(
                "idle_relaxed_breathe", "idle_curious_shift", "idle_playful_sway",
                "idle_alert_ready", "idle_tired_slouch", "idle_look_around",
                "walk_natural", "jog_brisk", "sprint_lean",
                "surv_drink_potion", "surv_heal_glow", "surv_wipe_sweat", "surv_read_book_map",
                "hug_comfort", "hug_cradle"
        );
        for (String clipId : restingClips) {
            AnimationEntry entry = CompanionAnimationController.getAnimation(clipId).orElseThrow();
            ExpressionWeightPlan clipPlan = CompanionAutoEmoteController.resolveExpressionWeightsForHint(
                    azy, entry.expressionHint());
            assertNoClosedEyeExpression("clip=" + clipId + " hint=" + entry.expressionHint(),
                    clipPlan.primaryExpressionPath(), clipPlan.weights());
        }
    }

    @Test
    void transientClosedEyeReactionsAreBoundedTo2500MsAndSettleCleanlyToOpenEyes() {
        ModelCatalog azy = FbxModelCatalogReader.parseCatalog("azy_like", AZY_LIKE_AVATAR_JSON, null);
        long t0 = 300_000L;

        // 1. Looping closed-eye animation hint (Laugh / Sleepy / Blush / Soft Smile) is strictly bounded <= 2.5s.
        for (String closedHint : List.of("Laugh", "Sleepy", "Blush", "Soft Smile")) {
            UUID id = UUID.randomUUID();
            CompanionEmoteSnapshot snap = baseSnapshot(id).withExpressionHint(closedHint);

            EmoteDecision start = CompanionAutoEmoteController.evaluate(snap, azy, t0);
            Assertions.assertTrue(CompanionAutoEmoteController.isClosedEyeExpression(start.expressionToEnable()),
                    "Expected brief initial transient reaction for " + closedHint);

            // Still inside 2.5s window at +1500ms -> allowed briefly.
            EmoteDecision mid = CompanionAutoEmoteController.evaluate(snap, azy, t0 + 1_500L);
            Assertions.assertFalse(mid.expressionChanged());

            // At +2500ms -> MUST settle cleanly back to open-eyed Smile or neutral and clear closed-eye toggle!
            EmoteDecision settled = CompanionAutoEmoteController.evaluate(
                    snap, azy, t0 + CompanionAutoEmoteController.MAX_CLOSED_EYE_EXPRESSION_MS);
            Assertions.assertTrue(settled.expressionChanged(),
                    "Closed-eye hint " + closedHint + " must settle at <= 2.5s");
            Assertions.assertTrue(CompanionAutoEmoteController.isClosedEyeExpression(settled.expressionToClear()),
                    "Expected closed-eye path cleared for " + closedHint + ", got " + settled.expressionToClear());
            assertNoClosedEyeExpression("settled " + closedHint,
                    settled.expressionToEnable(), settled.expressionWeights());
            if ("Sleepy".equals(closedHint)) {
                Assertions.assertTrue(settled.expressionWeights().isEmpty(),
                        "Sleepy should settle cleanly to neutral");
                Assertions.assertEquals("", settled.expressionToEnable());
            } else {
                Assertions.assertEquals("Expressions/Smile", settled.expressionToEnable(),
                        closedHint + " should settle cleanly to open-eyed Smile");
            }
        }

        // 2. Manual/RPC closed-eye expression (even with durationSec=0 or 15s) is capped to <= 2.5s
        //    AND clears cleanly even while currentMenuOverrides still contains the closed-eye key = 1.0!
        UUID manualId = UUID.randomUUID();
        CompanionAutoEmoteController.notifyManualExpression(manualId, "Expressions/More/Soft Smile", 0, t0);
        CompanionEmoteSnapshot withStaleMenu = new CompanionEmoteSnapshot(
                manualId, CompanionProfile.ROLE_ASSISTANT, true, true, 20,
                20.0f, 20.0f, false, false, false, false, false, true, false, "", false,
                Map.of("Expressions/More/Soft Smile", 1.0f));
        Assertions.assertTrue(CompanionAutoEmoteController.isManualExpressionLocked(manualId, t0 + 1_000L));
        Assertions.assertFalse(CompanionAutoEmoteController.isManualExpressionLocked(
                manualId, t0 + CompanionAutoEmoteController.MAX_CLOSED_EYE_EXPRESSION_MS));

        EmoteDecision manualExpired = CompanionAutoEmoteController.evaluate(
                withStaleMenu, azy, t0 + CompanionAutoEmoteController.MAX_CLOSED_EYE_EXPRESSION_MS);
        Assertions.assertTrue(manualExpired.expressionChanged());
        Assertions.assertEquals("Expressions/More/Soft Smile", manualExpired.expressionToClear());
        Assertions.assertEquals("", manualExpired.expressionToEnable());
        Assertions.assertTrue(manualExpired.expressionWeights().isEmpty());

        // 3. Stale persisted NBT closed-eye entry (not tracked by auto-emote or manual lock) auto-clears by 2.5s.
        UUID staleId = UUID.randomUUID();
        CompanionEmoteSnapshot staleNbtSnap = new CompanionEmoteSnapshot(
                staleId, CompanionProfile.ROLE_ASSISTANT, true, true, 20,
                20.0f, 20.0f, false, false, false, false, false, true, false, "", false,
                Map.of("Expressions/More/Soft Smile", 1.0f));
        EmoteDecision firstSeen = CompanionAutoEmoteController.evaluate(staleNbtSnap, azy, t0);
        Assertions.assertFalse(firstSeen.expressionChanged());

        EmoteDecision autoCleared = CompanionAutoEmoteController.evaluate(
                staleNbtSnap, azy, t0 + CompanionAutoEmoteController.MAX_CLOSED_EYE_EXPRESSION_MS);
        Assertions.assertTrue(autoCleared.expressionChanged(),
                "Stale closed-eye NBT toggle must auto-clear after <= 2.5s");
        Assertions.assertEquals("Expressions/More/Soft Smile", autoCleared.expressionToClear());
        assertNoClosedEyeExpression("stale NBT cleared",
                autoCleared.expressionToEnable(), autoCleared.expressionWeights());
    }
}
