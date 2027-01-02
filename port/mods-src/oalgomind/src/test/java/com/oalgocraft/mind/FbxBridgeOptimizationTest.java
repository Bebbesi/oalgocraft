package com.oalgocraft.mind;

import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.GoGoLocoState;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.ModelCatalog;
import com.oalgocraft.mind.companion.client.CompanionClientSetup;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge.AnimationRenderParams;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge.EffectiveMenuState;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge.ExpressionWeightsRenderParams;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge.GoGoLocoRenderParams;
import com.oalgocraft.mind.companion.client.OalgoCompanionRenderer;
import java.io.InputStream;
import java.lang.management.ManagementFactory;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.world.entity.LivingEntity;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Pure-Java JUnit 5 optimization &amp; zero-regression test suite for Wave 13 Track 5:
 * {@link FbxCompanionBridge}, {@link OalgoCompanionRenderer}, {@link CompanionClientSetup},
 * and {@link FbxModelCatalogReader}.
 */
class FbxBridgeOptimizationTest {

    private static final String MODEL_JSON_V1 = """
            {
              "menuState": {
                "Outfit/Jacket": 1.0,
                "Sliders/Glow": 0.5
              },
              "menu": [
                {
                  "path": "Outfit Sets/Casual",
                  "kind": "preset",
                  "setValues": {"Outfit/Jacket": 1.0, "Outfit/Hood": 0.0}
                },
                {
                  "path": "Outfit Sets/Stealth",
                  "kind": "preset",
                  "setValues": {"Outfit/Jacket": 0.0, "Outfit/Hood": 1.0}
                },
                {
                  "path": "Outfit/Jacket",
                  "kind": "toggle",
                  "group": "top",
                  "defaultOn": true
                },
                {
                  "path": "Outfit/Hood",
                  "kind": "toggle",
                  "group": "top",
                  "defaultOn": false
                },
                {
                  "path": "Materials/Glossy",
                  "kind": "toggle",
                  "defaultOn": false,
                  "swaps": {"Mat_Suit": "Mat_Suit_Gloss"}
                },
                {
                  "path": "Sliders/Glow",
                  "kind": "slider",
                  "param": "glow",
                  "min": 0.0,
                  "max": 2.0,
                  "defaultValue": 0.5
                },
                {
                  "path": "Expressions/Smile",
                  "kind": "toggle",
                  "group": "expr",
                  "shapes": {"Smile": 1.0}
                },
                {
                  "path": "Expressions/Angry",
                  "kind": "toggle",
                  "group": "expr",
                  "shapes": {"Angry": 1.0}
                }
              ]
            }
            """;

    private static final String MODEL_JSON_V2 = """
            {
              "menu": [
                {"path": "Outfit/CyberCloak", "kind": "toggle", "defaultOn": true},
                {"path": "Expressions/Wink", "kind": "toggle", "shapes": {"Wink": 1.0}}
              ]
            }
            """;

    /**
     * Zero-alloc v5 stub mirroring exact {@code dev.fbxskins.client.FbxEntityApi} MethodHandle
     * contracts with zero compile-time {@code dev.fbxskins.*} references.
     */
    public static final class ZeroAllocV5StubApi {
        static volatile boolean available = true;
        static final AtomicInteger SPEAKING_CALLS = new AtomicInteger();
        static final AtomicInteger EXPR_CALLS = new AtomicInteger();
        static final AtomicInteger LOOK_CALLS = new AtomicInteger();
        static final AtomicInteger GOGO_CALLS = new AtomicInteger();
        static final AtomicInteger ANIM_CALLS = new AtomicInteger();
        static final AtomicInteger MENU_BATCH_CALLS = new AtomicInteger();
        static final AtomicInteger MENU_RESET_CALLS = new AtomicInteger();
        static final AtomicInteger CLEAR_CALLS = new AtomicInteger();
        static final Map<UUID, Map<String, Float>> MENUS = new ConcurrentHashMap<>();
        static final Map<UUID, Map<String, Float>> EXPRS = new ConcurrentHashMap<>();
        static final Map<UUID, Float> EXPR_BLENDS = new ConcurrentHashMap<>();
        static volatile float lastLookYaw;
        static volatile float lastLookPitch;
        static volatile boolean lastSpeaking;
        static volatile float lastSpeakingAmp;

