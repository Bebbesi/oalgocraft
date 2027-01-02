package com.oalgocraft.core.cache.atlas;

import com.mojang.logging.LogUtils;
import org.slf4j.Logger;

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
import java.nio.file.attribute.FileTime;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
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
 * <p>Maintains a {@value #MAX_SLOTS_PER_ATLAS}-slot LRU per atlas so toggling resource packs,
 * shaders, or pack builds hits immediately without triggering multi-second re-stitches, and
 * validates HIT files in lockstep directly over the raw byte buffer with zero per-sprite String or
 * HashMap allocations.</p>
 *
 * <p>Disable via {@code -Doalgocraft.cache.atlas=false}.</p>
 */
public final class AtlasStitchCache {
    private static final Logger LOGGER = LogUtils.getLogger();
    public static final String DISABLE_PROPERTY = "oalgocraft.cache.atlas";
    public static final String CACHE_DIR_NAME = ".oalgocraft-cache";
    public static final int MAX_SLOTS_PER_ATLAS = 3;
    private static final int MAGIC = 0x4F415343; // "OASC"
    private static final int FORMAT_VERSION = 3;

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

    /**
     * Zero-HashMap layout returned by {@link #tryLoadFast(Path, Request)} whose {@code xs[i]}/{@code ys[i]}
     * correspond 1:1 with {@code request.sortedSprites().get(i)}.
     */
    public record FastCachedLayout(
            int atlasWidth,
            int atlasHeight,
            int mipLevel,
            int padding,
            int[] xs,
            int[] ys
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
     * Request paired with {@code sortedToOriginalIndex[i]} mapping each index in
     * {@code request.sortedSprites()} back to its index in the caller's original sprite list.
     */
    public record IndexedRequest(Request request, int[] sortedToOriginalIndex) {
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
        IndexedRequest indexed = buildIndexedRequest(
                atlasLocation, maxTextureSize, mipLevel, anisotropyBit, padding, sprites);
        return indexed == null ? null : indexed.request();
    }

    /**
     * Builds a canonical cache lookup request along with the permutation from sorted order back to
     * the input {@code sprites} list so callers can reconstruct sprite placements without a HashMap.
     */
    public static IndexedRequest buildIndexedRequest(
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
        int n = sprites.size();
        Integer[] order = new Integer[n];
        for (int i = 0; i < n; i++) {
            order[i] = i;
        }
        Arrays.sort(order, (a, b) -> {
            SpriteDim sa = sprites.get(a);
            SpriteDim sb = sprites.get(b);
            int cmp = sa.id().compareTo(sb.id());
            if (cmp != 0) {
                return cmp;
            }
            cmp = Integer.compare(sa.width(), sb.width());
            return cmp != 0 ? cmp : Integer.compare(sa.height(), sb.height());
        });

        List<SpriteDim> sorted = new ArrayList<>(n);
        int[] sortedToOrig = new int[n];
        String prevId = null;
        for (int i = 0; i < n; i++) {
            int origIdx = order[i];
            SpriteDim dim = sprites.get(origIdx);
            if (prevId != null && dim.id().equals(prevId)) {
                return null;
            }
            prevId = dim.id();
            sorted.add(dim);
            sortedToOrig[i] = origIdx;
        }

        byte[] hash = computeFingerprint(atlasLocation, maxTextureSize, mipLevel, anisotropyBit, padding, sorted);
        String shortHex = toHexPrefix(hash, 8); // 16 hex chars
        Request req = new Request(atlasLocation, maxTextureSize, mipLevel, anisotropyBit, padding, sorted, hash, shortHex);
        return new IndexedRequest(req, sortedToOrig);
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
     * Attempts to load and strictly validate a cached stitch layout from {@code cacheDir} into
     * parallel coordinate arrays ({@link FastCachedLayout}) aligned 1:1 with
     * {@code request.sortedSprites()}, performing lockstep byte verification with zero per-sprite
     * String or HashMap allocations.
     */
    public static FastCachedLayout tryLoadFast(Path cacheDir, Request request) {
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
                LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=truncated len={}",
                        request.atlasLocation(), allBytes.length);
                deleteQuietly(file);
                return null;
            }
            int payloadLen = allBytes.length - 4;
            int storedCrc = readIntBE(allBytes, payloadLen);
            CRC32 crc = new CRC32();
            crc.update(allBytes, 0, payloadLen);
            if ((int) crc.getValue() != storedCrc) {
                LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=crc_mismatch",
                        request.atlasLocation());
                deleteQuietly(file);
                return null;
            }

            int pos = 0;
            int magic = readIntBE(allBytes, pos);
            pos += 4;
            int version = readIntBE(allBytes, pos);
            pos += 4;
            if (magic != MAGIC || version != FORMAT_VERSION) {
                LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=bad_header",
                        request.atlasLocation());
                deleteQuietly(file);
                return null;
            }
            if (!Arrays.equals(allBytes, pos, pos + 32, request.sha256(), 0, 32)) {
                LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=sha256_mismatch",
                        request.atlasLocation());
                deleteQuietly(file);
                return null;
            }
            pos += 32;

            int atlasWidth = readIntBE(allBytes, pos);
            pos += 4;
            int atlasHeight = readIntBE(allBytes, pos);
            pos += 4;
            int mipLevel = readIntBE(allBytes, pos);
            pos += 4;
            int padding = readIntBE(allBytes, pos);
            pos += 4;
            int count = readIntBE(allBytes, pos);
            pos += 4;

            List<SpriteDim> sortedSprites = request.sortedSprites();
            if (atlasWidth <= 0 || atlasHeight <= 0
                    || atlasWidth > request.maxTextureSize()
                    || atlasHeight > request.maxTextureSize()
                    || mipLevel < 0
                    || mipLevel > request.mipLevel()
                    || padding < 0
                    || count != sortedSprites.size()) {
                LOGGER.info(
                        "[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=meta_mismatch size={}x{} mip={} reqMip={} pad={} count={}",
                        request.atlasLocation(), atlasWidth, atlasHeight, mipLevel, request.mipLevel(), padding, count
                );
                deleteQuietly(file);
                return null;
            }

            int[] xs = new int[count];
            int[] ys = new int[count];
            long doublePad = (long) padding * 2L;
            for (int i = 0; i < count; i++) {
                if (pos + 2 > payloadLen) {
                    LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=truncated_entry",
                            request.atlasLocation());
                    deleteQuietly(file);
                    return null;
                }
                int utfLen = ((allBytes[pos] & 0xFF) << 8) | (allBytes[pos + 1] & 0xFF);
                pos += 2;
                if (pos + utfLen + 16 > payloadLen) {
                    LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=truncated_entry",
                            request.atlasLocation());
                    deleteQuietly(file);
                    return null;
                }
                SpriteDim expected = sortedSprites.get(i);
                if (!matchesModifiedUtf8(allBytes, pos, utfLen, expected.id())) {
                    LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=sprite_mismatch id={}",
                            request.atlasLocation(), expected.id());
                    deleteQuietly(file);
                    return null;
                }
                pos += utfLen;
                int x = readIntBE(allBytes, pos);
                pos += 4;
                int y = readIntBE(allBytes, pos);
                pos += 4;
                int w = readIntBE(allBytes, pos);
                pos += 4;
                int h = readIntBE(allBytes, pos);
                pos += 4;

                if (w != expected.width() || h != expected.height()) {
                    LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=sprite_mismatch id={}",
                            request.atlasLocation(), expected.id());
                    deleteQuietly(file);
                    return null;
                }
                if (x < 0 || y < 0 || w <= 0 || h <= 0
                        || (long) x + w + doublePad > atlasWidth
                        || (long) y + h + doublePad > atlasHeight) {
                    LOGGER.info(
                            "[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=bounds id={} x={} y={} w={} h={} pad={} atlas={}x{}",
                            request.atlasLocation(), expected.id(), x, y, w, h, padding, atlasWidth, atlasHeight
                    );
                    deleteQuietly(file);
                    return null;
                }
                xs[i] = x;
                ys[i] = y;
            }

            if (pos != payloadLen) {
                LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=trailing_or_count",
                        request.atlasLocation());
                deleteQuietly(file);
                return null;
            }

            touchQuietly(file);
            int clampedMip = Math.min(mipLevel, computeClampedMipLevel(mipLevel, sortedSprites));
            return new FastCachedLayout(atlasWidth, atlasHeight, clampedMip, padding, xs, ys);
        } catch (Throwable t) {
            LOGGER.info("[oalgocraft-cache] AtlasStitchCache: REJECT atlas={} reason=exception err={}",
                    request.atlasLocation(), t.toString());
            deleteQuietly(file);
            return null;
        }
    }

    /**
     * Attempts to load and strictly validate a cached stitch layout from {@code cacheDir}.
     * Corrupt, truncated, or mismatched files are automatically deleted and {@code null} is returned.
     */
    public static CachedLayout tryLoad(Path cacheDir, Request request) {
        FastCachedLayout fast = tryLoadFast(cacheDir, request);
        if (fast == null) {
            return null;
        }
        List<SpriteDim> sorted = request.sortedSprites();
        int count = sorted.size();
        Map<String, Placement> placements = HashMap.newHashMap(count);
        int[] xs = fast.xs();
        int[] ys = fast.ys();
        for (int i = 0; i < count; i++) {
            SpriteDim dim = sorted.get(i);
            placements.put(dim.id(), new Placement(xs[i], ys[i], dim.width(), dim.height()));
        }
        return new CachedLayout(fast.atlasWidth(), fast.atlasHeight(), fast.mipLevel(), fast.padding(), placements);
    }

    private static boolean matchesModifiedUtf8(byte[] buf, int off, int utfLen, String expected) throws IOException {
        int strLen = expected.length();
        // Fast path: 99.99% of Minecraft sprite IDs are pure printable ASCII (0x01..0x7F).
        if (utfLen == strLen) {
            boolean allAscii = true;
            for (int i = 0; i < strLen; i++) {
                byte b = buf[off + i];
                if ((b & 0x80) != 0) {
                    allAscii = false;
                    break;
                }
                char c = expected.charAt(i);
                if (c == 0 || c >= 0x80 || (byte) c != b) {
                    return false;
                }
            }
            if (allAscii) {
                return true;
            }
        }
        // Fallback for non-ASCII / modified-UTF8 sprite IDs: decode via DataInputStream.readUTF.
        byte[] framed = new byte[utfLen + 2];
        framed[0] = (byte) (utfLen >>> 8);
        framed[1] = (byte) utfLen;
        System.arraycopy(buf, off, framed, 2, utfLen);
        try (DataInputStream dis = new DataInputStream(new ByteArrayInputStream(framed))) {
            return expected.equals(dis.readUTF());
        }
    }

    private static int readIntBE(byte[] b, int off) {
        return ((b[off] & 0xFF) << 24)
                | ((b[off + 1] & 0xFF) << 16)
                | ((b[off + 2] & 0xFF) << 8)
                | (b[off + 3] & 0xFF);
    }

    private static void logIfStaleHashExists(Path cacheDir, Request request) {
        if (!Files.isDirectory(cacheDir)) {
            return;
        }
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(cacheDir, request.sanitizedAtlasPrefix() + "*.bin")) {
            for (Path p : ds) {
                LOGGER.info(
                        "[oalgocraft-cache] AtlasStitchCache: HASH_CHANGED atlas={} expected={} found={} sprites={} maxSize={} mip={} aniso={} pad={}",
                        request.atlasLocation(),
                        request.shortHex(),
                        p.getFileName(),
                        request.sortedSprites().size(),
                        request.maxTextureSize(),
                        request.mipLevel(),
                        request.anisotropyBit(),
                        request.padding()
                );
                return;
            }
        } catch (IOException ignored) {
        }
    }

    /**
     * Atomically persists a verified stitch layout to {@code cacheDir} and prunes excess stale
     * cache files beyond the {@value #MAX_SLOTS_PER_ATLAS}-slot per-atlas LRU.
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
     * Atomically persists a verified stitch layout using the actual post-stitch clamped
     * {@code actualMipLevel} and {@code actualPadding} produced by {@code SpriteLoader.stitch}.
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
        if (!isEnabled() || cacheDir == null || request == null || placements == null) {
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
        int safePadding = Math.max(0, actualPadding);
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
                out.writeInt(safePadding);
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

    /**
     * Retains {@code keepFileName} plus up to {@code MAX_SLOTS_PER_ATLAS - 1} most recently used
     * layouts for the same atlas so toggling resource packs, shaders, or builds hits immediately.
     */
    private static void pruneStaleFiles(Path cacheDir, String prefix, String keepFileName) {
        record SlotFile(Path path, long mtimeMillis) {}
        List<SlotFile> others = new ArrayList<>();
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(cacheDir, prefix + "*.bin")) {
            for (Path p : ds) {
                if (keepFileName.equals(p.getFileName().toString())) {
                    continue;
                }
                long mtime = 0L;
                try {
                    mtime = Files.getLastModifiedTime(p).toMillis();
                } catch (IOException ignored) {
                }
                others.add(new SlotFile(p, mtime));
            }
        } catch (IOException ignored) {
            return;
        }
        int maxOthers = Math.max(0, MAX_SLOTS_PER_ATLAS - 1);
        if (others.size() <= maxOthers) {
            return;
        }
        others.sort(Comparator.comparingLong(SlotFile::mtimeMillis).reversed());
        for (int i = maxOthers; i < others.size(); i++) {
            deleteQuietly(others.get(i).path());
        }
    }

    private static void touchQuietly(Path path) {
        try {
            Files.setLastModifiedTime(path, FileTime.fromMillis(System.currentTimeMillis()));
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
            byte[] scratch = new byte[260];
            updateInt(md, scratch, FORMAT_VERSION);
            updateString(md, scratch, atlasLocation);
            updateInt(md, scratch, maxTextureSize);
            updateInt(md, scratch, mipLevel);
            updateInt(md, scratch, anisotropyBit);
            updateInt(md, scratch, padding);
            updateInt(md, scratch, sortedSprites.size());
            for (int i = 0, n = sortedSprites.size(); i < n; i++) {
                SpriteDim dim = sortedSprites.get(i);
                updateString(md, scratch, dim.id());
                updateInt(md, scratch, dim.width());
                updateInt(md, scratch, dim.height());
            }
            return md.digest();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }

    private static void updateInt(MessageDigest md, byte[] scratch, int v) {
        scratch[0] = (byte) (v >>> 24);
        scratch[1] = (byte) (v >>> 16);
        scratch[2] = (byte) (v >>> 8);
        scratch[3] = (byte) v;
        md.update(scratch, 0, 4);
    }

    private static void updateString(MessageDigest md, byte[] scratch, String s) {
        int len = s.length();
        if (len + 4 <= scratch.length) {
            boolean ascii = true;
            for (int i = 0; i < len; i++) {
                char c = s.charAt(i);
                if (c >= 0x80) {
                    ascii = false;
                    break;
                }
                scratch[4 + i] = (byte) c;
            }
            if (ascii) {
                scratch[0] = (byte) (len >>> 24);
                scratch[1] = (byte) (len >>> 16);
                scratch[2] = (byte) (len >>> 8);
                scratch[3] = (byte) len;
                md.update(scratch, 0, 4 + len);
                return;
            }
        }
        byte[] bytes = s.getBytes(StandardCharsets.UTF_8);
        updateInt(md, scratch, bytes.length);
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
