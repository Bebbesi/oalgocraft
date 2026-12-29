package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.perf.MultiPartVisualKey;
import com.oalgocraft.core.perf.OalgoPerfFlags;
import java.util.List;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.renderer.block.dispatch.multipart.MultiPartModel;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Replaces vanilla {@link MultiPartModel.Unbaked#visualEqualityGroup(BlockState)}'s per-state
 * {@code IntArrayList} + {@code int[]} allocation with a zero-list primitive 64-bit bitmask key
 * (with exact {@code BitSet} fallback for {@code > 64} selectors).
 */
@Mixin(MultiPartModel.Unbaked.class)
public abstract class MultiPartUnbakedVisualGroupMixin {
    @Shadow
    @Final
    private List<MultiPartModel.Selector<BlockStateModel.Unbaked>> selectors;

    @Inject(method = "visualEqualityGroup", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$fastVisualEqualityGroup(
            BlockState blockState, CallbackInfoReturnable<Object> cir) {
        if (!OalgoPerfFlags.FAST_MODEL_GROUP_COLLECTOR) {
            return;
        }
        List<MultiPartModel.Selector<BlockStateModel.Unbaked>> list = this.selectors;
        int n = list.size();
        cir.setReturnValue(MultiPartVisualKey.compute(
                this, n, i -> list.get(i).condition().test(blockState)));
    }
}
