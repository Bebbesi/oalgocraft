package com.techoptimizer.animation;

import com.techoptimizer.api.LodLevel;
import it.unimi.dsi.fastutil.longs.Long2ObjectMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import it.unimi.dsi.fastutil.objects.ObjectIterator;
import net.minecraft.core.BlockPos;

/**
 * Distance and LOD-aware animation throttling, smooth {@code partialTick} / phase interpolation,
 * and automatic resynchronization manager for rotating/moving tech machines
 * (Create kinetics, Mekanism machines, IE multiblocks, Thermal, and generic BlockEntities).
 * <p>
 * Strictly client-side visual; never modifies BlockEntity simulation or server tick state.
 */
public final class AnimationManager {
    private static final int DEFAULT_RESYNC_TICKS = 10;
    private static final long STALE_ENTRY_TICKS = 1200L;

    public static final class AnimationState {
        private LodLevel lastLod;
        private long lastSeenTick;
        private long lastUpdateTick;
        private float lastPartialTick;
        private float resyncStartPartialTick;
        private long resyncStartTick;
        private boolean resyncing;

        AnimationState(LodLevel initialLod, long tick, float partialTick) {
            this.lastLod = initialLod;
            this.lastSeenTick = tick;
            this.lastUpdateTick = tick;
            this.lastPartialTick = partialTick;
            this.resyncStartPartialTick = partialTick;
            this.resyncStartTick = tick;
            this.resyncing = false;
        }

        public LodLevel getLastLod() {
            return lastLod;
        }

        public boolean isResyncing() {
            return resyncing;
        }

        public float getLastPartialTick() {
            return lastPartialTick;
        }
    }

    private final Long2ObjectOpenHashMap<AnimationState> states = new Long2ObjectOpenHashMap<>();
    private final Long2ObjectOpenHashMap<LongOpenHashSet> chunkIndex = new Long2ObjectOpenHashMap<>();
    private final Object indexLock = new Object();
    private volatile int trackedCount;
    private final int resyncDurationTicks;
    private volatile long currentTick = 0L;
    private volatile int activeAnimationsThisFrame = 0;
    private volatile int suspendedAnimationsThisFrame = 0;

    public AnimationManager() {
        this(DEFAULT_RESYNC_TICKS);
    }

    public AnimationManager(int resyncDurationTicks) {
        this.resyncDurationTicks = Math.max(1, resyncDurationTicks);
    }

    public void onClientTick(long tick) {
        this.currentTick = tick;
        if ((tick & 0x3F) == 0L && trackedCount > 0) {
            pruneStaleEntries(tick);
        }
    }

    public void resetFrameCounters() {
        this.activeAnimationsThisFrame = 0;
        this.suspendedAnimationsThisFrame = 0;
    }

    public void clear() {
        synchronized (indexLock) {
            states.clear();
            chunkIndex.clear();
            trackedCount = 0;
        }
        resetFrameCounters();
    }

    public void invalidate(BlockPos pos) {
        if (pos != null) {
            invalidate(pos.asLong());
        }
    }

    public void invalidate(long posLong) {
        if (trackedCount == 0) {
            return;
        }
        synchronized (indexLock) {
            if (states.remove(posLong) == null) {
                return;
            }
            removeFromChunkIndexLocked(posLong);
            trackedCount = states.size();
        }
    }

    public void removeChunk(int chunkX, int chunkZ) {
        if (trackedCount == 0) {
            return;
        }
        long cKey = chunkKey(chunkX, chunkZ);
        synchronized (indexLock) {
            LongOpenHashSet bucket = chunkIndex.remove(cKey);
            if (bucket != null) {
                for (var it = bucket.longIterator(); it.hasNext(); ) {
                    states.remove(it.nextLong());
                }
                trackedCount = states.size();
            }
        }
    }

    public boolean hasState(long posLong) {
        if (trackedCount == 0) {
            return false;
        }
        synchronized (indexLock) {
            return states.containsKey(posLong);
        }
    }

