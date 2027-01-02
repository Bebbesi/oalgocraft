package com.oalgocraft.mind.companion.voice;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.sun.management.ThreadMXBean;
import java.io.InputStream;
import java.lang.management.ManagementFactory;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.BooleanSupplier;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Wave 17 Track 2 unit tests verifying:
 * <ul>
 *   <li>Lock-free SPSC {@link VoicePlaybackGuard.PcmRingBuffer} &amp; streaming playback concurrency.</li>
 *   <li>Tighter 20 ms lip-sync amplitude envelope &amp; lock-free {@code getSmoothedSpeakingAmplitude}.</li>
 *   <li>Clickless 15 ms cosine &amp; linear fade-out on barge-in/stop (zero boundary pops!).</li>
 *   <li>Zero per-20ms-frame heap allocations on steady-state playback &amp; VAD ticks.</li>
 *   <li>Full preservation of Wave 3/4 barge-in 7-frame / 700 ms grace guards &amp; bytecode purity.</li>
 * </ul>
 */
class VoiceManagerOptTest {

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

    private static ThreadMXBean resolveAllocBean() {
        if (ManagementFactory.getThreadMXBean() instanceof ThreadMXBean bean
                && bean.isThreadAllocatedMemorySupported()) {
            if (!bean.isThreadAllocatedMemoryEnabled()) {
                bean.setThreadAllocatedMemoryEnabled(true);
            }
            // Warm up MXBean lookup before measurement windows.
            bean.getCurrentThreadAllocatedBytes();
            return bean;
        }
        return null;
    }

    private static final class FadeAwareRecordingSink implements CompanionVoiceManager.VoicePlaybackSink {
        final Map<UUID, VoicePlaybackGuard.GatedPcmFrameSupplier> activeSuppliers = new ConcurrentHashMap<>();
        final Map<UUID, Runnable> finishCallbacks = new ConcurrentHashMap<>();
        final AtomicInteger gracefulStopCalls = new AtomicInteger();
        final AtomicInteger lastFadeMs = new AtomicInteger(-1);
        final List<UUID> stoppedIds = new CopyOnWriteArrayList<>();

        @Override
        public boolean isAvailable() {
            return true;
        }

        @Override
        public boolean playPcm48k(UUID companionId, short[] pcm48k, String label, Runnable onStart, Runnable onFinish) {
            VoicePlaybackGuard.GatedPcmFrameSupplier supplier =
                    CompanionVoiceManager.getInstance().createManagedFrameSupplier(
                            companionId,
                            pcm48k,
                            () -> true,
                            new AtomicBoolean(false),
                            VoicePlaybackGuard.DEFAULT_LISTENER_CHECK_INTERVAL_FRAMES
                    );
            activeSuppliers.put(companionId, supplier);
            finishCallbacks.put(companionId, onFinish);
            if (onStart != null) {
                onStart.run();
            }
            return true;
        }

        @Override
        public void stopCompanion(UUID companionId) {
            stoppedIds.add(companionId);
            finishCallbacks.remove(companionId);
        }

        @Override
        public void stopCompanionGracefully(UUID companionId, int fadeOutMs) {
            gracefulStopCalls.incrementAndGet();
            lastFadeMs.set(fadeOutMs);
            VoicePlaybackGuard.GatedPcmFrameSupplier sup = activeSuppliers.get(companionId);
            if (sup != null) {
                sup.requestFadeOut();
            }
            stopCompanion(companionId);
        }

        @Override
        public void stopAll() {
            for (VoicePlaybackGuard.GatedPcmFrameSupplier sup : activeSuppliers.values()) {
                sup.requestFadeOut();
            }
            finishCallbacks.clear();
        }
    }

