package com.techoptimizer.tracking;

import com.techoptimizer.api.IMachineTracker;
import com.techoptimizer.api.LodLevel;
import com.techoptimizer.api.TechModAdapter;
import com.techoptimizer.api.TrackedMachineState;
import com.techoptimizer.api.VisualDecision;
import com.techoptimizer.config.ConfigManager;
import com.techoptimizer.detection.DetectionResult;
import com.techoptimizer.detection.ModDetectionManager;
import com.techoptimizer.lod.LODManager;
import com.techoptimizer.update.AdaptiveUpdateManager;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongArrayList;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.function.Consumer;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.block.entity.BlockEntity;
import org.jspecify.annotations.Nullable;

/**
 * Spatial index and amortized visual-state tracker for tech-mod {@link BlockEntity} instances.
 * <p>
 * Organizes tracked machines by {@link ChunkPos} key ({@code long}) and {@link BlockPos#asLong()}
 * to avoid full-world scans, lock thrashing, tombstone starvation, and per-frame allocations.
 */
public final class BlockEntityTracker implements IMachineTracker {
    public static final int DEFAULT_MAX_UPDATES_PER_TICK = 128;
    public static final long DEFAULT_TICK_BUDGET_NANOS = 250_000L; // 0.25 ms
    private static final int COMPACT_TOMBSTONE_THRESHOLD = 64;
    private static final int MAX_TOMBSTONE_SKIPS_PER_TICK = 256;

    private final ModDetectionManager detectionManager;
    private final LODManager lodManager;
    private final AdaptiveUpdateManager adaptiveUpdateManager;

    private final Long2ObjectOpenHashMap<LongOpenHashSet> chunkIndex = new Long2ObjectOpenHashMap<>();
    private final Long2ObjectOpenHashMap<TrackedMachineState> byPos = new Long2ObjectOpenHashMap<>();
    private final LongArrayList roundRobinKeys = new LongArrayList();
    private final LongOpenHashSet roundRobinKeySet = new LongOpenHashSet();
    private final Object indexLock = new Object();
    private volatile int trackedCount;
    private int tombstoneCount;

    private volatile double cameraX;
    private volatile double cameraY;
    private volatile double cameraZ;
    private volatile long currentClientTick;

    private int maxUpdatesPerTick = DEFAULT_MAX_UPDATES_PER_TICK;
    private long maxTickBudgetNanos = DEFAULT_TICK_BUDGET_NANOS;
    private int roundRobinCursor = 0;

    // Reusable per-tick scratch buffers so processAmortizedTick locks twice instead of ~257x/tick.
    private long[] scratchKeys = new long[DEFAULT_MAX_UPDATES_PER_TICK];
    private TrackedMachineState[] scratchStates = new TrackedMachineState[DEFAULT_MAX_UPDATES_PER_TICK];
    private double[] scratchDistances = new double[DEFAULT_MAX_UPDATES_PER_TICK];
    private LodLevel[] scratchLods = new LodLevel[DEFAULT_MAX_UPDATES_PER_TICK];
    private int[] scratchIntervals = new int[DEFAULT_MAX_UPDATES_PER_TICK];
    private byte[] scratchAction = new byte[DEFAULT_MAX_UPDATES_PER_TICK]; // 0=skip, 1=update, 2=prune

    public BlockEntityTracker(
        ConfigManager configManager,
        ModDetectionManager detectionManager,
        LODManager lodManager,
        AdaptiveUpdateManager adaptiveUpdateManager
    ) {
        this(detectionManager, lodManager, adaptiveUpdateManager);
    }

    public BlockEntityTracker(
        ModDetectionManager detectionManager,
        LODManager lodManager,
        AdaptiveUpdateManager adaptiveUpdateManager
    ) {
        this.detectionManager = detectionManager;
        this.lodManager = lodManager;
        this.adaptiveUpdateManager = adaptiveUpdateManager;
    }

    public void setCameraPosition(double x, double y, double z) {
        this.cameraX = x;
        this.cameraY = y;
        this.cameraZ = z;
    }

