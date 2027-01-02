package com.oalgocraft.mind;

import com.oalgocraft.mind.companion.ai.CompanionAnimationController;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.AnimationEntry;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.AnimationState;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.ApproachGreetingSnapshot;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.ChoreographyDecision;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.MicroLifeSnapshot;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.MicroLifeTrigger;
import java.text.Normalizer;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java unit tests for Wave 4 {@link CompanionAnimationController} upgrades:
 * 100% 192-clip catalog parity (16 packs, categories, expression hints, zero-collision aliases,
 * bilingual shorthands), smart transition blend matrix ({@code recommendedBlendSec}),
 * owner-return approach greeting, milestone celebrations, and strict non-override guards.
 */
class CompanionAnimationDirectorTest {

    @AfterEach
    void cleanup() {
        CompanionAnimationController.clearAllStates();
    }

    @Test
    void full192ClipCatalogCategoriesExpressionHintsAndZeroAliasCollisions() {
        Assertions.assertEquals(192, CompanionAnimationController.catalogSize(),
                "Master catalog must mirror all 192 FBXCraft v5 clips");

        Map<String, Integer> expectedCounts = Map.ofEntries(
                Map.entry("affection", 24),
                Map.entry("dance_pop", 10),
                Map.entry("dance_cute", 10),
                Map.entry("dance_electronic", 10),
                Map.entry("dance_classical", 10),
                Map.entry("dance_hiphop", 10),
                Map.entry("dance_acrobatic", 10),
                Map.entry("locomotion", 16),
                Map.entry("work", 14),
                Map.entry("combat_melee", 12),
                Map.entry("combat_ranged", 12),
                Map.entry("survival", 12),
                Map.entry("social", 14),
                Map.entry("emotional", 14),
                Map.entry("relax", 9),
                Map.entry("fantasy", 5)
        );
        Assertions.assertEquals(expectedCounts, CompanionAnimationController.categoryCounts(),
                "All 16 category counts must match FBXCraft v5 AnimRegistry 1:1");

        // pose_meditate_float belongs to fantasy (matching RelaxFantasyEmotesPack)
        AnimationEntry meditate = CompanionAnimationController.getAnimation("pose_meditate_float").orElseThrow();
        Assertions.assertEquals("fantasy", meditate.category());

        // Every clip has a non-empty displayName, expressionHint, and zero cross-clip alias collisions
        Map<String, String> aliasOwner = new HashMap<>();
        int totalAliases = 0;
        for (AnimationEntry entry : CompanionAnimationController.allAnimations().values()) {
            Assertions.assertFalse(entry.displayName().isBlank(), "Missing displayName on " + entry.id());
            Assertions.assertFalse(entry.expressionHint().isBlank(), "Missing expressionHint on " + entry.id());
            Assertions.assertFalse(entry.aliases().isEmpty(), "Missing aliases on " + entry.id());
            for (String alias : entry.aliases()) {
                totalAliases++;
                String norm = normalize(alias);
                Assertions.assertFalse(norm.isEmpty(), "Blank normalized alias on " + entry.id());
                String prev = aliasOwner.putIfAbsent(norm, entry.id());
                Assertions.assertTrue(prev == null || prev.equals(entry.id()),
                        "Cross-clip alias collision on '" + alias + "': " + prev + " vs " + entry.id());
            }
        }
        Assertions.assertTrue(totalAliases >= 2287,
                "Expected full FBXCraft v5 bilingual alias coverage (>= 2287), got " + totalAliases);

        // Bilingual shorthand & category filter parity
        Assertions.assertEquals("hug_warm", CompanionAnimationController.resolveAnimation("abbraccio").orElseThrow().id());
        Assertions.assertEquals("caress_cheek", CompanionAnimationController.resolveAnimation("carezza").orElseThrow().id());
        Assertions.assertEquals("dance_pop_bounce", CompanionAnimationController.resolveAnimation("dance").orElseThrow().id());
        Assertions.assertEquals("dance_caramelldansen", CompanionAnimationController.resolveAnimation("dance_cute").orElseThrow().id());
        Assertions.assertEquals("dance_waltz_solo", CompanionAnimationController.resolveAnimation("dance_classical").orElseThrow().id());
        Assertions.assertEquals("dance_rave_glow", CompanionAnimationController.resolveAnimation("dance_electronic").orElseThrow().id());
        Assertions.assertEquals("dance_hiphop_bounce", CompanionAnimationController.resolveAnimation("dance_hiphop").orElseThrow().id());
        Assertions.assertEquals("dance_spin_flourish", CompanionAnimationController.resolveAnimation("dance_acrobatic").orElseThrow().id());
        Assertions.assertEquals("pose_sit_dangling", CompanionAnimationController.resolveAnimation("siediti").orElseThrow().id());
        Assertions.assertEquals("combat_bow_draw", CompanionAnimationController.resolveAnimation("bow").orElseThrow().id());
        Assertions.assertEquals("emote_clap_cheer", CompanionAnimationController.resolveAnimation("esulta").orElseThrow().id());
        Assertions.assertEquals("pose_meditate_float", CompanionAnimationController.resolveAnimation("medita").orElseThrow().id());

        Assertions.assertEquals(10, CompanionAnimationController.listAnimations("dance_pop", null).size());
        Assertions.assertEquals(10, CompanionAnimationController.listAnimations("edm", null).size());
        Assertions.assertEquals(12, CompanionAnimationController.listAnimations("combat_melee", null).size());
        Assertions.assertEquals(12, CompanionAnimationController.listAnimations("distanza", null).size());
        Assertions.assertEquals(14, CompanionAnimationController.listAnimations("emozionale", null).size());
        Assertions.assertEquals(9, CompanionAnimationController.listAnimations("relax", null).size());
        Assertions.assertEquals(5, CompanionAnimationController.listAnimations("fantasy", null).size());
    }