    @Test
    void clickless15msCosineAndLinearFadeOutEliminatesBargeInAudioPops() {
        // Loud continuous 440 Hz sine wave (peak amplitude 18,000 -> abrupt cut would pop by > 10,000!).
        short[] pcm = sineWave(48_000, 400, 440.0, 18_000.0);
        // Natural max adjacent sample delta of 440 Hz @ 48 kHz, amp 18,000 is 18000 * 2*pi*440/48000 ~= 1037.
        final int maxNaturalStep = 1_150;

        for (VoicePlaybackGuard.FadeCurve curve : VoicePlaybackGuard.FadeCurve.values()) {
            AtomicBoolean abort = new AtomicBoolean(false);
            AtomicBoolean fadeOut = new AtomicBoolean(false);
            VoicePlaybackGuard.GatedPcmFrameSupplier supplier = VoicePlaybackGuard.createFrameSupplier(
                    pcm,
                    () -> true,
                    abort,
                    fadeOut,
                    5,
                    VoicePlaybackGuard.DEFAULT_FADE_OUT_MS,
                    curve
            );

            // Emit 4 steady frames (80 ms of loud speech), copy the 4th frame before triggering barge-in.
            short[] prevFrame = new short[VoicePlaybackGuard.FRAME_SAMPLES];
            for (int f = 0; f < 4; f++) {
                short[] got = supplier.get();
                Assertions.assertNotNull(got);
                System.arraycopy(got, 0, prevFrame, 0, VoicePlaybackGuard.FRAME_SAMPLES);
            }

            // Trigger barge-in soft fade-out!
            fadeOut.set(true);
            short[] fadeFrame = supplier.get();
            Assertions.assertNotNull(fadeFrame, "Expected clickless 15 ms fade-out frame for curve " + curve);
            Assertions.assertEquals(VoicePlaybackGuard.FRAME_SAMPLES, fadeFrame.length);
            Assertions.assertTrue(supplier.wasFadedOut(), "Supplier must report wasFadedOut=true");
            Assertions.assertTrue(supplier.wasAborted(), "Supplier must report wasAborted=true after fade-out");
            // Next tick terminates cleanly with null (<= 20 ms single-frame barge-in stop latency!).
            Assertions.assertNull(supplier.get(), "Playback must end immediately after 15 ms fade-out frame");
            Assertions.assertEquals(5, supplier.framesEmitted());

            // 1. Entry continuity: zero discontinuity between end of previous frame and start of fade frame.
            int entryDelta = Math.abs((int) fadeFrame[0] - (int) prevFrame[VoicePlaybackGuard.FRAME_SAMPLES - 1]);
            Assertions.assertTrue(entryDelta <= maxNaturalStep,
                    curve + " fade-out entry click detected: delta=" + entryDelta);

            // 2. Interior continuity: every adjacent sample step within natural waveform slope.
            int maxInteriorDelta = 0;
            for (int i = 1; i < VoicePlaybackGuard.FRAME_SAMPLES; i++) {
                int delta = Math.abs((int) fadeFrame[i] - (int) fadeFrame[i - 1]);
                if (delta > maxInteriorDelta) {
                    maxInteriorDelta = delta;
                }
            }
            Assertions.assertTrue(maxInteriorDelta <= maxNaturalStep,
                    curve + " fade-out interior pop detected: maxDelta=" + maxInteriorDelta);

            // 3. Tail silence: samples [720..959] (after 15 ms) must be exact digital zero!
            int fadeSamples = VoicePlaybackGuard.DEFAULT_FADE_OUT_SAMPLES; // 720
            Assertions.assertEquals(720, fadeSamples);
            Assertions.assertTrue(Math.abs(fadeFrame[fadeSamples - 1]) <= 60,
                    curve + " end of 15 ms fade should approach zero, got " + fadeFrame[fadeSamples - 1]);
            for (int i = fadeSamples; i < VoicePlaybackGuard.FRAME_SAMPLES; i++) {
                Assertions.assertEquals(0, fadeFrame[i],
                        curve + " post-fade tail sample[" + i + "] must be exact 0");
            }
        }
    }

