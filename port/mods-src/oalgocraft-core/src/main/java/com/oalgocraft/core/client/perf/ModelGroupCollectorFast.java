package com.oalgocraft.core.client.perf;

import it.unimi.dsi.fastutil.Hash;
import it.unimi.dsi.fastutil.objects.Object2IntMap;
import it.unimi.dsi.fastutil.objects.Object2IntOpenCustomHashMap;
import it.unimi.dsi.fastutil.objects.Object2ObjectOpenHashMap;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.ForkJoinTask;
import java.util.concurrent.RecursiveAction;
import net.minecraft.client.color.block.BlockColors;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.resources.model.BlockStateModelLoader;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.RenderShape;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;

/**
 * High-throughput implementation of {@code ModelGroupCollector.build(...)} across 2M+ block states.
 *
 * <ol>
 *   <li>Caches per-{@link Block} metadata ({@code coloringProperties} + whether the block class
 *       inherits {@link BlockBehaviour#getRenderShape} unmodified) with a 1-entry hot local cache,
 *       skipping ~2.1M virtual {@code state.getRenderShape()} calls for unmodified blocks.</li>
 *   <li>For large packs ({@code >= 16,384} states on multi-core CPUs), evaluates
 *       {@code visualEqualityGroup(state)} in parallel chunks across {@code ForkJoinPool},
 *       routes equal keys deterministically to disjoint hash shards (lock-free), and assigns
 *       multi-state group IDs in one exact-sized pass into an identity-hashed
 *       {@link Object2IntOpenCustomHashMap}.</li>
 *   <li>For small packs or single-core CPUs, uses a compact single-threaded fast path with a flat
 *       {@link Object2ObjectOpenHashMap} and zero-overhead multi-group tracking.</li>
 * </ol>
 */
public final class ModelGroupCollectorFast {
    private static final Property<?>[] EMPTY_PROPS = new Property<?>[0];
    private static final Object INVISIBLE_SENTINEL = new Object();
    static final int PARALLEL_MIN_STATES = 16_384;
    private static final int MAX_SHARDS = 32;
    private static final int MIN_SHARDS = 4;

    static final Hash.Strategy<BlockState> BLOCK_STATE_IDENTITY = new Hash.Strategy<>() {
        @Override
        public int hashCode(BlockState o) {
            return System.identityHashCode(o);
        }

        @Override
        public boolean equals(BlockState a, BlockState b) {
            return a == b;
        }
    };

    private ModelGroupCollectorFast() {}

    public static Object2IntMap<BlockState> build(
            BlockColors blockColors, BlockStateModelLoader.LoadedModels loadedModels) {
        Map<BlockState, BlockStateModel.UnbakedRoot> models = loadedModels.models();
        int totalStates = models.size();
        int cores = Runtime.getRuntime().availableProcessors();
        if (totalStates >= PARALLEL_MIN_STATES && cores > 1) {
            return buildParallel(blockColors, models, totalStates, cores);
        }
        return buildSequential(blockColors, models, totalStates);
    }

