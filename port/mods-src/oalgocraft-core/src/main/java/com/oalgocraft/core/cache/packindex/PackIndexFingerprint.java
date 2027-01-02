package com.oalgocraft.core.cache.packindex;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Objects;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Strict, immutable cache identity for an archive-backed pack and {@code rootPrefix}
 * (e.g. {@code "assets/"}, {@code "data/"}, or {@code "datapacks/sub/data/"}).
 *
 * <p>Each backing archive root is fingerprinted by {@code (filename, size, mtimeMillis)} plus an
 * optional 64-bit ZIP Central-Directory + EOCD SHA-256 signature ({@code eocdSignature}) computed
 * on cache misses and verified lazily only when {@code (filename, size)} match while
 * {@code mtimeMillis} changed (e.g. after launcher Repair or file copy).
 *
 * <p>NeoForge Jar-in-Jar extraction paths ({@code .cache/jij/<sha256>/<jarName>}) have their
 * ephemeral content-hash directory stripped from the cache filename key so JiJ updates overwrite
 * their single {@code .bin} file in place rather than accumulating orphaned cache files.
 */
public final class PackIndexFingerprint {
    private static final int EOCD_SIGNATURE = 0x06054b50;
    private static final int ZIP64_LOCATOR_SIGNATURE = 0x07064b50;
    private static final int ZIP64_EOCD_SIGNATURE = 0x06064b50;
    private static final int EOCD_MIN_SIZE = 22;
    private static final int EOCD_MAX_SEARCH = 65_535 + EOCD_MIN_SIZE;
    private static final long MAX_FULL_CD_HASH_BYTES = 16L * 1024L * 1024L;
    private static final int SAMPLE_EDGE_BYTES = 64 * 1024;
    private static final Pattern JIJ_HASH_SEGMENT = Pattern.compile(
            "(?i)(^|.*/\\.cache/jij/)[0-9a-f]{16,128}/(.+)$");

    public record RootEntry(String fileName, long sizeBytes, long mtimeMillis, long eocdSignature) {
        public RootEntry {
            Objects.requireNonNull(fileName, "fileName");
        }

        public RootEntry(String fileName, long sizeBytes, long mtimeMillis) {
            this(fileName, sizeBytes, mtimeMillis, 0L);
        }

        public boolean matchesMetadata(RootEntry other) {
            return other != null
                    && this.sizeBytes == other.sizeBytes
                    && this.mtimeMillis == other.mtimeMillis
                    && this.fileName.equals(other.fileName);
        }

        public boolean matchesFileAndSize(RootEntry other) {
            return other != null
                    && this.sizeBytes == other.sizeBytes
                    && this.fileName.equals(other.fileName);
        }
    }

    private final String rootPrefix;
    private final List<RootEntry> roots;
    private final String cacheKeyHex;
    private final List<Path> sourcePaths;

    public PackIndexFingerprint(String rootPrefix, List<RootEntry> roots, String cacheKeyHex) {
        this(rootPrefix, roots, cacheKeyHex, List.of());
    }

    private PackIndexFingerprint(
            String rootPrefix,
            List<RootEntry> roots,
            String cacheKeyHex,
            List<Path> sourcePaths
    ) {
        this.rootPrefix = Objects.requireNonNull(rootPrefix, "rootPrefix");
        this.roots = List.copyOf(roots);
        this.cacheKeyHex = Objects.requireNonNull(cacheKeyHex, "cacheKeyHex");
        this.sourcePaths = sourcePaths == null || sourcePaths.isEmpty() ? List.of() : List.copyOf(sourcePaths);
    }

    public String rootPrefix() {
        return this.rootPrefix;
    }

    public List<RootEntry> roots() {
        return this.roots;
    }

    public List<Path> sourcePaths() {
        return this.sourcePaths;
    }

    /**
     * 24-character lowercase hex key used in {@code pack_index_<fp>.bin}.
     */
    public String cacheKeyHex() {
        return this.cacheKeyHex;
    }

    public String cacheFileName() {
        return "pack_index_" + this.cacheKeyHex + ".bin";
    }

    /**
     * Builds a fingerprint for a single archive file, or returns {@code null} if the path
     * does not exist, is not a regular file, or cannot be stat'd.
     */
    public static PackIndexFingerprint forSingleArchive(Path archivePath, String rootPrefix) {
        if (archivePath == null || rootPrefix == null) {
            return null;
        }
        return forArchives(Collections.singletonList(archivePath), rootPrefix);
    }

