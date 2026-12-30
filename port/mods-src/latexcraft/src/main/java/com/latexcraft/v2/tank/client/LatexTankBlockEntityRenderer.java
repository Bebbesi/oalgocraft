package com.latexcraft.v2.tank.client;

import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v2.LatexV2Contracts.TankLiquidType;
import com.latexcraft.v2.tank.LatexTankBlock;
import com.latexcraft.v2.tank.LatexTankBlockEntity;
import com.latexcraft.v2.tank.LatexTankTier;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderer;
import net.minecraft.client.renderer.blockentity.BlockEntityRendererProvider;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.feature.ModelFeatureRenderer;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.util.ARGB;
import net.minecraft.util.Mth;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix3f;
import org.joml.Matrix4f;
import org.joml.Vector3f;
import org.jspecify.annotations.Nullable;

/**
 * MC 26.4 {@link BlockEntityRenderer} rendering a smooth glossy animated cylindrical liquid column
 * inside {@link LatexTankBlockEntity} glass tanks (Small / Medium / Large / Giant).
 *
 * <p>Uses the MC 26.4 two-parameter {@code BlockEntityRenderer<T, S>} + {@link SubmitNodeCollector}
 * pipeline. Registered on {@code Dist.CLIENT} by {@code w5-int-registries} via
 * {@code DependentDeferredRegister.createBlockEntityRenderers(ModIds.MOD_ID)}.
 */