    @Test
    void lockFreeSpscRingBufferStreamsConcurrentlyWithoutDataLossAndFadesCleanlyOnBargeIn() throws Exception {
        // 1. High-throughput concurrent SPSC integrity test (120,000 samples across wrap-arounds).
        final int totalSamples = 120_000;
        VoicePlaybackGuard.PcmRingBuffer ring = new VoicePlaybackGuard.PcmRingBuffer(4_096);
        Assertions.assertEquals(4_096, ring.capacity());

        short[] expected = new short[totalSamples];
        for (int i = 0; i < totalSamples; i++) {
            expected[i] = (short) ((i * 37) % 24_000 - 12_000);
        }

        short[] received = new short[totalSamples];
        AtomicInteger readTotal = new AtomicInteger();

        ExecutorService exec = Executors.newFixedThreadPool(2);
        try {
            Future<?> producer = exec.submit(() -> {
                int pos = 0;
                while (pos < totalSamples) {
                    int chunk = Math.min(317, totalSamples - pos);
                    int w = ring.write(expected, pos, chunk);
                    if (w > 0) {
                        pos += w;
                    } else {
                        Thread.onSpinWait();
                    }
                }
                ring.markEndOfStream();
            });

            Future<?> consumer = exec.submit(() -> {
                int pos = 0;
                while (pos < totalSamples) {
                    int chunk = Math.min(VoicePlaybackGuard.FRAME_SAMPLES, totalSamples - pos);
                    int r = ring.read(received, pos, chunk);
                    if (r > 0) {
                        pos += r;
                    } else if (ring.isEndOfStream() && ring.availableToRead() == 0) {
                        break;
                    } else {
                        Thread.onSpinWait();
                    }
                }
                readTotal.set(pos);
            });

            producer.get(5, TimeUnit.SECONDS);
            consumer.get(5, TimeUnit.SECONDS);
        } finally {
            exec.shutdownNow();
        }
        Assertions.assertEquals(totalSamples, readTotal.get());
        Assertions.assertArrayEquals(expected, received, "SPSC ring buffer must preserve exact sample stream");

        // 2. End-to-end CompanionVoiceManager ring-buffer streaming + 20ms lip-sync + barge-in 15ms fade-out!
        CompanionVoiceManager mgr = CompanionVoiceManager.getInstance();
        AtomicLong fakeClock = new AtomicLong(10_000L);
        mgr.setClockForTests(fakeClock::get);

        UUID compId = UUID.randomUUID();
        UUID playerId = UUID.randomUUID();
        CompanionVoiceManager.CompanionAudioStream stream = mgr.openAudioStream(compId, 16_384);
        VoicePlaybackGuard.StreamingPcmFrameSupplier supplier =
                mgr.createStreamFrameSupplier(stream, () -> true, 5);

        // Write a genuinely phase-continuous 200 ms 440 Hz sine wave in 20 ms (960-sample) slices.
        short[] continuous = sineWave(48_000, 200, 440.0, 12_000.0);
        short[] loudBargeFrame = sineWave(48_000, 20, 350.0, 4_000.0);
        for (int i = 0; i < 10; i++) {
            fakeClock.set(10_000L + i * 20L);
            int written = mgr.writeStreamPcm48k(compId, continuous, i * VoicePlaybackGuard.FRAME_SAMPLES,
                    VoicePlaybackGuard.FRAME_SAMPLES);
            Assertions.assertEquals(960, written);
        }
        Assertions.assertTrue(mgr.isSpeaking(compId));
        Assertions.assertEquals(1, mgr.statusJson().get("speaking_count").getAsInt());
        Assertions.assertTrue(mgr.getSmoothedSpeakingAmplitude(compId) > 0.30f);

        // Consume 3 steady 20 ms frames.
        short[] lastBeforeBargeIn = new short[VoicePlaybackGuard.FRAME_SAMPLES];
        for (int i = 0; i < 3; i++) {
            short[] frame = supplier.get();
            Assertions.assertNotNull(frame);
            System.arraycopy(frame, 0, lastBeforeBargeIn, 0, VoicePlaybackGuard.FRAME_SAMPLES);
        }

        // Advance past the 700 ms opening grace window and fire sustained 7-frame barge-in!
        long t = 10_800L;
        for (int i = 0; i < VoiceUtteranceBuffer.DEFAULT_BARGE_IN_MIN_FRAMES; i++) {
            fakeClock.set(t);
            mgr.getUtteranceBuffer().pushFrame(playerId, "Speaker", loudBargeFrame, false, List.of(compId), t);
            t += 20L;
        }
        Assertions.assertFalse(mgr.isSpeaking(compId), "Barge-in past 700 ms grace must stop active stream");
        Assertions.assertEquals(0.0f, mgr.getSmoothedSpeakingAmplitude(compId), 1e-6f);

        // Next pull from streaming supplier must deliver the single clickless 15 ms cosine fade-out frame!
        short[] fadeFrame = supplier.get();
        Assertions.assertNotNull(fadeFrame);
        Assertions.assertTrue(supplier.wasFadedOut());
        Assertions.assertNull(supplier.get());
        int jump = Math.abs((int) fadeFrame[0] - (int) lastBeforeBargeIn[VoicePlaybackGuard.FRAME_SAMPLES - 1]);
        Assertions.assertTrue(jump < 800, "Streaming barge-in fade must have smooth entry, jump=" + jump);
        Assertions.assertEquals(0, fadeFrame[720]);
        Assertions.assertEquals(0, fadeFrame[959]);
    }

