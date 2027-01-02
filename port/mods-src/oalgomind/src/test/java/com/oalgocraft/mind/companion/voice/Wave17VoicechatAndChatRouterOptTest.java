package com.oalgocraft.mind.companion.voice;

import com.oalgocraft.mind.companion.ai.CompanionChatRouter;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter.Intent;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter.ParsedIntent;
import com.oalgocraft.mind.companion.voice.OalgoMindVoicechatPlugin.EchoSuppressionGuard;
import com.oalgocraft.mind.companion.voice.OalgoMindVoicechatPlugin.EchoSuppressionGuard.CompanionEchoTrack;
import com.oalgocraft.mind.companion.voice.OalgoMindVoicechatPlugin.EchoSuppressionGuard.Decision;
import com.oalgocraft.mind.companion.voice.OalgoMindVoicechatPlugin.EchoSuppressionGuard.SpeakerDoubleTalkState;
import com.oalgocraft.mind.companion.voice.OalgoMindVoicechatPlugin.ListenerIdCache;
import com.oalgocraft.mind.companion.voice.OalgoMindVoicechatPlugin.PreallocatedFrameSupplier;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.regex.Pattern;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java unit tests for Wave 17 Track 3 optimizations:
 * <ul>
 *   <li>Zero-GC 20 ms pre-allocated double-buffered frame dispatch &amp; {@link ListenerIdCache}
 *       in {@link OalgoMindVoicechatPlugin}.</li>
 *   <li>Tighter acoustic echo-cancellation &amp; self-speech suppression guard
 *       ({@link EchoSuppressionGuard}) preventing companions from hearing their own TTS.</li>
 *   <li>Zero-regex, zero-allocation hot chat routing, mention span scanning, prefix trie
 *       intent/language parsing, and filler stripping in {@link CompanionChatRouter}.</li>
 *   <li>Strict OP-only listening enforcement and pure-Java bytecode isolation.</li>
 * </ul>
 */
class Wave17VoicechatAndChatRouterOptTest {

    private static final Pattern LEGACY_MENTION = Pattern.compile("@([A-Za-z0-9_]+)");

    @AfterEach
    void tearDown() {
        CompanionChatRouter.clearPending();
    }

    private static short[] sineWave(int sampleRate, int sampleCount, double freqHz, double amplitude) {
        short[] samples = new short[sampleCount];
        for (int i = 0; i < sampleCount; i++) {
            samples[i] = (short) Math.round(Math.sin(2.0 * Math.PI * freqHz * i / sampleRate) * amplitude);
        }
        return samples;
    }

    // -------------------------------------------------------------------------
    // 1. PreallocatedFrameSupplier: Zero-GC 20 ms double-buffered frame dispatch
    // -------------------------------------------------------------------------

    @Test
    void preallocatedFrameSupplierReusesDoubleBufferRingWithExactFidelityAndZeroPadding() {
        int fullFrames = 100;
        int tailSamples = 137;
        short[] pcm = new short[VoicePlaybackGuard.FRAME_SAMPLES * fullFrames + tailSamples];
        for (int i = 0; i < pcm.length; i++) {
            pcm[i] = (short) ((i * 37) % 12_000 - 6_000);
        }

        short[][] ring = PreallocatedFrameSupplier.allocateFrameRing();
        Assertions.assertEquals(2, ring.length);
        Assertions.assertEquals(VoicePlaybackGuard.FRAME_SAMPLES, ring[0].length);
        Assertions.assertEquals(VoicePlaybackGuard.FRAME_SAMPLES, ring[1].length);

        PreallocatedFrameSupplier supplier = PreallocatedFrameSupplier.createFrameSupplier(
                pcm, () -> true, new AtomicBoolean(false), 5, ring);

        for (int f = 0; f < fullFrames; f++) {
            short[] frame = supplier.get();
            Assertions.assertNotNull(frame);
            Assertions.assertSame(ring[f & 1], frame, "Frame " + f + " must reuse pre-allocated ring slot");
            int base = f * VoicePlaybackGuard.FRAME_SAMPLES;
            Assertions.assertEquals(pcm[base], frame[0]);
            Assertions.assertEquals(pcm[base + VoicePlaybackGuard.FRAME_SAMPLES - 1],
                    frame[VoicePlaybackGuard.FRAME_SAMPLES - 1]);
            Assertions.assertEquals(PcmWavCodec.computeRms(frame), supplier.lastFrameRms(), 1e-6);
        }

        // Final partial frame reuses ring slot and cleanly zero-pads trailing samples.
        short[] tailFrame = supplier.get();
        Assertions.assertNotNull(tailFrame);
        Assertions.assertSame(ring[fullFrames & 1], tailFrame);
        int tailBase = fullFrames * VoicePlaybackGuard.FRAME_SAMPLES;
        Assertions.assertEquals(pcm[tailBase], tailFrame[0]);
        Assertions.assertEquals(pcm[pcm.length - 1], tailFrame[tailSamples - 1]);
        for (int i = tailSamples; i < VoicePlaybackGuard.FRAME_SAMPLES; i++) {
            Assertions.assertEquals(0, tailFrame[i], "Expected zero-padding at index " + i);
        }
        Assertions.assertEquals(PcmWavCodec.computeRms(tailFrame), supplier.lastFrameRms(), 1e-6);

        // Clean termination.
        Assertions.assertNull(supplier.get());
        Assertions.assertEquals(fullFrames + 1, supplier.framesEmitted());
        Assertions.assertFalse(supplier.wasAborted());
    }

