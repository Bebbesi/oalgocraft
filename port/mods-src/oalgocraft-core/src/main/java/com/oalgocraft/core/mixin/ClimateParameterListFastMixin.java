package com.oalgocraft.core.mixin;

import com.oalgocraft.core.worldgen.fast.FastWorldgenConfig;
import com.oalgocraft.core.worldgen.fast.FlatClimateTree;
import net.minecraft.world.level.biome.Climate;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Accelerates {@link Climate.ParameterList#findValueIndex(Climate.TargetPoint)} using a flat-array
 * copy of vanilla's 7D R-tree ({@link FlatClimateTree}), preserving bit-exact tie-breaking.
 *
 * <p>Validates {@code Climate.ParameterList.index} identity on every lookup so in-place
 * {@code Climate.RTree} swaps performed by biome injectors (e.g. Lithostitched) transparently
 * invalidate and rebuild the cache.
 */
@Mixin(Climate.ParameterList.class)
public abstract class ClimateParameterListFastMixin<T> {
    @Unique
    private volatile FlatClimateTree<T> oalgo$flatTree;

    @Unique
    private volatile boolean oalgo$flatDisabled;

    @Inject(method = "findValueIndex", at = @At("HEAD"), cancellable = true)
    private void oalgo$findValueFast(Climate.TargetPoint target, CallbackInfoReturnable<T> cir) {
        Object currentIndex = FlatClimateTree.readIndex(this);
        FlatClimateTree<T> flat = this.oalgo$flatTree;
        if (flat != null && flat.matchesSource(currentIndex)) {
            cir.setReturnValue(flat.search(target));
            return;
        }
        if (this.oalgo$flatDisabled) {
            return;
        }
        if (!FastWorldgenConfig.isFlatClimateEnabled()) {
            this.oalgo$flatDisabled = true;
            return;
        }
        if (currentIndex == null) {
            return;
        }
        synchronized (this) {
            currentIndex = FlatClimateTree.readIndex(this);
            if (currentIndex == null) {
                return;
            }
            flat = this.oalgo$flatTree;
            if (flat == null || !flat.matchesSource(currentIndex)) {
                flat = FlatClimateTree.copyOfTree(currentIndex);
                this.oalgo$flatTree = flat;
            }
        }
        cir.setReturnValue(flat.search(target));
    }
}
