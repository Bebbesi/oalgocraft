package com.oalgocraft.core.cache.model;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ThreadLocalRandom;
import java.util.zip.CRC32;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Pure-Java binary codec for persistent TagLoader disk cache files.
 *
 * <p>Wire format:
 * <pre>
 *   int32  MAGIC (0x4F414C47)
 *   int32  FORMAT_VERSION (1)
 *   UTF    directory
 *   UTF    fingerprint
 *   int32  sourceTableSize
 *   UTF[]  sourceTable
 *   int32  tagCount
 *   repeat tagCount:
 *     UTF    tagId
 *     int32  entryCount
 *     repeat entryCount:
 *       UTF    entryId
 *       uint8  flags (bit0=isTag, bit1=isRequired, bit2=remove)
 *       int32  sourceIndex
 *   int32  crc32 (over all preceding bytes)
 * </pre>
 */
public final class TagCacheCodec {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-cache");

    private static final int FLAG_IS_TAG = 1;
    private static final int FLAG_IS_REQUIRED = 2;
    private static final int FLAG_REMOVE = 4;

    private TagCacheCodec() {
    }

    public record CachedTagEntry(
            String id,
            boolean isTag,
            boolean isRequired,
            String source,
            boolean remove
    ) {
    }

    public static byte[] encode(
            String directory,
            String fingerprint,
            Map<String, List<CachedTagEntry>> tags
    ) throws IOException {
        // Build deduplicated source string table
        Map<String, Integer> sourceToIdx = new HashMap<>();
        List<String> sourceTable = new ArrayList<>();
        for (List<CachedTagEntry> list : tags.values()) {
            for (CachedTagEntry entry : list) {
                String src = entry.source() == null ? "" : entry.source();
                sourceToIdx.computeIfAbsent(src, s -> {
                    int idx = sourceTable.size();
                    sourceTable.add(s);
                    return idx;
                });
            }
        }

        ByteArrayOutputStream baos = new ByteArrayOutputStream(Math.max(256, tags.size() * 64));
        try (DataOutputStream out = new DataOutputStream(baos)) {
            out.writeInt(TagModelCacheConfig.MAGIC);
            out.writeInt(TagModelCacheConfig.FORMAT_VERSION);
            out.writeUTF(directory);
            out.writeUTF(fingerprint);

            out.writeInt(sourceTable.size());
            for (String s : sourceTable) {
                out.writeUTF(s);
            }

            out.writeInt(tags.size());
            for (Map.Entry<String, List<CachedTagEntry>> e : tags.entrySet()) {
                out.writeUTF(e.getKey());
                List<CachedTagEntry> entries = e.getValue();
                out.writeInt(entries.size());
                for (CachedTagEntry entry : entries) {
                    out.writeUTF(entry.id());
                    int flags = 0;
                    if (entry.isTag()) {
                        flags |= FLAG_IS_TAG;
                    }
                    if (entry.isRequired()) {
                        flags |= FLAG_IS_REQUIRED;
                    }
                    if (entry.remove()) {
                        flags |= FLAG_REMOVE;
                    }
                    out.writeByte(flags);
                    String src = entry.source() == null ? "" : entry.source();
                    out.writeInt(sourceToIdx.get(src));
                }
            }
            out.flush();
        }

        byte[] payload = baos.toByteArray();
        CRC32 crc = new CRC32();
        crc.update(payload);
        int checksum = (int) crc.getValue();

        byte[] full = new byte[payload.length + 4];
        System.arraycopy(payload, 0, full, 0, payload.length);
        full[payload.length] = (byte) (checksum >>> 24);
        full[payload.length + 1] = (byte) (checksum >>> 16);
        full[payload.length + 2] = (byte) (checksum >>> 8);
        full[payload.length + 3] = (byte) checksum;
        return full;
    }

