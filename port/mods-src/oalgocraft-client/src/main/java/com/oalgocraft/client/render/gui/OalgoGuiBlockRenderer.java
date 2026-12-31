package com.oalgocraft.client.render.gui;

import com.mojang.blaze3d.platform.Lighting;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.QuadInstance;
import com.mojang.blaze3d.vertex.VertexConsumer;
import com.mojang.math.Axis;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.Minecraft;
import net.minecraft.client.color.block.BlockTintSource;
import net.minecraft.client.gui.render.pip.PictureInPictureRenderer;
import net.minecraft.client.renderer.OrderedSubmitNodeCollector;
import net.minecraft.client.renderer.Sheets;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.block.BlockModelRenderState;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.renderer.block.dispatch.BlockStateModelPart;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderer;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.client.resources.model.geometry.BakedQuad;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.util.ARGB;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Native MC 26.4 Vulkan {@link PictureInPictureRenderer} for Catnip/Create 3D GUI block,
 * {@code PartialModel}, fluid, and {@code BlockEntity} previews.
 *
 * <p>Renders into an isolated offscreen Vulkan RGBA8 + depth texture using
 * {@code Projection.setupOrtho(-1000, 1000, texW, texH, orthoInvertY=true)} — identical to
 * {@code GuiItemAtlas.drawToSlot} — so all Create JEI 3D previews and {@code SequencedAssembly}
 * steps render cleanly under both Normal and Iris Bliss Vulkan shaders.
 */
public final class OalgoGuiBlockRenderer extends PictureInPictureRenderer<OalgoGuiBlockRenderState> {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft_client.gui_block");
    private static final Direction[] DIRECTIONS = Direction.values();
    private static final int MATERIAL_FLAG_TRANSLUCENT = 1;

    private static final AtomicBoolean LOGGED_FLUID_ERROR = new AtomicBoolean();
    private static final AtomicBoolean LOGGED_BER_RENDER_ERROR = new AtomicBoolean();
    private static volatile boolean fluidHandleResolved;
    private static volatile @Nullable Object catnipClientHooksInstance;
    private static volatile @Nullable MethodHandle submitFullFluidStateHandle;

    private final List<BlockStateModelPart> scratchParts = new ArrayList<>(8);

    public OalgoGuiBlockRenderer() {
        super();
    }

    @Override
    public Class<OalgoGuiBlockRenderState> getRenderStateClass() {
        return OalgoGuiBlockRenderState.class;
    }

    @Override
    protected String getTextureLabel() {
        return "oalgocraft:gui_block_model";
    }

    @Override
    protected void renderToTexture(
            OalgoGuiBlockRenderState state, PoseStack poseStack, SubmitNodeCollector collector) {
        Minecraft mc = Minecraft.getInstance();
        List<OalgoGuiBlockRenderState.Part> parts = state.parts();
        if (parts.isEmpty()) {
            return;
        }

        int guiScale = Math.max(1, mc.gameRenderer.gameRenderState().windowRenderState.guiScale);

        boolean allFlat = true;
        float maxAbsScale = 0.0f;
        for (int i = 0, n = parts.size(); i < n; i++) {
            OalgoGuiBlockRenderState.Part p = parts.get(i);
            if (!p.flatLighting()) {
                allFlat = false;
            }
            float abs = Math.abs(p.effectiveScale());
            if (abs > maxAbsScale) {
                maxAbsScale = abs;
            }
        }
        mc.gameRenderer.lighting().setupFor(allFlat ? Lighting.Entry.ITEMS_FLAT : Lighting.Entry.ITEMS_3D);

        float zCompression = OalgoGuiBlockLayout.computeZCompression(maxAbsScale, guiScale);

        for (int i = 0, n = parts.size(); i < n; i++) {
            OalgoGuiBlockRenderState.Part part = parts.get(i);
            poseStack.pushPose();
            poseStack.setIdentity();
            applyPartPose(poseStack, state.x0(), state.y0(), guiScale, zCompression, part);
            renderPartModel(mc, part, poseStack, collector);
            renderPartFluid(part, poseStack, collector);
            renderPartBlockEntity(mc, part, poseStack, collector);
            poseStack.popPose();
        }
    }

