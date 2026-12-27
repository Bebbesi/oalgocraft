package com.techoptimizer.culling;

import com.techoptimizer.api.TechMachineCategory;
import it.unimi.dsi.fastutil.ints.IntArrayList;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import java.util.Arrays;
import java.util.Objects;
import net.minecraft.client.renderer.culling.Frustum;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import org.jspecify.annotations.Nullable;

/**
 * CPU-side conservative Frustum + Voxel-DDA Occlusion Culling manager.
 * <p>
 * Performs zero synchronous GPU queries, zero OpenGL calls, and zero per-frame heap allocations
 * on the hot visibility evaluation path. Uses a fixed-size 2-way associative primitive cache
 * keyed by {@link BlockPos#asLong()} with camera-cell invalidation, chunk-section invalidation,
 * and configurable TTL.
 */
public final class OcclusionCullingManager {
    private static final int CACHE_BUCKETS = 4096; // 4096 * 2 = 8192 slots
    private static final int CACHE_MASK = CACHE_BUCKETS - 1;
    private static final int SLOTS_PER_BUCKET = 2;
    private static final int TOTAL_SLOTS = CACHE_BUCKETS * SLOTS_PER_BUCKET;

    private static final double DEFAULT_MIN_OCCLUSION_DISTANCE = 4.0;
    private static final double CAMERA_CELL_SIZE = 2.0;
    private static final int DEFAULT_TTL_TICKS = 10;
    private static final int MAX_DDA_STEPS = 256;
    private static final double CORNER_INSET = 0.05;
    private static final double MAX_SAFE_VOXEL_COORD = 30_000_000.0;

    /**
     * Abstraction for querying whether a block coordinate is an opaque full-cube occluder.
     * Decoupled from Minecraft's {@link BlockGetter} to allow deterministic JUnit 5 unit testing.
     */
    @FunctionalInterface
    public interface OccluderLookup {
        boolean isOpaqueOccluder(int x, int y, int z);
    }

    private final long[] cacheKeys = new long[TOTAL_SLOTS];
    private final long[] cacheMeta = new long[TOTAL_SLOTS];
    // Bit layout of cacheMeta[slot]:
    // bit 0: valid (1 = occupied)
    // bit 1: visible (1 = visible, 0 = occluded)
    // bits 2..25 (24 bits): cameraCellHash
    // bits 26..63 (38 bits): tickStamp

    private final double minOcclusionDistanceSq;
    private final int cacheTtlTicks;
    private volatile long currentTick = 0L;
    private volatile int invalidationEpoch = 0;

    // Reusable mutable BlockPos and OccluderLookup for Minecraft BlockGetter lookups (client render thread only).
    private final BlockPos.MutableBlockPos scratchPos = new BlockPos.MutableBlockPos();
    private @Nullable BlockGetter activeLevel;
    private final OccluderLookup activeLevelLookup = this::isActiveLevelOpaqueOccluder;
    private final Long2ObjectOpenHashMap<IntArrayList> chunkSlots = new Long2ObjectOpenHashMap<>();
    private int occupiedCount;

    private boolean isActiveLevelOpaqueOccluder(int x, int y, int z) {
        scratchPos.set(x, y, z);
        BlockState state = activeLevel.getBlockState(scratchPos);
        return state.canOcclude() && state.isSolidRender();
    }

    public OcclusionCullingManager() {
        this(DEFAULT_MIN_OCCLUSION_DISTANCE, DEFAULT_TTL_TICKS);
    }

    public OcclusionCullingManager(double minOcclusionDistance, int cacheTtlTicks) {
        this.minOcclusionDistanceSq = minOcclusionDistance * minOcclusionDistance;
        this.cacheTtlTicks = Math.max(1, cacheTtlTicks);
        Arrays.fill(this.cacheMeta, 0L);
    }

    public void onClientTick(long tick) {
        this.currentTick = tick;
    }

    public void invalidateAll() {
        this.invalidationEpoch++;
        if (this.occupiedCount > 0) {
            Arrays.fill(this.cacheMeta, 0L);
            this.chunkSlots.clear();
            this.occupiedCount = 0;
        }
    }

