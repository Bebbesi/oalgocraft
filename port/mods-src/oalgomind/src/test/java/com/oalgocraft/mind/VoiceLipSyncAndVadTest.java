package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import com.oalgocraft.mind.companion.voice.PcmWavCodec;
import com.oalgocraft.mind.companion.voice.VoiceUtteranceBuffer;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for Voice v2 Adaptive VAD (160 ms pre-roll, noise-floor EMA,
 * hysteresis, instant barge-in), mastered playback + live 50 ms amplitude envelope tracking,
 * and real-time audio-driven FBX lip-sync with synthetic fallback.
 */
class VoiceLipSyncAndVadTest {

    @BeforeEach
    void setUp() {
        CompanionVoiceManager.getInstance().resetForTests();
        FbxCompanionBridge.resetForTest();
    }

    @Test
    void volumeCategoryIdFitsSimpleVoiceChat16CharWireLimit() {
        String id = CompanionVoiceManager.VOLUME_CATEGORY_ID;
        Assertions.assertNotNull(id);
        Assertions.assertTrue(id.length() >= 1 && id.length() <= 16,
                "Simple Voice Chat PlayerSoundPacket.toBytes caps category at 16 chars, got: " + id);
        Assertions.assertTrue(id.matches("[a-z0-9_]{1,16}"),
                "Simple Voice Chat VolumeCategory ID must match [a-z0-9_]{1,16}, got: " + id);
    }

    @AfterEach
    void tearDown() {
        CompanionVoiceManager.getInstance().resetForTests();
        FbxCompanionBridge.resetForTest();
    }

    private static short[] sineWave(int sampleRate, int durationMs, double freqHz, double amplitude) {
        int count = (sampleRate * durationMs) / 1000;
        short[] samples = new short[count];
        for (int i = 0; i < count; i++) {
            double angle = 2.0 * Math.PI * freqHz * i / sampleRate;
            samples[i] = (short) Math.round(Math.sin(angle) * amplitude);
        }
        return samples;
    }

    private static final class RecordingSink implements CompanionVoiceManager.VoicePlaybackSink {
        final Map<UUID, short[]> lastPcm = new ConcurrentHashMap<>();
        final Map<UUID, Runnable> finishCallbacks = new ConcurrentHashMap<>();
        final List<UUID> stoppedCompanions = new CopyOnWriteArrayList<>();
        final AtomicInteger stopCalls = new AtomicInteger();

        @Override
        public boolean isAvailable() {
            return true;
        }

        @Override
        public boolean playPcm48k(UUID companionId, short[] pcm48k, String label, Runnable onStart, Runnable onFinish) {
            lastPcm.put(companionId, pcm48k.clone());
            finishCallbacks.put(companionId, onFinish);
            if (onStart != null) {
                onStart.run();
            }
            return true;
        }

        @Override
        public void stopCompanion(UUID companionId) {
            stopCalls.incrementAndGet();
            stoppedCompanions.add(companionId);
            finishCallbacks.remove(companionId);
        }

        @Override
        public void stopAll() {
            finishCallbacks.clear();
        }

        void finish(UUID companionId) {
            Runnable cb = finishCallbacks.remove(companionId);
            if (cb != null) {
                cb.run();
            }
        }
    }

