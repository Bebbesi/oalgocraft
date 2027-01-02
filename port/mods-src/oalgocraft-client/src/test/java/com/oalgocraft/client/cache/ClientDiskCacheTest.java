package com.oalgocraft.client.cache;

import java.io.ByteArrayInputStream;
import java.io.InputStream;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.util.Set;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.resources.IoSupplier;
import java.util.ArrayList;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

class ClientDiskCacheTest {

    @Test
    void packFingerprintIsDeterministicAndOrderSensitive() {
        PackFingerprint a1 = PackFingerprint.computeFromDescriptors(List.of("P|vanilla", "P|mod_a", "M|F|a.jar|100|1000"));
        PackFingerprint a2 = PackFingerprint.computeFromDescriptors(List.of("P|vanilla", "P|mod_a", "M|F|a.jar|100|1000"));
        PackFingerprint reordered = PackFingerprint.computeFromDescriptors(List.of("P|mod_a", "P|vanilla", "M|F|a.jar|100|1000"));
        PackFingerprint modified = PackFingerprint.computeFromDescriptors(List.of("P|vanilla", "P|mod_a", "M|F|a.jar|101|1000"));

        assertEquals(a1.shortHex(), a2.shortHex());
        assertArrayEquals(a1.sha256(), a2.sha256());
        assertNotEquals(a1.shortHex(), reordered.shortHex());
        assertNotEquals(a1.shortHex(), modified.shortHex());
    }

    @Test
    void languageCacheHitMissRoundTripIncludingUnicodeAndLongStrings(@TempDir Path tmpDir) {
        PackFingerprint fp = PackFingerprint.computeFromDescriptors(List.of("P|vanilla", "N|minecraft"));
        List<String> lang = List.of("en_us");

        assertNull(LanguageDiskCache.load(tmpDir, lang, fp));

        Map<String, String> original = new LinkedHashMap<>();
        original.put("item.minecraft.diamond", "Diamond");
        original.put("gui.oalgocraft.unicode", "Caffè — 日本語 — 💎");
        original.put("gui.oalgocraft.empty", "");
        original.put("gui.oalgocraft.long", "x".repeat(80_000));

        LanguageDiskCache.save(tmpDir, lang, fp, original);
        assertTrue(Files.isRegularFile(LanguageDiskCache.cacheFile(tmpDir, lang, fp)));

        Map<String, String> loaded = LanguageDiskCache.load(tmpDir, lang, fp);
        assertNotNull(loaded);
        assertEquals(original, loaded);
    }

    @Test
    void languageCacheInvalidatesOnFingerprintChangeAndPrunesStale(@TempDir Path tmpDir) {
        PackFingerprint fp1 = PackFingerprint.computeFromDescriptors(List.of("M|F|mod.jar|100|1000"));
        PackFingerprint fp2 = PackFingerprint.computeFromDescriptors(List.of("M|F|mod.jar|200|2000"));
        List<String> lang = List.of("en_us");

        LanguageDiskCache.save(tmpDir, lang, fp1, Map.of("k", "v1"));
        Path f1 = LanguageDiskCache.cacheFile(tmpDir, lang, fp1);
        assertTrue(Files.isRegularFile(f1));

        // Different fingerprint -> miss
        assertNull(LanguageDiskCache.load(tmpDir, lang, fp2));

        // Saving fp2 prunes stale fp1 file
        LanguageDiskCache.save(tmpDir, lang, fp2, Map.of("k", "v2"));
        assertFalse(Files.exists(f1));
        assertEquals(Map.of("k", "v2"), LanguageDiskCache.load(tmpDir, lang, fp2));
    }