    public void setTickBudget(int maxMachinesPerTick, long maxNanosPerTick) {
        int clamped = Math.max(1, maxMachinesPerTick);
        this.maxUpdatesPerTick = clamped;
        this.maxTickBudgetNanos = Math.max(1_000L, maxNanosPerTick);
        ensureScratchCapacity(clamped);
    }

    private void ensureScratchCapacity(int size) {
        if (scratchKeys.length < size) {
            scratchKeys = new long[size];
            scratchStates = new TrackedMachineState[size];
            scratchDistances = new double[size];
            scratchLods = new LodLevel[size];
            scratchIntervals = new int[size];
            scratchAction = new byte[size];
        }
    }

    @Override
    public VisualDecision evaluateBlockEntity(
        BlockEntity blockEntity,
        double cameraX,
        double cameraY,
        double cameraZ,
        boolean inFrustum
    ) {
        if (blockEntity == null) {
            return VisualDecision.FULL;
        }
        return evaluateBlockEntity(blockEntity, detectionManager.detect(blockEntity), cameraX, cameraY, cameraZ, inFrustum);
    }

    public VisualDecision evaluateBlockEntity(
        BlockEntity blockEntity,
        DetectionResult detection,
        double cameraX,
        double cameraY,
        double cameraZ,
        boolean inFrustum
    ) {
        if (blockEntity == null || detection == null) {
            return VisualDecision.FULL;
        }
        if (this.cameraX != cameraX) {
            this.cameraX = cameraX;
        }
        if (this.cameraY != cameraY) {
            this.cameraY = cameraY;
        }
        if (this.cameraZ != cameraZ) {
            this.cameraZ = cameraZ;
        }

        if (!detection.shouldTrack()) {
            return VisualDecision.FULL;
        }

        TechModAdapter adapter = detection.adapter();
        boolean hasActiveAnimation = (adapter != null && adapter.usesDynamicAnimationState())
            ? safeHasActiveAnimation(adapter, blockEntity)
            : detection.hasStaticAnimation();

        BlockPos pos = blockEntity.getBlockPos();
        return evaluateEntry(
            pos.asLong(),
            pos,
            detection,
            cameraX,
            cameraY,
            cameraZ,
            inFrustum,
            false,
            hasActiveAnimation
        );
    }

    /**
     * Evaluates and indexes a machine entry by coordinates and {@link DetectionResult}.
     * Exposed for both runtime callers (with occlusion state) and unit tests.
     */
    public VisualDecision evaluateEntry(
        long posLong,
        BlockPos pos,
        DetectionResult detection,
        double cameraX,
        double cameraY,
        double cameraZ,
        boolean inFrustum,
        boolean occluded,
        boolean hasActiveAnimation
    ) {
        if (detection == null || !detection.shouldTrack()) {
            return VisualDecision.FULL;
        }

        double dx = (pos.getX() + 0.5) - cameraX;
        double dy = (pos.getY() + 0.5) - cameraY;
        double dz = (pos.getZ() + 0.5) - cameraZ;
        double distanceSq = dx * dx + dy * dy + dz * dz;

        long tick = currentClientTick;
        TrackedMachineState existing = getTrackedStateOrNull(posLong);
        LodLevel previousLod = existing != null ? existing.lodLevel() : null;
        LodLevel newLod = lodManager.resolveLod(distanceSq, previousLod, detection.whitelisted(), detection.blacklisted());

        VisualDecision decision = adaptiveUpdateManager.evaluateVisualDecision(
            posLong,
            tick,
            newLod,
            inFrustum,
            occluded,
            detection.whitelisted(),
            hasActiveAnimation
        );

        int interval = decision.effectiveIntervalTicks();
        boolean effectiveOccluded = occluded
            || (!decision.shouldExtractAndSubmit()
                && inFrustum
                && newLod != LodLevel.SUSPENDED
                && existing != null
                && existing.occluded());

        // Avoid allocating a new TrackedMachineState every tick for steady-state LOD0 / interval-1 machines.
        long lastUpdate;
        if (existing != null && interval <= 1 && newLod == existing.lodLevel()) {
            lastUpdate = existing.lastVisualUpdateTick();
        } else if (decision.shouldExtractAndSubmit()) {
            lastUpdate = tick;
        } else {
            lastUpdate = existing != null ? existing.lastVisualUpdateTick() : tick;
        }

        if (existing != null
            && Double.compare(existing.distanceSq(), distanceSq) == 0
            && existing.lodLevel() == newLod
            && existing.updateIntervalTicks() == interval
            && existing.lastVisualUpdateTick() == lastUpdate
            && existing.visibleInFrustum() == inFrustum
            && existing.occluded() == effectiveOccluded
            && existing.whitelisted() == detection.whitelisted()
            && existing.blacklisted() == detection.blacklisted()
            && existing.category() == detection.category()
            && existing.blockEntityId().equals(detection.blockEntityId())) {
            return decision;
        }

        BlockPos immutablePos = existing != null ? existing.pos() : pos.immutable();
        TrackedMachineState updated = new TrackedMachineState(
            immutablePos,
            detection.blockEntityId(),
            detection.modId(),
            detection.category(),
            distanceSq,
            newLod,
            interval,
            lastUpdate,
            inFrustum,
            effectiveOccluded,
            detection.whitelisted(),
            detection.blacklisted()
        );

        putState(posLong, immutablePos, updated);
        return decision;
    }

