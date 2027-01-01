package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.ai.CompanionAvatarBrainExecutor;
import com.oalgocraft.mind.companion.ai.CompanionAvatarBrainExecutor.AvatarActionKind;
import com.oalgocraft.mind.companion.ai.CompanionAvatarBrainExecutor.ParsedAvatarAction;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter.Intent;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter.ParsedIntent;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.BatchApplyResult;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.CatalogItem;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.GoGoLocoState;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.ModelCatalog;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.PresetApplyResult;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Pure-Java JUnit 5 tests for {@link FbxModelCatalogReader}, {@link CompanionAvatarBrainExecutor},
 * and bilingual Italian/English avatar &amp; GoGoLoco intent parsing in {@link CompanionChatRouter}.
 *
 * <p>Requires zero running Minecraft server and zero {@code dev.fbxskins.*} classes.
 */
class CompanionAvatarBrainTest {

    private static final String SAMPLE_MODEL_JSON = """
            {
              "scale": 1.0,
              "menu": [
                {
                  "path": "Outfit Sets/Streetwear",
                  "kind": "preset",
                  "setValues": {
                    "Clothing/Top/Hoodie": 1.0,
                    "Clothing/Bottoms/Shorts": 1.0,
                    "Outfits/Latex Suit": 0.0,
                    "Accessories/Mask": 0.0
                  }
                },
                {
                  "path": "Outfit Sets/Cyber Neon",
                  "kind": "preset",
                  "setValues": {
                    "Clothing/Top/Hoodie": 0.0,
                    "Clothing/Bottoms/Shorts": 0.0,
                    "Outfits/Latex Suit": 1.0,
                    "Glow/Blue": 1.0,
                    "Accessories/Mask": 1.0
                  }
                },
                {
                  "path": "Clothing/Top/Hoodie",
                  "kind": "toggle",
                  "defaultOn": true,
                  "group": "top",
                  "show": ["Top_Hoodie"]
                },
                {
                  "path": "Clothing/Top/Torn Top",
                  "kind": "toggle",
                  "defaultOn": false,
                  "group": "top",
                  "show": ["Top_Torn"]
                },
                {
                  "path": "Clothing/Bottoms/Shorts",
                  "kind": "toggle",
                  "defaultOn": true,
                  "group": "bottoms",
                  "show": ["Bottoms_Shorts"]
                },
                {
                  "path": "Outfits/Latex Suit",
                  "kind": "toggle",
                  "defaultOn": false,
                  "group": "suit",
                  "show": ["LatexSuit"],
                  "forceHide": ["BodyFluff", "Fluff_Neck"]
                },
                {
                  "path": "Accessories/Mask",
                  "kind": "toggle",
                  "defaultOn": false,
                  "show": ["HeadMask"],
                  "forceHide": ["EarFluff", "CheekFluff"]
                },
                {
                  "path": "Body/Wings",
                  "kind": "toggle",
                  "defaultOn": false,
                  "show": ["Wings"]
                },
                {
                  "path": "Glow/Magenta",
                  "kind": "toggle",
                  "defaultOn": true,
                  "group": "glow_color",
                  "swaps": {"GlowMesh": "glow_magenta"}
                },
                {
                  "path": "Glow/Blue",
                  "kind": "toggle",
                  "defaultOn": false,
                  "group": "glow_color",
                  "swaps": {"GlowMesh": "glow_blue"}
                },
                {
                  "path": "Body/Fangs",
                  "kind": "slider",
                  "param": "shape:Fangs",
                  "min": 0.0,
                  "max": 1.0,
                  "defaultValue": 0.2
                },
                {
                  "path": "Expressions/Smile",
                  "kind": "toggle",
                  "defaultOn": false,
                  "group": "expr",
                  "shapes": {"Smile": 1.0}
                },
                {
                  "path": "Expressions/Angry",
                  "kind": "toggle",
                  "defaultOn": false,
                  "group": "expr",
                  "shapes": {"Angry": 1.0}
                },
                {
                  "path": "Expressions/Heart Eyes",
                  "kind": "toggle",
                  "defaultOn": false,
                  "shapes": {"Heart Eyes": 1.0}
                },
                {
                  "path": "GoGoLoco/Sit Floor",
                  "kind": "pose",
                  "pose": "sit_floor"
                }
              ],
              "menuState": {}
            }
            """;

