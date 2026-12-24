package com.oalgocraft.core.cache.atlas;

import com.mojang.logging.LogUtils;
import org.slf4j.Logger;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.IntStream;
import java.util.zip.CRC32;

/**
 * Persistent binary disk cache for Texture Atlas stitch layouts.
 *
 * <p>Keyed by a strict SHA-256 fingerprint of
 * {@code (version, atlasLocation, maxTextureSize, mipLevel, anisotropyBit, padding, sorted(spriteId, w, h))}.
 * On a warm boot with an identical sprite set, {@code SpriteLoader.stitch} skips O(N log N)
 * bin-packing completely and reconstructs {@code TextureAtlasSprite} entries in O(N) with
 * byte-for-byte identical coordinates.</p>
 *
 * <p>Disable via {@code -Doalgocraft.cache.atlas=false}.</p>
 */
public final class AtlasStitchCache {
    private static final Logger LOGGER = LogUtils.getLogger();
    public static final String DISABLE_PROPERTY = "oalgocraft.cache.atlas";
    public static final String CACHE_DIR_NAME = ".oalgocraft-cache";
    private static final int MAGIC = 0x4F415343; // "OASC"
    private static final int FORMAT_VERSION = 3; // 3: the padding the atlas really has

    private AtlasStitchCache() {
    }

    public static boolean isEnabled() {
        String val = System.getProperty(DISABLE_PROPERTY);
        return val == null || !"false".equalsIgnoreCase(val.trim());
    }

    public record SpriteDim(String id, int width, int height) {
    }

    public record Placement(int x, int y, int width, int height) {
    }

    public record CachedLayout(
            int atlasWidth,
            int atlasHeight,
            int mipLevel,
            int padding,
            Map<String, Placement> placements
    ) {
    }

    public record Request(
            String atlasLocation,
            int maxTextureSize,
            int mipLevel,
            int anisotropyBit,
            int padding,
            List<SpriteDim> sortedSprites,
            byte[] sha256,
            String shortHex
    ) {
        public String sanitizedAtlasPrefix() {
            return "atlas_stitch_" + sanitizeAtlasName(atlasLocation) + "_";
        }

        public String fileName() {
            return sanitizedAtlasPrefix() + shortHex + ".bin";
        }
    }

    /**
     * Builds a canonical cache lookup request. Returns {@code null} if {@code sprites} is empty
     * or contains duplicate sprite IDs (falls back cleanly to vanilla stitching).
     */
    public static Request buildRequest(
            String atlasLocation,
            int maxTextureSize,
            int mipLevel,
            int anisotropyBit,
            int padding,
            List<SpriteDim> sprites
    ) {
        if (atlasLocation == null || sprites == null || sprites.isEmpty()) {
            return null;
        }
        List<SpriteDim> sorted = new ArrayList<>(sprites);
        sorted.sort(Comparator.comparing(SpriteDim::id)
                .thenComparingInt(SpriteDim::width)
                .thenComparingInt(SpriteDim::height));

        for (int i = 1; i < sorted.size(); i++) {
            if (sorted.get(i).id().equals(sorted.get(i - 1).id())) {
                return null;
            }
        }

        byte[] hash = computeFingerprint(atlasLocation, maxTextureSize, mipLevel, anisotropyBit, padding, sorted);
        String shortHex = toHexPrefix(hash, 8); // 16 hex chars
        return new Request(atlasLocation, maxTextureSize, mipLevel, anisotropyBit, padding, sorted, hash, shortHex);
    }

    /**
     * Computes the maximum safe mipmap level supported by every sprite in {@code sprites},
     * matching vanilla {@code SpriteLoader.stitch} clamping so {@code dim >> mipLevel >= 1}.
     */
    public static int computeClampedMipLevel(int maxMipmapLevels, List<SpriteDim> sprites) {
        if (maxMipmapLevels <= 0 || sprites == null || sprites.isEmpty()) {
            return 0;
        }
        int minTexelSize = Integer.MAX_VALUE;
        int lowestOneBit = 1 << Math.min(maxMipmapLevels, 30);
        for (SpriteDim sprite : sprites) {
            int w = sprite.width();
            int h = sprite.height();
            if (w <= 0 || h <= 0) {
                return 0;
            }
            minTexelSize = Math.min(minTexelSize, Math.min(w, h));
            int lowestTextureBit = Math.min(Integer.lowestOneBit(w), Integer.lowestOneBit(h));
            if (lowestTextureBit < lowestOneBit) {
                lowestOneBit = lowestTextureBit;
            }
        }
        int minSize = Math.min(minTexelSize, lowestOneBit);
        if (minSize <= 1) {
            return 0;
        }
        int minPowerOfTwo = 31 - Integer.numberOfLeadingZeros(minSize);
        return Math.max(0, Math.min(minPowerOfTwo, maxMipmapLevels));
    }

