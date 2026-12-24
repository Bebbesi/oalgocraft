package com.oalgocraft.core.worldgen.wgaccel;

import java.io.BufferedOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.zip.Deflater;
import java.util.zip.DeflaterOutputStream;

/**
 * Pooled zlib deflater stream for {@code RegionFileVersion.VERSION_DEFLATE} chunk saving
 * (adapted from MIT-licensed Arona74/wgaccel).
 *
 * <p>Uses a 64 KB {@link BufferedOutputStream} + 16 KB {@link DeflaterOutputStream} backed by
 * a bounded pool (max 64) of {@link Deflater#BEST_SPEED} deflaters, eliminating per-chunk
 * native {@code deflateInit}/{@code deflateEnd} churn and tiny 8-byte native writes while
 * producing 100% standard RFC 1950 zlib streams readable by any Minecraft version.
 *
 * <p>Kill-switch: {@code -Doalgocraft.wgaccel.deflate=false}
 */
public final class PooledDeflateStream {
    private static final int MAX_POOLED = 64;
    private static final int DEFLATER_BUF_BYTES = 16 * 1024;
    private static final int BUFFERED_BYTES = 64 * 1024;

    private static final ConcurrentLinkedQueue<Deflater> POOL = new ConcurrentLinkedQueue<>();
    private static final AtomicInteger POOLED_COUNT = new AtomicInteger();

    private PooledDeflateStream() {}

    public static boolean isEnabled() {
        return !"false".equalsIgnoreCase(System.getProperty("oalgocraft.wgaccel.deflate", "true"));
    }

    public static int pooledCount() {
        return POOLED_COUNT.get();
    }

    public static OutputStream wrap(OutputStream out) {
        Deflater pooled = POOL.poll();
        final Deflater deflater;
        if (pooled != null) {
            POOLED_COUNT.decrementAndGet();
            deflater = pooled;
        } else {
            deflater = new Deflater(Deflater.BEST_SPEED);
        }

        DeflaterOutputStream deflating = new DeflaterOutputStream(out, deflater, DEFLATER_BUF_BYTES) {
            private boolean released;

            @Override
            public void close() throws IOException {
                boolean finished = false;
                try {
                    super.close();
                    finished = true;
                } finally {
                    if (!this.released) {
                        this.released = true;
                        if (finished && POOLED_COUNT.incrementAndGet() <= MAX_POOLED) {
                            deflater.reset();
                            POOL.add(deflater);
                        } else {
                            if (finished) {
                                POOLED_COUNT.decrementAndGet();
                            }
                            deflater.end();
                        }
                    }
                }
            }
        };
        return new BufferedOutputStream(deflating, BUFFERED_BYTES);
    }
}
