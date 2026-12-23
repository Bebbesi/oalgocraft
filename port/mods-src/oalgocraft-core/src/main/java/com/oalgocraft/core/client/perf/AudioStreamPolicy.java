package com.oalgocraft.core.client.perf;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.perf.OalgoPerfFlags;
import java.io.IOException;
import java.io.InputStream;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.client.resources.sounds.Sound;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.Resource;
import net.minecraft.server.packs.resources.ResourceProvider;

/**
 * Promotes large unstreamed OGG assets ({@code >= 256 KiB} compressed by default) to OpenAL
 * streaming playback so multi-minute boss themes and music discs do not decode into tens of
 * megabytes of permanent uncompressed 16-bit PCM inside {@code SoundBufferLibrary.cache}.
 *
 * <p>Probing happens lazily at most once per unique played sound resource and stops reading as
 * soon as the threshold is reached (no Vorbis decoding, zero boot-time overhead).
 */
public final class AudioStreamPolicy {
    private static final int PROBE_BUFFER_BYTES = 8192;
    private static final ConcurrentHashMap<Identifier, Boolean> STREAM_CACHE = new ConcurrentHashMap<>();
    private static final AtomicInteger PROMOTED_COUNT = new AtomicInteger();

    private AudioStreamPolicy() {}

    public static boolean shouldForceStream(Sound sound, ResourceProvider resourceProvider) {
        if (!OalgoPerfFlags.AUTO_STREAM_LARGE_AUDIO || sound == null || resourceProvider == null) {
            return false;
        }
        if (sound.shouldStream()) {
            return true;
        }
        Identifier path = sound.getPath();
        if (path == null) {
            return false;
        }
        return shouldForceStreamPath(path, resourceProvider, OalgoPerfFlags.AUDIO_STREAM_THRESHOLD_BYTES);
    }

    static boolean shouldForceStreamPath(
            Identifier path, ResourceProvider resourceProvider, long thresholdBytes) {
        Boolean cached = STREAM_CACHE.get(path);
        if (cached != null) {
            return cached;
        }
        boolean promote = probeExceedsThreshold(path, resourceProvider, thresholdBytes);
        Boolean prev = STREAM_CACHE.putIfAbsent(path, promote);
        if (prev == null && promote) {
            int count = PROMOTED_COUNT.incrementAndGet();
            if (count <= 16 || (count % 25) == 0) {
                OalgoCraft.LOG.info(
                        "[oalgocraft-perf] Auto-streaming large audio '{}' (>= {} KiB compressed OGG; promoted #{})",
                        path,
                        thresholdBytes / 1024L,
                        count);
            }
        }
        return prev != null ? prev : promote;
    }

    static boolean probeExceedsThreshold(
            Identifier path, ResourceProvider resourceProvider, long thresholdBytes) {
        if (thresholdBytes <= 0L) {
            return true;
        }
        try {
            Optional<Resource> resOpt = resourceProvider.getResource(path);
            if (resOpt.isEmpty()) {
                return false;
            }
            try (InputStream in = resOpt.get().open()) {
                return exceedsThreshold(in, thresholdBytes);
            }
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean exceedsThreshold(InputStream in, long thresholdBytes) throws IOException {
        if (in == null) {
            return false;
        }
        if (thresholdBytes <= 0L) {
            return true;
        }
        long total = 0L;
        byte[] buf = new byte[PROBE_BUFFER_BYTES];
        while (total < thresholdBytes) {
            int want = (int) Math.min(buf.length, thresholdBytes - total);
            int read = in.read(buf, 0, want);
            if (read < 0) {
                return false;
            }
            total += read;
        }
        return true;
    }

    public static void clearCache() {
        STREAM_CACHE.clear();
        PROMOTED_COUNT.set(0);
    }

    public static int cacheSize() {
        return STREAM_CACHE.size();
    }

    public static int promotedCount() {
        return PROMOTED_COUNT.get();
    }
}