    /**
     * Attempts to load and strictly validate a cached stitch layout from {@code cacheDir}.
     * Corrupt, truncated, or mismatched files are automatically deleted and {@code null} is returned.
     */
    public static CachedLayout tryLoad(Path cacheDir, Request request) {
        if (!isEnabled() || cacheDir == null || request == null) {
            return null;
        }
        Path file = cacheDir.resolve(request.fileName());
        if (!Files.isRegularFile(file)) {
            logIfStaleHashExists(cacheDir, request);
            return null;
        }
        try {
            byte[] allBytes = Files.readAllBytes(file);
            if (allBytes.length < 4 + 4 + 32 + 20 + 4) {
                LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=truncated len={}", request.atlasLocation(), allBytes.length);
                deleteQuietly(file);
                return null;
            }
            int payloadLen = allBytes.length - 4;
            int storedCrc = ((allBytes[payloadLen] & 0xFF) << 24)
                    | ((allBytes[payloadLen + 1] & 0xFF) << 16)
                    | ((allBytes[payloadLen + 2] & 0xFF) << 8)
                    | (allBytes[payloadLen + 3] & 0xFF);
            CRC32 crc = new CRC32();
            crc.update(allBytes, 0, payloadLen);
            if ((int) crc.getValue() != storedCrc) {
                LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=crc_mismatch", request.atlasLocation());
                deleteQuietly(file);
                return null;
            }

            try (DataInputStream in = new DataInputStream(
                    new BufferedInputStream(new ByteArrayInputStream(allBytes, 0, payloadLen)))) {
                int magic = in.readInt();
                int version = in.readInt();
                if (magic != MAGIC || version != FORMAT_VERSION) {
                    LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=bad_header", request.atlasLocation());
                    deleteQuietly(file);
                    return null;
                }
                byte[] storedHash = new byte[32];
                in.readFully(storedHash);
                if (!Arrays.equals(storedHash, request.sha256())) {
                    LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=sha256_mismatch", request.atlasLocation());
                    deleteQuietly(file);
                    return null;
                }
                int atlasWidth = in.readInt();
                int atlasHeight = in.readInt();
                int mipLevel = in.readInt();
                int padding = in.readInt();
                int count = in.readInt();

                if (atlasWidth <= 0 || atlasHeight <= 0
                        || atlasWidth > request.maxTextureSize()
                        || atlasHeight > request.maxTextureSize()
                        || mipLevel < 0
                        || mipLevel > request.mipLevel()
                        || padding < 0
                        || count != request.sortedSprites().size()) {
                    LOGGER.info(
                            "[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=meta_mismatch size={}x{} mip={} reqMip={} pad={} count={}",
                            request.atlasLocation(), atlasWidth, atlasHeight, mipLevel, request.mipLevel(), padding, count
                    );
                    deleteQuietly(file);
                    return null;
                }

                Map<String, Placement> placements = new HashMap<>(count * 2);
                for (int i = 0; i < count; i++) {
                    String id = in.readUTF();
                    int x = in.readInt();
                    int y = in.readInt();
                    int w = in.readInt();
                    int h = in.readInt();
                    if (x < 0 || y < 0 || w <= 0 || h <= 0
                            || (long) x + w > atlasWidth
                            || (long) y + h > atlasHeight) {
                        LOGGER.info(
                                "[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=bounds id={} x={} y={} w={} h={} atlas={}x{}",
                                request.atlasLocation(), id, x, y, w, h, atlasWidth, atlasHeight
                        );
                        deleteQuietly(file);
                        return null;
                    }
                    placements.put(id, new Placement(x, y, w, h));
                }

                if (in.read() != -1 || placements.size() != count) {
                    LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=trailing_or_count", request.atlasLocation());
                    deleteQuietly(file);
                    return null;
                }

                // Verify every requested sprite exists with identical dimensions
                for (SpriteDim dim : request.sortedSprites()) {
                    Placement p = placements.get(dim.id());
                    if (p == null || p.width() != dim.width() || p.height() != dim.height()) {
                        LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=sprite_mismatch id={}", request.atlasLocation(), dim.id());
                        deleteQuietly(file);
                        return null;
                    }
                }

                int clampedMip = Math.min(mipLevel, computeClampedMipLevel(mipLevel, request.sortedSprites()));
                return new CachedLayout(atlasWidth, atlasHeight, clampedMip, padding, placements);
            }
        } catch (Throwable t) {
            LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=exception err={}", request.atlasLocation(), t.toString());
            deleteQuietly(file);
            return null;
        }
    }

