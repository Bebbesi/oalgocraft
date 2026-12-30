package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.client.render.GuiModelPass;
import net.minecraft.client.gui.render.pip.PictureInPictureRenderer;
import net.minecraft.client.renderer.feature.FeatureRenderDispatcher;
import net.minecraft.client.renderer.state.gui.GuiRenderState;
import net.minecraft.client.renderer.state.gui.pip.PictureInPictureRenderState;
import org.spongepowered.asm.mixin.Mixin;

/** Marks 3D scenes drawn inside menus, see {@link GuiModelPass}. */
@Mixin(PictureInPictureRenderer.class)
public abstract class PictureInPicturePassMixin {
    @WrapMethod(method = "prepare")
    private void oalgo$markGuiPass(PictureInPictureRenderState state, GuiRenderState guiState,
            FeatureRenderDispatcher dispatcher, int guiScale, Operation<Void> original) {
        GuiModelPass.begin();
        try {
            original.call(state, guiState, dispatcher, guiScale);
        } finally {
            GuiModelPass.end();
        }
    }
}
