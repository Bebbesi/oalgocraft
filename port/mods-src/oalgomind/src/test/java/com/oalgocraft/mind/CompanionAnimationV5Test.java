package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.AnimationEntry;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.AnimationState;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.MicroLifeSnapshot;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.MicroLifeTrigger;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.ProximityAlignment;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController.CompanionEmoteSnapshot;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController.EmoteDecision;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController.Mood;
import com.oalgocraft.mind.companion.ai.CompanionGazeController;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.CatalogItem;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.ModelCatalog;
import com.oalgocraft.mind.companion.client.CompanionClientSetup;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge.LookTargetAngles;
import com.oalgocraft.mind.companion.client.OalgoCompanionRenderer;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import com.oalgocraft.mind.companion.voice.PcmWavCodec;
import java.io.InputStream;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 verification suite for OalgoMind x FBXCraft v5 animation, voice lip-sync,
 * smooth expression crossfades, contextual auto-choreography, and real-time gaze tracking:
 * <ol>
 *   <li>Exact 192-clip catalog parity between {@link CompanionAnimationController} and FBXCraft v5's
 *       16 built-in {@code AnimRegistry} packs (IDs, categories, bilingual aliases, blend matrix).</li>
 *   <li>{@link FbxCompanionBridge} v5 optional {@code MethodHandle} binding, graceful degradation on
 *       absent / legacy v4 builds, strict atomicity, and zero {@code dev/fbxskins} bytecode leaks.</li>
 *   <li>Speaking amplitude smoothing, 1.5 s speaking TTL &amp; timed animation expiry, and strict
 *       non-override guards (manual animation / active task / GoGoLoco poseLock never clobbered).</li>
 *   <li>Gaze tracking angle clamping ({@code [-75, +75]} yaw, {@code [-45, +45]} pitch), peripheral
 *       anti-snap falloff, and 5-tier target priority order.</li>
 *   <li>Smooth mood-to-expression weight map &amp; catalog resolution coverage for every
 *       {@code expressionHint} value used across all 192 clips.</li>
 * </ol>
 */
class CompanionAnimationV5Test {

    /** Canonical 192 clip IDs mirrored from FBXCraft v5's 16 built-in {@code AnimRegistry} packs. */
    private static final List<String> EXPECTED_FBX_V5_CLIP_IDS = List.of(
            // AffectionHugPack (12)
            "hug_warm", "hug_tight", "hug_side", "hug_jump_excited",
            "hug_shy", "hug_from_behind", "hug_comfort", "hug_spin_joy",
            "hug_cradle", "hug_welcome_open_arms", "hug_goodbye_linger", "hug_group_wide",
            // AffectionCaressPack (12)
            "caress_cheek", "caress_hair", "headpat_give", "headpat_receive",
            "nuzzle_affection", "cuddle_sit", "cuddle_lay", "hold_hands_sway",
            "kiss_cheek", "blow_kiss", "heart_hands", "lean_on_shoulder",
            // DancePopPack (10)
            "dance_pop_bounce", "dance_kpop_sharp", "dance_idol_twirl", "dance_shuffle_step",
            "dance_hip_sway", "dance_disco_point", "dance_party_groove", "dance_club_vibe",
            "dance_star_chorus", "dance_snap_groove",
            // DanceCutePack (10)
            "dance_caramelldansen", "dance_cat_paw", "dance_bunny_hop", "dance_happy_wiggle",
            "dance_shy_sway", "dance_chika_groove", "dance_twirl_cute", "dance_heart_beat",
            "dance_kawaii_bounce", "dance_tail_wag_step",
            // DanceElectronicPack (10)
            "dance_rave_glow", "dance_cyber_robot", "dance_electro_slide", "dance_bass_drop",
            "dance_laser_wave", "dance_neon_flow", "dance_moonwalk", "dance_synth_pulse",
            "dance_shuffle_pro", "dance_glitch_step",
            // DanceClassicalPack (10)
            "dance_waltz_solo", "dance_ballet_pirouette", "dance_ballet_arabesque", "dance_tango_pose",
            "dance_salsa_step", "dance_flamenco_clap", "dance_ribbon_flow", "dance_curtsy_spin",
            "dance_minuet_grace", "dance_contemporary_flow",
            // DanceHipHopPack (10)
            "dance_hiphop_bounce", "dance_break_toprock", "dance_arm_wave", "dance_swagger_groove",
            "dance_dab_combo", "dance_floss_smooth", "dance_freestyle_flow", "dance_victory_boogie",
            "dance_locking_point", "dance_popping_hit",
            // DanceAcrobaticPack (10)
            "dance_cartwheel_loop", "dance_spin_flourish", "dance_handstand_sway", "dance_cheerleader",
            "dance_air_guitar", "dance_conductor_symphony", "dance_capoeira_ginga", "dance_backflip_joy",
            "dance_jump_star", "dance_shuffle_spin",
            // VanillaLocomotionPack + VanillaIdleClips (16)
            "idle_relaxed_breathe", "idle_curious_shift", "idle_playful_sway", "idle_alert_ready",
            "idle_tired_slouch", "idle_look_around", "walk_natural", "jog_brisk",
            "sprint_lean", "sneak_crouch_walk", "strafe_left", "strafe_right",
            "jump_air_land", "swim_freestyle_tread", "climb_ladder", "elytra_glide_bank",
            // VanillaWorkPack (14)
            "work_mine_pickaxe", "work_mine_overhead", "work_chop_axe", "work_shovel_dig",
            "work_hoe_till", "work_place_block", "work_craft_tinker", "work_chest_rummage",
            "work_furnace_tend", "work_brew_alchemy", "work_enchant_float", "work_fish_cast_reel",
            "work_farm_plant", "work_anvil_smith",
            // VanillaCombatMeleePack (12)
            "combat_sword_slash_1", "combat_sword_slash_2", "combat_sword_cleave_3", "combat_sword_lunge",
            "combat_axe_slam", "combat_shield_block", "combat_shield_bash", "combat_parry_deflect",
            "combat_dodge_roll", "combat_hit_flinch", "combat_low_hp_stagger", "combat_victory_salute",
            // VanillaCombatRangedPack (12)
            "combat_bow_draw", "combat_bow_hold_aim", "combat_bow_release", "combat_crossbow_load",
            "combat_crossbow_aim_fire", "combat_pistol_ads", "combat_pistol_recoil", "combat_rifle_ads",
            "combat_rifle_recoil", "combat_gun_reload", "combat_tactical_sprint", "combat_trident_throw",
            // VanillaSurvivalPack (12)
            "surv_eat_crunch", "surv_drink_potion", "surv_sleep_breathe", "surv_wake_stretch",
            "surv_heal_glow", "surv_shiver_cold", "surv_wipe_sweat", "surv_read_book_map",
            "surv_drop_toss_item", "surv_give_gift_offer", "surv_equip_armor", "surv_pet_animal",
            // SocialEmotesPack (14)
            "emote_wave_friendly", "emote_wave_excited", "emote_salute", "emote_bow_polite",
            "emote_curtsy", "emote_beckon_come", "emote_point_forward", "emote_point_sky",
            "emote_thumbs_up", "emote_peace_sign", "emote_clap_cheer", "emote_high_five",
            "emote_fist_bump", "emote_shrug_nod_facepalm",
            // EmotionalEmotesPack (14)
            "emote_laugh_belly", "emote_giggle_shy", "emote_cry_sob", "emote_pout_crossed",
            "emote_angry_stomp", "emote_scared_cower", "emote_surprised_jump", "emote_blush_cover_face",
            "emote_proud_hips", "emote_dramatic_faint", "emote_yawn_stretch", "emote_thinking_chin",
            "emote_eureka_idea", "emote_bored_sigh",
            // RelaxFantasyEmotesPack (14)
            "pose_sit_dangling", "pose_sit_crosslegged", "pose_sit_knees_hug", "pose_sit_side_grace",
            "pose_lay_stargaze", "pose_lay_stomach_kick", "pose_lean_wall", "pose_meditate_float",
            "pose_yoga_tree", "pose_cat_stretch", "emote_cat_paw_nya", "emote_magic_cast_orb",
            "emote_superhero_land", "emote_photo_cute_cool"
    );

    /**
     * Union of every {@code expressionHint} used across all 192 FBXCraft v5 clips and the
     * Wave 4 mood-to-expression specification.
     */
    private static final List<String> ALL_V5_EXPRESSION_HINTS = List.of(
            "Happy", "Smile", "Soft Smile", "Laugh", "Blush", "Heart Eyes",
            "Surprised", "Angry", "Sad", "Smirk", "Blep", "OwO",
            "Sleepy", "Pout", "Flirty", "Focused", "Curious", "Excited",
            "Determined", "Tired", "Scared", "Wink"
    );