    @Test
    void smartTransitionBlendMatrixMatchesAllThreeSpeedBands() {
        // 1. Combat & flinch: fast 0.10–0.16s across ALL combat_melee and combat_ranged clips
        float flinch = CompanionAnimationController.recommendedBlendSec("idle_relaxed_breathe", "combat_hit_flinch");
        Assertions.assertTrue(flinch >= 0.10f && flinch <= 0.16f, "Flinch blend out of range: " + flinch);
        Assertions.assertEquals(0.10f, flinch, 1e-4f);

        float recoil = CompanionAnimationController.recommendedBlendSec("combat_rifle_ads", "combat_rifle_recoil");
        Assertions.assertEquals(0.10f, recoil, 1e-4f);

        float combo = CompanionAnimationController.recommendedBlendSec("combat_sword_slash_1", "combat_sword_slash_2");
        Assertions.assertTrue(combo >= 0.10f && combo <= 0.16f, "Combat combo blend out of range: " + combo);

        float exitCombat = CompanionAnimationController.recommendedBlendSec("combat_shield_block", "auto");
        Assertions.assertTrue(exitCombat >= 0.10f && exitCombat <= 0.16f, "Combat exit blend out of range: " + exitCombat);

        for (AnimationEntry e : CompanionAnimationController.listAnimations("combat", null)) {
            float b = CompanionAnimationController.recommendedBlendSec("idle_relaxed_breathe", e.id());
            Assertions.assertTrue(b >= 0.10f && b <= 0.16f,
                    "Combat clip " + e.id() + " must blend in [0.10, 0.16], got " + b);
        }

        // 2. Hugs, caresses & dances: smooth 0.35–0.45s across ALL 24 affection & ALL 60 dance clips
        for (AnimationEntry e : CompanionAnimationController.listAnimations("affection", null)) {
            float enter = CompanionAnimationController.recommendedBlendSec("idle_relaxed_breathe", e.id());
            float exit = CompanionAnimationController.recommendedBlendSec(e.id(), "auto");
            Assertions.assertTrue(enter >= 0.35f && enter <= 0.45f,
                    "Affection enter " + e.id() + " must be in [0.35, 0.45], got " + enter);
            Assertions.assertTrue(exit >= 0.35f && exit <= 0.45f,
                    "Affection exit " + e.id() + " must be in [0.35, 0.45], got " + exit);
        }
        float hugToCaress = CompanionAnimationController.recommendedBlendSec("hug_warm", "caress_cheek");
        Assertions.assertTrue(hugToCaress >= 0.35f && hugToCaress <= 0.45f,
                "Hug->caress must be in [0.35, 0.45], got " + hugToCaress);

        for (AnimationEntry e : CompanionAnimationController.listAnimations("dance", null)) {
            float enter = CompanionAnimationController.recommendedBlendSec("auto", e.id());
            float exit = CompanionAnimationController.recommendedBlendSec(e.id(), "auto");
            Assertions.assertTrue(enter >= 0.35f && enter <= 0.45f,
                    "Dance enter " + e.id() + " must be in [0.35, 0.45], got " + enter);
            Assertions.assertTrue(exit >= 0.35f && exit <= 0.45f,
                    "Dance exit " + e.id() + " must be in [0.35, 0.45], got " + exit);
        }
        float danceCrossfade = CompanionAnimationController.recommendedBlendSec("dance_pop_bounce", "dance_waltz_solo");
        Assertions.assertTrue(danceCrossfade >= 0.35f && danceCrossfade <= 0.45f);

        // Urgent flinch overrides affection/dance speed immediately
        float hugToFlinch = CompanionAnimationController.recommendedBlendSec("hug_warm", "combat_hit_flinch");
        Assertions.assertEquals(0.10f, hugToFlinch, 1e-4f);

        // 3. Idle shifts: gentle 0.50–0.65s
        List<String[]> idlePairs = List.of(
                new String[]{"auto", "auto"},
                new String[]{"auto", "idle_curious_shift"},
                new String[]{"idle_relaxed_breathe", "idle_look_around"},
                new String[]{"idle_playful_sway", "auto"},
                new String[]{"walk_natural", "idle_relaxed_breathe"},
                new String[]{"auto", "pose_sit_crosslegged"},
                new String[]{"idle_relaxed_breathe", "surv_sleep_breathe"},
                new String[]{"idle_relaxed_breathe", "emote_yawn_stretch"}
        );
        for (String[] pair : idlePairs) {
            float b = CompanionAnimationController.recommendedBlendSec(pair[0], pair[1]);
            Assertions.assertTrue(b >= 0.50f && b <= 0.65f,
                    "Idle shift " + pair[0] + " -> " + pair[1] + " must be in [0.50, 0.65], got " + b);
        }

        // Null/blank safety
        float nullSafe = CompanionAnimationController.recommendedBlendSec(null, "");
        Assertions.assertTrue(Float.isFinite(nullSafe) && nullSafe >= 0.50f && nullSafe <= 0.65f);
    }

