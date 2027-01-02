package com.oalgocraft.core.cache.packindex;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.zip.CRC32;

/**
 * Compact, self-verifying binary codec for persistent pack resource index cache files.
 *
 * <p>Binary layout (v2):
 * <pre>
 *   [4B]  magic            = 0x4F415049 ("OAPI")
 *   [4B]  formatVersion    = 2
 *   [str] rootPrefix
 *   [4B]  rootCount
 *   repeat rootCount:
 *     [str] fileName
 *     [8B]  sizeBytes
 *     [8B]  mtimeMillis
 *     [8B]  eocdSignature  (0 if unavailable; non-zero 64-bit ZIP CD+EOCD SHA-256 prefix)
 *   [4B]  namespaceCount
 *   repeat namespaceCount:
 *     [str] namespace
 *     [4B]  entryCount     (0 if namespace has no file entries)
 *     repeat entryCount:   (front-coded against previous sorted path)
 *       [varint] sharedPrefixChars
 *       [str]    suffix
 *   [4B]  crc32            (unsigned CRC32 over all preceding bytes)
 * </pre>
 *
 * <p>Any magic mismatch, format version mismatch, truncation, out-of-bounds length, or CRC32
 * mismatch throws {@link CorruptCacheException} so the caller silently deletes the bad file and
 * falls back to a fresh archive scan.
 */
public final class PackIndexCodec {
    public static final int MAGIC = 0x4F415049; // "OAPI"
    public static final int FORMAT_VERSION = 2;

    static final int MAX_FILE_BYTES = 64 * 1024 * 1024;
    static final int MAX_ROOTS = 256;
    static final int MAX_NAMESPACES = 65_536;
    static final int MAX_ENTRIES_PER_NAMESPACE = 2_000_000;
    static final int MAX_STRING_BYTES = 32_768;

    private PackIndexCodec() {}

    public record DecodedEntry(PackIndexFingerprint storedFingerprint, PackIndexData data, boolean matchedByEocd) {}

    public static final class CorruptCacheException extends IOException {
        public CorruptCacheException(String message) {
            super(message);
        }

        public CorruptCacheException(String message, Throwable cause) {
            super(message, cause);
        }
    }

    private static final class ExposedBaos extends ByteArrayOutputStream {
        ExposedBaos(int initialCapacity) {
            super(initialCapacity);
        }

        byte[] finishWithCrc32() throws IOException {
            int bodyLen = this.count;
            int totalLen = bodyLen + 4;
            if (totalLen > MAX_FILE_BYTES) {
                throw new IOException("Pack index cache exceeds MAX_FILE_BYTES: " + totalLen);
            }
            CRC32 crc = new CRC32();
            crc.update(this.buf, 0, bodyLen);
            int checksum = (int) crc.getValue();
            byte[] out = this.buf.length >= totalLen ? this.buf : Arrays.copyOf(this.buf, totalLen);
            out[bodyLen] = (byte) (checksum >>> 24);
            out[bodyLen + 1] = (byte) (checksum >>> 16);
            out[bodyLen + 2] = (byte) (checksum >>> 8);
            out[bodyLen + 3] = (byte) checksum;
            return out.length == totalLen ? out : Arrays.copyOf(out, totalLen);
        }
    }

    private static final class StringScratch {
        byte[] buf = new byte[256];

        byte[] ensure(int len) {
            if (this.buf.length < len) {
                this.buf = new byte[Math.max(len, this.buf.length << 1)];
            }
            return this.buf;
        }
    }