    private static final String FULL_EXPRESSIVE_AVATAR_JSON = """
            {
              "scale": 1.0,
              "menu": [
                {"path": "Expressions/Happy", "kind": "toggle", "group": "expr", "shapes": {"Happy": 1.0}},
                {"path": "Expressions/Smile", "kind": "toggle", "group": "expr", "shapes": {"Smile": 1.0}},
                {"path": "Expressions/Soft Smile", "kind": "toggle", "group": "expr", "shapes": {"SoftSmile": 1.0}},
                {"path": "Expressions/Laugh", "kind": "toggle", "group": "expr", "shapes": {"Laugh": 1.0}},
                {"path": "Expressions/Blush", "kind": "toggle", "group": "expr", "shapes": {"Blush": 1.0}},
                {"path": "Expressions/Eyes/Heart Eyes", "kind": "toggle", "shapes": {"HeartEyes": 1.0}},
                {"path": "Expressions/Surprised", "kind": "toggle", "group": "expr", "shapes": {"Surprised": 1.0}},
                {"path": "Expressions/Angry", "kind": "toggle", "group": "expr", "shapes": {"Angry": 1.0}},
                {"path": "Expressions/Sad", "kind": "toggle", "group": "expr", "shapes": {"Sad": 1.0}},
                {"path": "Expressions/Smirk", "kind": "toggle", "group": "expr", "shapes": {"Smirk": 1.0}},
                {"path": "Expressions/Blep", "kind": "toggle", "group": "expr", "shapes": {"Blep": 1.0}},
                {"path": "Expressions/OwO", "kind": "toggle", "group": "expr", "shapes": {"OwO": 1.0}},
                {"path": "Expressions/Sleepy", "kind": "toggle", "group": "expr", "shapes": {"Sleepy": 1.0}},
                {"path": "Expressions/Pout", "kind": "toggle", "group": "expr", "shapes": {"Pout": 1.0}},
                {"path": "Expressions/Wink", "kind": "toggle", "group": "expr", "shapes": {"Wink": 1.0}},
                {"path": "Clothing/Top/Jacket", "kind": "toggle", "defaultOn": true, "show": ["Jacket"]}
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

    // -------------------------------------------------------------------------
    // Isolated FbxEntityApi Test Stubs (ZERO dev.fbxskins.* compile-time refs)
    // -------------------------------------------------------------------------

    /** Simulates an FBXCraft v4 build lacking all three v5 static methods. */
    public static final class LegacyV4OnlyFbxApi {
        public static boolean isAvailable() {
            return true;
        }

        public static boolean attach(
                LivingEntity entity,
                AvatarRenderState state,
                String modelKey,
                float mouthOpenness,
                String poseName,
                Map<String, Float> menuOverrides
        ) {
            return true;
        }

        public static RenderLayer<AvatarRenderState, PlayerModel> createLayer(
                RenderLayerParent<AvatarRenderState, PlayerModel> parent
        ) {
            return null;
        }

        public static boolean setEntityAnimation(
                UUID entityId, String animId, float speed, float blendSec, boolean loop, String layer
        ) {
            return entityId != null && animId != null && !animId.isBlank();
        }

        public static boolean clearEntityAnimation(UUID entityId, String layer, float blendSec) {
            return entityId != null;
        }

        public static String listAnimationsJson() {
            return "{\"count\":192,\"totalCount\":192,\"packCount\":16,\"categories\":[],\"clips\":[]}";
        }

        public static String getEntityAnimationStateJson(UUID entityId) {
            return FbxCompanionBridge.DEFAULT_ENTITY_ANIMATION_STATE_JSON;
        }

        public static boolean setEntityLookTarget(UUID entityId, float relYaw, float relPitch) {
            return entityId != null && Float.isFinite(relYaw) && Float.isFinite(relPitch);
        }
    }

    /**
     * Full FBXCraft v5 contract stub mirroring exact MethodType descriptors of
     * {@code FbxEntityApi} v5 including 1.5 s speaking TTL, smooth expression weight storage,
     * and clip-source telemetry JSON.
     */
    public static final class FakeV5FbxApi {
        static final long SPEAKING_TTL_NANOS = 1_500_000_000L;
        static final AtomicLong CLOCK_NANOS = new AtomicLong(10_000_000_000L);

        record SpeakingEntry(boolean speaking, float amplitude, long updatedNanos) {
        }

        record ExpressionEntry(Map<String, Float> weights, float blendSec) {
        }

        static volatile boolean available = true;
        static final Map<UUID, SpeakingEntry> SPEAKING = new ConcurrentHashMap<>();
        static final Map<UUID, ExpressionEntry> EXPRESSIONS = new ConcurrentHashMap<>();
        static final Map<UUID, float[]> LOOK_TARGETS = new ConcurrentHashMap<>();
        static volatile int speakingCalls = 0;
        static volatile int expressionCalls = 0;
        static volatile int clipInfoCalls = 0;
        static volatile int lookCalls = 0;

        static void reset() {
            available = true;
            CLOCK_NANOS.set(10_000_000_000L);
            SPEAKING.clear();
            EXPRESSIONS.clear();
            LOOK_TARGETS.clear();
            speakingCalls = 0;
            expressionCalls = 0;
            clipInfoCalls = 0;
            lookCalls = 0;
        }

        static boolean isSpeakingFresh(UUID entityId) {
            SpeakingEntry entry = SPEAKING.get(entityId);
            if (entry == null || !entry.speaking()) {
                return false;
            }
            if (CLOCK_NANOS.get() - entry.updatedNanos() >= SPEAKING_TTL_NANOS) {
                SPEAKING.remove(entityId, entry);
                return false;
            }
            return true;
        }

        static float speakingAmplitudeFresh(UUID entityId) {
            return isSpeakingFresh(entityId) ? SPEAKING.get(entityId).amplitude() : 0.0f;
        }

        public static boolean isAvailable() {
            return available;
        }

        public static boolean attach(
                LivingEntity entity,
                AvatarRenderState state,
                String modelKey,
                float mouthOpenness,
                String poseName,
                Map<String, Float> menuOverrides
        ) {
            return available;
        }

        public static RenderLayer<AvatarRenderState, PlayerModel> createLayer(
                RenderLayerParent<AvatarRenderState, PlayerModel> parent
        ) {
            return null;
        }

        public static void clearEntityState(UUID entityId) {
            if (entityId != null) {
                SPEAKING.remove(entityId);
                EXPRESSIONS.remove(entityId);
                LOOK_TARGETS.remove(entityId);
            }
        }

        public static boolean setEntityAnimation(
                UUID entityId, String animId, float speed, float blendSec, boolean loop, String layer
        ) {
            return available && entityId != null && animId != null && !animId.isBlank();
        }

        public static boolean clearEntityAnimation(UUID entityId, String layer, float blendSec) {
            return available && entityId != null;
        }

        public static String listAnimationsJson() {
            return "{\"count\":192,\"totalCount\":192,\"packCount\":16,\"categories\":[],\"clips\":[]}";
        }

        public static String getEntityAnimationStateJson(UUID entityId) {
            return FbxCompanionBridge.DEFAULT_ENTITY_ANIMATION_STATE_JSON;
        }

        public static boolean setEntityLookTarget(UUID entityId, float relYaw, float relPitch) {
            lookCalls++;
            if (!available || entityId == null || !Float.isFinite(relYaw) || !Float.isFinite(relPitch)) {
                return false;
            }
            LOOK_TARGETS.put(entityId, new float[]{relYaw, relPitch});
            return true;
        }

        // --- v5 static API contract ---

        public static boolean setEntitySpeakingState(UUID entityId, boolean speaking, float amplitude) {
            speakingCalls++;
            if (!available || entityId == null || !Float.isFinite(amplitude)) {
                return false;
            }
            if (!speaking) {
                SPEAKING.remove(entityId);
                return true;
            }
            float clamped = Math.max(0.0f, Math.min(1.0f, amplitude));
            SPEAKING.put(entityId, new SpeakingEntry(true, clamped, CLOCK_NANOS.get()));
            return true;
        }

        public static boolean setEntityExpressionWeights(
                UUID entityId,
                Map<String, Float> weights,
                float blendSec
        ) {
            expressionCalls++;
            if (!available || entityId == null || weights == null || !Float.isFinite(blendSec)) {
                return false;
            }
            Map<String, Float> copy = new LinkedHashMap<>();
            for (Map.Entry<String, Float> e : weights.entrySet()) {
                if (e.getKey() == null || e.getKey().isBlank()
                        || e.getValue() == null || !Float.isFinite(e.getValue())) {
                    return false;
                }
                copy.put(e.getKey().trim(), Math.max(0.0f, Math.min(1.0f, e.getValue())));
            }
            float clampedBlend = Math.max(0.05f, Math.min(2.0f, blendSec));
            EXPRESSIONS.put(entityId, new ExpressionEntry(Map.copyOf(copy), clampedBlend));
            return true;
        }

        public static String getClipSourceInfoJson() {
            clipInfoCalls++;
            return "{\"totalCount\":192,\"bakedCount\":191,\"proceduralCount\":1,"
                    + "\"loadedBakedCount\":191,\"packCount\":16,\"bakedRatio\":0.9948,"
                    + "\"categories\":[{\"id\":\"affection\",\"total\":24,\"baked\":24,\"procedural\":0}]}";
        }
    }

    private static final class RecordingVoiceSink implements CompanionVoiceManager.VoicePlaybackSink {
        final Map<UUID, Runnable> finishCallbacks = new ConcurrentHashMap<>();

        @Override
        public boolean isAvailable() {
            return true;
        }

        @Override
        public boolean playPcm48k(UUID companionId, short[] pcm48k, String label, Runnable onStart, Runnable onFinish) {
            finishCallbacks.put(companionId, onFinish);
            if (onStart != null) {
                onStart.run();
            }
            return true;
        }

        @Override
        public void stopCompanion(UUID companionId) {
            finishCallbacks.remove(companionId);
        }

        @Override
        public void stopAll() {
            finishCallbacks.clear();
        }

        void finish(UUID companionId) {
            Runnable cb = finishCallbacks.remove(companionId);
            if (cb != null) {
                cb.run();
            }
        }
    }

    @BeforeEach
    void setUp() {
        FbxCompanionBridge.resetForTest();
        FakeV5FbxApi.reset();
        CompanionAnimationController.clearAllStates();
        CompanionAutoEmoteController.clearAllStates();
        CompanionVoiceManager.getInstance().resetForTests();
    }

    @AfterEach
    void tearDown() {
        FbxCompanionBridge.resetForTest();
        FakeV5FbxApi.reset();
        CompanionAnimationController.clearAllStates();
        CompanionAutoEmoteController.clearAllStates();
        CompanionVoiceManager.getInstance().resetForTests();
    }

    // =========================================================================
    // 1. Full 192-Clip Catalog Parity (CompanionAnimationController <-> v5)
    // =========================================================================

    @Test
    void full192ClipCatalogParityMatchesFbxCraftV5AnimRegistry() {
        Set<String> expectedIds = new TreeSet<>(EXPECTED_FBX_V5_CLIP_IDS);
        Assertions.assertEquals(192, EXPECTED_FBX_V5_CLIP_IDS.size(), "Reference manifest must list 192 clips");
        Assertions.assertEquals(192, expectedIds.size(), "Reference manifest must have 192 unique clip IDs");

        Map<String, AnimationEntry> actual = CompanionAnimationController.allAnimations();
        Assertions.assertEquals(192, CompanionAnimationController.catalogSize(),
                "CompanionAnimationController must mirror all 192 FBXCraft v5 clips");
        Assertions.assertEquals(192, actual.size());

        Set<String> missingInController = new TreeSet<>(expectedIds);
        missingInController.removeAll(actual.keySet());
        Set<String> extraInController = new TreeSet<>(actual.keySet());
        extraInController.removeAll(expectedIds);

        Assertions.assertTrue(missingInController.isEmpty(),
                "Missing FBXCraft v5 clip IDs in CompanionAnimationController: " + missingInController);
        Assertions.assertTrue(extraInController.isEmpty(),
                "Unexpected extra clip IDs in CompanionAnimationController: " + extraInController);

        // Verify every single clip resolves by canonical ID and carries valid metadata.
        for (String id : expectedIds) {
            AnimationEntry entry = CompanionAnimationController.getAnimation(id)
                    .orElseThrow(() -> new AssertionError("getAnimation failed for " + id));
            Assertions.assertEquals(id, entry.id());
            Assertions.assertFalse(entry.displayName().isBlank(), id + ": blank displayName");
            Assertions.assertFalse(entry.category().isBlank(), id + ": blank category");
            Assertions.assertTrue(Float.isFinite(entry.defaultDurationSec()) && entry.defaultDurationSec() > 0.0f,
                    id + ": invalid defaultDurationSec " + entry.defaultDurationSec());
            Assertions.assertTrue(
                    entry.defaultBlendSec() >= CompanionAnimationController.MIN_BLEND_SEC
                            && entry.defaultBlendSec() <= CompanionAnimationController.MAX_BLEND_SEC,
                    id + ": out-of-range defaultBlendSec " + entry.defaultBlendSec());
            Assertions.assertTrue(CompanionAnimationController.VALID_LAYERS.contains(entry.defaultLayer()),
                    id + ": invalid defaultLayer " + entry.defaultLayer());
            Assertions.assertFalse(entry.aliases().isEmpty(), id + ": must expose at least one bilingual alias");

            AnimationEntry resolved = CompanionAnimationController.resolveAnimation(id)
                    .orElseThrow(() -> new AssertionError("resolveAnimation failed for " + id));
            Assertions.assertEquals(id, resolved.id(), "Canonical ID resolution drifted for " + id);
        }

        // Exact per-category counts across all 16 packs.
        Map<String, Integer> counts = CompanionAnimationController.categoryCounts();
        Assertions.assertEquals(24, counts.getOrDefault("affection", 0));
        Assertions.assertEquals(10, counts.getOrDefault("dance_pop", 0));
        Assertions.assertEquals(10, counts.getOrDefault("dance_cute", 0));
        Assertions.assertEquals(10, counts.getOrDefault("dance_electronic", 0));
        Assertions.assertEquals(10, counts.getOrDefault("dance_classical", 0));
        Assertions.assertEquals(10, counts.getOrDefault("dance_hiphop", 0));
        Assertions.assertEquals(10, counts.getOrDefault("dance_acrobatic", 0));
        Assertions.assertEquals(16, counts.getOrDefault("locomotion", 0));
        Assertions.assertEquals(14, counts.getOrDefault("work", 0));
        Assertions.assertEquals(12, counts.getOrDefault("combat_melee", 0));
        Assertions.assertEquals(12, counts.getOrDefault("combat_ranged", 0));
        Assertions.assertEquals(12, counts.getOrDefault("survival", 0));
        Assertions.assertEquals(14, counts.getOrDefault("social", 0));
        Assertions.assertEquals(14, counts.getOrDefault("emotional", 0));
        int relaxAndFantasy = counts.getOrDefault("relax", 0) + counts.getOrDefault("fantasy", 0);
        Assertions.assertEquals(14, relaxAndFantasy, "RelaxFantasyEmotesPack total must be 14");

        // Bilingual IT/EN shorthand coverage across all families.
        Map<String, String> bilingualPrefixes = new LinkedHashMap<>();
        bilingualPrefixes.put("abbraccio", "hug_");
        bilingualPrefixes.put("carezza", "caress_");
        bilingualPrefixes.put("headpat", "headpat_");
        bilingualPrefixes.put("danza", "dance_");
        bilingualPrefixes.put("caramelldansen", "dance_caramelldansen");
        bilingualPrefixes.put("moonwalk", "dance_moonwalk");
        bilingualPrefixes.put("saluta", "emote_wave_");
        bilingualPrefixes.put("scava", "work_mine_");
        bilingualPrefixes.put("costruisci", "work_place_");
        bilingualPrefixes.put("spara", "combat_");
        bilingualPrefixes.put("dormi", "surv_sleep_");
        bilingualPrefixes.put("ridi", "emote_laugh_");
        bilingualPrefixes.put("piangi", "emote_cry_");

        for (Map.Entry<String, String> check : bilingualPrefixes.entrySet()) {
            AnimationEntry match = CompanionAnimationController.resolveAnimation(check.getKey())
                    .orElseThrow(() -> new AssertionError("Bilingual query failed: " + check.getKey()));
            Assertions.assertTrue(match.id().startsWith(check.getValue()),
                    "Query '" + check.getKey() + "' resolved to '" + match.id()
                            + "', expected prefix '" + check.getValue() + "'");
        }
    }

    @Test
    void wave4SmartTransitionBlendMatrixAndCelebrationHelperWhenPresent() throws Exception {
        // Reflection-ready verification for Wave 4 CompanionAnimationController upgrades
        // (executes full behavioral assertions automatically when merged with the animation director).
        Method blendMethod = findStaticMethod(
                CompanionAnimationController.class, "recommendedBlendSec", String.class, String.class);
        if (blendMethod != null) {
            float combatBlend = (float) blendMethod.invoke(null, "idle_relaxed_breathe", "combat_hit_flinch");
            float slashBlend = (float) blendMethod.invoke(null, "walk_natural", "combat_sword_slash_1");
            float hugBlend = (float) blendMethod.invoke(null, "idle_relaxed_breathe", "hug_warm");
            float caressBlend = (float) blendMethod.invoke(null, "idle_relaxed_breathe", "caress_cheek");
            float danceBlend = (float) blendMethod.invoke(null, "idle_relaxed_breathe", "dance_pop_bounce");
            float idleShiftBlend = (float) blendMethod.invoke(null, "idle_relaxed_breathe", "idle_curious_shift");
            float nullSafeBlend = (float) blendMethod.invoke(null, null, null);

            Assertions.assertTrue(combatBlend >= 0.08f && combatBlend <= 0.20f,
                    "Combat/flinch transition must be crisp (0.10-0.16s), got " + combatBlend);
            Assertions.assertTrue(slashBlend >= 0.08f && slashBlend <= 0.20f,
                    "Combat melee transition must be crisp, got " + slashBlend);
            Assertions.assertTrue(hugBlend >= 0.30f && hugBlend <= 0.50f,
                    "Hug transition must be smooth (0.35-0.45s), got " + hugBlend);
            Assertions.assertTrue(caressBlend >= 0.30f && caressBlend <= 0.50f,
                    "Caress transition must be smooth (0.35-0.45s), got " + caressBlend);
            Assertions.assertTrue(danceBlend >= 0.30f && danceBlend <= 0.50f,
                    "Dance transition must be smooth (0.35-0.45s), got " + danceBlend);
            Assertions.assertTrue(idleShiftBlend >= 0.45f && idleShiftBlend <= 0.70f,
                    "Idle-to-idle shift must be gentle (0.50-0.65s), got " + idleShiftBlend);
            Assertions.assertTrue(combatBlend < hugBlend && hugBlend < idleShiftBlend,
                    "Expected combat < affection < idle blend ordering: "
                            + combatBlend + " < " + hugBlend + " < " + idleShiftBlend);
            Assertions.assertTrue(Float.isFinite(nullSafeBlend)
                    && nullSafeBlend >= CompanionAnimationController.MIN_BLEND_SEC
                    && nullSafeBlend <= CompanionAnimationController.MAX_BLEND_SEC);
        }

        Method celebrateMethod = findStaticMethod(
                CompanionAnimationController.class, "triggerCelebration", OalgoCompanionEntity.class, String.class);
        if (celebrateMethod != null) {
            // Must handle null companion safely without throwing.
            Assertions.assertDoesNotThrow(() -> celebrateMethod.invoke(null, null, "build"));
        }

        Method resolveCeleb = findStaticMethod(
                CompanionAnimationController.class, "resolveCelebration", String.class, String.class);
        if (resolveCeleb != null) {
            for (String kind : List.of("build", "schematic", "combat", "dance")) {
                Object decision = resolveCeleb.invoke(null, kind, "idle_relaxed_breathe");
                Assertions.assertNotNull(decision, "resolveCelebration returned null for " + kind);
                String animId = (String) decision.getClass().getMethod("animId").invoke(decision);
                float dur = (float) decision.getClass().getMethod("durationSec").invoke(decision);
                Assertions.assertTrue(CompanionAnimationController.getAnimation(animId).isPresent(),
                        "Celebration clip '" + animId + "' must exist in 192-clip catalog");
                Assertions.assertTrue(dur >= 1.5f && dur <= 5.0f, "Celebration duration out of range: " + dur);
            }
        }

        Method canRunGuard = findStaticMethod(
                CompanionAnimationController.class, "canRunAutoChoreography",
                boolean.class, boolean.class, boolean.class, boolean.class,
                boolean.class, boolean.class, boolean.class);
        if (canRunGuard != null) {
            // Only true when autoEmotes=true and ALL 6 blocking flags are false.
            Assertions.assertTrue((boolean) canRunGuard.invoke(null, true, false, false, false, false, false, false));
            Assertions.assertFalse((boolean) canRunGuard.invoke(null, false, false, false, false, false, false, false));
            Assertions.assertFalse((boolean) canRunGuard.invoke(null, true, true, false, false, false, false, false));
            Assertions.assertFalse((boolean) canRunGuard.invoke(null, true, false, true, false, false, false, false));
            Assertions.assertFalse((boolean) canRunGuard.invoke(null, true, false, false, true, false, false, false));
            Assertions.assertFalse((boolean) canRunGuard.invoke(null, true, false, false, false, true, false, false));
            Assertions.assertFalse((boolean) canRunGuard.invoke(null, true, false, false, false, false, true, false));
            Assertions.assertFalse((boolean) canRunGuard.invoke(null, true, false, false, false, false, false, true));
        }

        // Approach greeting non-override guard & >90s owner-return window verification.
        try {
            Class<?> snapClass = Class.forName(
                    "com.oalgocraft.mind.companion.ai.CompanionAnimationController$ApproachGreetingSnapshot");
            Method evalGreet = findStaticMethod(
                    CompanionAnimationController.class, "evaluateApproachGreeting", snapClass, long.class);
            if (evalGreet != null) {
                var ctor = snapClass.getDeclaredConstructor(
                        UUID.class, boolean.class, boolean.class, boolean.class, boolean.class,
                        boolean.class, boolean.class, boolean.class, boolean.class, double.class,
                        boolean.class, boolean.class);
                UUID greetId = UUID.randomUUID();
                // Owner leaves (> 6 blocks away) at t=10_000ms.
                Object awaySnap = ctor.newInstance(
                        greetId, true, false, false, false, false, false, false, true, 14.0, true, false);
                Assertions.assertTrue(((Optional<?>) evalGreet.invoke(null, awaySnap, 10_000L)).isEmpty());

                // Owner returns after 100s (>90s) while manual anim active -> strictly blocked!
                Object blockedReturn = ctor.newInstance(
                        greetId, true, false, false, true, true, false, false, true, 3.0, true, false);
                Assertions.assertTrue(((Optional<?>) evalGreet.invoke(null, blockedReturn, 110_000L)).isEmpty(),
                        "Approach greeting must not clobber active manual animation");

                // Leave again and return after 105s while completely free -> triggers warm greeting!
                Assertions.assertTrue(((Optional<?>) evalGreet.invoke(null, awaySnap, 200_000L)).isEmpty());
                Object freeReturn = ctor.newInstance(
                        greetId, true, false, false, false, false, false, false, true, 3.5, true, false);
                Optional<?> greeted = (Optional<?>) evalGreet.invoke(null, freeReturn, 305_000L);
                Assertions.assertTrue(greeted.isPresent(),
                        "Owner returning within 6 blocks after >90s away while free must trigger greeting");
                String greetClip = (String) greeted.get().getClass().getMethod("animId").invoke(greeted.get());
                Assertions.assertTrue(
                        "emote_wave_friendly".equals(greetClip) || "hug_welcome_open_arms".equals(greetClip),
                        "Unexpected approach greeting clip: " + greetClip);
            }
        } catch (ClassNotFoundException ignored) {
            // Optional before animation director merge.
        }
    }

    // =========================================================================
    // 2. FbxCompanionBridge v5 Optional MethodHandle Binding & Safe Fallback
    // =========================================================================

    @Test
    void fbxCompanionBridgeV5OptionalMethodHandlesBindCleanlyAndFallbackWhenAbsent() throws Exception {
        UUID entityId = UUID.randomUUID();
        Method isV5Avail = findStaticMethod(FbxCompanionBridge.class, "isV5Available");
        Method setSpeaking = findStaticMethod(
                FbxCompanionBridge.class, "setEntitySpeakingState", UUID.class, boolean.class, float.class);
        Method setExprWeights = findStaticMethod(
                FbxCompanionBridge.class, "setEntityExpressionWeights", UUID.class, Map.class, float.class);
        Method getClipInfo = findStaticMethod(FbxCompanionBridge.class, "getClipSourceInfoJson");
        Method syncSpeaking = findStaticMethod(
                FbxCompanionBridge.class, "syncEntitySpeakingState", UUID.class, boolean.class, float.class, float.class);

        // A. Absent fbxskins -> 100% safe no-op fallback, zero exceptions.
        FbxCompanionBridge.setApiClassNameForTest("dev.fbxskins.client.FbxEntityApi");
        Assertions.assertFalse(FbxCompanionBridge.isAvailable());
        Assertions.assertFalse(FbxCompanionBridge.supportsEntityAnimations());
        Assertions.assertFalse(FbxCompanionBridge.supportsEntityLookTarget());
        Assertions.assertFalse(FbxCompanionBridge.setEntityLookTarget(entityId, 20.0f, -5.0f));
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_ANIMATIONS_CATALOG_JSON,
                FbxCompanionBridge.listAnimationsJson());

        if (isV5Avail != null && setSpeaking != null && setExprWeights != null && getClipInfo != null) {
            Assertions.assertFalse((boolean) isV5Avail.invoke(null));
            Assertions.assertFalse((boolean) setSpeaking.invoke(null, entityId, true, 0.7f));
            Assertions.assertFalse((boolean) setExprWeights.invoke(null, entityId, Map.of("Expressions/Smile", 1.0f), 0.3f));
            JsonObject absentInfo = JsonParser.parseString((String) getClipInfo.invoke(null)).getAsJsonObject();
            Assertions.assertEquals(0, absentInfo.get("totalCount").getAsInt());
        }

        // B. Legacy v4-only fbxskins (lacks v5 methods) -> v4 works, v5 gracefully falls back!
        FbxCompanionBridge.resetForTest();
        FbxCompanionBridge.setApiClassNameForTest(LegacyV4OnlyFbxApi.class.getName());
        Assertions.assertTrue(FbxCompanionBridge.isAvailable());
        Assertions.assertTrue(FbxCompanionBridge.supportsEntityAnimations());
        Assertions.assertTrue(FbxCompanionBridge.supportsEntityLookTarget());

        if (isV5Avail != null && setSpeaking != null && setExprWeights != null && getClipInfo != null) {
            Assertions.assertFalse((boolean) isV5Avail.invoke(null),
                    "Legacy v4 API without v5 methods must report isV5Available() == false");
            Assertions.assertFalse((boolean) setSpeaking.invoke(null, entityId, true, 0.6f));
            Assertions.assertFalse((boolean) setExprWeights.invoke(null, entityId, Map.of("Expressions/Blush", 0.8f), 0.3f));
            JsonObject legacyInfo = JsonParser.parseString((String) getClipInfo.invoke(null)).getAsJsonObject();
            Assertions.assertEquals(0, legacyInfo.get("totalCount").getAsInt());
        }

        // C. Full v5 stub -> all v5 MethodHandles bind, clamp, validate atomically & mirror availability.
        FbxCompanionBridge.resetForTest();
        FbxCompanionBridge.setApiClassNameForTest(FakeV5FbxApi.class.getName());
        Assertions.assertTrue(FbxCompanionBridge.isAvailable());
        Assertions.assertTrue(FbxCompanionBridge.supportsEntityAnimations());
        Assertions.assertTrue(FbxCompanionBridge.supportsEntityLookTarget());

        if (isV5Avail != null && setSpeaking != null && setExprWeights != null && getClipInfo != null) {
            Assertions.assertTrue((boolean) isV5Avail.invoke(null));

            // Speaking state: clamp amplitude [0, 1], reject null/NaN, clear cleanly on false.
            Assertions.assertFalse((boolean) setSpeaking.invoke(null, null, true, 0.5f));
            Assertions.assertFalse((boolean) setSpeaking.invoke(null, entityId, true, Float.NaN));
            Assertions.assertFalse((boolean) setSpeaking.invoke(null, entityId, true, Float.POSITIVE_INFINITY));

            Assertions.assertTrue((boolean) setSpeaking.invoke(null, entityId, true, 1.85f));
            Assertions.assertTrue(FakeV5FbxApi.isSpeakingFresh(entityId));
            Assertions.assertEquals(1.0f, FakeV5FbxApi.speakingAmplitudeFresh(entityId), 1e-5f);

            Assertions.assertTrue((boolean) setSpeaking.invoke(null, entityId, true, -0.4f));
            Assertions.assertEquals(0.0f, FakeV5FbxApi.speakingAmplitudeFresh(entityId), 1e-5f);

            // Speaking 1.5s TTL expiry check against FakeV5FbxApi clock.
            Assertions.assertTrue((boolean) setSpeaking.invoke(null, entityId, true, 0.62f));
            FakeV5FbxApi.CLOCK_NANOS.addAndGet(1_499_000_000L);
            Assertions.assertTrue(FakeV5FbxApi.isSpeakingFresh(entityId), "Must still be live at +1499ms");
            FakeV5FbxApi.CLOCK_NANOS.addAndGet(1_000_000L);
            Assertions.assertFalse(FakeV5FbxApi.isSpeakingFresh(entityId), "Must expire at +1500ms TTL");
            Assertions.assertEquals(0.0f, FakeV5FbxApi.speakingAmplitudeFresh(entityId), 1e-5f);

            // Client sync helper: refreshes while speaking, clears once on silence, no-ops while silent.
            if (syncSpeaking != null) {
                Assertions.assertTrue((boolean) syncSpeaking.invoke(null, entityId, true, 0.55f, 10.0f));
                Assertions.assertTrue(FakeV5FbxApi.isSpeakingFresh(entityId));
                int callsBeforeSilence = FakeV5FbxApi.speakingCalls;
                Assertions.assertTrue((boolean) syncSpeaking.invoke(null, entityId, false, 0.0f, 11.0f));
                Assertions.assertFalse(FakeV5FbxApi.isSpeakingFresh(entityId));
                Assertions.assertEquals(callsBeforeSilence + 1, FakeV5FbxApi.speakingCalls);
                // Second silent tick must be a zero-cost no-op (no MethodHandle churn).
                Assertions.assertFalse((boolean) syncSpeaking.invoke(null, entityId, false, 0.0f, 12.0f));
                Assertions.assertEquals(callsBeforeSilence + 1, FakeV5FbxApi.speakingCalls);
            }

            // Expression weights: clamp weights [0, 1] and blendSec [0.05, 2.0], strict atomic validation.
            Assertions.assertTrue((boolean) setExprWeights.invoke(
                    null, entityId, Map.of("Expressions/Blush", 1.7f, "Expressions/Smile", -0.2f), 0.005f));
            FakeV5FbxApi.ExpressionEntry saved = FakeV5FbxApi.EXPRESSIONS.get(entityId);
            Assertions.assertNotNull(saved);
            Assertions.assertEquals(1.0f, saved.weights().get("Expressions/Blush"), 1e-5f);
            Assertions.assertEquals(0.0f, saved.weights().get("Expressions/Smile"), 1e-5f);
            Assertions.assertEquals(0.05f, saved.blendSec(), 1e-5f);

            // BlendSec upper clamp -> 2.0s; empty map fades cleanly to neutral.
            Assertions.assertTrue((boolean) setExprWeights.invoke(null, entityId, Map.of(), 9.0f));
            FakeV5FbxApi.ExpressionEntry neutral = FakeV5FbxApi.EXPRESSIONS.get(entityId);
            Assertions.assertTrue(neutral.weights().isEmpty());
            Assertions.assertEquals(2.0f, neutral.blendSec(), 1e-5f);

            // Invalid inputs rejected atomically without mutating backend state.
            int callsBeforeInvalid = FakeV5FbxApi.expressionCalls;
            Map<String, Float> badMap = new HashMap<>();
            badMap.put("Expressions/Smile", 0.5f);
            badMap.put("Expressions/Bad", Float.NaN);
            Assertions.assertFalse((boolean) setExprWeights.invoke(null, entityId, badMap, 0.3f));
            Assertions.assertFalse((boolean) setExprWeights.invoke(null, null, Map.of("Expressions/Smile", 1.0f), 0.3f));
            Assertions.assertFalse((boolean) setExprWeights.invoke(null, entityId, null, 0.3f));
            Assertions.assertFalse((boolean) setExprWeights.invoke(null, entityId, Map.of("Expressions/Smile", 1.0f), Float.NaN));
            Assertions.assertEquals(callsBeforeInvalid, FakeV5FbxApi.expressionCalls,
                    "Invalid expression weight calls must be rejected before invoking MethodHandle");

            // Clip source info JSON telemetry.
            JsonObject info = JsonParser.parseString((String) getClipInfo.invoke(null)).getAsJsonObject();
            Assertions.assertEquals(192, info.get("totalCount").getAsInt());
            Assertions.assertEquals(191, info.get("bakedCount").getAsInt());
            Assertions.assertEquals(1, info.get("proceduralCount").getAsInt());
            Assertions.assertEquals(16, info.get("packCount").getAsInt());
            Assertions.assertTrue(info.get("bakedRatio").getAsFloat() > 0.99f);

            // Backend unavailable -> isV5Available() returns false and calls no-op cleanly.
            FakeV5FbxApi.available = false;
            Assertions.assertFalse((boolean) isV5Avail.invoke(null));
            Assertions.assertFalse((boolean) setSpeaking.invoke(null, entityId, true, 0.5f));
            Assertions.assertFalse((boolean) setExprWeights.invoke(null, entityId, Map.of("Expressions/Smile", 1.0f), 0.3f));
        }
    }

    @Test
    void zeroHardFbxSkinsBytecodeReferencesInWave4Classes() throws Exception {
        List<Class<?>> checked = new ArrayList<>(List.of(
                FbxCompanionBridge.class,
                OalgoCompanionRenderer.class,
                CompanionClientSetup.class,
                CompanionAnimationController.class,
                CompanionAutoEmoteController.class,
                CompanionVoiceManager.class,
                CompanionGazeController.class,
                OalgoCompanionEntity.class
        ));
        try {
            checked.add(Class.forName("com.oalgocraft.mind.companion.ai.CompanionGazeTracker"));
        } catch (ClassNotFoundException ignored) {
            // Optional on standalone test branch before Wave 4 merge.
        }

        for (Class<?> cls : checked) {
            String raw = readClassBytesAsLatin1(cls);
            Assertions.assertFalse(raw.contains("dev/fbxskins"),
                    "Hard compile-time bytecode reference 'dev/fbxskins' leaked into " + cls.getName());
            if (cls != FbxCompanionBridge.class) {
                Assertions.assertFalse(raw.contains("dev.fbxskins"),
                        "String reference 'dev.fbxskins' must remain isolated to FbxCompanionBridge, found in "
                                + cls.getName());
            }
        }
    }

    // =========================================================================
    // 3. Speaking Amplitude Smoothing, TTL Expiry & Non-Override Guard
    // =========================================================================

    @Test
    void speakingAmplitudeSmoothingEnvelopeTrackingAndThreadSafety() throws Exception {
        CompanionVoiceManager mgr = CompanionVoiceManager.getInstance();
        RecordingVoiceSink sink = new RecordingVoiceSink();
        mgr.setPlaybackSink(sink);

        AtomicLong fakeClock = new AtomicLong(100_000L);
        mgr.setClockForTests(fakeClock::get);

        UUID cid = UUID.randomUUID();
        // Build 600 ms PCM @ 16 kHz: 200 ms loud speech -> 200 ms silence pause -> 200 ms loud speech.
        short[] samples = new short[(16_000 * 600) / 1000];
        for (int i = 0; i < 3200; i++) {
            samples[i] = (short) Math.round(Math.sin(2.0 * Math.PI * 380.0 * i / 16_000.0) * 14_000.0);
        }
        // samples[3200..6399] remain 0 (silence pause)
        for (int i = 6400; i < samples.length; i++) {
            samples[i] = (short) Math.round(Math.sin(2.0 * Math.PI * 440.0 * i / 16_000.0) * 12_000.0);
        }
        byte[] wav = PcmWavCodec.encodeWavMono16(samples, 16_000);

        // Idle defaults
        Assertions.assertEquals(-1.0f, mgr.getCurrentPlaybackAmplitude(cid), 1e-5f);
        Assertions.assertEquals(-1.0f, mgr.getCurrentPlaybackAmplitude(null), 1e-5f);

        Method smoothedMethod = findInstanceMethod(CompanionVoiceManager.class, "getSmoothedSpeakingAmplitude", UUID.class);
        if (smoothedMethod != null) {
            Assertions.assertEquals(0.0f, (float) smoothedMethod.invoke(mgr, (Object) null), 1e-5f);
            Assertions.assertEquals(0.0f, (float) smoothedMethod.invoke(mgr, cid), 1e-5f);
        }

        Assertions.assertTrue(mgr.speakWavOrPcm(cid, wav, "wav", "Wave 4 voice test", false).get("ok").getAsBoolean());
        Assertions.assertTrue(mgr.isSpeaking(cid));

        // Sample during first loud segment (+75 ms)
        fakeClock.set(100_075L);
        float loud1 = mgr.getCurrentPlaybackAmplitude(cid);
        Assertions.assertTrue(loud1 > 0.25f && loud1 <= 1.0f, "Expected strong amplitude in loud segment, got " + loud1);

        // Sample during silence pause (+300 ms)
        fakeClock.set(100_300L);
        float pauseAmp = mgr.getCurrentPlaybackAmplitude(cid);
        Assertions.assertTrue(pauseAmp >= 0.0f && pauseAmp < loud1 * 0.35f,
                "Expected near-zero amplitude in silence pause, got " + pauseAmp + " vs loud " + loud1);

        // Sample during second loud segment (+500 ms)
        fakeClock.set(100_500L);
        float loud2 = mgr.getCurrentPlaybackAmplitude(cid);
        Assertions.assertTrue(loud2 > 0.20f && loud2 <= 1.0f, "Expected strong amplitude in 2nd segment, got " + loud2);

        // Verify client mouth-openness smoothing: fast attack (0.55) vs natural decay (0.28).
        float attackStep = FbxCompanionBridge.computeSpeechMouthOpenness(true, 1.0f, 1.0f, 0.0f);
        Assertions.assertEquals(FbxCompanionBridge.LIPSYNC_ATTACK_ALPHA, attackStep, 1e-4f);
        float decayStep = FbxCompanionBridge.computeSpeechMouthOpenness(true, 0.0f, 2.0f, 1.0f);
        Assertions.assertEquals(1.0f - FbxCompanionBridge.LIPSYNC_DECAY_ALPHA, decayStep, 1e-4f);
        Assertions.assertTrue(attackStep > (1.0f - decayStep), "Attack must respond faster than release decay");

        // Smooth closure to 0.0f after speech stops.
        float m = 0.85f;
        for (int i = 0; i < 30; i++) {
            m = FbxCompanionBridge.computeSpeechMouthOpenness(false, 0.0f, 10.0f + i, m);
        }
        Assertions.assertEquals(0.0f, m, 1e-6f);

        // Reflection verification for Wave 4 getSmoothedSpeakingAmplitude(UUID) when merged.
        if (smoothedMethod != null) {
            fakeClock.set(100_075L);
            float smoothedLoud = (float) smoothedMethod.invoke(mgr, cid);
            Assertions.assertTrue(Float.isFinite(smoothedLoud) && smoothedLoud > 0.0f && smoothedLoud <= 1.0f,
                    "Smoothed amplitude during speech must be in (0, 1], got " + smoothedLoud);

            // Concurrent thread-safety across 4 reader threads.
            ExecutorService pool = Executors.newFixedThreadPool(4);
            CountDownLatch start = new CountDownLatch(1);
            List<Future<?>> futures = new ArrayList<>();
            try {
                for (int t = 0; t < 4; t++) {
                    futures.add(pool.submit(() -> {
                        start.await();
                        for (int i = 0; i < 500; i++) {
                            float val = (float) smoothedMethod.invoke(mgr, cid);
                            Assertions.assertTrue(Float.isFinite(val) && val >= 0.0f && val <= 1.0f);
                        }
                        return null;
                    }));
                }
                start.countDown();
                for (Future<?> f : futures) {
                    f.get(5, TimeUnit.SECONDS);
                }
            } finally {
                pool.shutdownNow();
            }

            // Tail grace window expiry (> clip duration 600ms + 1500ms grace -> settles to 0.0f).
            fakeClock.set(100_000L + 600L + 1_600L);
            Assertions.assertEquals(0.0f, (float) smoothedMethod.invoke(mgr, cid), 1e-5f,
                    "Smoothed speaking amplitude must expire cleanly to 0.0f past tail grace window");

            // Stopping speech clears smoothed amplitude cleanly to 0.0f.
            mgr.stopSpeaking(cid);
            Assertions.assertEquals(0.0f, (float) smoothedMethod.invoke(mgr, cid), 1e-5f);
        } else {
            sink.finish(cid);
            Assertions.assertFalse(mgr.isSpeaking(cid));
            Assertions.assertEquals(-1.0f, mgr.getCurrentPlaybackAmplitude(cid), 1e-5f);
        }
    }

    @Test
    void timedAnimationTtlExpiryAndStrictNonOverrideGuards() {
        UUID cid = UUID.randomUUID();

        // 1. Timed animation TTL expiry returns smoothly to "auto" with blendSec=0.30.
        AnimationState dance = new AnimationState(
                "dance_pop_bounce", 1.0f, 0.35f, true, "FULL_BODY", 5.0f, 200L, "Happy", "", null, null);
        CompanionAnimationController.recordRuntimeStateForTest(cid, dance, true);
        Assertions.assertTrue(CompanionAnimationController.hasActiveManualAnimation(cid));

        // 1 tick before expiry (200 + 100 - 1 = 299) -> still active.
        Assertions.assertFalse(CompanionAnimationController.tickRuntimeState(cid, 299L, 50_000L));
        Assertions.assertTrue(CompanionAnimationController.hasActiveManualAnimation(cid));
        Assertions.assertEquals("dance_pop_bounce", CompanionAnimationController.getActiveState(cid).animId());

        // Exact expiry tick (300) -> smoothly fades to "auto" and unlocks manual guard.
        Assertions.assertTrue(CompanionAnimationController.tickRuntimeState(cid, 300L, 55_000L));
        Assertions.assertFalse(CompanionAnimationController.hasActiveManualAnimation(cid));
        AnimationState faded = CompanionAnimationController.getActiveState(cid);
        Assertions.assertEquals(CompanionAnimationController.ANIM_AUTO, faded.animId());
        Assertions.assertEquals(CompanionAnimationController.DEFAULT_RETURN_BLEND_SEC, faded.blendSec(), 1e-4f);

        // Persisted NBT stale / clock-rewound animations expire safely on reload.
        Assertions.assertFalse(CompanionAnimationController.reconcilePersistedState(dance, 350L).isActive());
        Assertions.assertFalse(CompanionAnimationController.reconcilePersistedState(dance, 100L).isActive());
        Assertions.assertTrue(CompanionAnimationController.reconcilePersistedState(dance, 250L).isActive());

        // 2. Non-override guard: auto-choreography MUST NEVER clobber active task, manual anim, or active anim!
        UUID guardId = UUID.randomUUID();
        long t0 = 500_000L;

        // Active Java task -> blocked even when gift + combat victory + low HP + rain are all active!
        Optional<MicroLifeTrigger> blockedTask = CompanionAnimationController.evaluateMicroLife(
                new MicroLifeSnapshot(guardId, true, true, false, false, false,
                        true, true, true, true, true, true, false, 30.0f, 200.0f),
                t0);
        Assertions.assertTrue(blockedTask.isEmpty(), "Auto-choreography MUST NEVER override an active task");

        // Manual animation -> blocked!
        Optional<MicroLifeTrigger> blockedManual = CompanionAnimationController.evaluateMicroLife(
                new MicroLifeSnapshot(guardId, true, false, true, false, false,
                        true, true, true, true, true, true, false, 30.0f, 200.0f),
                t0 + 1_000L);
        Assertions.assertTrue(blockedManual.isEmpty(), "Auto-choreography MUST NEVER override a manual animation");

        // Already-playing animation -> blocked!
        Optional<MicroLifeTrigger> blockedActiveAnim = CompanionAnimationController.evaluateMicroLife(
                new MicroLifeSnapshot(guardId, true, false, false, true, false,
                        true, true, true, true, true, true, false, 30.0f, 200.0f),
                t0 + 2_000L);
        Assertions.assertTrue(blockedActiveAnim.isEmpty(), "Auto-choreography MUST NEVER override an active animation");

        // autoEmotes=false -> blocked!
        Optional<MicroLifeTrigger> blockedDisabled = CompanionAnimationController.evaluateMicroLife(
                new MicroLifeSnapshot(guardId, false, false, false, false, false,
                        true, true, true, true, true, true, false, 30.0f, 200.0f),
                t0 + 3_000L);
        Assertions.assertTrue(blockedDisabled.isEmpty(), "Auto-choreography MUST respect autoEmotes=false");

        // When completely free -> fires in strict priority order (gift > victory > low HP > rain > idle).
        Optional<MicroLifeTrigger> gift = CompanionAnimationController.evaluateMicroLife(
                new MicroLifeSnapshot(guardId, true, false, false, false, false,
                        true, true, true, true, true, true, false, 30.0f, 200.0f),
                t0 + 4_000L);
        Assertions.assertTrue(gift.isPresent());
        Assertions.assertEquals("gift_received", gift.get().reason());
        Assertions.assertEquals("hug_warm", gift.get().animId());

        // 3. CompanionAutoEmoteController also strictly respects manual expression lock & GoGoLoco poseLock.
        ModelCatalog catalog = FbxModelCatalogReader.parseCatalog("test_v5", FULL_EXPRESSIVE_AVATAR_JSON, null);
        UUID emoteId = UUID.randomUUID();
        CompanionAutoEmoteController.notifyManualExpression(emoteId, "Expressions/Blep", 0, t0);
        CompanionEmoteSnapshot lockedSnap = new CompanionEmoteSnapshot(
                emoteId, CompanionProfile.ROLE_ASSISTANT, true, true, 10,
                20.0f, 200.0f, true, true, false, false, false, true, false,
                "sit_crossed", true, Map.of("Expressions/Blep", 1.0f));
        EmoteDecision decision = CompanionAutoEmoteController.evaluate(lockedSnap, catalog, t0 + 30_000L);
        Assertions.assertFalse(decision.expressionChanged(), "Manual expression lock must not be clobbered");
        Assertions.assertFalse(decision.poseChanged(), "GoGoLoco poseLock must not be clobbered");
    }

    // =========================================================================
    // 4. Gaze Tracking Angle Clamping ([-75, +75] yaw, [-45, +45] pitch) & Priority
    // =========================================================================

    @Test
    void gazeTrackingClampsAnglesSmoothsPeripheralFalloffAndRespectsPriorities() throws Exception {
        // 1. Exact clamping bounds [-75, +75] yaw and [-45, +45] pitch.
        Assertions.assertEquals(75.0f, FbxCompanionBridge.MAX_LOOK_YAW_DEG, 1e-6f);
        Assertions.assertEquals(45.0f, FbxCompanionBridge.MAX_LOOK_PITCH_DEG, 1e-6f);

        float[] testYaws = {-180.0f, -140.0f, -76.0f, -75.0f, -30.0f, -0.0f, 0.0f, 30.0f, 75.0f, 76.0f, 140.0f, 180.0f, 360.0f};
        for (float raw : testYaws) {
            float c = FbxCompanionBridge.clampLookYawDeg(raw);
            Assertions.assertTrue(Float.isFinite(c) && c >= -75.0f && c <= 75.0f,
                    "clampLookYawDeg(" + raw + ") out of [-75, 75]: " + c);
        }
        Assertions.assertEquals(-75.0f, FbxCompanionBridge.clampLookYawDeg(-120.0f), 1e-5f);
        Assertions.assertEquals(75.0f, FbxCompanionBridge.clampLookYawDeg(120.0f), 1e-5f);
        Assertions.assertEquals(0.0f, FbxCompanionBridge.clampLookYawDeg(Float.NaN), 1e-5f);
        Assertions.assertEquals(0.0f, FbxCompanionBridge.clampLookYawDeg(Float.POSITIVE_INFINITY), 1e-5f);
        Assertions.assertEquals(0, Float.floatToRawIntBits(FbxCompanionBridge.clampLookYawDeg(-0.0f)));

        float[] testPitches = {-180.0f, -90.0f, -46.0f, -45.0f, -15.0f, -0.0f, 0.0f, 15.0f, 45.0f, 46.0f, 90.0f, 180.0f};
        for (float raw : testPitches) {
            float c = FbxCompanionBridge.clampLookPitchDeg(raw);
            Assertions.assertTrue(Float.isFinite(c) && c >= -45.0f && c <= 45.0f,
                    "clampLookPitchDeg(" + raw + ") out of [-45, 45]: " + c);
        }
        Assertions.assertEquals(-45.0f, FbxCompanionBridge.clampLookPitchDeg(-89.0f), 1e-5f);
        Assertions.assertEquals(45.0f, FbxCompanionBridge.clampLookPitchDeg(89.0f), 1e-5f);
        Assertions.assertEquals(0.0f, FbxCompanionBridge.clampLookPitchDeg(Float.NaN), 1e-5f);
        Assertions.assertEquals(0.0f, FbxCompanionBridge.clampLookPitchDeg(Float.NEGATIVE_INFINITY), 1e-5f);

        // 2. Relative look angle computation: front, peripheral attenuation [75..110], behind > 110 -> INACTIVE.
        // Companion at (0, 65.62, 0) facing south (+Z, bodyYaw = 0).
        LookTargetAngles straightAhead = FbxCompanionBridge.computeRelativeLookAngles(
                0.0, 65.62, 0.0, 0.0f, 0.0, 65.62, 5.0, 12.0);
        Assertions.assertTrue(straightAhead.active());
        Assertions.assertEquals(0.0f, straightAhead.relYawDeg(), 0.1f);
        Assertions.assertEquals(0.0f, straightAhead.relPitchDeg(), 0.1f);

        // Steeply elevated target directly ahead -> pitch clamped strictly to -45 deg.
        LookTargetAngles steepUp = FbxCompanionBridge.computeRelativeLookAngles(
                0.0, 65.62, 0.0, 0.0f, 0.0, 75.62, 1.0, 18.0);
        Assertions.assertTrue(steepUp.active());
        Assertions.assertEquals(-45.0f, steepUp.relPitchDeg(), 1e-4f);

        // Peripheral target at ~90 deg right (-X in MC when facing +Z) -> smoothly attenuated < 75 deg.
        LookTargetAngles peripheral = FbxCompanionBridge.computeRelativeLookAngles(
                0.0, 65.62, 0.0, 0.0f, -4.0, 65.62, 0.0, 12.0);
        Assertions.assertTrue(peripheral.active());
        Assertions.assertTrue(Math.abs(peripheral.relYawDeg()) < 75.0f && Math.abs(peripheral.relYawDeg()) > 0.0f,
                "Peripheral 90-deg target must smoothly attenuate between 0 and 75 deg, got " + peripheral.relYawDeg());

        // Directly behind (-Z) -> INACTIVE (zero +/-180 deg neck snap!).
        LookTargetAngles behind = FbxCompanionBridge.computeRelativeLookAngles(
                0.0, 65.62, 0.0, 0.0f, 0.0, 65.62, -4.0, 12.0);
        Assertions.assertFalse(behind.active());

        // Out of range -> INACTIVE.
        LookTargetAngles tooFar = FbxCompanionBridge.computeRelativeLookAngles(
                0.0, 65.62, 0.0, 0.0f, 0.0, 65.62, 25.0, 12.0);
        Assertions.assertFalse(tooFar.active());

        // 3. FbxCompanionBridge.setEntityLookTarget enforces [-75, +75] / [-45, +45] before invoking FbxEntityApi.
        FbxCompanionBridge.setApiClassNameForTest(FakeV5FbxApi.class.getName());
        UUID id = UUID.randomUUID();
        Assertions.assertTrue(FbxCompanionBridge.setEntityLookTarget(id, -145.0f, 88.0f));
        float[] sent = FakeV5FbxApi.LOOK_TARGETS.get(id);
        Assertions.assertNotNull(sent);
        Assertions.assertEquals(-75.0f, sent[0], 1e-4f);
        Assertions.assertEquals(45.0f, sent[1], 1e-4f);

        // 4. Auto owner look-tracking yields to dances, combat, work, sleep, and active build/mine tasks.
        Assertions.assertTrue(FbxCompanionBridge.shouldAutoTrackOwnerLook("", "", false, false, false, ""));
        Assertions.assertTrue(FbxCompanionBridge.shouldAutoTrackOwnerLook("hug_warm", "", false, false, false, ""));
        Assertions.assertFalse(FbxCompanionBridge.shouldAutoTrackOwnerLook("dance_pop_bounce", "", false, false, false, ""));
        Assertions.assertFalse(FbxCompanionBridge.shouldAutoTrackOwnerLook("combat_rifle_ads", "", false, false, false, ""));
        Assertions.assertFalse(FbxCompanionBridge.shouldAutoTrackOwnerLook("work_mine_pickaxe", "", false, false, false, ""));
        Assertions.assertFalse(FbxCompanionBridge.shouldAutoTrackOwnerLook("", "lay_back", false, false, false, ""));
        Assertions.assertFalse(FbxCompanionBridge.shouldAutoTrackOwnerLook("", "", true, false, false, ""));
        Assertions.assertFalse(FbxCompanionBridge.shouldAutoTrackOwnerLook("", "", false, false, false, "mine_ore"));
        Assertions.assertFalse(FbxCompanionBridge.shouldAutoTrackOwnerLook("", "", false, false, false, "build_schematic"));

        // 5. Hug (0.72m) & Caress (0.95m) proximity alignment maintain exact partner distance & finite eye pitch.
        ProximityAlignment hug = CompanionAnimationController.computeHugAlignment(
                4.0, 64.0, -8.0, 90.0f, 1.62, 1.62, false);
        Assertions.assertEquals(0.72, Math.hypot(hug.standX() - 4.0, hug.standZ() + 8.0), 1e-4);
        Assertions.assertTrue(Math.abs(hug.headPitchDeg()) <= 45.0f);

        ProximityAlignment caress = CompanionAnimationController.computeCaressAlignment(
                4.0, 64.0, -8.0, 90.0f, 1.62, 1.62);
        Assertions.assertEquals(0.95, Math.hypot(caress.standX() - 4.0, caress.standZ() + 8.0), 1e-4);
        Assertions.assertTrue(Math.abs(caress.headPitchDeg()) <= 45.0f);

        // 6. Reflection verification for Wave 4 CompanionGazeTracker when merged.
        verifyCompanionGazeTrackerIfPresent();
    }

    private static void verifyCompanionGazeTrackerIfPresent() throws Exception {
        Class<?> trackerClass;
        try {
            trackerClass = Class.forName("com.oalgocraft.mind.companion.ai.CompanionGazeTracker");
        } catch (ClassNotFoundException ignored) {
            return; // Not yet merged on standalone test branch.
        }
        // 1. Angle clamping bounds [-75, +75] yaw and [-45, +45] pitch.
        Method clampYaw = findFirstStaticMethod(trackerClass, new String[]{"clampYawDeg", "clampYaw", "clampRelYaw"}, float.class);
        if (clampYaw != null) {
            Assertions.assertEquals(75.0f, (float) clampYaw.invoke(null, 140.0f), 1e-4f);
            Assertions.assertEquals(-75.0f, (float) clampYaw.invoke(null, -140.0f), 1e-4f);
            Assertions.assertEquals(0.0f, (float) clampYaw.invoke(null, Float.NaN), 1e-4f);
        }
        Method clampPitch = findFirstStaticMethod(trackerClass, new String[]{"clampPitchDeg", "clampPitch", "clampRelPitch"}, float.class);
        if (clampPitch != null) {
            Assertions.assertEquals(45.0f, (float) clampPitch.invoke(null, 85.0f), 1e-4f);
            Assertions.assertEquals(-45.0f, (float) clampPitch.invoke(null, -85.0f), 1e-4f);
            Assertions.assertEquals(0.0f, (float) clampPitch.invoke(null, Float.NaN), 1e-4f);
        }

        // 2. Full 5-tier priority order verification via GazeInput.builder + evaluateRaw:
        //    HUG_CARESS_PARTNER > COMBAT_HOSTILE > ACTIVE_BLOCK > SPEAKING_OWNER_OR_PLAYER > IDLE_GLANCE.
        Class<?> inputClass = Class.forName("com.oalgocraft.mind.companion.ai.CompanionGazeTracker$GazeInput");
        Method evaluateRaw = findStaticMethod(trackerClass, "evaluateRaw", inputClass);
        Method inputFactory = findStaticMethod(trackerClass, "input", Vec3.class, float.class);
        if (evaluateRaw != null && inputFactory != null) {
            Vec3 eye = new Vec3(0.0, 65.62, 0.0);
            Vec3 partner = new Vec3(0.0, 65.62, 1.5);
            Vec3 hostile = new Vec3(-2.5, 65.62, 3.0);
            Vec3 block = new Vec3(2.0, 64.5, 2.5);
            Vec3 player = new Vec3(1.0, 65.62, 4.0);

            // Tier 1: all 4 targets present -> HUG_CARESS_PARTNER wins.
            Object r1 = evaluateRaw.invoke(null, buildGazeInput(inputFactory, eye, 0.0f, false, partner, hostile, block, player));
            assertGazeResult(r1, "HUG_CARESS_PARTNER", true);

            // Tier 2: no partner -> COMBAT_HOSTILE wins.
            Object r2 = evaluateRaw.invoke(null, buildGazeInput(inputFactory, eye, 0.0f, false, null, hostile, block, player));
            assertGazeResult(r2, "COMBAT_HOSTILE", true);

            // Tier 3: no partner/combat -> ACTIVE_BLOCK wins.
            Object r3 = evaluateRaw.invoke(null, buildGazeInput(inputFactory, eye, 0.0f, false, null, null, block, player));
            assertGazeResult(r3, "ACTIVE_BLOCK", true);

            // Tier 4: only speaking owner/player -> SPEAKING_OWNER_OR_PLAYER wins.
            Object r4 = evaluateRaw.invoke(null, buildGazeInput(inputFactory, eye, 0.0f, false, null, null, null, player));
            assertGazeResult(r4, "SPEAKING_OWNER_OR_PLAYER", true);

            // Tier 5: no external targets -> gentle organic IDLE_GLANCE cycle.
            Object r5 = evaluateRaw.invoke(null, buildGazeInput(inputFactory, eye, 0.0f, false, null, null, null, null));
            assertGazeResult(r5, "IDLE_GLANCE", true);

            // Suppressed (e.g. sleeping/dance) -> NONE / inactive.
            Object rSup = evaluateRaw.invoke(null, buildGazeInput(inputFactory, eye, 0.0f, true, partner, hostile, block, player));
            assertGazeResult(rSup, "NONE", false);
        }

        // 3. Organic idle glance shifts smoothly over time (never frozen at rigid 0/0).
        Method idleGlance = findStaticMethod(trackerClass, "computeIdleGlance", double.class, long.class);
        if (idleGlance != null) {
            float minYaw = Float.POSITIVE_INFINITY;
            float maxYaw = Float.NEGATIVE_INFINITY;
            for (int tick = 0; tick <= 300; tick += 20) {
                Object res = idleGlance.invoke(null, (double) tick, 1234567L);
                float yaw = (float) res.getClass().getMethod("relYawDeg").invoke(res);
                float pitch = (float) res.getClass().getMethod("relPitchDeg").invoke(res);
                Assertions.assertTrue(yaw >= -75.0f && yaw <= 75.0f, "Idle yaw out of bounds: " + yaw);
                Assertions.assertTrue(pitch >= -45.0f && pitch <= 45.0f, "Idle pitch out of bounds: " + pitch);
                minYaw = Math.min(minYaw, yaw);
                maxYaw = Math.max(maxYaw, yaw);
            }
            Assertions.assertTrue(maxYaw - minYaw > 2.0f, "Idle glance should subtly vary over time");
        }

        // 4. Critically damped 0.72m hug & 0.95m caress partner alignment converges without overshoot.
        Method alignStep = findStaticMethod(
                trackerClass, "computePartnerAlignmentStep",
                double.class, double.class, double.class, double.class, double.class,
                float.class, float.class, double.class,
                double.class, double.class, double.class, float.class, double.class,
                double.class, boolean.class, float.class);
        if (alignStep != null) {
            for (double spacing : new double[]{0.72, 0.95}) {
                double cx = 0.0;
                double cz = 2.2;
                double vx = 0.0;
                double vz = 0.0;
                float yaw = 0.0f;
                float pitch = 0.0f;
                boolean reached = false;
                for (int tick = 0; tick < 60; tick++) {
                    Object step = alignStep.invoke(
                            null, cx, 64.0, cz, vx, vz, yaw, pitch, 1.62,
                            0.0, 64.0, 0.0, 0.0f, 1.62, spacing, false, 0.05f);
                    Class<?> sc = step.getClass();
                    vx = (double) sc.getMethod("nextVelX").invoke(step);
                    vz = (double) sc.getMethod("nextVelZ").invoke(step);
                    yaw = (float) sc.getMethod("nextBodyYawDeg").invoke(step);
                    pitch = (float) sc.getMethod("nextHeadPitchDeg").invoke(step);
                    cx += vx;
                    cz += vz;
                    Assertions.assertTrue(cz >= spacing - 0.15,
                            "Critically damped alignment must not overshoot partner at spacing=" + spacing + ", cz=" + cz);
                    if ((boolean) sc.getMethod("arrived").invoke(step)) {
                        reached = true;
                        break;
                    }
                }
                Assertions.assertTrue(reached, "Partner alignment must converge cleanly for spacing=" + spacing);
            }
        }
    }

    private static Object buildGazeInput(
            Method inputFactory,
            Vec3 eye,
            float bodyYaw,
            boolean suppressed,
            Vec3 partner,
            Vec3 hostile,
            Vec3 block,
            Vec3 player
    ) throws Exception {
        Object builder = inputFactory.invoke(null, eye, bodyYaw);
        Class<?> bc = builder.getClass();
        bc.getMethod("ageTicks", double.class).invoke(builder, 40.0);
        bc.getMethod("seedHash", long.class).invoke(builder, 42L);
        bc.getMethod("gazeSuppressed", boolean.class).invoke(builder, suppressed);
        if (partner != null) {
            bc.getMethod("partnerEyePos", Vec3.class).invoke(builder, partner);
        }
        if (hostile != null) {
            bc.getMethod("combatTargetEyePos", Vec3.class).invoke(builder, hostile);
        }
        if (block != null) {
            bc.getMethod("activeBlockPos", Vec3.class).invoke(builder, block);
        }
        if (player != null) {
            bc.getMethod("speakingOwnerOrPlayerEyePos", Vec3.class).invoke(builder, player);
            bc.getMethod("playerSpeakingOrLooking", boolean.class).invoke(builder, true);
        }
        return bc.getMethod("build").invoke(builder);
    }

    private static void assertGazeResult(Object result, String expectedPriority, boolean expectedActive) throws Exception {
        Class<?> rc = result.getClass();
        float yaw = (float) rc.getMethod("relYawDeg").invoke(result);
        float pitch = (float) rc.getMethod("relPitchDeg").invoke(result);
        Object priority = rc.getMethod("priority").invoke(result);
        boolean active = (boolean) rc.getMethod("active").invoke(result);
        Assertions.assertTrue(Float.isFinite(yaw) && yaw >= -75.0f && yaw <= 75.0f, "relYaw out of [-75, 75]: " + yaw);
        Assertions.assertTrue(Float.isFinite(pitch) && pitch >= -45.0f && pitch <= 45.0f, "relPitch out of [-45, 45]: " + pitch);
        Assertions.assertEquals(expectedPriority, priority.toString(), "Unexpected gaze priority tier");
        Assertions.assertEquals(expectedActive, active, "Unexpected gaze active flag");
    }

    // =========================================================================
    // 5. Smooth Mood-to-Expression Weight Map Coverage Across All 192 Clips
    // =========================================================================

    @Test
    void moodAndExpressionHintCoverageCoversAll192ClipsAndAll22V5Hints() throws Exception {
        ModelCatalog full = FbxModelCatalogReader.parseCatalog("v5_full", FULL_EXPRESSIVE_AVATAR_JSON, null);
        ModelCatalog minimal = FbxModelCatalogReader.parseCatalog("v5_minimal", MINIMAL_THIRD_PARTY_AVATAR_JSON, null);
        ModelCatalog empty = ModelCatalog.empty("v5_empty");

        // 1. Collect EVERY expressionHint used across all 192 clips + all 22 Wave 4/v5 hints.
        Set<String> allHintsToVerify = new LinkedHashSet<>(ALL_V5_EXPRESSION_HINTS);
        int clipsWithHint = 0;
        for (AnimationEntry entry : CompanionAnimationController.allAnimations().values()) {
            if (!entry.expressionHint().isEmpty()) {
                clipsWithHint++;
                allHintsToVerify.add(entry.expressionHint());
            }
        }
        Assertions.assertTrue(clipsWithHint >= 150,
                "Expected vast majority of 192 clips to carry expressionHint metadata, got " + clipsWithHint);

        // 2. Every single hint MUST resolve cleanly on full AND minimal third-party catalogs, and never throw on empty.
        for (String hint : allHintsToVerify) {
            Optional<CatalogItem> resolvedFull = CompanionAutoEmoteController.resolveExpressionHint(full, hint);
            Assertions.assertTrue(resolvedFull.isPresent(),
                    "resolveExpressionHint(full, '" + hint + "') must resolve cleanly");
            Assertions.assertFalse(resolvedFull.get().path().isBlank());

            Optional<CatalogItem> resolvedMin = CompanionAutoEmoteController.resolveExpressionHint(minimal, hint);
            Assertions.assertTrue(resolvedMin.isPresent(),
                    "resolveExpressionHint(minimal, '" + hint + "') must gracefully fall back");

            Assertions.assertTrue(CompanionAutoEmoteController.resolveExpressionHint(empty, hint).isEmpty());
        }

        // 3. Every non-neutral Mood resolves cleanly; NEUTRAL resolves to empty.
        for (Mood mood : Mood.values()) {
            Optional<CatalogItem> resolved = CompanionAutoEmoteController.resolveExpressionForMood(full, mood);
            if (mood == Mood.NEUTRAL) {
                Assertions.assertTrue(resolved.isEmpty(), "NEUTRAL mood must resolve to empty");
            } else {
                Assertions.assertTrue(resolved.isPresent(), "Mood " + mood + " must resolve to an expression");
            }
        }

        // 4. Reflection verification for Wave 4 smooth mood-to-expression weight map builders
        //    and natural speaking facial-life modulation in CompanionAutoEmoteController.
        Method hintPlanMethod = findStaticMethod(
                CompanionAutoEmoteController.class, "resolveExpressionWeightsForHint",
                ModelCatalog.class, String.class);
        if (hintPlanMethod != null) {
            for (String hint : allHintsToVerify) {
                Object plan = hintPlanMethod.invoke(null, full, hint);
                Assertions.assertNotNull(plan, "ExpressionWeightPlan must not be null for hint '" + hint + "'");
                assertValidExpressionWeightPlan(plan, hint, false);

                Object minPlan = hintPlanMethod.invoke(null, minimal, hint);
                assertValidExpressionWeightPlan(minPlan, hint + " (minimal)", false);

                Object emptyPlan = hintPlanMethod.invoke(null, empty, hint);
                assertValidExpressionWeightPlan(emptyPlan, hint + " (empty)", true);
            }
            // Neutral token yields neutral plan cleanly.
            Object neutralPlan = hintPlanMethod.invoke(null, full, "neutral");
            assertValidExpressionWeightPlan(neutralPlan, "neutral", true);
        }

        Method moodWeightsMethod = findStaticMethod(
                CompanionAutoEmoteController.class, "resolveExpressionWeightsForMood",
                ModelCatalog.class, Mood.class);
        if (moodWeightsMethod != null) {
            for (Mood mood : Mood.values()) {
                @SuppressWarnings("unchecked")
                Map<String, Float> weights = (Map<String, Float>) moodWeightsMethod.invoke(null, full, mood);
                Assertions.assertNotNull(weights, "Mood weight map must not be null for " + mood);
                if (mood == Mood.NEUTRAL) {
                    Assertions.assertTrue(weights.isEmpty(), "NEUTRAL mood must yield empty weight map");
                } else {
                    Assertions.assertFalse(weights.isEmpty(), "Mood " + mood + " must yield non-empty weight map");
                    assertWeightsBounded(weights, "Mood." + mood);
                }
            }
        }

        Class<?> planClass = null;
        try {
            planClass = Class.forName(
                    "com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController$ExpressionWeightPlan");
        } catch (ClassNotFoundException ignored) {
            // Optional before smooth expression weight controller merge.
        }
        if (planClass != null && hintPlanMethod != null) {
            Method speakingPlanMethod = findStaticMethod(
                    CompanionAutoEmoteController.class,
                    "computeSpeakingExpressionPlan",
                    ModelCatalog.class, planClass, Mood.class, boolean.class, float.class, double.class);
            if (speakingPlanMethod != null) {
                Object neutralBase = planClass.getField("NEUTRAL").get(null);
                Object silentResult = speakingPlanMethod.invoke(
                        null, full, neutralBase, Mood.NEUTRAL, false, 0.0f, 1.0);
                assertValidExpressionWeightPlan(silentResult, "silent neutral", true);

                // Speaking while neutral pulses subtle warm conversational weights (no frozen stare!).
                Object speakT1 = speakingPlanMethod.invoke(
                        null, full, neutralBase, Mood.NEUTRAL, true, 0.65f, 0.5);
                Object speakT2 = speakingPlanMethod.invoke(
                        null, full, neutralBase, Mood.NEUTRAL, true, 0.30f, 2.2);
                assertValidExpressionWeightPlan(speakT1, "speaking neutral t1", false);
                assertValidExpressionWeightPlan(speakT2, "speaking neutral t2", false);
                Assertions.assertNotEquals(
                        speakT1.getClass().getMethod("weights").invoke(speakT1),
                        speakT2.getClass().getMethod("weights").invoke(speakT2),
                        "Speaking facial expression weights should gently vary with speech rhythm/amplitude");
            }
        }
    }

    @Test
    void endToEndSpeakingAmplitudeWiringFromVoiceManagerToFbxBridge() {
        FakeV5FbxApi.reset();
        FbxCompanionBridge.setApiClassNameForTest(FakeV5FbxApi.class.getName());
        Assertions.assertTrue(FbxCompanionBridge.isV5Available());

        UUID companionId = UUID.randomUUID();
        AtomicLong clockMs = new AtomicLong(10_000L);
        RecordingVoiceSink sink = new RecordingVoiceSink();
        CompanionVoiceManager mgr = CompanionVoiceManager.getInstance();
        mgr.setPlaybackSink(sink);
        mgr.setClockForTests(clockMs::get);

        // Build a 1.0 s 16 kHz 440 Hz WAV clip so mastered RMS amplitude is strong & smooth.
        short[] pcm = new short[16_000];
        for (int i = 0; i < pcm.length; i++) {
            pcm[i] = (short) Math.round(14_000.0 * Math.sin(2.0 * Math.PI * 440.0 * i / 16_000.0));
        }
        byte[] wav = PcmWavCodec.encodeWavMono16(pcm, 16_000);

        // Before audio starts, speaking=true without active audio yields -1.0f -> synthetic fallback.
        float textOnlyAmp = OalgoCompanionEntity.resolveLiveSpeakingAmplitude(mgr, companionId, true);
        Assertions.assertEquals(-1.0f, textOnlyAmp, 1e-6f);
        Assertions.assertTrue(FbxCompanionBridge.syncEntitySpeakingState(companionId, true, textOnlyAmp, 12.0f));
        Assertions.assertTrue(FakeV5FbxApi.isSpeakingFresh(companionId));
        Assertions.assertTrue(FakeV5FbxApi.speakingAmplitudeFresh(companionId) > 0.0f);

        // Start audio playback -> OalgoCompanionEntity resolves smoothed RMS from CompanionVoiceManager.
        Assertions.assertTrue(mgr.speakWavOrPcm(companionId, wav, "wav", "wave4-e2e", false).get("ok").getAsBoolean());
        clockMs.addAndGet(150L);
        float smoothed = mgr.getSmoothedSpeakingAmplitude(companionId);
        float entityAmp = OalgoCompanionEntity.resolveLiveSpeakingAmplitude(mgr, companionId, true);
        Assertions.assertEquals(smoothed, entityAmp, 1e-6f,
                "OalgoCompanionEntity must forward CompanionVoiceManager.getSmoothedSpeakingAmplitude");
        Assertions.assertTrue(entityAmp > 0.05f && entityAmp <= 1.0f,
                "Expected positive smoothed RMS amplitude, got " + entityAmp);

        // Feed entity amplitude into FbxCompanionBridge -> FakeV5FbxApi.setEntitySpeakingState.
        Assertions.assertTrue(FbxCompanionBridge.syncEntitySpeakingState(companionId, true, entityAmp, 15.0f));
        Assertions.assertTrue(FakeV5FbxApi.isSpeakingFresh(companionId));
        Assertions.assertEquals(entityAmp, FakeV5FbxApi.speakingAmplitudeFresh(companionId), 1e-5f);

        // Finish speech -> resolveLiveSpeakingAmplitude returns -1.0f and bridge sends single clear.
        Runnable finish = sink.finishCallbacks.get(companionId);
        Assertions.assertNotNull(finish);
        finish.run();
        Assertions.assertEquals(-1.0f, OalgoCompanionEntity.resolveLiveSpeakingAmplitude(mgr, companionId, false), 1e-6f);
        Assertions.assertTrue(FbxCompanionBridge.syncEntitySpeakingState(companionId, false, -1.0f, 16.0f));
        Assertions.assertFalse(FakeV5FbxApi.isSpeakingFresh(companionId));
        Assertions.assertFalse(FbxCompanionBridge.syncEntitySpeakingState(companionId, false, -1.0f, 17.0f),
                "Second idle sync should be a zero-cost no-op");
    }

    @Test
    void endToEndExpressionWeightWiringFromAutoEmoteToFbxBridge() {
        FakeV5FbxApi.reset();
        FbxCompanionBridge.setApiClassNameForTest(FakeV5FbxApi.class.getName());
        Assertions.assertTrue(FbxCompanionBridge.isV5Available());

        UUID companionId = UUID.randomUUID();
        Map<String, Float> weights = Map.of("Expressions/Happy", 0.85f, "Expressions/Blush", 0.35f);

        // 1) Direct client sink wiring (singleplayer integrated server fast-path).
        try {
            CompanionAutoEmoteController.setExpressionWeightSink(FbxCompanionBridge::setEntityExpressionWeights);
            Assertions.assertTrue(CompanionAutoEmoteController.pushExpressionWeights(companionId, weights, 0.32f));
            FakeV5FbxApi.ExpressionEntry pushed = FakeV5FbxApi.EXPRESSIONS.get(companionId);
            Assertions.assertNotNull(pushed);
            Assertions.assertEquals(0.85f, pushed.weights().get("Expressions/Happy"), 1e-4f);
            Assertions.assertEquals(0.35f, pushed.weights().get("Expressions/Blush"), 1e-4f);
            Assertions.assertEquals(0.32f, pushed.blendSec(), 1e-4f);
        } finally {
            CompanionAutoEmoteController.setExpressionWeightSink(null);
        }

        // 2) Dedicated-server SynchedEntityData JSON -> client FbxCompanionBridge wiring + legacy strip.
        FakeV5FbxApi.reset();
        String syncedJson = CompanionAutoEmoteController.encodeSyncedExpressionWeightsJson(
                weights, 0.40f, "Expressions/Happy");
        FbxCompanionBridge.ExpressionWeightsRenderParams params =
                FbxCompanionBridge.parseExpressionWeightsJson(syncedJson);
        Assertions.assertTrue(params.active());
        Assertions.assertEquals(0.40f, params.blendSec(), 1e-4f);
        Assertions.assertEquals("Expressions/Happy", params.legacyFallbackPath());
        Assertions.assertEquals(0.85f, params.weights().get("Expressions/Happy"), 1e-4f);
        Assertions.assertEquals(0.35f, params.weights().get("Expressions/Blush"), 1e-4f);

        // Stripping server legacy fallback removes ONLY the auto fallback key, preserving outfits & manual keys.
        Map<String, Float> serverMenu = Map.of(
                "Outfit/Jacket", 1.0f,
                "Expressions/Happy", 1.0f,
                "Expressions/Wink", 1.0f
        );
        Map<String, Float> v5Menu = FbxCompanionBridge.stripLegacyFallbackExpression(serverMenu, params);
        Assertions.assertFalse(v5Menu.containsKey("Expressions/Happy"));
        Assertions.assertEquals(1.0f, v5Menu.get("Outfit/Jacket"), 1e-6f);
        Assertions.assertEquals(1.0f, v5Menu.get("Expressions/Wink"), 1e-6f);

        // First sync pushes to FakeV5FbxApi; identical repeat tick is deduplicated (0 extra calls).
        Assertions.assertTrue(FbxCompanionBridge.syncEntityExpressionWeights(companionId, params));
        Assertions.assertEquals(1, FakeV5FbxApi.expressionCalls);
        Assertions.assertFalse(FbxCompanionBridge.syncEntityExpressionWeights(companionId, params));
        Assertions.assertEquals(1, FakeV5FbxApi.expressionCalls);

        // Model switch calls clearEntityState -> next frame automatically re-applies smooth weights.
        FbxCompanionBridge.clearEntityState(companionId);
        Assertions.assertNull(FakeV5FbxApi.EXPRESSIONS.get(companionId));
        Assertions.assertTrue(FbxCompanionBridge.syncEntityExpressionWeights(companionId, params));
        Assertions.assertEquals(2, FakeV5FbxApi.expressionCalls);
        Assertions.assertNotNull(FakeV5FbxApi.EXPRESSIONS.get(companionId));

        // Transitioning to EMPTY (e.g. manual radial lock) releases smooth weights once to neutral.
        Assertions.assertTrue(FbxCompanionBridge.syncEntityExpressionWeights(
                companionId, FbxCompanionBridge.ExpressionWeightsRenderParams.EMPTY));
        Assertions.assertEquals(3, FakeV5FbxApi.expressionCalls);
        Assertions.assertTrue(FakeV5FbxApi.EXPRESSIONS.get(companionId).weights().isEmpty());
        Assertions.assertFalse(FbxCompanionBridge.syncEntityExpressionWeights(
                companionId, FbxCompanionBridge.ExpressionWeightsRenderParams.EMPTY));
        Assertions.assertEquals(3, FakeV5FbxApi.expressionCalls);
    }

    @SuppressWarnings("unchecked")
    private static void assertValidExpressionWeightPlan(
            Object plan,
            String label,
            boolean expectNeutral
    ) throws Exception {
        Class<?> pc = plan.getClass();
        Map<String, Float> weights = (Map<String, Float>) pc.getMethod("weights").invoke(plan);
        float blendSec = (float) pc.getMethod("blendSec").invoke(plan);
        boolean isNeutral = (boolean) pc.getMethod("isNeutral").invoke(plan);
        Assertions.assertNotNull(weights, label + ": weights must not be null");
        Assertions.assertTrue(Float.isFinite(blendSec) && blendSec >= 0.05f && blendSec <= 2.0f,
                label + ": blendSec out of [0.05, 2.0]: " + blendSec);
        if (expectNeutral) {
            Assertions.assertTrue(isNeutral && weights.isEmpty(), label + ": expected neutral empty weight plan");
        } else {
            Assertions.assertFalse(isNeutral || weights.isEmpty(), label + ": expected non-empty weight plan");
            assertWeightsBounded(weights, label);
        }
    }

    private static void assertWeightsBounded(Map<String, Float> weights, String label) {
        for (Map.Entry<String, Float> e : weights.entrySet()) {
            Assertions.assertNotNull(e.getKey(), label + ": null key");
            Assertions.assertFalse(e.getKey().isBlank(), label + ": blank key");
            Assertions.assertNotNull(e.getValue(), label + ": null value for " + e.getKey());
            float v = e.getValue();
            Assertions.assertTrue(Float.isFinite(v) && v >= 0.0f && v <= 1.0f,
                    label + ": weight out of [0, 1] for '" + e.getKey() + "': " + v);
        }
    }

    // -------------------------------------------------------------------------
    // Reflection & Bytecode Inspection Helpers
    // -------------------------------------------------------------------------

    private static Method findStaticMethod(Class<?> owner, String name, Class<?>... params) {
        try {
            Method m = owner.getDeclaredMethod(name, params);
            m.setAccessible(true);
            return java.lang.reflect.Modifier.isStatic(m.getModifiers()) ? m : null;
        } catch (NoSuchMethodException ignored) {
            return null;
        }
    }

    private static Method findFirstStaticMethod(Class<?> owner, String[] names, Class<?>... params) {
        for (String name : names) {
            Method m = findStaticMethod(owner, name, params);
            if (m != null) {
                return m;
            }
        }
        return null;
    }

    private static Method findInstanceMethod(Class<?> owner, String name, Class<?>... params) {
        try {
            Method m = owner.getDeclaredMethod(name, params);
            m.setAccessible(true);
            return !java.lang.reflect.Modifier.isStatic(m.getModifiers()) ? m : null;
        } catch (NoSuchMethodException ignored) {
            return null;
        }
    }

    private static String readClassBytesAsLatin1(Class<?> cls) throws Exception {
        String resource = cls.getName().replace('.', '/') + ".class";
        try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
            Assertions.assertNotNull(in, "Missing compiled class bytecode: " + resource);
            return new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
        }
    }
}