        static void reset() {
            available = true;
            SPEAKING_CALLS.set(0);
            EXPR_CALLS.set(0);
            LOOK_CALLS.set(0);
            GOGO_CALLS.set(0);
            ANIM_CALLS.set(0);
            MENU_BATCH_CALLS.set(0);
            MENU_RESET_CALLS.set(0);
            CLEAR_CALLS.set(0);
            MENUS.clear();
            EXPRS.clear();
            EXPR_BLENDS.clear();
            lastLookYaw = 0.0f;
            lastLookPitch = 0.0f;
            lastSpeaking = false;
            lastSpeakingAmp = 0.0f;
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

        public static Map<String, Float> getEntityMenuState(UUID entityId) {
            Map<String, Float> m = MENUS.get(entityId);
            return m == null ? Map.of() : m;
        }

        public static boolean setEntityMenuBatch(UUID entityId, String modelKey, Map<String, Float> values) {
            MENU_BATCH_CALLS.incrementAndGet();
            MENUS.put(entityId, new LinkedHashMap<>(values));
            return true;
        }

        public static boolean resetEntityMenu(UUID entityId, String modelKey) {
            MENU_RESET_CALLS.incrementAndGet();
            MENUS.remove(entityId);
            return true;
        }

        public static void clearEntityState(UUID entityId) {
            CLEAR_CALLS.incrementAndGet();
            MENUS.remove(entityId);
            EXPRS.remove(entityId);
            EXPR_BLENDS.remove(entityId);
        }

        public static boolean setEntityGoGoLoco(UUID entityId, String pose, float heightOffset, boolean poseLock) {
            GOGO_CALLS.incrementAndGet();
            return available;
        }

        public static boolean setEntityAnimation(
                UUID entityId, String animId, float speed, float blendSec, boolean loop, String layer
        ) {
            ANIM_CALLS.incrementAndGet();
            return available;
        }

        public static boolean clearEntityAnimation(UUID entityId, String layer, float blendSec) {
            return available;
        }

        public static boolean setEntityLookTarget(UUID entityId, float relYaw, float relPitch) {
            LOOK_CALLS.incrementAndGet();
            lastLookYaw = relYaw;
            lastLookPitch = relPitch;
            return available;
        }

        public static boolean setEntitySpeakingState(UUID entityId, boolean speaking, float amplitude) {
            SPEAKING_CALLS.incrementAndGet();
            lastSpeaking = speaking;
            lastSpeakingAmp = amplitude;
            return available;
        }

        public static boolean setEntityExpressionWeights(
                UUID entityId, Map<String, Float> weights, float blendSec
        ) {
            EXPR_CALLS.incrementAndGet();
            EXPRS.put(entityId, weights);
            EXPR_BLENDS.put(entityId, blendSec);
            return available;
        }

        public static String getClipSourceInfoJson() {
            return "{\"totalCount\":192,\"bakedCount\":192,\"proceduralCount\":0,"
                    + "\"loadedBakedCount\":192,\"packCount\":16,\"bakedRatio\":1.0,\"categories\":[]}";
        }
    }

    @BeforeEach
    void setUp() {
        FbxCompanionBridge.resetForTest();
        ZeroAllocV5StubApi.reset();
        FbxModelCatalogReader.setGameDirOverrideForTest(null);
        FbxModelCatalogReader.clearCacheForTest();
    }

    @AfterEach
    void tearDown() {
        FbxCompanionBridge.resetForTest();
        ZeroAllocV5StubApi.reset();
        FbxModelCatalogReader.setGameDirOverrideForTest(null);
        FbxModelCatalogReader.clearCacheForTest();
    }