    @Test
    void preallocatedFrameSupplierHonorsListenerDropAbortSignalAndFeedsEchoTrack() {
        short[] pcm = sineWave(48_000, VoicePlaybackGuard.FRAME_SAMPLES * 10, 440.0, 6_000.0);
        short[][] ring = PreallocatedFrameSupplier.allocateFrameRing();

        // Zero listeners at start aborts immediately.
        PreallocatedFrameSupplier noListeners = PreallocatedFrameSupplier.createFrameSupplier(
                pcm, () -> false, new AtomicBoolean(false), 5, ring);
        Assertions.assertNull(noListeners.get());
        Assertions.assertEquals(0, noListeners.framesEmitted());
        Assertions.assertTrue(noListeners.wasAborted());

        // Mid-playback listener disconnect aborts on check interval boundary and updates echo track.
        EchoSuppressionGuard guard = new EchoSuppressionGuard();
        UUID companionId = UUID.randomUUID();
        AtomicLong clock = new AtomicLong(10_000L);
        guard.onPlaybackStart(companionId, 1L, clock.get());
        CompanionEchoTrack track = guard.getOrCreateTrack(companionId);

        AtomicBoolean listenersOnline = new AtomicBoolean(true);
        AtomicInteger checks = new AtomicInteger();
        PreallocatedFrameSupplier supplier = PreallocatedFrameSupplier.createFrameSupplier(
                pcm,
                () -> {
                    checks.incrementAndGet();
                    return listenersOnline.get();
                },
                new AtomicBoolean(false),
                3,
                ring,
                track,
                1L,
                clock::get);

        for (int i = 0; i < 3; i++) {
            short[] frame = supplier.get();
            Assertions.assertNotNull(frame);
            Assertions.assertSame(ring[i & 1], frame);
            clock.addAndGet(20L);
        }
        Assertions.assertEquals(1, checks.get());
        double expectedRms = 6_000.0 / Math.sqrt(2.0);
        Assertions.assertEquals(expectedRms, track.recentPeakRms(clock.get(), EchoSuppressionGuard.ECHO_WINDOW_MS), 40.0);

        listenersOnline.set(false);
        Assertions.assertNull(supplier.get());
        Assertions.assertEquals(2, checks.get());
        Assertions.assertEquals(3, supplier.framesEmitted());
        Assertions.assertTrue(supplier.wasAborted());
        Assertions.assertNull(supplier.get());
        Assertions.assertEquals(2, checks.get());

        // Immediate abort signal terminates before next listener check.
        AtomicBoolean abort = new AtomicBoolean(false);
        PreallocatedFrameSupplier aborted = PreallocatedFrameSupplier.createFrameSupplier(
                pcm, () -> true, abort, 100, ring);
        Assertions.assertNotNull(aborted.get());
        abort.set(true);
        Assertions.assertNull(aborted.get());
        Assertions.assertEquals(1, aborted.framesEmitted());
        Assertions.assertTrue(aborted.wasAborted());
    }

    // -------------------------------------------------------------------------
    // 2. ListenerIdCache: Zero-GC steady-state UUID list reuse
    // -------------------------------------------------------------------------

