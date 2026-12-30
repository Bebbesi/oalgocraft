package com.oalgocraft.core.cache.model;

import java.io.ByteArrayInputStream;
import java.io.InputStream;
import java.lang.reflect.Proxy;
import java.util.Set;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.resources.IoSupplier;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.core.cache.model.TagCacheCodec.CachedTagEntry;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class TagModelCacheTest {

    @Test
    void roundTripPreservesAllFlagsSourcesAndOrder(@TempDir Path tempDir) throws IOException {
        Map<String, List<CachedTagEntry>> input = new LinkedHashMap<>();
        input.put("minecraft:mineable/pickaxe", List.of(
                new CachedTagEntry("minecraft:stone", false, true, "vanilla", false),
                new CachedTagEntry("mekanism:osmium_ore", false, false, "mod/mekanism", false),
                new CachedTagEntry("c:ores", true, true, "mod/neoforge", false),
                new CachedTagEntry("c:optional_ores", true, false, "mod/oritech", false),
                new CachedTagEntry("minecraft:dirt", false, true, "file/custom_pack", true)
        ));
        input.put("c:empty_tag", List.of());

        Path target = TagModelCache.cacheFileFor(tempDir, "tags/block", "abc123def4567890");
        TagCacheCodec.writeAtomic(target, "tags/block", "abc123def4567890", input);

        assertTrue(Files.isRegularFile(target));
        // Ensure zero leftover .tmp files
        try (Stream<Path> files = Files.list(tempDir)) {
            List<String> names = files.map(p -> p.getFileName().toString()).toList();
            assertEquals(1, names.size());
            assertFalse(names.get(0).contains(".tmp."));
        }

        Map<String, List<CachedTagEntry>> decoded =
                TagCacheCodec.readOrDeleteCorrupt(target, "tags/block", "abc123def4567890");
        assertNotNull(decoded);
        assertEquals(input, decoded);
    }

    @Test
    void missReturnsNullWithoutError(@TempDir Path tempDir) {
        Path missing = TagModelCache.cacheFileFor(tempDir, "tags/item", "0000000000000000");
        assertNull(TagCacheCodec.readOrDeleteCorrupt(missing, "tags/item", "0000000000000000"));
    }

    @Test
    void fingerprintMismatchInvalidatesAndDeletesFile(@TempDir Path tempDir) throws IOException {
        Map<String, List<CachedTagEntry>> input = Map.of(
                "c:ingots/iron",
                List.of(new CachedTagEntry("minecraft:iron_ingot", false, true, "vanilla", false))
        );
        Path target = tempDir.resolve("tag_test.bin");
        TagCacheCodec.writeAtomic(target, "tags/item", "fp_old_111111111", input);
        assertTrue(Files.exists(target));

        Map<String, List<CachedTagEntry>> res =
                TagCacheCodec.readOrDeleteCorrupt(target, "tags/item", "fp_new_222222222");
        assertNull(res);
        assertFalse(Files.exists(target), "Stale fingerprint cache file should be auto-deleted");
    }

    @Test
    void directoryMismatchInvalidatesAndDeletesFile(@TempDir Path tempDir) throws IOException {
        Map<String, List<CachedTagEntry>> input = Map.of(
                "minecraft:logs",
                List.of(new CachedTagEntry("minecraft:oak_log", false, true, "vanilla", false))
        );
        Path target = tempDir.resolve("tag_dir_mismatch.bin");
        TagCacheCodec.writeAtomic(target, "tags/block", "fp_same_12345678", input);

        assertNull(TagCacheCodec.readOrDeleteCorrupt(target, "tags/item", "fp_same_12345678"));
        assertFalse(Files.exists(target));
    }

    @Test
    void corruptBitFlipAndTruncatedFilesAutoDeleteAndFallback(@TempDir Path tempDir) throws IOException {
        Map<String, List<CachedTagEntry>> input = Map.of(
                "minecraft:planks",
                List.of(new CachedTagEntry("minecraft:oak_planks", false, true, "vanilla", false))
        );
        Path bitFlipped = tempDir.resolve("corrupt_bitflip.bin");
        TagCacheCodec.writeAtomic(bitFlipped, "tags/block", "fp_corrupt_11111", input);
        byte[] bytes = Files.readAllBytes(bitFlipped);
        bytes[bytes.length / 2] ^= 0x55;
        Files.write(bitFlipped, bytes);

        assertNull(TagCacheCodec.readOrDeleteCorrupt(bitFlipped, "tags/block", "fp_corrupt_11111"));
        assertFalse(Files.exists(bitFlipped), "Bit-flipped cache file must be auto-deleted");

        Path truncated = tempDir.resolve("corrupt_trunc.bin");
        Files.write(truncated, new byte[]{0x4F, 0x41, 0x4C, 0x47, 0x00, 0x00});
        assertNull(TagCacheCodec.readOrDeleteCorrupt(truncated, "tags/block", "fp_corrupt_11111"));
        assertFalse(Files.exists(truncated), "Truncated cache file must be auto-deleted");
    }

    @Test
    void filesAndDirectoryFingerprintDetectsEditsAndOrder(@TempDir Path tempDir) throws IOException {
        Path jarA = tempDir.resolve("modA.jar");
        Path jarB = tempDir.resolve("modB.jar");
        Files.writeString(jarA, "jar-a-v1", StandardCharsets.UTF_8);
        Files.writeString(jarB, "jar-b-v1", StandardCharsets.UTF_8);

        String fp1 = TagPackFingerprint.computeFilesFingerprint(List.of(jarA, jarB));
        String fpReordered = TagPackFingerprint.computeFilesFingerprint(List.of(jarB, jarA));
        assertNotEquals(fp1, fpReordered, "Pack order change must change fingerprint");

        // Size change invalidates fingerprint
        Files.writeString(jarA, "jar-a-v2-longer", StandardCharsets.UTF_8);
        String fpEdited = TagPackFingerprint.computeFilesFingerprint(List.of(jarA, jarB));
        assertNotEquals(fp1, fpEdited, "JAR size change must invalidate fingerprint");

        // Mtime change invalidates fingerprint
        Files.setLastModifiedTime(jarA, FileTime.fromMillis(System.currentTimeMillis() + 60_000L));
        String fpMtime = TagPackFingerprint.computeFilesFingerprint(List.of(jarA, jarB));
        assertNotEquals(fpEdited, fpMtime, "JAR mtime change must invalidate fingerprint");

        // Directory datapack edit invalidates fingerprint
        Path dpDir = tempDir.resolve("datapack");
        Path tagJson = dpDir.resolve("data").resolve("test").resolve("tags").resolve("block").resolve("a.json");
        Files.createDirectories(tagJson.getParent());
        Files.writeString(tagJson, "{\"values\":[\"minecraft:stone\"]}", StandardCharsets.UTF_8);
        String dirFp1 = TagPackFingerprint.computeFilesFingerprint(List.of(dpDir));
        Files.writeString(tagJson, "{\"values\":[\"minecraft:stone\",\"minecraft:dirt\"]}", StandardCharsets.UTF_8);
        String dirFp2 = TagPackFingerprint.computeFilesFingerprint(List.of(dpDir));
        assertNotEquals(dirFp1, dirFp2, "Datapack tag JSON edit must invalidate fingerprint");
    }

    @Test
    void killSwitchDisablesCache() {
        String prev = System.getProperty(TagModelCacheConfig.KILL_SWITCH_PROPERTY);
        try {
            System.clearProperty(TagModelCacheConfig.KILL_SWITCH_PROPERTY);
            assertTrue(TagModelCacheConfig.isEnabled());

            System.setProperty(TagModelCacheConfig.KILL_SWITCH_PROPERTY, "false");
            assertFalse(TagModelCacheConfig.isEnabled());

            System.setProperty(TagModelCacheConfig.KILL_SWITCH_PROPERTY, "0");
            assertFalse(TagModelCacheConfig.isEnabled());

            System.setProperty(TagModelCacheConfig.KILL_SWITCH_PROPERTY, "true");
            assertTrue(TagModelCacheConfig.isEnabled());
        } finally {
            if (prev == null) {
                System.clearProperty(TagModelCacheConfig.KILL_SWITCH_PROPERTY);
            } else {
                System.setProperty(TagModelCacheConfig.KILL_SWITCH_PROPERTY, prev);
            }
        }
    }

    @Test
    void distinctTagDirectoriesProduceDistinctCachePaths(@TempDir Path tempDir) {
        Path pBlock = TagModelCache.cacheFileFor(tempDir, "tags/block", "deadbeef01234567");
        Path pItem = TagModelCache.cacheFileFor(tempDir, "tags/item", "deadbeef01234567");
        assertNotEquals(pBlock, pItem);
    }

    @Test
    void generatedPackIsFingerprintedByContent() {
        Identifier file = Identifier.fromNamespaceAndPath("generated", "tags/item/planks.json");
        assertEquals(fingerprint(file, "{\"a\":1}"), fingerprint(file, "{\"a\":1}"));
        assertNotEquals(fingerprint(file, "{\"a\":1}"), fingerprint(file, "{\"a\":2}"));
    }

    @Test
    void virtualPackErrorOrNullEntryRemainsDeterministicAndInvalidatesOnRecovery() {
        Identifier file = Identifier.fromNamespaceAndPath("generated", "tags/item/broken.json");
        String err1 = fingerprintWithTagError(file, new IllegalStateException("stale trie entry"));
        String err2 = fingerprintWithTagError(file, new IllegalStateException("stale trie entry"));
        assertEquals(err1, err2, "Unreadable virtual tag must not poison fingerprint with nanoTime");

        String recovered = fingerprint(file, "{\"values\":[\"minecraft:stone\"]}");
        assertNotEquals(err1, recovered, "Recovered tag content must invalidate previous error fingerprint");

        String nullNs1 = fingerprintWithNullNamespaces();
        String nullNs2 = fingerprintWithNullNamespaces();
        assertEquals(nullNs1, nullNs2, "Null namespaces must yield a deterministic fingerprint");

        String listErr1 = fingerprintWithListError(new IllegalStateException("list failure"));
        String listErr2 = fingerprintWithListError(new IllegalStateException("list failure"));
        assertEquals(listErr1, listErr2, "listResources error must not poison fingerprint with nanoTime");
        assertNotEquals(listErr1, recovered);
    }

    @Test
    void forResourceManagerSingleFlightsConcurrentCallers() throws Exception {
        java.util.concurrent.atomic.AtomicInteger listPacksCalls = new java.util.concurrent.atomic.AtomicInteger();
        Identifier file = Identifier.fromNamespaceAndPath("generated", "tags/item/concurrent.json");
        PackResources pack = virtualPack(file, () -> new ByteArrayInputStream("{\"values\":[]}".getBytes(StandardCharsets.UTF_8)));
        net.minecraft.server.packs.resources.ResourceManager rm =
                (net.minecraft.server.packs.resources.ResourceManager) Proxy.newProxyInstance(
                        net.minecraft.server.packs.resources.ResourceManager.class.getClassLoader(),
                        new Class<?>[] {net.minecraft.server.packs.resources.ResourceManager.class},
                        (proxy, method, args) -> switch (method.getName()) {
                            case "listPacks" -> {
                                listPacksCalls.incrementAndGet();
                                Thread.sleep(30L);
                                yield Stream.of(pack);
                            }
                            case "hashCode" -> System.identityHashCode(proxy);
                            case "equals" -> proxy == args[0];
                            default -> throw new UnsupportedOperationException(method.getName());
                        });

        int threads = 8;
        java.util.concurrent.ExecutorService pool = java.util.concurrent.Executors.newFixedThreadPool(threads);
        java.util.concurrent.CountDownLatch ready = new java.util.concurrent.CountDownLatch(threads);
        java.util.concurrent.CountDownLatch go = new java.util.concurrent.CountDownLatch(1);
        try {
            List<java.util.concurrent.Future<String>> futures = new java.util.ArrayList<>(threads);
            for (int i = 0; i < threads; i++) {
                futures.add(pool.submit(() -> {
                    ready.countDown();
                    go.await();
                    return TagPackFingerprint.forResourceManager(rm);
                }));
            }
            assertTrue(ready.await(5, java.util.concurrent.TimeUnit.SECONDS));
            go.countDown();
            String first = futures.get(0).get(10, java.util.concurrent.TimeUnit.SECONDS);
            assertNotNull(first);
            for (var f : futures) {
                assertEquals(first, f.get(10, java.util.concurrent.TimeUnit.SECONDS));
            }
            assertEquals(1, listPacksCalls.get(), "Concurrent callers on same ResourceManager must compute fingerprint once");
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void filteringPackUnwrapsDelegateAndTracksFilterFlags() {
        Identifier file = Identifier.fromNamespaceAndPath("generated", "tags/item/filtered.json");
        PackResources delegateA = virtualPack(file, () -> new ByteArrayInputStream("{\"a\":1}".getBytes(StandardCharsets.UTF_8)));
        PackResources delegateB = virtualPack(file, () -> new ByteArrayInputStream("{\"a\":2}".getBytes(StandardCharsets.UTF_8)));

        PackResources wrappedA1 = new com.oalgocraft.core.resources.OalgoWorldgenPackFilter.FilteringPackResources(delegateA);
        PackResources wrappedA2 = new com.oalgocraft.core.resources.OalgoWorldgenPackFilter.FilteringPackResources(delegateA);
        PackResources wrappedB = new com.oalgocraft.core.resources.OalgoWorldgenPackFilter.FilteringPackResources(delegateB);

        assertEquals(hashPackHex(wrappedA1), hashPackHex(wrappedA2));
        assertNotEquals(hashPackHex(wrappedA1), hashPackHex(wrappedB));
    }

    @Test
    void largeVirtualTagOver8KiBMatchesSha256Exactly() throws Exception {
        String largeJson = "{\"values\":[" + "\"minecraft:stone\",".repeat(700) + "\"minecraft:dirt\"]}";
        assertTrue(largeJson.getBytes(StandardCharsets.UTF_8).length > 8192);
        Identifier file = Identifier.fromNamespaceAndPath("generated", "tags/item/large.json");

        // Compute legacy V1 framing digest directly as reference.
        MessageDigest ref = MessageDigest.getInstance("SHA-256");
        updateRefUtf(ref, "NS:1");
        updateRefUtf(ref, "generated");
        updateRefLong(ref, 1L);
        updateRefUtf(ref, file.toString());
        byte[] content = largeJson.getBytes(StandardCharsets.UTF_8);
        updateRefLong(ref, content.length);
        ref.update(content);
        String expected = HexFormat.of().formatHex(ref.digest());

        assertEquals(expected, fingerprint(file, largeJson));
    }

    private static void updateRefUtf(MessageDigest md, String s) {
        byte[] bytes = s.getBytes(StandardCharsets.UTF_8);
        updateRefLong(md, bytes.length);
        md.update(bytes);
    }

    private static void updateRefLong(MessageDigest md, long v) {
        for (int shift = 56; shift >= 0; shift -= 8) {
            md.update((byte) (v >>> shift));
        }
    }

    private static String fingerprint(Identifier file, String content) {
        return virtualHash(virtualPack(file, () -> new ByteArrayInputStream(content.getBytes(StandardCharsets.UTF_8))));
    }

    private static String fingerprintWithTagError(Identifier file, RuntimeException error) {
        return virtualHash(virtualPack(file, () -> {
            throw error;
        }));
    }

    private static String fingerprintWithNullNamespaces() {
        PackResources pack = (PackResources) Proxy.newProxyInstance(PackResources.class.getClassLoader(),
                new Class<?>[]{PackResources.class}, (proxy, method, args) -> switch (method.getName()) {
                    case "getNamespaces" -> null;
                    case "packId" -> "null_ns";
                    default -> throw new UnsupportedOperationException(method.getName());
                });
        return virtualHash(pack);
    }

    private static String fingerprintWithListError(RuntimeException error) {
        PackResources pack = (PackResources) Proxy.newProxyInstance(PackResources.class.getClassLoader(),
                new Class<?>[]{PackResources.class}, (proxy, method, args) -> switch (method.getName()) {
                    case "getNamespaces" -> Set.of("generated");
                    case "listResources" -> {
                        throw error;
                    }
                    case "packId" -> "list_err";
                    default -> throw new UnsupportedOperationException(method.getName());
                });
        return virtualHash(pack);
    }

    private static PackResources virtualPack(Identifier file, IoSupplier<InputStream> data) {
        return (PackResources) Proxy.newProxyInstance(PackResources.class.getClassLoader(),
                new Class<?>[]{PackResources.class}, (proxy, method, args) -> {
                    switch (method.getName()) {
                        case "getNamespaces":
                            return Set.of("generated");
                        case "packId":
                            return "generated_pack";
                        case "getResource":
                            return args[1].equals(file) ? data : null;
                        case "listResources":
                            if (file.getPath().startsWith(args[2] + "/")) {
                                ((PackResources.ResourceOutput) args[3]).accept(file, data);
                            }
                            return null;
                        default:
                            throw new UnsupportedOperationException(method.getName());
                    }
                });
    }

    private static String virtualHash(PackResources pack) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            TagPackFingerprint.hashVirtualPack(md, pack);
            return HexFormat.of().formatHex(md.digest());
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    private static String hashPackHex(PackResources pack) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            TagPackFingerprint.hashPack(md, pack);
            return HexFormat.of().formatHex(md.digest());
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
