package com.latexcraft.v3.boss.seraph.client;

import com.latexcraft.v3.boss.seraph.PrismaticSeraphMath;
import com.latexcraft.v3.boss.seraph.PrismaticShardProjectile;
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
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.joml.Quaternionf;

/**
 * Zero-allocation 3D faceted crystal shard renderer for {@code latexcraft:v3_seraph_shard}
 * projectiles fired by the Prismatic Resin Seraph.
 */
public final class PrismaticShardRenderer
        extends EntityRenderer<PrismaticShardProjectile, PrismaticShardRenderer.ShardRenderState> {

    private static final int FULL_BRIGHT_LIGHT = 0x00F000F0;

    private static final int[] HUE_COLORS = {
            PrismaticSeraphMath.PRISM_VIOLET_RGB,
            PrismaticSeraphMath.PRISM_CYAN_RGB,
            PrismaticSeraphMath.PRISM_ROSE_RGB,
            PrismaticSeraphMath.PRISM_GOLD_RGB
    };

    // 8 diamond-prism quads (4 front facets + 4 rear facets), zero per-frame allocations
    private static final float[] VX = {
             0.00F,  0.14F,  0.00F,  0.00F,
             0.00F,  0.00F, -0.14F,  0.00F,
             0.00F, -0.14F,  0.00F,  0.00F,
             0.00F,  0.00F,  0.14F,  0.00F,
             0.00F,  0.00F,  0.14F,  0.00F,
             0.00F, -0.14F,  0.00F,  0.00F,
             0.00F,  0.00F, -0.14F,  0.00F,
             0.00F,  0.14F,  0.00F,  0.00F
    };
    private static final float[] VY = {
             0.00F,  0.00F,  0.14F,  0.00F,
             0.00F,  0.14F,  0.00F,  0.00F,
             0.00F,  0.00F, -0.14F,  0.00F,
             0.00F, -0.14F,  0.00F,  0.00F,
             0.00F,  0.14F,  0.00F,  0.00F,
             0.00F,  0.00F,  0.14F,  0.00F,
             0.00F, -0.14F,  0.00F,  0.00F,
             0.00F,  0.00F, -0.14F,  0.00F
    };
    private static final float[] VZ = {
             0.55F,  0.00F,  0.00F,  0.55F,
             0.55F,  0.00F,  0.00F,  0.55F,
             0.55F,  0.00F,  0.00F,  0.55F,
             0.55F,  0.00F,  0.00F,  0.55F,
            -0.38F,  0.00F,  0.00F, -0.38F,
            -0.38F,  0.00F,  0.00F, -0.38F,
            -0.38F,  0.00F,  0.00F, -0.38F,
            -0.38F,  0.00F,  0.00F, -0.38F
    };

    private final RenderType shardRenderType;
    private final Quaternionf scratchRotation = new Quaternionf();

    public PrismaticShardRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.14F;
        this.shardRenderType = RenderTypes.eyes(PrismaticSeraphEmissiveLayer.EMISSIVE_TEXTURE);
    }

    @Override
    public ShardRenderState createRenderState() {
        return new ShardRenderState();
    }

    @Override
    public void extractRenderState(PrismaticShardProjectile entity, ShardRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.hueIndex = entity.getHueIndex();
        state.spinRad = (entity.tickCount + partialTick) * 0.38F;
        Vec3 vel = entity.getDeltaMovement();
        double speedSq = vel.lengthSqr();
        if (speedSq > 1.0E-5) {
            state.yawRad = (float) Math.atan2(vel.x, vel.z);
            state.pitchRad = (float) Math.atan2(-vel.y, Math.hypot(vel.x, vel.z));
        } else {
            state.yawRad = 0.0F;
            state.pitchRad = 0.0F;
        }
    }

    @Override
    public void submit(
            ShardRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        int rgb = HUE_COLORS[Math.floorMod(state.hueIndex, HUE_COLORS.length)];
        int r = (rgb >>> 16) & 0xFF;
        int g = (rgb >>> 8) & 0xFF;
        int b = rgb & 0xFF;

        poseStack.pushPose();
        poseStack.translate(0.0F, 0.20F, 0.0F);
        poseStack.rotate(this.scratchRotation.rotationYXZ(state.yawRad, state.pitchRad, state.spinRad));
        collector.submitCustomGeometry(
                poseStack,
                this.shardRenderType,
                (pose, consumer) -> emitCrystalPrism(pose, consumer, r, g, b)
        );
        poseStack.popPose();
        super.submit(state, poseStack, collector, cameraRenderState);
    }

    private static void emitCrystalPrism(PoseStack.Pose pose, VertexConsumer consumer, int r, int g, int b) {
        Matrix4f mat = pose.pose();
        // Sample clean luminous prism pixel inside sternum_prism emissive region (u=115/128, v=46/128)
        float u = 115.0F / 128.0F;
        float v = 46.0F / 128.0F;
        for (int i = 0; i < VX.length; i++) {
            float x = VX[i];
            float y = VY[i];
            float z = VZ[i];
            consumer.addVertex(mat, x, y, z)
                    .setColor(r, g, b, 235)
                    .setUv(u, v)
                    .setOverlay(OverlayTexture.NO_OVERLAY)
                    .setLight(FULL_BRIGHT_LIGHT)
                    .setNormal(pose, 0.0F, 1.0F, 0.0F);
        }
    }

    public static final class ShardRenderState extends EntityRenderState {
        public int hueIndex;
        public float spinRad;
        public float yawRad;
        public float pitchRad;
    }
}