    /**
     * Builds a fingerprint for one or more archive files (e.g. {@code JarFileContents} or
     * {@code CompositeJarContents}), or returns {@code null} if empty or if any root is not
     * an accessible regular file.
     */
    public static PackIndexFingerprint forArchives(Collection<Path> archivePaths, String rootPrefix) {
        if (archivePaths == null || archivePaths.isEmpty() || rootPrefix == null) {
            return null;
        }
        List<RootEntry> entries = new ArrayList<>(archivePaths.size());
        List<String> identityPaths = new ArrayList<>(archivePaths.size());
        List<Path> resolvedPaths = new ArrayList<>(archivePaths.size());
        for (Path rawPath : archivePaths) {
            if (rawPath == null) {
                return null;
            }
            BasicFileAttributes attrs;
            try {
                attrs = Files.readAttributes(rawPath, BasicFileAttributes.class);
            } catch (IOException | SecurityException ignored) {
                return null;
            }
            if (!attrs.isRegularFile()) {
                return null;
            }
            Path normalized = rawPath.toAbsolutePath().normalize();
            Path fileNamePath = normalized.getFileName();
            if (fileNamePath == null) {
                return null;
            }
            String fileName = fileNamePath.toString();
            long size = attrs.size();
            long mtimeMillis = attrs.lastModifiedTime().toMillis();
            entries.add(new RootEntry(fileName, size, mtimeMillis, 0L));
            identityPaths.add(normalizeIdentityPath(normalized));
            resolvedPaths.add(normalized);
        }
        String keyHex = computeCacheKeyHex(rootPrefix, identityPaths);
        return new PackIndexFingerprint(rootPrefix, entries, keyHex, resolvedPaths);
    }

    /**
     * Normalizes an archive path for stable cache-key generation: unifies separators, canonicalizes
     * Windows drive letters, and strips ephemeral NeoForge JiJ SHA-256 directories
     * ({@code .cache/jij/<hex>/<jar>}) so JiJ dependency updates replace their cache file in place.
     */
    static String normalizeIdentityPath(Path normalized) {
        String raw = normalized.toString().replace('\\', '/');
        if (raw.length() >= 2 && raw.charAt(1) == ':' && Character.isLowerCase(raw.charAt(0))) {
            raw = Character.toUpperCase(raw.charAt(0)) + raw.substring(1);
        }
        Matcher m = JIJ_HASH_SEGMENT.matcher(raw);
        if (m.matches()) {
            return m.group(1) + "<jij>/" + m.group(2);
        }
        return raw;
    }

    /**
     * Verifies that {@code other} has the exact same {@code rootPrefix} and ordered list of
     * {@code (fileName, sizeBytes, mtimeMillis)} root entries (ignoring {@code eocdSignature} so
     * normal warm hits require zero archive reads).
     */
    public boolean matchesHeader(PackIndexFingerprint other) {
        if (other == null || !this.rootPrefix.equals(other.rootPrefix)) {
            return false;
        }
        int n = this.roots.size();
        if (n != other.roots.size()) {
            return false;
        }
        for (int i = 0; i < n; i++) {
            if (!this.roots.get(i).matchesMetadata(other.roots.get(i))) {
                return false;
            }
        }
        return true;
    }

    /**
     * Verifies that {@code other} has the exact same {@code rootPrefix} and ordered list of
     * {@code (fileName, sizeBytes)} entries, allowing {@code mtimeMillis} to differ for EOCD
     * fallback validation.
     */
    public boolean matchesFileAndSize(PackIndexFingerprint other) {
        if (other == null || !this.rootPrefix.equals(other.rootPrefix)) {
            return false;
        }
        int n = this.roots.size();
        if (n != other.roots.size()) {
            return false;
        }
        for (int i = 0; i < n; i++) {
            if (!this.roots.get(i).matchesFileAndSize(other.roots.get(i))) {
                return false;
            }
        }
        return true;
    }

    /**
     * Returns {@code true} if every root in this fingerprint has a non-zero ZIP EOCD signature.
     */
    public boolean hasAllEocdSignatures() {
        if (this.roots.isEmpty()) {
            return false;
        }
        for (RootEntry root : this.roots) {
            if (root.eocdSignature() == 0L) {
                return false;
            }
        }
        return true;
    }

    /**
     * Verifies that every root in {@code stored} matches this fingerprint's live ZIP Central
     * Directory + EOCD signature (computed lazily from {@link #sourcePaths()}).
     */
    public boolean matchesLiveEocdAgainst(PackIndexFingerprint stored) {
        if (stored == null
                || !stored.hasAllEocdSignatures()
                || !this.matchesFileAndSize(stored)
                || this.sourcePaths.size() != this.roots.size()) {
            return false;
        }
        for (int i = 0; i < this.roots.size(); i++) {
            long storedSig = stored.roots.get(i).eocdSignature();
            long liveSig = this.roots.get(i).eocdSignature();
            if (liveSig == 0L) {
                liveSig = computeZipEocdSignature(this.sourcePaths.get(i));
            }
            if (liveSig == 0L || liveSig != storedSig) {
                return false;
            }
        }
        return true;
    }