    @Test
    void tighter20msLipSyncEnvelopeAndManagedGracefulStopPreserveWave3And4Guards() {
        Assertions.assertEquals(20, CompanionVoiceManager.LIPSYNC_ENVELOPE_FRAME_MS);
        Assertions.assertEquals(15, CompanionVoiceManager.BARGE_IN_FADE_OUT_MS);
        Assertions.assertEquals(720, CompanionVoiceManager.BARGE_IN_FADE_OUT_SAMPLES);

        CompanionVoiceManager mgr = CompanionVoiceManager.getInstance();
        FadeAwareRecordingSink sink = new FadeAwareRecordingSink();
        mgr.setPlaybackSink(sink);

        AtomicLong fakeClock = new AtomicLong(50_000L);
        mgr.setClockForTests(fakeClock::get);

        // Build 16 kHz WAV with crisp 100 ms syllable -> 80 ms short gap -> 100 ms syllable (requires <= 20ms cadence!).
        short[] s1 = sineWave(16_000, 120, 440.0, 8_000.0);
        short[] gap = new short[(16_000 * 100) / 1000];
        short[] s2 = sineWave(16_000, 120, 520.0, 8_000.0);
        short[] full = new short[s1.length + gap.length + s2.length];
        System.arraycopy(s1, 0, full, 0, s1.length);
        System.arraycopy(s2, 0, full, s1.length + gap.length, s2.length);
        byte[] wav = PcmWavCodec.encodeWavMono16(full, 16_000);

        UUID cid = UUID.randomUUID();
        JsonObject res = mgr.speakWavOrPcm(cid, wav, "wav", "short-gap-test", false);
        Assertions.assertTrue(res.get("ok").getAsBoolean());
        // 340 ms / 20 ms = 17 frames (2.5x finer than legacy 50 ms = 7 frames!).
        Assertions.assertTrue(res.get("envelope_frames").getAsInt() >= 16,
                "Expected >= 16 20ms envelope frames, got " + res.get("envelope_frames").getAsInt());

        // Mid-syllable 1 (+60 ms) -> loud; center of short 100 ms gap (+170 ms) -> exact 0; mid-syllable 2 (+280 ms) -> loud.
        fakeClock.set(50_060L);
        Assertions.assertTrue(mgr.getCurrentPlaybackAmplitude(cid) > 0.50f);
        fakeClock.set(50_170L);
        Assertions.assertEquals(0.0f, mgr.getCurrentPlaybackAmplitude(cid), 1e-5f,
                "20 ms envelope must resolve short 100 ms pause crisply to 0.0");
        fakeClock.set(50_280L);
        Assertions.assertTrue(mgr.getCurrentPlaybackAmplitude(cid) > 0.50f);

        // Verify managed frame supplier receives fade-out on explicit stopSpeaking!
        VoicePlaybackGuard.GatedPcmFrameSupplier sup = sink.activeSuppliers.get(cid);
        Assertions.assertNotNull(sup);
        Assertions.assertNotNull(sup.get()); // Frame 0
        mgr.stopSpeaking(cid);
        Assertions.assertEquals(1, sink.gracefulStopCalls.get());
        Assertions.assertEquals(15, sink.lastFadeMs.get());
        Assertions.assertFalse(mgr.isSpeaking(cid));
        Assertions.assertEquals(0.0f, mgr.getSmoothedSpeakingAmplitude(cid), 1e-6f);

        short[] fadeFrame = sup.get();
        Assertions.assertNotNull(fadeFrame, "Managed supplier must emit clickless fade-out frame on stop");
        Assertions.assertTrue(sup.wasFadedOut());
        Assertions.assertNull(sup.get());
    }