    @Test
    void listenerIdCacheReusesExactImmutableListInSteadyStateAndUpdatesOnChange() {
        ListenerIdCache cache = new ListenerIdCache();
        UUID azy = UUID.randomUUID();
        UUID scout = UUID.randomUUID();
        ArrayList<UUID> scratch = new ArrayList<>(4);

        Assertions.assertSame(List.of(), cache.resolve(scratch));

        scratch.add(azy);
        List<UUID> first = cache.resolve(scratch);
        Assertions.assertEquals(List.of(azy), first);
        Assertions.assertSame(first, cache.resolve(scratch), "Steady-state single listener must reuse exact List");

        scratch.add(scout);
        List<UUID> pair = cache.resolve(scratch);
        Assertions.assertEquals(List.of(azy, scout), pair);
        Assertions.assertSame(pair, cache.resolve(scratch), "Steady-state multi listener must reuse exact List");

        // Reorder invalidates and allocates fresh immutable list.
        scratch.clear();
        scratch.add(scout);
        scratch.add(azy);
        List<UUID> reordered = cache.resolve(scratch);
        Assertions.assertEquals(List.of(scout, azy), reordered);
        Assertions.assertNotSame(pair, reordered);
        Assertions.assertSame(reordered, cache.resolve(scratch));

        // Clear resets back to empty singleton.
        cache.clear();
        scratch.clear();
        Assertions.assertSame(List.of(), cache.resolve(scratch));
    }

    // -------------------------------------------------------------------------
    // 3. EchoSuppressionGuard: Tight self-speech & speaker-bleed suppression
    // -------------------------------------------------------------------------

    @Test
    void echoSuppressionGuardBlocksSelfSpeakerBargeInOffGraceWindowAndBleedWhileAllowingLoudBargeIn() {
        EchoSuppressionGuard guard = new EchoSuppressionGuard();
        UUID azy = UUID.randomUUID();
        UUID player = UUID.randomUUID();
        SpeakerDoubleTalkState dt = new SpeakerDoubleTalkState();

        long t = 10_000L;
        Assertions.assertFalse(guard.hasAnyActiveOrTail(t));
        Assertions.assertEquals(Decision.ALLOW,
                guard.evaluateForCompanion(player, azy, 800.0, 320.0, true, 700L, t, dt));

        // Start playback (gen = 1).
        guard.onPlaybackStart(azy, 1L, t);
        Assertions.assertTrue(guard.hasAnyActiveOrTail(t));
        Assertions.assertEquals(1, guard.activePlayingCount());

        // Self-speaker UUID is unconditionally blocked.
        Assertions.assertEquals(Decision.SUPPRESS_SELF_SPEAKER,
                guard.evaluateForCompanion(azy, azy, 10_000.0, 320.0, true, 0L, t, dt));

        // When barge-in is disabled, even extreme mic RMS is unconditionally suppressed.
        Assertions.assertEquals(Decision.SUPPRESS_BARGE_IN_DISABLED,
                guard.evaluateForCompanion(player, azy, 15_000.0, 320.0, false, 700L, t + 1_000L, dt));

        // Feed mastered TTS frames (~4500 RMS) during opening 700 ms grace window.
        for (int i = 0; i < 35; i++) {
            guard.recordPlaybackFrame(azy, 1L, 4_500.0, t);
            // Even very loud audio during grace window is suppressed.
            Assertions.assertEquals(Decision.SUPPRESS_GRACE_WINDOW,
                    guard.evaluateForCompanion(player, azy, 6_000.0, 320.0, true, 700L, t, dt));
            t += 20L;
        }

        // Past grace window (+700 ms): echo ceiling is max(1400, 320*2.5, 4500*0.65=2925) = 2925 RMS.
        // Speaker-to-mic bleed (2200 RMS) is suppressed indefinitely.
        for (int i = 0; i < 25; i++) {
            guard.recordPlaybackFrame(azy, 1L, 4_500.0, t);
            Assertions.assertEquals(Decision.SUPPRESS_ACTIVE_ECHO,
                    guard.evaluateForCompanion(player, azy, 2_200.0, 320.0, true, 700L, t, dt));
            t += 20L;
        }

        // Transient loud reflection spike (3 frames < 4 confirm frames) is STILL suppressed.
        for (int i = 0; i < EchoSuppressionGuard.DOUBLE_TALK_CONFIRM_FRAMES - 1; i++) {
            guard.recordPlaybackFrame(azy, 1L, 4_500.0, t);
            Assertions.assertEquals(Decision.SUPPRESS_ACTIVE_ECHO,
                    guard.evaluateForCompanion(player, azy, 5_000.0, 320.0, true, 700L, t, dt));
            t += 20L;
        }
        // Single quiet frame resets the double-talk counter.
        guard.recordPlaybackFrame(azy, 1L, 4_500.0, t);
        Assertions.assertEquals(Decision.SUPPRESS_ACTIVE_ECHO,
                guard.evaluateForCompanion(player, azy, 1_500.0, 320.0, true, 700L, t, dt));
        Assertions.assertEquals(0, dt.consecutiveStrongFrames());
        t += 20L;

        // Genuine sustained loud human barge-in (4 consecutive frames >= 2925 RMS) breaks through on frame 4!
        for (int i = 0; i < EchoSuppressionGuard.DOUBLE_TALK_CONFIRM_FRAMES - 1; i++) {
            guard.recordPlaybackFrame(azy, 1L, 4_500.0, t);
            Assertions.assertEquals(Decision.SUPPRESS_ACTIVE_ECHO,
                    guard.evaluateForCompanion(player, azy, 5_200.0, 320.0, true, 700L, t, dt));
            t += 20L;
        }
        guard.recordPlaybackFrame(azy, 1L, 4_500.0, t);
        Assertions.assertEquals(Decision.ALLOW,
                guard.evaluateForCompanion(player, azy, 5_200.0, 320.0, true, 700L, t, dt),
                "Sustained loud human speech must break through DTD for legitimate barge-in");

        // Hangover keeps gate open for slightly softer continuation syllables immediately after breakthrough.
        t += 20L;
        guard.recordPlaybackFrame(azy, 1L, 4_500.0, t);
        Assertions.assertEquals(Decision.ALLOW,
                guard.evaluateForCompanion(player, azy, 1_600.0, 320.0, true, 700L, t, dt));

        // Starting a brand-new clip (gen=2) must NOT inherit prior clip's double-talk hangover.
        long clip2Start = t + 20L;
        guard.onPlaybackStart(azy, 2L, clip2Start);
        guard.recordPlaybackFrame(azy, 2L, 4_500.0, clip2Start);
        Assertions.assertEquals(Decision.SUPPRESS_ACTIVE_ECHO,
                guard.evaluateForCompanion(player, azy, 1_600.0, 320.0, true, 0L, clip2Start + 20L, dt),
                "New playback clip must not inherit previous clip's double-talk hangover");
    }