    public void updateOcclusion(BlockPos pos, boolean occluded) {
        if (pos == null || trackedCount == 0) {
            return;
        }
        updateOcclusion(pos.asLong(), occluded);
    }

    public void updateOcclusion(long posLong, boolean occluded) {
        if (trackedCount == 0) {
            return;
        }
        synchronized (indexLock) {
            TrackedMachineState existing = byPos.get(posLong);
            if (existing != null && existing.occluded() != occluded) {
                byPos.put(posLong, existing.withVisualDecision(
                    existing.lodLevel(),
                    existing.updateIntervalTicks(),
                    existing.lastVisualUpdateTick(),
                    existing.visibleInFrustum(),
                    occluded
                ));
            }
        }
    }

    public @Nullable TrackedMachineState getTrackedStateOrNull(long posLong) {
        if (trackedCount == 0) {
            return null;
        }
        synchronized (indexLock) {
            return byPos.get(posLong);
        }
    }

    /**
     * Looks up a tracked machine at {@code (bx, by, bz)}, falling back to {@code (bx, by - 1, bz)}
     * under a single lock acquisition (used for chimney/exhaust particle throttling).
     */
    public @Nullable TrackedMachineState getTrackedStateOrBelow(int bx, int by, int bz, boolean checkBelow) {
        if (trackedCount == 0) {
            return null;
        }
        long posLong = BlockPos.asLong(bx, by, bz);
        long belowLong = checkBelow ? BlockPos.asLong(bx, by - 1, bz) : 0L;
        synchronized (indexLock) {
            TrackedMachineState state = byPos.get(posLong);
            if (state != null || !checkBelow) {
                return state;
            }
            return byPos.get(belowLong);
        }
    }

    @Override
    public Optional<TrackedMachineState> getTrackedState(BlockPos pos) {
        if (pos == null) {
            return Optional.empty();
        }
        return Optional.ofNullable(getTrackedStateOrNull(pos.asLong()));
    }

    @Override
    public Collection<TrackedMachineState> getAllTrackedStates() {
        if (trackedCount == 0) {
            return List.of();
        }
        synchronized (indexLock) {
            return byPos.isEmpty() ? List.of() : List.copyOf(byPos.values());
        }
    }

