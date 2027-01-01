package com.oalgocraft.mind;

import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController.CompanionEmoteSnapshot;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController.EmoteDecision;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController.Mood;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.CatalogItem;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.ModelCatalog;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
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

    @AfterEach
    void tearDown() {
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
}
