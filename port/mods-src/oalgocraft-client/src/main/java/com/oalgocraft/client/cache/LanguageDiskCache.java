package com.oalgocraft.client.cache;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.zip.CRC32;
import java.util.zip.CheckedInputStream;
import java.util.zip.CheckedOutputStream;

/**
 * Persistent binary disk cache for merged {@code ClientLanguage} translation maps.
 * Keyed by {@code (languageStack, PackFingerprint)} in {@code <gameDir>/.oalgocraft-cache/}.
 *
 * <p>Safety invariants:
 * <ul>
 *   <li>Kill-switch: {@code -Doalgocraft.cache.lang=false}</li>
 *   <li>Atomic temp-file write + move</li>
 *   <li>Full 32-byte SHA-256 fingerprint + CRC32 checksum verification</li>
 *   <li>Automatic silent delete + fallback on any corrupt/stale/truncated file</li>
 * </ul>
 */
public final class LanguageDiskCache {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-cache");
    private static final int MAGIC = 0x4F414C47; // "OALG"
    private static final int FORMAT_VERSION = 1;
    private static final int MAX_ENTRIES = 2_000_000;
    private static final int MAX_STRING_BYTES = 4 * 1024 * 1024;
    private static final String MODERNFIX_PLUGIN_CLASS = "org.embeddedt.modernfix.core.ModernFixMixinPlugin";
    private static final String MODERNFIX_DYNAMIC_LANG_OPTION = "perf.dynamic_languages.ClientLanguageMixin";

    private static volatile Boolean modernFixDynamicLanguagesActive;

    private LanguageDiskCache() {}

    public static boolean isEnabled() {
        return !"false".equalsIgnoreCase(System.getProperty("oalgocraft.cache.lang", "true"));
    }

    /**
     * Returns {@code true} when ModernFix's {@code mixin.perf.dynamic_languages} optimization is
     * active (meaning {@code ClientLanguage.storage} is replaced with a lazy
     * {@code DynamicLanguageMap} that is never serialized by {@link #save}). Cached once per JVM
     * so {@code ClientLanguageMixin.oalgo$tryLoadCachedLanguage} short-circuits with zero
     * {@link PackFingerprint} hashing and zero disk probes.
     */
    public static boolean isModernFixDynamicLanguagesActive() {
        Boolean cached = modernFixDynamicLanguagesActive;
        if (cached != null) {
            return cached;
        }
        boolean active = probeModernFixDynamicLanguages(LanguageDiskCache.class.getClassLoader());
        modernFixDynamicLanguagesActive = active;
        return active;
    }

    /**
     * Latches ModernFix dynamic-languages detection if a {@code DynamicLanguageMap} instance is
     * observed at runtime even if the early-config reflection probe did not match.
     */
    public static void markDynamicLanguagesObserved() {
        modernFixDynamicLanguagesActive = Boolean.TRUE;
    }

    static void resetDynamicLanguagesDetectionForTests() {
        modernFixDynamicLanguagesActive = null;
    }

    static boolean probeModernFixDynamicLanguages(ClassLoader loader) {
        try {
            Class<?> pluginClass = Class.forName(MODERNFIX_PLUGIN_CLASS, false, loader);
            Object instance = pluginClass.getField("instance").get(null);
            if (instance == null) {
                return false;
            }
            Object enabled = pluginClass
                    .getMethod("isOptionEnabled", String.class)
                    .invoke(instance, MODERNFIX_DYNAMIC_LANG_OPTION);
            return Boolean.TRUE.equals(enabled);
        } catch (Throwable ignored) {
            return false;
        }
    }

    /**
     * Returns {@code true} if {@code ClientLanguageMixin} should probe or persist the language
     * disk cache on this client (disabled when either the kill-switch is off or ModernFix
     * {@code DynamicLanguageMap} is active).
     */
    public static boolean shouldUseDiskCache() {
        return isEnabled() && !isModernFixDynamicLanguagesActive();
    }

    /**
     * Returns {@code true} when {@code translations} is a ModernFix lazy {@code DynamicLanguageMap}
     * wrapper. Iterating its {@code entrySet()} during disk-cache persistence would force every
     * language JSON file across all packs to be re-opened and re-parsed a second time, and any
     * missing lazy value returns {@code null}.
     */
    public static boolean isLazyDynamicMap(Map<String, String> translations) {
        return translations != null
                && translations.getClass().getName().startsWith("org.embeddedt.modernfix.dynamiclanguages.");
    }