    /**
     * Invalidates cached entries belonging to the given chunk section (16x16x16).
     */
    public void invalidateChunkSection(int sectionX, int sectionY, int sectionZ) {
        if (occupiedCount == 0) {
            return;
        }
        long cKey = chunkKey(sectionX, sectionZ);
        IntArrayList slots = chunkSlots.get(cKey);
        if (slots == null) {
            return;
        }
        for (int i = slots.size() - 1; i >= 0; i--) {
            int slot = slots.getInt(i);
            long meta = cacheMeta[slot];
            if ((meta & 1L) == 0L) {
                removeSlotAt(slots, i);
                continue;
            }
            if ((BlockPos.getY(cacheKeys[slot]) >> 4) == sectionY) {
                cacheMeta[slot] = 0L;
                occupiedCount--;
                removeSlotAt(slots, i);
            }
        }
        if (slots.isEmpty()) {
            chunkSlots.remove(cKey);
        }
    }

    /**
     * Invalidates all cached entries belonging to the given chunk (all Y sections).
     */
    public void invalidateChunk(int chunkX, int chunkZ) {
        if (occupiedCount == 0) {
            return;
        }
        IntArrayList slots = chunkSlots.remove(chunkKey(chunkX, chunkZ));
        if (slots == null) {
            return;
        }
        for (int i = 0, n = slots.size(); i < n; i++) {
            int slot = slots.getInt(i);
            if ((cacheMeta[slot] & 1L) != 0L) {
                cacheMeta[slot] = 0L;
                occupiedCount--;
            }
        }
    }

    /**
     * Invalidates a single block position and its immediate neighborhood.
     */
    public void invalidateBlock(BlockPos pos) {
        invalidateChunkSection(pos.getX() >> 4, pos.getY() >> 4, pos.getZ() >> 4);
    }

    /**
     * Evaluates visibility for a BlockEntity in a Minecraft {@link BlockGetter} level,
     * combining frustum culling (when provided) with cached conservative voxel-DDA occlusion culling.
     */
    public boolean isVisible(
        BlockGetter level,
        BlockPos pos,
        double camX,
        double camY,
        double camZ,
        @Nullable Frustum frustum,
        boolean bypassFrustum
    ) {
        Objects.requireNonNull(level, "level");
        Objects.requireNonNull(pos, "pos");

        if (frustum != null && !bypassFrustum && !isBlockInFrustum(frustum, pos)) {
            return false;
        }

        BlockGetter previous = this.activeLevel;
        this.activeLevel = level;
        try {
            return isBlockVisible(
                activeLevelLookup,
                pos.getX(),
                pos.getY(),
                pos.getZ(),
                camX,
                camY,
                camZ
            );
        } finally {
            this.activeLevel = previous;
        }
    }

    /**
     * Returns true if occlusion culling should be conservatively skipped for the given machine
     * (multiblocks, critical visual controllers, or infinite/unbounded render boxes).
     */
    public static boolean shouldBypassOcclusionCulling(
        @Nullable TechMachineCategory category,
        boolean isCriticalVisual,
        @Nullable AABB renderBounds
    ) {
        if (isCriticalVisual || category == TechMachineCategory.MULTIBLOCK) {
            return true;
        }
        if (renderBounds != null) {
            if (!Double.isFinite(renderBounds.minX) || !Double.isFinite(renderBounds.minY) || !Double.isFinite(renderBounds.minZ)
                || !Double.isFinite(renderBounds.maxX) || !Double.isFinite(renderBounds.maxY) || !Double.isFinite(renderBounds.maxZ)) {
                return true;
            }
        }
        return false;
    }

    /**
     * Returns true if {@code renderBounds} extends beyond a single 1x1x1 block at {@code pos}.
     */
    public static boolean isLargeBoundingBox(@Nullable AABB renderBounds, BlockPos pos) {
        if (renderBounds == null || pos == null) {
            return false;
        }
        return renderBounds.minX < pos.getX() - 0.001
            || renderBounds.minY < pos.getY() - 0.001
            || renderBounds.minZ < pos.getZ() - 0.001
            || renderBounds.maxX > pos.getX() + 1.001
            || renderBounds.maxY > pos.getY() + 1.001
            || renderBounds.maxZ > pos.getZ() + 1.001;
    }

