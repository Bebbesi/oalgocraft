package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.AnimationEntry;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.AnimationState;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController.ExpressionWeightPlan;
import com.oalgocraft.mind.companion.ai.CompanionGazeController.GazeAngles;
import com.oalgocraft.mind.companion.ai.CompanionGazeTracker.GazeInput;
import com.oalgocraft.mind.companion.ai.CompanionGazeTracker.GazePriority;
import com.oalgocraft.mind.companion.ai.CompanionGazeTracker.GazeResult;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.ModelCatalog;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge;
import java.io.InputStream;
import java.lang.management.ManagementFactory;
import java.nio.charset.StandardCharsets;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Wave 13 Track 4 optimization verification suite covering:
 * <ol>
 *   <li>100% mathematical parity of pre-indexed {@link CompanionAnimationController#resolveAnimation}
 *       and {@link CompanionAnimationController#listAnimations} against the reference bilingual
 *       scoring algorithm across exact, shorthand, accented IT, compact, fuzzy, sub-pool, and miss queries.</li>
 *   <li>Cached immutable {@link CompanionAnimationController#listAnimationsJson} and zero-allocation
 *       hot query &amp; blend paths.</li>
 *   <li>Fast zero-AST {@link AnimationState} JSON serialize/parse parity (including escape fallback).</li>
 *   <li>Dirty-hash expression weight JSON caching in {@link CompanionAutoEmoteController}.</li>
 *   <li>Zero-allocation steady-state hot tick paths in {@link CompanionGazeTracker} and
 *       {@link CompanionGazeController}.</li>
 *   <li>Strict zero {@code dev/fbxskins} and zero {@code net/minecraft/client} bytecode isolation.</li>
 * </ol>
 */
class CompanionAnimDirectorOptTest {

    private static final String[] BENCHMARK_16_QUERIES = {
            "hug_warm", "abbracciami", "dance_caramelldansen", "balla kpop",
            "carezza guancia", "headpat", "spara fucile", "scava", "siediti",
            "wave", "saluta", "combat_sword_slash_1", "emote_laugh_belly",
            "pirouette ballet", "cat paw nya", "nonexistent_clip_xyz_miss"
    };

    private static final String TEST_AVATAR_JSON = """
            {
              "scale": 1.0,
              "menu": [
                {"path": "Expressions/Happy", "kind": "toggle", "group": "expr", "shapes": {"Happy": 1.0}},
                {"path": "Expressions/Smile", "kind": "toggle", "group": "expr", "shapes": {"Smile": 1.0}},
                {"path": "Expressions/Soft Smile", "kind": "toggle", "group": "expr", "shapes": {"SoftSmile": 1.0}},
                {"path": "Expressions/Blush", "kind": "toggle", "group": "expr", "shapes": {"Blush": 1.0}},
                {"path": "Expressions/Eyes/Heart Eyes", "kind": "toggle", "shapes": {"HeartEyes": 1.0}},
                {"path": "Expressions/Angry", "kind": "toggle", "group": "expr", "shapes": {"Angry": 1.0}},
                {"path": "Expressions/Sad", "kind": "toggle", "group": "expr", "shapes": {"Sad": 1.0}}
              ]
            }
            """;

    @AfterEach
    void cleanup() {
        CompanionAnimationController.clearAllStates();
        CompanionAutoEmoteController.clearAllStates();
    }

    @Test
    void resolveAnimationAndListAnimationsMatchReferenceAlgorithm100Percent() {
        List<String> testQueries = List.of(
                // Exact 16 benchmark queries
                "hug_warm", "abbracciami", "dance_caramelldansen", "balla kpop",
                "carezza guancia", "headpat", "spara fucile", "scava", "siediti",
                "wave", "saluta", "combat_sword_slash_1", "emote_laugh_belly",
                "pirouette ballet", "cat paw nya", "nonexistent_clip_xyz_miss",
                // Mixed case / whitespace / hyphens
                "  HUG_WARM  ", "Dance-CaramellDansen", "K-POP", "COMBAT_RIFLE_ADS",
                "  Spara   Fucile  ", "PIROUETTE_BALLET", "Cat-Paw-Nya",
                // Accented Italian & multi-word fuzzy queries
                "abbracciami pi\u00f9 forte", "accarezzami i capelli", "danza classica elegante",
                "ballo hip hop", "salto mortale indietro", "piccone soffitto",
                "scava terra", "fornace cuoci", "spada fendente pesante",
                "scudo parata", "bevi pozione", "dormi respiro", "mani a cuore",
                "appoggia la testa spalla", "fai l'onda", "chitarra elettrica rock",
                // 5-char stem prefix matching
                "abbracciatemi", "combattimenti", "scavando", "pirouettes",
                // Compact no-space alias queries
                "hugtight", "patpat", "dokidoki", "hiphopbounce", "headpatme",
                "backflipjoy", "moonwalk",
                // Partial & miss queries
                "warm", "cheek", "ballet", "sword", "magic orb", "photo cute",
                "zzzzz_qqqqq_miss", "x", "   ", ""
        );

        Map<String, AnimationEntry> catalog = CompanionAnimationController.allAnimations();
        for (String q : testQueries) {
            Optional<AnimationEntry> actual = CompanionAnimationController.resolveAnimation(q);
            Optional<AnimationEntry> expected = referenceResolveFull(q, catalog);
            Assertions.assertEquals(
                    expected.map(AnimationEntry::id),
                    actual.map(AnimationEntry::id),
                    "resolveAnimation mismatch for query '" + q + "'"
            );
        }

        // Verify sub-pool resolution parity
        String[][] categoryQueries = {
                {"hug", "da dietro"},
                {"hug", "conforto"},
                {"caress", "capelli"},
                {"dance", "valzer"},
                {"dance_cute", "coniglio"},
                {"combat", "fucile"},
                {"emote", "applauso"},
                {"pose", "medita"},
                {"edm", "robot"},
                {"distanza", "arco"}
        };
        for (String[] cq : categoryQueries) {
            List<AnimationEntry> pool = CompanionAnimationController.listAnimations(cq[0], "");
            Optional<AnimationEntry> actual = CompanionAnimationController.resolveAnimationInCategory(cq[1], cq[0]);
            Optional<AnimationEntry> expected = referenceResolvePool(cq[1], pool);
            Assertions.assertEquals(
                    expected.map(AnimationEntry::id),
                    actual.map(AnimationEntry::id),
                    "resolveAnimationInCategory mismatch for cat='" + cq[0] + "' q='" + cq[1] + "'"
            );
        }

        // Verify listAnimations full sort-order parity
        String[][] listQueries = {
                {"", "spara fucile"},
                {"", "abbraccio"},
                {"dance", "kawaii"},
                {"combat", "sword"},
                {"affection", "carezza"},
                {"", "pirouette ballet"},
                {"", "nonexistent_clip_xyz_miss"}
        };
        for (String[] lq : listQueries) {
            List<String> actualIds = CompanionAnimationController.listAnimations(lq[0], lq[1])
                    .stream().map(AnimationEntry::id).toList();
            List<AnimationEntry> base = CompanionAnimationController.listAnimations(lq[0], "");
            List<String> expectedIds = referenceListAnimations(base, lq[1]);
            Assertions.assertEquals(expectedIds, actualIds,
                    "listAnimations order mismatch for cat='" + lq[0] + "' q='" + lq[1] + "'");
        }
    }

    @Test
    void listAnimationsJsonIsCachedImmutableAndZeroAlloc() {
        JsonObject all1 = CompanionAnimationController.listAnimationsJson("", "");
        JsonObject all2 = CompanionAnimationController.listAnimationsJson(null, null);
        JsonObject all3 = CompanionAnimationController.listAnimationsJson("all", "   ");
        Assertions.assertSame(all1, all2, "Full catalog JSON should return cached instance");
        Assertions.assertSame(all1, all3, "Explicit 'all' with blank query should return cached instance");
        Assertions.assertEquals(192, all1.get("count").getAsInt());
        Assertions.assertEquals(192, all1.get("totalCatalogSize").getAsInt());
        Assertions.assertEquals("all", all1.get("category").getAsString());
        Assertions.assertEquals(192, all1.getAsJsonArray("animations").size());
        Assertions.assertEquals(60, all1.getAsJsonObject("categories").get("dance").getAsInt());

        JsonObject dance1 = CompanionAnimationController.listAnimationsJson("dance", "");
        JsonObject dance2 = CompanionAnimationController.listAnimationsJson("dance", null);
        Assertions.assertSame(dance1, dance2, "Category-only JSON should be cached");
        Assertions.assertEquals(60, dance1.get("count").getAsInt());

        JsonObject filtered = CompanionAnimationController.listAnimationsJson("", "abbraccio");
        Assertions.assertTrue(filtered.get("count").getAsInt() >= 1);
        Assertions.assertEquals("abbraccio", filtered.get("query").getAsString());

        // Zero-alloc verification on hot cached listAnimationsJson + 16 bilingual resolveAnimation queries
        long listBytes = measureMinBytesPerOp(200, 100, () -> {
            JsonObject o = CompanionAnimationController.listAnimationsJson("", "");
            return o.get("count").getAsInt();
        });
        long resolveBytes = measureMinBytesPerOp(300, 100, () -> {
            long acc = 0L;
            for (String q : BENCHMARK_16_QUERIES) {
                Optional<AnimationEntry> r = CompanionAnimationController.resolveAnimation(q);
                if (r.isPresent()) {
                    acc += r.get().id().length();
                }
            }
            return acc;
        });
        if (listBytes >= 0L) {
            Assertions.assertEquals(0L, listBytes, "Cached listAnimationsJson(\"\", \"\") must allocate 0 B/op");
        }
        if (resolveBytes >= 0L) {
            Assertions.assertEquals(0L, resolveBytes,
                    "Pre-indexed resolveAnimation 16 bilingual/fuzzy queries must allocate 0 B/op");
        }
    }

    @Test
    void animationStateFastJsonSerializeAndParseMatchGsonExactly() {
        UUID uid = UUID.fromString("11223344-5566-7788-99aa-bbccddeeff00");
        List<AnimationState> cases = List.of(
                AnimationState.AUTO,
                new AnimationState("hug_warm", 1.0f, 0.35f, false, CompanionAnimationController.LAYER_FULL_BODY,
                        4.5f, 12000L, "Heart Eyes", uid.toString(), 45.0f, -5.0f),
                new AnimationState("combat_sword_slash_1", 1.25f, 0.12f, true,
                        CompanionAnimationController.LAYER_UPPER_BODY, 0.0f, 0L, "", "", null, null),
                new AnimationState("emote_wave_friendly", 0.85f, 0.30f, false,
                        CompanionAnimationController.LAYER_RIGHT_ARM_ONLY, 2.6f, 999999L,
                        "Soft \"Quoted\"\\Smile", "", -179.5f, 84.25f)
        );
        for (AnimationState state : cases) {
            String directJson = CompanionAnimationController.serializeAnimationState(state);
            String gsonJson = state.toJson().toString();
            Assertions.assertEquals(
                    JsonParser.parseString(gsonJson),
                    JsonParser.parseString(directJson),
                    "Fast AnimationState.toJsonString() diverged from toJson()"
            );
            AnimationState parsed = CompanionAnimationController.parseAnimationState(directJson);
            Assertions.assertEquals(state, parsed, "parseAnimationState round-trip mismatch for " + state.animId());
        }

        // Malformed / blank fallback safety
        Assertions.assertEquals(AnimationState.AUTO, CompanionAnimationController.parseAnimationState(""));
        Assertions.assertEquals(AnimationState.AUTO, CompanionAnimationController.parseAnimationState("{bad json"));
        Assertions.assertEquals(AnimationState.AUTO, CompanionAnimationController.parseAnimationState("[]"));
    }

    @Test
    void autoEmoteDirtyHashSkipsRedundantExpressionWeightJsonSerialization() {
        ModelCatalog catalog = FbxModelCatalogReader.parseCatalog("opt_demo", TEST_AVATAR_JSON, null);
        ExpressionWeightPlan blushPlan = CompanionAutoEmoteController.resolveExpressionWeightsForHint(catalog, "Blush");
        Assertions.assertFalse(blushPlan.isNeutral());

        String j1 = CompanionAutoEmoteController.encodeSyncedExpressionWeightsJson(
                blushPlan.weights(), blushPlan.blendSec(), "");
        String j2 = CompanionAutoEmoteController.encodeSyncedExpressionWeightsJson(
                blushPlan.weights(), blushPlan.blendSec(), "");
        Assertions.assertSame(j1, j2, "Identical SanitizedWeightMap must return cached String without re-serializing");

        // Plain Map.of with identical entries also hits dirty-hash cache and returns exact cached instance
        Map<String, Float> plain1 = Map.of("Expressions/Happy", 0.85f, "Expressions/Blush", 0.35f);
        Map<String, Float> plain2 = new LinkedHashMap<>();
        plain2.put("Expressions/Blush", 0.35f);
        plain2.put("Expressions/Happy", 0.85f);
        String p1 = CompanionAutoEmoteController.encodeSyncedExpressionWeightsJson(plain1, 0.40f, "Expressions/Happy");
        String p2 = CompanionAutoEmoteController.encodeSyncedExpressionWeightsJson(plain2, 0.40f, "Expressions/Happy");
        Assertions.assertSame(p1, p2, "Identical plain weight maps in different insertion order must share cached JSON");

        // Changing weight, blendSec, or legacyPath produces distinct dirty hash and valid JSON
        long hBase = CompanionAutoEmoteController.expressionWeightsDirtyHash(plain1, 0.40f, "Expressions/Happy");
        long hDiffWeight = CompanionAutoEmoteController.expressionWeightsDirtyHash(
                Map.of("Expressions/Happy", 0.80f, "Expressions/Blush", 0.35f), 0.40f, "Expressions/Happy");
        long hDiffBlend = CompanionAutoEmoteController.expressionWeightsDirtyHash(plain1, 0.30f, "Expressions/Happy");
        long hDiffLegacy = CompanionAutoEmoteController.expressionWeightsDirtyHash(plain1, 0.40f, "");
        Assertions.assertNotEquals(hBase, hDiffWeight);
        Assertions.assertNotEquals(hBase, hDiffBlend);
        Assertions.assertNotEquals(hBase, hDiffLegacy);

        // Verify FbxCompanionBridge parses our direct JSON identically
        FbxCompanionBridge.ExpressionWeightsRenderParams parsed =
                FbxCompanionBridge.parseExpressionWeightsJson(p1);
        Assertions.assertTrue(parsed.active());
        Assertions.assertEquals(0.40f, parsed.blendSec(), 1e-4f);
        Assertions.assertEquals("Expressions/Happy", parsed.legacyFallbackPath());
        Assertions.assertEquals(0.85f, parsed.weights().get("Expressions/Happy"), 1e-4f);
        Assertions.assertEquals(0.35f, parsed.weights().get("Expressions/Blush"), 1e-4f);

        // Zero-alloc verification on repeated identical encodeSyncedExpressionWeightsJson calls
        long encSanitizedBytes = measureMinBytesPerOp(200, 100, () ->
                CompanionAutoEmoteController.encodeSyncedExpressionWeightsJson(
                        blushPlan.weights(), blushPlan.blendSec(), "").length());
        long encPlainBytes = measureMinBytesPerOp(200, 100, () ->
                CompanionAutoEmoteController.encodeSyncedExpressionWeightsJson(
                        plain1, 0.40f, "Expressions/Happy").length());
        long praiseBytes = measureMinBytesPerOp(200, 100, () ->
                CompanionAutoEmoteController.isPraiseMessage("Brava Azy, ottimo lavoro!") ? 1L : 0L);
        if (encSanitizedBytes >= 0L) {
            Assertions.assertEquals(0L, encSanitizedBytes,
                    "Identical SanitizedWeightMap encodeSyncedExpressionWeightsJson must allocate 0 B/op");
        }
        if (encPlainBytes >= 0L) {
            Assertions.assertEquals(0L, encPlainBytes,
                    "Identical plain 2-entry Map encodeSyncedExpressionWeightsJson must allocate 0 B/op");
        }
        if (praiseBytes >= 0L) {
            Assertions.assertEquals(0L, praiseBytes, "isPraiseMessage must allocate 0 B/op");
        }
    }

    @Test
    void gazeTrackerAndGazeControllerHotPathsAreZeroAllocAndExact() {
        CompanionGazeTracker tracker = new CompanionGazeTracker();
        Vec3 eye = new Vec3(0.0, 65.62, 0.0);
        Vec3 target = new Vec3(-3.0, 65.62, 3.0);
        GazeInput steadyInput = CompanionGazeTracker.input(eye, 0.0F)
                .ageTicks(100.0)
                .combatTargetEyePos(target)
                .build();

        // Converge to steady locked state
        for (int i = 0; i < 60; i++) {
            tracker.update(steadyInput, CompanionGazeTracker.DEFAULT_DT_SEC);
        }
        GazeResult locked = tracker.currentResult();
        Assertions.assertEquals(GazePriority.COMBAT_HOSTILE, locked.priority());
        Assertions.assertEquals(45.0F, locked.relYawDeg(), 0.25F);

        // Steady-state update(), non-advancing updateAtAge(), and predicate helpers must allocate 0 B/op
        long steadyUpdateBytes = measureMinBytesPerOp(300, 150, () -> {
            GazeResult r = tracker.update(steadyInput, CompanionGazeTracker.DEFAULT_DT_SEC);
            return Float.floatToRawIntBits(r.relYawDeg() + r.relPitchDeg());
        });
        tracker.updateAtAge(steadyInput, 200.0);
        long sameAgeBytes = measureMinBytesPerOp(300, 150, () -> {
            GazeResult r = tracker.updateAtAge(steadyInput, 200.0);
            return Float.floatToRawIntBits(r.relYawDeg());
        });
        Vec3 playerEye = new Vec3(0.0, 65.62, 5.0);
        Vec3 playerLook = new Vec3(0.0, 0.0, -1.0);
        long gazePredicatesBytes = measureMinBytesPerOp(300, 150, () -> {
            long acc = 0L;
            if (CompanionGazeTracker.shouldSuppressGaze("hug_warm", "", false)) acc++;
            if (CompanionGazeTracker.isAffectionClipId("hug_warm")) acc++;
            if (CompanionGazeTracker.isBehindPartnerClipId("hug_from_behind")) acc++;
            if (CompanionGazeTracker.isBlockWorkContext("mining_ore", "Idle")) acc++;
            if (CompanionGazeTracker.isPlayerLookingAtCompanion(playerEye, playerLook, eye, 12.0)) acc++;
            return acc;
        });

        long gazeCtrlBytes = measureMinBytesPerOp(300, 150, () -> {
            long acc = 0L;
            GazeAngles dir = CompanionGazeController.anglesFromDirection("north", 0.0F);
            if (dir != null) acc += Float.floatToRawIntBits(dir.yaw());
            if (CompanionGazeController.isTransparentWindowBlockId("minecraft:pink_stained_glass_pane")) acc++;
            if (!CompanionGazeController.isTransparentWindowBlockId("minecraft:stone")) acc++;
            return acc;
        });

        if (steadyUpdateBytes >= 0L) {
            Assertions.assertEquals(0L, steadyUpdateBytes,
                    "Steady-state CompanionGazeTracker.update() must allocate 0 B/op");
        }
        if (sameAgeBytes >= 0L) {
            Assertions.assertEquals(0L, sameAgeBytes,
                    "Non-advancing CompanionGazeTracker.updateAtAge() must allocate 0 B/op");
        }
        if (gazePredicatesBytes >= 0L) {
            Assertions.assertEquals(0L, gazePredicatesBytes,
                    "CompanionGazeTracker hot predicates must allocate 0 B/op");
        }
        if (gazeCtrlBytes >= 0L) {
            Assertions.assertEquals(0L, gazeCtrlBytes,
                    "CompanionGazeController hot direction & window checks must allocate 0 B/op");
        }

        // Verify coordinate formatting parity with String.format(Locale.ROOT, "(%.2f, %.2f, %.2f)")
        Vec3 negPt = new Vec3(-12.345, 64.0, -0.004);
        GazeAngles angles = CompanionGazeController.computeLookAngles(eye, negPt);
        Assertions.assertEquals(
                String.format(Locale.ROOT, "(%.2f, %.2f, %.2f)", negPt.x, negPt.y, negPt.z),
                angles.targetSummary()
        );
    }

    @Test
    void allFourDirectorClassesHaveZeroClientOrFbxBytecodeRefs() throws Exception {
        Class<?>[] classes = {
                CompanionAnimationController.class,
                CompanionAutoEmoteController.class,
                CompanionGazeTracker.class,
                CompanionGazeController.class
        };
        for (Class<?> cls : classes) {
            String resource = cls.getName().replace('.', '/') + ".class";
            try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
                Assertions.assertNotNull(in, "Missing compiled bytecode for " + resource);
                String raw = new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
                Assertions.assertFalse(raw.contains("dev/fbxskins"),
                        "dev/fbxskins bytecode ref leaked into " + cls.getName());
                Assertions.assertFalse(raw.contains("net/minecraft/client"),
                        "net/minecraft/client bytecode ref leaked into " + cls.getName());
            }
        }
    }

    // -------------------------------------------------------------------------
    // Reference Original Matching Algorithm & Allocation Helper
    // -------------------------------------------------------------------------

    @FunctionalInterface
    private interface LongOp {
        long run();
    }

    private static volatile long blackhole = 0L;

    private static long measureMinBytesPerOp(int warmup, int windowOps, LongOp op) {
        java.lang.management.ThreadMXBean base = ManagementFactory.getThreadMXBean();
        if (!(base instanceof com.sun.management.ThreadMXBean sun) || !sun.isThreadAllocatedMemorySupported()) {
            return -1L;
        }
        if (!sun.isThreadAllocatedMemoryEnabled()) {
            sun.setThreadAllocatedMemoryEnabled(true);
        }
        long sink = 0L;
        for (int i = 0; i < warmup; i++) {
            sink ^= op.run();
        }
        blackhole ^= sink;

        long bestPerOp = Long.MAX_VALUE;
        for (int w = 0; w < 3; w++) {
            long before = sun.getCurrentThreadAllocatedBytes();
            long wsink = 0L;
            for (int i = 0; i < windowOps; i++) {
                wsink ^= op.run();
            }
            long after = sun.getCurrentThreadAllocatedBytes();
            blackhole ^= wsink;
            long perOp = Math.max(0L, after - before) / windowOps;
            if (perOp < bestPerOp) {
                bestPerOp = perOp;
            }
        }
        return bestPerOp;
    }

    private static final Map<String, String> REF_SHORTHANDS = Map.ofEntries(
            Map.entry("hug", "hug_warm"),
            Map.entry("abbraccio", "hug_warm"),
            Map.entry("abbracciami", "hug_warm"),
            Map.entry("abbraccia", "hug_warm"),
            Map.entry("caress", "caress_cheek"),
            Map.entry("carezza", "caress_cheek"),
            Map.entry("accarezza", "caress_cheek"),
            Map.entry("accarezzami", "caress_cheek"),
            Map.entry("headpat", "headpat_give"),
            Map.entry("cuddle", "cuddle_sit"),
            Map.entry("coccola", "cuddle_sit"),
            Map.entry("coccolami", "cuddle_sit"),
            Map.entry("kiss", "kiss_cheek"),
            Map.entry("bacio", "kiss_cheek"),
            Map.entry("dance", "dance_pop_bounce"),
            Map.entry("danza", "dance_pop_bounce"),
            Map.entry("balla", "dance_pop_bounce"),
            Map.entry("ballo", "dance_pop_bounce"),
            Map.entry("dance pop", "dance_pop_bounce"),
            Map.entry("dance cute", "dance_caramelldansen"),
            Map.entry("dance electronic", "dance_rave_glow"),
            Map.entry("dance classical", "dance_waltz_solo"),
            Map.entry("dance hiphop", "dance_hiphop_bounce"),
            Map.entry("dance acrobatic", "dance_spin_flourish"),
            Map.entry("mine", "work_mine_pickaxe"),
            Map.entry("scava", "work_mine_pickaxe"),
            Map.entry("mina", "work_mine_pickaxe"),
            Map.entry("build", "work_place_block"),
            Map.entry("costruisci", "work_place_block"),
            Map.entry("chop", "work_chop_axe"),
            Map.entry("taglia", "work_chop_axe"),
            Map.entry("craft", "work_craft_tinker"),
            Map.entry("shoot", "combat_rifle_ads"),
            Map.entry("spara", "combat_rifle_ads"),
            Map.entry("bow", "combat_bow_draw"),
            Map.entry("arco", "combat_bow_draw"),
            Map.entry("slash", "combat_sword_slash_1"),
            Map.entry("attacca", "combat_sword_slash_1"),
            Map.entry("block", "combat_shield_block"),
            Map.entry("para", "combat_shield_block"),
            Map.entry("reload", "combat_gun_reload"),
            Map.entry("ricarica", "combat_gun_reload"),
            Map.entry("wave", "emote_wave_friendly"),
            Map.entry("saluta", "emote_wave_friendly"),
            Map.entry("ciao", "emote_wave_friendly"),
            Map.entry("sit", "pose_sit_dangling"),
            Map.entry("siediti", "pose_sit_dangling"),
            Map.entry("lay", "pose_lay_stargaze"),
            Map.entry("sdraiati", "pose_lay_stargaze"),
            Map.entry("sleep", "surv_sleep_breathe"),
            Map.entry("dormi", "surv_sleep_breathe"),
            Map.entry("eat", "surv_eat_crunch"),
            Map.entry("mangia", "surv_eat_crunch"),
            Map.entry("drink", "surv_drink_potion"),
            Map.entry("bevi", "surv_drink_potion"),
            Map.entry("laugh", "emote_laugh_belly"),
            Map.entry("ridi", "emote_laugh_belly"),
            Map.entry("cry", "emote_cry_sob"),
            Map.entry("piangi", "emote_cry_sob"),
            Map.entry("idle", "idle_relaxed_breathe")
    );

    private static Optional<AnimationEntry> referenceResolveFull(String query, Map<String, AnimationEntry> catalog) {
        if (query == null || query.isBlank()) {
            return Optional.empty();
        }
        String trimmedLow = query.trim().toLowerCase(Locale.ROOT);
        String normQ = refNormalize(query);
        if (normQ.isEmpty()) {
            return Optional.empty();
        }
        AnimationEntry direct = catalog.get(trimmedLow);
        if (direct != null) {
            return Optional.of(direct);
        }
        String sh = REF_SHORTHANDS.get(normQ);
        if (sh != null) {
            return Optional.ofNullable(catalog.get(sh));
        }
        Map<String, String> exactAlias = new LinkedHashMap<>();
        for (AnimationEntry e : catalog.values()) {
            exactAlias.putIfAbsent(refNormalize(e.id()), e.id());
            exactAlias.putIfAbsent(refNormalize(e.displayName()), e.id());
            for (String a : e.aliases()) {
                String na = refNormalize(a);
                if (!na.isEmpty()) {
                    exactAlias.putIfAbsent(na, e.id());
                }
            }
        }
        String aliasHit = exactAlias.get(normQ);
        if (aliasHit != null) {
            return Optional.ofNullable(catalog.get(aliasHit));
        }
        return referenceResolvePool(query, catalog.values());
    }

    private static Optional<AnimationEntry> referenceResolvePool(String query, Iterable<AnimationEntry> pool) {
        if (query == null || query.isBlank()) {
            return Optional.empty();
        }
        String normQ = refNormalize(query);
        if (normQ.isEmpty()) {
            return Optional.empty();
        }
        AnimationEntry best = null;
        int bestScore = 0;
        for (AnimationEntry e : pool) {
            int score = refScoreMatch(e, normQ);
            if (score > bestScore) {
                bestScore = score;
                best = e;
            }
        }
        return Optional.ofNullable(best);
    }

    private static List<String> referenceListAnimations(List<AnimationEntry> base, String query) {
        String normQ = refNormalize(query);
        if (normQ.isEmpty()) {
            return base.stream().map(AnimationEntry::id).toList();
        }
        record Pair(String id, int score) {}
        List<Pair> scored = new ArrayList<>();
        for (AnimationEntry e : base) {
            int s = refScoreMatch(e, normQ);
            if (s > 0) {
                scored.add(new Pair(e.id(), s));
            }
        }
        scored.sort((a, b) -> {
            int cmp = Integer.compare(b.score, a.score);
            return cmp != 0 ? cmp : a.id.compareTo(b.id);
        });
        return scored.stream().map(Pair::id).toList();
    }

    private static int refScoreMatch(AnimationEntry e, String normQ) {
        String normId = refNormalize(e.id());
        if (normId.equals(normQ)) return 1000;
        String compactId = normId.replace("_", "");
        String compactQ = normQ.replace("_", "").replace(" ", "");
        if (compactId.equals(compactQ)) return 960;
        String normDisplay = refNormalize(e.displayName());
        if (normDisplay.equals(normQ)) return 940;
        for (String alias : e.aliases()) {
            String na = refNormalize(alias);
            if (na.equals(normQ)) return 920;
            if (na.replace(" ", "").replace("_", "").equals(compactQ)) return 900;
        }
        int best = 0;
        if (normId.startsWith(normQ) || normDisplay.startsWith(normQ)) {
            best = Math.max(best, 760);
        } else if (normId.contains(normQ) || normDisplay.contains(normQ)) {
            best = Math.max(best, 640);
        }
        for (String alias : e.aliases()) {
            String na = refNormalize(alias);
            if (na.isEmpty()) continue;
            if (na.startsWith(normQ)) {
                best = Math.max(best, 660 + Math.min(60, normQ.length() * 5));
            } else if (normQ.startsWith(na)) {
                best = Math.max(best, 440 + Math.min(50, na.length() * 4));
            } else if (na.contains(normQ)) {
                best = Math.max(best, 560 + Math.min(50, normQ.length() * 4));
            } else if (normQ.contains(na)) {
                best = Math.max(best, 400 + Math.min(40, na.length() * 3));
            }
        }
        String[] qTokens = normQ.split("[_\\s]+");
        if (qTokens.length > 0) {
            int meaningful = 0;
            int matched = 0;
            for (String qt : qTokens) {
                if (qt.length() < 2) continue;
                meaningful++;
                if (refTokenPresent(e, qt)) matched++;
            }
            if (meaningful > 0 && matched > 0) {
                int tokenScore = (matched == meaningful && meaningful >= 2)
                        ? (820 + matched * 20)
                        : ((matched * 480) / meaningful + matched * 25);
                best = Math.max(best, tokenScore);
            }
        }
        return best;
    }

    private static boolean refTokenPresent(AnimationEntry e, String token) {
        if (e.id().contains(token) || refNormalize(e.displayName()).contains(token)
                || e.category().contains(token) || e.subcategory().contains(token)) {
            return true;
        }
        String stem = token.length() >= 5 ? token.substring(0, 5) : token;
        for (String alias : e.aliases()) {
            String na = refNormalize(alias);
            if (na.contains(token)) return true;
            if (token.length() >= 5 && na.length() >= 5) {
                for (String aw : na.split(" ")) {
                    if (aw.length() >= 5 && (token.startsWith(aw) || aw.startsWith(stem))) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static String refNormalize(String raw) {
        if (raw == null || raw.isBlank()) return "";
        String decomposed = Normalizer.normalize(raw.trim().toLowerCase(Locale.ROOT), Normalizer.Form.NFD);
        StringBuilder sb = new StringBuilder(decomposed.length());
        boolean lastSep = false;
        for (int i = 0; i < decomposed.length(); i++) {
            char c = decomposed.charAt(i);
            if (Character.getType(c) == Character.NON_SPACING_MARK) continue;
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
