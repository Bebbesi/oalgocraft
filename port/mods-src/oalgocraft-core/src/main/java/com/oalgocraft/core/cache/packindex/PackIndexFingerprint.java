package com.oalgocraft.core.cache.packindex;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.List;
import java.util.Objects;

/**
 * Strict, immutable cache identity for an archive-backed pack and {@code rootPrefix}
 * (e.g. {@code "assets/"}, {@code "data/"}, or {@code "datapacks/sub/data/"}).
 *
 * <p>Each backing archive root is fingerprinted by {@code (filename, size, mtimeMillis)}.
 * The cache filename key is derived from the normalized root paths and {@code rootPrefix}
 * so updating a JAR in-place replaces its single cache file cleanly rather than leaving
 * orphaned {@code .bin} files behind, while the binary header strictly validates every
 * {@code (filename, size, mtimeMillis)} tuple before accepting a cache hit.
 */
public final class PackIndexFingerprint {
    public record RootEntry(String fileName, long sizeBytes, long mtimeMillis) {
        public RootEntry {
            Objects.requireNonNull(fileName, "fileName");
        }
    }

    private final String rootPrefix;
    private final List<RootEntry> roots;
    private final String cacheKeyHex;

    public PackIndexFingerprint(String rootPrefix, List<RootEntry> roots, String cacheKeyHex) {
        this.rootPrefix = Objects.requireNonNull(rootPrefix, "rootPrefix");
        this.roots = List.copyOf(roots);
        this.cacheKeyHex = Objects.requireNonNull(cacheKeyHex, "cacheKeyHex");
    }

    public String rootPrefix() {
        return this.rootPrefix;
    }

    public List<RootEntry> roots() {
        return this.roots;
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
            entries.add(new RootEntry(fileName, size, mtimeMillis));
            identityPaths.add(normalized.toString());
        }
        String keyHex = computeCacheKeyHex(rootPrefix, identityPaths);
        return new PackIndexFingerprint(rootPrefix, entries, keyHex);
    }

    /**
     * Verifies that {@code other} has the exact same {@code rootPrefix} and ordered list of
     * {@code (fileName, sizeBytes, mtimeMillis)} root entries.
     */
    public boolean matchesHeader(PackIndexFingerprint other) {
        if (other == null) {
            return false;
        }
        return this.rootPrefix.equals(other.rootPrefix) && this.roots.equals(other.roots);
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