    /**
     * Evaluates conservative visibility for an arbitrary {@link AABB} in a {@link BlockGetter} level
     * using {@link #isBoxVisibleUncached}.
     */
    public boolean isBoxVisible(
        BlockGetter level,
        AABB bounds,
        double camX,
        double camY,
        double camZ
    ) {
        Objects.requireNonNull(level, "level");
        Objects.requireNonNull(bounds, "bounds");

        if (shouldBypassOcclusionCulling(null, false, bounds) || !isWithinSafeVoxelBounds(bounds)) {
            return true;
        }

        // Clamp distance to the nearest point on the AABB against minOcclusionDistanceSq.
        double nearX = Math.max(bounds.minX, Math.min(camX, bounds.maxX));
        double nearY = Math.max(bounds.minY, Math.min(camY, bounds.maxY));
        double nearZ = Math.max(bounds.minZ, Math.min(camZ, bounds.maxZ));
        double dx = nearX - camX;
        double dy = nearY - camY;
        double dz = nearZ - camZ;
        if ((dx * dx + dy * dy + dz * dz) <= minOcclusionDistanceSq) {
            return true;
        }

        int minBx = floorToInt(bounds.minX);
        int minBy = floorToInt(bounds.minY);
        int minBz = floorToInt(bounds.minZ);
        int maxBx = Math.max(minBx + 1, (int) Math.ceil(bounds.maxX));
        int maxBy = Math.max(minBy + 1, (int) Math.ceil(bounds.maxY));
        int maxBz = Math.max(minBz + 1, (int) Math.ceil(bounds.maxZ));

        BlockGetter previous = this.activeLevel;
        this.activeLevel = level;
        try {
            return isBoxVisibleUncached(
                activeLevelLookup,
                minBx,
                minBy,
                minBz,
                maxBx,
                maxBy,
                maxBz,
                camX,
                camY,
                camZ
            );
        } finally {
            this.activeLevel = previous;
        }
    }

    /**
     * Checks frustum visibility for a 1x1x1 block using zero-allocation corner + center tests.
     */
    public static boolean isBlockInFrustum(Frustum frustum, BlockPos pos) {
        double x0 = pos.getX() - 0.25;
        double y0 = pos.getY() - 0.25;
        double z0 = pos.getZ() - 0.25;
        double x1 = pos.getX() + 1.25;
        double y1 = pos.getY() + 1.25;
        double z1 = pos.getZ() + 1.25;
        return frustum.pointInFrustum(x0, y0, z0)
            || frustum.pointInFrustum(x1, y0, z0)
            || frustum.pointInFrustum(x0, y1, z0)
            || frustum.pointInFrustum(x1, y1, z0)
            || frustum.pointInFrustum(x0, y0, z1)
            || frustum.pointInFrustum(x1, y0, z1)
            || frustum.pointInFrustum(x0, y1, z1)
            || frustum.pointInFrustum(x1, y1, z1)
            || frustum.pointInFrustum(pos.getX() + 0.5, pos.getY() + 0.5, pos.getZ() + 0.5);
    }

    /**
     * Checks frustum visibility for an arbitrary AABB.
     */
    public static boolean isAabbInFrustum(@Nullable Frustum frustum, AABB aabb) {
        return frustum == null || frustum.isVisible(aabb);
    }

