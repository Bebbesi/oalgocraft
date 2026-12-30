package com.latexcraft.v2.utility.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.utility.LatexShowerBlock;
import com.latexcraft.v2.utility.LatexShowerBlock.ShowerLiquid;
import com.latexcraft.v2.utility.LatexShowerBlockEntity;
import com.latexcraft.v2.utility.ShowerBowlLogic;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import java.util.Locale;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderer;
import net.minecraft.client.renderer.blockentity.BlockEntityRendererProvider;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.feature.ModelFeatureRenderer;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.resources.Identifier;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.util.Mth;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.jspecify.annotations.Nullable;

/**
 * Zero-allocation MC 26.4 {@link BlockEntityRenderer} for {@link LatexShowerBlockEntity} rendering
 * a continuous, full-height, glossy animated latex/goo jet from the showerhead nozzle all the way
 * down to the resolved floor/drain/bowl/tank surface, complete with 4 outer micro-streams and an
 * animated glossy puddle/splash disc flush at {@code floorY + 0.015}.
 *
 * <p>Uses {@link RenderTypes#entitySolid(Identifier)} bound to {@code tank_liquid_{black,white,goo}.png}
 * so the glossy stream renders cleanly under both OalgoCraft-Bliss-Vulkan PBR shaders and vanilla
 * rendering with zero translucent depth-culling artifacts.
 */
