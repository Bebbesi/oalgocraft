package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.XenoMultiblockShellHider;
import net.minecraft.client.renderer.block.BlockAndTintGetter;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Skips rendering {@code xenoflux:cyber_machine_glass} blocks that belong to a formed
 * XenoFlux multiblock shell so the full-size animated 3D machine model is unobstructed,
 * while leaving standalone decorative cyber glass completely untouched.
 */
@Pseudo
@Mixin(targets = "net.caffeinemc.mods.sodium.client.render.chunk.compile.pipeline.BlockRenderer")
public abstract class SodiumBlockRendererMixin {
    @Inject(
            method = "renderModel(Lnet/minecraft/client/renderer/block/dispatch/BlockStateModel;"
                    + "Lnet/minecraft/world/level/block/state/BlockState;"
                    + "Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)V",
            at = @At("HEAD"),
            cancellable = true,
            remap = false)
    private void oalgo$hideFormedXenoMultiblockGlass(
            BlockStateModel model,
            BlockState state,
            BlockPos pos,
            BlockPos origin,
            CallbackInfo ci) {
        BlockAndTintGetter level = ((SodiumAbstractBlockRenderContextAccessor) (Object) this).oalgo$getLevel();
        if (XenoMultiblockShellHider.shouldHideShellBlock(level, pos, state)) {
            ci.cancel();
        }
    }
}