    /**
     * Evaluates conservative visibility for a 1x1x1 block at {@code (bx, by, bz)} from camera
     * {@code (camX, camY, camZ)}, using the zero-allocation cache.
     */
    public boolean isBlockVisible(
        OccluderLookup occluderLookup,
        int bx,
        int by,
        int bz,
        double camX,
        double camY,
        double camZ
    ) {
        double dx = (bx + 0.5) - camX;
        double dy = (by + 0.5) - camY;
        double dz = (bz + 0.5) - camZ;
        if ((dx * dx + dy * dy + dz * dz) <= minOcclusionDistanceSq) {
            return true;
        }

        long packedPos = BlockPos.asLong(bx, by, bz);
        int cellHash = computeCameraCellHash(camX, camY, camZ);
        long tick = this.currentTick;

        int bucket = mixHash(packedPos) & CACHE_MASK;
        int baseSlot = bucket * SLOTS_PER_BUCKET;

        for (int i = 0; i < SLOTS_PER_BUCKET; i++) {
            int slot = baseSlot + i;
            long meta = cacheMeta[slot];
            if ((meta & 1L) != 0L && cacheKeys[slot] == packedPos) {
                int cachedCell = (int) ((meta >>> 2) & 0xFFFFFFL);
                long cachedTick = meta >>> 26;
                long age = tick - cachedTick;
                if (cachedCell == cellHash && age >= 0L && age <= cacheTtlTicks) {
                    return (meta & 2L) != 0L;
                }
                // Expired or camera moved cell; overwrite this slot after recomputing.
                boolean visible = isBoxVisibleUncached(
                    occluderLookup,
                    bx, by, bz,
                    bx + 1, by + 1, bz + 1,
                    camX, camY, camZ
                );
                storeCache(slot, packedPos, visible, cellHash, tick);
                return visible;
            }
        }

        boolean visible = isBoxVisibleUncached(
            occluderLookup,
            bx, by, bz,
            bx + 1, by + 1, bz + 1,
            camX, camY, camZ
        );
        int targetSlot = findWriteSlot(baseSlot);
        storeCache(targetSlot, packedPos, visible, cellHash, tick);
        return visible;
    }

    /**
     * Evaluates conservative visibility for an integer-aligned multiblock bounding box
     * {@code [minBx, minBy, minBz] .. [maxBxExclusive, maxByExclusive, maxBzExclusive]}.
     */
    public boolean isBoxVisibleUncached(
        OccluderLookup occluderLookup,
        int minBx,
        int minBy,
        int minBz,
        int maxBxExclusive,
        int maxByExclusive,
        int maxBzExclusive,
        double camX,
        double camY,
        double camZ
    ) {
        int camIx = floorToInt(camX);
        int camIy = floorToInt(camY);
        int camIz = floorToInt(camZ);

        // If camera is inside the target box or inside an opaque block, conservatively treat as visible.
        if (camIx >= minBx && camIx < maxBxExclusive
            && camIy >= minBy && camIy < maxByExclusive
            && camIz >= minBz && camIz < maxBzExclusive) {
            return true;
        }
        if (occluderLookup.isOpaqueOccluder(camIx, camIy, camIz)) {
            return true;
        }

        double x0 = minBx + CORNER_INSET;
        double y0 = minBy + CORNER_INSET;
        double z0 = minBz + CORNER_INSET;
        double x1 = maxBxExclusive - CORNER_INSET;
        double y1 = maxByExclusive - CORNER_INSET;
        double z1 = maxBzExclusive - CORNER_INSET;
        double cx = ((double) minBx + (double) maxBxExclusive) * 0.5;
        double cy = ((double) minBy + (double) maxByExclusive) * 0.5;
        double cz = ((double) minBz + (double) maxBzExclusive) * 0.5;

        // Test center first (most common unobstructed case), then all 8 inset corners.
        return isRayClear(occluderLookup, camX, camY, camZ, cx, cy, cz, minBx, minBy, minBz, maxBxExclusive, maxByExclusive, maxBzExclusive)
            || isRayClear(occluderLookup, camX, camY, camZ, x0, y0, z0, minBx, minBy, minBz, maxBxExclusive, maxByExclusive, maxBzExclusive)
            || isRayClear(occluderLookup, camX, camY, camZ, x1, y0, z0, minBx, minBy, minBz, maxBxExclusive, maxByExclusive, maxBzExclusive)
            || isRayClear(occluderLookup, camX, camY, camZ, x0, y1, z0, minBx, minBy, minBz, maxBxExclusive, maxByExclusive, maxBzExclusive)
            || isRayClear(occluderLookup, camX, camY, camZ, x1, y1, z0, minBx, minBy, minBz, maxBxExclusive, maxByExclusive, maxBzExclusive)
            || isRayClear(occluderLookup, camX, camY, camZ, x0, y0, z1, minBx, minBy, minBz, maxBxExclusive, maxByExclusive, maxBzExclusive)
            || isRayClear(occluderLookup, camX, camY, camZ, x1, y0, z1, minBx, minBy, minBz, maxBxExclusive, maxByExclusive, maxBzExclusive)
            || isRayClear(occluderLookup, camX, camY, camZ, x0, y1, z1, minBx, minBy, minBz, maxBxExclusive, maxByExclusive, maxBzExclusive)
            || isRayClear(occluderLookup, camX, camY, camZ, x1, y1, z1, minBx, minBy, minBz, maxBxExclusive, maxByExclusive, maxBzExclusive);
    }