    @Test
    void echoSuppressionGuardAbsorbsPostPlaybackTailHandlesStaleStopGenerationsAndCrossCompanionBleed() {
        EchoSuppressionGuard guard = new EchoSuppressionGuard();
        UUID azy = UUID.randomUUID();
        UUID player = UUID.randomUUID();
        SpeakerDoubleTalkState dt = new SpeakerDoubleTalkState();

        long t = 20_000L;
        guard.onPlaybackStart(azy, 1L, t);
        guard.recordPlaybackFrame(azy, 1L, 5_000.0, t);

        // Clip 2 replaces Clip 1; late onPlaybackStop(gen=1) must NEVER clear Clip 2's active protection!
        guard.onPlaybackStart(azy, 2L, t + 40L);
        guard.recordPlaybackFrame(azy, 2L, 5_000.0, t + 60L);
        guard.onPlaybackStop(azy, 1L, t + 80L);
        Assertions.assertTrue(guard.getOrCreateTrack(azy).isPlaying(),
                "Stale generation stop callback must not disarm newer playback");
        Assertions.assertEquals(1, guard.activePlayingCount());

        // Stop Clip 2 at t = 20_200 -> enters 450 ms post-playback acoustic echo tail.
        long stopTime = t + 200L;
        guard.onPlaybackStop(azy, 2L, stopTime);
        Assertions.assertFalse(guard.getOrCreateTrack(azy).isPlaying());
        Assertions.assertEquals(0, guard.activePlayingCount());
        Assertions.assertTrue(guard.hasAnyActiveOrTail(stopTime + 100L));

        // During hard tail (0..220 ms): speaker bleed (2000 RMS) is suppressed.
        Assertions.assertEquals(Decision.SUPPRESS_POST_TAIL_ECHO,
                guard.evaluateForCompanion(player, azy, 2_000.0, 320.0, true, 700L, stopTime + 100L, dt));

        // During decaying tail (220..450 ms): lingering reverb (900 RMS) is still suppressed.
        Assertions.assertEquals(Decision.SUPPRESS_POST_TAIL_ECHO,
                guard.evaluateForCompanion(player, azy, 900.0, 320.0, true, 700L, stopTime + 350L, dt));

        // Once 450 ms tail expires: O(1) fast-path disarms and normal speech (600 RMS) is immediately allowed!
        long afterTail = stopTime + EchoSuppressionGuard.ECHO_TAIL_SUPPRESSION_MS;
        Assertions.assertFalse(guard.hasAnyActiveOrTail(afterTail));
        Assertions.assertEquals(Decision.ALLOW,
                guard.evaluateForCompanion(player, azy, 600.0, 320.0, true, 700L, afterTail, dt));

        // Cross-companion speaker-bleed guard: silent companion nearby ignores Azy's speaker bleed
        // while not double-incrementing frameKey across multiple companions in the same 20 ms frame.
        dt.reset();
        long frameSeq = 1L;
        Assertions.assertTrue(guard.isSuppressedByCrossCompanionEcho(
                1_800.0, 320.0, 5_000.0, false, afterTail + 20L, frameSeq, dt));
        // Repeated evaluation on the SAME frameSeq with strong speech increments count only once!
        frameSeq = 2L;
        Assertions.assertTrue(guard.isSuppressedByCrossCompanionEcho(
                5_000.0, 320.0, 5_000.0, false, afterTail + 40L, frameSeq, dt));
        Assertions.assertTrue(guard.isSuppressedByCrossCompanionEcho(
                5_000.0, 320.0, 5_000.0, false, afterTail + 40L, frameSeq, dt));
        Assertions.assertEquals(1, dt.consecutiveStrongFrames(),
                "Multiple companions evaluated on the same 20 ms packet must not double-count double-talk frames");

        // abortBeforeStart cleanly resets playing count without triggering a phantom echo tail.
        UUID scout = UUID.randomUUID();
        guard.onPlaybackStart(scout, 7L, afterTail + 100L);
        Assertions.assertEquals(1, guard.activePlayingCount());
        guard.abortBeforeStart(scout, 7L);
        Assertions.assertEquals(0, guard.activePlayingCount());
        Assertions.assertFalse(guard.getOrCreateTrack(scout).isPlaying());
    }

