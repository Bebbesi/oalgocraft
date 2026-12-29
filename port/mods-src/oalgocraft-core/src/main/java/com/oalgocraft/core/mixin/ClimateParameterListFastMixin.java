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
 */
@Mixin(Climate.ParameterList.class)
public abstract class ClimateParameterListFastMixin<T> {
    @Unique
    private volatile FlatClimateTree<T> oalgo$flatTree;

    @Unique
    private volatile boolean oalgo$flatDisabled;

    @Inject(method = "findValueIndex", at = @At("HEAD"), cancellable = true)
    private void oalgo$findValueFast(Climate.TargetPoint target, CallbackInfoReturnable<T> cir) {
        FlatClimateTree<T> flat = this.oalgo$flatTree;
        if (flat != null) {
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
        synchronized (this) {
            flat = this.oalgo$flatTree;
            if (flat == null) {
                flat = FlatClimateTree.copyOf(this);
                this.oalgo$flatTree = flat;
            }
        }
        cir.setReturnValue(flat.search(target));
    }
}
