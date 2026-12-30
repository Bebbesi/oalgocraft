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
}