    @Test
    void echoGuardAndPreallocatedSupplierPreventSelfHearingAndVadPollutionEndToEnd() {
        // Simulate Azy speaking 1.2 s of mastered 48 kHz TTS while 35% speaker bleed feeds back into player mic.
        short[] ttsPcm = VoiceAudioDsp.masterForPlayback(
                sineWave(48_000, 48_000 + 9_600, 380.0, 7_000.0), 1.0f);
        short[][] ring = PreallocatedFrameSupplier.allocateFrameRing();

        EchoSuppressionGuard guard = new EchoSuppressionGuard();
        VoiceUtteranceBuffer vadBuffer = new VoiceUtteranceBuffer();
        UUID azy = UUID.randomUUID();
        UUID player = UUID.randomUUID();
        SpeakerDoubleTalkState dt = new SpeakerDoubleTalkState();

        AtomicLong clock = new AtomicLong(50_000L);
        guard.onPlaybackStart(azy, 1L, clock.get());
        CompanionEchoTrack track = guard.getOrCreateTrack(azy);
        PreallocatedFrameSupplier supplier = PreallocatedFrameSupplier.createFrameSupplier(
                ttsPcm, () -> true, new AtomicBoolean(false), 5, ring, track, 1L, clock::get);

        short[] micBleed = new short[VoicePlaybackGuard.FRAME_SAMPLES];
        List<UUID> targets = List.of(azy);
        int suppressedCount = 0;

        // Play entire clip while feeding 35% attenuated TTS bleed (~1400 RMS, >4x normal 320 RMS VAD onset).
        short[] outFrame;
        while ((outFrame = supplier.get()) != null) {
            for (int i = 0; i < outFrame.length; i++) {
                micBleed[i] = (short) (outFrame[i] * 0.35);
            }
            double micRms = PcmWavCodec.computeRms(micBleed);
            double onset = vadBuffer.getOnsetThreshold(player);
            Decision decision = guard.evaluateForCompanion(
                    player, azy, micRms, onset, true, CompanionVoiceManager.DEFAULT_BARGE_IN_GRACE_MS,
                    clock.get(), dt);
            if (decision == Decision.ALLOW) {
                Optional<VoiceUtteranceBuffer.CompletedUtterance> u =
                        vadBuffer.pushFrame(player, "Player", micBleed, false, targets, clock.get());
                Assertions.assertTrue(u.isEmpty(), "Azy must never emit an utterance from her own TTS bleed");
            } else {
                suppressedCount++;
            }
            clock.addAndGet(20L);
        }
        guard.onPlaybackStop(azy, 1L, clock.get());

        // Also feed 12 frames (240 ms) of post-playback acoustic echo bleed.
        for (int i = 0; i < 12; i++) {
            double micRms = PcmWavCodec.computeRms(micBleed);
            Decision decision = guard.evaluateForCompanion(
                    player, azy, micRms, vadBuffer.getOnsetThreshold(player), true,
                    CompanionVoiceManager.DEFAULT_BARGE_IN_GRACE_MS, clock.get(), dt);
            Assertions.assertNotEquals(Decision.ALLOW, decision, "Post-playback echo bleed must be suppressed");
            suppressedCount++;
            clock.addAndGet(20L);
        }

        Assertions.assertTrue(suppressedCount > 50, "Expected TTS & tail frames to be suppressed, got " + suppressedCount);
        Assertions.assertEquals(0, vadBuffer.activeSpeakerCount(), "Self-speech must never start a VAD utterance");
        Assertions.assertEquals(0.0, vadBuffer.getNoiseFloor(player), 1e-6,
                "Suppressed TTS bleed must never corrupt speaker's adaptive VAD noise floor");

        // After echo tail expires, normal human speech is captured cleanly!
        clock.addAndGet(EchoSuppressionGuard.ECHO_TAIL_SUPPRESSION_MS);
        short[] humanSpeech = sineWave(48_000, VoicePlaybackGuard.FRAME_SAMPLES, 320.0, 2_400.0);
        for (int i = 0; i < 20; i++) { // 400 ms speech
            double rms = PcmWavCodec.computeRms(humanSpeech);
            Assertions.assertEquals(Decision.ALLOW,
                    guard.evaluateForCompanion(player, azy, rms, vadBuffer.getOnsetThreshold(player),
                            true, CompanionVoiceManager.DEFAULT_BARGE_IN_GRACE_MS, clock.get(), dt));
            vadBuffer.pushFrame(player, "Player", humanSpeech, false, targets, clock.get());
            clock.addAndGet(20L);
        }
        Optional<VoiceUtteranceBuffer.CompletedUtterance> flushed = vadBuffer.flushPlayer(player, clock.get());
        Assertions.assertTrue(flushed.isPresent(), "Human speech after echo tail must capture cleanly");
    }

