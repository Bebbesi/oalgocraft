package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.client.AzyOffscreenGpuPovRenderer.CapturedPovImage;
import com.oalgocraft.mind.companion.client.ClientBlockAppearanceCache.FaceTextureSample;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.awt.image.BufferedImage;
import java.awt.image.DataBufferInt;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.IntStream;
import javax.imageio.IIOImage;
import javax.imageio.ImageIO;
import javax.imageio.ImageWriteParam;
import javax.imageio.ImageWriter;
import javax.imageio.stream.MemoryCacheImageOutputStream;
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
 * calls {@code mc.setCameraEntity(...)}. Instead, snapshots local {@link LevelChunkSection} and
 * {@link DataLayer} light arrays once, then parallelizes perspective 3D Amanatides-Woo DDA
 * scanlines in pure CPU memory:
 * <ul>
 *   <li>Samples real MC 26.4 block &amp; fluid textures via {@link ClientBlockAppearanceCache} at
 *       exact hit-face UV coordinates {@code (u, v)} with real modded biome tints
 *       ({@code BlockColors.getTintSource(...).colorInWorld(...)}, {@code FluidTintSource}).</li>
 *   <li>Handles translucent glass, stained glass, glass panes, and water via front-to-back Porter-Duff
 *       alpha compositing while continuing the ray so Azy sees colorful trees and sky straight
 *       through glass windows and underwater terrain beneath lakes.</li>
 *   <li>Handles cutout blocks (leaves, flowers, grass, fences, torches) by marching past transparent
 *       texels, using 3D diagonal cross-planes for vegetation/torches and cached local
 *       {@link VoxelShape} AABBs for slabs, stairs, panes, fences, chests, and modded shapes.</li>
 *   <li>Computes sky, horizon, sun, moon, sunrise/sunset glow, stars, 3D clouds, weather darkening,
 *       and distance fog from real MC 26.4 {@link EnvironmentAttributes} + {@link CardinalLighting}
 *       + {@link LightLayer#BLOCK}/{@link LightLayer#SKY} + emissive glow.</li>
 *   <li>Renders visible entities from {@link ClientLevel#entitiesForRendering()} (excluding the
 *       companion herself via {@link CompanionPovRenderGuard}) as depth-tested 3D articulated
 *       shaded figures with crisp floating nametags for players and named entities.</li>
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
    private static final int MAX_SHAPE_CACHE_ENTRIES = 4096;
    private static final float MIN_TRANSMITTANCE = 0.04f;
    private static final double ENTITY_LABEL_MAX_DIST = 26.0;

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.pov.raymarch");

    /** Sentinel indicating a block occupies the full [0..1]^3 cube. */
    private static final float[] FULL_CUBE_BOXES = new float[]{0f, 0f, 0f, 1f, 1f, 1f};
    /** Sentinel indicating a block has an empty collision/outline shape (pass-through). */
    private static final float[] EMPTY_BOXES = new float[0];
    /** Bounded thread-safe cache mapping non-solid BlockStates to local AABB tuples (6 floats per box). */
    private static final ConcurrentHashMap<BlockState, float[]> SHAPE_BOX_CACHE = new ConcurrentHashMap<>(512);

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

        float[] basis = computeCameraBasis(yaw, pitch);
        double fwdX = basis[0], fwdY = basis[1], fwdZ = basis[2];
        double rightX = basis[3], rightY = basis[4], rightZ = basis[5];
        double upX = basis[6], upY = basis[7], upZ = basis[8];

        double tanHalfH = Math.tan(Math.toRadians(DEFAULT_FOV_DEG * 0.5));
        double tanHalfV = tanHalfH * ((double) h / (double) w);

        try (CompanionPovRenderGuard.Scope ignored = CompanionPovRenderGuard.suppressEntity(companionUuid)) {
            // Phase 1: Fast read-only snapshot on calling thread (~0.5ms, zero GPU state touched)
            LocalWorldGrid grid = LocalWorldGrid.capture(level, eyePos, MAX_VIEW_DISTANCE);
            EnvironmentSnapshot env = EnvironmentSnapshot.capture(level, grid, eyePos);
            List<EntityVisual> entities = collectVisibleEntities(
                    level, grid, companion, companionUuid, eyePos,
                    fwdX, fwdY, fwdZ, MAX_VIEW_DISTANCE
            );

            ClientBlockAppearanceCache appearanceCache = ClientBlockAppearanceCache.get();
            ConcurrentHashMap<TintCacheKey, Integer> frameTintCache = new ConcurrentHashMap<>(128);

            int[] rgbPixels = new int[w * h];
            float[] opaqueDepth = new float[w * h];
            float[] frontTransDepth = new float[w * h];
            int[] frontTransArgb = new int[w * h];

            // Phase 2: Parallel scanline 3D DDA raymarching
            IntStream rowStream = IntStream.range(0, h);
            if (w * h >= PARALLEL_PIXEL_THRESHOLD) {
                rowStream = rowStream.parallel();
            }

            final double invW = 2.0 / w;
            final double invH = 2.0 / h;
            final double ox = eyePos.x;
            final double oy = eyePos.y;
            final double oz = eyePos.z;

            rowStream.forEach(py -> {
                double ndcY = 1.0 - (py + 0.5) * invH;
                double upScale = ndcY * tanHalfV;
                double baseDx = fwdX + upX * upScale;
                double baseDy = fwdY + upY * upScale;
                double baseDz = fwdZ + upZ * upScale;

                BlockPos.MutableBlockPos scratchPos = new BlockPos.MutableBlockPos();
                int rowOffset = py * w;

                for (int px = 0; px < w; px++) {
                    double ndcX = (px + 0.5) * invW - 1.0;
                    double rightScale = ndcX * tanHalfH;

                    double rx = baseDx + rightX * rightScale;
                    double ry = baseDy + rightY * rightScale;
                    double rz = baseDz + rightZ * rightScale;
                    double invLen = 1.0 / Math.sqrt(rx * rx + ry * ry + rz * rz);
                    rx *= invLen;
                    ry *= invLen;
                    rz *= invLen;

                    int pixelIdx = rowOffset + px;
                    traceRay(
                            level, grid, env, appearanceCache, frameTintCache, scratchPos,
                            ox, oy, oz, rx, ry, rz,
                            pixelIdx, rgbPixels, opaqueDepth, frontTransDepth, frontTransArgb
                    );
                }
            });

            // Phase 3: Depth-tested 3D articulated entity rendering + crisp nametags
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

            // Phase 4: Fast in-memory JPEG encode
            byte[] jpegBytes = encodeJpeg(rgbPixels, w, h, q);
            int captureMs = elapsedMillis(startNanos);
            return new CapturedPovImage(w, h, jpegBytes, ENGINE_ID, captureMs, yaw, pitch);
        } catch (Throwable t) {
            LOG.warn("Client textured POV render failed: {}", t.getMessage());
            int captureMs = elapsedMillis(startNanos);
            return new CapturedPovImage(w, h, new byte[0], ENGINE_ID, captureMs, yaw, pitch);
        }
    }

    /** Clears internal shape caches (safe to call on resource reload or logout). */
    public static void clearCaches() {
        SHAPE_BOX_CACHE.clear();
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
        double upX = rightY * fwdZ - rightZ * fwdY;
        double upY = rightZ * fwdX - rightX * fwdZ;
        double upZ = rightX * fwdY - rightY * fwdX;

        return new float[]{
                (float) fwdX, (float) fwdY, (float) fwdZ,
                (float) rightX, (float) rightY, (float) rightZ,
                (float) upX, (float) upY, (float) upZ
        };
    }

    /**
     * Fast in-memory JPEG encoder using bulk {@link DataBufferInt} copy and
     * {@link MemoryCacheImageOutputStream} (zero temporary files on disk).
     */
    public static byte[] encodeJpeg(int[] rgbPixels, int width, int height, float quality) {
        if (rgbPixels == null || width <= 0 || height <= 0 || rgbPixels.length < width * height) {
            return new byte[0];
        }
        BufferedImage img = new BufferedImage(width, height, BufferedImage.TYPE_INT_RGB);
        int[] dst = ((DataBufferInt) img.getRaster().getDataBuffer()).getData();
        System.arraycopy(rgbPixels, 0, dst, 0, width * height);

        ByteArrayOutputStream baos = new ByteArrayOutputStream(Math.max(8192, (width * height) / 6));
        Iterator<ImageWriter> writers = ImageIO.getImageWritersByFormatName("jpeg");
        if (!writers.hasNext()) {
            try {
                ImageIO.write(img, "jpg", baos);
                return baos.toByteArray();
            } catch (IOException e) {
                return new byte[0];
            }
        }

        ImageWriter writer = writers.next();
        try (MemoryCacheImageOutputStream mcios = new MemoryCacheImageOutputStream(baos)) {
            writer.setOutput(mcios);
            ImageWriteParam param = writer.getDefaultWriteParam();
            if (param.canWriteCompressed()) {
                param.setCompressionMode(ImageWriteParam.MODE_EXPLICIT);
                param.setCompressionQuality(clampQuality(quality));
            }
            writer.write(null, new IIOImage(img, null, null), param);
            mcios.flush();
            return baos.toByteArray();
        } catch (IOException e) {
            return new byte[0];
        } finally {
            writer.dispose();
        }
    }

    // =========================================================================
    // Core 3D Amanatides-Woo DDA Raymarcher
    // =========================================================================

    private static void traceRay(
            ClientLevel level,
            LocalWorldGrid grid,
            EnvironmentSnapshot env,
            ClientBlockAppearanceCache cache,
            ConcurrentHashMap<TintCacheKey, Integer> frameTintCache,
            BlockPos.MutableBlockPos scratchPos,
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

        float accumR = 0.0f;
        float accumG = 0.0f;
        float accumB = 0.0f;
        float transmittance = 1.0f;

        float recordedOpaqueDepth = (float) MAX_VIEW_DISTANCE;
        float recordedTransDepth = (float) MAX_VIEW_DISTANCE;
        int recordedTransArgb = 0;

        // Seed previous block/fluid from eye voxel so underwater/glass start doesn't draw an internal seam
        BlockState startState = grid.getBlockState(bx, by, bz);
        Block prevBlock = startState.getBlock();
        Fluid prevFluid = startState.getFluidState().isEmpty() ? Fluids.EMPTY : startState.getFluidState().getType();

        double tCurrent = 0.0;
        Direction enterFace = Direction.UP;

        // First check if eye is inside a partial non-full block (e.g. grass/flower) we should skip cleanly
        for (int step = 0; step < MAX_DDA_STEPS; step++) {
            // Advance to next voxel boundary
            double tNext;
            if (tMaxX < tMaxY) {
                if (tMaxX < tMaxZ) {
                    tNext = tMaxX;
                    bx += stepX;
                    tMaxX += tDeltaX;
                    enterFace = stepX > 0 ? Direction.WEST : Direction.EAST;
                } else {
                    tNext = tMaxZ;
                    bz += stepZ;
                    tMaxZ += tDeltaZ;
                    enterFace = stepZ > 0 ? Direction.NORTH : Direction.SOUTH;
                }
            } else {
                if (tMaxY < tMaxZ) {
                    tNext = tMaxY;
                    by += stepY;
                    tMaxY += tDeltaY;
                    enterFace = stepY > 0 ? Direction.DOWN : Direction.UP;
                } else {
                    tNext = tMaxZ;
                    bz += stepZ;
                    tMaxZ += tDeltaZ;
                    enterFace = stepZ > 0 ? Direction.NORTH : Direction.SOUTH;
                }
            }

            tCurrent = tNext;
            if (tCurrent >= MAX_VIEW_DISTANCE) {
                break;
            }

            // World Y bounds check: if ray is exiting top/bottom of world, straight to sky!
            if (by < grid.minY) {
                if (dy <= 0.0) {
                    break;
                }
                continue;
            }
            if (by > grid.maxY) {
                if (dy >= 0.0) {
                    break;
                }
                continue;
            }

            // Fast 16x16x16 empty-section skip! Cuts open-air/sky step count by 3x-5x.
            if (grid.isSectionEmpty(bx, by, bz)) {
                prevBlock = Blocks.AIR;
                prevFluid = Fluids.EMPTY;

                int secMinX = bx & ~15;
                int secMinY = by & ~15;
                int secMinZ = bz & ~15;

                double txExit = absDx < 1e-9 ? 1e30 : ((dx > 0.0 ? (secMinX + 16.0 - ox) : (ox - secMinX)) * tDeltaX);
                double tyExit = absDy < 1e-9 ? 1e30 : ((dy > 0.0 ? (secMinY + 16.0 - oy) : (oy - secMinY)) * tDeltaY);
                double tzExit = absDz < 1e-9 ? 1e30 : ((dz > 0.0 ? (secMinZ + 16.0 - oz) : (oz - secMinZ)) * tDeltaZ);

                double tSecExit = Math.min(txExit, Math.min(tyExit, tzExit));
                if (tSecExit >= MAX_VIEW_DISTANCE) {
                    break;
                }
                if (tSecExit > tCurrent + 1e-4) {
                    // Jump cleanly to the last voxel right before section exit so next loop iteration steps across it
                    double tJump = tSecExit - 1e-4;
                    double jx = ox + dx * tJump;
                    double jy = oy + dy * tJump;
                    double jz = oz + dz * tJump;
                    bx = fastFloor(jx);
                    by = fastFloor(jy);
                    bz = fastFloor(jz);
                    tMaxX = absDx < 1e-9 ? 1e30 : ((dx > 0.0 ? (bx + 1.0 - ox) : (ox - bx)) * tDeltaX);
                    tMaxY = absDy < 1e-9 ? 1e30 : ((dy > 0.0 ? (by + 1.0 - oy) : (oy - by)) * tDeltaY);
                    tMaxZ = absDz < 1e-9 ? 1e30 : ((dz > 0.0 ? (bz + 1.0 - oz) : (oz - bz)) * tDeltaZ);
                    tCurrent = tJump;
                }
                continue;
            }

            BlockState state = grid.getBlockState(bx, by, bz);
            if (state.isAir()) {
                prevBlock = Blocks.AIR;
                prevFluid = Fluids.EMPTY;
                continue;
            }

            FluidState fluidState = state.getFluidState();
            boolean hasFluid = !fluidState.isEmpty();
            if (!hasFluid && state.getRenderShape() == RenderShape.INVISIBLE) {
                prevBlock = state.getBlock();
                prevFluid = Fluids.EMPTY;
                continue;
            }

            double tExitVoxel = Math.min(tMaxX, Math.min(tMaxY, tMaxZ));

            // -----------------------------------------------------------------
            // Case 1: Pure Fluids (Water, Lava, modded fluids)
            // -----------------------------------------------------------------
            if (hasFluid && state.getRenderShape() == RenderShape.INVISIBLE) {
                Fluid fluidType = fluidState.getType();
                if (fluidType == prevFluid) {
                    // Already marching inside this fluid -> hide internal face, apply gentle underwater absorption
                    if (!fluidState.is(FluidTags.LAVA)) {
                        double segLen = Math.min(tExitVoxel, MAX_VIEW_DISTANCE) - tCurrent;
                        if (segLen > 0.0) {
                            float absorb = (float) Math.min(0.14, segLen * 0.025);
                            accumR += transmittance * absorb * env.waterFogR;
                            accumG += transmittance * absorb * env.waterFogG;
                            accumB += transmittance * absorb * env.waterFogB;
                            transmittance *= (1.0f - absorb);
                            if (transmittance < MIN_TRANSMITTANCE) {
                                recordedOpaqueDepth = (float) tCurrent;
                                break;
                            }
                        }
                    }
                    prevBlock = state.getBlock();
                    continue;
                }

                // Determine fluid top surface height
                BlockState aboveState = grid.getBlockState(bx, by + 1, bz);
                float fluidH = (!aboveState.getFluidState().isEmpty()
                        && aboveState.getFluidState().getType() == fluidType)
                        ? 1.0f
                        : Math.max(0.125f, Math.min(1.0f, fluidState.getOwnHeight()));

                double hitT = tCurrent;
                Direction fluidFace = enterFace;
                double hx = ox + dx * hitT;
                double hy = oy + dy * hitT;
                double hz = oz + dz * hitT;
                double ly = hy - by;

                boolean hitFluid = true;
                if (fluidH < 0.999f) {
                    if (enterFace == Direction.UP || ly > fluidH) {
                        // Test top water surface plane y = by + fluidH
                        if (dy < -1e-7) {
                            double tTop = (by + fluidH - oy) / dy;
                            if (tTop >= tCurrent - 1e-6 && tTop <= tExitVoxel + 1e-6) {
                                hitT = Math.max(tCurrent, tTop);
                                hx = ox + dx * hitT;
                                hy = by + fluidH;
                                hz = oz + dz * hitT;
                                fluidFace = Direction.UP;
                            } else {
                                hitFluid = false;
                            }
                        } else {
                            hitFluid = false;
                        }
                    }
                }

                if (!hitFluid) {
                    prevBlock = Blocks.AIR;
                    prevFluid = Fluids.EMPTY;
                    continue;
                }

                scratchPos.set(bx, by, bz);
                FaceTextureSample sample = cache.sampleBlockFace(level, scratchPos, state, fluidFace);
                float u = computeFaceU(fluidFace, hx - bx, hy - by, hz - bz);
                float v = computeFaceV(fluidFace, hx - bx, hy - by, hz - bz);
                int texel = sample.sampleArgb(u, v);

                int tintRgb = sample.isTinted()
                        ? resolveCachedTint(level, cache, frameTintCache, scratchPos, state, sample.tintIndex(), bx, by, bz)
                        : ClientBlockAppearanceCache.UNTINTED_RGB;

                int bl = Math.max(grid.getFaceBlockLight(bx, by, bz, fluidFace, false),
                        Math.max(state.getLightEmission(), sample.lightEmission()));
                int sl = grid.getFaceSkyLight(bx, by, bz, fluidFace, false);
                float shade = env.faceShade[fluidFace.ordinal()];
                if (bl >= 12) {
                    shade = Math.max(shade, 0.92f);
                }

                int shadedArgb = ClientBlockAppearanceCache.applyTintAndLight(texel, tintRgb, shade, bl, sl, env.skyDarkenNorm);
                shadedArgb = applyFogToArgb(shadedArgb, hitT, env);

                boolean isLava = fluidState.is(FluidTags.LAVA) || state.getLightEmission() >= 12;
                if (isLava) {
                    float sr = ((shadedArgb >>> 16) & 0xFF) * (1.0f / 255.0f);
                    float sg = ((shadedArgb >>> 8) & 0xFF) * (1.0f / 255.0f);
                    float sb = (shadedArgb & 0xFF) * (1.0f / 255.0f);
                    accumR += transmittance * sr;
                    accumG += transmittance * sg;
                    accumB += transmittance * sb;
                    transmittance = 0.0f;
                    recordedOpaqueDepth = (float) hitT;
                    break;
                }

                // Translucent water / modded fluid: Fresnel grazing boost + keep marching to underwater floor!
                float baseAlpha = ((texel >>> 24) & 0xFF) * (1.0f / 255.0f);
                if (baseAlpha < 0.35f || baseAlpha > 0.85f) {
                    baseAlpha = 0.52f;
                }
                float fresnel = (fluidFace == Direction.UP)
                        ? (float) (0.16 * (1.0 - Math.min(1.0, absDy)) * (1.0 - Math.min(1.0, absDy)))
                        : 0.04f;
                float alpha = Math.min(0.78f, baseAlpha + fresnel);

                float sr = ((shadedArgb >>> 16) & 0xFF) * (1.0f / 255.0f);
                float sg = ((shadedArgb >>> 8) & 0xFF) * (1.0f / 255.0f);
                float sb = (shadedArgb & 0xFF) * (1.0f / 255.0f);

                // Subtle sky specular shimmer on water top
                if (fluidFace == Direction.UP && env.hasSkyLight) {
                    float spec = fresnel * 0.55f;
                    sr = Math.min(1.0f, sr * (1.0f - spec) + env.skyR * spec);
                    sg = Math.min(1.0f, sg * (1.0f - spec) + env.skyG * spec);
                    sb = Math.min(1.0f, sb * (1.0f - spec) + env.skyB * spec);
                }

                if (recordedTransArgb == 0) {
                    recordedTransDepth = (float) hitT;
                    recordedTransArgb = (clampByte(Math.round(alpha * 255.0f)) << 24) | (shadedArgb & 0x00FFFFFF);
                }

                accumR += transmittance * alpha * sr;
                accumG += transmittance * alpha * sg;
                accumB += transmittance * alpha * sb;
                transmittance *= (1.0f - alpha);

                prevBlock = state.getBlock();
                prevFluid = fluidType;
                if (transmittance < MIN_TRANSMITTANCE) {
                    recordedOpaqueDepth = (float) hitT;
                    break;
                }
                continue;
            }

            // -----------------------------------------------------------------
            // Case 2: Full-Cube Solid Opaque Blocks (Fastest Path, ~85% of hits)
            // -----------------------------------------------------------------
            if (state.canOcclude() && state.isSolidRender()) {
                double hx = ox + dx * tCurrent;
                double hy = oy + dy * tCurrent;
                double hz = oz + dz * tCurrent;

                scratchPos.set(bx, by, bz);
                FaceTextureSample sample = cache.sampleBlockFace(level, scratchPos, state, enterFace);
                float u = computeFaceU(enterFace, hx - bx, hy - by, hz - bz);
                float v = computeFaceV(enterFace, hx - bx, hy - by, hz - bz);
                int texel = sample.sampleArgb(u, v);

                int tintRgb = sample.isTinted()
                        ? resolveCachedTint(level, cache, frameTintCache, scratchPos, state, sample.tintIndex(), bx, by, bz)
                        : ClientBlockAppearanceCache.UNTINTED_RGB;

                int emission = Math.max(state.getLightEmission(), sample.lightEmission());
                int bl = Math.max(grid.getFaceBlockLight(bx, by, bz, enterFace, true), emission);
                int sl = grid.getFaceSkyLight(bx, by, bz, enterFace, true);
                float shade = env.faceShade[enterFace.ordinal()];
                if (emission >= 8) {
                    shade = Math.max(shade, 0.90f);
                }

                int shadedArgb = ClientBlockAppearanceCache.applyTintAndLight(texel, tintRgb, shade, bl, sl, env.skyDarkenNorm);
                shadedArgb = applyFogToArgb(shadedArgb, tCurrent, env);

                float sr = ((shadedArgb >>> 16) & 0xFF) * (1.0f / 255.0f);
                float sg = ((shadedArgb >>> 8) & 0xFF) * (1.0f / 255.0f);
                float sb = (shadedArgb & 0xFF) * (1.0f / 255.0f);
                accumR += transmittance * sr;
                accumG += transmittance * sg;
                accumB += transmittance * sb;
                transmittance = 0.0f;
                recordedOpaqueDepth = (float) tCurrent;
                break;
            }

            // -----------------------------------------------------------------
            // Case 3: Cross-Plane Plants & Torches (Flowers, Grass, Saplings, Torches)
            // -----------------------------------------------------------------
            Block block = state.getBlock();
            if (block instanceof VegetationBlock || block instanceof BaseTorchBlock) {
                boolean isTorch = block instanceof BaseTorchBlock;
                double crossHitT = -1.0;

                scratchPos.set(bx, by, bz);
                FaceTextureSample sample = cache.sampleBlockFace(level, scratchPos, state, Direction.NORTH);

                // Intersect the two diagonal vertical planes inside the voxel: (x-bx)==(z-bz) and (x-bx)+(z-bz)==1
                double tP1 = intersectCrossPlane1(ox - bx, oy - by, oz - bz, dx, dy, dz, tCurrent, tExitVoxel, isTorch);
                double tP2 = intersectCrossPlane2(ox - bx, oy - by, oz - bz, dx, dy, dz, tCurrent, tExitVoxel, isTorch);

                // Test closer diagonal plane first, then farther plane if closer hit was transparent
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
                        cu = (float) ((cu - 0.35) / 0.30);
                        if (cu < 0.0f || cu > 1.0f) {
                            continue;
                        }
                    }
                    float cv = (float) (1.0 - ly);
                    int tex = sample.sampleArgb(cu, cv);
                    int alpha = (tex >>> 24) & 0xFF;
                    if (alpha >= 128) {
                        crossHitT = candT;
                        hitTexel = tex;
                        break;
                    }
                }

                if (crossHitT > 0.0) {
                    int tintRgb = sample.isTinted()
                            ? resolveCachedTint(level, cache, frameTintCache, scratchPos, state, sample.tintIndex(), bx, by, bz)
                            : ClientBlockAppearanceCache.UNTINTED_RGB;
                    int emission = Math.max(state.getLightEmission(), sample.lightEmission());
                    int bl = Math.max(grid.getBlockLight(bx, by, bz), emission);
                    int sl = grid.getSkyLight(bx, by, bz);
                    float shade = (emission >= 8) ? 1.0f : 0.88f;

                    int shadedArgb = ClientBlockAppearanceCache.applyTintAndLight(hitTexel, tintRgb, shade, bl, sl, env.skyDarkenNorm);
                    shadedArgb = applyFogToArgb(shadedArgb, crossHitT, env);

                    float sr = ((shadedArgb >>> 16) & 0xFF) * (1.0f / 255.0f);
                    float sg = ((shadedArgb >>> 8) & 0xFF) * (1.0f / 255.0f);
                    float sb = (shadedArgb & 0xFF) * (1.0f / 255.0f);
                    accumR += transmittance * sr;
                    accumG += transmittance * sg;
                    accumB += transmittance * sb;
                    transmittance = 0.0f;
                    recordedOpaqueDepth = (float) crossHitT;
                    break;
                }

                prevBlock = block;
                prevFluid = hasFluid ? fluidState.getType() : Fluids.EMPTY;
                continue;
            }

            // -----------------------------------------------------------------
            // Case 4 & 5: Non-Solid Full Cubes (Leaves, Glass, Stained Glass, Ice)
            //             AND Partial-Shape Blocks (Glass Panes, Slabs, Stairs, Fences, Chests, Terminals)
            // -----------------------------------------------------------------
            float[] boxes = resolveLocalBoxes(state);
            if (boxes.length == 0) {
                prevBlock = block;
                prevFluid = hasFluid ? fluidState.getType() : Fluids.EMPTY;
                continue;
            }

            boolean isFullCube = (boxes == FULL_CUBE_BOXES);

            // Adjacent same-glass / same-pane internal face culling!
            boolean isGlassLike = (block instanceof HalfTransparentBlock) || (block instanceof IronBarsBlock);
            if (isGlassLike && block == prevBlock) {
                prevFluid = hasFluid ? fluidState.getType() : Fluids.EMPTY;
                continue;
            }

            double hitT;
            Direction hitFace;
            if (isFullCube) {
                hitT = tCurrent;
                hitFace = enterFace;
            } else {
                // Ray-vs-AABB slab intersection against local shape boxes in [0..1]^3
                BoxHit boxHit = intersectLocalBoxes(
                        boxes, ox - bx, oy - by, oz - bz, dx, dy, dz, tCurrent, tExitVoxel
                );
                if (boxHit == null) {
                    // Ray passed right around the fence/slab/pane/stair/chest!
                    prevBlock = Blocks.AIR;
                    prevFluid = hasFluid ? fluidState.getType() : Fluids.EMPTY;
                    continue;
                }
                hitT = boxHit.t;
                hitFace = boxHit.face;
            }

            double hx = ox + dx * hitT;
            double hy = oy + dy * hitT;
            double hz = oz + dz * hitT;

            scratchPos.set(bx, by, bz);
            FaceTextureSample sample = cache.sampleBlockFace(level, scratchPos, state, hitFace);
            float u = computeFaceU(hitFace, hx - bx, hy - by, hz - bz);
            float v = computeFaceV(hitFace, hx - bx, hy - by, hz - bz);
            int texel = sample.sampleArgb(u, v);
            int texAlpha = (texel >>> 24) & 0xFF;

            // Cutout transparency (clear glass center, leaf gaps, iron bars, trapdoors, doors)
            if (sample.cutout() && texAlpha < 128) {
                // Whisper-light reflective glint on clear glass windows while preserving crystal-clear view outside
                if (block instanceof TransparentBlock || block instanceof IronBarsBlock) {
                    float glint = 0.04f;
                    accumR += transmittance * glint * (0.88f + 0.12f * env.skyR);
                    accumG += transmittance * glint * (0.93f + 0.07f * env.skyG);
                    accumB += transmittance * glint * (0.98f + 0.02f * env.skyB);
                    transmittance *= (1.0f - glint);
                }
                prevBlock = block;
                prevFluid = hasFluid ? fluidState.getType() : Fluids.EMPTY;
                continue;
            }

            int tintRgb = sample.isTinted()
                    ? resolveCachedTint(level, cache, frameTintCache, scratchPos, state, sample.tintIndex(), bx, by, bz)
                    : ClientBlockAppearanceCache.UNTINTED_RGB;

            int emission = Math.max(state.getLightEmission(), sample.lightEmission());
            int bl = Math.max(grid.getFaceBlockLight(bx, by, bz, hitFace, false), emission);
            int sl = grid.getFaceSkyLight(bx, by, bz, hitFace, false);
            float shade = env.faceShade[hitFace.ordinal()];
            if (emission >= 8) {
                shade = Math.max(shade, 0.90f);
            }

            int shadedArgb = ClientBlockAppearanceCache.applyTintAndLight(texel, tintRgb, shade, bl, sl, env.skyDarkenNorm);
            shadedArgb = applyFogToArgb(shadedArgb, hitT, env);

            float sr = ((shadedArgb >>> 16) & 0xFF) * (1.0f / 255.0f);
            float sg = ((shadedArgb >>> 8) & 0xFF) * (1.0f / 255.0f);
            float sb = (shadedArgb & 0xFF) * (1.0f / 255.0f);

            // Translucent blending (stained glass, tinted glass, ice, slime, honey) -> keep marching behind window!
            if (sample.translucent() && texAlpha < 245) {
                float alpha = texAlpha * (1.0f / 255.0f);
                if (alpha > 0.02f) {
                    if (recordedTransArgb == 0) {
                        recordedTransDepth = (float) hitT;
                        recordedTransArgb = (texAlpha << 24) | (shadedArgb & 0x00FFFFFF);
                    }
                    accumR += transmittance * alpha * sr;
                    accumG += transmittance * alpha * sg;
                    accumB += transmittance * alpha * sb;
                    transmittance *= (1.0f - alpha);
                }
                prevBlock = block;
                prevFluid = hasFluid ? fluidState.getType() : Fluids.EMPTY;
                if (transmittance < MIN_TRANSMITTANCE) {
                    recordedOpaqueDepth = (float) hitT;
                    break;
                }
                continue;
            }

            // Opaque hit (leaves opaque texel, glass border frame, slabs, stairs, chests, terminals)
            accumR += transmittance * sr;
            accumG += transmittance * sg;
            accumB += transmittance * sb;
            transmittance = 0.0f;
            recordedOpaqueDepth = (float) hitT;
            break;
        }

        // Composite sky / dimension background for any remaining transmittance
        if (transmittance > 0.005f) {
            int skyRgb = sampleSkyRgb(env, ox, oy, oz, dx, dy, dz);
            float skyR = ((skyRgb >>> 16) & 0xFF) * (1.0f / 255.0f);
            float skyG = ((skyRgb >>> 8) & 0xFF) * (1.0f / 255.0f);
            float skyB = (skyRgb & 0xFF) * (1.0f / 255.0f);
            accumR += transmittance * skyR;
            accumG += transmittance * skyG;
            accumB += transmittance * skyB;
        }

        int outR = clampByte(Math.round(accumR * 255.0f));
        int outG = clampByte(Math.round(accumG * 255.0f));
        int outB = clampByte(Math.round(accumB * 255.0f));
        rgbPixels[pixelIdx] = (outR << 16) | (outG << 8) | outB;
        opaqueDepth[pixelIdx] = recordedOpaqueDepth;
        frontTransDepth[pixelIdx] = recordedTransDepth;
        frontTransArgb[pixelIdx] = recordedTransArgb;
    }

    // =========================================================================
    // Face UV Mapping & Geometry Intersectors
    // =========================================================================

    private static float computeFaceU(Direction face, double lx, double ly, double lz) {
        return switch (face) {
            case UP, DOWN, SOUTH -> clamp01((float) lx);
            case NORTH -> clamp01((float) (1.0 - lx));
            case WEST -> clamp01((float) lz);
            case EAST -> clamp01((float) (1.0 - lz));
        };
    }

    private static float computeFaceV(Direction face, double lx, double ly, double lz) {
        return switch (face) {
            case UP -> clamp01((float) lz);
            case DOWN -> clamp01((float) (1.0 - lz));
            case NORTH, SOUTH, WEST, EAST -> clamp01((float) (1.0 - ly));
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

    private record BoxHit(double t, Direction face) {
    }

    private static BoxHit intersectLocalBoxes(
            float[] boxes,
            double rox, double roy, double roz,
            double dx, double dy, double dz,
            double tMinBound, double tMaxBound
    ) {
        double bestT = Double.POSITIVE_INFINITY;
        Direction bestFace = null;

        double invDx = Math.abs(dx) < 1e-9 ? 1e30 : 1.0 / dx;
        double invDy = Math.abs(dy) < 1e-9 ? 1e30 : 1.0 / dy;
        double invDz = Math.abs(dz) < 1e-9 ? 1e30 : 1.0 / dz;

        for (int i = 0; i < boxes.length; i += 6) {
            double minX = boxes[i];
            double minY = boxes[i + 1];
            double minZ = boxes[i + 2];
            double maxX = boxes[i + 3];
            double maxY = boxes[i + 4];
            double maxZ = boxes[i + 5];

            double tx1 = (minX - rox) * invDx;
            double tx2 = (maxX - rox) * invDx;
            double tNearX = Math.min(tx1, tx2);
            double tFarX = Math.max(tx1, tx2);
            Direction faceX = (dx >= 0.0) ? Direction.WEST : Direction.EAST;

            double ty1 = (minY - roy) * invDy;
            double ty2 = (maxY - roy) * invDy;
            double tNearY = Math.min(ty1, ty2);
            double tFarY = Math.max(ty1, ty2);
            Direction faceY = (dy >= 0.0) ? Direction.DOWN : Direction.UP;

            double tz1 = (minZ - roz) * invDz;
            double tz2 = (maxZ - roz) * invDz;
            double tNearZ = Math.min(tz1, tz2);
            double tFarZ = Math.max(tz1, tz2);
            Direction faceZ = (dz >= 0.0) ? Direction.NORTH : Direction.SOUTH;

            double tNear = tNearX;
            Direction hitFace = faceX;
            if (tNearY > tNear) {
                tNear = tNearY;
                hitFace = faceY;
            }
            if (tNearZ > tNear) {
                tNear = tNearZ;
                hitFace = faceZ;
            }
            double tFar = Math.min(tFarX, Math.min(tFarY, tFarZ));

            if (tFar >= Math.max(tNear, tMinBound - 1e-5) && tNear <= tMaxBound + 1e-5) {
                double candT = Math.max(tNear, Math.max(0.0, tMinBound));
                if (candT < bestT) {
                    bestT = candT;
                    bestFace = hitFace;
                }
            }
        }

        return bestFace != null ? new BoxHit(bestT, bestFace) : null;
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
    // Quantized Per-Frame Biome Tint Cache
    // =========================================================================

    private record TintCacheKey(BlockState state, int tintIndex, int qx, int qy, int qz) {
    }

    private static int resolveCachedTint(
            ClientLevel level,
            ClientBlockAppearanceCache cache,
            ConcurrentHashMap<TintCacheKey, Integer> frameTintCache,
            BlockPos.MutableBlockPos scratchPos,
            BlockState state,
            int tintIndex,
            int bx, int by, int bz
    ) {
        if (tintIndex < 0) {
            return ClientBlockAppearanceCache.UNTINTED_RGB;
        }
        TintCacheKey key = new TintCacheKey(state, tintIndex, bx >> 1, by >> 2, bz >> 1);
        Integer cached = frameTintCache.get(key);
        if (cached != null) {
            return cached;
        }
        scratchPos.set(bx, by, bz);
        int rgb = cache.resolveTintRgb(level, scratchPos, state, tintIndex);
        frameTintCache.putIfAbsent(key, rgb);
        return rgb;
    }

    // =========================================================================
    // Sky, Sun, Moon, Stars, Sunrise/Sunset, 3D Clouds & Distance Fog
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
            // Deep End violet void with subtle starry dust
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
            // Nether or modded cave/interior dimension: atmospheric fog gradient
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
                    r = Math.min(1.0f, r + halo * 1.0f);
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
                int cellX = fastFloor(wx / 14.0);
                int cellZ = fastFloor(wz / 14.0);
                if (isCloudCell(cellX, cellZ)) {
                    float distFade = clamp01((float) (1.0 - tCloud / 460.0));
                    float cloudAlpha = env.cloudA * distFade * distFade * 0.72f;
                    r = lerp(r, env.cloudR, cloudAlpha);
                    g = lerp(g, env.cloudG, cloudAlpha);
                    b = lerp(b, env.cloudB, cloudAlpha);
                }
            }
        }

        return packRgbFloat(r, g, b);
    }

    private static int applyFogToArgb(int argb, double dist, EnvironmentSnapshot env) {
        float fogAmount;
        float fogR;
        float fogG;
        float fogB;
        if (env.eyeUnderwater) {
            fogAmount = (float) (1.0 - Math.exp(-dist * 0.075));
            fogAmount = Math.min(0.92f, fogAmount);
            fogR = env.waterFogR;
            fogG = env.waterFogG;
            fogB = env.waterFogB;
        } else {
            double fogStart = MAX_VIEW_DISTANCE * 0.56;
            if (dist <= fogStart) {
                return argb;
            }
            float t = clamp01((float) ((dist - fogStart) / (MAX_VIEW_DISTANCE - fogStart)));
            fogAmount = t * t * (env.skybox == DimensionType.Skybox.NONE ? 0.88f : 0.76f);
            fogR = env.fogR;
            fogG = env.fogG;
            fogB = env.fogB;
        }

        if (fogAmount <= 0.005f) {
            return argb;
        }
        int a = (argb >>> 24) & 0xFF;
        float r = ((argb >>> 16) & 0xFF) * (1.0f / 255.0f);
        float g = ((argb >>> 8) & 0xFF) * (1.0f / 255.0f);
        float b = (argb & 0xFF) * (1.0f / 255.0f);

        int outR = clampByte(Math.round(lerp(r, fogR, fogAmount) * 255.0f));
        int outG = clampByte(Math.round(lerp(g, fogG, fogAmount) * 255.0f));
        int outB = clampByte(Math.round(lerp(b, fogB, fogAmount) * 255.0f));
        return (a << 24) | (outR << 16) | (outG << 8) | outB;
    }

    private static boolean isCloudCell(int cx, int cz) {
        // Two-scale blocky cellular pattern producing natural Minecraft cloud clusters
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
        int ix = (int) Math.floor(dx * scale);
        int iy = (int) Math.floor(dy * scale);
        int iz = (int) Math.floor(dz * scale);
        int h = ix * 73856093 ^ iy * 19349663 ^ iz * 83492791;
        h = (h ^ (h >>> 13)) * 1274126177;
        return h ^ (h >>> 16);
    }

    // =========================================================================
    // Visible Entity Collection & Depth-Tested 3D Articulated Figure Renderer
    // =========================================================================

    private enum EntitySilhouette {
        HUMANOID,
        QUADRUPED,
        CREEPER,
        SPIDER,
        ITEM,
        GENERIC_BOX
    }

    private record EntityVisual(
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

            // Frustum pre-cull: must be at least partially in front of camera
            double alongFwd = toX * fwdX + toY * fwdY + toZ * fwdZ;
            double radius = Math.max(e.getBbWidth(), e.getBbHeight());
            if (alongFwd < -radius) {
                continue;
            }

            double dist = Math.sqrt(distSq);
            if (alongFwd < dist * 0.35 && dist > 4.0) {
                // Outside generous 78° horizontal FOV cone
                continue;
            }

            int lx = fastFloor(cx);
            int ly = fastFloor(cy);
            int lz = fastFloor(cz);
            int bl = grid.getBlockLight(lx, ly, lz);
            int sl = grid.getSkyLight(lx, ly, lz);

            list.add(buildEntityVisual(e, bb, bl, sl, dist));
        }

        // Sort near-to-far so closer entities write depth first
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
            // Warm recognizable player figure (e.g. Kaira) with bright cyan-white nametag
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

    private static void renderEntities(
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

        for (EntityVisual ev : entities) {
            // Project padded AABB corners to screen bounding rectangle
            int minPx = w;
            int maxPx = -1;
            int minPy = h;
            int maxPy = -1;

            double pad = 0.15;
            double[] xs = {ev.minX - pad, ev.maxX + pad};
            double[] ys = {ev.minY, ev.maxY + pad};
            double[] zs = {ev.minZ - pad, ev.maxZ + pad};

            boolean anyInFront = false;
            for (double cx : xs) {
                for (double cy : ys) {
                    for (double cz : zs) {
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
                        int spx = (int) Math.floor((ndcX + 1.0) * 0.5 * w);
                        int spy = (int) Math.floor((1.0 - ndcY) * 0.5 * h);
                        if (spx < minPx) minPx = spx;
                        if (spx > maxPx) maxPx = spx;
                        if (spy < minPy) minPy = spy;
                        if (spy > maxPy) maxPy = spy;
                    }
                }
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

            // Precompute local rotation cosines/sines (Minecraft yaw=0 faces +Z)
            double cosBody = Math.cos(ev.bodyYawRad);
            double sinBody = Math.sin(ev.bodyYawRad);
            double cosHead = Math.cos(ev.headYawRad);
            double sinHead = Math.sin(ev.headYawRad);

            // Relative eye origin from entity feet
            double relOx = ox - ev.feetX;
            double relOy = oy - ev.feetY;
            double relOz = oz - ev.feetZ;

            // Transform eye origin into body-local and head-local space
            // Local +Z = facing direction (-sinYaw, 0, cosYaw); Local +X = right (-cosYaw, 0, -sinYaw)
            double bodyOx = -relOx * cosBody - relOz * sinBody;
            double bodyOz = -relOx * sinBody + relOz * cosBody;
            double headOx = -relOx * cosHead - relOz * sinHead;
            double headOz = -relOx * sinHead + relOz * cosHead;

            int visiblePixels = 0;

            for (int py = minPy; py <= maxPy; py++) {
                double ndcY = 1.0 - (py + 0.5) * invH;
                double upScale = ndcY * tanHalfV;
                double baseDx = fwdX + upX * upScale;
                double baseDy = fwdY + upY * upScale;
                double baseDz = fwdZ + upZ * upScale;
                int rowOff = py * w;

                for (int px = minPx; px <= maxPx; px++) {
                    int idx = rowOff + px;
                    float currentOpaqueD = opaqueDepth[idx];
                    if (ev.distToEye - ev.height > currentOpaqueD) {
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

                    EntityHit hit = intersectEntityParts(
                            ev,
                            bodyOx, relOy, bodyOz, bodyDx, rdy, bodyDz,
                            headOx, relOy, headOz, headDx, rdy, headDz,
                            currentOpaqueD
                    );
                    if (hit == null) {
                        continue;
                    }

                    visiblePixels++;
                    int shaded = ClientBlockAppearanceCache.applyTintAndLight(
                            0xFF000000 | hit.rgb,
                            ClientBlockAppearanceCache.UNTINTED_RGB,
                            hit.shade,
                            ev.blockLight,
                            ev.skyLight,
                            env.skyDarkenNorm
                    );
                    shaded = applyFogToArgb(shaded, hit.t, env);

                    // If entity is seen BEHIND a translucent stained-glass/water layer, preserve glass tint in front!
                    int transFront = frontTransArgb[idx];
                    if (transFront != 0 && frontTransDepth[idx] < hit.t) {
                        shaded = ClientBlockAppearanceCache.alphaBlendOver(transFront, 0xFF000000 | (shaded & 0x00FFFFFF));
                    }

                    rgbPixels[idx] = shaded & 0x00FFFFFF;
                    opaqueDepth[idx] = (float) hit.t;
                }
            }

            // Draw crisp floating 5x7 pixel-font nametag above players / companions / visible named mobs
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

    private record EntityHit(double t, int rgb, float shade) {
    }

    private static EntityHit intersectEntityParts(
            EntityVisual ev,
            double bOx, double bOy, double bOz, double bDx, double bDy, double bDz,
            double hOx, double hOy, double hOz, double hDx, double hDy, double hDz,
            double maxT
    ) {
        double bestT = maxT;
        int bestRgb = 0;
        float bestShade = 1.0f;
        float h = ev.height;
        float w = ev.width;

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

                // Head (rotated by headYaw, with crisp front eyes + hair band!)
                PartHit headHit = intersectPartBox(
                        hOx, hOy, hOz, hDx, hDy, hDz,
                        -headHalf, headBot, -headHalf, headHalf, h, headHalf, bestT
                );
                if (headHit != null) {
                    bestT = headHit.t;
                    bestShade = headHit.shade;
                    bestRgb = shadeHeadPixel(ev, headHit, -headHalf, headBot, -headHalf, headHalf, h, headHalf,
                            hOx + hDx * headHit.t, hOy + hDy * headHit.t, hOz + hDz * headHit.t);
                }

                // Torso
                PartHit torsoHit = intersectPartBox(
                        bOx, bOy, bOz, bDx, bDy, bDz,
                        -torsoHalfW, legH, -torsoHalfD, torsoHalfW, torsoTop, torsoHalfD, bestT
                );
                if (torsoHit != null) {
                    bestT = torsoHit.t;
                    bestShade = torsoHit.shade;
                    bestRgb = ev.torsoColor;
                }

                // Left & Right Arms
                PartHit lArm = intersectPartBox(
                        bOx, bOy, bOz, bDx, bDy, bDz,
                        torsoHalfW, legH + h * 0.03f, -torsoHalfD * 0.9f,
                        torsoHalfW + armW, torsoTop, torsoHalfD * 0.9f, bestT
                );
                if (lArm != null) {
                    bestT = lArm.t;
                    bestShade = lArm.shade;
                    bestRgb = ev.armColor;
                }
                PartHit rArm = intersectPartBox(
                        bOx, bOy, bOz, bDx, bDy, bDz,
                        -(torsoHalfW + armW), legH + h * 0.03f, -torsoHalfD * 0.9f,
                        -torsoHalfW, torsoTop, torsoHalfD * 0.9f, bestT
                );
                if (rArm != null) {
                    bestT = rArm.t;
                    bestShade = rArm.shade;
                    bestRgb = ev.armColor;
                }

                // Left & Right Legs (slight center gap for crisp humanoid silhouette)
                float legGap = 0.02f;
                PartHit lLeg = intersectPartBox(
                        bOx, bOy, bOz, bDx, bDy, bDz,
                        legGap, 0.0f, -torsoHalfD * 0.95f,
                        legGap + legW * 1.9f, legH, torsoHalfD * 0.95f, bestT
                );
                if (lLeg != null) {
                    bestT = lLeg.t;
                    bestShade = lLeg.shade;
                    bestRgb = ev.legColor;
                }
                PartHit rLeg = intersectPartBox(
                        bOx, bOy, bOz, bDx, bDy, bDz,
                        -(legGap + legW * 1.9f), 0.0f, -torsoHalfD * 0.95f,
                        -legGap, legH, torsoHalfD * 0.95f, bestT
                );
                if (rLeg != null) {
                    bestT = rLeg.t;
                    bestShade = rLeg.shade;
                    bestRgb = ev.legColor;
                }
            }
            case QUADRUPED -> {
                float legH = h * 0.42f;
                float bodyTop = h * 0.86f;
                float bodyHalfW = w * 0.36f;
                float bodyHalfL = w * 0.52f;
                float headHalf = w * 0.28f;

                // Body
                PartHit bodyHit = intersectPartBox(
                        bOx, bOy, bOz, bDx, bDy, bDz,
                        -bodyHalfW, legH, -bodyHalfL, bodyHalfW, bodyTop, bodyHalfL * 0.72f, bestT
                );
                if (bodyHit != null) {
                    bestT = bodyHit.t;
                    bestShade = bodyHit.shade;
                    bestRgb = ev.torsoColor;
                }

                // Front Head
                PartHit headHit = intersectPartBox(
                        bOx, bOy, bOz, bDx, bDy, bDz,
                        -headHalf, h * 0.48f, bodyHalfL * 0.45f,
                        headHalf, h, bodyHalfL * 0.45f + headHalf * 1.9f, bestT
                );
                if (headHit != null) {
                    bestT = headHit.t;
                    bestShade = headHit.shade;
                    bestRgb = ev.headColor;
                }

                // 4 Legs
                float legR = w * 0.12f;
                float lxOff = bodyHalfW - legR;
                float lzOff = bodyHalfL * 0.55f;
                for (int sx = -1; sx <= 1; sx += 2) {
                    for (int sz = -1; sz <= 1; sz += 2) {
                        PartHit leg = intersectPartBox(
                                bOx, bOy, bOz, bDx, bDy, bDz,
                                sx * lxOff - legR, 0.0f, sz * lzOff - legR,
                                sx * lxOff + legR, legH, sz * lzOff + legR, bestT
                        );
                        if (leg != null) {
                            bestT = leg.t;
                            bestShade = leg.shade;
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

                PartHit headHit = intersectPartBox(
                        hOx, hOy, hOz, hDx, hDy, hDz,
                        -headHalf, torsoTop, -headHalf, headHalf, h, headHalf, bestT
                );
                if (headHit != null) {
                    bestT = headHit.t;
                    bestShade = headHit.shade;
                    bestRgb = shadeHeadPixel(ev, headHit, -headHalf, torsoTop, -headHalf, headHalf, h, headHalf,
                            hOx + hDx * headHit.t, hOy + hDy * headHit.t, hOz + hDz * headHit.t);
                }
                PartHit bodyHit = intersectPartBox(
                        bOx, bOy, bOz, bDx, bDy, bDz,
                        -bodyHalfW, footH, -bodyHalfD, bodyHalfW, torsoTop, bodyHalfD, bestT
                );
                if (bodyHit != null) {
                    bestT = bodyHit.t;
                    bestShade = bodyHit.shade;
                    bestRgb = ev.torsoColor;
                }
                PartHit feetHit = intersectPartBox(
                        bOx, bOy, bOz, bDx, bDy, bDz,
                        -bodyHalfW * 1.1f, 0.0f, -bodyHalfD * 1.6f,
                        bodyHalfW * 1.1f, footH, bodyHalfD * 1.6f, bestT
                );
                if (feetHit != null) {
                    bestT = feetHit.t;
                    bestShade = feetHit.shade;
                    bestRgb = ev.legColor;
                }
            }
            case SPIDER -> {
                float bodyHalfW = w * 0.44f;
                PartHit bodyHit = intersectPartBox(
                        bOx, bOy, bOz, bDx, bDy, bDz,
                        -bodyHalfW, h * 0.15f, -bodyHalfW * 1.1f,
                        bodyHalfW, h * 0.92f, bodyHalfW * 0.95f, bestT
                );
                if (bodyHit != null) {
                    bestT = bodyHit.t;
                    bestShade = bodyHit.shade;
                    bestRgb = (bodyHit.face == 2) ? ev.eyeColor : ev.torsoColor;
                }
            }
            case ITEM -> {
                float r = Math.min(0.22f, Math.max(0.14f, w * 0.55f));
                PartHit box = intersectPartBox(
                        bOx, bOy, bOz, bDx, bDy, bDz,
                        -r, 0.08f, -r, r, 0.08f + r * 2.0f, r, bestT
                );
                if (box != null) {
                    bestT = box.t;
                    bestShade = Math.max(0.85f, box.shade);
                    bestRgb = ev.headColor;
                }
            }
            default -> {
                float hw = w * 0.45f;
                PartHit box = intersectPartBox(
                        bOx, bOy, bOz, bDx, bDy, bDz,
                        -hw, 0.0f, -hw, hw, h, hw, bestT
                );
                if (box != null) {
                    bestT = box.t;
                    bestShade = box.shade;
                    bestRgb = ev.torsoColor;
                }
            }
        }

        return bestT < maxT ? new EntityHit(bestT, bestRgb, bestShade) : null;
    }

    /** Adds crisp hair cap and Minecraft-style eyes on the +Z front face of a humanoid/creeper head. */
    private static int shadeHeadPixel(
            EntityVisual ev, PartHit hit,
            float minX, float minY, float minZ, float maxX, float maxY, float maxZ,
            double hx, double hy, double hz
    ) {
        // face: 0=top(+Y), 1=bottom(-Y), 2=front(+Z), 3=back(-Z), 4=sides(+-X)
        if (hit.face == 0 || hit.face == 3) {
            return ev.hairColor;
        }
        float v = clamp01((float) ((maxY - hy) / Math.max(1e-4f, maxY - minY)));
        if (v < 0.28f) {
            return ev.hairColor;
        }
        if (hit.face == 2) {
            float u = clamp01((float) ((hx - minX) / Math.max(1e-4f, maxX - minX)));
            boolean inEyeY = v >= 0.44f && v <= 0.62f;
            boolean inLeftEye = u >= 0.16f && u <= 0.38f;
            boolean inRightEye = u >= 0.62f && u <= 0.84f;
            if (inEyeY && (inLeftEye || inRightEye)) {
                return ev.eyeColor;
            }
        }
        return ev.headColor;
    }

    private record PartHit(double t, float shade, int face) {
    }

    private static PartHit intersectPartBox(
            double ox, double oy, double oz,
            double dx, double dy, double dz,
            float minX, float minY, float minZ,
            float maxX, float maxY, float maxZ,
            double bestT
    ) {
        double invDx = Math.abs(dx) < 1e-9 ? 1e30 : 1.0 / dx;
        double invDy = Math.abs(dy) < 1e-9 ? 1e30 : 1.0 / dy;
        double invDz = Math.abs(dz) < 1e-9 ? 1e30 : 1.0 / dz;

        double tx1 = (minX - ox) * invDx;
        double tx2 = (maxX - ox) * invDx;
        double tNearX = Math.min(tx1, tx2);
        double tFarX = Math.max(tx1, tx2);

        double ty1 = (minY - oy) * invDy;
        double ty2 = (maxY - oy) * invDy;
        double tNearY = Math.min(ty1, ty2);
        double tFarY = Math.max(ty1, ty2);

        double tz1 = (minZ - oz) * invDz;
        double tz2 = (maxZ - oz) * invDz;
        double tNearZ = Math.min(tz1, tz2);
        double tFarZ = Math.max(tz1, tz2);

        double tNear = tNearX;
        int face = 4; // side +-X
        float shade = 0.78f;

        if (tNearY > tNear) {
            tNear = tNearY;
            if (dy < 0.0) {
                face = 0; // top +Y
                shade = 1.0f;
            } else {
                face = 1; // bottom -Y
                shade = 0.55f;
            }
        }
        if (tNearZ > tNear) {
            tNear = tNearZ;
            if (dz < 0.0) {
                face = 2; // front +Z
                shade = 0.92f;
            } else {
                face = 3; // back -Z
                shade = 0.82f;
            }
        }

        double tFar = Math.min(tFarX, Math.min(tFarY, tFarZ));
        if (tFar >= Math.max(tNear, 0.05) && tNear > 0.05 && tNear < bestT) {
            return new PartHit(tNear, shade, face);
        }
        return null;
    }

    // =========================================================================
    // Crisp Inline 5x7 Pixel Font Floating Nametag Renderer (Zero AWT Font Lag)
    // =========================================================================

    private static void drawNameTag(int[] rgbPixels, int w, int h, int cx, int cy, String text, int fgRgb) {
        if (text == null || text.isEmpty()) {
            return;
        }
        String upper = text.toUpperCase(Locale.ROOT);
        int charW = 4; // 3x5 crisp mini-glyph + 1px gap
        int textW = upper.length() * charW - 1;
        int padX = 3;
        int padY = 2;
        int boxW = textW + padX * 2;
        int boxH = 5 + padY * 2;

        int x0 = cx - boxW / 2;
        int y0 = cy - boxH / 2;
        if (x0 + boxW < 0 || x0 >= w || y0 + boxH < 0 || y0 >= h) {
            return;
        }

        // Semi-transparent dark pill background
        int bx0 = Math.max(0, x0);
        int by0 = Math.max(0, y0);
        int bx1 = Math.min(w - 1, x0 + boxW - 1);
        int by1 = Math.min(h - 1, y0 + boxH - 1);
        for (int py = by0; py <= by1; py++) {
            int row = py * w;
            for (int px = bx0; px <= bx1; px++) {
                int bg = rgbPixels[row + px];
                int r = (((bg >>> 16) & 0xFF) * 3) >> 3;
                int g = (((bg >>> 8) & 0xFF) * 3) >> 3;
                int b = ((bg & 0xFF) * 3) >> 3;
                rgbPixels[row + px] = (r << 16) | (g << 8) | b;
            }
        }

        // Draw crisp 3x5 glyphs
        int gx = x0 + padX;
        int gy = y0 + padY;
        for (int i = 0; i < upper.length(); i++) {
            int bits = miniGlyph3x5(upper.charAt(i));
            for (int r = 0; r < 5; r++) {
                int py = gy + r;
                if (py < 0 || py >= h) {
                    continue;
                }
                int row = py * w;
                for (int c = 0; c < 3; c++) {
                    if (((bits >>> ((4 - r) * 3 + (2 - c))) & 1) != 0) {
                        int px = gx + c;
                        if (px >= 0 && px < w) {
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
    // Lock-Free Local Chunk & Light Snapshot Grid
    // =========================================================================

    private static final class LocalWorldGrid {
        private static final BlockState AIR = Blocks.AIR.defaultBlockState();

        final int minCx;
        final int minCz;
        final int gridW;
        final int minY;
        final int maxY;
        final int minSectionY;
        final int sectionCount;
        final boolean hasSkyLight;

        final LevelChunkSection[][] chunkSections;
        final DataLayer[][] blockLightLayers;
        final DataLayer[][] skyLightLayers;

        private LocalWorldGrid(
                int minCx, int minCz, int gridW,
                int minY, int maxY, int minSectionY, int sectionCount,
                boolean hasSkyLight,
                LevelChunkSection[][] chunkSections,
                DataLayer[][] blockLightLayers,
                DataLayer[][] skyLightLayers
        ) {
            this.minCx = minCx;
            this.minCz = minCz;
            this.gridW = gridW;
            this.minY = minY;
            this.maxY = maxY;
            this.minSectionY = minSectionY;
            this.sectionCount = sectionCount;
            this.hasSkyLight = hasSkyLight;
            this.chunkSections = chunkSections;
            this.blockLightLayers = blockLightLayers;
            this.skyLightLayers = skyLightLayers;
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

            int totalChunks = gridW * gridW;
            LevelChunkSection[][] chunkSections = new LevelChunkSection[totalChunks][];
            DataLayer[][] blockLights = new DataLayer[totalChunks][];
            DataLayer[][] skyLights = new DataLayer[totalChunks][];

            for (int dz = 0; dz < gridW; dz++) {
                int cz = minCz + dz;
                int rowOff = dz * gridW;
                for (int dx = 0; dx < gridW; dx++) {
                    int cx = minCx + dx;
                    int idx = rowOff + dx;
                    LevelChunk chunk = chunkSource.getChunk(cx, cz, ChunkStatus.FULL, false);
                    if (chunk == null) {
                        continue;
                    }
                    chunkSections[idx] = chunk.getSections();

                    DataLayer[] blArr = new DataLayer[sectionCount];
                    DataLayer[] slArr = hasSkyLight ? new DataLayer[sectionCount] : null;
                    for (int sIdx = minLightSecIdx; sIdx <= maxLightSecIdx; sIdx++) {
                        SectionPos sp = SectionPos.of(cx, minSectionY + sIdx, cz);
                        if (blockListener != null) {
                            blArr[sIdx] = blockListener.getDataLayerData(sp);
                        }
                        if (skyListener != null) {
                            slArr[sIdx] = skyListener.getDataLayerData(sp);
                        }
                    }
                    blockLights[idx] = blArr;
                    skyLights[idx] = slArr;
                }
            }

            return new LocalWorldGrid(
                    minCx, minCz, gridW, minY, maxY, minSectionY, sectionCount,
                    hasSkyLight, chunkSections, blockLights, skyLights
            );
        }

        boolean isSectionEmpty(int bx, int by, int bz) {
            int cxOff = (bx >> 4) - minCx;
            int czOff = (bz >> 4) - minCz;
            if (cxOff < 0 || cxOff >= gridW || czOff < 0 || czOff >= gridW) {
                return true;
            }
            LevelChunkSection[] sections = chunkSections[czOff * gridW + cxOff];
            if (sections == null) {
                return true;
            }
            int secIdx = (by >> 4) - minSectionY;
            if (secIdx < 0 || secIdx >= sections.length) {
                return true;
            }
            LevelChunkSection sec = sections[secIdx];
            return sec == null || sec.hasOnlyAir();
        }

        BlockState getBlockState(int bx, int by, int bz) {
            if (by < minY || by > maxY) {
                return AIR;
            }
            int cxOff = (bx >> 4) - minCx;
            int czOff = (bz >> 4) - minCz;
            if (cxOff < 0 || cxOff >= gridW || czOff < 0 || czOff >= gridW) {
                return AIR;
            }
            LevelChunkSection[] sections = chunkSections[czOff * gridW + cxOff];
            if (sections == null) {
                return AIR;
            }
            int secIdx = (by >> 4) - minSectionY;
            if (secIdx < 0 || secIdx >= sections.length) {
                return AIR;
            }
            LevelChunkSection sec = sections[secIdx];
            if (sec == null || sec.hasOnlyAir()) {
                return AIR;
            }
            return sec.getBlockState(bx & 15, by & 15, bz & 15);
        }

        int getBlockLight(int bx, int by, int bz) {
            if (by < minY || by > maxY) {
                return 0;
            }
            int cxOff = (bx >> 4) - minCx;
            int czOff = (bz >> 4) - minCz;
            if (cxOff < 0 || cxOff >= gridW || czOff < 0 || czOff >= gridW) {
                return 0;
            }
            DataLayer[] layers = blockLightLayers[czOff * gridW + cxOff];
            if (layers == null) {
                return 0;
            }
            int secIdx = (by >> 4) - minSectionY;
            if (secIdx < 0 || secIdx >= layers.length) {
                return 0;
            }
            DataLayer dl = layers[secIdx];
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
            int cxOff = (bx >> 4) - minCx;
            int czOff = (bz >> 4) - minCz;
            if (cxOff < 0 || cxOff >= gridW || czOff < 0 || czOff >= gridW) {
                return 15;
            }
            DataLayer[] layers = skyLightLayers[czOff * gridW + cxOff];
            if (layers == null) {
                return 15;
            }
            int secIdx = (by >> 4) - minSectionY;
            if (secIdx < 0 || secIdx >= layers.length) {
                return by > maxY ? 15 : 0;
            }
            DataLayer dl = layers[secIdx];
            return dl != null ? dl.get(bx & 15, by & 15, bz & 15) : 15;
        }

        int getFaceBlockLight(int bx, int by, int bz, Direction hitFace, boolean solidBlock) {
            int adj = getBlockLight(bx + hitFace.getStepX(), by + hitFace.getStepY(), bz + hitFace.getStepZ());
            if (solidBlock) {
                return adj;
            }
            return Math.max(adj, getBlockLight(bx, by, bz));
        }

        int getFaceSkyLight(int bx, int by, int bz, Direction hitFace, boolean solidBlock) {
            int adj = getSkyLight(bx + hitFace.getStepX(), by + hitFace.getStepY(), bz + hitFace.getStepZ());
            if (solidBlock) {
                return adj;
            }
            return Math.max(adj, getSkyLight(bx, by, bz));
        }
    }

    // =========================================================================
    // Real MC 26.4 EnvironmentAttributes & CardinalLighting Snapshot
    // =========================================================================

    private static final class EnvironmentSnapshot {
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

        final float[] faceShade;

        private EnvironmentSnapshot(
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
            this.faceShade = faceShade;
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

            // Weather darkening matching MC 26.4 AtmosphericFogEnvironment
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

            // If SKY_LIGHT_FACTOR is available, cross-refine skyDarkenNorm for smoother dusk/dawn lighting
            Float skyLightFactor = safeEnv(envSys, EnvironmentAttributes.SKY_LIGHT_FACTOR, eyePos);
            if (skyLightFactor != null && Float.isFinite(skyLightFactor)) {
                float factorDarken = clamp01(1.0f - skyLightFactor);
                skyDarkenNorm = Math.max(skyDarkenNorm * 0.5f, factorDarken);
            }

            // Detect whether companion eyes are submerged in water
            int ex = fastFloor(eyePos.x);
            int ey = fastFloor(eyePos.y);
            int ez = fastFloor(eyePos.z);
            BlockState eyeState = grid.getBlockState(ex, ey, ez);
            FluidState eyeFluid = eyeState.getFluidState();
            boolean eyeUnderwater = !eyeFluid.isEmpty()
                    && eyeFluid.is(FluidTags.WATER)
                    && (eyePos.y - ey) < eyeFluid.getOwnHeight();

            // Extract real MC 26.4 CardinalLighting directional shading for all 6 faces
            float[] faceShade = new float[Direction.values().length];
            CardinalLighting cardinal = null;
            try {
                cardinal = level.cardinalLighting();
            } catch (Throwable ignored) {
            }
            if (cardinal == null) {
                cardinal = CardinalLighting.DEFAULT;
            }
            for (Direction d : Direction.values()) {
                faceShade[d.ordinal()] = cardinal.byFace(d);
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
