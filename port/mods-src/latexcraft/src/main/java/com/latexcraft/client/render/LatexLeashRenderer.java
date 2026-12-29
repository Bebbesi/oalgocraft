package com.latexcraft.client.render;

import com.latexcraft.ModConfig;
import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import com.latexcraft.block.TetherPostBlock;
import com.latexcraft.client.fbx.FbxBoneAccessor;
import com.latexcraft.leash.LeashClientCache;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.util.ARGB;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.util.Mth;
import net.minecraft.util.context.ContextKey;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.HumanoidArm;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.client.event.ExtractLevelRenderStateEvent;
import net.neoforged.neoforge.client.event.SubmitCustomGeometryEvent;
import org.jetbrains.annotations.Nullable;
import org.joml.Matrix4f;

/**
 * Renders dynamic sagging glossy catenary latex leash cords via MC 26.4's
 * {@link ExtractLevelRenderStateEvent} + {@link SubmitCustomGeometryEvent} pipeline.
 *
 * <p>Attaches seamlessly to:
 * <ul>
 *   <li>Target's real 3D FBX {@code NECK} front D-ring ({@link FbxBoneAccessor#getCollarAnchor(int)}),
 *       falling back cleanly to an interpolated vanilla neck/collar-front anchor.</li>
 *   <li>Holder's real 3D FBX {@code HAND} grip ({@link FbxBoneAccessor#getHandAnchor(int, HumanoidArm)}),
 *       vanilla {@link Entity#getRopeHoldPosition(float)}, or {@link TetherPostBlock} top D-ring.</li>
 * </ul>
 *
 * <p>Performs zero allocations when no active leashes exist and reuses render-thread scratch
 * buffers during geometry emission.
 */
public final class LatexLeashRenderer {
    /** Number of linear segments approximating each catenary curve. */
    public static final int SEGMENTS = 16;

    /** Half-thickness (radius) of the glossy cylindrical latex cord in blocks. */
    public static final float CORD_RADIUS = 0.024f;

    /** Half-thickness of the brushed-steel clasp collars at the ends of the cord. */
    private static final float CLASP_RADIUS = 0.036f;

    /** Lazy holder keeping MC/NeoForge static keys out of {@code <clinit>} for pure-Java unit tests. */
    private static final class ClientKeys {
        static final ContextKey<List<CordRenderState>> CORDS_KEY =
                new ContextKey<>(ModIds.id("leash_cords"));
        static final Identifier LEASH_ITEM_ID = ModIds.id(ModIds.LATEX_LEASH);
        static final BlockPos.MutableBlockPos SCRATCH_LIGHT_POS = new BlockPos.MutableBlockPos();
    }

    /** Returns the {@link ContextKey} used to store extracted cords on {@code LevelRenderState}. */
    public static ContextKey<List<CordRenderState>> cordsKey() {
        return ClientKeys.CORDS_KEY;
    }

    // Pre-allocated render-thread scratch buffers (avoids per-frame heap allocations).
    private static final float[] PTS_X = new float[SEGMENTS + 1];
    private static final float[] PTS_Y = new float[SEGMENTS + 1];
    private static final float[] PTS_Z = new float[SEGMENTS + 1];
    private static final float[] SIDE_X = new float[SEGMENTS + 1];
    private static final float[] SIDE_Y = new float[SEGMENTS + 1];
    private static final float[] SIDE_Z = new float[SEGMENTS + 1];
    private static final float[] UP_X = new float[SEGMENTS + 1];
    private static final float[] UP_Y = new float[SEGMENTS + 1];
    private static final float[] UP_Z = new float[SEGMENTS + 1];
    private static final int[] SEG_LIGHT = new int[SEGMENTS + 1];

