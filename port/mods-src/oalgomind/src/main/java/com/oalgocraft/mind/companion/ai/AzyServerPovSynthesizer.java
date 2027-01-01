package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.awt.image.BufferedImage;
import java.awt.image.DataBufferInt;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.Comparator;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ForkJoinPool;
import java.util.stream.IntStream;
import javax.imageio.IIOImage;
import javax.imageio.ImageIO;
import javax.imageio.ImageWriteParam;
import javax.imageio.ImageWriter;
import javax.imageio.stream.MemoryCacheImageOutputStream;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.RenderShape;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.lighting.LayerLightEventListener;
import net.minecraft.world.level.lighting.LevelLightEngine;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Engine C: Fast, 100% server-side 3D perspective Amanatides-Woo voxel DDA raycaster &amp; JPEG
 * POV synthesizer for Azy (MC 26.4 / NeoForge 26.4, Java 25).
 * <p>
 * Strictly ZERO {@code net.minecraft.client.*} or {@code net.neoforged.neoforge.client.*} imports.
 * Uses headless-safe {@link BufferedImage} ({@link BufferedImage#TYPE_INT_RGB}) and {@link ImageIO}
 * JPEG encoding with in-memory {@link MemoryCacheImageOutputStream} so Azy always has a genuine 3D
 * visual JPEG from her exact eye POV even when no client is connected or client capture times out.
 * <p>
 * Thread-safety: on the calling server thread, {@link #synthesizePov} snapshots loaded nearby
 * {@link LevelChunkSection} arrays, lighting {@link DataLayer}s, and nearby entity bounding boxes
 * once without triggering chunk loads; the per-row DDA pass then reads exclusively from those
 * immutable snapshots and writes disjoint scanlines in parallel.
 */
public final class AzyServerPovSynthesizer {

    public static final String MODE_SERVER_SYNTHESIZER = "server_pov_synthesizer";
    public static final String ENGINE_SERVER_DDA_RGB = "server_dda_rgb";

    public static final int DEFAULT_WIDTH = 320;
    public static final int DEFAULT_HEIGHT = 180;
    public static final int MIN_WIDTH = 160;
    public static final int MAX_WIDTH = 640;
    public static final int MIN_HEIGHT = 90;
    public static final int MAX_HEIGHT = 360;

    public static final float DEFAULT_QUALITY = 0.78f;
    public static final float MIN_QUALITY = 0.10f;
    public static final float MAX_QUALITY = 1.00f;

    public static final float DEFAULT_FOV_DEG = 78.0f;
    public static final double MAX_RAY_DISTANCE = 48.0;

    // Cube face constants matching Minecraft cardinal directions (normal pointing out of hit voxel).
    public static final int FACE_UP = 0;    // +Y
    public static final int FACE_DOWN = 1;  // -Y
    public static final int FACE_NORTH = 2; // -Z
    public static final int FACE_SOUTH = 3; // +Z
    public static final int FACE_WEST = 4;  // -X
    public static final int FACE_EAST = 5;  // +X

    private static final int MAX_MATERIAL_CACHE_ENTRIES = 4096;
    private static final ConcurrentHashMap<BlockState, VoxelMaterial> MATERIAL_CACHE = new ConcurrentHashMap<>(512);

    // Bit flags precomputed on VoxelMaterial so per-pixel shading allocates zero Strings.
    private static final int FLAG_CHEST = 1;
    private static final int FLAG_TERMINAL = 1 << 1;
    private static final int FLAG_FURNACE = 1 << 2;
    private static final int FLAG_BIRCH = 1 << 3;
    private static final int FLAG_MYCELIUM = 1 << 4;
    private static final int FLAG_PODZOL = 1 << 5;
    private static final int FLAG_DEEPSLATE = 1 << 6;

    private static final VoxelMaterial AIR_MATERIAL =
            new VoxelMaterial("minecraft:air", 0, 0, SurfaceKind.AIR, 0.0f, 0, 0, 0, 0);

    public enum SurfaceKind {
        AIR,
        OPAQUE_DEFAULT,
        GRASS_BLOCK,
        LEAVES,
        PLANKS,
        LOG,
        BRICK,
        STONE_ORE,
        MACHINE,
        EMISSIVE,
        GLASS,
        STAINED_GLASS,
        WATER,
        ICE,
        TRANSLUCENT,
        SPARSE_PLANT,
        TORCH
    }

    public enum EntityVisualKind {
        PLAYER,
        COMPANION,
        HOSTILE,
        PASSIVE,
        ITEM_OR_OTHER
    }

    /**
     * Orthonormal camera basis vectors and perspective half-tangents matching Minecraft's yaw/pitch
     * convention ({@code yaw=0} -> {@code +Z} South, {@code yaw=-90} -> {@code +X} East,
     * {@code yaw=90} -> {@code -X} West, {@code yaw=180} -> {@code -Z} North, {@code pitch=+90} -> down).
     */
    public record CameraBasis(
            double fwdX, double fwdY, double fwdZ,
            double rightX, double rightY, double rightZ,
            double upX, double upY, double upZ,
            double tanHalfH, double tanHalfV
    ) {
    }

    /**
     * Pure-Java voxel material description used by the DDA raycaster. Precomputes base RGB colors
     * and texture style flags once per block type so per-pixel shading performs zero string scans.
     */
    public record VoxelMaterial(
            String blockId,
            int mapColorRgb,
            int lightEmission,
            SurfaceKind surfaceKind,
            float opacity,
            int baseRgbTop,
            int baseRgbSide,
            int accentRgb,
            int styleFlags
    ) {
        public boolean isAir() {
            return surfaceKind == SurfaceKind.AIR;
        }

        public boolean isTranslucent() {
            return surfaceKind == SurfaceKind.GLASS
                    || surfaceKind == SurfaceKind.STAINED_GLASS
                    || surfaceKind == SurfaceKind.WATER
                    || surfaceKind == SurfaceKind.ICE
                    || surfaceKind == SurfaceKind.TRANSLUCENT;
        }

        public boolean isSparse() {
            return surfaceKind == SurfaceKind.SPARSE_PLANT || surfaceKind == SurfaceKind.TORCH;
        }
    }

    /**
     * Pure-Java snapshot of a nearby visible entity's world AABB for depth-tested silhouette rendering.
     */
    public record EntityBox(
            double minX, double minY, double minZ,
            double maxX, double maxY, double maxZ,
            EntityVisualKind kind,
            String name,
            String entityType
    ) {
    }

    /**
     * Pure-Java crosshair target summary from the exact center ray.
     */
    public record CrosshairHit(
            String blockId,
            String colorIt,
            double distance,
            String behindGlassBlockId,
            String behindGlassColorIt,
            double behindGlassDistance,
            String entityName,
            String entityType,
            double entityDistance
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("blockId", blockId);
            o.addProperty("colorIt", colorIt);
            o.addProperty("distance", round2(distance));
            if (behindGlassBlockId != null && !behindGlassBlockId.isEmpty()) {
                o.addProperty("behindGlassBlockId", behindGlassBlockId);
                o.addProperty("behindGlassColorIt", behindGlassColorIt);
                o.addProperty("behindGlassDistance", round2(behindGlassDistance));
            }
            if (entityName != null && !entityName.isEmpty()) {
                o.addProperty("entityName", entityName);
                o.addProperty("entityType", entityType == null ? "" : entityType);
                o.addProperty("entityDistance", round2(entityDistance));
            }
            return o;
        }
    }

    /**
     * Complete synthesized POV frame output including raw JPEG bytes and crosshair telemetry.
     */
    public record SynthesizedPovFrame(
            int width,
            int height,
            byte[] jpegBytes,
            long captureMs,
            float yaw,
            float pitch,
            CrosshairHit crosshair
    ) {
        public JsonObject toJson(boolean includeBase64) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("mode", MODE_SERVER_SYNTHESIZER);
            out.addProperty("engine", ENGINE_SERVER_DDA_RGB);
            out.addProperty("format", "jpeg");
            out.addProperty("contentType", "image/jpeg");
            out.addProperty("width", width);
            out.addProperty("height", height);
            out.addProperty("bytes", jpegBytes.length);
            out.addProperty("captureMs", captureMs);
            out.addProperty("yaw", round2(yaw));
            out.addProperty("pitch", round2(pitch));
            out.add("crosshair", crosshair.toJson());
            if (includeBase64) {
                out.addProperty("base64", Base64.getEncoder().encodeToString(jpegBytes));
            }
            return out;
        }
    }

    /**
     * Pure-Java voxel world abstraction so both live {@link ServerLevel} chunk snapshots and
     * offline JUnit 5 synthetic worlds run through the exact same 3D DDA engine.
     */
    public interface VoxelWorld {
        int minY();

        int maxY();

        /**
         * Returns the material at {@code (x, y, z)}, {@link #AIR_MATERIAL} for loaded air,
         * or {@code null} if {@code (x, y, z)} lies outside loaded chunks (terminates ray to sky).
         */
        VoxelMaterial sampleBlock(int x, int y, int z);

        /**
         * Fast optional hint: true if the entire 16x16x16 section containing {@code (x, y, z)} is air.
         */
        default boolean isSectionAir(int x, int y, int z) {
            return false;
        }

        /** Returns block light {@code 0..15} at {@code (x, y, z)}. */
        default int blockLight(int x, int y, int z) {
            return 0;
        }

        /** Returns sky light {@code 0..15} at {@code (x, y, z)}. */
        default int skyLight(int x, int y, int z) {
            return 15;
        }
    }

    private AzyServerPovSynthesizer() {
    }

    // =========================================================================
    // 1. Primary Server Entry Point
    // =========================================================================

    /**
     * Synthesizes a 3D perspective JPEG from Azy's exact eye POV entirely on the server.
     *
     * @param level             server level containing the companion
     * @param companion         companion entity whose eye POV is rendered
     * @param rawWidth          requested image width (default {@code 320}, clamped {@code 160..640})
     * @param rawHeight         requested image height (default {@code 180}, clamped {@code 90..360})
     * @param quality           JPEG quality ({@code 0.1..1.0} or {@code 10..100}; default {@code 0.78})
     * @param overrideYaw       explicit yaw degrees when {@code useOverrideAngles} is true
     * @param overridePitch     explicit pitch degrees when {@code useOverrideAngles} is true
     * @param useOverrideAngles if true, uses {@code overrideYaw}/{@code overridePitch} instead of companion head angles
     * @param includeBase64     whether to include base64-encoded JPEG string in the returned JSON
     * @return JSON response containing metadata, crosshair info, and optional {@code base64} JPEG
     */
    public static JsonObject synthesizePov(
            ServerLevel level,
            OalgoCompanionEntity companion,
            int rawWidth,
            int rawHeight,
            float quality,
            float overrideYaw,
            float overridePitch,
            boolean useOverrideAngles,
            boolean includeBase64
    ) {
        if (level == null || companion == null) {
            return JsonUtil.err("NO_LEVEL", "Missing server level or companion");
        }
        try {
            SynthesizedPovFrame frame = renderPovFrame(
                    level, companion, rawWidth, rawHeight, quality,
                    overrideYaw, overridePitch, useOverrideAngles);
            return frame.toJson(includeBase64);
        } catch (Exception e) {
            return JsonUtil.err("SYNTHESIZE_FAILED",
                    "Server POV synthesis failed: " + (e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName()));
        }
    }

    /**
     * Renders and JPEG-encodes Azy's server-side POV into a {@link SynthesizedPovFrame}
     * containing raw JPEG bytes without base64 overhead.
     */
    public static SynthesizedPovFrame renderPovFrame(
            ServerLevel level,
            OalgoCompanionEntity companion,
            int rawWidth,
            int rawHeight,
            float quality,
            float overrideYaw,
            float overridePitch,
            boolean useOverrideAngles
    ) throws IOException {
        long startNs = System.nanoTime();
        int width = clampWidth(rawWidth);
        int height = clampHeight(rawHeight);
        float q = normalizeQuality(quality);

        Vec3 eye = companion.getEyePosition();
        float yaw = useOverrideAngles && Float.isFinite(overrideYaw)
                ? overrideYaw
                : (Float.isFinite(companion.getYHeadRot()) ? companion.getYHeadRot() : 0.0f);
        float rawPitch = useOverrideAngles && Float.isFinite(overridePitch)
                ? overridePitch
                : (Float.isFinite(companion.getXRot()) ? companion.getXRot() : 0.0f);
        float pitch = clampFloat(rawPitch, -89.5f, 89.5f);

        long clockTime = level.getOverworldClockTime();
        float rainLevel = Math.max(clamp01(level.getRainLevel(1.0f)), level.isRaining() ? 0.85f : 0.0f);
        float thunderLevel = Math.max(clamp01(level.getThunderLevel(1.0f)), level.isThundering() ? 0.85f : 0.0f);
        String dimensionId = level.dimension() != null && level.dimension().identifier() != null
                ? level.dimension().identifier().toString()
                : "minecraft:overworld";
        boolean hasSkyLight = level.dimensionType() == null || level.dimensionType().hasSkyLight();

        // Snapshot loaded chunks, light layers, and nearby entities once on the calling server thread.
        ServerChunkVoxelWorld world = ServerChunkVoxelWorld.capture(
                level, eye.x, eye.y, eye.z, MAX_RAY_DISTANCE, hasSkyLight);
        List<EntityBox> entities = captureNearbyEntities(level, companion, eye, MAX_RAY_DISTANCE);

        return renderScene(
                world,
                entities,
                eye.x, eye.y, eye.z,
                yaw, pitch,
                DEFAULT_FOV_DEG,
                MAX_RAY_DISTANCE,
                width, height, q,
                clockTime, rainLevel, thunderLevel, dimensionId,
                startNs
        );
    }

    // =========================================================================
    // 2. Pure-Java Core 3D DDA Renderer (Shared by Live Server & Unit Tests)
    // =========================================================================

    /**
     * Pure-Java 3D DDA raycaster + entity silhouette compositor + JPEG encoder.
     * Callable directly in JUnit 5 tests with any synthetic {@link VoxelWorld} without booting Minecraft.
     */
    public static SynthesizedPovFrame renderScene(
            VoxelWorld world,
            List<EntityBox> entities,
            double eyeX, double eyeY, double eyeZ,
            float yawDeg, float pitchDeg,
            float fovDeg,
            double maxDistance,
            int rawWidth, int rawHeight,
            float quality,
            long overworldClockTime,
            float rainLevel,
            float thunderLevel,
            String dimensionId
    ) throws IOException {
        return renderScene(
                world, entities, eyeX, eyeY, eyeZ, yawDeg, pitchDeg, fovDeg, maxDistance,
                rawWidth, rawHeight, quality, overworldClockTime, rainLevel, thunderLevel,
                dimensionId, System.nanoTime());
    }

    private static SynthesizedPovFrame renderScene(
            VoxelWorld world,
            List<EntityBox> entities,
            double eyeX, double eyeY, double eyeZ,
            float yawDeg, float pitchDeg,
            float fovDeg,
            double maxDistance,
            int rawWidth, int rawHeight,
            float quality,
            long overworldClockTime,
            float rainLevel,
            float thunderLevel,
            String dimensionId,
            long startNs
    ) throws IOException {
        int width = clampWidth(rawWidth);
        int height = clampHeight(rawHeight);
        float q = normalizeQuality(quality);
        float pitch = clampFloat(Float.isFinite(pitchDeg) ? pitchDeg : 0.0f, -89.5f, 89.5f);
        float yaw = Float.isFinite(yawDeg) ? yawDeg : 0.0f;
        double maxDist = Math.max(4.0, Math.min(96.0, maxDistance));

        CameraBasis cam = buildCameraBasis(yaw, pitch, fovDeg, width, height);
        SkyParams sky = SkyParams.from(overworldClockTime, rainLevel, thunderLevel, dimensionId);

        int pixelCount = width * height;
        int[] rgbBuffer = new int[pixelCount];
        float[] opaqueDepth = new float[pixelCount];
        float[] translucentDepth = new float[pixelCount];
        Arrays.fill(opaqueDepth, (float) maxDist);
        Arrays.fill(translucentDepth, (float) maxDist);

        // Check whether camera eye starts submerged in water.
        VoxelMaterial eyeMat = world.sampleBlock(floorInt(eyeX), floorInt(eyeY), floorInt(eyeZ));
        boolean eyeInWater = eyeMat != null && eyeMat.surfaceKind() == SurfaceKind.WATER;

        // Render scanlines in parallel when multi-core common pool is available.
        boolean useParallel = ForkJoinPool.getCommonPoolParallelism() > 1 && pixelCount >= 16_000;
        IntStream rowStream = IntStream.range(0, height);
        if (useParallel) {
            rowStream = rowStream.parallel();
        }
        rowStream.forEach(py -> renderScanline(
                py, width, height,
                world, cam, sky,
                eyeX, eyeY, eyeZ, maxDist, eyeInWater,
                rgbBuffer, opaqueDepth, translucentDepth));

        // Project and depth-test nearby entity silhouettes onto the rendered buffer.
        List<EntityBox> safeEntities = entities == null ? List.of() : entities;
        if (!safeEntities.isEmpty()) {
            renderEntities(
                    safeEntities, cam, sky,
                    eyeX, eyeY, eyeZ, maxDist,
                    width, height,
                    rgbBuffer, opaqueDepth, translucentDepth);
        }

        // Exact center crosshair ray (including entity intersection check).
        CrosshairHit crosshair = traceCrosshair(
                world, safeEntities,
                eyeX, eyeY, eyeZ,
                cam.fwdX(), cam.fwdY(), cam.fwdZ(),
                maxDist);

        byte[] jpegBytes = encodeJpeg(rgbBuffer, width, height, q);
        long captureMs = Math.max(0L, (System.nanoTime() - startNs) / 1_000_000L);
        return new SynthesizedPovFrame(width, height, jpegBytes, captureMs, yaw, pitch, crosshair);
    }

    private static void renderScanline(
            int py,
            int width,
            int height,
            VoxelWorld world,
            CameraBasis cam,
            SkyParams sky,
            double ox, double oy, double oz,
            double maxDist,
            boolean eyeInWater,
            int[] rgbBuffer,
            float[] opaqueDepth,
            float[] translucentDepth
    ) {
        double ndcY = 1.0 - ((py + 0.5) / height) * 2.0;
        double yScale = ndcY * cam.tanHalfV();
        double baseRx = cam.fwdX() + cam.upX() * yScale;
        double baseRy = cam.fwdY() + cam.upY() * yScale;
        double baseRz = cam.fwdZ() + cam.upZ() * yScale;

        int rowOffset = py * width;
        double invWidth2 = 2.0 / width;
        double tanHalfH = cam.tanHalfH();
        double rightX = cam.rightX();
        double rightY = cam.rightY();
        double rightZ = cam.rightZ();

        int minY = world.minY();
        int maxY = world.maxY();
        int maxSteps = (int) Math.ceil(maxDist * 3.0) + 8;

        for (int px = 0; px < width; px++) {
            double ndcX = (px + 0.5) * invWidth2 - 1.0;
            double xScale = ndcX * tanHalfH;
            double rx = baseRx + rightX * xScale;
            double ry = baseRy + rightY * xScale;
            double rz = baseRz + rightZ * xScale;
            double invLen = 1.0 / Math.sqrt(rx * rx + ry * ry + rz * rz);
            double dx = rx * invLen;
            double dy = ry * invLen;
            double dz = rz * invLen;

            int vx = floorInt(ox);
            int vy = floorInt(oy);
            int vz = floorInt(oz);

            int stepX = dx >= 0.0 ? 1 : -1;
            int stepY = dy >= 0.0 ? 1 : -1;
            int stepZ = dz >= 0.0 ? 1 : -1;

            double tDeltaX, tMaxX;
            if (Math.abs(dx) < 1e-9) {
                tDeltaX = 1e30;
                tMaxX = 1e30;
            } else {
                tDeltaX = Math.abs(1.0 / dx);
                tMaxX = (dx > 0.0 ? (vx + 1.0 - ox) : (ox - vx)) * tDeltaX;
            }

            double tDeltaY, tMaxY;
            if (Math.abs(dy) < 1e-9) {
                tDeltaY = 1e30;
                tMaxY = 1e30;
            } else {
                tDeltaY = Math.abs(1.0 / dy);
                tMaxY = (dy > 0.0 ? (vy + 1.0 - oy) : (oy - vy)) * tDeltaY;
            }

            double tDeltaZ, tMaxZ;
            if (Math.abs(dz) < 1e-9) {
                tDeltaZ = 1e30;
                tMaxZ = 1e30;
            } else {
                tDeltaZ = Math.abs(1.0 / dz);
                tMaxZ = (dz > 0.0 ? (vz + 1.0 - oz) : (oz - vz)) * tDeltaZ;
            }

            float accR = 0.0f;
            float accG = 0.0f;
            float accB = 0.0f;
            float remA = 1.0f;

            if (eyeInWater) {
                accR = 0.30f * 36.0f;
                accG = 0.30f * 96.0f;
                accB = 0.30f * 176.0f;
                remA = 0.70f;
            }

            double t = 0.0;
            float hitOpaqueDist = (float) maxDist;
            float hitTransDist = (float) maxDist;
            SurfaceKind inTranslucent = eyeInWater ? SurfaceKind.WATER : null;

            int lastSecX = Integer.MIN_VALUE;
            int lastSecY = Integer.MIN_VALUE;
            int lastSecZ = Integer.MIN_VALUE;
            boolean lastSecAir = false;

            for (int step = 0; step < maxSteps; step++) {
                int hitFace;
                if (tMaxX <= tMaxY && tMaxX <= tMaxZ) {
                    t = tMaxX;
                    tMaxX += tDeltaX;
                    vx += stepX;
                    hitFace = stepX > 0 ? FACE_WEST : FACE_EAST;
                } else if (tMaxY <= tMaxZ) {
                    t = tMaxY;
                    tMaxY += tDeltaY;
                    vy += stepY;
                    hitFace = stepY > 0 ? FACE_DOWN : FACE_UP;
                } else {
                    t = tMaxZ;
                    tMaxZ += tDeltaZ;
                    vz += stepZ;
                    hitFace = stepZ > 0 ? FACE_NORTH : FACE_SOUTH;
                }

                if (t > maxDist) {
                    break;
                }
                if (vy < minY) {
                    if (stepY < 0) {
                        break;
                    }
                    continue;
                }
                if (vy >= maxY) {
                    if (stepY > 0) {
                        break;
                    }
                    continue;
                }

                int sx = vx >> 4;
                int sy = vy >> 4;
                int sz = vz >> 4;
                if (sx != lastSecX || sy != lastSecY || sz != lastSecZ) {
                    lastSecX = sx;
                    lastSecY = sy;
                    lastSecZ = sz;
                    lastSecAir = world.isSectionAir(vx, vy, vz);
                }
                if (lastSecAir) {
                    inTranslucent = null;
                    continue;
                }

                VoxelMaterial mat = world.sampleBlock(vx, vy, vz);
                if (mat == null) {
                    // Left loaded chunk radius -> cleanly fall back to sky/horizon fog.
                    break;
                }
                if (mat.isAir()) {
                    inTranslucent = null;
                    continue;
                }

                SurfaceKind kind = mat.surfaceKind();
                // Avoid double-compositing internal faces between adjacent water/glass/ice voxels.
                if (mat.isTranslucent() && kind == inTranslucent) {
                    if (kind == SurfaceKind.WATER) {
                        // Gentle volumetric water depth tint per extra meter submerged.
                        float absorb = 0.045f * remA;
                        accR += absorb * 22.0f;
                        accG += absorb * 68.0f;
                        accB += absorb * 138.0f;
                        remA *= 0.955f;
                        if (remA < 0.04f) {
                            hitOpaqueDist = (float) t;
                            remA = 0.0f;
                            break;
                        }
                    }
                    continue;
                }

                // Exact hit point & face UV in [0, 1].
                double hx = ox + dx * t;
                double hy = oy + dy * t;
                double hz = oz + dz * t;
                double fx = clamp01(hx - vx);
                double fy = clamp01(hy - vy);
                double fz = clamp01(hz - vz);
                double u;
                double v;
                int adjX = vx;
                int adjY = vy;
                int adjZ = vz;
                switch (hitFace) {
                    case FACE_UP -> {
                        u = fx;
                        v = fz;
                        adjY = vy + 1;
                    }
                    case FACE_DOWN -> {
                        u = fx;
                        v = fz;
                        adjY = vy - 1;
                    }
                    case FACE_NORTH -> {
                        u = fx;
                        v = fy;
                        adjZ = vz - 1;
                    }
                    case FACE_SOUTH -> {
                        u = fx;
                        v = fy;
                        adjZ = vz + 1;
                    }
                    case FACE_WEST -> {
                        u = fz;
                        v = fy;
                        adjX = vx - 1;
                    }
                    default -> {
                        u = fz;
                        v = fy;
                        adjX = vx + 1;
                    }
                }

                // Sparse small vegetation / torches let rays pass around their slender silhouette.
                if (kind == SurfaceKind.TORCH) {
                    if (hitFace == FACE_DOWN) {
                        inTranslucent = null;
                        continue;
                    }
                    if (hitFace == FACE_UP) {
                        if (u < 0.40 || u > 0.60 || v < 0.40 || v > 0.60) {
                            inTranslucent = null;
                            continue;
                        }
                    } else if (u < 0.40 || u > 0.60 || v > 0.68) {
                        inTranslucent = null;
                        continue;
                    }
                } else if (kind == SurfaceKind.SPARSE_PLANT) {
                    if (v > 0.72 || !sparsePlantHit(u, v, vx, vy, vz)) {
                        inTranslucent = null;
                        continue;
                    }
                }

                int bLight = world.blockLight(adjX, adjY, adjZ);
                int sLight = sky.hasSkyLight ? world.skyLight(adjX, adjY, adjZ) : 0;
                int shaded = shadeMaterialRgb(
                        mat, hitFace, u, v,
                        vx, vy, vz, bLight, sLight, sky.dayFactor);

                // Distance horizon fog blend (attenuated for emissive blocks).
                float fogFrac = computeFogFactor(t, maxDist, mat.lightEmission());
                if (fogFrac > 0.001f) {
                    shaded = lerpRgb(shaded, sky.fogRgb, fogFrac);
                }

                float sr = (shaded >> 16) & 0xFF;
                float sg = (shaded >> 8) & 0xFF;
                float sb = shaded & 0xFF;

                if (mat.isTranslucent()) {
                    inTranslucent = kind;
                    if (hitTransDist > (float) t) {
                        hitTransDist = (float) t;
                    }
                    float alpha = computeSurfaceAlpha(kind, mat.opacity(), u, v);
                    float w = remA * alpha;
                    accR += w * sr;
                    accG += w * sg;
                    accB += w * sb;
                    remA *= (1.0f - alpha);
                    if (remA < 0.04f) {
                        hitOpaqueDist = (float) t;
                        remA = 0.0f;
                        break;
                    }
                    continue;
                }

                // Opaque (or sparse solid hit): finalize color & record opaque depth.
                accR += remA * sr;
                accG += remA * sg;
                accB += remA * sb;
                remA = 0.0f;
                hitOpaqueDist = (float) t;
                break;
            }

            if (remA > 0.001f) {
                int skyRgb = computeSkyRgbFast(dx, dy, dz, sky);
                accR += remA * ((skyRgb >> 16) & 0xFF);
                accG += remA * ((skyRgb >> 8) & 0xFF);
                accB += remA * (skyRgb & 0xFF);
            }

            int idx = rowOffset + px;
            rgbBuffer[idx] = packRgb((int) (accR + 0.5f), (int) (accG + 0.5f), (int) (accB + 0.5f));
            opaqueDepth[idx] = hitOpaqueDist;
            translucentDepth[idx] = hitTransDist;
        }
    }

    // =========================================================================
    // 3. Depth-Tested 3D Entity Silhouette Projection
    // =========================================================================

    private static void renderEntities(
            List<EntityBox> entities,
            CameraBasis cam,
            SkyParams sky,
            double eyeX, double eyeY, double eyeZ,
            double maxDist,
            int width, int height,
            int[] rgbBuffer,
            float[] opaqueDepth,
            float[] translucentDepth
    ) {
        double invWidth2 = 2.0 / width;
        double invHeight2 = 2.0 / height;

        for (EntityBox box : entities) {
            int[] rect = projectBoxBounds(box, cam, eyeX, eyeY, eyeZ, width, height);
            if (rect == null) {
                continue;
            }
            int x0 = rect[0];
            int y0 = rect[1];
            int x1 = rect[2];
            int y1 = rect[3];

            double boxH = Math.max(0.05, box.maxY() - box.minY());
            double boxW = Math.max(0.05, Math.max(box.maxX() - box.minX(), box.maxZ() - box.minZ()));
            boolean humanoid = box.kind() == EntityVisualKind.PLAYER
                    || box.kind() == EntityVisualKind.COMPANION
                    || (box.kind() == EntityVisualKind.HOSTILE && boxH >= 1.35 && boxW <= 1.05);

            for (int py = y0; py < y1; py++) {
                double ndcY = 1.0 - (py + 0.5) * invHeight2;
                double yScale = ndcY * cam.tanHalfV();
                double baseRx = cam.fwdX() + cam.upX() * yScale;
                double baseRy = cam.fwdY() + cam.upY() * yScale;
                double baseRz = cam.fwdZ() + cam.upZ() * yScale;
                int rowOffset = py * width;

                for (int px = x0; px < x1; px++) {
                    int idx = rowOffset + px;
                    double curDepth = opaqueDepth[idx];

                    double ndcX = (px + 0.5) * invWidth2 - 1.0;
                    double xScale = ndcX * cam.tanHalfH();
                    double rx = baseRx + cam.rightX() * xScale;
                    double ry = baseRy + cam.rightY() * xScale;
                    double rz = baseRz + cam.rightZ() * xScale;
                    double invLen = 1.0 / Math.sqrt(rx * rx + ry * ry + rz * rz);
                    double dx = rx * invLen;
                    double dy = ry * invLen;
                    double dz = rz * invLen;

                    double[] hit = intersectRayAabb(
                            eyeX, eyeY, eyeZ, dx, dy, dz,
                            box.minX(), box.minY(), box.minZ(),
                            box.maxX(), box.maxY(), box.maxZ());
                    if (hit == null) {
                        continue;
                    }
                    double tHit = hit[0];
                    if (tHit <= 0.05 || tHit >= curDepth || tHit >= maxDist) {
                        continue;
                    }
                    int hitFace = (int) hit[1];
                    double hx = eyeX + dx * tHit;
                    double hy = eyeY + dy * tHit;
                    double hz = eyeZ + dz * tHit;

                    double v = clamp01((hy - box.minY()) / boxH);
                    double u;
                    if (hitFace == FACE_NORTH || hitFace == FACE_SOUTH) {
                        u = clamp01((hx - box.minX()) / Math.max(0.01, box.maxX() - box.minX()));
                    } else if (hitFace == FACE_WEST || hitFace == FACE_EAST) {
                        u = clamp01((hz - box.minZ()) / Math.max(0.01, box.maxZ() - box.minZ()));
                    } else {
                        u = clamp01((hx - box.minX()) / Math.max(0.01, box.maxX() - box.minX()));
                    }

                    int entityRgb = shadeEntityPixel(box.kind(), humanoid, hitFace, u, v, sky.dayFactor);
                    if (entityRgb < 0) {
                        // Sculpted silhouette cutout (neck/legs gap) -> background remains visible.
                        continue;
                    }

                    float fogFrac = computeFogFactor(tHit, maxDist, 0);
                    if (fogFrac > 0.001f) {
                        entityRgb = lerpRgb(entityRgb, sky.fogRgb, fogFrac);
                    }

                    // If entity is seen behind a closer translucent glass/water surface, subtly tint it.
                    if (translucentDepth[idx] < (float) tHit) {
                        entityRgb = lerpRgb(entityRgb, rgbBuffer[idx], 0.24f);
                    }

                    rgbBuffer[idx] = entityRgb;
                    opaqueDepth[idx] = (float) tHit;
                }
            }
        }
    }

    private static int shadeEntityPixel(
            EntityVisualKind kind,
            boolean humanoid,
            int hitFace,
            double u,
            double v,
            float dayFactor
    ) {
        int baseRgb;
        if (humanoid) {
            if (v >= 0.74) {
                // Head: narrower profile on side faces for clear neck/shoulder silhouette.
                if (hitFace != FACE_UP && hitFace != FACE_DOWN && (u < 0.22 || u > 0.78)) {
                    return -1;
                }
                baseRgb = switch (kind) {
                    case PLAYER -> {
                        if (v > 0.90) yield 0x3D2B24; // Hair cap
                        boolean eye = v >= 0.81 && v <= 0.86
                                && ((u >= 0.34 && u <= 0.43) || (u >= 0.57 && u <= 0.66));
                        yield eye ? 0x1E2A40 : 0xF2C6A0;
                    }
                    case COMPANION -> v > 0.89 ? 0xF2A8CC : 0xF8D8C8;
                    case HOSTILE -> {
                        boolean eye = v >= 0.81 && v <= 0.86
                                && ((u >= 0.34 && u <= 0.43) || (u >= 0.57 && u <= 0.66));
                        yield eye ? 0xFF3030 : 0x5B8C4A;
                    }
                    default -> 0xD8B488;
                };
            } else if (v >= 0.37) {
                // Torso & arms
                if (hitFace != FACE_UP && hitFace != FACE_DOWN && (u < 0.05 || u > 0.95)) {
                    return -1;
                }
                boolean armZone = (hitFace != FACE_UP && hitFace != FACE_DOWN) && (u < 0.24 || u > 0.76);
                baseRgb = switch (kind) {
                    case PLAYER -> armZone ? 0x2284CC : 0x2EA6F2;
                    case COMPANION -> armZone ? 0xC864A4 : 0xE882C2;
                    case HOSTILE -> armZone ? 0x9C2424 : 0xCC3030;
                    default -> 0xC89E68;
                };
            } else {
                // Legs with small central gap
                if (hitFace != FACE_UP && hitFace != FACE_DOWN) {
                    if (u < 0.16 || u > 0.84) {
                        return -1;
                    }
                    if (v < 0.30 && u > 0.46 && u < 0.54) {
                        return -1;
                    }
                }
                baseRgb = switch (kind) {
                    case PLAYER -> 0x2E3F66;
                    case COMPANION -> 0x4A325C;
                    case HOSTILE -> 0x4A2226;
                    default -> 0x7A5C3E;
                };
            }
        } else {
            baseRgb = switch (kind) {
                case HOSTILE -> {
                    boolean eye = v >= 0.62 && v <= 0.76
                            && ((u >= 0.25 && u <= 0.38) || (u >= 0.62 && u <= 0.75));
                    yield eye ? 0xFF4230 : 0xC8322A;
                }
                case PASSIVE -> v < 0.28 ? 0x8C6B4A : 0xDDB67C;
                case ITEM_OR_OTHER -> 0xF2CA4C;
                case PLAYER -> 0x2EA6F2;
                case COMPANION -> 0xE882C2;
            };
        }

        float faceShade = faceShadeMultiplier(hitFace);
        // Subtle crisp outline highlight along silhouette edges so entities stand out cleanly.
        boolean border = u < 0.08 || u > 0.92 || v < 0.04 || v > 0.96;
        float light = (0.48f + 0.52f * clamp01(dayFactor)) * faceShade * (border ? 1.08f : 1.0f);
        return scaleRgb(baseRgb, light);
    }

    /**
     * Projects an axis-aligned 3D bounding box into a clamped screen-space pixel rectangle
     * {@code [x0, y0, x1, y1]}, or returns {@code null} if completely behind or outside the viewport.
     */
    static int[] projectBoxBounds(
            EntityBox box,
            CameraBasis cam,
            double eyeX, double eyeY, double eyeZ,
            int width, int height
    ) {
        double[] xs = {box.minX(), box.maxX()};
        double[] ys = {box.minY(), box.maxY()};
        double[] zs = {box.minZ(), box.maxZ()};

        double sxMin = Double.POSITIVE_INFINITY;
        double syMin = Double.POSITIVE_INFINITY;
        double sxMax = Double.NEGATIVE_INFINITY;
        double syMax = Double.NEGATIVE_INFINITY;
        int frontCorners = 0;
        int behindCorners = 0;

        for (double cx : xs) {
            for (double cy : ys) {
                for (double cz : zs) {
                    double dx = cx - eyeX;
                    double dy = cy - eyeY;
                    double dz = cz - eyeZ;
                    double zCam = dx * cam.fwdX() + dy * cam.fwdY() + dz * cam.fwdZ();
                    if (zCam <= 0.05) {
                        behindCorners++;
                        continue;
                    }
                    frontCorners++;
                    double xCam = dx * cam.rightX() + dy * cam.rightY() + dz * cam.rightZ();
                    double yCam = dx * cam.upX() + dy * cam.upY() + dz * cam.upZ();

                    double ndcX = xCam / (zCam * cam.tanHalfH());
                    double ndcY = yCam / (zCam * cam.tanHalfV());
                    double px = (ndcX + 1.0) * 0.5 * width;
                    double py = (1.0 - ndcY) * 0.5 * height;
                    if (px < sxMin) sxMin = px;
                    if (py < syMin) syMin = py;
                    if (px > sxMax) sxMax = px;
                    if (py > syMax) syMax = py;
                }
            }
        }

        if (frontCorners == 0) {
            return null;
        }
        // If entity straddles the near plane (very close to Azy), expand conservatively to viewport.
        if (behindCorners > 0) {
            sxMin = 0;
            syMin = 0;
            sxMax = width;
            syMax = height;
        }
        int x0 = clampInt((int) Math.floor(sxMin) - 1, 0, width);
        int y0 = clampInt((int) Math.floor(syMin) - 1, 0, height);
        int x1 = clampInt((int) Math.ceil(sxMax) + 1, 0, width);
        int y1 = clampInt((int) Math.ceil(syMax) + 1, 0, height);
        if (x1 <= x0 || y1 <= y0) {
            return null;
        }
        return new int[]{x0, y0, x1, y1};
    }

    /**
     * Exact slab ray-vs-AABB intersection. Returns {@code {tEnter, hitFace}} or {@code null} on miss.
     */
    public static double[] intersectRayAabb(
            double ox, double oy, double oz,
            double dx, double dy, double dz,
            double minX, double minY, double minZ,
            double maxX, double maxY, double maxZ
    ) {
        double tMin = Double.NEGATIVE_INFINITY;
        double tMax = Double.POSITIVE_INFINITY;
        int hitFace = FACE_NORTH;

        // X slab
        if (Math.abs(dx) < 1e-9) {
            if (ox < minX || ox > maxX) return null;
        } else {
            double inv = 1.0 / dx;
            double t1 = (minX - ox) * inv;
            double t2 = (maxX - ox) * inv;
            int f1 = FACE_WEST;
            if (t1 > t2) {
                double tmp = t1;
                t1 = t2;
                t2 = tmp;
                f1 = FACE_EAST;
            }
            if (t1 > tMin) {
                tMin = t1;
                hitFace = f1;
            }
            if (t2 < tMax) {
                tMax = t2;
            }
            if (tMin > tMax) return null;
        }

        // Y slab
        if (Math.abs(dy) < 1e-9) {
            if (oy < minY || oy > maxY) return null;
        } else {
            double inv = 1.0 / dy;
            double t1 = (minY - oy) * inv;
            double t2 = (maxY - oy) * inv;
            int f1 = FACE_DOWN;
            if (t1 > t2) {
                double tmp = t1;
                t1 = t2;
                t2 = tmp;
                f1 = FACE_UP;
            }
            if (t1 > tMin) {
                tMin = t1;
                hitFace = f1;
            }
            if (t2 < tMax) {
                tMax = t2;
            }
            if (tMin > tMax) return null;
        }

        // Z slab
        if (Math.abs(dz) < 1e-9) {
            if (oz < minZ || oz > maxZ) return null;
        } else {
            double inv = 1.0 / dz;
            double t1 = (minZ - oz) * inv;
            double t2 = (maxZ - oz) * inv;
            int f1 = FACE_NORTH;
            if (t1 > t2) {
                double tmp = t1;
                t1 = t2;
                t2 = tmp;
                f1 = FACE_SOUTH;
            }
            if (t1 > tMin) {
                tMin = t1;
                hitFace = f1;
            }
            if (t2 < tMax) {
                tMax = t2;
            }
            if (tMin > tMax) return null;
        }

        if (tMax < 0.0) {
            return null;
        }
        double tHit = tMin >= 0.0 ? tMin : tMax;
        return new double[]{tHit, hitFace};
    }

    private static CrosshairHit traceCrosshair(
            VoxelWorld world,
            List<EntityBox> entities,
            double ox, double oy, double oz,
            double dx, double dy, double dz,
            double maxDist
    ) {
        int vx = floorInt(ox);
        int vy = floorInt(oy);
        int vz = floorInt(oz);
        int stepX = dx >= 0.0 ? 1 : -1;
        int stepY = dy >= 0.0 ? 1 : -1;
        int stepZ = dz >= 0.0 ? 1 : -1;

        double tDeltaX = Math.abs(dx) < 1e-9 ? 1e30 : Math.abs(1.0 / dx);
        double tMaxX = Math.abs(dx) < 1e-9 ? 1e30 : (dx > 0.0 ? (vx + 1.0 - ox) : (ox - vx)) * tDeltaX;
        double tDeltaY = Math.abs(dy) < 1e-9 ? 1e30 : Math.abs(1.0 / dy);
        double tMaxY = Math.abs(dy) < 1e-9 ? 1e30 : (dy > 0.0 ? (vy + 1.0 - oy) : (oy - vy)) * tDeltaY;
        double tDeltaZ = Math.abs(dz) < 1e-9 ? 1e30 : Math.abs(1.0 / dz);
        double tMaxZ = Math.abs(dz) < 1e-9 ? 1e30 : (dz > 0.0 ? (vz + 1.0 - oz) : (oz - vz)) * tDeltaZ;

        String firstBlockId = "minecraft:air";
        String firstColorIt = "cielo";
        double firstDist = maxDist;
        boolean hitFirst = false;
        boolean firstWasGlass = false;

        String behindBlockId = null;
        String behindColorIt = null;
        double behindDist = maxDist;
        double opaqueLimit = maxDist;

        int minY = world.minY();
        int maxY = world.maxY();
        int maxSteps = (int) Math.ceil(maxDist * 3.0) + 8;

        for (int step = 0; step < maxSteps; step++) {
            double t;
            if (tMaxX <= tMaxY && tMaxX <= tMaxZ) {
                t = tMaxX;
                tMaxX += tDeltaX;
                vx += stepX;
            } else if (tMaxY <= tMaxZ) {
                t = tMaxY;
                tMaxY += tDeltaY;
                vy += stepY;
            } else {
                t = tMaxZ;
                tMaxZ += tDeltaZ;
                vz += stepZ;
            }
            if (t > maxDist) {
                break;
            }
            if (vy < minY || vy >= maxY) {
                if ((vy < minY && stepY < 0) || (vy >= maxY && stepY > 0)) {
                    break;
                }
                continue;
            }
            VoxelMaterial mat = world.sampleBlock(vx, vy, vz);
            if (mat == null) {
                break;
            }
            if (mat.isAir()) {
                continue;
            }
            boolean isGlass = mat.surfaceKind() == SurfaceKind.GLASS
                    || mat.surfaceKind() == SurfaceKind.STAINED_GLASS;
            if (!hitFirst) {
                hitFirst = true;
                firstBlockId = mat.blockId();
                firstColorIt = CompanionWorldQuery.describeBlockColorIt(mat.blockId(), mat.mapColorRgb());
                firstDist = t;
                firstWasGlass = isGlass;
                if (!mat.isTranslucent()) {
                    opaqueLimit = t;
                    break;
                }
            } else if (firstWasGlass && !isGlass) {
                behindBlockId = mat.blockId();
                behindColorIt = CompanionWorldQuery.describeBlockColorIt(mat.blockId(), mat.mapColorRgb());
                behindDist = t;
                if (!mat.isTranslucent()) {
                    opaqueLimit = t;
                    break;
                }
            } else if (!mat.isTranslucent()) {
                opaqueLimit = t;
                break;
            }
        }

        String hitEntName = null;
        String hitEntType = null;
        double hitEntDist = opaqueLimit;
        for (EntityBox box : entities) {
            double[] eh = intersectRayAabb(
                    ox, oy, oz, dx, dy, dz,
                    box.minX(), box.minY(), box.minZ(),
                    box.maxX(), box.maxY(), box.maxZ());
            if (eh != null && eh[0] > 0.05 && eh[0] < hitEntDist) {
                hitEntDist = eh[0];
                hitEntName = box.name();
                hitEntType = box.entityType();
            }
        }

        return new CrosshairHit(
                firstBlockId, firstColorIt, firstDist,
                behindBlockId, behindColorIt, behindDist,
                hitEntName, hitEntType, hitEntDist);
    }

    // =========================================================================
    // 4. Pure-Java Unit-Testable Math, Sky, Shading & JPEG Helpers
    // =========================================================================

    /**
     * Builds an orthonormal camera basis for Minecraft's yaw/pitch convention.
     */
    public static CameraBasis buildCameraBasis(
            float yawDeg,
            float pitchDeg,
            float verticalFovDeg,
            int width,
            int height
    ) {
        double safeFov = Math.max(20.0, Math.min(140.0, Float.isFinite(verticalFovDeg) ? verticalFovDeg : DEFAULT_FOV_DEG));
        int safeW = Math.max(1, width);
        int safeH = Math.max(1, height);

        double yawRad = Math.toRadians(Float.isFinite(yawDeg) ? yawDeg : 0.0);
        double pitchRad = Math.toRadians(clampFloat(Float.isFinite(pitchDeg) ? pitchDeg : 0.0f, -89.5f, 89.5f));

        double sinY = Math.sin(yawRad);
        double cosY = Math.cos(yawRad);
        double sinP = Math.sin(pitchRad);
        double cosP = Math.cos(pitchRad);

        // Minecraft forward vector: yaw=0 -> +Z, yaw=-90 -> +X, yaw=90 -> -X, pitch=+90 -> -Y.
        double fwdX = -sinY * cosP;
        double fwdY = -sinP;
        double fwdZ = cosY * cosP;

        // Singularity-free right = normalize(cross(forward, worldUp))
        double rightX = -cosY;
        double rightY = 0.0;
        double rightZ = -sinY;

        // Orthonormal up = cross(right, forward)
        double upX = rightY * fwdZ - rightZ * fwdY;
        double upY = rightZ * fwdX - rightX * fwdZ;
        double upZ = rightX * fwdY - rightY * fwdX;

        double tanHalfV = Math.tan(Math.toRadians(safeFov) * 0.5);
        double tanHalfH = tanHalfV * ((double) safeW / (double) safeH);
        return new CameraBasis(fwdX, fwdY, fwdZ, rightX, rightY, rightZ, upX, upY, upZ, tanHalfH, tanHalfV);
    }

    /**
     * Pure-Java helper: computes the normalized 3D world-space ray direction {@code {dx, dy, dz}}
     * for viewport pixel {@code (px, py)} in a {@code width x height} frame.
     */
    public static double[] computeRayDir(
            float yawDeg,
            float pitchDeg,
            float fovDeg,
            int px,
            int py,
            int width,
            int height
    ) {
        CameraBasis cam = buildCameraBasis(yawDeg, pitchDeg, fovDeg, width, height);
        double ndcX = ((px + 0.5) / Math.max(1, width)) * 2.0 - 1.0;
        double ndcY = 1.0 - ((py + 0.5) / Math.max(1, height)) * 2.0;

        double rx = cam.fwdX() + cam.rightX() * (ndcX * cam.tanHalfH()) + cam.upX() * (ndcY * cam.tanHalfV());
        double ry = cam.fwdY() + cam.rightY() * (ndcX * cam.tanHalfH()) + cam.upY() * (ndcY * cam.tanHalfV());
        double rz = cam.fwdZ() + cam.rightZ() * (ndcX * cam.tanHalfH()) + cam.upZ() * (ndcY * cam.tanHalfV());
        double invLen = 1.0 / Math.sqrt(rx * rx + ry * ry + rz * rz);
        return new double[]{rx * invLen, ry * invLen, rz * invLen};
    }

    /**
     * Pure-Java helper: computes the sky/horizon RGB color for a ray direction, overworld clock
     * time, weather levels, and dimension ID ({@code overworld}, {@code the_nether},
     * {@code the_end}, {@code latexcraft:latex_dimension}).
     */
    public static int computeSkyRgb(
            double rayDirX,
            double rayDirY,
            double rayDirZ,
            long overworldClockTime,
            float rainLevel,
            float thunderLevel,
            String dimensionId
    ) {
        double len = Math.sqrt(rayDirX * rayDirX + rayDirY * rayDirY + rayDirZ * rayDirZ);
        double dx = len > 1e-9 ? rayDirX / len : 0.0;
        double dy = len > 1e-9 ? rayDirY / len : 0.0;
        double dz = len > 1e-9 ? rayDirZ / len : 1.0;
        SkyParams sky = SkyParams.from(overworldClockTime, rainLevel, thunderLevel, dimensionId);
        return computeSkyRgbFast(dx, dy, dz, sky);
    }

    private static int computeSkyRgbFast(double dx, double dy, double dz, SkyParams sky) {
        int base;
        if (dy >= 0.0) {
            float t = (float) Math.pow(clamp01(dy), 0.55);
            base = lerpRgb(sky.horizonRgb, sky.zenithRgb, t);
        } else {
            float t = (float) Math.pow(clamp01(-dy), 0.65);
            base = lerpRgb(sky.horizonRgb, sky.nadirRgb, t);
        }

        if (sky.dimKind == DimKind.OVERWORLD) {
            // Subtle high cloud band during day/twilight so outdoor sky reads immediately.
            if (dy > 0.10 && dy < 0.62 && sky.dayFactor > 0.12f) {
                double cx = (dx / (dy + 0.18)) * 1.4;
                double cz = (dz / (dy + 0.18)) * 1.4;
                double wave = Math.sin(cx * 1.7 + 0.4) * Math.cos(cz * 1.5 - 0.3)
                        + 0.5 * Math.sin(cx * 3.3 - cz * 2.7);
                if (wave > 0.38) {
                    float cloudAmt = clamp01((float) ((wave - 0.38) * 0.65))
                            * (1.0f - Math.abs((float) dy - 0.32f) * 2.2f)
                            * sky.dayFactor * (1.0f - 0.5f * sky.thunderLevel);
                    if (cloudAmt > 0.01f) {
                        int cloudRgb = sky.rainLevel > 0.3f ? 0x9CA4B0 : 0xF5F8FF;
                        base = lerpRgb(base, cloudRgb, clamp01(cloudAmt * 0.68f));
                    }
                }
            }
            // Sun disc during clear/partly-clear day, pale moon disc at night.
            if (sky.rainLevel < 0.75f) {
                double sunDot = dx * sky.sunX + dy * sky.sunY + dz * sky.sunZ;
                if (sky.sunY > -0.15 && sunDot > 0.985) {
                    float disc = clamp01((float) ((sunDot - 0.985) / 0.012)) * (1.0f - sky.rainLevel);
                    base = lerpRgb(base, 0xFFF8D0, disc);
                } else if (sky.sunY < 0.10 && (-sunDot) > 0.990) {
                    float moon = clamp01((float) (((-sunDot) - 0.990) / 0.008)) * (1.0f - sky.rainLevel);
                    base = lerpRgb(base, 0xD8E4FF, moon * 0.85f);
                }
            }
        } else if (sky.dimKind == DimKind.END && dy > 0.05) {
            // Subtle End void stars.
            int h = hash3(floorInt(dx * 64.0), floorInt(dy * 64.0), floorInt(dz * 64.0));
            if ((h & 0xFF) > 250) {
                base = lerpRgb(base, 0xD4B8FF, 0.55f);
            }
        }
        return base;
    }

    /**
     * Pure-Java helper: classifies a block ID + map color + light emission into a precomputed
     * {@link VoxelMaterial} with cached RGB colors and texture flags.
     */
    public static VoxelMaterial classifyBlockMaterial(String blockId, int mapColorRgb, int lightEmission) {
        String low = blockId == null ? "" : blockId.trim().toLowerCase(Locale.ROOT);
        int colon = low.indexOf(':');
        String path = colon >= 0 ? low.substring(colon + 1) : low;

        if (path.isEmpty() || "air".equals(path) || "cave_air".equals(path) || "void_air".equals(path)
                || "barrier".equals(path) || "light".equals(path) || "structure_void".equals(path)) {
            return AIR_MATERIAL;
        }

        SurfaceKind kind;
        float opacity = 1.0f;
        int effEmission = Math.max(0, lightEmission);

        if (path.contains("water") || path.contains("bubble_column")) {
            kind = SurfaceKind.WATER;
            opacity = 0.52f;
        } else if (path.contains("stained_glass") || path.contains("tinted_glass")) {
            kind = SurfaceKind.STAINED_GLASS;
            opacity = 0.34f;
        } else if (path.contains("glass")) {
            kind = SurfaceKind.GLASS;
            opacity = 0.18f;
        } else if (path.contains("ice") && !path.contains("packed_ice") && !path.contains("blue_ice")) {
            kind = SurfaceKind.ICE;
            opacity = 0.44f;
        } else if (path.contains("portal") || path.contains("slime_block") || path.contains("honey_block")) {
            kind = SurfaceKind.TRANSLUCENT;
            opacity = 0.48f;
            if (path.contains("portal")) {
                effEmission = Math.max(effEmission, 11);
            }
        } else if (path.contains("torch") && !path.contains("torchflower")) {
            kind = SurfaceKind.TORCH;
            effEmission = Math.max(effEmission, 14);
        } else if (path.contains("glowstone") || path.contains("lava") || path.contains("lantern")
                || path.contains("shroomlight") || path.contains("jack_o_lantern")
                || path.contains("redstone_lamp") || path.contains("campfire")
                || path.contains("fire") || path.contains("beacon") || path.contains("end_rod")
                || path.contains("magma") || effEmission >= 8) {
            kind = SurfaceKind.EMISSIVE;
            effEmission = Math.max(effEmission, 12);
        } else if (path.equals("grass_block") || path.equals("mycelium") || path.equals("podzol")) {
            kind = SurfaceKind.GRASS_BLOCK;
        } else if (path.contains("leaves") || path.contains("foliage") || path.contains("azalea")
                || path.contains("blossom") || path.contains("vine") || path.contains("moss_carpet")) {
            kind = SurfaceKind.LEAVES;
        } else if (path.contains("short_grass") || path.contains("tall_grass") || path.contains("fern")
                || path.contains("sapling") || path.contains("dandelion") || path.contains("poppy")
                || path.contains("orchid") || path.contains("tulip") || path.contains("daisy")
                || path.contains("flower") || path.contains("peony") || path.contains("lilac")
                || path.contains("rose_bush") || path.contains("sunflower") || path.contains("cornflower")
                || path.contains("allium") || path.contains("bluet")) {
            kind = SurfaceKind.SPARSE_PLANT;
        } else if (path.contains("log") || path.contains("_wood") || path.contains("_stem")
                || path.contains("hyphae") || path.contains("bark") || path.contains("bamboo_block")) {
            kind = SurfaceKind.LOG;
        } else if (path.contains("planks") || path.contains("chest") || path.contains("barrel")
                || path.contains("crafting_table") || path.contains("bookshelf")
                || path.contains("door") || path.contains("trapdoor") || path.contains("fence")
                || path.contains("sign")) {
            kind = SurfaceKind.PLANKS;
        } else if (path.contains("brick") || path.contains("cobble") || path.contains("tiles")
                || path.contains("masonry")) {
            kind = SurfaceKind.BRICK;
        } else if (path.contains("_ore") || path.startsWith("ore_") || path.contains("ancient_debris")) {
            kind = SurfaceKind.STONE_ORE;
        } else if (low.startsWith("create:") || low.startsWith("ae2:") || low.startsWith("refinedstorage:")
                || low.startsWith("xenoflux:") || low.startsWith("mekanism:")
                || path.contains("furnace") || path.contains("terminal") || path.contains("grid")
                || path.contains("controller") || path.contains("drive") || path.contains("machine")
                || path.contains("anvil") || path.contains("hopper") || path.contains("dispenser")) {
            kind = SurfaceKind.MACHINE;
        } else {
            kind = SurfaceKind.OPAQUE_DEFAULT;
        }

        int topRgb = resolveBlockBaseRgb(low, mapColorRgb, FACE_UP);
        int sideRgb = resolveBlockBaseRgb(low, mapColorRgb, FACE_NORTH);
        int accentRgb = kind == SurfaceKind.STONE_ORE ? resolveOreFleckRgb(low) : topRgb;
        int flags = 0;
        if (path.contains("chest")) flags |= FLAG_CHEST;
        if (path.contains("terminal") || path.contains("grid") || path.contains("controller")) flags |= FLAG_TERMINAL;
        if (path.contains("furnace")) flags |= FLAG_FURNACE;
        if (path.contains("birch")) flags |= FLAG_BIRCH;
        if (path.equals("mycelium")) flags |= FLAG_MYCELIUM;
        if (path.equals("podzol")) flags |= FLAG_PODZOL;
        if (path.contains("deepslate")) flags |= FLAG_DEEPSLATE;

        return new VoxelMaterial(low, mapColorRgb, effEmission, kind, opacity, topRgb, sideRgb, accentRgb, flags);
    }

    /**
     * Pure-Java helper: resolves a rich RGB base color combining {@code MapColor.col} and
     * modded/vanilla block ID color hints (cherry/sakura pink, jacaranda/latex purple, autumn
     * orange/red, water blue, glass tint, emissive glowstone/lava/torches, wood/foliage hues).
     */
    public static int resolveBlockBaseRgb(String blockId, int mapColorRgb, int faceDir) {
        String low = blockId == null ? "" : blockId.trim().toLowerCase(Locale.ROOT);
        int colon = low.indexOf(':');
        String path = colon >= 0 ? low.substring(colon + 1) : low;
        int mapRgb = mapColorRgb & 0x00FFFFFF;

        // Water, lava, fire, glass, emissive specials first.
        if (path.contains("water") || path.contains("bubble_column")) {
            return 0x2B74D8;
        }
        if (path.contains("lava") || path.contains("fire") || path.contains("campfire")) {
            return path.contains("soul") ? 0x38D8E8 : 0xF86C1C;
        }
        if (path.contains("glowstone") || path.contains("shroomlight") || path.contains("jack_o_lantern")) {
            return 0xF6D262;
        }
        if (path.contains("sea_lantern") || path.contains("beacon")) {
            return 0xA8E8E2;
        }
        if (path.contains("torch") && !path.contains("torchflower")) {
            return path.contains("soul") ? 0x4CE4F2 : (path.contains("redstone") ? 0xF03828 : 0xFFB842);
        }
        if (path.contains("lantern")) {
            return path.contains("soul") ? 0x48DCE8 : 0xF5B848;
        }
        if (path.contains("glass")) {
            if (path.contains("pink") || path.contains("cherry")) return 0xF29EC2;
            if (path.contains("purple") || path.contains("magenta")) return 0xA864D8;
            if (path.contains("blue") || path.contains("cyan")) return 0x56A4E8;
            if (path.contains("red")) return 0xD84848;
            if (path.contains("orange")) return 0xE89238;
            if (path.contains("yellow")) return 0xECD652;
            if (path.contains("green") || path.contains("lime")) return 0x5EC458;
            if (path.contains("black") || path.contains("gray") || path.contains("tinted")) return 0x3A424E;
            return 0xCBE8F6; // Clear glass sky-white sheen
        }

        // Grass block: lush green top, warm dirt sides/bottom (green overhang added in shadeBlockRgb).
        if (path.equals("grass_block")) {
            return faceDir == FACE_UP ? 0x5CA83C : 0x8A6340;
        }
        if (path.equals("mycelium")) {
            return faceDir == FACE_UP ? 0x7E6A7C : 0x846042;
        }
        if (path.equals("podzol")) {
            return faceDir == FACE_UP ? 0x6E4C28 : 0x846042;
        }

        // High-confidence modded & vanilla tree/foliage/biome color cues.
        boolean isLog = path.contains("log") || path.contains("_wood") || path.contains("bark");
        boolean isPlanks = path.contains("planks") || path.contains("door") || path.contains("fence")
                || path.contains("stairs") || path.contains("slab");

        if (path.contains("cherry") || path.contains("sakura") || path.contains("peach_leaves")
                || path.contains("pink_blossom") || path.contains("pink_petals")) {
            if (isLog) return 0x4A2B36;
            if (isPlanks) return 0xDF9EA8;
            return 0xF49AC0; // Vivid sakura pink
        }
        if (path.contains("pink") || path.contains("peony") || path.contains("blossom")
                || path.contains("flowering_azalea")) {
            return 0xEE8BB6;
        }
        if (path.contains("jacaranda") || path.contains("lavender") || path.contains("wisteria")
                || path.contains("lilac")) {
            if (isLog) return 0x5B4B6B;
            return 0xA070DC; // Vivid jacaranda lavender-purple
        }
        if (path.contains("latex")) {
            if (path.contains("white") || path.contains("pale")) return 0xE6DCF2;
            if (path.contains("dark") || path.contains("black")) return 0x3A244A;
            if (path.contains("crystal") || path.contains("stalactite") || path.contains("glow")) return 0xB87AF0;
            return 0x824EC2; // Signature LatexCraft purple
        }
        if (path.contains("purple") || path.contains("violet") || path.contains("amethyst")
                || path.contains("purpur") || path.contains("chorus")) {
            return 0x8B58C8;
        }
        if (path.contains("red_maple") || path.contains("maple_red") || path.contains("crimson")
                || path.contains("scarlet") || path.contains("poppy") || path.contains("nether_wart")) {
            return isLog ? 0x6E2634 : 0xCC3430;
        }
        if (path.contains("orange_maple") || path.contains("autumn") || path.contains("maple")
                || path.contains("amber") || path.contains("pumpkin") || path.contains("orange_")) {
            return isLog ? 0x6E482C : 0xE4822C;
        }
        if (path.contains("magic_leaves") || path.contains("blue_leaves") || path.contains("azure")) {
            return 0x4A88E0;
        }
        if (path.contains("warped")) {
            return 0x209B8C;
        }
        if (path.contains("birch")) {
            if (isLog) return 0xE8E4DC;
            if (isPlanks) return 0xD6C494;
            return 0x6BA446;
        }
        if (path.contains("spruce") || path.contains("pine") || path.contains("fir")
                || path.contains("dark_oak") || path.contains("redwood") || path.contains("cypress")) {
            if (isLog) return 0x422E1E;
            if (isPlanks) return 0x6C4E30;
            return 0x32623A;
        }
        if (path.contains("oak_leaves") || path.contains("jungle_leaves") || path.contains("mangrove_leaves")
                || path.contains("acacia_leaves") || path.contains("willow_leaves") || path.contains("leaves")
                || path.contains("foliage")) {
            if (mapRgb != 0 && !isNeutralGray(mapRgb)) {
                return boostSaturationIfDull(mapRgb);
            }
            return 0x4A9A38;
        }
        if (path.contains("chest") || path.contains("barrel")) {
            return 0xB6803A;
        }
        if (path.contains("crafting_table")) {
            return faceDir == FACE_UP ? 0xC49456 : 0xA8763C;
        }
        if (path.contains("terminal") || path.contains("crafting_grid") || path.contains("grid")) {
            return 0x3C6E88;
        }
        if (low.startsWith("create:") && (path.contains("brass") || path.contains("blaze"))) {
            return 0xD8A846;
        }
        if (path.contains("copper")) {
            if (path.contains("oxidized")) return 0x4EA288;
            if (path.contains("weathered")) return 0x649A74;
            return 0xC86E48;
        }
        if (path.contains("snow")) {
            return 0xF0F6FA;
        }
        if (path.contains("sand") && !path.contains("soul")) {
            return path.contains("red") ? 0xC46834 : 0xE2D396;
        }

        // Fall back to Minecraft's real MapColor.col whenever non-zero.
        if (mapRgb != 0) {
            return mapRgb;
        }

        // Sensible semantic fallback when MapColor is NONE (0).
        if (path.contains("short_grass") || path.contains("tall_grass") || path.contains("fern")
                || path.contains("sapling") || path.contains("moss") || path.contains("bamboo")) {
            return 0x52A238;
        }
        if (path.contains("dandelion") || path.contains("sunflower") || path.contains("yellow")) {
            return 0xF2D238;
        }
        if (path.contains("red") || path.contains("rose")) {
            return 0xD43838;
        }
        if (path.contains("blue") || path.contains("orchid") || path.contains("cornflower")) {
            return 0x4A86E8;
        }
        if (path.contains("white") || path.contains("daisy") || path.contains("lily")) {
            return 0xEEF0F2;
        }
        if (isLog) return 0x6A4E32;
        if (isPlanks) return 0xB89056;
        if (path.contains("dirt") || path.contains("mud")) return 0x866043;
        return 0x888E96;
    }

    /**
     * Pure-Java helper: shades a block face with Minecraft cardinal face shading, block/sky/emissive
     * lighting, and procedural micro-texture detail (bricks, planks, bark, leaves, grass overhang,
     * water ripples, glass frame, stone/ore speckles, machine bevels) for genuine 3D depth.
     */
    public static int shadeBlockRgb(
            String blockId,
            int mapColorRgb,
            int faceDir,
            double u,
            double v,
            int bx,
            int by,
            int bz,
            int blockLight,
            int skyLight,
            int lightEmission,
            float dayFactor
    ) {
        VoxelMaterial mat = classifyBlockMaterial(blockId, mapColorRgb, lightEmission);
        return shadeMaterialRgb(mat, faceDir, u, v, bx, by, bz, blockLight, skyLight, dayFactor);
    }

    /**
     * Zero-allocation per-pixel block shader using precomputed {@link VoxelMaterial} fields.
     */
    private static int shadeMaterialRgb(
            VoxelMaterial mat,
            int faceDir,
            double u,
            double v,
            int bx,
            int by,
            int bz,
            int blockLight,
            int skyLight,
            float dayFactor
    ) {
        int baseRgb = faceDir == FACE_UP ? mat.baseRgbTop() : mat.baseRgbSide();
        int flags = mat.styleFlags();
        int lightEmission = mat.lightEmission();
        double cu = clamp01(u);
        double cv = clamp01(v);
        int tx = Math.min(15, (int) (cu * 16.0));
        int ty = Math.min(15, (int) (cv * 16.0));

        float patternMod = 1.0f;
        int rgb = baseRgb;

        switch (mat.surfaceKind()) {
            case GRASS_BLOCK -> {
                if (faceDir == FACE_UP) {
                    int h = hash3(bx * 16 + tx, by, bz * 16 + ty);
                    patternMod = 0.88f + ((h & 0x1F) / 31.0f) * 0.22f;
                } else if (faceDir != FACE_DOWN) {
                    // Iconic grass rim hanging over top of dirt side face.
                    int jagged = 11 + (hash3(bx * 16 + tx, by, bz) & 3);
                    if (ty >= jagged) {
                        rgb = (flags & FLAG_MYCELIUM) != 0 ? 0x7E6A7C
                                : ((flags & FLAG_PODZOL) != 0 ? 0x6E4C28 : 0x5CA83C);
                        patternMod = 0.92f + ((hash3(tx, ty, bx ^ bz) & 0xF) / 15.0f) * 0.16f;
                    } else {
                        int h = hash3(bx * 16 + tx, by * 16 + ty, bz);
                        patternMod = 0.85f + ((h & 0x1F) / 31.0f) * 0.26f;
                    }
                } else {
                    int h = hash3(bx * 16 + tx, by, bz * 16 + ty);
                    patternMod = 0.86f + ((h & 0xF) / 15.0f) * 0.22f;
                }
            }
            case LEAVES -> {
                // Organic dappled 8x8 leaf cluster contrast (gives fluffy 3D canopy texture).
                int cellX = tx >> 1;
                int cellY = ty >> 1;
                int h = hash3(bx * 8 + cellX, by * 8 + cellY, bz * 8 + (faceDir & 7));
                float n = (h & 0x3F) / 63.0f;
                patternMod = n < 0.22f ? 0.72f : (n > 0.78f ? 1.16f : 0.90f + n * 0.22f);
            }
            case BRICK -> {
                // Staggered brick courses with recessed mortar seams.
                int row = ty / 4;
                boolean horizMortar = (ty % 4) == 0;
                int shiftedX = (tx + ((row & 1) * 4)) & 7;
                boolean vertMortar = shiftedX == 0;
                if (horizMortar || vertMortar) {
                    patternMod = 0.68f;
                } else {
                    int h = hash3(bx * 4 + (tx >> 2), by * 4 + row, bz * 4 + (faceDir & 3));
                    patternMod = 0.90f + ((h & 0x1F) / 31.0f) * 0.20f;
                }
            }
            case PLANKS -> {
                // 4 horizontal wooden planks per block + fine grain + chest latch accent.
                if ((flags & FLAG_CHEST) != 0 && faceDir != FACE_UP && faceDir != FACE_DOWN
                        && tx >= 6 && tx <= 9 && ty >= 8 && ty <= 11) {
                    rgb = 0xD8DCE4; // Metallic chest latch
                    patternMod = 1.05f;
                } else {
                    boolean seam = (ty % 4) == 0;
                    int plankRow = ty / 4;
                    int jointX = (hash3(bx, by * 4 + plankRow, bz) & 7) + 4;
                    boolean endSeam = tx == jointX;
                    if (seam || endSeam) {
                        patternMod = 0.74f;
                    } else {
                        int grain = hash3(bx * 16 + (tx >> 1), by * 16 + ty, bz + plankRow) & 0xF;
                        patternMod = 0.92f + (grain / 15.0f) * 0.16f;
                    }
                }
            }
            case LOG -> {
                if (faceDir == FACE_UP || faceDir == FACE_DOWN) {
                    // Concentric wood rings on cut log end.
                    double du = cu - 0.5;
                    double dv = cv - 0.5;
                    double dist = Math.sqrt(du * du + dv * dv);
                    if (dist < 0.36) {
                        rgb = lerpRgb(rgb, 0xC8A472, 0.65f);
                        patternMod = ((int) (dist * 18.0) & 1) == 0 ? 0.90f : 1.06f;
                    } else {
                        patternMod = 0.80f;
                    }
                } else if ((flags & FLAG_BIRCH) != 0) {
                    // Iconic birch dark horizontal knots on white bark.
                    int h = hash3(bx * 4 + (tx >> 2), by * 16 + ty, bz * 4 + faceDir);
                    patternMod = (h & 0x1F) < 4 ? 0.32f : 0.94f + ((h & 7) / 7.0f) * 0.10f;
                } else {
                    // Vertical bark ridges.
                    int stripe = hash3(bx * 16 + tx, by * 4 + (ty >> 2), bz + faceDir) & 0xF;
                    patternMod = 0.80f + (stripe / 15.0f) * 0.32f;
                }
            }
            case STONE_ORE -> {
                int h = hash3(bx * 8 + (tx >> 1), by * 8 + (ty >> 1), bz);
                if ((h & 0x1F) < 4) {
                    // Bright ore fleck inside stone matrix.
                    rgb = mat.accentRgb();
                    patternMod = 1.18f;
                } else {
                    rgb = (flags & FLAG_DEEPSLATE) != 0 ? 0x4E5058 : 0x7E8288;
                    patternMod = 0.88f + ((h & 0xF) / 15.0f) * 0.20f;
                }
            }
            case MACHINE -> {
                boolean border = tx == 0 || tx == 15 || ty == 0 || ty == 15;
                boolean innerScreen = tx >= 3 && tx <= 12 && ty >= 4 && ty <= 11;
                if (border) {
                    patternMod = 0.72f;
                } else if (innerScreen && (flags & FLAG_TERMINAL) != 0) {
                    rgb = 0x52D8F2; // Glowing AE2/RS2 terminal screen
                    patternMod = 1.12f;
                } else if (innerScreen && (flags & FLAG_FURNACE) != 0 && faceDir != FACE_UP && faceDir != FACE_DOWN) {
                    rgb = 0x2A2424;
                    patternMod = 0.90f;
                } else {
                    int h = hash3(bx * 8 + (tx >> 1), by * 8 + (ty >> 1), bz);
                    patternMod = 0.92f + ((h & 0xF) / 15.0f) * 0.14f;
                }
            }
            case GLASS, STAINED_GLASS -> {
                boolean border = cu < 0.07 || cu > 0.93 || cv < 0.07 || cv > 0.93;
                boolean glint = Math.abs((cu - cv) - 0.18) < 0.055 || Math.abs((cu - cv) + 0.30) < 0.035;
                if (border) {
                    rgb = lerpRgb(rgb, 0xFFFFFF, 0.55f);
                    patternMod = 1.08f;
                } else if (glint) {
                    rgb = lerpRgb(rgb, 0xFFFFFF, 0.48f);
                    patternMod = 1.10f;
                } else {
                    patternMod = 0.96f;
                }
            }
            case WATER -> {
                double ripple = Math.sin((bx + cu) * 3.8 + (bz + cv) * 2.9)
                        * Math.cos((bz + cv) * 4.1 - (bx + cu) * 1.7);
                patternMod = 0.90f + (float) (ripple * 0.12);
            }
            case EMISSIVE, TORCH -> {
                if (mat.surfaceKind() == SurfaceKind.TORCH && faceDir != FACE_UP && cv < 0.50) {
                    rgb = 0x7A5432; // Wooden torch handle
                    patternMod = 0.95f;
                } else {
                    int h = hash3(bx * 8 + (tx >> 1), by * 8 + (ty >> 1), bz);
                    patternMod = 0.96f + ((h & 0xF) / 15.0f) * 0.14f;
                }
            }
            default -> {
                // Subtle voxel texture grain + faint 1px edge bevel so adjacent blocks stay legible.
                boolean edge = tx == 0 || tx == 15 || ty == 0 || ty == 15;
                int h = hash3(bx * 8 + (tx >> 1), by * 8 + (ty >> 1), bz * 8 + (faceDir & 7));
                patternMod = (0.91f + ((h & 0x1F) / 31.0f) * 0.16f) * (edge ? 0.93f : 1.0f);
            }
        }

        // Cardinal directional face shading + Minecraft light map approximation.
        float faceShade = faceShadeMultiplier(faceDir);
        int effBlockLight = Math.max(clampInt(blockLight, 0, 15), clampInt(lightEmission, 0, 15));
        int effSkyLight = clampInt(skyLight, 0, 15);

        float skyIntensity = (effSkyLight / 15.0f) * (0.20f + 0.80f * clamp01(dayFactor));
        float blockIntensity = effBlockLight / 15.0f;
        float lightLevel;
        if (mat.surfaceKind() == SurfaceKind.EMISSIVE || mat.surfaceKind() == SurfaceKind.TORCH || lightEmission >= 10) {
            lightLevel = 1.05f;
            faceShade = 0.88f + 0.12f * faceShade;
        } else {
            // Keep shadowed caves/interiors legible (min 0.24 ambient) while preserving clear contrast.
            lightLevel = 0.24f + 0.76f * Math.max(skyIntensity, blockIntensity);
        }

        float totalScale = patternMod * faceShade * lightLevel;
        int r = Math.round(((rgb >> 16) & 0xFF) * totalScale);
        int g = Math.round(((rgb >> 8) & 0xFF) * totalScale);
        int b = Math.round((rgb & 0xFF) * totalScale);

        // Warm orange-gold torchlight tint when block light dominates over daylight sky.
        if (blockIntensity > skyIntensity + 0.12f && mat.surfaceKind() != SurfaceKind.EMISSIVE) {
            float warm = (blockIntensity - skyIntensity) * 0.18f;
            r = Math.round(r * (1.0f + warm * 0.95f));
            g = Math.round(g * (1.0f + warm * 0.35f));
            b = Math.round(b * (1.0f - warm * 0.30f));
        }

        return packRgb(r, g, b);
    }

    /**
     * Convenience pure-Java overload for shading a block under full daylight at origin.
     */
    public static int shadeBlockRgb(
            String blockId,
            int mapColorRgb,
            int faceDir,
            double u,
            double v
    ) {
        return shadeBlockRgb(blockId, mapColorRgb, faceDir, u, v, 0, 64, 0, 0, 15, 0, 1.0f);
    }

    /**
     * Pure-Java headless-safe JPEG encoder from a packed {@code 0x00RRGGBB} pixel buffer.
     * Always produces valid {@code FF D8 ... FF D9} JPEG bytes in memory without touching disk.
     */
    public static byte[] encodeJpeg(int[] rgbPixels, int width, int height, float quality) throws IOException {
        if (width <= 0 || height <= 0) {
            throw new IllegalArgumentException("Invalid JPEG dimensions: " + width + "x" + height);
        }
        if (rgbPixels == null || rgbPixels.length < width * height) {
            throw new IllegalArgumentException("Pixel buffer too small for " + width + "x" + height);
        }
        BufferedImage image = new BufferedImage(width, height, BufferedImage.TYPE_INT_RGB);
        int[] dst = ((DataBufferInt) image.getRaster().getDataBuffer()).getData();
        int len = width * height;
        for (int i = 0; i < len; i++) {
            dst[i] = rgbPixels[i] & 0x00FFFFFF;
        }
        return encodeJpeg(image, quality);
    }

    /**
     * Pure-Java headless-safe JPEG encoder for a {@link BufferedImage}.
     */
    public static byte[] encodeJpeg(BufferedImage image, float quality) throws IOException {
        if (image == null) {
            throw new IllegalArgumentException("Image must not be null");
        }
        BufferedImage rgbImage = image;
        if (image.getType() != BufferedImage.TYPE_INT_RGB) {
            int w = image.getWidth();
            int h = image.getHeight();
            rgbImage = new BufferedImage(w, h, BufferedImage.TYPE_INT_RGB);
            int[] dst = ((DataBufferInt) rgbImage.getRaster().getDataBuffer()).getData();
            image.getRGB(0, 0, w, h, dst, 0, w);
            for (int i = 0; i < dst.length; i++) {
                dst[i] &= 0x00FFFFFF;
            }
        }

        Iterator<ImageWriter> writers = ImageIO.getImageWritersByFormatName("jpeg");
        if (!writers.hasNext()) {
            throw new IOException("No JPEG ImageWriter available");
        }
        ImageWriter writer = writers.next();
        ByteArrayOutputStream baos = new ByteArrayOutputStream(
                Math.max(4096, (rgbImage.getWidth() * rgbImage.getHeight()) / 5));
        try (MemoryCacheImageOutputStream ios = new MemoryCacheImageOutputStream(baos)) {
            writer.setOutput(ios);
            ImageWriteParam param = writer.getDefaultWriteParam();
            if (param.canWriteCompressed()) {
                param.setCompressionMode(ImageWriteParam.MODE_EXPLICIT);
                param.setCompressionQuality(normalizeQuality(quality));
            }
            writer.write(null, new IIOImage(rgbImage, null, null), param);
            ios.flush();
        } finally {
            writer.dispose();
        }
        return baos.toByteArray();
    }

    // =========================================================================
    // 5. ServerLevel Snapshotter (Chunk Sections, Light DataLayers & Entities)
    // =========================================================================

    private static List<EntityBox> captureNearbyEntities(
            ServerLevel level,
            OalgoCompanionEntity companion,
            Vec3 eye,
            double maxDist
    ) {
        AABB search = new AABB(
                eye.x - maxDist, Math.max(level.getMinY(), eye.y - maxDist), eye.z - maxDist,
                eye.x + maxDist, Math.min(level.getMaxY(), eye.y + maxDist), eye.z + maxDist);
        UUID selfId = companion.getUUID();
        List<Entity> raw = level.getEntities(companion, search,
                e -> e != null && e != companion && !selfId.equals(e.getUUID())
                        && e.isAlive() && !e.isRemoved() && !e.isInvisible());
        if (raw.isEmpty()) {
            return List.of();
        }
        raw.sort(Comparator.comparingDouble(e -> e.distanceToSqr(eye)));
        int limit = Math.min(raw.size(), 40);
        List<EntityBox> boxes = new ArrayList<>(limit);
        for (int i = 0; i < limit; i++) {
            Entity e = raw.get(i);
            AABB bb = e.getBoundingBox();
            if (bb == null) {
                continue;
            }
            EntityVisualKind kind;
            if (e instanceof Player) {
                kind = EntityVisualKind.PLAYER;
            } else if (e instanceof OalgoCompanionEntity) {
                kind = EntityVisualKind.COMPANION;
            } else if (e instanceof Enemy) {
                kind = EntityVisualKind.HOSTILE;
            } else if (e instanceof LivingEntity) {
                kind = EntityVisualKind.PASSIVE;
            } else {
                kind = EntityVisualKind.ITEM_OR_OTHER;
            }
            Identifier typeKey = BuiltInRegistries.ENTITY_TYPE.getKey(e.getType());
            String typeStr = typeKey != null ? typeKey.toString() : "unknown";
            String name = e.getName() != null ? e.getName().getString() : typeStr;
            boxes.add(new EntityBox(
                    bb.minX, bb.minY, bb.minZ,
                    bb.maxX, bb.maxY, bb.maxZ,
                    kind, name, typeStr));
        }
        return boxes;
    }

    /**
     * Thread-safe, read-only snapshot of loaded {@link LevelChunkSection}s and lighting
     * {@link DataLayer}s surrounding the companion eye. Never triggers chunk loading and never
     * calls back into {@link ServerLevel} from parallel raycast worker threads.
     */
    private static final class ServerChunkVoxelWorld implements VoxelWorld, BlockGetter {
        private final int minY;
        private final int maxY;
        private final int height;
        private final int minSectionY;
        private final int minChunkX;
        private final int minChunkZ;
        private final int chunkSpan;
        private final int minLightSecY;
        private final int lightSecSpan;
        private final boolean hasSkyLight;
        private final LevelChunkSection[][] chunkSections;
        private final int[] highestFilledSecY;
        private final DataLayer[] blockLightLayers;
        private final DataLayer[] skyLightLayers;

        private ServerChunkVoxelWorld(
                int minY,
                int maxY,
                int minSectionY,
                int minChunkX,
                int minChunkZ,
                int chunkSpan,
                int minLightSecY,
                int lightSecSpan,
                boolean hasSkyLight,
                LevelChunkSection[][] chunkSections,
                int[] highestFilledSecY,
                DataLayer[] blockLightLayers,
                DataLayer[] skyLightLayers
        ) {
            this.minY = minY;
            this.maxY = maxY;
            this.height = maxY - minY;
            this.minSectionY = minSectionY;
            this.minChunkX = minChunkX;
            this.minChunkZ = minChunkZ;
            this.chunkSpan = chunkSpan;
            this.minLightSecY = minLightSecY;
            this.lightSecSpan = lightSecSpan;
            this.hasSkyLight = hasSkyLight;
            this.chunkSections = chunkSections;
            this.highestFilledSecY = highestFilledSecY;
            this.blockLightLayers = blockLightLayers;
            this.skyLightLayers = skyLightLayers;
        }

        static ServerChunkVoxelWorld capture(
                ServerLevel level,
                double eyeX, double eyeY, double eyeZ,
                double maxDist,
                boolean hasSkyLight
        ) {
            int centerCx = floorInt(eyeX) >> 4;
            int centerCz = floorInt(eyeZ) >> 4;
            int chunkRadius = ((int) Math.ceil(maxDist) >> 4) + 1;
            int minCx = centerCx - chunkRadius;
            int minCz = centerCz - chunkRadius;
            int span = chunkRadius * 2 + 1;

            int minY = level.getMinY();
            int maxY = level.getMaxY();
            int minSecY = minY >> 4;
            int secCount = level.getSectionsCount();

            int eyeSecY = floorInt(eyeY) >> 4;
            int minLightSec = Math.max(minSecY - 1, eyeSecY - chunkRadius - 1);
            int maxLightSec = Math.min(minSecY + secCount, eyeSecY + chunkRadius + 1);
            int lightSpan = Math.max(1, maxLightSec - minLightSec + 1);

            LevelChunkSection[][] sectionsGrid = new LevelChunkSection[span * span][];
            int[] highestFilled = new int[span * span];
            Arrays.fill(highestFilled, minSecY - 1);
            DataLayer[] blockLights = new DataLayer[span * span * lightSpan];
            DataLayer[] skyLights = hasSkyLight ? new DataLayer[span * span * lightSpan] : null;

            ServerChunkCache chunkSource = level.getChunkSource();
            LevelLightEngine lightEngine = chunkSource.getLightEngine();
            LayerLightEventListener blockListener = lightEngine != null
                    ? lightEngine.getLayerListener(LightLayer.BLOCK) : null;
            LayerLightEventListener skyListener = (lightEngine != null && hasSkyLight)
                    ? lightEngine.getLayerListener(LightLayer.SKY) : null;

            for (int dz = 0; dz < span; dz++) {
                int cz = minCz + dz;
                int row = dz * span;
                for (int dx = 0; dx < span; dx++) {
                    int cx = minCx + dx;
                    int ci = row + dx;
                    LevelChunk chunk = chunkSource.getChunkNow(cx, cz);
                    if (chunk == null) {
                        continue;
                    }
                    LevelChunkSection[] secs = chunk.getSections();
                    sectionsGrid[ci] = secs;
                    int hiIdx = -1;
                    if (secs != null) {
                        for (int i = secs.length - 1; i >= 0; i--) {
                            if (secs[i] != null && !secs[i].hasOnlyAir()) {
                                hiIdx = i;
                                break;
                            }
                        }
                    }
                    highestFilled[ci] = hiIdx >= 0 ? (minSecY + hiIdx) : (minSecY - 1);

                    int lightBase = ci * lightSpan;
                    for (int sy = 0; sy < lightSpan; sy++) {
                        SectionPos sp = SectionPos.of(cx, minLightSec + sy, cz);
                        if (blockListener != null) {
                            blockLights[lightBase + sy] = blockListener.getDataLayerData(sp);
                        }
                        if (skyListener != null && skyLights != null) {
                            skyLights[lightBase + sy] = skyListener.getDataLayerData(sp);
                        }
                    }
                }
            }

            return new ServerChunkVoxelWorld(
                    minY, maxY, minSecY,
                    minCx, minCz, span,
                    minLightSec, lightSpan,
                    hasSkyLight,
                    sectionsGrid, highestFilled, blockLights, skyLights);
        }

        @Override
        public int minY() {
            return minY;
        }

        @Override
        public int maxY() {
            return maxY;
        }

        @Override
        public int getMinY() {
            return minY;
        }

        @Override
        public int getHeight() {
            return height;
        }

        @Override
        public BlockEntity getBlockEntity(BlockPos pos) {
            return null;
        }

        @Override
        public BlockState getBlockState(BlockPos pos) {
            LevelChunkSection sec = sectionAt(pos.getX(), pos.getY(), pos.getZ());
            if (sec == null || sec.hasOnlyAir()) {
                return Blocks.AIR.defaultBlockState();
            }
            return sec.getBlockState(pos.getX() & 15, pos.getY() & 15, pos.getZ() & 15);
        }

        @Override
        public FluidState getFluidState(BlockPos pos) {
            LevelChunkSection sec = sectionAt(pos.getX(), pos.getY(), pos.getZ());
            if (sec == null || !sec.hasFluid()) {
                return Fluids.EMPTY.defaultFluidState();
            }
            return sec.getFluidState(pos.getX() & 15, pos.getY() & 15, pos.getZ() & 15);
        }

        @Override
        public boolean isSectionAir(int x, int y, int z) {
            int cx = (x >> 4) - minChunkX;
            int cz = (z >> 4) - minChunkZ;
            if (cx < 0 || cx >= chunkSpan || cz < 0 || cz >= chunkSpan) {
                return false; // Let sampleBlock return null so ray stops at loaded chunk border.
            }
            LevelChunkSection[] secs = chunkSections[cz * chunkSpan + cx];
            if (secs == null) {
                return false;
            }
            int si = (y >> 4) - minSectionY;
            if (si < 0 || si >= secs.length) {
                return true;
            }
            LevelChunkSection sec = secs[si];
            return sec == null || sec.hasOnlyAir();
        }

        @Override
        public VoxelMaterial sampleBlock(int x, int y, int z) {
            int cx = (x >> 4) - minChunkX;
            int cz = (z >> 4) - minChunkZ;
            if (cx < 0 || cx >= chunkSpan || cz < 0 || cz >= chunkSpan) {
                return null;
            }
            LevelChunkSection[] secs = chunkSections[cz * chunkSpan + cx];
            if (secs == null) {
                return null;
            }
            int si = (y >> 4) - minSectionY;
            if (si < 0 || si >= secs.length) {
                return AIR_MATERIAL;
            }
            LevelChunkSection sec = secs[si];
            if (sec == null || sec.hasOnlyAir()) {
                return AIR_MATERIAL;
            }
            BlockState state = sec.getBlockState(x & 15, y & 15, z & 15);
            if (state.isAir()) {
                return AIR_MATERIAL;
            }
            return resolveBlockStateMaterial(state, this, x, y, z);
        }

        @Override
        public int blockLight(int x, int y, int z) {
            return sampleLightLayer(blockLightLayers, x, y, z, false);
        }

        @Override
        public int skyLight(int x, int y, int z) {
            if (!hasSkyLight || skyLightLayers == null) {
                return 0;
            }
            return sampleLightLayer(skyLightLayers, x, y, z, true);
        }

        private LevelChunkSection sectionAt(int x, int y, int z) {
            int cx = (x >> 4) - minChunkX;
            int cz = (z >> 4) - minChunkZ;
            if (cx < 0 || cx >= chunkSpan || cz < 0 || cz >= chunkSpan) {
                return null;
            }
            LevelChunkSection[] secs = chunkSections[cz * chunkSpan + cx];
            if (secs == null) {
                return null;
            }
            int si = (y >> 4) - minSectionY;
            if (si < 0 || si >= secs.length) {
                return null;
            }
            return secs[si];
        }

        private int sampleLightLayer(DataLayer[] layers, int x, int y, int z, boolean isSky) {
            int cx = (x >> 4) - minChunkX;
            int cz = (z >> 4) - minChunkZ;
            if (cx < 0 || cx >= chunkSpan || cz < 0 || cz >= chunkSpan) {
                return isSky ? 15 : 0;
            }
            int ci = cz * chunkSpan + cx;
            int worldSecY = y >> 4;
            int sy = worldSecY - minLightSecY;
            if (sy < 0 || sy >= lightSecSpan) {
                return isSky && worldSecY > highestFilledSecY[ci] ? 15 : 0;
            }
            DataLayer dl = layers[ci * lightSecSpan + sy];
            if (dl == null) {
                // In MC SkyLightEngine, null above the highest non-empty section means open sky (15).
                return isSky && worldSecY > highestFilledSecY[ci] ? 15 : 0;
            }
            // Note: do NOT skip when dl.isEmpty(), because homogenous DataLayer(15) has data == null
            // and dl.get(...) returns its defaultValue (15).
            return dl.get(x & 15, y & 15, z & 15);
        }
    }

    private static VoxelMaterial resolveBlockStateMaterial(
            BlockState state,
            BlockGetter getter,
            int x, int y, int z
    ) {
        VoxelMaterial cached = MATERIAL_CACHE.get(state);
        if (cached != null) {
            return cached;
        }
        if (state.getRenderShape() == RenderShape.INVISIBLE && state.getFluidState().isEmpty()) {
            return AIR_MATERIAL;
        }
        Block block = state.getBlock();
        Identifier key = BuiltInRegistries.BLOCK.getKey(block);
        String blockId = key != null ? key.toString() : "unknown";
        int mapCol = 0;
        try {
            mapCol = state.getMapColor(getter, new BlockPos(x, y, z)).col;
        } catch (Throwable ignored) {
        }
        int emission = 0;
        try {
            emission = state.getLightEmission();
        } catch (Throwable ignored) {
        }
        VoxelMaterial mat = classifyBlockMaterial(blockId, mapCol, emission);
        if (MATERIAL_CACHE.size() >= MAX_MATERIAL_CACHE_ENTRIES) {
            MATERIAL_CACHE.clear();
        }
        MATERIAL_CACHE.putIfAbsent(state, mat);
        return mat;
    }

    // =========================================================================
    // 6. Sky / Atmosphere Parameters & Utility Math
    // =========================================================================

    private enum DimKind {
        OVERWORLD,
        NETHER,
        END,
        LATEX
    }

    private record SkyParams(
            DimKind dimKind,
            boolean hasSkyLight,
            float dayFactor,
            float rainLevel,
            float thunderLevel,
            int zenithRgb,
            int horizonRgb,
            int nadirRgb,
            int fogRgb,
            double sunX,
            double sunY,
            double sunZ
    ) {
        static SkyParams from(long overworldClockTime, float rawRain, float rawThunder, String dimensionId) {
            float rain = clamp01(Float.isFinite(rawRain) ? rawRain : 0.0f);
            float thunder = clamp01(Float.isFinite(rawThunder) ? rawThunder : 0.0f);
            String dim = dimensionId == null ? "" : dimensionId.trim().toLowerCase(Locale.ROOT);

            if (dim.contains("nether")) {
                return new SkyParams(DimKind.NETHER, false, 0.45f, 0.0f, 0.0f,
                        0x330808, 0x621810, 0x240606, 0x4C120E, 0.0, -1.0, 0.0);
            }
            if (dim.contains("the_end") || dim.endsWith(":end")) {
                return new SkyParams(DimKind.END, false, 0.35f, 0.0f, 0.0f,
                        0x0A0714, 0x221536, 0x06040C, 0x1A102A, 0.0, -1.0, 0.0);
            }
            if (dim.contains("latex")) {
                int zenith = lerpRgb(0x281444, 0x1C102E, rain * 0.5f);
                int horizon = lerpRgb(0x6C3C92, 0x442860, rain * 0.5f);
                return new SkyParams(DimKind.LATEX, true, 0.72f, rain, thunder,
                        zenith, horizon, 0x1B0F2C, horizon, 0.0, 0.85, 0.52);
            }

            long dayTick = Math.floorMod(overworldClockTime, 24_000L);
            double sunAngleRad = (dayTick / 24_000.0) * (Math.PI * 2.0);
            double sunX = Math.cos(sunAngleRad);
            double sunY = Math.sin(sunAngleRad);
            double sunZ = 0.0;

            float dayFactor = clamp01((float) ((sunY + 0.22) / 0.52));
            float twilight = clamp01((float) (1.0 - Math.abs(sunY) / 0.32)) * (1.0f - rain * 0.75f);

            int zenith = lerpRgb(0x090E20, 0x68A4FF, dayFactor);
            int horizon = lerpRgb(0x16223C, 0xC4E0FC, dayFactor);
            if (twilight > 0.01f) {
                horizon = lerpRgb(horizon, 0xEC8646, twilight * 0.78f);
                zenith = lerpRgb(zenith, 0x4E5288, twilight * 0.35f);
            }
            if (rain > 0.01f) {
                int overcastZenith = lerpRgb(0x0E121C, 0x647080, dayFactor);
                int overcastHorizon = lerpRgb(0x181E28, 0x8692A2, dayFactor);
                zenith = lerpRgb(zenith, overcastZenith, rain * 0.82f);
                horizon = lerpRgb(horizon, overcastHorizon, rain * 0.82f);
            }
            if (thunder > 0.01f) {
                float dark = 1.0f - 0.45f * thunder;
                zenith = scaleRgb(zenith, dark);
                horizon = scaleRgb(horizon, dark);
            }
            int nadir = scaleRgb(horizon, 0.62f);
            float effectiveDay = dayFactor * (1.0f - 0.22f * rain) * (1.0f - 0.30f * thunder);

            return new SkyParams(DimKind.OVERWORLD, true, effectiveDay, rain, thunder,
                    zenith, horizon, nadir, horizon, sunX, sunY, sunZ);
        }
    }

    private static float faceShadeMultiplier(int faceDir) {
        return switch (faceDir) {
            case FACE_UP -> 1.00f;
            case FACE_DOWN -> 0.52f;
            case FACE_NORTH, FACE_SOUTH -> 0.82f;
            default -> 0.68f;
        };
    }

    private static float computeSurfaceAlpha(SurfaceKind kind, float baseOpacity, double u, double v) {
        if (kind == SurfaceKind.GLASS || kind == SurfaceKind.STAINED_GLASS) {
            boolean border = u < 0.07 || u > 0.93 || v < 0.07 || v > 0.93;
            if (border) {
                return Math.min(0.68f, baseOpacity + 0.32f);
            }
            boolean glint = Math.abs((u - v) - 0.18) < 0.05;
            return glint ? Math.min(0.55f, baseOpacity + 0.16f) : baseOpacity;
        }
        return baseOpacity;
    }

    private static float computeFogFactor(double distance, double maxDist, int lightEmission) {
        double start = maxDist * 0.56;
        if (distance <= start) {
            return 0.0f;
        }
        float raw = clamp01((float) ((distance - start) / Math.max(1.0, maxDist - start)));
        float smooth = raw * raw * (3.0f - 2.0f * raw);
        return lightEmission >= 10 ? smooth * 0.45f : smooth * 0.88f;
    }

    private static boolean sparsePlantHit(double u, double v, int bx, int by, int bz) {
        int col = (int) (u * 12.0);
        int h = hash3(bx * 13 + col, by, bz * 17 + col);
        double maxBladeH = 0.25 + ((h & 0x1F) / 31.0) * 0.48;
        return v <= maxBladeH && ((h >> 5) & 3) != 0;
    }

    private static int resolveOreFleckRgb(String blockId) {
        if (blockId.contains("diamond")) return 0x4CE8EC;
        if (blockId.contains("emerald")) return 0x2CE062;
        if (blockId.contains("gold")) return 0xF8D23C;
        if (blockId.contains("redstone")) return 0xE82828;
        if (blockId.contains("lapis")) return 0x2C5CE0;
        if (blockId.contains("iron")) return 0xD8B498;
        if (blockId.contains("copper")) return 0xE07846;
        if (blockId.contains("coal")) return 0x26282C;
        if (blockId.contains("quartz")) return 0xF2ECE4;
        if (blockId.contains("uranium") || blockId.contains("xeno")) return 0x62F042;
        if (blockId.contains("latex")) return 0xB870F0;
        return 0xC8D4E0;
    }

    private static boolean isNeutralGray(int rgb) {
        int r = (rgb >> 16) & 0xFF;
        int g = (rgb >> 8) & 0xFF;
        int b = rgb & 0xFF;
        int max = Math.max(r, Math.max(g, b));
        int min = Math.min(r, Math.min(g, b));
        return (max - min) < 18;
    }

    private static int boostSaturationIfDull(int rgb) {
        int r = (rgb >> 16) & 0xFF;
        int g = (rgb >> 8) & 0xFF;
        int b = rgb & 0xFF;
        int avg = (r + g + b) / 3;
        int nr = avg + (int) ((r - avg) * 1.15f);
        int ng = avg + (int) ((g - avg) * 1.15f);
        int nb = avg + (int) ((b - avg) * 1.15f);
        return packRgb(nr, ng, nb);
    }

    private static int hash3(int x, int y, int z) {
        int h = x * 0x27d4eb2d ^ y * 0x165667b1 ^ z * 0x9e3779b9;
        h = (h ^ (h >>> 15)) * 0x85ebca6b;
        return h ^ (h >>> 13);
    }

    public static int clampWidth(int rawWidth) {
        return rawWidth <= 0 ? DEFAULT_WIDTH : clampInt(rawWidth, MIN_WIDTH, MAX_WIDTH);
    }

    public static int clampHeight(int rawHeight) {
        return rawHeight <= 0 ? DEFAULT_HEIGHT : clampInt(rawHeight, MIN_HEIGHT, MAX_HEIGHT);
    }

    public static float normalizeQuality(float quality) {
        if (!Float.isFinite(quality) || quality <= 0.0f) {
            return DEFAULT_QUALITY;
        }
        float q = quality > 1.0f ? quality / 100.0f : quality;
        return clampFloat(q, MIN_QUALITY, MAX_QUALITY);
    }

    private static int lerpRgb(int a, int b, float t) {
        float ct = clamp01(t);
        float inv = 1.0f - ct;
        int ar = (a >> 16) & 0xFF;
        int ag = (a >> 8) & 0xFF;
        int ab = a & 0xFF;
        int br = (b >> 16) & 0xFF;
        int bg = (b >> 8) & 0xFF;
        int bb = b & 0xFF;
        return packRgb(
                Math.round(ar * inv + br * ct),
                Math.round(ag * inv + bg * ct),
                Math.round(ab * inv + bb * ct));
    }

    private static int scaleRgb(int rgb, float factor) {
        return packRgb(
                Math.round(((rgb >> 16) & 0xFF) * factor),
                Math.round(((rgb >> 8) & 0xFF) * factor),
                Math.round((rgb & 0xFF) * factor));
    }

    private static int packRgb(int r, int g, int b) {
        int cr = r < 0 ? 0 : (Math.min(r, 255));
        int cg = g < 0 ? 0 : (Math.min(g, 255));
        int cb = b < 0 ? 0 : (Math.min(b, 255));
        return (cr << 16) | (cg << 8) | cb;
    }

    private static int floorInt(double v) {
        int i = (int) v;
        return v < i ? i - 1 : i;
    }

    private static double clamp01(double v) {
        return v < 0.0 ? 0.0 : (Math.min(v, 1.0));
    }

    private static float clamp01(float v) {
        return v < 0.0f ? 0.0f : (Math.min(v, 1.0f));
    }

    private static float clampFloat(float v, float min, float max) {
        return Math.max(min, Math.min(max, v));
    }

    private static int clampInt(int v, int min, int max) {
        return Math.max(min, Math.min(max, v));
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }
}
