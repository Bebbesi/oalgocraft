package com.oalgocraft.core.mixin.light;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.core.light.BlockLightStorageFactory;
import com.oalgocraft.core.light.DataLayerStorageMapAccess;
import com.oalgocraft.core.light.LayerLightSectionStorageAccess;
import com.oalgocraft.core.light.ShardedDataLayerMap;
import com.oalgocraft.core.light.ShardedTopSectionsMap;
import com.oalgocraft.core.light.SkyDataLayerStorageMapAccess;
import com.oalgocraft.core.light.SkyLightSectionStorageAccess;
import com.oalgocraft.core.light.SkyLightStorageFactory;
import com.oalgocraft.core.light.VanillaLightFastPaths;
import com.oalgocraft.core.light.VanillaLightOptConfig;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import it.unimi.dsi.fastutil.longs.LongSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.chunk.LightChunkGetter;
import net.minecraft.world.level.lighting.DataLayerStorageMap;
import net.minecraft.world.level.lighting.LayerLightSectionStorage;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Replaces vanilla monolithic {@code Long2ObjectOpenHashMap.clone()} / {@code Long2IntOpenHashMap.clone()}
 * inside {@link LayerLightSectionStorage#swapSectionMap()} (S10: ~2,068 MiB / 168s) with immutable
 * column-sharded copy-on-write snapshots ({@link ShardedDataLayerMap} + {@link ShardedTopSectionsMap}),
 * and adds a zero-allocation interior fast path for {@link LayerLightSectionStorage#setStoredLevel(long, int)}.
 *
 * <p>100% Sable-safe (zero overlap with Sable {@code plot/lighting/*}), Lithium-safe, and
 * lock-free snapshot-isolated for all concurrent readers.
 */
@Mixin(LayerLightSectionStorage.class)
public abstract class LayerLightSectionStorageMixin<M extends DataLayerStorageMap<M>>
        implements LayerLightSectionStorageAccess {
    @Shadow
    protected volatile M visibleSectionData;

    @Shadow
    @Final
    protected M updatingSectionData;

    @Shadow
    @Final
    protected LongSet changedSections;

    @Shadow
    @Final
    protected LongSet sectionsAffectedByLightUpdates;

    @Shadow
    protected abstract DataLayer getDataLayer(long sectionPos, boolean useUpdating);

    // No inline field initializers: JDK 25 javac emits trailing LineNumberNodes on synthetic
    // <init> returns when field initializers invoke methods, tripping SpongeMixin Constructor.getRange().
    @Unique
    private ShardedDataLayerMap oalgo$visibleShards;

    @Unique
    private ShardedTopSectionsMap oalgo$visibleTopShards;

    @Override
    public DataLayerStorageMap<?> oalgo$getVisibleSectionData() {
        return this.visibleSectionData;
    }

    @SuppressWarnings("unchecked")
    @Inject(
            method = "<init>(Lnet/minecraft/world/level/LightLayer;Lnet/minecraft/world/level/chunk/LightChunkGetter;Lnet/minecraft/world/level/lighting/DataLayerStorageMap;)V",
            at = @At("RETURN")
    )
    private void oalgo$initCowVisibleSnapshot(
            LightLayer layer,
            LightChunkGetter chunkSource,
            DataLayerStorageMap<?> map,
            CallbackInfo ci
    ) {
        if (!VanillaLightOptConfig.isSwapCowEnabled()) {
            return;
        }
        if (BlockLightStorageFactory.isBlockMap(this.updatingSectionData)) {
            ShardedDataLayerMap shards = ShardedDataLayerMap.fromMap(
                    ((DataLayerStorageMapAccess) (Object) this.updatingSectionData).oalgo$getBackingMap());
            this.oalgo$visibleShards = shards;
            DataLayerStorageMap<?> visible = BlockLightStorageFactory.newCowBlockMap(shards);
            visible.disableCache();
            this.visibleSectionData = (M) visible;
        } else if (SkyLightStorageFactory.isSkyMap(this.updatingSectionData)) {
            ShardedDataLayerMap shards = ShardedDataLayerMap.fromMap(
                    ((DataLayerStorageMapAccess) (Object) this.updatingSectionData).oalgo$getBackingMap());
            SkyDataLayerStorageMapAccess skyAccess =
                    (SkyDataLayerStorageMapAccess) (Object) this.updatingSectionData;
            ShardedTopSectionsMap topShards = ShardedTopSectionsMap.fromMap(skyAccess.oalgo$getTopSectionsMap());
            this.oalgo$visibleShards = shards;
            this.oalgo$visibleTopShards = topShards;
            DataLayerStorageMap<?> visible = SkyLightStorageFactory.newCowSkyMap(
                    shards, topShards, skyAccess.oalgo$getCurrentLowestY());
            visible.disableCache();
            this.visibleSectionData = (M) visible;
        }
    }

    @WrapOperation(
            method = "swapSectionMap()V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/lighting/DataLayerStorageMap;copy()Lnet/minecraft/world/level/lighting/DataLayerStorageMap;"
            )
    )
    private DataLayerStorageMap<?> oalgo$swapSectionMapCow(
            DataLayerStorageMap<?> updating,
            Operation<DataLayerStorageMap<?>> original
    ) {
        if (!VanillaLightOptConfig.isSwapCowEnabled()) {
            this.oalgo$visibleShards = null;
            this.oalgo$visibleTopShards = null;
            if ((Object) this instanceof SkyLightSectionStorageAccess skyStorage) {
                skyStorage.oalgo$clearDirtyTopColumns();
            }
            return original.call(updating);
        }

        if (BlockLightStorageFactory.isBlockMap(updating)) {
            Long2ObjectOpenHashMap<DataLayer> backing =
                    ((DataLayerStorageMapAccess) (Object) updating).oalgo$getBackingMap();
            ShardedDataLayerMap prevShards = this.oalgo$visibleShards;
            ShardedDataLayerMap nextShards = prevShards == null
                    ? ShardedDataLayerMap.fromMap(backing)
                    : prevShards.applyDelta(this.changedSections, backing);
            this.oalgo$visibleShards = nextShards;
            return BlockLightStorageFactory.newCowBlockMap(nextShards);
        }

        if (SkyLightStorageFactory.isSkyMap(updating)) {
            Long2ObjectOpenHashMap<DataLayer> backing =
                    ((DataLayerStorageMapAccess) (Object) updating).oalgo$getBackingMap();
            SkyDataLayerStorageMapAccess skyAccess = (SkyDataLayerStorageMapAccess) (Object) updating;

            ShardedDataLayerMap prevShards = this.oalgo$visibleShards;
            ShardedDataLayerMap nextShards = prevShards == null
                    ? ShardedDataLayerMap.fromMap(backing)
                    : prevShards.applyDelta(this.changedSections, backing);
            this.oalgo$visibleShards = nextShards;

            ShardedTopSectionsMap prevTop = this.oalgo$visibleTopShards;
            ShardedTopSectionsMap nextTop;
            if (prevTop == null) {
                nextTop = ShardedTopSectionsMap.fromMap(skyAccess.oalgo$getTopSectionsMap());
                if ((Object) this instanceof SkyLightSectionStorageAccess skyStorage) {
                    skyStorage.oalgo$clearDirtyTopColumns();
                }
            } else if ((Object) this instanceof SkyLightSectionStorageAccess skyStorage) {
                LongOpenHashSet dirtyCols = skyStorage.oalgo$getDirtyTopColumns();
                if (dirtyCols.isEmpty()) {
                    nextTop = prevTop;
                } else {
                    nextTop = prevTop.applyDelta(dirtyCols, skyAccess.oalgo$getTopSectionsMap());
                    dirtyCols.clear();
                }
            } else {
                nextTop = ShardedTopSectionsMap.fromMap(skyAccess.oalgo$getTopSectionsMap());
            }
            this.oalgo$visibleTopShards = nextTop;

            return SkyLightStorageFactory.newCowSkyMap(
                    nextShards, nextTop, skyAccess.oalgo$getCurrentLowestY());
        }

        // Unknown custom DataLayerStorageMap subclass: preserve exact vanilla copy() behavior.
        return original.call(updating);
    }

    @WrapMethod(method = "setStoredLevel(JI)V")
    private void oalgo$fastSetStoredLevel(long blockPos, int level, Operation<Void> original) {
        if (!VanillaLightOptConfig.isFastSetStoredLevelEnabled()) {
            original.call(blockPos, level);
            return;
        }
        int x = BlockPos.getX(blockPos);
        int y = BlockPos.getY(blockPos);
        int z = BlockPos.getZ(blockPos);
        long sectionPos = SectionPos.asLong(x >> 4, y >> 4, z >> 4);
        DataLayer layer = this.changedSections.add(sectionPos)
                ? this.updatingSectionData.copyDataLayer(sectionPos)
                : this.getDataLayer(sectionPos, true);
        int relX = x & 15;
        int relY = y & 15;
        int relZ = z & 15;
        layer.set(relX, relY, relZ, level);
        VanillaLightFastPaths.markAffectedSections(
                x, y, z, relX, relY, relZ, sectionPos, this.sectionsAffectedByLightUpdates);
    }
}