    /**
     * 3D Amanatides-Woo voxel DDA traversal from camera to target point.
     * Returns true if the ray reaches the target box without hitting an opaque occluder.
     */
    private static boolean isRayClear(
        OccluderLookup occluderLookup,
        double camX,
        double camY,
        double camZ,
        double targetX,
        double targetY,
        double targetZ,
        int minBx,
        int minBy,
        int minBz,
        int maxBxExclusive,
        int maxByExclusive,
        int maxBzExclusive
    ) {
        int ix = floorToInt(camX);
        int iy = floorToInt(camY);
        int iz = floorToInt(camZ);

        double dx = targetX - camX;
        double dy = targetY - camY;
        double dz = targetZ - camZ;

        int stepX = dx > 0.0 ? 1 : (dx < 0.0 ? -1 : 0);
        int stepY = dy > 0.0 ? 1 : (dy < 0.0 ? -1 : 0);
        int stepZ = dz > 0.0 ? 1 : (dz < 0.0 ? -1 : 0);

        double tDeltaX = stepX != 0 ? Math.abs(1.0 / dx) : Double.POSITIVE_INFINITY;
        double tDeltaY = stepY != 0 ? Math.abs(1.0 / dy) : Double.POSITIVE_INFINITY;
        double tDeltaZ = stepZ != 0 ? Math.abs(1.0 / dz) : Double.POSITIVE_INFINITY;

        double tMaxX = stepX > 0 ? (ix + 1.0 - camX) * tDeltaX : (stepX < 0 ? (camX - ix) * tDeltaX : Double.POSITIVE_INFINITY);
        double tMaxY = stepY > 0 ? (iy + 1.0 - camY) * tDeltaY : (stepY < 0 ? (camY - iy) * tDeltaY : Double.POSITIVE_INFINITY);
        double tMaxZ = stepZ > 0 ? (iz + 1.0 - camZ) * tDeltaZ : (stepZ < 0 ? (camZ - iz) * tDeltaZ : Double.POSITIVE_INFINITY);

        for (int step = 0; step < MAX_DDA_STEPS; step++) {
            if (tMaxX <= tMaxY && tMaxX <= tMaxZ) {
                if (tMaxX > 1.0) {
                    return true;
                }
                ix += stepX;
                tMaxX += tDeltaX;
            } else if (tMaxY <= tMaxZ) {
                if (tMaxY > 1.0) {
                    return true;
                }
                iy += stepY;
                tMaxY += tDeltaY;
            } else {
                if (tMaxZ > 1.0) {
                    return true;
                }
                iz += stepZ;
                tMaxZ += tDeltaZ;
            }

            if (ix >= minBx && ix < maxBxExclusive
                && iy >= minBy && iy < maxByExclusive
                && iz >= minBz && iz < maxBzExclusive) {
                return true;
            }

            if (occluderLookup.isOpaqueOccluder(ix, iy, iz)) {
                return false;
            }
        }
        return true;
    }

    private int findWriteSlot(int baseSlot) {
        if ((cacheMeta[baseSlot] & 1L) == 0L) {
            return baseSlot;
        }
        int secondSlot = baseSlot + 1;
        if ((cacheMeta[secondSlot] & 1L) == 0L) {
            return secondSlot;
        }
        // Evict the older slot by tickStamp.
        long tick0 = cacheMeta[baseSlot] >>> 26;
        long tick1 = cacheMeta[secondSlot] >>> 26;
        return tick0 <= tick1 ? baseSlot : secondSlot;
    }