    // -------------------------------------------------------------------------
    // 4. CompanionChatRouter: Zero-alloc routing, mention spans & prefix trie
    // -------------------------------------------------------------------------

    @Test
    void chatRouterZeroAllocMentionSpanGenericAliasTargetMatchAndStripMentionsParity() {
        // Fast-path clean strings return exact same String reference (0 allocation).
        String clean1 = "seguimi";
        String clean2 = "mine 12 diamond ore";
        String clean3 = "hello @ world";
        Assertions.assertSame(clean1, CompanionChatRouter.stripMentions(clean1));
        Assertions.assertSame(clean2, CompanionChatRouter.stripMentions(clean2));
        Assertions.assertSame(clean3, CompanionChatRouter.stripMentions(clean3));

        // Zero-alloc span scanning & generic alias / target matching.
        String msg = "hey @Kaira_01 follow me";
        long span = CompanionChatRouter.findMentionSpan(msg);
        Assertions.assertTrue(span >= 0L);
        int start = CompanionChatRouter.spanStart(span);
        int end = CompanionChatRouter.spanEnd(span);
        Assertions.assertEquals("Kaira_01", msg.substring(start, end));
        Assertions.assertTrue(CompanionChatRouter.matchesMentionTarget("kaira_01", msg, start, end));
        Assertions.assertFalse(CompanionChatRouter.matchesMentionTarget("kaira", msg, start, end));
        Assertions.assertFalse(CompanionChatRouter.isGenericMentionAlias(msg, start, end));

        for (String alias : new String[]{"@ai hi", "@AI hi", "@MiNd status", "@COMPANION stop"}) {
            long s = CompanionChatRouter.findMentionSpan(alias);
            Assertions.assertTrue(s >= 0L);
            Assertions.assertTrue(CompanionChatRouter.isGenericMentionAlias(
                    alias, CompanionChatRouter.spanStart(s), CompanionChatRouter.spanEnd(s)), alias);
        }
        Assertions.assertEquals(-1L, CompanionChatRouter.findMentionSpan("no mention here"));
        Assertions.assertEquals(-1L, CompanionChatRouter.findMentionSpan("bare @ sign only @"));
        Assertions.assertEquals("kaira", CompanionChatRouter.extractMention("bare @ then @kaira!"));

        // Exhaustive byte-for-byte parity between optimized stripMentions and legacy regex pipeline.
        String[] samples = {
                "", "   ", "@kaira", "@kaira   seguimi", "@kaira@scout hi",
                "a@foo b", "a  @foo  b", "hello @ world", "a@foo\tb\nc",
                "  @AI  \t  scava   16   ferro  ", "\u0001 @kaira hi \u0002",
                "email@domain.com check", "@a @b @c", "normal chat message",
                "trailing space ", " leading space", "double  space"
        };
        for (String sample : samples) {
            String legacy = LEGACY_MENTION.matcher(sample).replaceAll("").replaceAll("\\s+", " ").trim();
            Assertions.assertEquals(legacy, CompanionChatRouter.stripMentions(sample),
                    "stripMentions mismatch for: [" + sample + "]");
        }
        Assertions.assertEquals("", CompanionChatRouter.stripMentions(null));
    }