    @Test
    void expressionJsonHashCacheEliminatesRedundantParsesAndRestoresOnModelSwitch() {
        FbxCompanionBridge.setApiClassNameForTest(ZeroAllocV5StubApi.class.getName());
        UUID id = UUID.randomUUID();
        String exprHappy = "{\"blendSec\":0.3,\"legacyPath\":\"Expressions/Smile\",\"weights\":{\"Happy\":0.85,\"Blush\":0.25}}";
        String exprAngry = "{\"blendSec\":0.2,\"legacyPath\":\"Expressions/Angry\",\"weights\":{\"Angry\":1.0}}";
        String menuJson = "{\"Outfit/Jacket\":1.0,\"Expressions/Smile\":1.0}";

        // 1. First sync applies weights once.
        Assertions.assertTrue(FbxCompanionBridge.syncEntityExpressionWeightsJson(id, exprHappy));
        Assertions.assertEquals(1, ZeroAllocV5StubApi.EXPR_CALLS.get());
        Assertions.assertEquals(0.85f, ZeroAllocV5StubApi.EXPRS.get(id).get("Happy"), 1e-5f);
        Assertions.assertEquals(0.25f, ZeroAllocV5StubApi.EXPRS.get(id).get("Blush"), 1e-5f);
        Assertions.assertEquals(0.3f, ZeroAllocV5StubApi.EXPR_BLENDS.get(id), 1e-5f);

        // 2. 500 identical ticks/frames hit JSON hash cache -> ZERO backend invocations.
        for (int i = 0; i < 500; i++) {
            // Also test equal-value fresh String instances (not just reference identity).
            String candidate = (i % 2 == 0) ? exprHappy : new String(exprHappy);
            Assertions.assertFalse(FbxCompanionBridge.syncEntityExpressionWeightsJson(id, candidate));
        }
        Assertions.assertEquals(1, ZeroAllocV5StubApi.EXPR_CALLS.get());

        // 3. Changing expression JSON immediately propagates new weights.
        Assertions.assertTrue(FbxCompanionBridge.syncEntityExpressionWeightsJson(id, exprAngry));
        Assertions.assertEquals(2, ZeroAllocV5StubApi.EXPR_CALLS.get());
        Assertions.assertEquals(1.0f, ZeroAllocV5StubApi.EXPRS.get(id).get("Angry"), 1e-5f);

        // 4. Effective render menu strips legacy fallback path under v5 and caches exact result instance.
        ExpressionWeightsRenderParams parsedHappy = FbxCompanionBridge.parseExpressionWeightsJson(exprHappy);
        Assertions.assertSame(parsedHappy, FbxCompanionBridge.parseExpressionWeightsJson(exprHappy));
        EffectiveMenuState eff1 = FbxCompanionBridge.resolveEffectiveMenuForRender(menuJson, parsedHappy, true);
        EffectiveMenuState eff2 = FbxCompanionBridge.resolveEffectiveMenuForRender(menuJson, parsedHappy, true);
        Assertions.assertSame(eff1, eff2, "Repeated render-frame menu resolution must return cached instance");
        Assertions.assertEquals(Map.of("Outfit/Jacket", 1.0f), eff1.menuOverrides());
        Assertions.assertTrue(eff1.menuKey().contains("|v5expr:Expressions/Smile"));

        // Without v5, legacy fallback toggle stays intact.
        EffectiveMenuState effLegacy = FbxCompanionBridge.resolveEffectiveMenuForRender(menuJson, parsedHappy, false);
        Assertions.assertEquals(Map.of("Outfit/Jacket", 1.0f, "Expressions/Smile", 1.0f), effLegacy.menuOverrides());
        Assertions.assertEquals(menuJson, effLegacy.menuKey());

        // 5. Model switch clears entity state -> subsequent expression sync immediately restores active expression!
        FbxCompanionBridge.syncEntityMenuState(id, "ModelA", eff1.menuKey(), eff1.menuOverrides());
        FbxCompanionBridge.syncEntityMenuState(id, "ModelB", eff1.menuKey(), eff1.menuOverrides());
        Assertions.assertEquals(1, ZeroAllocV5StubApi.CLEAR_CALLS.get());
        Assertions.assertTrue(FbxCompanionBridge.syncEntityExpressionWeightsJson(id, exprAngry),
                "Expression must immediately re-sync after model switch cleared entity state");
        Assertions.assertEquals(3, ZeroAllocV5StubApi.EXPR_CALLS.get());

        // 6. Clearing expression JSON fades back to neutral ONCE, then stays idle no-op.
        Assertions.assertTrue(FbxCompanionBridge.syncEntityExpressionWeightsJson(id, ""));
        Assertions.assertEquals(4, ZeroAllocV5StubApi.EXPR_CALLS.get());
        Assertions.assertTrue(ZeroAllocV5StubApi.EXPRS.get(id).isEmpty());
        Assertions.assertFalse(FbxCompanionBridge.syncEntityExpressionWeightsJson(id, ""));
        Assertions.assertEquals(4, ZeroAllocV5StubApi.EXPR_CALLS.get());
    }