    static Object2IntMap<BlockState> buildSequential(
            BlockColors blockColors,
            Map<BlockState, BlockStateModel.UnbakedRoot> models,
            int totalStates) {
        Map<Block, BlockMeta> blockMetaCache = new IdentityHashMap<>(2048);
        Map<Class<?>, Boolean> classRenderShapeCache = new IdentityHashMap<>(1024);
        Object2ObjectOpenHashMap<Object, Object> groups =
                new Object2ObjectOpenHashMap<>(Math.max(16, totalStates >>> 2), 0.75f);
        List<List<BlockState>> multiGroups = new ArrayList<>(Math.max(16, totalStates >>> 4));
        List<BlockState> invisibleStates = new ArrayList<>(64);
        int multiGroupStateCount = 0;

        Block lastBlock = null;
        BlockMeta lastMeta = null;

        for (Map.Entry<BlockState, BlockStateModel.UnbakedRoot> entry : models.entrySet()) {
            BlockState state = entry.getKey();
            Block block = state.getBlock();
            BlockMeta meta;
            if (block == lastBlock) {
                meta = lastMeta;
            } else {
                meta = getOrComputeBlockMeta(block, blockColors, blockMetaCache, classRenderShapeCache);
                lastBlock = block;
                lastMeta = meta;
            }

            if (!meta.alwaysModelRenderShape && state.getRenderShape() != RenderShape.MODEL) {
                invisibleStates.add(state);
                continue;
            }

            Object eqGroup = entry.getValue().visualEqualityGroup(state);
            Object key = buildKey(state, eqGroup, meta.coloringProps);

            Object existing = groups.putIfAbsent(key, state);
            if (existing != null) {
                if (existing instanceof BlockState first) {
                    if (first != state) {
                        List<BlockState> list = new ArrayList<>(4);
                        list.add(first);
                        list.add(state);
                        groups.put(key, list);
                        multiGroups.add(list);
                        multiGroupStateCount += 2;
                    }
                } else {
                    @SuppressWarnings("unchecked")
                    List<BlockState> list = (List<BlockState>) existing;
                    list.add(state);
                    multiGroupStateCount++;
                }
            }
        }

        int finalSize = Math.max(16, multiGroupStateCount + invisibleStates.size());
        Object2IntOpenCustomHashMap<BlockState> result =
                new Object2IntOpenCustomHashMap<>(finalSize, 0.75f, BLOCK_STATE_IDENTITY);
        result.defaultReturnValue(-1);

        for (int i = 0, n = invisibleStates.size(); i < n; i++) {
            result.put(invisibleStates.get(i), 0);
        }

        int nextGroupId = 1;
        for (int g = 0, ng = multiGroups.size(); g < ng; g++) {
            List<BlockState> list = multiGroups.get(g);
            int groupId = nextGroupId++;
            for (int i = 0, n = list.size(); i < n; i++) {
                result.put(list.get(i), groupId);
            }
        }
        return result;
    }

