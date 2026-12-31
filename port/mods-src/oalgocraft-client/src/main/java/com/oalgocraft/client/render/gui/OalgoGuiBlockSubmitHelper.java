package com.oalgocraft.client.render.gui;

import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.navigation.ScreenRectangle;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.state.gui.pip.PictureInPictureRenderState;
import net.minecraft.util.ARGB;
import net.minecraft.world.level.block.BaseFireBlock;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import org.joml.Vector2f;
import org.joml.Vector3f;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Intercepts Catnip's {@code GuiBlockModelRenderBuilder.submit(GuiGraphicsExtractor)} and converts
 * every block, {@code PartialModel}, {@code Fluid}, and {@code BlockEntity} GUI element into an
 * {@link OalgoGuiBlockRenderState} with valid bounds, full 3D transforms, lighting, tinting, and
 * optional depth-buffered batching via {@link OalgoGuiBlockScene}.
 */
public final class OalgoGuiBlockSubmitHelper {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft_client.gui_block");
    private static final AtomicBoolean LOGGED_BER_ERROR = new AtomicBoolean();
    private static volatile boolean flatLightingResolved;
    private static volatile @Nullable Object catnipItemsFlat;

    private OalgoGuiBlockSubmitHelper() {}

    public static void submit(
            Object builder,
            GuiGraphicsExtractor guiGraphics,
            @Nullable BlockStateModel blockStateModel,
            @Nullable BlockState blockState,
            @Nullable BlockEntity blockEntity) {
        if (guiGraphics == null
                || !(builder instanceof CatnipGuiBuilderBridge.ElementAccess elem)
                || !(builder instanceof CatnipGuiBuilderBridge.RenderBuilderAccess rb)) {
            return;
        }

        OalgoGuiBlockLayout.OriginAndScale os = OalgoGuiBlockLayout.extractOriginAndScale(
                guiGraphics.pose(), elem.oalgo$getX(), elem.oalgo$getY(), rb.oalgo$getScale());
        float absScale = Math.abs(os.effectiveScale());
        if (absScale <= 1e-4f) {
            return;
        }

        BlockState safeState = blockState != null ? blockState : Blocks.AIR.defaultBlockState();
        Vector2f rotOff = rb.oalgo$getRotationOffset();
        float rotOffX = rotOff != null ? rotOff.x : 0.0f;
        float rotOffY = rotOff != null ? rotOff.y : 0.0f;

        OalgoGuiBlockScene.ActiveScene scene = OalgoGuiBlockScene.current(guiGraphics);
        OalgoGuiBlockLayout.ResolvedRotations rot = OalgoGuiBlockLayout.resolveRotations(
                rb.oalgo$hasOuterRot(),
                rb.oalgo$getOuterXRot(),
                rb.oalgo$getOuterYRot(),
                rb.oalgo$getOuterZRot(),
                rb.oalgo$hasBlockRot(),
                rb.oalgo$getBlockXRot(),
                rb.oalgo$getBlockYRot(),
                rb.oalgo$getBlockZRot(),
                rotOffX,
                rotOffY,
                rb.oalgo$getXLocal(),
                rb.oalgo$getZLocal(),
                scene != null ? scene.mode : null,
                scene != null ? scene.camX : 0.0f,
                scene != null ? scene.camY : 0.0f);

        int alphaByte = Math.clamp(Math.round(elem.oalgo$getAlpha() * 255.0f), 0, 255);
        if (alphaByte == 0) {
            return;
        }
        int baseColor = ARGB.color(alphaByte, rb.oalgo$getColor() & 0x00FFFFFF);
        int tintResult = rb.oalgo$getTintResult();
        int argbColor = tintResult == 0xFFFFFFFF ? baseColor : ARGB.multiply(baseColor, tintResult);

        boolean flatLighting = safeState.getBlock() instanceof BaseFireBlock
                || isItemsFlatLighting(rb.oalgo$getCustomLighting());

        FluidState fluidState = resolveFluidState(rb, safeState);
        BlockEntityRenderState berState = extractBlockEntityState(blockEntity, safeState);

        OalgoGuiBlockRenderState.Part part = new OalgoGuiBlockRenderState.Part(
                blockStateModel,
                safeState,
                berState,
                fluidState,
                argbColor,
                flatLighting,
                os.originX(),
                os.originY(),
                os.effectiveScale(),
                rot.camXRot(),
                rot.camYRot(),
                rot.camZRot(),
                rb.oalgo$getXLocal(),
                rb.oalgo$getYLocal(),
                rb.oalgo$getZLocal(),
                rot.blockXRot(),
                rot.blockYRot(),
                rot.blockZRot(),
                rot.rotOffX(),
                rot.rotOffY(),
                rot.rotOffZ());

        Vector3f center = OalgoGuiBlockLayout.computeRotationInvariantCenter(
                os.originX(),
                os.originY(),
                os.effectiveScale(),
                rot.camXRot(),
                rot.camYRot(),
                rot.camZRot(),
                rb.oalgo$getXLocal(),
                rb.oalgo$getYLocal(),
                rb.oalgo$getZLocal());
        OalgoGuiBlockLayout.Rect extent = OalgoGuiBlockLayout.computePartExtent(center.x, center.y, absScale);

        if (scene != null) {
            scene.add(part, extent);
            return;
        }

        OalgoGuiBlockLayout.Rect clamped = OalgoGuiBlockLayout.clampToScreen(
                extent, guiGraphics.guiWidth(), guiGraphics.guiHeight());
        if (clamped == null) {
            return;
        }
        ScreenRectangle scissor = guiGraphics.peekScissorStack();
        ScreenRectangle bounds = PictureInPictureRenderState.getBounds(
                clamped.x0(), clamped.y0(), clamped.x1(), clamped.y1(), scissor);
        if (bounds == null) {
            return;
        }
        guiGraphics.submitPictureInPictureRenderState(new OalgoGuiBlockRenderState(
                List.of(part), clamped.x0(), clamped.y0(), clamped.x1(), clamped.y1(), scissor, bounds));
    }