    @Test
    void chatRouterPrefixTriePreservesAll19IntentPrecedencesBoundariesCaseAndFillers() {
        // Priority precedence tests.
        Assertions.assertEquals(Intent.AUDIT, CompanionChatRouter.parseIntent("controlla prestazioni tps").intent());
        Assertions.assertEquals("it", CompanionChatRouter.parseIntent("controlla prestazioni tps").language());
        Assertions.assertEquals(Intent.FOLLOW, CompanionChatRouter.parseIntent("vieni con me").intent());
        Assertions.assertEquals(Intent.STOP, CompanionChatRouter.parseIntent("ferma tutto adesso").intent());
        Assertions.assertEquals(Intent.CHOP, CompanionChatRouter.parseIntent("taglia legna 15").intent());
        Assertions.assertEquals(Intent.CHOP, CompanionChatRouter.parseIntent("taglia 5").intent());
        Assertions.assertEquals(Intent.STATUS, CompanionChatRouter.parseIntent("info").intent());

        // Word-boundary protection: substrings inside larger words MUST NOT false-trigger!
        Assertions.assertEquals(Intent.UNKNOWN, CompanionChatRouter.parseIntent("unstoppable hero").intent());
        Assertions.assertEquals(Intent.UNKNOWN, CompanionChatRouter.parseIntent("information desk").intent());
        Assertions.assertEquals(Intent.UNKNOWN, CompanionChatRouter.parseIntent("http link").intent());
        Assertions.assertEquals(Intent.UNKNOWN, CompanionChatRouter.parseIntent("inventorying stuff").intent());
        Assertions.assertEquals(Intent.UNKNOWN, CompanionChatRouter.parseIntent("chopping board").intent());
        Assertions.assertEquals(Intent.UNKNOWN, CompanionChatRouter.parseIntent("crafting").intent());

        // Mixed-case & uppercase commands + localized block/entity mapping + filler stripping.
        ParsedIntent mineUpper = CompanionChatRouter.parseIntent("@SCOUT SCAVA DI 16 FERRO PER FAVORE");
        Assertions.assertEquals(Intent.MINE, mineUpper.intent());
        Assertions.assertEquals("SCOUT", mineUpper.mention());
        Assertions.assertEquals("it", mineUpper.language());
        Assertions.assertEquals(16, mineUpper.count());
        Assertions.assertEquals("iron_ore", mineUpper.target());

        ParsedIntent giveEn = CompanionChatRouter.parseIntent("@Kaira GIVE ME SOME 4 TORCHES PLEASE");
        Assertions.assertEquals(Intent.GIVE, giveEn.intent());
        Assertions.assertEquals("en", giveEn.language());
        Assertions.assertEquals(4, giveEn.count());
        Assertions.assertEquals("torch", giveEn.target());

        ParsedIntent attackIt = CompanionChatRouter.parseIntent("ATTACCA SCHELETRO");
        Assertions.assertEquals(Intent.ATTACK, attackIt.intent());
        Assertions.assertEquals("skeleton", attackIt.target());
        Assertions.assertEquals("it", attackIt.language());

        ParsedIntent inspectUpper = CompanionChatRouter.parseIntent("INSPECT Furnace");
        Assertions.assertEquals(Intent.INSPECT, inspectUpper.intent());
        Assertions.assertEquals("furnace", inspectUpper.target());

        // 4-digit numbers and attached digits are NOT parsed by \b\d{1,3}\b.
        Assertions.assertEquals(0, CompanionChatRouter.parseIntent("mine 1234 iron").count());
        Assertions.assertEquals(0, CompanionChatRouter.parseIntent("mine a12 iron").count());
        Assertions.assertEquals(0, CompanionChatRouter.parseIntent("mine 12a iron").count());
        Assertions.assertEquals(99, CompanionChatRouter.parseIntent("mine 99, iron").count());
        Assertions.assertEquals("iron_ore", CompanionChatRouter.parseIntent("mine 16 iron").target());
        Assertions.assertEquals("1234_iron", CompanionChatRouter.parseIntent("mine 1234 iron").target());

        // Pending fallback tick fast-path when empty.
        CompanionChatRouter.clearPending();
        Assertions.assertEquals(0, CompanionChatRouter.pendingFallbackCount());
        Assertions.assertEquals(0, CompanionChatRouter.tickPendingFallbacks(System.currentTimeMillis()));
        CompanionChatRouter.notifyExternalReply(UUID.randomUUID());
        Assertions.assertEquals(0, CompanionChatRouter.pendingFallbackCount());
    }