    static Object2IntMap<BlockState> buildParallel(
            BlockColors blockColors,
            Map<BlockState, BlockStateModel.UnbakedRoot> models,
            int totalStates,
            int cores) {
        // Phase 1: Snapshot entries & pre-resolve per-Block metadata once on the caller thread
        // so workers never touch BlockColors or reflection caches concurrently.
        BlockState[] states = new BlockState[totalStates];
        BlockStateModel.UnbakedRoot[] roots = new BlockStateModel.UnbakedRoot[totalStates];
        BlockMeta[] metas = new BlockMeta[totalStates];

        Map<Block, BlockMeta> blockMetaCache = new IdentityHashMap<>(2048);
        Map<Class<?>, Boolean> classRenderShapeCache = new IdentityHashMap<>(1024);
        Block lastBlock = null;
        BlockMeta lastMeta = null;

        int count = 0;
        for (Map.Entry<BlockState, BlockStateModel.UnbakedRoot> entry : models.entrySet()) {
            BlockState state = entry.getKey();
            Block block = state.getBlock();
            BlockMeta meta;
            if (block == lastBlock) {
                meta = lastMeta;
            } else {
                meta = getOrComputeBlockMeta(block, blockColors, blockMetaCache, classRenderShapeCache);
                lastBlock = block;
                lastMeta = meta;
            }
            if (count >= states.length) {
                int nextCap = states.length + Math.max(64, states.length >>> 2);
                states = Arrays.copyOf(states, nextCap);
                roots = Arrays.copyOf(roots, nextCap);
                metas = Arrays.copyOf(metas, nextCap);
            }
            states[count] = state;
            roots[count] = entry.getValue();
            metas[count] = meta;
            count++;
        }

        if (count == 0) {
            Object2IntOpenCustomHashMap<BlockState> empty =
                    new Object2IntOpenCustomHashMap<>(16, 0.75f, BLOCK_STATE_IDENTITY);
            empty.defaultReturnValue(-1);
            return empty;
        }

        int numWorkers = Math.max(2, Math.min(cores, 16));
        int shardCount = computeShardCount(numWorkers);
        int shardMask = shardCount - 1;

        // Phase 2: Parallel key computation + render-shape filtering.
        // Keys are evaluated lock-free into a flat Object[]; INVISIBLE_SENTINEL marks non-MODEL
        // (group 0) states so even a mod returning null from visualEqualityGroup(state) is preserved.
        final BlockState[] fStates = states;
        final BlockStateModel.UnbakedRoot[] fRoots = roots;
        final BlockMeta[] fMetas = metas;
        final Object[] keys = new Object[count];
        final int[] hashes = new int[count];
        final int[][] workerShardCounts = new int[numWorkers][shardCount];
        final int[] workerInvisibleCounts = new int[numWorkers];

        int chunkSize = (count + numWorkers - 1) / numWorkers;
        List<RecursiveAction> keyTasks = new ArrayList<>(numWorkers);
        for (int w = 0; w < numWorkers; w++) {
            final int workerIdx = w;
            final int from = w * chunkSize;
            if (from >= count) {
                break;
            }
            final int to = Math.min(count, from + chunkSize);
            keyTasks.add(new RecursiveAction() {
                @Override
                protected void compute() {
                    int[] localShardCounts = workerShardCounts[workerIdx];
                    int localInvisible = 0;
                    for (int i = from; i < to; i++) {
                        BlockState state = fStates[i];
                        BlockMeta meta = fMetas[i];
                        if (!meta.alwaysModelRenderShape && state.getRenderShape() != RenderShape.MODEL) {
                            keys[i] = INVISIBLE_SENTINEL;
                            localInvisible++;
                            continue;
                        }
                        Object eqGroup = fRoots[i].visualEqualityGroup(state);
                        Object key = buildKey(state, eqGroup, meta.coloringProps);
                        keys[i] = key;
                        int h = mixHash(Objects.hashCode(key));
                        hashes[i] = h;
                        localShardCounts[h & shardMask]++;
                    }
                    workerInvisibleCounts[workerIdx] = localInvisible;
                }
            });
        }
        ForkJoinTask.invokeAll(keyTasks);

        // Release references to roots & metas early so GC can reclaim them before grouping.
        Arrays.fill(roots, 0, count, null);
        Arrays.fill(metas, 0, count, null);

        // Compute prefix offsets per shard for lock-free scatter into shard index buckets.
        int[] shardTotals = new int[shardCount];
        int[][] workerShardOffsets = new int[numWorkers][shardCount];
        int totalInvisible = 0;
        for (int w = 0; w < keyTasks.size(); w++) {
            totalInvisible += workerInvisibleCounts[w];
            for (int s = 0; s < shardCount; s++) {
                workerShardOffsets[w][s] = shardTotals[s];
                shardTotals[s] += workerShardCounts[w][s];
            }
        }

        int[][] shardIndices = new int[shardCount][];
        for (int s = 0; s < shardCount; s++) {
            shardIndices[s] = new int[shardTotals[s]];
        }
        int[] invisibleIndices = new int[totalInvisible];
        int[] workerInvisibleOffsets = new int[numWorkers];
        int invOff = 0;
        for (int w = 0; w < keyTasks.size(); w++) {
            workerInvisibleOffsets[w] = invOff;
            invOff += workerInvisibleCounts[w];
        }

        // Scatter indices into disjoint per-shard slices in parallel (disjoint array ranges -> lock-free).
        List<RecursiveAction> scatterTasks = new ArrayList<>(keyTasks.size());
        for (int w = 0; w < keyTasks.size(); w++) {
            final int workerIdx = w;
            final int from = w * chunkSize;
            final int to = Math.min(count, from + chunkSize);
            scatterTasks.add(new RecursiveAction() {
                @Override
                protected void compute() {
                    int[] offsets = workerShardOffsets[workerIdx];
                    int invCursor = workerInvisibleOffsets[workerIdx];
                    for (int i = from; i < to; i++) {
                        if (keys[i] == INVISIBLE_SENTINEL) {
                            invisibleIndices[invCursor++] = i;
                        } else {
                            int s = hashes[i] & shardMask;
                            shardIndices[s][offsets[s]++] = i;
                        }
                    }
                }
            });
        }
        ForkJoinTask.invokeAll(scatterTasks);

        // Phase 3: Group each hash shard in parallel. Equal keys deterministically share a shard,
        // so cross-block visual equality groups are 100% preserved with zero locks.
        @SuppressWarnings("unchecked")
        List<List<BlockState>>[] shardMultiGroups = new List[shardCount];
        int[] shardMultiStateCounts = new int[shardCount];
        List<RecursiveAction> groupTasks = new ArrayList<>(shardCount);
        for (int s = 0; s < shardCount; s++) {
            final int shardIdx = s;
            final int[] indices = shardIndices[s];
            if (indices.length == 0) {
                continue;
            }
            groupTasks.add(new RecursiveAction() {
                @Override
                protected void compute() {
                    int len = indices.length;
                    Object2ObjectOpenHashMap<Object, Object> localGroups =
                            new Object2ObjectOpenHashMap<>(Math.max(16, len >>> 1), 0.75f);
                    List<List<BlockState>> localMulti = new ArrayList<>(Math.max(16, len >>> 3));
                    int localMultiStates = 0;
                    for (int j = 0; j < len; j++) {
                        int idx = indices[j];
                        Object key = keys[idx];
                        BlockState state = fStates[idx];
                        Object existing = localGroups.putIfAbsent(key, state);
                        if (existing != null) {
                            if (existing instanceof BlockState first) {
                                if (first != state) {
                                    List<BlockState> list = new ArrayList<>(4);
                                    list.add(first);
                                    list.add(state);
                                    localGroups.put(key, list);
                                    localMulti.add(list);
                                    localMultiStates += 2;
                                }
                            } else {
                                @SuppressWarnings("unchecked")
                                List<BlockState> list = (List<BlockState>) existing;
                                list.add(state);
                                localMultiStates++;
                            }
                        }
                    }
                    shardMultiGroups[shardIdx] = localMulti;
                    shardMultiStateCounts[shardIdx] = localMultiStates;
                }
            });
        }
        ForkJoinTask.invokeAll(groupTasks);

        // Phase 4: Populate exact-sized result map (only multi-state groups + invisible states).
        int totalMultiStates = 0;
        for (int s = 0; s < shardCount; s++) {
            totalMultiStates += shardMultiStateCounts[s];
        }
        int finalSize = Math.max(16, totalMultiStates + totalInvisible);
        Object2IntOpenCustomHashMap<BlockState> result =
                new Object2IntOpenCustomHashMap<>(finalSize, 0.75f, BLOCK_STATE_IDENTITY);
        result.defaultReturnValue(-1);

        for (int i = 0; i < totalInvisible; i++) {
            result.put(fStates[invisibleIndices[i]], 0);
        }

        int nextGroupId = 1;
        for (int s = 0; s < shardCount; s++) {
            List<List<BlockState>> localMulti = shardMultiGroups[s];
            if (localMulti == null) {
                continue;
            }
            for (int g = 0, ng = localMulti.size(); g < ng; g++) {
                List<BlockState> list = localMulti.get(g);
                int groupId = nextGroupId++;
                for (int i = 0, n = list.size(); i < n; i++) {
                    result.put(list.get(i), groupId);
                }
            }
        }
        return result;
    }

