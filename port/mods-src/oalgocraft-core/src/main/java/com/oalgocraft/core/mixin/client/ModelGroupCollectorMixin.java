package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.perf.OalgoPerfFlags;
import it.unimi.dsi.fastutil.objects.Object2IntMap;
import it.unimi.dsi.fastutil.objects.Object2IntOpenHashMap;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.client.color.block.BlockColors;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.resources.model.BlockStateModelLoader;
import net.minecraft.client.resources.model.ModelGroupCollector;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.RenderShape;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Optimizes {@link ModelGroupCollector#build(BlockColors, BlockStateModelLoader.LoadedModels)}
 * across 2.12M block states:
 *
 * <ol>
 *   <li>Handles non-{@link RenderShape#MODEL} states upfront (writing group {@code 0}) without
 *       computing equality keys or inserting into grouping maps.</li>
 *   <li>Avoids allocating {@code new Object[0]} + {@code GroupKey} records for the ~99.8% of blocks
 *       with empty {@code coloringProperties} by using {@code visualEqualityGroup} directly as the
 *       map key.</li>
 *   <li>Stores singleton groups directly as {@link BlockState} in {@code Map<Object, Object>},
 *       only allocating a {@link List} when a second state collides on the same key (eliminating
 *       hundreds of thousands of {@code IdentityHashMap} allocations).</li>
 *   <li>Pre-sizes {@link Object2IntOpenHashMap} to prevent 18+ repeated rehashes.</li>
 * </ol>
 */
@Mixin(ModelGroupCollector.class)
public abstract class ModelGroupCollectorMixin {
    @Unique
    private static final Property<?>[] OALGOCRAFT$EMPTY_PROPS = new Property<?>[0];

    @Inject(method = "build", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$fastBuildModelGroups(
            BlockColors blockColors,
            BlockStateModelLoader.LoadedModels loadedModels,
            CallbackInfoReturnable<Object2IntMap<BlockState>> cir) {
        if (!OalgoPerfFlags.FAST_MODEL_GROUP_COLLECTOR) {
            return;
        }
        Map<BlockState, BlockStateModel.UnbakedRoot> models = loadedModels.models();
        int totalStates = models.size();
        Map<Block, Property<?>[]> coloringPropsCache = new IdentityHashMap<>(1024);
        Map<Object, Object> groups = HashMap.newHashMap(Math.max(16, totalStates >>> 2));
        Object2IntOpenHashMap<BlockState> result = new Object2IntOpenHashMap<>(Math.max(16, totalStates >>> 1));
        result.defaultReturnValue(-1);

        for (Map.Entry<BlockState, BlockStateModel.UnbakedRoot> entry : models.entrySet()) {
            BlockState state = entry.getKey();
            if (state.getRenderShape() != RenderShape.MODEL) {
                result.put(state, 0);
                continue;
            }
            Block block = state.getBlock();
            Property<?>[] props = coloringPropsCache.get(block);
            if (props == null) {
                var propSet = blockColors.getColoringProperties(block);
                props = propSet.isEmpty() ? OALGOCRAFT$EMPTY_PROPS : propSet.toArray(Property<?>[]::new);
                coloringPropsCache.put(block, props);
            }
            Object eqGroup = entry.getValue().visualEqualityGroup(state);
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

            Object existing = groups.get(key);
            if (existing == null) {
                groups.put(key, state);
            } else if (existing instanceof BlockState first) {
                if (first != state) {
                    List<BlockState> list = new ArrayList<>(4);
                    list.add(first);
                    list.add(state);
                    groups.put(key, list);
                }
            } else {
                @SuppressWarnings("unchecked")
                List<BlockState> list = (List<BlockState>) existing;
                list.add(state);
            }
        }

        int nextGroupId = 1;
        for (Object val : groups.values()) {
            if (val instanceof List<?> rawList) {
                int groupId = nextGroupId++;
                for (int i = 0, n = rawList.size(); i < n; i++) {
                    result.put((BlockState) rawList.get(i), groupId);
                }
            }
        }
        cir.setReturnValue(result);
    }

    @Unique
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
