package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.client.CompanionClientBridge;
import com.oalgocraft.mind.companion.client.CompanionClientSetup;
import com.oalgocraft.mind.companion.client.CompanionHubScreen;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge;
import com.oalgocraft.mind.companion.client.OalgoCompanionRenderer;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.BiConsumer;
import java.util.function.Consumer;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.world.entity.LivingEntity;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for Division C v3 Companion Radial Wheel &amp; Live 3D Hub Preview:
 * <ul>
 *   <li>Optional v3 {@code MethodHandle} bindings for {@code FbxEntityApi.openEntityRadialMenu}
 *       and {@code FbxEntityApi.renderEntityPreview} (exact JVM descriptors)</li>
 *   <li>Graceful no-op fallback when {@code fbxskins} is absent or older (v1/v2)</li>
 *   <li>Radial wheel GoGoLoco callback JSON -> {@link CompanionClientBridge#sendSetGoGoLocoFromJson}</li>
 *   <li>Refined {@link FbxCompanionBridge#computeNameplateOffsetY} height tuning</li>
 *   <li>Zero {@code dev/fbxskins} bytecode leaks across all client Hub/Radial/Renderer classes</li>
 * </ul>
 */
class CompanionRadialHubTest {

    /**
     * Public static stub mirroring the exact v3 {@code dev.fbxskins.client.FbxEntityApi}
     * {@code openEntityRadialMenu} and {@code renderEntityPreview} JVM descriptors.
     */
    public static final class FakeV3FbxEntityApi {
        static volatile boolean available = true;
        static final AtomicInteger radialCalls = new AtomicInteger();
        static final AtomicInteger previewCalls = new AtomicInteger();
        static volatile String lastRadialModel = "";
        static volatile String lastRadialTitle = "";
        static volatile float lastPreviewYaw = 0.0f;
        static volatile float lastPreviewPitch = 0.0f;
        static volatile String lastPreviewPose = "";

        static void reset() {
            available = true;
            radialCalls.set(0);
            previewCalls.set(0);
            lastRadialModel = "";
            lastRadialTitle = "";
            lastPreviewYaw = 0.0f;
            lastPreviewPitch = 0.0f;
            lastPreviewPose = "";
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
            return available && "DemoAvatar".equals(modelKey);
        }

        public static RenderLayer<AvatarRenderState, PlayerModel> createLayer(
                RenderLayerParent<AvatarRenderState, PlayerModel> parent
        ) {
            return null;
        }

        public static boolean openEntityRadialMenu(
                Screen parent,
                LivingEntity entity,
                String modelKey,
                String title,
                BiConsumer<String, Float> onMenuValue,
                Consumer<String> onPreset,
                Runnable onResetMenu,
                Consumer<String> onGoGoLocoJson
        ) {
            if (!available || entity == null || !"DemoAvatar".equals(modelKey)) {
                return false;
            }
            radialCalls.incrementAndGet();
            lastRadialModel = modelKey;
            lastRadialTitle = title != null ? title : "";
            if (onMenuValue != null) {
                onMenuValue.accept("Outfit/Visor", 1.0f);
            }
            if (onPreset != null) {
                onPreset.accept("Outfit Sets/Rave");
            }
            if (onResetMenu != null) {
                onResetMenu.run();
            }
            if (onGoGoLocoJson != null) {
                onGoGoLocoJson.accept("{\"pose\":\"sit_crossed\",\"heightOffset\":0.3,\"poseLock\":true,\"autoStand\":false}");
            }
            return true;
        }

        public static boolean renderEntityPreview(
                GuiGraphicsExtractor graphics,
                int centerX,
                int bottomY,
                int scale,
                float yawDeg,
                float pitchDeg,
                UUID entityId,
                String modelKey,
                String poseName,
                Map<String, Float> menuOverrides
        ) {
            if (!available || graphics == null || scale <= 0 || !"DemoAvatar".equals(modelKey)) {
                return false;
            }
            previewCalls.incrementAndGet();
            lastPreviewYaw = yawDeg;
            lastPreviewPitch = pitchDeg;
            lastPreviewPose = poseName != null ? poseName : "";
            return true;
        }
    }

    /** V1/V2-only stub without v3 radial or preview methods. */
    public static final class LegacyV2OnlyApi {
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
    }

    @BeforeEach
    void setUp() {
        FbxCompanionBridge.resetForTest();
        FakeV3FbxEntityApi.reset();
        CompanionClientBridge.clearHooks();
        CompanionClientBridge.reset();
    }

    @AfterEach
    void tearDown() {
        FbxCompanionBridge.resetForTest();
        FakeV3FbxEntityApi.reset();
        CompanionClientBridge.clearHooks();
        CompanionClientBridge.reset();
    }

    @Test
    void v3RadialAndPreviewFallbackGracefullyWhenAbsentOrLegacy() {
        // Absent fbxskins
        FbxCompanionBridge.setApiClassNameForTest("dev.fbxskins.client.FbxEntityApi");
        Assertions.assertFalse(FbxCompanionBridge.supportsEntityRadialMenu());
        Assertions.assertFalse(FbxCompanionBridge.supportsEntityPreview());
        Assertions.assertFalse(FbxCompanionBridge.openEntityRadialMenu(
                null, null, "DemoAvatar", "Title", null, null, null, null));
        Assertions.assertFalse(FbxCompanionBridge.renderEntityPreview(
                null, 100, 100, 48, 20.0f, 0.0f, UUID.randomUUID(), "DemoAvatar", "", Map.of()));

        // Legacy v1/v2 build without v3 methods
        FbxCompanionBridge.setApiClassNameForTest(LegacyV2OnlyApi.class.getName());
        Assertions.assertTrue(FbxCompanionBridge.isAvailable());
        Assertions.assertFalse(FbxCompanionBridge.supportsEntityRadialMenu());
        Assertions.assertFalse(FbxCompanionBridge.supportsEntityPreview());
        Assertions.assertFalse(FbxCompanionBridge.openEntityRadialMenu(
                null, null, "DemoAvatar", "Title", null, null, null, null));
        Assertions.assertFalse(FbxCompanionBridge.renderEntityPreview(
                null, 100, 100, 48, 20.0f, 0.0f, UUID.randomUUID(), "DemoAvatar", "", Map.of()));
    }

    @Test
    void v3MethodHandlesBindExactDescriptorsAndGuardInvalidArgs() {
        FbxCompanionBridge.setApiClassNameForTest(FakeV3FbxEntityApi.class.getName());

        Assertions.assertTrue(FbxCompanionBridge.supportsEntityRadialMenu());
        Assertions.assertTrue(FbxCompanionBridge.supportsEntityPreview());

        // Invalid/null guards return false without invoking backend.
        Assertions.assertFalse(FbxCompanionBridge.openEntityRadialMenu(
                null, null, "DemoAvatar", "Title", null, null, null, null));
        Assertions.assertFalse(FbxCompanionBridge.openEntityRadialMenu(
                null, null, "none", "Title", null, null, null, null));
        Assertions.assertFalse(FbxCompanionBridge.renderEntityPreview(
                null, 100, 100, 48, 20.0f, 0.0f, UUID.randomUUID(), "DemoAvatar", "", Map.of()));
        Assertions.assertFalse(FbxCompanionBridge.renderEntityPreview(
                null, 100, 100, 0, 20.0f, 0.0f, UUID.randomUUID(), "DemoAvatar", "", Map.of()));
        Assertions.assertEquals(0, FakeV3FbxEntityApi.radialCalls.get());
        Assertions.assertEquals(0, FakeV3FbxEntityApi.previewCalls.get());

        // Unavailable backend mirrors false.
        FakeV3FbxEntityApi.available = false;
        Assertions.assertFalse(FbxCompanionBridge.supportsEntityRadialMenu());
        Assertions.assertFalse(FbxCompanionBridge.supportsEntityPreview());
    }

    @Test
    void sendSetGoGoLocoFromJsonRoutesRadialCallbacksToServerActions() {
        List<JsonObject> sent = new ArrayList<>();
        CompanionClientBridge.setHooks(new CompanionClientBridge.CompanionClientHooks() {
            @Override
            public void sendAction(JsonObject action) {
                sent.add(action);
            }

            @Override
            public void publishLocalEvent(String topic, JsonObject payload) {
            }
        });

        // Full canonical GoGoLoco callback JSON
        CompanionClientBridge.sendSetGoGoLocoFromJson(
                "Kaira",
                "{\"pose\":\"sit_crossed\",\"heightOffset\":0.4,\"poseLock\":true,\"autoStand\":false}",
                true
        );
        Assertions.assertEquals(1, sent.size());
        JsonObject first = sent.get(0);
        Assertions.assertEquals("companion.set_gogoloco", first.get("action").getAsString());
        Assertions.assertEquals("Kaira", first.get("name").getAsString());
        Assertions.assertEquals("sit_crossed", first.get("pose").getAsString());
        Assertions.assertEquals(0.4f, first.get("heightOffset").getAsFloat(), 1e-6f);
        Assertions.assertTrue(first.get("poseLock").getAsBoolean());
        Assertions.assertFalse(first.get("autoStand").getAsBoolean());

        // Stand-up ("off") without autoStand field preserves fallbackAutoStand and clamps height
        CompanionClientBridge.sendSetGoGoLocoFromJson(
                "Kaira",
                "{\"pose\":\"off\",\"height_offset\":5.0,\"pose_lock\":false}",
                true
        );
        Assertions.assertEquals(2, sent.size());
        JsonObject second = sent.get(1);
        Assertions.assertEquals("none", second.get("pose").getAsString());
        Assertions.assertEquals(1.5f, second.get("heightOffset").getAsFloat(), 1e-6f);
        Assertions.assertFalse(second.get("poseLock").getAsBoolean());
        Assertions.assertTrue(second.get("autoStand").getAsBoolean());
    }

    @Test
    void refinedNameplateHeightOffsetsMatchPreviewRenderTuning() {
        Assertions.assertEquals(-0.08f, FbxCompanionBridge.computeNameplateOffsetY("", 0.0f), 1e-6f);
        Assertions.assertEquals(-0.08f, FbxCompanionBridge.computeNameplateOffsetY("stand_relaxed", 0.0f), 1e-6f);
        Assertions.assertEquals(-0.08f, FbxCompanionBridge.computeNameplateOffsetY("dance_1", 0.0f), 1e-6f);
        Assertions.assertEquals(-0.68f, FbxCompanionBridge.computeNameplateOffsetY("sit_crossed", 0.0f), 1e-6f);
        Assertions.assertEquals(-0.42f, FbxCompanionBridge.computeNameplateOffsetY("sit_ledge", 0.0f), 1e-6f);
        Assertions.assertEquals(-0.48f, FbxCompanionBridge.computeNameplateOffsetY("crouch_low", 0.0f), 1e-6f);
        Assertions.assertEquals(-1.12f, FbxCompanionBridge.computeNameplateOffsetY("lay_back", 0.0f), 1e-6f);
        Assertions.assertEquals(0.12f, FbxCompanionBridge.computeNameplateOffsetY("float_meditate", 0.0f), 1e-6f);
        Assertions.assertEquals(0.12f, FbxCompanionBridge.computeNameplateOffsetY("float_sit", 0.0f), 1e-6f);
        Assertions.assertEquals(0.12f, FbxCompanionBridge.computeNameplateOffsetY("afk_float", 0.0f), 1e-6f);
        Assertions.assertEquals(0.22f, FbxCompanionBridge.computeNameplateOffsetY("float_zerog", 0.0f), 1e-6f);
        Assertions.assertEquals(0.22f, FbxCompanionBridge.computeNameplateOffsetY("float_fly", 0.0f), 1e-6f);

        // Pose + heightOffset composition & safety bounds [-1.45, 1.85]
        Assertions.assertEquals(-0.18f, FbxCompanionBridge.computeNameplateOffsetY("sit_crossed", 0.5f), 1e-6f);
        Assertions.assertEquals(1.72f, FbxCompanionBridge.computeNameplateOffsetY("float_zerog", 1.5f), 1e-6f);
        Assertions.assertEquals(-1.45f, FbxCompanionBridge.computeNameplateOffsetY("lay_back", -1.0f), 1e-6f);
    }

    @Test
    void zeroHardFbxSkinsBytecodeReferencesInHubAndRadialClasses() throws Exception {
        Class<?>[] clientClasses = {
                FbxCompanionBridge.class,
                CompanionHubScreen.class,
                CompanionClientSetup.class,
                CompanionClientBridge.class,
                OalgoCompanionRenderer.class
        };
        for (Class<?> cls : clientClasses) {
            String resource = cls.getName().replace('.', '/') + ".class";
            try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
                Assertions.assertNotNull(in, "Missing compiled class bytecode: " + resource);
                String raw = new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
                Assertions.assertFalse(raw.contains("dev/fbxskins"),
                        "Hard bytecode reference 'dev/fbxskins' leaked into " + cls.getName());
                if (cls != FbxCompanionBridge.class) {
                    Assertions.assertFalse(raw.contains("dev.fbxskins"),
                            "String reference 'dev.fbxskins' should be isolated to FbxCompanionBridge, found in "
                                    + cls.getName());
                }
            }
        }
    }
}
