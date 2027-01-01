package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.CatalogItem;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.GoGoLocoState;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.ModelCatalog;
import com.oalgocraft.mind.companion.client.CompanionClientBridge;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge;
import com.oalgocraft.mind.companion.net.CompanionNetworking;
import com.oalgocraft.mind.companion.net.CompanionPayloads;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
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
 * Pure-Java JUnit 5 tests for C2S FBX catalog sync ({@link CompanionPayloads.FbxCatalogSyncPayload},
 * {@link FbxModelCatalogReader}, {@link CompanionNetworking#acceptCatalogSync},
 * {@link CompanionClientBridge#ensureFbxCatalogSynced}) and remote-observer / lifecycle sync parity
 * ({@link FbxCompanionBridge#syncEntityMenuState}).
 */
class CompanionMpCatalogSyncTest {

    private static final String SAMPLE_RICH_MODEL_JSON = """
            {
              "menuState": {
                "Outfit/Jacket": 1.0,
                "Sliders/GlowIntensity": 0.65
              },
              "menu": [
                {
                  "path": "Outfit Sets/Streetwear",
                  "kind": "preset",
                  "setValues": {
                    "Outfit/Jacket": 1.0,
                    "Outfit/Visor": 1.0,
                    "Outfit/Hood": 0.0
                  }
                },
                {
                  "path": "Outfit Sets/Stealth",
                  "kind": "preset",
                  "setValues": {
                    "Outfit/Jacket": 0.0,
                    "Outfit/Visor": 0.0,
                    "Outfit/Hood": 1.0
                  }
                },
                {
                  "path": "Outfit/Jacket",
                  "kind": "toggle",
                  "defaultOn": true,
                  "show": ["Mesh_Jacket_Main", "Mesh_Jacket_Zipper"],
                  "hide": ["Mesh_UnderShirt"],
                  "forceHide": ["Mesh_Torso_Base"]
                },
                {
                  "path": "Outfit/Visor",
                  "kind": "toggle",
                  "group": "Headgear",
                  "defaultOn": false,
                  "show": ["Mesh_Visor"]
                },
                {
                  "path": "Outfit/Hood",
                  "kind": "toggle",
                  "group": "Headgear",
                  "defaultOn": false,
                  "show": ["Mesh_Hood"]
                },
                {
                  "path": "Style/NeonSwap",
                  "kind": "toggle",
                  "defaultOn": false,
                  "swaps": {"Mat_Suit": "Mat_Suit_Neon"}
                },
                {
                  "path": "Sliders/GlowIntensity",
                  "kind": "slider",
                  "param": "GlowIntensity",
                  "min": 0.0,
                  "max": 2.0,
                  "defaultValue": 0.5
                },
                {
                  "path": "Custom/HappyFace",
                  "kind": "toggle",
                  "defaultOn": false,
                  "shapes": {"blend_happy": 100.0, "blend_smile": 80.0}
                },
                {
                  "path": "Expressions/Wink",
                  "kind": "toggle",
                  "defaultOn": false,
                  "shapes": {"blend_wink_l": 100.0}
                },
                {
                  "path": "Poses/SitQuick",
                  "kind": "pose",
                  "pose": "sit_floor"
                }
              ]
            }
            """;

    /** Minimal stub mirroring v2 {@code dev.fbxskins.client.FbxEntityApi} for syncEntityMenuState tests. */
    public static final class StubFbxEntityApi {
        static final Map<UUID, Map<String, Float>> ENTITY_MENUS = new ConcurrentHashMap<>();
        static final Map<UUID, String> ENTITY_MODELS = new ConcurrentHashMap<>();
        static final AtomicInteger CLEAR_CALLS = new AtomicInteger();
        static final AtomicInteger RESET_CALLS = new AtomicInteger();
        static final AtomicInteger BATCH_CALLS = new AtomicInteger();

        static void reset() {
            ENTITY_MENUS.clear();
            ENTITY_MODELS.clear();
            CLEAR_CALLS.set(0);
            RESET_CALLS.set(0);
            BATCH_CALLS.set(0);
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

        public static Map<String, Float> getEntityMenuState(UUID entityId) {
            Map<String, Float> m = ENTITY_MENUS.get(entityId);
            return m == null ? Map.of() : Map.copyOf(m);
        }

        public static boolean setEntityMenuBatch(UUID entityId, String modelKey, Map<String, Float> values) {
            BATCH_CALLS.incrementAndGet();
            ENTITY_MODELS.put(entityId, modelKey);
            ENTITY_MENUS.computeIfAbsent(entityId, k -> new ConcurrentHashMap<>()).putAll(values);
            return true;
        }

        public static boolean resetEntityMenu(UUID entityId, String modelKey) {
            RESET_CALLS.incrementAndGet();
            ENTITY_MODELS.put(entityId, modelKey);
            ENTITY_MENUS.remove(entityId);
            return true;
        }

        public static void clearEntityState(UUID entityId) {
            CLEAR_CALLS.incrementAndGet();
            ENTITY_MENUS.remove(entityId);
            ENTITY_MODELS.remove(entityId);
        }
    }

    @BeforeEach
    void setUp() {
        FbxModelCatalogReader.setGameDirOverrideForTest(null);
        FbxModelCatalogReader.clearCacheForTest();
        CompanionNetworking.cleanupServer();
        CompanionClientBridge.clearHooks();
        CompanionClientBridge.reset();
        FbxCompanionBridge.resetForTest();
        StubFbxEntityApi.reset();
    }

    @AfterEach
    void tearDown() {
        FbxModelCatalogReader.setGameDirOverrideForTest(null);
        FbxModelCatalogReader.clearCacheForTest();
        CompanionNetworking.cleanupServer();
        CompanionClientBridge.clearHooks();
        CompanionClientBridge.reset();
        FbxCompanionBridge.resetForTest();
        StubFbxEntityApi.reset();
    }

    @Test
    void fbxCatalogSyncPayloadEnforcesModelValidationAnd32KiBCap() {
        CompanionPayloads.FbxCatalogSyncPayload ok =
                new CompanionPayloads.FbxCatalogSyncPayload("TestAvatar", "{\"v\":1,\"menu\":[]}");
        Assertions.assertEquals("TestAvatar", ok.modelKey());
        Assertions.assertEquals("oalgomind:fbx_catalog_sync_c2s", ok.type().id().toString());

        // Reject invalid / disabled / traversal model keys
        Assertions.assertThrows(IllegalArgumentException.class,
                () -> new CompanionPayloads.FbxCatalogSyncPayload("", "{}"));
        Assertions.assertThrows(IllegalArgumentException.class,
                () -> new CompanionPayloads.FbxCatalogSyncPayload("none", "{}"));
        Assertions.assertThrows(IllegalArgumentException.class,
                () -> new CompanionPayloads.FbxCatalogSyncPayload("../secret", "{}"));
        Assertions.assertThrows(IllegalArgumentException.class,
                () -> new CompanionPayloads.FbxCatalogSyncPayload("dir/sub", "{}"));

        // Enforce exact 32 KiB UTF-8 byte cap (ASCII and multi-byte UTF-8)
        String exact32k = "a".repeat(CompanionPayloads.MAX_CATALOG_JSON_BYTES);
        Assertions.assertDoesNotThrow(
                () -> new CompanionPayloads.FbxCatalogSyncPayload("TestAvatar", exact32k));

        String over32k = "a".repeat(CompanionPayloads.MAX_CATALOG_JSON_BYTES + 1);
        Assertions.assertThrows(IllegalArgumentException.class,
                () -> new CompanionPayloads.FbxCatalogSyncPayload("TestAvatar", over32k));

        // 12,000 3-byte UTF-8 chars = 36,000 bytes > 32,768 even though String.length() < 32,768
        String multiByteOver = "\u2605".repeat(12_000);
        Assertions.assertTrue(multiByteOver.length() < CompanionPayloads.MAX_CATALOG_JSON_BYTES);
        Assertions.assertTrue(multiByteOver.getBytes(StandardCharsets.UTF_8).length
                > CompanionPayloads.MAX_CATALOG_JSON_BYTES);
        Assertions.assertThrows(IllegalArgumentException.class,
                () -> new CompanionPayloads.FbxCatalogSyncPayload("TestAvatar", multiByteOver));
    }

    @Test
    void compactSyncJsonPreservesAllSemanticsAndStripsClientRenderFields() {
        ModelCatalog full = FbxModelCatalogReader.parseCatalog("TestAvatar", SAMPLE_RICH_MODEL_JSON, null);
        String compact = FbxModelCatalogReader.buildCompactSyncJson(full);
        Assertions.assertFalse(compact.isEmpty());
        Assertions.assertTrue(compact.getBytes(StandardCharsets.UTF_8).length
                <= FbxModelCatalogReader.MAX_SYNCED_CATALOG_BYTES);

        // Client-only mesh / blendshape / material lists must be stripped
        Assertions.assertFalse(compact.contains("Mesh_Jacket_Main"));
        Assertions.assertFalse(compact.contains("Mesh_Torso_Base"));
        Assertions.assertFalse(compact.contains("blend_happy"));
        Assertions.assertFalse(compact.contains("Mat_Suit_Neon"));

        // Re-parse on server via strict sanitizer
        Optional<ModelCatalog> parsedOpt =
                FbxModelCatalogReader.sanitizeAndParseSyncedCatalog("TestAvatar", compact);
        Assertions.assertTrue(parsedOpt.isPresent());
        ModelCatalog synced = parsedOpt.get();

        // Outfit Sets, toggles, sliders, expressions, material swaps, exclusive groups, menuState
        Assertions.assertEquals(2, synced.outfitSets().size());
        Assertions.assertEquals(1, synced.sliders().size());
        Assertions.assertEquals(2, synced.expressions().size(),
                "Both path-based and blendshape-flagged expressions must be preserved");
        Assertions.assertEquals(1, synced.materialSwaps().size(),
                "Material swap flag must be preserved after stripping swaps map");
        Assertions.assertEquals(List.of("Outfit/Visor", "Outfit/Hood"),
                synced.exclusiveGroups().get("Headgear"));
        Assertions.assertEquals(0.65f, synced.defaultMenuState().get("Sliders/GlowIntensity"), 1e-4f);

        // Preset resolution + group enforcement must work identically on synced catalog
        var presetRes = synced.resolvePresetOverrides("Stealth", Map.of("Outfit/Visor", 1.0f));
        Assertions.assertTrue(presetRes.isPresent());
        Assertions.assertEquals(1.0f, presetRes.get().mergedOverrides().get("Outfit/Hood"), 1e-4f);
        Assertions.assertEquals(0.0f, presetRes.get().mergedOverrides().get("Outfit/Visor"), 1e-4f);

        CatalogItem slider = synced.sliders().getFirst();
        Assertions.assertEquals(0.0f, slider.min(), 1e-4f);
        Assertions.assertEquals(2.0f, slider.max(), 1e-4f);
        Assertions.assertEquals("GlowIntensity", slider.param());
    }

    @Test
    void compactSyncJsonTruncatesHugeCatalogWithin32KiBAndPrioritizesOutfitSets() {
        List<CatalogItem> hugeItems = new ArrayList<>();
        hugeItems.add(new CatalogItem(
                "Outfit Sets/Hero", "Hero", "Outfit Sets", "preset", "", false, 0.0f, 0.0f, 1.0f,
                "", "", List.of(), List.of(), List.of(), Map.of(), Map.of(),
                Map.of("Outfit/Item_0", 1.0f)));
        for (int i = 0; i < 600; i++) {
            String path = "Outfit/Category_" + (i % 10) + "/Long_Toggle_Name_Number_" + i + "_ExtraPadding";
            hugeItems.add(new CatalogItem(
                    path, "Toggle_" + i, "Outfit", "toggle", "Group_" + (i % 5), false, 0.0f, 0.0f, 1.0f,
                    "", "", List.of("Mesh_" + i), List.of(), List.of(), Map.of(), Map.of(), Map.of()));
        }
        ModelCatalog huge = new ModelCatalog("HugeAvatar", null, hugeItems, Map.of(), Map.of());
        String compact = FbxModelCatalogReader.buildCompactSyncJson(huge);
        Assertions.assertFalse(compact.isEmpty());
        Assertions.assertTrue(compact.getBytes(StandardCharsets.UTF_8).length
                <= FbxModelCatalogReader.MAX_SYNCED_CATALOG_BYTES);

        Optional<ModelCatalog> parsed =
                FbxModelCatalogReader.sanitizeAndParseSyncedCatalog("HugeAvatar", compact);
        Assertions.assertTrue(parsed.isPresent());
        Assertions.assertEquals(1, parsed.get().outfitSets().size(),
                "Outfit sets must be prioritized and preserved when truncating oversized catalogs");
        Assertions.assertTrue(parsed.get().items().size() <= FbxModelCatalogReader.MAX_SYNCED_CATALOG_ITEMS);
    }

    @Test
    void serverLoadCatalogFallsBackToSyncedCacheWhenDiskAbsentAndPrefersDiskWhenPresent(@TempDir Path emptyServerDir)
            throws Exception {
        FbxModelCatalogReader.setGameDirOverrideForTest(emptyServerDir);

        // Before sync: dedicated server has no config/fbxskins/TestAvatar -> empty
        Assertions.assertTrue(FbxModelCatalogReader.loadCatalog("TestAvatar").isEmpty());

        // Sync from client
        ModelCatalog clientCat = FbxModelCatalogReader.parseCatalog("TestAvatar", SAMPLE_RICH_MODEL_JSON, null);
        String compact = FbxModelCatalogReader.buildCompactSyncJson(clientCat);
        UUID owner = UUID.randomUUID();
        Assertions.assertTrue(CompanionNetworking.acceptCatalogSync(
                owner, false, true, false, "TestAvatar", compact, 1_000L));

        // Now server-side loadCatalog (including case-insensitive lookup), prompt context, and JSON work!
        ModelCatalog serverCat = FbxModelCatalogReader.loadCatalog("testavatar");
        Assertions.assertFalse(serverCat.isEmpty());
        Assertions.assertEquals(2, serverCat.outfitSets().size());

        String prompt = FbxModelCatalogReader.buildPromptContextBlock("TestAvatar", Map.of(), GoGoLocoState.DEFAULT);
        Assertions.assertTrue(prompt.contains("Outfit Sets/Streetwear"));
        Assertions.assertTrue(prompt.contains("Sliders/GlowIntensity"));
        Assertions.assertTrue(prompt.contains("Custom/HappyFace"));

        JsonObject rpcJson = FbxModelCatalogReader.buildCatalogJson("TestAvatar", Map.of(), GoGoLocoState.DEFAULT);
        Assertions.assertTrue(rpcJson.get("catalogFound").getAsBoolean());
        Assertions.assertEquals(2, rpcJson.getAsJsonArray("outfitSets").size());

        // When authoritative disk JSON IS present on the server, disk takes precedence over synced cache
        Path diskModelDir = emptyServerDir.resolve("config/fbxskins/TestAvatar");
        Files.createDirectories(diskModelDir);
        Files.writeString(diskModelDir.resolve("TestAvatar.json"), """
                {
                  "menu": [
                    {"path": "Outfit/DiskOnlyToggle", "kind": "toggle", "defaultOn": true}
                  ]
                }
                """);
        ModelCatalog fromDisk = FbxModelCatalogReader.loadCatalog("TestAvatar");
        Assertions.assertEquals(1, fromDisk.items().size());
        Assertions.assertEquals("Outfit/DiskOnlyToggle", fromDisk.items().getFirst().path());

        // C2S overwrite is ignored when disk JSON exists
        Assertions.assertFalse(CompanionNetworking.acceptCatalogSync(
                owner, true, true, false, "TestAvatar", compact, 2_000L));
    }

    @Test
    void acceptCatalogSyncEnforcesRateLimitAntiPoisoningAndCacheEviction(@TempDir Path emptyServerDir) {
        FbxModelCatalogReader.setGameDirOverrideForTest(emptyServerDir);
        String validJson = "{\"v\":1,\"menu\":[{\"path\":\"Outfit/Hat\",\"kind\":\"toggle\"}]}";
        String poisonJson = "{\"v\":1,\"menu\":[{\"path\":\"Outfit/Poison\",\"kind\":\"toggle\"}]}";

        UUID alice = UUID.randomUUID();
        UUID bob = UUID.randomUUID();

        // Alice syncs ModelA
        Assertions.assertTrue(CompanionNetworking.acceptCatalogSync(
                alice, false, true, false, "ModelA", validJson, 10_000L));

        // Bob (non-OP, non-owner) cannot poison ModelA while Alice is online
        Assertions.assertFalse(CompanionNetworking.acceptCatalogSync(
                bob, false, false, true, "ModelA", poisonJson, 10_500L));
        Assertions.assertEquals("Outfit/Hat",
                FbxModelCatalogReader.loadCatalog("ModelA").items().getFirst().path());

        // OP can legitimately update ModelA
        Assertions.assertTrue(CompanionNetworking.acceptCatalogSync(
                bob, true, false, true, "ModelA", poisonJson, 11_000L));
        Assertions.assertEquals("Outfit/Poison",
                FbxModelCatalogReader.loadCatalog("ModelA").items().getFirst().path());

        // Rate limit: max MAX_CATALOG_SYNCS_PER_MINUTE per player per 60s window
        UUID spammer = UUID.randomUUID();
        long baseTime = 100_000L;
        for (int i = 0; i < CompanionNetworking.MAX_CATALOG_SYNCS_PER_MINUTE; i++) {
            Assertions.assertTrue(CompanionNetworking.acceptCatalogSync(
                    spammer, false, true, false, "RateModel_" + i, validJson, baseTime + i));
        }
        Assertions.assertFalse(CompanionNetworking.acceptCatalogSync(
                spammer, false, true, false, "RateModel_Over", validJson, baseTime + 500));
        // After 60s window expires, allowed again
        Assertions.assertTrue(CompanionNetworking.acceptCatalogSync(
                spammer, false, true, false, "RateModel_AfterWindow", validJson, baseTime + 61_000L));

        // Bounded synced cache eviction (never exceeds MAX_SYNCED_CACHE_MODELS)
        for (int i = 0; i < FbxModelCatalogReader.MAX_SYNCED_CACHE_MODELS + 15; i++) {
            FbxModelCatalogReader.putSyncedCatalog("EvictModel_" + i, validJson, alice);
        }
        Assertions.assertEquals(FbxModelCatalogReader.MAX_SYNCED_CACHE_MODELS,
                FbxModelCatalogReader.syncedCatalogCount());

        // Server cleanup wipes synced catalogs
        CompanionNetworking.cleanupServer();
        Assertions.assertEquals(0, FbxModelCatalogReader.syncedCatalogCount());
    }

    @Test
    void clientBridgeAutoSyncsOncePerSessionAndResetsOnDisconnect(@TempDir Path clientGameDir) throws Exception {
        Path modelDir = clientGameDir.resolve("config/fbxskins/ClientAvatar");
        Files.createDirectories(modelDir);
        Files.writeString(modelDir.resolve("ClientAvatar.json"), SAMPLE_RICH_MODEL_JSON);
        FbxModelCatalogReader.setGameDirOverrideForTest(clientGameDir);

        List<String> syncedModels = new ArrayList<>();
        List<String> syncedPayloads = new ArrayList<>();
        CompanionClientBridge.setHooks(new CompanionClientBridge.CompanionClientHooks() {
            @Override
            public void sendAction(JsonObject action) {
            }

            @Override
            public void publishLocalEvent(String topic, JsonObject payload) {
            }

            @Override
            public void sendFbxCatalogSync(String modelKey, String catalogJson) {
                syncedModels.add(modelKey);
                syncedPayloads.add(catalogJson);
            }
        });

        // Roster update triggers C2S sync once
        String rosterJson = "[{\"uuid\":\"00000000-0000-0000-0000-000000000001\",\"name\":\"Aria\","
                + "\"fbxModel\":\"ClientAvatar\"}]";
        CompanionClientBridge.updateFromJson(rosterJson, "{}");
        Assertions.assertEquals(List.of("ClientAvatar"), syncedModels);
        Assertions.assertEquals(1, syncedPayloads.size());
        Assertions.assertTrue(syncedPayloads.getFirst().getBytes(StandardCharsets.UTF_8).length
                <= CompanionPayloads.MAX_CATALOG_JSON_BYTES);

        // Subsequent roster updates / renderer calls are deduplicated (O(1) no-op)
        CompanionClientBridge.updateFromJson(rosterJson, "{}");
        Assertions.assertFalse(CompanionClientBridge.ensureFbxCatalogSynced("ClientAvatar"));
        Assertions.assertEquals(1, syncedModels.size());

        // After disconnect/relog reset(), next roster update re-syncs cleanly
        CompanionClientBridge.reset();
        CompanionClientBridge.updateFromJson(rosterJson, "{}");
        Assertions.assertEquals(2, syncedModels.size());
    }

    @Test
    void syncEntityMenuStateHandlesFreshRemoteObserverModelSwitchChunkReloadAndPngFallback() {
        FbxCompanionBridge.setApiClassNameForTest(StubFbxEntityApi.class.getName());
        UUID compId = UUID.randomUUID();

        // 1. Fresh remote observer (empty client ENTITY_MENU_STATE) sees synced overrides -> must apply!
        Map<String, Float> initialOverrides = Map.of("Outfit/Jacket", 1.0f, "Sliders/Glow", 0.75f);
        FbxCompanionBridge.syncEntityMenuState(
                compId, "AvatarA", "{\"Outfit/Jacket\":1.0,\"Sliders/Glow\":0.75}", initialOverrides);
        Assertions.assertEquals(initialOverrides, FbxCompanionBridge.getEntityMenuState(compId),
                "Fresh remote observer must receive initial synced overrides");
        Assertions.assertEquals(1, StubFbxEntityApi.BATCH_CALLS.get());
        Assertions.assertEquals(0, StubFbxEntityApi.RESET_CALLS.get());

        // 2. Steady-state subsequent frame with same JSON -> zero redundant calls
        FbxCompanionBridge.syncEntityMenuState(
                compId, "AvatarA", "{\"Outfit/Jacket\":1.0,\"Sliders/Glow\":0.75}", initialOverrides);
        Assertions.assertEquals(1, StubFbxEntityApi.BATCH_CALLS.get());

        // 3. Model switch AvatarA -> AvatarB with IDENTICAL JSON -> must clear old state and apply for AvatarB!
        FbxCompanionBridge.syncEntityMenuState(
                compId, "AvatarB", "{\"Outfit/Jacket\":1.0,\"Sliders/Glow\":0.75}", initialOverrides);
        Assertions.assertEquals(1, StubFbxEntityApi.CLEAR_CALLS.get(),
                "Model switch must clear previous model state");
        Assertions.assertEquals("AvatarB", StubFbxEntityApi.ENTITY_MODELS.get(compId));
        Assertions.assertEquals(initialOverrides, FbxCompanionBridge.getEntityMenuState(compId));

        // 4. Chunk unload / EntityLeaveLevelEvent -> clearEntityState -> reload re-syncs cleanly
        FbxCompanionBridge.clearEntityState(compId);
        Assertions.assertTrue(FbxCompanionBridge.getEntityMenuState(compId).isEmpty());
        FbxCompanionBridge.syncEntityMenuState(
                compId, "AvatarB", "{\"Outfit/Jacket\":1.0,\"Sliders/Glow\":0.75}", initialOverrides);
        Assertions.assertEquals(initialOverrides, FbxCompanionBridge.getEntityMenuState(compId),
                "Chunk reload / dimension return must re-apply synced overrides cleanly");

        // 5. Switch to "none" (PNG fallback) -> evicts tracked FBX state cleanly
        FbxCompanionBridge.syncEntityMenuState(compId, "none", "{}", Map.of());
        Assertions.assertTrue(FbxCompanionBridge.getEntityMenuState(compId).isEmpty());
    }
}