    @Test
    void hotFrameAndTickBridgePathsAllocateZeroBytesInSteadyState() {
        FbxCompanionBridge.setApiClassNameForTest(ZeroAllocV5StubApi.class.getName());
        UUID id = UUID.randomUUID();
        String model = "DemoAvatar";
        String pose = "sit_crossed";
        String gogoJson = "{\"heightOffset\":0.25,\"poseLock\":true,\"autoStand\":false}";
        String animJson = "{\"animId\":\"dance_pop_bounce\",\"speed\":1.0,\"blendSec\":0.3,\"loop\":true,\"layer\":\"FULL_BODY\",\"startedAtTick\":42}";
        String menuJson = "{\"Outfit/Jacket\":1.0,\"Expressions/Smile\":1.0}";
        String exprJson = "{\"blendSec\":0.25,\"legacyPath\":\"Expressions/Smile\",\"weights\":{\"Happy\":0.9}}";

        // Prime caches & sync initial steady state.
        ExpressionWeightsRenderParams expr0 = FbxCompanionBridge.parseExpressionWeightsJson(exprJson);
        EffectiveMenuState eff0 = FbxCompanionBridge.resolveEffectiveMenuForRender(menuJson, expr0, true);
        FbxCompanionBridge.syncEntityMenuState(id, model, eff0.menuKey(), eff0.menuOverrides());
        FbxCompanionBridge.syncEntityExpressionWeightsJson(id, exprJson);
        AnimationRenderParams anim0 = FbxCompanionBridge.parseAnimationJson(animJson);
        FbxCompanionBridge.syncEntityAnimationState(id, anim0);
        FbxCompanionBridge.updateEntityMouthOpenness(id, true, 0.5f, 1.0f);

        // Warm up JIT C2 compilation across the full hot frame + tick path.
        float sink = 0.0f;
        for (int i = 0; i < 4_000; i++) {
            sink += runHotFrameAndTickStep(id, model, pose, gogoJson, animJson, menuJson, exprJson, i);
        }

        // Measure steady-state allocations over 5,000 full render-frame + client-tick cycles.
        com.sun.management.ThreadMXBean bean =
                (com.sun.management.ThreadMXBean) ManagementFactory.getThreadMXBean();
        Assertions.assertTrue(bean.isThreadAllocatedMemorySupported(), "Thread allocation tracking required");
        long tid = Thread.currentThread().threadId();
        int iters = 5_000;
        long before = bean.getThreadAllocatedBytes(tid);
        for (int i = 0; i < iters; i++) {
            sink += runHotFrameAndTickStep(id, model, pose, gogoJson, animJson, menuJson, exprJson, i + 4_000);
        }
        long after = bean.getThreadAllocatedBytes(tid);
        long bytesPerIter = (after - before) / iters;

        Assertions.assertTrue(Float.isFinite(sink));
        Assertions.assertEquals(0L, bytesPerIter,
                "Expected 0 B/frame steady-state allocation across FBX bridge hot path, got "
                        + bytesPerIter + " B/iter (total=" + (after - before) + " B)");
    }