    /**
     * Serializes {@code fingerprint} and {@code data} into a CRC32-protected binary payload.
     */
    public static byte[] encode(PackIndexFingerprint fingerprint, PackIndexData data) throws IOException {
        int nsCount = data.namespaces().size();
        int initialCap = Math.min(1 << 20, Math.max(4096, nsCount * 256));
        ExposedBaos baos = new ExposedBaos(initialCap);
        DataOutputStream out = new DataOutputStream(baos);

        out.writeInt(MAGIC);
        out.writeInt(FORMAT_VERSION);
        writeString(out, fingerprint.rootPrefix());

        List<PackIndexFingerprint.RootEntry> roots = fingerprint.roots();
        out.writeInt(roots.size());
        for (PackIndexFingerprint.RootEntry root : roots) {
            writeString(out, root.fileName());
            out.writeLong(root.sizeBytes());
            out.writeLong(root.mtimeMillis());
            out.writeLong(root.eocdSignature());
        }

        String[] sortedNamespaces = data.namespaces().toArray(String[]::new);
        Arrays.sort(sortedNamespaces);
        out.writeInt(sortedNamespaces.length);
        Map<String, String[]> entriesByNs = data.entriesByNamespace();
        for (String ns : sortedNamespaces) {
            writeString(out, ns);
            String[] entries = entriesByNs.get(ns);
            if (entries == null || entries.length == 0) {
                out.writeInt(0);
                continue;
            }
            out.writeInt(entries.length);
            String prev = "";
            for (String path : entries) {
                int shared = commonPrefixLength(prev, path);
                writeVarInt(out, shared);
                writeString(out, shared == 0 ? path : path.substring(shared));
                prev = path;
            }
        }
        out.flush();
        return baos.finishWithCrc32();
    }

    /**
     * Decodes and validates a binary cache payload strictly against {@code expectedFingerprint}'s
     * {@code (rootPrefix, fileName, sizeBytes, mtimeMillis)} header (without EOCD fallback).
     */
    public static PackIndexData decode(byte[] rawBytes, PackIndexFingerprint expectedFingerprint)
            throws CorruptCacheException {
        DecodedEntry decoded = decodeWithFallback(rawBytes, expectedFingerprint, false);
        return decoded == null ? null : decoded.data();
    }

