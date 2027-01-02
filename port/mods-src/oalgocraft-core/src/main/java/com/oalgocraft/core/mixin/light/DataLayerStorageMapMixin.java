package com.oalgocraft.core.mixin.light;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.core.light.DataLayerStorageMapAccess;
import com.oalgocraft.core.light.ShardedDataLayerMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.lighting.DataLayerStorageMap;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;

/**
 * Routes lock-free reads ({@code getLayer}, {@code hasLayer}) on published copy-on-write
 * {@code visibleSectionData} snapshots through {@link ShardedDataLayerMap} while leaving
 * {@code updatingSectionData} ({@code oalgo$cowMap == null}) 100% vanilla.
 */
@Mixin(DataLayerStorageMap.class)
public abstract class DataLayerStorageMapMixin implements DataLayerStorageMapAccess {
    @Shadow
    @Final
    protected Long2ObjectOpenHashMap<DataLayer> map;

    @Unique
    private ShardedDataLayerMap oalgo$cowMap;

    @Override
    public Long2ObjectOpenHashMap<DataLayer> oalgo$getBackingMap() {
        return this.map;
    }

    @Override
    public ShardedDataLayerMap oalgo$getCowMap() {
        return this.oalgo$cowMap;
    }

    @Override
    public void oalgo$setCowMap(ShardedDataLayerMap cowMap) {
        this.oalgo$cowMap = cowMap;
    }

    @WrapMethod(method = "getLayer(J)Lnet/minecraft/world/level/chunk/DataLayer;")
    private DataLayer oalgo$getCowLayer(long sectionPos, Operation<DataLayer> original) {
        ShardedDataLayerMap cow = this.oalgo$cowMap;
        if (cow != null) {
            return cow.get(sectionPos);
        }
        return original.call(sectionPos);
    }

    @WrapMethod(method = "hasLayer(J)Z")
    private boolean oalgo$hasCowLayer(long sectionPos, Operation<Boolean> original) {
        ShardedDataLayerMap cow = this.oalgo$cowMap;
        if (cow != null) {
            return cow.containsKey(sectionPos);
        }
        return original.call(sectionPos);
    }
}