    private static float runHotFrameAndTickStep(
            UUID id,
            String model,
            String pose,
            String gogoJson,
            String animJson,
            String menuJson,
            String exprJson,
            int tick
    ) {
        String effModel = FbxCompanionBridge.resolveEffectiveModel(model);
        GoGoLocoRenderParams gogo = FbxCompanionBridge.parseGoGoLocoJson(gogoJson);
        AnimationRenderParams anim = FbxCompanionBridge.parseAnimationJson(animJson);
        float mouth = FbxCompanionBridge.updateEntityMouthOpenness(id, true, 0.42f, tick * 0.5f);
        boolean v5 = FbxCompanionBridge.isV5Available();
        ExpressionWeightsRenderParams expr = FbxCompanionBridge.parseExpressionWeightsJson(exprJson);
        EffectiveMenuState effMenu = FbxCompanionBridge.resolveEffectiveMenuForRender(menuJson, expr, v5);
        FbxCompanionBridge.syncEntityMenuState(id, effModel, effMenu.menuKey(), effMenu.menuOverrides());
        FbxCompanionBridge.syncEntityExpressionWeightsJson(id, exprJson);
        FbxCompanionBridge.setEntityGoGoLoco(id, pose, gogo.heightOffset(), gogo.poseLock());
        FbxCompanionBridge.syncEntityAnimationState(id, anim);
        FbxCompanionBridge.setEntityLookTarget(id, 12.5f, -4.0f);
        FbxCompanionBridge.syncEntitySpeakingState(id, true, 0.42f, tick);
        float offsetY = FbxCompanionBridge.computeNameplateOffsetY(pose, gogo.heightOffset());
        return mouth + offsetY;
    }