    // 4-sided cylindrical diamond cross-section (cos/sin at 45, 135, 225, 315 deg).
    private static final float DIAG = 0.70710678f;
    private static final float[] RING_COS = { DIAG, -DIAG, -DIAG, DIAG };
    private static final float[] RING_SIN = { DIAG, DIAG, -DIAG, -DIAG };
    private static final float[] RING_U = { 0.0f, 0.25f, 0.50f, 0.75f, 1.0f };
    // Specular highlight boost per cylindrical face (top-front face gets the brightest glossy glint).
    private static final float[] FACE_SPECULAR = { 0.34f, 0.18f, 0.0f, 0.10f };

    private LatexLeashRenderer() {}

    /**
     * Immutable extracted render state for a single active glossy leash cord.
     */
    public record CordRenderState(
            double startX,
            double startY,
            double startZ,
            double endX,
            double endY,
            double endZ,
            int startBlockLight,
            int startSkyLight,
            int endBlockLight,
            int endSkyLight,
            int colorArgb,
            float sagAmount
    ) {}

    /**
     * Extracts active leash cords into {@link net.minecraft.client.renderer.state.level.LevelRenderState}
     * once per frame. Returns immediately with zero allocations when no entities are leashed.
     */
    public static void onExtractLevelRenderState(ExtractLevelRenderStateEvent event) {
        Collection<LeashClientCache.LeashEdge> edges = LeashClientCache.getAllActive();
        if (edges.isEmpty()) {
            return;
        }
        ClientLevel level = event.getLevel();
        if (level == null) {
            return;
        }

        float partialTick = event.getDeltaTracker().getGameTimeDeltaPartialTick(false);
        double restLength = ModConfig.leashDefaultLength();
        double maxRenderDistSq = 64.0 * 64.0;
        Vec3 camPos = event.getCamera().position();

        List<CordRenderState> cords = null;
        for (LeashClientCache.LeashEdge edge : edges) {
            if (!edge.isActive()) {
                continue;
            }
            Entity target = level.getEntity(edge.entityId());
            if (target == null || !target.isAlive()) {
                continue;
            }

            Vec3 start = resolveCollarAnchor(target, partialTick);
            Vec3 end = resolveHolderAnchor(level, edge, partialTick);
            if (start == null || end == null) {
                continue;
            }
            if (start.distanceToSqr(camPos) > maxRenderDistSq && end.distanceToSqr(camPos) > maxRenderDistSq) {
                continue;
            }

            double dist = start.distanceTo(end);
            if (!Double.isFinite(dist) || dist < 1.0e-4) {
                continue;
            }
            float sag = (float) computeSagAmount(dist, restLength);

            ClientKeys.SCRATCH_LIGHT_POS.set(Mth.floor(start.x), Mth.floor(start.y), Mth.floor(start.z));
            int startPacked = LightCoordsUtil.getLightCoords(level, ClientKeys.SCRATCH_LIGHT_POS);
            ClientKeys.SCRATCH_LIGHT_POS.set(Mth.floor(end.x), Mth.floor(end.y), Mth.floor(end.z));
            int endPacked = LightCoordsUtil.getLightCoords(level, ClientKeys.SCRATCH_LIGHT_POS);

            if (cords == null) {
                cords = new ArrayList<>(edges.size());
            }
            cords.add(new CordRenderState(
                    start.x, start.y, start.z,
                    end.x, end.y, end.z,
                    LightCoordsUtil.block(startPacked),
                    LightCoordsUtil.sky(startPacked),
                    LightCoordsUtil.block(endPacked),
                    LightCoordsUtil.sky(endPacked),
                    ModDataComponents.normalizeArgb(edge.colorArgb()),
                    sag
            ));
        }

        if (cords != null && !cords.isEmpty()) {
            event.getRenderState().setRenderData(ClientKeys.CORDS_KEY, cords);
        }
    }

