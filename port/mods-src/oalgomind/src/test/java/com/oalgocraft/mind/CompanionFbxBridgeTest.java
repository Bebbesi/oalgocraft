package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import com.mojang.brigadier.tree.ArgumentCommandNode;
import com.mojang.brigadier.tree.CommandNode;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.bridge.CommandRegistry;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.client.CompanionClientBridge;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.CompanionRosterEntry;
import com.oalgocraft.mind.companion.client.CompanionClientSetup;
import com.oalgocraft.mind.companion.client.CompanionRenderState;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge;
import com.oalgocraft.mind.companion.client.OalgoCompanionRenderer;
import com.oalgocraft.mind.companion.command.CompanionCommands;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.core.OalgoMindConfig;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.SuggestionBox;
import net.minecraft.commands.arguments.SerializableArgument;
import net.minecraft.world.entity.LivingEntity;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Pure-Java JUnit 5 tests for {@link FbxCompanionBridge} (v1 + v2 optional MethodHandle bindings,
 * graceful fallback when {@code fbxskins} is absent or older, GoGoLoco JSON parsing, nameplate
 * Y-offset tracking, lip-sync decay, zero {@code dev/fbxskins} bytecode leaks), FBX fields on
 * {@link CompanionProfile}, {@link OalgoMindConfig#defaultFbxModel()},
 * {@link CompanionCommands#parseOutfitCommandArgs}, {@link CompanionRpcHandler} FBX RPC
 * registration/permissions, and bilingual lang key parity.
 */
class CompanionFbxBridgeTest {

    /**
     * Public static stub mirroring the exact v2 {@code dev.fbxskins.client.FbxEntityApi} signature
     * contract (all 12 v1 + 7 v2 methods) so {@link FbxCompanionBridge}'s real {@code MethodHandle}
     * lookup is tested end-to-end with zero compile-time dependency on {@code fbxskins}.
     */
    public static final class FakeFbxEntityApi {
        static volatile boolean available = true;
        static final Map<String, Path> EXTERNAL_MODELS = new ConcurrentHashMap<>();
        static final List<String> PRELOADED = new ArrayList<>();
        static final Map<UUID, Map<String, Float>> ENTITY_MENUS = new ConcurrentHashMap<>();
        static final Map<UUID, FakeGoGoState> ENTITY_GOGO = new ConcurrentHashMap<>();
        static volatile int attachCalls = 0;

        record FakeGoGoState(String pose, float heightOffset, boolean poseLock) {
            String toJson() {
                return "{\"pose\":\"" + pose + "\",\"heightOffset\":" + heightOffset
                        + ",\"poseLock\":" + poseLock + "}";
            }
        }

        static final Set<String> VALID_POSES = Set.of(
                "off", "stand_relaxed", "sit_floor", "sit_crossed", "crouch_low",
                "lay_back", "float_zerog", "dance_1", "afk_sit"
        );

        static void reset() {
            available = true;
            EXTERNAL_MODELS.clear();
            PRELOADED.clear();
            ENTITY_MENUS.clear();
            ENTITY_GOGO.clear();
            attachCalls = 0;
        }

        public static boolean isAvailable() {
            return available;
        }

        public static void registerExternalModel(String modelKey, Path modelDir) {
            if (modelKey != null && modelDir != null) {
                EXTERNAL_MODELS.put(modelKey, modelDir);
            }
        }

        public static boolean hasModel(String modelKey) {
            return "DemoAvatar".equals(modelKey) || EXTERNAL_MODELS.containsKey(modelKey);
        }

        public static void preloadModel(String modelKey) {
            if (modelKey != null) {
                PRELOADED.add(modelKey);
            }
        }

        public static boolean attach(
                LivingEntity entity,
                AvatarRenderState state,
                String modelKey,
                float mouthOpenness,
                String poseName,
                Map<String, Float> menuOverrides
        ) {
            attachCalls++;
            return available && hasModel(modelKey);
        }

        public static RenderLayer<AvatarRenderState, PlayerModel> createLayer(
                RenderLayerParent<AvatarRenderState, PlayerModel> parent
        ) {
            return null;
        }

        public static List<String> listAvailableModels() {
            List<String> out = new ArrayList<>();
            out.add("DemoAvatar");
            out.addAll(EXTERNAL_MODELS.keySet());
            return List.copyOf(out);
        }

        public static List<String> listMenuItems(String modelKey) {
            if ("DemoAvatar".equals(modelKey)) {
                return List.of("Outfit Sets/Default", "Outfit Sets/Rave", "Outfit/Jacket", "Outfit/Visor", "Hair/Length");
            }
            return List.of();
        }

        public static List<String> listPoses() {
            return List.of("off", "sit_crossed", "lay_back", "float_zerog", "dance_1");
        }

        public static boolean setEntityMenuValue(UUID entityId, String modelKey, String path, float value) {
            if (entityId == null || path == null || path.isBlank()) {
                return false;
            }
            ENTITY_MENUS.computeIfAbsent(entityId, k -> new LinkedHashMap<>()).put(path, value);
            return true;
        }

        public static Map<String, Float> getEntityMenuState(UUID entityId) {
            Map<String, Float> m = ENTITY_MENUS.get(entityId);
            return m == null ? Map.of() : Map.copyOf(m);
        }

        public static void clearEntityState(UUID entityId) {
            if (entityId != null) {
                ENTITY_MENUS.remove(entityId);
                ENTITY_GOGO.remove(entityId);
            }
        }

        // --- v2 FbxEntityApi extensions ---

        public static String getMenuCatalogJson(String modelKey) {
            if (!"DemoAvatar".equals(modelKey)) {
                return "[]";
            }
            return "["
                    + "{\"path\":\"Outfit Sets/Rave\",\"kind\":\"preset\",\"setValues\":{\"Outfit/Jacket\":0.0,\"Outfit/Visor\":1.0}},"
                    + "{\"path\":\"Outfit/Jacket\",\"kind\":\"toggle\",\"defaultOn\":true,\"forceHide\":[]},"
                    + "{\"path\":\"Outfit/Visor\",\"kind\":\"toggle\",\"defaultOn\":false,\"forceHide\":[]},"
                    + "{\"path\":\"Hair/Length\",\"kind\":\"slider\",\"defaultValue\":0.5,\"min\":0.0,\"max\":1.0}"
                    + "]";
        }

        public static boolean applyEntityPreset(UUID entityId, String modelKey, String presetPath) {
            if (entityId == null || !"DemoAvatar".equals(modelKey) || presetPath == null) {
                return false;
            }
            if ("Outfit Sets/Rave".equalsIgnoreCase(presetPath) || "Rave".equalsIgnoreCase(presetPath)) {
                Map<String, Float> state = ENTITY_MENUS.computeIfAbsent(entityId, k -> new LinkedHashMap<>());
                state.put("Outfit/Jacket", 0.0f);
                state.put("Outfit/Visor", 1.0f);
                return true;
            }
            return false;
        }

        public static boolean setEntityMenuBatch(UUID entityId, String modelKey, Map<String, Float> values) {
            if (entityId == null || !"DemoAvatar".equals(modelKey) || values == null || values.isEmpty()) {
                return false;
            }
            Set<String> known = Set.of("Outfit/Jacket", "Outfit/Visor", "Hair/Length");
            for (Map.Entry<String, Float> e : values.entrySet()) {
                if (e.getKey() == null || !known.contains(e.getKey())
                        || e.getValue() == null || !Float.isFinite(e.getValue())) {
                    return false;
                }
            }
            Map<String, Float> state = ENTITY_MENUS.computeIfAbsent(entityId, k -> new LinkedHashMap<>());
            state.putAll(values);
            return true;
        }

        public static boolean resetEntityMenu(UUID entityId, String modelKey) {
            if (entityId == null || !"DemoAvatar".equals(modelKey)) {
                return false;
            }
            ENTITY_MENUS.remove(entityId);
            return true;
        }

        public static String getGoGoLocoOptionsJson() {
            return "{\"poses\":[{\"id\":\"off\",\"category\":\"stand\",\"label\":\"Off\"},"
                    + "{\"id\":\"sit_crossed\",\"category\":\"sit\",\"label\":\"Sit Crossed\"}],"
                    + "\"heightOffset\":{\"min\":-1.0,\"max\":1.5,\"default\":0.0,\"step\":0.1},"
                    + "\"poseLock\":{\"default\":false}}";
        }

        public static boolean setEntityGoGoLoco(UUID entityId, String pose, float heightOffset, boolean poseLock) {
            if (entityId == null || !Float.isFinite(heightOffset)) {
                return false;
            }
            String norm = (pose == null || pose.isBlank()) ? "off" : pose.trim().toLowerCase(Locale.ROOT);
            if (!VALID_POSES.contains(norm)) {
                return false;
            }
            float clamped = Math.max(-1.0f, Math.min(1.5f, heightOffset));
            ENTITY_GOGO.put(entityId, new FakeGoGoState(norm, clamped, poseLock));
            return true;
        }

        public static String getEntityGoGoLocoJson(UUID entityId) {
            if (entityId == null) {
                return "{\"pose\":\"off\",\"heightOffset\":0.0,\"poseLock\":false}";
            }
            FakeGoGoState s = ENTITY_GOGO.get(entityId);
            return s == null ? "{\"pose\":\"off\",\"heightOffset\":0.0,\"poseLock\":false}" : s.toJson();
        }
    }

    /**
     * Minimal v1-only stub exposing only the original 12 methods (no v2 preset/batch/GoGoLoco
     * extensions) to verify graceful degradation when an older {@code fbxskins} build is installed.
     */
    public static final class LegacyV1FbxEntityApi {
        public static boolean isAvailable() {
            return true;
        }

        public static boolean hasModel(String modelKey) {
            return "DemoAvatar".equals(modelKey);
        }

        public static boolean attach(
                LivingEntity entity,
                AvatarRenderState state,
                String modelKey,
                float mouthOpenness,
                String poseName,
                Map<String, Float> menuOverrides
        ) {
            return hasModel(modelKey);
        }

        public static RenderLayer<AvatarRenderState, PlayerModel> createLayer(
                RenderLayerParent<AvatarRenderState, PlayerModel> parent
        ) {
            return null;
        }
    }

    /**
     * Full v5 stub mirroring exact {@code dev.fbxskins.client.FbxEntityApi} v5 static signatures
     * ({@code setEntitySpeakingState}, {@code setEntityExpressionWeights},
     * {@code getClipSourceInfoJson}) with zero compile-time {@code dev.fbxskins.*} imports.
     */
    public static final class FakeV5FbxEntityApi {
        static volatile boolean available = true;
        static volatile String clipSourceInfoResponse =
                "{\"totalCount\":192,\"bakedCount\":191,\"proceduralCount\":1,\"loadedBakedCount\":42,"
                        + "\"packCount\":16,\"bakedRatio\":0.9948,\"categories\":[{\"id\":\"locomotion\","
                        + "\"total\":12,\"baked\":12,\"procedural\":0}]}";
        static final Map<UUID, Boolean> SPEAKING = new ConcurrentHashMap<>();
        static final Map<UUID, Float> SPEAKING_AMP = new ConcurrentHashMap<>();
        static final Map<UUID, Map<String, Float>> EXPRESSION_WEIGHTS = new ConcurrentHashMap<>();
        static final Map<UUID, Float> EXPRESSION_BLEND_SEC = new ConcurrentHashMap<>();
        static volatile int setSpeakingCalls = 0;
        static volatile int setExpressionCalls = 0;
        static volatile int getClipSourceCalls = 0;

        static void reset() {
            available = true;
            clipSourceInfoResponse =
                    "{\"totalCount\":192,\"bakedCount\":191,\"proceduralCount\":1,\"loadedBakedCount\":42,"
                            + "\"packCount\":16,\"bakedRatio\":0.9948,\"categories\":[{\"id\":\"locomotion\","
                            + "\"total\":12,\"baked\":12,\"procedural\":0}]}";
            SPEAKING.clear();
            SPEAKING_AMP.clear();
            EXPRESSION_WEIGHTS.clear();
            EXPRESSION_BLEND_SEC.clear();
            setSpeakingCalls = 0;
            setExpressionCalls = 0;
            getClipSourceCalls = 0;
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
                SPEAKING_AMP.remove(entityId);
                EXPRESSION_WEIGHTS.remove(entityId);
                EXPRESSION_BLEND_SEC.remove(entityId);
            }
        }

        public static boolean setEntitySpeakingState(UUID entityId, boolean speaking, float amplitude) {
            setSpeakingCalls++;
            if (!available || entityId == null || !Float.isFinite(amplitude)) {
                return false;
            }
            if (!speaking) {
                SPEAKING.remove(entityId);
                SPEAKING_AMP.remove(entityId);
                return true;
            }
            float clamped = Math.max(0.0f, Math.min(1.0f, amplitude));
            SPEAKING.put(entityId, Boolean.TRUE);
            SPEAKING_AMP.put(entityId, clamped);
            return true;
        }

        public static boolean setEntityExpressionWeights(
                UUID entityId,
                Map<String, Float> weights,
                float blendSec
        ) {
            setExpressionCalls++;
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
            EXPRESSION_WEIGHTS.put(entityId, copy);
            EXPRESSION_BLEND_SEC.put(entityId, Math.max(0.05f, Math.min(2.0f, blendSec)));
            return true;
        }

        public static String getClipSourceInfoJson() {
            getClipSourceCalls++;
            return clipSourceInfoResponse;
        }
    }

    /**
     * Partial v5 stub exposing only {@code setEntitySpeakingState} to verify {@code isV5Available()}
     * requires all three v5 handles while still allowing partial speaking calls and clean fallbacks.
     */
    public static final class PartialV5FbxEntityApi {
        static volatile int speakingCalls = 0;

        static void reset() {
            speakingCalls = 0;
        }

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

        public static boolean setEntitySpeakingState(UUID entityId, boolean speaking, float amplitude) {
            speakingCalls++;
            return entityId != null && Float.isFinite(amplitude);
        }
    }

    @BeforeEach
    void setUp() {
        FbxCompanionBridge.resetForTest();
        FakeFbxEntityApi.reset();
        FakeV5FbxEntityApi.reset();
        PartialV5FbxEntityApi.reset();
    }

    @AfterEach
    void tearDown() {
        FbxCompanionBridge.resetForTest();
        FakeFbxEntityApi.reset();
        FakeV5FbxEntityApi.reset();
        PartialV5FbxEntityApi.reset();
    }

    @Test
    void absentFbxSkinsFallsBackGracefullyWithoutExceptions() {
        // Point to a non-existent class (default dev.fbxskins.client.FbxEntityApi is absent in unit tests too).
        FbxCompanionBridge.setApiClassNameForTest("dev.fbxskins.client.FbxEntityApi");

        UUID entityId = UUID.randomUUID();
        Assertions.assertFalse(FbxCompanionBridge.isAvailable());
        Assertions.assertFalse(FbxCompanionBridge.hasModel("DemoAvatar"));
        Assertions.assertTrue(FbxCompanionBridge.listAvailableModels().isEmpty());
        Assertions.assertTrue(FbxCompanionBridge.listMenuItems("DemoAvatar").isEmpty());
        Assertions.assertTrue(FbxCompanionBridge.listPoses().isEmpty());
        Assertions.assertNull(FbxCompanionBridge.createLayer(null));
        Assertions.assertFalse(FbxCompanionBridge.attach(null, null, "DemoAvatar", 0.5f, "sit_crossed", Map.of()));
        Assertions.assertFalse(FbxCompanionBridge.setEntityMenuValue(entityId, "DemoAvatar", "Outfit/Jacket", 1.0f));
        Assertions.assertTrue(FbxCompanionBridge.getEntityMenuState(entityId).isEmpty());
        Assertions.assertDoesNotThrow(() -> FbxCompanionBridge.preloadModel("DemoAvatar"));
        Assertions.assertDoesNotThrow(() -> FbxCompanionBridge.registerExternalModel("DemoAvatar", Path.of(".")));
        Assertions.assertDoesNotThrow(() -> FbxCompanionBridge.clearEntityState(entityId));

        // v2 optional methods also fall back cleanly when fbxskins is absent.
        Assertions.assertEquals("[]", FbxCompanionBridge.getMenuCatalogJson("DemoAvatar"));
        Assertions.assertFalse(FbxCompanionBridge.applyEntityPreset(entityId, "DemoAvatar", "Outfit Sets/Rave"));
        Assertions.assertFalse(FbxCompanionBridge.setEntityMenuBatch(
                entityId, "DemoAvatar", Map.of("Outfit/Jacket", 1.0f)));
        Assertions.assertFalse(FbxCompanionBridge.resetEntityMenu(entityId, "DemoAvatar"));
        Assertions.assertEquals("{}", FbxCompanionBridge.getGoGoLocoOptionsJson());
        Assertions.assertFalse(FbxCompanionBridge.setEntityGoGoLoco(entityId, "sit_crossed", 0.25f, true));
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_ENTITY_GOGOLOCO_JSON,
                FbxCompanionBridge.getEntityGoGoLocoJson(entityId));

        // v5 optional methods also fall back cleanly when fbxskins is absent.
        Assertions.assertFalse(FbxCompanionBridge.isV5Available());
        Assertions.assertFalse(FbxCompanionBridge.setEntitySpeakingState(entityId, true, 0.5f));
        Assertions.assertFalse(FbxCompanionBridge.setEntityExpressionWeights(
                entityId, Map.of("Happy", 0.8f), 0.25f));
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_CLIP_SOURCE_INFO_JSON,
                FbxCompanionBridge.getClipSourceInfoJson());
        Assertions.assertFalse(FbxCompanionBridge.syncEntitySpeakingState(entityId, true, 0.5f, 10.0f));
    }

    @Test
    void legacyV1FbxEntityApiFallsBackGracefullyForV2Methods() {
        FbxCompanionBridge.setApiClassNameForTest(LegacyV1FbxEntityApi.class.getName());

        UUID entityId = UUID.randomUUID();
        Assertions.assertTrue(FbxCompanionBridge.isAvailable());
        Assertions.assertTrue(FbxCompanionBridge.hasModel("DemoAvatar"));
        Assertions.assertFalse(FbxCompanionBridge.hasModel("OtherModel"));

        // All 7 v2 methods must gracefully return safe defaults without throwing.
        Assertions.assertEquals("[]", FbxCompanionBridge.getMenuCatalogJson("DemoAvatar"));
        Assertions.assertFalse(FbxCompanionBridge.applyEntityPreset(entityId, "DemoAvatar", "Outfit Sets/Rave"));
        Assertions.assertFalse(FbxCompanionBridge.setEntityMenuBatch(
                entityId, "DemoAvatar", Map.of("Outfit/Jacket", 1.0f)));
        Assertions.assertFalse(FbxCompanionBridge.resetEntityMenu(entityId, "DemoAvatar"));
        Assertions.assertEquals("{}", FbxCompanionBridge.getGoGoLocoOptionsJson());
        Assertions.assertFalse(FbxCompanionBridge.setEntityGoGoLoco(entityId, "sit_crossed", 0.5f, true));
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_ENTITY_GOGOLOCO_JSON,
                FbxCompanionBridge.getEntityGoGoLocoJson(entityId));

        // All v5 methods gracefully fall back without throwing on older builds.
        Assertions.assertFalse(FbxCompanionBridge.isV5Available());
        Assertions.assertFalse(FbxCompanionBridge.setEntitySpeakingState(entityId, true, 0.6f));
        Assertions.assertFalse(FbxCompanionBridge.setEntityExpressionWeights(
                entityId, Map.of("Blush", 0.7f), 0.30f));
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_CLIP_SOURCE_INFO_JSON,
                FbxCompanionBridge.getClipSourceInfoJson());
        Assertions.assertFalse(FbxCompanionBridge.syncEntitySpeakingState(entityId, true, 0.6f, 5.0f));
    }

    @Test
    void v5MethodHandleBindingsSpeakingExpressionsClipSourceAndTickSync() {
        FbxCompanionBridge.setApiClassNameForTest(FakeV5FbxEntityApi.class.getName());
        UUID entityId = UUID.randomUUID();

        // 1. isV5Available mirrors backend availability.
        Assertions.assertTrue(FbxCompanionBridge.isAvailable());
        Assertions.assertTrue(FbxCompanionBridge.isV5Available());

        // 2. setEntitySpeakingState: clamping, silence clear, and invalid input rejection.
        Assertions.assertTrue(FbxCompanionBridge.setEntitySpeakingState(entityId, true, 1.75f));
        Assertions.assertEquals(Boolean.TRUE, FakeV5FbxEntityApi.SPEAKING.get(entityId));
        Assertions.assertEquals(1.0f, FakeV5FbxEntityApi.SPEAKING_AMP.get(entityId), 1e-6f);

        Assertions.assertTrue(FbxCompanionBridge.setEntitySpeakingState(entityId, true, -0.4f));
        Assertions.assertEquals(0.0f, FakeV5FbxEntityApi.SPEAKING_AMP.get(entityId), 1e-6f);

        // Passing speaking=false with sentinel -1.0f amplitude still clears speaking cleanly.
        Assertions.assertTrue(FbxCompanionBridge.setEntitySpeakingState(entityId, false, -1.0f));
        Assertions.assertFalse(FakeV5FbxEntityApi.SPEAKING.containsKey(entityId));

        // Null UUID and non-finite amplitude rejected without invoking backend.
        int speakCallsBeforeInvalid = FakeV5FbxEntityApi.setSpeakingCalls;
        Assertions.assertFalse(FbxCompanionBridge.setEntitySpeakingState(null, true, 0.5f));
        Assertions.assertFalse(FbxCompanionBridge.setEntitySpeakingState(entityId, true, Float.NaN));
        Assertions.assertFalse(FbxCompanionBridge.setEntitySpeakingState(entityId, true, Float.POSITIVE_INFINITY));
        Assertions.assertEquals(speakCallsBeforeInvalid, FakeV5FbxEntityApi.setSpeakingCalls);

        // 3. setEntityExpressionWeights: trim, clamp weights [0, 1] and blendSec [0.05, 2.0], empty fade-to-neutral.
        Assertions.assertTrue(FbxCompanionBridge.setEntityExpressionWeights(
                entityId, Map.of(" Happy ", 1.4f, "Blush", -0.2f, "Soft Smile", 0.65f), 0.01f));
        Map<String, Float> storedExpr = FakeV5FbxEntityApi.EXPRESSION_WEIGHTS.get(entityId);
        Assertions.assertEquals(Map.of("Happy", 1.0f, "Blush", 0.0f, "Soft Smile", 0.65f), storedExpr);
        Assertions.assertEquals(FbxCompanionBridge.MIN_EXPRESSION_BLEND_SEC,
                FakeV5FbxEntityApi.EXPRESSION_BLEND_SEC.get(entityId), 1e-6f);

        // Upper blendSec clamping + empty map fade-to-neutral.
        Assertions.assertTrue(FbxCompanionBridge.setEntityExpressionWeights(entityId, Map.of(), 9.0f));
        Assertions.assertTrue(FakeV5FbxEntityApi.EXPRESSION_WEIGHTS.get(entityId).isEmpty());
        Assertions.assertEquals(FbxCompanionBridge.MAX_EXPRESSION_BLEND_SEC,
                FakeV5FbxEntityApi.EXPRESSION_BLEND_SEC.get(entityId), 1e-6f);

        // Atomic rejection on null/blank key, null/NaN value, null map, null UUID, or non-finite blendSec.
        int exprCallsBeforeInvalid = FakeV5FbxEntityApi.setExpressionCalls;
        Map<String, Float> nullKeyMap = new HashMap<>();
        nullKeyMap.put(null, 0.5f);
        Map<String, Float> nullValMap = new HashMap<>();
        nullValMap.put("Happy", null);
        Assertions.assertFalse(FbxCompanionBridge.setEntityExpressionWeights(null, Map.of("Happy", 0.5f), 0.25f));
        Assertions.assertFalse(FbxCompanionBridge.setEntityExpressionWeights(entityId, null, 0.25f));
        Assertions.assertFalse(FbxCompanionBridge.setEntityExpressionWeights(entityId, Map.of("Happy", 0.5f), Float.NaN));
        Assertions.assertFalse(FbxCompanionBridge.setEntityExpressionWeights(entityId, Map.of("   ", 0.5f), 0.25f));
        Assertions.assertFalse(FbxCompanionBridge.setEntityExpressionWeights(entityId, Map.of("Happy", Float.NaN), 0.25f));
        Assertions.assertFalse(FbxCompanionBridge.setEntityExpressionWeights(entityId, nullKeyMap, 0.25f));
        Assertions.assertFalse(FbxCompanionBridge.setEntityExpressionWeights(entityId, nullValMap, 0.25f));
        Assertions.assertEquals(exprCallsBeforeInvalid, FakeV5FbxEntityApi.setExpressionCalls);

        // 4. getClipSourceInfoJson returns real JSON and degrades safely on blank/unavailable backend.
        JsonObject clipInfo = JsonParser.parseString(FbxCompanionBridge.getClipSourceInfoJson()).getAsJsonObject();
        Assertions.assertEquals(192, clipInfo.get("totalCount").getAsInt());
        Assertions.assertEquals(191, clipInfo.get("bakedCount").getAsInt());
        Assertions.assertEquals(1, clipInfo.get("proceduralCount").getAsInt());
        Assertions.assertEquals(16, clipInfo.get("packCount").getAsInt());

        FakeV5FbxEntityApi.clipSourceInfoResponse = "   ";
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_CLIP_SOURCE_INFO_JSON,
                FbxCompanionBridge.getClipSourceInfoJson());

        // 5. syncEntitySpeakingState: zero-cost when silent, refreshes while speaking, clears once on silence.
        FakeV5FbxEntityApi.reset();
        UUID tickId = UUID.randomUUID();
        Assertions.assertFalse(FbxCompanionBridge.syncEntitySpeakingState(tickId, false, -1.0f, 1.0f));
        Assertions.assertEquals(0, FakeV5FbxEntityApi.setSpeakingCalls,
                "Idle companion must not invoke setEntitySpeakingState");

        Assertions.assertTrue(FbxCompanionBridge.syncEntitySpeakingState(tickId, true, 0.72f, 2.0f));
        Assertions.assertEquals(0.72f, FakeV5FbxEntityApi.SPEAKING_AMP.get(tickId), 1e-6f);
        Assertions.assertTrue(FbxCompanionBridge.syncEntitySpeakingState(tickId, true, 0.35f, 3.0f));
        Assertions.assertEquals(0.35f, FakeV5FbxEntityApi.SPEAKING_AMP.get(tickId), 1e-6f);
        // Live fallback when voiceAmplitude < 0 produces positive synthetic amplitude.
        Assertions.assertTrue(FbxCompanionBridge.syncEntitySpeakingState(tickId, true, -1.0f, 4.0f));
        float syntheticAmp = FakeV5FbxEntityApi.SPEAKING_AMP.get(tickId);
        Assertions.assertTrue(syntheticAmp > 0.0f && syntheticAmp <= 1.0f,
                "Expected positive synthetic speaking amplitude, got " + syntheticAmp);

        // Transitioning to silence clears FBXCraft immediately ONCE, then stays zero-cost.
        int callsBeforeSilence = FakeV5FbxEntityApi.setSpeakingCalls;
        Assertions.assertTrue(FbxCompanionBridge.syncEntitySpeakingState(tickId, false, -1.0f, 5.0f));
        Assertions.assertFalse(FakeV5FbxEntityApi.SPEAKING.containsKey(tickId));
        Assertions.assertEquals(callsBeforeSilence + 1, FakeV5FbxEntityApi.setSpeakingCalls);
        Assertions.assertFalse(FbxCompanionBridge.syncEntitySpeakingState(tickId, false, -1.0f, 6.0f));
        Assertions.assertEquals(callsBeforeSilence + 1, FakeV5FbxEntityApi.setSpeakingCalls);

        // clearEntityStateIfTracked evicts speaking tracking cleanly.
        Assertions.assertTrue(FbxCompanionBridge.syncEntitySpeakingState(tickId, true, 0.5f, 7.0f));
        FbxCompanionBridge.clearEntityStateIfTracked(tickId);
        Assertions.assertFalse(FakeV5FbxEntityApi.SPEAKING.containsKey(tickId));
        int callsAfterClear = FakeV5FbxEntityApi.setSpeakingCalls;
        Assertions.assertFalse(FbxCompanionBridge.syncEntitySpeakingState(tickId, false, -1.0f, 8.0f));
        Assertions.assertEquals(callsAfterClear, FakeV5FbxEntityApi.setSpeakingCalls);

        // When backend flips unavailable, isV5Available & all v5 methods degrade cleanly.
        FakeV5FbxEntityApi.available = false;
        Assertions.assertFalse(FbxCompanionBridge.isV5Available());
        Assertions.assertFalse(FbxCompanionBridge.setEntitySpeakingState(entityId, true, 0.5f));
        Assertions.assertFalse(FbxCompanionBridge.setEntityExpressionWeights(entityId, Map.of("Happy", 0.5f), 0.25f));
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_CLIP_SOURCE_INFO_JSON,
                FbxCompanionBridge.getClipSourceInfoJson());

        // Client tick hook is null-safe outside live MC client.
        Assertions.assertDoesNotThrow(() -> CompanionClientSetup.tickCompanionFbxSpeakingStates(null));
    }

    @Test
    void partialV5FbxEntityApiReportsNotFullyV5WhileRemainingSafe() {
        FbxCompanionBridge.setApiClassNameForTest(PartialV5FbxEntityApi.class.getName());
        UUID entityId = UUID.randomUUID();

        Assertions.assertTrue(FbxCompanionBridge.isAvailable());
        Assertions.assertFalse(FbxCompanionBridge.isV5Available());
        Assertions.assertTrue(FbxCompanionBridge.setEntitySpeakingState(entityId, true, 0.6f));
        Assertions.assertEquals(1, PartialV5FbxEntityApi.speakingCalls);
        Assertions.assertFalse(FbxCompanionBridge.setEntityExpressionWeights(entityId, Map.of("Happy", 0.5f), 0.25f));
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_CLIP_SOURCE_INFO_JSON,
                FbxCompanionBridge.getClipSourceInfoJson());
    }

    @Test
    void methodHandleBindingAgainstFbxEntityApiContract() {
        FbxCompanionBridge.setApiClassNameForTest(FakeFbxEntityApi.class.getName());

        Assertions.assertTrue(FbxCompanionBridge.isAvailable());
        Assertions.assertTrue(FbxCompanionBridge.hasModel("DemoAvatar"));
        Assertions.assertFalse(FbxCompanionBridge.hasModel("MissingAvatar"));

        Path customDir = Path.of("config/fbxskins/CustomModel");
        FbxCompanionBridge.registerExternalModel("CustomModel", customDir);
        Assertions.assertTrue(FbxCompanionBridge.hasModel("CustomModel"));
        Assertions.assertTrue(FbxCompanionBridge.listAvailableModels().contains("CustomModel"));

        FbxCompanionBridge.preloadModel("DemoAvatar");
        Assertions.assertEquals(List.of("DemoAvatar"), FakeFbxEntityApi.PRELOADED);

        Assertions.assertTrue(FbxCompanionBridge.listMenuItems("DemoAvatar").contains("Outfit/Jacket"));
        Assertions.assertTrue(FbxCompanionBridge.listMenuItems("none").isEmpty());
        Assertions.assertTrue(FbxCompanionBridge.listPoses().contains("sit_crossed"));

        UUID entityId = UUID.randomUUID();
        Assertions.assertTrue(FbxCompanionBridge.setEntityMenuValue(entityId, "DemoAvatar", "Outfit/Jacket", 1.0f));
        Assertions.assertEquals(Map.of("Outfit/Jacket", 1.0f), FbxCompanionBridge.getEntityMenuState(entityId));
        FbxCompanionBridge.clearEntityState(entityId);
        Assertions.assertTrue(FbxCompanionBridge.getEntityMenuState(entityId).isEmpty());

        // Null entity/state returns false safely without invoking backend.
        Assertions.assertFalse(FbxCompanionBridge.attach(null, null, "DemoAvatar", 0.5f, "sit_crossed", Map.of()));
        Assertions.assertEquals(0, FakeFbxEntityApi.attachCalls);

        // When backend reports unavailable, bridge mirrors false.
        FakeFbxEntityApi.available = false;
        Assertions.assertFalse(FbxCompanionBridge.isAvailable());
    }

    @Test
    void v2MethodHandleBindingsForPresetsBatchResetAndGoGoLoco() {
        FbxCompanionBridge.setApiClassNameForTest(FakeFbxEntityApi.class.getName());
        UUID entityId = UUID.randomUUID();

        // 1. getMenuCatalogJson
        String catalogJson = FbxCompanionBridge.getMenuCatalogJson("DemoAvatar");
        JsonArray catalog = JsonParser.parseString(catalogJson).getAsJsonArray();
        Assertions.assertEquals(4, catalog.size());
        Assertions.assertEquals("[]", FbxCompanionBridge.getMenuCatalogJson("none"));
        Assertions.assertEquals("[]", FbxCompanionBridge.getMenuCatalogJson(""));

        // 2. applyEntityPreset
        Assertions.assertTrue(FbxCompanionBridge.applyEntityPreset(entityId, "DemoAvatar", "Outfit Sets/Rave"));
        Assertions.assertEquals(Map.of("Outfit/Jacket", 0.0f, "Outfit/Visor", 1.0f),
                FbxCompanionBridge.getEntityMenuState(entityId));
        Assertions.assertFalse(FbxCompanionBridge.applyEntityPreset(entityId, "DemoAvatar", "Outfit Sets/Missing"));
        Assertions.assertFalse(FbxCompanionBridge.applyEntityPreset(null, "DemoAvatar", "Outfit Sets/Rave"));

        // 3. setEntityMenuBatch (atomic success + atomic rejection on NaN / unknown path)
        Assertions.assertTrue(FbxCompanionBridge.setEntityMenuBatch(
                entityId, "DemoAvatar", Map.of("Outfit/Jacket", 1.0f, "Hair/Length", 0.75f)));
        Assertions.assertEquals(1.0f, FbxCompanionBridge.getEntityMenuState(entityId).get("Outfit/Jacket"), 1e-6f);
        Assertions.assertEquals(0.75f, FbxCompanionBridge.getEntityMenuState(entityId).get("Hair/Length"), 1e-6f);

        Assertions.assertFalse(FbxCompanionBridge.setEntityMenuBatch(
                entityId, "DemoAvatar", Map.of("Outfit/Jacket", Float.NaN)));
        Assertions.assertFalse(FbxCompanionBridge.setEntityMenuBatch(
                entityId, "DemoAvatar", Map.of("Outfit/Jacket", 0.0f, "Unknown/Item", 1.0f)));
        // Confirm Outfit/Jacket was NOT partially mutated by the failed atomic batch.
        Assertions.assertEquals(1.0f, FbxCompanionBridge.getEntityMenuState(entityId).get("Outfit/Jacket"), 1e-6f);

        // 4. getGoGoLocoOptionsJson + setEntityGoGoLoco + getEntityGoGoLocoJson
        JsonObject opts = JsonParser.parseString(FbxCompanionBridge.getGoGoLocoOptionsJson()).getAsJsonObject();
        Assertions.assertTrue(opts.has("poses"));
        Assertions.assertTrue(opts.has("heightOffset"));

        Assertions.assertTrue(FbxCompanionBridge.setEntityGoGoLoco(entityId, "sit_crossed", 0.75f, true));
        JsonObject gogoState = JsonParser.parseString(FbxCompanionBridge.getEntityGoGoLocoJson(entityId))
                .getAsJsonObject();
        Assertions.assertEquals("sit_crossed", gogoState.get("pose").getAsString());
        Assertions.assertEquals(0.75f, gogoState.get("heightOffset").getAsFloat(), 1e-6f);
        Assertions.assertTrue(gogoState.get("poseLock").getAsBoolean());

        // Height clamping & blank pose normalization
        Assertions.assertTrue(FbxCompanionBridge.setEntityGoGoLoco(entityId, "", 5.0f, false));
        JsonObject clampedHigh = JsonParser.parseString(FbxCompanionBridge.getEntityGoGoLocoJson(entityId))
                .getAsJsonObject();
        Assertions.assertEquals("off", clampedHigh.get("pose").getAsString());
        Assertions.assertEquals(1.5f, clampedHigh.get("heightOffset").getAsFloat(), 1e-6f);

        Assertions.assertTrue(FbxCompanionBridge.setEntityGoGoLoco(entityId, "float_zerog", -9.0f, true));
        JsonObject clampedLow = JsonParser.parseString(FbxCompanionBridge.getEntityGoGoLocoJson(entityId))
                .getAsJsonObject();
        Assertions.assertEquals(-1.0f, clampedLow.get("heightOffset").getAsFloat(), 1e-6f);

        // Unknown pose rejected cleanly
        Assertions.assertFalse(FbxCompanionBridge.setEntityGoGoLoco(entityId, "not_a_pose", 0.0f, false));

        // 5. resetEntityMenu clears menu overrides while preserving GoGoLoco state
        Assertions.assertTrue(FbxCompanionBridge.resetEntityMenu(entityId, "DemoAvatar"));
        Assertions.assertTrue(FbxCompanionBridge.getEntityMenuState(entityId).isEmpty());
        JsonObject preservedGogo = JsonParser.parseString(FbxCompanionBridge.getEntityGoGoLocoJson(entityId))
                .getAsJsonObject();
        Assertions.assertEquals("float_zerog", preservedGogo.get("pose").getAsString());

        // clearEntityState clears both menu & GoGoLoco state
        FbxCompanionBridge.clearEntityState(entityId);
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_ENTITY_GOGOLOCO_JSON,
                FbxCompanionBridge.getEntityGoGoLocoJson(entityId));
    }

    @Test
    void goGoLocoJsonParsingAndNameplateOffsetCalculation() {
        // CamelCase parsing
        FbxCompanionBridge.GoGoLocoRenderParams p1 = FbxCompanionBridge.parseGoGoLocoJson(
                "{\"heightOffset\":0.45,\"poseLock\":true,\"autoStand\":false}");
        Assertions.assertEquals(0.45f, p1.heightOffset(), 1e-6f);
        Assertions.assertTrue(p1.poseLock());
        Assertions.assertFalse(p1.autoStand());

        // Snake_case + clamping
        FbxCompanionBridge.GoGoLocoRenderParams p2 = FbxCompanionBridge.parseGoGoLocoJson(
                "{\"height_offset\":-3.5,\"pose_lock\":true,\"auto_stand\":true}");
        Assertions.assertEquals(-1.0f, p2.heightOffset(), 1e-6f);
        Assertions.assertTrue(p2.poseLock());
        Assertions.assertTrue(p2.autoStand());

        // Malformed / null / blank -> safe defaults
        Assertions.assertEquals(FbxCompanionBridge.GoGoLocoRenderParams.DEFAULT,
                FbxCompanionBridge.parseGoGoLocoJson(null));
        Assertions.assertEquals(FbxCompanionBridge.GoGoLocoRenderParams.DEFAULT,
                FbxCompanionBridge.parseGoGoLocoJson(""));
        Assertions.assertEquals(FbxCompanionBridge.GoGoLocoRenderParams.DEFAULT,
                FbxCompanionBridge.parseGoGoLocoJson("{broken"));

        // Nameplate Y offset across pose categories & heightOffset (v3 refined tuning)
        Assertions.assertEquals(-0.08f, FbxCompanionBridge.computeNameplateOffsetY("", 0.0f), 1e-6f);
        Assertions.assertEquals(-0.08f, FbxCompanionBridge.computeNameplateOffsetY("stand_relaxed", 0.0f), 1e-6f);
        Assertions.assertEquals(-0.08f, FbxCompanionBridge.computeNameplateOffsetY("dance_1", 0.0f), 1e-6f);
        Assertions.assertEquals(-0.68f, FbxCompanionBridge.computeNameplateOffsetY("sit_crossed", 0.0f), 1e-6f);
        Assertions.assertEquals(-0.42f, FbxCompanionBridge.computeNameplateOffsetY("sit_ledge", 0.0f), 1e-6f);
        Assertions.assertEquals(-0.48f, FbxCompanionBridge.computeNameplateOffsetY("crouch_low", 0.0f), 1e-6f);
        Assertions.assertEquals(-1.12f, FbxCompanionBridge.computeNameplateOffsetY("lay_back", 0.0f), 1e-6f);
        Assertions.assertEquals(0.22f, FbxCompanionBridge.computeNameplateOffsetY("float_zerog", 0.0f), 1e-6f);
        Assertions.assertEquals(-0.68f, FbxCompanionBridge.computeNameplateOffsetY("afk_sit", 0.0f), 1e-6f);
        Assertions.assertEquals(-1.12f, FbxCompanionBridge.computeNameplateOffsetY("afk_lay", 0.0f), 1e-6f);
        Assertions.assertEquals(0.12f, FbxCompanionBridge.computeNameplateOffsetY("afk_float", 0.0f), 1e-6f);

        // Pose + heightOffset composition & safety bounds
        Assertions.assertEquals(-0.18f, FbxCompanionBridge.computeNameplateOffsetY("sit_crossed", 0.5f), 1e-6f);
        Assertions.assertEquals(1.72f, FbxCompanionBridge.computeNameplateOffsetY("float_zerog", 1.5f), 1e-6f);
        Assertions.assertEquals(-1.45f, FbxCompanionBridge.computeNameplateOffsetY("lay_back", -1.0f), 1e-6f);
    }

    @Test
    void zeroHardFbxSkinsBytecodeReferenceInClientBridgeClasses() throws Exception {
        Class<?>[] clientClasses = {
                FbxCompanionBridge.class,
                OalgoCompanionRenderer.class,
                CompanionRenderState.class,
                CompanionClientSetup.class
        };
        for (Class<?> cls : clientClasses) {
            String resource = cls.getName().replace('.', '/') + ".class";
            try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
                Assertions.assertNotNull(in, "Missing compiled class bytecode: " + resource);
                byte[] bytes = in.readAllBytes();
                String raw = new String(bytes, StandardCharsets.ISO_8859_1);
                Assertions.assertFalse(
                        raw.contains("dev/fbxskins"),
                        "Hard bytecode reference 'dev/fbxskins' leaked into " + cls.getName()
                );
                if (cls != FbxCompanionBridge.class) {
                    Assertions.assertFalse(
                            raw.contains("dev.fbxskins"),
                            "String reference 'dev.fbxskins' should be isolated to FbxCompanionBridge, found in "
                                    + cls.getName()
                    );
                }
            }
        }
    }

    @Test
    void syncEntityMenuStateClearsStaleClientOverridesOnResetAndSwitch() {
        FbxCompanionBridge.setApiClassNameForTest(FakeFbxEntityApi.class.getName());
        UUID id = UUID.randomUUID();

        // Simulate prior preset populating client ENTITY_MENU_STATE.
        Assertions.assertTrue(FbxCompanionBridge.applyEntityPreset(id, "DemoAvatar", "Outfit Sets/Rave"));
        Assertions.assertFalse(FbxCompanionBridge.getEntityMenuState(id).isEmpty());

        // When entity DATA_FBX_MENU_JSON is reset to "{}", syncEntityMenuState must clear stale client keys.
        FbxCompanionBridge.syncEntityMenuState(id, "DemoAvatar", "{}", Map.of());
        Assertions.assertTrue(FbxCompanionBridge.getEntityMenuState(id).isEmpty(),
                "Stale ENTITY_MENU_STATE keys must be cleared when synced overrides are empty");

        // Re-populate with 2 keys, then switch to a single-key map -> stale key must be removed.
        Assertions.assertTrue(FbxCompanionBridge.setEntityMenuBatch(
                id, "DemoAvatar", Map.of("Outfit/Jacket", 1.0f, "Outfit/Visor", 1.0f)));
        FbxCompanionBridge.syncEntityMenuState(
                id, "DemoAvatar", "{\"Outfit/Visor\":1.0}", Map.of("Outfit/Visor", 1.0f));
        Assertions.assertEquals(Map.of("Outfit/Visor", 1.0f), FbxCompanionBridge.getEntityMenuState(id));
    }

    @Test
    void modelResolutionAndDiskScanner(@TempDir Path tempGameDir) throws Exception {
        // Effective model resolution precedence: entity override > config default; "none" disables even when default set.
        Assertions.assertEquals("DefaultModel", FbxCompanionBridge.resolveEffectiveModel("", "DefaultModel"));
        Assertions.assertEquals("CustomModel", FbxCompanionBridge.resolveEffectiveModel("CustomModel", "DefaultModel"));
        Assertions.assertEquals("", FbxCompanionBridge.resolveEffectiveModel("none", "DefaultModel"));
        Assertions.assertEquals("", FbxCompanionBridge.resolveEffectiveModel("PNG", "DefaultModel"));
        Assertions.assertEquals("DefaultModel", FbxCompanionBridge.resolveEffectiveModel("../escape", "DefaultModel"));
        Assertions.assertEquals("", FbxCompanionBridge.resolveEffectiveModel("", "none"));

        // Disk scanner discovers config/fbxskins/ and fbxskins/ models cleanly.
        Path cfgDir = tempGameDir.resolve("config/fbxskins");
        Files.createDirectories(cfgDir.resolve("AlphaModel"));
        Files.writeString(cfgDir.resolve("AlphaModel/AlphaModel.fbx"), "stub");
        Files.createDirectories(cfgDir.resolve("EmptyFolder"));
        Files.writeString(cfgDir.resolve("BetaModel.bfx"), "stub");

        Path rootSkins = tempGameDir.resolve("fbxskins");
        Files.createDirectories(rootSkins.resolve("GammaModel"));
        Files.writeString(rootSkins.resolve("GammaModel/avatar.fbx"), "stub");

        List<String> scanned = FbxCompanionBridge.scanModelsOnDisk(tempGameDir);
        Assertions.assertEquals(List.of("AlphaModel", "BetaModel", "GammaModel"), scanned);
    }

    @Test
    void smoothSpeechMouthOpennessModulatesAndDecays() {
        UUID id = UUID.randomUUID();
        float prev = 0.0f;
        float minActive = 1.0f;
        float maxActive = 0.0f;
        for (int tick = 0; tick < 30; tick++) {
            float m = FbxCompanionBridge.updateEntityMouthOpenness(id, true, tick * 0.5f);
            Assertions.assertTrue(m >= 0.0f && m <= 1.0f, "Mouth openness out of [0,1]: " + m);
            if (tick >= 5) {
                minActive = Math.min(minActive, m);
                maxActive = Math.max(maxActive, m);
            }
            prev = m;
        }
        Assertions.assertTrue(maxActive > 0.25f, "Expected audible mouth opening during speech");
        Assertions.assertTrue(maxActive - minActive > 0.05f, "Expected syllable variation while speaking");

        // Smooth decay to 0.0 when speaking stops.
        float decayed = prev;
        for (int i = 0; i < 25; i++) {
            float next = FbxCompanionBridge.updateEntityMouthOpenness(id, false, 30.0f + i);
            Assertions.assertTrue(next <= decayed, "Mouth should monotonically decay when silent");
            decayed = next;
        }
        Assertions.assertEquals(0.0f, decayed, 1e-6f);
    }

    @Test
    void companionProfileFbxFieldsAndJsonRoundTrip() {
        // 11-arg constructor remains backward-compatible.
        CompanionProfile legacy = new CompanionProfile(
                "id1", "Nova", "assistant", "kaira", true, "Helpful", "hybrid", true, true, "", "");
        Assertions.assertEquals("", legacy.fbxModel());
        Assertions.assertEquals("", legacy.fbxPose());
        Assertions.assertEquals("{}", legacy.fbxMenuJson());

        String menuJson = CompanionProfile.withFbxMenuOverride("{}", "Outfit/Jacket", 1.0f);
        menuJson = CompanionProfile.withFbxMenuOverride(menuJson, "Hair/Length", 0.65f);
        CompanionProfile full = CompanionProfile.PRESET_KAIRA
                .withFbxModel("DemoAvatar")
                .withFbxPose("SIT_CROSSED")
                .withFbxMenuJson(menuJson);

        Assertions.assertEquals("DemoAvatar", full.fbxModel());
        Assertions.assertEquals("sit_crossed", full.fbxPose());
        Map<String, Float> parsed = CompanionProfile.parseFbxMenuOverrides(full.fbxMenuJson());
        Assertions.assertEquals(1.0f, parsed.get("Outfit/Jacket"), 1e-6f);
        Assertions.assertEquals(0.65f, parsed.get("Hair/Length"), 1e-6f);

        JsonObject json = full.toJson();
        CompanionProfile rt = CompanionProfile.fromJson(json);
        Assertions.assertEquals(full, rt);

        // Sanitization & normalization checks.
        Assertions.assertEquals("none", CompanionProfile.normalizeFbxModel("off"));
        Assertions.assertEquals("none", CompanionProfile.normalizeFbxModel("PNG"));
        Assertions.assertEquals("", CompanionProfile.normalizeFbxModel("auto"));
        Assertions.assertEquals("", CompanionProfile.normalizeFbxModel("../../secret"));
        Assertions.assertEquals("", CompanionProfile.normalizeFbxPose("stand"));
        Assertions.assertEquals("", CompanionProfile.normalizeFbxPose("none"));
        Assertions.assertEquals("dance_1", CompanionProfile.normalizeFbxPose(" Dance_1! "));
        Assertions.assertEquals(Optional.of(1.0f), CompanionProfile.parseOutfitValue("on"));
        Assertions.assertEquals(Optional.of(0.0f), CompanionProfile.parseOutfitValue("OFF"));
        Assertions.assertEquals(Optional.of(0.5f), CompanionProfile.parseOutfitValue("0.5"));
        Assertions.assertTrue(CompanionProfile.parseOutfitValue("not_a_number").isEmpty());
    }

    @Test
    void outfitCommandArgsParserHandlesPathsQuotesSlidersAndReset() {
        CompanionCommands.OutfitCommandArgs a1 = CompanionCommands.parseOutfitCommandArgs("Outfit/Jacket on").orElseThrow();
        Assertions.assertFalse(a1.reset());
        Assertions.assertEquals("Outfit/Jacket", a1.togglePath());
        Assertions.assertEquals(1.0f, a1.value(), 1e-6f);

        CompanionCommands.OutfitCommandArgs a2 = CompanionCommands.parseOutfitCommandArgs("\"Outfit/Head Visor\" off").orElseThrow();
        Assertions.assertFalse(a2.reset());
        Assertions.assertEquals("Outfit/Head Visor", a2.togglePath());
        Assertions.assertEquals(0.0f, a2.value(), 1e-6f);

        CompanionCommands.OutfitCommandArgs a3 = CompanionCommands.parseOutfitCommandArgs("Hair/Length 0.75").orElseThrow();
        Assertions.assertEquals("Hair/Length", a3.togglePath());
        Assertions.assertEquals(0.75f, a3.value(), 1e-6f);

        CompanionCommands.OutfitCommandArgs reset = CompanionCommands.parseOutfitCommandArgs("reset").orElseThrow();
        Assertions.assertTrue(reset.reset());

        Assertions.assertTrue(CompanionCommands.parseOutfitCommandArgs("").isEmpty());
        Assertions.assertTrue(CompanionCommands.parseOutfitCommandArgs("OnlyOneToken").isEmpty());
        Assertions.assertTrue(CompanionCommands.parseOutfitCommandArgs("Outfit/Jacket invalid").isEmpty());
    }

    @SuppressWarnings("unchecked")
    @Test
    void companionCommandTreeUsesMc264SerializableArgumentsOnly() throws Exception {
        Method buildRoot = CompanionCommands.class.getDeclaredMethod("buildRoot", String.class);
        buildRoot.setAccessible(true);
        LiteralArgumentBuilder<CommandSourceStack> mindRoot =
                (LiteralArgumentBuilder<CommandSourceStack>) buildRoot.invoke(null, "mind");
        LiteralArgumentBuilder<CommandSourceStack> aiRoot =
                (LiteralArgumentBuilder<CommandSourceStack>) buildRoot.invoke(null, "ai");

        CommandDispatcher<CommandSourceStack> dispatcher = new CommandDispatcher<>();
        dispatcher.register(mindRoot);
        dispatcher.register(aiRoot);

        int[] argNodes = {0};
        assertSerializableRecursive(dispatcher.getRoot(), argNodes);
        Assertions.assertTrue(argNodes[0] >= 36, "Expected >= 36 argument nodes on /mind + /ai, got " + argNodes[0]);

        // Exercise MC 26.4's exact SuggestionBox.fromFullTree converter (validates SerializableArgument + PermissionProviderCheck).
        SuggestionBox box = SuggestionBox.fromFullTree(dispatcher);
        Assertions.assertNotNull(box);
    }

    private static void assertSerializableRecursive(CommandNode<?> node, int[] argNodes) {
        if (node instanceof ArgumentCommandNode<?, ?> arg) {
            argNodes[0]++;
            Assertions.assertNotNull(
                    SerializableArgument.castOrThrow(arg.getType()),
                    "MC 26.4 SerializableArgument.castOrThrow failed on '" + arg.getName() + "'"
            );
        }
        for (CommandNode<?> child : node.getChildren()) {
            assertSerializableRecursive(child, argNodes);
        }
    }

    @Test
    void rpcCatalogPermissionsConfigAndRosterEntrySupportFbxFields() {
        Set<String> newMethods = Set.of(
                "companion.set_avatar",
                "companion.list_avatars",
                "companion.set_outfit",
                "companion.list_outfits",
                "companion.set_pose"
        );
        for (String method : newMethods) {
            Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains(method), "Missing RPC: " + method);
        }
        Assertions.assertFalse(CompanionRpcHandler.isMutating("companion.list_avatars"));
        Assertions.assertFalse(CompanionRpcHandler.isMutating("companion.list_outfits"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.set_avatar"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.set_outfit"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.set_pose"));

        CommandRegistry reg = new CommandRegistry(MindContext.get());
        for (String method : newMethods) {
            Assertions.assertTrue(reg.getDescriptor(method).isPresent(), "Missing CommandRegistry descriptor: " + method);
        }

        // OalgoMindConfig defaultFbxModel builder + sanitization.
        OalgoMindConfig cfg = OalgoMindConfig.builder().defaultFbxModel("DemoAvatar").build();
        Assertions.assertEquals("DemoAvatar", cfg.defaultFbxModel());
        Assertions.assertEquals("DemoAvatar", cfg.toJson().get("defaultFbxModel").getAsString());

        OalgoMindConfig badCfg = OalgoMindConfig.builder().defaultFbxModel("../bad/path").build();
        Assertions.assertEquals("", badCfg.defaultFbxModel());

        // CompanionClientBridge.CompanionRosterEntry JSON parsing includes FBX fields.
        JsonObject entryJson = new JsonObject();
        entryJson.addProperty("uuid", "11111111-2222-3333-4444-555555555555");
        entryJson.addProperty("name", "Kaira");
        entryJson.addProperty("skinId", "kaira");
        entryJson.addProperty("fbxModel", "DemoAvatar");
        entryJson.addProperty("fbxPose", "sit_crossed");
        entryJson.addProperty("fbxMenuJson", "{\"Outfit/Jacket\":1.0}");
        CompanionRosterEntry entry = CompanionRosterEntry.fromJson(entryJson);
        Assertions.assertNotNull(entry);
        Assertions.assertEquals("DemoAvatar", entry.fbxModel());
        Assertions.assertEquals("sit_crossed", entry.fbxPose());
        Assertions.assertEquals("{\"Outfit/Jacket\":1.0}", entry.fbxMenuJson());
    }

    @Test
    void bilingualLangFilesHaveExactKeyParity() throws Exception {
        JsonObject en = loadLang("assets/oalgomind/lang/en_us.json");
        JsonObject it = loadLang("assets/oalgomind/lang/it_it.json");
        Assertions.assertEquals(en.keySet(), it.keySet(), "en_us.json and it_it.json keys must match 100%");
        Assertions.assertTrue(en.has("gui.oalgomind.hub.fbx.avatar"));
        Assertions.assertTrue(it.has("gui.oalgomind.hub.fbx.pose"));
    }

    private static JsonObject loadLang(String resourcePath) throws Exception {
        try (InputStream in = CompanionFbxBridgeTest.class.getClassLoader().getResourceAsStream(resourcePath)) {
            Assertions.assertNotNull(in, "Missing resource: " + resourcePath);
            return JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();
        }
    }
}
