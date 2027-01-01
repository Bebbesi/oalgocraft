package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import com.mojang.brigadier.tree.ArgumentCommandNode;
import com.mojang.brigadier.tree.CommandNode;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.bridge.CommandRegistry;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.command.CompanionCommands;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.voice.CompanionVoiceProsody;
import com.oalgocraft.mind.companion.voice.PcmWavCodec;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.SuggestionBox;
import net.minecraft.commands.arguments.SerializableArgument;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java &amp; MC 26.4 command-tree unit tests for v4 Voice Profile, Emotion Prosody,
 * {@code /mind voice} commands, {@code companion.voice_profile}/{@code companion.voice_test} RPCs,
 * and 100% {@code en_us}/{@code it_it} i18n parity.
 */
class CompanionVoiceProfileUxV4Test {

    @Test
    void voiceProfileDefaultsClampingAndBackwardCompatibility() {
        CompanionProfile.VoiceProfile def = CompanionProfile.VoiceProfile.DEFAULT;
        Assertions.assertEquals("", def.voiceId());
        Assertions.assertEquals("it", def.voiceLang());
        Assertions.assertEquals(1.0f, def.voiceSpeed(), 0.0001f);
        Assertions.assertEquals(0.0f, def.voicePitch(), 0.0001f);
        Assertions.assertEquals(1.0f, def.voiceVolume(), 0.0001f);
        Assertions.assertEquals("natural", def.voiceStyle());
        Assertions.assertTrue(def.bargeInEnabled());

        // Extreme & NaN clamping
        CompanionProfile.VoiceProfile clampedHigh = new CompanionProfile.VoiceProfile(
                "it-IT-ElsaNeural", "EN-US", 9.5f, 42.0f, 8.0f, "Cheerful!", false
        );
        Assertions.assertEquals("it-IT-ElsaNeural", clampedHigh.voiceId());
        Assertions.assertEquals("en-us", clampedHigh.voiceLang());
        Assertions.assertEquals(CompanionProfile.MAX_VOICE_SPEED, clampedHigh.voiceSpeed(), 0.0001f);
        Assertions.assertEquals(CompanionProfile.MAX_VOICE_PITCH, clampedHigh.voicePitch(), 0.0001f);
        Assertions.assertEquals(CompanionProfile.MAX_VOICE_VOLUME, clampedHigh.voiceVolume(), 0.0001f);
        Assertions.assertEquals("cheerful", clampedHigh.voiceStyle());
        Assertions.assertFalse(clampedHigh.bargeInEnabled());

        CompanionProfile.VoiceProfile clampedLow = new CompanionProfile.VoiceProfile(
                null, "   ", 0.01f, -99.0f, -2.0f, "", true
        );
        Assertions.assertEquals("", clampedLow.voiceId());
        Assertions.assertEquals("it", clampedLow.voiceLang());
        Assertions.assertEquals(CompanionProfile.MIN_VOICE_SPEED, clampedLow.voiceSpeed(), 0.0001f);
        Assertions.assertEquals(CompanionProfile.MIN_VOICE_PITCH, clampedLow.voicePitch(), 0.0001f);
        Assertions.assertEquals(CompanionProfile.MIN_VOICE_VOLUME, clampedLow.voiceVolume(), 0.0001f);
        Assertions.assertEquals("natural", clampedLow.voiceStyle());

        CompanionProfile.VoiceProfile nanProfile = new CompanionProfile.VoiceProfile(
                "test", "it", Float.NaN, Float.POSITIVE_INFINITY, Float.NEGATIVE_INFINITY, "natural", true
        );
        Assertions.assertEquals(1.0f, nanProfile.voiceSpeed(), 0.0001f);
        Assertions.assertEquals(0.0f, nanProfile.voicePitch(), 0.0001f);
        Assertions.assertEquals(1.0f, nanProfile.voiceVolume(), 0.0001f);

        // JSON round-trip (both camelCase and snake_case)
        String json = clampedHigh.toJsonString();
        CompanionProfile.VoiceProfile reparsed = CompanionProfile.VoiceProfile.parse(json);
        Assertions.assertEquals(clampedHigh, reparsed);

        JsonObject snake = JsonParser.parseString(
                "{\"voice_id\":\"piper_it\",\"voice_lang\":\"it\",\"voice_speed\":1.25,\"voice_pitch\":-2.5,\"voice_volume\":1.4,\"voice_style\":\"gentle\",\"barge_in_enabled\":false}"
        ).getAsJsonObject();
        CompanionProfile.VoiceProfile fromSnake = CompanionProfile.VoiceProfile.fromJson(snake);
        Assertions.assertEquals("piper_it", fromSnake.voiceId());
        Assertions.assertEquals("it", fromSnake.voiceLang());
        Assertions.assertEquals(1.25f, fromSnake.voiceSpeed(), 0.001f);
        Assertions.assertEquals(-2.5f, fromSnake.voicePitch(), 0.001f);
        Assertions.assertEquals(1.4f, fromSnake.voiceVolume(), 0.001f);
        Assertions.assertEquals("gentle", fromSnake.voiceStyle());
        Assertions.assertFalse(fromSnake.bargeInEnabled());

        // Backward-compatible constructors (11-arg, 14-arg, 15-arg, 19-arg) all default VoiceProfile
        CompanionProfile p11 = new CompanionProfile(
                "kaira", "Kaira", "assistant", "kaira", true, "Helpful", "hybrid", true, true, "", ""
        );
        Assertions.assertEquals(CompanionProfile.VoiceProfile.DEFAULT, p11.voiceProfile());

        CompanionProfile p19 = new CompanionProfile(
                "kaira", "Kaira", "assistant", "kaira", true, "Helpful", "hybrid", true, true,
                "", "", "", "", "{}", CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON,
                true, true, 20, Map.of()
        );
        Assertions.assertEquals(CompanionProfile.VoiceProfile.DEFAULT, p19.voiceProfile());

        CompanionProfile custom = p19.withVoiceProfile(fromSnake);
        CompanionProfile roundTrip = CompanionProfile.fromJson(custom.toJson());
        Assertions.assertEquals(fromSnake, roundTrip.voiceProfile());
    }