    public static String langKey(List<String> languageStack) {
        String raw = String.join("_", languageStack).toLowerCase(Locale.ROOT);
        StringBuilder sb = new StringBuilder(raw.length());
        for (int i = 0; i < raw.length(); i++) {
            char c = raw.charAt(i);
            if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-') {
                sb.append(c);
            } else {
                sb.append('_');
            }
        }
        return sb.isEmpty() ? "default" : sb.toString();
    }

    public static Path cacheFile(Path cacheDir, List<String> languageStack, PackFingerprint fp) {
        return cacheDir.resolve("lang_" + langKey(languageStack) + "__" + fp.shortHex() + ".bin");
    }

    /**
     * Attempts to load the cached translation map. Returns {@code null} on miss or corruption
     * (deleting any corrupt file silently).
     */
    public static Map<String, String> load(Path cacheDir, List<String> languageStack, PackFingerprint fp) {
        Path file = cacheFile(cacheDir, languageStack, fp);
        if (!Files.isRegularFile(file)) {
            return null;
        }
        long t0 = System.nanoTime();
        try {
            CRC32 crc = new CRC32();
            try (DataInputStream in = new DataInputStream(
                    new CheckedInputStream(new BufferedInputStream(Files.newInputStream(file), 65536), crc))) {
                int magic = in.readInt();
                int version = in.readInt();
                if (magic != MAGIC || version != FORMAT_VERSION) {
                    deleteQuietly(file);
                    return null;
                }
                byte[] storedFp = new byte[32];
                in.readFully(storedFp);
                if (!Arrays.equals(storedFp, fp.sha256())) {
                    deleteQuietly(file);
                    return null;
                }
                int count = in.readInt();
                if (count < 0 || count > MAX_ENTRIES) {
                    deleteQuietly(file);
                    return null;
                }
                Map<String, String> map = HashMap.newHashMap(count);
                byte[][] scratchRef = { new byte[256] };
                for (int i = 0; i < count; i++) {
                    String k = readString(in, scratchRef);
                    String v = readString(in, scratchRef);
                    map.put(k, v);
                }
                int expectedCrc = (int) crc.getValue();
                // Read trailing checksum WITHOUT updating crc? Note: CheckedInputStream updates crc on read,
                // so we capture expectedCrc BEFORE reading the final 4-byte checksum!
                int storedCrc = in.readInt();
                if (storedCrc != expectedCrc) {
                    deleteQuietly(file);
                    return null;
                }
                if (in.read() != -1) {
                    // Trailing garbage
                    deleteQuietly(file);
                    return null;
                }
                long ms = (System.nanoTime() - t0) / 1_000_000L;
                LOGGER.info("[oalgocraft-cache] LanguageDiskCache: HIT lang={} entries={} in {}ms",
                        langKey(languageStack), map.size(), ms);
                return map;
            }
        } catch (IOException | RuntimeException e) {
            deleteQuietly(file);
            return null;
        }
    }

    /**
     * Atomically writes the merged translation map to disk and prunes stale cache files for the same language key.
     */
    public static void save(Path cacheDir, List<String> languageStack, PackFingerprint fp, Map<String, String> translations) {
        if (translations == null || isLazyDynamicMap(translations) || translations.isEmpty()) {
            return;
        }
        long t0 = System.nanoTime();
        Path target = cacheFile(cacheDir, languageStack, fp);
        Path tmp = null;
        try {
            Files.createDirectories(cacheDir);
            tmp = cacheDir.resolve(target.getFileName().toString() + ".tmp." + ProcessHandle.current().pid() + "." + Thread.currentThread().threadId());
            CRC32 crc = new CRC32();
            try (BufferedOutputStream bos = new BufferedOutputStream(Files.newOutputStream(tmp), 65536)) {
                CheckedOutputStream cos = new CheckedOutputStream(bos, crc);
                DataOutputStream out = new DataOutputStream(cos);
                out.writeInt(MAGIC);
                out.writeInt(FORMAT_VERSION);
                out.write(fp.sha256());
                out.writeInt(translations.size());
                for (Map.Entry<String, String> e : translations.entrySet()) {
                    writeString(out, e.getKey());
                    writeString(out, e.getValue());
                }
                out.flush();
                int checksum = (int) crc.getValue();
                // Write raw checksum directly to bos (outside CheckedOutputStream)
                bos.write((checksum >>> 24) & 0xFF);
                bos.write((checksum >>> 16) & 0xFF);
                bos.write((checksum >>> 8) & 0xFF);
                bos.write(checksum & 0xFF);
                bos.flush();
            }
            moveAtomically(tmp, target);
            tmp = null;
            pruneStale(cacheDir, "lang_" + langKey(languageStack) + "__", target.getFileName().toString());
            long ms = (System.nanoTime() - t0) / 1_000_000L;
            LOGGER.info("[oalgocraft-cache] LanguageDiskCache: MISS -> cached lang={} entries={} in {}ms",
                    langKey(languageStack), translations.size(), ms);
        } catch (IOException | RuntimeException e) {
            if (tmp != null) {
                deleteQuietly(tmp);
            }
        }
    }

    static int readStringLength(DataInputStream in) throws IOException {
        int len = in.readInt();
        if (len < 0 || len > MAX_STRING_BYTES) {
            throw new EOFException("Invalid string length: " + len);
        }
        return len;
    }

    static String readString(DataInputStream in, byte[][] scratchRef) throws IOException {
        int len = readStringLength(in);
        if (len == 0) {
            return "";
        }
        byte[] buf = scratchRef[0];
        if (len > buf.length) {
            buf = new byte[len];
            // Only retain moderate buffers so a single outlier string does not pin megabytes.
            if (len <= 65_536) {
                scratchRef[0] = buf;
            }
        }
        in.readFully(buf, 0, len);
        return new String(buf, 0, len, StandardCharsets.UTF_8);
    }

    static String readString(DataInputStream in) throws IOException {
        int len = readStringLength(in);
        byte[] b = new byte[len];
        in.readFully(b);
        return new String(b, StandardCharsets.UTF_8);
    }

    static void writeString(DataOutputStream out, String s) throws IOException {
        byte[] b = s.getBytes(StandardCharsets.UTF_8);
        out.writeInt(b.length);
        out.write(b);
    }

    static void moveAtomically(Path src, Path dst) throws IOException {
        try {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException e) {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
        }
    }

    static void pruneStale(Path cacheDir, String prefix, String keepFileName) {
        try (DirectoryStream<Path> stream = Files.newDirectoryStream(cacheDir, prefix + "*.bin")) {
            for (Path p : stream) {
                if (Files.isRegularFile(p) && !keepFileName.equals(p.getFileName().toString())) {
                    deleteQuietly(p);
                }
            }
        } catch (IOException ignored) {
        }
    }

    static void deleteQuietly(Path p) {
        try {
            Files.deleteIfExists(p);
        } catch (IOException ignored) {
        }
    }
}
