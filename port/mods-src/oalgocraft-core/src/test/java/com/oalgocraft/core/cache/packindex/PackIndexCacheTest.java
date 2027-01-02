package com.oalgocraft.core.cache.packindex;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.core.resources.ArchivePackIndex;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.stream.Stream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.FilePackResources;
import net.minecraft.server.packs.PackLocationInfo;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.repository.PackSource;
import net.minecraft.server.packs.resources.IoSupplier;
import net.neoforged.fml.jarcontents.CompositeJarContents;
import net.neoforged.fml.jarcontents.JarFileContents;
import net.neoforged.neoforge.resource.JarContentsPackResources;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

final class PackIndexCacheTest {
    @TempDir
    Path tempDir;

    @AfterEach
    void restoreDefaultCache() {
        PackIndexDiskCache.setDefaultInstanceForTests(null);
        System.clearProperty(PackIndexDiskCache.ENABLED_PROPERTY);
    }

    private static PackLocationInfo info(String id) {
        return new PackLocationInfo(id, Component.literal(id), PackSource.BUILT_IN, Optional.empty());
    }

    private static Path writeZip(Path target, Map<String, String> entries, String... dirEntries) throws IOException {
        try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(target))) {
            for (String dir : dirEntries) {
                zos.putNextEntry(new ZipEntry(dir.endsWith("/") ? dir : dir + "/"));
                zos.closeEntry();
            }
            for (Map.Entry<String, String> e : entries.entrySet()) {
                zos.putNextEntry(new ZipEntry(e.getKey()));
                zos.write(e.getValue().getBytes(StandardCharsets.UTF_8));
                zos.closeEntry();
            }
        }
        return target;
    }

    private static Map<String, String> collect(PackResources pack, PackType type, String ns, String path) {
        Map<String, String> out = new TreeMap<>();
        pack.listResources(type, ns, path, (id, sup) -> {
            try (InputStream in = sup.get()) {
                out.put(id.toString(), new String(in.readAllBytes(), StandardCharsets.UTF_8));
            } catch (IOException ex) {
                throw new RuntimeException(ex);
            }
        });
        return out;
    }

    @Test
    void codecRoundTripsEmptyAndPopulatedIndexes() throws Exception {
        Path jar = writeZip(tempDir.resolve("codec.jar"), Map.of("assets/demo/a.json", "{}"));
        PackIndexFingerprint fp = PackIndexFingerprint.forSingleArchive(jar, "assets/");
        assertNotNull(fp);

        // Empty index round-trip
        byte[] emptyBytes = PackIndexCodec.encode(fp, PackIndexData.EMPTY);
        PackIndexData emptyDecoded = PackIndexCodec.decode(emptyBytes, fp);
        assertNotNull(emptyDecoded);
        assertEquals(Set.of(), emptyDecoded.namespaces());
        assertEquals(Map.of(), emptyDecoded.entriesByNamespace());

        // Populated index including empty-entries namespace and front-coded paths
        Map<String, String[]> entries = new LinkedHashMap<>();
        entries.put("demo", new String[] {
                "models/block/copper_block.json",
                "models/block/copper_bulb.json",
                "models/block/copper_door_bottom.json",
                "textures/block/copper_block.png",
                "textures/item/copper_ingot.png"
        });
        entries.put("other", new String[] {"lang/en_us.json"});
        PackIndexData original = new PackIndexData(Set.of("demo", "other", "emptydir"), entries);

        byte[] encoded = PackIndexCodec.encode(fp, original);
        PackIndexData decoded = PackIndexCodec.decode(encoded, fp);
        assertNotNull(decoded);
        assertEquals(original.namespaces(), decoded.namespaces());
        assertArrayEquals(entries.get("demo"), decoded.entriesByNamespace().get("demo"));
        assertArrayEquals(entries.get("other"), decoded.entriesByNamespace().get("other"));
        assertNull(decoded.entriesByNamespace().get("emptydir"));
    }

    @Test
    void codecRejectsCorruptTruncatedVersionMismatchAndBitFlip() throws Exception {
        Path jar = writeZip(tempDir.resolve("corrupt.jar"), Map.of("data/demo/tags/a.json", "{}"));
        PackIndexFingerprint fp = PackIndexFingerprint.forSingleArchive(jar, "data/");
        assertNotNull(fp);
        PackIndexData data = new PackIndexData(Set.of("demo"), Map.of("demo", new String[] {"tags/a.json"}));
        byte[] valid = PackIndexCodec.encode(fp, data);

        // Truncated
        assertThrows(PackIndexCodec.CorruptCacheException.class,
                () -> PackIndexCodec.decode(Arrays.copyOf(valid, valid.length - 3), fp));
        assertThrows(PackIndexCodec.CorruptCacheException.class,
                () -> PackIndexCodec.decode(new byte[4], fp));

        // Single bit-flip -> CRC32 mismatch
        byte[] flipped = valid.clone();
        flipped[12] ^= 0x01;
        assertThrows(PackIndexCodec.CorruptCacheException.class,
                () -> PackIndexCodec.decode(flipped, fp));

        // Bad magic (with recomputed CRC32 would still fail magic; without recompute fails CRC32)
        byte[] badMagic = valid.clone();
        badMagic[0] = 0x00;
        assertThrows(PackIndexCodec.CorruptCacheException.class,
                () -> PackIndexCodec.decode(badMagic, fp));

        // Stale fingerprint (different mtime) returns null rather than throwing
        PackIndexFingerprint staleFp = new PackIndexFingerprint(
                fp.rootPrefix(),
                List.of(new PackIndexFingerprint.RootEntry(
                        fp.roots().getFirst().fileName(),
                        fp.roots().getFirst().sizeBytes(),
                        fp.roots().getFirst().mtimeMillis() + 5_000L)),
                fp.cacheKeyHex());
        assertNull(PackIndexCodec.decode(valid, staleFp));
    }

    @Test
    void diskCacheHitMissAndStrictFingerprintInvalidation() throws Exception {
        Path cacheDir = tempDir.resolve(".oalgocraft-cache");
        PackIndexDiskCache cache = new PackIndexDiskCache(cacheDir, true, false);

        Path jar = writeZip(tempDir.resolve("mod_a.jar"), Map.of("data/mod/tags/a.json", "1"));
        PackIndexFingerprint fp1 = PackIndexFingerprint.forSingleArchive(jar, "data/");
        assertNotNull(fp1);

        // Cold miss
        assertNull(cache.get(fp1));
        PackIndexData d1 = new PackIndexData(Set.of("mod"), Map.of("mod", new String[] {"tags/a.json"}));
        cache.put(fp1, d1, 1_000_000L);
        assertEquals(1, cache.totalMisses());
        assertEquals(0, cache.totalHits());
        Path cacheFile = cache.cacheFileFor(fp1);
        assertTrue(Files.isRegularFile(cacheFile));

        // Zero leftover .tmp files
        try (Stream<Path> files = Files.list(cacheDir)) {
            assertTrue(files.noneMatch(p -> p.getFileName().toString().endsWith(".tmp")));
        }

        // Warm hit #1: hits process-lifetime in-memory cache (0 disk reads!)
        PackIndexData hit = cache.get(fp1);
        assertNotNull(hit);
        assertEquals(Set.of("mod"), hit.namespaces());
        assertArrayEquals(new String[] {"tags/a.json"}, hit.entriesByNamespace().get("mod"));
        assertEquals(1, cache.totalHits());
        assertEquals(1, cache.totalMemoryHits());
        assertEquals(0, cache.totalDiskHits());

        // Simulated fresh JVM boot (clear memory cache): hits disk tier!
        cache.clearMemoryCache();
        PackIndexData diskHit = cache.get(fp1);
        assertNotNull(diskHit);
        assertEquals(2, cache.totalHits());
        assertEquals(1, cache.totalDiskHits());

        // EOCD fallback: mtime changes on byte-identical ZIP -> HIT via EOCD verification, mtime refreshed!
        Files.setLastModifiedTime(jar, FileTime.fromMillis(fp1.roots().getFirst().mtimeMillis() + 60_000L));
        PackIndexFingerprint fpMtime = PackIndexFingerprint.forSingleArchive(jar, "data/");
        assertNotNull(fpMtime);
        assertEquals(fp1.cacheKeyHex(), fpMtime.cacheKeyHex());
        cache.clearMemoryCache();
        PackIndexData eocdHit = cache.get(fpMtime);
        assertNotNull(eocdHit, "identical ZIP with only mtime changed must HIT via EOCD fallback");
        assertEquals(1, cache.totalEocdHits());
        assertTrue(Files.exists(cacheFile), "EOCD-verified cache file must be refreshed, not deleted");

        // Next cold-memory boot with the refreshed mtime hits directly without needing EOCD again!
        cache.clearMemoryCache();
        assertNotNull(cache.get(fpMtime));
        assertEquals(1, cache.totalEocdHits(), "refreshed mtime header must hit directly without repeating EOCD");

        // Invalidation 1: same file size, DIFFERENT ZIP bytes + new mtime -> EOCD mismatch -> MISS!
        writeZip(jar, Map.of("data/mod/tags/z.json", "9"));
        Files.setLastModifiedTime(jar, FileTime.fromMillis(fpMtime.roots().getFirst().mtimeMillis() + 120_000L));
        PackIndexFingerprint fpSameSizeDiffContent = PackIndexFingerprint.forSingleArchive(jar, "data/");
        assertNotNull(fpSameSizeDiffContent);
        assertEquals(fpMtime.roots().getFirst().sizeBytes(), fpSameSizeDiffContent.roots().getFirst().sizeBytes());
        cache.clearMemoryCache();
        assertNull(cache.get(fpSameSizeDiffContent), "modified ZIP of identical file size must invalidate via EOCD");
        assertFalse(Files.exists(cacheFile), "stale cache file must be deleted on EOCD mismatch");

        // Re-populate after content invalidation
        cache.put(fpSameSizeDiffContent, d1, 500_000L);
        assertNotNull(cache.get(fpSameSizeDiffContent));

        // Invalidation 2: file size changes
        writeZip(jar, Map.of("data/mod/tags/a.json", "1", "data/mod/tags/b.json", "22222"));
        PackIndexFingerprint fpSize = PackIndexFingerprint.forSingleArchive(jar, "data/");
        assertNotNull(fpSize);
        cache.clearMemoryCache();
        assertNull(cache.get(fpSize), "size change must invalidate cached index");
        assertFalse(Files.exists(cacheFile), "stale cache file must be deleted on size mismatch");

        // Invalidation 3: filename changes
        Path renamed = tempDir.resolve("mod_a_renamed.jar");
        Files.copy(jar, renamed);
        PackIndexFingerprint fpRenamed = PackIndexFingerprint.forSingleArchive(renamed, "data/");
        assertNotNull(fpRenamed);
        assertNotEquals(fpSize.cacheKeyHex(), fpRenamed.cacheKeyHex());
        assertNull(cache.get(fpRenamed));
    }

    @Test
    void corruptAndTruncatedFilesTriggerSilentFallbackAndDelete() throws Exception {
        Path cacheDir = tempDir.resolve(".oalgocraft-cache");
        PackIndexDiskCache cache = new PackIndexDiskCache(cacheDir, true, false);

        Path jar = writeZip(tempDir.resolve("recover.jar"), Map.of("assets/demo/x.png", "png"));
        PackIndexFingerprint fp = PackIndexFingerprint.forSingleArchive(jar, "assets/");
        assertNotNull(fp);
        Path cacheFile = cache.cacheFileFor(fp);
        Files.createDirectories(cacheDir);

        // Corrupt garbage file
        Files.write(cacheFile, "not a valid oapi cache file!".getBytes(StandardCharsets.UTF_8));
        assertNull(cache.get(fp));
        assertFalse(Files.exists(cacheFile), "corrupt file must be deleted");
        assertEquals(1, cache.totalCorruptDeletes());

        // Truncated valid file
        PackIndexData data = new PackIndexData(Set.of("demo"), Map.of("demo", new String[] {"x.png"}));
        byte[] encoded = PackIndexCodec.encode(fp, data);
        Files.write(cacheFile, Arrays.copyOf(encoded, encoded.length / 2));
        assertNull(cache.get(fp));
        assertFalse(Files.exists(cacheFile), "truncated file must be deleted");
        assertEquals(2, cache.totalCorruptDeletes());

        // Recovery via fresh put
        cache.put(fp, data, 100_000L);
        PackIndexData recovered = cache.get(fp);
        assertNotNull(recovered);
        assertArrayEquals(new String[] {"x.png"}, recovered.entriesByNamespace().get("demo"));
    }

    @Test
    void killSwitchBypassesDiskReadAndWrite() throws Exception {
        System.setProperty(PackIndexDiskCache.ENABLED_PROPERTY, "false");
        assertFalse(PackIndexDiskCache.isEnabledBySystemProperty());
        System.setProperty(PackIndexDiskCache.ENABLED_PROPERTY, "0");
        assertFalse(PackIndexDiskCache.isEnabledBySystemProperty());
        System.setProperty(PackIndexDiskCache.ENABLED_PROPERTY, "off");
        assertFalse(PackIndexDiskCache.isEnabledBySystemProperty());
        System.setProperty(PackIndexDiskCache.ENABLED_PROPERTY, "true");
        assertTrue(PackIndexDiskCache.isEnabledBySystemProperty());

        Path cacheDir = tempDir.resolve("disabled-cache");
        PackIndexDiskCache disabled = new PackIndexDiskCache(cacheDir, false, false);
        Path jar = writeZip(tempDir.resolve("disabled.jar"), Map.of("data/demo/a.json", "{}"));
        PackIndexFingerprint fp = PackIndexFingerprint.forSingleArchive(jar, "data/");
        assertNotNull(fp);

        disabled.put(fp, new PackIndexData(Set.of("demo"), Map.of("demo", new String[] {"a.json"})), 1_000L);
        assertFalse(Files.exists(cacheDir), "disabled cache must not create files or directories");
        assertNull(disabled.get(fp));
        assertEquals(0, disabled.totalHits());
        assertEquals(0, disabled.totalMisses());
    }

    @Test
    void mixinEndToEndCachesFilePackAndJarContentsAndInvalidatesOnUpdate() throws Exception {
        Path cacheDir = tempDir.resolve("mixin-e2e-cache");
        PackIndexDiskCache testCache = new PackIndexDiskCache(cacheDir, true, false);
        PackIndexDiskCache.setDefaultInstanceForTests(testCache);

        // Verify PackIndexCacheMixin applied to ArchivePackIndex (injected handler method present)
        boolean mixinApplied = Arrays.stream(ArchivePackIndex.class.getDeclaredMethods())
                .anyMatch(m -> m.getName().contains("oalgocraft$lookupZipFileCache"));
        assertTrue(mixinApplied, "PackIndexCacheMixin must be applied to ArchivePackIndex");

        // 1. FilePackResources cold miss -> warm hit -> update invalidation
        Path zipPath = writeZip(
                tempDir.resolve("e2e_file.jar"),
                Map.of(
                        "data/demo/tags/block/a.json", "a1",
                        "data/demo/tags/block/b.json", "b1",
                        "assets/demo/models/item/x.json", "m1"
                ),
                "data/emptydir/"
        );

        try (FilePackResources cold = new FilePackResources(
                info("e2e_file"), new FilePackResources.SharedZipFileAccess(zipPath.toFile()), "")) {
            assertEquals(Set.of("demo", "emptydir"), cold.getNamespaces(PackType.SERVER_DATA));
            assertEquals(
                    Map.of("demo:tags/block/a.json", "a1", "demo:tags/block/b.json", "b1"),
                    collect(cold, PackType.SERVER_DATA, "demo", "tags/block"));
        }
        assertEquals(1, testCache.totalMisses());
        assertEquals(0, testCache.totalHits());

        // Warm boot: brand-new FilePackResources instance must hit disk cache
        try (FilePackResources warm = new FilePackResources(
                info("e2e_file"), new FilePackResources.SharedZipFileAccess(zipPath.toFile()), "")) {
            assertEquals(Set.of("demo", "emptydir"), warm.getNamespaces(PackType.SERVER_DATA));
            assertEquals(
                    Map.of("demo:tags/block/a.json", "a1", "demo:tags/block/b.json", "b1"),
                    collect(warm, PackType.SERVER_DATA, "demo", "tags/block"));
            IoSupplier<InputStream> sup = warm.getResource(
                    PackType.SERVER_DATA, Identifier.fromNamespaceAndPath("demo", "tags/block/a.json"));
            assertNotNull(sup);
            try (InputStream in = sup.get()) {
                assertEquals("a1", new String(in.readAllBytes(), StandardCharsets.UTF_8));
            }
        }
        assertEquals(1, testCache.totalMisses());
        assertEquals(1, testCache.totalHits());
        assertEquals(1, testCache.totalMemoryHits(), "reconnect in same JVM must serve from memory with 0 disk reads");
        assertEquals(0, testCache.totalDiskHits());

        // Modify archive -> invalidates cache and reloads new entries
        writeZip(zipPath, Map.of(
                "data/demo/tags/block/a.json", "a2",
                "data/demo/tags/block/c.json", "c2_added"
        ));
        try (FilePackResources updated = new FilePackResources(
                info("e2e_file"), new FilePackResources.SharedZipFileAccess(zipPath.toFile()), "")) {
            assertEquals(Set.of("demo"), updated.getNamespaces(PackType.SERVER_DATA));
            assertEquals(
                    Map.of("demo:tags/block/a.json", "a2", "demo:tags/block/c.json", "c2_added"),
                    collect(updated, PackType.SERVER_DATA, "demo", "tags/block"));
        }
        assertEquals(2, testCache.totalMisses());
        assertEquals(1, testCache.totalHits());

        // 2. JarContentsPackResources (single + CompositeJarContents) cold miss -> warm hit
        Path jar1 = writeZip(tempDir.resolve("e2e_j1.jar"), Map.of("assets/ns1/textures/a.png", "p1"));
        Path jar2 = writeZip(tempDir.resolve("e2e_j2.jar"), Map.of("assets/ns2/textures/b.png", "p2"));

        try (JarFileContents jfc1 = new JarFileContents(jar1);
             JarFileContents jfc2 = new JarFileContents(jar2);
             CompositeJarContents comp = new CompositeJarContents(List.of(jfc1, jfc2));
             JarContentsPackResources coldComp = new JarContentsPackResources(info("comp"), comp, "")) {
            assertEquals(Set.of("ns1", "ns2"), coldComp.getNamespaces(PackType.CLIENT_RESOURCES));
            assertEquals(Map.of("ns1:textures/a.png", "p1"),
                    collect(coldComp, PackType.CLIENT_RESOURCES, "ns1", "textures"));
            assertEquals(Map.of("ns2:textures/b.png", "p2"),
                    collect(coldComp, PackType.CLIENT_RESOURCES, "ns2", "textures"));
        }
        assertEquals(3, testCache.totalMisses());
        assertEquals(1, testCache.totalHits());

        try (JarFileContents jfc1 = new JarFileContents(jar1);
             JarFileContents jfc2 = new JarFileContents(jar2);
             CompositeJarContents comp = new CompositeJarContents(List.of(jfc1, jfc2));
             JarContentsPackResources warmComp = new JarContentsPackResources(info("comp"), comp, "")) {
            assertEquals(Set.of("ns1", "ns2"), warmComp.getNamespaces(PackType.CLIENT_RESOURCES));
            assertEquals(Map.of("ns2:textures/b.png", "p2"),
                    collect(warmComp, PackType.CLIENT_RESOURCES, "ns2", "textures"));
        }
        assertEquals(3, testCache.totalMisses());
        assertEquals(2, testCache.totalHits());
    }

    @Test
    void concurrentReadsAndWritesRemainAtomicAndConsistent() throws Exception {
        Path cacheDir = tempDir.resolve("concurrent-cache");
        PackIndexDiskCache cache = new PackIndexDiskCache(cacheDir, true, false);

        Map<String, String> zipEntries = new LinkedHashMap<>();
        String[] expected = new String[128];
        for (int i = 0; i < 128; i++) {
            String rel = String.format("tags/item/t_%03d.json", i);
            zipEntries.put("data/conc/" + rel, "v" + i);
            expected[i] = rel;
        }
        Path jar = writeZip(tempDir.resolve("conc.jar"), zipEntries);
        PackIndexFingerprint fp = PackIndexFingerprint.forSingleArchive(jar, "data/");
        assertNotNull(fp);
        PackIndexData data = new PackIndexData(Set.of("conc"), Map.of("conc", expected));

        ExecutorService pool = Executors.newFixedThreadPool(8);
        try {
            CountDownLatch gate = new CountDownLatch(1);
            List<Future<PackIndexData>> futures = new ArrayList<>();
            for (int t = 0; t < 16; t++) {
                final int idx = t;
                futures.add(pool.submit(() -> {
                    gate.await();
                    if (idx % 3 == 0) {
                        cache.put(fp, data, 10_000L);
                    }
                    PackIndexData loaded = cache.get(fp);
                    if (loaded == null) {
                        cache.put(fp, data, 10_000L);
                        loaded = cache.get(fp);
                    }
                    return loaded;
                }));
            }
            gate.countDown();
            for (Future<PackIndexData> f : futures) {
                PackIndexData res = f.get();
                assertNotNull(res);
                assertEquals(Set.of("conc"), res.namespaces());
                assertArrayEquals(expected, res.entriesByNamespace().get("conc"));
            }
        } finally {
            pool.shutdownNow();
        }

        try (Stream<Path> files = Files.list(cacheDir)) {
            assertTrue(files.noneMatch(p -> p.getFileName().toString().endsWith(".tmp")));
        }
    }

    @Test
    void codecRoundTripsLargeAndMultibyteStringsWithReusableScratchBuffer() throws Exception {
        Path jar = writeZip(tempDir.resolve("utf8.jar"), Map.of("assets/demo/a.json", "{}"));
        PackIndexFingerprint fp = PackIndexFingerprint.forSingleArchive(jar, "assets/");
        assertNotNull(fp);

        String longPrefix = "textures/block/" + "very_long_segment_".repeat(20);
        String[] paths = new String[200];
        for (int i = 0; i < paths.length; i++) {
            paths[i] = longPrefix + String.format("%03d_é.png", i);
        }
        Arrays.sort(paths);
        PackIndexData original = new PackIndexData(Set.of("demo"), Map.of("demo", paths));
        byte[] encoded = PackIndexCodec.encode(fp, original);
        PackIndexData decoded = PackIndexCodec.decode(encoded, fp);
        assertNotNull(decoded);
        assertEquals(original.namespaces(), decoded.namespaces());
        assertArrayEquals(paths, decoded.entriesByNamespace().get("demo"));
    }

    @Test
    void processLifetimeMemoryCacheServesZeroDiskReadsAcrossCloseAndReconnect() throws Exception {
        Path cacheDir = tempDir.resolve("mem-tier-cache");
        PackIndexDiskCache cache = new PackIndexDiskCache(cacheDir, true, false);
        PackIndexDiskCache.setDefaultInstanceForTests(cache);

        Path jar = writeZip(tempDir.resolve("reconnect.jar"), Map.of("data/mod/tags/a.json", "{}"));
        PackIndexFingerprint fp = PackIndexFingerprint.forSingleArchive(jar, "data/");
        assertNotNull(fp);

        // Cold open -> writes memory + disk
        try (FilePackResources p1 = new FilePackResources(
                info("rec"), new FilePackResources.SharedZipFileAccess(jar.toFile()), "")) {
            assertEquals(Set.of("mod"), p1.getNamespaces(PackType.SERVER_DATA));
        }
        assertEquals(1, cache.totalMisses());
        assertTrue(Files.isRegularFile(cache.cacheFileFor(fp)));

        // Delete disk file to prove reconnect serves strictly from memory tier with 0 disk reads!
        Files.delete(cache.cacheFileFor(fp));
        try (FilePackResources p2 = new FilePackResources(
                info("rec"), new FilePackResources.SharedZipFileAccess(jar.toFile()), "")) {
            assertEquals(Set.of("mod"), p2.getNamespaces(PackType.SERVER_DATA));
        }
        assertEquals(1, cache.totalMemoryHits());
        assertEquals(0, cache.totalDiskHits());
        assertEquals(1, cache.totalMisses());
    }

    @Test
    void jijKeyNormalizationPreventsOrphansAndPrunerBoundsOldBins() throws Exception {
        Path jijDir1 = tempDir.resolve(".cache").resolve("jij")
                .resolve("0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef");
        Path jijDir2 = tempDir.resolve(".cache").resolve("jij")
                .resolve("fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210");
        Files.createDirectories(jijDir1);
        Files.createDirectories(jijDir2);

        Path jarV1 = writeZip(jijDir1.resolve("veil-neoforge.jar"), Map.of("assets/veil/a.json", "1"));
        Path jarV2 = writeZip(jijDir2.resolve("veil-neoforge.jar"), Map.of("assets/veil/a.json", "22"));

        PackIndexFingerprint fp1 = PackIndexFingerprint.forSingleArchive(jarV1, "assets/");
        PackIndexFingerprint fp2 = PackIndexFingerprint.forSingleArchive(jarV2, "assets/");
        assertNotNull(fp1);
        assertNotNull(fp2);
        assertEquals(fp1.cacheKeyHex(), fp2.cacheKeyHex(),
                "JiJ content-hash directory must be stripped so updated JiJ overwrites its .bin in place");

        // Verify orphan pruner deletes aged files and bounds excess files while preserving active memory entries
        Path cacheDir = tempDir.resolve("orphan-prune");
        PackIndexDiskCache cache = new PackIndexDiskCache(cacheDir, true, false);
        cache.put(fp2, new PackIndexData(Set.of("veil"), Map.of("veil", new String[] {"a.json"})), 100L);
        Path activeFile = cache.cacheFileFor(fp2);
        long now = System.currentTimeMillis();
        // Even if active file mtime is old, active memory entry must NEVER be pruned
        Files.setLastModifiedTime(activeFile, FileTime.fromMillis(now - 30L * 86_400_000L));

        // Create 6 inactive orphan .bin files (2 aged >14d, 4 recent) + 1 stale .tmp
        for (int i = 0; i < 6; i++) {
            Path orphan = cacheDir.resolve(String.format("pack_index_%024d.bin", i + 1));
            Files.write(orphan, new byte[] {1, 2, 3, 4});
            long ageMs = i < 2 ? 20L * 86_400_000L : (6 - i) * 60_000L;
            Files.setLastModifiedTime(orphan, FileTime.fromMillis(now - ageMs));
        }
        Path staleTmp = cacheDir.resolve("pack_index_deadbeef.bin.123.tmp");
        Files.write(staleTmp, new byte[] {1});
        Files.setLastModifiedTime(staleTmp, FileTime.fromMillis(now - 2L * 3_600_000L));

        int pruned = cache.pruneOrphans(3, 14L * 86_400_000L);
        assertEquals(4, pruned, "must delete 2 aged orphans + 2 oldest excess orphans to keep <= 3 bins");
        assertTrue(Files.exists(activeFile), "active memory-cached .bin must never be deleted");
        assertFalse(Files.exists(staleTmp), "stale .tmp older than 1h must be cleaned");
        try (Stream<Path> remaining = Files.list(cacheDir)) {
            assertEquals(3L, remaining.filter(p -> p.getFileName().toString().endsWith(".bin")).count());
        }
    }
}
