package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import com.oalgocraft.mind.companion.voice.PcmWavCodec;
import com.oalgocraft.mind.companion.voice.VoicePlaybackGuard;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java regression tests for {@link VoicePlaybackGuard} and Simple Voice Chat listener
 * verification in {@link com.oalgocraft.mind.companion.voice.OalgoMindVoicechatPlugin}.
 */
class VoicePlaybackGuardTest {

    @BeforeEach
    void setUp() {
        CompanionVoiceManager.getInstance().resetForTests();
    }

    @AfterEach
    void tearDown() {
        CompanionVoiceManager.getInstance().resetForTests();
    }

    @Test
    void listenerReadyRequiresConnectedInstalledAndNotDisabled() {
        for (boolean connected : new boolean[]{false, true}) {
            for (boolean installed : new boolean[]{false, true}) {
                for (boolean disabled : new boolean[]{false, true}) {
                    boolean expected = connected && installed && !disabled;
                    Assertions.assertEquals(
                            expected,
                            VoicePlaybackGuard.isListenerReady(connected, installed, disabled),
                            "connected=" + connected + " installed=" + installed + " disabled=" + disabled);
                }
            }
        }
    }

    @Test
    void effectiveBroadcastRangeMatchesSvcServerSemantics() {
        Assertions.assertEquals(49.0, VoicePlaybackGuard.effectiveBroadcastRange(-1.0, 48.0, 32.0), 1e-6);
        Assertions.assertEquals(64.0, VoicePlaybackGuard.effectiveBroadcastRange(64.0, 48.0, 32.0), 1e-6);
        Assertions.assertEquals(96.0, VoicePlaybackGuard.effectiveBroadcastRange(64.0, 48.0, 96.0), 1e-6);
        Assertions.assertEquals(0.0, VoicePlaybackGuard.effectiveBroadcastRange(Double.NaN, -5.0, Double.NEGATIVE_INFINITY), 1e-6);
    }

    @Test
    void sanitizeVolumeCategoryEnforces16CharWireLimit() {
        Assertions.assertEquals("oalgomind_ai",
                VoicePlaybackGuard.sanitizeVolumeCategory(CompanionVoiceManager.VOLUME_CATEGORY_ID));
        // Legacy 19-char ID that triggered PlayerSoundPacket.toBytes EncoderException must clamp <= 16.
        String clamped = VoicePlaybackGuard.sanitizeVolumeCategory("oalgomind_companion");
        Assertions.assertNotNull(clamped);
        Assertions.assertTrue(clamped.length() <= VoicePlaybackGuard.MAX_VOLUME_CATEGORY_LENGTH);
        Assertions.assertEquals("oalgomind_compan", clamped);
        Assertions.assertEquals("abc_123", VoicePlaybackGuard.sanitizeVolumeCategory("  ABC_123!@# "));
        Assertions.assertEquals("abc123", VoicePlaybackGuard.sanitizeVolumeCategory("  ABC-123!@# "));
        Assertions.assertNull(VoicePlaybackGuard.sanitizeVolumeCategory(null));
        Assertions.assertNull(VoicePlaybackGuard.sanitizeVolumeCategory("   "));
        Assertions.assertNull(VoicePlaybackGuard.sanitizeVolumeCategory("!!!"));
    }

    @Test
    void frameSupplierSkipsImmediatelyWhenZeroListenersAtStart() {
        short[] pcm = new short[VoicePlaybackGuard.FRAME_SAMPLES * 4];
        for (int i = 0; i < pcm.length; i++) {
            pcm[i] = (short) (i % 1000);
        }
        AtomicBoolean abort = new AtomicBoolean(false);
        VoicePlaybackGuard.GatedPcmFrameSupplier supplier =
                VoicePlaybackGuard.createFrameSupplier(pcm, () -> false, abort, 5);

        Assertions.assertNull(supplier.get());
        Assertions.assertEquals(0, supplier.framesEmitted());
        Assertions.assertTrue(supplier.wasAborted());
    }