    @Test
    void emotionProsodyMappingAndTestWaveformEnvelope() {
        for (String emotion : List.of("happy", "excited", "angry", "sad", "surprised", "whisper", "neutral")) {
            CompanionVoiceProsody.ProsodyHints hints = CompanionVoiceProsody.hintsForEmotion(emotion);
            Assertions.assertEquals(emotion, hints.emotion());
            Assertions.assertTrue(hints.speedMultiplier() > 0.5f && hints.speedMultiplier() < 1.5f);
            Assertions.assertFalse(hints.styleHint().isBlank());
        }

        // Alias normalization
        Assertions.assertEquals("happy", CompanionVoiceProsody.normalizeEmotion("Smile"));
        Assertions.assertEquals("angry", CompanionVoiceProsody.normalizeEmotion("furious"));
        Assertions.assertEquals("whisper", CompanionVoiceProsody.normalizeEmotion("quiet"));
        Assertions.assertEquals("neutral", CompanionVoiceProsody.normalizeEmotion("unknown_mood"));

        // Apply to profile preserves clamps
        CompanionProfile.VoiceProfile fastHigh = new CompanionProfile.VoiceProfile(
                "demo", "it", 1.9f, 5.0f, 1.9f, "natural", true
        );
        CompanionVoiceProsody.ResolvedProsody excited = CompanionVoiceProsody.applyToProfile(fastHigh, "excited");
        Assertions.assertEquals(CompanionProfile.MAX_VOICE_SPEED, excited.effectiveSpeed(), 0.001f);
        Assertions.assertEquals(CompanionProfile.MAX_VOICE_PITCH, excited.effectivePitch(), 0.001f);
        Assertions.assertEquals(CompanionProfile.MAX_VOICE_VOLUME, excited.effectiveVolume(), 0.001f);
        Assertions.assertEquals("excited", excited.effectiveStyle());

        // Generated test clip: valid 24 kHz WAV with two peaks separated by 400 ms clean silence
        byte[] wav = CompanionVoiceProsody.generateTestSpeechWav(CompanionProfile.VoiceProfile.DEFAULT, "happy");
        Assertions.assertTrue(PcmWavCodec.isWavHeader(wav));
        PcmWavCodec.WavData decoded = PcmWavCodec.parseWav(wav);
        Assertions.assertEquals(CompanionVoiceProsody.TEST_CLIP_SAMPLE_RATE, decoded.sampleRate());
        short[] samples = decoded.monoSamples();
        Assertions.assertTrue(samples.length > CompanionVoiceProsody.TEST_CLIP_SAMPLE_RATE);

        // Zero clipped samples
        int clipped = 0;
        for (short s : samples) {
            if (s == Short.MAX_VALUE || s == Short.MIN_VALUE) {
                clipped++;
            }
        }
        Assertions.assertEquals(0, clipped, "Test WAV must have 0 clipped samples");

        // Verify syllable 1 loud, middle pause silent, syllable 2 loud
        int sr = decoded.sampleRate();
        double rmsSyl1 = PcmWavCodec.computeRms(samples, (int) (sr * 0.12), (int) (sr * 0.15));
        double rmsPause = PcmWavCodec.computeRms(samples, (int) (sr * 0.45), (int) (sr * 0.20));
        double rmsSyl2 = PcmWavCodec.computeRms(samples, samples.length - (int) (sr * 0.25), (int) (sr * 0.15));
        Assertions.assertTrue(rmsSyl1 > 3000.0, "Syllable 1 RMS should be strong: " + rmsSyl1);
        Assertions.assertTrue(rmsPause < 10.0, "Mid-clip 400ms pause RMS should be silent: " + rmsPause);
        Assertions.assertTrue(rmsSyl2 > 3000.0, "Syllable 2 RMS should be strong: " + rmsSyl2);
    }

