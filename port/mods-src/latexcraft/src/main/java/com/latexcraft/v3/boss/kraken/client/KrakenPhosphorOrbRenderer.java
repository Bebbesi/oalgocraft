package com.latexcraft.v3.boss.kraken.client;

import com.latexcraft.v3.boss.kraken.KrakenEmpressMath;
import com.latexcraft.v3.boss.kraken.KrakenPhosphorOrbEntity;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.resources.Identifier;
import net.minecraft.util.ARGB;
import net.minecraft.util.LightCoordsUtil;
import org.joml.Matrix4f;
import org.joml.Quaternionf;

/**
 * MC 26.4 {@link EntityRenderer} for {@link KrakenPhosphorOrbEntity}: renders a luminous
 * double-shell pulsing cyan-violet bioluminescent phosphor sphere with zero per-frame allocations.
 */
public final class KrakenPhosphorOrbRenderer
        extends EntityRenderer<KrakenPhosphorOrbEntity, KrakenPhosphorOrbRenderer.OrbRenderState> {

    public static final Identifier ORB_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + KrakenEmpressMath.PHOSPHOR_ORB_ENTITY_ID + ".png");

    private static final RenderType ORB_RENDER_TYPE = RenderTypes.entityTranslucentEmissive(ORB_TEXTURE);

    private static final float BASE_RADIUS = 0.32F;
    private static final int LAT_SEGMENTS = 6;
    private static final int LON_SEGMENTS = 8;
    private static final int QUAD_COUNT = LAT_SEGMENTS * LON_SEGMENTS;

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

    public KrakenPhosphorOrbRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.22F;
        this.shadowStrength = 0.35F;
    }

    @Override
    public OrbRenderState createRenderState() {
        return new OrbRenderState();
    }

    @Override
    public void extractRenderState(KrakenPhosphorOrbEntity entity, OrbRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.pulsePhase = entity.getPulsePhase(partialTick);
        state.powerScale = entity.getPowerScale();
    }

    @Override
    public void submit(
            OrbRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState) {
        float phase = state.pulsePhase;
        float pulse = 0.90F + 0.14F * (float) Math.sin(phase * 1.4F);
        float radius = BASE_RADIUS * state.powerScale * pulse;

        int coreColor = ARGB.color(242, 110, 245, 255);
        int haloColor = ARGB.color(130, 198, 108, 255);

        poseStack.pushPose();
        poseStack.translate(0.0F, BASE_RADIUS, 0.0F);
        poseStack.rotate(scratchRotation.rotationYXZ(phase * 0.65F, phase * 0.40F, phase * 0.25F));

        // Inner neon-cyan phosphor core
        poseStack.pushPose();
        poseStack.scale(radius, radius, radius);
        collector.submitCustomGeometry(
                poseStack,
                ORB_RENDER_TYPE,
                (pose, consumer) -> emitUnitSphere(pose, consumer, coreColor)
        );
        poseStack.popPose();

        // Outer translucent violet aura shell
        poseStack.pushPose();
        poseStack.scale(radius * 1.38F, radius * 1.38F, radius * 1.38F);
        collector.order(1).submitCustomGeometry(
                poseStack,
                ORB_RENDER_TYPE,
                (pose, consumer) -> emitUnitSphere(pose, consumer, haloColor)
        );
        poseStack.popPose();

        poseStack.popPose();
        super.submit(state, poseStack, collector, cameraRenderState);
    }

    private static void emitUnitSphere(PoseStack.Pose pose, VertexConsumer consumer, int argb) {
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
                    .setLight(LightCoordsUtil.FULL_BRIGHT)
                    .setNormal(pose, vx, vy, vz);
        }
    }

    public static final class OrbRenderState extends EntityRenderState {
        public float pulsePhase;
        public float powerScale = 1.0F;
    }
}
