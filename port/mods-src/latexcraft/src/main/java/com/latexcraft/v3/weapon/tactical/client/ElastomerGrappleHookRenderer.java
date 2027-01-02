package com.latexcraft.v3.weapon.tactical.client;

import com.latexcraft.client.render.LatexCordGeometry;
import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v3.weapon.tactical.ElastomerGrappleHookEntity;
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
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.joml.Quaternionf;

/**
 * Client-only MC 26.4 renderer for {@link ElastomerGrappleHookEntity}: draws a sculpted 3-prong
 * rubber-steel claw grapple head with a glowing cyan elastomer collar AND a live taut stretched
 * glossy-black rubber tether cord anchored straight back to the owner's hand!
 */
public final class ElastomerGrappleHookRenderer
        extends EntityRenderer<ElastomerGrappleHookEntity, ElastomerGrappleHookRenderer.GrappleRenderState> {

    private static final int CORD_SEGMENTS = 14;
    private static final float CORD_RADIUS = 0.024F;
    private static final float[] FACE_SPECULAR = {0.42F, 0.22F, 0.04F, 0.14F};

    // Render-thread reusable scratch buffers (zero per-frame heap allocations)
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

    public ElastomerGrappleHookRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.14F;
        this.shadowStrength = 0.35F;
    }

    @Override
    protected boolean affectedByCulling(ElastomerGrappleHookEntity entity) {
        // Keep visible while tethered so the elastic rubber cord never clips at viewport borders
        return entity.getOwnerEntityId() < 0;
    }

    @Override
    public GrappleRenderState createRenderState() {
        return new GrappleRenderState();
    }

    @Override
    public void extractRenderState(
            ElastomerGrappleHookEntity entity,
            GrappleRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.latched = entity.isLatched();
        state.hasTether = false;

        Vec3 vel = entity.getDeltaMovement();
        if (vel.lengthSqr() > 1.0e-5) {
            state.yawRad = (float) Math.atan2(vel.x, vel.z);
            state.pitchRad = (float) Math.atan2(-vel.y, Math.hypot(vel.x, vel.z));
        } else {
            state.yawRad = (float) Math.toRadians(entity.getYRot());
            state.pitchRad = 0.0F;
        }
        state.quiverPhase = (entity.tickCount + partialTick) * 1.15F;

        int ownerId = entity.getOwnerEntityId();
        if (ownerId < 0) {
            return;
        }
        Entity owner = entity.level().getEntity(ownerId);
        if (owner == null || !owner.isAlive()) {
            return;
        }

        Vec3 hookPos = entity.getPosition(partialTick);
        Vec3 ownerPos = owner.getPosition(partialTick);
        double yawRad = Math.toRadians(owner.getViewYRot(partialTick));
        double rightX = -Math.cos(yawRad) * 0.32;
        double rightZ = -Math.sin(yawRad) * 0.32;
        double handWorldX = ownerPos.x + rightX;
        double handWorldY = ownerPos.y + owner.getEyeHeight() * 0.72;
        double handWorldZ = ownerPos.z + rightZ;

        state.handRelX = (float) (handWorldX - hookPos.x);
        state.handRelY = (float) (handWorldY - hookPos.y);
        state.handRelZ = (float) (handWorldZ - hookPos.z);

        double dist = Math.sqrt(
                state.handRelX * state.handRelX
                        + state.handRelY * state.handRelY
                        + state.handRelZ * state.handRelZ
        );
        if (!Double.isFinite(dist) || dist < 0.05) {
            return;
        }
        state.cordSag = state.latched ? (float) Math.min(0.22, dist * 0.012) : (float) Math.min(0.55, dist * 0.03);
        scratchLightPos.set(Mth.floor(handWorldX), Mth.floor(handWorldY), Mth.floor(handWorldZ));
        state.ownerLightCoords = LightCoordsUtil.getLightCoords(entity.level(), scratchLightPos);
        state.hasTether = true;
    }

    @Override
    public void submit(
            GrappleRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        ProceduralLatexTextures.ensureRegistered();
        int light = state.lightCoords;

        // 1. Sculpted 3-prong rubber-steel claw grapple head + cyan elastomer ring
        poseStack.pushPose();
        poseStack.translate(0.0F, 0.14F, 0.0F);
        poseStack.rotate(scratchRot.rotationYXZ(state.yawRad, state.pitchRad, 0.0F));

        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL),
                (pose, consumer) -> {
                    // Central heavy steel shaft & anchor ring
                    emitBox(pose, consumer, -0.055F, -0.055F, -0.22F, 0.055F, 0.055F, 0.24F, 198, 208, 222, light);
                    // Three splayed barbed grapple prongs
                    emitBox(pose, consumer, -0.032F, 0.055F, 0.02F, 0.032F, 0.24F, 0.15F, 218, 226, 236, light);
                    emitBox(pose, consumer, -0.22F, -0.15F, 0.02F, -0.045F, -0.045F, 0.15F, 212, 220, 232, light);
                    emitBox(pose, consumer, 0.045F, -0.15F, 0.02F, 0.22F, -0.045F, 0.15F, 212, 220, 232, light);
                    // Tapered steel penetrator tip
                    emitBox(pose, consumer, -0.030F, -0.030F, 0.24F, 0.030F, 0.030F, 0.36F, 226, 234, 242, light);
                }
        );

        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                (pose, consumer) -> {
                    // Glossy elastomer collar sleeve + cyan shock ring
                    emitBox(pose, consumer, -0.072F, -0.072F, -0.14F, 0.072F, 0.072F, 0.04F, 26, 30, 38, light);
                    emitBox(pose, consumer, -0.080F, -0.080F, -0.04F, 0.080F, 0.080F, 0.02F, 56, 216, 228, light);
                }
        );
        poseStack.popPose();

        // 2. Live taut elastic rubber tether cord from hook to owner's hand
        if (state.hasTether) {
            collector.submitCustomGeometry(
                    poseStack,
                    RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                    (pose, consumer) -> emitTetherCord(pose, consumer, state)
            );
        }

        super.submit(state, poseStack, collector, cameraRenderState);
    }

    private void emitTetherCord(PoseStack.Pose pose, VertexConsumer consumer, GrappleRenderState state) {
        int startBlock = LightCoordsUtil.block(state.lightCoords);
        int startSky = LightCoordsUtil.sky(state.lightCoords);
        int endBlock = LightCoordsUtil.block(state.ownerLightCoords);
        int endSky = LightCoordsUtil.sky(state.ownerLightCoords);

        for (int i = 0; i <= CORD_SEGMENTS; i++) {
            float t = i / (float) CORD_SEGMENTS;
            float arch = (float) Math.sin(t * Math.PI);
            float quiver = state.latched ? (float) Math.sin(state.quiverPhase + t * 9.0F) * 0.014F * arch : 0.0F;
            ptsX[i] = Mth.lerp(t, 0.0F, state.handRelX);
            ptsY[i] = Mth.lerp(t, 0.14F, state.handRelY) - arch * state.cordSag + quiver;
            ptsZ[i] = Mth.lerp(t, 0.0F, state.handRelZ);
            segLight[i] = LightCoordsUtil.pack(
                    (int) Mth.lerp(t, startBlock, endBlock),
                    (int) Mth.lerp(t, startSky, endSky)
            );
        }

        for (int i = 0; i <= CORD_SEGMENTS; i++) {
            int prev = Math.max(0, i - 1);
            int next = Math.min(CORD_SEGMENTS, i + 1);
            float tx = ptsX[next] - ptsX[prev];
            float ty = ptsY[next] - ptsY[prev];
            float tz = ptsZ[next] - ptsZ[prev];
            float tLen = (float) Math.sqrt(tx * tx + ty * ty + tz * tz);
            if (tLen < 1.0e-5F) {
                tx = 0.0F;
                ty = 1.0F;
                tz = 0.0F;
            } else {
                tx /= tLen;
                ty /= tLen;
                tz /= tLen;
            }

            float refY = Math.abs(ty) < 0.92F ? 1.0F : 0.0F;
            float refZ = Math.abs(ty) < 0.92F ? 0.0F : 1.0F;
            float rx = ty * refZ - tz * refY;
            float ry = -tx * refZ;
            float rz = tx * refY;
            float rLen = (float) Math.sqrt(rx * rx + ry * ry + rz * rz);
            if (rLen < 1.0e-5F) {
                rx = 1.0F;
                ry = 0.0F;
                rz = 0.0F;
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

        LatexCordGeometry.emitDiamondCord(
                pose,
                consumer,
                CORD_SEGMENTS,
                CORD_RADIUS,
                LatexV2Contracts.COLOR_BLACK_LATEX_ARGB,
                FACE_SPECULAR,
                ptsX, ptsY, ptsZ,
                sideX, sideY, sideZ,
                upX, upY, upZ,
                segLight
        );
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
        consumer.addVertex(mat, x0, y0, z0).setColor(r, g, b, 255).setUv(0F, 0F)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x1, y1, z1).setColor(r, g, b, 255).setUv(1F, 0F)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x2, y2, z2).setColor(r, g, b, 255).setUv(1F, 1F)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x3, y3, z3).setColor(r, g, b, 255).setUv(0F, 1F)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
    }

    public static final class GrappleRenderState extends EntityRenderState {
        public boolean latched;
        public boolean hasTether;
        public float yawRad;
        public float pitchRad;
        public float quiverPhase;
        public float handRelX;
        public float handRelY;
        public float handRelZ;
        public float cordSag;
        public int ownerLightCoords;
    }
}