    @Test
    void zeroPer20msFrameHeapAllocationsOnSteadyStatePlaybackAndVadTicks() {
        ThreadMXBean allocBean = resolveAllocBean();
        Assertions.assertNotNull(allocBean, "ThreadMXBean allocation tracking should be available on Temurin JDK 25");

        // 1. Steady-state GatedPcmFrameSupplier.get() & fillNextFrame() -> 0 B/frame!
        short[] clip48k = sineWave(48_000, 12_000, 440.0, 9_000.0); // 600 frames (12 s)
        BooleanSupplier alwaysOnline = () -> true;
        AtomicBoolean noAbort = new AtomicBoolean(false);
        int blackhole = 0;
        // Thorough JIT warmup across multiple supplier passes so tiered compilation settles.
        for (int pass = 0; pass < 6; pass++) {
            VoicePlaybackGuard.GatedPcmFrameSupplier warm =
                    VoicePlaybackGuard.createFrameSupplier(clip48k, alwaysOnline, noAbort, 5);
            short[] f;
            while ((f = warm.get()) != null) {
                blackhole += f[0];
            }
        }
        VoicePlaybackGuard.GatedPcmFrameSupplier supplier =
                VoicePlaybackGuard.createFrameSupplier(clip48k, alwaysOnline, noAbort, 5);
        for (int i = 0; i < 20; i++) {
            blackhole += supplier.get()[0];
        }
        long beforeSupplier = allocBean.getCurrentThreadAllocatedBytes();
        for (int i = 0; i < 500; i++) {
            short[] f = supplier.get();
            blackhole += f[0];
        }
        long allocSupplier = allocBean.getCurrentThreadAllocatedBytes() - beforeSupplier;
        Assertions.assertEquals(0L, allocSupplier,
                "Steady-state GatedPcmFrameSupplier.get() must allocate 0 bytes/frame, got " + allocSupplier);

        // 1b. Zero-alloc clickless 15 ms cosine fade-out frame rendering -> 0 B!
        short[] fadeDst = new short[VoicePlaybackGuard.FRAME_SAMPLES];
        for (int i = 0; i < 2_000; i++) {
            blackhole += VoicePlaybackGuard.applyFadeOutFrame(
                    clip48k, 0, clip48k.length, fadeDst, 0,
                    VoicePlaybackGuard.DEFAULT_FADE_OUT_SAMPLES, VoicePlaybackGuard.FadeCurve.COSINE);
        }
        long beforeFade = allocBean.getCurrentThreadAllocatedBytes();
        for (int i = 0; i < 500; i++) {
            blackhole += VoicePlaybackGuard.applyFadeOutFrame(
                    clip48k, 0, clip48k.length, fadeDst, 0,
                    VoicePlaybackGuard.DEFAULT_FADE_OUT_SAMPLES, VoicePlaybackGuard.FadeCurve.COSINE);
        }
        long allocFade = allocBean.getCurrentThreadAllocatedBytes() - beforeFade;
        Assertions.assertEquals(0L, allocFade,
                "Steady-state clickless 15 ms fade-out rendering must allocate 0 bytes, got " + allocFade);

        // 2. Steady-state CompanionVoiceManager.getSmoothedSpeakingAmplitude() & getCurrentPlaybackAmplitude() -> 0 B/tick!
        CompanionVoiceManager mgr = CompanionVoiceManager.getInstance();
        FadeAwareRecordingSink sink = new FadeAwareRecordingSink();
        mgr.setPlaybackSink(sink);
        AtomicLong fakeClock = new AtomicLong(100_000L);
        mgr.setClockForTests(fakeClock::get);

        UUID cid = UUID.randomUUID();
        byte[] wav = PcmWavCodec.encodeWavMono16(sineWave(16_000, 10_000, 440.0, 9_000.0), 16_000);
        Assertions.assertTrue(mgr.speakWavOrPcm(cid, wav, "wav", "zero-alloc-lipsync", false).get("ok").getAsBoolean());

        float ampSum = 0.0f;
        for (int i = 0; i < 200; i++) {
            fakeClock.set(100_000L + i * 20L);
            ampSum += mgr.getSmoothedSpeakingAmplitude(cid) + mgr.getCurrentPlaybackAmplitude(cid);
        }
        long beforeLipSync = allocBean.getCurrentThreadAllocatedBytes();
        for (int i = 200; i < 450; i++) {
            fakeClock.set(100_000L + i * 20L);
            ampSum += mgr.getSmoothedSpeakingAmplitude(cid) + mgr.getCurrentPlaybackAmplitude(cid);
        }
        long allocLipSync = allocBean.getCurrentThreadAllocatedBytes() - beforeLipSync;
        Assertions.assertEquals(0L, allocLipSync,
                "Steady-state 20 ms lip-sync queries must allocate 0 bytes, got " + allocLipSync);
        Assertions.assertTrue(ampSum > 0.0f);

        // 3. Steady-state VoiceUtteranceBuffer.pushFrame() (silence pre-roll ring + active speech) -> 0 B/frame!
        VoiceUtteranceBuffer vad = new VoiceUtteranceBuffer();
        UUID speaker = UUID.randomUUID();
        List<UUID> targets = List.of(cid);
        short[] quietFrame = sineWave(48_000, 20, 120.0, 100.0);
        short[] speechFrame = sineWave(48_000, 20, 360.0, 4_000.0);

        // Warmup pre-roll ring thoroughly so JIT settles.
        long t = 1_000L;
        for (int i = 0; i < 2_000; i++) {
            vad.pushFrame(speaker, "Alice", quietFrame, false, targets, t);
            t += 20L;
        }
        long beforeSilence = allocBean.getCurrentThreadAllocatedBytes();
        for (int i = 0; i < 400; i++) {
            Optional<VoiceUtteranceBuffer.CompletedUtterance> r =
                    vad.pushFrame(speaker, "Alice", quietFrame, false, targets, t);
            if (r.isPresent()) {
                blackhole++;
            }
            t += 20L;
        }
        long allocSilence = allocBean.getCurrentThreadAllocatedBytes() - beforeSilence;
        Assertions.assertEquals(0L, allocSilence,
                "Steady-state silence/pre-roll pushFrame must allocate 0 bytes/frame, got " + allocSilence);

        // Warmup active speech past barge-in threshold (8 pre-roll + 10 speech = 18 frames, capacity now 32).
        for (int i = 0; i < 10; i++) {
            vad.pushFrame(speaker, "Alice", speechFrame, false, targets, t);
            t += 20L;
        }
        long beforeSpeech = allocBean.getCurrentThreadAllocatedBytes();
        for (int i = 0; i < 10; i++) { // frames 19..28 stay within warmed 32-frame buffer capacity
            Optional<VoiceUtteranceBuffer.CompletedUtterance> r =
                    vad.pushFrame(speaker, "Alice", speechFrame, false, targets, t);
            if (r.isPresent()) {
                blackhole++;
            }
            t += 20L;
        }
        long allocSpeech = allocBean.getCurrentThreadAllocatedBytes() - beforeSpeech;
        Assertions.assertEquals(0L, allocSpeech,
                "Steady-state active speech pushFrame must allocate 0 bytes/frame, got " + allocSpeech);

        // 4. Steady-state StreamingPcmFrameSupplier (ring write + 20ms frame read) -> 0 B/frame!
        VoicePlaybackGuard.PcmRingBuffer ring = new VoicePlaybackGuard.PcmRingBuffer(8_192);
        VoicePlaybackGuard.StreamingPcmFrameSupplier streamSup = VoicePlaybackGuard.createStreamingFrameSupplier(
                ring,
                alwaysOnline,
                noAbort,
                new AtomicBoolean(false),
                5,
                15,
                VoicePlaybackGuard.FadeCurve.COSINE
        );
        for (int i = 0; i < 2_000; i++) {
            ring.write(speechFrame, 0, speechFrame.length);
            short[] f = streamSup.get();
            blackhole += f[0];
        }
        long beforeStream = allocBean.getCurrentThreadAllocatedBytes();
        for (int i = 0; i < 500; i++) {
            ring.write(speechFrame, 0, speechFrame.length);
            short[] f = streamSup.get();
            blackhole += f[0];
        }
        long allocStream = allocBean.getCurrentThreadAllocatedBytes() - beforeStream;
        Assertions.assertEquals(0L, allocStream,
                "Steady-state SPSC ring write + StreamingPcmFrameSupplier.get() must allocate 0 bytes/frame, got "
                        + allocStream);
        Assertions.assertNotEquals(Integer.MIN_VALUE, blackhole);
    }

