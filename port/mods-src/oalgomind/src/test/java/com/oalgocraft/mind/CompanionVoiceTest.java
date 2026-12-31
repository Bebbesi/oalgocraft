package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import com.oalgocraft.mind.companion.voice.PcmWavCodec;
import com.oalgocraft.mind.companion.voice.VoiceUtteranceBuffer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for {@link PcmWavCodec}, {@link VoiceUtteranceBuffer}, and
 * {@link CompanionVoiceManager} using a mock {@link CompanionVoiceManager.VoicePlaybackSink}.
 * Zero dependency on Simple Voice Chat or a running Minecraft server.
 */
class CompanionVoiceTest {

    @BeforeEach
    void setUp() {
        CompanionVoiceManager.getInstance().resetForTests();
    }

    @AfterEach
    void tearDown() {
        CompanionVoiceManager.getInstance().resetForTests();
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

    private static final class MockPlaybackSink implements CompanionVoiceManager.VoicePlaybackSink {
        volatile boolean available = true;
        final List<String> startedLabels = new CopyOnWriteArrayList<>();
        final Map<UUID, Runnable> activeFinishCallbacks = new ConcurrentHashMap<>();
        final Map<UUID, Integer> activeSamples = new ConcurrentHashMap<>();
        final AtomicInteger stopCompanionCalls = new AtomicInteger();
        final AtomicInteger stopAllCalls = new AtomicInteger();
        final List<UUID> stoppedCompanions = new CopyOnWriteArrayList<>();

        @Override
        public boolean isAvailable() {
            return available;
        }

        @Override
        public boolean playPcm48k(UUID companionId, short[] pcm48k, String label, Runnable onStart, Runnable onFinish) {
            if (!available) {
                return false;
            }
            activeSamples.put(companionId, pcm48k.length);
            activeFinishCallbacks.put(companionId, onFinish);
            startedLabels.add(label);
            if (onStart != null) {
                onStart.run();
            }
            return true;
        }

        @Override
        public void stopCompanion(UUID companionId) {
            stopCompanionCalls.incrementAndGet();
            stoppedCompanions.add(companionId);
            activeFinishCallbacks.remove(companionId);
        }

        @Override
        public void stopAll() {
            stopAllCalls.incrementAndGet();
            activeFinishCallbacks.clear();
        }

        @Override
        public String backendName() {
            return "mock-sink";
        }

        void finishActive(UUID companionId) {
            Runnable cb = activeFinishCallbacks.remove(companionId);
            if (cb != null) {
                cb.run();
            }
        }
    }

    // -------------------------------------------------------------------------
    // PcmWavCodec
    // -------------------------------------------------------------------------

    @Test
    void wavCodecRoundTripResamplingDownmixRmsAndCap() {
        // 16 kHz mono WAV encode/parse round-trip.
        short[] tone16k = sineWave(16_000, 100, 440.0, 12_000.0);
        byte[] wav16k = PcmWavCodec.encodeWavMono16(tone16k, 16_000);
        Assertions.assertTrue(PcmWavCodec.isWavHeader(wav16k));
        Assertions.assertFalse(PcmWavCodec.isWavHeader(new byte[]{1, 2, 3}));
        Assertions.assertFalse(PcmWavCodec.isWavHeader(null));

        PcmWavCodec.WavData parsed = PcmWavCodec.parseWav(wav16k);
        Assertions.assertEquals(16_000, parsed.sampleRate());
        Assertions.assertEquals(1, parsed.sourceChannels());
        Assertions.assertEquals(tone16k.length, parsed.sampleCount());
        Assertions.assertEquals(100L, parsed.durationMs());
        Assertions.assertArrayEquals(tone16k, parsed.monoSamples());

        // Stereo -> mono downmix.
        short[] stereo = new short[]{1000, -1000, 2000, 4000, 32767, 32767, -32768, -32768};
        short[] mono = PcmWavCodec.stereoToMono(stereo);
        Assertions.assertArrayEquals(new short[]{0, 3000, 32767, -32768}, mono);

        // Resampling 16 kHz -> 48 kHz -> 16 kHz.
        short[] up48k = PcmWavCodec.resampleLinear(tone16k, 16_000, 48_000);
        Assertions.assertEquals(tone16k.length * 3, up48k.length);
        short[] down16k = PcmWavCodec.resampleLinear(up48k, 48_000, 16_000);
        Assertions.assertEquals(tone16k.length, down16k.length);
        Assertions.assertTrue(PcmWavCodec.computeRms(down16k) > 7_000.0);

        // mono48kToWav16k helper + decodeToMono48k auto/raw formats.
        short[] tone48k = sineWave(48_000, 100, 440.0, 10_000.0);
        byte[] sttWav = PcmWavCodec.mono48kToWav16k(tone48k);
        PcmWavCodec.WavData sttParsed = PcmWavCodec.parseWav(sttWav);
        Assertions.assertEquals(16_000, sttParsed.sampleRate());
        Assertions.assertEquals(1_600, sttParsed.sampleCount());

        short[] decodedAuto = PcmWavCodec.decodeToMono48k(wav16k, "auto");
        Assertions.assertEquals(4_800, decodedAuto.length);
        byte[] raw16k = PcmWavCodec.pcm16ToLittleEndianBytes(tone16k);
        short[] decodedRaw = PcmWavCodec.decodeToMono48k(raw16k, "pcm16_16k");
        Assertions.assertEquals(4_800, decodedRaw.length);

        short[] decodedStereo = PcmWavCodec.decodeToMono48k(
                PcmWavCodec.pcm16ToLittleEndianBytes(stereo), "pcm16_48k_stereo");
        Assertions.assertArrayEquals(mono, decodedStereo);

        // RMS calculation.
        Assertions.assertEquals(0.0, PcmWavCodec.computeRms(null));
        Assertions.assertEquals(0.0, PcmWavCodec.computeRms(new short[0]));
        Assertions.assertEquals(0.0, PcmWavCodec.computeRms(new short[100]));
        short[] square = new short[]{1000, -1000, 1000, -1000};
        Assertions.assertEquals(1000.0, PcmWavCodec.computeRms(square), 0.001);
        Assertions.assertEquals(500.0, PcmWavCodec.computeRms(new short[]{0, 0, 500, -500}, 2, 2), 0.001);

        // > 2 MiB safety cap rejections.
        byte[] oversized = new byte[PcmWavCodec.MAX_AUDIO_BYTES + 1];
        Assertions.assertThrows(IllegalArgumentException.class, () -> PcmWavCodec.parseWav(oversized));
        Assertions.assertThrows(IllegalArgumentException.class, () -> PcmWavCodec.parseRawPcm16(oversized, 1));
        Assertions.assertThrows(IllegalArgumentException.class, () -> PcmWavCodec.decodeToMono48k(oversized, "wav"));
        Assertions.assertThrows(IllegalArgumentException.class,
                () -> PcmWavCodec.encodeWavMono16(new short[PcmWavCodec.MAX_PCM_SAMPLES + 1], 16_000));

        // Corrupt WAV rejected.
        Assertions.assertThrows(IllegalArgumentException.class,
                () -> PcmWavCodec.parseWav(new byte[]{0, 1, 2, 3, 4, 5}));
        byte[] badMagic = Arrays.copyOf(wav16k, wav16k.length);
        badMagic[0] = 'X';
        Assertions.assertThrows(IllegalArgumentException.class, () -> PcmWavCodec.parseWav(badMagic));
    }

    // -------------------------------------------------------------------------
    // VoiceUtteranceBuffer
    // -------------------------------------------------------------------------

    @Test
    void utteranceBufferVadSilenceEndpointingMaxCapAndFlush() {
        VoiceUtteranceBuffer buf = new VoiceUtteranceBuffer(); // 650ms silence, 250ms min, 15s max, 320 RMS
        UUID speaker = UUID.randomUUID();
        List<UUID> targets = List.of(UUID.randomUUID());

        // 20 ms frame @ 48 kHz = 960 samples.
        short[] loud = sineWave(48_000, 20, 300.0, 2_500.0);
        short[] silence = new short[960];
        long t = 1_000L;

        // Pure silence produces nothing.
        for (int i = 0; i < 40; i++) {
            Assertions.assertTrue(buf.pushFrame(speaker, "Alice", silence, false, targets, t).isEmpty());
            t += 20L;
        }
        Assertions.assertEquals(0, buf.activeSpeakerCount());

        // Short burst (< 250 ms) ignored even after silence.
        for (int i = 0; i < 6; i++) { // 120 ms
            buf.pushFrame(speaker, "Alice", loud, false, targets, t);
            t += 20L;
        }
        for (int i = 0; i < 40; i++) { // 800 ms silence
            Assertions.assertTrue(buf.pushFrame(speaker, "Alice", silence, false, targets, t).isEmpty());
            t += 20L;
        }

        // Valid utterance (400 ms speech) + 650 ms silence endpointing.
        for (int i = 0; i < 20; i++) { // 400 ms
            Assertions.assertTrue(buf.pushFrame(speaker, "Alice", loud, true, targets, t).isEmpty());
            t += 20L;
        }
        Assertions.assertEquals(1, buf.activeSpeakerCount());

        Optional<VoiceUtteranceBuffer.CompletedUtterance> emitted = Optional.empty();
        for (int i = 0; i < 35; i++) { // up to 700 ms silence
            Optional<VoiceUtteranceBuffer.CompletedUtterance> res =
                    buf.pushFrame(speaker, "Alice", silence, true, targets, t);
            if (res.isPresent()) {
                emitted = res;
                break;
            }
            t += 20L;
        }
        Assertions.assertTrue(emitted.isPresent(), "Expected silence endpointing to emit utterance");
        VoiceUtteranceBuffer.CompletedUtterance u = emitted.get();
        Assertions.assertEquals(speaker, u.speakerUuid());
        Assertions.assertEquals("Alice", u.speakerName());
        Assertions.assertTrue(u.whispering());
        Assertions.assertEquals(targets, u.companionIds());
        Assertions.assertTrue(u.durationMs() >= 400L);
        Assertions.assertTrue(u.rms() > 320.0);
        Assertions.assertTrue(PcmWavCodec.isWavHeader(u.wav16k()));
        Assertions.assertEquals(16_000, PcmWavCodec.parseWav(u.wav16k()).sampleRate());

        // Max 15 s cap triggers without silence.
        UUID longSpeaker = UUID.randomUUID();
        Optional<VoiceUtteranceBuffer.CompletedUtterance> capped = Optional.empty();
        for (int i = 0; i < 760; i++) { // 760 * 20 ms = 15,200 ms
            Optional<VoiceUtteranceBuffer.CompletedUtterance> res =
                    buf.pushFrame(longSpeaker, "Bob", loud, false, targets, t);
            if (res.isPresent()) {
                capped = res;
                break;
            }
            t += 20L;
        }
        Assertions.assertTrue(capped.isPresent(), "Expected 15s max utterance cap to emit");
        Assertions.assertTrue(capped.get().durationMs() >= 14_900L);
        Assertions.assertTrue(capped.get().durationMs() <= 15_200L);

        // Explicit flush via empty frame and flushExpired / flushAll.
        UUID flushSpeaker = UUID.randomUUID();
        for (int i = 0; i < 15; i++) { // 300 ms
            buf.pushFrame(flushSpeaker, "Carol", loud, false, targets, t);
            t += 20L;
        }
        Optional<VoiceUtteranceBuffer.CompletedUtterance> eot =
                buf.pushFrame(flushSpeaker, "Carol", new short[0], false, targets, t);
        Assertions.assertTrue(eot.isPresent(), "Empty frame should flush active utterance");

        UUID expiredSpeaker = UUID.randomUUID();
        for (int i = 0; i < 15; i++) { // 300 ms
            buf.pushFrame(expiredSpeaker, "Dave", loud, false, targets, t);
            t += 20L;
        }
        Assertions.assertTrue(buf.flushExpired(t + 100L).isEmpty());
        List<VoiceUtteranceBuffer.CompletedUtterance> expired = buf.flushExpired(t + 700L);
        Assertions.assertEquals(1, expired.size());
        Assertions.assertEquals("Dave", expired.get(0).speakerName());

        UUID allSpeaker = UUID.randomUUID();
        for (int i = 0; i < 15; i++) { // 300 ms
            buf.pushFrame(allSpeaker, "Eve", loud, false, targets, t);
            t += 20L;
        }
        List<VoiceUtteranceBuffer.CompletedUtterance> flushedAll = buf.flushAll(t);
        Assertions.assertEquals(1, flushedAll.size());
        Assertions.assertEquals(0, buf.activeSpeakerCount());

        buf.clear();
        Assertions.assertEquals(0, buf.activeSpeakerCount());
    }

    // -------------------------------------------------------------------------
    // CompanionVoiceManager
    // -------------------------------------------------------------------------

    @Test
    void voiceManagerRingBufferMuteConfigQueueBargeInAndChunkedUpload() {
        CompanionVoiceManager mgr = CompanionVoiceManager.getInstance();
        MockPlaybackSink sink = new MockPlaybackSink();
        mgr.setPlaybackSink(sink);

        // Listener receives every recorded utterance.
        List<String> heardIds = new ArrayList<>();
        mgr.setUtteranceListener(u -> heardIds.add(u.utteranceId()));

        byte[] sampleWav = PcmWavCodec.encodeWavMono16(sineWave(16_000, 100, 440.0, 8_000.0), 16_000);
        UUID speaker = UUID.randomUUID();
        UUID companion = UUID.randomUUID();

        // Bounded 20-utterance ring buffer (insert 25 -> retain newest 20).
        for (int i = 1; i <= 25; i++) {
            VoiceUtteranceBuffer.CompletedUtterance u = new VoiceUtteranceBuffer.CompletedUtterance(
                    "utt-" + i, speaker, "Tester", sampleWav, 100L, 1200.0,
                    List.of(companion), false, 1_000L + i);
            mgr.recordUtterance(u);
        }
        Assertions.assertEquals(25, heardIds.size());
        Assertions.assertEquals(CompanionVoiceManager.MAX_RECENT_UTTERANCES, mgr.getRecentUtterances(50).size());
        Assertions.assertTrue(mgr.getUtterance("utt-1").isEmpty());
        Assertions.assertTrue(mgr.getUtterance("utt-5").isEmpty());
        Assertions.assertTrue(mgr.getUtterance("utt-6").isPresent());
        Assertions.assertTrue(mgr.getUtteranceAudio("utt-25").isPresent());
        Assertions.assertArrayEquals(sampleWav, mgr.getUtteranceAudio("utt-25").get());
        Assertions.assertEquals(5, mgr.recentJson(5).get("count").getAsInt());

        // Per-player mute set.
        Assertions.assertFalse(mgr.isMuted(speaker));
        mgr.setMuted(speaker, true);
        Assertions.assertTrue(mgr.isMuted(speaker));
        Assertions.assertTrue(mgr.getMutedPlayers().contains(speaker));
        mgr.setMuted(speaker, false);
        Assertions.assertFalse(mgr.isMuted(speaker));

        // Config updates (camelCase + snake_case + clamping).
        JsonObject cfg = new JsonObject();
        cfg.addProperty("hearingEnabled", false);
        cfg.addProperty("hearing_radius", 500.0); // clamped to 128
        cfg.addProperty("voiceDistance", 0.1);    // clamped to 1
        cfg.addProperty("allow_group_chat", false);
        mgr.setConfig(cfg);
        Assertions.assertFalse(mgr.isHearingEnabled());
        Assertions.assertEquals(128.0, mgr.getHearingRadius());
        Assertions.assertEquals(1.0, mgr.getVoiceDistance());
        Assertions.assertFalse(mgr.isAllowGroupChat());

        JsonObject status = mgr.statusJson();
        Assertions.assertTrue(status.get("available").getAsBoolean());
        Assertions.assertEquals("mock-sink", status.get("playback_backend").getAsString());
        Assertions.assertEquals(PcmWavCodec.MAX_AUDIO_BYTES, status.get("max_audio_bytes").getAsInt());

        // Sequential speech queue.
        JsonObject q1 = mgr.speakWavOrPcm(companion, sampleWav, "wav", "first", false);
        JsonObject q2 = mgr.speakWavOrPcm(companion, sampleWav, "wav", "second", false);
        Assertions.assertTrue(q1.get("ok").getAsBoolean());
        Assertions.assertTrue(q2.get("ok").getAsBoolean());
        Assertions.assertEquals(List.of("first"), sink.startedLabels);
        Assertions.assertTrue(mgr.isSpeaking(companion));
        Assertions.assertEquals("first", mgr.getSpeakingLabel(companion));

        // Finishing first auto-starts second.
        sink.finishActive(companion);
        Assertions.assertEquals(List.of("first", "second"), sink.startedLabels);
        Assertions.assertEquals("second", mgr.getSpeakingLabel(companion));

        // Barge-in interrupt stops active clip and starts replacement immediately.
        JsonObject q3 = mgr.speakWavOrPcm(companion, sampleWav, "wav", "interrupting", true);
        Assertions.assertTrue(q3.get("ok").getAsBoolean());
        Assertions.assertTrue(q3.get("interrupted").getAsBoolean());
        Assertions.assertEquals(1, sink.stopCompanionCalls.get());
        Assertions.assertEquals("interrupting", mgr.getSpeakingLabel(companion));

        // stopAll clears queue and stops sink.
        mgr.stopAll();
        Assertions.assertFalse(mgr.isSpeaking(companion));
        Assertions.assertEquals(1, sink.stopAllCalls.get());

        // Chunked upload reassembly (out-of-order 3 chunks -> plays once complete).
        int len = sampleWav.length;
        int c1Len = len / 3;
        int c2Len = len / 3;
        byte[] chunk0 = Arrays.copyOfRange(sampleWav, 0, c1Len);
        byte[] chunk1 = Arrays.copyOfRange(sampleWav, c1Len, c1Len + c2Len);
        byte[] chunk2 = Arrays.copyOfRange(sampleWav, c1Len + c2Len, len);

        JsonObject up1 = mgr.acceptUploadChunk("req-1", companion, 2, 3, chunk2, "wav", "chunked", false);
        Assertions.assertTrue(up1.get("ok").getAsBoolean());
        Assertions.assertFalse(up1.get("complete").getAsBoolean());
        JsonObject up2 = mgr.acceptUploadChunk("req-1", companion, 0, 3, chunk0, "wav", "chunked", false);
        Assertions.assertFalse(up2.get("complete").getAsBoolean());
        JsonObject up3 = mgr.acceptUploadChunk("req-1", companion, 1, 3, chunk1, "wav", "chunked", false);
        Assertions.assertTrue(up3.get("ok").getAsBoolean());
        Assertions.assertTrue(up3.get("complete").getAsBoolean());
        Assertions.assertEquals("chunked", mgr.getSpeakingLabel(companion));

        // Oversized chunked upload (> 2 MiB) rejected cleanly.
        byte[] oneMib = new byte[1024 * 1024];
        byte[] halfMib = new byte[512 * 1024];
        Assertions.assertTrue(mgr.acceptUploadChunk("big", companion, 0, 3, oneMib, "wav", "big", false)
                .get("ok").getAsBoolean());
        Assertions.assertTrue(mgr.acceptUploadChunk("big", companion, 1, 3, oneMib, "wav", "big", false)
                .get("ok").getAsBoolean());
        JsonObject overRes = mgr.acceptUploadChunk("big", companion, 2, 3, halfMib, "wav", "big", false);
        Assertions.assertFalse(overRes.get("ok").getAsBoolean());
        Assertions.assertEquals("AUDIO_TOO_LARGE", overRes.get("code").getAsString());

        // Invalid chunk index/total rejected.
        JsonObject badChunk = mgr.acceptUploadChunk("bad", companion, 3, 2, chunk0, "wav", "bad", false);
        Assertions.assertFalse(badChunk.get("ok").getAsBoolean());

        // Max 8 concurrent uploads enforced.
        mgr.stopAll();
        for (int i = 0; i < CompanionVoiceManager.MAX_CONCURRENT_UPLOADS; i++) {
            JsonObject r = mgr.acceptUploadChunk("conc-" + i, companion, 0, 2, chunk0, "wav", "c", false);
            Assertions.assertTrue(r.get("ok").getAsBoolean());
        }
        JsonObject tooMany = mgr.acceptUploadChunk("conc-overflow", companion, 0, 2, chunk0, "wav", "c", false);
        Assertions.assertFalse(tooMany.get("ok").getAsBoolean());
        Assertions.assertEquals("TOO_MANY_UPLOADS", tooMany.get("code").getAsString());

        // Unavailable sink fails cleanly.
        sink.available = false;
        JsonObject unavail = mgr.speakWavOrPcm(companion, sampleWav, "wav", "nope", false);
        Assertions.assertFalse(unavail.get("ok").getAsBoolean());
        Assertions.assertEquals("VOICE_UNAVAILABLE", unavail.get("code").getAsString());
    }
}