public class LatexTankBlockEntityRenderer
        implements BlockEntityRenderer<LatexTankBlockEntity, LatexTankBlockEntityRenderer.TankRenderState> {

    private static final int CYLINDER_SEGMENTS = 12;
    private static final float[] RING_COS = new float[CYLINDER_SEGMENTS + 1];
    private static final float[] RING_SIN = new float[CYLINDER_SEGMENTS + 1];
    private static final float[] TOP_Y_SCRATCH = new float[CYLINDER_SEGMENTS + 1];
    private static final Vector3f NORMAL_SCRATCH = new Vector3f();

    static {
        for (int i = 0; i <= CYLINDER_SEGMENTS; i++) {
            double angle = (2.0 * Math.PI * i) / CYLINDER_SEGMENTS;
            RING_COS[i] = (float) Math.cos(angle);
            RING_SIN[i] = (float) Math.sin(angle);
        }
    }

    public LatexTankBlockEntityRenderer(BlockEntityRendererProvider.Context context) {
        // Context retained for standard BlockEntityRendererProvider::new signature.
    }

    @Override
    public TankRenderState createRenderState() {
        return new TankRenderState();
    }

    @Override
    public void extractRenderState(
            LatexTankBlockEntity blockEntity,
            TankRenderState state,
            float partialTick,
            Vec3 cameraPos,
            ModelFeatureRenderer.@Nullable CrumblingOverlay breakProgress
    ) {
        BlockEntityRenderer.super.extractRenderState(blockEntity, state, partialTick, cameraPos, breakProgress);
        LatexTankBlockEntity controller = blockEntity.getController();
        state.tier = blockEntity.getTier();
        state.liquidType = controller.getDirectLiquidType();
        state.fillRatio = state.tier.fillRatio(controller.getDirectFillAmount());
        state.colorArgb = state.liquidType.argbColor();

        Level level = blockEntity.getLevel();
        state.animTime = (level != null ? level.getGameTime() : 0L) + partialTick;
        if (level != null) {
            state.part = blockEntity.getBlockState().hasProperty(LatexTankBlock.PART)
                    ? blockEntity.getBlockState().getValue(LatexTankBlock.PART)
                    : LatexTankBlock.TankPart.SINGLE;
        } else {
            state.part = LatexTankBlock.TankPart.SINGLE;
        }
    }

    @Override
    public void submit(
            TankRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        if (state.fillRatio <= 0.001f || state.liquidType == null || !state.liquidType.isFilled()) {
            return;
        }
        ProceduralLatexTextures.ensureRegistered();

        float minY = (state.part == LatexTankBlock.TankPart.SINGLE || state.part == LatexTankBlock.TankPart.BOTTOM)
                ? state.tier.minLiquidY()
                : 0.0f;
        float maxY = (state.part == LatexTankBlock.TankPart.SINGLE || state.part == LatexTankBlock.TankPart.TOP)
                ? state.tier.maxLiquidY()
                : 1.0f;
        float topY = Mth.lerp(state.fillRatio, minY, maxY);
        if (topY <= minY + 0.005f) {
            return;
        }

        float radius = state.tier.innerRadiusBlocks();
        int packedLight = state.lightCoords;
        int baseArgb = state.colorArgb;
        float animTime = state.animTime;
        boolean drawTopCap = (state.part == LatexTankBlock.TankPart.SINGLE || state.part == LatexTankBlock.TankPart.TOP
                || state.fillRatio < 0.99f);

        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entityTranslucent(ProceduralLatexTextures.CORD_BASE),
                (pose, consumer) -> emitGlossyLiquidColumn(
                        pose, consumer, radius, minY, topY, baseArgb, packedLight, animTime, drawTopCap
                )
        );
    }

    private static void emitGlossyLiquidColumn(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float radius,
            float minY,
            float topY,
            int argb,
            int packedLight,
            float animTime,
            boolean drawTopCap
    ) {
        Matrix4f mat = pose.pose();
        Matrix3f normMat = pose.normal();
        int baseA = Math.max(215, ARGB.alpha(argb));
        int baseR = ARGB.red(argb);
        int baseG = ARGB.green(argb);
        int baseB = ARGB.blue(argb);

        float cx = 0.5f;
        float cz = 0.5f;
        float vScroll = (animTime * 0.015f) % 1.0f;
        float vTop = vScroll + (topY - minY);
        float ripplePhase = animTime * 0.10f;
        float glintPhase = animTime * 0.04f;

        // Precompute meniscus wave height once per vertex (13 trig calls instead of 48).
        for (int i = 0; i <= CYLINDER_SEGMENTS; i++) {
            TOP_Y_SCRATCH[i] = Math.min(0.98f, topY + Mth.sin(ripplePhase + i * 0.75f) * 0.008f);
        }

        // 1. Cylindrical side wall with animated glossy specular highlight band
        for (int i = 0; i < CYLINDER_SEGMENTS; i++) {
            int j = i + 1;
            float c0 = RING_COS[i];
            float s0 = RING_SIN[i];
            float c1 = RING_COS[j];
            float s1 = RING_SIN[j];

            float x0 = cx + c0 * radius;
            float z0 = cz + s0 * radius;
            float x1 = cx + c1 * radius;
            float z1 = cz + s1 * radius;

            float ty0 = TOP_Y_SCRATCH[i];
            float ty1 = TOP_Y_SCRATCH[j];

            // Subtle directional specular glint rotating gently around the glossy latex surface
            float glint = 0.5f + 0.5f * Mth.sin(glintPhase + i * 0.52f);
            float boost = 0.06f + glint * 0.16f;
            int r = Math.min(255, (int) (baseR + (255 - baseR) * boost));
            int g = Math.min(255, (int) (baseG + (255 - baseG) * boost));
            int b = Math.min(255, (int) (baseB + (255 - baseB) * boost));

            normMat.transform((c0 + c1) * 0.5f, 0.0f, (s0 + s1) * 0.5f, NORMAL_SCRATCH);
            float tnx = NORMAL_SCRATCH.x;
            float tny = NORMAL_SCRATCH.y;
            float tnz = NORMAL_SCRATCH.z;
            float u0 = i / (float) CYLINDER_SEGMENTS;
            float u1 = j / (float) CYLINDER_SEGMENTS;

            consumer.addVertex(mat, x0, minY, z0)
                    .setColor(r, g, b, baseA)
                    .setUv(u0, vScroll)
                    .setOverlay(OverlayTexture.NO_OVERLAY)
                    .setLight(packedLight)
                    .setNormal(tnx, tny, tnz);
            consumer.addVertex(mat, x1, minY, z1)
                    .setColor(r, g, b, baseA)
                    .setUv(u1, vScroll)
                    .setOverlay(OverlayTexture.NO_OVERLAY)
                    .setLight(packedLight)
                    .setNormal(tnx, tny, tnz);
            consumer.addVertex(mat, x1, ty1, z1)
                    .setColor(r, g, b, baseA)
                    .setUv(u1, vTop)
                    .setOverlay(OverlayTexture.NO_OVERLAY)
                    .setLight(packedLight)
                    .setNormal(tnx, tny, tnz);
            consumer.addVertex(mat, x0, ty0, z0)
                    .setColor(r, g, b, baseA)
                    .setUv(u0, vTop)
                    .setOverlay(OverlayTexture.NO_OVERLAY)
                    .setLight(packedLight)
                    .setNormal(tnx, tny, tnz);
        }

        // 2. Glossy top surface disk packed as 6 two-segment quads (50% fewer vertices than 12 degenerate quads)
        if (drawTopCap) {
            int topR = Math.min(255, (int) (baseR + (255 - baseR) * 0.22f));
            int topG = Math.min(255, (int) (baseG + (255 - baseG) * 0.22f));
            int topB = Math.min(255, (int) (baseB + (255 - baseB) * 0.22f));
            float centerY = Math.min(0.98f, topY + Mth.sin(animTime * 0.12f) * 0.006f);
            normMat.transform(0.0f, 1.0f, 0.0f, NORMAL_SCRATCH);
            float tnx = NORMAL_SCRATCH.x;
            float tny = NORMAL_SCRATCH.y;
            float tnz = NORMAL_SCRATCH.z;

            for (int i = 0; i < CYLINDER_SEGMENTS; i += 2) {
                int mid = i + 1;
                int j = i + 2;
                float x0 = cx + RING_COS[i] * radius;
                float z0 = cz + RING_SIN[i] * radius;
                float x1 = cx + RING_COS[mid] * radius;
                float z1 = cz + RING_SIN[mid] * radius;
                float x2 = cx + RING_COS[j] * radius;
                float z2 = cz + RING_SIN[j] * radius;

                consumer.addVertex(mat, cx, centerY, cz)
                        .setColor(topR, topG, topB, baseA)
                        .setUv(0.5f, 0.5f)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(packedLight)
                        .setNormal(tnx, tny, tnz);
                consumer.addVertex(mat, x0, TOP_Y_SCRATCH[i], z0)
                        .setColor(topR, topG, topB, baseA)
                        .setUv(0.5f + RING_COS[i] * 0.5f, 0.5f + RING_SIN[i] * 0.5f)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(packedLight)
                        .setNormal(tnx, tny, tnz);
                consumer.addVertex(mat, x1, TOP_Y_SCRATCH[mid], z1)
                        .setColor(topR, topG, topB, baseA)
                        .setUv(0.5f + RING_COS[mid] * 0.5f, 0.5f + RING_SIN[mid] * 0.5f)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(packedLight)
                        .setNormal(tnx, tny, tnz);
                consumer.addVertex(mat, x2, TOP_Y_SCRATCH[j], z2)
                        .setColor(topR, topG, topB, baseA)
                        .setUv(0.5f + RING_COS[j] * 0.5f, 0.5f + RING_SIN[j] * 0.5f)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(packedLight)
                        .setNormal(tnx, tny, tnz);
            }
        }
    }

    /** Extracted per-frame render state for {@link LatexTankBlockEntityRenderer}. */
    public static final class TankRenderState extends BlockEntityRenderState {
        public LatexTankTier tier = LatexTankTier.SMALL;
        public TankLiquidType liquidType = TankLiquidType.EMPTY;
        public float fillRatio = 0.0f;
        public int colorArgb = 0;
        public float animTime = 0.0f;
        public LatexTankBlock.TankPart part = LatexTankBlock.TankPart.SINGLE;
    }
}