    @Test
    void approachGreetingRequiresOver90sAwayWithin6BlocksAndFadesToAutoAt035s() {
        UUID cid = UUID.randomUUID();
        long t0 = 1_000_000L;

        // Owner starts near -> no greeting
        Assertions.assertTrue(CompanionAnimationController.evaluateApproachGreeting(
                greetingSnap(cid, true, 3.0, false, false, false, false, false, false), t0).isEmpty());

        // Owner leaves (> 6 blocks away)
        Assertions.assertTrue(CompanionAnimationController.evaluateApproachGreeting(
                greetingSnap(cid, true, 12.0, false, false, false, false, false, false), t0 + 1_000L).isEmpty());

        // Owner returns at exactly 90s away (not strictly > 90s) -> must NOT greet
        Assertions.assertTrue(CompanionAnimationController.evaluateApproachGreeting(
                greetingSnap(cid, true, 4.0, false, false, false, false, false, false), t0 + 91_000L).isEmpty());

        // Owner leaves again (different dimension / offline) for 95s, then returns at 4.5 blocks -> wave + Happy
        Assertions.assertTrue(CompanionAnimationController.evaluateApproachGreeting(
                greetingSnap(cid, false, Double.POSITIVE_INFINITY, false, false, false, false, false, false),
                t0 + 100_000L).isEmpty());
        Optional<ChoreographyDecision> waveDecision = CompanionAnimationController.evaluateApproachGreeting(
                greetingSnap(cid, true, 4.5, false, false, false, false, false, false),
                t0 + 195_000L);
        Assertions.assertTrue(waveDecision.isPresent(), "Expected approach greeting after 95s away");
        ChoreographyDecision wave = waveDecision.get();
        Assertions.assertEquals("emote_wave_friendly", wave.animId());
        Assertions.assertEquals("Happy", wave.expressionHint());
        Assertions.assertEquals(0.35f, wave.returnBlendSec(), 1e-4f);
        Assertions.assertTrue(CompanionAnimationController.getAnimation(wave.animId()).isPresent());

        // Verify timed expiry uses the greeting's smooth 0.35s return blend back to "auto"
        AnimationState waveState = new AnimationState(
                wave.animId(), 1.0f, wave.blendSec(), false, wave.layer(),
                wave.durationSec(), 200L, wave.expressionHint(), "", null, null);
        CompanionAnimationController.recordRuntimeStateForTest(cid, waveState, false, wave.returnBlendSec());
        long expireTick = 200L + Math.round(wave.durationSec() * 20.0);
        Assertions.assertFalse(CompanionAnimationController.tickRuntimeState(cid, expireTick - 1L, t0 + 196_000L));
        Assertions.assertTrue(CompanionAnimationController.tickRuntimeState(cid, expireTick, t0 + 198_000L));
        AnimationState faded = CompanionAnimationController.getActiveState(cid);
        Assertions.assertEquals("auto", faded.animId());
        Assertions.assertEquals(0.35f, faded.blendSec(), 1e-4f);

        // Close return (<= 2.5 blocks) after >90s away (on a fresh companion) -> hug_welcome_open_arms + Blush
        UUID cid2 = UUID.randomUUID();
        Assertions.assertTrue(CompanionAnimationController.evaluateApproachGreeting(
                greetingSnap(cid2, true, 20.0, false, false, false, false, false, false), t0).isEmpty());
        Optional<ChoreographyDecision> openArmsDecision = CompanionAnimationController.evaluateApproachGreeting(
                greetingSnap(cid2, true, 2.0, false, false, false, false, false, false), t0 + 95_000L);
        Assertions.assertTrue(openArmsDecision.isPresent());
        Assertions.assertEquals("hug_welcome_open_arms", openArmsDecision.get().animId());
        Assertions.assertEquals("Blush", openArmsDecision.get().expressionHint());
        Assertions.assertEquals(0.35f, openArmsDecision.get().returnBlendSec(), 1e-4f);
    }