    @Test
    void catalogReaderCachesJsonAndZipByMtimeAndSizeWithoutReparsing(@TempDir Path tempGameDir) throws Exception {
        FbxModelCatalogReader.setGameDirOverrideForTest(tempGameDir);
        Path cfgSkins = tempGameDir.resolve("config/fbxskins");
        Path jsonDir = cfgSkins.resolve("DemoAvatar");
        Files.createDirectories(jsonDir);
        Path jsonFile = jsonDir.resolve("DemoAvatar.json");
        Files.writeString(jsonFile, MODEL_JSON_V1, StandardCharsets.UTF_8);

        // 1. First load parses disk JSON exactly once; 500 subsequent queries hit mtime+size cache.
        ModelCatalog first = FbxModelCatalogReader.loadCatalog("DemoAvatar");
        Assertions.assertFalse(first.isEmpty());
        Assertions.assertEquals(1L, FbxModelCatalogReader.getDiskParseCountForTest());
        Assertions.assertEquals(2, first.outfitSets().size());
        Assertions.assertEquals(2, first.expressions().size());

        for (int i = 0; i < 500; i++) {
            ModelCatalog cached = FbxModelCatalogReader.loadCatalog("DemoAvatar");
            Assertions.assertSame(first, cached, "Warm cache hit must return identical ModelCatalog instance");
        }
        Assertions.assertEquals(1L, FbxModelCatalogReader.getDiskParseCountForTest(),
                "500 cached JSON catalog queries must NOT re-parse disk JSON");

        // 2. Bumping mtime triggers re-parse cleanly.
        FileTime bumped = FileTime.from(Files.getLastModifiedTime(jsonFile).toInstant().plusSeconds(5));
        Files.setLastModifiedTime(jsonFile, bumped);
        ModelCatalog afterMtime = FbxModelCatalogReader.loadCatalog("DemoAvatar");
        Assertions.assertEquals(2L, FbxModelCatalogReader.getDiskParseCountForTest());
        Assertions.assertEquals(first.items().size(), afterMtime.items().size());

        // 3. Editing content & size immediately invalidates cache and loads updated catalog.
        Files.writeString(jsonFile, MODEL_JSON_V2, StandardCharsets.UTF_8);
        Files.setLastModifiedTime(jsonFile, FileTime.from(Instant.now().plusSeconds(10)));
        ModelCatalog updated = FbxModelCatalogReader.loadCatalog("DemoAvatar");
        Assertions.assertEquals(3L, FbxModelCatalogReader.getDiskParseCountForTest());
        Assertions.assertEquals(2, updated.items().size());
        Assertions.assertTrue(updated.findMenuItem("Outfit/CyberCloak").isPresent());

        // 4. ZIP-archived avatar catalog: parsed once, cached across 500 queries by mtime+size!
        Path zipFile = cfgSkins.resolve("ZippedAvatar.zip");
        writeZipWithCatalog(zipFile, "ZippedAvatar/ZippedAvatar.json", MODEL_JSON_V1);

        Assertions.assertEquals("disk", FbxModelCatalogReader.resolveCatalogSource("ZippedAvatar"));
        ModelCatalog zipFirst = FbxModelCatalogReader.loadCatalog("ZippedAvatar");
        Assertions.assertFalse(zipFirst.isEmpty());
        Assertions.assertEquals(4L, FbxModelCatalogReader.getDiskParseCountForTest());
        Assertions.assertEquals(2, zipFirst.outfitSets().size());

        for (int i = 0; i < 500; i++) {
            ModelCatalog zipCached = FbxModelCatalogReader.loadCatalog("ZippedAvatar");
            Assertions.assertSame(zipFirst, zipCached, "Warm ZIP cache hit must return identical ModelCatalog");
        }
        Assertions.assertEquals(4L, FbxModelCatalogReader.getDiskParseCountForTest(),
                "500 cached ZIP catalog queries must NOT re-open or re-parse ZIP on disk");

        // Updating ZIP file invalidates cache and parses new content immediately.
        writeZipWithCatalog(zipFile, "ZippedAvatar/ZippedAvatar.json", MODEL_JSON_V2);
        Files.setLastModifiedTime(zipFile, FileTime.from(Instant.now().plusSeconds(15)));
        ModelCatalog zipUpdated = FbxModelCatalogReader.loadCatalog("ZippedAvatar");
        Assertions.assertEquals(5L, FbxModelCatalogReader.getDiskParseCountForTest());
        Assertions.assertTrue(zipUpdated.findMenuItem("Expressions/Wink").isPresent());

        // Dropping a higher-priority config/fbxskins/<model>/<model>.json overrides ZIP immediately.
        Path overrideDir = cfgSkins.resolve("ZippedAvatar");
        Files.createDirectories(overrideDir);
        Files.writeString(overrideDir.resolve("ZippedAvatar.json"), MODEL_JSON_V1, StandardCharsets.UTF_8);
        ModelCatalog overridden = FbxModelCatalogReader.loadCatalog("ZippedAvatar");
        Assertions.assertEquals(6L, FbxModelCatalogReader.getDiskParseCountForTest());
        Assertions.assertTrue(overridden.findPreset("Stealth").isPresent());
    }