    @Test
    void frameSupplierStopsCleanlyWhenListenersDisconnectMidPlayback() {
        short[] pcm = new short[VoicePlaybackGuard.FRAME_SAMPLES * 12];
        AtomicBoolean listenersOnline = new AtomicBoolean(true);
        AtomicBoolean abort = new AtomicBoolean(false);
        AtomicInteger checks = new AtomicInteger();

        VoicePlaybackGuard.GatedPcmFrameSupplier supplier =
                VoicePlaybackGuard.createFrameSupplier(pcm, () -> {
                    checks.incrementAndGet();
                    return listenersOnline.get();
                }, abort, 3);

        // Frames 0, 1, 2 succeed (check ran on frame 0).
        for (int i = 0; i < 3; i++) {
            short[] frame = supplier.get();
            Assertions.assertNotNull(frame);
            Assertions.assertEquals(VoicePlaybackGuard.FRAME_SAMPLES, frame.length);
        }
        Assertions.assertEquals(1, checks.get());

        // Last listener disconnects -> next check (frame 3) returns null immediately.
        listenersOnline.set(false);
        Assertions.assertNull(supplier.get());
        Assertions.assertEquals(2, checks.get());
        Assertions.assertEquals(3, supplier.framesEmitted());
        Assertions.assertTrue(supplier.wasAborted());
        // Subsequent calls remain cleanly terminated without re-querying.
        Assertions.assertNull(supplier.get());
        Assertions.assertEquals(2, checks.get());
    }

    @Test
    void frameSupplierHonorsImmediateAbortSignalAndPadsFinalPartialFrame() {
        // 2 full frames + 100 trailing samples -> 3 frames total when uninterrupted.
        short[] pcm = new short[VoicePlaybackGuard.FRAME_SAMPLES * 2 + 100];
        pcm[0] = 1234;
        pcm[pcm.length - 1] = 4321;

        VoicePlaybackGuard.GatedPcmFrameSupplier full =
                VoicePlaybackGuard.createFrameSupplier(pcm, () -> true, new AtomicBoolean(false), 5);
        short[] f0 = full.get();
        short[] f1 = full.get();
        short[] f2 = full.get();
        Assertions.assertNotNull(f0);
        Assertions.assertNotNull(f1);
        Assertions.assertNotNull(f2);
        Assertions.assertNull(full.get());
        Assertions.assertEquals(1234, f0[0]);
        Assertions.assertEquals(4321, f2[99]);
        Assertions.assertEquals(0, f2[100]);
        Assertions.assertEquals(0, f2[VoicePlaybackGuard.FRAME_SAMPLES - 1]);
        Assertions.assertEquals(3, full.framesEmitted());
        Assertions.assertFalse(full.wasAborted());

        // Immediate abort signal stops on next frame even before checkIntervalFrames elapses.
        AtomicBoolean abort = new AtomicBoolean(false);
        VoicePlaybackGuard.GatedPcmFrameSupplier abortedSupplier =
                VoicePlaybackGuard.createFrameSupplier(pcm, () -> true, abort, 100);
        Assertions.assertNotNull(abortedSupplier.get());
        abort.set(true);
        Assertions.assertNull(abortedSupplier.get());
        Assertions.assertEquals(1, abortedSupplier.framesEmitted());
        Assertions.assertTrue(abortedSupplier.wasAborted());
    }