    @Test
    void languageCacheDeletesCorruptAndTruncatedFilesSilently(@TempDir Path tmpDir) throws Exception {
        PackFingerprint fp = PackFingerprint.computeFromDescriptors(List.of("P|test"));
        List<String> lang = List.of("en_us");
        LanguageDiskCache.save(tmpDir, lang, fp, Map.of("a", "b", "c", "d"));

        Path file = LanguageDiskCache.cacheFile(tmpDir, lang, fp);
        byte[] bytes = Files.readAllBytes(file);

        // 1. Corrupt single byte in payload -> CRC mismatch -> null + deleted
        byte[] tampered = bytes.clone();
        tampered[tampered.length - 6] ^= 0x55;
        Files.write(file, tampered);
        assertNull(LanguageDiskCache.load(tmpDir, lang, fp));
        assertFalse(Files.exists(file));

        // 2. Truncated file -> EOF -> null + deleted
        Files.write(file, new byte[] { 0x4F, 0x41, 0x4C, 0x47, 0, 0 });
        assertNull(LanguageDiskCache.load(tmpDir, lang, fp));
        assertFalse(Files.exists(file));
    }

    @Test
    void soundDefinitionsCacheHitMissInvalidationAndCorruption(@TempDir Path tmpDir) throws Exception {
        PackFingerprint fp1 = PackFingerprint.computeFromDescriptors(List.of("P|vanilla", "N|oalgocraft_client"));
        PackFingerprint fp2 = PackFingerprint.computeFromDescriptors(List.of("P|vanilla", "N|oalgocraft_client", "N|extra"));

        assertNull(SoundDefinitionsDiskCache.load(tmpDir, fp1));

        List<SoundDefinitionsDiskCache.CachedRegistration> entries = List.of(
                new SoundDefinitionsDiskCache.CachedRegistration(
                        "minecraft:block.stone.break",
                        false,
                        "subtitles.block.generic.break",
                        List.of(
                                new SoundDefinitionsDiskCache.CachedSound("minecraft:dig/stone1", 1.0f, 0.8f, 2, (byte) 0, false, false, 16),
                                new SoundDefinitionsDiskCache.CachedSound("minecraft:dig/stone2", 0.9f, 1.1f, 1, (byte) 0, true, true, 32)
                        )
                ),
                new SoundDefinitionsDiskCache.CachedRegistration(
                        "oalgocraft_client:custom.alias",
                        true,
                        null,
                        List.of(
                                new SoundDefinitionsDiskCache.CachedSound("minecraft:block.stone.break", 0.5f, 1.0f, 1, (byte) 1, false, false, 16)
                        )
                )
        );

        SoundDefinitionsDiskCache.save(tmpDir, fp1, entries);
        List<SoundDefinitionsDiskCache.CachedRegistration> loaded = SoundDefinitionsDiskCache.load(tmpDir, fp1);
        assertEquals(entries, loaded);

        // Fingerprint mismatch -> miss
        assertNull(SoundDefinitionsDiskCache.load(tmpDir, fp2));

        // Saving fp2 prunes fp1
        Path f1 = SoundDefinitionsDiskCache.cacheFile(tmpDir, fp1);
        SoundDefinitionsDiskCache.save(tmpDir, fp2, entries);
        assertFalse(Files.exists(f1));

        // Tampered file -> null + deleted
        Path f2 = SoundDefinitionsDiskCache.cacheFile(tmpDir, fp2);
        byte[] bytes = Files.readAllBytes(f2);
        bytes[bytes.length - 5] ^= 0x7F;
        Files.write(f2, bytes);
        assertNull(SoundDefinitionsDiskCache.load(tmpDir, fp2));
        assertFalse(Files.exists(f2));
    }

    @Test
    void killSwitchesDisableCaches() {
        String prevLang = System.getProperty("oalgocraft.cache.lang");
        String prevSounds = System.getProperty("oalgocraft.cache.sounds");
        try {
            System.clearProperty("oalgocraft.cache.lang");
            System.clearProperty("oalgocraft.cache.sounds");
            assertTrue(LanguageDiskCache.isEnabled());
            assertTrue(SoundDefinitionsDiskCache.isEnabled());

            System.setProperty("oalgocraft.cache.lang", "false");
            System.setProperty("oalgocraft.cache.sounds", "false");
            assertFalse(LanguageDiskCache.isEnabled());
            assertFalse(SoundDefinitionsDiskCache.isEnabled());
        } finally {
            if (prevLang == null) System.clearProperty("oalgocraft.cache.lang");
            else System.setProperty("oalgocraft.cache.lang", prevLang);
            if (prevSounds == null) System.clearProperty("oalgocraft.cache.sounds");
            else System.setProperty("oalgocraft.cache.sounds", prevSounds);
        }
    }