    /**
     * Determines whether a machine at {@code pos} with {@code lod} should advance its animation
     * on the current tick.
     */
    public boolean shouldAnimate(BlockPos pos, LodLevel lod, long tick) {
        if (lod == LodLevel.LOD0) {
            activeAnimationsThisFrame++;
            return true;
        }
        if (lod == LodLevel.LOD1) {
            int interval = Math.max(1, lod.getDefaultIntervalTicks());
            long phaseOffset = Math.floorMod(pos.asLong(), interval);
            boolean active = ((tick + phaseOffset) % interval) == 0L;
            if (active) {
                activeAnimationsThisFrame++;
            } else {
                suspendedAnimationsThisFrame++;
            }
            return active;
        }
        suspendedAnimationsThisFrame++;
        return false;
    }

    /**
     * Convenience overload using the manager's latest client tick.
     */
    public boolean shouldAnimate(BlockPos pos, LodLevel lod) {
        return shouldAnimate(pos, lod, this.currentTick);
    }

    /**
     * Computes a smooth, interpolated {@code partialTick} in {@code [0, 1]} for rendering a BlockEntity.
     * <p>
     * - At {@link LodLevel#LOD0}, returns {@code rawPartialTick} once synced.
     * - When approaching from a throttled/suspended tier ({@link LodLevel#LOD2}, {@link LodLevel#LOD3},
     *   {@link LodLevel#SUSPENDED}) into {@link LodLevel#LOD0} or {@link LodLevel#LOD1}, smoothly blends
     *   over {@code resyncDurationTicks} using smoothstep interpolation to avoid visual snapping.
     * - At {@link LodLevel#LOD1}, interpolates across the 2-tick throttle window.
     * - At {@link LodLevel#LOD2}/{@link LodLevel#LOD3}/{@link LodLevel#SUSPENDED}, holds the last visual
     *   partialTick steady.
     */
    public float getInterpolatedPartialTick(BlockPos pos, LodLevel lod, long tick, float rawPartialTick) {
        return getInterpolatedPartialTick(pos.asLong(), lod, tick, rawPartialTick);
    }

    public float getInterpolatedPartialTick(long key, LodLevel lod, long tick, float rawPartialTick) {
        float clampedRaw = clamp01(rawPartialTick);
        synchronized (indexLock) {
            AnimationState state = states.get(key);
            if (state == null) {
                float initialPartial = lod.shouldRenderAnimations() ? clampedRaw : 0.0f;
                state = new AnimationState(lod, tick, initialPartial);
                states.put(key, state);
                long cKey = chunkKey(BlockPos.getX(key) >> 4, BlockPos.getZ(key) >> 4);
                LongOpenHashSet bucket = chunkIndex.get(cKey);
                if (bucket == null) {
                    bucket = new LongOpenHashSet();
                    chunkIndex.put(cKey, bucket);
                }
                bucket.add(key);
                trackedCount = states.size();
                return initialPartial;
            }

            state.lastSeenTick = tick;
            LodLevel prevLod = state.lastLod;

            // Detect transition from a non-animated/throttled tier to an animated tier -> start smooth resync.
            if (!prevLod.shouldRenderAnimations() && lod.shouldRenderAnimations()) {
                state.resyncing = true;
                state.resyncStartTick = tick;
                state.resyncStartPartialTick = state.lastPartialTick;
            } else if (prevLod == LodLevel.LOD1 && lod == LodLevel.LOD0) {
                state.resyncing = true;
                state.resyncStartTick = tick;
                state.resyncStartPartialTick = state.lastPartialTick;
            }
            state.lastLod = lod;

            float result;
            if (lod == LodLevel.LOD0) {
                result = applyResync(state, tick, clampedRaw);
                state.lastUpdateTick = tick;
            } else if (lod == LodLevel.LOD1) {
                int interval = Math.max(2, lod.getDefaultIntervalTicks());
                long elapsed = Math.max(0L, tick - state.lastUpdateTick);
                if (elapsed >= interval) {
                    state.lastUpdateTick = tick;
                    elapsed = 0L;
                }
                float windowProgress = clamp01(((float) elapsed + clampedRaw) / (float) interval);
                result = applyResync(state, tick, windowProgress);
            } else {
                // LOD2, LOD3, SUSPENDED: freeze at last partialTick to eliminate jitter.
                state.resyncing = false;
                result = state.lastPartialTick;
            }

            state.lastPartialTick = result;
            return result;
        }
    }