    private static @Nullable FluidState resolveFluidState(
            CatnipGuiBuilderBridge.RenderBuilderAccess rb, BlockState safeState) {
        FluidState explicit = rb.oalgo$getExplicitFluidState();
        if (explicit != null && !explicit.isEmpty()) {
            return explicit;
        }
        FluidState fromBlock = safeState.getFluidState();
        return (fromBlock != null && !fromBlock.isEmpty()) ? fromBlock : null;
    }

    private static @Nullable BlockEntityRenderState extractBlockEntityState(
            @Nullable BlockEntity blockEntity, BlockState safeState) {
        if (blockEntity == null) {
            return null;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.getBlockEntityRenderDispatcher() == null) {
            return null;
        }
        BlockState prevState = blockEntity.getBlockState();
        boolean swapped = prevState != safeState;
        if (swapped) {
            blockEntity.setBlockState(safeState);
        }
        try {
            float partialTicks = mc.getDeltaTracker() != null
                    ? mc.getDeltaTracker().getRealtimeDeltaTicks()
                    : 0.0f;
            return mc.getBlockEntityRenderDispatcher()
                    .tryExtractRenderState(blockEntity, partialTicks, null, false);
        } catch (Throwable t) {
            if (LOGGED_BER_ERROR.compareAndSet(false, true)) {
                LOGGER.warn("Failed to extract GUI BlockEntityRenderState for {}", blockEntity.getClass().getName(), t);
            }
            return null;
        } finally {
            if (swapped && prevState != null) {
                blockEntity.setBlockState(prevState);
            }
        }
    }

    private static boolean isItemsFlatLighting(@Nullable Object customLighting) {
        if (customLighting == null) {
            return false;
        }
        if (!flatLightingResolved) {
            try {
                Class<?> cls = Class.forName("net.createmod.catnip.api.client.gui.ILightingSettings");
                catnipItemsFlat = cls.getField("ITEMS_FLAT").get(null);
            } catch (Throwable ignored) {
                catnipItemsFlat = null;
            } finally {
                flatLightingResolved = true;
            }
        }
        return catnipItemsFlat != null && customLighting == catnipItemsFlat;
    }
}
