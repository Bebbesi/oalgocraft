package com.oalgocraft.mind;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import com.mojang.brigadier.tree.ArgumentCommandNode;
import com.mojang.brigadier.tree.CommandNode;
import com.oalgocraft.mind.companion.command.CompanionCommands;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.arguments.SerializableArgument;
import net.minecraft.commands.SuggestionBox;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for Division C v3:
 * <ul>
 *   <li>{@link CompanionProfile} persistence of {@code autoEmotes}, {@code autoIdlePose},
 *       {@code idleDelaySec}, and {@code favoriteOutfits} with backward-compatible 11/14/15-arg constructors</li>
 *   <li>{@link CompanionManager#resolveSmartDefaultFbxModel} smart auto-selection &amp; explicit {@code "none"} opt-out</li>
 *   <li>{@link CompanionCommands} MC 26.4 {@code StringArgument} + {@code SuggestionBox.fromFullTree} verification
 *       and pure-Java parsers for {@code /mind emote}, {@code /mind autoemote}, {@code /mind favoutfit}, {@code /mind radial}</li>
 *   <li>100% key and format-placeholder parity between {@code en_us.json} and {@code it_it.json}</li>
 * </ul>
 */
class CompanionUxCommandsV3Test {

    @Test
    void companionProfileAutoEmotesIdleAndFavoriteOutfitsRoundTrip() {
        // Backward-compatible 11-arg, 14-arg, and 15-arg constructors default v3 fields cleanly.
        CompanionProfile p11 = new CompanionProfile(
                "id11", "Kaira", "assistant", "kaira", true, "Helpful", "hybrid", true, true, "", "");
        Assertions.assertTrue(p11.autoEmotes());
        Assertions.assertTrue(p11.autoIdlePose());
        Assertions.assertEquals(20, p11.idleDelaySec());
        Assertions.assertTrue(p11.favoriteOutfits().isEmpty());

        CompanionProfile p14 = new CompanionProfile(
                "id14", "Kaira", "assistant", "kaira", true, "Helpful", "hybrid", true, true, "", "",
                "DemoAvatar", "sit_crossed", "{\"Outfit/Top\":1.0}");
        Assertions.assertTrue(p14.autoEmotes());
        Assertions.assertTrue(p14.autoIdlePose());
        Assertions.assertEquals(20, p14.idleDelaySec());
        Assertions.assertTrue(p14.favoriteOutfits().isEmpty());

        CompanionProfile p15 = new CompanionProfile(
                "id15", "Kaira", "assistant", "kaira", true, "Helpful", "hybrid", true, true, "", "",
                "DemoAvatar", "sit_crossed", "{\"Outfit/Top\":1.0}", CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON);
        Assertions.assertTrue(p15.autoEmotes());
        Assertions.assertTrue(p15.autoIdlePose());
        Assertions.assertEquals(20, p15.idleDelaySec());
        Assertions.assertTrue(p15.favoriteOutfits().isEmpty());

        // Idle delay clamping [5, 600].
        Assertions.assertEquals(5, CompanionProfile.clampIdleDelaySec(0));
        Assertions.assertEquals(5, CompanionProfile.clampIdleDelaySec(-10));
        Assertions.assertEquals(45, CompanionProfile.clampIdleDelaySec(45));
        Assertions.assertEquals(600, CompanionProfile.clampIdleDelaySec(999));

        // Favorite slot normalization & snapshot building.
        Assertions.assertEquals("party_look", CompanionProfile.normalizeFavoriteSlot("  Party Look! "));
        Assertions.assertEquals("combat-1", CompanionProfile.normalizeFavoriteSlot("Combat-1"));
        Assertions.assertEquals("", CompanionProfile.normalizeFavoriteSlot("   "));

        String snap = CompanionProfile.buildFavoriteOutfitSnapshotJson(
                "DemoAvatar",
                "Outfit Sets/Casual",
                Map.of("Outfit/Jacket", 1.0f, "Outfit/Hat", 0.0f),
                "sit_crossed",
                new CompanionProfile.GoGoLocoState(-0.25f, true, false)
        );
        JsonObject snapObj = JsonParser.parseString(snap).getAsJsonObject();
        Assertions.assertEquals("DemoAvatar", snapObj.get("fbxModel").getAsString());
        Assertions.assertEquals("Outfit Sets/Casual", snapObj.get("outfitSet").getAsString());
        Assertions.assertEquals("sit_crossed", snapObj.get("fbxPose").getAsString());
        Assertions.assertEquals(-0.25f, snapObj.get("heightOffset").getAsFloat(), 0.001f);
        Assertions.assertTrue(snapObj.get("poseLock").getAsBoolean());
        Assertions.assertFalse(snapObj.get("autoStand").getAsBoolean());

        // Wither chaining + JSON round-trip.
        CompanionProfile full = p15
                .withAutoEmotes(false)
                .withAutoIdlePose(false)
                .withIdleDelaySec(60)
                .withFavoriteOutfit("party", snap)
                .withFavoriteOutfit("combat", "{\"fbxModel\":\"DemoAvatar\",\"fbxPose\":\"\"}");
        Assertions.assertFalse(full.autoEmotes());
        Assertions.assertFalse(full.autoIdlePose());
        Assertions.assertEquals(60, full.idleDelaySec());
        Assertions.assertEquals(2, full.favoriteOutfits().size());

        JsonObject json = full.toJson();
        CompanionProfile restored = CompanionProfile.fromJson(json);
        Assertions.assertEquals(full, restored);

        // Removing a favorite slot works cleanly.
        CompanionProfile afterRemove = restored.withoutFavoriteOutfit("combat");
        Assertions.assertEquals(1, afterRemove.favoriteOutfits().size());
        Assertions.assertTrue(afterRemove.favoriteOutfits().containsKey("party"));

        // Slot cap enforcement (MAX_FAVORITE_OUTFITS = 16).
        Map<String, String> tooMany = new LinkedHashMap<>();
        for (int i = 0; i < 25; i++) {
            tooMany.put("slot_" + i, "{\"fbxModel\":\"DemoAvatar\"}");
        }
        Map<String, String> normalized = CompanionProfile.normalizeFavoriteOutfits(tooMany);
        Assertions.assertEquals(CompanionProfile.MAX_FAVORITE_OUTFITS, normalized.size());
    }

    @Test
    void smartDefaultFbxModelAutoSelectionRespectsExplicitNoneAndPriority() {
        List<String> available = List.of("AlphaAvatar", "BetaAvatar");

        // Explicit model preserved.
        Assertions.assertEquals("CustomAvatar",
                CompanionManager.resolveSmartDefaultFbxModel("CustomAvatar", "ConfigAvatar", available));

        // Explicit "none" / aliases NEVER overridden by config or available models!
        Assertions.assertEquals("none",
                CompanionManager.resolveSmartDefaultFbxModel("none", "ConfigAvatar", available));
        Assertions.assertEquals("none",
                CompanionManager.resolveSmartDefaultFbxModel("off", "ConfigAvatar", available));
        Assertions.assertEquals("none",
                CompanionManager.resolveSmartDefaultFbxModel("vanilla", "ConfigAvatar", available));
        Assertions.assertEquals("none",
                CompanionManager.resolveSmartDefaultFbxModel("png", "ConfigAvatar", available));

        // Blank requested -> config default wins over auto-discovered list.
        Assertions.assertEquals("ConfigAvatar",
                CompanionManager.resolveSmartDefaultFbxModel("", "ConfigAvatar", available));

        // Blank requested + config="none" -> stays "none".
        Assertions.assertEquals("none",
                CompanionManager.resolveSmartDefaultFbxModel("", "none", available));

        // Blank requested + blank config -> auto-selects first available model.
        Assertions.assertEquals("AlphaAvatar",
                CompanionManager.resolveSmartDefaultFbxModel("", "", available));

        // Blank requested + blank config + no available models -> "" (graceful PNG fallback).
        Assertions.assertEquals("",
                CompanionManager.resolveSmartDefaultFbxModel("", "", List.of()));
    }

    @Test
    void v3CommandArgumentParsersHandleAllValidAndInvalidForms() {
        // /mind emote
        CompanionCommands.EmoteCommandArgs em1 = CompanionCommands.parseEmoteCommandArgs("Heart Eyes").orElseThrow();
        Assertions.assertFalse(em1.clear());
        Assertions.assertEquals("Heart Eyes", em1.expressionQuery());

        CompanionCommands.EmoteCommandArgs em2 = CompanionCommands.parseEmoteCommandArgs("\"Soft Smile\"").orElseThrow();
        Assertions.assertFalse(em2.clear());
        Assertions.assertEquals("Soft Smile", em2.expressionQuery());

        Assertions.assertTrue(CompanionCommands.parseEmoteCommandArgs("clear").orElseThrow().clear());
        Assertions.assertTrue(CompanionCommands.parseEmoteCommandArgs("none").orElseThrow().clear());
        Assertions.assertTrue(CompanionCommands.parseEmoteCommandArgs("neutral").orElseThrow().clear());
        Assertions.assertTrue(CompanionCommands.parseEmoteCommandArgs("   ").isEmpty());

        // /mind autoemote
        CompanionCommands.AutoEmoteCommandArgs aeStatus =
                CompanionCommands.parseAutoEmoteCommandArgs("status", null).orElseThrow();
        Assertions.assertTrue(aeStatus.status());

        CompanionCommands.AutoEmoteCommandArgs aeBoth =
                CompanionCommands.parseAutoEmoteCommandArgs("on", "idleOff").orElseThrow();
        Assertions.assertFalse(aeBoth.status());
        Assertions.assertEquals(Boolean.TRUE, aeBoth.autoEmotes());
        Assertions.assertEquals(Boolean.FALSE, aeBoth.autoIdlePose());

        CompanionCommands.AutoEmoteCommandArgs aeSingle =
                CompanionCommands.parseAutoEmoteCommandArgs("off", null).orElseThrow();
        Assertions.assertEquals(Boolean.FALSE, aeSingle.autoEmotes());
        Assertions.assertNull(aeSingle.autoIdlePose());

        CompanionCommands.AutoEmoteCommandArgs aeIdleOnly =
                CompanionCommands.parseAutoEmoteCommandArgs("keep", "idleOn").orElseThrow();
        Assertions.assertNull(aeIdleOnly.autoEmotes());
        Assertions.assertEquals(Boolean.TRUE, aeIdleOnly.autoIdlePose());

        Assertions.assertTrue(CompanionCommands.parseAutoEmoteCommandArgs("maybe", null).isEmpty());
        Assertions.assertTrue(CompanionCommands.parseAutoEmoteCommandArgs("on", "bogus").isEmpty());

        // /mind favoutfit
        CompanionCommands.FavOutfitCommandArgs favSaveDef =
                CompanionCommands.parseFavOutfitCommandArgs("save", null).orElseThrow();
        Assertions.assertEquals("save", favSaveDef.action());
        Assertions.assertEquals("default", favSaveDef.slot());

        CompanionCommands.FavOutfitCommandArgs favApply =
                CompanionCommands.parseFavOutfitCommandArgs("apply", "Combat_1").orElseThrow();
        Assertions.assertEquals("apply", favApply.action());
        Assertions.assertEquals("combat_1", favApply.slot());

        CompanionCommands.FavOutfitCommandArgs favList =
                CompanionCommands.parseFavOutfitCommandArgs("list", null).orElseThrow();
        Assertions.assertEquals("list", favList.action());

        CompanionCommands.FavOutfitCommandArgs favDel =
                CompanionCommands.parseFavOutfitCommandArgs("delete", "party").orElseThrow();
        Assertions.assertEquals("delete", favDel.action());
        Assertions.assertEquals("party", favDel.slot());

        Assertions.assertTrue(CompanionCommands.parseFavOutfitCommandArgs("unknown", "default").isEmpty());
        Assertions.assertTrue(CompanionCommands.parseFavOutfitCommandArgs("save", "!!!").isEmpty());
    }

    @SuppressWarnings("unchecked")
    @Test
    void v3CommandsPassMc264SuggestionBoxFromFullTreeAndSerializableArguments() throws Exception {
        Method buildRoot = CompanionCommands.class.getDeclaredMethod("buildRoot", String.class);
        buildRoot.setAccessible(true);
        LiteralArgumentBuilder<CommandSourceStack> mindRoot =
                (LiteralArgumentBuilder<CommandSourceStack>) buildRoot.invoke(null, "mind");
        LiteralArgumentBuilder<CommandSourceStack> aiRoot =
                (LiteralArgumentBuilder<CommandSourceStack>) buildRoot.invoke(null, "ai");

        CommandDispatcher<CommandSourceStack> dispatcher = new CommandDispatcher<>();
        dispatcher.register(mindRoot);
        dispatcher.register(aiRoot);

        // Verify all 4 new v3 command subtrees exist on both /mind and /ai.
        for (String root : List.of("mind", "ai")) {
            CommandNode<CommandSourceStack> rootNode = dispatcher.getRoot().getChild(root);
            Assertions.assertNotNull(rootNode, "Missing root /" + root);
            Assertions.assertNotNull(rootNode.getChild("emote"), "Missing /" + root + " emote");
            Assertions.assertNotNull(rootNode.getChild("autoemote"), "Missing /" + root + " autoemote");
            Assertions.assertNotNull(rootNode.getChild("favoutfit"), "Missing /" + root + " favoutfit");
            Assertions.assertNotNull(rootNode.getChild("radial"), "Missing /" + root + " radial");
        }

        int[] argNodes = {0};
        assertSerializableRecursive(dispatcher.getRoot(), argNodes);
        Assertions.assertTrue(argNodes[0] >= 54, "Expected >= 54 argument nodes on /mind + /ai, got " + argNodes[0]);

        // Exercise MC 26.4 SuggestionBox.fromFullTree (validates SerializableArgument + PermissionProviderCheck).
        SuggestionBox box = SuggestionBox.fromFullTree(dispatcher);
        Assertions.assertNotNull(box);
    }

    @Test
    void langFilesHave100PercentKeyAndPlaceholderParity() throws Exception {
        JsonObject en = loadLangJson("assets/oalgomind/lang/en_us.json");
        JsonObject it = loadLangJson("assets/oalgomind/lang/it_it.json");

        Set<String> enKeys = en.keySet();
        Set<String> itKeys = it.keySet();
        Assertions.assertEquals(enKeys, itKeys, "en_us.json and it_it.json must have 100% identical keys");
        Assertions.assertTrue(enKeys.size() >= 100, "Expected >= 100 lang keys in v3, got " + enKeys.size());

        // Verify format placeholder counts match for every key.
        Pattern placeholder = Pattern.compile("%(?:\\d+\\$)?[sdfox]");
        for (String key : enKeys) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            Assertions.assertFalse(enVal.isBlank(), "Blank en_us value for " + key);
            Assertions.assertFalse(itVal.isBlank(), "Blank it_it value for " + key);
            Assertions.assertEquals(
                    countMatches(placeholder, enVal),
                    countMatches(placeholder, itVal),
                    "Placeholder count mismatch for lang key: " + key
            );
        }
    }

    private static JsonObject loadLangJson(String resourcePath) throws Exception {
        try (InputStream is = CompanionUxCommandsV3Test.class.getClassLoader().getResourceAsStream(resourcePath)) {
            Assertions.assertNotNull(is, "Missing lang resource: " + resourcePath);
            JsonElement el = JsonParser.parseReader(new InputStreamReader(is, StandardCharsets.UTF_8));
            Assertions.assertTrue(el.isJsonObject(), "Expected JSON object in " + resourcePath);
            return el.getAsJsonObject();
        }
    }

    private static int countMatches(Pattern p, String text) {
        Matcher m = p.matcher(text);
        int count = 0;
        while (m.find()) {
            count++;
        }
        return count;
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
}