    public static Map<String, List<CachedTagEntry>> decode(
            byte[] raw,
            String expectedDirectory,
            String expectedFingerprint
    ) throws IOException {
        if (raw == null || raw.length < 16) {
            throw new IOException("Cache payload truncated (" + (raw == null ? 0 : raw.length) + " B)");
        }
        int payloadLen = raw.length - 4;
        int storedCrc = ((raw[payloadLen] & 0xFF) << 24)
                | ((raw[payloadLen + 1] & 0xFF) << 16)
                | ((raw[payloadLen + 2] & 0xFF) << 8)
                | (raw[payloadLen + 3] & 0xFF);
        CRC32 crc = new CRC32();
        crc.update(raw, 0, payloadLen);
        if ((int) crc.getValue() != storedCrc) {
            throw new IOException("Cache CRC32 mismatch");
        }

        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(raw, 0, payloadLen))) {
            int magic = in.readInt();
            if (magic != TagModelCacheConfig.MAGIC) {
                throw new IOException("Invalid cache magic: 0x" + Integer.toHexString(magic));
            }
            int version = in.readInt();
            if (version != TagModelCacheConfig.FORMAT_VERSION) {
                throw new IOException("Unsupported cache version: " + version);
            }
            String directory = in.readUTF();
            if (!expectedDirectory.equals(directory)) {
                throw new IOException("Cache directory mismatch: " + directory + " != " + expectedDirectory);
            }
            String fingerprint = in.readUTF();
            if (!expectedFingerprint.equals(fingerprint)) {
                throw new IOException("Cache fingerprint mismatch");
            }

            int sourceCount = in.readInt();
            if (sourceCount < 0 || sourceCount > TagModelCacheConfig.MAX_STRING_TABLE) {
                throw new IOException("Invalid source table size: " + sourceCount);
            }
            String[] sources = new String[sourceCount];
            for (int i = 0; i < sourceCount; i++) {
                sources[i] = in.readUTF();
            }

            int tagCount = in.readInt();
            if (tagCount < 0 || tagCount > TagModelCacheConfig.MAX_TAGS) {
                throw new IOException("Invalid tag count: " + tagCount);
            }
            Map<String, List<CachedTagEntry>> result = new LinkedHashMap<>(Math.max(16, (int) (tagCount / 0.75f) + 1));
            for (int i = 0; i < tagCount; i++) {
                String tagId = in.readUTF();
                int entryCount = in.readInt();
                if (entryCount < 0 || entryCount > TagModelCacheConfig.MAX_ENTRIES_PER_TAG) {
                    throw new IOException("Invalid entry count for tag " + tagId + ": " + entryCount);
                }
                List<CachedTagEntry> entries = new ArrayList<>(entryCount);
                for (int j = 0; j < entryCount; j++) {
                    String entryId = in.readUTF();
                    int flags = in.readUnsignedByte();
                    int sourceIdx = in.readInt();
                    if (sourceIdx < 0 || sourceIdx >= sourceCount) {
                        throw new IOException("Invalid source index " + sourceIdx + " (max " + sourceCount + ")");
                    }
                    entries.add(new CachedTagEntry(
                            entryId,
                            (flags & FLAG_IS_TAG) != 0,
                            (flags & FLAG_IS_REQUIRED) != 0,
                            sources[sourceIdx],
                            (flags & FLAG_REMOVE) != 0
                    ));
                }
                result.put(tagId, entries);
            }
            if (in.available() != 0) {
                throw new IOException("Trailing bytes in cache payload: " + in.available());
            }
            return result;
        }
    }

    /**
     * Atomically writes encoded cache bytes to {@code target} via a temporary sibling file.
     */
    public static void writeAtomic(
            Path target,
            String directory,
            String fingerprint,
            Map<String, List<CachedTagEntry>> tags
    ) throws IOException {
        Path parent = target.getParent();
        if (parent != null) {
            Files.createDirectories(parent);
        }
        byte[] data = encode(directory, fingerprint, tags);
        Path tmp = target.resolveSibling(
                target.getFileName().toString() + ".tmp." + Long.toUnsignedString(ThreadLocalRandom.current().nextLong(), 36)
        );
        try {
            try (BufferedOutputStream bos = new BufferedOutputStream(Files.newOutputStream(tmp))) {
                bos.write(data);
            }
            try {
                Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException ex) {
                Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING);
            }
        } catch (IOException ex) {
            try {
                Files.deleteIfExists(tmp);
            } catch (IOException ignored) {
                // Best-effort temp cleanup
            }
            throw ex;
        }
    }

    /**
     * Reads and validates {@code target}. On corruption or mismatch, silently deletes the file and returns {@code null}.
     */
    public static Map<String, List<CachedTagEntry>> readOrDeleteCorrupt(
            Path target,
            String expectedDirectory,
            String expectedFingerprint
    ) {
        if (!Files.isRegularFile(target)) {
            return null;
        }
        try {
            byte[] raw;
            try (BufferedInputStream bis = new BufferedInputStream(Files.newInputStream(target))) {
                raw = bis.readAllBytes();
            }
            return decode(raw, expectedDirectory, expectedFingerprint);
        } catch (Throwable ex) {
            LOGGER.debug("[oalgocraft-cache] TagModelCache deleting corrupt/stale cache {}: {}", target.getFileName(), ex.getMessage());
            try {
                Files.deleteIfExists(target);
            } catch (IOException ignored) {
                // Best-effort cleanup
            }
            return null;
        }
    }
}
