package com.latexcraft.v2.weapon.rope.client;

import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v2.weapon.rope.RubberRopeProjectileEntity;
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
 * Renders {@link RubberRopeProjectileEntity} as a high-velocity glossy-black rubber rope dart
 * with a gleaming steel anchor arrowhead tip and a whipping elastic cord tail.
 */
public class RubberRopeProjectileRenderer
        extends EntityRenderer<RubberRopeProjectileEntity, RubberRopeProjectileRenderer.ProjectileRenderState> {

    private final Quaternionf scratchRot = new Quaternionf();

    public RubberRopeProjectileRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.12f;
        this.shadowStrength = 0.35f;
    }

    @Override
    public ProjectileRenderState createRenderState() {
        return new ProjectileRenderState();
    }

    @Override
    public void extractRenderState(
            RubberRopeProjectileEntity entity,
            ProjectileRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        Vec3 vel = entity.getDeltaMovement();
        double speed = vel.length();
        state.spinRad = (entity.tickCount + partialTick) * 0.85f;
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
            ProjectileRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        ProceduralLatexTextures.ensureRegistered();
        int light = state.lightCoords;

        poseStack.pushPose();
        poseStack.translate(0.0f, 0.14f, 0.0f);
        poseStack.rotate(scratchRot.rotationYXZ(state.yawRad, state.pitchRad, state.spinRad));

        // 1. Glossy black rubber rope body + whipping elastic tail along -Z
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                (pose, consumer) -> {
                    // Main taut dart core
                    emitBox(pose, consumer, -0.045f, -0.045f, -0.26f, 0.045f, 0.045f, 0.18f, 26, 29, 36, light);
                    // Trailing stretched rubber whip tail
                    emitBox(pose, consumer, -0.024f, -0.024f, -0.78f, 0.024f, 0.024f, -0.26f, 20, 23, 30, light);
                    // Specular glossy highlight ridge on top face
                    emitBox(pose, consumer, -0.022f, 0.040f, -0.24f, 0.022f, 0.052f, 0.16f, 115, 130, 148, light);
                }
        );

        // 2. Steel anchor arrowhead tip + collar clamp at +Z front
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL),
                (pose, consumer) -> {
                    // Steel collar ring
                    emitBox(pose, consumer, -0.062f, -0.062f, 0.14f, 0.062f, 0.062f, 0.22f, 205, 214, 224, light);
                    // Tapered anchor spearhead
                    emitBox(pose, consumer, -0.042f, -0.042f, 0.22f, 0.042f, 0.042f, 0.34f, 228, 236, 245, light);
                    emitBox(pose, consumer, -0.020f, -0.020f, 0.34f, 0.020f, 0.020f, 0.44f, 242, 248, 255, light);
                }
        );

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

    public static final class ProjectileRenderState extends EntityRenderState {
        public float yawRad;
        public float pitchRad;
        public float spinRad;
    }
}
