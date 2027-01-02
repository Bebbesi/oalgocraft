package com.latexcraft.v3.machine.refinery.client;

import com.latexcraft.v3.machine.refinery.CuringAutoclaveBlock;
import com.latexcraft.v3.machine.refinery.CuringAutoclaveBlockEntity;
import com.latexcraft.v3.machine.refinery.CuringAutoclaveLogic;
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
import net.minecraft.core.Direction;
import net.minecraft.resources.Identifier;
import net.minecraft.util.ARGB;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.util.Mth;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.jspecify.annotations.Nullable;

/**
 * Zero-allocation MC 26.4 {@link BlockEntityRenderer} for {@link CuringAutoclaveBlockEntity}
 * rendering the live pressurized fluid column behind the front armored viewport and the dynamic
 * rotating pressure-gauge indicator needle.
 */
public final class CuringAutoclaveBlockEntityRenderer
        implements BlockEntityRenderer<CuringAutoclaveBlockEntity, CuringAutoclaveBlockEntityRenderer.AutoclaveRenderState> {

    public static final Identifier CORE_TEXTURE = RefineryIds.id("textures/entity/curing_autoclave_core.png");

    // Pre-baked cardinal yaw matrices (zero per-frame Matrix4f allocation in submit)
    private static final Matrix4f ROT_NORTH = new Matrix4f().rotationY(0.0F);
    private static final Matrix4f ROT_SOUTH = new Matrix4f().rotationY(180.0F * Mth.DEG_TO_RAD);
    private static final Matrix4f ROT_WEST = new Matrix4f().rotationY(90.0F * Mth.DEG_TO_RAD);
    private static final Matrix4f ROT_EAST = new Matrix4f().rotationY(-90.0F * Mth.DEG_TO_RAD);

    public CuringAutoclaveBlockEntityRenderer(BlockEntityRendererProvider.Context context) {}

    @Override
    public int getViewDistance() {
        return 64;
    }

    @Override
    public AutoclaveRenderState createRenderState() {
        return new AutoclaveRenderState();
    }

    @Override
    public void extractRenderState(
            CuringAutoclaveBlockEntity be,
            AutoclaveRenderState state,
            float partialTick,
            Vec3 cameraPos,
            ModelFeatureRenderer.@Nullable CrumblingOverlay breakProgress
    ) {
        BlockEntityRenderer.super.extractRenderState(be, state, partialTick, cameraPos, breakProgress);
        BlockState blockState = be.getBlockState();
        state.facing = blockState.hasProperty(CuringAutoclaveBlock.FACING)
                ? blockState.getValue(CuringAutoclaveBlock.FACING)
                : Direction.NORTH;
        state.active = blockState.hasProperty(CuringAutoclaveBlock.ACTIVE)
                && blockState.getValue(CuringAutoclaveBlock.ACTIVE);
        state.pressureKpa = be.getPressureKpa();
        state.fluidKind = be.getFluidKind();
        state.fluidFillRatio = CuringAutoclaveLogic.computeRatio(
                be.getFluidAmountMb(), CuringAutoclaveLogic.TANK_CAPACITY_MB);
        Level level = be.getLevel();
        state.animTime = (level != null ? level.getGameTime() : 0L) + partialTick;
        state.packedLight = state.active ? LightCoordsUtil.FULL_BRIGHT : state.lightCoords;
    }

    @Override
    public void submit(
            AutoclaveRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        final boolean active = state.active;
        final float fillRatio = state.fluidFillRatio;
        final int fluidKind = state.fluidKind;
        final int pressureKpa = state.pressureKpa;
        final float animTime = state.animTime;
        final int light = state.packedLight;

        if (!active && fillRatio <= 0.01F && pressureKpa <= 0) {
            return;
        }

        poseStack.pushPose();
        poseStack.translate(0.5F, 0.0F, 0.5F);
        Matrix4f yawMat = switch (state.facing) {
            case SOUTH -> ROT_SOUTH;
            case WEST -> ROT_WEST;
            case EAST -> ROT_EAST;
            default -> ROT_NORTH;
        };
        poseStack.mulPose(yawMat);

        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(CORE_TEXTURE),
                (pose, consumer) -> emitPressurizedCore(pose, consumer, active, fillRatio, fluidKind, pressureKpa, animTime, light)
        );

        poseStack.popPose();
    }

    private static void emitPressurizedCore(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            boolean active,
            float fillRatio,
            int fluidKind,
            int pressureKpa,
            float animTime,
            int light
    ) {
        Matrix4f mat = pose.pose();

        // 1. Live fluid/thermal core visible behind the recessed front armored viewport (z = -0.355)
        float effectiveFill = Math.max(active ? 0.45F : 0.0F, fillRatio);
        if (effectiveFill > 0.02F) {
            float y0 = 0.23F;
            float y1 = y0 + effectiveFill * 0.36F;
            float pulse = active ? (0.88F + 0.12F * Mth.sin(animTime * 0.25F)) : 0.92F;
            int col = fluidKind != RefineryIds.FLUID_KIND_EMPTY
                    ? RefineryIds.fluidKindArgb(fluidKind)
                    : 0xFFE63068;
            int r = Math.min(255, (int) (ARGB.red(col) * pulse));
            int g = Math.min(255, (int) (ARGB.green(col) * pulse));
            int b = Math.min(255, (int) (ARGB.blue(col) * pulse));

            float vOff = (animTime * 0.015F) % 0.5F;
            emitQuad(pose, mat, consumer,
                    0.18F, y0, -0.365F, 0.0F, 0.5F + vOff,
                    -0.18F, y0, -0.365F, 0.5F, 0.5F + vOff,
                    -0.18F, y1, -0.365F, 0.5F, vOff,
                    0.18F, y1, -0.365F, 0.0F, vOff,
                    r, g, b, light, 0.0F, 0.0F, -1.0F);
        }

        // 2. Dynamic red pressure gauge needle mounted on the front-right pressure dial (-0.25, 0.76, -0.458)
        float needleAngle = CuringAutoclaveLogic.pressureDialNeedleRadians(pressureKpa);
        float cx = -0.25F;
        float cy = 0.755F;
        float z = -0.462F;
        float len = 0.072F;
        float dx = Mth.sin(needleAngle) * len;
        float dy = Mth.cos(needleAngle) * len;
        float px = -dy * 0.14F;
        float py = dx * 0.14F;

        emitQuad(pose, mat, consumer,
                cx - px, cy - py, z, 0.55F, 0.05F,
                cx + px, cy + py, z, 0.95F, 0.05F,
                cx + dx + px * 0.4F, cy + dy + py * 0.4F, z, 0.95F, 0.45F,
                cx + dx - px * 0.4F, cy + dy - py * 0.4F, z, 0.55F, 0.45F,
                245, 58, 72, light, 0.0F, 0.0F, -1.0F);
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

    public static final class AutoclaveRenderState extends BlockEntityRenderState {
        public Direction facing = Direction.NORTH;
        public boolean active = false;
        public int pressureKpa = 0;
        public int fluidKind = RefineryIds.FLUID_KIND_EMPTY;
        public float fluidFillRatio = 0.0F;
        public float animTime = 0.0F;
        public int packedLight = LightCoordsUtil.FULL_BRIGHT;
    }
}
