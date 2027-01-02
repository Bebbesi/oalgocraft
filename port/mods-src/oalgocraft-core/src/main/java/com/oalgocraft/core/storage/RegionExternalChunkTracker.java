package com.oalgocraft.core.storage;

import java.io.IOException;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import net.minecraft.world.level.ChunkPos;

/**
 * Lock-free per-{@link net.minecraft.world.level.chunk.storage.RegionFile} 1024-bit existence
 * tracker for oversized external chunk files ({@code c.<x>.<z>.mcc}).
 *
 * <p>Vanilla {@code RegionFile.write()} unconditionally executes
 * {@code Files.deleteIfExists(getExternalChunkPath(pos))} on every inline chunk save (and on every
 * {@code clear()}). On Windows NTFS, deleting a non-existent {@code .mcc} file raises an internal
 * {@code sun.nio.fs.WindowsException} (1,946-3,296 exceptions per 136s in profiling).
 *
 * <p>This tracker scans {@code externalFileDir} once on region open and maintains a 1024-bit
 * ({@code long[16]} accessed atomically via {@link VarHandle}) bitset indexed by
 * {@code (chunkX & 31) | ((chunkZ & 31) << 5)}, matching {@code RegionFile.getOffsetIndex}.
 * Every failure mode is strictly fail-safe (conservative bit = {@code 1}):
 * <ul>
 *   <li>Directory enumeration errors or non-standard {@code .mca} filenames with any {@code .mcc}
 *       present mark all 1024 bits present.</li>
 *   <li>Cross-region {@link ChunkPos} queries always return {@code true} without aliasing local
 *       slots.</li>
 *   <li>External chunk writes set the bit to {@code 1} <em>before</em> writing/committing.</li>
 *   <li>Inline deletes and {@code clear()} clear the bit to {@code 0} <em>only after</em>
 *       {@code Files.deleteIfExists} returns normally without throwing {@link IOException}.</li>
 *   <li>External reads ({@code createExternalChunkInputStream}) self-heal by setting the bit to
 *       {@code 1} if a {@code .mcc} file appeared externally while the region remained open.</li>
 * </ul>
 *
 * <p>Kill-switch: {@code -Doalgocraft.io.regionExternalBitset=false}
 */
public final class RegionExternalChunkTracker {
    public static final String ENABLED_PROPERTY = "oalgocraft.io.regionExternalBitset";

    private static final boolean DEFAULT_ENABLED =
            !"false".equalsIgnoreCase(System.getProperty(ENABLED_PROPERTY, "true"));

    private static volatile boolean enabled = DEFAULT_ENABLED;

    static final int CHUNKS_PER_REGION = 1024;
    static final int WORD_COUNT = CHUNKS_PER_REGION / Long.SIZE; // 16 longs = 1024 bits

    private static final long INVALID_INT = Long.MIN_VALUE;
    private static final VarHandle BITS_HANDLE = MethodHandles.arrayElementVarHandle(long[].class);

    private final long[] bits = new long[WORD_COUNT];
    private final boolean hasKnownRegion;
    private final int regionX;
    private final int regionZ;

    private RegionExternalChunkTracker(boolean hasKnownRegion, int regionX, int regionZ) {
        this.hasKnownRegion = hasKnownRegion;
        this.regionX = regionX;
        this.regionZ = regionZ;
    }

    /**
     * Functional abstraction around {@link Files#deleteIfExists(Path)} for direct testing of
     * tracked delete transitions and transient {@link IOException} failure paths.
     */
    @FunctionalInterface
    public interface DeleteAction {
        boolean delete(Path externalPath) throws IOException;
    }

    public static boolean isEnabled() {
        return enabled;
    }

    static void setEnabledForTests(boolean value) {
        enabled = value;
    }

    static void resetEnabledForTests() {
        enabled = DEFAULT_ENABLED;
    }

