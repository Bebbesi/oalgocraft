package com.oalgocraft.core.worldgen.wgaccel;

import net.jpountz.lz4.LZ4BlockInputStream;
import org.junit.jupiter.api.Test;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Random;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.zip.InflaterInputStream;

import static org.junit.jupiter.api.Assertions.*;

class WgAccelCpuPassesTest {

    @Test
    void pooledDeflateStreamRoundTripsVanillaInflaterBitExact() throws Exception {
        byte[][] payloads = new byte[][] {
                new byte[0],
                "hello minecraft chunk nbt".getBytes(StandardCharsets.UTF_8),
                "stone_block_state_repeated_".repeat(4096).getBytes(StandardCharsets.UTF_8),
                randomBytes(131_072, 42L)
        };

        for (byte[] payload : payloads) {
            ByteArrayOutputStream compressed = new ByteArrayOutputStream();
            try (OutputStream out = PooledDeflateStream.wrap(compressed)) {
                out.write(payload);
            }
            byte[] decompressed;
            try (InflaterInputStream in = new InflaterInputStream(new ByteArrayInputStream(compressed.toByteArray()))) {
                decompressed = in.readAllBytes();
            }
            assertArrayEquals(payload, decompressed);
        }
        assertTrue(PooledDeflateStream.pooledCount() >= 1);
    }

    @Test
    void pooledLz4BlockOutputStreamRoundTripsVanillaLz4InputBitExact() throws Exception {
        byte[][] payloads = new byte[][] {
                new byte[0],
                "hello minecraft lz4 chunk nbt".getBytes(StandardCharsets.UTF_8),
                "stone_block_state_repeated_".repeat(4096).getBytes(StandardCharsets.UTF_8),
                randomBytes(150_000, 99L) // incompressible multi-block (>64 KiB)
        };

        for (byte[] payload : payloads) {
            ByteArrayOutputStream compressed = new ByteArrayOutputStream();
            try (OutputStream out = PooledLz4BlockOutputStream.wrap(compressed)) {
                out.write(payload);
            }
            byte[] decompressed;
            try (LZ4BlockInputStream in = new LZ4BlockInputStream(new ByteArrayInputStream(compressed.toByteArray()))) {
                decompressed = in.readAllBytes();
            }
            assertArrayEquals(payload, decompressed);
        }
        assertTrue(PooledLz4BlockOutputStream.pooledCount() >= 1);
    }

    @Test
    void pooledLz4BlockOutputStreamConcurrentMultiThreadBitExact() throws Exception {
        ExecutorService exec = Executors.newFixedThreadPool(8);
        try {
            List<Callable<Boolean>> tasks = new ArrayList<>();
            for (int t = 0; t < 32; t++) {
                final int seed = t;
                tasks.add(() -> {
                    byte[] payload = randomBytes(70_000 + (seed * 251), seed + 100);
                    ByteArrayOutputStream compressed = new ByteArrayOutputStream();
                    try (OutputStream out = PooledLz4BlockOutputStream.wrap(compressed)) {
                        for (int i = 0; i < payload.length; i += 17) {
                            out.write(payload, i, Math.min(17, payload.length - i));
                        }
                    }
                    try (LZ4BlockInputStream in = new LZ4BlockInputStream(new ByteArrayInputStream(compressed.toByteArray()))) {
                        assertArrayEquals(payload, in.readAllBytes());
                    }
                    return true;
                });
            }
            for (Future<Boolean> f : exec.invokeAll(tasks)) {
                assertTrue(f.get());
            }
            assertTrue(PooledLz4BlockOutputStream.pooledCount() <= 64);
        } finally {
            exec.shutdownNow();
        }
    }

    @Test
    void pooledDeflateStreamConcurrentMultiThreadBitExact() throws Exception {
        ExecutorService exec = Executors.newFixedThreadPool(8);
        try {
            List<Callable<Boolean>> tasks = new ArrayList<>();
            for (int t = 0; t < 32; t++) {
                final int seed = t;
                tasks.add(() -> {
                    byte[] payload = randomBytes(16_384 + (seed * 137), seed);
                    ByteArrayOutputStream compressed = new ByteArrayOutputStream();
                    try (OutputStream out = PooledDeflateStream.wrap(compressed)) {
                        // Write in 8-byte chunks like Minecraft DataOutputStream.writeLong
                        for (int i = 0; i < payload.length; i += 8) {
                            out.write(payload, i, Math.min(8, payload.length - i));
                        }
                    }
                    try (InflaterInputStream in = new InflaterInputStream(new ByteArrayInputStream(compressed.toByteArray()))) {
                        byte[] restored = in.readAllBytes();
                        assertArrayEquals(payload, restored);
                    }
                    return true;
                });
            }
            for (Future<Boolean> f : exec.invokeAll(tasks)) {
                assertTrue(f.get());
            }
            assertTrue(PooledDeflateStream.pooledCount() <= 64);
        } finally {
            exec.shutdownNow();
        }
    }

    @Test
    void diskColumnsCircleColumnCountsMatchEuclideanDisk() {
        assertEquals(0, DiskColumns.countCircleColumns(-1));
        assertEquals(1, DiskColumns.countCircleColumns(0));
        assertEquals(5, DiskColumns.countCircleColumns(1));
        assertEquals(13, DiskColumns.countCircleColumns(2));
        assertEquals(29, DiskColumns.countCircleColumns(3));
        assertEquals(49, DiskColumns.countCircleColumns(4));
    }

    @Test
    void killSwitchesDisableAllWgAccelPasses() {
        String prevDeflate = System.getProperty("oalgocraft.wgaccel.deflate");
        String prevDisk = System.getProperty("oalgocraft.wgaccel.disk");
        String prevCol = System.getProperty("oalgocraft.wgaccel.column");
        try {
            System.clearProperty("oalgocraft.wgaccel.deflate");
            System.clearProperty("oalgocraft.wgaccel.disk");
            System.clearProperty("oalgocraft.wgaccel.column");
            assertTrue(PooledDeflateStream.isEnabled());
            assertTrue(DiskColumns.isEnabled());
            assertTrue(RegionSectionCache.isEnabled());

            System.setProperty("oalgocraft.wgaccel.deflate", "false");
            System.setProperty("oalgocraft.wgaccel.disk", "false");
            System.setProperty("oalgocraft.wgaccel.column", "false");
            assertFalse(PooledDeflateStream.isEnabled());
            assertFalse(DiskColumns.isEnabled());
            assertFalse(RegionSectionCache.isEnabled());
        } finally {
            restoreProp("oalgocraft.wgaccel.deflate", prevDeflate);
            restoreProp("oalgocraft.wgaccel.disk", prevDisk);
            restoreProp("oalgocraft.wgaccel.column", prevCol);
        }
    }

    private static void restoreProp(String key, String prev) {
        if (prev == null) System.clearProperty(key);
        else System.setProperty(key, prev);
    }

    private static byte[] randomBytes(int len, long seed) {
        byte[] b = new byte[len];
        new Random(seed).nextBytes(b);
        return b;
    }
}
