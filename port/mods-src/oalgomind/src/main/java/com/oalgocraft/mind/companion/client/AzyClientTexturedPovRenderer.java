package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.client.AzyOffscreenGpuPovRenderer.CapturedPovImage;
import com.oalgocraft.mind.companion.client.ClientBlockAppearanceCache.FaceTextureSample;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.stream.IntStream;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientChunkCache;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.SectionPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.attribute.EnvironmentAttribute;
import net.minecraft.world.attribute.EnvironmentAttributeSystem;
import net.minecraft.world.attribute.EnvironmentAttributes;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.animal.Animal;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.npc.villager.AbstractVillager;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.CardinalLighting;
import net.minecraft.world.level.EmptyBlockGetter;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.BaseTorchBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.HalfTransparentBlock;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.RenderShape;
import net.minecraft.world.level.block.TransparentBlock;
import net.minecraft.world.level.block.VegetationBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.chunk.PalettedContainer;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.level.dimension.DimensionType;
import net.minecraft.world.level.lighting.LayerLightEventListener;
import net.minecraft.world.level.lighting.LevelLightEngine;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.joml.Vector3fc;
import org.joml.Vector4fc;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Engine B: Shader-safe, zero-flicker Client Textured 3D Perspective DDA Raymarcher.
 *
 * <p>Primary client POV engine on OalgoCraft (100% Bliss-Vulkan, Iris 1.12.5, and Sodium 0.9.4 safe).
 * Touches <strong>ZERO</strong> OpenGL, Vulkan, RenderPearl, Iris, or Sodium GPU state and never
 * calls {@code mc.setCameraEntity(...)}. Instead, snapshots flat local {@link LevelChunkSection}
 * and homogenous-aware {@link DataLayer} arrays once, caches chunk-section local palettes &amp;
 * pre-classified block appearance metadata per worker thread, and runs parallel scanline 3D
 * Amanatides-Woo DDA raymarching in reusable primitive framebuffers:
 * <ul>
 *   <li>Zero-allocation ray-vs-AABB partial-block and articulated-entity intersections via reusable
 *       primitive scratch structs.</li>
 *   <li>Active-section DDA cursor + uniform-section fast path + section-local palette caching to
 *       avoid repeated chunk-grid &amp; {@code Level.getBlockState} lookups.</li>
 *   <li>Precomputed fixed-point 256-entry lightmap &amp; sharpened distance-fog LUTs with bit-packed
 *       integer shading and opaque first-hit fast path.</li>
 *   <li>Crisp silhouette clarity for chests, barrels, machines, terminals, partial blocks, and
 *       entities via micro-bevels, subtle screen-space contact AO, and 1px entity rim/drop-shadow
 *       nametags.</li>
 *   <li>Pure-Java reusable-buffer Baseline JFIF JPEG encoder (zero AWT/ImageIO temporary buffer
 *       churn, 99%+ allocation reduction with identical or higher PSNR).</li>
 * </ul>
 */
public final class AzyClientTexturedPovRenderer {

    public static final String ENGINE_ID = AzyOffscreenGpuPovRenderer.ENGINE_CLIENT_TEXTURED_RAYMARCH;

    public static final int DEFAULT_WIDTH = 640;
    public static final int DEFAULT_HEIGHT = 360;
    public static final int MIN_WIDTH = 160;
    public static final int MAX_WIDTH = 640;
    public static final int MIN_HEIGHT = 90;
    public static final int MAX_HEIGHT = 360;

    public static final float DEFAULT_QUALITY = 0.78f;
    public static final float MIN_QUALITY = 0.35f;
    public static final float MAX_QUALITY = 0.95f;

    public static final float DEFAULT_FOV_DEG = 86.0f;
    public static final double MAX_VIEW_DISTANCE = 112.0;

    private static final int MAX_DDA_STEPS = 360;
    private static final int PARALLEL_PIXEL_THRESHOLD = 16_384;
    private static final int PARALLEL_STRIPE_ROWS = 12;
    private static final int MAX_SHAPE_CACHE_ENTRIES = 4096;
    private static final int MAX_STATE_PROPS_CACHE_ENTRIES = 4096;
    private static final int MIN_TRANSMITTANCE_256 = 10; // ~0.04 * 256
    private static final double ENTITY_LABEL_MAX_DIST = 26.0;
    private static final double OVERWORLD_FOG_START_RATIO = 0.64;
    private static final double INTERIOR_FOG_START_RATIO = 0.58;
    private static final int FOG_LUT_SIZE = 256;
    private static final double FOG_LUT_SCALE = (FOG_LUT_SIZE - 1) / MAX_VIEW_DISTANCE;

    private static final Direction[] DIRECTIONS = Direction.values();

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.pov.raymarch");

    /** Sentinel indicating a block occupies the full [0..1]^3 cube. */
    private static final float[] FULL_CUBE_BOXES = new float[]{0f, 0f, 0f, 1f, 1f, 1f};
    /** Sentinel indicating a block has an empty collision/outline shape (pass-through). */
    private static final float[] EMPTY_BOXES = new float[0];

    /** Bounded thread-safe cache mapping non-solid BlockStates to local AABB tuples (6 floats per box). */
    private static final ConcurrentHashMap<BlockState, float[]> SHAPE_BOX_CACHE = new ConcurrentHashMap<>(512);
    /** Shared immutable classification + lazily populated face swatch cache per BlockState. */
    private static final ConcurrentHashMap<BlockState, StateVisualProps> GLOBAL_STATE_PROPS = new ConcurrentHashMap<>(512);
    /** Generation counter bumped on {@link #clearCaches()} so per-thread scratch caches invalidate lock-free. */
    private static final AtomicInteger CACHE_GENERATION = new AtomicInteger(1);

    private static final ThreadLocal<BoxHit> SCRATCH_BOX_HIT = ThreadLocal.withInitial(BoxHit::new);
    private static final ThreadBoxSlot[] FAST_BOX_HIT_SLOTS = new ThreadBoxSlot[64];
    private static ThreadBoxSlot lastBoxHitSlot;
    private static final ThreadLocal<FrameBuffers> THREAD_FRAME_BUFFERS = ThreadLocal.withInitial(FrameBuffers::new);
    private static final ThreadLocal<RayWorkerScratch> THREAD_RAY_SCRATCH = ThreadLocal.withInitial(RayWorkerScratch::new);
    private static final ThreadLocal<EntityRayScratch> THREAD_ENTITY_SCRATCH = ThreadLocal.withInitial(EntityRayScratch::new);
    private static final ThreadLocal<FastJpegEncoder> THREAD_JPEG_ENCODER = ThreadLocal.withInitial(FastJpegEncoder::new);

    // Block classification kinds stored in StateVisualProps.kind
    private static final byte KIND_AIR = 0;
    private static final byte KIND_INVISIBLE = 1;
    private static final byte KIND_PURE_FLUID = 2;
    private static final byte KIND_SOLID_OPAQUE = 3;
    private static final byte KIND_VEGETATION = 4;
    private static final byte KIND_TORCH = 5;
    private static final byte KIND_NON_SOLID = 6;

    // Keywords identifying chests, containers, workstations, terminals, and machines for crisp bevel silhouettes
    private static final String[] FIXTURE_SILHOUETTE_TOKENS = {
            "chest", "barrel", "shulker", "furnace", "smoker", "crafting_table", "smithing_table",
            "stonecutter", "anvil", "enchanting_table", "brewing_stand", "loom", "cartography",
            "grindstone", "hopper", "dispenser", "dropper", "observer", "piston", "jukebox",
            "terminal", "drive", "controller", "machine", "generator", "press", "crusher",
            "smelter", "assembler", "reactor", "capacitor", "crafter", "inscriber", "grid",
            "drawer", "vault", "interface", "pattern", "tank", "boiler", "turbine", "compressor",
            "extruder", "pulverizer", "alloy", "foundry", "monitor", "storage", "casing", "vat",
            "mixer", "basin", "depot", "funnel", "chute", "millstone", "saw", "drill", "deployer",
            "sequencer", "enrichment", "infuser", "centrifuge", "electrolyzer", "energizing",
            "solar", "dynamo", "cell", "battery", "cable_bus", "me_", "rs_", "flux_"
    };

    private AzyClientTexturedPovRenderer() {
    }

    /** Convenience overload rendering at default 640x360 resolution, Q=0.78, companion's current head gaze. */
    public static CapturedPovImage renderPov(Minecraft mc, Entity companion) {
        return renderPov(mc, companion, DEFAULT_WIDTH, DEFAULT_HEIGHT, DEFAULT_QUALITY, 0.0f, 0.0f, false);
    }

    /**
     * Renders a shader-safe, zero-flicker textured 3D first-person POV frame from {@code companion}'s
     * eyes and encodes it to JPEG.
     *
     * @param mc                active Minecraft client instance
     * @param companion         companion entity whose eye POV is rendered (automatically self-hidden)
     * @param width             requested width in pixels (<=0 uses 640; clamped to 160..640)
     * @param height            requested height in pixels (<=0 uses 360; clamped to 90..360)
     * @param quality           JPEG quality in [0.35, 0.95] (<=0 uses 0.78)
     * @param overrideYaw       explicit yaw in degrees when {@code useOverrideAngles} is true
     * @param overridePitch     explicit pitch in degrees when {@code useOverrideAngles} is true
     * @param useOverrideAngles whether to override the companion's live head yaw/pitch
     * @return immutable {@link CapturedPovImage} containing JPEG bytes, dimensions, engine ID, timing, and gaze angles
     */
    public static CapturedPovImage renderPov(
            Minecraft mc,
            Entity companion,
            int width,
            int height,
            float quality,
            float overrideYaw,
            float overridePitch,
            boolean useOverrideAngles
    ) {
        long startNanos = System.nanoTime();
        int w = clampWidth(width);
        int h = clampHeight(height);
        float q = clampQuality(quality);

        if (mc == null || mc.level == null || companion == null) {
            int elapsedMs = elapsedMillis(startNanos);
            return new CapturedPovImage(w, h, new byte[0], ENGINE_ID, elapsedMs, 0.0f, 0.0f);
        }

        ClientLevel level = mc.level;
        UUID companionUuid = companion.getUUID();
        Vec3 eyePos = companion.getEyePosition();
        float yaw = useOverrideAngles ? normalizeYaw(overrideYaw) : normalizeYaw(companion.getYHeadRot());
        float pitch = clampPitch(useOverrideAngles ? overridePitch : companion.getXRot());

        FrameBuffers fb = THREAD_FRAME_BUFFERS.get();
        fb.ensureCapacity(w * h);
        float[] basis = fb.cameraBasis;
        computeCameraBasisInto(yaw, pitch, basis);
        double fwdX = basis[0], fwdY = basis[1], fwdZ = basis[2];
        double rightX = basis[3], rightY = basis[4], rightZ = basis[5];
        double upX = basis[6], upY = basis[7], upZ = basis[8];

        double tanHalfH = Math.tan(Math.toRadians(DEFAULT_FOV_DEG * 0.5));
        double tanHalfV = tanHalfH * ((double) h / (double) w);

        try (CompanionPovRenderGuard.Scope ignored = CompanionPovRenderGuard.suppressEntity(companionUuid)) {
            // Phase 1: Fast read-only snapshot on calling thread (~0.3ms, zero GPU state touched)
            LocalWorldGrid grid = LocalWorldGrid.capture(level, eyePos, MAX_VIEW_DISTANCE);
            EnvironmentSnapshot env = EnvironmentSnapshot.capture(level, grid, eyePos);
            List<EntityVisual> entities = collectVisibleEntities(
                    level, grid, companion, companionUuid, eyePos,
                    fwdX, fwdY, fwdZ, MAX_VIEW_DISTANCE
            );

            ClientBlockAppearanceCache appearanceCache = ClientBlockAppearanceCache.get();
            int cacheGen = CACHE_GENERATION.get();
            int frameTintEpoch = fb.nextTintEpoch();

            int[] rgbPixels = fb.rgbPixels;
            float[] opaqueDepth = fb.opaqueDepth;
            float[] frontTransDepth = fb.frontTransDepth;
            int[] frontTransArgb = fb.frontTransArgb;

            // Phase 2: Striped parallel scanline 3D DDA raymarching with thread-local scratch & palette cache
            final double invW = 2.0 / w;
            final double invH = 2.0 / h;
            final double stepRightScale = invW * tanHalfH;
            final double stepRx = rightX * stepRightScale;
            final double stepRy = rightY * stepRightScale;
            final double stepRz = rightZ * stepRightScale;
            final double startRightScale = (0.5 * invW - 1.0) * tanHalfH;
            final double startOffX = rightX * startRightScale;
            final double startOffY = rightY * startRightScale;
            final double startOffZ = rightZ * startRightScale;
            final double ox = eyePos.x;
            final double oy = eyePos.y;
            final double oz = eyePos.z;

            int totalPixels = w * h;
            if (totalPixels >= PARALLEL_PIXEL_THRESHOLD) {
                int stripeCount = (h + PARALLEL_STRIPE_ROWS - 1) / PARALLEL_STRIPE_ROWS;
                IntStream.range(0, stripeCount).parallel().forEach(stripe -> {
                    int yStart = stripe * PARALLEL_STRIPE_ROWS;
                    int yEnd = Math.min(h, yStart + PARALLEL_STRIPE_ROWS);
                    renderScanlineBand(
                            level, grid, env, appearanceCache, cacheGen, frameTintEpoch,
                            w, yStart, yEnd, invH, tanHalfV,
                            ox, oy, oz,
                            fwdX, fwdY, fwdZ, upX, upY, upZ,
                            startOffX, startOffY, startOffZ,
                            stepRx, stepRy, stepRz,
                            rgbPixels, opaqueDepth, frontTransDepth, frontTransArgb
                    );
                });
            } else {
                renderScanlineBand(
                        level, grid, env, appearanceCache, cacheGen, frameTintEpoch,
                        w, 0, h, invH, tanHalfV,
                        ox, oy, oz,
                        fwdX, fwdY, fwdZ, upX, upY, upZ,
                        startOffX, startOffY, startOffZ,
                        stepRx, stepRy, stepRz,
                        rgbPixels, opaqueDepth, frontTransDepth, frontTransArgb
                );
            }

            // Phase 3: Depth-tested 3D articulated entity rendering + crisp silhouette rim & nametags
            if (!entities.isEmpty()) {
                renderEntities(
                        entities, env, w, h,
                        ox, oy, oz,
                        fwdX, fwdY, fwdZ,
                        rightX, rightY, rightZ,
                        upX, upY, upZ,
                        tanHalfH, tanHalfV,
                        rgbPixels, opaqueDepth, frontTransDepth, frontTransArgb
                );
            }

            // Phase 4: Fast depth-aware silhouette crispness & subtle contact AO pass (0-alloc)
            enhanceSilhouetteClarity(rgbPixels, opaqueDepth, w, h, (float) MAX_VIEW_DISTANCE);

            // Phase 5: Fast zero-scratch-alloc pure-Java JFIF JPEG encode
            byte[] jpegBytes = encodeJpeg(rgbPixels, w, h, q);
            int captureMs = elapsedMillis(startNanos);
            return new CapturedPovImage(w, h, jpegBytes, ENGINE_ID, captureMs, yaw, pitch);
        } catch (Throwable t) {
            LOG.warn("Client textured POV render failed: {}", t.getMessage());
            int captureMs = elapsedMillis(startNanos);
            return new CapturedPovImage(w, h, new byte[0], ENGINE_ID, captureMs, yaw, pitch);
        }
    }

    private static void renderScanlineBand(
            ClientLevel level,
            LocalWorldGrid grid,
            EnvironmentSnapshot env,
            ClientBlockAppearanceCache appearanceCache,
            int cacheGen,
            int frameTintEpoch,
            int w, int yStart, int yEnd,
            double invH, double tanHalfV,
            double ox, double oy, double oz,
            double fwdX, double fwdY, double fwdZ,
            double upX, double upY, double upZ,
            double startOffX, double startOffY, double startOffZ,
            double stepRx, double stepRy, double stepRz,
            int[] rgbPixels,
            float[] opaqueDepth,
            float[] frontTransDepth,
            int[] frontTransArgb
    ) {
        RayWorkerScratch scratch = THREAD_RAY_SCRATCH.get();
        scratch.prepareForFrame(cacheGen, frameTintEpoch);

        for (int py = yStart; py < yEnd; py++) {
            double ndcY = 1.0 - (py + 0.5) * invH;
            double upScale = ndcY * tanHalfV;
            double rx = fwdX + upX * upScale + startOffX;
            double ry = fwdY + upY * upScale + startOffY;
            double rz = fwdZ + upZ * upScale + startOffZ;
            int rowOffset = py * w;

            for (int px = 0; px < w; px++) {
                double invLen = 1.0 / Math.sqrt(rx * rx + ry * ry + rz * rz);
                traceRay(
                        level, grid, env, appearanceCache, scratch,
                        ox, oy, oz,
                        rx * invLen, ry * invLen, rz * invLen,
                        rowOffset + px, rgbPixels, opaqueDepth, frontTransDepth, frontTransArgb
                );
                rx += stepRx;
                ry += stepRy;
                rz += stepRz;
            }
        }
    }

    /** Clears internal shape, block-property, and per-thread caches (safe to call on resource reload or logout). */
    public static void clearCaches() {
        SHAPE_BOX_CACHE.clear();
        GLOBAL_STATE_PROPS.clear();
        CACHE_GENERATION.incrementAndGet();
    }

