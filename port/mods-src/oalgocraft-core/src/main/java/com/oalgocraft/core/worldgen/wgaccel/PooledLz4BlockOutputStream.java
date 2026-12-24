package com.oalgocraft.core.worldgen.wgaccel;

import net.jpountz.lz4.LZ4Compressor;
import net.jpountz.lz4.LZ4Factory;
import net.jpountz.xxhash.XXHashFactory;

import java.io.IOException;
import java.io.OutputStream;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.zip.Checksum;

/**
 * Pooled LZ4 block output stream for {@code RegionFileVersion.VERSION_LZ4} chunk saving.
 *
 * <p>Eliminates per-chunk {@code LZ4BlockOutputStream} 128 KiB {@code byte[]} buffer churn
 * ({@code 64 KiB} uncompressed + {@code ~64 KiB} compressed) in {@code IO-Worker} threads
 * by recycling slots through a bounded pool (max 64) while producing 100% wire-identical
 * {@code LZ4BlockOutputStream} streams readable by {@code net.jpountz.lz4.LZ4BlockInputStream}.
 *
 * <p>Kill-switch: {@code -Doalgocraft.wgaccel.lz4=false}
 */
public final class PooledLz4BlockOutputStream {
    private static final int MAX_POOLED = 64;
    private static final int BLOCK_SIZE = 1 << 16; // 64 KiB (LZ4BlockOutputStream default)
    private static final int COMPRESSION_LEVEL = 6; // 32 - numberOfLeadingZeros(65536 - 1) - 10
    private static final int COMPRESSION_METHOD_RAW = 0x10;
    private static final int COMPRESSION_METHOD_LZ4 = 0x20;
    private static final int DEFAULT_SEED = 0x9747b28c;
    private static final byte[] MAGIC = {'L', 'Z', '4', 'B', 'l', 'o', 'c', 'k'};
    private static final int MAGIC_LENGTH = MAGIC.length;
    private static final int HEADER_LENGTH = MAGIC_LENGTH + 1 + 4 + 4 + 4; // 21 bytes

    private static final LZ4Compressor COMPRESSOR = LZ4Factory.fastestInstance().fastCompressor();
    private static final XXHashFactory XXHASH_FACTORY = XXHashFactory.fastestInstance();
    private static final int MAX_COMPRESSED_BLOCK = COMPRESSOR.maxCompressedLength(BLOCK_SIZE);

    private static final class Lz4Slot {
        final byte[] buffer = new byte[BLOCK_SIZE];
        final byte[] compressedBuffer = new byte[HEADER_LENGTH + MAX_COMPRESSED_BLOCK];
        final Checksum checksum = XXHASH_FACTORY.newStreamingHash32(DEFAULT_SEED).asChecksum();

        Lz4Slot() {
            System.arraycopy(MAGIC, 0, this.compressedBuffer, 0, MAGIC_LENGTH);
        }
    }

    private static final ConcurrentLinkedQueue<Lz4Slot> POOL = new ConcurrentLinkedQueue<>();
    private static final AtomicInteger POOLED_COUNT = new AtomicInteger();

    private PooledLz4BlockOutputStream() {}

    public static boolean isEnabled() {
        return !"false".equalsIgnoreCase(System.getProperty("oalgocraft.wgaccel.lz4", "true"));
    }

    public static int pooledCount() {
        return POOLED_COUNT.get();
    }

    public static OutputStream wrap(OutputStream out) {
        Lz4Slot pooled = POOL.poll();
        final Lz4Slot slot;
        if (pooled != null) {
            POOLED_COUNT.decrementAndGet();
            slot = pooled;
        } else {
            slot = new Lz4Slot();
        }
        return new PooledStream(out, slot);
    }

    private static void writeIntLE(int i, byte[] buf, int off) {
        buf[off] = (byte) i;
        buf[off + 1] = (byte) (i >>> 8);
        buf[off + 2] = (byte) (i >>> 16);
        buf[off + 3] = (byte) (i >>> 24);
    }