    /**
     * Decodes and validates a binary cache payload against {@code expectedFingerprint}. When
     * {@code allowEocdFallback} is {@code true} and {@code (rootPrefix, fileName, sizeBytes)}
     * match while {@code mtimeMillis} changed, lazily validates the live ZIP Central Directory +
     * EOCD signature before accepting the cache entry.
     *
     * @return decoded entry + header metadata, or {@code null} if the file is valid but stale
     * @throws CorruptCacheException if the payload is truncated, malformed, version-mismatched,
     *         or fails CRC32 verification
     */
    public static DecodedEntry decodeWithFallback(
            byte[] rawBytes,
            PackIndexFingerprint expectedFingerprint,
            boolean allowEocdFallback
    ) throws CorruptCacheException {
        if (rawBytes == null || rawBytes.length < 16 || rawBytes.length > MAX_FILE_BYTES) {
            throw new CorruptCacheException("Invalid cache size: " + (rawBytes == null ? -1 : rawBytes.length));
        }
        int bodyLen = rawBytes.length - 4;
        int expectedCrc = ((rawBytes[bodyLen] & 0xFF) << 24)
                | ((rawBytes[bodyLen + 1] & 0xFF) << 16)
                | ((rawBytes[bodyLen + 2] & 0xFF) << 8)
                | (rawBytes[bodyLen + 3] & 0xFF);
        CRC32 crc = new CRC32();
        crc.update(rawBytes, 0, bodyLen);
        if ((int) crc.getValue() != expectedCrc) {
            throw new CorruptCacheException("CRC32 mismatch");
        }

        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(rawBytes, 0, bodyLen))) {
            int magic = in.readInt();
            if (magic != MAGIC) {
                throw new CorruptCacheException("Bad magic: 0x" + Integer.toHexString(magic));
            }
            int version = in.readInt();
            if (version != FORMAT_VERSION) {
                throw new CorruptCacheException("Unsupported format version: " + version);
            }

            StringScratch scratch = new StringScratch();
            String rootPrefix = readString(in, scratch);
            int rootCount = in.readInt();
            if (rootCount <= 0 || rootCount > MAX_ROOTS) {
                throw new CorruptCacheException("Invalid rootCount: " + rootCount);
            }
            List<PackIndexFingerprint.RootEntry> roots = new ArrayList<>(rootCount);
            for (int i = 0; i < rootCount; i++) {
                String fileName = readString(in, scratch);
                long sizeBytes = in.readLong();
                long mtimeMillis = in.readLong();
                long eocdSignature = in.readLong();
                roots.add(new PackIndexFingerprint.RootEntry(fileName, sizeBytes, mtimeMillis, eocdSignature));
            }

            PackIndexFingerprint storedFp = new PackIndexFingerprint(
                    rootPrefix, roots, expectedFingerprint.cacheKeyHex());
            boolean matchedByEocd = false;
            if (!expectedFingerprint.matchesHeader(storedFp)) {
                if (allowEocdFallback && expectedFingerprint.matchesLiveEocdAgainst(storedFp)) {
                    matchedByEocd = true;
                } else {
                    return null;
                }
            }

            int nsCount = in.readInt();
            if (nsCount < 0 || nsCount > MAX_NAMESPACES) {
                throw new CorruptCacheException("Invalid namespaceCount: " + nsCount);
            }
            if (nsCount == 0) {
                ensureFullyConsumed(in);
                return new DecodedEntry(storedFp, PackIndexData.EMPTY, matchedByEocd);
            }

            String[] namespaces = new String[nsCount];
            Map<String, String[]> entriesByNs = HashMap.newHashMap(nsCount);
            for (int i = 0; i < nsCount; i++) {
                String ns = readString(in, scratch);
                namespaces[i] = ns;
                int entryCount = in.readInt();
                if (entryCount < 0 || entryCount > MAX_ENTRIES_PER_NAMESPACE) {
                    throw new CorruptCacheException("Invalid entryCount: " + entryCount);
                }
                if (entryCount == 0) {
                    continue;
                }
                String[] entries = new String[entryCount];
                String prev = "";
                for (int j = 0; j < entryCount; j++) {
                    int shared = readVarInt(in);
                    if (shared < 0 || shared > prev.length()) {
                        throw new CorruptCacheException("Invalid shared prefix length: " + shared);
                    }
                    String suffix = readString(in, scratch);
                    String fullPath = shared == 0 ? suffix : prev.substring(0, shared) + suffix;
                    entries[j] = fullPath;
                    prev = fullPath;
                }
                entriesByNs.put(ns, entries);
            }

            ensureFullyConsumed(in);
            return new DecodedEntry(storedFp, new PackIndexData(Set.of(namespaces), entriesByNs), matchedByEocd);
        } catch (CorruptCacheException e) {
            throw e;
        } catch (IOException | IllegalArgumentException e) {
            throw new CorruptCacheException("Failed to decode pack index cache", e);
        }
    }

    private static void ensureFullyConsumed(DataInputStream in) throws IOException {
        if (in.read() != -1) {
            throw new CorruptCacheException("Trailing unread bytes in cache payload");
        }
    }

    private static int commonPrefixLength(String a, String b) {
        int limit = Math.min(a.length(), b.length());
        int i = 0;
        while (i < limit && a.charAt(i) == b.charAt(i)) {
            i++;
        }
        if (i > 0 && Character.isHighSurrogate(a.charAt(i - 1))) {
            i--;
        }
        return i;
    }

    private static void writeVarInt(DataOutputStream out, int value) throws IOException {
        int v = value;
        while ((v & ~0x7F) != 0) {
            out.writeByte((v & 0x7F) | 0x80);
            v >>>= 7;
        }
        out.writeByte(v);
    }

    private static int readVarInt(DataInputStream in) throws IOException {
        int result = 0;
        int shift = 0;
        while (shift < 32) {
            int b = in.readUnsignedByte();
            result |= (b & 0x7F) << shift;
            if ((b & 0x80) == 0) {
                return result;
            }
            shift += 7;
        }
        throw new CorruptCacheException("VarInt overflow");
    }

    private static void writeString(DataOutputStream out, String value) throws IOException {
        byte[] utf8 = value.getBytes(StandardCharsets.UTF_8);
        if (utf8.length > MAX_STRING_BYTES) {
            throw new IOException("String too long for pack index cache: " + utf8.length);
        }
        writeVarInt(out, utf8.length);
        out.write(utf8);
    }

    private static String readString(DataInputStream in, StringScratch scratch) throws IOException {
        int len = readVarInt(in);
        if (len < 0 || len > MAX_STRING_BYTES) {
            throw new CorruptCacheException("Invalid string length: " + len);
        }
        if (len == 0) {
            return "";
        }
        byte[] buf = scratch.ensure(len);
        try {
            in.readFully(buf, 0, len);
        } catch (EOFException e) {
            throw new CorruptCacheException("Truncated string in cache", e);
        }
        return new String(buf, 0, len, StandardCharsets.UTF_8);
    }
}