    /** Clamps requested width to {@code [160, 640]}, defaulting non-positive values to {@code 640}. */
    public static int clampWidth(int width) {
        if (width <= 0) {
            return DEFAULT_WIDTH;
        }
        return Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, width));
    }

    /** Clamps requested height to {@code [90, 360]}, defaulting non-positive values to {@code 360}. */
    public static int clampHeight(int height) {
        if (height <= 0) {
            return DEFAULT_HEIGHT;
        }
        return Math.max(MIN_HEIGHT, Math.min(MAX_HEIGHT, height));
    }

    /** Clamps requested JPEG quality to {@code [0.35, 0.95]}, defaulting non-positive/NaN to {@code 0.78}. */
    public static float clampQuality(float quality) {
        if (!Float.isFinite(quality) || quality <= 0.0f) {
            return DEFAULT_QUALITY;
        }
        return Math.max(MIN_QUALITY, Math.min(MAX_QUALITY, quality));
    }

    /**
     * Computes exact orthonormal Minecraft camera basis vectors from head yaw and pitch (in degrees).
     *
     * <p>Returns 9 floats: {@code [fwdX, fwdY, fwdZ, rightX, rightY, rightZ, upX, upY, upZ]} matching
     * Minecraft's coordinate convention ({@code yaw=0 -> +Z South}, {@code yaw=90 -> -X West},
     * {@code yaw=180 -> -Z North}, {@code yaw=-90 -> +X East}, {@code pitch<0 -> Up +Y}).
     */
    public static float[] computeCameraBasis(float yawDeg, float pitchDeg) {
        float[] out = new float[9];
        computeCameraBasisInto(yawDeg, pitchDeg, out);
        return out;
    }

    /** Zero-allocation variant writing the 9 orthonormal basis floats into {@code out}. */
    static void computeCameraBasisInto(float yawDeg, float pitchDeg, float[] out) {
        double yawRad = Math.toRadians(yawDeg);
        double pitchRad = Math.toRadians(clampPitch(pitchDeg));

        double sinYaw = Math.sin(yawRad);
        double cosYaw = Math.cos(yawRad);
        double sinPitch = Math.sin(pitchRad);
        double cosPitch = Math.cos(pitchRad);

        // Forward vector F = Entity.calculateViewVector(pitch, yaw)
        double fwdX = -sinYaw * cosPitch;
        double fwdY = -sinPitch;
        double fwdZ = cosYaw * cosPitch;

        // Right vector R = normalize(F x (0, 1, 0)) = (-cosYaw, 0, -sinYaw)
        double rightX = -cosYaw;
        double rightY = 0.0;
        double rightZ = -sinYaw;

        // Up vector U = R x F (already unit length and orthogonal)
        double upX = -rightZ * fwdY;
        double upY = rightZ * fwdX - rightX * fwdZ;
        double upZ = rightX * fwdY;

        out[0] = (float) fwdX;
        out[1] = (float) fwdY;
        out[2] = (float) fwdZ;
        out[3] = (float) rightX;
        out[4] = (float) rightY;
        out[5] = (float) rightZ;
        out[6] = (float) upX;
        out[7] = (float) upY;
        out[8] = (float) upZ;
    }

    /**
     * Fast in-memory Baseline JFIF JPEG encoder backed by thread-local reusable DCT/output buffers.
     *
     * <p>Produces 100% standard Baseline DCT JFIF streams decodable by Java ImageIO, Python Pillow,
     * browsers, and Gemini Vision while eliminating ~99% of temporary heap allocations compared to
     * {@code BufferedImage} + {@code ImageIO}.
     */
    public static byte[] encodeJpeg(int[] rgbPixels, int width, int height, float quality) {
        if (rgbPixels == null || width <= 0 || height <= 0 || (long) width * height > rgbPixels.length) {
            return new byte[0];
        }
        return THREAD_JPEG_ENCODER.get().encode(rgbPixels, width, height, clampQuality(quality));
    }

    // =========================================================================
    // Core 3D Amanatides-Woo DDA Raymarcher (Active-Section Cursor + Local Palette Cache)
    // =========================================================================

    private static void traceRay(
            ClientLevel level,
            LocalWorldGrid grid,
            EnvironmentSnapshot env,
            ClientBlockAppearanceCache cache,
            RayWorkerScratch scratch,
            double ox, double oy, double oz,
            double dx, double dy, double dz,
            int pixelIdx,
            int[] rgbPixels,
            float[] opaqueDepth,
            float[] frontTransDepth,
            int[] frontTransArgb
    ) {
        int bx = fastFloor(ox);
        int by = fastFloor(oy);
        int bz = fastFloor(oz);

        int stepX = dx >= 0.0 ? 1 : -1;
        int stepY = dy >= 0.0 ? 1 : -1;
        int stepZ = dz >= 0.0 ? 1 : -1;

        double absDx = Math.abs(dx);
        double absDy = Math.abs(dy);
        double absDz = Math.abs(dz);

        double tDeltaX = absDx < 1e-9 ? 1e30 : 1.0 / absDx;
        double tDeltaY = absDy < 1e-9 ? 1e30 : 1.0 / absDy;
        double tDeltaZ = absDz < 1e-9 ? 1e30 : 1.0 / absDz;

        double tMaxX = absDx < 1e-9 ? 1e30 : ((dx > 0.0 ? (bx + 1.0 - ox) : (ox - bx)) * tDeltaX);
        double tMaxY = absDy < 1e-9 ? 1e30 : ((dy > 0.0 ? (by + 1.0 - oy) : (oy - by)) * tDeltaY);
        double tMaxZ = absDz < 1e-9 ? 1e30 : ((dz > 0.0 ? (bz + 1.0 - oz) : (oz - bz)) * tDeltaZ);

        // Fixed-point 8.8 RGB accumulator (accum in 0..65535, trans in 0..256)
        int accumR = 0;
        int accumG = 0;
        int accumB = 0;
        int trans = 256;

        float recordedOpaqueDepth = (float) MAX_VIEW_DISTANCE;
        float recordedTransDepth = (float) MAX_VIEW_DISTANCE;
        int recordedTransArgb = 0;

        // Seed previous block/fluid from eye voxel so underwater/glass start doesn't draw an internal seam
        BlockState startState = grid.getBlockState(bx, by, bz);
        Block prevBlock = startState.getBlock();
        FluidState startFluid = startState.getFluidState();
        Fluid prevFluid = startFluid.isEmpty() ? Fluids.EMPTY : startFluid.getType();

        // Active-section cursor: avoids chunk-grid math on ~93% of DDA steps inside the same 16x16x16 section
        int curSecX = Integer.MIN_VALUE;
        int curSecY = Integer.MIN_VALUE;
        int curSecZ = Integer.MIN_VALUE;
        byte curSecKind = LocalWorldGrid.SEC_EMPTY;
        LevelChunkSection curSec = null;
        BlockState curUniformState = LocalWorldGrid.AIR;
        boolean curSecHasFluid = false;
        SectionPaletteCache curSecPalette = null;

        final int minY = grid.minY;
        final int maxY = grid.maxY;
        final int[] lightLut = env.packedLightLut;
        final int[] faceShade256 = env.faceShade256;
        final BlockPos.MutableBlockPos scratchPos = scratch.pos;

        double tCurrent;
        int enterFaceOrd = 1; // Direction.UP.ordinal()

        for (int step = 0; step < MAX_DDA_STEPS; step++) {
            // Advance to next voxel boundary
            if (tMaxX < tMaxY) {
                if (tMaxX < tMaxZ) {
                    tCurrent = tMaxX;
                    bx += stepX;
                    tMaxX += tDeltaX;
                    enterFaceOrd = stepX > 0 ? 4 : 5; // WEST=4, EAST=5
                } else {
                    tCurrent = tMaxZ;
                    bz += stepZ;
                    tMaxZ += tDeltaZ;
                    enterFaceOrd = stepZ > 0 ? 2 : 3; // NORTH=2, SOUTH=3
                }
            } else {
                if (tMaxY < tMaxZ) {
                    tCurrent = tMaxY;
                    by += stepY;
                    tMaxY += tDeltaY;
                    enterFaceOrd = stepY > 0 ? 0 : 1; // DOWN=0, UP=1
                } else {
                    tCurrent = tMaxZ;
                    bz += stepZ;
                    tMaxZ += tDeltaZ;
                    enterFaceOrd = stepZ > 0 ? 2 : 3; // NORTH=2, SOUTH=3
                }
            }

            if (tCurrent >= MAX_VIEW_DISTANCE) {
                break;
            }

            // World Y bounds check: if ray is exiting top/bottom of world, straight to sky!
            if (by < minY) {
                if (dy <= 0.0) {
                    break;
                }
                continue;
            }
            if (by > maxY) {
                if (dy >= 0.0) {
                    break;
                }
                continue;
            }

            // Update active chunk-section cursor ONLY when crossing a 16-block section boundary
            int sx = bx >> 4;
            int sy = by >> 4;
            int sz = bz >> 4;
            if (sx != curSecX || sy != curSecY || sz != curSecZ) {
                curSecX = sx;
                curSecY = sy;
                curSecZ = sz;
                int flatIdx = grid.sectionFlatIndex(sx, sy, sz);
                if (flatIdx < 0) {
                    curSecKind = LocalWorldGrid.SEC_EMPTY;
                    curSec = null;
                    curUniformState = LocalWorldGrid.AIR;
                    curSecHasFluid = false;
                    curSecPalette = null;
                } else {
                    curSecKind = grid.sectionKinds[flatIdx];
                    curSec = grid.flatSections[flatIdx];
                    curUniformState = grid.uniformStates[flatIdx];
                    curSecHasFluid = (grid.sectionFluidFlags[flatIdx] != 0);
                    curSecPalette = (curSecKind == LocalWorldGrid.SEC_MIXED)
                            ? grid.getOrCreateSectionPalette(flatIdx, curSec)
                            : null;
                }
            }

            // Fast 16x16x16 empty-section skip! Cuts open-air/sky step count by 3x-5x.
            if (curSecKind == LocalWorldGrid.SEC_EMPTY) {
                prevBlock = Blocks.AIR;
                prevFluid = Fluids.EMPTY;

                int secMinX = sx << 4;
                int secMinY = sy << 4;
                int secMinZ = sz << 4;

                double txExit = absDx < 1e-9 ? 1e30 : ((dx > 0.0 ? (secMinX + 16.0 - ox) : (ox - secMinX)) * tDeltaX);
                double tyExit = absDy < 1e-9 ? 1e30 : ((dy > 0.0 ? (secMinY + 16.0 - oy) : (oy - secMinY)) * tDeltaY);
                double tzExit = absDz < 1e-9 ? 1e30 : ((dz > 0.0 ? (secMinZ + 16.0 - oz) : (oz - secMinZ)) * tDeltaZ);

                double tSecExit = Math.min(txExit, Math.min(tyExit, tzExit));
                if (tSecExit >= MAX_VIEW_DISTANCE) {
                    break;
                }
                if (tSecExit > tCurrent + 1e-4) {
                    double tJump = tSecExit - 1e-4;
                    bx = fastFloor(ox + dx * tJump);
                    by = fastFloor(oy + dy * tJump);
                    bz = fastFloor(oz + dz * tJump);
                    tMaxX = absDx < 1e-9 ? 1e30 : ((dx > 0.0 ? (bx + 1.0 - ox) : (ox - bx)) * tDeltaX);
                    tMaxY = absDy < 1e-9 ? 1e30 : ((dy > 0.0 ? (by + 1.0 - oy) : (oy - by)) * tDeltaY);
                    tMaxZ = absDz < 1e-9 ? 1e30 : ((dz > 0.0 ? (bz + 1.0 - oz) : (oz - bz)) * tDeltaZ);
                }
                continue;
            }

            BlockState state = (curSecKind == LocalWorldGrid.SEC_UNIFORM)
                    ? curUniformState
                    : curSec.getBlockState(bx & 15, by & 15, bz & 15);
            if (state == LocalWorldGrid.AIR || state.isAir()) {
                prevBlock = Blocks.AIR;
                prevFluid = Fluids.EMPTY;
                continue;
            }

            // O(1) section-local palette + thread-local identity lookup for pre-classified block properties
            StateVisualProps props = (curSecPalette != null)
                    ? curSecPalette.lookup(state, scratch)
                    : scratch.lookupStateProps(state);

            byte kind = props.kind;
            if (kind == KIND_AIR || kind == KIND_INVISIBLE) {
                prevBlock = props.block;
                prevFluid = Fluids.EMPTY;
                continue;
            }

            // -----------------------------------------------------------------
            // Case 1 (Fastest Path, ~85% of hits): Full-Cube Solid Opaque Blocks
            // -----------------------------------------------------------------
            if (kind == KIND_SOLID_OPAQUE) {
                double hx = ox + dx * tCurrent;
                double hy = oy + dy * tCurrent;
                double hz = oz + dz * tCurrent;

                Direction enterFace = DIRECTIONS[enterFaceOrd];
                FaceTextureSample sample = props.getOrLoadFace(level, cache, scratchPos, state, enterFace, enterFaceOrd, bx, by, bz);
                float u = computeFaceU(enterFaceOrd, hx - bx, hy - by, hz - bz);
                float v = computeFaceV(enterFaceOrd, hx - bx, hy - by, hz - bz);
                int texel = sample.sampleArgb(u, v);

                int tintRgb = sample.isTinted()
                        ? scratch.resolveCachedTint(level, cache, state, sample.tintIndex(), bx, by, bz)
                        : ClientBlockAppearanceCache.UNTINTED_RGB;

                int emission = Math.max(props.lightEmission, sample.lightEmission());
                int bl = Math.max(grid.getFaceBlockLight(bx, by, bz, enterFaceOrd, true), emission);
                int sl = grid.getFaceSkyLight(bx, by, bz, enterFaceOrd, true);
                int shade = faceShade256[enterFaceOrd];
                if (emission >= 8 && shade < 230) {
                    shade = 230;
                }
                if (props.fixtureSilhouette && tCurrent < 44.0) {
                    shade = applyFixtureBevelShade(shade, u, v, enterFaceOrd, tCurrent);
                }

                int shadedRgb = shadeAndFogFast(texel, tintRgb, shade, bl, sl, lightLut, tCurrent, env);
                recordedOpaqueDepth = (float) tCurrent;
                if (trans == 256) {
                    // Direct opaque store: zero float conversion or blend math!
                    rgbPixels[pixelIdx] = shadedRgb & 0x00FFFFFF;
                    opaqueDepth[pixelIdx] = recordedOpaqueDepth;
                    frontTransDepth[pixelIdx] = recordedTransDepth;
                    frontTransArgb[pixelIdx] = recordedTransArgb;
                    return;
                }
                accumR += trans * ((shadedRgb >>> 16) & 0xFF);
                accumG += trans * ((shadedRgb >>> 8) & 0xFF);
                accumB += trans * (shadedRgb & 0xFF);
                trans = 0;
                break;
            }

            double tExitVoxel = Math.min(tMaxX, Math.min(tMaxY, tMaxZ));

            // -----------------------------------------------------------------
            // Case 2: Pure Fluids (Water, Lava, modded fluids)
            // -----------------------------------------------------------------
            if (kind == KIND_PURE_FLUID) {
                FluidState fluidState = state.getFluidState();
                Fluid fluidType = fluidState.getType();
                if (fluidType == prevFluid) {
                    if (!props.isLava) {
                        double segLen = Math.min(tExitVoxel, MAX_VIEW_DISTANCE) - tCurrent;
                        if (segLen > 0.0) {
                            int absorb = Math.min(36, (int) (segLen * 6.4)); // min(0.14, segLen * 0.025) * 256
                            if (absorb > 0) {
                                int w = (trans * absorb) >>> 8;
                                accumR += w * env.waterFogR255;
                                accumG += w * env.waterFogG255;
                                accumB += w * env.waterFogB255;
                                trans = (trans * (256 - absorb)) >>> 8;
                                if (trans < MIN_TRANSMITTANCE_256) {
                                    recordedOpaqueDepth = (float) tCurrent;
                                    break;
                                }
                            }
                        }
                    }
                    prevBlock = props.block;
                    continue;
                }

                BlockState aboveState = grid.getBlockState(bx, by + 1, bz);
                FluidState aboveFluid = aboveState.getFluidState();
                float fluidH = (!aboveFluid.isEmpty() && aboveFluid.getType() == fluidType)
                        ? 1.0f
                        : Math.max(0.125f, Math.min(1.0f, fluidState.getOwnHeight()));

                double hitT = tCurrent;
                int fluidFaceOrd = enterFaceOrd;
                double hx = ox + dx * hitT;
                double hy = oy + dy * hitT;
                double hz = oz + dz * hitT;

                boolean hitFluid = true;
                if (fluidH < 0.999f && (enterFaceOrd == 1 || (hy - by) > fluidH)) {
                    if (dy < -1e-7) {
                        double tTop = (by + fluidH - oy) / dy;
                        if (tTop >= tCurrent - 1e-6 && tTop <= tExitVoxel + 1e-6) {
                            hitT = Math.max(tCurrent, tTop);
                            hx = ox + dx * hitT;
                            hy = by + fluidH;
                            hz = oz + dz * hitT;
                            fluidFaceOrd = 1; // UP
                        } else {
                            hitFluid = false;
                        }
                    } else {
                        hitFluid = false;
                    }
                }

                if (!hitFluid) {
                    prevBlock = Blocks.AIR;
                    prevFluid = Fluids.EMPTY;
                    continue;
                }

                Direction fluidFace = DIRECTIONS[fluidFaceOrd];
                FaceTextureSample sample = props.getOrLoadFace(level, cache, scratchPos, state, fluidFace, fluidFaceOrd, bx, by, bz);
                float u = computeFaceU(fluidFaceOrd, hx - bx, hy - by, hz - bz);
                float v = computeFaceV(fluidFaceOrd, hx - bx, hy - by, hz - bz);
                int texel = sample.sampleArgb(u, v);

                int tintRgb = sample.isTinted()
                        ? scratch.resolveCachedTint(level, cache, state, sample.tintIndex(), bx, by, bz)
                        : ClientBlockAppearanceCache.UNTINTED_RGB;

                int bl = Math.max(grid.getFaceBlockLight(bx, by, bz, fluidFaceOrd, false),
                        Math.max(props.lightEmission, sample.lightEmission()));
                int sl = grid.getFaceSkyLight(bx, by, bz, fluidFaceOrd, false);
                int shade = faceShade256[fluidFaceOrd];
                if (bl >= 12 && shade < 236) {
                    shade = 236;
                }

                int shadedRgb = shadeAndFogFast(texel, tintRgb, shade, bl, sl, lightLut, hitT, env);

                if (props.isLava || props.lightEmission >= 12) {
                    recordedOpaqueDepth = (float) hitT;
                    if (trans == 256) {
                        rgbPixels[pixelIdx] = shadedRgb & 0x00FFFFFF;
                        opaqueDepth[pixelIdx] = recordedOpaqueDepth;
                        frontTransDepth[pixelIdx] = recordedTransDepth;
                        frontTransArgb[pixelIdx] = recordedTransArgb;
                        return;
                    }
                    accumR += trans * ((shadedRgb >>> 16) & 0xFF);
                    accumG += trans * ((shadedRgb >>> 8) & 0xFF);
                    accumB += trans * (shadedRgb & 0xFF);
                    trans = 0;
                    break;
                }

                // Translucent water / modded fluid: Fresnel grazing boost + keep marching to underwater floor!
                int baseAlpha = (texel >>> 24) & 0xFF;
                if (baseAlpha < 89 || baseAlpha > 217) {
                    baseAlpha = 133;
                }
                int fresnel256;
                if (fluidFaceOrd == 1) {
                    double oneMinusCos = 1.0 - Math.min(1.0, absDy);
                    fresnel256 = (int) (41.0 * oneMinusCos * oneMinusCos); // 0.16 * 256
                } else {
                    fresnel256 = 10;
                }
                int alpha256 = Math.min(200, baseAlpha + fresnel256);

                int sr = (shadedRgb >>> 16) & 0xFF;
                int sg = (shadedRgb >>> 8) & 0xFF;
                int sb = shadedRgb & 0xFF;

                // Subtle sky specular shimmer on water top
                if (fluidFaceOrd == 1 && env.hasSkyLight && fresnel256 > 0) {
                    int spec = (fresnel256 * 141) >>> 8; // * 0.55
                    int invSpec = 256 - spec;
                    sr = Math.min(255, (sr * invSpec + env.skyR255 * spec) >>> 8);
                    sg = Math.min(255, (sg * invSpec + env.skyG255 * spec) >>> 8);
                    sb = Math.min(255, (sb * invSpec + env.skyB255 * spec) >>> 8);
                }

                if (recordedTransArgb == 0) {
                    recordedTransDepth = (float) hitT;
                    int alphaByte = Math.min(255, alpha256);
                    recordedTransArgb = (alphaByte << 24) | (sr << 16) | (sg << 8) | sb;
                }

                int w = (trans * alpha256) >>> 8;
                accumR += w * sr;
                accumG += w * sg;
                accumB += w * sb;
                trans = (trans * (256 - alpha256)) >>> 8;

                prevBlock = props.block;
                prevFluid = fluidType;
                if (trans < MIN_TRANSMITTANCE_256) {
                    recordedOpaqueDepth = (float) hitT;
                    break;
                }
                continue;
            }

            // -----------------------------------------------------------------
            // Case 3: Cross-Plane Plants & Torches (Flowers, Grass, Saplings, Torches)
            // -----------------------------------------------------------------
            if (kind == KIND_VEGETATION || kind == KIND_TORCH) {
                boolean isTorch = (kind == KIND_TORCH);
                double crossHitT = -1.0;

                FaceTextureSample sample = props.getOrLoadFace(level, cache, scratchPos, state, Direction.NORTH, 2, bx, by, bz);

                double tP1 = intersectCrossPlane1(ox - bx, oy - by, oz - bz, dx, dy, dz, tCurrent, tExitVoxel, isTorch);
                double tP2 = intersectCrossPlane2(ox - bx, oy - by, oz - bz, dx, dy, dz, tCurrent, tExitVoxel, isTorch);

                double firstT = (tP1 > 0.0 && (tP2 <= 0.0 || tP1 <= tP2)) ? tP1 : tP2;
                double secondT = (firstT == tP1) ? tP2 : tP1;
                boolean firstIsP1 = (firstT == tP1);

                int hitTexel = 0;
                for (int planeTry = 0; planeTry < 2; planeTry++) {
                    double candT = (planeTry == 0) ? firstT : secondT;
                    if (candT <= 0.0) {
                        continue;
                    }
                    boolean isP1 = (planeTry == 0) == firstIsP1;
                    double lx = ox + dx * candT - bx;
                    double ly = oy + dy * candT - by;

                    float cu = (float) (isP1 ? lx : (1.0 - lx));
                    if (isTorch) {
                        cu = (float) ((cu - 0.35) * (1.0 / 0.30));
                        if (cu < 0.0f || cu > 1.0f) {
                            continue;
                        }
                    }
                    float cv = (float) (1.0 - ly);
                    int tex = sample.sampleArgb(cu, cv);
                    if (((tex >>> 24) & 0xFF) >= 128) {
                        crossHitT = candT;
                        hitTexel = tex;
                        break;
                    }
                }

                if (crossHitT > 0.0) {
                    int tintRgb = sample.isTinted()
                            ? scratch.resolveCachedTint(level, cache, state, sample.tintIndex(), bx, by, bz)
                            : ClientBlockAppearanceCache.UNTINTED_RGB;
                    int emission = Math.max(props.lightEmission, sample.lightEmission());
                    int bl = Math.max(grid.getBlockLight(bx, by, bz), emission);
                    int sl = grid.getSkyLight(bx, by, bz);
                    int shade = (emission >= 8) ? 256 : 225;

                    int shadedRgb = shadeAndFogFast(hitTexel, tintRgb, shade, bl, sl, lightLut, crossHitT, env);
                    recordedOpaqueDepth = (float) crossHitT;
                    if (trans == 256) {
                        rgbPixels[pixelIdx] = shadedRgb & 0x00FFFFFF;
                        opaqueDepth[pixelIdx] = recordedOpaqueDepth;
                        frontTransDepth[pixelIdx] = recordedTransDepth;
                        frontTransArgb[pixelIdx] = recordedTransArgb;
                        return;
                    }
                    accumR += trans * ((shadedRgb >>> 16) & 0xFF);
                    accumG += trans * ((shadedRgb >>> 8) & 0xFF);
                    accumB += trans * (shadedRgb & 0xFF);
                    trans = 0;
                    break;
                }

                prevBlock = props.block;
                prevFluid = curSecHasFluid ? fluidTypeOrEmpty(state) : Fluids.EMPTY;
                continue;
            }

            // -----------------------------------------------------------------
            // Case 4 & 5: Non-Solid Full Cubes (Leaves, Glass, Stained Glass, Ice)
            //             AND Partial-Shape Blocks (Glass Panes, Slabs, Stairs, Fences, Chests, Terminals)
            // -----------------------------------------------------------------
            float[] boxes = props.localBoxes;
            if (boxes.length == 0) {
                prevBlock = props.block;
                prevFluid = curSecHasFluid ? fluidTypeOrEmpty(state) : Fluids.EMPTY;
                continue;
            }

            if (props.isGlassLike && props.block == prevBlock) {
                prevFluid = curSecHasFluid ? fluidTypeOrEmpty(state) : Fluids.EMPTY;
                continue;
            }

            double hitT;
            int hitFaceOrd;
            boolean isPartialBox = (boxes != FULL_CUBE_BOXES);
            if (!isPartialBox) {
                hitT = tCurrent;
                hitFaceOrd = enterFaceOrd;
            } else {
                // Zero-allocation primitive ray-vs-AABB slab intersection
                int hitOrd = intersectLocalBoxesInto(
                        boxes, ox - bx, oy - by, oz - bz, dx, dy, dz, tCurrent, tExitVoxel, scratch
                );
                if (hitOrd < 0) {
                    prevBlock = Blocks.AIR;
                    prevFluid = curSecHasFluid ? fluidTypeOrEmpty(state) : Fluids.EMPTY;
                    continue;
                }
                hitT = scratch.boxHitT;
                hitFaceOrd = hitOrd;
            }

            double hx = ox + dx * hitT;
            double hy = oy + dy * hitT;
            double hz = oz + dz * hitT;

            Direction hitFace = DIRECTIONS[hitFaceOrd];
            FaceTextureSample sample = props.getOrLoadFace(level, cache, scratchPos, state, hitFace, hitFaceOrd, bx, by, bz);
            float u = computeFaceU(hitFaceOrd, hx - bx, hy - by, hz - bz);
            float v = computeFaceV(hitFaceOrd, hx - bx, hy - by, hz - bz);
            int texel = sample.sampleArgb(u, v);
            int texAlpha = (texel >>> 24) & 0xFF;

            // Cutout transparency (clear glass center, leaf gaps, iron bars, trapdoors, doors)
            if (sample.cutout() && texAlpha < 128) {
                if (props.hasGlassGlint) {
                    int glint = 10; // ~0.04 * 256
                    int w = (trans * glint) >>> 8;
                    accumR += w * (224 + ((env.skyR255 * 31) >>> 8));
                    accumG += w * (237 + ((env.skyG255 * 18) >>> 8));
                    accumB += w * (250 + ((env.skyB255 * 5) >>> 8));
                    trans = (trans * (256 - glint)) >>> 8;
                }
                prevBlock = props.block;
                prevFluid = curSecHasFluid ? fluidTypeOrEmpty(state) : Fluids.EMPTY;
                continue;
            }

            int tintRgb = sample.isTinted()
                    ? scratch.resolveCachedTint(level, cache, state, sample.tintIndex(), bx, by, bz)
                    : ClientBlockAppearanceCache.UNTINTED_RGB;

            int emission = Math.max(props.lightEmission, sample.lightEmission());
            int bl = Math.max(grid.getFaceBlockLight(bx, by, bz, hitFaceOrd, false), emission);
            int sl = grid.getFaceSkyLight(bx, by, bz, hitFaceOrd, false);
            int shade = faceShade256[hitFaceOrd];
            if (emission >= 8 && shade < 230) {
                shade = 230;
            }
            // Crisp architectural bevel for chests, machines, stairs, slabs, and partial shapes
            if (props.fixtureSilhouette && hitT < 44.0) {
                shade = applyFixtureBevelShade(shade, u, v, hitFaceOrd, hitT);
            } else if (isPartialBox && !sample.translucent() && !props.isGlassLike && hitT < 36.0) {
                shade = applyPartialBoxEdgeShade(shade, scratch, hx - bx, hy - by, hz - bz, hitFaceOrd, hitT);
            }

            int shadedRgb = shadeAndFogFast(texel, tintRgb, shade, bl, sl, lightLut, hitT, env);

            // Translucent blending (stained glass, tinted glass, ice, slime, honey) -> keep marching behind window!
            if (sample.translucent() && texAlpha < 245) {
                if (texAlpha > 5) {
                    int sr = (shadedRgb >>> 16) & 0xFF;
                    int sg = (shadedRgb >>> 8) & 0xFF;
                    int sb = shadedRgb & 0xFF;
                    if (recordedTransArgb == 0) {
                        recordedTransDepth = (float) hitT;
                        recordedTransArgb = (texAlpha << 24) | (sr << 16) | (sg << 8) | sb;
                    }
                    int alpha256 = texAlpha + (texAlpha >>> 7); // maps 0..255 -> 0..256
                    int w = (trans * alpha256) >>> 8;
                    accumR += w * sr;
                    accumG += w * sg;
                    accumB += w * sb;
                    trans = (trans * (256 - alpha256)) >>> 8;
                }
                prevBlock = props.block;
                prevFluid = curSecHasFluid ? fluidTypeOrEmpty(state) : Fluids.EMPTY;
                if (trans < MIN_TRANSMITTANCE_256) {
                    recordedOpaqueDepth = (float) hitT;
                    break;
                }
                continue;
            }

            // Opaque hit (leaves opaque texel, glass border frame, slabs, stairs, chests, terminals)
            recordedOpaqueDepth = (float) hitT;
            if (trans == 256) {
                rgbPixels[pixelIdx] = shadedRgb & 0x00FFFFFF;
                opaqueDepth[pixelIdx] = recordedOpaqueDepth;
                frontTransDepth[pixelIdx] = recordedTransDepth;
                frontTransArgb[pixelIdx] = recordedTransArgb;
                return;
            }
            accumR += trans * ((shadedRgb >>> 16) & 0xFF);
            accumG += trans * ((shadedRgb >>> 8) & 0xFF);
            accumB += trans * (shadedRgb & 0xFF);
            trans = 0;
            break;
        }

        // Composite sky / dimension background for any remaining transmittance
        if (trans > 1) {
            int skyRgb = sampleSkyRgb(env, ox, oy, oz, dx, dy, dz);
            if (trans == 256) {
                rgbPixels[pixelIdx] = skyRgb;
                opaqueDepth[pixelIdx] = recordedOpaqueDepth;
                frontTransDepth[pixelIdx] = recordedTransDepth;
                frontTransArgb[pixelIdx] = recordedTransArgb;
                return;
            }
            accumR += trans * ((skyRgb >>> 16) & 0xFF);
            accumG += trans * ((skyRgb >>> 8) & 0xFF);
            accumB += trans * (skyRgb & 0xFF);
        }

        int outR = clampByte((accumR + 128) >>> 8);
        int outG = clampByte((accumG + 128) >>> 8);
        int outB = clampByte((accumB + 128) >>> 8);
        rgbPixels[pixelIdx] = (outR << 16) | (outG << 8) | outB;
        opaqueDepth[pixelIdx] = recordedOpaqueDepth;
        frontTransDepth[pixelIdx] = recordedTransDepth;
        frontTransArgb[pixelIdx] = recordedTransArgb;
    }

    private static Fluid fluidTypeOrEmpty(BlockState state) {
        FluidState fs = state.getFluidState();
        return fs.isEmpty() ? Fluids.EMPTY : fs.getType();
    }

    // =========================================================================
    // Fast Bit-Packed Shading, Lightmap LUT, Sharpened Fog & Silhouette Crispness
    // =========================================================================

    /**
     * Precomputes the 256-entry fixed-point Minecraft lightmap LUT for a frame's {@code skyDarkenNorm}.
     * Each entry packs three 9-bit fixed-point multipliers (0..256) as {@code (lr << 20) | (lg << 10) | lb}.
     */
    static int[] buildPackedLightLut(float skyDarkenNorm) {
        int[] lut = new int[256];
        float darken;
        if (!Float.isFinite(skyDarkenNorm) || skyDarkenNorm <= 0.0f) {
            darken = 0.0f;
        } else if (skyDarkenNorm > 1.0f) {
            darken = Math.min(1.0f, skyDarkenNorm / 11.0f);
        } else {
            darken = skyDarkenNorm;
        }
        float skyScale = 1.0f - 0.65f * darken;
        float skyTintR = 1.0f - 0.12f * darken;
        float skyTintG = 1.0f - 0.05f * darken;
        float skyTintB = 1.0f + 0.06f * darken;

        for (int bl = 0; bl < 16; bl++) {
            float blNorm = bl / 15.0f;
            float blockIntensity = blNorm * blNorm * 0.65f + blNorm * 0.35f;
            float blockR = blockIntensity;
            float blockG = blockIntensity * 0.94f;
            float blockB = blockIntensity * 0.84f;

            int base = bl << 4;
            for (int sl = 0; sl < 16; sl++) {
                float slNorm = sl / 15.0f;
                float skyIntensity = (slNorm * slNorm * 0.60f + slNorm * 0.40f) * skyScale;

                float skyR = skyIntensity * skyTintR;
                float skyG = skyIntensity * skyTintG;
                float skyB = skyIntensity * skyTintB;

                float lr = Math.min(1.0f, Math.max(0.11f, combineLight(skyR, blockR)));
                float lg = Math.min(1.0f, Math.max(0.11f, combineLight(skyG, blockG)));
                float lb = Math.min(1.0f, Math.max(0.11f, combineLight(skyB, blockB)));

                int ir = Math.min(256, Math.max(0, Math.round(lr * 256.0f)));
                int ig = Math.min(256, Math.max(0, Math.round(lg * 256.0f)));
                int ib = Math.min(256, Math.max(0, Math.round(lb * 256.0f)));
                lut[base | sl] = (ir << 20) | (ig << 10) | ib;
            }
        }
        return lut;
    }

    private static float combineLight(float sky, float block) {
        float s = Math.max(0.0f, Math.min(1.0f, sky));
        float b = Math.max(0.0f, Math.min(1.0f, block));
        return 1.0f - (1.0f - s) * (1.0f - b);
    }

    /**
     * Precomputes a 256-entry sharpened distance-fog LUT (values in {@code 0..256}) over
     * {@code [0, MAX_VIEW_DISTANCE]}. Keeps mid-range scenes razor-sharp ({@code 0..71.7m}
     * crystal-clear in Overworld/End) while smoothly blending far silhouettes into horizon fog.
     */
    static int[] buildFogLut256(boolean eyeUnderwater, DimensionType.Skybox skybox) {
        int[] lut = new int[FOG_LUT_SIZE];
        double step = MAX_VIEW_DISTANCE / (FOG_LUT_SIZE - 1);
        if (eyeUnderwater) {
            for (int i = 0; i < FOG_LUT_SIZE; i++) {
                double dist = i * step;
                // Keep immediate 1.2m clear underwater for crisp chests/kelp/coral readability
                double effDist = Math.max(0.0, dist - 1.2);
                float fog = (float) Math.min(0.90, 1.0 - Math.exp(-effDist * 0.068));
                lut[i] = Math.min(256, Math.max(0, Math.round(fog * 256.0f)));
            }
            return lut;
        }
        boolean isInterior = (skybox == DimensionType.Skybox.NONE);
        double fogStart = MAX_VIEW_DISTANCE * (isInterior ? INTERIOR_FOG_START_RATIO : OVERWORLD_FOG_START_RATIO);
        double invSpan = 1.0 / (MAX_VIEW_DISTANCE - fogStart);
        float maxFog = isInterior ? 0.88f : 0.78f;
        for (int i = 0; i < FOG_LUT_SIZE; i++) {
            double dist = i * step;
            if (dist <= fogStart) {
                lut[i] = 0;
            } else {
                float t = clamp01((float) ((dist - fogStart) * invSpan));
                // Sharper late-onset cubic-weighted horizon ramp keeps mid-range crisp
                float shaped = t * t * (0.35f + 0.65f * t) * maxFog;
                lut[i] = Math.min(256, Math.max(0, Math.round(shaped * 256.0f)));
            }
        }
        return lut;
    }

    /** Fast integer bit-packed tint + precomputed lightmap + shade (preserves alpha). */
    static int shadeTexelFast(int argb, int tintRgb, int shade256, int blockLight, int skyLight, int[] packedLightLut) {
        int a = argb & 0xFF000000;
        int r = (argb >>> 16) & 0xFF;
        int g = (argb >>> 8) & 0xFF;
        int b = argb & 0xFF;

        int maskedTint = tintRgb & 0x00FFFFFF;
        if (tintRgb != -1 && maskedTint != ClientBlockAppearanceCache.UNTINTED_RGB) {
            r = (r * ((maskedTint >>> 16) & 0xFF) + 127) / 255;
            g = (g * ((maskedTint >>> 8) & 0xFF) + 127) / 255;
            b = (b * (maskedTint & 0xFF) + 127) / 255;
        }

        int bl = blockLight < 0 ? 0 : (Math.min(15, blockLight));
        int sl = skyLight < 0 ? 0 : (Math.min(15, skyLight));
        int packed = packedLightLut[(bl << 4) | sl];
        int lr = (packed >>> 20) & 0x3FF;
        int lg = (packed >>> 10) & 0x3FF;
        int lb = packed & 0x3FF;

        int outR = (r * lr * shade256 + 32768) >>> 16;
        int outG = (g * lg * shade256 + 32768) >>> 16;
        int outB = (b * lb * shade256 + 32768) >>> 16;
        if (outR > 255) outR = 255;
        if (outG > 255) outG = 255;
        if (outB > 255) outB = 255;
        return a | (outR << 16) | (outG << 8) | outB;
    }

    /** Combined zero-float tint + light + shade + LUT distance fog. */
    private static int shadeAndFogFast(
            int texel,
            int tintRgb,
            int shade256,
            int bl,
            int sl,
            int[] packedLightLut,
            double dist,
            EnvironmentSnapshot env
    ) {
        int shaded = shadeTexelFast(texel, tintRgb, shade256, bl, sl, packedLightLut);
        return applyFogFast(shaded, dist, env);
    }

    static int applyFogFast(int argb, double dist, EnvironmentSnapshot env) {
        int lutIdx = (int) (dist * FOG_LUT_SCALE);
        if (lutIdx <= 0) {
            return argb;
        }
        if (lutIdx >= FOG_LUT_SIZE) {
            lutIdx = FOG_LUT_SIZE - 1;
        }
        int fogAmt = env.fogLut256[lutIdx];
        if (fogAmt <= 1) {
            return argb;
        }
        int invFog = 256 - fogAmt;
        int r = (((argb >>> 16) & 0xFF) * invFog + env.activeFogR255 * fogAmt + 128) >>> 8;
        int g = (((argb >>> 8) & 0xFF) * invFog + env.activeFogG255 * fogAmt + 128) >>> 8;
        int b = ((argb & 0xFF) * invFog + env.activeFogB255 * fogAmt + 128) >>> 8;
        return (argb & 0xFF000000) | (r << 16) | (g << 8) | b;
    }

    /**
     * Applies crisp 1-texel micro-bevel framing to chests, barrels, furnaces, terminals, and machines
     * so adjacent storage/machine silhouettes separate cleanly without blurring in JPEG compression.
     */
    static int applyFixtureBevelShade(int baseShade256, float u, float v, int faceOrd, double dist) {
        boolean onBorder = (u < 0.068f || u > 0.932f || v < 0.068f || v > 0.932f);
        if (!onBorder) {
            // Subtle top-lip specular rim for upright faces
            if (faceOrd != 0 && v < 0.11f && u > 0.09f && u < 0.91f && dist < 24.0) {
                return Math.min(280, (baseShade256 * 268) >>> 8);
            }
            return baseShade256;
        }
        // Smooth distance attenuation (full strength 0..22m, fades cleanly to 0 by 44m)
        int strength = (dist <= 22.0) ? 36 : Math.max(0, (int) ((44.0 - dist) * (36.0 / 22.0)));
        if (strength <= 0) {
            return baseShade256;
        }
        return (baseShade256 * (256 - strength)) >>> 8;
    }

    /** Subtle edge-definition bevel for partial shapes (stairs, slabs, fences, hoppers, walls). */
    private static int applyPartialBoxEdgeShade(
            int baseShade256,
            RayWorkerScratch scratch,
            double lx, double ly, double lz,
            int faceOrd,
            double dist
    ) {
        double d1, d2;
        switch (faceOrd) {
            case 0, 1 -> { // DOWN / UP -> check X & Z margins to hit box
                d1 = Math.min(lx - scratch.boxMinX, scratch.boxMaxX - lx);
                d2 = Math.min(lz - scratch.boxMinZ, scratch.boxMaxZ - lz);
            }
            case 2, 3 -> { // NORTH / SOUTH -> check X & Y margins
                d1 = Math.min(lx - scratch.boxMinX, scratch.boxMaxX - lx);
                d2 = Math.min(ly - scratch.boxMinY, scratch.boxMaxY - ly);
            }
            default -> { // WEST / EAST -> check Z & Y margins
                d1 = Math.min(lz - scratch.boxMinZ, scratch.boxMaxZ - lz);
                d2 = Math.min(ly - scratch.boxMinY, scratch.boxMaxY - ly);
            }
        }
        if (d1 > 0.042 && d2 > 0.042) {
            return baseShade256;
        }
        int strength = (dist <= 18.0) ? 24 : Math.max(0, (int) ((36.0 - dist) * (24.0 / 18.0)));
        return (baseShade256 * (256 - strength)) >>> 8;
    }

    /**
     * Single-pass zero-allocation depth-aware silhouette clarity &amp; subtle contact-AO polish.
     *
     * <p>Never modifies flat textures or sky; acts strictly on genuine depth jumps:
     * <ul>
     *   <li><strong>Contact AO:</strong> Pixels immediately behind a nearby occluder
     *       ({@code 0.38 < depth - minNeighbor < 2.4} blocks) receive a clean 9% contact shadow
     *       anchoring chests, machines, stairs, pillars, and entities to surfaces.</li>
     *   <li><strong>Silhouette Crispness:</strong> Foreground boundary pixels
     *       ({@code maxNeighbor - depth > 0.95} blocks, within 48m) receive a subtle luminance
     *       contrast push away from the background pixel so silhouettes survive JPEG 8x8 DCT cleanly.</li>
     * </ul>
     */
    static void enhanceSilhouetteClarity(int[] rgbPixels, float[] opaqueDepth, int w, int h, float maxViewDist) {
        if (rgbPixels == null || opaqueDepth == null || w < 3 || h < 3) {
            return;
        }
        float skyCutoff = maxViewDist - 1.0f;
        for (int y = 1; y < h - 1; y++) {
            int row = y * w;
            int prevRow = row - w;
            int nextRow = row + w;
            for (int x = 1; x < w - 1; x++) {
                int idx = row + x;
                float d = opaqueDepth[idx];
                if (d >= skyCutoff || d <= 0.1f) {
                    continue;
                }

                float dl = opaqueDepth[idx - 1];
                float dr = opaqueDepth[idx + 1];
                float du = opaqueDepth[prevRow + x];
                float dd = opaqueDepth[nextRow + x];

                float minN = Math.min(Math.min(dl, dr), Math.min(du, dd));
                float maxN = Math.max(Math.max(dl, dr), Math.max(du, dd));

                // 1. Subtle screen-space contact AO on pixels slightly behind a foreground edge
                float behindGap = d - minN;
                if (behindGap > 0.38f && behindGap < 2.4f && d < 42.0f) {
                    int rgb = rgbPixels[idx];
                    // Attenuate smoothly with distance (max ~9.5% darkening close up)
                    int aoFactor = (d < 20.0f) ? 232 : (232 + (int) ((d - 20.0f) * (24.0f / 22.0f)));
                    if (aoFactor < 255) {
                        int r = (((rgb >>> 16) & 0xFF) * aoFactor) >>> 8;
                        int g = (((rgb >>> 8) & 0xFF) * aoFactor) >>> 8;
                        int b = ((rgb & 0xFF) * aoFactor) >>> 8;
                        rgbPixels[idx] = (r << 16) | (g << 8) | b;
                    }
                    continue;
                }

                // 2. Foreground silhouette crispness against deeper background
                float fgGap = maxN - d;
                if (fgGap > 0.95f && d < 48.0f) {
                    int bgIdx = (dl == maxN) ? (idx - 1)
                            : ((dr == maxN) ? (idx + 1)
                            : ((du == maxN) ? (prevRow + x) : (nextRow + x)));
                    int fg = rgbPixels[idx];
                    int bg = rgbPixels[bgIdx];

                    int fr = (fg >>> 16) & 0xFF;
                    int fgC = (fg >>> 8) & 0xFF;
                    int fb = fg & 0xFF;
                    int br = (bg >>> 16) & 0xFF;
                    int bgC = (bg >>> 8) & 0xFF;
                    int bb = bg & 0xFF;

                    int fgLuma = (fr * 77 + fgC * 150 + fb * 29) >>> 8;
                    int bgLuma = (br * 77 + bgC * 150 + bb * 29) >>> 8;

                    // Gentle signed contrast separation (+/- 16/256 ~ 6.2%), attenuated with distance
                    int delta = (d < 24.0f) ? 16 : Math.max(4, (int) ((48.0f - d) * (16.0f / 24.0f)));
                    int mult = (fgLuma >= bgLuma) ? (256 + delta) : (256 - delta);
                    int outR = Math.min(255, (fr * mult) >>> 8);
                    int outG = Math.min(255, (fgC * mult) >>> 8);
                    int outB = Math.min(255, (fb * mult) >>> 8);
                    rgbPixels[idx] = (outR << 16) | (outG << 8) | outB;
                }
            }
        }
    }

    /** Identifies whether a block registry ID represents a chest, container, workstation, terminal, or machine. */
    static boolean isFixtureSilhouetteId(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return false;
        }
        String lower = blockId.toLowerCase(Locale.ROOT);
        for (String token : FIXTURE_SILHOUETTE_TOKENS) {
            if (lower.contains(token)) {
                return true;
            }
        }
        return false;
    }

    // =========================================================================
    // Face UV Mapping & Zero-Allocation Geometry Intersectors
    // =========================================================================

    private static float computeFaceU(int faceOrd, double lx, double ly, double lz) {
        return switch (faceOrd) {
            case 0, 1, 3 -> clamp01((float) lx);       // DOWN, UP, SOUTH
            case 2 -> clamp01((float) (1.0 - lx));     // NORTH
            case 4 -> clamp01((float) lz);             // WEST
            default -> clamp01((float) (1.0 - lz));    // EAST
        };
    }

    private static float computeFaceV(int faceOrd, double lx, double ly, double lz) {
        return switch (faceOrd) {
            case 1 -> clamp01((float) lz);             // UP
            case 0 -> clamp01((float) (1.0 - lz));     // DOWN
            default -> clamp01((float) (1.0 - ly));    // NORTH, SOUTH, WEST, EAST
        };
    }

    /** Intersects local ray with diagonal vertical plane x == z inside [0..1]^3. */
    private static double intersectCrossPlane1(
            double rox, double roy, double roz,
            double dx, double dy, double dz,
            double tMin, double tMax, boolean isTorch
    ) {
        double denom = dx - dz;
        if (Math.abs(denom) < 1e-7) {
            return -1.0;
        }
        double t = (roz - rox) / denom;
        if (t < tMin - 1e-5 || t > tMax + 1e-5 || t <= 0.0) {
            return -1.0;
        }
        double lx = rox + dx * t;
        double ly = roy + dy * t;
        if (isTorch) {
            if (lx < 0.35 || lx > 0.65 || ly < 0.0 || ly > 0.68) {
                return -1.0;
            }
        } else {
            if (lx < 0.04 || lx > 0.96 || ly < 0.0 || ly > 1.0) {
                return -1.0;
            }
        }
        return t;
    }

    /** Intersects local ray with diagonal vertical plane x + z == 1 inside [0..1]^3. */
    private static double intersectCrossPlane2(
            double rox, double roy, double roz,
            double dx, double dy, double dz,
            double tMin, double tMax, boolean isTorch
    ) {
        double denom = dx + dz;
        if (Math.abs(denom) < 1e-7) {
            return -1.0;
        }
        double t = (1.0 - rox - roz) / denom;
        if (t < tMin - 1e-5 || t > tMax + 1e-5 || t <= 0.0) {
            return -1.0;
        }
        double lx = rox + dx * t;
        double ly = roy + dy * t;
        if (isTorch) {
            if (lx < 0.35 || lx > 0.65 || ly < 0.0 || ly > 0.68) {
                return -1.0;
            }
        } else {
            if (lx < 0.04 || lx > 0.96 || ly < 0.0 || ly > 1.0) {
                return -1.0;
            }
        }
        return t;
    }

    /** Mutable reusable hit record populated by {@link #intersectLocalBoxes} with zero per-ray allocations. */
    private static final class BoxHit {
        double t;
        Direction face;

        double t() {
            return t;
        }

        Direction face() {
            return face;
        }
    }

    /** Immutable owner->BoxHit binding enabling ~1.5 ns lock-free, zero-alloc thread-local lookup. */
    private static final class ThreadBoxSlot {
        final Thread owner;
        final BoxHit hit;

        ThreadBoxSlot(Thread owner, BoxHit hit) {
            this.owner = owner;
            this.hit = hit;
        }
    }

    private static BoxHit borrowThreadBoxHit() {
        Thread t = Thread.currentThread();
        ThreadBoxSlot ls = lastBoxHitSlot;
        if (ls != null && ls.owner == t) {
            return ls.hit;
        }
        int idx = (int) t.threadId() & 63;
        ThreadBoxSlot slot = FAST_BOX_HIT_SLOTS[idx];
        if (slot != null && slot.owner == t) {
            lastBoxHitSlot = slot;
            return slot.hit;
        }
        return borrowThreadBoxHitSlow(t, idx, slot);
    }

    private static BoxHit borrowThreadBoxHitSlow(Thread t, int idx, ThreadBoxSlot existing) {
        BoxHit hit = SCRATCH_BOX_HIT.get();
        ThreadBoxSlot created = new ThreadBoxSlot(t, hit);
        if (existing == null || !existing.owner.isAlive()) {
            FAST_BOX_HIT_SLOTS[idx] = created;
        }
        lastBoxHitSlot = created;
        return hit;
    }

    /**
     * Zero-allocation, branchless float-slab ray-vs-local-AABB intersector using a reusable
     * thread-local {@link BoxHit} scratch instance (returns {@code null} on miss).
     */
    private static BoxHit intersectLocalBoxes(
            float[] boxes,
            double rox, double roy, double roz,
            double dx, double dy, double dz,
            double tMinBound, double tMaxBound
    ) {
        int len = boxes.length;
        if (len < 6) {
            return null;
        }

        float bestT = Float.POSITIVE_INFINITY;
        Direction bestFace = null;

        float fOx = (float) rox;
        float fOy = (float) roy;
        float fOz = (float) roz;
        float fDx = (float) dx;
        float fDy = (float) dy;
        float fDz = (float) dz;

        float invDx = Math.abs(fDx) < 1e-7f ? 1e30f : 1.0f / fDx;
        float invDy = Math.abs(fDy) < 1e-7f ? 1e30f : 1.0f / fDy;
        float invDz = Math.abs(fDz) < 1e-7f ? 1e30f : 1.0f / fDz;

        Direction faceX = (fDx >= 0.0f) ? Direction.WEST : Direction.EAST;
        Direction faceY = (fDy >= 0.0f) ? Direction.DOWN : Direction.UP;
        Direction faceZ = (fDz >= 0.0f) ? Direction.NORTH : Direction.SOUTH;

        float tMinEps = (float) (tMinBound - 2e-5);
        float tMaxEps = (float) (tMaxBound + 2e-5);
        float tClampLo = (float) Math.max(0.0, tMinBound);

        for (int i = 0; i < len; i += 6) {
            float tx1 = (boxes[i] - fOx) * invDx;
            float tx2 = (boxes[i + 3] - fOx) * invDx;
            float ty1 = (boxes[i + 1] - fOy) * invDy;
            float ty2 = (boxes[i + 4] - fOy) * invDy;
            float tz1 = (boxes[i + 2] - fOz) * invDz;
            float tz2 = (boxes[i + 5] - fOz) * invDz;

            float tNearX = Math.min(tx1, tx2);
            float tFarX = Math.max(tx1, tx2);
            float tNearY = Math.min(ty1, ty2);
            float tFarY = Math.max(ty1, ty2);
            float tNearZ = Math.min(tz1, tz2);
            float tFarZ = Math.max(tz1, tz2);

            float tNear = tNearX;
            Direction hitFace = faceX;
            if (tNearY > tNear) {
                tNear = tNearY;
                hitFace = faceY;
            }
            if (tNearZ > tNear) {
                tNear = tNearZ;
                hitFace = faceZ;
            }
            float tFar = Math.min(tFarX, Math.min(tFarY, tFarZ));

            if (tFar >= Math.max(tNear, tMinEps) && tNear <= tMaxEps) {
                float candT = Math.max(tNear, tClampLo);
                if (candT < bestT) {
                    bestT = candT;
                    bestFace = hitFace;
                }
            }
        }

        if (bestFace == null) {
            return null;
        }
        BoxHit hit = borrowThreadBoxHit();
        hit.t = bestT;
        hit.face = bestFace;
        return hit;
    }

    /**
     * Ultra-fast zero-ThreadLocal, zero-allocation branchless float-slab ray-vs-AABB intersector
     * used inside DDA raymarching. Writes hit distance and hit box bounds into {@code scratch} and
     * returns the hit face ordinal ({@code 0..5}) or {@code -1} on miss.
     */
    private static int intersectLocalBoxesInto(
            float[] boxes,
            double rox, double roy, double roz,
            double dx, double dy, double dz,
            double tMinBound, double tMaxBound,
            RayWorkerScratch scratch
    ) {
        int len = boxes.length;
        float bestT = Float.POSITIVE_INFINITY;
        int bestFaceOrd = -1;
        int bestBoxOff = -1;

        float fOx = (float) rox;
        float fOy = (float) roy;
        float fOz = (float) roz;
        float fDx = (float) dx;
        float fDy = (float) dy;
        float fDz = (float) dz;

        float invDx = Math.abs(fDx) < 1e-7f ? 1e30f : 1.0f / fDx;
        float invDy = Math.abs(fDy) < 1e-7f ? 1e30f : 1.0f / fDy;
        float invDz = Math.abs(fDz) < 1e-7f ? 1e30f : 1.0f / fDz;

        int faceXOrd = (fDx >= 0.0f) ? 4 : 5;
        int faceYOrd = (fDy >= 0.0f) ? 0 : 1;
        int faceZOrd = (fDz >= 0.0f) ? 2 : 3;

        float tMinEps = (float) (tMinBound - 2e-5);
        float tMaxEps = (float) (tMaxBound + 2e-5);
        float tClampLo = (float) Math.max(0.0, tMinBound);

        for (int i = 0; i < len; i += 6) {
            float tx1 = (boxes[i] - fOx) * invDx;
            float tx2 = (boxes[i + 3] - fOx) * invDx;
            float ty1 = (boxes[i + 1] - fOy) * invDy;
            float ty2 = (boxes[i + 4] - fOy) * invDy;
            float tz1 = (boxes[i + 2] - fOz) * invDz;
            float tz2 = (boxes[i + 5] - fOz) * invDz;

            float tNearX = Math.min(tx1, tx2);
            float tFarX = Math.max(tx1, tx2);
            float tNearY = Math.min(ty1, ty2);
            float tFarY = Math.max(ty1, ty2);
            float tNearZ = Math.min(tz1, tz2);
            float tFarZ = Math.max(tz1, tz2);

            float tNear = tNearX;
            int hitFaceOrd = faceXOrd;
            if (tNearY > tNear) {
                tNear = tNearY;
                hitFaceOrd = faceYOrd;
            }
            if (tNearZ > tNear) {
                tNear = tNearZ;
                hitFaceOrd = faceZOrd;
            }
            float tFar = Math.min(tFarX, Math.min(tFarY, tFarZ));

            if (tFar >= Math.max(tNear, tMinEps) && tNear <= tMaxEps) {
                float candT = Math.max(tNear, tClampLo);
                if (candT < bestT) {
                    bestT = candT;
                    bestFaceOrd = hitFaceOrd;
                    bestBoxOff = i;
                }
            }
        }

        if (bestFaceOrd >= 0) {
            scratch.boxHitT = bestT;
            scratch.boxMinX = boxes[bestBoxOff];
            scratch.boxMinY = boxes[bestBoxOff + 1];
            scratch.boxMinZ = boxes[bestBoxOff + 2];
            scratch.boxMaxX = boxes[bestBoxOff + 3];
            scratch.boxMaxY = boxes[bestBoxOff + 4];
            scratch.boxMaxZ = boxes[bestBoxOff + 5];
        }
        return bestFaceOrd;
    }

    /** Thread-safe cached extraction of local [0..1]^3 AABB boxes for non-solid BlockStates. */
    private static float[] resolveLocalBoxes(BlockState state) {
        float[] cached = SHAPE_BOX_CACHE.get(state);
        if (cached != null) {
            return cached;
        }
        float[] resolved = FULL_CUBE_BOXES;
        try {
            VoxelShape shape = state.getShape(EmptyBlockGetter.INSTANCE, BlockPos.ZERO);
            if (shape == null || shape.isEmpty()) {
                resolved = EMPTY_BOXES;
            } else {
                List<AABB> aabbs = shape.toAabbs();
                if (aabbs.isEmpty()) {
                    resolved = EMPTY_BOXES;
                } else if (aabbs.size() == 1) {
                    AABB b = aabbs.get(0);
                    if (b.minX <= 0.002 && b.minY <= 0.002 && b.minZ <= 0.002
                            && b.maxX >= 0.998 && b.maxY >= 0.998 && b.maxZ >= 0.998) {
                        resolved = FULL_CUBE_BOXES;
                    } else {
                        resolved = new float[]{
                                (float) b.minX, (float) b.minY, (float) b.minZ,
                                (float) b.maxX, (float) b.maxY, (float) b.maxZ
                        };
                    }
                } else {
                    int count = Math.min(8, aabbs.size());
                    resolved = new float[count * 6];
                    for (int i = 0; i < count; i++) {
                        AABB b = aabbs.get(i);
                        int off = i * 6;
                        resolved[off] = (float) b.minX;
                        resolved[off + 1] = (float) b.minY;
                        resolved[off + 2] = (float) b.minZ;
                        resolved[off + 3] = (float) b.maxX;
                        resolved[off + 4] = (float) b.maxY;
                        resolved[off + 5] = (float) b.maxZ;
                    }
                }
            }
        } catch (Throwable ignored) {
            resolved = FULL_CUBE_BOXES;
        }

        if (SHAPE_BOX_CACHE.size() >= MAX_SHAPE_CACHE_ENTRIES) {
            SHAPE_BOX_CACHE.clear();
        }
        SHAPE_BOX_CACHE.putIfAbsent(state, resolved);
        return resolved;
    }

    // =========================================================================
    // Pre-Classified BlockState Visual Metadata & Chunk-Section Local Palette Cache
    // =========================================================================

    private static final class StateVisualProps {
        final Block block;
        final byte kind;
        final int lightEmission;
        final boolean isLava;
        final boolean isGlassLike;
        final boolean hasGlassGlint;
        final boolean fixtureSilhouette;
        final float[] localBoxes;
        // Lazily populated per-face swatches indexed by Direction.ordinal() (0..5) -> zero lock on hot hits!
        volatile FaceTextureSample f0, f1, f2, f3, f4, f5;

        StateVisualProps(
                Block block,
                byte kind,
                int lightEmission,
                boolean isLava,
                boolean isGlassLike,
                boolean hasGlassGlint,
                boolean fixtureSilhouette,
                float[] localBoxes
        ) {
            this.block = block;
            this.kind = kind;
            this.lightEmission = lightEmission;
            this.isLava = isLava;
            this.isGlassLike = isGlassLike;
            this.hasGlassGlint = hasGlassGlint;
            this.fixtureSilhouette = fixtureSilhouette;
            this.localBoxes = localBoxes;
        }

        FaceTextureSample getOrLoadFace(
                ClientLevel level,
                ClientBlockAppearanceCache cache,
                BlockPos.MutableBlockPos scratchPos,
                BlockState state,
                Direction face,
                int faceOrd,
                int bx, int by, int bz
        ) {
            FaceTextureSample s = switch (faceOrd) {
                case 0 -> f0;
                case 1 -> f1;
                case 2 -> f2;
                case 3 -> f3;
                case 4 -> f4;
                default -> f5;
            };
            if (s != null) {
                return s;
            }
            scratchPos.set(bx, by, bz);
            s = cache.sampleBlockFace(level, scratchPos, state, face);
            switch (faceOrd) {
                case 0 -> f0 = s;
                case 1 -> f1 = s;
                case 2 -> f2 = s;
                case 3 -> f3 = s;
                case 4 -> f4 = s;
                default -> f5 = s;
            }
            return s;
        }
    }

    private static StateVisualProps resolveGlobalStateProps(BlockState state) {
        StateVisualProps existing = GLOBAL_STATE_PROPS.get(state);
        if (existing != null) {
            return existing;
        }

        Block block = state.getBlock();
        byte kind;
        boolean isLava = false;
        boolean isGlassLike = false;
        boolean hasGlassGlint = false;
        float[] boxes = FULL_CUBE_BOXES;

        if (state.isAir()) {
            kind = KIND_AIR;
            boxes = EMPTY_BOXES;
        } else {
            FluidState fluidState = state.getFluidState();
            boolean hasFluid = !fluidState.isEmpty();
            RenderShape renderShape = state.getRenderShape();
            if (hasFluid && renderShape == RenderShape.INVISIBLE) {
                kind = KIND_PURE_FLUID;
                isLava = fluidState.is(FluidTags.LAVA);
            } else if (!hasFluid && renderShape == RenderShape.INVISIBLE) {
                kind = KIND_INVISIBLE;
                boxes = EMPTY_BOXES;
            } else if (state.canOcclude() && state.isSolidRender()) {
                kind = KIND_SOLID_OPAQUE;
            } else if (block instanceof BaseTorchBlock) {
                kind = KIND_TORCH;
            } else if (block instanceof VegetationBlock) {
                kind = KIND_VEGETATION;
            } else {
                kind = KIND_NON_SOLID;
                boxes = resolveLocalBoxes(state);
                isGlassLike = (block instanceof HalfTransparentBlock) || (block instanceof IronBarsBlock);
                hasGlassGlint = (block instanceof TransparentBlock) || (block instanceof IronBarsBlock);
            }
        }

        int lightEmission = 0;
        try {
            lightEmission = state.getLightEmission();
        } catch (Throwable ignored) {
        }

        boolean fixtureSilhouette = false;
        if (kind == KIND_SOLID_OPAQUE || kind == KIND_NON_SOLID) {
            try {
                Identifier key = BuiltInRegistries.BLOCK.getKey(block);
                if (key != null) {
                    fixtureSilhouette = isFixtureSilhouetteId(key.toString());
                }
            } catch (Throwable ignored) {
            }
        }

        StateVisualProps created = new StateVisualProps(
                block, kind, lightEmission, isLava, isGlassLike, hasGlassGlint, fixtureSilhouette, boxes
        );
        if (GLOBAL_STATE_PROPS.size() >= MAX_STATE_PROPS_CACHE_ENTRIES) {
            GLOBAL_STATE_PROPS.clear();
        }
        StateVisualProps prev = GLOBAL_STATE_PROPS.putIfAbsent(state, created);
        return prev != null ? prev : created;
    }

    /**
     * Compact chunk-section local palette cache (up to 32 unique {@link BlockState}s per 16x16x16
     * section) built lazily from {@link PalettedContainer#forEachInPalette} so repeated DDA voxel
     * hits inside the same section resolve pre-classified {@link StateVisualProps} in O(1) without
     * global map lookups.
     */
    private static final class SectionPaletteCache {
        private static final int MAX_LOCAL_ENTRIES = 32;
        private static final int TABLE_SIZE = 64;
        private static final int TABLE_MASK = TABLE_SIZE - 1;

        final BlockState[] keys;
        final StateVisualProps[] vals;

        private SectionPaletteCache(BlockState[] keys, StateVisualProps[] vals) {
            this.keys = keys;
            this.vals = vals;
        }

        static SectionPaletteCache build(LevelChunkSection section) {
            BlockState[] k = new BlockState[TABLE_SIZE];
            StateVisualProps[] v = new StateVisualProps[TABLE_SIZE];
            int[] count = new int[]{0};
            try {
                PalettedContainer<BlockState> states = section.getStates();
                if (states != null) {
                    states.forEachInPalette(bs -> {
                        if (bs == null || bs.isAir() || count[0] >= MAX_LOCAL_ENTRIES) {
                            return;
                        }
                        int slot = (System.identityHashCode(bs) * 0x9E3779B9) >>> 26;
                        for (int probe = 0; probe < 8; probe++) {
                            int idx = (slot + probe) & TABLE_MASK;
                            BlockState cur = k[idx];
                            if (cur == bs) {
                                return;
                            }
                            if (cur == null) {
                                k[idx] = bs;
                                v[idx] = resolveGlobalStateProps(bs);
                                count[0]++;
                                return;
                            }
                        }
                    });
                }
            } catch (Throwable ignored) {
            }
            return new SectionPaletteCache(k, v);
        }

        StateVisualProps lookup(BlockState state, RayWorkerScratch scratch) {
            int slot = (System.identityHashCode(state) * 0x9E3779B9) >>> 26;
            BlockState k0 = keys[slot];
            if (k0 == state) {
                return vals[slot];
            }
            if (k0 != null) {
                for (int probe = 1; probe < 8; probe++) {
                    int idx = (slot + probe) & TABLE_MASK;
                    BlockState cur = keys[idx];
                    if (cur == state) {
                        return vals[idx];
                    }
                    if (cur == null) {
                        break;
                    }
                }
            }
            return scratch.lookupStateProps(state);
        }
    }

    /** Per-frame reusable primitive framebuffers (eliminates ~3.7 MB/frame array allocations). */
    private static final class FrameBuffers {
        int[] rgbPixels = new int[0];
        float[] opaqueDepth = new float[0];
        float[] frontTransDepth = new float[0];
        int[] frontTransArgb = new int[0];
        final float[] cameraBasis = new float[9];
        int tintEpoch = 1;

        void ensureCapacity(int pixelCount) {
            if (rgbPixels.length < pixelCount) {
                rgbPixels = new int[pixelCount];
                opaqueDepth = new float[pixelCount];
                frontTransDepth = new float[pixelCount];
                frontTransArgb = new int[pixelCount];
            }
        }

        int nextTintEpoch() {
            int next = ++tintEpoch;
            if (next <= 0) {
                tintEpoch = 1;
                next = 1;
            }
            return next;
        }
    }

    /** Per-worker-thread zero-allocation scratch: BlockPos, identity BlockState cache, primitive tint cache, box-hit outputs. */
    private static final class RayWorkerScratch {
        private static final int STATE_MASK = 255;
        private static final int TINT_MASK = 511;

        final BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();

        // Direct-mapped 256-slot thread-local BlockState -> StateVisualProps cache
        final BlockState[] localStates = new BlockState[STATE_MASK + 1];
        final StateVisualProps[] localProps = new StateVisualProps[STATE_MASK + 1];
        int cacheGen = -1;

        // Zero-alloc primitive open-addressed quantized biome tint cache (epoch-invalidated, zero clearing!)
        final BlockState[] tintStates = new BlockState[TINT_MASK + 1];
        final long[] tintKeys = new long[TINT_MASK + 1];
        final int[] tintValues = new int[TINT_MASK + 1];
        final int[] tintEpochs = new int[TINT_MASK + 1];
        int currentTintEpoch = 0;

        // Primitive out-fields for intersectLocalBoxesInto (zero BoxHit allocation!)
        double boxHitT;
        float boxMinX, boxMinY, boxMinZ, boxMaxX, boxMaxY, boxMaxZ;

        void prepareForFrame(int gen, int tintEpoch) {
            if (this.cacheGen != gen) {
                Arrays.fill(localStates, null);
                Arrays.fill(localProps, null);
                this.cacheGen = gen;
            }
            if (tintEpoch == 1 && this.currentTintEpoch > 1) {
                Arrays.fill(tintEpochs, 0);
            }
            this.currentTintEpoch = tintEpoch;
        }

        StateVisualProps lookupStateProps(BlockState state) {
            int slot = (System.identityHashCode(state) * 0x9E3779B9) >>> 24;
            if (localStates[slot] == state) {
                return localProps[slot];
            }
            StateVisualProps props = resolveGlobalStateProps(state);
            localStates[slot] = state;
            localProps[slot] = props;
            return props;
        }

        int resolveCachedTint(
                ClientLevel level,
                ClientBlockAppearanceCache cache,
                BlockState state,
                int tintIndex,
                int bx, int by, int bz
        ) {
            if (tintIndex < 0) {
                return ClientBlockAppearanceCache.UNTINTED_RGB;
            }
            long qx = (bx >> 1) & 0xFFFFFL;
            long qy = (by >> 2) & 0xFFFL;
            long qz = (bz >> 1) & 0xFFFFFL;
            long coordKey = ((long) (tintIndex & 0xFFF) << 52) | (qx << 32) | (qy << 20) | qz;
            int hash = System.identityHashCode(state) ^ (int) (coordKey ^ (coordKey >>> 32));
            int slot = (hash * 0x9E3779B9) >>> 23; // 9 bits -> 0..511

            int epoch = this.currentTintEpoch;
            if (tintEpochs[slot] == epoch && tintStates[slot] == state && tintKeys[slot] == coordKey) {
                return tintValues[slot];
            }
            int slot2 = (slot + 1) & TINT_MASK;
            if (tintEpochs[slot2] == epoch && tintStates[slot2] == state && tintKeys[slot2] == coordKey) {
                return tintValues[slot2];
            }

            pos.set(bx, by, bz);
            int rgb = cache.resolveTintRgb(level, pos, state, tintIndex);
            int writeSlot = (tintEpochs[slot] != epoch) ? slot : slot2;
            tintStates[writeSlot] = state;
            tintKeys[writeSlot] = coordKey;
            tintValues[writeSlot] = rgb;
            tintEpochs[writeSlot] = epoch;
            return rgb;
        }
    }

    // =========================================================================
    // Sky, Sun, Moon, Stars, Sunrise/Sunset, 3D Clouds
    // =========================================================================

    private static int sampleSkyRgb(
            EnvironmentSnapshot env,
            double ox, double oy, double oz,
            double dx, double dy, double dz
    ) {
        if (env.eyeUnderwater) {
            float depthShade = (float) (0.72 + 0.28 * clamp01((float) ((dy + 1.0) * 0.5)));
            int r = clampByte(Math.round(env.waterFogR * depthShade * 255.0f));
            int g = clampByte(Math.round(env.waterFogG * depthShade * 255.0f));
            int b = clampByte(Math.round(env.waterFogB * depthShade * 255.0f));
            return (r << 16) | (g << 8) | b;
        }

        if (env.skybox == DimensionType.Skybox.END) {
            float band = clamp01((float) (1.0 - Math.abs(dy)));
            float r = 0.08f + 0.07f * band;
            float g = 0.06f + 0.05f * band;
            float b = 0.13f + 0.10f * band;
            int hash = dirHash(dx, dy, dz, 240);
            if ((hash & 0xFF) > 251) {
                r += 0.22f;
                g += 0.16f;
                b += 0.28f;
            }
            return packRgbFloat(r, g, b);
        }

        if (env.skybox == DimensionType.Skybox.NONE) {
            float t = clamp01((float) ((dy + 0.6) * 0.75));
            float mult = 0.65f + 0.35f * t;
            return packRgbFloat(env.fogR * mult, env.fogG * mult, env.fogB * mult);
        }

        // OVERWORLD sky gradient: horizon fog -> zenith sky
        float r;
        float g;
        float b;
        if (dy >= 0.0) {
            float inv = 1.0f - clamp01((float) dy);
            float t = 1.0f - inv * inv * (float) Math.sqrt(inv);
            r = lerp(env.fogR, env.skyR, t);
            g = lerp(env.fogG, env.skyG, t);
            b = lerp(env.fogB, env.skyB, t);
        } else {
            float down = clamp01((float) (-dy * 2.5));
            float darken = 1.0f - 0.38f * down;
            r = env.fogR * darken;
            g = env.fogG * darken;
            b = env.fogB * darken;
        }

        // Sunrise / sunset warm horizon glow
        if (env.sunriseA > 0.01f) {
            double horizDot = dx * env.sunDirX + dz * env.sunDirZ;
            if (horizDot > 0.0) {
                float elevMask = clamp01(1.0f - (float) (Math.abs(dy) * 3.0));
                float glow = env.sunriseA * elevMask * elevMask * (float) (horizDot * horizDot);
                r = lerp(r, env.sunriseR, glow);
                g = lerp(g, env.sunriseG, glow);
                b = lerp(b, env.sunriseB, glow);
            }
        }

        // Twinkling night stars
        if (env.starBrightness > 0.02f && dy > 0.04 && env.rainLevel < 0.75f) {
            int hash = dirHash(dx, dy, dz, 190);
            if ((hash & 0x3FF) == 0x3FF) {
                float starVis = env.starBrightness * (1.0f - env.rainLevel) * clamp01((float) (dy * 3.0));
                float s = Math.min(1.0f, starVis * 1.4f);
                r = Math.min(1.0f, r + s * 0.92f);
                g = Math.min(1.0f, g + s * 0.95f);
                b = Math.min(1.0f, b + s);
            }
        }

        // Sun disc + soft golden halo & Moon disc
        if (env.rainLevel < 0.85f) {
            float clearVis = 1.0f - env.rainLevel;
            double sunDot = dx * env.sunDirX + dy * env.sunDirY + dz * env.sunDirZ;
            if (sunDot > 0.94) {
                if (sunDot > 0.9965) {
                    r = lerp(r, 1.0f, clearVis);
                    g = lerp(g, 0.98f, clearVis);
                    b = lerp(b, 0.86f, clearVis);
                } else {
                    float halo = (float) ((sunDot - 0.94) / (0.9965 - 0.94));
                    halo = halo * halo * 0.42f * clearVis;
                    r = Math.min(1.0f, r + halo);
                    g = Math.min(1.0f, g + halo * 0.90f);
                    b = Math.min(1.0f, b + halo * 0.65f);
                }
            }

            double moonDot = dx * env.moonDirX + dy * env.moonDirY + dz * env.moonDirZ;
            if (moonDot > 0.9972) {
                r = lerp(r, 0.90f, clearVis * 0.92f);
                g = lerp(g, 0.93f, clearVis * 0.92f);
                b = lerp(b, 1.0f, clearVis * 0.92f);
            }
        }

        // Lightweight 3D planar blocky Minecraft clouds at EnvironmentAttributes.CLOUD_HEIGHT
        if (env.cloudA > 0.05f && dy > 0.03 && oy < env.cloudHeight - 1.0) {
            double tCloud = (env.cloudHeight - oy) / dy;
            if (tCloud > 0.0 && tCloud < 460.0) {
                double wx = ox + dx * tCloud + env.cloudScrollX;
                double wz = oz + dz * tCloud;
                int cellX = fastFloor(wx * (1.0 / 14.0));
                int cellZ = fastFloor(wz * (1.0 / 14.0));
                if (isCloudCell(cellX, cellZ)) {
                    float distFade = clamp01((float) (1.0 - tCloud * (1.0 / 460.0)));
                    float cloudAlpha = env.cloudA * distFade * distFade * 0.72f;
                    r = lerp(r, env.cloudR, cloudAlpha);
                    g = lerp(g, env.cloudG, cloudAlpha);
                    b = lerp(b, env.cloudB, cloudAlpha);
                }
            }
        }

        return packRgbFloat(r, g, b);
    }

    private static boolean isCloudCell(int cx, int cz) {
        int bx = cx >> 1;
        int bz = cz >> 1;
        int h1 = hash2d(bx, bz) & 0xFF;
        int h2 = hash2d(cx, cz) & 0xFF;
        return (h1 > 168 && h2 > 70) || (h1 > 142 && h2 > 185);
    }

    private static int hash2d(int x, int z) {
        int h = x * 374761393 + z * 668265263;
        h = (h ^ (h >>> 13)) * 1274126177;
        return h ^ (h >>> 16);
    }

    private static int dirHash(double dx, double dy, double dz, int scale) {
        int ix = fastFloor(dx * scale);
        int iy = fastFloor(dy * scale);
        int iz = fastFloor(dz * scale);
        int h = ix * 73856093 ^ iy * 19349663 ^ iz * 83492791;
        h = (h ^ (h >>> 13)) * 1274126177;
        return h ^ (h >>> 16);
    }

    // =========================================================================
    // Visible Entity Collection & Zero-Alloc Crisp 3D Articulated Entity Renderer
    // =========================================================================

    enum EntitySilhouette {
        HUMANOID,
        QUADRUPED,
        CREEPER,
        SPIDER,
        ITEM,
        GENERIC_BOX
    }

    record EntityVisual(
            double feetX, double feetY, double feetZ,
            double minX, double minY, double minZ,
            double maxX, double maxY, double maxZ,
            float width, float height,
            float bodyYawRad, float headYawRad,
            EntitySilhouette silhouette,
            int headColor, int hairColor, int eyeColor,
            int torsoColor, int armColor, int legColor,
            int blockLight, int skyLight,
            String label, int labelColor,
            double distToEye
    ) {
    }

    /** Zero-allocation scratch for articulated entity ray-vs-parts & outer silhouette rim pass. */
    static final class EntityRayScratch {
        double bestT;
        int bestRgb;
        int bestShade256;
        boolean hitFound;

        double partT;
        int partShade256;
        int partFace;

        // Reusable bitmask of entity-hit pixels within an entity's projected screen rectangle
        byte[] hitMask = new byte[0];

        void ensureMask(int size) {
            if (hitMask.length < size) {
                hitMask = new byte[Math.max(size, 4096)];
            }
        }
    }

    private static List<EntityVisual> collectVisibleEntities(
            ClientLevel level,
            LocalWorldGrid grid,
            Entity companion,
            UUID companionUuid,
            Vec3 eyePos,
            double fwdX, double fwdY, double fwdZ,
            double maxDist
    ) {
        List<EntityVisual> list = new ArrayList<>(12);
        double maxDistSq = (maxDist + 2.0) * (maxDist + 2.0);

        for (Entity e : level.entitiesForRendering()) {
            if (e == null || e == companion || e.isRemoved() || !e.isAlive() || e.isInvisible() || e.isSpectator()) {
                continue;
            }
            Identifier eKey = BuiltInRegistries.ENTITY_TYPE.getKey(e.getType());
            if (eKey != null) {
                String eId = eKey.toString().toLowerCase(Locale.ROOT);
                if (eId.contains("mts:builder_") || eId.endsWith(":marker") || eId.endsWith(":interaction")
                        || eId.endsWith("_display") || eId.endsWith(":area_effect_cloud")) {
                    continue;
                }
            }
            UUID uuid = e.getUUID();
            if (companionUuid.equals(uuid) || CompanionPovRenderGuard.shouldHideEntity(uuid)) {
                continue;
            }

            AABB bb = e.getBoundingBox();
            double cx = (bb.minX + bb.maxX) * 0.5;
            double cy = (bb.minY + bb.maxY) * 0.5;
            double cz = (bb.minZ + bb.maxZ) * 0.5;

            double toX = cx - eyePos.x;
            double toY = cy - eyePos.y;
            double toZ = cz - eyePos.z;
            double distSq = toX * toX + toY * toY + toZ * toZ;
            if (distSq > maxDistSq || distSq < 0.49) {
                continue;
            }

            double alongFwd = toX * fwdX + toY * fwdY + toZ * fwdZ;
            double radius = Math.max(e.getBbWidth(), e.getBbHeight());
            if (alongFwd < -radius) {
                continue;
            }

            double dist = Math.sqrt(distSq);
            if (alongFwd < dist * 0.35 && dist > 4.0) {
                continue;
            }

            int lx = fastFloor(cx);
            int ly = fastFloor(cy);
            int lz = fastFloor(cz);
            int bl = grid.getBlockLight(lx, ly, lz);
            int sl = grid.getSkyLight(lx, ly, lz);

            list.add(buildEntityVisual(e, bb, bl, sl, dist));
        }

        list.sort((a, b) -> Double.compare(a.distToEye, b.distToEye));
        return list;
    }

    private static EntityVisual buildEntityVisual(Entity e, AABB bb, int bl, int sl, double dist) {
        String typePath = "entity";
        try {
            Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(e.getType());
            if (key != null) {
                typePath = key.getPath().toLowerCase(Locale.ROOT);
            }
        } catch (Throwable ignored) {
        }

        float w = Math.max(0.25f, e.getBbWidth());
        float h = Math.max(0.25f, e.getBbHeight());
        float bodyYawRad = (float) Math.toRadians(e.getYRot());
        float headYawRad = (float) Math.toRadians(e instanceof LivingEntity ? e.getYHeadRot() : e.getYRot());

        EntitySilhouette silhouette;
        int headColor;
        int hairColor;
        int eyeColor = 0x1E2633;
        int torsoColor;
        int armColor;
        int legColor;
        String label = null;
        int labelColor = 0xFFFFFF;

        if (e instanceof Player) {
            silhouette = EntitySilhouette.HUMANOID;
            headColor = 0xF1C7A5;
            hairColor = 0x3D253B;
            eyeColor = 0x2B6CB0;
            torsoColor = 0x3E7BFA;
            armColor = 0xE8BA96;
            legColor = 0x2F3B59;
            label = safeEntityLabel(e);
            labelColor = 0x7DF9FF;
        } else if (e instanceof OalgoCompanionEntity) {
            silhouette = EntitySilhouette.HUMANOID;
            headColor = 0xF5CEB0;
            hairColor = 0xD96AA7;
            eyeColor = 0x5B2C6F;
            torsoColor = 0xE67EBB;
            armColor = 0xF0C2A2;
            legColor = 0x3D2F4D;
            label = safeEntityLabel(e);
            labelColor = 0xFFB3E6;
        } else if (e instanceof ItemEntity) {
            silhouette = EntitySilhouette.ITEM;
            headColor = 0xFFE066;
            hairColor = 0xFFF3B0;
            torsoColor = 0xF4B942;
            armColor = 0xF4B942;
            legColor = 0xD99B26;
        } else if (e instanceof Enemy) {
            if (typePath.contains("creeper")) {
                silhouette = EntitySilhouette.CREEPER;
                headColor = 0x46B846;
                hairColor = 0x2E8A2E;
                eyeColor = 0x101010;
                torsoColor = 0x3DA63D;
                armColor = 0x3DA63D;
                legColor = 0x2D802D;
            } else if (typePath.contains("spider")) {
                silhouette = EntitySilhouette.SPIDER;
                headColor = 0x2E2A30;
                hairColor = 0x1F1C21;
                eyeColor = 0xE62222;
                torsoColor = 0x252227;
                armColor = 0x1C191E;
                legColor = 0x1A171C;
            } else if (typePath.contains("skeleton") || typePath.contains("stray") || typePath.contains("bogged")) {
                silhouette = EntitySilhouette.HUMANOID;
                headColor = 0xDDDAD0;
                hairColor = 0xC8C4B8;
                eyeColor = 0x202020;
                torsoColor = 0xC9C5B9;
                armColor = 0xD4D0C5;
                legColor = 0xB8B4A8;
            } else if (typePath.contains("enderman")) {
                silhouette = EntitySilhouette.HUMANOID;
                headColor = 0x16141C;
                hairColor = 0x110F16;
                eyeColor = 0xCC44FF;
                torsoColor = 0x141219;
                armColor = 0x18151F;
                legColor = 0x121017;
            } else if (typePath.contains("zombie") || typePath.contains("drowned") || typePath.contains("husk")) {
                silhouette = EntitySilhouette.HUMANOID;
                headColor = 0x5A8F4A;
                hairColor = 0x426E35;
                eyeColor = 0x182614;
                torsoColor = 0x2F8F9D;
                armColor = 0x5A8F4A;
                legColor = 0x3F3B78;
            } else {
                silhouette = (h >= w * 1.35f) ? EntitySilhouette.HUMANOID : EntitySilhouette.GENERIC_BOX;
                headColor = 0xC43B3B;
                hairColor = 0x7A1E1E;
                eyeColor = 0xFFEE44;
                torsoColor = 0x8C2323;
                armColor = 0xA83232;
                legColor = 0x521616;
            }
            if (dist <= 16.0) {
                label = safeEntityLabel(e);
                labelColor = 0xFF7A7A;
            }
        } else if (e instanceof AbstractVillager) {
            silhouette = EntitySilhouette.HUMANOID;
            headColor = 0xC99772;
            hairColor = 0x9C6B49;
            eyeColor = 0x2E7D32;
            torsoColor = 0x7B5035;
            armColor = 0x6E452C;
            legColor = 0x543421;
            if (dist <= 14.0) {
                label = safeEntityLabel(e);
                labelColor = 0xFFE699;
            }
        } else if (e instanceof Animal) {
            silhouette = EntitySilhouette.QUADRUPED;
            if (typePath.contains("pig")) {
                headColor = 0xF2A2A8;
                hairColor = 0xE68A91;
                torsoColor = 0xF09EA5;
                armColor = 0xE68A91;
                legColor = 0xD97B83;
            } else if (typePath.contains("sheep")) {
                headColor = 0xE0C8B0;
                hairColor = 0xF5F5F2;
                torsoColor = 0xF2F2EE;
                armColor = 0xE8E8E2;
                legColor = 0xCFC4B6;
            } else if (typePath.contains("cow") || typePath.contains("mooshroom")) {
                boolean moosh = typePath.contains("mooshroom");
                headColor = moosh ? 0xB32828 : 0x5E4332;
                hairColor = moosh ? 0xCC3333 : 0x453023;
                torsoColor = moosh ? 0xA82424 : 0x6B4D3A;
                armColor = 0xE8E3DC;
                legColor = 0x4A3427;
            } else if (typePath.contains("chicken")) {
                headColor = 0xF7F7F5;
                hairColor = 0xE03A2E;
                torsoColor = 0xF2F2EE;
                armColor = 0xE8E8E2;
                legColor = 0xE6B830;
            } else if (typePath.contains("wolf") || typePath.contains("fox") || typePath.contains("cat")) {
                boolean fox = typePath.contains("fox");
                headColor = fox ? 0xE07428 : 0xC8C4BE;
                hairColor = fox ? 0xC25B1A : 0x9C9892;
                torsoColor = fox ? 0xE87E30 : 0xD4D0CA;
                armColor = fox ? 0xF5F2EB : 0xB8B4AE;
                legColor = fox ? 0x3A2A20 : 0x8F8B85;
            } else {
                headColor = 0xC49B74;
                hairColor = 0x9E7552;
                torsoColor = 0xB38B67;
                armColor = 0x9E7552;
                legColor = 0x7A5B40;
            }
            if (e.hasCustomName() && dist <= ENTITY_LABEL_MAX_DIST) {
                label = safeEntityLabel(e);
                labelColor = 0xB8FFB8;
            }
        } else {
            silhouette = (h >= w * 1.4f) ? EntitySilhouette.HUMANOID : EntitySilhouette.GENERIC_BOX;
            headColor = 0x7AB8E8;
            hairColor = 0x5694C4;
            torsoColor = 0x63A4D6;
            armColor = 0x5694C4;
            legColor = 0x3F76A3;
            if (e.hasCustomName() && dist <= ENTITY_LABEL_MAX_DIST) {
                label = safeEntityLabel(e);
                labelColor = 0xE0F2FF;
            }
        }

        double feetX = (bb.minX + bb.maxX) * 0.5;
        double feetY = bb.minY;
        double feetZ = (bb.minZ + bb.maxZ) * 0.5;

        return new EntityVisual(
                feetX, feetY, feetZ,
                bb.minX, bb.minY, bb.minZ,
                bb.maxX, bb.maxY, bb.maxZ,
                w, h,
                bodyYawRad, headYawRad,
                silhouette,
                headColor, hairColor, eyeColor,
                torsoColor, armColor, legColor,
                bl, sl,
                label, labelColor,
                dist
        );
    }

    private static String safeEntityLabel(Entity e) {
        try {
            String raw = e.getName().getString();
            if (raw == null || raw.isBlank()) {
                return null;
            }
            String trimmed = raw.trim();
            return trimmed.length() > 18 ? trimmed.substring(0, 18) : trimmed;
        } catch (Throwable ignored) {
            return null;
        }
    }

    static void renderEntities(
            List<EntityVisual> entities,
            EnvironmentSnapshot env,
            int w, int h,
            double ox, double oy, double oz,
            double fwdX, double fwdY, double fwdZ,
            double rightX, double rightY, double rightZ,
            double upX, double upY, double upZ,
            double tanHalfH, double tanHalfV,
            int[] rgbPixels,
            float[] opaqueDepth,
            float[] frontTransDepth,
            int[] frontTransArgb
    ) {
        double invW = 2.0 / w;
        double invH = 2.0 / h;
        int[] lightLut = env.packedLightLut;
        EntityRayScratch scratch = THREAD_ENTITY_SCRATCH.get();

        for (int ei = 0, en = entities.size(); ei < en; ei++) {
            EntityVisual ev = entities.get(ei);

            int minPx = w;
            int maxPx = -1;
            int minPy = h;
            int maxPy = -1;

            double pad = 0.15;
            double x0 = ev.minX - pad, x1 = ev.maxX + pad;
            double y0 = ev.minY, y1 = ev.maxY + pad;
            double z0 = ev.minZ - pad, z1 = ev.maxZ + pad;

            boolean anyInFront = false;
            for (int c = 0; c < 8; c++) {
                double cx = ((c & 1) == 0) ? x0 : x1;
                double cy = ((c & 2) == 0) ? y0 : y1;
                double cz = ((c & 4) == 0) ? z0 : z1;
                double rx = cx - ox;
                double ry = cy - oy;
                double rz = cz - oz;
                double camZ = rx * fwdX + ry * fwdY + rz * fwdZ;
                if (camZ <= 0.12) {
                    continue;
                }
                anyInFront = true;
                double camX = rx * rightX + ry * rightY + rz * rightZ;
                double camY = rx * upX + ry * upY + rz * upZ;
                double ndcX = camX / (camZ * tanHalfH);
                double ndcY = camY / (camZ * tanHalfV);
                int spx = fastFloor((ndcX + 1.0) * 0.5 * w);
                int spy = fastFloor((1.0 - ndcY) * 0.5 * h);
                if (spx < minPx) minPx = spx;
                if (spx > maxPx) maxPx = spx;
                if (spy < minPy) minPy = spy;
                if (spy > maxPy) maxPy = spy;
            }
            if (!anyInFront) {
                continue;
            }

            minPx = Math.max(0, minPx);
            maxPx = Math.min(w - 1, maxPx);
            minPy = Math.max(0, minPy);
            maxPy = Math.min(h - 1, maxPy);
            if (minPx > maxPx || minPy > maxPy) {
                continue;
            }

            int rectW = maxPx - minPx + 1;
            int rectH = maxPy - minPy + 1;
            int rectArea = rectW * rectH;
            boolean useRim = (ev.distToEye < 24.0 && rectW >= 3 && rectH >= 3 && rectArea <= 65536);
            if (useRim) {
                scratch.ensureMask(rectArea);
                Arrays.fill(scratch.hitMask, 0, rectArea, (byte) 0);
            }

            double cosBody = Math.cos(ev.bodyYawRad);
            double sinBody = Math.sin(ev.bodyYawRad);
            double cosHead = Math.cos(ev.headYawRad);
            double sinHead = Math.sin(ev.headYawRad);

            double relOx = ox - ev.feetX;
            double relOy = oy - ev.feetY;
            double relOz = oz - ev.feetZ;

            double bodyOx = -relOx * cosBody - relOz * sinBody;
            double bodyOz = -relOx * sinBody + relOz * cosBody;
            double headOx = -relOx * cosHead - relOz * sinHead;
            double headOz = -relOx * sinHead + relOz * cosHead;

            int visiblePixels = 0;
            double minEntityDepthHint = ev.distToEye - Math.max(ev.height, ev.width);

            for (int py = minPy; py <= maxPy; py++) {
                double ndcY = 1.0 - (py + 0.5) * invH;
                double upScale = ndcY * tanHalfV;
                double baseDx = fwdX + upX * upScale;
                double baseDy = fwdY + upY * upScale;
                double baseDz = fwdZ + upZ * upScale;
                int rowOff = py * w;
                int maskRow = (py - minPy) * rectW;

                for (int px = minPx; px <= maxPx; px++) {
                    int idx = rowOff + px;
                    float currentOpaqueD = opaqueDepth[idx];
                    if (minEntityDepthHint > currentOpaqueD) {
                        continue;
                    }

                    double ndcX = (px + 0.5) * invW - 1.0;
                    double rightScale = ndcX * tanHalfH;
                    double rdx = baseDx + rightX * rightScale;
                    double rdy = baseDy + rightY * rightScale;
                    double rdz = baseDz + rightZ * rightScale;
                    double invLen = 1.0 / Math.sqrt(rdx * rdx + rdy * rdy + rdz * rdz);
                    rdx *= invLen;
                    rdy *= invLen;
                    rdz *= invLen;

                    double bodyDx = -rdx * cosBody - rdz * sinBody;
                    double bodyDz = -rdx * sinBody + rdz * cosBody;
                    double headDx = -rdx * cosHead - rdz * sinHead;
                    double headDz = -rdx * sinHead + rdz * cosHead;

                    intersectEntityPartsInto(
                            ev,
                            bodyOx, relOy, bodyOz, bodyDx, rdy, bodyDz,
                            headOx, relOy, headOz, headDx, rdy, headDz,
                            currentOpaqueD, scratch
                    );
                    if (!scratch.hitFound) {
                        continue;
                    }

                    visiblePixels++;
                    if (useRim) {
                        scratch.hitMask[maskRow + (px - minPx)] = 1;
                    }

                    int shaded = shadeAndFogFast(
                            0xFF000000 | scratch.bestRgb,
                            ClientBlockAppearanceCache.UNTINTED_RGB,
                            scratch.bestShade256,
                            ev.blockLight,
                            ev.skyLight,
                            lightLut,
                            scratch.bestT,
                            env
                    );

                    int transFront = frontTransArgb[idx];
                    if (transFront != 0 && frontTransDepth[idx] < scratch.bestT) {
                        shaded = blendOverOpaqueFast(transFront, shaded);
                    }

                    rgbPixels[idx] = shaded & 0x00FFFFFF;
                    opaqueDepth[idx] = (float) scratch.bestT;
                }
            }

            // Crisp 1px outer silhouette contour rim so entities read clearly against caves or sky
            if (useRim && visiblePixels >= 6) {
                int rimScale = (ev.distToEye <= 12.0) ? 188 : (188 + (int) ((ev.distToEye - 12.0) * (58.0 / 12.0)));
                if (rimScale < 246) {
                    byte[] mask = scratch.hitMask;
                    for (int ly = 0; ly < rectH; ly++) {
                        int mRow = ly * rectW;
                        int pRow = (minPy + ly) * w;
                        for (int lx = 0; lx < rectW; lx++) {
                            if (mask[mRow + lx] == 0) {
                                continue;
                            }
                            boolean isEdge = (lx == 0 || lx == rectW - 1 || ly == 0 || ly == rectH - 1
                                    || mask[mRow + lx - 1] == 0 || mask[mRow + lx + 1] == 0
                                    || mask[mRow - rectW + lx] == 0 || mask[mRow + rectW + lx] == 0);
                            if (isEdge) {
                                int pIdx = pRow + minPx + lx;
                                int c = rgbPixels[pIdx];
                                int r = (((c >>> 16) & 0xFF) * rimScale) >>> 8;
                                int g = (((c >>> 8) & 0xFF) * rimScale) >>> 8;
                                int b = ((c & 0xFF) * rimScale) >>> 8;
                                rgbPixels[pIdx] = (r << 16) | (g << 8) | b;
                            }
                        }
                    }
                }
            }

            // Draw crisp floating pixel-font nametag with border & drop shadow
            if (visiblePixels >= 6 && ev.label != null && ev.distToEye <= ENTITY_LABEL_MAX_DIST) {
                double tagX = ev.feetX - ox;
                double tagY = ev.maxY + 0.34 - oy;
                double tagZ = ev.feetZ - oz;
                double camZ = tagX * fwdX + tagY * fwdY + tagZ * fwdZ;
                if (camZ > 0.4) {
                    double camX = tagX * rightX + tagY * rightY + tagZ * rightZ;
                    double camY = tagX * upX + tagY * upY + tagZ * upZ;
                    int cx = (int) Math.round(((camX / (camZ * tanHalfH)) + 1.0) * 0.5 * w);
                    int cy = (int) Math.round((1.0 - (camY / (camZ * tanHalfV))) * 0.5 * h);
                    drawNameTag(rgbPixels, w, h, cx, cy, ev.label, ev.labelColor);
                }
            }
        }
    }

    /** Fast integer source-over blend of translucent {@code fgArgb} onto opaque {@code bgRgb}. */
    private static int blendOverOpaqueFast(int fgArgb, int bgRgb) {
        int fa = (fgArgb >>> 24) & 0xFF;
        if (fa == 0) {
            return bgRgb;
        }
        if (fa == 255) {
            return fgArgb;
        }
        int a = fa + (fa >>> 7);
        int invA = 256 - a;
        int r = (((fgArgb >>> 16) & 0xFF) * a + ((bgRgb >>> 16) & 0xFF) * invA + 128) >>> 8;
        int g = (((fgArgb >>> 8) & 0xFF) * a + ((bgRgb >>> 8) & 0xFF) * invA + 128) >>> 8;
        int b = ((fgArgb & 0xFF) * a + (bgRgb & 0xFF) * invA + 128) >>> 8;
        return 0xFF000000 | (r << 16) | (g << 8) | b;
    }

    static void intersectEntityPartsInto(
            EntityVisual ev,
            double bOx, double bOy, double bOz, double bDx, double bDy, double bDz,
            double hOx, double hOy, double hOz, double hDx, double hDy, double hDz,
            double maxT,
            EntityRayScratch out
    ) {
        double bestT = maxT;
        int bestRgb = 0;
        int bestShade256 = 256;
        float h = ev.height;
        float w = ev.width;

        // Precompute inverse ray directions ONCE per pixel instead of once per body part!
        double bInvDx = Math.abs(bDx) < 1e-9 ? 1e30 : 1.0 / bDx;
        double bInvDy = Math.abs(bDy) < 1e-9 ? 1e30 : 1.0 / bDy;
        double bInvDz = Math.abs(bDz) < 1e-9 ? 1e30 : 1.0 / bDz;

        switch (ev.silhouette) {
            case HUMANOID -> {
                float legH = h * 0.38f;
                float torsoTop = h * 0.75f;
                float headBot = h * 0.75f;
                float headHalf = Math.min(w * 0.42f, h * 0.145f);
                float torsoHalfW = w * 0.38f;
                float torsoHalfD = w * 0.22f;
                float armW = w * 0.20f;
                float legW = w * 0.18f;

                double hInvDx = Math.abs(hDx) < 1e-9 ? 1e30 : 1.0 / hDx;
                double hInvDz = Math.abs(hDz) < 1e-9 ? 1e30 : 1.0 / hDz;

                // Head
                if (intersectPartBoxInto(
                        hOx, hOy, hOz, hDy, hDz, hInvDx, bInvDy, hInvDz,
                        -headHalf, headBot, -headHalf, headHalf, h, headHalf, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    bestRgb = shadeHeadPixel(ev, out.partFace, -headHalf, headBot, headHalf, h,
                            hOx + hDx * out.partT, hOy + hDy * out.partT);
                }

                // Torso (with subtle collar & waistline contrast for sharper humanoid anatomy)
                if (intersectPartBoxInto(
                        bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                        -torsoHalfW, legH, -torsoHalfD, torsoHalfW, torsoTop, torsoHalfD, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    double hitY = bOy + bDy * out.partT;
                    float ty = (float) ((hitY - legH) / Math.max(1e-4f, torsoTop - legH));
                    if (ty < 0.12f) {
                        bestRgb = darkenRgb(ev.torsoColor, 195); // crisp belt/waistline
                    } else if (ty > 0.88f && out.partFace == 2) {
                        bestRgb = darkenRgb(ev.torsoColor, 224); // subtle neckline
                    } else {
                        bestRgb = ev.torsoColor;
                    }
                }

                // Left & Right Arms
                if (intersectPartBoxInto(
                        bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                        torsoHalfW, legH + h * 0.03f, -torsoHalfD * 0.9f,
                        torsoHalfW + armW, torsoTop, torsoHalfD * 0.9f, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    bestRgb = ev.armColor;
                }
                if (intersectPartBoxInto(
                        bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                        -(torsoHalfW + armW), legH + h * 0.03f, -torsoHalfD * 0.9f,
                        -torsoHalfW, torsoTop, torsoHalfD * 0.9f, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    bestRgb = ev.armColor;
                }

                // Left & Right Legs
                float legGap = 0.02f;
                if (intersectPartBoxInto(
                        bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                        legGap, 0.0f, -torsoHalfD * 0.95f,
                        legGap + legW * 1.9f, legH, torsoHalfD * 0.95f, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    bestRgb = ev.legColor;
                }
                if (intersectPartBoxInto(
                        bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                        -(legGap + legW * 1.9f), 0.0f, -torsoHalfD * 0.95f,
                        -legGap, legH, torsoHalfD * 0.95f, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    bestRgb = ev.legColor;
                }
            }
            case QUADRUPED -> {
                float legH = h * 0.42f;
                float bodyTop = h * 0.86f;
                float bodyHalfW = w * 0.36f;
                float bodyHalfL = w * 0.52f;
                float headHalf = w * 0.28f;

                if (intersectPartBoxInto(
                        bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                        -bodyHalfW, legH, -bodyHalfL, bodyHalfW, bodyTop, bodyHalfL * 0.72f, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    bestRgb = ev.torsoColor;
                }

                float headMinY = h * 0.48f;
                if (intersectPartBoxInto(
                        bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                        -headHalf, headMinY, bodyHalfL * 0.45f,
                        headHalf, h, bodyHalfL * 0.45f + headHalf * 1.9f, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    bestRgb = shadeQuadrupedHead(ev, out.partFace, -headHalf, headMinY, headHalf, h,
                            bOx + bDx * out.partT, bOy + bDy * out.partT);
                }

                float legR = w * 0.12f;
                float lxOff = bodyHalfW - legR;
                float lzOff = bodyHalfL * 0.55f;
                for (int sx = -1; sx <= 1; sx += 2) {
                    for (int sz = -1; sz <= 1; sz += 2) {
                        if (intersectPartBoxInto(
                                bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                                sx * lxOff - legR, 0.0f, sz * lzOff - legR,
                                sx * lxOff + legR, legH, sz * lzOff + legR, bestT, out)) {
                            bestT = out.partT;
                            bestShade256 = out.partShade256;
                            bestRgb = ev.legColor;
                        }
                    }
                }
            }
            case CREEPER -> {
                float footH = h * 0.28f;
                float torsoTop = h * 0.72f;
                float headHalf = w * 0.42f;
                float bodyHalfW = w * 0.34f;
                float bodyHalfD = w * 0.22f;

                double hInvDx = Math.abs(hDx) < 1e-9 ? 1e30 : 1.0 / hDx;
                double hInvDz = Math.abs(hDz) < 1e-9 ? 1e30 : 1.0 / hDz;

                if (intersectPartBoxInto(
                        hOx, hOy, hOz, hDy, hDz, hInvDx, bInvDy, hInvDz,
                        -headHalf, torsoTop, -headHalf, headHalf, h, headHalf, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    bestRgb = shadeHeadPixel(ev, out.partFace, -headHalf, torsoTop, headHalf, h,
                            hOx + hDx * out.partT, hOy + hDy * out.partT);
                }
                if (intersectPartBoxInto(
                        bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                        -bodyHalfW, footH, -bodyHalfD, bodyHalfW, torsoTop, bodyHalfD, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    bestRgb = ev.torsoColor;
                }
                if (intersectPartBoxInto(
                        bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                        -bodyHalfW * 1.1f, 0.0f, -bodyHalfD * 1.6f,
                        bodyHalfW * 1.1f, footH, bodyHalfD * 1.6f, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    bestRgb = ev.legColor;
                }
            }
            case SPIDER -> {
                float bodyHalfW = w * 0.40f;
                if (intersectPartBoxInto(
                        bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                        -bodyHalfW, h * 0.16f, -bodyHalfW * 1.05f,
                        bodyHalfW, h * 0.90f, bodyHalfW * 0.90f, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    if (out.partFace == 2) {
                        // Crisp multi-eye cluster on spider front face
                        double hx = bOx + bDx * out.partT;
                        double hy = bOy + bDy * out.partT;
                        float u = clamp01((float) ((hx + bodyHalfW) / (2.0f * bodyHalfW)));
                        float v = clamp01((float) ((h * 0.90f - hy) / Math.max(1e-4f, h * 0.74f)));
                        boolean eyeRow = (v >= 0.30f && v <= 0.65f);
                        boolean eyeCol = (u >= 0.15f && u <= 0.35f) || (u >= 0.42f && u <= 0.58f) || (u >= 0.65f && u <= 0.85f);
                        bestRgb = (eyeRow && eyeCol) ? ev.eyeColor : ev.headColor;
                    } else {
                        bestRgb = ev.torsoColor;
                    }
                }
                // Articulated side leg silhouette bars
                float legMinX = bodyHalfW * 0.90f;
                float legMaxX = w * 0.62f;
                for (int side = -1; side <= 1; side += 2) {
                    float xA = side > 0 ? legMinX : -legMaxX;
                    float xB = side > 0 ? legMaxX : -legMinX;
                    if (intersectPartBoxInto(
                            bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                            xA, 0.0f, -bodyHalfW * 0.85f,
                            xB, h * 0.52f, bodyHalfW * 0.75f, bestT, out)) {
                        bestT = out.partT;
                        bestShade256 = out.partShade256;
                        bestRgb = ev.legColor;
                    }
                }
            }
            case ITEM -> {
                float r = Math.min(0.22f, Math.max(0.14f, w * 0.55f));
                if (intersectPartBoxInto(
                        bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                        -r, 0.08f, -r, r, 0.08f + r * 2.0f, r, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = Math.max(218, out.partShade256);
                    bestRgb = ev.headColor;
                }
            }
            default -> {
                float hw = w * 0.45f;
                if (intersectPartBoxInto(
                        bOx, bOy, bOz, bDy, bDz, bInvDx, bInvDy, bInvDz,
                        -hw, 0.0f, -hw, hw, h, hw, bestT, out)) {
                    bestT = out.partT;
                    bestShade256 = out.partShade256;
                    bestRgb = ev.torsoColor;
                }
            }
        }

        if (bestT < maxT) {
            out.hitFound = true;
            out.bestT = bestT;
            out.bestRgb = bestRgb;
            out.bestShade256 = bestShade256;
        } else {
            out.hitFound = false;
        }
    }

    /** Adds crisp hair cap, clear eyes (with subtle sclera on close humanoids), and creeper frown on +Z face. */
    private static int shadeHeadPixel(
            EntityVisual ev, int face,
            float minX, float minY, float maxX, float maxY,
            double hx, double hy
    ) {
        if (face == 0 || face == 3) {
            return ev.hairColor;
        }
        float v = clamp01((float) ((maxY - hy) / Math.max(1e-4f, maxY - minY)));
        if (v < 0.28f) {
            return ev.hairColor;
        }
        if (face == 2) {
            float u = clamp01((float) ((hx - minX) / Math.max(1e-4f, maxX - minX)));
            boolean inEyeY = v >= 0.44f && v <= 0.62f;
            boolean inLeftEye = u >= 0.16f && u <= 0.38f;
            boolean inRightEye = u >= 0.62f && u <= 0.84f;
            if (inEyeY && (inLeftEye || inRightEye)) {
                if (ev.silhouette == EntitySilhouette.HUMANOID && ev.distToEye < 14.0
                        && ((u >= 0.16f && u < 0.24f) || (u > 0.76f && u <= 0.84f))) {
                    return 0xF4F6FA; // crisp eye sclera corner
                }
                return ev.eyeColor;
            }
            // Iconic Creeper frown mouth on +Z face
            if (ev.silhouette == EntitySilhouette.CREEPER) {
                boolean mouthTop = (v >= 0.62f && v <= 0.78f && u >= 0.36f && u <= 0.64f);
                boolean mouthSides = (v >= 0.72f && v <= 0.90f && ((u >= 0.26f && u <= 0.40f) || (u >= 0.60f && u <= 0.74f)));
                if (mouthTop || mouthSides) {
                    return ev.eyeColor;
                }
            }
        }
        return ev.headColor;
    }

    /** Adds crisp eyes & snout contrast on the +Z front face of quadruped animals. */
    private static int shadeQuadrupedHead(
            EntityVisual ev, int face,
            float minX, float minY, float maxX, float maxY,
            double hx, double hy
    ) {
        if (face != 2) {
            return ev.headColor;
        }
        float u = clamp01((float) ((hx - minX) / Math.max(1e-4f, maxX - minX)));
        float v = clamp01((float) ((maxY - hy) / Math.max(1e-4f, maxY - minY)));
        if (v >= 0.28f && v <= 0.48f && ((u >= 0.14f && u <= 0.32f) || (u >= 0.68f && u <= 0.86f))) {
            return ev.eyeColor;
        }
        if (v >= 0.58f && v <= 0.86f && u >= 0.28f && u <= 0.72f) {
            return darkenRgb(ev.headColor, 212);
        }
        return ev.headColor;
    }

    private static int darkenRgb(int rgb, int scale256) {
        int r = (((rgb >>> 16) & 0xFF) * scale256) >>> 8;
        int g = (((rgb >>> 8) & 0xFF) * scale256) >>> 8;
        int b = ((rgb & 0xFF) * scale256) >>> 8;
        return (r << 16) | (g << 8) | b;
    }

    private static boolean intersectPartBoxInto(
            double ox, double oy, double oz,
            double dy, double dz,
            double invDx, double invDy, double invDz,
            float minX, float minY, float minZ,
            float maxX, float maxY, float maxZ,
            double bestT,
            EntityRayScratch out
    ) {
        double tNearX, tFarX;
        if (invDx < 0.0) {
            tNearX = (maxX - ox) * invDx;
            tFarX = (minX - ox) * invDx;
        } else {
            tNearX = (minX - ox) * invDx;
            tFarX = (maxX - ox) * invDx;
        }
        if (tFarX < 0.05 || tNearX >= bestT) {
            return false;
        }

        double tNearY, tFarY;
        if (invDy < 0.0) {
            tNearY = (maxY - oy) * invDy;
            tFarY = (minY - oy) * invDy;
        } else {
            tNearY = (minY - oy) * invDy;
            tFarY = (maxY - oy) * invDy;
        }

        double tNear = tNearX;
        int face = 4; // side +-X
        int shade256 = 200; // 0.78 * 256

        if (tNearY > tNear) {
            tNear = tNearY;
            if (dy < 0.0) {
                face = 0; // top +Y
                shade256 = 256;
            } else {
                face = 1; // bottom -Y
                shade256 = 141; // 0.55 * 256
            }
        }
        double tFar = Math.min(tFarX, tFarY);
        if (tFar < tNear || tFar < 0.05 || tNear >= bestT) {
            return false;
        }

        double tNearZ, tFarZ;
        if (invDz < 0.0) {
            tNearZ = (maxZ - oz) * invDz;
            tFarZ = (minZ - oz) * invDz;
        } else {
            tNearZ = (minZ - oz) * invDz;
            tFarZ = (maxZ - oz) * invDz;
        }
        if (tNearZ > tNear) {
            tNear = tNearZ;
            if (dz < 0.0) {
                face = 2; // front +Z
                shade256 = 236; // 0.92 * 256
            } else {
                face = 3; // back -Z
                shade256 = 210; // 0.82 * 256
            }
        }
        if (tFarZ < tFar) {
            tFar = tFarZ;
        }

        if (tFar >= Math.max(tNear, 0.05) && tNear > 0.05 && tNear < bestT) {
            out.partT = tNear;
            out.partShade256 = shade256;
            out.partFace = face;
            return true;
        }
        return false;
    }

    // =========================================================================
    // Crisp Inline 3x5 Pixel Font Floating Nametag Renderer (With Border & Drop Shadow)
    // =========================================================================

    static void drawNameTag(int[] rgbPixels, int w, int h, int cx, int cy, String text, int fgRgb) {
        if (text == null || text.isEmpty()) {
            return;
        }
        int len = text.length();
        int charW = 4; // 3x5 crisp mini-glyph + 1px gap
        int textW = len * charW - 1;
        int padX = 3;
        int padY = 2;
        int boxW = textW + padX * 2;
        int boxH = 5 + padY * 2;

        int x0 = cx - boxW / 2;
        int y0 = cy - boxH / 2;
        if (x0 + boxW < 0 || x0 >= w || y0 + boxH < 0 || y0 >= h) {
            return;
        }

        // Semi-transparent dark pill background with crisp 1px darker perimeter border
        int bx0 = Math.max(0, x0);
        int by0 = Math.max(0, y0);
        int bx1 = Math.min(w - 1, x0 + boxW - 1);
        int by1 = Math.min(h - 1, y0 + boxH - 1);
        int xEnd = x0 + boxW - 1;
        int yEnd = y0 + boxH - 1;
        for (int py = by0; py <= by1; py++) {
            int row = py * w;
            boolean isBorderY = (py == y0 || py == yEnd);
            for (int px = bx0; px <= bx1; px++) {
                int bg = rgbPixels[row + px];
                int mult = (isBorderY || px == x0 || px == xEnd) ? 2 : 3;
                int r = (((bg >>> 16) & 0xFF) * mult) >>> 3;
                int g = (((bg >>> 8) & 0xFF) * mult) >>> 3;
                int b = ((bg & 0xFF) * mult) >>> 3;
                rgbPixels[row + px] = (r << 16) | (g << 8) | b;
            }
        }

        // Draw crisp 3x5 glyphs with 1px dark drop shadow (zero uppercase String allocation!)
        int gx = x0 + padX;
        int gy = y0 + padY;
        for (int i = 0; i < len; i++) {
            char ch = text.charAt(i);
            if (ch >= 'a' && ch <= 'z') {
                ch = (char) (ch - 32);
            }
            int bits = miniGlyph3x5(ch);
            for (int r = 0; r < 5; r++) {
                int py = gy + r;
                int spy = py + 1;
                boolean rowIn = (py >= 0 && py < h);
                boolean shadowRowIn = (spy >= 0 && spy < h);
                if (!rowIn && !shadowRowIn) {
                    continue;
                }
                int row = py * w;
                int shadowRow = spy * w;
                for (int c = 0; c < 3; c++) {
                    if (((bits >>> ((4 - r) * 3 + (2 - c))) & 1) != 0) {
                        int px = gx + c;
                        if (shadowRowIn && px + 1 >= 0 && px + 1 < w) {
                            rgbPixels[shadowRow + px + 1] = 0x0A0C12;
                        }
                        if (rowIn && px >= 0 && px < w) {
                            rgbPixels[row + px] = fgRgb;
                        }
                    }
                }
            }
            gx += charW;
        }
    }

    /** Compact 3x5 bitmap font packed into 15 bits (row-major, MSB = top-left). */
    private static int miniGlyph3x5(char ch) {
        return switch (ch) {
            case 'A' -> 0b010_101_111_101_101;
            case 'B' -> 0b110_101_110_101_110;
            case 'C' -> 0b011_100_100_100_011;
            case 'D' -> 0b110_101_101_101_110;
            case 'E' -> 0b111_100_110_100_111;
            case 'F' -> 0b111_100_110_100_100;
            case 'G' -> 0b011_100_101_101_011;
            case 'H' -> 0b101_101_111_101_101;
            case 'I' -> 0b111_010_010_010_111;
            case 'J' -> 0b001_001_001_101_010;
            case 'K' -> 0b101_101_110_101_101;
            case 'L' -> 0b100_100_100_100_111;
            case 'M' -> 0b101_111_111_101_101;
            case 'N' -> 0b110_101_101_101_101;
            case 'O' -> 0b010_101_101_101_010;
            case 'P' -> 0b110_101_110_100_100;
            case 'Q' -> 0b010_101_101_111_001;
            case 'R' -> 0b110_101_110_101_101;
            case 'S' -> 0b011_100_010_001_110;
            case 'T' -> 0b111_010_010_010_010;
            case 'U' -> 0b101_101_101_101_111;
            case 'V' -> 0b101_101_101_101_010;
            case 'W' -> 0b101_101_111_111_101;
            case 'X' -> 0b101_101_010_101_101;
            case 'Y' -> 0b101_101_010_010_010;
            case 'Z' -> 0b111_001_010_100_111;
            case '0' -> 0b111_101_101_101_111;
            case '1' -> 0b010_110_010_010_111;
            case '2' -> 0b110_001_010_100_111;
            case '3' -> 0b110_001_010_001_110;
            case '4' -> 0b101_101_111_001_001;
            case '5' -> 0b111_100_110_001_110;
            case '6' -> 0b011_100_111_101_111;
            case '7' -> 0b111_001_010_010_010;
            case '8' -> 0b111_101_111_101_111;
            case '9' -> 0b111_101_111_001_110;
            case '-' -> 0b000_000_111_000_000;
            case '_' -> 0b000_000_000_000_111;
            case '.' -> 0b000_000_000_000_010;
            default -> 0;
        };
    }

    // =========================================================================
    // Flat Lock-Free Local Chunk, Uniform-Section & Homogenous-Light Snapshot Grid
    // =========================================================================

    private static final class LocalWorldGrid {
        static final BlockState AIR = Blocks.AIR.defaultBlockState();
        static final byte SEC_EMPTY = 0;
        static final byte SEC_UNIFORM = 1;
        static final byte SEC_MIXED = 2;

        final int minCx;
        final int minCz;
        final int gridW;
        final int minY;
        final int maxY;
        final int minSectionY;
        final int sectionCount;
        final boolean hasSkyLight;

        // Flattened 1D section arrays indexed by ((czOff * gridW + cxOff) * sectionCount + secIdx)
        final LevelChunkSection[] flatSections;
        final byte[] sectionKinds;
        final byte[] sectionFluidFlags;
        final BlockState[] uniformStates;
        final SectionPaletteCache[] sectionPalettes;

        // Flattened 1D light arrays with homogenous byte fast-path (-1 = query DataLayer, 0..15 = uniform constant)
        final DataLayer[] flatBlockLights;
        final DataLayer[] flatSkyLights;
        final byte[] uniformBlockLights;
        final byte[] uniformSkyLights;

        private LocalWorldGrid(
                int minCx, int minCz, int gridW,
                int minY, int maxY, int minSectionY, int sectionCount,
                boolean hasSkyLight,
                LevelChunkSection[] flatSections,
                byte[] sectionKinds,
                byte[] sectionFluidFlags,
                BlockState[] uniformStates,
                DataLayer[] flatBlockLights,
                DataLayer[] flatSkyLights,
                byte[] uniformBlockLights,
                byte[] uniformSkyLights
        ) {
            this.minCx = minCx;
            this.minCz = minCz;
            this.gridW = gridW;
            this.minY = minY;
            this.maxY = maxY;
            this.minSectionY = minSectionY;
            this.sectionCount = sectionCount;
            this.hasSkyLight = hasSkyLight;
            this.flatSections = flatSections;
            this.sectionKinds = sectionKinds;
            this.sectionFluidFlags = sectionFluidFlags;
            this.uniformStates = uniformStates;
            this.sectionPalettes = new SectionPaletteCache[flatSections.length];
            this.flatBlockLights = flatBlockLights;
            this.flatSkyLights = flatSkyLights;
            this.uniformBlockLights = uniformBlockLights;
            this.uniformSkyLights = uniformSkyLights;
        }

        static LocalWorldGrid capture(ClientLevel level, Vec3 eyePos, double maxDist) {
            int eyeCx = fastFloor(eyePos.x) >> 4;
            int eyeCz = fastFloor(eyePos.z) >> 4;
            int chunkRadius = (int) Math.ceil(maxDist / 16.0);
            int minCx = eyeCx - chunkRadius;
            int minCz = eyeCz - chunkRadius;
            int gridW = chunkRadius * 2 + 1;

            int minY = level.getMinY();
            int maxY = level.getMaxY();
            int minSectionY = level.getMinSectionY();
            int sectionCount = Math.max(1, level.getSectionsCount());
            boolean hasSkyLight = level.dimensionType().hasSkyLight();

            int eyeSecIdx = Math.max(0, Math.min(sectionCount - 1, (fastFloor(eyePos.y) >> 4) - minSectionY));
            int minLightSecIdx = Math.max(0, eyeSecIdx - chunkRadius);
            int maxLightSecIdx = Math.min(sectionCount - 1, eyeSecIdx + chunkRadius);

            ClientChunkCache chunkSource = level.getChunkSource();
            LevelLightEngine lightEngine = level.getLightEngine();
            LayerLightEventListener blockListener = (lightEngine != null)
                    ? lightEngine.getLayerListener(LightLayer.BLOCK)
                    : null;
            LayerLightEventListener skyListener = (lightEngine != null && hasSkyLight)
                    ? lightEngine.getLayerListener(LightLayer.SKY)
                    : null;

            int totalSections = gridW * gridW * sectionCount;
            LevelChunkSection[] flatSections = new LevelChunkSection[totalSections];
            byte[] sectionKinds = new byte[totalSections];
            byte[] sectionFluidFlags = new byte[totalSections];
            BlockState[] uniformStates = new BlockState[totalSections];
            DataLayer[] flatBlockLights = new DataLayer[totalSections];
            DataLayer[] flatSkyLights = hasSkyLight ? new DataLayer[totalSections] : null;
            byte[] uniformBlockLights = new byte[totalSections];
            byte[] uniformSkyLights = hasSkyLight ? new byte[totalSections] : null;
            if (hasSkyLight) {
                Arrays.fill(uniformSkyLights, (byte) 15);
            }

            for (int dz = 0; dz < gridW; dz++) {
                int cz = minCz + dz;
                int rowOff = dz * gridW;
                for (int dx = 0; dx < gridW; dx++) {
                    int cx = minCx + dx;
                    LevelChunk chunk = chunkSource.getChunk(cx, cz, ChunkStatus.FULL, false);
                    if (chunk == null) {
                        continue;
                    }
                    LevelChunkSection[] sections = chunk.getSections();
                    int base = (rowOff + dx) * sectionCount;
                    int lim = Math.min(sectionCount, sections.length);

                    for (int sIdx = 0; sIdx < lim; sIdx++) {
                        int flatIdx = base + sIdx;
                        LevelChunkSection sec = sections[sIdx];
                        if (sec != null && !sec.hasOnlyAir()) {
                            flatSections[flatIdx] = sec;
                            sectionFluidFlags[flatIdx] = sec.hasFluid() ? (byte) 1 : (byte) 0;
                            PalettedContainer<BlockState> states = sec.getStates();
                            if (states != null && states.bitsPerEntry() == 0) {
                                BlockState single = sec.getBlockState(0, 0, 0);
                                if (single.isAir()) {
                                    sectionKinds[flatIdx] = SEC_EMPTY;
                                } else {
                                    sectionKinds[flatIdx] = SEC_UNIFORM;
                                    uniformStates[flatIdx] = single;
                                }
                            } else {
                                sectionKinds[flatIdx] = SEC_MIXED;
                            }
                        }

                        if (sIdx >= minLightSecIdx && sIdx <= maxLightSecIdx) {
                            SectionPos sp = SectionPos.of(cx, minSectionY + sIdx, cz);
                            if (blockListener != null) {
                                DataLayer bl = blockListener.getDataLayerData(sp);
                                if (bl == null || bl.isEmpty()) {
                                    uniformBlockLights[flatIdx] = 0;
                                } else if (bl.isDefinitelyHomogenous()) {
                                    uniformBlockLights[flatIdx] = (byte) bl.get(0, 0, 0);
                                } else {
                                    uniformBlockLights[flatIdx] = -1;
                                    flatBlockLights[flatIdx] = bl;
                                }
                            }
                            if (skyListener != null) {
                                DataLayer sl = skyListener.getDataLayerData(sp);
                                if (sl == null) {
                                    uniformSkyLights[flatIdx] = 15;
                                } else if (sl.isEmpty()) {
                                    uniformSkyLights[flatIdx] = 0;
                                } else if (sl.isDefinitelyHomogenous()) {
                                    uniformSkyLights[flatIdx] = (byte) sl.get(0, 0, 0);
                                } else {
                                    uniformSkyLights[flatIdx] = -1;
                                    flatSkyLights[flatIdx] = sl;
                                }
                            }
                        }
                    }
                }
            }

            return new LocalWorldGrid(
                    minCx, minCz, gridW, minY, maxY, minSectionY, sectionCount,
                    hasSkyLight, flatSections, sectionKinds, sectionFluidFlags, uniformStates,
                    flatBlockLights, flatSkyLights, uniformBlockLights, uniformSkyLights
            );
        }

        int sectionFlatIndex(int sx, int sy, int sz) {
            int cxOff = sx - minCx;
            int czOff = sz - minCz;
            int secIdx = sy - minSectionY;
            if ((cxOff | czOff | secIdx) < 0 || cxOff >= gridW || czOff >= gridW || secIdx >= sectionCount) {
                return -1;
            }
            return (czOff * gridW + cxOff) * sectionCount + secIdx;
        }

        SectionPaletteCache getOrCreateSectionPalette(int flatIdx, LevelChunkSection sec) {
            SectionPaletteCache cached = sectionPalettes[flatIdx];
            if (cached != null) {
                return cached;
            }
            SectionPaletteCache built = SectionPaletteCache.build(sec);
            sectionPalettes[flatIdx] = built;
            return built;
        }

        BlockState getBlockState(int bx, int by, int bz) {
            if (by < minY || by > maxY) {
                return AIR;
            }
            int flatIdx = sectionFlatIndex(bx >> 4, by >> 4, bz >> 4);
            if (flatIdx < 0) {
                return AIR;
            }
            byte kind = sectionKinds[flatIdx];
            if (kind == SEC_EMPTY) {
                return AIR;
            }
            if (kind == SEC_UNIFORM) {
                return uniformStates[flatIdx];
            }
            return flatSections[flatIdx].getBlockState(bx & 15, by & 15, bz & 15);
        }

        int getBlockLight(int bx, int by, int bz) {
            if (by < minY || by > maxY) {
                return 0;
            }
            int flatIdx = sectionFlatIndex(bx >> 4, by >> 4, bz >> 4);
            if (flatIdx < 0) {
                return 0;
            }
            byte uniform = uniformBlockLights[flatIdx];
            if (uniform >= 0) {
                return uniform;
            }
            DataLayer dl = flatBlockLights[flatIdx];
            return dl != null ? dl.get(bx & 15, by & 15, bz & 15) : 0;
        }

        int getSkyLight(int bx, int by, int bz) {
            if (!hasSkyLight) {
                return 0;
            }
            if (by > maxY) {
                return 15;
            }
            if (by < minY) {
                return 0;
            }
            int flatIdx = sectionFlatIndex(bx >> 4, by >> 4, bz >> 4);
            if (flatIdx < 0) {
                return 15;
            }
            byte uniform = uniformSkyLights[flatIdx];
            if (uniform >= 0) {
                return uniform;
            }
            DataLayer dl = flatSkyLights[flatIdx];
            return dl != null ? dl.get(bx & 15, by & 15, bz & 15) : 15;
        }

        int getFaceBlockLight(int bx, int by, int bz, int faceOrd, boolean solidBlock) {
            int ax = bx, ay = by, az = bz;
            switch (faceOrd) {
                case 0 -> ay--;
                case 1 -> ay++;
                case 2 -> az--;
                case 3 -> az++;
                case 4 -> ax--;
                default -> ax++;
            }
            int adj = getBlockLight(ax, ay, az);
            if (solidBlock) {
                return adj;
            }
            return Math.max(adj, getBlockLight(bx, by, bz));
        }

        int getFaceSkyLight(int bx, int by, int bz, int faceOrd, boolean solidBlock) {
            int ax = bx, ay = by, az = bz;
            switch (faceOrd) {
                case 0 -> ay--;
                case 1 -> ay++;
                case 2 -> az--;
                case 3 -> az++;
                case 4 -> ax--;
                default -> ax++;
            }
            int adj = getSkyLight(ax, ay, az);
            if (solidBlock) {
                return adj;
            }
            return Math.max(adj, getSkyLight(bx, by, bz));
        }
    }

    // =========================================================================
    // Real MC 26.4 EnvironmentAttributes & Precomputed Light/Fog LUT Snapshot
    // =========================================================================

    static final class EnvironmentSnapshot {
        final DimensionType.Skybox skybox;
        final boolean hasSkyLight;
        final boolean eyeUnderwater;

        final float skyR, skyG, skyB;
        final float fogR, fogG, fogB;
        final float waterFogR, waterFogG, waterFogB;
        final float sunriseR, sunriseG, sunriseB, sunriseA;
        final float cloudR, cloudG, cloudB, cloudA;
        final float cloudHeight;
        final double cloudScrollX;

        final double sunDirX, sunDirY, sunDirZ;
        final double moonDirX, moonDirY, moonDirZ;
        final float starBrightness;
        final float rainLevel;
        final float skyDarkenNorm;

        // Precomputed integer fixed-point LUTs for zero-float hot shading & fog
        final int[] faceShade256;
        final int[] packedLightLut;
        final int[] fogLut256;
        final int skyR255, skyG255, skyB255;
        final int waterFogR255, waterFogG255, waterFogB255;
        final int activeFogR255, activeFogG255, activeFogB255;

        EnvironmentSnapshot(
                DimensionType.Skybox skybox, boolean hasSkyLight, boolean eyeUnderwater,
                float skyR, float skyG, float skyB,
                float fogR, float fogG, float fogB,
                float waterFogR, float waterFogG, float waterFogB,
                float sunriseR, float sunriseG, float sunriseB, float sunriseA,
                float cloudR, float cloudG, float cloudB, float cloudA,
                float cloudHeight, double cloudScrollX,
                double sunDirX, double sunDirY, double sunDirZ,
                double moonDirX, double moonDirY, double moonDirZ,
                float starBrightness, float rainLevel, float skyDarkenNorm,
                float[] faceShade
        ) {
            this.skybox = skybox;
            this.hasSkyLight = hasSkyLight;
            this.eyeUnderwater = eyeUnderwater;
            this.skyR = skyR;
            this.skyG = skyG;
            this.skyB = skyB;
            this.fogR = fogR;
            this.fogG = fogG;
            this.fogB = fogB;
            this.waterFogR = waterFogR;
            this.waterFogG = waterFogG;
            this.waterFogB = waterFogB;
            this.sunriseR = sunriseR;
            this.sunriseG = sunriseG;
            this.sunriseB = sunriseB;
            this.sunriseA = sunriseA;
            this.cloudR = cloudR;
            this.cloudG = cloudG;
            this.cloudB = cloudB;
            this.cloudA = cloudA;
            this.cloudHeight = cloudHeight;
            this.cloudScrollX = cloudScrollX;
            this.sunDirX = sunDirX;
            this.sunDirY = sunDirY;
            this.sunDirZ = sunDirZ;
            this.moonDirX = moonDirX;
            this.moonDirY = moonDirY;
            this.moonDirZ = moonDirZ;
            this.starBrightness = starBrightness;
            this.rainLevel = rainLevel;
            this.skyDarkenNorm = skyDarkenNorm;

            this.faceShade256 = new int[faceShade.length];
            for (int i = 0; i < faceShade.length; i++) {
                this.faceShade256[i] = Math.max(0, Math.min(512, Math.round(faceShade[i] * 256.0f)));
            }
            this.packedLightLut = buildPackedLightLut(skyDarkenNorm);
            this.fogLut256 = buildFogLut256(eyeUnderwater, skybox);
            this.skyR255 = clampByte(Math.round(skyR * 255.0f));
            this.skyG255 = clampByte(Math.round(skyG * 255.0f));
            this.skyB255 = clampByte(Math.round(skyB * 255.0f));
            this.waterFogR255 = clampByte(Math.round(waterFogR * 255.0f));
            this.waterFogG255 = clampByte(Math.round(waterFogG * 255.0f));
            this.waterFogB255 = clampByte(Math.round(waterFogB * 255.0f));
            this.activeFogR255 = eyeUnderwater ? this.waterFogR255 : clampByte(Math.round(fogR * 255.0f));
            this.activeFogG255 = eyeUnderwater ? this.waterFogG255 : clampByte(Math.round(fogG * 255.0f));
            this.activeFogB255 = eyeUnderwater ? this.waterFogB255 : clampByte(Math.round(fogB * 255.0f));
        }

        static EnvironmentSnapshot capture(ClientLevel level, LocalWorldGrid grid, Vec3 eyePos) {
            DimensionType dimType = level.dimensionType();
            DimensionType.Skybox skybox = dimType != null ? dimType.skybox() : DimensionType.Skybox.OVERWORLD;
            boolean hasSkyLight = dimType == null || dimType.hasSkyLight();

            float rain = clamp01(level.getRainLevel(1.0f));
            float thunder = clamp01(level.getThunderLevel(1.0f));
            float skyDarkenNorm = clamp01(level.getSkyDarken() / 11.0f);

            EnvironmentAttributeSystem envSys = level.environmentAttributes();

            Vector3fc skyVec = safeEnv(envSys, EnvironmentAttributes.SKY_COLOR, eyePos);
            float skyR = skyVec != null ? clamp01(skyVec.x()) : 0.47f;
            float skyG = skyVec != null ? clamp01(skyVec.y()) : 0.65f;
            float skyB = skyVec != null ? clamp01(skyVec.z()) : 1.00f;

            if (rain > 0.0f) {
                skyR *= (1.0f - 0.5f * rain);
                skyG *= (1.0f - 0.5f * rain);
                skyB *= (1.0f - 0.4f * rain);
            }
            if (thunder > 0.0f) {
                float thScale = 1.0f - 0.5f * thunder;
                skyR *= thScale;
                skyG *= thScale;
                skyB *= thScale;
            }

            Vector3fc fogVec = safeEnv(envSys, EnvironmentAttributes.FOG_COLOR, eyePos);
            float fogR = fogVec != null ? clamp01(fogVec.x()) : Math.min(1.0f, skyR * 1.12f + 0.14f);
            float fogG = fogVec != null ? clamp01(fogVec.y()) : Math.min(1.0f, skyG * 1.08f + 0.14f);
            float fogB = fogVec != null ? clamp01(fogVec.z()) : Math.min(1.0f, skyB * 1.02f + 0.08f);
            if (rain > 0.0f) {
                fogR *= (1.0f - 0.35f * rain);
                fogG *= (1.0f - 0.35f * rain);
                fogB *= (1.0f - 0.28f * rain);
            }
            if (thunder > 0.0f) {
                float thScale = 1.0f - 0.45f * thunder;
                fogR *= thScale;
                fogG *= thScale;
                fogB *= thScale;
            }

            Vector3fc waterFogVec = safeEnv(envSys, EnvironmentAttributes.WATER_FOG_COLOR, eyePos);
            float waterFogR = waterFogVec != null ? clamp01(waterFogVec.x()) : 0.08f;
            float waterFogG = waterFogVec != null ? clamp01(waterFogVec.y()) : 0.34f;
            float waterFogB = waterFogVec != null ? clamp01(waterFogVec.z()) : 0.56f;

            Vector4fc sunriseVec = safeEnv(envSys, EnvironmentAttributes.SUNRISE_SUNSET_COLOR, eyePos);
            float srR = sunriseVec != null ? clamp01(sunriseVec.x()) : 0.0f;
            float srG = sunriseVec != null ? clamp01(sunriseVec.y()) : 0.0f;
            float srB = sunriseVec != null ? clamp01(sunriseVec.z()) : 0.0f;
            float srA = sunriseVec != null ? clamp01(sunriseVec.w()) : 0.0f;

            Vector4fc cloudVec = safeEnv(envSys, EnvironmentAttributes.CLOUD_COLOR, eyePos);
            float clR = cloudVec != null ? clamp01(cloudVec.x()) : 0.94f;
            float clG = cloudVec != null ? clamp01(cloudVec.y()) : 0.96f;
            float clB = cloudVec != null ? clamp01(cloudVec.z()) : 0.99f;
            float clA = cloudVec != null ? clamp01(cloudVec.w()) : 0.80f;

            Float cloudHeightVal = safeEnv(envSys, EnvironmentAttributes.CLOUD_HEIGHT, eyePos);
            float cloudHeight = (cloudHeightVal != null && Float.isFinite(cloudHeightVal)) ? cloudHeightVal : 192.0f;

            Float sunAngleVal = safeEnv(envSys, EnvironmentAttributes.SUN_ANGLE, eyePos);
            double sunAngleRad = Math.toRadians(sunAngleVal != null ? sunAngleVal : 35.0f);
            double sunDirX = -Math.sin(sunAngleRad);
            double sunDirY = Math.cos(sunAngleRad);
            double sunDirZ = 0.0;

            Float moonAngleVal = safeEnv(envSys, EnvironmentAttributes.MOON_ANGLE, eyePos);
            double moonAngleRad = Math.toRadians(moonAngleVal != null ? moonAngleVal : (sunAngleVal != null ? sunAngleVal + 180.0f : 215.0f));
            double moonDirX = -Math.sin(moonAngleRad);
            double moonDirY = Math.cos(moonAngleRad);
            double moonDirZ = 0.0;

            Float starVal = safeEnv(envSys, EnvironmentAttributes.STAR_BRIGHTNESS, eyePos);
            float starBrightness = starVal != null ? clamp01(starVal) : 0.0f;

            Float skyLightFactor = safeEnv(envSys, EnvironmentAttributes.SKY_LIGHT_FACTOR, eyePos);
            if (skyLightFactor != null && Float.isFinite(skyLightFactor)) {
                float factorDarken = clamp01(1.0f - skyLightFactor);
                skyDarkenNorm = Math.max(skyDarkenNorm * 0.5f, factorDarken);
            }

            int ex = fastFloor(eyePos.x);
            int ey = fastFloor(eyePos.y);
            int ez = fastFloor(eyePos.z);
            BlockState eyeState = grid.getBlockState(ex, ey, ez);
            FluidState eyeFluid = eyeState.getFluidState();
            boolean eyeUnderwater = !eyeFluid.isEmpty()
                    && eyeFluid.is(FluidTags.WATER)
                    && (eyePos.y - ey) < eyeFluid.getOwnHeight();

            float[] faceShade = new float[DIRECTIONS.length];
            CardinalLighting cardinal = null;
            try {
                cardinal = level.cardinalLighting();
            } catch (Throwable ignored) {
            }
            if (cardinal == null) {
                cardinal = CardinalLighting.DEFAULT;
            }
            for (int i = 0; i < DIRECTIONS.length; i++) {
                faceShade[i] = cardinal.byFace(DIRECTIONS[i]);
            }

            double cloudScrollX = (level.getGameTime() % 24000L) * 0.03;

            return new EnvironmentSnapshot(
                    skybox, hasSkyLight, eyeUnderwater,
                    skyR, skyG, skyB,
                    fogR, fogG, fogB,
                    waterFogR, waterFogG, waterFogB,
                    srR, srG, srB, srA,
                    clR, clG, clB, clA,
                    cloudHeight, cloudScrollX,
                    sunDirX, sunDirY, sunDirZ,
                    moonDirX, moonDirY, moonDirZ,
                    starBrightness, rain, skyDarkenNorm,
                    faceShade
            );
        }

        private static <T> T safeEnv(EnvironmentAttributeSystem envSys, EnvironmentAttribute<T> attr, Vec3 pos) {
            if (envSys == null || attr == null) {
                return null;
            }
            try {
                return envSys.getValue(attr, pos);
            } catch (Throwable ignored) {
                return null;
            }
        }
    }

    // =========================================================================
    // Pure-Java Reusable-Buffer Baseline JFIF JPEG Encoder (Zero AWT / ImageIO Churn)
    // =========================================================================

    private static final class FastJpegEncoder {
        private static final int[] STD_LUM_QUANT = {
                16, 11, 10, 16, 24, 40, 51, 61,
                12, 12, 14, 19, 26, 58, 60, 55,
                14, 13, 16, 24, 40, 57, 69, 56,
                14, 17, 22, 29, 51, 87, 80, 62,
                18, 22, 37, 56, 68, 109, 103, 77,
                24, 35, 55, 64, 81, 104, 113, 92,
                49, 64, 78, 87, 103, 121, 120, 101,
                72, 92, 95, 98, 112, 100, 103, 99
        };
        private static final int[] STD_CHR_QUANT = {
                17, 18, 24, 47, 99, 99, 99, 99,
                18, 21, 26, 66, 99, 99, 99, 99,
                24, 26, 56, 99, 99, 99, 99, 99,
                47, 66, 99, 99, 99, 99, 99, 99,
                99, 99, 99, 99, 99, 99, 99, 99,
                99, 99, 99, 99, 99, 99, 99, 99,
                99, 99, 99, 99, 99, 99, 99, 99,
                99, 99, 99, 99, 99, 99, 99, 99
        };
        private static final int[] ZIGZAG = {
                 0,  1,  8, 16,  9,  2,  3, 10,
                17, 24, 32, 25, 18, 11,  4,  5,
                12, 19, 26, 33, 40, 48, 41, 34,
                27, 20, 13,  6,  7, 14, 21, 28,
                35, 42, 49, 56, 57, 50, 43, 36,
                29, 22, 15, 23, 30, 37, 44, 51,
                58, 59, 52, 45, 38, 31, 39, 46,
                53, 60, 61, 54, 47, 55, 62, 63
        };
        private static final int[] DC_LUM_BITS = {0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0};
        private static final int[] DC_LUM_VALS = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11};
        private static final int[] DC_CHR_BITS = {0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0};
        private static final int[] DC_CHR_VALS = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11};
        private static final int[] AC_LUM_BITS = {0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 125};
        private static final int[] AC_LUM_VALS = {
                0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07,
                0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xA1, 0x08, 0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1, 0xF0,
                0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0A, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x25, 0x26, 0x27, 0x28,
                0x29, 0x2A, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49,
                0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69,
                0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
                0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7,
                0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5,
                0xC6, 0xC7, 0xC8, 0xC9, 0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE1, 0xE2,
                0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA, 0xF1, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8,
                0xF9, 0xFA
        };
        private static final int[] AC_CHR_BITS = {0, 2, 1, 2, 4, 4, 3, 4, 7, 5, 4, 4, 0, 1, 2, 119};
        private static final int[] AC_CHR_VALS = {
                0x00, 0x01, 0x02, 0x03, 0x11, 0x04, 0x05, 0x21, 0x31, 0x06, 0x12, 0x41, 0x51, 0x07, 0x61, 0x71,
                0x13, 0x22, 0x32, 0x81, 0x08, 0x14, 0x42, 0x91, 0xA1, 0xB1, 0xC1, 0x09, 0x23, 0x33, 0x52, 0xF0,
                0x15, 0x62, 0x72, 0xD1, 0x0A, 0x16, 0x24, 0x34, 0xE1, 0x25, 0xF1, 0x17, 0x18, 0x19, 0x1A, 0x26,
                0x27, 0x28, 0x29, 0x2A, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48,
                0x49, 0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68,
                0x69, 0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x82, 0x83, 0x84, 0x85, 0x86, 0x87,
                0x88, 0x89, 0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5,
                0xA6, 0xA7, 0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3,
                0xC4, 0xC5, 0xC6, 0xC7, 0xC8, 0xC9, 0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA,
                0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8,
                0xF9, 0xFA
        };

        private static final int[] DC_LUM_CODE = new int[12];
        private static final int[] DC_LUM_LEN = new int[12];
        private static final int[] DC_CHR_CODE = new int[12];
        private static final int[] DC_CHR_LEN = new int[12];
        private static final int[] AC_LUM_CODE = new int[256];
        private static final int[] AC_LUM_LEN = new int[256];
        private static final int[] AC_CHR_CODE = new int[256];
        private static final int[] AC_CHR_LEN = new int[256];
        private static final int[] VAL_LUT = new int[4095];

        private static final double[] AAN_SCALE = {
                1.0, 1.3870398453221475, 1.3065629648763766, 1.1758756024193588,
                1.0, 0.7856949583871022, 0.5411961001461970, 0.2758993792829431
        };

        static {
            buildHuff(DC_LUM_BITS, DC_LUM_VALS, DC_LUM_CODE, DC_LUM_LEN);
            buildHuff(DC_CHR_BITS, DC_CHR_VALS, DC_CHR_CODE, DC_CHR_LEN);
            buildHuff(AC_LUM_BITS, AC_LUM_VALS, AC_LUM_CODE, AC_LUM_LEN);
            buildHuff(AC_CHR_BITS, AC_CHR_VALS, AC_CHR_CODE, AC_CHR_LEN);
            for (int v = -2047; v <= 2047; v++) {
                if (v == 0) {
                    continue;
                }
                int abs = v < 0 ? -v : v;
                int cat = 32 - Integer.numberOfLeadingZeros(abs);
                int bits = (v < 0 ? (v - 1) : v) & ((1 << cat) - 1);
                VAL_LUT[v + 2047] = (cat << 16) | bits;
            }
        }

        private static void buildHuff(int[] bits, int[] vals, int[] codes, int[] lens) {
            int code = 0;
            int p = 0;
            for (int l = 1; l <= 16; l++) {
                int n = bits[l - 1];
                for (int i = 0; i < n; i++) {
                    int sym = vals[p++];
                    codes[sym] = code++;
                    lens[sym] = l;
                }
                code <<= 1;
            }
        }

        private byte[] out = new byte[65536];
        private int outPos;
        private long bitBuf;
        private int bitCount;

        private float lastQ = -1.0f;
        private final int[] lumQ = new int[64];
        private final int[] chrQ = new int[64];
        private final float[] fdtblY = new float[64];
        private final float[] fdtblUV = new float[64];
        private final byte[] headerBuf = new byte[640];
        private int headerLen;
        private int headerWPos;
        private int headerHPos;

        private final float[] blockY0 = new float[64];
        private final float[] blockY1 = new float[64];
        private final float[] blockY2 = new float[64];
        private final float[] blockY3 = new float[64];
        private final float[] blockCb = new float[64];
        private final float[] blockCr = new float[64];

        private void updateQuantAndHeader(float quality) {
            if (quality == lastQ) {
                return;
            }
            lastQ = quality;
            int qPct = Math.max(1, Math.min(100, Math.round(quality * 100.0f)));
            int scale = (qPct < 50) ? (5000 / qPct) : (200 - qPct * 2);
            for (int i = 0; i < 64; i++) {
                lumQ[i] = Math.max(1, Math.min(255, (STD_LUM_QUANT[i] * scale + 50) / 100));
                chrQ[i] = Math.max(1, Math.min(255, (STD_CHR_QUANT[i] * scale + 50) / 100));
            }
            for (int zi = 0; zi < 64; zi++) {
                int idx = ZIGZAG[zi];
                double f = 8.0 * AAN_SCALE[idx >>> 3] * AAN_SCALE[idx & 7];
                fdtblY[zi] = (float) (1.0 / (lumQ[idx] * f));
                fdtblUV[zi] = (float) (1.0 / (chrQ[idx] * f));
            }

            // Pre-build static JFIF header template (only width & height are patched per frame)
            int p = 0;
            byte[] hb = headerBuf;
            hb[p++] = (byte) 0xFF; hb[p++] = (byte) 0xD8; // SOI
            hb[p++] = (byte) 0xFF; hb[p++] = (byte) 0xE0; hb[p++] = 0; hb[p++] = 16; // APP0 JFIF
            hb[p++] = 'J'; hb[p++] = 'F'; hb[p++] = 'I'; hb[p++] = 'F'; hb[p++] = 0;
            hb[p++] = 1; hb[p++] = 1; hb[p++] = 0; hb[p++] = 0; hb[p++] = 1; hb[p++] = 0; hb[p++] = 1; hb[p++] = 0; hb[p++] = 0;
            // DQT (Luminance table 0 + Chrominance table 1)
            hb[p++] = (byte) 0xFF; hb[p++] = (byte) 0xDB; hb[p++] = 0; hb[p++] = (byte) 132;
            hb[p++] = 0;
            for (int i = 0; i < 64; i++) hb[p++] = (byte) lumQ[ZIGZAG[i]];
            hb[p++] = 1;
            for (int i = 0; i < 64; i++) hb[p++] = (byte) chrQ[ZIGZAG[i]];
            // SOF0 (Baseline DCT, 4:2:0)
            hb[p++] = (byte) 0xFF; hb[p++] = (byte) 0xC0; hb[p++] = 0; hb[p++] = 17;
            hb[p++] = 8;
            headerHPos = p; p += 2;
            headerWPos = p; p += 2;
            hb[p++] = 3;
            hb[p++] = 1; hb[p++] = 0x22; hb[p++] = 0;
            hb[p++] = 2; hb[p++] = 0x11; hb[p++] = 1;
            hb[p++] = 3; hb[p++] = 0x11; hb[p++] = 1;
            // DHT
            p = writeDhtBuf(hb, p, 0x00, DC_LUM_BITS, DC_LUM_VALS);
            p = writeDhtBuf(hb, p, 0x10, AC_LUM_BITS, AC_LUM_VALS);
            p = writeDhtBuf(hb, p, 0x01, DC_CHR_BITS, DC_CHR_VALS);
            p = writeDhtBuf(hb, p, 0x11, AC_CHR_BITS, AC_CHR_VALS);
            // SOS
            hb[p++] = (byte) 0xFF; hb[p++] = (byte) 0xDA; hb[p++] = 0; hb[p++] = 12;
            hb[p++] = 3;
            hb[p++] = 1; hb[p++] = 0x00;
            hb[p++] = 2; hb[p++] = 0x11;
            hb[p++] = 3; hb[p++] = 0x11;
            hb[p++] = 0; hb[p++] = 63; hb[p++] = 0;
            headerLen = p;
        }

        private static int writeDhtBuf(byte[] hb, int p, int tcTh, int[] bits, int[] vals) {
            int len = 2 + 1 + 16 + vals.length;
            hb[p++] = (byte) 0xFF; hb[p++] = (byte) 0xC4;
            hb[p++] = (byte) (len >>> 8); hb[p++] = (byte) len;
            hb[p++] = (byte) tcTh;
            for (int i = 0; i < 16; i++) hb[p++] = (byte) bits[i];
            for (int v : vals) hb[p++] = (byte) v;
            return p;
        }

        private void ensure(int extra) {
            if (outPos + extra > out.length) {
                int cap = out.length;
                while (cap < outPos + extra) {
                    cap <<= 1;
                }
                out = Arrays.copyOf(out, cap);
            }
        }

        /** Separable 2D 8x8 AAN Forward DCT kept compact for HotSpot C2 auto-vectorization. */
        private static void fdct8x8(float[] d) {
            for (int off = 0; off < 64; off += 8) {
                float d0 = d[off], d7 = d[off + 7];
                float d1 = d[off + 1], d6 = d[off + 6];
                float d2 = d[off + 2], d5 = d[off + 5];
                float d3 = d[off + 3], d4 = d[off + 4];
                float tmp0 = d0 + d7, tmp7 = d0 - d7;
                float tmp1 = d1 + d6, tmp6 = d1 - d6;
                float tmp2 = d2 + d5, tmp5 = d2 - d5;
                float tmp3 = d3 + d4, tmp4 = d3 - d4;

                float tmp10 = tmp0 + tmp3, tmp13 = tmp0 - tmp3;
                float tmp11 = tmp1 + tmp2, tmp12 = tmp1 - tmp2;

                d[off] = tmp10 + tmp11;
                d[off + 4] = tmp10 - tmp11;

                float z1 = (tmp12 + tmp13) * 0.707106781f;
                d[off + 2] = tmp13 + z1;
                d[off + 6] = tmp13 - z1;

                tmp10 = tmp4 + tmp5;
                tmp11 = tmp5 + tmp6;
                tmp12 = tmp6 + tmp7;

                float z5 = (tmp10 - tmp12) * 0.382683433f;
                float z2 = 0.541196100f * tmp10 + z5;
                float z4 = 1.306562965f * tmp12 + z5;
                float z3 = tmp11 * 0.707106781f;

                float z11 = tmp7 + z3;
                float z13 = tmp7 - z3;

                d[off + 5] = z13 + z2;
                d[off + 3] = z13 - z2;
                d[off + 1] = z11 + z4;
                d[off + 7] = z11 - z4;
            }
            for (int col = 0; col < 8; col++) {
                float d0 = d[col], d7 = d[col + 56];
                float d1 = d[col + 8], d6 = d[col + 48];
                float d2 = d[col + 16], d5 = d[col + 40];
                float d3 = d[col + 24], d4 = d[col + 32];
                float tmp0 = d0 + d7, tmp7 = d0 - d7;
                float tmp1 = d1 + d6, tmp6 = d1 - d6;
                float tmp2 = d2 + d5, tmp5 = d2 - d5;
                float tmp3 = d3 + d4, tmp4 = d3 - d4;

                float tmp10 = tmp0 + tmp3, tmp13 = tmp0 - tmp3;
                float tmp11 = tmp1 + tmp2, tmp12 = tmp1 - tmp2;

                d[col] = tmp10 + tmp11;
                d[col + 32] = tmp10 - tmp11;

                float z1 = (tmp12 + tmp13) * 0.707106781f;
                d[col + 16] = tmp13 + z1;
                d[col + 48] = tmp13 - z1;

                tmp10 = tmp4 + tmp5;
                tmp11 = tmp5 + tmp6;
                tmp12 = tmp6 + tmp7;

                float z5 = (tmp10 - tmp12) * 0.382683433f;
                float z2 = 0.541196100f * tmp10 + z5;
                float z4 = 1.306562965f * tmp12 + z5;
                float z3 = tmp11 * 0.707106781f;

                float z11 = tmp7 + z3;
                float z13 = tmp7 - z3;

                d[col + 40] = z13 + z2;
                d[col + 24] = z13 - z2;
                d[col + 8] = z11 + z4;
                d[col + 56] = z11 - z4;
            }
        }

        private static int flush32(byte[] ob, int op, int w32) {
            int inv = ~w32;
            if (((inv - 0x01010101) & ~inv & 0x80808080) == 0) {
                ob[op] = (byte) (w32 >>> 24);
                ob[op + 1] = (byte) (w32 >>> 16);
                ob[op + 2] = (byte) (w32 >>> 8);
                ob[op + 3] = (byte) w32;
                return op + 4;
            }
            for (int s = 24; s >= 0; s -= 8) {
                int b = (w32 >>> s) & 0xFF;
                ob[op++] = (byte) b;
                if (b == 0xFF) {
                    ob[op++] = 0;
                }
            }
            return op;
        }

        private int processBlock(
                float[] d, float[] fdtblZz, int prevDc,
                int[] dcCode, int[] dcLen, int[] acCode, int[] acLen
        ) {
            fdct8x8(d);

            byte[] ob = this.out;
            int op = this.outPos;
            long bb = this.bitBuf;
            int bc = this.bitCount;

            // DC coefficient (branchless round-to-nearest + clamp to [-1023, 1023] for Annex K bounds)
            int dc = (int) (d[0] * fdtblZz[0] + 2048.5f) - 2048;
            if (dc > 1023) dc = 1023; else if (dc < -1023) dc = -1023;
            int diff = dc - prevDc;
            if (diff == 0) {
                int len = dcLen[0];
                bb = (bb << len) | dcCode[0];
                bc += len;
            } else {
                int packed = VAL_LUT[diff + 2047];
                int cat = packed >>> 16;
                int hLen = dcLen[cat];
                bb = (bb << (hLen + cat)) | ((long) dcCode[cat] << cat) | (packed & 0xFFFF);
                bc += hLen + cat;
            }
            if (bc >= 32) {
                op = flush32(ob, op, (int) (bb >>> (bc - 32)));
                bc -= 32;
            }

            // Fused AC quantize + zigzag + Huffman emission
            int run = 0;
            int zrlCode = acCode[0xF0];
            int zrlLen = acLen[0xF0];
            for (int i = 1; i < 64; i++) {
                int q = (int) (d[ZIGZAG[i]] * fdtblZz[i] + 2048.5f) - 2048;
                if (q == 0) {
                    run++;
                    continue;
                }
                if (q > 1023) q = 1023; else if (q < -1023) q = -1023;
                while (run >= 16) {
                    bb = (bb << zrlLen) | zrlCode;
                    bc += zrlLen;
                    if (bc >= 32) {
                        op = flush32(ob, op, (int) (bb >>> (bc - 32)));
                        bc -= 32;
                    }
                    run -= 16;
                }
                int packed = VAL_LUT[q + 2047];
                int cat = packed >>> 16;
                int sym = (run << 4) | cat;
                int hLen = acLen[sym];
                bb = (bb << (hLen + cat)) | ((long) acCode[sym] << cat) | (packed & 0xFFFF);
                bc += hLen + cat;
                run = 0;
                if (bc >= 32) {
                    op = flush32(ob, op, (int) (bb >>> (bc - 32)));
                    bc -= 32;
                }
            }
            if (run > 0) {
                int eobLen = acLen[0];
                bb = (bb << eobLen) | acCode[0];
                bc += eobLen;
                if (bc >= 32) {
                    op = flush32(ob, op, (int) (bb >>> (bc - 32)));
                    bc -= 32;
                }
            }

            this.outPos = op;
            this.bitBuf = bb;
            this.bitCount = bc;
            return dc;
        }

        byte[] encode(int[] rgb, int w, int h, float quality) {
            updateQuantAndHeader(quality);
            headerBuf[headerHPos] = (byte) (h >>> 8);
            headerBuf[headerHPos + 1] = (byte) h;
            headerBuf[headerWPos] = (byte) (w >>> 8);
            headerBuf[headerWPos + 1] = (byte) w;

            outPos = 0;
            ensure(headerLen + 2048);
            System.arraycopy(headerBuf, 0, out, 0, headerLen);
            outPos = headerLen;
            bitBuf = 0L;
            bitCount = 0;

            int dcY = 0;
            int dcCb = 0;
            int dcCr = 0;
            int maxX = w - 1;
            int maxY = h - 1;
            float[] y0 = blockY0;
            float[] y1 = blockY1;
            float[] y2 = blockY2;
            float[] y3 = blockY3;
            float[] cb = blockCb;
            float[] cr = blockCr;

            for (int my = 0; my < h; my += 16) {
                boolean fullY = (my + 15 <= maxY);
                for (int mx = 0; mx < w; mx += 16) {
                    ensure(3072);
                    if (fullY && mx + 15 <= maxX) {
                        for (int by = 0; by < 8; by++) {
                            int row0 = (my + (by << 1)) * w + mx;
                            int row1 = row0 + w;
                            int subRow = (by & 3) << 4;
                            float[] yL = (by < 4) ? y0 : y2;
                            float[] yR = (by < 4) ? y1 : y3;
                            int cRow = by << 3;
                            for (int bx = 0; bx < 4; bx++) {
                                int off = bx << 1;
                                int p00 = rgb[row0 + off];
                                int p01 = rgb[row0 + off + 1];
                                int p10 = rgb[row1 + off];
                                int p11 = rgb[row1 + off + 1];
                                int r00 = (p00 >>> 16) & 0xFF, g00 = (p00 >>> 8) & 0xFF, b00 = p00 & 0xFF;
                                int r01 = (p01 >>> 16) & 0xFF, g01 = (p01 >>> 8) & 0xFF, b01 = p01 & 0xFF;
                                int r10 = (p10 >>> 16) & 0xFF, g10 = (p10 >>> 8) & 0xFF, b10 = p10 & 0xFF;
                                int r11 = (p11 >>> 16) & 0xFF, g11 = (p11 >>> 8) & 0xFF, b11 = p11 & 0xFF;
                                int yo = subRow + off;
                                yL[yo] = (19595 * r00 + 38470 * g00 + 7471 * b00 - 8355840) >> 16;
                                yL[yo + 1] = (19595 * r01 + 38470 * g01 + 7471 * b01 - 8355840) >> 16;
                                yL[yo + 8] = (19595 * r10 + 38470 * g10 + 7471 * b10 - 8355840) >> 16;
                                yL[yo + 9] = (19595 * r11 + 38470 * g11 + 7471 * b11 - 8355840) >> 16;
                                int sR = r00 + r01 + r10 + r11;
                                int sG = g00 + g01 + g10 + g11;
                                int sB = b00 + b01 + b10 + b11;
                                cb[cRow + bx] = (-2765 * sR - 5427 * sG + 8192 * sB + 32768) >> 16;
                                cr[cRow + bx] = (8192 * sR - 6860 * sG - 1332 * sB + 32768) >> 16;
                            }
                            for (int bx = 0; bx < 4; bx++) {
                                int off = 8 + (bx << 1);
                                int p00 = rgb[row0 + off];
                                int p01 = rgb[row0 + off + 1];
                                int p10 = rgb[row1 + off];
                                int p11 = rgb[row1 + off + 1];
                                int r00 = (p00 >>> 16) & 0xFF, g00 = (p00 >>> 8) & 0xFF, b00 = p00 & 0xFF;
                                int r01 = (p01 >>> 16) & 0xFF, g01 = (p01 >>> 8) & 0xFF, b01 = p01 & 0xFF;
                                int r10 = (p10 >>> 16) & 0xFF, g10 = (p10 >>> 8) & 0xFF, b10 = p10 & 0xFF;
                                int r11 = (p11 >>> 16) & 0xFF, g11 = (p11 >>> 8) & 0xFF, b11 = p11 & 0xFF;
                                int yo = subRow + (bx << 1);
                                yR[yo] = (19595 * r00 + 38470 * g00 + 7471 * b00 - 8355840) >> 16;
                                yR[yo + 1] = (19595 * r01 + 38470 * g01 + 7471 * b01 - 8355840) >> 16;
                                yR[yo + 8] = (19595 * r10 + 38470 * g10 + 7471 * b10 - 8355840) >> 16;
                                yR[yo + 9] = (19595 * r11 + 38470 * g11 + 7471 * b11 - 8355840) >> 16;
                                int sR = r00 + r01 + r10 + r11;
                                int sG = g00 + g01 + g10 + g11;
                                int sB = b00 + b01 + b10 + b11;
                                cb[cRow + 4 + bx] = (-2765 * sR - 5427 * sG + 8192 * sB + 32768) >> 16;
                                cr[cRow + 4 + bx] = (8192 * sR - 6860 * sG - 1332 * sB + 32768) >> 16;
                            }
                        }
                    } else {
                        for (int by = 0; by < 8; by++) {
                            int yA = Math.min(maxY, my + (by << 1));
                            int yB = Math.min(maxY, yA + 1);
                            int row0 = yA * w;
                            int row1 = yB * w;
                            int subRow = (by & 3) << 4;
                            float[] yL = (by < 4) ? y0 : y2;
                            float[] yR = (by < 4) ? y1 : y3;
                            int cRow = by << 3;
                            for (int bx = 0; bx < 8; bx++) {
                                int xA = Math.min(maxX, mx + (bx << 1));
                                int xB = Math.min(maxX, xA + 1);
                                int p00 = rgb[row0 + xA];
                                int p01 = rgb[row0 + xB];
                                int p10 = rgb[row1 + xA];
                                int p11 = rgb[row1 + xB];
                                int r00 = (p00 >>> 16) & 0xFF, g00 = (p00 >>> 8) & 0xFF, b00 = p00 & 0xFF;
                                int r01 = (p01 >>> 16) & 0xFF, g01 = (p01 >>> 8) & 0xFF, b01 = p01 & 0xFF;
                                int r10 = (p10 >>> 16) & 0xFF, g10 = (p10 >>> 8) & 0xFF, b10 = p10 & 0xFF;
                                int r11 = (p11 >>> 16) & 0xFF, g11 = (p11 >>> 8) & 0xFF, b11 = p11 & 0xFF;
                                float[] yb = (bx < 4) ? yL : yR;
                                int yo = subRow + ((bx & 3) << 1);
                                yb[yo] = (19595 * r00 + 38470 * g00 + 7471 * b00 - 8355840) >> 16;
                                yb[yo + 1] = (19595 * r01 + 38470 * g01 + 7471 * b01 - 8355840) >> 16;
                                yb[yo + 8] = (19595 * r10 + 38470 * g10 + 7471 * b10 - 8355840) >> 16;
                                yb[yo + 9] = (19595 * r11 + 38470 * g11 + 7471 * b11 - 8355840) >> 16;
                                int sR = r00 + r01 + r10 + r11;
                                int sG = g00 + g01 + g10 + g11;
                                int sB = b00 + b01 + b10 + b11;
                                cb[cRow + bx] = (-2765 * sR - 5427 * sG + 8192 * sB + 32768) >> 16;
                                cr[cRow + bx] = (8192 * sR - 6860 * sG - 1332 * sB + 32768) >> 16;
                            }
                        }
                    }

                    dcY = processBlock(y0, fdtblY, dcY, DC_LUM_CODE, DC_LUM_LEN, AC_LUM_CODE, AC_LUM_LEN);
                    dcY = processBlock(y1, fdtblY, dcY, DC_LUM_CODE, DC_LUM_LEN, AC_LUM_CODE, AC_LUM_LEN);
                    dcY = processBlock(y2, fdtblY, dcY, DC_LUM_CODE, DC_LUM_LEN, AC_LUM_CODE, AC_LUM_LEN);
                    dcY = processBlock(y3, fdtblY, dcY, DC_LUM_CODE, DC_LUM_LEN, AC_LUM_CODE, AC_LUM_LEN);
                    dcCb = processBlock(cb, fdtblUV, dcCb, DC_CHR_CODE, DC_CHR_LEN, AC_CHR_CODE, AC_CHR_LEN);
                    dcCr = processBlock(cr, fdtblUV, dcCr, DC_CHR_CODE, DC_CHR_LEN, AC_CHR_CODE, AC_CHR_LEN);
                }
            }

            ensure(32);
            while (bitCount >= 8) {
                bitCount -= 8;
                int b = (int) (bitBuf >>> bitCount) & 0xFF;
                out[outPos++] = (byte) b;
                if (b == 0xFF) {
                    out[outPos++] = 0;
                }
            }
            if (bitCount > 0) {
                int pad = 8 - bitCount;
                int b = (int) ((bitBuf << pad) | ((1L << pad) - 1)) & 0xFF;
                out[outPos++] = (byte) b;
                if (b == 0xFF) {
                    out[outPos++] = 0;
                }
                bitCount = 0;
            }
            out[outPos++] = (byte) 0xFF;
            out[outPos++] = (byte) 0xD9; // EOI
            return Arrays.copyOf(out, outPos);
        }
    }

    // =========================================================================
    // Primitive Math Helpers
    // =========================================================================

    private static int fastFloor(double v) {
        int i = (int) v;
        return v < i ? i - 1 : i;
    }

    private static float clamp01(float v) {
        return v < 0.0f ? 0.0f : (Math.min(1.0f, v));
    }

    private static float clampPitch(float pitch) {
        if (!Float.isFinite(pitch)) {
            return 0.0f;
        }
        return Math.max(-89.5f, Math.min(89.5f, pitch));
    }

    private static float normalizeYaw(float yaw) {
        if (!Float.isFinite(yaw)) {
            return 0.0f;
        }
        float wrapped = yaw % 360.0f;
        if (wrapped >= 180.0f) {
            wrapped -= 360.0f;
        } else if (wrapped < -180.0f) {
            wrapped += 360.0f;
        }
        return wrapped;
    }

    private static float lerp(float a, float b, float t) {
        return a + (b - a) * t;
    }

    private static int clampByte(int v) {
        return v < 0 ? 0 : (Math.min(255, v));
    }

    private static int packRgbFloat(float r, float g, float b) {
        return (clampByte(Math.round(clamp01(r) * 255.0f)) << 16)
                | (clampByte(Math.round(clamp01(g) * 255.0f)) << 8)
                | clampByte(Math.round(clamp01(b) * 255.0f));
    }

    private static int elapsedMillis(long startNanos) {
        return (int) Math.max(0L, (System.nanoTime() - startNanos) / 1_000_000L);
    }
}