    /**
     * Computes a continuous interpolated animation phase in {@code [0, 1)} for machines with
     * periodic cycles (e.g. gears, shafts, belts) at the given speed (cycles per tick).
     */
    public float getInterpolatedPhase(BlockPos pos, LodLevel lod, long tick, float rawPartialTick, float cyclesPerTick) {
        if (!Float.isFinite(cyclesPerTick)) {
            return 0.0f;
        }
        float effectivePartial = getInterpolatedPartialTick(pos, lod, tick, rawPartialTick);
        double totalTicks = (double) tick + (double) effectivePartial;
        double phase = (totalTicks * cyclesPerTick) % 1.0;
        if (phase < 0.0) {
            phase += 1.0;
        }
        float result = (float) phase;
        if (!Float.isFinite(result) || result < 0.0f || result >= 1.0f) {
            return 0.0f;
        }
        return result;
    }

    private float applyResync(AnimationState state, long tick, float targetPartialTick) {
        if (!state.resyncing) {
            return targetPartialTick;
        }
        long elapsed = Math.max(0L, tick - state.resyncStartTick);
        if (elapsed >= resyncDurationTicks) {
            state.resyncing = false;
            return targetPartialTick;
        }
        float t = (float) elapsed / (float) resyncDurationTicks;
        float smooth = t * t * (3.0f - 2.0f * t);
        return lerp(state.resyncStartPartialTick, targetPartialTick, smooth);
    }

    private void pruneStaleEntries(long tick) {
        synchronized (indexLock) {
            ObjectIterator<Long2ObjectMap.Entry<AnimationState>> it = states.long2ObjectEntrySet().fastIterator();
            while (it.hasNext()) {
                Long2ObjectMap.Entry<AnimationState> entry = it.next();
                if ((tick - entry.getValue().lastSeenTick) > STALE_ENTRY_TICKS) {
                    long key = entry.getLongKey();
                    it.remove();
                    removeFromChunkIndexLocked(key);
                }
            }
            trackedCount = states.size();
        }
    }

    private void removeFromChunkIndexLocked(long posLong) {
        long cKey = chunkKey(BlockPos.getX(posLong) >> 4, BlockPos.getZ(posLong) >> 4);
        LongOpenHashSet bucket = chunkIndex.get(cKey);
        if (bucket != null) {
            bucket.remove(posLong);
            if (bucket.isEmpty()) {
                chunkIndex.remove(cKey);
            }
        }
    }

    private static long chunkKey(int chunkX, int chunkZ) {
        return ((long) chunkX & 0xFFFFFFFFL) | (((long) chunkZ & 0xFFFFFFFFL) << 32);
    }

    public AnimationState getState(BlockPos pos) {
        if (pos == null || trackedCount == 0) {
            return null;
        }
        synchronized (indexLock) {
            return states.get(pos.asLong());
        }
    }

    public int getTrackedAnimationCount() {
        return trackedCount;
    }

    public int getActiveAnimationsThisFrame() {
        return activeAnimationsThisFrame;
    }

    public int getSuspendedAnimationsThisFrame() {
        return suspendedAnimationsThisFrame;
    }

    private static float lerp(float a, float b, float t) {
        return a + (b - a) * t;
    }

    private static float clamp01(float value) {
        if (Float.isNaN(value) || value < 0.0f) return 0.0f;
        if (value > 1.0f) return 1.0f;
        return value;
    }
}
