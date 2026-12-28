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

    private LanguageDiskCache() {}

    public static boolean isEnabled() {
        return !"false".equalsIgnoreCase(System.getProperty("oalgocraft.cache.lang", "true"));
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
                byte[] scratch = new byte[256];
                for (int i = 0; i < count; i++) {
                    String k;
                    int kLen = readStringLength(in);
                    if (kLen > scratch.length) {
                        scratch = growScratch(scratch, kLen);
                    }
                    in.readFully(scratch, 0, kLen);
                    k = new String(scratch, 0, kLen, StandardCharsets.UTF_8);

                    String v;
                    int vLen = readStringLength(in);
                    if (vLen > scratch.length) {
                        scratch = growScratch(scratch, vLen);
                    }
                    in.readFully(scratch, 0, vLen);
                    v = new String(scratch, 0, vLen, StandardCharsets.UTF_8);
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
        if (translations == null || translations.isEmpty()) {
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

    static byte[] growScratch(byte[] current, int required) {
        if (required <= 65_536) {
            int next = Math.max(current.length << 1, required);
            return new byte[Math.min(next, 65_536)];
        }
        return new byte[required];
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
