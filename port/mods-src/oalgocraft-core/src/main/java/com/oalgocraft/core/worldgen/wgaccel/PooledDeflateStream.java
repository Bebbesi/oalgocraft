package com.oalgocraft.core.worldgen.wgaccel;

import java.io.IOException;
import java.io.OutputStream;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.zip.Deflater;

/**
 * Pooled zlib deflater stream for {@code RegionFileVersion.VERSION_DEFLATE} chunk saving
 * (adapted from MIT-licensed Arona74/wgaccel and upgraded in Wave 2A to also pool the
 * 16 KiB deflate buffer + 64 KiB staging buffer per slot, eliminating 80 KiB/chunk churn).
 *
 * <p>Produces 100% standard RFC 1950 zlib streams readable by any Minecraft version.
 *
 * <p>Kill-switch: {@code -Doalgocraft.wgaccel.deflate=false}
 */
public final class PooledDeflateStream {
    private static final int MAX_POOLED = 64;
    private static final int DEFLATER_BUF_BYTES = 16 * 1024;
    private static final int BUFFERED_BYTES = 64 * 1024;

    private static final class DeflateSlot {
        final Deflater deflater = new Deflater(Deflater.BEST_SPEED);
        final byte[] deflateBuf = new byte[DEFLATER_BUF_BYTES];
        final byte[] stageBuf = new byte[BUFFERED_BYTES];
    }

    private static final ConcurrentLinkedQueue<DeflateSlot> POOL = new ConcurrentLinkedQueue<>();
    private static final AtomicInteger POOLED_COUNT = new AtomicInteger();

    private PooledDeflateStream() {}

    public static boolean isEnabled() {
        return !"false".equalsIgnoreCase(System.getProperty("oalgocraft.wgaccel.deflate", "true"));
    }

    public static int pooledCount() {
        return POOLED_COUNT.get();
    }

    public static OutputStream wrap(OutputStream out) {
        DeflateSlot pooled = POOL.poll();
        final DeflateSlot slot;
        if (pooled != null) {
            POOLED_COUNT.decrementAndGet();
            slot = pooled;
        } else {
            slot = new DeflateSlot();
        }
        return new PooledDeflateOutputStream(out, slot);
    }

    private static final class PooledDeflateOutputStream extends OutputStream {
        private final OutputStream out;
        private final DeflateSlot slot;
        private int staged;
        private boolean closed;

        PooledDeflateOutputStream(OutputStream out, DeflateSlot slot) {
            this.out = out;
            this.slot = slot;
        }

        @Override
        public void write(int b) throws IOException {
            if (this.closed) {
                throw new IOException("Stream closed");
            }
            if (this.staged >= this.slot.stageBuf.length) {
                flushStage();
            }
            this.slot.stageBuf[this.staged++] = (byte) b;
        }

        @Override
        public void write(byte[] b, int off, int len) throws IOException {
            if (this.closed) {
                throw new IOException("Stream closed");
            }
            if ((off | len | (b.length - (len + off)) | (off + len)) < 0) {
                throw new IndexOutOfBoundsException();
            }
            if (len == 0) {
                return;
            }
            byte[] stage = this.slot.stageBuf;
            if (len >= stage.length) {
                flushStage();
                deflateBytes(b, off, len);
                return;
            }
            if (len > stage.length - this.staged) {
                flushStage();
            }
            System.arraycopy(b, off, stage, this.staged, len);
            this.staged += len;
        }

        private void flushStage() throws IOException {
            if (this.staged > 0) {
                deflateBytes(this.slot.stageBuf, 0, this.staged);
                this.staged = 0;
            }
        }

        private void deflateBytes(byte[] data, int off, int len) throws IOException {
            Deflater def = this.slot.deflater;
            byte[] buf = this.slot.deflateBuf;
            def.setInput(data, off, len);
            while (!def.needsInput()) {
                int n = def.deflate(buf, 0, buf.length);
                if (n > 0) {
                    this.out.write(buf, 0, n);
                }
            }
        }

        @Override
        public void flush() throws IOException {
            if (!this.closed) {
                flushStage();
                this.out.flush();
            }
        }

        @Override
        public void close() throws IOException {
            if (this.closed) {
                return;
            }
            this.closed = true;
            boolean finished = false;
            try {
                flushStage();
                Deflater def = this.slot.deflater;
                byte[] buf = this.slot.deflateBuf;
                if (!def.finished()) {
                    def.finish();
                    while (!def.finished()) {
                        int n = def.deflate(buf, 0, buf.length);
                        if (n > 0) {
                            this.out.write(buf, 0, n);
                        }
                    }
                }
                this.out.flush();
                this.out.close();
                finished = true;
            } finally {
                if (finished && POOLED_COUNT.incrementAndGet() <= MAX_POOLED) {
                    this.slot.deflater.reset();
                    POOL.add(this.slot);
                } else {
                    if (finished) {
                        POOLED_COUNT.decrementAndGet();
                    }
                    this.slot.deflater.end();
                }
            }
        }
    }
}
