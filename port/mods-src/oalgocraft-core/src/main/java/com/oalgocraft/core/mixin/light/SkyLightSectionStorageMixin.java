package com.oalgocraft.core.mixin.light;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.core.light.DataLayerStorageMapAccess;
import com.oalgocraft.core.light.LayerLightSectionStorageAccess;
import com.oalgocraft.core.light.ShardedTopSectionsMap;
import com.oalgocraft.core.light.SkyDataLayerStorageMapAccess;
import com.oalgocraft.core.light.SkyLightSectionStorageAccess;
import com.oalgocraft.core.light.VanillaLightFastPaths;
import com.oalgocraft.core.light.VanillaLightOptConfig;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import net.minecraft.core.SectionPos;
import net.minecraft.world.level.chunk.LightChunkGetter;
import net.minecraft.world.level.lighting.DataLayerStorageMap;
import net.minecraft.world.level.lighting.SkyLightSectionStorage;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Tracks dirty sky-light columns in {@code onNodeAdded} / {@code onNodeRemoved} and routes visible
 * {@code getLightValue(long, false)} reads through a single atomic load of {@code visibleSectionData}
 * backed by {@link ShardedTopSectionsMap} and {@code ShardedDataLayerMap} (zero torn reads, zero
 * boxing, zero {@code CallbackInfo} allocation).
 */
@Mixin(SkyLightSectionStorage.class)
public abstract class SkyLightSectionStorageMixin implements SkyLightSectionStorageAccess {
    // Initialized in <init> RETURN (and lazily in oalgo$getDirtyTopColumns) for JDK 25 SpongeMixin safety.
    @Unique
    private LongOpenHashSet oalgo$dirtyTopColumns;

    @Inject(
            method = "<init>(Lnet/minecraft/world/level/chunk/LightChunkGetter;)V",
            at = @At("RETURN")
    )
    private void oalgo$initDirtyTopColumns(LightChunkGetter chunkSource, CallbackInfo ci) {
        this.oalgo$dirtyTopColumns = new LongOpenHashSet();
    }

    @Override
    public LongOpenHashSet oalgo$getDirtyTopColumns() {
        LongOpenHashSet dirty = this.oalgo$dirtyTopColumns;
        if (dirty == null) {
            dirty = new LongOpenHashSet();
            this.oalgo$dirtyTopColumns = dirty;
        }
        return dirty;
    }

    @Override
    public void oalgo$clearDirtyTopColumns() {
        LongOpenHashSet dirty = this.oalgo$dirtyTopColumns;
        if (dirty != null && !dirty.isEmpty()) {
            dirty.clear();
        }
    }

    @Inject(method = "onNodeAdded(J)V", at = @At("TAIL"))
    private void oalgo$trackAddedSkyColumn(long sectionPos, CallbackInfo ci) {
        if (VanillaLightOptConfig.isSwapCowEnabled()) {
            this.oalgo$getDirtyTopColumns().add(SectionPos.getZeroNode(sectionPos));
        }
    }

    @Inject(method = "onNodeRemoved(J)V", at = @At("TAIL"))
    private void oalgo$trackRemovedSkyColumn(long sectionPos, CallbackInfo ci) {
        if (VanillaLightOptConfig.isSwapCowEnabled()) {
            this.oalgo$getDirtyTopColumns().add(SectionPos.getZeroNode(sectionPos));
        }
    }

    @WrapMethod(method = "getLightValue(JZ)I")
    private int oalgo$fastGetSkyLightValue(long blockPos, boolean useUpdating, Operation<Integer> original) {
        if (!useUpdating) {
            DataLayerStorageMap<?> visible =
                    ((LayerLightSectionStorageAccess) (Object) this).oalgo$getVisibleSectionData();
            SkyDataLayerStorageMapAccess skyAccess = (SkyDataLayerStorageMapAccess) (Object) visible;
            ShardedTopSectionsMap cowTop = skyAccess.oalgo$getCowTopSections();
            if (cowTop != null) {
                return VanillaLightFastPaths.getVisibleSkyLightValue(
                        blockPos,
                        visible,
                        ((DataLayerStorageMapAccess) (Object) visible).oalgo$getCowMap(),
                        cowTop,
                        skyAccess.oalgo$getCurrentLowestY());
            }
        }
        return original.call(blockPos, useUpdating);
    }
}