    @Test
    void preRollCircularBufferPrepends160msAndPreservesFirstSyllable() {
        VoiceUtteranceBuffer buf = new VoiceUtteranceBuffer();
        UUID speaker = UUID.randomUUID();
        List<UUID> targets = List.of(UUID.randomUUID());

        // 20 ms frames @ 48 kHz = 960 samples.
        // Soft initial consonant (~180 RMS, below 320 base onset threshold).
        short[] softPrefix = sineWave(48_000, 20, 280.0, 255.0);
        short[] loudSpeech = sineWave(48_000, 20, 350.0, 3_000.0);
        short[] silence = new short[960];

        long t = 1_000L;
        // Push 12 frames (240 ms) of soft prefix -> circular ring retains only the newest 8 frames (160 ms).
        for (int i = 0; i < 12; i++) {
            Assertions.assertTrue(buf.pushFrame(speaker, "Alice", softPrefix, false, targets, t).isEmpty());
            t += 20L;
        }
        Assertions.assertEquals(0, buf.activeSpeakerCount());

        // Push 15 frames (300 ms) of loud speech.
        for (int i = 0; i < 15; i++) {
            Assertions.assertTrue(buf.pushFrame(speaker, "Alice", loudSpeech, false, targets, t).isEmpty());
            t += 20L;
        }
        Assertions.assertEquals(1, buf.activeSpeakerCount());

        // Flush immediately via empty frame so we can inspect exact pre-roll + speech duration.
        Optional<VoiceUtteranceBuffer.CompletedUtterance> res =
                buf.pushFrame(speaker, "Alice", new short[0], false, targets, t);
        Assertions.assertTrue(res.isPresent(), "Expected completed utterance");
        VoiceUtteranceBuffer.CompletedUtterance utt = res.get();

        // 8 pre-roll frames (160 ms) + 15 speech frames (300 ms) = 460 ms.
        Assertions.assertEquals(460L, utt.durationMs());

        // Verify the first 160 ms of the emitted 16 kHz WAV contains the soft pre-roll audio (not silence/clipped).
        PcmWavCodec.WavData wav16k = PcmWavCodec.parseWav(utt.wav16k());
        int preRollSamples16k = (16_000 * 160) / 1000;
        double preRollRms = PcmWavCodec.computeRms(wav16k.monoSamples(), 0, preRollSamples16k);
        Assertions.assertTrue(preRollRms > 100.0, "Expected 160 ms pre-roll to be preserved, RMS=" + preRollRms);

        // Short burst (< 250 ms speech) after pre-roll must STILL be rejected.
        UUID shortSpeaker = UUID.randomUUID();
        for (int i = 0; i < 8; i++) {
            buf.pushFrame(shortSpeaker, "Bob", softPrefix, false, targets, t);
            t += 20L;
        }
        for (int i = 0; i < 6; i++) { // 120 ms speech < 250 ms minSpeechMs
            buf.pushFrame(shortSpeaker, "Bob", loudSpeech, false, targets, t);
            t += 20L;
        }
        Assertions.assertTrue(buf.flushPlayer(shortSpeaker, t).isEmpty(),
                "Pre-roll must not bypass minSpeechMs gating");
    }