    /**
     * Submits all extracted glossy catenary leash cords to MC 26.4's {@link SubmitNodeCollector}.
     */
    public static void onSubmitCustomGeometry(SubmitCustomGeometryEvent event) {
        List<CordRenderState> cords = event.getLevelRenderState().getRenderData(ClientKeys.CORDS_KEY);
        if (cords == null || cords.isEmpty()) {
            return;
        }
        ProceduralLatexTextures.ensureRegistered();

        Vec3 camPos = event.getLevelRenderState().cameraRenderState.pos;
        PoseStack poseStack = event.getPoseStack();
        SubmitNodeCollector collector = event.getSubmitNodeCollector();

        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                (pose, consumer) -> {
                    for (int i = 0; i < cords.size(); i++) {
                        emitGlossyCord(pose, consumer, cords.get(i), camPos);
                    }
                }
        );

        // Brushed-steel end clasps at collar D-ring and holder/tether anchor
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL),
                (pose, consumer) -> {
                    for (int i = 0; i < cords.size(); i++) {
                        emitEndClasps(pose, consumer, cords.get(i), camPos);
                    }
                }
        );
    }

    private static Vec3 resolveCollarAnchor(Entity target, float partialTick) {
        // 1. Real 3D FBX NECK front D-ring anchor when fbxskins avatar is active
        Vec3 fbxCollar = FbxBoneAccessor.getCollarAnchor(target.getId());
        if (fbxCollar != null) {
            return fbxCollar;
        }

        // 2. Clean vanilla fallback: neck height + slight forward collar-front offset
        Vec3 basePos = target.getPosition(partialTick);
        double eyeH = target.getEyeHeight();
        double neckY = basePos.y + Math.max(0.25, eyeH * 0.84);

        if (target instanceof LivingEntity living) {
            float bodyYawDeg = Mth.rotLerp(partialTick, living.yBodyRotO, living.yBodyRot);
            double yawRad = Math.toRadians(bodyYawDeg);
            double fwdOffset = Math.min(0.22, target.getBbWidth() * 0.28);
            double fx = -Math.sin(yawRad) * fwdOffset;
            double fz = Math.cos(yawRad) * fwdOffset;
            return new Vec3(basePos.x + fx, neckY, basePos.z + fz);
        }
        return new Vec3(basePos.x, neckY, basePos.z);
    }

    private static @Nullable Vec3 resolveHolderAnchor(
            ClientLevel level,
            LeashClientCache.LeashEdge edge,
            float partialTick
    ) {
        if (edge.isHeldByEntity()) {
            Entity holder = level.getEntity(edge.holderEntityId());
            if (holder == null || !holder.isAlive()) {
                return null;
            }
            Minecraft mc = Minecraft.getInstance();
            boolean isFirstPersonLocal = mc != null
                    && holder == mc.player
                    && mc.options.getCameraType().isFirstPerson();

            if (!isFirstPersonLocal) {
                HumanoidArm holdArm = resolveHoldingArm(holder);
                Vec3 fbxHand = FbxBoneAccessor.getHandAnchor(holder.getId(), holdArm);
                if (fbxHand != null) {
                    return fbxHand;
                }
            }
            return holder.getRopeHoldPosition(partialTick);
        }

        if (edge.isTetheredToBlock()) {
            BlockPos pos = edge.tetherPos().orElse(null);
            if (pos == null) {
                return null;
            }
            BlockState state = level.getBlockState(pos);
            if (TetherPostBlock.isTetherPost(state)) {
                return TetherPostBlock.getAnchorPosition(pos);
            }
            double[] coords = resolveBlockAnchorCoords(pos.getX(), pos.getY(), pos.getZ(), false);
            return new Vec3(coords[0], coords[1], coords[2]);
        }
        return null;
    }

    private static HumanoidArm resolveHoldingArm(Entity holder) {
        if (holder instanceof LivingEntity living) {
            HumanoidArm mainArm = living.getMainArm();
            if (isLeashStack(living.getMainHandItem())) {
                return mainArm;
            }
            if (isLeashStack(living.getOffhandItem())) {
                return mainArm.getOpposite();
            }
            return mainArm;
        }
        return HumanoidArm.RIGHT;
    }

    private static boolean isLeashStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        return ClientKeys.LEASH_ITEM_ID.equals(BuiltInRegistries.ITEM.getKey(stack.getItem()));
    }

    private static void emitGlossyCord(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            CordRenderState cord,
            Vec3 camPos
    ) {
        double sx = cord.startX() - camPos.x;
        double sy = cord.startY() - camPos.y;
        double sz = cord.startZ() - camPos.z;
        double ex = cord.endX() - camPos.x;
        double ey = cord.endY() - camPos.y;
        double ez = cord.endZ() - camPos.z;

        // Sample catenary curve points + interpolated light into pre-allocated scratch buffers
        for (int i = 0; i <= SEGMENTS; i++) {
            float t = i / (float) SEGMENTS;
            PTS_X[i] = (float) Mth.lerp(t, sx, ex);
            PTS_Y[i] = (float) sampleCatenaryY(sy, ey, t, cord.sagAmount());
            PTS_Z[i] = (float) Mth.lerp(t, sz, ez);

            int bLight = (int) Mth.lerp(t, cord.startBlockLight(), cord.endBlockLight());
            int sLight = (int) Mth.lerp(t, cord.startSkyLight(), cord.endSkyLight());
            SEG_LIGHT[i] = LightCoordsUtil.pack(bLight, sLight);
        }

        // Compute orthonormal Frenet-like frames (tangent -> side, up) along the curve
        for (int i = 0; i <= SEGMENTS; i++) {
            int prev = Math.max(0, i - 1);
            int next = Math.min(SEGMENTS, i + 1);
            float tx = PTS_X[next] - PTS_X[prev];
            float ty = PTS_Y[next] - PTS_Y[prev];
            float tz = PTS_Z[next] - PTS_Z[prev];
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

            // Pick a reference up vector not parallel to tangent
            float refX = 0.0f;
            float refY = Math.abs(ty) < 0.92f ? 1.0f : 0.0f;
            float refZ = Math.abs(ty) < 0.92f ? 0.0f : 1.0f;

            // side = normalize(tangent x ref)
            float rx = ty * refZ - tz * refY;
            float ry = tz * refX - tx * refZ;
            float rz = tx * refY - ty * refX;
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

            // up = side x tangent
            float ux = ry * tz - rz * ty;
            float uy = rz * tx - rx * tz;
            float uz = rx * ty - ry * tx;

            SIDE_X[i] = rx;
            SIDE_Y[i] = ry;
            SIDE_Z[i] = rz;
            UP_X[i] = ux;
            UP_Y[i] = uy;
            UP_Z[i] = uz;
        }

        Matrix4f mat = pose.pose();
        int baseArgb = cord.colorArgb();

        // Emit 4 cylindrical quad faces per segment with glossy specular shading per face
        for (int face = 0; face < 4; face++) {
            int nextFace = (face + 1) & 3;
            float c0 = RING_COS[face];
            float s0 = RING_SIN[face];
            float c1 = RING_COS[nextFace];
            float s1 = RING_SIN[nextFace];
            float u0 = RING_U[face];
            float u1 = RING_U[face + 1];

            int faceColor = computeCordSpecularColor(baseArgb, FACE_SPECULAR[face]);
            int fr = ARGB.red(faceColor);
            int fg = ARGB.green(faceColor);
            int fb = ARGB.blue(faceColor);

            // Face outward normal weights (average of the two corner directions)
            float nCos = (c0 + c1) * 0.5f;
            float nSin = (s0 + s1) * 0.5f;

            for (int i = 0; i < SEGMENTS; i++) {
                int j = i + 1;
                float v0 = i * 0.5f;
                float v1 = j * 0.5f;

                float ax0 = PTS_X[i] + (SIDE_X[i] * c0 + UP_X[i] * s0) * CORD_RADIUS;
                float ay0 = PTS_Y[i] + (SIDE_Y[i] * c0 + UP_Y[i] * s0) * CORD_RADIUS;
                float az0 = PTS_Z[i] + (SIDE_Z[i] * c0 + UP_Z[i] * s0) * CORD_RADIUS;

                float ax1 = PTS_X[i] + (SIDE_X[i] * c1 + UP_X[i] * s1) * CORD_RADIUS;
                float ay1 = PTS_Y[i] + (SIDE_Y[i] * c1 + UP_Y[i] * s1) * CORD_RADIUS;
                float az1 = PTS_Z[i] + (SIDE_Z[i] * c1 + UP_Z[i] * s1) * CORD_RADIUS;

                float bx1 = PTS_X[j] + (SIDE_X[j] * c1 + UP_X[j] * s1) * CORD_RADIUS;
                float by1 = PTS_Y[j] + (SIDE_Y[j] * c1 + UP_Y[j] * s1) * CORD_RADIUS;
                float bz1 = PTS_Z[j] + (SIDE_Z[j] * c1 + UP_Z[j] * s1) * CORD_RADIUS;

                float bx0 = PTS_X[j] + (SIDE_X[j] * c0 + UP_X[j] * s0) * CORD_RADIUS;
                float by0 = PTS_Y[j] + (SIDE_Y[j] * c0 + UP_Y[j] * s0) * CORD_RADIUS;
                float bz0 = PTS_Z[j] + (SIDE_Z[j] * c0 + UP_Z[j] * s0) * CORD_RADIUS;

                float nx = SIDE_X[i] * nCos + UP_X[i] * nSin;
                float ny = SIDE_Y[i] * nCos + UP_Y[i] * nSin;
                float nz = SIDE_Z[i] * nCos + UP_Z[i] * nSin;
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

                int light0 = SEG_LIGHT[i];
                int light1 = SEG_LIGHT[j];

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

    private static void emitEndClasps(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            CordRenderState cord,
            Vec3 camPos
    ) {
        int startLight = LightCoordsUtil.pack(cord.startBlockLight(), cord.startSkyLight());
        int endLight = LightCoordsUtil.pack(cord.endBlockLight(), cord.endSkyLight());
        emitSmallClaspCube(
                pose,
                consumer,
                (float) (cord.startX() - camPos.x),
                (float) (cord.startY() - camPos.y),
                (float) (cord.startZ() - camPos.z),
                CLASP_RADIUS,
                startLight
        );
        emitSmallClaspCube(
                pose,
                consumer,
                (float) (cord.endX() - camPos.x),
                (float) (cord.endY() - camPos.y),
                (float) (cord.endZ() - camPos.z),
                CLASP_RADIUS,
                endLight
        );
    }

    private static void emitSmallClaspCube(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float cx,
            float cy,
            float cz,
            float r,
            int light
    ) {
        Matrix4f mat = pose.pose();
        float x0 = cx - r, x1 = cx + r;
        float y0 = cy - r, y1 = cy + r;
        float z0 = cz - r, z1 = cz + r;

        emitQuad(mat, pose, consumer, x0, y1, z0, x0, y1, z1, x1, y1, z1, x1, y1, z0, 0, 1, 0, light);
        emitQuad(mat, pose, consumer, x0, y0, z1, x0, y0, z0, x1, y0, z0, x1, y0, z1, 0, -1, 0, light);
        emitQuad(mat, pose, consumer, x0, y0, z1, x1, y0, z1, x1, y1, z1, x0, y1, z1, 0, 0, 1, light);
        emitQuad(mat, pose, consumer, x1, y0, z0, x0, y0, z0, x0, y1, z0, x1, y1, z0, 0, 0, -1, light);
        emitQuad(mat, pose, consumer, x1, y0, z1, x1, y0, z0, x1, y1, z0, x1, y1, z1, 1, 0, 0, light);
        emitQuad(mat, pose, consumer, x0, y0, z0, x0, y0, z1, x0, y1, z1, x0, y1, z0, -1, 0, 0, light);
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
            int light
    ) {
        consumer.addVertex(mat, x0, y0, z0).setColor(235, 240, 248, 255).setUv(0f, 0f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x1, y1, z1).setColor(235, 240, 248, 255).setUv(1f, 0f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x2, y2, z2).setColor(235, 240, 248, 255).setUv(1f, 1f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x3, y3, z3).setColor(235, 240, 248, 255).setUv(0f, 1f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
    }

    // -------------------------------------------------------------------------
    // Pure-Java catenary & shading helpers (unit-testable without Minecraft)
    // -------------------------------------------------------------------------

    /**
     * Computes dynamic downward catenary sag in blocks from endpoint separation {@code distance}
     * and elastic {@code restLength}. Slack cords hang smoothly; taut cords pull nearly straight.
     */
    public static double computeSagAmount(double distance, double restLength) {
        if (!Double.isFinite(distance) || distance <= 0.0) {
            return 0.0;
        }
        double safeRest = (Double.isFinite(restLength) && restLength > 0.5) ? restLength : 6.0;
        double slackRatio = Math.max(0.0, 1.0 - (distance / safeRest));
        // Base droop scales with distance up to ~0.75 blocks when slack, tapering down to 0.04 when taut
        double slackSag = Math.min(0.85, 0.14 + 0.55 * slackRatio * Math.min(1.5, distance * 0.45));
        return Math.max(0.03, slackSag);
    }

    /**
     * Evaluates the Y coordinate along a catenary-like sagging curve at {@code t in [0, 1]}:
     * exact endpoints at {@code t=0} and {@code t=1}, maximum downward sag at {@code t=0.5}.
     */
    public static double sampleCatenaryY(double startY, double endY, double t, double sagAmount) {
        double clampedT = Double.isFinite(t) ? Math.max(0.0, Math.min(1.0, t)) : 0.0;
        double safeSag = (Double.isFinite(sagAmount) && sagAmount > 0.0) ? sagAmount : 0.0;
        double linear = startY + (endY - startY) * clampedT;
        // Catenary-shaped droop: 4*t*(1-t) peaks at 1.0 when t=0.5 and vanishes at endpoints
        double droop = 4.0 * clampedT * (1.0 - clampedT) * safeSag;
        return linear - droop;
    }

    /**
     * Blends a dyed latex ARGB base color toward a cool specular sheen highlight so cylindrical
     * cord faces exhibit crisp latex gloss even on obsidian-black dyes.
     */
    public static int computeCordSpecularColor(int baseArgb, float specularFactor) {
        int norm = (baseArgb & 0xFF000000) == 0 ? (0xFF000000 | baseArgb) : baseArgb;
        float k = Float.isFinite(specularFactor) ? Math.max(0.0f, Math.min(1.0f, specularFactor)) : 0.0f;
        int r = (norm >> 16) & 0xFF;
        int g = (norm >> 8) & 0xFF;
        int b = norm & 0xFF;

        int nr = Math.min(255, Math.round(r + (242 - r) * k));
        int ng = Math.min(255, Math.round(g + (247 - g) * k));
        int nb = Math.min(255, Math.round(b + (255 - b) * k));
        return 0xFF000000 | (nr << 16) | (ng << 8) | nb;
    }

    /**
     * Computes world-space anchor coordinates for a block tether ({@link TetherPostBlock} top
     * D-ring vs generic fence center).
     */
    public static double[] resolveBlockAnchorCoords(int blockX, int blockY, int blockZ, boolean isTetherPost) {
        if (isTetherPost) {
            return new double[] {
                    blockX + TetherPostBlock.ANCHOR_OFFSET_X,
                    blockY + TetherPostBlock.ANCHOR_OFFSET_Y,
                    blockZ + TetherPostBlock.ANCHOR_OFFSET_Z
            };
        }
        return new double[] { blockX + 0.5, blockY + 0.55, blockZ + 0.5 };
    }
}