    /**
     * Returns a copy of this fingerprint with ZIP Central-Directory + EOCD signatures populated
     * from {@link #sourcePaths()} where available.
     */
    public PackIndexFingerprint withComputedEocdSignatures() {
        if (this.sourcePaths.size() != this.roots.size()) {
            return this;
        }
        boolean anyMissing = false;
        for (RootEntry root : this.roots) {
            if (root.eocdSignature() == 0L) {
                anyMissing = true;
                break;
            }
        }
        if (!anyMissing) {
            return this;
        }
        List<RootEntry> enriched = new ArrayList<>(this.roots.size());
        for (int i = 0; i < this.roots.size(); i++) {
            RootEntry root = this.roots.get(i);
            long sig = root.eocdSignature() != 0L
                    ? root.eocdSignature()
                    : computeZipEocdSignature(this.sourcePaths.get(i));
            enriched.add(new RootEntry(root.fileName(), root.sizeBytes(), root.mtimeMillis(), sig));
        }
        return new PackIndexFingerprint(this.rootPrefix, enriched, this.cacheKeyHex, this.sourcePaths);
    }

    /**
     * Returns a copy of this fingerprint retaining its current {@code mtimeMillis} values while
     * adopting the verified {@code eocdSignature} values from {@code stored}.
     */
    public PackIndexFingerprint withEocdSignaturesFrom(PackIndexFingerprint stored) {
        if (stored == null || stored.roots.size() != this.roots.size()) {
            return this;
        }
        List<RootEntry> updated = new ArrayList<>(this.roots.size());
        for (int i = 0; i < this.roots.size(); i++) {
            RootEntry cur = this.roots.get(i);
            updated.add(new RootEntry(
                    cur.fileName(),
                    cur.sizeBytes(),
                    cur.mtimeMillis(),
                    stored.roots.get(i).eocdSignature()));
        }
        return new PackIndexFingerprint(this.rootPrefix, updated, this.cacheKeyHex, this.sourcePaths);
    }

