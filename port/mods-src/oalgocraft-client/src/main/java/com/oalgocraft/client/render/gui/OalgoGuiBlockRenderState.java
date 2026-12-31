package com.oalgocraft.client.render.gui;

import java.util.List;
import net.minecraft.client.gui.navigation.ScreenRectangle;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.state.gui.pip.PictureInPictureRenderState;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import org.joml.Matrix3x2fc;
import org.jspecify.annotations.Nullable;

/**
 * Immutable {@link PictureInPictureRenderState} rendered by {@link OalgoGuiBlockRenderer}.
 *
 * <p>Replaces Catnip's broken MC 26.4 {@code GuiBlockModelRenderState} / {@code GuiFluidStateRenderState}
 * / {@code GuiBlockEntityRenderState} (which dropped 100% of renders via {@code bounds == null},
 * discarded {@code PartialModel}s, dropped all 3D rotations &amp; {@code zLocal}, and omitted lighting).
 * Supports both standalone single-part submissions and depth-buffered multi-part machine scenes.
 */
public record OalgoGuiBlockRenderState(
        List<Part> parts,
        int x0,
        int y0,
        int x1,
        int y1,
        @Nullable ScreenRectangle scissorArea,
        ScreenRectangle bounds) implements PictureInPictureRenderState {

    public OalgoGuiBlockRenderState {
        parts = List.copyOf(parts);
    }

    @Override
    public Matrix3x2fc pose() {
        return IDENTITY_POSE;
    }

    @Override
    public float scale() {
        return 1.0f;
    }

    public record Part(
            @Nullable BlockStateModel model,
            BlockState state,
            @Nullable BlockEntityRenderState blockEntityState,
            @Nullable FluidState fluidState,
            int argbColor,
            boolean flatLighting,
            float originX,
            float originY,
            float effectiveScale,
            float camXRot,
            float camYRot,
            float camZRot,
            float xLocal,
            float yLocal,
            float zLocal,
            float blockXRot,
            float blockYRot,
            float blockZRot,
            float rotOffX,
            float rotOffY,
            float rotOffZ) {}
}
