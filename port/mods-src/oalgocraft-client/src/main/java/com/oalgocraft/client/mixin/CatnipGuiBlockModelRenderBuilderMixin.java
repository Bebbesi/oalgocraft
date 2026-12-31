package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.gui.OalgoGuiBlockSubmitHelper;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Replaces Catnip's broken MC 26.4 {@code GuiBlockModelRenderBuilder.submit} (which passed
 * {@code bounds = null} causing 100% of Create JEI 3D previews to be silently dropped by
 * {@code GuiRenderState.findAppropriateNode}, discarded {@code PartialModel}s, and dropped all 3D
 * rotations &amp; lighting) with {@link OalgoGuiBlockSubmitHelper}.
 */
@Pseudo
@Mixin(targets = "net.createmod.catnip.api.client.gui.element.GuiGameElement$GuiBlockModelRenderBuilder", remap = false)
public abstract class CatnipGuiBlockModelRenderBuilderMixin {
    @Shadow
    protected BlockStateModel blockStateModel;

    @Shadow
    protected BlockState blockState;

    @Shadow
    protected BlockEntity blockEntity;

    @Inject(
            method = "submit(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V",
            at = @At("HEAD"),
            cancellable = true,
            remap = false)
    private void oalgo$submitGuiBlock(GuiGraphicsExtractor guiGraphics, CallbackInfo ci) {
        OalgoGuiBlockSubmitHelper.submit(this, guiGraphics, this.blockStateModel, this.blockState, this.blockEntity);
        ci.cancel();
    }
}
