package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.bridge.CommandRegistry;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.client.CompanionClientBridge;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.CompanionRosterEntry;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge;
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
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import com.mojang.brigadier.tree.ArgumentCommandNode;
import com.mojang.brigadier.tree.CommandNode;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.SuggestionBox;
import net.minecraft.commands.arguments.SerializableArgument;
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
 * Pure-Java JUnit 5 tests for {@link FbxCompanionBridge}, FBX fields on {@link CompanionProfile},
 * {@link OalgoMindConfig#defaultFbxModel()}, {@link CompanionCommands#parseOutfitCommandArgs},
 * {@link CompanionRpcHandler} FBX RPC registration/permissions, and bilingual lang key parity.
 */
class CompanionFbxBridgeTest {

    /**
     * Public static stub mirroring the exact {@code dev.fbxskins.client.FbxEntityApi} signature
     * contract so {@link FbxCompanionBridge}'s real {@code MethodHandle} lookup is tested end-to-end
     * with zero compile-time dependency on {@code fbxskins}.
     */
    public static final class FakeFbxEntityApi {
        static volatile boolean available = true;
        static final Map<String, Path> EXTERNAL_MODELS = new ConcurrentHashMap<>();
        static final List<String> PRELOADED = new ArrayList<>();
        static final Map<UUID, Map<String, Float>> ENTITY_MENUS = new ConcurrentHashMap<>();
        static volatile int attachCalls = 0;

        static void reset() {
            available = true;
            EXTERNAL_MODELS.clear();
            PRELOADED.clear();
            ENTITY_MENUS.clear();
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
                return List.of("Outfit/Jacket", "Outfit/Visor", "Hair/Length");
            }
            return List.of();
        }

        public static List<String> listPoses() {
            return List.of("off", "sit_crossed", "lay", "dance_1");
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
            }
        }
    }

    @BeforeEach
    void setUp() {
        FbxCompanionBridge.resetForTest();
        FakeFbxEntityApi.reset();
    }

    @AfterEach
    void tearDown() {
        FbxCompanionBridge.resetForTest();
        FakeFbxEntityApi.reset();
    }

    @Test
    void absentFbxSkinsFallsBackGracefullyWithoutExceptions() {
        // Point to a non-existent class (default dev.fbxskins.client.FbxEntityApi is absent in unit tests too).
        FbxCompanionBridge.setApiClassNameForTest("dev.fbxskins.client.FbxEntityApi");

        Assertions.assertFalse(FbxCompanionBridge.isAvailable());
        Assertions.assertFalse(FbxCompanionBridge.hasModel("DemoAvatar"));
        Assertions.assertTrue(FbxCompanionBridge.listAvailableModels().isEmpty());
        Assertions.assertTrue(FbxCompanionBridge.listMenuItems("DemoAvatar").isEmpty());
        Assertions.assertTrue(FbxCompanionBridge.listPoses().isEmpty());
        Assertions.assertNull(FbxCompanionBridge.createLayer(null));
        Assertions.assertFalse(FbxCompanionBridge.attach(null, null, "DemoAvatar", 0.5f, "sit_crossed", Map.of()));
        Assertions.assertFalse(FbxCompanionBridge.setEntityMenuValue(UUID.randomUUID(), "DemoAvatar", "Outfit/Jacket", 1.0f));
        Assertions.assertTrue(FbxCompanionBridge.getEntityMenuState(UUID.randomUUID()).isEmpty());
        Assertions.assertDoesNotThrow(() -> FbxCompanionBridge.preloadModel("DemoAvatar"));
        Assertions.assertDoesNotThrow(() -> FbxCompanionBridge.registerExternalModel("DemoAvatar", Path.of(".")));
        Assertions.assertDoesNotThrow(() -> FbxCompanionBridge.clearEntityState(UUID.randomUUID()));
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

        Assertions.assertEquals(List.of("Outfit/Jacket", "Outfit/Visor", "Hair/Length"),
                FbxCompanionBridge.listMenuItems("DemoAvatar"));
        Assertions.assertTrue(FbxCompanionBridge.listMenuItems("none").isEmpty());
        Assertions.assertEquals(List.of("off", "sit_crossed", "lay", "dance_1"),
                FbxCompanionBridge.listPoses());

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
