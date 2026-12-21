package com.oalgocraft.core.resources;

import com.google.gson.JsonObject;
import com.mojang.serialization.JsonOps;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.FilePackResources;
import net.minecraft.server.packs.PackLocationInfo;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.metadata.MetadataSectionType;
import net.minecraft.server.packs.repository.PackSource;
import net.minecraft.server.packs.resources.IoSupplier;
import net.minecraft.server.packs.resources.MultiPackResourceManager;
import net.minecraft.server.packs.resources.Resource;
import net.minecraft.server.packs.resources.ResourceFilterSection;
import net.minecraft.util.IdentifierPattern;
import net.neoforged.fml.jarcontents.CompositeJarContents;
import net.neoforged.fml.jarcontents.EmptyJarContents;
import net.neoforged.fml.jarcontents.FolderJarContents;
import net.neoforged.fml.jarcontents.JarContents;
import net.neoforged.fml.jarcontents.JarFileContents;
import net.neoforged.fml.jarcontents.JarResource;
import net.neoforged.fml.jarcontents.JarResourceVisitor;
import net.neoforged.neoforge.resource.JarContentsPackResources;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.lang.reflect.Field;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeMap;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.jar.Manifest;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class ArchivePackIndexTest {
    @TempDir
    Path tempDir;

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
    void mixinsAppliedToPackClasses() throws Exception {
        assertNotNull(FilePackResources.class.getDeclaredField("oalgocraft$dataIndex"));
        assertNotNull(FilePackResources.class.getDeclaredField("oalgocraft$clientIndex"));
        assertNotNull(JarContentsPackResources.class.getDeclaredField("oalgocraft$dataIndex"));
        assertNotNull(JarContentsPackResources.class.getDeclaredField("oalgocraft$clientIndex"));
        assertNotNull(FilePackResources.SharedZipFileAccess.class.getMethod("oalgocraft$getZipFile"));
        assertNotNull(FilePackResources.SharedZipFileAccess.class.getMethod("oalgocraft$getOrCreateZipFile"));
    }

    @Test
    void validatesSimpleRelativePathsAndRootPrefix() {
        assertTrue(ArchivePackIndex.isSimpleRelativePath("tags"));
        assertTrue(ArchivePackIndex.isSimpleRelativePath("tags/block/mineable"));
        assertTrue(ArchivePackIndex.isSimpleRelativePath("tags/a.b/c_d-e"));
        assertTrue(ArchivePackIndex.isSimpleRelativePath("a..b/c."));

        assertFalse(ArchivePackIndex.isSimpleRelativePath(null));
        assertFalse(ArchivePackIndex.isSimpleRelativePath(""));
        assertFalse(ArchivePackIndex.isSimpleRelativePath("/"));
        assertFalse(ArchivePackIndex.isSimpleRelativePath("/tags"));
        assertFalse(ArchivePackIndex.isSimpleRelativePath("tags/"));
        assertFalse(ArchivePackIndex.isSimpleRelativePath("tags//block"));
        assertFalse(ArchivePackIndex.isSimpleRelativePath("tags\\block"));
        assertFalse(ArchivePackIndex.isSimpleRelativePath("."));
        assertFalse(ArchivePackIndex.isSimpleRelativePath(".."));
        assertFalse(ArchivePackIndex.isSimpleRelativePath("tags/./block"));
        assertFalse(ArchivePackIndex.isSimpleRelativePath("tags/../block"));
        assertFalse(ArchivePackIndex.isSimpleRelativePath("tags/.."));

        assertEquals("data/", ArchivePackIndex.rootPrefix("", PackType.SERVER_DATA));
        assertEquals("assets/", ArchivePackIndex.rootPrefix(null, PackType.CLIENT_RESOURCES));
        assertEquals("datapacks/sub/data/", ArchivePackIndex.rootPrefix("datapacks/sub", PackType.SERVER_DATA));
    }

    @Test
    void identifiesIgnorableDocumentationReadmes() throws Exception {
        assertTrue(ArchivePackIndex.isIgnorableDocumentationPath("lang/README.txt"));
        assertTrue(ArchivePackIndex.isIgnorableDocumentationPath("lang/README.md"));
        assertTrue(ArchivePackIndex.isIgnorableDocumentationPath("custom/tacz_default_gun/README.txt"));
        assertTrue(ArchivePackIndex.isIgnorableDocumentationPath("README.txt"));
        assertTrue(ArchivePackIndex.isIgnorableDocumentationPath("README.md"));

        assertFalse(ArchivePackIndex.isIgnorableDocumentationPath(null));
        assertFalse(ArchivePackIndex.isIgnorableDocumentationPath(""));
        assertFalse(ArchivePackIndex.isIgnorableDocumentationPath("lang/en_us.json"));
        assertFalse(ArchivePackIndex.isIgnorableDocumentationPath("lang/readme.txt"));
        assertFalse(ArchivePackIndex.isIgnorableDocumentationPath("textures/BadCaps.png"));

        Path zipPath = writeZip(tempDir.resolve("neoforge_readme.jar"), Map.of(
                "assets/neoforge/lang/README.txt", "upstream readme",
                "assets/neoforge/lang/en_us.json", "{\"ok\":\"yes\"}"
        ));
        try (JarFileContents jfc = new JarFileContents(zipPath);
             JarContentsPackResources pack = new JarContentsPackResources(info("neoforge_readme"), jfc, "")) {
            assertEquals(
                    Map.of("neoforge:lang/en_us.json", "{\"ok\":\"yes\"}"),
                    collect(pack, PackType.CLIENT_RESOURCES, "neoforge", "lang")
            );
        }
    }

    @Test
    void prefixSliceDisambiguatesAdjacentAsciiCharacters() {
        String[] sorted = {
                "tags/block-extra/a.json",
                "tags/block.json",
                "tags/block/a.json",
                "tags/block/mineable/pickaxe.json",
                "tags/block/z.json",
                "tags/block0/a.json",
                "tags/block_entity/a.json",
                "tags/blocks/a.json"
        };
        int start = ArchivePackIndex.findPrefixStart(sorted, "tags/block/");
        int end = ArchivePackIndex.findPrefixEnd(sorted, "tags/block/", start);
        assertEquals(2, start);
        assertEquals(5, end);

        int emptyStart = ArchivePackIndex.findPrefixStart(sorted, "tags/missing/");
        int emptyEnd = ArchivePackIndex.findPrefixEnd(sorted, "tags/missing/", emptyStart);
        assertEquals(emptyStart, emptyEnd);
    }

    @Test
    void filePackResourcesParityPrefixAndClose() throws Exception {
        Map<String, String> entries = new LinkedHashMap<>();
        entries.put("data/demo/tags/block/a.json", "a");
        entries.put("data/demo/tags/block/mineable/pickaxe.json", "pick");
        entries.put("data/demo/tags/block-extra/x.json", "extra");
        entries.put("data/demo/tags/block.json", "file");
        entries.put("data/demo/tags/block_entity/be.json", "be");
        entries.put("data/demo/tags/blocks/bs.json", "bs");
        entries.put("data/demo/tags/block/BadUpper.json", "invalid");
        entries.put("data/demo/data_maps/item/foo.json", "dm");
        entries.put("data/InvalidNs/tags/block/no.json", "nope");
        entries.put("data/bare", "barefile");
        entries.put("assets/demo/models/item/sword.json", "model");
        entries.put("datapacks/sub/data/subns/tags/item/s.json", "sub");

        Path zipPath = writeZip(tempDir.resolve("mod.jar"), entries, "data/emptydir/");
        FilePackResources.SharedZipFileAccess access = new FilePackResources.SharedZipFileAccess(zipPath.toFile());
        Field dataField = FilePackResources.class.getDeclaredField("oalgocraft$dataIndex");
        dataField.setAccessible(true);

        try (FilePackResources pack = new FilePackResources(info("demo"), access, "")) {
            assertEquals(Set.of("demo", "bare", "emptydir"), pack.getNamespaces(PackType.SERVER_DATA));
            assertEquals(Set.of("demo"), pack.getNamespaces(PackType.CLIENT_RESOURCES));
            assertNotNull(dataField.get(pack));

            assertEquals(
                    Map.of(
                            "demo:tags/block/a.json", "a",
                            "demo:tags/block/mineable/pickaxe.json", "pick"
                    ),
                    collect(pack, PackType.SERVER_DATA, "demo", "tags/block")
            );
            assertEquals(
                    Map.of("demo:tags/block/mineable/pickaxe.json", "pick"),
                    collect(pack, PackType.SERVER_DATA, "demo", "tags/block/mineable")
            );
            assertEquals(Map.of(), collect(pack, PackType.SERVER_DATA, "demo", "tags/nonexistent"));
            assertEquals(Map.of(), collect(pack, PackType.SERVER_DATA, "emptydir", "tags"));
            assertEquals(Map.of(), collect(pack, PackType.SERVER_DATA, "bare", "tags"));
            assertEquals(Map.of(), collect(pack, PackType.SERVER_DATA, "unknown", "tags"));
            assertEquals(Map.of(), collect(pack, PackType.SERVER_DATA, "demo", "models"));
            assertEquals(Map.of("demo:models/item/sword.json", "model"),
                    collect(pack, PackType.CLIENT_RESOURCES, "demo", "models"));
            // Indexed getResource fast-path parity: hit, missing path, missing namespace, wrong PackType
            IoSupplier<InputStream> hitSup = pack.getResource(PackType.SERVER_DATA, Identifier.fromNamespaceAndPath("demo", "tags/block/a.json"));
            assertNotNull(hitSup);
            try (InputStream in = hitSup.get()) {
                assertEquals("a", new String(in.readAllBytes(), StandardCharsets.UTF_8));
            }
            assertNull(pack.getResource(PackType.SERVER_DATA, Identifier.fromNamespaceAndPath("demo", "tags/block/missing.json")));
            assertNull(pack.getResource(PackType.SERVER_DATA, Identifier.fromNamespaceAndPath("unknown", "tags/block/a.json")));
            assertNull(pack.getResource(PackType.CLIENT_RESOURCES, Identifier.fromNamespaceAndPath("demo", "tags/block/a.json")));
            // Empty path falls through to vanilla FilePackResources (s1 ends with "//" -> no match).
            assertEquals(Map.of(), collect(pack, PackType.SERVER_DATA, "demo", ""));

            pack.close();
            assertNull(dataField.get(pack));
        }

        // Sub-pack prefix
        FilePackResources.SharedZipFileAccess subAccess = new FilePackResources.SharedZipFileAccess(zipPath.toFile());
        try (FilePackResources sub = new FilePackResources(info("demo_sub"), subAccess, "datapacks/sub")) {
            assertEquals(Set.of("subns"), sub.getNamespaces(PackType.SERVER_DATA));
            assertEquals(Map.of("subns:tags/item/s.json", "sub"),
                    collect(sub, PackType.SERVER_DATA, "subns", "tags/item"));
            assertEquals(Map.of(), collect(sub, PackType.SERVER_DATA, "demo", "tags/block"));
        }

        // Missing archive fails gracefully just like vanilla.
        FilePackResources.SharedZipFileAccess missing =
                new FilePackResources.SharedZipFileAccess(tempDir.resolve("does_not_exist.jar").toFile());
        try (FilePackResources badPack = new FilePackResources(info("missing"), missing, "")) {
            assertEquals(Set.of(), badPack.getNamespaces(PackType.SERVER_DATA));
            assertEquals(Map.of(), collect(badPack, PackType.SERVER_DATA, "demo", "tags"));
        }
    }

    @Test
    void filePackResourcesDetectsSharedZipReopen() throws Exception {
        Path zipPath = writeZip(tempDir.resolve("reopen.jar"), Map.of("data/demo/tags/v1.json", "1"));
        FilePackResources.SharedZipFileAccess access = new FilePackResources.SharedZipFileAccess(zipPath.toFile());
        try (FilePackResources pack = new FilePackResources(info("reopen"), access, "")) {
            assertEquals(Map.of("demo:tags/v1.json", "1"), collect(pack, PackType.SERVER_DATA, "demo", "tags"));

            // Close underlying SharedZipFileAccess directly, replace archive, and re-query.
            access.close();
            writeZip(zipPath, Map.of(
                    "data/demo/tags/v1.json", "1b",
                    "data/demo/tags/v2.json", "2"
            ));
            assertEquals(
                    Map.of("demo:tags/v1.json", "1b", "demo:tags/v2.json", "2"),
                    collect(pack, PackType.SERVER_DATA, "demo", "tags")
            );
        }
    }

    @Test
    void filePackResourcesHandlesConcurrentLookups() throws Exception {
        Map<String, String> entries = new LinkedHashMap<>();
        for (int i = 0; i < 64; i++) {
            entries.put("data/demo/tags/item/t" + i + ".json", "v" + i);
        }
        Path zipPath = writeZip(tempDir.resolve("concurrent.jar"), entries);
        FilePackResources.SharedZipFileAccess access = new FilePackResources.SharedZipFileAccess(zipPath.toFile());
        ExecutorService pool = Executors.newFixedThreadPool(6);
        try (FilePackResources pack = new FilePackResources(info("conc"), access, "")) {
            CountDownLatch gate = new CountDownLatch(1);
            List<Future<Integer>> futures = new ArrayList<>();
            for (int t = 0; t < 12; t++) {
                final int idx = t;
                futures.add(pool.submit(() -> {
                    gate.await();
                    assertEquals(Set.of("demo"), pack.getNamespaces(PackType.SERVER_DATA));
                    if (idx % 2 == 0) {
                        return collect(pack, PackType.SERVER_DATA, "demo", "tags/item").size();
                    }
                    return collect(pack, PackType.SERVER_DATA, "demo", "tags/missing_" + idx).size();
                }));
            }
            gate.countDown();
            for (int t = 0; t < 12; t++) {
                assertEquals(t % 2 == 0 ? 64 : 0, futures.get(t).get());
            }
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void jarContentsPackResourcesIndexesArchivesOnlyAndPreservesSemantics() throws Exception {
        Path jar1 = writeZip(tempDir.resolve("j1.jar"), Map.of(
                "data/demo/tags/block/a.json", "a",
                "data/demo/tags/block/BadUpper.json", "bad",
                "data/InvalidNs/tags/x.json", "no",
                "data/bare", "bare",
                "sub/data/demo/tags/block/s.json", "sub"
        ));
        Path jar2 = writeZip(tempDir.resolve("j2.jar"), Map.of(
                "data/other/tags/item/b.json", "b"
        ));
        Path folder = Files.createDirectories(tempDir.resolve("live_folder"));
        Path liveFile1 = folder.resolve("data/demo/tags/f1.json");
        Files.createDirectories(liveFile1.getParent());
        Files.writeString(liveFile1, "1", StandardCharsets.UTF_8);

        Field dataField = JarContentsPackResources.class.getDeclaredField("oalgocraft$dataIndex");
        dataField.setAccessible(true);

        try (JarFileContents jfc1 = new JarFileContents(jar1);
             JarFileContents jfc2 = new JarFileContents(jar2);
             EmptyJarContents empty = new EmptyJarContents(tempDir.resolve("empty.jar"));
             FolderJarContents fjc = new FolderJarContents(folder);
             CompositeJarContents compJars = new CompositeJarContents(List.of(jfc1, jfc2));
             CompositeJarContents compMixed = new CompositeJarContents(List.of(jfc1, fjc))) {

            assertTrue(ArchivePackIndex.isIndexableJarContents(jfc1));
            assertTrue(ArchivePackIndex.isIndexableJarContents(empty));
            assertTrue(ArchivePackIndex.isIndexableJarContents(compJars));
            assertFalse(ArchivePackIndex.isIndexableJarContents(fjc));
            assertFalse(ArchivePackIndex.isIndexableJarContents(compMixed));
            assertFalse(ArchivePackIndex.isIndexableJarContents(null));

            // JarFileContents: indexed, excludes bare "data/bare" (matches vanilla JarContentsPackResources)
            JarContentsPackResources jarPack = new JarContentsPackResources(info("j1"), jfc1, "");
            assertEquals(Set.of("demo"), jarPack.getNamespaces(PackType.SERVER_DATA));
            assertNotNull(dataField.get(jarPack));
            assertEquals(Map.of("demo:tags/block/a.json", "a"),
                    collect(jarPack, PackType.SERVER_DATA, "demo", "tags/block"));
            assertEquals(Map.of(), collect(jarPack, PackType.SERVER_DATA, "demo", "tags/missing"));
            IoSupplier<InputStream> jarHit = jarPack.getResource(PackType.SERVER_DATA, Identifier.fromNamespaceAndPath("demo", "tags/block/a.json"));
            assertNotNull(jarHit);
            try (InputStream in = jarHit.get()) {
                assertEquals("a", new String(in.readAllBytes(), StandardCharsets.UTF_8));
            }
            assertNull(jarPack.getResource(PackType.SERVER_DATA, Identifier.fromNamespaceAndPath("demo", "tags/block/missing.json")));
            assertNull(jarPack.getResource(PackType.SERVER_DATA, Identifier.fromNamespaceAndPath("unknown", "tags/block/a.json")));
            // Path traversal falls through to vanilla PathNormalization and throws.
            assertThrows(IllegalArgumentException.class,
                    () -> collect(jarPack, PackType.SERVER_DATA, "demo", "tags/../block"));
            jarPack.close();
            assertNull(dataField.get(jarPack));

            // Non-empty prefix
            JarContentsPackResources subPack = new JarContentsPackResources(info("j1_sub"), jfc1, "sub");
            assertEquals(Map.of("demo:tags/block/s.json", "sub"),
                    collect(subPack, PackType.SERVER_DATA, "demo", "tags/block"));
            subPack.close();

            // Composite JAR+JAR
            JarContentsPackResources compPack = new JarContentsPackResources(info("comp"), compJars, "");
            assertEquals(Set.of("demo", "other"), compPack.getNamespaces(PackType.SERVER_DATA));
            assertEquals(Map.of("other:tags/item/b.json", "b"),
                    collect(compPack, PackType.SERVER_DATA, "other", "tags/item"));
            compPack.close();

            // EmptyJarContents
            JarContentsPackResources emptyPack = new JarContentsPackResources(info("empty"), empty, "");
            assertEquals(Set.of(), emptyPack.getNamespaces(PackType.SERVER_DATA));
            assertEquals(Map.of(), collect(emptyPack, PackType.SERVER_DATA, "demo", "tags"));
            emptyPack.close();

            // FolderJarContents: NOT indexed -> newly added file on disk is immediately visible
            JarContentsPackResources folderPack = new JarContentsPackResources(info("folder"), fjc, "");
            assertEquals(Map.of("demo:tags/f1.json", "1"), collect(folderPack, PackType.SERVER_DATA, "demo", "tags"));
            assertNull(dataField.get(folderPack));
            Files.writeString(folder.resolve("data/demo/tags/f2.json"), "2", StandardCharsets.UTF_8);
            assertEquals(
                    Map.of("demo:tags/f1.json", "1", "demo:tags/f2.json", "2"),
                    collect(folderPack, PackType.SERVER_DATA, "demo", "tags")
            );
            folderPack.close();

            // Unknown custom JarContents: NOT indexed -> visitContent invoked on every call
            AtomicInteger visits = new AtomicInteger();
            JarContents custom = new CountingJarContents(visits);
            assertFalse(ArchivePackIndex.isIndexableJarContents(custom));
            JarContentsPackResources customPack = new JarContentsPackResources(info("custom"), custom, "");
            collect(customPack, PackType.SERVER_DATA, "demo", "tags");
            collect(customPack, PackType.SERVER_DATA, "demo", "tags");
            assertEquals(2, visits.get());
            assertNull(dataField.get(customPack));
            customPack.close();
        }
    }

    @Test
    void multiPackResourceManagerPreservesOrderFiltersAndDynamicPacks() throws Exception {
        Path lowZip = writeZip(tempDir.resolve("low.jar"), Map.of(
                "data/demo/tags/shared.json", "low",
                "data/demo/tags/filtered.json", "should_be_filtered",
                "data/demo/tags/only_low.json", "low_only"
        ));
        Path midJar = writeZip(tempDir.resolve("mid.jar"), Map.of(
                "data/demo/tags/shared.json", "mid"
        ));
        FilePackResources.SharedZipFileAccess lowAccess = new FilePackResources.SharedZipFileAccess(lowZip.toFile());
        Map<Identifier, String> dynamicEntries = new ConcurrentHashMap<>();
        Identifier dynId = Identifier.fromNamespaceAndPath("demo", "tags/dyn.json");
        dynamicEntries.put(dynId, "dyn1");
        AtomicInteger dynamicCalls = new AtomicInteger();

        PackResources filterPack = new FilterOnlyPack("filter", "demo", "tags/filtered\\.json");
        PackResources dynamicPack = new DynamicTestPack("dyn", dynamicEntries, dynamicCalls);

        try (JarFileContents midContents = new JarFileContents(midJar);
             MultiPackResourceManager mgr = new MultiPackResourceManager(
                     PackType.SERVER_DATA,
                     List.of(
                             new FilePackResources(info("low"), lowAccess, ""),
                             new JarContentsPackResources(info("mid"), midContents, ""),
                             filterPack,
                             dynamicPack
                     )
             )) {
            Map<Identifier, Resource> listed = mgr.listResources("tags", id -> id.getPath().endsWith(".json"));
            assertFalse(listed.containsKey(Identifier.fromNamespaceAndPath("demo", "tags/filtered.json")));
            assertEquals("mid", readResource(listed.get(Identifier.fromNamespaceAndPath("demo", "tags/shared.json"))));
            assertEquals("low_only", readResource(listed.get(Identifier.fromNamespaceAndPath("demo", "tags/only_low.json"))));
            assertEquals("dyn1", readResource(listed.get(dynId)));

            Map<Identifier, List<Resource>> stacks = mgr.listResourceStacks("tags", id -> id.getPath().endsWith(".json"));
            List<Resource> sharedStack = stacks.get(Identifier.fromNamespaceAndPath("demo", "tags/shared.json"));
            assertEquals(2, sharedStack.size());
            assertEquals("low", readResource(sharedStack.get(0)));
            assertEquals("mid", readResource(sharedStack.get(1)));

            // Dynamic pack is never cached/skipped: mutation is visible on the next query.
            int callsBefore = dynamicCalls.get();
            dynamicEntries.put(dynId, "dyn2");
            assertEquals("dyn2", readResource(mgr.listResources("tags", id -> true).get(dynId)));
            assertTrue(dynamicCalls.get() > callsBefore);
        }
    }

    private static String readResource(Resource resource) throws IOException {
        assertNotNull(resource);
        try (InputStream in = resource.open()) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
    }

    private static final class FilterOnlyPack implements PackResources {
        private final PackLocationInfo loc;
        private final ResourceFilterSection filter;

        FilterOnlyPack(String id, String nsPattern, String pathPattern) {
            this.loc = info(id);
            JsonObject obj = new JsonObject();
            obj.addProperty("namespace", nsPattern);
            obj.addProperty("path", pathPattern);
            this.filter = new ResourceFilterSection(List.of(
                    IdentifierPattern.CODEC.parse(JsonOps.INSTANCE, obj).getOrThrow()
            ));
        }

        @Override public IoSupplier<InputStream> getRootResource(String... elements) { return null; }
        @Override public IoSupplier<InputStream> getResource(PackType type, Identifier location) { return null; }
        @Override public void listResources(PackType type, String namespace, String path, ResourceOutput out) {}
        @Override public Set<String> getNamespaces(PackType type) { return Set.of(); }

        @Override
        @SuppressWarnings("unchecked")
        public <T> T getMetadataSection(MetadataSectionType<T> type) {
            return type == ResourceFilterSection.TYPE ? (T) this.filter : null;
        }

        @Override public PackLocationInfo location() { return this.loc; }
        @Override public void close() {}
    }

    private static final class DynamicTestPack implements PackResources {
        private final PackLocationInfo loc;
        private final Map<Identifier, String> entries;
        private final AtomicInteger calls;

        DynamicTestPack(String id, Map<Identifier, String> entries, AtomicInteger calls) {
            this.loc = info(id);
            this.entries = entries;
            this.calls = calls;
        }

        @Override public IoSupplier<InputStream> getRootResource(String... elements) { return null; }

        @Override
        public IoSupplier<InputStream> getResource(PackType type, Identifier location) {
            String v = this.entries.get(location);
            return v == null ? null : () -> new ByteArrayInputStream(v.getBytes(StandardCharsets.UTF_8));
        }

        @Override
        public void listResources(PackType type, String namespace, String path, ResourceOutput out) {
            this.calls.incrementAndGet();
            String pfx = path.isEmpty() ? "" : path + "/";
            for (Map.Entry<Identifier, String> e : this.entries.entrySet()) {
                if (e.getKey().getNamespace().equals(namespace) && e.getKey().getPath().startsWith(pfx)) {
                    byte[] bytes = e.getValue().getBytes(StandardCharsets.UTF_8);
                    out.accept(e.getKey(), () -> new ByteArrayInputStream(bytes));
                }
            }
        }

        @Override public Set<String> getNamespaces(PackType type) { return Set.of("demo"); }
        @Override public <T> T getMetadataSection(MetadataSectionType<T> type) { return null; }
        @Override public PackLocationInfo location() { return this.loc; }
        @Override public void close() {}
    }

    private static final class CountingJarContents implements JarContents {
        private final AtomicInteger visits;

        CountingJarContents(AtomicInteger visits) {
            this.visits = visits;
        }

        @Override public Path getPrimaryPath() { return Path.of("virtual"); }
        @Override public Collection<Path> getContentRoots() { return List.of(); }
        @Override public Optional<String> getChecksum() { return Optional.empty(); }
        @Override public Manifest getManifest() { return new Manifest(); }
        @Override public Optional<URI> findFile(String relativePath) { return Optional.empty(); }
        @Override public JarResource get(String relativePath) { return null; }
        @Override public boolean containsFile(String relativePath) { return false; }
        @Override public InputStream openFile(String relativePath) { return null; }
        @Override public byte[] readFile(String relativePath) { return null; }

        @Override
        public void visitContent(String startingFolder, JarResourceVisitor visitor) {
            this.visits.incrementAndGet();
        }

        @Override public void close() {}
    }
}
