package com.oalgocraft.mind.companion.voice;

import java.util.Arrays;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BooleanSupplier;
import java.util.function.Supplier;

/**
 * Pure-Java playback gating helpers for companion Simple Voice Chat audio output.
 *
 * <p>Kept strictly free of {@code de.maxhenkel.voicechat.*} imports so unit tests and
 * non-SVC environments can exercise every guard deterministically.</p>
 */
public final class VoicePlaybackGuard {
    /** Simple Voice Chat 20 ms mono frame size at 48 kHz. */
    public static final int FRAME_SAMPLES = 960;

    /**
     * Simple Voice Chat wire cap for {@code PlayerSoundPacket} category strings
     * ({@code FriendlyByteBuf.writeUtf(category, 16)}).
     */
    public static final int MAX_VOLUME_CATEGORY_LENGTH = 16;

    /**
     * Default cadence (in 20 ms audio frames) for re-checking active voicechat listeners
     * during playback: 5 frames = 100 ms.
     */
    public static final int DEFAULT_LISTENER_CHECK_INTERVAL_FRAMES = 5;

    private VoicePlaybackGuard() {
    }

    /**
     * Returns {@code true} only when a player's Simple Voice Chat connection is fully
     * connected over UDP, compatible/installed on the client, and not disabled.
     */
    public static boolean isListenerReady(boolean connected, boolean installed, boolean disabled) {
        return connected && installed && !disabled;
    }

    /**
     * Computes the effective broadcast lookup radius matching Simple Voice Chat's
     * {@code Server#getBroadcastRange(float)} semantics:
     * {@code max(apiBroadcastRange, voiceChatDistance + 1, channelDistance)}.
     */
    public static double effectiveBroadcastRange(
            double apiBroadcastRange,
            double voiceChatDistance,
            double channelDistance
    ) {
        double safeBroadcast = Double.isFinite(apiBroadcastRange) && apiBroadcastRange > 0.0
                ? apiBroadcastRange
                : 0.0;
        double safeVoiceDist = Double.isFinite(voiceChatDistance) && voiceChatDistance > 0.0
                ? voiceChatDistance + 1.0
                : 0.0;
        double safeChannelDist = Double.isFinite(channelDistance) && channelDistance > 0.0
                ? channelDistance
                : 0.0;
        return Math.max(Math.max(safeBroadcast, safeVoiceDist), safeChannelDist);
    }

    /**
     * Normalizes a Simple Voice Chat volume category identifier so it is guaranteed to satisfy
     * the {@code [a-z0-9_]{1,16}} wire limit enforced by {@code PlayerSoundPacket#toBytes}.
     * Returns {@code null} if {@code categoryId} is null or produces an empty identifier.
     */
    public static String sanitizeVolumeCategory(String categoryId) {
        if (categoryId == null || categoryId.isBlank()) {
            return null;
        }
        String lower = categoryId.trim().toLowerCase(Locale.ROOT);
        StringBuilder sb = new StringBuilder(MAX_VOLUME_CATEGORY_LENGTH);
        for (int i = 0; i < lower.length() && sb.length() < MAX_VOLUME_CATEGORY_LENGTH; i++) {
            char c = lower.charAt(i);
            if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_') {
                sb.append(c);
            }
        }
        return sb.isEmpty() ? null : sb.toString();
    }

    /**
     * Creates a bounded 960-sample frame supplier for Simple Voice Chat's {@code AudioPlayer}
     * that aborts playback cleanly (returning {@code null}) whenever {@code abortSignal} is set
     * or {@code hasConnectedListeners} becomes {@code false}.
     */
    public static GatedPcmFrameSupplier createFrameSupplier(
            short[] pcm48k,
            BooleanSupplier hasConnectedListeners,
            AtomicBoolean abortSignal,
            int checkIntervalFrames
    ) {
        return new GatedPcmFrameSupplier(pcm48k, hasConnectedListeners, abortSignal, checkIntervalFrames);
    }

    /**
     * Pull-based 20 ms PCM frame supplier with periodic active-listener gating and immediate
     * external cancellation.
     */
    public static final class GatedPcmFrameSupplier implements Supplier<short[]> {
        private final short[] pcm48k;
        private final BooleanSupplier hasConnectedListeners;
        private final AtomicBoolean abortSignal;
        private final int checkIntervalFrames;
        private int offset;
        private int framesEmitted;
        private boolean aborted;

        GatedPcmFrameSupplier(
                short[] pcm48k,
                BooleanSupplier hasConnectedListeners,
                AtomicBoolean abortSignal,
                int checkIntervalFrames
        ) {
            this.pcm48k = pcm48k == null ? new short[0] : pcm48k;
            this.hasConnectedListeners = hasConnectedListeners;
            this.abortSignal = abortSignal;
            this.checkIntervalFrames = Math.max(1, checkIntervalFrames);
        }

        @Override
        public short[] get() {
            if (aborted || offset >= pcm48k.length) {
                return null;
            }
            if (abortSignal != null && abortSignal.get()) {
                aborted = true;
                return null;
            }
            if (hasConnectedListeners != null && (framesEmitted % checkIntervalFrames) == 0) {
                boolean active;
                try {
                    active = hasConnectedListeners.getAsBoolean();
                } catch (Exception ignored) {
                    active = false;
                }
                if (!active) {
                    aborted = true;
                    return null;
                }
            }

            int remaining = pcm48k.length - offset;
            short[] frame;
            if (remaining >= FRAME_SAMPLES) {
                frame = Arrays.copyOfRange(pcm48k, offset, offset + FRAME_SAMPLES);
                offset += FRAME_SAMPLES;
            } else {
                frame = new short[FRAME_SAMPLES];
                System.arraycopy(pcm48k, offset, frame, 0, remaining);
                offset = pcm48k.length;
            }
            framesEmitted++;
            return frame;
        }

        public int framesEmitted() {
            return framesEmitted;
        }

        public boolean wasAborted() {
            return aborted;
        }
    }
}