    @Test
    void voiceCommandFieldParserValidatesAndClamps() {
        CompanionProfile.VoiceProfile base = CompanionProfile.VoiceProfile.DEFAULT;

        Optional<CompanionProfile.VoiceProfile> lang = CompanionCommands.parseVoiceProfileFieldUpdate(base, "lang", "en");
        Assertions.assertTrue(lang.isPresent());
        Assertions.assertEquals("en", lang.get().voiceLang());

        Optional<CompanionProfile.VoiceProfile> speed = CompanionCommands.parseVoiceProfileFieldUpdate(base, "speed", "1.45");
        Assertions.assertTrue(speed.isPresent());
        Assertions.assertEquals(1.45f, speed.get().voiceSpeed(), 0.001f);

        Optional<CompanionProfile.VoiceProfile> pitch = CompanionCommands.parseVoiceProfileFieldUpdate(base, "pitch", "-3.5");
        Assertions.assertTrue(pitch.isPresent());
        Assertions.assertEquals(-3.5f, pitch.get().voicePitch(), 0.001f);

        Optional<CompanionProfile.VoiceProfile> volume = CompanionCommands.parseVoiceProfileFieldUpdate(base, "volume", "1.6");
        Assertions.assertTrue(volume.isPresent());
        Assertions.assertEquals(1.6f, volume.get().voiceVolume(), 0.001f);

        Optional<CompanionProfile.VoiceProfile> style = CompanionCommands.parseVoiceProfileFieldUpdate(base, "style", "cheerful");
        Assertions.assertTrue(style.isPresent());
        Assertions.assertEquals("cheerful", style.get().voiceStyle());

        Optional<CompanionProfile.VoiceProfile> id = CompanionCommands.parseVoiceProfileFieldUpdate(base, "id", "it-IT-ElsaNeural");
        Assertions.assertTrue(id.isPresent());
        Assertions.assertEquals("it-IT-ElsaNeural", id.get().voiceId());

        Optional<CompanionProfile.VoiceProfile> idClear = CompanionCommands.parseVoiceProfileFieldUpdate(id.get(), "id", "auto");
        Assertions.assertTrue(idClear.isPresent());
        Assertions.assertEquals("", idClear.get().voiceId());

        Optional<CompanionProfile.VoiceProfile> bargeOff = CompanionCommands.parseVoiceProfileFieldUpdate(base, "bargein", "off");
        Assertions.assertTrue(bargeOff.isPresent());
        Assertions.assertFalse(bargeOff.get().bargeInEnabled());

        // Invalid inputs rejected cleanly
        Assertions.assertTrue(CompanionCommands.parseVoiceProfileFieldUpdate(base, "speed", "not_a_number").isEmpty());
        Assertions.assertTrue(CompanionCommands.parseVoiceProfileFieldUpdate(base, "pitch", "NaN").isEmpty());
        Assertions.assertTrue(CompanionCommands.parseVoiceProfileFieldUpdate(base, "bargein", "maybe").isEmpty());
        Assertions.assertTrue(CompanionCommands.parseVoiceProfileFieldUpdate(base, "unknown", "1").isEmpty());
    }

