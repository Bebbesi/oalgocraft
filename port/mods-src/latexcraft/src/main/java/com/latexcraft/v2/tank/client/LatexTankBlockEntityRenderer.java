package com.latexcraft.v2.tank.client;

import com.latexcraft.v2.LatexV2Contracts.TankLiquidType;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.tank.LatexTankBlock;
import com.latexcraft.v2.tank.LatexTankBlockEntity;
import com.latexcraft.v2.tank.LatexTankTier;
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
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.resources.Identifier;
import net.minecraft.util.ARGB;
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
 * MC 26.4 {@link BlockEntityRenderer} rendering a single, seamless, true multi-block 24-segment
 * cylindrical industrial gunmetal-steel and containment-glass vat spanning the full
 * {@code W x H x W} footprint ({@code 1x1x2}, {@code 2x2x2}, {@code 2x2x3}, {@code 3x3x4}) from
 * the canonical {@code (0,0,0)} controller block entity.
 *
 * <p>Bliss Vulkan &amp; vanilla safe render order:
 * <ol>
 *   <li>Opaque brushed-gunmetal steel plinth, non-degenerate interior floor, structural stanchions,
 *       horizontal hoops, open-top rolled rim, catwalk flange ({@code LARGE}/{@code GIANT}),
 *       exterior steel access ladder, and sight-gauge backing ({@link RenderTypes#entitySolid}).</li>
 *   <li>Opaque industrial caution collars on {@code LARGE} &amp; {@code GIANT}
 *       ({@link RenderTypes#entitySolid}).</li>
 *   <li>Opaque glossy animated cylindrical liquid column (side walls, non-degenerate two-ring top
 *       meniscus disc, non-degenerate bottom disc, and sight-gauge level bar) using dedicated
 *       seamless {@code textures/entity/tank_liquid_{black,white,goo}.png} on
 *       {@link RenderTypes#entitySolid} so it writes depth cleanly BEFORE translucent glass.</li>
 *   <li>Single-shell crystal-clear outer containment glass cylinder submitted at
 *       {@code collector.order(1)} using {@link RenderTypes#entityTranslucent} with subtle alpha
 *       ({@code 52/255}) so liquid is 100% visible from every angle under Bliss Vulkan and vanilla.</li>
 * </ol>
 */
public final class LatexTankBlockEntityRenderer
        implements BlockEntityRenderer<LatexTankBlockEntity, LatexTankBlockEntityRenderer.TankRenderState> {

    private static final int SEGMENTS = 24;
    private static final int GLASS_OUTER_ALPHA = 52;

    private static final float[] RING_COS = new float[SEGMENTS + 1];
    private static final float[] RING_SIN = new float[SEGMENTS + 1];
    private static final float[][] STANCHION_COS = new float[LatexTankTier.values().length][];
    private static final float[][] STANCHION_SIN = new float[LatexTankTier.values().length][];
    /** Pre-cached sight-gauge outward direction indexed by {@code [facing.get2DDataValue()][hasLadder ? 1 : 0]}. */
    private static final float[][] GAUGE_DIR_X = new float[4][2];
    private static final float[][] GAUGE_DIR_Z = new float[4][2];

    private static final Identifier TEX_STEEL_GUNMETAL = ModIdsV2.id("textures/entity/tank_steel_gunmetal.png");
    private static final Identifier TEX_LIQUID_BLACK = ModIdsV2.id("textures/entity/tank_liquid_black.png");
    private static final Identifier TEX_LIQUID_WHITE = ModIdsV2.id("textures/entity/tank_liquid_white.png");
    private static final Identifier TEX_LIQUID_GOO = ModIdsV2.id("textures/entity/tank_liquid_goo.png");
    private static final Identifier TEX_GLASS = ModIdsV2.id("textures/block/tank_glass_v2.png");
    private static final Identifier TEX_CAUTION = ModIdsV2.id("textures/block/tank_caution_trim_v2.png");

    /** Reusable render-thread scratch coordinate avoiding per-frame {@link BlockPos} allocations. */
    private final BlockPos.MutableBlockPos scratchLightPos = new BlockPos.MutableBlockPos();

    static {
        for (int i = 0; i <= SEGMENTS; i++) {
            double angle = (2.0 * Math.PI * i) / SEGMENTS;
            RING_COS[i] = (float) Math.cos(angle);
            RING_SIN[i] = (float) Math.sin(angle);
        }
        for (LatexTankTier tier : LatexTankTier.values()) {
            int ribs = tier.stanchionCount();
            float[] cosArr = new float[ribs];
            float[] sinArr = new float[ribs];
            for (int i = 0; i < ribs; i++) {
                double theta = (2.0 * Math.PI * i) / ribs + (Math.PI / ribs);
                cosArr[i] = (float) Math.cos(theta);
                sinArr[i] = (float) Math.sin(theta);
            }
            STANCHION_COS[tier.ordinal()] = cosArr;
            STANCHION_SIN[tier.ordinal()] = sinArr;
        }
        for (Direction dir : Direction.Plane.HORIZONTAL) {
            int idx = dir.get2DDataValue();
            double baseAngle = Math.atan2(dir.getStepZ(), dir.getStepX());
            GAUGE_DIR_X[idx][0] = (float) Math.cos(baseAngle);
            GAUGE_DIR_Z[idx][0] = (float) Math.sin(baseAngle);
            GAUGE_DIR_X[idx][1] = (float) Math.cos(baseAngle + 0.42);
            GAUGE_DIR_Z[idx][1] = (float) Math.sin(baseAngle + 0.42);
        }
    }

    public LatexTankBlockEntityRenderer(BlockEntityRendererProvider.Context context) {
        // Context retained for standard BlockEntityRendererProvider::new signature.
    }

    @Override
    public boolean shouldRenderOffScreen() {
        // Frustum-cull against the exact cached multiblock AABB returned by getRenderBoundingBox().
        return false;
    }

    @Override
    public int getViewDistance() {
        return 128;
    }

    @Override
    public AABB getRenderBoundingBox(LatexTankBlockEntity blockEntity) {
        boolean isCtrl = blockEntity.isController();
        boolean assembled = isCtrl && blockEntity.isAssembled();
        AABB cached = blockEntity.getCachedRenderBounds(assembled, isCtrl);
        if (cached != null) {
            return cached;
        }
        BlockPos pos = blockEntity.getBlockPos();
        AABB computed;
        if (!isCtrl) {
            computed = new AABB(pos);
        } else if (assembled) {
            LatexTankTier tier = blockEntity.getTier();
            int ox = pos.getX();
            int oy = pos.getY();
            int oz = pos.getZ();
            computed = new AABB(
                    tier.renderMinX(ox), tier.renderMinY(oy), tier.renderMinZ(oz),
                    tier.renderMaxX(ox), tier.renderMaxY(oy), tier.renderMaxZ(oz)
            );
        } else {
            computed = new AABB(
                    pos.getX() - 0.5, pos.getY() - 0.1, pos.getZ() - 0.5,
                    pos.getX() + 1.5, pos.getY() + 1.5, pos.getZ() + 1.5
            );
        }
        blockEntity.cacheRenderBounds(computed, assembled, isCtrl);
        return computed;
    }

    @Override
    public TankRenderState createRenderState() {
        return new TankRenderState();
    }

    @Override
    public void extractRenderState(
            LatexTankBlockEntity blockEntity,
            TankRenderState state,
            float partialTick,
            Vec3 cameraPos,
            ModelFeatureRenderer.@Nullable CrumblingOverlay breakProgress
    ) {
        BlockEntityRenderer.super.extractRenderState(blockEntity, state, partialTick, cameraPos, breakProgress);
        BlockState blockState = blockEntity.getBlockState();
        boolean isCtrl = blockEntity.isController()
                && (!blockState.hasProperty(LatexTankBlock.CONTROLLER)
                || blockState.getValue(LatexTankBlock.CONTROLLER));
        state.shouldRender = isCtrl;
        if (!isCtrl) {
            return;
        }

        state.tier = blockEntity.getTier();
        state.assembled = blockEntity.isAssembled();
        state.widthBlocks = state.assembled ? state.tier.widthBlocks() : 1;
        state.heightBlocks = state.assembled ? state.tier.heightBlocks() : 1;
        state.facing = blockState.hasProperty(LatexTankBlock.FACING)
                ? blockState.getValue(LatexTankBlock.FACING)
                : Direction.NORTH;

        state.liquidType = blockEntity.getDirectLiquidType();
        state.fillRatio = state.tier.multiblockFillRatio(blockEntity.getDirectFillAmount());

        Level level = blockEntity.getLevel();
        state.animTime = (level != null ? level.getGameTime() : 0L) + partialTick;
        if (level != null) {
            // Sample max light across controller origin & top-center using reusable scratch pos (zero alloc).
            BlockPos origin = blockEntity.getBlockPos();
            scratchLightPos.set(
                    origin.getX() + (state.widthBlocks >> 1),
                    origin.getY() + state.heightBlocks,
                    origin.getZ() + (state.widthBlocks >> 1)
            );
            int bLight = Math.max(
                    level.getBrightness(LightLayer.BLOCK, origin),
                    level.getBrightness(LightLayer.BLOCK, scratchLightPos)
            );
            int sLight = Math.max(
                    level.getBrightness(LightLayer.SKY, origin),
                    level.getBrightness(LightLayer.SKY, scratchLightPos)
            );
            if (state.liquidType == TankLiquidType.GOO && state.fillRatio > 0.01f) {
                bLight = Math.max(bLight, 9);
            }
            state.packedLight = LightCoordsUtil.pack(bLight, sLight);
        } else {
            state.packedLight = state.lightCoords;
        }
    }

    @Override
    public void submit(
            TankRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        if (!state.shouldRender) {
            return;
        }

        final LatexTankTier tier = state.tier;
        final float w = state.widthBlocks;
        final float h = state.heightBlocks;
        final float cx = w * 0.5f;
        final float cz = w * 0.5f;
        final float outerR = w * LatexTankTier.MULTIBLOCK_OUTER_RADIUS_RATIO;
        final float innerR = w * LatexTankTier.MULTIBLOCK_INNER_RADIUS_RATIO;
        final float glassR = outerR - 0.016f;
        final int light = state.packedLight;
        final Direction facing = state.facing;
        final float fillRatio = state.fillRatio;
        final TankLiquidType liquidType = state.liquidType;
        final float animTime = state.animTime;
        final boolean hasLadder = tier.hasAccessLadder() && state.assembled;

        // 1. Opaque brushed-gunmetal steel frame, plinth, stanchions, hoops, open rim, ladder & gauge
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(TEX_STEEL_GUNMETAL),
                (pose, consumer) -> emitSteelStructure(
                        pose, consumer, tier, cx, cz, outerR, innerR, h, facing, hasLadder, light
                )
        );

        // 2. Opaque industrial caution trim collars on Large (2x2x3) and Giant (3x3x4)
        if (tier.hasCatwalkCollar() && state.assembled) {
            collector.submitCustomGeometry(
                    poseStack,
                    RenderTypes.entitySolid(TEX_CAUTION),
                    (pose, consumer) -> emitCautionCollars(pose, consumer, cx, cz, outerR, h, light)
            );
        }

        // 3. Opaque glossy animated liquid column + sight-gauge bar (entitySolid -> writes depth BEFORE glass!)
        if (fillRatio > 0.001f && liquidType != null && liquidType.isFilled()) {
            final float minY = LatexTankTier.MULTIBLOCK_BASE_FLOOR_Y;
            final float maxY = Math.max(minY + 0.1f, h - LatexTankTier.MULTIBLOCK_TOP_RIM_MARGIN_Y);
            final float topY = Mth.lerp(fillRatio, minY, maxY);
            final int liquidLight = (liquidType == TankLiquidType.GOO) ? LightCoordsUtil.FULL_BRIGHT : light;
            final Identifier liquidTex = liquidTextureFor(liquidType);

            collector.submitCustomGeometry(
                    poseStack,
                    RenderTypes.entitySolid(liquidTex),
                    (pose, consumer) -> {
                        emitGlossyLiquidColumn(
                                pose, consumer, cx, cz, innerR, minY, topY, maxY,
                                liquidLight, animTime
                        );
                        emitSightGaugeFill(
                                pose, consumer, cx, cz, outerR, h, fillRatio, facing, hasLadder, liquidLight
                        );
                    }
            );
        }

        // 4. Single-shell outer containment glass cylinder at order(1) so Bliss Vulkan NEVER depth-culls liquid!
        collector.order(1).submitCustomGeometry(
                poseStack,
                RenderTypes.entityTranslucent(TEX_GLASS),
                (pose, consumer) -> emitGlassShell(
                        pose, consumer, cx, cz, glassR, 0.135f, h - 0.115f, light
                )
        );
    }

    private static Identifier liquidTextureFor(TankLiquidType liquidType) {
        return switch (liquidType) {
            case WHITE_LATEX -> TEX_LIQUID_WHITE;
            case GOO -> TEX_LIQUID_GOO;
            case BLACK_LATEX, EMPTY -> TEX_LIQUID_BLACK;
        };
    }

    private static int steelTierBrightness(LatexTankTier tier) {
        return switch (tier) {
            case SMALL -> 238;
            case MEDIUM -> 226;
            case LARGE -> 212;
            case GIANT -> 200;
        };
    }

    private static int scaleNeutralArgb(int baseScale, float factor) {
        int r = Math.clamp((int) (baseScale * factor * 0.98f), 0, 255);
        int g = Math.clamp((int) (baseScale * factor * 1.00f), 0, 255);
        int b = Math.clamp((int) (baseScale * factor * 1.03f), 0, 255);
        return ARGB.color(255, r, g, b);
    }

    // -------------------------------------------------------------------------
    // Pass 1: Cylindrical Gunmetal Steel Plinth, Hoops, Stanchions, Rim & Ladder
    // -------------------------------------------------------------------------

    private static void emitSteelStructure(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            LatexTankTier tier,
            float cx,
            float cz,
            float outerR,
            float innerR,
            float h,
            Direction facing,
            boolean hasLadder,
            int light
    ) {
        Matrix4f mat = pose.pose();
        int baseScale = steelTierBrightness(tier);
        int plinthColor = scaleNeutralArgb(baseScale, 0.96f);
        int rimColor = scaleNeutralArgb(baseScale, 1.05f);
        int ribColor = scaleNeutralArgb(baseScale, 0.88f);
        int ladderColor = scaleNeutralArgb(baseScale, 0.98f);
        int underColor = scaleNeutralArgb(baseScale, 0.72f);

        // 1a. Heavy cylindrical base plinth (y = 0.00 .. 0.135) + non-degenerate steel floor discs
        float baseR = outerR + 0.015f;
        emitCylinderBand(pose, mat, consumer, cx, cz, baseR, 0.0f, 0.135f, 0.0f, 1.0f, plinthColor, light, false);
        emitFilledDisk(pose, mat, consumer, cx, cz, baseR, 0.125f, 1.0f, plinthColor, light);
        emitFilledDisk(pose, mat, consumer, cx, cz, baseR, 0.002f, -1.0f, underColor, light);

        // 1b. Open-top rolled steel upper rim collar (hollow annulus from innerR to outerR + flange)
        float rimOuter = outerR + (tier.hasCatwalkCollar() ? 0.065f : 0.025f);
        float rimInner = Math.max(0.15f, innerR + 0.005f);
        float rimBot = h - 0.12f;
        float rimTop = h;
        emitCylinderBand(pose, mat, consumer, cx, cz, rimOuter, rimBot, rimTop, 0.0f, 1.0f, rimColor, light, false);
        emitCylinderBand(pose, mat, consumer, cx, cz, rimInner, rimBot, rimTop, 0.0f, 1.0f, plinthColor, light, true);
        emitAnnulusDisk(pose, mat, consumer, cx, cz, rimInner, rimOuter, rimTop, 1.0f, rimColor, light);
        emitAnnulusDisk(pose, mat, consumer, cx, cz, rimInner, rimOuter, rimBot, -1.0f, ribColor, light);

        // 1c. Intermediate horizontal structural steel hoops every whole block height
        int wholeStories = (int) Math.floor(h);
        for (int story = 1; story < wholeStories; story++) {
            float hy0 = story - 0.045f;
            float hy1 = story + 0.045f;
            float hoopR = outerR + 0.012f;
            emitCylinderBand(pose, mat, consumer, cx, cz, hoopR, hy0, hy1, 0.15f, 0.85f, ribColor, light, false);
            emitAnnulusDisk(pose, mat, consumer, cx, cz, outerR - 0.02f, hoopR, hy1, 1.0f, rimColor, light);
            emitAnnulusDisk(pose, mat, consumer, cx, cz, outerR - 0.02f, hoopR, hy0, -1.0f, plinthColor, light);
        }

        // 1d. Vertical structural steel stanchions (pre-cached trig tables, zero per-frame Math.cos/sin)
        float[] ribCos = STANCHION_COS[tier.ordinal()];
        float[] ribSin = STANCHION_SIN[tier.ordinal()];
        float ribHalfW = (tier == LatexTankTier.SMALL) ? 0.032f : 0.048f;
        float ribDepth = (tier == LatexTankTier.SMALL) ? 0.034f : 0.052f;
        for (int i = 0; i < ribCos.length; i++) {
            float cos = ribCos[i];
            float sin = ribSin[i];
            emitOrientedBox(
                    pose, mat, consumer,
                    cx + cos * (outerR + ribDepth * 0.25f),
                    0.12f,
                    cz + sin * (outerR + ribDepth * 0.25f),
                    cos, sin,
                    ribDepth * 0.5f, ribHalfW, h - 0.22f,
                    ribColor, light
            );
        }

        // 1e. Exterior steel access ladder on FACING side (Medium/Large/Giant)
        float fx = facing.getStepX();
        float fz = facing.getStepZ();
        float tx = -fz; // right tangent along front face
        float tz = fx;

        if (hasLadder && h >= 1.8f) {
            float ladderDist = outerR + (tier.hasCatwalkCollar() ? 0.075f : 0.055f);
            float railSpread = 0.22f;
            float railThick = 0.024f;
            float ladderTop = h + 0.08f;

            // Left & right vertical ladder rails
            emitOrientedBox(
                    pose, mat, consumer,
                    cx + fx * ladderDist - tx * railSpread, 0.10f, cz + fz * ladderDist - tz * railSpread,
                    fx, fz, railThick, railThick, ladderTop - 0.10f,
                    ladderColor, light
            );
            emitOrientedBox(
                    pose, mat, consumer,
                    cx + fx * ladderDist + tx * railSpread, 0.10f, cz + fz * ladderDist + tz * railSpread,
                    fx, fz, railThick, railThick, ladderTop - 0.10f,
                    ladderColor, light
            );

            // Horizontal steel rungs every 0.30 blocks
            for (float ry = 0.26f; ry <= h - 0.08f; ry += 0.30f) {
                emitOrientedBox(
                        pose, mat, consumer,
                        cx + fx * ladderDist, ry, cz + fz * ladderDist,
                        fx, fz, 0.018f, railSpread, 0.032f,
                        rimColor, light
                );
            }
        }

        // 1f. Sight-level gauge dark steel backing frame (pre-cached direction lookup, zero trig per frame)
        int dirIdx = facing.get2DDataValue();
        int ladderSlot = hasLadder ? 1 : 0;
        float gx = GAUGE_DIR_X[dirIdx][ladderSlot];
        float gz = GAUGE_DIR_Z[dirIdx][ladderSlot];
        float gaugeR = outerR + 0.022f;
        emitOrientedBox(
                pose, mat, consumer,
                cx + gx * gaugeR, 0.18f, cz + gz * gaugeR,
                gx, gz, 0.020f, 0.055f, Math.max(0.4f, h - 0.36f),
                0xFF424A54, light
        );
    }

    // -------------------------------------------------------------------------
    // Pass 2: Caution Hazard Collars (Large & Giant)
    // -------------------------------------------------------------------------

    private static void emitCautionCollars(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float cx,
            float cz,
            float outerR,
            float h,
            int light
    ) {
        Matrix4f mat = pose.pose();
        emitCylinderBand(pose, mat, consumer, cx, cz, outerR + 0.019f, 0.025f, 0.11f, 0.14f, 0.86f, 0xFFFFFFFF, light, false);
        emitCylinderBand(pose, mat, consumer, cx, cz, outerR + 0.069f, h - 0.105f, h - 0.035f, 0.14f, 0.86f, 0xFFFFFFFF, light, false);
    }

    // -------------------------------------------------------------------------
    // Pass 3: Opaque Glossy Animated Liquid Column, Meniscus, Bottom Disc & Gauge
    // -------------------------------------------------------------------------

    private static void emitGlossyLiquidColumn(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float cx,
            float cz,
            float radius,
            float minY,
            float topY,
            float maxY,
            int packedLight,
            float animTime
    ) {
        Matrix4f mat = pose.pose();
        float vScroll = (animTime * 0.008f) % 1.0f;
        float heightSpan = Math.max(0.05f, topY - minY);
        float vTop = vScroll + Math.max(0.25f, heightSpan * 0.75f);
        float uTiles = Math.max(2.0f, Math.round(radius * 3.0f));
        float maxSurfaceY = maxY + 0.04f;
        float innerWallR = Math.max(0.05f, radius - 0.004f);

        // 3a. Cylindrical liquid side walls (outer visible through glass + inset inner when diving inside)
        for (int i = 0; i < SEGMENTS; i++) {
            int j = i + 1;
            float c0 = RING_COS[i];
            float s0 = RING_SIN[i];
            float c1 = RING_COS[j];
            float s1 = RING_SIN[j];

            float x0 = cx + c0 * radius;
            float z0 = cz + s0 * radius;
            float x1 = cx + c1 * radius;
            float z1 = cz + s1 * radius;

            float ix0 = cx + c0 * innerWallR;
            float iz0 = cz + s0 * innerWallR;
            float ix1 = cx + c1 * innerWallR;
            float iz1 = cz + s1 * innerWallR;

            float ty0 = Math.min(maxSurfaceY, topY + meniscusWave(animTime, i));
            float ty1 = Math.min(maxSurfaceY, topY + meniscusWave(animTime, j));

            // Gentle travelling glossy sheen without darkening the painted liquid texture
            float glint = 0.5f + 0.5f * Mth.sin(animTime * 0.04f + i * 0.52f);
            int shade = 234 + (int) (glint * 21.0f);

            float nx = (c0 + c1) * 0.5f;
            float nz = (s0 + s1) * 0.5f;
            float u0 = (i / (float) SEGMENTS) * uTiles;
            float u1 = (j / (float) SEGMENTS) * uTiles;

            // Outer liquid cylinder face (CCW outward)
            emitQuad(
                    pose, mat, consumer,
                    x1, minY, z1, u1, vScroll,
                    x0, minY, z0, u0, vScroll,
                    x0, ty0, z0, u0, vTop,
                    x1, ty1, z1, u1, vTop,
                    shade, shade, shade, 255, packedLight, nx, 0.0f, nz
            );
            // Inner liquid cylinder face (CCW inward, visible when swimming inside tank)
            emitQuad(
                    pose, mat, consumer,
                    ix0, minY, iz0, u0, vScroll,
                    ix1, minY, iz1, u1, vScroll,
                    ix1, ty1, iz1, u1, vTop,
                    ix0, ty0, iz0, u0, vTop,
                    shade, shade, shade, 255, packedLight, -nx, 0.0f, -nz
            );
        }

        // 3b. Non-degenerate two-ring concentric animated liquid top meniscus disc
        //     Inner cap: 12 strictly convex kite quads (4 distinct vertices each, ZERO degenerate quads!)
        //     Outer ring: 24 annulus quads sharing every boundary vertex 1:1 with the 12 inner kites.
        float midRadius = radius * 0.52f;
        float centerY = Math.min(maxSurfaceY, topY + Mth.sin(animTime * 0.11f) * 0.010f);
        float uvScale = Math.max(0.45f, radius * 0.55f);
        float uDrift = (animTime * 0.005f) % 1.0f;
        float vDrift = (animTime * 0.004f) % 1.0f;
        float cu = 0.5f + uDrift;
        float cv = 0.5f + vDrift;

        // Inner cap: 12 non-degenerate kite quads (sectors 2k, 2k+1, 2k+2)
        for (int i = 0; i < SEGMENTS; i += 2) {
            int i1 = i + 1;
            int i2 = i + 2;

            float c0 = RING_COS[i];
            float s0 = RING_SIN[i];
            float c1 = RING_COS[i1];
            float s1 = RING_SIN[i1];
            float c2 = RING_COS[i2];
            float s2 = RING_SIN[i2];

            float mx0 = cx + c0 * midRadius;
            float mz0 = cz + s0 * midRadius;
            float mx1 = cx + c1 * midRadius;
            float mz1 = cz + s1 * midRadius;
            float mx2 = cx + c2 * midRadius;
            float mz2 = cz + s2 * midRadius;

            float my0 = Math.min(maxSurfaceY, topY + midRippleWave(animTime, i));
            float my1 = Math.min(maxSurfaceY, topY + midRippleWave(animTime, i1));
            float my2 = Math.min(maxSurfaceY, topY + midRippleWave(animTime, i2));

            float mu0 = cu + c0 * (uvScale * 0.52f);
            float mv0 = cv + s0 * (uvScale * 0.52f);
            float mu1 = cu + c1 * (uvScale * 0.52f);
            float mv1 = cv + s1 * (uvScale * 0.52f);
            float mu2 = cu + c2 * (uvScale * 0.52f);
            float mv2 = cv + s2 * (uvScale * 0.52f);

            // Top meniscus (+Y CCW)
            emitQuad(
                    pose, mat, consumer,
                    cx, centerY, cz, cu, cv,
                    mx2, my2, mz2, mu2, mv2,
                    mx1, my1, mz1, mu1, mv1,
                    mx0, my0, mz0, mu0, mv0,
                    255, 255, 255, 255, packedLight, 0.0f, 1.0f, 0.0f
            );
            // Underside (-Y CCW, visible looking upward while submerged)
            emitQuad(
                    pose, mat, consumer,
                    cx, centerY, cz, cu, cv,
                    mx0, my0, mz0, mu0, mv0,
                    mx1, my1, mz1, mu1, mv1,
                    mx2, my2, mz2, mu2, mv2,
                    236, 236, 236, 255, packedLight, 0.0f, -1.0f, 0.0f
            );
        }

        // Outer annulus ring: 24 non-degenerate quads (midRadius -> radius)
        for (int i = 0; i < SEGMENTS; i++) {
            int j = i + 1;
            float c0 = RING_COS[i];
            float s0 = RING_SIN[i];
            float c1 = RING_COS[j];
            float s1 = RING_SIN[j];

            float mx0 = cx + c0 * midRadius;
            float mz0 = cz + s0 * midRadius;
            float mx1 = cx + c1 * midRadius;
            float mz1 = cz + s1 * midRadius;
            float my0 = Math.min(maxSurfaceY, topY + midRippleWave(animTime, i));
            float my1 = Math.min(maxSurfaceY, topY + midRippleWave(animTime, j));

            float ox0 = cx + c0 * radius;
            float oz0 = cz + s0 * radius;
            float ox1 = cx + c1 * radius;
            float oz1 = cz + s1 * radius;
            float oy0 = Math.min(maxSurfaceY, topY + meniscusWave(animTime, i));
            float oy1 = Math.min(maxSurfaceY, topY + meniscusWave(animTime, j));

            float mu0 = cu + c0 * (uvScale * 0.52f);
            float mv0 = cv + s0 * (uvScale * 0.52f);
            float mu1 = cu + c1 * (uvScale * 0.52f);
            float mv1 = cv + s1 * (uvScale * 0.52f);
            float ou0 = cu + c0 * uvScale;
            float ov0 = cv + s0 * uvScale;
            float ou1 = cu + c1 * uvScale;
            float ov1 = cv + s1 * uvScale;

            // Top meniscus outer ring (+Y CCW)
            emitQuad(
                    pose, mat, consumer,
                    mx0, my0, mz0, mu0, mv0,
                    mx1, my1, mz1, mu1, mv1,
                    ox1, oy1, oz1, ou1, ov1,
                    ox0, oy0, oz0, ou0, ov0,
                    248, 248, 248, 255, packedLight, 0.0f, 1.0f, 0.0f
            );
            // Underside outer ring (-Y CCW)
            emitQuad(
                    pose, mat, consumer,
                    mx0, my0, mz0, mu0, mv0,
                    ox0, oy0, oz0, ou0, ov0,
                    ox1, oy1, oz1, ou1, ov1,
                    mx1, my1, mz1, mu1, mv1,
                    232, 232, 232, 255, packedLight, 0.0f, -1.0f, 0.0f
            );
        }

        // 3c. Non-degenerate bottom disc sealing the liquid cylinder cleanly (-Y CCW)
        emitFilledDisk(pose, mat, consumer, cx, cz, radius, minY, -1.0f, 0xFFE0E0E0, packedLight);
    }

    private static float meniscusWave(float animTime, int segIndex) {
        return Mth.sin(animTime * 0.09f + segIndex * 0.52f) * 0.010f
                + Mth.sin(animTime * 0.15f - segIndex * 1.04f) * 0.005f;
    }

    private static float midRippleWave(float animTime, int segIndex) {
        return Mth.sin(animTime * 0.10f - segIndex * 0.52f) * 0.012f;
    }

    private static void emitSightGaugeFill(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float cx,
            float cz,
            float outerR,
            float h,
            float fillRatio,
            Direction facing,
            boolean hasLadder,
            int packedLight
    ) {
        int dirIdx = facing.get2DDataValue();
        int ladderSlot = hasLadder ? 1 : 0;
        float gx = GAUGE_DIR_X[dirIdx][ladderSlot];
        float gz = GAUGE_DIR_Z[dirIdx][ladderSlot];
        float barHeight = Math.max(0.05f, (h - 0.42f) * fillRatio);
        emitOrientedBox(
                pose, pose.pose(), consumer,
                cx + gx * (outerR + 0.035f), 0.21f, cz + gz * (outerR + 0.035f),
                gx, gz, 0.014f, 0.030f, barHeight,
                0xFFFFFFFF, packedLight
        );
    }

    // -------------------------------------------------------------------------
    // Pass 4: Single-Shell Outer Containment Glass Cylinder (order(1))
    // -------------------------------------------------------------------------

    private static void emitGlassShell(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float cx,
            float cz,
            float radius,
            float y0,
            float y1,
            int light
    ) {
        Matrix4f mat = pose.pose();
        // Single outer glass shell with subtle crystal-clear alpha (52/255) — zero Bliss translucent self-fight!
        int outerGlass = ARGB.color(GLASS_OUTER_ALPHA, 230, 244, 255);
        float vSpan = Math.max(0.25f, y1 - y0);
        emitCylinderBand(pose, mat, consumer, cx, cz, radius, y0, y1, 0.0f, vSpan, outerGlass, light, false);
    }

    // -------------------------------------------------------------------------
    // Low-Level Cylindrical, Non-Degenerate Disc & Oriented-Box Primitives
    // -------------------------------------------------------------------------

    private static void emitCylinderBand(
            PoseStack.Pose pose,
            Matrix4f mat,
            VertexConsumer consumer,
            float cx,
            float cz,
            float radius,
            float y0,
            float y1,
            float v0,
            float v1,
            int argb,
            int light,
            boolean inwardFacing
    ) {
        int a = ARGB.alpha(argb);
        int r = ARGB.red(argb);
        int g = ARGB.green(argb);
        int b = ARGB.blue(argb);

        for (int i = 0; i < SEGMENTS; i++) {
            int j = i + 1;
            float c0 = RING_COS[i];
            float s0 = RING_SIN[i];
            float c1 = RING_COS[j];
            float s1 = RING_SIN[j];

            float x0 = cx + c0 * radius;
            float z0 = cz + s0 * radius;
            float x1 = cx + c1 * radius;
            float z1 = cz + s1 * radius;

            float nx = (c0 + c1) * 0.5f;
            float nz = (s0 + s1) * 0.5f;
            float u0 = (i / (float) SEGMENTS) * 4.0f;
            float u1 = (j / (float) SEGMENTS) * 4.0f;

            if (!inwardFacing) {
                emitQuad(
                        pose, mat, consumer,
                        x1, y0, z1, u1, v0,
                        x0, y0, z0, u0, v0,
                        x0, y1, z0, u0, v1,
                        x1, y1, z1, u1, v1,
                        r, g, b, a, light, nx, 0.0f, nz
                );
            } else {
                emitQuad(
                        pose, mat, consumer,
                        x0, y0, z0, u0, v0,
                        x1, y0, z1, u1, v0,
                        x1, y1, z1, u1, v1,
                        x0, y1, z0, u0, v1,
                        r, g, b, a, light, -nx, 0.0f, -nz
                );
            }
        }
    }

    /**
     * Emits a watertight circular disc using {@code SEGMENTS / 2} strictly convex non-degenerate
     * kite quads (4 distinct vertices per quad, zero duplicate center vertices).
     */
    private static void emitFilledDisk(
            PoseStack.Pose pose,
            Matrix4f mat,
            VertexConsumer consumer,
            float cx,
            float cz,
            float radius,
            float y,
            float normalY,
            int argb,
            int light
    ) {
        int a = ARGB.alpha(argb);
        int r = ARGB.red(argb);
        int g = ARGB.green(argb);
        int b = ARGB.blue(argb);
        for (int i = 0; i < SEGMENTS; i += 2) {
            int i1 = i + 1;
            int i2 = i + 2;

            float x0 = cx + RING_COS[i] * radius;
            float z0 = cz + RING_SIN[i] * radius;
            float x1 = cx + RING_COS[i1] * radius;
            float z1 = cz + RING_SIN[i1] * radius;
            float x2 = cx + RING_COS[i2] * radius;
            float z2 = cz + RING_SIN[i2] * radius;

            float u0 = 0.5f + RING_COS[i] * 0.48f;
            float v0 = 0.5f + RING_SIN[i] * 0.48f;
            float u1 = 0.5f + RING_COS[i1] * 0.48f;
            float v1 = 0.5f + RING_SIN[i1] * 0.48f;
            float u2 = 0.5f + RING_COS[i2] * 0.48f;
            float v2 = 0.5f + RING_SIN[i2] * 0.48f;

            if (normalY > 0.0f) {
                emitQuad(
                        pose, mat, consumer,
                        cx, y, cz, 0.5f, 0.5f,
                        x2, y, z2, u2, v2,
                        x1, y, z1, u1, v1,
                        x0, y, z0, u0, v0,
                        r, g, b, a, light, 0.0f, 1.0f, 0.0f
                );
            } else {
                emitQuad(
                        pose, mat, consumer,
                        cx, y, cz, 0.5f, 0.5f,
                        x0, y, z0, u0, v0,
                        x1, y, z1, u1, v1,
                        x2, y, z2, u2, v2,
                        r, g, b, a, light, 0.0f, -1.0f, 0.0f
                );
            }
        }
    }

    private static void emitAnnulusDisk(
            PoseStack.Pose pose,
            Matrix4f mat,
            VertexConsumer consumer,
            float cx,
            float cz,
            float rIn,
            float rOut,
            float y,
            float normalY,
            int argb,
            int light
    ) {
        int a = ARGB.alpha(argb);
        int r = ARGB.red(argb);
        int g = ARGB.green(argb);
        int b = ARGB.blue(argb);
        for (int i = 0; i < SEGMENTS; i++) {
            int j = i + 1;
            float c0 = RING_COS[i];
            float s0 = RING_SIN[i];
            float c1 = RING_COS[j];
            float s1 = RING_SIN[j];

            float ix0 = cx + c0 * rIn;
            float iz0 = cz + s0 * rIn;
            float ix1 = cx + c1 * rIn;
            float iz1 = cz + s1 * rIn;
            float ox0 = cx + c0 * rOut;
            float oz0 = cz + s0 * rOut;
            float ox1 = cx + c1 * rOut;
            float oz1 = cz + s1 * rOut;

            // Smooth circumferential brushed-steel UVs around the rolled rim
            float u0 = (i / (float) SEGMENTS) * 4.0f;
            float u1 = (j / (float) SEGMENTS) * 4.0f;
            float vIn = 0.28f;
            float vOut = 0.72f;

            if (normalY > 0.0f) {
                emitQuad(
                        pose, mat, consumer,
                        ix0, y, iz0, u0, vIn,
                        ix1, y, iz1, u1, vIn,
                        ox1, y, oz1, u1, vOut,
                        ox0, y, oz0, u0, vOut,
                        r, g, b, a, light, 0.0f, 1.0f, 0.0f
                );
            } else {
                emitQuad(
                        pose, mat, consumer,
                        ix0, y, iz0, u0, vIn,
                        ox0, y, oz0, u0, vOut,
                        ox1, y, oz1, u1, vOut,
                        ix1, y, iz1, u1, vIn,
                        r, g, b, a, light, 0.0f, -1.0f, 0.0f
                );
            }
        }
    }

    /**
     * Emits a 6-faced oriented box centered horizontally at {@code (px, pz)} from {@code y0} to
     * {@code y0 + height}, aligned with unit outward direction {@code (dirX, dirZ)}.
     */
    private static void emitOrientedBox(
            PoseStack.Pose pose,
            Matrix4f mat,
            VertexConsumer consumer,
            float px,
            float y0,
            float pz,
            float dirX,
            float dirZ,
            float halfDepth,
            float halfWidth,
            float height,
            int argb,
            int light
    ) {
        float tx = -dirZ;
        float tz = dirX;
        float y1 = y0 + height;

        // 4 horizontal corners: front-left, front-right, back-right, back-left
        float flx = px + dirX * halfDepth - tx * halfWidth;
        float flz = pz + dirZ * halfDepth - tz * halfWidth;
        float frx = px + dirX * halfDepth + tx * halfWidth;
        float frz = pz + dirZ * halfDepth + tz * halfWidth;
        float brx = px - dirX * halfDepth + tx * halfWidth;
        float brz = pz - dirZ * halfDepth + tz * halfWidth;
        float blx = px - dirX * halfDepth - tx * halfWidth;
        float blz = pz - dirZ * halfDepth - tz * halfWidth;

        int a = ARGB.alpha(argb);
        int r = ARGB.red(argb);
        int g = ARGB.green(argb);
        int b = ARGB.blue(argb);

        float v1 = Math.max(0.25f, height * 0.5f);

        // Front (+dir, CCW outward)
        emitQuad(pose, mat, consumer, frx, y0, frz, 0.25f, 0.0f, flx, y0, flz, 0.75f, 0.0f, flx, y1, flz, 0.75f, v1, frx, y1, frz, 0.25f, v1, r, g, b, a, light, dirX, 0, dirZ);
        // Back (-dir, CCW outward)
        emitQuad(pose, mat, consumer, blx, y0, blz, 0.25f, 0.0f, brx, y0, brz, 0.75f, 0.0f, brx, y1, brz, 0.75f, v1, blx, y1, blz, 0.25f, v1, r, g, b, a, light, -dirX, 0, -dirZ);
        // Right (+t, CCW outward)
        emitQuad(pose, mat, consumer, brx, y0, brz, 0.25f, 0.0f, frx, y0, frz, 0.75f, 0.0f, frx, y1, frz, 0.75f, v1, brx, y1, brz, 0.25f, v1, r, g, b, a, light, tx, 0, tz);
        // Left (-t, CCW outward)
        emitQuad(pose, mat, consumer, flx, y0, flz, 0.25f, 0.0f, blx, y0, blz, 0.75f, 0.0f, blx, y1, blz, 0.75f, v1, flx, y1, flz, 0.25f, v1, r, g, b, a, light, -tx, 0, -tz);
        // Top (+Y, CCW outward)
        emitQuad(pose, mat, consumer, flx, y1, flz, 0.25f, 0.25f, blx, y1, blz, 0.75f, 0.25f, brx, y1, brz, 0.75f, 0.75f, frx, y1, frz, 0.25f, 0.75f, r, g, b, a, light, 0, 1, 0);
        // Bottom (-Y, CCW outward)
        emitQuad(pose, mat, consumer, flx, y0, flz, 0.25f, 0.25f, frx, y0, frz, 0.75f, 0.25f, brx, y0, brz, 0.75f, 0.75f, blx, y0, blz, 0.25f, 0.75f, r, g, b, a, light, 0, -1, 0);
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

    /** Extracted per-frame render state for {@link LatexTankBlockEntityRenderer}. */
    public static final class TankRenderState extends BlockEntityRenderState {
        public boolean shouldRender = false;
        public boolean assembled = false;
        public LatexTankTier tier = LatexTankTier.SMALL;
        public int widthBlocks = 1;
        public int heightBlocks = 1;
        public Direction facing = Direction.NORTH;
        public TankLiquidType liquidType = TankLiquidType.EMPTY;
        public float fillRatio = 0.0f;
        public float animTime = 0.0f;
        public int packedLight = LightCoordsUtil.FULL_BRIGHT;
    }
}