    /**
     * Zero-allocation snapshot of world-tracked LOD and culling counts written into {@code out}:
     * {@code [total, lod0, lod1, lod2, lod3, suspended, culled]}.
     */
    public void fillDistribution(int[] out) {
        if (out == null || out.length < 7) {
            return;
        }
        int total = 0;
        int l0 = 0;
        int l1 = 0;
        int l2 = 0;
        int l3 = 0;
        int susp = 0;
        int culled = 0;
        if (trackedCount > 0) {
            synchronized (indexLock) {
                for (TrackedMachineState state : byPos.values()) {
                    total++;
                    if (state.occluded() || !state.visibleInFrustum()) {
                        culled++;
                    }
                    switch (state.lodLevel()) {
                        case LOD0 -> l0++;
                        case LOD1 -> l1++;
                        case LOD2 -> l2++;
                        case LOD3 -> l3++;
                        case SUSPENDED -> susp++;
                    }
                }
            }
        }
        out[0] = total;
        out[1] = l0;
        out[2] = l1;
        out[3] = l2;
        out[4] = l3;
        out[5] = susp;
        out[6] = culled;
    }

    public Collection<TrackedMachineState> getTrackedInChunk(ChunkPos chunkPos) {
        if (chunkPos == null) {
            return List.of();
        }
        return getTrackedInChunk(chunkPos.x(), chunkPos.z());
    }

    public Collection<TrackedMachineState> getTrackedInChunk(int chunkX, int chunkZ) {
        if (trackedCount == 0) {
            return List.of();
        }
        long chunkKey = chunkKey(chunkX, chunkZ);
        synchronized (indexLock) {
            LongOpenHashSet bucket = chunkIndex.get(chunkKey);
            if (bucket == null || bucket.isEmpty()) {
                return List.of();
            }
            List<TrackedMachineState> result = new ArrayList<>(bucket.size());
            for (var it = bucket.longIterator(); it.hasNext(); ) {
                TrackedMachineState s = byPos.get(it.nextLong());
                if (s != null) {
                    result.add(s);
                }
            }
            return result;
        }
    }

    public void removeBlockEntity(BlockPos pos) {
        if (pos == null || trackedCount == 0) {
            return;
        }
        removeBlockEntity(pos.asLong());
    }

    public void removeBlockEntity(long posLong) {
        if (trackedCount == 0) {
            return;
        }
        synchronized (indexLock) {
            if (removeFromMapsLocked(posLong)) {
                tombstoneCount++;
                maybeCompactRoundRobinLocked();
            }
        }
    }

    public void removeChunk(int chunkX, int chunkZ) {
        if (trackedCount == 0) {
            return;
        }
        long chunkKey = chunkKey(chunkX, chunkZ);
        synchronized (indexLock) {
            LongOpenHashSet removed = chunkIndex.remove(chunkKey);
            if (removed != null) {
                for (var it = removed.longIterator(); it.hasNext(); ) {
                    if (byPos.remove(it.nextLong()) != null) {
                        tombstoneCount++;
                    }
                }
                trackedCount = byPos.size();
                maybeCompactRoundRobinLocked();
            }
        }
    }

    private boolean removeFromMapsLocked(long posLong) {
        if (byPos.remove(posLong) == null) {
            return false;
        }
        long chunkKey = chunkKey(BlockPos.getX(posLong) >> 4, BlockPos.getZ(posLong) >> 4);
        LongOpenHashSet bucket = chunkIndex.get(chunkKey);
        if (bucket != null) {
            bucket.remove(posLong);
            if (bucket.isEmpty()) {
                chunkIndex.remove(chunkKey);
            }
        }
        trackedCount = byPos.size();
        return true;
    }

    private void maybeCompactRoundRobinLocked() {
        int qSize = roundRobinKeys.size();
        if (qSize == 0) {
            tombstoneCount = 0;
            roundRobinCursor = 0;
            return;
        }
        if (byPos.isEmpty()) {
            roundRobinKeys.clear();
            roundRobinKeySet.clear();
            tombstoneCount = 0;
            roundRobinCursor = 0;
            return;
        }
        if (tombstoneCount >= COMPACT_TOMBSTONE_THRESHOLD && (tombstoneCount * 2) >= qSize) {
            int write = 0;
            for (int read = 0; read < qSize; read++) {
                long key = roundRobinKeys.getLong(read);
                if (byPos.containsKey(key)) {
                    roundRobinKeys.set(write++, key);
                } else {
                    roundRobinKeySet.remove(key);
                }
            }
            roundRobinKeys.size(write);
            if (roundRobinCursor >= write) {
                roundRobinCursor = 0;
            }
            tombstoneCount = 0;
        }
    }

