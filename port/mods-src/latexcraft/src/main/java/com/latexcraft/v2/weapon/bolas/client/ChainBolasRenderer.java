package com.latexcraft.v2.weapon.bolas.client;

import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v2.weapon.bolas.ChainBolasProjectileEntity;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.joml.Quaternionf;

/**
 * Renders {@link ChainBolasProjectileEntity} as three spinning vulcanized rubber-steel spheres
 * joined by taut gunmetal steel chain arms around a central brass swivel ring.
 */
public class ChainBolasRenderer
        extends EntityRenderer<ChainBolasProjectileEntity, ChainBolasRenderer.BolasRenderState> {

    private static final int ARM_COUNT = 3;
    private static final float ARM_LENGTH = 0.34f;
    private static final float TWO_PI_OVER_3 = (float) (Math.PI * 2.0 / 3.0);

    private final Quaternionf scratchRot = new Quaternionf();
    private final Quaternionf scratchArmRot = new Quaternionf();

    public ChainBolasRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.24f;
        this.shadowStrength = 0.45f;
    }

    @Override
    public BolasRenderState createRenderState() {
        return new BolasRenderState();
    }

    @Override
    public void extractRenderState(
            ChainBolasProjectileEntity entity,
            BolasRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.spinRad = entity.getSpinAngleRad(partialTick);
        Vec3 vel = entity.getDeltaMovement();
        double speed = vel.length();
        if (speed > 1.0e-4) {
            state.yawRad = (float) Math.atan2(vel.x, vel.z);
            double horiz = Math.hypot(vel.x, vel.z);
            state.pitchRad = (float) Math.atan2(-vel.y, horiz);
        } else {
            state.yawRad = 0.0f;
            state.pitchRad = 0.0f;
        }
    }

    @Override
    public void submit(
            BolasRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        ProceduralLatexTextures.ensureRegistered();
        int light = state.lightCoords;

        poseStack.pushPose();
        poseStack.translate(0.0f, 0.20f, 0.0f);
        // Tilt slightly into the flight path and spin rapidly in the horizontal plane
        poseStack.rotate(scratchRot.rotationYXZ(state.yawRad, state.pitchRad * 0.45f + 0.18f, 0.0f));
        poseStack.rotate(scratchArmRot.rotationY(state.spinRad));

        // Central brass swivel ring
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL),
                (pose, consumer) -> {
                    emitBox(pose, consumer, -0.055f, -0.035f, -0.055f, 0.055f, 0.035f, 0.055f, 212, 174, 88, light);
                    emitBox(pose, consumer, -0.035f, -0.048f, -0.035f, 0.035f, 0.048f, 0.035f, 186, 148, 68, light);
                }
        );

        // 3 radial chain arms + heavy banded vulcanized rubber-steel spheres
        for (int arm = 0; arm < ARM_COUNT; arm++) {
            poseStack.pushPose();
            poseStack.rotate(scratchArmRot.rotationY(arm * TWO_PI_OVER_3));

            // Taut steel chain links along +Z
            collector.submitCustomGeometry(
                    poseStack,
                    RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL),
                    (pose, consumer) -> {
                        emitBox(pose, consumer, -0.022f, -0.018f, 0.05f, 0.022f, 0.018f, 0.14f, 172, 182, 194, light);
                        emitBox(pose, consumer, -0.016f, -0.026f, 0.12f, 0.016f, 0.026f, 0.22f, 196, 204, 216, light);
                        emitBox(pose, consumer, -0.022f, -0.018f, 0.20f, 0.022f, 0.018f, ARM_LENGTH - 0.04f, 172, 182, 194, light);
                        // Steel equatorial clamp band & studs on sphere
                        emitBox(pose, consumer, -0.088f, -0.024f, ARM_LENGTH - 0.088f, 0.088f, 0.024f, ARM_LENGTH + 0.088f, 192, 200, 214, light);
                        emitBox(pose, consumer, -0.024f, -0.088f, ARM_LENGTH - 0.088f, 0.024f, 0.088f, ARM_LENGTH + 0.088f, 175, 184, 198, light);
                    }
            );

            // Vulcanized glossy-black rubber weight sphere (beveled faceted octo-cube)
            collector.submitCustomGeometry(
                    poseStack,
                    RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                    (pose, consumer) -> {
                        emitBox(pose, consumer, -0.078f, -0.078f, ARM_LENGTH - 0.078f, 0.078f, 0.078f, ARM_LENGTH + 0.078f, 24, 26, 34, light);
                        emitBox(pose, consumer, -0.056f, -0.092f, ARM_LENGTH - 0.056f, 0.056f, 0.092f, ARM_LENGTH + 0.056f, 34, 38, 48, light);
                        // Glossy specular highlight glint on top
                        emitBox(pose, consumer, -0.032f, 0.084f, ARM_LENGTH - 0.032f, 0.032f, 0.096f, ARM_LENGTH + 0.032f, 128, 142, 165, light);
                    }
            );

            poseStack.popPose();
        }

        poseStack.popPose();
        super.submit(state, poseStack, collector, cameraRenderState);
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

    public static final class BolasRenderState extends EntityRenderState {
        public float yawRad;
        public float pitchRad;
        public float spinRad;
    }
}