    @Test
    void milestoneCelebrationMapsAllKindsToCanonicalClipsAndRespectsCooldown() {
        for (String kind : List.of("build", "schematic", "craft", "combat", "boss", "victory",
                "dance", "quest", "milestone", "jump", "cheer_jump", "discovery", "mine", "")) {
            ChoreographyDecision d = CompanionAnimationController.resolveCelebration(kind, "auto");
            Assertions.assertTrue(CompanionAnimationController.getAnimation(d.animId()).isPresent(),
                    "Celebration clip for kind '" + kind + "' must exist in 192-clip catalog: " + d.animId());
            Assertions.assertEquals(CompanionAnimationController.CELEBRATION_DURATION_SEC, d.durationSec(), 1e-4f);
            Assertions.assertFalse(d.expressionHint().isEmpty());
        }

        Assertions.assertEquals("emote_clap_cheer",
                CompanionAnimationController.resolveCelebration("schematic", "work_place_block").animId());
        Assertions.assertEquals("combat_victory_salute",
                CompanionAnimationController.resolveCelebration("combat", "combat_sword_slash_1").animId());
        Assertions.assertEquals("dance_victory_boogie",
                CompanionAnimationController.resolveCelebration("quest", "auto").animId());
        Assertions.assertEquals("dance_jump_star",
                CompanionAnimationController.resolveCelebration("cheer_jump", "auto").animId());
        Assertions.assertEquals("emote_eureka_idea",
                CompanionAnimationController.resolveCelebration("discovery", "auto").animId());

        // Cooldown enforcement
        UUID cid = UUID.randomUUID();
        long now = 500_000L;
        Optional<ChoreographyDecision> first = CompanionAnimationController.evaluateCelebration(
                cid, "build", true, false, false, false, false, false, now);
        Assertions.assertTrue(first.isPresent());
        Optional<ChoreographyDecision> tooSoon = CompanionAnimationController.evaluateCelebration(
                cid, "build", true, false, false, false, false, false, now + 2_000L);
        Assertions.assertTrue(tooSoon.isEmpty(), "Celebration cooldown must prevent spam");
        Optional<ChoreographyDecision> afterCooldown = CompanionAnimationController.evaluateCelebration(
                cid, "dance", true, false, false, false, false, false, now + 7_000L);
        Assertions.assertTrue(afterCooldown.isPresent());
        Assertions.assertEquals("dance_victory_boogie", afterCooldown.get().animId());

        // Null entity safety
        Assertions.assertFalse(CompanionAnimationController.triggerCelebration(null, "build"));
    }