    @Test
    void voiceManagerDrainsCleanlyWhenSinkSkipsZeroListenerPlaybackAndRecoversWhenListenerJoins() {
        CompanionVoiceManager mgr = CompanionVoiceManager.getInstance();
        AtomicBoolean hasConnectedListener = new AtomicBoolean(false);
        AtomicInteger startedPlays = new AtomicInteger();

        mgr.setPlaybackSink(new CompanionVoiceManager.VoicePlaybackSink() {
            @Override
            public boolean isAvailable() {
                return true;
            }

            @Override
            public boolean playPcm48k(UUID companionId, short[] pcm48k, String label, Runnable onStart, Runnable onFinish) {
                if (!hasConnectedListener.get()) {
                    return false;
                }
                startedPlays.incrementAndGet();
                if (onStart != null) {
                    onStart.run();
                }
                return true;
            }

            @Override
            public void stopCompanion(UUID companionId) {
            }

            @Override
            public void stopAll() {
            }
        });

        short[] tone = new short[1_600];
        for (int i = 0; i < tone.length; i++) {
            tone[i] = (short) Math.round(Math.sin(2.0 * Math.PI * 440.0 * i / 16_000.0) * 6_000.0);
        }
        byte[] wav = PcmWavCodec.encodeWavMono16(tone, 16_000);
        UUID companionId = UUID.randomUUID();

        // With 0 connected listeners, playback is skipped cleanly without sticking speaking=true.
        JsonObject skippedRes = mgr.speakWavOrPcm(companionId, wav, "wav", "nobody-listening", false);
        Assertions.assertTrue(skippedRes.get("ok").getAsBoolean());
        Assertions.assertEquals(0, startedPlays.get());
        Assertions.assertFalse(mgr.isSpeaking(companionId));
        Assertions.assertEquals(0, mgr.statusJson().get("speaking_count").getAsInt());

        // Once a listener connects, playback starts normally.
        hasConnectedListener.set(true);
        JsonObject playedRes = mgr.speakWavOrPcm(companionId, wav, "wav", "listener-connected", false);
        Assertions.assertTrue(playedRes.get("ok").getAsBoolean());
        Assertions.assertEquals(1, startedPlays.get());
        Assertions.assertTrue(mgr.isSpeaking(companionId));
    }

    @Test
    void voicechatPluginFiltersRecipientsChecksConnectionReadinessAndStaysServerSafe() throws Exception {
        ClassLoader cl = VoicePlaybackGuard.class.getClassLoader();

        try (InputStream guardIn = cl.getResourceAsStream(
                "com/oalgocraft/mind/companion/voice/VoicePlaybackGuard.class")) {
            Assertions.assertNotNull(guardIn, "Missing VoicePlaybackGuard.class");
            String guardRaw = new String(guardIn.readAllBytes(), StandardCharsets.ISO_8859_1);
            Assertions.assertFalse(guardRaw.contains("de/maxhenkel/voicechat"),
                    "VoicePlaybackGuard must remain free of SVC bytecode dependencies");
            Assertions.assertFalse(guardRaw.contains("net/minecraft/client/"),
                    "VoicePlaybackGuard must remain free of client-only bytecode");
        }

        StringBuilder pluginBytecode = new StringBuilder();
        for (String res : new String[]{
                "com/oalgocraft/mind/companion/voice/OalgoMindVoicechatPlugin.class",
                "com/oalgocraft/mind/companion/voice/OalgoMindVoicechatPlugin$SvcPlaybackSink.class"
        }) {
            try (InputStream in = cl.getResourceAsStream(res)) {
                Assertions.assertNotNull(in, "Missing compiled class: " + res);
                pluginBytecode.append(new String(in.readAllBytes(), StandardCharsets.ISO_8859_1));
            }
        }
        String raw = pluginBytecode.toString();
        Assertions.assertTrue(raw.contains("isListenerReady"),
                "Plugin must validate listener readiness via VoicePlaybackGuard");
        Assertions.assertTrue(raw.contains("isConnected")
                        && raw.contains("isInstalled")
                        && raw.contains("isDisabled"),
                "Plugin must check VoicechatConnection.isConnected(), isInstalled(), and !isDisabled()");
        Assertions.assertTrue(raw.contains("setFilter"),
                "EntityAudioChannel must filter recipients to connected listeners");
        Assertions.assertTrue(raw.contains("createFrameSupplier"),
                "AudioPlayer must use gated frame supplier to stop cleanly when listeners drop");
        Assertions.assertFalse(raw.contains("net/minecraft/client/"),
                "Voicechat plugin must remain 100% dedicated-server safe (zero client imports)");
    }
}