    private static void logIfStaleHashExists(Path cacheDir, Request request) {
        if (!Files.isDirectory(cacheDir)) {
            return;
        }
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(cacheDir, request.sanitizedAtlasPrefix() + "*.bin")) {
            for (Path p : ds) {
                LOGGER.info(
                        "[oalgocraft-cache] AtlasStitchCache: HASH_CHANGED atlas={} expected={} found={} sprites={} mip={} aniso={}",
                        request.atlasLocation(),
                        request.shortHex(),
                        p.getFileName(),
                        request.sortedSprites().size(),
                        request.mipLevel(),
                        request.anisotropyBit()
                );
                return;
            }
        } catch (IOException ignored) {
        }
    }

    /**
     * Atomically persists a verified stitch layout to {@code cacheDir} and prunes stale
     * cache files for the same atlas.
     */
    public static boolean save(
            Path cacheDir,
            Request request,
            int atlasWidth,
            int atlasHeight,
            Map<String, Placement> placements
    ) {
        if (request == null) {
            return false;
        }
        return save(cacheDir, request, atlasWidth, atlasHeight, request.mipLevel(), request.padding(), placements);
    }

    /**
     * The padding all sprites share, or -1 if they differ. It has to be read from the stitched sprites: a mixin can
     * change it (oalgocraft-client drops it for atlases without mipmaps), and a wrong value moves every sprite.
     */
    public static int commonPadding(IntStream paddings) {
        int[] distinct = paddings.distinct().limit(2).toArray();
        return distinct.length == 1 ? distinct[0] : -1;
    }

    /**
     * Atomically persists a verified stitch layout using the actual post-stitch clamped
     * {@code actualMipLevel} and {@code actualPadding} produced by {@code SpriteLoader.stitch}.
     * A negative padding (see {@link #commonPadding}) is not saved.
     */
    public static boolean save(
            Path cacheDir,
            Request request,
            int atlasWidth,
            int atlasHeight,
            int actualMipLevel,
            int actualPadding,
            Map<String, Placement> placements
    ) {
        if (!isEnabled() || cacheDir == null || request == null || placements == null || actualPadding < 0) {
            return false;
        }
        if (atlasWidth <= 0 || atlasHeight <= 0 || placements.size() != request.sortedSprites().size()) {
            LOGGER.info(
                    "[oalgocraft-cache] AtlasStitchCache: SAVE_SKIP atlas={} reason=size_mismatch atlas={}x{} placements={} requested={}",
                    request.atlasLocation(), atlasWidth, atlasHeight, placements.size(), request.sortedSprites().size()
            );
            return false;
        }
        int clampedMip = Math.max(0, Math.min(actualMipLevel, computeClampedMipLevel(request.mipLevel(), request.sortedSprites())));
        Path tmp = null;
        try {
            Files.createDirectories(cacheDir);
            ByteArrayOutputStream baos = new ByteArrayOutputStream(Math.max(4096, placements.size() * 48));
            try (DataOutputStream out = new DataOutputStream(new BufferedOutputStream(baos))) {
                out.writeInt(MAGIC);
                out.writeInt(FORMAT_VERSION);
                out.write(request.sha256());
                out.writeInt(atlasWidth);
                out.writeInt(atlasHeight);
                out.writeInt(clampedMip);
                out.writeInt(actualPadding);
                out.writeInt(request.sortedSprites().size());
                for (SpriteDim dim : request.sortedSprites()) {
                    Placement p = placements.get(dim.id());
                    if (p == null || p.width() != dim.width() || p.height() != dim.height()) {
                        return false;
                    }
                    out.writeUTF(dim.id());
                    out.writeInt(p.x());
                    out.writeInt(p.y());
                    out.writeInt(p.width());
                    out.writeInt(p.height());
                }
            }
            byte[] payload = baos.toByteArray();
            CRC32 crc = new CRC32();
            crc.update(payload);
            int crcVal = (int) crc.getValue();

            Path target = cacheDir.resolve(request.fileName());
            tmp = cacheDir.resolve(request.fileName() + ".tmp." + Thread.currentThread().threadId() + "." + System.nanoTime());
            try (BufferedOutputStream fos = new BufferedOutputStream(Files.newOutputStream(tmp))) {
                fos.write(payload);
                fos.write((crcVal >>> 24) & 0xFF);
                fos.write((crcVal >>> 16) & 0xFF);
                fos.write((crcVal >>> 8) & 0xFF);
                fos.write(crcVal & 0xFF);
            }
            try {
                Files.move(tmp, target, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
            } catch (IOException atomicUnsupported) {
                Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING);
            }
            tmp = null;
            pruneStaleFiles(cacheDir, request.sanitizedAtlasPrefix(), request.fileName());
            return true;
        } catch (Throwable t) {
            if (tmp != null) {
                deleteQuietly(tmp);
            }
            LOGGER.debug("[oalgocraft-cache] AtlasStitchCache: failed to save {}: {}", request.atlasLocation(), t.toString());
            return false;
        }
    }

    private static void pruneStaleFiles(Path cacheDir, String prefix, String keepFileName) {
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(cacheDir, prefix + "*.bin")) {
            for (Path p : ds) {
                if (!p.getFileName().toString().equals(keepFileName)) {
                    deleteQuietly(p);
                }
            }
        } catch (IOException ignored) {
        }
    }

    private static void deleteQuietly(Path path) {
        try {
            Files.deleteIfExists(path);
        } catch (IOException ignored) {
        }
    }

    static String sanitizeAtlasName(String atlasLocation) {
        StringBuilder sb = new StringBuilder(atlasLocation.length());
        for (int i = 0; i < atlasLocation.length(); i++) {
            char c = atlasLocation.charAt(i);
            if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
                    || (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-') {
                sb.append(c);
            } else {
                sb.append('_');
            }
        }
        return sb.toString();
    }

    private static byte[] computeFingerprint(
            String atlasLocation,
            int maxTextureSize,
            int mipLevel,
            int anisotropyBit,
            int padding,
            List<SpriteDim> sortedSprites
    ) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            updateInt(md, FORMAT_VERSION);
            updateString(md, atlasLocation);
            updateInt(md, maxTextureSize);
            updateInt(md, mipLevel);
            updateInt(md, anisotropyBit);
            updateInt(md, padding);
            updateInt(md, sortedSprites.size());
            for (SpriteDim dim : sortedSprites) {
                updateString(md, dim.id());
                updateInt(md, dim.width());
                updateInt(md, dim.height());
            }
            return md.digest();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }

    private static void updateInt(MessageDigest md, int v) {
        md.update((byte) (v >>> 24));
        md.update((byte) (v >>> 16));
        md.update((byte) (v >>> 8));
        md.update((byte) v);
    }

    private static void updateString(MessageDigest md, String s) {
        byte[] bytes = s.getBytes(StandardCharsets.UTF_8);
        updateInt(md, bytes.length);
        md.update(bytes);
    }

    private static String toHexPrefix(byte[] bytes, int byteCount) {
        char[] hex = "0123456789abcdef".toCharArray();
        char[] out = new char[byteCount * 2];
        for (int i = 0; i < byteCount; i++) {
            int b = bytes[i] & 0xFF;
            out[i * 2] = hex[b >>> 4];
            out[i * 2 + 1] = hex[b & 0x0F];
        }
        return new String(out);
    }
}