    private void storeCache(int slot, long packedPos, boolean visible, int cellHash, long tick) {
        boolean wasValid = (cacheMeta[slot] & 1L) != 0L;
        if (wasValid) {
            long oldPos = cacheKeys[slot];
            if (oldPos != packedPos) {
                long oldChunk = chunkKey(BlockPos.getX(oldPos) >> 4, BlockPos.getZ(oldPos) >> 4);
                long newChunk = chunkKey(BlockPos.getX(packedPos) >> 4, BlockPos.getZ(packedPos) >> 4);
                if (oldChunk != newChunk) {
                    removeSlotFromChunk(oldChunk, slot);
                    addSlotToChunk(newChunk, slot);
                }
            }
        } else {
            occupiedCount++;
            addSlotToChunk(chunkKey(BlockPos.getX(packedPos) >> 4, BlockPos.getZ(packedPos) >> 4), slot);
        }
        cacheKeys[slot] = packedPos;
        long meta = 1L
            | (visible ? 2L : 0L)
            | ((cellHash & 0xFFFFFFL) << 2)
            | ((tick & 0x3FFFFFFFFFL) << 26);
        cacheMeta[slot] = meta;
    }

    private void addSlotToChunk(long cKey, int slot) {
        IntArrayList slots = chunkSlots.get(cKey);
        if (slots == null) {
            slots = new IntArrayList(4);
            chunkSlots.put(cKey, slots);
        }
        slots.add(slot);
    }

    private void removeSlotFromChunk(long cKey, int slot) {
        IntArrayList slots = chunkSlots.get(cKey);
        if (slots == null) {
            return;
        }
        for (int i = slots.size() - 1; i >= 0; i--) {
            if (slots.getInt(i) == slot) {
                removeSlotAt(slots, i);
                break;
            }
        }
        if (slots.isEmpty()) {
            chunkSlots.remove(cKey);
        }
    }

    private static void removeSlotAt(IntArrayList slots, int index) {
        int last = slots.size() - 1;
        if (index != last) {
            slots.set(index, slots.getInt(last));
        }
        slots.removeInt(last);
    }

    private static long chunkKey(int chunkX, int chunkZ) {
        return ((long) chunkX & 0xFFFFFFFFL) | (((long) chunkZ & 0xFFFFFFFFL) << 32);
    }

    private int computeCameraCellHash(double camX, double camY, double camZ) {
        int cx = floorToInt(camX / CAMERA_CELL_SIZE);
        int cy = floorToInt(camY / CAMERA_CELL_SIZE);
        int cz = floorToInt(camZ / CAMERA_CELL_SIZE);
        int h = cx * 73856093 ^ cy * 19349663 ^ cz * 83492791 ^ (invalidationEpoch * 0x9E3779B9);
        return h & 0xFFFFFF;
    }

    private static int mixHash(long key) {
        long z = key;
        z = (z ^ (z >>> 30)) * 0xbf58476d1ce4e5b9L;
        z = (z ^ (z >>> 27)) * 0x94d049bb133111ebL;
        z = z ^ (z >>> 31);
        return (int) z;
    }

    private static boolean isWithinSafeVoxelBounds(AABB bounds) {
        return Math.abs(bounds.minX) <= MAX_SAFE_VOXEL_COORD
            && Math.abs(bounds.minY) <= MAX_SAFE_VOXEL_COORD
            && Math.abs(bounds.minZ) <= MAX_SAFE_VOXEL_COORD
            && Math.abs(bounds.maxX) <= MAX_SAFE_VOXEL_COORD
            && Math.abs(bounds.maxY) <= MAX_SAFE_VOXEL_COORD
            && Math.abs(bounds.maxZ) <= MAX_SAFE_VOXEL_COORD;
    }

    private static int floorToInt(double value) {
        int i = (int) value;
        return value < i ? i - 1 : i;
    }
}
