package com.latexcraft.client.render;

import com.latexcraft.ModDataComponents;
import com.latexcraft.entity.LatexGooProjectileEntity;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.util.ARGB;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.joml.Quaternionf;

/**
 * Renders {@link LatexGooProjectileEntity} as a glossy, wobbling 3D liquid latex orb with a
 * velocity-aligned stretch and wet outer specular sheen.
 */
public class LatexGooProjectileRenderer
        extends EntityRenderer<LatexGooProjectileEntity, LatexGooProjectileRenderer.GooRenderState> {

    private static final float BASE_RADIUS = 0.20f;
    private static final int LAT_SEGMENTS = 6;
    private static final int LON_SEGMENTS = 8;
    private static final int QUAD_COUNT = LAT_SEGMENTS * LON_SEGMENTS;

    // Precomputed unit-sphere quad corners (4 vertices per quad) to guarantee zero per-frame allocs.
    private static final float[] SPHERE_VX = new float[QUAD_COUNT * 4];
    private static final float[] SPHERE_VY = new float[QUAD_COUNT * 4];
    private static final float[] SPHERE_VZ = new float[QUAD_COUNT * 4];
    private static final float[] SPHERE_U = new float[QUAD_COUNT * 4];
    private static final float[] SPHERE_V = new float[QUAD_COUNT * 4];

    static {
        int idx = 0;
        for (int lat = 0; lat < LAT_SEGMENTS; lat++) {
            double phi0 = Math.PI * lat / LAT_SEGMENTS;
            double phi1 = Math.PI * (lat + 1) / LAT_SEGMENTS;
            float v0 = (float) lat / LAT_SEGMENTS;
            float v1 = (float) (lat + 1) / LAT_SEGMENTS;

            float sinPhi0 = (float) Math.sin(phi0);
            float cosPhi0 = (float) Math.cos(phi0);
            float sinPhi1 = (float) Math.sin(phi1);
            float cosPhi1 = (float) Math.cos(phi1);

            for (int lon = 0; lon < LON_SEGMENTS; lon++) {
                double theta0 = (Math.PI * 2.0 * lon) / LON_SEGMENTS;
                double theta1 = (Math.PI * 2.0 * (lon + 1)) / LON_SEGMENTS;
                float u0 = (float) lon / LON_SEGMENTS;
                float u1 = (float) (lon + 1) / LON_SEGMENTS;

                float sinT0 = (float) Math.sin(theta0);
                float cosT0 = (float) Math.cos(theta0);
                float sinT1 = (float) Math.sin(theta1);
                float cosT1 = (float) Math.cos(theta1);

                // Quad winding outward: (lat0, lon0), (lat1, lon0), (lat1, lon1), (lat0, lon1)
                setCorner(idx++, sinPhi0 * cosT0, cosPhi0, sinPhi0 * sinT0, u0, v0);
                setCorner(idx++, sinPhi1 * cosT0, cosPhi1, sinPhi1 * sinT0, u0, v1);
                setCorner(idx++, sinPhi1 * cosT1, cosPhi1, sinPhi1 * sinT1, u1, v1);
                setCorner(idx++, sinPhi0 * cosT1, cosPhi0, sinPhi0 * sinT1, u1, v0);
            }
        }
    }

    private static void setCorner(int index, float x, float y, float z, float u, float v) {
        SPHERE_VX[index] = x;
        SPHERE_VY[index] = y;
        SPHERE_VZ[index] = z;
        SPHERE_U[index] = u;
        SPHERE_V[index] = v;
    }

    private final Quaternionf scratchRotation = new Quaternionf();

    public LatexGooProjectileRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.16f;
        this.shadowStrength = 0.45f;
    }

    @Override
    public GooRenderState createRenderState() {
        return new GooRenderState();
    }

    @Override
    public void extractRenderState(LatexGooProjectileEntity entity, GooRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.colorArgb = ModDataComponents.normalizeArgb(entity.getGooColorArgb());
        state.wobblePhase = entity.getWobblePhase(partialTick);

        Vec3 velocity = entity.getDeltaMovement();
        double speed = velocity.length();
        state.velocityStretch = (float) Math.clamp(speed * 0.42, 0.0, 0.55);
        if (speed > 1.0e-4) {
            state.yawRad = (float) Math.atan2(velocity.x, velocity.z);
            double horiz = Math.hypot(velocity.x, velocity.z);
            state.pitchRad = (float) Math.atan2(-velocity.y, horiz);
        } else {
            state.yawRad = 0.0f;
            state.pitchRad = 0.0f;
        }
    }

    @Override
    public void submit(
            GooRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        ProceduralLatexTextures.ensureRegistered();

        float phase = state.wobblePhase;
        float stretch = state.velocityStretch;
        float sx = BASE_RADIUS * computeWobbleScale(phase, 0) * (1.0f - stretch * 0.25f);
        float sy = BASE_RADIUS * computeWobbleScale(phase, 1) * (1.0f - stretch * 0.25f);
        float sz = BASE_RADIUS * computeWobbleScale(phase, 2) * (1.0f + stretch);

        int baseColor = ARGB.color(238, ARGB.red(state.colorArgb), ARGB.green(state.colorArgb), ARGB.blue(state.colorArgb));
        int sheenColor = ARGB.color(115, 245, 250, 255);
        int light = state.lightCoords;

        poseStack.pushPose();
        poseStack.translate(0.0f, BASE_RADIUS * 0.65f, 0.0f);
        poseStack.rotate(scratchRotation.rotationYXZ(state.yawRad, state.pitchRad, phase * 0.35f));

        // Core glossy liquid latex orb
        poseStack.pushPose();
        poseStack.scale(sx, sy, sz);
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entityTranslucent(ProceduralLatexTextures.GOO_ORB),
                (pose, consumer) -> emitUnitSphere(pose, consumer, baseColor, light)
        );
        poseStack.popPose();

        // Outer wet specular coat so even black goo glistens clearly
        poseStack.pushPose();
        poseStack.scale(sx * 1.07f, sy * 1.07f, sz * 1.07f);
        collector.order(1).submitCustomGeometry(
                poseStack,
                RenderTypes.entityTranslucent(ProceduralLatexTextures.GOO_ORB),
                (pose, consumer) -> emitUnitSphere(pose, consumer, sheenColor, light)
        );
        poseStack.popPose();

        poseStack.popPose();
        super.submit(state, poseStack, collector, cameraRenderState);
    }

    private static void emitUnitSphere(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            int argb,
            int packedLight
    ) {
        int a = ARGB.alpha(argb);
        int r = ARGB.red(argb);
        int g = ARGB.green(argb);
        int b = ARGB.blue(argb);
        Matrix4f mat = pose.pose();

        for (int i = 0; i < SPHERE_VX.length; i++) {
            float vx = SPHERE_VX[i];
            float vy = SPHERE_VY[i];
            float vz = SPHERE_VZ[i];
            consumer.addVertex(mat, vx, vy, vz)
                    .setColor(r, g, b, a)
                    .setUv(SPHERE_U[i], SPHERE_V[i])
                    .setOverlay(OverlayTexture.NO_OVERLAY)
                    .setLight(packedLight)
                    .setNormal(pose, vx, vy, vz);
        }
    }

    /**
     * Pure-Java harmonic volume-preserving wobble scale factor along axis {@code 0=X, 1=Y, 2=Z}.
     */
    public static float computeWobbleScale(float wobblePhase, int axis) {
        if (!Float.isFinite(wobblePhase)) {
            return 1.0f;
        }
        return switch (axis) {
            case 0 -> 1.0f + 0.14f * (float) Math.sin(wobblePhase);
            case 1 -> 1.0f + 0.14f * (float) Math.cos(wobblePhase * 1.25f);
            default -> 1.0f - 0.10f * (float) Math.sin(wobblePhase * 1.15f + 0.7f);
        };
    }

    public static final class GooRenderState extends EntityRenderState {
        public int colorArgb = ModDataComponents.DEFAULT_LATEX_COLOR;
        public float wobblePhase;
        public float velocityStretch;
        public float yawRad;
        public float pitchRad;
    }
}