    @SuppressWarnings("unchecked")
    @Test
    void v4VoiceCommandsPassMc264SuggestionBoxFromFullTree() throws Exception {
        Method buildRoot = CompanionCommands.class.getDeclaredMethod("buildRoot", String.class);
        buildRoot.setAccessible(true);
        LiteralArgumentBuilder<CommandSourceStack> mindRoot =
                (LiteralArgumentBuilder<CommandSourceStack>) buildRoot.invoke(null, "mind");
        LiteralArgumentBuilder<CommandSourceStack> aiRoot =
                (LiteralArgumentBuilder<CommandSourceStack>) buildRoot.invoke(null, "ai");

        CommandDispatcher<CommandSourceStack> dispatcher = new CommandDispatcher<>();
        dispatcher.register(mindRoot);
        dispatcher.register(aiRoot);

        for (String root : List.of("mind", "ai")) {
            CommandNode<CommandSourceStack> voiceNode = dispatcher.getRoot().getChild(root).getChild("voice");
            Assertions.assertNotNull(voiceNode, "Missing /" + root + " voice");
            // Global subcommands preserved
            Assertions.assertNotNull(voiceNode.getChild("status"));
            Assertions.assertNotNull(voiceNode.getChild("listen"));
            Assertions.assertNotNull(voiceNode.getChild("mute"));
            Assertions.assertNotNull(voiceNode.getChild("unmute"));
            Assertions.assertNotNull(voiceNode.getChild("stop"));

            // Per-companion <name> subcommands
            CommandNode<CommandSourceStack> nameNode = voiceNode.getChild("name");
            Assertions.assertNotNull(nameNode, "Missing /" + root + " voice <name>");
            for (String sub : List.of("status", "test", "stop", "lang", "speed", "pitch", "volume", "style", "id", "bargein")) {
                Assertions.assertNotNull(nameNode.getChild(sub), "Missing /" + root + " voice <name> " + sub);
            }
        }

        int[] argNodes = {0};
        assertSerializableRecursive(dispatcher.getRoot(), argNodes);
        Assertions.assertTrue(argNodes[0] >= 70, "Expected >= 70 argument nodes across /mind + /ai, got " + argNodes[0]);

        SuggestionBox box = SuggestionBox.fromFullTree(dispatcher);
        Assertions.assertNotNull(box);
    }

    @Test
    void newVoiceRpcsRegisteredAndDescribed() {
        Assertions.assertEquals(62, CompanionRpcHandler.ALL_METHODS.size());
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.voice_profile"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.voice_test"));
        Assertions.assertFalse(CompanionRpcHandler.requiresOp("companion.voice_profile"));
        Assertions.assertFalse(CompanionRpcHandler.requiresOp("companion.voice_test"));

        CommandRegistry registry = new CommandRegistry(MindContext.get());
        Assertions.assertTrue(registry.getDescriptor("companion.voice_profile").isPresent());
        Assertions.assertTrue(registry.getDescriptor("companion.voice_test").isPresent());
    }

    @Test
    void langFilesHave100PercentKeyAndPlaceholderParityIncludingV4VoiceKeys() throws Exception {
        JsonObject en = loadLangJson("assets/oalgomind/lang/en_us.json");
        JsonObject it = loadLangJson("assets/oalgomind/lang/it_it.json");

        Set<String> enKeys = en.keySet();
        Set<String> itKeys = it.keySet();
        Assertions.assertEquals(enKeys, itKeys, "en_us.json and it_it.json must have 100% identical keys");

        for (String required : List.of(
                "gui.oalgomind.hub.btn.voice_test",
                "gui.oalgomind.hub.btn.bargein_on",
                "gui.oalgomind.hub.btn.bargein_off",
                "gui.oalgomind.hub.btn.voice_stop",
                "msg.oalgomind.cmd.voice.status",
                "msg.oalgomind.cmd.voice.updated",
                "msg.oalgomind.cmd.voice.test_played",
                "msg.oalgomind.cmd.voice.test_unavailable",
                "msg.oalgomind.cmd.voice.stopped"
        )) {
            Assertions.assertTrue(enKeys.contains(required), "Missing v4 lang key: " + required);
        }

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

    private static void assertSerializableRecursive(CommandNode<CommandSourceStack> node, int[] argCount) {
        for (CommandNode<CommandSourceStack> child : node.getChildren()) {
            if (child instanceof ArgumentCommandNode<?, ?> argNode) {
                argCount[0]++;
                Assertions.assertNotNull(
                        SerializableArgument.castOrThrow(argNode.getType()),
                        "MC 26.4 SerializableArgument.castOrThrow failed on '" + argNode.getName() + "': "
                                + argNode.getType().getClass().getName()
                );
            }
            assertSerializableRecursive(child, argCount);
        }
    }

    private static JsonObject loadLangJson(String resourcePath) throws Exception {
        try (InputStream in = CompanionVoiceProfileUxV4Test.class.getClassLoader().getResourceAsStream(resourcePath)) {
            Assertions.assertNotNull(in, "Missing lang resource: " + resourcePath);
            try (InputStreamReader reader = new InputStreamReader(in, StandardCharsets.UTF_8)) {
                return JsonParser.parseReader(reader).getAsJsonObject();
            }
        }
    }

    private static int countMatches(Pattern pattern, String text) {
        Matcher m = pattern.matcher(text);
        int count = 0;
        while (m.find()) {
            count++;
        }
        return count;
    }
}