    @AfterEach
    void tearDown() {
        FbxModelCatalogReader.setGameDirOverrideForTest(null);
        FbxModelCatalogReader.clearCacheForTest();
        CompanionChatRouter.clearPending();
    }

    @Test
    void loadsCatalogFromDiskCachesAndHotReloads(@TempDir Path gameDir) throws Exception {
        Path modelDir = gameDir.resolve("config/fbxskins/DemoAvatar");
        Files.createDirectories(modelDir);
        Path jsonFile = modelDir.resolve("DemoAvatar.json");
        Files.writeString(jsonFile, SAMPLE_MODEL_JSON, StandardCharsets.UTF_8);

        FbxModelCatalogReader.setGameDirOverrideForTest(gameDir);

        ModelCatalog cat = FbxModelCatalogReader.loadCatalog("DemoAvatar");
        Assertions.assertFalse(cat.isEmpty());
        Assertions.assertEquals(2, cat.outfitSets().size());
        Assertions.assertEquals(11, cat.toggles().size());
        Assertions.assertEquals(1, cat.sliders().size());
        Assertions.assertEquals(3, cat.expressions().size());
        Assertions.assertEquals(2, cat.materialSwaps().size());
        Assertions.assertEquals(1, cat.poseTriggers().size());

        // Case-insensitive lookup works too.
        ModelCatalog ci = FbxModelCatalogReader.loadCatalog("demoavatar");
        Assertions.assertEquals(cat.items().size(), ci.items().size());

        // Missing or disabled model returns empty catalog cleanly without exceptions.
        Assertions.assertTrue(FbxModelCatalogReader.loadCatalog("NonExistent").isEmpty());
        Assertions.assertTrue(FbxModelCatalogReader.loadCatalog("none").isEmpty());
    }

    @Test
    void presetDetectionAtomicApplyAndExclusiveGroups() {
        ModelCatalog cat = FbxModelCatalogReader.parseCatalog("DemoAvatar", SAMPLE_MODEL_JSON, null);

        // Initial default state matches Streetwear preset.
        Assertions.assertEquals(Optional.of("Outfit Sets/Streetwear"), cat.detectActiveOutfitSet(Map.of()));

        // Apply Cyber Neon preset by fuzzy leaf name.
        PresetApplyResult cyber = cat.resolvePresetOverrides("Cyber Neon", Map.of()).orElseThrow();
        Assertions.assertEquals("Outfit Sets/Cyber Neon", cyber.preset().path());
        // Preset path itself must NOT be written into merged overrides.
        Assertions.assertFalse(cyber.mergedOverrides().containsKey("Outfit Sets/Cyber Neon"));
        // Exclusive group glow_color cleared Glow/Magenta to 0 when Glow/Blue turned ON.
        Assertions.assertEquals(1.0f, cyber.mergedOverrides().get("Glow/Blue"), 1e-6f);
        Assertions.assertEquals(0.0f, cyber.mergedOverrides().get("Glow/Magenta"), 1e-6f);
        Assertions.assertEquals(Optional.of("Outfit Sets/Cyber Neon"), cat.detectActiveOutfitSet(cyber.mergedOverrides()));

        // Individual post-preset override remains editable (turning Mask OFF breaks Cyber Neon match).
        CatalogItem mask = cat.findToggleOrSlider("maschera").orElseThrow();
        Assertions.assertEquals("Accessories/Mask", mask.path());
        Map<String, Float> afterMaskOff = cat.applyOverrideWithGroups(cyber.mergedOverrides(), mask, 0.0f);
        Assertions.assertEquals(0.0f, afterMaskOff.get("Accessories/Mask"), 1e-6f);
        Assertions.assertTrue(cat.detectActiveOutfitSet(afterMaskOff).isEmpty());

        // Batch update resolves bilingual & fuzzy keys atomically and clamps sliders.
        Map<String, Float> batchIn = new LinkedHashMap<>();
        batchIn.put("ali", 1.0f);
        batchIn.put("Body/Fangs", 5.0f);
        batchIn.put("Unknown/DoesNotExist", 1.0f);
        BatchApplyResult batch = cat.applyBatchWithGroups(afterMaskOff, batchIn);
        Assertions.assertEquals(1.0f, batch.applied().get("Body/Wings"), 1e-6f);
        Assertions.assertEquals(1.0f, batch.applied().get("Body/Fangs"), 1e-6f);
        Assertions.assertEquals(java.util.List.of("Unknown/DoesNotExist"), batch.unresolved());
    }

