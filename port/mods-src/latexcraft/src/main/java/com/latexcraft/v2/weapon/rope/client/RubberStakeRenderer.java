package com.latexcraft.v2.weapon.rope.client;

import com.latexcraft.client.render.LatexLeashRenderer;
import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.weapon.rope.RopeStakeMath;
import com.latexcraft.v2.weapon.rope.RubberStakeEntity;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.core.BlockPos;
import net.minecraft.util.ARGB;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.joml.Quaternionf;

/**
 * Renders {@link RubberStakeEntity} as an angled industrial steel ground-anchor stake driven into
 * the terrain AND draws a taut, visibly quivering glossy-black latex cord connecting the stake's
 * bolted eye-ring collar directly to the bound enemy's torso/limbs!
 */
public class RubberStakeRenderer
        extends EntityRenderer<RubberStakeEntity, RubberStakeRenderer.StakeRenderState> {

    private static final int CORD_SEGMENTS = 12;
    private static final float CORD_RADIUS = 0.026f;
    private static final float CLASP_RADIUS = 0.038f;

    // 4-sided diamond cylindrical cross-section with glossy specular face highlights
    private static final float DIAG = 0.70710678f;
    private static final float[] RING_COS = {DIAG, -DIAG, -DIAG, DIAG};
    private static final float[] RING_SIN = {DIAG, DIAG, -DIAG, -DIAG};
    private static final float[] RING_U = {0.0f, 0.25f, 0.50f, 0.75f, 1.0f};
    private static final float[] FACE_SPECULAR = {0.38f, 0.20f, 0.02f, 0.12f};

    // Render-thread scratch arrays to avoid per-frame allocations
    private final float[] ptsX = new float[CORD_SEGMENTS + 1];
    private final float[] ptsY = new float[CORD_SEGMENTS + 1];
    private final float[] ptsZ = new float[CORD_SEGMENTS + 1];
    private final float[] sideX = new float[CORD_SEGMENTS + 1];
    private final float[] sideY = new float[CORD_SEGMENTS + 1];
    private final float[] sideZ = new float[CORD_SEGMENTS + 1];
    private final float[] upX = new float[CORD_SEGMENTS + 1];
    private final float[] upY = new float[CORD_SEGMENTS + 1];
    private final float[] upZ = new float[CORD_SEGMENTS + 1];
    private final int[] segLight = new int[CORD_SEGMENTS + 1];

    private final Quaternionf scratchRot = new Quaternionf();
    private final BlockPos.MutableBlockPos scratchLightPos = new BlockPos.MutableBlockPos();

    public RubberStakeRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.20f;
        this.shadowStrength = 0.5f;
    }

    @Override
    protected boolean affectedByCulling(RubberStakeEntity entity) {
        // Keep rendering whenever bound to a target so taut cords never clip out near frustum edges
        return entity.getBoundTargetEntityId() < 0;
    }

    @Override
    public StakeRenderState createRenderState() {
        return new StakeRenderState();
    }

    @Override
    public void extractRenderState(
            RubberStakeEntity entity,
            StakeRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.yawDeg = entity.getYRot();
        state.outwardTiltDeg = entity.getOutwardTiltDeg();
        state.stakeIndex = entity.getStakeIndex();
        state.totalStakes = entity.getTotalStakes();
        state.hasCord = false;

        int targetId = entity.getBoundTargetEntityId();
        if (targetId < 0) {
            return;
        }
        Entity target = entity.level().getEntity(targetId);
        if (target == null || !target.isAlive()) {
            return;
        }

        Vec3 stakePos = entity.getPosition(partialTick);
        Vec3 targetPos = target.getPosition(partialTick);
        double[] attach = RopeStakeMath.computeTargetAttachOffset(
                state.stakeIndex,
                state.totalStakes,
                target.getBbWidth(),
                target.getBbHeight()
        );

        double endWorldX = targetPos.x + attach[0];
        double endWorldY = targetPos.y + attach[1];
        double endWorldZ = targetPos.z + attach[2];

        // Compute stake eye-ring offset accounting for outward tilt away from the bound target
        double yawRad = Math.toRadians(state.yawDeg);
        double tiltRad = Math.toRadians(state.outwardTiltDeg);
        double forwardX = -Math.sin(yawRad);
        double forwardZ = Math.cos(yawRad);
        double eyeHeight = RopeStakeMath.STAKE_EYE_HEIGHT_OFFSET;
        double backShift = Math.sin(tiltRad) * eyeHeight;

        state.cordStartRelX = (float) (-forwardX * backShift);
        state.cordStartRelY = (float) (Math.cos(tiltRad) * eyeHeight);
        state.cordStartRelZ = (float) (-forwardZ * backShift);

        state.cordEndRelX = (float) (endWorldX - stakePos.x);
        state.cordEndRelY = (float) (endWorldY - stakePos.y);
        state.cordEndRelZ = (float) (endWorldZ - stakePos.z);

        double dx = state.cordEndRelX - state.cordStartRelX;
        double dy = state.cordEndRelY - state.cordStartRelY;
        double dz = state.cordEndRelZ - state.cordStartRelZ;
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (!Double.isFinite(dist) || dist < 1.0e-3) {
            return;
        }

        double tensionRatio = dist / RopeStakeMath.DEFAULT_RING_RADIUS;
        state.cordSag = (float) RopeStakeMath.computeTautCordSag(dist, RopeStakeMath.DEFAULT_RING_RADIUS);
        state.quiverAmp = (float) RopeStakeMath.computeQuiverAmplitude(tensionRatio);
        state.quiverPhase = (entity.tickCount + partialTick) * 1.25f + state.stakeIndex * 1.618f;

        scratchLightPos.set(Mth.floor(endWorldX), Mth.floor(endWorldY), Mth.floor(endWorldZ));
        state.targetLightCoords = LightCoordsUtil.getLightCoords(entity.level(), scratchLightPos);
        state.hasCord = true;
    }

    @Override
    public void submit(
            StakeRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        ProceduralLatexTextures.ensureRegistered();
        int stakeLight = state.lightCoords;

        // 1. Angled industrial steel ground-anchor stake (tilted outward away from bound target)
        poseStack.pushPose();
        float yawRad = (float) Math.toRadians(-state.yawDeg);
        float tiltRad = (float) Math.toRadians(-state.outwardTiltDeg);
        poseStack.rotate(scratchRot.rotationYXZ(yawRad, tiltRad, 0.0f));

        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL),
                (pose, consumer) -> emitSteelStakeGeometry(pose, consumer, stakeLight)
        );
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                (pose, consumer) -> emitStakeRubberWrap(pose, consumer, stakeLight)
        );
        poseStack.popPose();

        // 2. Taut stretched glossy-black latex cord connecting stake eye-ring -> bound entity torso/limbs
        if (state.hasCord) {
            collector.submitCustomGeometry(
                    poseStack,
                    RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                    (pose, consumer) -> emitTautQuiveringCord(pose, consumer, state)
            );
            collector.submitCustomGeometry(
                    poseStack,
                    RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL),
                    (pose, consumer) -> {
                        emitSmallCube(
                                pose, consumer,
                                state.cordStartRelX, state.cordStartRelY, state.cordStartRelZ,
                                CLASP_RADIUS, 210, 218, 228, stakeLight
                        );
                        emitSmallCube(
                                pose, consumer,
                                state.cordEndRelX, state.cordEndRelY, state.cordEndRelZ,
                                CLASP_RADIUS * 0.9f, 210, 218, 228, state.targetLightCoords
                        );
                    }
            );
        }

        super.submit(state, poseStack, collector, cameraRenderState);
    }

    private static void emitSteelStakeGeometry(PoseStack.Pose pose, VertexConsumer consumer, int light) {
        // Tapered ground spike driven into earth
        emitBox(pose, consumer, -0.045f, -0.08f, -0.045f, 0.045f, 0.14f, 0.045f, 130, 138, 148, light);
        // Main ribbed gunmetal shaft
        emitBox(pose, consumer, -0.068f, 0.12f, -0.068f, 0.068f, 0.62f, 0.068f, 168, 176, 188, light);
        // Lower reinforcement flange
        emitBox(pose, consumer, -0.095f, 0.18f, -0.095f, 0.095f, 0.24f, 0.095f, 145, 152, 164, light);
        // Bolted steel eye-ring collar (around Y = 0.54)
        emitBox(pose, consumer, -0.105f, 0.49f, -0.105f, 0.105f, 0.58f, 0.105f, 198, 206, 218, light);
        // Front eye-ring D-loop facing +Z toward bound target
        emitBox(pose, consumer, -0.055f, 0.50f, 0.095f, 0.055f, 0.57f, 0.165f, 224, 232, 242, light);
        // Heavy hammered top impact cap
        emitBox(pose, consumer, -0.115f, 0.62f, -0.115f, 0.115f, 0.70f, 0.115f, 212, 220, 230, light);
    }

    private static void emitStakeRubberWrap(PoseStack.Pose pose, VertexConsumer consumer, int light) {
        // Glossy black latex cord tightly wound around the eye-ring collar
        emitBox(pose, consumer, -0.112f, 0.505f, -0.112f, 0.112f, 0.565f, 0.112f, 24, 27, 34, light);
        // Bright specular rubber sheen strip on collar wrap
        emitBox(pose, consumer, -0.055f, 0.562f, -0.055f, 0.055f, 0.574f, 0.118f, 118, 132, 150, light);
    }

    private void emitTautQuiveringCord(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            StakeRenderState state
    ) {
        int startBlock = LightCoordsUtil.block(state.lightCoords);
        int startSky = LightCoordsUtil.sky(state.lightCoords);
        int endBlock = LightCoordsUtil.block(state.targetLightCoords);
        int endSky = LightCoordsUtil.sky(state.targetLightCoords);

        for (int i = 0; i <= CORD_SEGMENTS; i++) {
            float t = i / (float) CORD_SEGMENTS;
            ptsX[i] = Mth.lerp(t, state.cordStartRelX, state.cordEndRelX);
            ptsY[i] = (float) RopeStakeMath.sampleTautCordY(
                    state.cordStartRelY,
                    state.cordEndRelY,
                    t,
                    state.cordSag,
                    state.quiverPhase,
                    state.quiverAmp
            );
            ptsZ[i] = Mth.lerp(t, state.cordStartRelZ, state.cordEndRelZ);

            int bLight = (int) Mth.lerp(t, startBlock, endBlock);
            int sLight = (int) Mth.lerp(t, startSky, endSky);
            segLight[i] = LightCoordsUtil.pack(bLight, sLight);
        }

        // Compute orthonormal frames along the cord
        for (int i = 0; i <= CORD_SEGMENTS; i++) {
            int prev = Math.max(0, i - 1);
            int next = Math.min(CORD_SEGMENTS, i + 1);
            float tx = ptsX[next] - ptsX[prev];
            float ty = ptsY[next] - ptsY[prev];
            float tz = ptsZ[next] - ptsZ[prev];
            float tLen = (float) Math.sqrt(tx * tx + ty * ty + tz * tz);
            if (tLen < 1.0e-5f) {
                tx = 0.0f;
                ty = 1.0f;
                tz = 0.0f;
            } else {
                tx /= tLen;
                ty /= tLen;
                tz /= tLen;
            }

            float refY = Math.abs(ty) < 0.92f ? 1.0f : 0.0f;
            float refZ = Math.abs(ty) < 0.92f ? 0.0f : 1.0f;
            float rx = ty * refZ - tz * refY;
            float ry = -tx * refZ;
            float rz = tx * refY;
            float rLen = (float) Math.sqrt(rx * rx + ry * ry + rz * rz);
            if (rLen < 1.0e-5f) {
                rx = 1.0f;
                ry = 0.0f;
                rz = 0.0f;
            } else {
                rx /= rLen;
                ry /= rLen;
                rz /= rLen;
            }

            sideX[i] = rx;
            sideY[i] = ry;
            sideZ[i] = rz;
            upX[i] = ry * tz - rz * ty;
            upY[i] = rz * tx - rx * tz;
            upZ[i] = rx * ty - ry * tx;
        }

        Matrix4f mat = pose.pose();
        int baseArgb = LatexV2Contracts.COLOR_BLACK_LATEX_ARGB;

        for (int face = 0; face < 4; face++) {
            int nextFace = (face + 1) & 3;
            float c0 = RING_COS[face];
            float s0 = RING_SIN[face];
            float c1 = RING_COS[nextFace];
            float s1 = RING_SIN[nextFace];
            float u0 = RING_U[face];
            float u1 = RING_U[face + 1];

            int faceColor = LatexLeashRenderer.computeCordSpecularColor(baseArgb, FACE_SPECULAR[face]);
            int fr = ARGB.red(faceColor);
            int fg = ARGB.green(faceColor);
            int fb = ARGB.blue(faceColor);

            float nCos = (c0 + c1) * 0.5f;
            float nSin = (s0 + s1) * 0.5f;

            for (int i = 0; i < CORD_SEGMENTS; i++) {
                int j = i + 1;
                float v0 = i * 0.5f;
                float v1 = j * 0.5f;

                float ax0 = ptsX[i] + (sideX[i] * c0 + upX[i] * s0) * CORD_RADIUS;
                float ay0 = ptsY[i] + (sideY[i] * c0 + upY[i] * s0) * CORD_RADIUS;
                float az0 = ptsZ[i] + (sideZ[i] * c0 + upZ[i] * s0) * CORD_RADIUS;

                float ax1 = ptsX[i] + (sideX[i] * c1 + upX[i] * s1) * CORD_RADIUS;
                float ay1 = ptsY[i] + (sideY[i] * c1 + upY[i] * s1) * CORD_RADIUS;
                float az1 = ptsZ[i] + (sideZ[i] * c1 + upZ[i] * s1) * CORD_RADIUS;

                float bx1 = ptsX[j] + (sideX[j] * c1 + upX[j] * s1) * CORD_RADIUS;
                float by1 = ptsY[j] + (sideY[j] * c1 + upY[j] * s1) * CORD_RADIUS;
                float bz1 = ptsZ[j] + (sideZ[j] * c1 + upZ[j] * s1) * CORD_RADIUS;

                float bx0 = ptsX[j] + (sideX[j] * c0 + upX[j] * s0) * CORD_RADIUS;
                float by0 = ptsY[j] + (sideY[j] * c0 + upY[j] * s0) * CORD_RADIUS;
                float bz0 = ptsZ[j] + (sideZ[j] * c0 + upZ[j] * s0) * CORD_RADIUS;

                float nx = sideX[i] * nCos + upX[i] * nSin;
                float ny = sideY[i] * nCos + upY[i] * nSin;
                float nz = sideZ[i] * nCos + upZ[i] * nSin;
                float nLen = (float) Math.sqrt(nx * nx + ny * ny + nz * nz);
                if (nLen > 1.0e-5f) {
                    nx /= nLen;
                    ny /= nLen;
                    nz /= nLen;
                } else {
                    nx = 0.0f;
                    ny = 1.0f;
                    nz = 0.0f;
                }

                int light0 = segLight[i];
                int light1 = segLight[j];

                consumer.addVertex(mat, ax0, ay0, az0)
                        .setColor(fr, fg, fb, 255)
                        .setUv(u0, v0)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(light0)
                        .setNormal(pose, nx, ny, nz);
                consumer.addVertex(mat, ax1, ay1, az1)
                        .setColor(fr, fg, fb, 255)
                        .setUv(u1, v0)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(light0)
                        .setNormal(pose, nx, ny, nz);
                consumer.addVertex(mat, bx1, by1, bz1)
                        .setColor(fr, fg, fb, 255)
                        .setUv(u1, v1)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(light1)
                        .setNormal(pose, nx, ny, nz);
                consumer.addVertex(mat, bx0, by0, bz0)
                        .setColor(fr, fg, fb, 255)
                        .setUv(u0, v1)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(light1)
                        .setNormal(pose, nx, ny, nz);
            }
        }
    }

    private static void emitSmallCube(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float cx, float cy, float cz,
            float r,
            int cr, int cg, int cb,
            int light
    ) {
        emitBox(pose, consumer, cx - r, cy - r, cz - r, cx + r, cy + r, cz + r, cr, cg, cb, light);
    }

    private static void emitBox(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float x0, float y0, float z0,
            float x1, float y1, float z1,
            int r, int g, int b,
            int light
    ) {
        Matrix4f mat = pose.pose();
        emitQuad(mat, pose, consumer, x0, y1, z0, x0, y1, z1, x1, y1, z1, x1, y1, z0, 0, 1, 0, r, g, b, light);
        emitQuad(mat, pose, consumer, x0, y0, z1, x0, y0, z0, x1, y0, z0, x1, y0, z1, 0, -1, 0, r, g, b, light);
        emitQuad(mat, pose, consumer, x0, y0, z1, x1, y0, z1, x1, y1, z1, x0, y1, z1, 0, 0, 1, r, g, b, light);
        emitQuad(mat, pose, consumer, x1, y0, z0, x0, y0, z0, x0, y1, z0, x1, y1, z0, 0, 0, -1, r, g, b, light);
        emitQuad(mat, pose, consumer, x1, y0, z1, x1, y0, z0, x1, y1, z0, x1, y1, z1, 1, 0, 0, r, g, b, light);
        emitQuad(mat, pose, consumer, x0, y0, z0, x0, y0, z1, x0, y1, z1, x0, y1, z0, -1, 0, 0, r, g, b, light);
    }

    private static void emitQuad(
            Matrix4f mat,
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float x0, float y0, float z0,
            float x1, float y1, float z1,
            float x2, float y2, float z2,
            float x3, float y3, float z3,
            float nx, float ny, float nz,
            int r, int g, int b,
            int light
    ) {
        consumer.addVertex(mat, x0, y0, z0).setColor(r, g, b, 255).setUv(0f, 0f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x1, y1, z1).setColor(r, g, b, 255).setUv(1f, 0f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x2, y2, z2).setColor(r, g, b, 255).setUv(1f, 1f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x3, y3, z3).setColor(r, g, b, 255).setUv(0f, 1f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
    }

    public static final class StakeRenderState extends EntityRenderState {
        public float yawDeg;
        public float outwardTiltDeg = RopeStakeMath.STAKE_OUTWARD_TILT_DEGREES;
        public int stakeIndex;
        public int totalStakes = RopeStakeMath.DEFAULT_STAKE_COUNT;
        public boolean hasCord;
        public float cordStartRelX;
        public float cordStartRelY;
        public float cordStartRelZ;
        public float cordEndRelX;
        public float cordEndRelY;
        public float cordEndRelZ;
        public float cordSag;
        public float quiverAmp;
        public float quiverPhase;
        public int targetLightCoords;
    }
}