    static int computeShardCount(int workers) {
        int target = Math.max(MIN_SHARDS, Math.min(MAX_SHARDS, workers * 2));
        int pow2 = Integer.highestOneBit(target);
        if (pow2 < target) {
            pow2 <<= 1;
        }
        return Math.min(MAX_SHARDS, Math.max(MIN_SHARDS, pow2));
    }

    static int mixHash(int h) {
        h ^= (h >>> 16);
        h *= 0x85ebca6b;
        h ^= (h >>> 13);
        h *= 0xc2b2ae35;
        h ^= (h >>> 16);
        return h;
    }

    private static Object buildKey(BlockState state, Object eqGroup, Property<?>[] props) {
        if (props.length == 0) {
            return eqGroup;
        }
        if (props.length == 1) {
            return new SingleColoredGroupKey(eqGroup, state.getValue(props[0]));
        }
        Object[] colorVals = new Object[props.length];
        for (int i = 0; i < props.length; i++) {
            colorVals[i] = state.getValue(props[i]);
        }
        return new ColoredGroupKey(eqGroup, colorVals);
    }

    private static BlockMeta getOrComputeBlockMeta(
            Block block,
            BlockColors blockColors,
            Map<Block, BlockMeta> blockMetaCache,
            Map<Class<?>, Boolean> classRenderShapeCache) {
        BlockMeta meta = blockMetaCache.get(block);
        if (meta != null) {
            return meta;
        }
        var propSet = blockColors.getColoringProperties(block);
        Property<?>[] props = propSet.isEmpty() ? EMPTY_PROPS : propSet.toArray(Property<?>[]::new);
        boolean alwaysModel = isUnmodifiedModelRenderShape(block.getClass(), classRenderShapeCache);
        meta = new BlockMeta(props, alwaysModel);
        blockMetaCache.put(block, meta);
        return meta;
    }