    @Test
    void generatedPackIsFingerprintedByContent() {
        Identifier file = Identifier.fromNamespaceAndPath("generated", "lang/en_us.json");
        assertEquals(fingerprint(file, "{\"a\":1}"), fingerprint(file, "{\"a\":1}"));
        assertNotEquals(fingerprint(file, "{\"a\":1}"), fingerprint(file, "{\"a\":2}"));
    }

    private static String fingerprint(Identifier file, String content) {
        PackResources pack = (PackResources) Proxy.newProxyInstance(PackResources.class.getClassLoader(),
                new Class<?>[]{PackResources.class}, (proxy, method, args) -> {
                    IoSupplier<InputStream> data = () -> new ByteArrayInputStream(content.getBytes(StandardCharsets.UTF_8));
                    switch (method.getName()) {
                        case "getNamespaces":
                            return Set.of("generated");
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
        List<String> descriptors = new ArrayList<>();
        PackFingerprint.appendContent(descriptors, pack);
        assertEquals(1, descriptors.size());
        return PackFingerprint.computeFromDescriptors(descriptors).shortHex();
    }

    @Test
    void detectsModernFixLazyDynamicLanguageMapClassName() {
        assertFalse(LanguageDiskCache.isLazyDynamicMap(null));
        assertFalse(LanguageDiskCache.isLazyDynamicMap(Map.of("a", "b")));
    }

    @Test
    void skipsSaveForModernFixLazyDynamicLanguageMap(@TempDir Path tmpDir) throws Exception {
        // Compile/load a minimal dummy map in org.embeddedt.modernfix.dynamiclanguages without depending on ModernFix.
        byte[] dummyBytes = buildDummyDynamicLanguageMapBytes();
        ClassLoader loader = new ClassLoader(getClass().getClassLoader()) {
            @Override
            protected Class<?> findClass(String name) throws ClassNotFoundException {
                if ("org.embeddedt.modernfix.dynamiclanguages.DynamicLanguageMap".equals(name)) {
                    return defineClass(name, dummyBytes, 0, dummyBytes.length);
                }
                return super.findClass(name);
            }
        };
        @SuppressWarnings("unchecked")
        Map<String, String> lazyMap = (Map<String, String>) loader
                .loadClass("org.embeddedt.modernfix.dynamiclanguages.DynamicLanguageMap")
                .getDeclaredConstructor()
                .newInstance();
        lazyMap.put("item.minecraft.diamond", "Diamond");
        assertTrue(LanguageDiskCache.isLazyDynamicMap(lazyMap));

        PackFingerprint fp = PackFingerprint.computeFromDescriptors(List.of("P|vanilla"));
        List<String> lang = List.of("en_us");
        LanguageDiskCache.save(tmpDir, lang, fp, lazyMap);
        assertFalse(Files.exists(LanguageDiskCache.cacheFile(tmpDir, lang, fp)));
    }

    private static byte[] buildDummyDynamicLanguageMapBytes() throws Exception {
        var cw = new org.objectweb.asm.ClassWriter(org.objectweb.asm.ClassWriter.COMPUTE_MAXS);
        cw.visit(org.objectweb.asm.Opcodes.V25,
                org.objectweb.asm.Opcodes.ACC_PUBLIC | org.objectweb.asm.Opcodes.ACC_SUPER,
                "org/embeddedt/modernfix/dynamiclanguages/DynamicLanguageMap",
                null,
                "java/util/HashMap",
                null);
        var ctor = cw.visitMethod(org.objectweb.asm.Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(org.objectweb.asm.Opcodes.ALOAD, 0);
        ctor.visitMethodInsn(org.objectweb.asm.Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false);
        ctor.visitInsn(org.objectweb.asm.Opcodes.RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    private static PackResources mockClientPack(String packId, Map<Identifier, String> resources) {
        Set<String> namespaces = new java.util.TreeSet<>();
        for (Identifier id : resources.keySet()) {
            namespaces.add(id.getNamespace());
        }
        return (PackResources) Proxy.newProxyInstance(PackResources.class.getClassLoader(),
                new Class<?>[]{PackResources.class}, (proxy, method, args) -> switch (method.getName()) {
                    case "packId" -> packId;
                    case "getNamespaces" -> namespaces;
                    case "getResource" -> {
                        String body = resources.get(args[1]);
                        yield body == null ? null
                                : (IoSupplier<InputStream>) () -> new ByteArrayInputStream(body.getBytes(StandardCharsets.UTF_8));
                    }
                    case "listResources" -> {
                        String ns = (String) args[1];
                        String prefix = args[2] + "/";
                        PackResources.ResourceOutput out = (PackResources.ResourceOutput) args[3];
                        for (Map.Entry<Identifier, String> e : resources.entrySet()) {
                            if (ns.equals(e.getKey().getNamespace()) && e.getKey().getPath().startsWith(prefix)) {
                                String body = e.getValue();
                                out.accept(e.getKey(), () -> new ByteArrayInputStream(body.getBytes(StandardCharsets.UTF_8)));
                            }
                        }
                        yield null;
                    }
                    case "close" -> null;
                    default -> throw new UnsupportedOperationException(method.getName());
                });
    }

    @Test
    void soundFingerprintIgnoresNonSoundModsAndLangEditsAndInvalidatesOnSoundsChange(@TempDir Path tmpDir) {
        Identifier soundId = Identifier.fromNamespaceAndPath("minecraft", "sounds.json");
        Identifier langId = Identifier.fromNamespaceAndPath("minecraft", "lang/en_us.json");
        Identifier modLangId = Identifier.fromNamespaceAndPath("mezz_config", "lang/en_us.json");
        Identifier overrideSoundId = Identifier.fromNamespaceAndPath("minecraft", "sounds.json");

        PackResources baseSoundsV1 = mockClientPack("mod/vanilla", Map.of(
                soundId, "{\"block.stone.break\":{\"sounds\":[\"dig/stone1\"]}}",
                langId, "{\"item.stone\":\"Stone\"}"));
        PackResources baseSoundsLangEdited = mockClientPack("mod/vanilla", Map.of(
                soundId, "{\"block.stone.break\":{\"sounds\":[\"dig/stone1\"]}}",
                langId, "{\"item.stone\":\"Updated Stone Localization\"}"));
        PackResources nonSoundMod = mockClientPack("mod/mezz_config_gui", Map.of(
                modLangId, "{\"mezz_config.title\":\"Config\"}"));
        PackResources soundEdited = mockClientPack("mod/vanilla", Map.of(
                soundId, "{\"block.stone.break\":{\"sounds\":[\"dig/stone2\"]}}"));
        PackResources overridePack = mockClientPack("file/sound_pack", Map.of(
                overrideSoundId, "{\"block.stone.break\":{\"replace\":true,\"sounds\":[\"dig/custom\"]}}"));

        PackFingerprint fp1 = PackFingerprint.forSounds(java.util.stream.Stream.of(baseSoundsV1));
        PackFingerprint fpWithNonSoundModAndLangEdit = PackFingerprint.forSounds(
                java.util.stream.Stream.of(baseSoundsLangEdited, nonSoundMod));
        assertEquals(fp1.shortHex(), fpWithNonSoundModAndLangEdit.shortHex(),
                "Adding/updating non-sound mods or editing lang/ must NOT invalidate SoundDefinitionsDiskCache");
        assertArrayEquals(fp1.sha256(), fpWithNonSoundModAndLangEdit.sha256());

        // End-to-end SoundDefinitionsDiskCache warm HIT across unrelated mod update!
        List<SoundDefinitionsDiskCache.CachedRegistration> regs = List.of(
                new SoundDefinitionsDiskCache.CachedRegistration(
                        "minecraft:block.stone.break", false, null,
                        List.of(new SoundDefinitionsDiskCache.CachedSound("minecraft:dig/stone1", 1f, 1f, 1, (byte) 0, false, false, 16))));
        SoundDefinitionsDiskCache.save(tmpDir, fp1, regs);
        assertEquals(regs, SoundDefinitionsDiskCache.load(tmpDir, fpWithNonSoundModAndLangEdit));

        // 1-byte sounds.json edit MUST invalidate
        PackFingerprint fpSoundChanged = PackFingerprint.forSounds(java.util.stream.Stream.of(soundEdited));
        assertNotEquals(fp1.shortHex(), fpSoundChanged.shortHex());
        assertNull(SoundDefinitionsDiskCache.load(tmpDir, fpSoundChanged));

        // Reordering two packs that BOTH define sounds.json MUST invalidate
        PackFingerprint fpOrderAB = PackFingerprint.forSounds(java.util.stream.Stream.of(baseSoundsV1, overridePack));
        PackFingerprint fpOrderBA = PackFingerprint.forSounds(java.util.stream.Stream.of(overridePack, baseSoundsV1));
        assertNotEquals(fpOrderAB.shortHex(), fpOrderBA.shortHex());
    }

    @Test
    void soundFingerprintSingleFlightsConcurrentCallers() throws Exception {
        java.util.concurrent.atomic.AtomicInteger listCalls = new java.util.concurrent.atomic.AtomicInteger();
        PackResources p = mockClientPack("mod/a", Map.of(
                Identifier.fromNamespaceAndPath("mod_a", "sounds.json"), "{}"));
        net.minecraft.server.packs.resources.ResourceManager rm =
                (net.minecraft.server.packs.resources.ResourceManager) Proxy.newProxyInstance(
                        net.minecraft.server.packs.resources.ResourceManager.class.getClassLoader(),
                        new Class<?>[]{net.minecraft.server.packs.resources.ResourceManager.class},
                        (proxy, method, args) -> switch (method.getName()) {
                            case "listPacks" -> {
                                listCalls.incrementAndGet();
                                Thread.sleep(25L);
                                yield java.util.stream.Stream.of(p);
                            }
                            case "hashCode" -> System.identityHashCode(proxy);
                            case "equals" -> proxy == args[0];
                            default -> throw new UnsupportedOperationException(method.getName());
                        });

        int threads = 8;
        var pool = java.util.concurrent.Executors.newFixedThreadPool(threads);
        var ready = new java.util.concurrent.CountDownLatch(threads);
        var go = new java.util.concurrent.CountDownLatch(1);
        try {
            List<java.util.concurrent.Future<PackFingerprint>> futures = new ArrayList<>();
            for (int i = 0; i < threads; i++) {
                futures.add(pool.submit(() -> {
                    ready.countDown();
                    go.await();
                    return PackFingerprint.forSounds(rm);
                }));
            }
            assertTrue(ready.await(5, java.util.concurrent.TimeUnit.SECONDS));
            go.countDown();
            PackFingerprint first = futures.get(0).get(10, java.util.concurrent.TimeUnit.SECONDS);
            for (var f : futures) {
                assertEquals(first.shortHex(), f.get(10, java.util.concurrent.TimeUnit.SECONDS).shortHex());
            }
            assertEquals(1, listCalls.get(), "Concurrent forSounds callers must single-flight");
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void languageDiskCacheShortCircuitsWhenModernFixDynamicLanguagesActive() throws Exception {
        byte[] enabledBytes = buildDummyModernFixPluginBytes(true);
        byte[] disabledBytes = buildDummyModernFixPluginBytes(false);

        ClassLoader enabledLoader = new ClassLoader(getClass().getClassLoader()) {
            @Override
            protected Class<?> findClass(String name) throws ClassNotFoundException {
                if ("org.embeddedt.modernfix.core.ModernFixMixinPlugin".equals(name)) {
                    return defineClass(name, enabledBytes, 0, enabledBytes.length);
                }
                return super.findClass(name);
            }
        };
        ClassLoader disabledLoader = new ClassLoader(getClass().getClassLoader()) {
            @Override
            protected Class<?> findClass(String name) throws ClassNotFoundException {
                if ("org.embeddedt.modernfix.core.ModernFixMixinPlugin".equals(name)) {
                    return defineClass(name, disabledBytes, 0, disabledBytes.length);
                }
                return super.findClass(name);
            }
        };

        // Initialize static `instance` field in each isolated classloader.
        Class<?> enCls = enabledLoader.loadClass("org.embeddedt.modernfix.core.ModernFixMixinPlugin");
        enCls.getField("instance").set(null, enCls.getDeclaredConstructor().newInstance());
        Class<?> disCls = disabledLoader.loadClass("org.embeddedt.modernfix.core.ModernFixMixinPlugin");
        disCls.getField("instance").set(null, disCls.getDeclaredConstructor().newInstance());

        assertTrue(LanguageDiskCache.probeModernFixDynamicLanguages(enabledLoader),
                "must detect active ModernFix mixin.perf.dynamic_languages");
        assertFalse(LanguageDiskCache.probeModernFixDynamicLanguages(disabledLoader),
                "must remain active when ModernFix dynamic_languages is disabled");

        try {
            LanguageDiskCache.resetDynamicLanguagesDetectionForTests();
            assertTrue(LanguageDiskCache.shouldUseDiskCache());
            LanguageDiskCache.markDynamicLanguagesObserved();
            assertFalse(LanguageDiskCache.shouldUseDiskCache(),
                    "runtime latch must short-circuit LanguageDiskCache probes with zero PackFingerprint work");
        } finally {
            LanguageDiskCache.resetDynamicLanguagesDetectionForTests();
        }
    }

    private static byte[] buildDummyModernFixPluginBytes(boolean dynamicLangEnabled) {
        var cw = new org.objectweb.asm.ClassWriter(org.objectweb.asm.ClassWriter.COMPUTE_MAXS | org.objectweb.asm.ClassWriter.COMPUTE_FRAMES);
        String internal = "org/embeddedt/modernfix/core/ModernFixMixinPlugin";
        cw.visit(org.objectweb.asm.Opcodes.V25,
                org.objectweb.asm.Opcodes.ACC_PUBLIC | org.objectweb.asm.Opcodes.ACC_SUPER,
                internal, null, "java/lang/Object", null);
        cw.visitField(org.objectweb.asm.Opcodes.ACC_PUBLIC | org.objectweb.asm.Opcodes.ACC_STATIC,
                "instance", "L" + internal + ";", null, null).visitEnd();

        var ctor = cw.visitMethod(org.objectweb.asm.Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(org.objectweb.asm.Opcodes.ALOAD, 0);
        ctor.visitMethodInsn(org.objectweb.asm.Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        ctor.visitInsn(org.objectweb.asm.Opcodes.RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        var isOpt = cw.visitMethod(org.objectweb.asm.Opcodes.ACC_PUBLIC, "isOptionEnabled", "(Ljava/lang/String;)Z", null, null);
        isOpt.visitCode();
        var falseLabel = new org.objectweb.asm.Label();
        if (dynamicLangEnabled) {
            isOpt.visitLdcInsn("perf.dynamic_languages.ClientLanguageMixin");
            isOpt.visitVarInsn(org.objectweb.asm.Opcodes.ALOAD, 1);
            isOpt.visitMethodInsn(org.objectweb.asm.Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false);
            isOpt.visitJumpInsn(org.objectweb.asm.Opcodes.IFEQ, falseLabel);
            isOpt.visitInsn(org.objectweb.asm.Opcodes.ICONST_1);
            isOpt.visitInsn(org.objectweb.asm.Opcodes.IRETURN);
        }
        isOpt.visitLabel(falseLabel);
        isOpt.visitInsn(org.objectweb.asm.Opcodes.ICONST_0);
        isOpt.visitInsn(org.objectweb.asm.Opcodes.IRETURN);
        isOpt.visitMaxs(0, 0);
        isOpt.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }
}