    @Override
    public void onClientTick(long clientTick) {
        this.currentClientTick = clientTick;
        processAmortizedTick(clientTick);
    }

    /**
     * Incrementally refreshes distance and LOD for a bounded slice of tracked machines
     * within {@link #maxUpdatesPerTick} and {@link #maxTickBudgetNanos}.
     *
     * @return number of tracked machines updated in this slice.
     */
    public int processAmortizedTick(long clientTick) {
        return processAmortizedTick(clientTick, null, null);
    }

    /**
     * Incrementally refreshes distance and LOD for a bounded slice of tracked machines
     * within {@link #maxUpdatesPerTick} and {@link #maxTickBudgetNanos}, optionally pruning
     * stale/removed entries where {@code validityPredicate} returns {@code false}.
     *
     * @return number of tracked machines updated or pruned in this slice.
     */
    public int processAmortizedTick(
        long clientTick,
        @Nullable Predicate<TrackedMachineState> validityPredicate,
        @Nullable Consumer<BlockPos> onPruned
    ) {
        this.currentClientTick = clientTick;
        int limit = maxUpdatesPerTick;
        ensureScratchCapacity(limit);

        long[] keys = this.scratchKeys;
        TrackedMachineState[] states = this.scratchStates;
        double[] distances = this.scratchDistances;
        LodLevel[] lods = this.scratchLods;
        int[] intervals = this.scratchIntervals;
        byte[] actions = this.scratchAction;

        int batchCount = 0;
        synchronized (indexLock) {
            int maxScan = Math.min(limit, roundRobinKeys.size());
            int skips = 0;
            int liveVisited = 0;
            while (batchCount < limit && liveVisited < maxScan && !roundRobinKeys.isEmpty()) {
                if (roundRobinCursor >= roundRobinKeys.size()) {
                    roundRobinCursor = 0;
                }
                long posKey = roundRobinKeys.getLong(roundRobinCursor);
                TrackedMachineState state = byPos.get(posKey);
                if (state == null) {
                    int lastIdx = roundRobinKeys.size() - 1;
                    roundRobinKeys.set(roundRobinCursor, roundRobinKeys.getLong(lastIdx));
                    roundRobinKeys.removeLong(lastIdx);
                    roundRobinKeySet.remove(posKey);
                    if (tombstoneCount > 0) {
                        tombstoneCount--;
                    }
                    if (++skips >= MAX_TOMBSTONE_SKIPS_PER_TICK) {
                        break;
                    }
                    continue;
                }
                keys[batchCount] = posKey;
                states[batchCount] = state;
                actions[batchCount] = 0;
                batchCount++;
                liveVisited++;
                roundRobinCursor++;
            }
        }
        if (batchCount == 0) {
            return 0;
        }

        double camX = this.cameraX;
        double camY = this.cameraY;
        double camZ = this.cameraZ;
        long startNanos = System.nanoTime();
        int processed = 0;
        boolean hasMutations = false;

        try {
            for (int i = 0; i < batchCount; i++) {
                if (i > 0 && (System.nanoTime() - startNanos) >= maxTickBudgetNanos) {
                    break;
                }
                TrackedMachineState state = states[i];
                if (validityPredicate != null && !validityPredicate.test(state)) {
                    actions[i] = 2;
                    hasMutations = true;
                    processed++;
                    continue;
                }

                BlockPos pos = state.pos();
                double dx = (pos.getX() + 0.5) - camX;
                double dy = (pos.getY() + 0.5) - camY;
                double dz = (pos.getZ() + 0.5) - camZ;
                double distanceSq = dx * dx + dy * dy + dz * dz;

                LodLevel newLod = lodManager.resolveLod(
                    distanceSq,
                    state.lodLevel(),
                    state.whitelisted(),
                    state.blacklisted()
                );
                int interval = state.whitelisted()
                    ? 1
                    : adaptiveUpdateManager.getEffectiveIntervalTicks(newLod);

                if (Double.compare(state.distanceSq(), distanceSq) != 0
                    || state.lodLevel() != newLod
                    || state.updateIntervalTicks() != interval) {
                    distances[i] = distanceSq;
                    lods[i] = newLod;
                    intervals[i] = interval;
                    actions[i] = 1;
                    hasMutations = true;
                }
                processed++;
            }

            if (hasMutations) {
                synchronized (indexLock) {
                    for (int i = 0; i < processed; i++) {
                        byte action = actions[i];
                        if (action == 2) {
                            if (removeFromMapsLocked(keys[i])) {
                                tombstoneCount++;
                            } else {
                                actions[i] = 0;
                            }
                        } else if (action == 1) {
                            updateExistingStateLocked(keys[i], distances[i], lods[i], intervals[i]);
                        }
                    }
                    maybeCompactRoundRobinLocked();
                }
            }

            if (onPruned != null) {
                for (int i = 0; i < processed; i++) {
                    if (actions[i] == 2) {
                        onPruned.accept(states[i].pos());
                    }
                }
            }
        } finally {
            for (int i = 0; i < batchCount; i++) {
                states[i] = null;
                lods[i] = null;
            }
        }

        return processed;
    }