    @Test
    void strictNonOverrideGuardBlocksUserGoalTaskManualAnimAndGoGoLocoPose() {
        Assertions.assertTrue(CompanionAnimationController.canRunAutoChoreography(
                true, false, false, false, false, false, false));
        Assertions.assertFalse(CompanionAnimationController.canRunAutoChoreography(
                false, false, false, false, false, false, false));
        Assertions.assertFalse(CompanionAnimationController.canRunAutoChoreography(
                true, true, false, false, false, false, false));
        Assertions.assertFalse(CompanionAnimationController.canRunAutoChoreography(
                true, false, true, false, false, false, false));
        Assertions.assertFalse(CompanionAnimationController.canRunAutoChoreography(
                true, false, false, true, false, false, false));
        Assertions.assertFalse(CompanionAnimationController.canRunAutoChoreography(
                true, false, false, false, true, false, false));
        Assertions.assertFalse(CompanionAnimationController.canRunAutoChoreography(
                true, false, false, false, false, true, false));
        Assertions.assertFalse(CompanionAnimationController.canRunAutoChoreography(
                true, false, false, false, false, false, true));

        // Approach greeting blocked by each strict guard condition individually
        long t0 = 2_000_000L;
        boolean[][] blockCases = {
                {true, false, false, false, false, false},  // active user goal
                {false, true, false, false, false, false},  // active Java task
                {false, false, true, false, false, false},  // manual animation
                {false, false, false, true, false, false},  // active animation
                {false, false, false, false, true, false},  // GoGoLoco pose
                {false, false, false, false, false, true},  // combat
        };
        for (boolean[] flags : blockCases) {
            UUID cid = UUID.randomUUID();
            CompanionAnimationController.evaluateApproachGreeting(
                    greetingSnap(cid, true, 15.0, false, false, false, false, false, false), t0);
            Optional<ChoreographyDecision> blocked = CompanionAnimationController.evaluateApproachGreeting(
                    greetingSnap(cid, true, 3.0, flags[0], flags[1], flags[2], flags[3], flags[4], flags[5]),
                    t0 + 120_000L);
            Assertions.assertTrue(blocked.isEmpty(),
                    "Approach greeting must NEVER interrupt guarded state");
        }

        // Celebration blocked by user goal, task, manual anim, GoGoLoco pose, combat, and autoEmotes=false
        UUID cid = UUID.randomUUID();
        long now = 3_000_000L;
        Assertions.assertTrue(CompanionAnimationController.evaluateCelebration(
                cid, "build", false, false, false, false, false, false, now).isEmpty());
        Assertions.assertTrue(CompanionAnimationController.evaluateCelebration(
                cid, "build", true, true, false, false, false, false, now).isEmpty());
        Assertions.assertTrue(CompanionAnimationController.evaluateCelebration(
                cid, "build", true, false, true, false, false, false, now).isEmpty());
        Assertions.assertTrue(CompanionAnimationController.evaluateCelebration(
                cid, "build", true, false, false, true, false, false, now).isEmpty());
        Assertions.assertTrue(CompanionAnimationController.evaluateCelebration(
                cid, "build", true, false, false, false, true, false, now).isEmpty());
        Assertions.assertTrue(CompanionAnimationController.evaluateCelebration(
                cid, "build", true, false, false, false, false, true, now).isEmpty());

        // Active runtime manual animation in STATES also blocks celebration even if flag passed false
        AnimationState manualDance = new AnimationState(
                "dance_pop_bounce", 1.0f, 0.36f, true, "FULL_BODY", 12.0f, 50L, "Happy", "", null, null);
        CompanionAnimationController.recordRuntimeStateForTest(cid, manualDance, true);
        Assertions.assertTrue(CompanionAnimationController.evaluateCelebration(
                cid, "build", true, false, false, false, false, false, now).isEmpty());

        // Active user goal flag blocks autonomous micro-life too
        UUID mlId = UUID.randomUUID();
        CompanionAnimationController.setUserGoalActive(mlId, true);
        Assertions.assertTrue(CompanionAnimationController.hasActiveUserGoal(mlId));
        Optional<MicroLifeTrigger> blockedMicro = CompanionAnimationController.evaluateMicroLife(
                new MicroLifeSnapshot(mlId, true, false, false, false, false, true, false, false, true, true, true, false, 200f, 200f),
                now);
        Assertions.assertTrue(blockedMicro.isEmpty(), "Micro-life must NEVER interrupt an active user goal");
        CompanionAnimationController.setUserGoalActive(mlId, false);
        Assertions.assertFalse(CompanionAnimationController.hasActiveUserGoal(mlId));
    }

