package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.bridge.CommandRegistry;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for the extended Avatar Catalog, Outfit Set, Batch Toggle,
 * Outfit Reset, and GoGoLoco RPC surface in {@link CompanionRpcHandler} and {@link CommandRegistry}.
 */
class CompanionRpcAvatarGoGoLocoTest {

    private static final String SAMPLE_MODEL_JSON = """
            {
              "variants": {
                "glossy_finish": { "texture": "gloss.png" }
              },
              "menu": [
                {
                  "path": "Outfit Sets/Streetwear",
                  "kind": "preset",
                  "setValues": {
                    "Clothing/Jacket": 1.0,
                    "Clothing/Suit": 0.0,
                    "Clothing/Mask": 0.0
                  }
                },
                {
                  "path": "Outfit Sets/Cyber Suit",
                  "kind": "preset",
                  "setValues": {
                    "Clothing/Jacket": 0.0,
                    "Clothing/Suit": 1.0,
                    "Clothing/Mask": 1.0
                  }
                },
                {
                  "path": "Clothing/Jacket",
                  "kind": "toggle",
                  "defaultOn": true,
                  "group": "outerwear",
                  "show": ["Top_Jacket"]
                },
                {
                  "path": "Clothing/Suit",
                  "kind": "toggle",
                  "defaultOn": false,
                  "group": "outerwear",
                  "show": ["Body_Suit"],
                  "forceHide": ["Body_Fluff"]
                },
                {
                  "path": "Clothing/Mask",
                  "kind": "toggle",
                  "defaultOn": false,
                  "show": ["Head_Mask"]
                },
                {
                  "path": "Materials/Glossy",
                  "kind": "toggle",
                  "defaultOn": false,
                  "group": "finish",
                  "swaps": { "Body_Suit": "glossy_finish" }
                },
                {
                  "path": "Expressions/Smile",
                  "kind": "toggle",
                  "defaultOn": false,
                  "group": "expr",
                  "shapes": { "Smile": 1.0 }
                },
                {
                  "path": "Colors/Hue",
                  "kind": "slider",
                  "param": "hue",
                  "min": 0.0,
                  "max": 1.0,
                  "defaultValue": 0.25
                }
              ]
            }
            """;

    @Test
    void allElevenNewRpcsRegisteredClassifiedAndDescribed() {
        Assertions.assertEquals(74, CompanionRpcHandler.ALL_METHODS.size(),
                "Expected 74 companion/debug RPC methods (48 baseline + 6 avatar/GoGoLoco + 5 v3 + 2 v4 voice_profile/voice_test + 1 companion.drop + 3 v5 task_status/scan_area/lookup_recipe + 9 Wave 2 combat/schematic/animation RPCs)");

        Set<String> newMethods = Set.of(
                "companion.get_avatar_catalog",
                "companion.apply_outfit_set",
                "companion.set_outfit_batch",
                "companion.reset_outfit",
                "companion.set_gogoloco",
                "companion.list_gogoloco",
                "companion.compound_appearance",
                "companion.set_expression",
                "companion.set_auto_emote",
                "companion.save_favorite_outfit",
                "companion.apply_favorite_outfit"
        );
        CommandRegistry registry = new CommandRegistry(MindContext.get());
        for (String method : newMethods) {
            Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains(method), "Missing in ALL_METHODS: " + method);
            Assertions.assertTrue(registry.getDescriptor(method).isPresent(), "Missing CommandRegistry descriptor: " + method);
            Assertions.assertFalse(CompanionRpcHandler.requiresOp(method), "Should not be OP-only: " + method);
        }