    @Test
    void bilingualFuzzyMatchingForTogglesExpressionsSwapsAndPoses() {
        ModelCatalog cat = FbxModelCatalogReader.parseCatalog("DemoAvatar", SAMPLE_MODEL_JSON, null);

        Assertions.assertEquals("Outfits/Latex Suit", cat.findToggleOrSlider("tuta in latex").orElseThrow().path());
        Assertions.assertEquals("Accessories/Mask", cat.findToggleOrSlider("maschera").orElseThrow().path());
        Assertions.assertEquals("Body/Wings", cat.findToggleOrSlider("ali").orElseThrow().path());
        Assertions.assertEquals("Glow/Blue", cat.findToggleOrSlider("glow blu").orElseThrow().path());
        Assertions.assertEquals("Expressions/Smile", cat.findExpression("sorridi").orElseThrow().path());
        Assertions.assertEquals("Expressions/Heart Eyes", cat.findExpression("cuori").orElseThrow().path());
        Assertions.assertEquals("Expressions/Angry", cat.findExpression("arrabbiata").orElseThrow().path());

        // GoGoLoco pose catalog & bilingual resolution
        Assertions.assertTrue(FbxModelCatalogReader.allGoGoLocoPoses().size() >= 35);
        Assertions.assertEquals(Optional.of("sit_floor"), FbxModelCatalogReader.resolveGoGoLocoPose("siediti sul pavimento"));
        Assertions.assertEquals(Optional.of("sit_crossed"), FbxModelCatalogReader.resolveGoGoLocoPose("siediti a gambe incrociate"));
        Assertions.assertEquals(Optional.of("stand_hip"), FbxModelCatalogReader.resolveGoGoLocoPose("fai una posa"));
        Assertions.assertEquals(Optional.of("kneel"), FbxModelCatalogReader.resolveGoGoLocoPose("inginocchiati"));
        Assertions.assertEquals(Optional.of("lay_back"), FbxModelCatalogReader.resolveGoGoLocoPose("sdraiati"));
        Assertions.assertEquals(Optional.of("float_zerog"), FbxModelCatalogReader.resolveGoGoLocoPose("fluttua"));
        Assertions.assertEquals(Optional.of("dance_1"), FbxModelCatalogReader.resolveGoGoLocoPose("balla"));
        Assertions.assertEquals(Optional.of("afk_lay"), FbxModelCatalogReader.resolveGoGoLocoPose("dormi"));
        Assertions.assertEquals(Optional.of(""), FbxModelCatalogReader.resolveGoGoLocoPose("alzati"));
        Assertions.assertEquals(Optional.of(""), FbxModelCatalogReader.resolveGoGoLocoPose("off"));
        Assertions.assertTrue(FbxModelCatalogReader.resolveGoGoLocoPose("xyzzy_unknown_pose").isEmpty());

        // Height offset clamping & GoGoLocoState JSON parsing (camelCase + snake_case)
        Assertions.assertEquals(-1.0f, FbxModelCatalogReader.clampHeightOffset(-4.5f), 1e-6f);
        Assertions.assertEquals(1.5f, FbxModelCatalogReader.clampHeightOffset(9.9f), 1e-6f);
        Assertions.assertEquals(0.0f, FbxModelCatalogReader.clampHeightOffset(Float.NaN), 1e-6f);

        GoGoLocoState parsed = GoGoLocoState.parseJson("{\"height_offset\":0.45,\"pose_lock\":true,\"auto_stand\":false}", "sit_crossed");
        Assertions.assertEquals("sit_crossed", parsed.pose());
        Assertions.assertEquals(0.45f, parsed.heightOffset(), 1e-4f);
        Assertions.assertTrue(parsed.poseLock());
        Assertions.assertFalse(parsed.autoStand());
    }