    private static void applyPartPose(
            PoseStack poseStack,
            int rectX0,
            int rectY0,
            int guiScale,
            float zCompression,
            OalgoGuiBlockRenderState.Part part) {
        poseStack.translate(
                (part.originX() - rectX0) * guiScale,
                (part.originY() - rectY0) * guiScale,
                0.0f);
        if (zCompression != 1.0f) {
            // Compress view-space Z only on position matrix (never normal matrix) to preserve exact lighting.
            poseStack.last().pose().scale(1.0f, 1.0f, zCompression);
        }
        if (part.camXRot() != 0.0f) poseStack.rotateDegrees(Axis.XP, part.camXRot());
        if (part.camYRot() != 0.0f) poseStack.rotateDegrees(Axis.YP, part.camYRot());
        if (part.camZRot() != 0.0f) poseStack.rotateDegrees(Axis.ZP, part.camZRot());

        float s = Math.abs(part.effectiveScale()) * guiScale;
        poseStack.scale(s, s, s);
        if (part.effectiveScale() < 0.0f) {
            poseStack.translate(-1.0f, 0.0f, 0.0f);
        }

        if (part.xLocal() != 0.0f || part.yLocal() != 0.0f || part.zLocal() != 0.0f) {
            poseStack.translate(part.xLocal(), part.yLocal(), part.zLocal());
        }

        // Flip Y from GUI (+Y down) to 3D block space (+Y up). Net determinant with orthoInvertY=true is +1.
        poseStack.scale(1.0f, -1.0f, 1.0f);

        if (part.blockXRot() != 0.0f || part.blockYRot() != 0.0f || part.blockZRot() != 0.0f) {
            float rx = part.rotOffX();
            float ry = part.rotOffY();
            float rz = part.rotOffZ();
            boolean hasPivot = rx != 0.0f || ry != 0.0f || rz != 0.0f;
            if (hasPivot) poseStack.translate(rx, ry, rz);
            if (part.blockZRot() != 0.0f) poseStack.rotateDegrees(Axis.ZP, part.blockZRot());
            if (part.blockXRot() != 0.0f) poseStack.rotateDegrees(Axis.XP, part.blockXRot());
            if (part.blockYRot() != 0.0f) poseStack.rotateDegrees(Axis.YP, part.blockYRot());
            if (hasPivot) poseStack.translate(-rx, -ry, -rz);
        }
    }

    private void renderPartModel(
            Minecraft mc,
            OalgoGuiBlockRenderState.Part part,
            PoseStack poseStack,
            SubmitNodeCollector collector) {
        BlockState blockState = part.state();
        BlockStateModel model = part.model();
        if (model == null) {
            model = mc.getModelManager().getBlockStateModelSet().get(blockState);
        }
        if (model == null) {
            return;
        }
        scratchParts.clear();
        model.collectParts(RandomSource.create(blockState.getSeed(BlockPos.ZERO)), scratchParts);
        if (scratchParts.isEmpty()) {
            return;
        }

        int[] tintLayers = resolveTintLayers(mc, blockState);
        int argbColor = part.argbColor();
        boolean translucent = model.hasMaterialFlag(MATERIAL_FLAG_TRANSLUCENT) || ARGB.alpha(argbColor) < 255;
        RenderType renderType = translucent ? Sheets.translucentBlockItemSheet() : Sheets.cutoutBlockItemSheet();

        List<BlockStateModelPart> submittedParts = List.copyOf(scratchParts);
        if (argbColor == 0xFFFFFFFF) {
            collector.submitBlockModel(
                    poseStack,
                    renderType,
                    submittedParts,
                    tintLayers,
                    LightCoordsUtil.FULL_BRIGHT,
                    OverlayTexture.NO_OVERLAY,
                    0);
        } else {
            collector.submitCustomGeometry(poseStack, renderType, (pose, consumer) ->
                    putTintedParts(submittedParts, pose, consumer, argbColor, tintLayers));
        }
    }

    private static int[] resolveTintLayers(Minecraft mc, BlockState blockState) {
        List<BlockTintSource> sources = mc.getBlockColors().getTintSources(blockState);
        if (sources == null || sources.isEmpty()) {
            return BlockModelRenderState.EMPTY_TINTS;
        }
        int n = sources.size();
        int[] tints = new int[n];
        for (int i = 0; i < n; i++) {
            BlockTintSource src = sources.get(i);
            tints[i] = src != null ? ARGB.opaque(src.color(blockState)) : 0xFFFFFFFF;
        }
        return tints;
    }