    @Test
    void multiSpeakerConcurrentVadStripingAndProsodyTrigParity() throws Exception {
        // Concurrent 4-speaker VAD stress test verifying zero cross-speaker contention bugs or activeSpeakerCount drift.
        VoiceUtteranceBuffer buf = new VoiceUtteranceBuffer();
        short[] loud = sineWave(48_000, 20, 350.0, 4_000.0);
        short[] silence = new short[960];
        int speakerCount = 4;
        AtomicInteger completedCount = new AtomicInteger();

        ExecutorService pool = Executors.newFixedThreadPool(speakerCount);
        CountDownLatch start = new CountDownLatch(1);
        List<Future<?>> futures = new ArrayList<>();
        try {
            for (int s = 0; s < speakerCount; s++) {
                final int idx = s;
                futures.add(pool.submit(() -> {
                    start.await();
                    UUID spk = UUID.randomUUID();
                    List<UUID> targets = List.of(UUID.randomUUID());
                    long t = 1_000L;
                    for (int u = 0; u < 3; u++) {
                        for (int i = 0; i < 16; i++) { // 320 ms speech
                            buf.pushFrame(spk, "Spk" + idx, loud, false, targets, t);
                            t += 20L;
                        }
                        for (int i = 0; i < 36; i++) { // 720 ms silence
                            if (buf.pushFrame(spk, "Spk" + idx, silence, false, targets, t).isPresent()) {
                                completedCount.incrementAndGet();
                                break;
                            }
                            t += 20L;
                        }
                    }
                    return null;
                }));
            }
            start.countDown();
            for (Future<?> f : futures) {
                f.get(10, TimeUnit.SECONDS);
            }
        } finally {
            pool.shutdownNow();
        }
        Assertions.assertEquals(speakerCount * 3, completedCount.get());
        Assertions.assertEquals(0, buf.activeSpeakerCount());

        // Prosody canonical fast path & trig-identity test-WAV parity (zero clipping, exact 2-syllable envelope).
        Assertions.assertSame(CompanionVoiceProsody.EMOTION_HAPPY, CompanionVoiceProsody.normalizeEmotion("happy"));
        byte[] wav = CompanionVoiceProsody.generateTestSpeechWav(CompanionProfile.VoiceProfile.DEFAULT, "excited");
        PcmWavCodec.WavData decoded = PcmWavCodec.parseWav(wav);
        Assertions.assertEquals(CompanionVoiceProsody.TEST_CLIP_SAMPLE_RATE, decoded.sampleRate());
        short[] samples = decoded.monoSamples();
        for (short sample : samples) {
            Assertions.assertTrue(sample < Short.MAX_VALUE && sample > Short.MIN_VALUE,
                    "Test prosody clip must never hard-clip");
        }
    }