    private static ApproachGreetingSnapshot greetingSnap(
            UUID id,
            boolean ownerOnlineSameDim,
            double ownerDist,
            boolean hasUserGoal,
            boolean hasTask,
            boolean hasManual,
            boolean hasActive,
            boolean hasGoGoLocoPose,
            boolean inCombat
    ) {
        return new ApproachGreetingSnapshot(
                id, true, hasUserGoal, hasTask, hasManual, hasActive, hasGoGoLocoPose,
                inCombat, ownerOnlineSameDim, ownerDist, true, false
        );
    }

    private static String normalize(String raw) {
        String decomposed = Normalizer.normalize(raw.trim().toLowerCase(Locale.ROOT), Normalizer.Form.NFD);
        StringBuilder sb = new StringBuilder(decomposed.length());
        boolean lastSep = false;
        for (int i = 0; i < decomposed.length(); i++) {
            char c = decomposed.charAt(i);
            if (Character.getType(c) == Character.NON_SPACING_MARK) {
                continue;
            }
            if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) {
                sb.append(c);
                lastSep = false;
            } else if (c == '_' || c == '-' || Character.isWhitespace(c)) {
                if (!lastSep && !sb.isEmpty()) {
                    sb.append(' ');
                    lastSep = true;
                }
            }
        }
        return sb.toString().trim();
    }
}