    @Test
    void structuredCatalogJsonAndLivePromptContextContainAllSections() {
        ModelCatalog cat = FbxModelCatalogReader.parseCatalog("DemoAvatar", SAMPLE_MODEL_JSON, null);
        GoGoLocoState gogo = new GoGoLocoState("sit_floor", -0.25f, true, false);
        Map<String, Float> overrides = Map.of("Body/Wings", 1.0f, "Expressions/Smile", 1.0f);

        JsonObject json = FbxModelCatalogReader.buildCatalogJson(cat, overrides, gogo);
        Assertions.assertTrue(json.get("ok").getAsBoolean());
        Assertions.assertEquals("DemoAvatar", json.get("model").getAsString());
        Assertions.assertEquals("Outfit Sets/Streetwear", json.get("activeOutfitSet").getAsString());
        Assertions.assertEquals(2, json.getAsJsonArray("outfitSets").size());
        Assertions.assertEquals(11, json.getAsJsonArray("toggles").size());
        Assertions.assertEquals(1, json.getAsJsonArray("sliders").size());
        Assertions.assertEquals(3, json.getAsJsonArray("expressions").size());
        Assertions.assertEquals(2, json.getAsJsonArray("materialSwaps").size());
        JsonObject gogoObj = json.getAsJsonObject("gogoloco");
        Assertions.assertEquals("sit_floor", gogoObj.getAsJsonObject("current").get("pose").getAsString());
        Assertions.assertTrue(gogoObj.getAsJsonObject("current").get("poseLock").getAsBoolean());
        JsonArray sitPoses = gogoObj.getAsJsonObject("posesByCategory").getAsJsonArray("sit");
        Assertions.assertTrue(sitPoses.size() >= 6);

        String block = FbxModelCatalogReader.buildPromptContextBlock(cat, overrides, gogo);
        Assertions.assertTrue(block.contains("Active FBX Model: DemoAvatar"));
        Assertions.assertTrue(block.contains("Current Outfit Set: Outfit Sets/Streetwear"));
        Assertions.assertTrue(block.contains("Outfit Sets/Cyber Neon"));
        Assertions.assertTrue(block.contains("Body/Wings=ON"));
        Assertions.assertTrue(block.contains("Accessories/Mask=OFF"));
        Assertions.assertTrue(block.contains("Body/Fangs=0.20"));
        Assertions.assertTrue(block.contains("Expressions/Smile=ON"));
        Assertions.assertTrue(block.contains("pose=sit_floor"));
        Assertions.assertTrue(block.contains("heightOffset=-0.25"));
        Assertions.assertTrue(block.contains("poseLock=true"));
        Assertions.assertTrue(block.contains("autoStand=false"));

        String promptIt = CompanionAvatarBrainExecutor.buildLiveSystemPrompt("Kaira", "assistant", "Witty", block, true);
        Assertions.assertTrue(promptIt.contains("mc_companion_apply_outfit_set"));
        Assertions.assertTrue(promptIt.contains("mc_companion_set_gogoloco"));
        Assertions.assertTrue(promptIt.contains("DemoAvatar"));

        String promptEn = CompanionAvatarBrainExecutor.buildLiveSystemPrompt("Kaira", "assistant", "Witty", block, false);
        Assertions.assertTrue(promptEn.contains("AUTONOMOUS 3D AVATAR & GOGOLOCO CONTROL"));
        Assertions.assertTrue(promptEn.contains("DemoAvatar"));
    }