    /**
     * Computes a deterministic non-zero 64-bit SHA-256 signature over the ZIP archive's Central
     * Directory and End-of-Central-Directory record (supporting ZIP64). Any added, removed,
     * renamed, or content-modified ZIP entry changes the Central Directory (names, CRCs, sizes,
     * offsets) even if total archive file size is unchanged.
     *
     * @return non-zero 64-bit signature, or {@code 0L} if the file is not a readable ZIP archive
     */
    public static long computeZipEocdSignature(Path archivePath) {
        if (archivePath == null) {
            return 0L;
        }
        try (FileChannel ch = FileChannel.open(archivePath, StandardOpenOption.READ)) {
            long fileSize = ch.size();
            if (fileSize < EOCD_MIN_SIZE) {
                return 0L;
            }
            int searchLen = (int) Math.min(fileSize, EOCD_MAX_SEARCH);
            long searchStart = fileSize - searchLen;
            byte[] tail = new byte[searchLen];
            readFully(ch, searchStart, tail, 0, searchLen);

            int eocdRel = findEocdOffset(tail);
            if (eocdRel < 0) {
                return 0L;
            }
            long eocdPos = searchStart + eocdRel;
            ByteBuffer eocdBuf = ByteBuffer.wrap(tail, eocdRel, searchLen - eocdRel)
                    .slice()
                    .order(ByteOrder.LITTLE_ENDIAN);
            long cdSize = Integer.toUnsignedLong(eocdBuf.getInt(12));
            long cdOffset = Integer.toUnsignedLong(eocdBuf.getInt(16));

            if ((cdSize == 0xFFFF_FFFFL || cdOffset == 0xFFFF_FFFFL) && eocdPos >= 20L) {
                byte[] locBytes = new byte[20];
                readFully(ch, eocdPos - 20L, locBytes, 0, 20);
                ByteBuffer loc = ByteBuffer.wrap(locBytes).order(ByteOrder.LITTLE_ENDIAN);
                if (loc.getInt(0) == ZIP64_LOCATOR_SIGNATURE) {
                    long zip64Pos = loc.getLong(8);
                    if (zip64Pos >= 0L && zip64Pos + 56L <= fileSize) {
                        byte[] z64Bytes = new byte[56];
                        readFully(ch, zip64Pos, z64Bytes, 0, 56);
                        ByteBuffer z64 = ByteBuffer.wrap(z64Bytes).order(ByteOrder.LITTLE_ENDIAN);
                        if (z64.getInt(0) == ZIP64_EOCD_SIGNATURE) {
                            cdSize = z64.getLong(40);
                            cdOffset = z64.getLong(48);
                        }
                    }
                }
            }

            if (cdOffset < 0L || cdSize < 0L || cdOffset > fileSize || cdSize > fileSize - cdOffset) {
                return 0L;
            }

            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] meta = ByteBuffer.allocate(24)
                    .putLong(fileSize)
                    .putLong(cdOffset)
                    .putLong(cdSize)
                    .array();
            md.update(meta);
            md.update(tail, eocdRel, searchLen - eocdRel);

            if (cdSize <= MAX_FULL_CD_HASH_BYTES) {
                hashChannelSlice(ch, cdOffset, cdSize, md);
            } else {
                hashChannelSlice(ch, cdOffset, SAMPLE_EDGE_BYTES, md);
                hashChannelSlice(ch, cdOffset + cdSize - SAMPLE_EDGE_BYTES, SAMPLE_EDGE_BYTES, md);
            }

            byte[] digest = md.digest();
            long sig = 0L;
            for (int i = 0; i < 8; i++) {
                sig = (sig << 8) | (digest[i] & 0xFFL);
            }
            return sig == 0L ? 1L : sig;
        } catch (IOException | SecurityException | NoSuchAlgorithmException ignored) {
            return 0L;
        }
    }

    private static int findEocdOffset(byte[] tail) {
        int maxStart = tail.length - EOCD_MIN_SIZE;
        for (int i = maxStart; i >= 0; i--) {
            if (tail[i] == 0x50
                    && tail[i + 1] == 0x4B
                    && tail[i + 2] == 0x05
                    && tail[i + 3] == 0x06) {
                int commentLen = (tail[i + 20] & 0xFF) | ((tail[i + 21] & 0xFF) << 8);
                if (i + EOCD_MIN_SIZE + commentLen == tail.length) {
                    return i;
                }
            }
        }
        return -1;
    }

    private static void readFully(FileChannel ch, long pos, byte[] dst, int off, int len) throws IOException {
        ByteBuffer buf = ByteBuffer.wrap(dst, off, len);
        long cur = pos;
        while (buf.hasRemaining()) {
            int n = ch.read(buf, cur);
            if (n < 0) {
                throw new IOException("Unexpected EOF while reading archive");
            }
            cur += n;
        }
    }

    private static void hashChannelSlice(FileChannel ch, long offset, long length, MessageDigest md)
            throws IOException {
        byte[] buf = new byte[(int) Math.min(length, 32_768L)];
        ByteBuffer bb = ByteBuffer.wrap(buf);
        long pos = offset;
        long remaining = length;
        while (remaining > 0L) {
            int want = (int) Math.min(remaining, buf.length);
            bb.position(0).limit(want);
            int n = ch.read(bb, pos);
            if (n < 0) {
                throw new IOException("Unexpected EOF while hashing ZIP central directory");
            }
            md.update(buf, 0, n);
            pos += n;
            remaining -= n;
        }
    }

    private static String computeCacheKeyHex(String rootPrefix, List<String> identityPaths) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            md.update(rootPrefix.getBytes(StandardCharsets.UTF_8));
            md.update((byte) 0);
            for (String path : identityPaths) {
                md.update(path.getBytes(StandardCharsets.UTF_8));
                md.update((byte) 0);
            }
            byte[] digest = md.digest();
            // 12 bytes = 96 bits -> 24 hex chars (negligible collision probability, compact filename).
            char[] hex = new char[24];
            final char[] digits = "0123456789abcdef".toCharArray();
            for (int i = 0; i < 12; i++) {
                int v = digest[i] & 0xFF;
                hex[i * 2] = digits[v >>> 4];
                hex[i * 2 + 1] = digits[v & 0x0F];
            }
            return new String(hex);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }

    @Override
    public boolean equals(Object o) {
        if (this == o) {
            return true;
        }
        if (!(o instanceof PackIndexFingerprint that)) {
            return false;
        }
        return this.rootPrefix.equals(that.rootPrefix)
                && this.roots.equals(that.roots)
                && this.cacheKeyHex.equals(that.cacheKeyHex);
    }

    @Override
    public int hashCode() {
        return Objects.hash(this.rootPrefix, this.roots, this.cacheKeyHex);
    }

    @Override
    public String toString() {
        return "PackIndexFingerprint[prefix=" + this.rootPrefix
                + ", key=" + this.cacheKeyHex
                + ", roots=" + this.roots + "]";
    }
}