    // -------------------------------------------------------------------------
    // 5. Strict OP-only enforcement & pure-Java bytecode isolation
    // -------------------------------------------------------------------------

    @Test
    void opOnlyPolicyPreservedAndNestedHelpersStayFreeOfVoicechatAndMinecraftBytecode() throws Exception {
        // Nested helpers inside OalgoMindVoicechatPlugin must have 0 SVC, 0 MC, and 0 FBX bytecode refs.
        Class<?>[] pureNested = {
                PreallocatedFrameSupplier.class,
                ListenerIdCache.class,
                EchoSuppressionGuard.class,
                CompanionEchoTrack.class,
                SpeakerDoubleTalkState.class
        };
        for (Class<?> cls : pureNested) {
            String res = cls.getName().replace('.', '/') + ".class";
            try (InputStream in = cls.getClassLoader().getResourceAsStream(res)) {
                Assertions.assertNotNull(in, "Missing class resource: " + res);
                String raw = new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
                Assertions.assertFalse(raw.contains("de/maxhenkel/voicechat"),
                        cls.getName() + " must contain ZERO voicechat bytecode refs");
                Assertions.assertFalse(raw.contains("net/minecraft/"),
                        cls.getName() + " must contain ZERO Minecraft bytecode refs");
                Assertions.assertFalse(raw.contains("dev/fbxskins/"),
                        cls.getName() + " must contain ZERO FBXCraft bytecode refs");
            }
        }

        // Source-level OP-only enforcement verification in both target classes.
        Path voiceSrc = Path.of("src", "main", "java", "com", "oalgocraft", "mind",
                "companion", "voice", "OalgoMindVoicechatPlugin.java");
        Path chatSrc = Path.of("src", "main", "java", "com", "oalgocraft", "mind",
                "companion", "ai", "CompanionChatRouter.java");
        if (Files.isRegularFile(voiceSrc) && Files.isRegularFile(chatSrc)) {
            String vText = Files.readString(voiceSrc, StandardCharsets.UTF_8);
            String cText = Files.readString(chatSrc, StandardCharsets.UTF_8);
            Assertions.assertTrue(vText.contains("CompanionManager.isAuthorizedForAi(mcPlayer)"),
                    "OalgoMindVoicechatPlugin must strictly enforce OP-only authorization on every packet");
            Assertions.assertTrue(vText.contains("CompanionManager.isAuthorizedForAi(speaker)"),
                    "OalgoMindVoicechatPlugin must keep defense-in-depth OP check in listener resolution");
            Assertions.assertTrue(cText.contains("CompanionManager.isAuthorizedForAi(sender)"),
                    "CompanionChatRouter must strictly enforce OP-only authorization on chat & orders");
        }
    }
}
