package com.oalgocraft.core.mixin.light;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.core.light.DataLayerStorageMapAccess;
import com.oalgocraft.core.light.ShardedDataLayerMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import net.minecraft.world.level.chunk.DataLayer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Defensive safety guard for {@code BlockLightSectionStorage$BlockDataLayerStorageMap.copy()}: if
 * external code ever calls {@code copy()} on a CoW-backed {@code visibleSectionData} snapshot,
 * materializes a full standalone mutable backing map rather than cloning {@code EMPTY_BACKING_MAP}.
 */
@Mixin(targets = "net.minecraft.world.level.lighting.BlockLightSectionStorage$BlockDataLayerStorageMap")
public abstract class BlockDataLayerStorageMapMixin {
    @WrapOperation(
            method = "copy()Lnet/minecraft/world/level/lighting/BlockLightSectionStorage$BlockDataLayerStorageMap;",
            at = @At(
                    value = "INVOKE",
                    target = "Lit/unimi/dsi/fastutil/longs/Long2ObjectOpenHashMap;clone()Lit/unimi/dsi/fastutil/longs/Long2ObjectOpenHashMap;"
            )
    )
    private Long2ObjectOpenHashMap<DataLayer> oalgo$cloneCowBackingMap(
            Long2ObjectOpenHashMap<DataLayer> map,
            Operation<Long2ObjectOpenHashMap<DataLayer>> original
    ) {
        ShardedDataLayerMap cow = ((DataLayerStorageMapAccess) (Object) this).oalgo$getCowMap();
        if (cow != null) {
            return cow.toBackingMap();
        }
        return original.call(map);
    }
}