    /**
     * Scans {@code externalFileDir} once to seed the 1024-bit existence bitset for the region
     * backed by {@code regionFilePath}.
     */
    public static RegionExternalChunkTracker open(Path regionFilePath, Path externalFileDir) {
        int[] regionCoords = new int[2];
        Path regionNamePath = regionFilePath != null ? regionFilePath.getFileName() : null;
        boolean parsedRegion = regionNamePath != null
                && parseRegionFileName(regionNamePath.toString(), regionCoords);

        RegionExternalChunkTracker tracker = parsedRegion
                ? new RegionExternalChunkTracker(true, regionCoords[0], regionCoords[1])
                : new RegionExternalChunkTracker(false, 0, 0);

        if (externalFileDir == null) {
            tracker.markAllPresent();
            return tracker;
        }

        int[] chunkCoords = new int[2];
        try (DirectoryStream<Path> stream = Files.newDirectoryStream(externalFileDir)) {
            for (Path entry : stream) {
                Path entryNamePath = entry.getFileName();
                if (entryNamePath == null) {
                    continue;
                }
                String fileName = entryNamePath.toString();
                int len = fileName.length();
                if (len < 4 || !fileName.regionMatches(true, len - 4, ".mcc", 0, 4)) {
                    continue;
                }
                if (tracker.hasKnownRegion) {
                    if (parseExternalChunkFileName(fileName, chunkCoords)) {
                        int cx = chunkCoords[0];
                        int cz = chunkCoords[1];
                        if ((cx >> 5) == tracker.regionX && (cz >> 5) == tracker.regionZ) {
                            tracker.setBitUnchecked(cx, cz);
                        }
                    }
                } else {
                    // Non-standard .mca filename with at least one .mcc in the directory:
                    // conservatively mark all 1024 slots present so no external file is skipped.
                    tracker.markAllPresent();
                    break;
                }
            }
        } catch (IOException | SecurityException ignored) {
            // Fail-safe: never skip a needed delete if directory enumeration failed.
            tracker.markAllPresent();
        }
        return tracker;
    }

    /**
     * Returns {@code true} if the chunk may have an external {@code .mcc} file on disk, or
     * {@code false} if the external file is known absent and {@code Files.deleteIfExists} can be
     * safely skipped.
     */
    public boolean mayHaveExternal(ChunkPos pos) {
        return mayHaveExternal(pos.x(), pos.z());
    }

    public boolean mayHaveExternal(int chunkX, int chunkZ) {
        if (this.hasKnownRegion && !matchesRegion(chunkX, chunkZ)) {
            return true;
        }
        int index = bitIndex(chunkX, chunkZ);
        return (((long) BITS_HANDLE.getAcquire(this.bits, index >>> 6)) & (1L << index)) != 0L;
    }

    /**
     * Marks the chunk's external {@code .mcc} slot as potentially present.
     */
    public void markPresent(ChunkPos pos) {
        markPresent(pos.x(), pos.z());
    }

    public void markPresent(int chunkX, int chunkZ) {
        if (this.hasKnownRegion && !matchesRegion(chunkX, chunkZ)) {
            return;
        }
        setBitUnchecked(chunkX, chunkZ);
    }

    /**
     * Marks the chunk's external {@code .mcc} slot as absent. Must only be invoked after a delete
     * operation completes normally without throwing {@link IOException}.
     */
    public void markAbsent(ChunkPos pos) {
        markAbsent(pos.x(), pos.z());
    }

    public void markAbsent(int chunkX, int chunkZ) {
        if (this.hasKnownRegion && !matchesRegion(chunkX, chunkZ)) {
            return;
        }
        int index = bitIndex(chunkX, chunkZ);
        int word = index >>> 6;
        long mask = 1L << index;
        if ((((long) BITS_HANDLE.getAcquire(this.bits, word)) & mask) != 0L) {
            BITS_HANDLE.getAndBitwiseAnd(this.bits, word, ~mask);
        }
    }

    /**
     * Conservatively marks all 1024 chunk slots as potentially having external {@code .mcc} files.
     */
    public void markAllPresent() {
        for (int i = 0; i < WORD_COUNT; i++) {
            BITS_HANDLE.setRelease(this.bits, i, -1L);
        }
    }

    /**
     * Clears all 1024 chunk slots (called on {@code RegionFile.close()}).
     */
    public void clearAll() {
        for (int i = 0; i < WORD_COUNT; i++) {
            BITS_HANDLE.setRelease(this.bits, i, 0L);
        }
    }

