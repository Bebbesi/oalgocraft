package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.perf.ModelDedupPools;
import java.util.List;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Deduplicates selected {@code List<BlockStateModel>} subsets across {@code MultiPartModel}
 * states sharing identical active sub-model lists.
 */
@Mixin(targets = "net.minecraft.client.renderer.block.dispatch.multipart.MultiPartModel$SharedBakedState")
public abstract class MultiPartSharedStateMixin {
    @Inject(method = "selectModels", at = @At("RETURN"), cancellable = true)
    private void oalgocraft$internSelectedModels(
            BlockState state, CallbackInfoReturnable<List<BlockStateModel>> cir) {
        List<BlockStateModel> list = cir.getReturnValue();
        List<BlockStateModel> canonical = ModelDedupPools.internMultiPartModels(list);
        if (canonical != list) {
            cir.setReturnValue(canonical);
        }
    }
}
