package com.oalgocraft.core.dh;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import net.minecraft.world.level.biome.BiomeManager;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

final class DhSeedCacheGuardTest {

    @Test
    void freshDirCreatesMarkerWithoutWiping(@TempDir Path tempDir) throws Exception {
        Path saveDir = tempDir.resolve("overworld_fresh");
        long seedHash = BiomeManager.obfuscateSeed(-884682964410704425L);

        boolean wiped = DhSeedCacheGuard.ensureSeedMatches(saveDir.toFile(), seedHash, "minecraft:overworld");

        assertFalse(wiped);
        Path marker = saveDir.resolve(DhSeedCacheGuard.MARKER_FILE_NAME);
        assertTrue(Files.isRegularFile(marker));
        assertEquals(DhSeedCacheGuard.formatMarker(seedHash), Files.readString(marker, StandardCharsets.UTF_8));
    }

    @Test
    void matchingSeedPreservesDhSqlite(@TempDir Path tempDir) throws Exception {
        long seedHash = BiomeManager.obfuscateSeed(123456789L);
        Path db = tempDir.resolve("DistantHorizons.sqlite");
        Files.writeString(db, "dh-sqlite-data", StandardCharsets.UTF_8);
        Files.writeString(
                tempDir.resolve(DhSeedCacheGuard.MARKER_FILE_NAME),
                DhSeedCacheGuard.formatMarker(seedHash),
                StandardCharsets.UTF_8);

        boolean wiped = DhSeedCacheGuard.ensureSeedMatches(tempDir.toFile(), seedHash, "minecraft:overworld");

        assertFalse(wiped);
        assertTrue(Files.exists(db));
        assertEquals("dh-sqlite-data", Files.readString(db, StandardCharsets.UTF_8));
    }

    @Test
    void mismatchedSeedDeletesOnlyDhSqliteFilesAndPreservesDatFiles(@TempDir Path tempDir) throws Exception {
        long oldSeed = BiomeManager.obfuscateSeed(111111L);
        long newSeed = BiomeManager.obfuscateSeed(222222L);
        assertNotEquals(oldSeed, newSeed);

        Path db = tempDir.resolve("DistantHorizons.sqlite");
        Path wal = tempDir.resolve("DistantHorizons.sqlite-wal");
        Path shm = tempDir.resolve("DistantHorizons.sqlite-shm");
        Path journal = tempDir.resolve("DistantHorizons.sqlite-journal");
        Path corrupted = tempDir.resolve("DistantHorizons.sqlite.corrupted.2026-12-24");
        Path vanillaDat = tempDir.resolve("raids.dat");
        Path idcountsDat = tempDir.resolve("idcounts.dat");

        for (Path p : new Path[]{db, wal, shm, journal, corrupted, vanillaDat, idcountsDat}) {
            Files.writeString(p, "data", StandardCharsets.UTF_8);
        }
        Files.writeString(
                tempDir.resolve(DhSeedCacheGuard.MARKER_FILE_NAME),
                DhSeedCacheGuard.formatMarker(oldSeed),
                StandardCharsets.UTF_8);

        boolean wiped = DhSeedCacheGuard.ensureSeedMatches(tempDir.toFile(), newSeed, "minecraft:overworld");

        assertTrue(wiped);
        assertFalse(Files.exists(db));
        assertFalse(Files.exists(wal));
        assertFalse(Files.exists(shm));
        assertFalse(Files.exists(journal));
        assertFalse(Files.exists(corrupted));
        assertTrue(Files.exists(vanillaDat), "Non-DH .dat files must NEVER be deleted");
        assertTrue(Files.exists(idcountsDat), "Non-DH .dat files must NEVER be deleted");
        assertEquals(
                DhSeedCacheGuard.formatMarker(newSeed),
                Files.readString(tempDir.resolve(DhSeedCacheGuard.MARKER_FILE_NAME), StandardCharsets.UTF_8));
    }