    @Override
    public void clear() {
        synchronized (indexLock) {
            chunkIndex.clear();
            byPos.clear();
            roundRobinKeys.clear();
            roundRobinKeySet.clear();
            roundRobinCursor = 0;
            tombstoneCount = 0;
            trackedCount = 0;
        }
    }

    int getRoundRobinQueueSize() {
        synchronized (indexLock) {
            return roundRobinKeys.size();
        }
    }

    public int getTrackedCount() {
        return trackedCount;
    }

    public int getChunkCount() {
        synchronized (indexLock) {
            return chunkIndex.size();
        }
    }

    private void putState(long posLong, BlockPos pos, TrackedMachineState state) {
        synchronized (indexLock) {
            boolean isNew = byPos.put(posLong, state) == null;
            if (isNew) {
                long chunkKey = chunkKey(pos.getX() >> 4, pos.getZ() >> 4);
                LongOpenHashSet bucket = chunkIndex.get(chunkKey);
                if (bucket == null) {
                    bucket = new LongOpenHashSet();
                    chunkIndex.put(chunkKey, bucket);
                }
                bucket.add(posLong);
                if (roundRobinKeySet.add(posLong)) {
                    roundRobinKeys.add(posLong);
                }
                trackedCount = byPos.size();
            }
        }
    }

    private void updateExistingStateLocked(long posLong, double distanceSq, LodLevel newLod, int interval) {
        TrackedMachineState current = byPos.get(posLong);
        if (current == null) {
            return;
        }
        if (Double.compare(current.distanceSq(), distanceSq) == 0
            && current.lodLevel() == newLod
            && current.updateIntervalTicks() == interval) {
            return;
        }
        byPos.put(posLong, new TrackedMachineState(
            current.pos(),
            current.blockEntityId(),
            current.modId(),
            current.category(),
            distanceSq,
            newLod,
            interval,
            current.lastVisualUpdateTick(),
            current.visibleInFrustum(),
            current.occluded(),
            current.whitelisted(),
            current.blacklisted()
        ));
    }

    private static long chunkKey(int chunkX, int chunkZ) {
        return ((long) chunkX & 0xFFFFFFFFL) | (((long) chunkZ & 0xFFFFFFFFL) << 32);
    }

    private static boolean safeHasActiveAnimation(TechModAdapter adapter, BlockEntity blockEntity) {
        try {
            return adapter.hasActiveVisualAnimation(blockEntity);
        } catch (Throwable ignored) {
            return true;
        }
    }
}