        // Read-only vs mutating classification.
        Assertions.assertFalse(CompanionRpcHandler.isMutating("companion.get_avatar_catalog"));
        Assertions.assertFalse(CompanionRpcHandler.isMutating("companion.list_gogoloco"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.apply_outfit_set"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.set_outfit_batch"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.reset_outfit"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.set_gogoloco"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.compound_appearance"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.set_expression"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.set_auto_emote"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.save_favorite_outfit"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.apply_favorite_outfit"));
    }

    @Test
    void fuzzyPoseResolutionCoversCanonicalAliasesBilingualAfkAndReset() {
        Assertions.assertEquals(Optional.of(""), CompanionRpcHandler.resolvePoseQuery(""));
        Assertions.assertEquals(Optional.of(""), CompanionRpcHandler.resolvePoseQuery("off"));
        Assertions.assertEquals(Optional.of(""), CompanionRpcHandler.resolvePoseQuery("NONE"));
        Assertions.assertEquals(Optional.of(""), CompanionRpcHandler.resolvePoseQuery("stand"));
        Assertions.assertEquals(Optional.of(""), CompanionRpcHandler.resolvePoseQuery("reset"));

        Assertions.assertEquals(Optional.of("sit_crossed"), CompanionRpcHandler.resolvePoseQuery("SIT_CROSSED"));
        Assertions.assertEquals(Optional.of("sit_crossed"), CompanionRpcHandler.resolvePoseQuery("sit crossed"));
        Assertions.assertEquals(Optional.of("sit_floor"), CompanionRpcHandler.resolvePoseQuery("sit"));
        Assertions.assertEquals(Optional.of("sit_floor"), CompanionRpcHandler.resolvePoseQuery("siediti"));
        Assertions.assertEquals(Optional.of("lay_back"), CompanionRpcHandler.resolvePoseQuery("lay"));
        Assertions.assertEquals(Optional.of("float_meditate"), CompanionRpcHandler.resolvePoseQuery("medita"));
        Assertions.assertEquals(Optional.of("afk_idle"), CompanionRpcHandler.resolvePoseQuery("afk_idle"));
        Assertions.assertEquals(Optional.of("afk_lay"), CompanionRpcHandler.resolvePoseQuery("afk-lay"));
        Assertions.assertEquals(Optional.of("afk_sit"), CompanionRpcHandler.resolvePoseQuery("afk_sit"));
        Assertions.assertEquals(Optional.of("afk_float"), CompanionRpcHandler.resolvePoseQuery("afk_float"));

        Assertions.assertTrue(CompanionRpcHandler.resolvePoseQuery("totally_unknown_pose_xyz").isEmpty());
    }

    @Test
    void listGoGoLocoReturnsCategoriesOptionsAndFilter() {
        FbxModelCatalogReader.GoGoLocoState state =
                new FbxModelCatalogReader.GoGoLocoState("sit_crossed", 0.35f, true, false);
        JsonObject all = CompanionRpcHandler.buildListGoGoLocoResult(state, "");
        Assertions.assertTrue(all.get("ok").getAsBoolean());
        Assertions.assertTrue(all.get("poseCount").getAsInt() >= 35);
        Assertions.assertEquals("sit_crossed", all.getAsJsonObject("current").get("pose").getAsString());
        Assertions.assertEquals(0.35f, all.getAsJsonObject("current").get("heightOffset").getAsFloat(), 1e-4f);
        Assertions.assertTrue(all.getAsJsonObject("current").get("poseLock").getAsBoolean());
        Assertions.assertFalse(all.getAsJsonObject("current").get("autoStand").getAsBoolean());

        JsonObject opts = all.getAsJsonObject("options");
        Assertions.assertEquals(-1.0f, opts.getAsJsonObject("heightOffset").get("min").getAsFloat(), 1e-6f);
        Assertions.assertEquals(1.5f, opts.getAsJsonObject("heightOffset").get("max").getAsFloat(), 1e-6f);
        Assertions.assertTrue(all.getAsJsonObject("posesByCategory").has("afk"));
        Assertions.assertEquals(4, all.getAsJsonObject("posesByCategory").getAsJsonArray("afk").size());

        JsonObject sitOnly = CompanionRpcHandler.buildListGoGoLocoResult(state, "SIT");
        Assertions.assertEquals("sit", sitOnly.get("categoryFilter").getAsString());
        Assertions.assertEquals(1, sitOnly.getAsJsonArray("categories").size());
        Assertions.assertTrue(sitOnly.getAsJsonObject("posesByCategory").has("sit"));
    }

    @Test
    void avatarCatalogResultIncludesStructuredSectionsActiveSetAndOptionalRawItems() {
        FbxModelCatalogReader.ModelCatalog catalog =
                FbxModelCatalogReader.parseCatalog("DemoAvatar", SAMPLE_MODEL_JSON, null);
        FbxModelCatalogReader.GoGoLocoState gogo =
                new FbxModelCatalogReader.GoGoLocoState("stand_hip", 0.1f, false, true);

        // Default state matches Outfit Sets/Streetwear.
        JsonObject defCat = CompanionRpcHandler.buildAvatarCatalogResult(catalog, Map.of(), gogo, true);
        Assertions.assertTrue(defCat.get("ok").getAsBoolean());
        Assertions.assertEquals("DemoAvatar", defCat.get("model").getAsString());
        Assertions.assertEquals("Outfit Sets/Streetwear", defCat.get("activeOutfitSet").getAsString());
        Assertions.assertEquals(2, defCat.getAsJsonArray("outfitSets").size());
        Assertions.assertEquals(5, defCat.getAsJsonArray("toggles").size());
        Assertions.assertEquals(1, defCat.getAsJsonArray("sliders").size());
        Assertions.assertEquals(1, defCat.getAsJsonArray("expressions").size());
        Assertions.assertEquals(1, defCat.getAsJsonArray("materialSwaps").size());
        Assertions.assertTrue(defCat.getAsJsonObject("groups").has("outerwear"));
        Assertions.assertTrue(defCat.get("includeRaw").getAsBoolean());
        JsonArray rawItems = defCat.getAsJsonArray("items");
        Assertions.assertEquals(8, rawItems.size());

        // Applying Outfit Sets/Cyber Suit via partial name updates active set atomically.
        FbxModelCatalogReader.PresetApplyResult applied =
                catalog.resolvePresetOverrides("cyber", Map.of()).orElseThrow();
        JsonObject afterCat = CompanionRpcHandler.buildAvatarCatalogResult(
                catalog, applied.mergedOverrides(), gogo, false);
        Assertions.assertEquals("Outfit Sets/Cyber Suit", afterCat.get("activeOutfitSet").getAsString());
        Assertions.assertFalse(afterCat.has("items"));
    }

    @Test
    void batchOutfitMapParserHandlesNumbersBooleansStringsAndInvalidEntries() {
        JsonObject raw = new JsonObject();
        raw.addProperty("Clothing/Suit", true);
        raw.addProperty("Clothing/Mask", "off");
        raw.addProperty("Colors/Hue", 0.75);
        raw.addProperty("Bad/Key", "not_a_value");

        List<String> invalid = new ArrayList<>();
        Map<String, Float> parsed = CompanionRpcHandler.extractOutfitBatchMap(raw, invalid);
        Assertions.assertEquals(1.0f, parsed.get("Clothing/Suit"), 1e-6f);
        Assertions.assertEquals(0.0f, parsed.get("Clothing/Mask"), 1e-6f);
        Assertions.assertEquals(0.75f, parsed.get("Colors/Hue"), 1e-6f);
        Assertions.assertEquals(List.of("Bad/Key"), invalid);
    }

    @Test
    void expressionResolutionClearingAndDurationClampingWorkDeterministically() {
        FbxModelCatalogReader.ModelCatalog catalog =
                FbxModelCatalogReader.parseCatalog("DemoAvatar", SAMPLE_MODEL_JSON, null);

        Assertions.assertTrue(CompanionRpcHandler.isClearExpressionQuery(""));
        Assertions.assertTrue(CompanionRpcHandler.isClearExpressionQuery("clear"));
        Assertions.assertTrue(CompanionRpcHandler.isClearExpressionQuery("NONE"));
        Assertions.assertTrue(CompanionRpcHandler.isClearExpressionQuery("neutral"));
        Assertions.assertFalse(CompanionRpcHandler.isClearExpressionQuery("Smile"));

        Optional<FbxModelCatalogReader.CatalogItem> resolved =
                CompanionRpcHandler.resolveExpressionItem(catalog, "smile");
        Assertions.assertTrue(resolved.isPresent());
        Assertions.assertEquals("Expressions/Smile", resolved.get().path());

        Map<String, Float> withSmile = Map.of("Expressions/Smile", 1.0f, "Clothing/Suit", 1.0f);
        Assertions.assertEquals("Expressions/Smile",
                CompanionRpcHandler.detectActiveExpression(catalog, withSmile));

        Map<String, Float> cleared = CompanionRpcHandler.clearExpressionOverrides(catalog, withSmile);
        Assertions.assertEquals(0.0f, cleared.get("Expressions/Smile"), 1e-6f);
        Assertions.assertEquals(1.0f, cleared.get("Clothing/Suit"), 1e-6f);
        Assertions.assertEquals("", CompanionRpcHandler.detectActiveExpression(catalog, cleared));

        Assertions.assertEquals(0, CompanionRpcHandler.clampExpressionDurationSec(-5));
        Assertions.assertEquals(15, CompanionRpcHandler.clampExpressionDurationSec(14.8));
        Assertions.assertEquals(3600, CompanionRpcHandler.clampExpressionDurationSec(99999));
        Assertions.assertEquals(3, CompanionRpcHandler.clampIdleDelaySec(1));
        Assertions.assertEquals(20, CompanionRpcHandler.clampIdleDelaySec(20));
        Assertions.assertEquals(600, CompanionRpcHandler.clampIdleDelaySec(9999));
    }

    @Test
    void favoriteOutfitSlotSanitizationAndSnapshotRoundTrip() {
        Assertions.assertEquals("combat_gear", CompanionRpcHandler.sanitizeFavoriteSlotName("  Combat Gear!!  "));
        Assertions.assertEquals("party-1", CompanionRpcHandler.sanitizeFavoriteSlotName("Party-1"));
        Assertions.assertEquals("", CompanionRpcHandler.sanitizeFavoriteSlotName("   !!!  "));

        JsonObject snapJson = CompanionRpcHandler.buildFavoriteOutfitSnapshot(
                "DemoAvatar",
                "Outfit Sets/Cyber Suit",
                Map.of("Clothing/Suit", 1.0f, "Expressions/Smile", 1.0f),
                "sit_crossed",
                0.25f,
                true,
                false
        );
        Optional<CompanionRpcHandler.FavoriteOutfitSnapshot> parsedOpt =
                CompanionRpcHandler.parseFavoriteOutfitSnapshot(snapJson.toString());
        Assertions.assertTrue(parsedOpt.isPresent());
        CompanionRpcHandler.FavoriteOutfitSnapshot snap = parsedOpt.get();
        Assertions.assertEquals("DemoAvatar", snap.fbxModel());
        Assertions.assertEquals("Outfit Sets/Cyber Suit", snap.outfitSet());
        Assertions.assertEquals(1.0f, snap.fbxMenu().get("Clothing/Suit"), 1e-6f);
        Assertions.assertEquals("sit_crossed", snap.fbxPose());
        Assertions.assertEquals(0.25f, snap.heightOffset(), 1e-4f);
        Assertions.assertTrue(snap.poseLock());
        Assertions.assertFalse(snap.autoStand());
    }
}
