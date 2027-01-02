package com.oalgocraft.core.mixin.light;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.core.light.DataLayerStorageMapAccess;
import com.oalgocraft.core.light.ShardedDataLayerMap;
import com.oalgocraft.core.light.ShardedTopSectionsMap;
import com.oalgocraft.core.light.SkyDataLayerStorageMapAccess;
import it.unimi.dsi.fastutil.longs.Long2IntOpenHashMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import net.minecraft.world.level.chunk.DataLayer;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Exposes {@code currentLowestY}, {@code topSections}, and the optional immutable
 * {@link ShardedTopSectionsMap} on {@code SkyLightSectionStorage$SkyDataLayerStorageMap}, plus
 * defensive {@code copy()} materialization guards if external code clones a CoW visible snapshot.
 */
@Mixin(targets = "net.minecraft.world.level.lighting.SkyLightSectionStorage$SkyDataLayerStorageMap")
public abstract class SkyDataLayerStorageMapMixin implements SkyDataLayerStorageMapAccess {
    @Shadow
    private int currentLowestY;

    @Shadow
    @Final
    private Long2IntOpenHashMap topSections;

    @Unique
    private ShardedTopSectionsMap oalgo$cowTopSections;

    @Override
    public int oalgo$getCurrentLowestY() {
        return this.currentLowestY;
    }

    @Override
    public Long2IntOpenHashMap oalgo$getTopSectionsMap() {
        return this.topSections;
    }

    @Override
    public ShardedTopSectionsMap oalgo$getCowTopSections() {
        return this.oalgo$cowTopSections;
    }

    @Override
    public void oalgo$setCowTopSections(ShardedTopSectionsMap cowTopSections) {
        this.oalgo$cowTopSections = cowTopSections;
    }

    @WrapOperation(
            method = "copy()Lnet/minecraft/world/level/lighting/SkyLightSectionStorage$SkyDataLayerStorageMap;",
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

    @WrapOperation(
            method = "copy()Lnet/minecraft/world/level/lighting/SkyLightSectionStorage$SkyDataLayerStorageMap;",
            at = @At(
                    value = "INVOKE",
                    target = "Lit/unimi/dsi/fastutil/longs/Long2IntOpenHashMap;clone()Lit/unimi/dsi/fastutil/longs/Long2IntOpenHashMap;"
            )
    )
    private Long2IntOpenHashMap oalgo$cloneCowTopSections(
            Long2IntOpenHashMap top,
            Operation<Long2IntOpenHashMap> original
    ) {
        ShardedTopSectionsMap cow = this.oalgo$cowTopSections;
        if (cow != null) {
            return cow.toBackingMap(this.currentLowestY);
        }
        return original.call(top);
    }
}
