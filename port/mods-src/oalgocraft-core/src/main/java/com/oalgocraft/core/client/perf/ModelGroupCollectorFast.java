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
 *   <li>Uses a flat {@link Object2ObjectOpenHashMap} with single-probe {@code putIfAbsent} instead
 *       of {@code HashMap} double-probe ({@code get} + {@code put}) and node allocations.</li>
 *   <li>Tracks multi-state groups in a compact {@link ArrayList} so the group-ID assignment pass
 *       skips scanning hundreds of thousands of singleton groups.</li>
 *   <li>Uses an identity-hashed {@link Object2IntOpenCustomHashMap} ({@code System.identityHashCode}
 *       + {@code ==}) for {@link BlockState} keys, eliminating virtual {@code hashCode}/{@code equals}
 *       probes across millions of insertions.</li>
 * </ol>
 */
public final class ModelGroupCollectorFast {
    private static final Property<?>[] EMPTY_PROPS = new Property<?>[0];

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
        Map<Block, BlockMeta> blockMetaCache = new IdentityHashMap<>(2048);
        Map<Class<?>, Boolean> classRenderShapeCache = new IdentityHashMap<>(1024);
        Object2ObjectOpenHashMap<Object, Object> groups =
                new Object2ObjectOpenHashMap<>(Math.max(16, totalStates >>> 2), 0.75f);
        List<List<BlockState>> multiGroups = new ArrayList<>(Math.max(16, totalStates >>> 4));
        Object2IntOpenCustomHashMap<BlockState> result =
                new Object2IntOpenCustomHashMap<>(Math.max(16, totalStates >>> 1), 0.5f, BLOCK_STATE_IDENTITY);
        result.defaultReturnValue(-1);

        Block lastBlock = null;
        BlockMeta lastMeta = null;

        for (Map.Entry<BlockState, BlockStateModel.UnbakedRoot> entry : models.entrySet()) {
            BlockState state = entry.getKey();
            Block block = state.getBlock();
            BlockMeta meta;
            if (block == lastBlock) {
                meta = lastMeta;
            } else {
                meta = blockMetaCache.get(block);
                if (meta == null) {
                    var propSet = blockColors.getColoringProperties(block);
                    Property<?>[] props = propSet.isEmpty() ? EMPTY_PROPS : propSet.toArray(Property<?>[]::new);
                    boolean alwaysModel = isUnmodifiedModelRenderShape(block.getClass(), classRenderShapeCache);
                    meta = new BlockMeta(props, alwaysModel);
                    blockMetaCache.put(block, meta);
                }
                lastBlock = block;
                lastMeta = meta;
            }

            if (!meta.alwaysModelRenderShape && state.getRenderShape() != RenderShape.MODEL) {
                result.put(state, 0);
                continue;
            }

            Object eqGroup = entry.getValue().visualEqualityGroup(state);
            Property<?>[] props = meta.coloringProps;
            Object key;
            if (props.length == 0) {
                key = eqGroup;
            } else {
                Object[] colorVals = new Object[props.length];
                for (int i = 0; i < props.length; i++) {
                    colorVals[i] = state.getValue(props[i]);
                }
                key = new ColoredGroupKey(eqGroup, colorVals);
            }

            Object existing = groups.putIfAbsent(key, state);
            if (existing != null) {
                if (existing instanceof BlockState first) {
                    if (first != state) {
                        List<BlockState> list = new ArrayList<>(4);
                        list.add(first);
                        list.add(state);
                        groups.put(key, list);
                        multiGroups.add(list);
                    }
                } else {
                    @SuppressWarnings("unchecked")
                    List<BlockState> list = (List<BlockState>) existing;
                    list.add(state);
                }
            }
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