    private static void putTintedParts(
            List<BlockStateModelPart> parts,
            PoseStack.Pose pose,
            VertexConsumer consumer,
            int argbColor,
            int[] tintLayers) {
        QuadInstance qi = new QuadInstance();
        qi.setLightCoords(LightCoordsUtil.FULL_BRIGHT);
        qi.setOverlayCoords(OverlayTexture.NO_OVERLAY);
        for (int i = 0, n = parts.size(); i < n; i++) {
            BlockStateModelPart part = parts.get(i);
            for (int d = 0; d < DIRECTIONS.length; d++) {
                putQuadList(part.getQuads(DIRECTIONS[d]), pose, consumer, qi, argbColor, tintLayers);
            }
            putQuadList(part.getQuads(null), pose, consumer, qi, argbColor, tintLayers);
        }
    }

    private static void putQuadList(
            List<BakedQuad> quads,
            PoseStack.Pose pose,
            VertexConsumer consumer,
            QuadInstance qi,
            int argbColor,
            int[] tintLayers) {
        for (int i = 0, n = quads.size(); i < n; i++) {
            BakedQuad quad = quads.get(i);
            int tintIndex = quad.materialInfo().tintIndex();
            int color = (tintIndex >= 0 && tintIndex < tintLayers.length)
                    ? ARGB.multiply(argbColor, tintLayers[tintIndex])
                    : argbColor;
            qi.setColor(color);
            consumer.putBakedQuad(pose, quad, qi);
        }
    }

    private static void renderPartFluid(
            OalgoGuiBlockRenderState.Part part, PoseStack poseStack, SubmitNodeCollector collector) {
        FluidState fluidState = part.fluidState();
        if (fluidState == null || fluidState.isEmpty()) {
            return;
        }
        if (!fluidHandleResolved) {
            resolveFluidHandle();
        }
        Object hooks = catnipClientHooksInstance;
        MethodHandle mh = submitFullFluidStateHandle;
        if (hooks == null || mh == null) {
            return;
        }
        try {
            mh.invoke(hooks, poseStack, (OrderedSubmitNodeCollector) collector, fluidState);
        } catch (Throwable t) {
            if (LOGGED_FLUID_ERROR.compareAndSet(false, true)) {
                LOGGER.warn("Failed to submit GUI FluidState {} via Catnip ModClientHooksHelper", fluidState, t);
            }
        }
    }

    private static void resolveFluidHandle() {
        try {
            Class<?> cls = Class.forName("net.createmod.catnip.api.client.platform.ModClientHooksHelper");
            Object instance = cls.getField("INSTANCE").get(null);
            MethodHandle mh = MethodHandles.publicLookup().findVirtual(
                    cls,
                    "submitFullFluidState",
                    MethodType.methodType(
                            void.class, PoseStack.class, OrderedSubmitNodeCollector.class, FluidState.class));
            catnipClientHooksInstance = instance;
            submitFullFluidStateHandle = mh;
        } catch (Throwable t) {
            if (LOGGED_FLUID_ERROR.compareAndSet(false, true)) {
                LOGGER.warn("Could not resolve Catnip ModClientHooksHelper.submitFullFluidState", t);
            }
        } finally {
            fluidHandleResolved = true;
        }
    }

    @SuppressWarnings({"rawtypes", "unchecked"})
    private static void renderPartBlockEntity(
            Minecraft mc,
            OalgoGuiBlockRenderState.Part part,
            PoseStack poseStack,
            SubmitNodeCollector collector) {
        BlockEntityRenderState berState = part.blockEntityState();
        if (berState == null) {
            return;
        }
        BlockEntityRenderer renderer = mc.getBlockEntityRenderDispatcher().getRenderer(berState);
        if (renderer == null) {
            return;
        }
        try {
            renderer.submit(berState, poseStack, collector, new CameraRenderState());
        } catch (Throwable t) {
            if (LOGGED_BER_RENDER_ERROR.compareAndSet(false, true)) {
                LOGGER.warn("Failed to render GUI BlockEntityRenderState {}", berState.getClass().getName(), t);
            }
        }
    }
}