public class LatexShowerBlockEntityRenderer
        implements BlockEntityRenderer<LatexShowerBlockEntity, LatexShowerBlockEntityRenderer.ShowerRenderState> {

    private static final int CORE_SEGMENTS = 12;
    private static final int MICRO_SEGMENTS = 8;
    private static final int PUDDLE_SEGMENTS = 16;

    private static final float[] CORE_COS = new float[CORE_SEGMENTS + 1];
    private static final float[] CORE_SIN = new float[CORE_SEGMENTS + 1];
    private static final float[] MICRO_COS = new float[MICRO_SEGMENTS + 1];
    private static final float[] MICRO_SIN = new float[MICRO_SEGMENTS + 1];
    private static final float[] PUDDLE_COS = new float[PUDDLE_SEGMENTS + 1];
    private static final float[] PUDDLE_SIN = new float[PUDDLE_SEGMENTS + 1];

    // 4 symmetrical outer micro-streams around the nozzle spray plate (45 / 135 / 225 / 315 deg)
    private static final float[] MICRO_DIR_X = new float[]{0.70710677f, -0.70710677f, -0.70710677f, 0.70710677f};
    private static final float[] MICRO_DIR_Z = new float[]{0.70710677f, 0.70710677f, -0.70710677f, -0.70710677f};
    private static final float[] MICRO_PHASE = new float[]{0.0f, 1.57f, 3.14f, 4.71f};

    // Shared glossy liquid textures (matching LatexTankBlockEntityRenderer)
    public static final Identifier TEX_LIQUID_BLACK =
            ModIdsV2.id(ShowerBowlLogic.showerLiquidTexturePath(ShowerBowlLogic.ShowerLiquidType.BLACK));
    public static final Identifier TEX_LIQUID_WHITE =
            ModIdsV2.id(ShowerBowlLogic.showerLiquidTexturePath(ShowerBowlLogic.ShowerLiquidType.WHITE));
    public static final Identifier TEX_LIQUID_GOO =
            ModIdsV2.id(ShowerBowlLogic.showerLiquidTexturePath(ShowerBowlLogic.ShowerLiquidType.GOO));

    // Pre-computed block-local nozzle coordinates per horizontal facing (index = dir.get2DDataValue())
    private static final float[] NOZZLE_LOCAL_X = new float[4];
    private static final float[] NOZZLE_LOCAL_Z = new float[4];
    private static final float NOZZLE_LOCAL_TOP_Y = (float) (ShowerBowlLogic.NOZZLE_STREAM_TOP_PX_Y / 16.0);

    /** Reusable render-thread scratch cursors (zero per-frame BlockPos heap allocations). */
    private final BlockPos.MutableBlockPos scratchScanPos = new BlockPos.MutableBlockPos();
    private final BlockPos.MutableBlockPos scratchLightPos = new BlockPos.MutableBlockPos();

    static {
        for (int i = 0; i <= CORE_SEGMENTS; i++) {
            double a = (2.0 * Math.PI * i) / CORE_SEGMENTS;
            CORE_COS[i] = (float) Math.cos(a);
            CORE_SIN[i] = (float) Math.sin(a);
        }
        for (int i = 0; i <= MICRO_SEGMENTS; i++) {
            double a = (2.0 * Math.PI * i) / MICRO_SEGMENTS;
            MICRO_COS[i] = (float) Math.cos(a);
            MICRO_SIN[i] = (float) Math.sin(a);
        }
        for (int i = 0; i <= PUDDLE_SEGMENTS; i++) {
            double a = (2.0 * Math.PI * i) / PUDDLE_SEGMENTS;
            PUDDLE_COS[i] = (float) Math.cos(a);
            PUDDLE_SIN[i] = (float) Math.sin(a);
        }
        for (Direction dir : Direction.Plane.HORIZONTAL) {
            int idx = dir.get2DDataValue();
            double[] local = ShowerBowlLogic.rotateNozzlePxToBlockLocal(
                    ShowerBowlLogic.NOZZLE_PX_X,
                    ShowerBowlLogic.NOZZLE_STREAM_TOP_PX_Y,
                    ShowerBowlLogic.NOZZLE_PX_Z,
                    dir.getSerializedName().toLowerCase(Locale.ROOT)
            );
            NOZZLE_LOCAL_X[idx] = (float) local[0];
            NOZZLE_LOCAL_Z[idx] = (float) local[2];
        }
    }

    public LatexShowerBlockEntityRenderer(BlockEntityRendererProvider.Context context) {
        // Context retained for standard BlockEntityRendererProvider::new signature.
    }

    @Override
    public boolean shouldRenderOffScreen() {
        // Frustum-cull against the full nozzle-to-floor AABB returned by getRenderBoundingBox().
        return false;
    }

    @Override
    public int getViewDistance() {
        return 96;
    }

    @Override
    public AABB getRenderBoundingBox(LatexShowerBlockEntity blockEntity) {
        AABB cached = blockEntity.getCachedRenderBounds();
        if (cached != null) {
            return cached;
        }
        BlockPos pos = blockEntity.getBlockPos();
        AABB computed = new AABB(
                pos.getX() - 0.5,
                pos.getY() - (ShowerBowlLogic.SHOWER_MAX_STREAM_SCAN_BLOCKS + 0.5),
                pos.getZ() - 0.5,
                pos.getX() + 1.5,
                pos.getY() + 1.2,
                pos.getZ() + 1.5
        );
        blockEntity.setCachedRenderBounds(computed);
        return computed;
    }

    @Override
    public ShowerRenderState createRenderState() {
        return new ShowerRenderState();
    }

    @Override
    public void extractRenderState(
            LatexShowerBlockEntity blockEntity,
            ShowerRenderState state,
            float partialTick,
            Vec3 cameraPos,
            ModelFeatureRenderer.@Nullable CrumblingOverlay breakProgress
    ) {
        BlockEntityRenderer.super.extractRenderState(blockEntity, state, partialTick, cameraPos, breakProgress);
        BlockState blockState = blockEntity.getBlockState();
        if (!blockState.hasProperty(LatexShowerBlock.ACTIVE)
                || !blockState.hasProperty(LatexShowerBlock.LIQUID)
                || !blockState.getValue(LatexShowerBlock.ACTIVE)) {
            state.shouldRender = false;
            return;
        }
        ShowerLiquid liquid = blockState.getValue(LatexShowerBlock.LIQUID);
        if (liquid == ShowerLiquid.EMPTY) {
            state.shouldRender = false;
            return;
        }

        state.shouldRender = true;
        state.liquid = liquid;
        Direction facing = blockState.hasProperty(LatexShowerBlock.FACING)
                ? blockState.getValue(LatexShowerBlock.FACING)
                : Direction.NORTH;
        int dirIdx = facing.get2DDataValue();
        state.nozzleX = NOZZLE_LOCAL_X[dirIdx];
        state.nozzleZ = NOZZLE_LOCAL_Z[dirIdx];
        state.nozzleTopY = NOZZLE_LOCAL_TOP_Y;

        Level level = blockEntity.getLevel();
        BlockPos pos = blockEntity.getBlockPos();
        double nozzleWorldY = pos.getY() + NOZZLE_LOCAL_TOP_Y;
        double floorWorldY = blockEntity.resolveCachedFloorSurfaceY(level, pos, nozzleWorldY, scratchScanPos);
        state.floorLocalY = (float) (floorWorldY - pos.getY());
        state.animTime = (level != null ? level.getGameTime() : 0L) + partialTick;

        if (liquid == ShowerLiquid.GOO) {
            state.packedLight = LightCoordsUtil.FULL_BRIGHT;
        } else if (level != null) {
            int floorBlockY = Mth.floor(floorWorldY + 0.05);
            scratchLightPos.set(pos.getX(), floorBlockY, pos.getZ());
            int bLight = Math.max(
                    level.getBrightness(LightLayer.BLOCK, pos),
                    level.getBrightness(LightLayer.BLOCK, scratchLightPos)
            );
            int sLight = Math.max(
                    level.getBrightness(LightLayer.SKY, pos),
                    level.getBrightness(LightLayer.SKY, scratchLightPos)
            );
            state.packedLight = LightCoordsUtil.pack(bLight, sLight);
        } else {
            state.packedLight = state.lightCoords;
        }
    }

    @Override
    public void submit(
            ShowerRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        if (!state.shouldRender) {
            return;
        }
        final float cx = state.nozzleX;
        final float cz = state.nozzleZ;
        final float topY = state.nozzleTopY;
        final float floorY = state.floorLocalY;
        final float puddleY = floorY + ShowerBowlLogic.SHOWER_PUDDLE_Y_OFFSET;
        final float height = topY - floorY;
        if (height <= 0.05f) {
            return;
        }

        final Identifier liquidTex = textureFor(state.liquid);
        final int light = state.packedLight;
        final float animTime = state.animTime;

        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(liquidTex),
                (pose, consumer) -> {
                    Matrix4f mat = pose.pose();
                    emitFallingStreamAssembly(pose, mat, consumer, cx, cz, topY, floorY, puddleY, height, animTime, light);
                }
        );
    }

    public static Identifier textureFor(ShowerLiquid liquid) {
        if (liquid == ShowerLiquid.WHITE) {
            return TEX_LIQUID_WHITE;
        }
        if (liquid == ShowerLiquid.GOO) {
            return TEX_LIQUID_GOO;
        }
        return TEX_LIQUID_BLACK;
    }

    // -------------------------------------------------------------------------
    // Geometry: Central Core Jet + 4 Outer Micro-Streams + Glossy Floor Puddle
    // -------------------------------------------------------------------------

    private static void emitFallingStreamAssembly(
            PoseStack.Pose pose,
            Matrix4f mat,
            VertexConsumer consumer,
            float cx,
            float cz,
            float topY,
            float floorY,
            float puddleY,
            float height,
            float animTime,
            int light
    ) {
        // 1. Central glossy core jet (3 stacked bands with subtle viscous taper & wave pulse)
        float coreScroll = -animTime * 0.17f;
        float coreBaseR = 0.046f + 0.004f * Mth.sin(animTime * 0.35f);
        float coreBottomR = 0.056f + 0.005f * Mth.cos(animTime * 0.42f);
        emitVerticalFlowCylinder(
                pose, mat, consumer,
                CORE_SEGMENTS, CORE_COS, CORE_SIN,
                cx, cz, cx, cz,
                topY, puddleY,
                coreBaseR, coreBottomR,
                coreScroll, height * 1.45f,
                255, 255, 255, 255, light
        );

        // 2. Four sleek outer micro-streams fanning gently from spray plate to floor puddle
        float topSpread = 0.088f;
        float botSpread = 0.118f + Math.min(0.035f, height * 0.008f);
        for (int s = 0; s < 4; s++) {
            float dx = MICRO_DIR_X[s];
            float dz = MICRO_DIR_Z[s];
            float phase = MICRO_PHASE[s];
            float sway = 0.005f * Mth.sin(animTime * 0.45f + phase);

            float sxTop = cx + dx * topSpread;
            float szTop = cz + dz * topSpread;
            float sxBot = cx + dx * (botSpread + sway);
            float szBot = cz + dz * (botSpread - sway);

            float rTop = 0.020f + 0.002f * Mth.sin(animTime * 0.50f + phase);
            float rBot = 0.024f + 0.003f * Mth.cos(animTime * 0.40f + phase);
            float vScroll = -animTime * (0.20f + 0.015f * s) - phase * 0.12f;

            emitVerticalFlowCylinder(
                    pose, mat, consumer,
                    MICRO_SEGMENTS, MICRO_COS, MICRO_SIN,
                    sxTop, szTop, sxBot, szBot,
                    topY, puddleY,
                    rTop, rBot,
                    vScroll, height * 1.75f,
                    245, 248, 255, 255, light
            );
        }

        // 3. Glossy animated puddle & impact splash crown resting flush at floorY + 0.015
        emitAnimatedFloorPuddle(pose, mat, consumer, cx, cz, floorY, puddleY, animTime, light);
    }

    private static void emitVerticalFlowCylinder(
            PoseStack.Pose pose,
            Matrix4f mat,
            VertexConsumer consumer,
            int segments,
            float[] cosTable,
            float[] sinTable,
            float topCx,
            float topCz,
            float botCx,
            float botCz,
            float topY,
            float botY,
            float topR,
            float botR,
            float vScroll,
            float vTile,
            int r,
            int g,
            int b,
            int a,
            int light
    ) {
        float vTop = vScroll;
        float vBot = vScroll + vTile;
        for (int i = 0; i < segments; i++) {
            int j = i + 1;
            float c0 = cosTable[i];
            float s0 = sinTable[i];
            float c1 = cosTable[j];
            float s1 = sinTable[j];

            float u0 = (float) i / segments;
            float u1 = (float) j / segments;

            float bx0 = botCx + c0 * botR;
            float bz0 = botCz + s0 * botR;
            float bx1 = botCx + c1 * botR;
            float bz1 = botCz + s1 * botR;

            float tx0 = topCx + c0 * topR;
            float tz0 = topCz + s0 * topR;
            float tx1 = topCx + c1 * topR;
            float tz1 = topCz + s1 * topR;

            // Average outward radial normal for smooth specular highlight across the falling column
            float nx = (c0 + c1) * 0.5f;
            float nz = (s0 + s1) * 0.5f;
            float invLen = 1.0f / Math.max(1.0e-4f, Mth.sqrt(nx * nx + nz * nz));
            nx *= invLen;
            nz *= invLen;

            // Outward CCW winding (matches Minecraft/OpenGL right-handed culling: (p0 - p1) x +Y = outward)
            emitQuad(
                    pose, mat, consumer,
                    bx1, botY, bz1, u1, vBot,
                    bx0, botY, bz0, u0, vBot,
                    tx0, topY, tz0, u0, vTop,
                    tx1, topY, tz1, u1, vTop,
                    r, g, b, a, light,
                    nx, 0.0f, nz
            );
        }
    }

    /**
     * Emits a non-degenerate animated glossy puddle + raised splash crown flush at
     * {@code puddleY = floorY + 0.015}. Uses a small central cap + two concentric 16-segment
     * annulus rings + a glossy skirt down to {@code floorY + 0.002} (zero degenerate triangles).
     */
    private static void emitAnimatedFloorPuddle(
            PoseStack.Pose pose,
            Matrix4f mat,
            VertexConsumer consumer,
            float cx,
            float cz,
            float floorY,
            float puddleY,
            float animTime,
            int light
    ) {
        float pulse = 0.018f * Mth.sin(animTime * 0.30f);
        float crownY = puddleY + 0.022f + 0.006f * Mth.sin(animTime * 0.55f);
        float rCap = 0.032f;
        float rMid = 0.145f + pulse * 0.5f;
        float rOuter = 0.325f + pulse;
        float radialScroll = -animTime * 0.06f;

        // Central non-degenerate square cap under the core jet impact
        emitQuad(
                pose, mat, consumer,
                cx - rCap, crownY, cz - rCap, 0.45f, 0.45f,
                cx - rCap, crownY, cz + rCap, 0.45f, 0.55f,
                cx + rCap, crownY, cz + rCap, 0.55f, 0.55f,
                cx + rCap, crownY, cz - rCap, 0.55f, 0.45f,
                255, 255, 255, 255, light,
                0.0f, 1.0f, 0.0f
        );

        // Ring 1 (raised splash crown -> mid puddle) & Ring 2 (mid puddle -> outer wavy apron)
        for (int i = 0; i < PUDDLE_SEGMENTS; i++) {
            int j = i + 1;
            float c0 = PUDDLE_COS[i];
            float s0 = PUDDLE_SIN[i];
            float c1 = PUDDLE_COS[j];
            float s1 = PUDDLE_SIN[j];

            float wave0 = 0.018f * Mth.sin(animTime * 0.38f + i * 1.18f);
            float wave1 = 0.018f * Mth.sin(animTime * 0.38f + j * 1.18f);

            float rOut0 = rOuter + wave0;
            float rOut1 = rOuter + wave1;

            float x0a = cx + c0 * rCap;
            float z0a = cz + s0 * rCap;
            float x1a = cx + c1 * rCap;
            float z1a = cz + s1 * rCap;

            float x0m = cx + c0 * rMid;
            float z0m = cz + s0 * rMid;
            float x1m = cx + c1 * rMid;
            float z1m = cz + s1 * rMid;

            float x0o = cx + c0 * rOut0;
            float z0o = cz + s0 * rOut0;
            float x1o = cx + c1 * rOut1;
            float z1o = cz + s1 * rOut1;

            float u0 = (float) i / PUDDLE_SEGMENTS;
            float u1 = (float) j / PUDDLE_SEGMENTS;
            float vIn = radialScroll;
            float vMid = radialScroll + 0.45f;
            float vOut = radialScroll + 0.95f;

            // Inner splash crown slope (CCW +Y upward: (ix1-ix0) x (ox1-ix1) = +Y)
            emitQuad(
                    pose, mat, consumer,
                    x0a, crownY, z0a, u0, vIn,
                    x1a, crownY, z1a, u1, vIn,
                    x1m, puddleY, z1m, u1, vMid,
                    x0m, puddleY, z0m, u0, vMid,
                    255, 255, 255, 255, light,
                    0.0f, 1.0f, 0.0f
            );

            // Outer glossy puddle apron (CCW +Y upward)
            emitQuad(
                    pose, mat, consumer,
                    x0m, puddleY, z0m, u0, vMid,
                    x1m, puddleY, z1m, u1, vMid,
                    x1o, puddleY, z1o, u1, vOut,
                    x0o, puddleY, z0o, u0, vOut,
                    250, 250, 255, 255, light,
                    0.0f, 1.0f, 0.0f
            );

            // Subtle glossy outer puddle lip down to floorY + 0.002 (CCW outward)
            float lipBotY = floorY + 0.002f;
            float nx = (c0 + c1) * 0.5f;
            float nz = (s0 + s1) * 0.5f;
            float invLen = 1.0f / Math.max(1.0e-4f, Mth.sqrt(nx * nx + nz * nz));
            emitQuad(
                    pose, mat, consumer,
                    x1o, lipBotY, z1o, u1, vOut,
                    x0o, lipBotY, z0o, u0, vOut,
                    x0o, puddleY, z0o, u0, vOut + 0.1f,
                    x1o, puddleY, z1o, u1, vOut + 0.1f,
                    235, 235, 242, 255, light,
                    nx * invLen, 0.0f, nz * invLen
            );
        }
    }

    private static void emitQuad(
            PoseStack.Pose pose,
            Matrix4f mat,
            VertexConsumer consumer,
            float x0, float y0, float z0, float u0, float v0,
            float x1, float y1, float z1, float u1, float v1,
            float x2, float y2, float z2, float u2, float v2,
            float x3, float y3, float z3, float u3, float v3,
            int r, int g, int b, int a,
            int light,
            float nx, float ny, float nz
    ) {
        consumer.addVertex(mat, x0, y0, z0).setColor(r, g, b, a).setUv(u0, v0)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x1, y1, z1).setColor(r, g, b, a).setUv(u1, v1)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x2, y2, z2).setColor(r, g, b, a).setUv(u2, v2)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x3, y3, z3).setColor(r, g, b, a).setUv(u3, v3)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
    }

    /** Extracted per-frame render state for {@link LatexShowerBlockEntityRenderer}. */
    public static final class ShowerRenderState extends BlockEntityRenderState {
        public boolean shouldRender = false;
        public ShowerLiquid liquid = ShowerLiquid.EMPTY;
        public float nozzleX = 0.5f;
        public float nozzleZ = 5.5f / 16.0f;
        public float nozzleTopY = NOZZLE_LOCAL_TOP_Y;
        public float floorLocalY = -3.0f;
        public float animTime = 0.0f;
        public int packedLight = LightCoordsUtil.FULL_BRIGHT;
    }
}
