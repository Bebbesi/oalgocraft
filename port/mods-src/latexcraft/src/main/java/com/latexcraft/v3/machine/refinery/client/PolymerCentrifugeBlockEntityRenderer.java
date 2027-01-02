package com.latexcraft.v3.machine.refinery.client;

import com.latexcraft.v3.machine.refinery.PolymerCentrifugeBlock;
import com.latexcraft.v3.machine.refinery.PolymerCentrifugeBlockEntity;
import com.latexcraft.v3.machine.refinery.PolymerCentrifugeLogic;
import com.latexcraft.v3.machine.refinery.RefineryIds;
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
import net.minecraft.resources.Identifier;
import net.minecraft.util.ARGB;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.jspecify.annotations.Nullable;

/**
 * Zero-allocation MC 26.4 {@link BlockEntityRenderer} for {@link PolymerCentrifugeBlockEntity}
 * rendering the animated spinning titanium-obsidian centrifugal rotor hub, 4 pitched separation
 * vanes, and glowing fluid vortex core inside the upper viewing chamber.
 *
 * <p>Uses {@link RenderTypes#entitySolid(Identifier)} so it renders cleanly under both vanilla
 * Vulkan and Bliss Vulkan shaders with zero translucent depth-culling issues.
 */
public final class PolymerCentrifugeBlockEntityRenderer
        implements BlockEntityRenderer<PolymerCentrifugeBlockEntity, PolymerCentrifugeBlockEntityRenderer.CentrifugeRenderState> {

    public static final Identifier ROTOR_TEXTURE = RefineryIds.id("textures/entity/polymer_centrifuge_rotor.png");

    // Reusable render-thread rotation matrix scratch (zero per-frame Matrix4f allocation in submit)
    private final Matrix4f rotScratch = new Matrix4f();

    public PolymerCentrifugeBlockEntityRenderer(BlockEntityRendererProvider.Context context) {}

    @Override
    public int getViewDistance() {
        return 64;
    }

    @Override
    public CentrifugeRenderState createRenderState() {
        return new CentrifugeRenderState();
    }

    @Override
    public void extractRenderState(
            PolymerCentrifugeBlockEntity be,
            CentrifugeRenderState state,
            float partialTick,
            Vec3 cameraPos,
            ModelFeatureRenderer.@Nullable CrumblingOverlay breakProgress
    ) {
        BlockEntityRenderer.super.extractRenderState(be, state, partialTick, cameraPos, breakProgress);
        BlockState blockState = be.getBlockState();
        boolean active = blockState.hasProperty(PolymerCentrifugeBlock.ACTIVE)
                && blockState.getValue(PolymerCentrifugeBlock.ACTIVE);
        int rpm = be.getRpm();
        Level level = be.getLevel();
        float animTime = (level != null ? level.getGameTime() : 0L) + partialTick;

        state.active = active;
        state.rpm = rpm;
        state.angleRad = animTime * PolymerCentrifugeLogic.rotorAngularSpeedRadPerTick(rpm, active);
        int outKind = be.getOutputFluidKind();
        state.fluidKind = outKind != RefineryIds.FLUID_KIND_EMPTY ? outKind : be.getInputFluidKind();
        state.packedLight = active ? LightCoordsUtil.FULL_BRIGHT : state.lightCoords;
    }

    @Override
    public void submit(
            CentrifugeRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        final float angle = state.angleRad;
        final boolean active = state.active;
        final int fluidKind = state.fluidKind;
        final int light = state.packedLight;

        poseStack.pushPose();
        // Position rotor centered inside the recessed upper centrifuge drum (y = 0.56..0.88)
        poseStack.translate(0.5F, 0.72F, 0.5F);
        poseStack.mulPose(this.rotScratch.rotationY(angle));

        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ROTOR_TEXTURE),
                (pose, consumer) -> emitRotorAssembly(pose, consumer, active, fluidKind, light)
        );

        poseStack.popPose();
    }

    private static void emitRotorAssembly(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            boolean active,
            int fluidKind,
            int light
    ) {
        Matrix4f mat = pose.pose();

        // 1. Central titanium rotor spindle (0.12 x 0.30 x 0.12)
        emitBox(pose, mat, consumer, -0.065F, -0.15F, -0.065F, 0.065F, 0.15F, 0.065F,
                0.0F, 0.0F, 0.5F, 0.5F, 225, 232, 240, light);

        // 2. Glowing top telemetry cap on spindle
        int capCol = active ? 0xFF42F0FF : 0xFF56687A;
        emitBox(pose, mat, consumer, -0.045F, 0.15F, -0.045F, 0.045F, 0.185F, 0.045F,
                0.5F, 0.0F, 1.0F, 0.5F,
                ARGB.red(capCol), ARGB.green(capCol), ARGB.blue(capCol), light);

        // 3. Four symmetric radial separation blades (extending to r = 0.30)
        int bladeR = active ? 195 : 155;
        int bladeG = active ? 225 : 168;
        int bladeB = active ? 245 : 182;

        // +X and -X vanes
        emitBox(pose, mat, consumer, 0.065F, -0.10F, -0.024F, 0.30F, 0.10F, 0.024F,
                0.0F, 0.5F, 0.5F, 1.0F, bladeR, bladeG, bladeB, light);
        emitBox(pose, mat, consumer, -0.30F, -0.10F, -0.024F, -0.065F, 0.10F, 0.024F,
                0.0F, 0.5F, 0.5F, 1.0F, bladeR, bladeG, bladeB, light);
        // +Z and -Z vanes
        emitBox(pose, mat, consumer, -0.024F, -0.10F, 0.065F, 0.024F, 0.10F, 0.30F,
                0.0F, 0.5F, 0.5F, 1.0F, bladeR, bladeG, bladeB, light);
        emitBox(pose, mat, consumer, -0.024F, -0.10F, -0.30F, 0.024F, 0.10F, -0.065F,
                0.0F, 0.5F, 0.5F, 1.0F, bladeR, bladeG, bladeB, light);

        // 4. Lower fluid-tinted separation vortex collar when fluid or active spin is present
        if (active || fluidKind != RefineryIds.FLUID_KIND_EMPTY) {
            int fluidArgb = fluidKind != RefineryIds.FLUID_KIND_EMPTY
                    ? RefineryIds.fluidKindArgb(fluidKind)
                    : 0xFF32D8EE;
            int fr = ARGB.red(fluidArgb);
            int fg = ARGB.green(fluidArgb);
            int fb = ARGB.blue(fluidArgb);
            emitBox(pose, mat, consumer, -0.24F, -0.14F, -0.24F, 0.24F, -0.095F, 0.24F,
                    0.5F, 0.5F, 1.0F, 1.0F, fr, fg, fb, light);
        }
    }

    private static void emitBox(
            PoseStack.Pose pose,
            Matrix4f mat,
            VertexConsumer consumer,
            float x0, float y0, float z0,
            float x1, float y1, float z1,
            float u0, float v0, float u1, float v1,
            int r, int g, int b,
            int light
    ) {
        // +Y top
        emitQuad(pose, mat, consumer, x0, y1, z1, u0, v1, x1, y1, z1, u1, v1, x1, y1, z0, u1, v0, x0, y1, z0, u0, v0, r, g, b, light, 0, 1, 0);
        // -Y bottom
        emitQuad(pose, mat, consumer, x0, y0, z0, u0, v0, x1, y0, z0, u1, v0, x1, y0, z1, u1, v1, x0, y0, z1, u0, v1, r, g, b, light, 0, -1, 0);
        // -Z north
        emitQuad(pose, mat, consumer, x1, y0, z0, u0, v1, x0, y0, z0, u1, v1, x0, y1, z0, u1, v0, x1, y1, z0, u0, v0, r, g, b, light, 0, 0, -1);
        // +Z south
        emitQuad(pose, mat, consumer, x0, y0, z1, u0, v1, x1, y0, z1, u1, v1, x1, y1, z1, u1, v0, x0, y1, z1, u0, v0, r, g, b, light, 0, 0, 1);
        // -X west
        emitQuad(pose, mat, consumer, x0, y0, z0, u0, v1, x0, y0, z1, u1, v1, x0, y1, z1, u1, v0, x0, y1, z0, u0, v0, r, g, b, light, -1, 0, 0);
        // +X east
        emitQuad(pose, mat, consumer, x1, y0, z1, u0, v1, x1, y0, z0, u1, v1, x1, y1, z0, u1, v0, x1, y1, z1, u0, v0, r, g, b, light, 1, 0, 0);
    }

    private static void emitQuad(
            PoseStack.Pose pose,
            Matrix4f mat,
            VertexConsumer consumer,
            float x0, float y0, float z0, float u0, float v0,
            float x1, float y1, float z1, float u1, float v1,
            float x2, float y2, float z2, float u2, float v2,
            float x3, float y3, float z3, float u3, float v3,
            int r, int g, int b,
            int light,
            float nx, float ny, float nz
    ) {
        consumer.addVertex(mat, x0, y0, z0).setColor(r, g, b, 255).setUv(u0, v0)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x1, y1, z1).setColor(r, g, b, 255).setUv(u1, v1)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x2, y2, z2).setColor(r, g, b, 255).setUv(u2, v2)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x3, y3, z3).setColor(r, g, b, 255).setUv(u3, v3)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
    }

    public static final class CentrifugeRenderState extends BlockEntityRenderState {
        public boolean active = false;
        public int rpm = 0;
        public float angleRad = 0.0F;
        public int fluidKind = RefineryIds.FLUID_KIND_EMPTY;
        public int packedLight = LightCoordsUtil.FULL_BRIGHT;
    }
}