    @Test
    void adaptiveNoiseFloorAndHysteresisRejectHumAndHoldQuietTail() {
        VoiceUtteranceBuffer buf = new VoiceUtteranceBuffer();
        UUID speaker = UUID.randomUUID();
        List<UUID> targets = List.of(UUID.randomUUID());

        // Steady ambient hum (~260 RMS; amplitude = 260 * sqrt(2) ~= 368).
        short[] ambientHum = sineWave(48_000, 20, 120.0, 368.0);
        // Minor hum bump (~460 RMS; above fixed 320, but below adaptive onset ~624).
        short[] humBump = sineWave(48_000, 20, 120.0, 650.0);
        // Clear speech (~1800 RMS).
        short[] speech = sineWave(48_000, 20, 360.0, 2_550.0);

        long t = 5_000L;
        for (int i = 0; i < 60; i++) {
            Assertions.assertTrue(buf.pushFrame(speaker, "Alice", ambientHum, false, targets, t).isEmpty());
            t += 20L;
        }

        double noiseFloor = buf.getNoiseFloor(speaker);
        double onset = buf.getOnsetThreshold(speaker);
        double release = buf.getReleaseThreshold(speaker);
        Assertions.assertTrue(noiseFloor > 230.0 && noiseFloor < 290.0, "noiseFloor=" + noiseFloor);
        Assertions.assertEquals(Math.max(320.0, noiseFloor * 2.4), onset, 0.01);
        Assertions.assertEquals(Math.max(320.0 * 0.65, noiseFloor * 1.5), release, 0.01);
        Assertions.assertTrue(onset > 550.0 && release < onset, "Expected hysteresis gap: release < onset");

        // Transient hum bump (460 RMS, 100 ms) must NOT trigger speech onset.
        for (int i = 0; i < 5; i++) {
            Assertions.assertTrue(buf.pushFrame(speaker, "Alice", humBump, false, targets, t).isEmpty());
            t += 20L;
        }
        Assertions.assertEquals(0, buf.activeSpeakerCount());

        // Real speech triggers onset.
        for (int i = 0; i < 15; i++) { // 300 ms
            Assertions.assertTrue(buf.pushFrame(speaker, "Alice", speech, false, targets, t).isEmpty());
            t += 20L;
        }
        Assertions.assertEquals(1, buf.activeSpeakerCount());

        // Quiet trailing syllable strictly between releaseThreshold and onsetThreshold keeps utterance active
        // for 800 ms (> 650 ms silenceEndMs) without premature endpointing.
        double curRelease = buf.getReleaseThreshold(speaker);
        double curOnset = buf.getOnsetThreshold(speaker);
        double tailRms = (curRelease + curOnset) * 0.5;
        short[] dynamicQuietTail = sineWave(48_000, 20, 360.0, tailRms * Math.sqrt(2.0));
        Assertions.assertTrue(PcmWavCodec.computeRms(dynamicQuietTail) < curOnset);
        Assertions.assertTrue(PcmWavCodec.computeRms(dynamicQuietTail) >= curRelease);
        for (int i = 0; i < 40; i++) {
            Assertions.assertTrue(buf.pushFrame(speaker, "Alice", dynamicQuietTail, false, targets, t).isEmpty(),
                    "Hysteresis should keep quiet trailing speech active without premature endpointing");
            t += 20L;
        }
        Assertions.assertEquals(1, buf.activeSpeakerCount());

        // Dropping back to ambient hum (below release threshold) endpoints cleanly after 650 ms.
        Optional<VoiceUtteranceBuffer.CompletedUtterance> emitted = Optional.empty();
        for (int i = 0; i < 40; i++) {
            Optional<VoiceUtteranceBuffer.CompletedUtterance> res =
                    buf.pushFrame(speaker, "Alice", ambientHum, false, targets, t);
            if (res.isPresent()) {
                emitted = res;
                break;
            }
            t += 20L;
        }
        Assertions.assertTrue(emitted.isPresent(), "Expected clean endpointing when returning to ambient hum");
        Assertions.assertTrue(emitted.get().durationMs() >= 1_100L);
    }

    @Test
    void instantBargeInInterruptsSpeakingCompanionAndRespectsSettings() {
        CompanionVoiceManager mgr = CompanionVoiceManager.getInstance();
        RecordingSink sink = new RecordingSink();
        mgr.setPlaybackSink(sink);

        UUID compBargeOn = UUID.randomUUID();
        UUID compBargeOff = UUID.randomUUID();
        UUID player = UUID.randomUUID();
        byte[] wav = PcmWavCodec.encodeWavMono16(sineWave(16_000, 300, 440.0, 9_000.0), 16_000);

        mgr.setBargeInPredicate(id -> id.equals(compBargeOn));
        Assertions.assertTrue(mgr.speakWavOrPcm(compBargeOn, wav, "wav", "speaking-A", false).get("ok").getAsBoolean());
        Assertions.assertTrue(mgr.speakWavOrPcm(compBargeOff, wav, "wav", "speaking-B", false).get("ok").getAsBoolean());
        Assertions.assertTrue(mgr.isSpeaking(compBargeOn));
        Assertions.assertTrue(mgr.isSpeaking(compBargeOff));

        // Player starts speaking -> onset fires immediately and stops ONLY compBargeOn.
        short[] loud = sineWave(48_000, 20, 350.0, 3_000.0);
        mgr.getUtteranceBuffer().pushFrame(player, "Player1", loud, false, List.of(compBargeOn, compBargeOff), 2_000L);

        Assertions.assertFalse(mgr.isSpeaking(compBargeOn), "Barge-in enabled companion must stop immediately");
        Assertions.assertTrue(sink.stoppedCompanions.contains(compBargeOn));
        Assertions.assertTrue(mgr.isSpeaking(compBargeOff), "Barge-in disabled companion must continue speaking");
        Assertions.assertFalse(sink.stoppedCompanions.contains(compBargeOff));

        // Muted player must NOT trigger barge-in.
        UUID mutedPlayer = UUID.randomUUID();
        mgr.setMuted(mutedPlayer, true);
        Assertions.assertTrue(mgr.speakWavOrPcm(compBargeOn, wav, "wav", "speaking-A2", false).get("ok").getAsBoolean());
        mgr.getUtteranceBuffer().pushFrame(mutedPlayer, "Muted", loud, false, List.of(compBargeOn), 3_000L);
        Assertions.assertTrue(mgr.isSpeaking(compBargeOn), "Muted player must not barge-in");

        // Global barge-in disabled prevents interruption.
        mgr.setBargeInEnabled(false);
        UUID player2 = UUID.randomUUID();
        mgr.getUtteranceBuffer().pushFrame(player2, "Player2", loud, false, List.of(compBargeOn), 4_000L);
        Assertions.assertTrue(mgr.isSpeaking(compBargeOn), "Global bargeInEnabled=false must not interrupt");
    }