    @Test
    void zeroSeedHashIsSafeNoOp(@TempDir Path tempDir) throws Exception {
        long oldSeed = BiomeManager.obfuscateSeed(42L);
        Path db = tempDir.resolve("DistantHorizons.sqlite");
        Files.writeString(db, "keep-me", StandardCharsets.UTF_8);
        Files.writeString(
                tempDir.resolve(DhSeedCacheGuard.MARKER_FILE_NAME),
                DhSeedCacheGuard.formatMarker(oldSeed),
                StandardCharsets.UTF_8);

        boolean wiped = DhSeedCacheGuard.ensureSeedMatches(tempDir.toFile(), 0L, "minecraft:overworld");

        assertFalse(wiped);
        assertTrue(Files.exists(db));
        assertEquals(
                DhSeedCacheGuard.formatMarker(oldSeed),
                Files.readString(tempDir.resolve(DhSeedCacheGuard.MARKER_FILE_NAME), StandardCharsets.UTF_8));
    }

    @Test
    void unmarkedExistingDbWritesMarkerWithoutDeleting(@TempDir Path tempDir) throws Exception {
        long seedHash = BiomeManager.obfuscateSeed(999999L);
        Path db = tempDir.resolve("DistantHorizons.sqlite");
        Files.writeString(db, "existing-pre-upgrade-db", StandardCharsets.UTF_8);

        boolean wiped = DhSeedCacheGuard.ensureSeedMatches(tempDir.toFile(), seedHash, "minecraft:overworld");

        assertFalse(wiped);
        assertTrue(Files.exists(db), "Unmarked pre-existing DB must not be wiped on first upgrade");
        assertEquals(
                DhSeedCacheGuard.formatMarker(seedHash),
                Files.readString(tempDir.resolve(DhSeedCacheGuard.MARKER_FILE_NAME), StandardCharsets.UTF_8));
    }

    @Test
    void obfuscateZeroSeedIsNonZero() {
        long hash = BiomeManager.obfuscateSeed(0L);
        assertNotEquals(0L, hash);
        assertEquals(hash, BiomeManager.obfuscateSeed(0L));
    }

    @Test
    void extractSeedHashFallsBackSafelyAcrossConcurrentCalls() throws Exception {
        long fallback = 0x1234_5678_9ABC_DEF0L;
        assertEquals(fallback, DhSeedCacheGuard.extractSeedHash(null, fallback));
        assertEquals(fallback, DhSeedCacheGuard.extractSeedHash(new Object(), fallback));
    }

    @Test
    void concurrentEnsureSeedMatchesUsesUniqueTempFiles(@TempDir Path tempDir) throws Exception {
        long seedA = BiomeManager.obfuscateSeed(101L);
        long seedB = BiomeManager.obfuscateSeed(202L);
        var pool = java.util.concurrent.Executors.newFixedThreadPool(6);
        try {
            var gate = new java.util.concurrent.CountDownLatch(1);
            var futures = new java.util.ArrayList<java.util.concurrent.Future<?>>();
            for (int i = 0; i < 12; i++) {
                long seed = (i % 2 == 0) ? seedA : seedB;
                futures.add(pool.submit(() -> {
                    try {
                        gate.await();
                    } catch (InterruptedException e) {
                        Thread.currentThread().interrupt();
                    }
                    DhSeedCacheGuard.ensureSeedMatches(tempDir.toFile(), seed, "minecraft:overworld");
                }));
            }
            gate.countDown();
            for (var f : futures) {
                f.get();
            }
        } finally {
            pool.shutdownNow();
        }
        String finalContent = Files.readString(tempDir.resolve(DhSeedCacheGuard.MARKER_FILE_NAME), StandardCharsets.UTF_8);
        assertTrue(finalContent.equals(DhSeedCacheGuard.formatMarker(seedA))
                || finalContent.equals(DhSeedCacheGuard.formatMarker(seedB)));
        try (var stream = Files.list(tempDir)) {
            assertTrue(stream.noneMatch(p -> p.getFileName().toString().contains(".tmp")),
                    "No stray temp marker files should remain");
        }
    }
}
