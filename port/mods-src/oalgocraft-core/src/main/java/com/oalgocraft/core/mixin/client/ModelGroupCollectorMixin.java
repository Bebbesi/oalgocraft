package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.perf.ModelGroupCollectorFast;
import com.oalgocraft.core.perf.OalgoPerfFlags;
import it.unimi.dsi.fastutil.objects.Object2IntMap;
import net.minecraft.client.color.block.BlockColors;
import net.minecraft.client.resources.model.BlockStateModelLoader;
import net.minecraft.client.resources.model.ModelGroupCollector;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Delegates {@link ModelGroupCollector#build(BlockColors, BlockStateModelLoader.LoadedModels)}
 * to {@link ModelGroupCollectorFast#build} for fast, low-allocation grouping across 2M+ states.
 */
@Mixin(ModelGroupCollector.class)
public abstract class ModelGroupCollectorMixin {
    @Inject(method = "build", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$fastBuildModelGroups(
            BlockColors blockColors,
            BlockStateModelLoader.LoadedModels loadedModels,
            CallbackInfoReturnable<Object2IntMap<BlockState>> cir) {
        if (!OalgoPerfFlags.FAST_MODEL_GROUP_COLLECTOR) {
            return;
        }
        cir.setReturnValue(ModelGroupCollectorFast.build(blockColors, loadedModels));
    }
}