    @Test
    void masteredPlaybackAndLive50msAmplitudeEnvelopeTrackSpeechAndPause() {
        CompanionVoiceManager mgr = CompanionVoiceManager.getInstance();
        RecordingSink sink = new RecordingSink();
        mgr.setPlaybackSink(sink);

        AtomicLong fakeClock = new AtomicLong(10_000L);
        mgr.setClockForTests(fakeClock::get);

        // Build 16 kHz WAV: 350 ms word1 -> 400 ms silence pause -> 350 ms word2.
        short[] word1 = sineWave(16_000, 350, 440.0, 6_000.0);
        short[] pause = new short[(16_000 * 400) / 1000];
        short[] word2 = sineWave(16_000, 350, 520.0, 7_000.0);
        short[] combined = new short[word1.length + pause.length + word2.length];
        System.arraycopy(word1, 0, combined, 0, word1.length);
        System.arraycopy(pause, 0, combined, word1.length, pause.length);
        System.arraycopy(word2, 0, combined, word1.length + pause.length, word2.length);
        byte[] wav = PcmWavCodec.encodeWavMono16(combined, 16_000);

        UUID compId = UUID.randomUUID();
        Assertions.assertEquals(-1.0f, mgr.getCurrentPlaybackAmplitude(compId), 1e-6f);

        JsonObject res = mgr.speakWavOrPcm(compId, wav, "wav", "hello... world", false, 1.0f);
        Assertions.assertTrue(res.get("ok").getAsBoolean());
        Assertions.assertTrue(res.get("envelope_frames").getAsInt() >= 18);

        // Verify mastered PCM has zero hard clipping and smooth fade-in/out de-click.
        short[] mastered = sink.lastPcm.get(compId);
        Assertions.assertNotNull(mastered);
        int maxAbs = 0;
        for (short s : mastered) {
            maxAbs = Math.max(maxAbs, Math.abs((int) s));
        }
        Assertions.assertTrue(maxAbs <= 31_500, "Mastered PCM must not hard-clip, maxAbs=" + maxAbs);
        Assertions.assertTrue(Math.abs(mastered[0]) < 50, "Fade-in de-click should start near zero");
        Assertions.assertTrue(Math.abs(mastered[mastered.length - 1]) < 50, "Fade-out de-click should end near zero");

        // Word 1 peak (+150 ms): high live amplitude.
        fakeClock.set(10_150L);
        float ampWord1 = mgr.getCurrentPlaybackAmplitude(compId);
        Assertions.assertTrue(ampWord1 > 0.50f && ampWord1 <= 1.0f, "Expected high word1 amplitude, got " + ampWord1);

        // Mid-sentence silence pause (+550 ms): amplitude drops to ~0.0.
        fakeClock.set(10_550L);
        float ampPause = mgr.getCurrentPlaybackAmplitude(compId);
        Assertions.assertTrue(ampPause >= 0.0f && ampPause < 0.08f, "Expected near-zero pause amplitude, got " + ampPause);

        // Word 2 peak (+900 ms): high live amplitude again.
        fakeClock.set(10_900L);
        float ampWord2 = mgr.getCurrentPlaybackAmplitude(compId);
        Assertions.assertTrue(ampWord2 > 0.50f && ampWord2 <= 1.0f, "Expected high word2 amplitude, got " + ampWord2);

        // Playback finishes -> amplitude resets to -1.0f.
        sink.finish(compId);
        Assertions.assertFalse(mgr.isSpeaking(compId));
        Assertions.assertEquals(-1.0f, mgr.getCurrentPlaybackAmplitude(compId), 1e-6f);
    }