    static boolean isUnmodifiedModelRenderShape(Class<?> blockClass, Map<Class<?>, Boolean> cache) {
        Boolean cached = cache.get(blockClass);
        if (cached != null) {
            return cached;
        }
        boolean unmodified = true;
        for (Class<?> c = blockClass; c != null && c != BlockBehaviour.class && c != Object.class; c = c.getSuperclass()) {
            try {
                c.getDeclaredMethod("getRenderShape", BlockState.class);
                unmodified = false;
                break;
            } catch (NoSuchMethodException ignored) {
                // Not overridden at this level; continue up hierarchy.
            } catch (SecurityException ignored) {
                unmodified = false;
                break;
            }
        }
        cache.put(blockClass, unmodified);
        return unmodified;
    }

    private record BlockMeta(Property<?>[] coloringProps, boolean alwaysModelRenderShape) {}

    private static final class SingleColoredGroupKey {
        private final Object equalityGroup;
        private final Object colorValue;
        private final int hash;

        SingleColoredGroupKey(Object equalityGroup, Object colorValue) {
            this.equalityGroup = equalityGroup;
            this.colorValue = colorValue;
            this.hash = 31 * Objects.hashCode(equalityGroup) + Objects.hashCode(colorValue);
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof SingleColoredGroupKey other)) return false;
            return hash == other.hash
                    && Objects.equals(equalityGroup, other.equalityGroup)
                    && Objects.equals(colorValue, other.colorValue);
        }
    }

    private static final class ColoredGroupKey {
        private final Object equalityGroup;
        private final Object[] colorValues;
        private final int hash;

        ColoredGroupKey(Object equalityGroup, Object[] colorValues) {
            this.equalityGroup = equalityGroup;
            this.colorValues = colorValues;
            this.hash = 31 * Objects.hashCode(equalityGroup) + Arrays.hashCode(colorValues);
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof ColoredGroupKey other)) return false;
            return hash == other.hash
                    && Objects.equals(equalityGroup, other.equalityGroup)
                    && Arrays.equals(colorValues, other.colorValues);
        }
    }
}
