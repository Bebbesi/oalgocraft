package com.oalgocraft.client.render.gui;

import net.minecraft.world.level.material.FluidState;
import org.joml.Vector2f;
import org.jspecify.annotations.Nullable;

/**
 * Duck interfaces applied via {@code @Pseudo} mixins to Catnip's {@code AbstractRenderElement} and
 * {@code GuiGameElement.GuiRenderBuilder} so {@link OalgoGuiBlockSubmitHelper} can read every
 * builder field without {@code @Shadow}ing inherited superclass fields or using reflection per frame.
 */
public final class CatnipGuiBuilderBridge {
    private CatnipGuiBuilderBridge() {}

    public interface ElementAccess {
        float oalgo$getX();

        float oalgo$getY();

        float oalgo$getZ();

        float oalgo$getAlpha();
    }

    public interface RenderBuilderAccess {
        float oalgo$getXLocal();

        float oalgo$getYLocal();

        float oalgo$getZLocal();

        double oalgo$getScale();

        int oalgo$getColor();

        @Nullable Vector2f oalgo$getRotationOffset();

        @Nullable Object oalgo$getCustomLighting();

        boolean oalgo$hasOuterRot();

        float oalgo$getOuterXRot();

        float oalgo$getOuterYRot();

        float oalgo$getOuterZRot();

        boolean oalgo$hasBlockRot();

        float oalgo$getBlockXRot();

        float oalgo$getBlockYRot();

        float oalgo$getBlockZRot();

        int oalgo$getTintResult();

        @Nullable FluidState oalgo$getExplicitFluidState();

        void oalgo$setExplicitFluidState(@Nullable FluidState fluidState);
    }
}