    /**
     * Executes {@code deleteAction} only when {@code tracker} is disabled, null, or indicates the
     * chunk may have an external {@code .mcc} file. Clears the bit only after {@code deleteAction}
     * returns normally.
     */
    public static boolean deleteExternalIfTracked(
            RegionExternalChunkTracker tracker,
            ChunkPos pos,
            Path externalPath,
            DeleteAction deleteAction
    ) throws IOException {
        if (tracker == null || !isEnabled()) {
            return deleteAction.delete(externalPath);
        }
        if (!tracker.mayHaveExternal(pos)) {
            return false;
        }
        boolean deleted = deleteAction.delete(externalPath);
        tracker.markAbsent(pos);
        return deleted;
    }

    public boolean hasKnownRegion() {
        return this.hasKnownRegion;
    }

    public int regionX() {
        return this.regionX;
    }

    public int regionZ() {
        return this.regionZ;
    }

    public int knownPresentCount() {
        int count = 0;
        for (int i = 0; i < WORD_COUNT; i++) {
            count += Long.bitCount((long) BITS_HANDLE.getAcquire(this.bits, i));
        }
        return count;
    }

    static int bitIndex(int chunkX, int chunkZ) {
        return (chunkX & 31) | ((chunkZ & 31) << 5);
    }

    static boolean parseRegionFileName(String fileName, int[] outCoords) {
        return parsePrefixedCoords(fileName, "r.", ".mca", outCoords);
    }

    static boolean parseExternalChunkFileName(String fileName, int[] outCoords) {
        return parsePrefixedCoords(fileName, "c.", ".mcc", outCoords);
    }

    private boolean matchesRegion(int chunkX, int chunkZ) {
        return (chunkX >> 5) == this.regionX && (chunkZ >> 5) == this.regionZ;
    }

    private void setBitUnchecked(int chunkX, int chunkZ) {
        int index = bitIndex(chunkX, chunkZ);
        int word = index >>> 6;
        long mask = 1L << index;
        if ((((long) BITS_HANDLE.getAcquire(this.bits, word)) & mask) == 0L) {
            BITS_HANDLE.getAndBitwiseOr(this.bits, word, mask);
        }
    }

    private static boolean parsePrefixedCoords(String fileName, String prefix, String suffix, int[] out) {
        if (fileName == null) {
            return false;
        }
        int len = fileName.length();
        int prefixLen = prefix.length();
        int suffixLen = suffix.length();
        if (len < prefixLen + suffixLen + 3) {
            return false;
        }
        if (!fileName.regionMatches(true, 0, prefix, 0, prefixLen)
                || !fileName.regionMatches(true, len - suffixLen, suffix, 0, suffixLen)) {
            return false;
        }
        int bodyStart = prefixLen;
        int bodyEnd = len - suffixLen;
        int dot = fileName.indexOf('.', bodyStart);
        if (dot <= bodyStart || dot >= bodyEnd - 1) {
            return false;
        }
        int extraDot = fileName.indexOf('.', dot + 1);
        if (extraDot >= 0 && extraDot < bodyEnd) {
            return false;
        }
        long x = parseStrictInt(fileName, bodyStart, dot);
        if (x == INVALID_INT) {
            return false;
        }
        long z = parseStrictInt(fileName, dot + 1, bodyEnd);
        if (z == INVALID_INT) {
            return false;
        }
        out[0] = (int) x;
        out[1] = (int) z;
        return true;
    }

    static long parseStrictInt(String s, int start, int end) {
        if (start >= end) {
            return INVALID_INT;
        }
        int idx = start;
        boolean negative = false;
        if (s.charAt(idx) == '-') {
            negative = true;
            idx++;
            if (idx >= end) {
                return INVALID_INT;
            }
        }
        int digitCount = end - idx;
        if (digitCount > 10) {
            return INVALID_INT;
        }
        char firstDigit = s.charAt(idx);
        if (firstDigit < '0' || firstDigit > '9') {
            return INVALID_INT;
        }
        if (firstDigit == '0') {
            return (!negative && digitCount == 1) ? 0L : INVALID_INT;
        }
        long value = 0L;
        for (int i = idx; i < end; i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return INVALID_INT;
            }
            value = value * 10L + (c - '0');
        }
        if (negative) {
            long signed = -value;
            return signed < Integer.MIN_VALUE ? INVALID_INT : signed;
        }
        return value > Integer.MAX_VALUE ? INVALID_INT : value;
    }
}