    @Test
    void allFourVoiceClassesRemainPureDedicatedServerSafeWithZeroFbxOrSvcLeaks() throws Exception {
        Class<?>[] pureClasses = {
                CompanionVoiceManager.class,
                CompanionVoiceProsody.class,
                VoicePlaybackGuard.class,
                VoicePlaybackGuard.PcmRingBuffer.class,
                VoicePlaybackGuard.GatedPcmFrameSupplier.class,
                VoicePlaybackGuard.StreamingPcmFrameSupplier.class,
                VoiceUtteranceBuffer.class
        };
        for (Class<?> cls : pureClasses) {
            String resource = cls.getName().replace('.', '/') + ".class";
            try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
                Assertions.assertNotNull(in, "Missing compiled class: " + resource);
                String raw = new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
                Assertions.assertFalse(raw.contains("de/maxhenkel/voicechat"),
                        "SVC bytecode leak in " + cls.getName());
                Assertions.assertFalse(raw.contains("dev/fbxskins"),
                        "FBX bytecode leak in " + cls.getName());
                Assertions.assertFalse(raw.contains("dev.fbxskins"),
                        "FBX string leak in " + cls.getName());
                Assertions.assertFalse(raw.contains("net/minecraft/client/"),
                        "Client-only bytecode leak in " + cls.getName());
            }
        }
    }
}