    @Test
    void catalogIndexCachesCategoryViewsDefaultValuesAndPreservesBilingualFuzzyParity() {
        ModelCatalog cat = FbxModelCatalogReader.parseCatalog("IndexedAvatar", MODEL_JSON_V1, null);

        // Cached category views & default effective values return identical immutable instances.
        Assertions.assertSame(cat.outfitSets(), cat.outfitSets());
        Assertions.assertSame(cat.toggles(), cat.toggles());
        Assertions.assertSame(cat.sliders(), cat.sliders());
        Assertions.assertSame(cat.expressions(), cat.expressions());
        Assertions.assertSame(cat.materialSwaps(), cat.materialSwaps());
        Assertions.assertSame(cat.poseTriggers(), cat.poseTriggers());
        Assertions.assertSame(cat.computeEffectiveValues(Map.of()), cat.computeEffectiveValues(null));

        // Exact, case-insensitive, leaf, normalized, and bilingual Italian/English matching.
        Assertions.assertEquals("Outfit/Jacket", cat.findMenuItem("Outfit/Jacket").orElseThrow().path());
        Assertions.assertEquals("Outfit/Jacket", cat.findMenuItem("outfit/jacket").orElseThrow().path());
        Assertions.assertEquals("Outfit/Hood", cat.findMenuItem("Hood").orElseThrow().path());
        Assertions.assertEquals("Outfit/Hood", cat.findToggleOrSlider("cappuccio").orElseThrow().path());
        Assertions.assertEquals("Expressions/Smile", cat.findExpression("sorridi").orElseThrow().path());
        Assertions.assertEquals("Expressions/Angry", cat.findExpression("arrabbiata").orElseThrow().path());
        Assertions.assertEquals("Outfit Sets/Stealth", cat.findPreset("stealth").orElseThrow().path());

        // GoGoLoco resolution + prompt footer parity.
        Assertions.assertEquals(Optional.of("sit_crossed"), FbxModelCatalogReader.resolveGoGoLocoPose("gambe incrociate"));
        Assertions.assertEquals(Optional.of("float_meditate"), FbxModelCatalogReader.resolveGoGoLocoPose("medita"));
        String prompt = FbxModelCatalogReader.buildPromptContextBlock(cat, Map.of(), GoGoLocoState.DEFAULT);
        Assertions.assertTrue(prompt.contains("GoGoLoco Poses by Category:"));
        Assertions.assertTrue(prompt.contains("sit_crossed"));
        Assertions.assertTrue(prompt.contains("Outfit Sets/Casual"));
    }

    @Test
    void bytecodeHasZeroFbxSkinsRefsAndZeroClientRefsInCatalogReader() throws Exception {
        List<Class<?>> allTargetClasses = List.of(
                FbxCompanionBridge.class,
                OalgoCompanionRenderer.class,
                CompanionClientSetup.class,
                FbxModelCatalogReader.class
        );
        for (Class<?> cls : allTargetClasses) {
            auditClassAndNested(cls, cls == FbxCompanionBridge.class, cls == FbxModelCatalogReader.class);
        }
    }

    private static void auditClassAndNested(
            Class<?> rootClass,
            boolean allowStringClassName,
            boolean forbidMinecraftClient
    ) throws Exception {
        auditSingleClassBytecode(rootClass, allowStringClassName, forbidMinecraftClient);
        for (Class<?> nested : rootClass.getDeclaredClasses()) {
            auditSingleClassBytecode(nested, false, forbidMinecraftClient);
        }
    }

    private static void auditSingleClassBytecode(
            Class<?> cls,
            boolean allowStringClassName,
            boolean forbidMinecraftClient
    ) throws Exception {
        String resource = cls.getName().replace('.', '/') + ".class";
        try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
            Assertions.assertNotNull(in, "Missing compiled class bytecode: " + resource);
            String raw = new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
            Assertions.assertFalse(raw.contains("dev/fbxskins"),
                    "Hard bytecode reference 'dev/fbxskins' leaked into " + cls.getName());
            if (!allowStringClassName) {
                Assertions.assertFalse(raw.contains("dev.fbxskins"),
                        "String reference 'dev.fbxskins' leaked into " + cls.getName());
            }
            if (forbidMinecraftClient) {
                Assertions.assertFalse(raw.contains("net/minecraft/client"),
                        "Client bytecode reference 'net/minecraft/client' leaked into server-safe " + cls.getName());
            }
            if (cls == FbxCompanionBridge.class) {
                Assertions.assertFalse(raw.contains("invokeWithArguments"),
                        "FbxCompanionBridge must use exact typed invokeExact, not varargs invokeWithArguments");
            }
        }
    }

    private static void writeZipWithCatalog(Path zipPath, String entryName, String json) throws Exception {
        try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(zipPath))) {
            zos.putNextEntry(new ZipEntry("dummy.fbx"));
            zos.write("FBX_STUB".getBytes(StandardCharsets.UTF_8));
            zos.closeEntry();
            zos.putNextEntry(new ZipEntry(entryName));
            zos.write(json.getBytes(StandardCharsets.UTF_8));
            zos.closeEntry();
        }
    }
}