    @Test
    void fbxRealAudioLipSyncAttackDecayPauseCloseAndSyntheticFallback() {
        UUID compA = UUID.randomUUID();
        UUID compB = UUID.randomUUID();

        // Fast attack (0.55) on live audio peak (0.85).
        float m1 = FbxCompanionBridge.updateEntityMouthOpenness(compA, true, 0.85f, 1.0f);
        Assertions.assertEquals(0.85f * 0.55f, m1, 1e-4f);
        float m2 = FbxCompanionBridge.updateEntityMouthOpenness(compA, true, 0.85f, 2.0f);
        Assertions.assertTrue(m2 > 0.65f, "Fast attack should open mouth quickly, got " + m2);

        // Independent companion B remains unaffected (zero cross-companion bleed).
        float mB = FbxCompanionBridge.updateEntityMouthOpenness(compB, true, 0.0f, 2.0f);
        Assertions.assertEquals(0.0f, mB, 1e-6f);

        // Mid-sentence pause (voiceAmplitude = 0.0f while still speaking): natural decay (0.28) closes cleanly to 0.0.
        float m = m2;
        for (int i = 0; i < 6; i++) {
            m = FbxCompanionBridge.updateEntityMouthOpenness(compA, true, 0.0f, 3.0f + i);
        }
        Assertions.assertTrue(m < 0.12f, "Pause should close mouth below 0.12 within 6 frames, got " + m);
        for (int i = 0; i < 12; i++) {
            m = FbxCompanionBridge.updateEntityMouthOpenness(compA, true, 0.0f, 10.0f + i);
        }
        Assertions.assertEquals(0.0f, m, 1e-6f, "Pause should snap cleanly to 0.0f");

        // Second word immediately re-opens mouth.
        float reopen = FbxCompanionBridge.updateEntityMouthOpenness(compA, true, 0.90f, 25.0f);
        Assertions.assertTrue(reopen > 0.45f, "Second word should re-open mouth crisply, got " + reopen);

        // Synthetic syllable fallback ONLY when voiceAmplitude < 0.0f.
        UUID compFallback = UUID.randomUUID();
        float synth1 = FbxCompanionBridge.updateEntityMouthOpenness(compFallback, true, -1.0f, 5.0f);
        float synth2 = FbxCompanionBridge.updateEntityMouthOpenness(compFallback, true, -1.0f, 8.0f);
        Assertions.assertTrue(synth1 > 0.05f && synth2 > 0.10f, "Synthetic fallback should animate when amp < 0");

        // Stopping speech decays cleanly to 0.0f.
        float stopM = reopen;
        for (int i = 0; i < 20; i++) {
            stopM = FbxCompanionBridge.updateEntityMouthOpenness(compA, false, -1.0f, 30.0f + i);
        }
        Assertions.assertEquals(0.0f, stopM, 1e-6f);
    }

    @Test
    void zeroVoicechatOrFbxBytecodeLeaksInVoiceClasses() throws Exception {
        Class<?>[] pureClasses = {
                VoiceUtteranceBuffer.class,
                CompanionVoiceManager.class
        };
        for (Class<?> cls : pureClasses) {
            String resource = cls.getName().replace('.', '/') + ".class";
            try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
                Assertions.assertNotNull(in, "Missing compiled class: " + resource);
                String raw = new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
                Assertions.assertFalse(raw.contains("de/maxhenkel/voicechat"),
                        "VoiceChat bytecode leak in " + cls.getName());
                Assertions.assertFalse(raw.contains("dev/fbxskins"),
                        "FBXCraft bytecode leak in " + cls.getName());
            }
        }
    }
}