    @Test
    void parsesAllRequiredItalianAndEnglishAvatarAndGoGoLocoCommands() {
        assertAvatarAction("metti la tuta in latex", AvatarActionKind.SET_TOGGLE, 1.0f, "it");
        assertAvatarAction("togli la maschera", AvatarActionKind.SET_TOGGLE, 0.0f, "it");
        assertAvatarAction("cambia outfit in Punk", AvatarActionKind.APPLY_OUTFIT_SET, 1.0f, "it");
        assertAvatarAction("attiva le ali", AvatarActionKind.SET_TOGGLE, 1.0f, "it");
        assertAvatarAction("metti il glow blu", AvatarActionKind.SET_TOGGLE, 1.0f, "it");
        assertAvatarAction("sorridi", AvatarActionKind.SET_EXPRESSION, 1.0f, "it");
        assertAvatarAction("resetta l'outfit", AvatarActionKind.RESET_OUTFIT, null, "it");
        assertAvatarAction("che outfit hai?", AvatarActionKind.LIST_OPTIONS, null, "it");

        ParsedAvatarAction sit = CompanionAvatarBrainExecutor.parseAvatarAction("siediti sul pavimento");
        Assertions.assertEquals(AvatarActionKind.SET_GOGOLOCO, sit.kind());
        Assertions.assertEquals("sit_floor", sit.pose());

        ParsedAvatarAction pose = CompanionAvatarBrainExecutor.parseAvatarAction("fai una posa");
        Assertions.assertEquals(AvatarActionKind.SET_GOGOLOCO, pose.kind());
        Assertions.assertEquals("stand_hip", pose.pose());

        ParsedAvatarAction lowerH = CompanionAvatarBrainExecutor.parseAvatarAction("abbassa l'altezza");
        Assertions.assertEquals(AvatarActionKind.SET_GOGOLOCO, lowerH.kind());
        Assertions.assertNotNull(lowerH.heightDelta());
        Assertions.assertTrue(lowerH.heightDelta() < 0.0f);

        ParsedAvatarAction lock = CompanionAvatarBrainExecutor.parseAvatarAction("blocca la posa");
        Assertions.assertEquals(AvatarActionKind.SET_GOGOLOCO, lock.kind());
        Assertions.assertEquals(Boolean.TRUE, lock.poseLock());

        ParsedAvatarAction unlock = CompanionAvatarBrainExecutor.parseAvatarAction("unlock pose");
        Assertions.assertEquals(AvatarActionKind.SET_GOGOLOCO, unlock.kind());
        Assertions.assertEquals(Boolean.FALSE, unlock.poseLock());

        // English equivalents
        assertAvatarAction("switch outfit to Cyber Neon", AvatarActionKind.APPLY_OUTFIT_SET, 1.0f, "en");
        assertAvatarAction("take off the mask", AvatarActionKind.SET_TOGGLE, 0.0f, "en");
        assertAvatarAction("enable wings", AvatarActionKind.SET_TOGGLE, 1.0f, "en");
        assertAvatarAction("smile", AvatarActionKind.SET_EXPRESSION, 1.0f, "en");
        assertAvatarAction("sit on the floor", AvatarActionKind.SET_GOGOLOCO, null, "en");

        // CompanionChatRouter routes avatar intents AND preserves all legacy intents without regression!
        Assertions.assertEquals(Intent.APPLY_OUTFIT_SET, CompanionChatRouter.parseIntent("@kaira cambia outfit in Streetwear").intent());
        Assertions.assertEquals(Intent.SET_OUTFIT, CompanionChatRouter.parseIntent("@kaira togli la maschera").intent());
        Assertions.assertEquals(Intent.SET_EXPRESSION, CompanionChatRouter.parseIntent("@kaira sorridi").intent());
        Assertions.assertEquals(Intent.SET_GOGOLOCO, CompanionChatRouter.parseIntent("@kaira siediti sul pavimento").intent());
        Assertions.assertEquals(Intent.RESET_OUTFIT, CompanionChatRouter.parseIntent("reset outfit").intent());
        Assertions.assertEquals(Intent.LIST_AVATAR_OPTIONS, CompanionChatRouter.parseIntent("what outfits do you have?").intent());

        // Legacy world commands remain 100% intact.
        ParsedIntent follow = CompanionChatRouter.parseIntent("@kaira seguimi");
        Assertions.assertEquals(Intent.FOLLOW, follow.intent());
        Assertions.assertEquals("it", follow.language());
        Assertions.assertEquals(Intent.STAY, CompanionChatRouter.parseIntent("@antigravity fermati qui").intent());
        Assertions.assertEquals(Intent.MINE, CompanionChatRouter.parseIntent("@scout scava 16 ferro").intent());
        Assertions.assertEquals(Intent.STOP, CompanionChatRouter.parseIntent("basta!").intent());
        Assertions.assertEquals(Intent.UNKNOWN, CompanionChatRouter.parseIntent("xyzzy gibberish").intent());
    }

    private static void assertAvatarAction(String input, AvatarActionKind expectedKind, Float expectedVal, String expectedLang) {
        ParsedAvatarAction act = CompanionAvatarBrainExecutor.parseAvatarAction(input);
        Assertions.assertEquals(expectedKind, act.kind(), "Wrong action kind for: " + input);
        Assertions.assertEquals(expectedLang, act.language(), "Wrong language for: " + input);
        if (expectedVal != null) {
            Assertions.assertNotNull(act.value(), "Missing value for: " + input);
            Assertions.assertEquals(expectedVal, act.value(), 1e-4f, "Wrong value for: " + input);
        }
    }
}