    private static final class PooledStream extends OutputStream {
        private final OutputStream out;
        private final Lz4Slot slot;
        private int o;
        private boolean finished;
        private boolean released;

        PooledStream(OutputStream out, Lz4Slot slot) {
            this.out = out;
            this.slot = slot;
        }

        private void ensureNotFinished() {
            if (this.finished) {
                throw new IllegalStateException("This stream is already closed");
            }
        }

        @Override
        public void write(int b) throws IOException {
            ensureNotFinished();
            if (this.o == BLOCK_SIZE) {
                flushBufferedData();
            }
            this.slot.buffer[this.o++] = (byte) b;
        }

        @Override
        public void write(byte[] b, int off, int len) throws IOException {
            if ((off | len | (b.length - (len + off)) | (off + len)) < 0) {
                throw new IndexOutOfBoundsException();
            }
            ensureNotFinished();
            while (this.o + len > BLOCK_SIZE) {
                int l = BLOCK_SIZE - this.o;
                System.arraycopy(b, off, this.slot.buffer, this.o, l);
                this.o = BLOCK_SIZE;
                flushBufferedData();
                off += l;
                len -= l;
            }
            System.arraycopy(b, off, this.slot.buffer, this.o, len);
            this.o += len;
        }

        private void flushBufferedData() throws IOException {
            if (this.o == 0) {
                return;
            }
            byte[] buf = this.slot.buffer;
            byte[] compBuf = this.slot.compressedBuffer;
            Checksum checksum = this.slot.checksum;

            checksum.reset();
            checksum.update(buf, 0, this.o);
            int check = (int) checksum.getValue();

            int compressedLength = COMPRESSOR.compress(buf, 0, this.o, compBuf, HEADER_LENGTH);
            final int compressMethod;
            if (compressedLength >= this.o) {
                compressMethod = COMPRESSION_METHOD_RAW;
                compressedLength = this.o;
                System.arraycopy(buf, 0, compBuf, HEADER_LENGTH, this.o);
            } else {
                compressMethod = COMPRESSION_METHOD_LZ4;
            }

            compBuf[MAGIC_LENGTH] = (byte) (compressMethod | COMPRESSION_LEVEL);
            writeIntLE(compressedLength, compBuf, MAGIC_LENGTH + 1);
            writeIntLE(this.o, compBuf, MAGIC_LENGTH + 5);
            writeIntLE(check, compBuf, MAGIC_LENGTH + 9);
            this.out.write(compBuf, 0, HEADER_LENGTH + compressedLength);
            this.o = 0;
        }

        @Override
        public void flush() throws IOException {
            if (!this.finished) {
                this.out.flush();
            }
        }

        public void finish() throws IOException {
            ensureNotFinished();
            flushBufferedData();
            byte[] compBuf = this.slot.compressedBuffer;
            compBuf[MAGIC_LENGTH] = (byte) (COMPRESSION_METHOD_RAW | COMPRESSION_LEVEL);
            writeIntLE(0, compBuf, MAGIC_LENGTH + 1);
            writeIntLE(0, compBuf, MAGIC_LENGTH + 5);
            writeIntLE(0, compBuf, MAGIC_LENGTH + 9);
            this.out.write(compBuf, 0, HEADER_LENGTH);
            this.finished = true;
            this.out.flush();
        }

        @Override
        public void close() throws IOException {
            boolean ok = false;
            try {
                if (!this.finished) {
                    finish();
                }
                this.out.close();
                ok = true;
            } finally {
                if (!this.released) {
                    this.released = true;
                    if (ok && POOLED_COUNT.incrementAndGet() <= MAX_POOLED) {
                        POOL.add(this.slot);
                    } else if (ok) {
                        POOLED_COUNT.decrementAndGet();
                    }
                }
            }
        }
    }
}
