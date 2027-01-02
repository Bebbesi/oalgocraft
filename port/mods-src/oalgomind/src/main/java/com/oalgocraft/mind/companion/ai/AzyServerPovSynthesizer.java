package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.awt.image.BufferedImage;
import java.awt.image.DataBufferInt;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountedCompleter;
import java.util.concurrent.ForkJoinPool;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReferenceArray;
import java.util.zip.CRC32;
import java.util.zip.Deflater;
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
 * Engine C: High-throughput, 100% server-side 3D perspective Amanatides-Woo voxel DDA raycaster
 * &amp; pure-Java JPEG/PNG POV synthesizer for Azy (MC 26.4 / NeoForge 26.4, Java 25).
 * <p>
 * Strictly ZERO {@code net.minecraft.client.*} or {@code net.neoforged.neoforge.client.*} imports.
 * Uses flat primitive {@code int[]} framebuffers, precomputed trig/gamma/lighting LUTs, lock-free
 * identity/material caches, O(1) 16x16x16 empty-section DDA skipping, direct {@link LevelChunkSection}
 * sampling with reusable {@link BlockPos.MutableBlockPos}, pooled scratch buffers, a zero-ImageIO
 * baseline ITU-T T.81 JPEG + headless PNG encoder, and a bounded low-priority daemon executor so
 * POV frames never cause server tick spikes.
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

    // Bounded caches for zero-allocation hot lookups.
    private static final int MAX_MATERIAL_CACHE_ENTRIES = 4096;
    private static final ConcurrentHashMap<BlockState, VoxelMaterial> MATERIAL_CACHE = new ConcurrentHashMap<>(512);

    private static final int STATE_FAST_CACHE_SIZE = 2048;
    private static final int STATE_FAST_CACHE_MASK = STATE_FAST_CACHE_SIZE - 1;
    private static final StateMaterialEntry[] STATE_FAST_CACHE = new StateMaterialEntry[STATE_FAST_CACHE_SIZE];

    private static final int ID_CACHE_SIZE = 1024;
    private static final int ID_CACHE_MASK = ID_CACHE_SIZE - 1;
    private static final IdMaterialEntry[] ID_MATERIAL_CACHE = new IdMaterialEntry[ID_CACHE_SIZE];

    private static final int SKY_CACHE_SIZE = 32;
    private static final int SKY_CACHE_MASK = SKY_CACHE_SIZE - 1;
    private static final SkyCacheEntry[] SKY_PARAMS_CACHE = new SkyCacheEntry[SKY_CACHE_SIZE];

    // Reusable per-thread MutableBlockPos for zero-alloc BlockState map color queries.
    private static final ThreadLocal<BlockPos.MutableBlockPos> MUTABLE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    // Bounded lock-free scratch pools (zero heap churn per frame, strictly capped memory).
    private static final int SCRATCH_POOL_SIZE = 4;
    private static final AtomicReferenceArray<RenderScratch> RENDER_SCRATCH_POOL =
            new AtomicReferenceArray<>(SCRATCH_POOL_SIZE);
    private static final AtomicReferenceArray<JpegScratch> JPEG_SCRATCH_POOL =
            new AtomicReferenceArray<>(SCRATCH_POOL_SIZE);
    private static final AtomicReferenceArray<PngScratch> PNG_SCRATCH_POOL =
            new AtomicReferenceArray<>(SCRATCH_POOL_SIZE);

    // Bounded low-priority daemon executor for off-tick JPEG/PNG encoding & async POV synthesis.
    static final int ENCODE_EXECUTOR_QUEUE_CAPACITY = 8;
    static final int ENCODE_EXECUTOR_PRIORITY = Thread.MIN_PRIORITY + 1;
    private static final AtomicInteger ENCODE_THREAD_SEQ = new AtomicInteger(1);
    private static final ThreadPoolExecutor POV_ENCODE_EXECUTOR = createEncodeExecutor();

    // Precomputed LUTs eliminating per-pixel Math.pow, Math.sin, Math.cos, and divisions.
    private static final int SKY_POW_LUT_SIZE = 2048;
    private static final float[] SKY_POW_UP_LUT = new float[SKY_POW_LUT_SIZE + 1];
    private static final float[] SKY_POW_DOWN_LUT = new float[SKY_POW_LUT_SIZE + 1];

    private static final int SIN_LUT_BITS = 12;
    private static final int SIN_LUT_SIZE = 1 << SIN_LUT_BITS;
    private static final int SIN_LUT_MASK = SIN_LUT_SIZE - 1;
    private static final int COS_LUT_OFFSET = SIN_LUT_SIZE >> 2;
    private static final double RAD_TO_LUT = SIN_LUT_SIZE / (Math.PI * 2.0);
    private static final float[] SIN_LUT = new float[SIN_LUT_SIZE];

    private static final float[] FACE_SHADE_LUT = {1.00f, 0.52f, 0.82f, 0.82f, 0.68f, 0.68f};
    private static final float[] INV_15_LUT = new float[16];
    private static final float[] LEAF_PATTERN_LUT = new float[64];

    static {
        for (int i = 0; i <= SKY_POW_LUT_SIZE; i++) {
            double x = i / (double) SKY_POW_LUT_SIZE;
            SKY_POW_UP_LUT[i] = (float) Math.pow(x, 0.55);
            SKY_POW_DOWN_LUT[i] = (float) Math.pow(x, 0.65);
        }
        for (int i = 0; i < SIN_LUT_SIZE; i++) {
            SIN_LUT[i] = (float) Math.sin((i * (Math.PI * 2.0)) / SIN_LUT_SIZE);
        }
        for (int i = 0; i < 16; i++) {
            INV_15_LUT[i] = i / 15.0f;
        }
        for (int i = 0; i < 64; i++) {
            float n = i / 63.0f;
            LEAF_PATTERN_LUT[i] = n < 0.22f ? 0.72f : (n > 0.78f ? 1.16f : 0.90f + n * 0.22f);
        }
    }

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

    private static ThreadPoolExecutor createEncodeExecutor() {
        int threads = Math.min(2, Math.max(1, Runtime.getRuntime().availableProcessors() / 4));
        ThreadFactory factory = r -> {
            Thread t = new Thread(r, "OalgoMind-POV-Encode-" + ENCODE_THREAD_SEQ.getAndIncrement());
            t.setDaemon(true);
            t.setPriority(ENCODE_EXECUTOR_PRIORITY);
            return t;
        };
        ThreadPoolExecutor exec = new ThreadPoolExecutor(
                threads,
                threads,
                30L,
                TimeUnit.SECONDS,
                new ArrayBlockingQueue<>(ENCODE_EXECUTOR_QUEUE_CAPACITY),
                factory,
                new ThreadPoolExecutor.AbortPolicy()
        );
        exec.allowCoreThreadTimeOut(true);
        return exec;
    }

    /** Package-private accessor for tests verifying bounded low-priority daemon properties. */
    static ThreadPoolExecutor encodeExecutor() {
        return POV_ENCODE_EXECUTOR;
    }

    // =========================================================================
    // 1. Primary Server Entry Points (Sync & Off-Tick Async)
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
     * Captures the world chunk-section snapshot on the calling server thread and offloads DDA
     * raycasting, JPEG encoding, and JSON assembly to the bounded low-priority daemon executor so
     * POV frames never cause server tick spikes.
     */
    public static CompletableFuture<JsonObject> synthesizePovAsync(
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
            return CompletableFuture.completedFuture(JsonUtil.err("NO_LEVEL", "Missing server level or companion"));
        }
        return renderPovFrameAsync(
                level, companion, rawWidth, rawHeight, quality,
                overrideYaw, overridePitch, useOverrideAngles
        ).handle((frame, err) -> {
            if (err != null || frame == null) {
                Throwable cause = err != null && err.getCause() != null ? err.getCause() : err;
                String msg = cause != null && cause.getMessage() != null
                        ? cause.getMessage()
                        : (cause != null ? cause.getClass().getSimpleName() : "unknown");
                return JsonUtil.err("SYNTHESIZE_FAILED", "Server POV synthesis failed: " + msg);
            }
            return frame.toJson(includeBase64);
        });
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
        ServerPovSnapshot snap = captureServerSnapshot(
                level, companion, rawWidth, rawHeight, quality,
                overrideYaw, overridePitch, useOverrideAngles);
        return renderSceneInternal(
                snap.world, snap.entities,
                snap.eyeX, snap.eyeY, snap.eyeZ,
                snap.yaw, snap.pitch,
                DEFAULT_FOV_DEG, MAX_RAY_DISTANCE,
                snap.width, snap.height, snap.quality,
                snap.clockTime, snap.rainLevel, snap.thunderLevel, snap.dimensionId,
                snap.startNs, true);
    }

    /**
     * Snapshots loaded chunks &amp; entities on the calling server thread, then runs the entire DDA
     * raymarch + JPEG encode asynchronously on the bounded low-priority daemon executor.
     */
    public static CompletableFuture<SynthesizedPovFrame> renderPovFrameAsync(
            ServerLevel level,
            OalgoCompanionEntity companion,
            int rawWidth,
            int rawHeight,
            float quality,
            float overrideYaw,
            float overridePitch,
            boolean useOverrideAngles
    ) {
        if (level == null || companion == null) {
            return CompletableFuture.failedFuture(new IllegalArgumentException("Missing server level or companion"));
        }
        ServerPovSnapshot snap = captureServerSnapshot(
                level, companion, rawWidth, rawHeight, quality,
                overrideYaw, overridePitch, useOverrideAngles);
        return renderSceneAsync(
                snap.world, snap.entities,
                snap.eyeX, snap.eyeY, snap.eyeZ,
                snap.yaw, snap.pitch,
                DEFAULT_FOV_DEG, MAX_RAY_DISTANCE,
                snap.width, snap.height, snap.quality,
                snap.clockTime, snap.rainLevel, snap.thunderLevel, snap.dimensionId,
                snap.startNs);
    }

    private record ServerPovSnapshot(
            ServerChunkVoxelWorld world,
            List<EntityBox> entities,
            double eyeX, double eyeY, double eyeZ,
            float yaw, float pitch,
            int width, int height, float quality,
            long clockTime, float rainLevel, float thunderLevel,
            String dimensionId,
            long startNs
    ) {
    }

    private static ServerPovSnapshot captureServerSnapshot(
            ServerLevel level,
            OalgoCompanionEntity companion,
            int rawWidth,
            int rawHeight,
            float quality,
            float overrideYaw,
            float overridePitch,
            boolean useOverrideAngles
    ) {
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
        return new ServerPovSnapshot(
                world, entities, eye.x, eye.y, eye.z, yaw, pitch,
                width, height, q, clockTime, rainLevel, thunderLevel, dimensionId, startNs);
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
        return renderSceneInternal(
                world, entities, eyeX, eyeY, eyeZ, yawDeg, pitchDeg, fovDeg, maxDistance,
                rawWidth, rawHeight, quality, overworldClockTime, rainLevel, thunderLevel,
                dimensionId, System.nanoTime(), false);
    }

    /**
     * Asynchronous off-tick variant of {@link #renderScene} executing raycasting and JPEG encoding
     * on the bounded low-priority daemon executor. Fails cleanly with {@link RejectedExecutionException}
     * under backpressure rather than growing an unbounded queue.
     */
    public static CompletableFuture<SynthesizedPovFrame> renderSceneAsync(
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
    ) {
        return renderSceneAsync(
                world, entities, eyeX, eyeY, eyeZ, yawDeg, pitchDeg, fovDeg, maxDistance,
                rawWidth, rawHeight, quality, overworldClockTime, rainLevel, thunderLevel,
                dimensionId, System.nanoTime());
    }

    private static CompletableFuture<SynthesizedPovFrame> renderSceneAsync(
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
    ) {
        CompletableFuture<SynthesizedPovFrame> future = new CompletableFuture<>();
        try {
            POV_ENCODE_EXECUTOR.execute(() -> {
                try {
                    SynthesizedPovFrame frame = renderSceneInternal(
                            world, entities, eyeX, eyeY, eyeZ, yawDeg, pitchDeg, fovDeg, maxDistance,
                            rawWidth, rawHeight, quality, overworldClockTime, rainLevel, thunderLevel,
                            dimensionId, startNs, false);
                    future.complete(frame);
                } catch (Throwable t) {
                    future.completeExceptionally(t);
                }
            });
        } catch (RejectedExecutionException rex) {
            future.completeExceptionally(rex);
        }
        return future;
    }

    private static SynthesizedPovFrame renderSceneInternal(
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
            long startNs,
            boolean overlapOffloadEncode
    ) throws IOException {
        int width = clampWidth(rawWidth);
        int height = clampHeight(rawHeight);
        float q = normalizeQuality(quality);
        float pitch = clampFloat(Float.isFinite(pitchDeg) ? pitchDeg : 0.0f, -89.5f, 89.5f);
        float yaw = Float.isFinite(yawDeg) ? yawDeg : 0.0f;
        double maxDist = Math.max(4.0, Math.min(96.0, maxDistance));

        CameraBasis cam = buildCameraBasis(yaw, pitch, fovDeg, width, height);
        SkyParams sky = getCachedSkyParams(overworldClockTime, rainLevel, thunderLevel, dimensionId);

        int pixelCount = width * height;
        List<EntityBox> safeEntities = entities == null ? List.of() : entities;
        boolean hasEntities = !safeEntities.isEmpty();

        RenderScratch scratch = borrowRenderScratch(pixelCount, hasEntities);
        try {
            int[] rgbBuffer = scratch.rgb;
            float[] opaqueDepth = hasEntities ? scratch.opaqueDepth : null;
            float[] translucentDepth = hasEntities ? scratch.translucentDepth : null;

            // Check whether camera eye starts submerged in water.
            VoxelMaterial eyeMat = world.sampleBlock(floorInt(eyeX), floorInt(eyeY), floorInt(eyeZ));
            boolean eyeInWater = eyeMat != null && eyeMat.surfaceKind() == SurfaceKind.WATER;

            // Non-blocking CountedCompleter over interleaved 2-row bands:
            // 1. Every band gets an identical mix of fast sky rows and dense terrain/glass rows.
            // 2. CountedCompleter.invoke() enables ForkJoinPool.externalHelpComplete so the
            //    calling thread helps execute pending bands instead of parking on join().
            int commonPar = ForkJoinPool.getCommonPoolParallelism();
            if (commonPar > 1 && pixelCount >= 16_000) {
                int maxBands = pixelCount >= 120_000 ? 16 : 12;
                int bandCount = Math.min(maxBands, Math.min(commonPar + 1, (height + 1) >> 1));
                new ScanlineBandCompleter(
                        null, 0, bandCount, bandCount, width, height,
                        world, cam, sky,
                        eyeX, eyeY, eyeZ, maxDist, eyeInWater,
                        rgbBuffer, opaqueDepth, translucentDepth).invoke();
            } else {
                renderScanlineBand(
                        0, 1, width, height,
                        world, cam, sky,
                        eyeX, eyeY, eyeZ, maxDist, eyeInWater,
                        rgbBuffer, opaqueDepth, translucentDepth);
            }

            // Project and depth-test nearby entity silhouettes onto the rendered buffer.
            if (hasEntities) {
                renderEntities(
                        safeEntities, cam, sky,
                        eyeX, eyeY, eyeZ, maxDist,
                        width, height,
                        rgbBuffer, opaqueDepth, translucentDepth,
                        scratch.entityRect, scratch.hitOut);
            }

            byte[] jpegBytes;
            CrosshairHit crosshair;
            if (overlapOffloadEncode) {
                // Offload JPEG encoding onto the bounded low-priority daemon executor while
                // tracing the center crosshair ray concurrently on the caller thread.
                CompletableFuture<byte[]> encFuture = new CompletableFuture<>();
                boolean offloaded = false;
                try {
                    POV_ENCODE_EXECUTOR.execute(() -> {
                        try {
                            encFuture.complete(FastJpegEncoder.encode(rgbBuffer, width, height, q, scratch.jpeg));
                        } catch (Throwable t) {
                            encFuture.completeExceptionally(t);
                        }
                    });
                    offloaded = true;
                } catch (RejectedExecutionException ignored) {
                    // Queue saturated -> fall back inline so synchronous call never fails unnecessarily.
                }
                crosshair = traceCrosshair(
                        world, safeEntities,
                        eyeX, eyeY, eyeZ,
                        cam.fwdX(), cam.fwdY(), cam.fwdZ(),
                        maxDist, scratch.hitOut);
                if (offloaded) {
                    try {
                        jpegBytes = encFuture.join();
                    } catch (RuntimeException ex) {
                        Throwable c = ex.getCause();
                        if (c instanceof IOException ioe) {
                            throw ioe;
                        }
                        throw ex;
                    }
                } else {
                    jpegBytes = FastJpegEncoder.encode(rgbBuffer, width, height, q, scratch.jpeg);
                }
            } else {
                crosshair = traceCrosshair(
                        world, safeEntities,
                        eyeX, eyeY, eyeZ,
                        cam.fwdX(), cam.fwdY(), cam.fwdZ(),
                        maxDist, scratch.hitOut);
                jpegBytes = FastJpegEncoder.encode(rgbBuffer, width, height, q, scratch.jpeg);
            }

            long captureMs = Math.max(0L, (System.nanoTime() - startNs) / 1_000_000L);
            return new SynthesizedPovFrame(width, height, jpegBytes, captureMs, yaw, pitch, crosshair);
        } finally {
            releaseRenderScratch(scratch);
        }
    }

    private static final class ScanlineBandCompleter extends CountedCompleter<Void> {
        private final int lo, hi, bandCount, width, height;
        private final VoxelWorld world;
        private final CameraBasis cam;
        private final SkyParams sky;
        private final double ox, oy, oz, maxDist;
        private final boolean eyeInWater;
        private final int[] rgbBuffer;
        private final float[] opaqueDepth;
        private final float[] translucentDepth;

        ScanlineBandCompleter(
                CountedCompleter<?> parent,
                int lo, int hi, int bandCount, int width, int height,
                VoxelWorld world, CameraBasis cam, SkyParams sky,
                double ox, double oy, double oz, double maxDist, boolean eyeInWater,
                int[] rgbBuffer, float[] opaqueDepth, float[] translucentDepth
        ) {
            super(parent);
            this.lo = lo;
            this.hi = hi;
            this.bandCount = bandCount;
            this.width = width;
            this.height = height;
            this.world = world;
            this.cam = cam;
            this.sky = sky;
            this.ox = ox;
            this.oy = oy;
            this.oz = oz;
            this.maxDist = maxDist;
            this.eyeInWater = eyeInWater;
            this.rgbBuffer = rgbBuffer;
            this.opaqueDepth = opaqueDepth;
            this.translucentDepth = translucentDepth;
        }

        @Override
        public void compute() {
            int l = lo;
            int h = hi;
            while (h - l > 1) {
                int mid = (l + h) >>> 1;
                addToPendingCount(1);
                new ScanlineBandCompleter(
                        this, mid, h, bandCount, width, height,
                        world, cam, sky,
                        ox, oy, oz, maxDist, eyeInWater,
                        rgbBuffer, opaqueDepth, translucentDepth).fork();
                h = mid;
            }
            renderScanlineBand(
                    l, bandCount, width, height,
                    world, cam, sky,
                    ox, oy, oz, maxDist, eyeInWater,
                    rgbBuffer, opaqueDepth, translucentDepth);
            tryComplete();
        }
    }

    private static void renderScanlineBand(
            int bandIndex,
            int bandCount,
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
        final float invWidth2 = 2.0f / width;
        final float invHeight2 = 2.0f / height;
        final float tanHalfH = (float) cam.tanHalfH();
        final float tanHalfV = (float) cam.tanHalfV();
        final float stepXScale = invWidth2 * tanHalfH;
        final float stepRx = (float) cam.rightX() * stepXScale;
        final float stepRy = (float) cam.rightY() * stepXScale;
        final float stepRz = (float) cam.rightZ() * stepXScale;
        final float startXScale = (0.5f * invWidth2 - 1.0f) * tanHalfH;
        final float startOffRx = (float) cam.rightX() * startXScale;
        final float startOffRy = (float) cam.rightY() * startXScale;
        final float startOffRz = (float) cam.rightZ() * startXScale;

        final int startVx = floorInt(ox);
        final int startVy = floorInt(oy);
        final int startVz = floorInt(oz);
        final float relOx = (float) (ox - startVx);
        final float relOy = (float) (oy - startVy);
        final float relOz = (float) (oz - startVz);
        final float fracOxPos = (float) (startVx + 1.0 - ox);
        final float fracOyPos = (float) (startVy + 1.0 - oy);
        final float fracOzPos = (float) (startVz + 1.0 - oz);

        final int minY = world.minY();
        final int maxY = world.maxY();
        final float maxDistF = (float) maxDist;
        final float fogStart = maxDistF * 0.60f;
        final float invFogSpan = 1.0f / Math.max(1.0f, maxDistF - fogStart);
        final float skyDayScale = (0.20f + 0.80f * sky.dayFactor) * (1.0f / 15.0f);
        final int rowStride = bandCount << 1;

        if (world instanceof ServerChunkVoxelWorld serverWorld) {
            for (int basePy = bandIndex << 1; basePy < height; basePy += rowStride) {
                int pairEnd = Math.min(height, basePy + 2);
                for (int py = basePy; py < pairEnd; py++) {
                    float yScale = (1.0f - (py + 0.5f) * invHeight2) * tanHalfV;
                    float baseRx = (float) cam.fwdX() + (float) cam.upX() * yScale + startOffRx;
                    float baseRy = (float) cam.fwdY() + (float) cam.upY() * yScale + startOffRy;
                    float baseRz = (float) cam.fwdZ() + (float) cam.upZ() * yScale + startOffRz;
                    renderScanlineServer(
                            py * width, width, serverWorld, sky,
                            baseRx, baseRy, baseRz, stepRx, stepRy, stepRz,
                            startVx, startVy, startVz, relOx, relOy, relOz,
                            fracOxPos, fracOyPos, fracOzPos,
                            minY, maxY, maxDistF, fogStart, invFogSpan, skyDayScale,
                            eyeInWater, rgbBuffer, opaqueDepth, translucentDepth);
                }
            }
        } else {
            final boolean eyeInBoundsY = startVy >= minY && startVy < maxY;
            final boolean initSecAir = eyeInBoundsY && world.isSectionAir(startVx, startVy, startVz);
            for (int basePy = bandIndex << 1; basePy < height; basePy += rowStride) {
                int pairEnd = Math.min(height, basePy + 2);
                for (int py = basePy; py < pairEnd; py++) {
                    float yScale = (1.0f - (py + 0.5f) * invHeight2) * tanHalfV;
                    float baseRx = (float) cam.fwdX() + (float) cam.upX() * yScale + startOffRx;
                    float baseRy = (float) cam.fwdY() + (float) cam.upY() * yScale + startOffRy;
                    float baseRz = (float) cam.fwdZ() + (float) cam.upZ() * yScale + startOffRz;
                    renderScanlineGeneric(
                            py * width, width, world, sky,
                            baseRx, baseRy, baseRz, stepRx, stepRy, stepRz,
                            startVx, startVy, startVz, relOx, relOy, relOz,
                            fracOxPos, fracOyPos, fracOzPos,
                            minY, maxY, eyeInBoundsY, initSecAir,
                            maxDistF, fogStart, invFogSpan, skyDayScale,
                            eyeInWater, rgbBuffer, opaqueDepth, translucentDepth);
                }
            }
        }
    }

    private static void renderScanlineGeneric(
            int rowOffset,
            int width,
            VoxelWorld world,
            SkyParams sky,
            float rx, float ry, float rz,
            float stepRx, float stepRy, float stepRz,
            int startVx, int startVy, int startVz,
            float relOx, float relOy, float relOz,
            float fracOxPos, float fracOyPos, float fracOzPos,
            int minY, int maxY,
            boolean eyeInBoundsY,
            boolean initSecAir,
            float maxDistF,
            float fogStart,
            float invFogSpan,
            float skyDayScale,
            boolean eyeInWater,
            int[] rgbBuffer,
            float[] opaqueDepth,
            float[] translucentDepth
    ) {
        final int initSecX = startVx >> 4;
        final int initSecY = eyeInBoundsY ? (startVy >> 4) : Integer.MIN_VALUE;
        final int initSecZ = startVz >> 4;
        final boolean hasSkyLight = sky.hasSkyLight;
        final int fogRgb = sky.fogRgb;
        final boolean writeDepth = opaqueDepth != null;

        for (int px = 0; px < width; px++, rx += stepRx, ry += stepRy, rz += stepRz) {
            float invLen = (float) (1.0 / Math.sqrt(rx * rx + ry * ry + rz * rz));
            float dx = rx * invLen;
            float dy = ry * invLen;
            float dz = rz * invLen;

            int vx = startVx;
            int vy = startVy;
            int vz = startVz;

            int stepX = dx >= 0.0f ? 1 : -1;
            int stepY = dy >= 0.0f ? 1 : -1;
            int stepZ = dz >= 0.0f ? 1 : -1;
            int faceX = stepX > 0 ? FACE_WEST : FACE_EAST;
            int faceY = stepY > 0 ? FACE_DOWN : FACE_UP;
            int faceZ = stepZ > 0 ? FACE_NORTH : FACE_SOUTH;

            float absDx = dx >= 0.0f ? dx : -dx;
            float absDy = dy >= 0.0f ? dy : -dy;
            float absDz = dz >= 0.0f ? dz : -dz;

            float tDeltaX = absDx < 1e-6f ? 1e30f : 1.0f / absDx;
            float tMaxX = absDx < 1e-6f ? 1e30f : (dx > 0.0f ? fracOxPos : relOx) * tDeltaX;
            float tDeltaY = absDy < 1e-6f ? 1e30f : 1.0f / absDy;
            float tMaxY = absDy < 1e-6f ? 1e30f : (dy > 0.0f ? fracOyPos : relOy) * tDeltaY;
            float tDeltaZ = absDz < 1e-6f ? 1e30f : 1.0f / absDz;
            float tMaxZ = absDz < 1e-6f ? 1e30f : (dz > 0.0f ? fracOzPos : relOz) * tDeltaZ;

            float accR = eyeInWater ? 10.8f : 0.0f;
            float accG = eyeInWater ? 28.8f : 0.0f;
            float accB = eyeInWater ? 52.8f : 0.0f;
            float remA = eyeInWater ? 0.70f : 1.0f;

            float hitOpaqueDist = maxDistF;
            float hitTransDist = maxDistF;
            SurfaceKind inTranslucent = eyeInWater ? SurfaceKind.WATER : null;

            int lastSecX = initSecX;
            int lastSecY = initSecY;
            int lastSecZ = initSecZ;
            boolean lastSecAir = initSecAir;

            for (;;) {
                float t;
                int hitFace;
                if (tMaxX <= tMaxY && tMaxX <= tMaxZ) {
                    t = tMaxX;
                    if (t > maxDistF) {
                        break;
                    }
                    tMaxX += tDeltaX;
                    vx += stepX;
                    hitFace = faceX;
                    int sx = vx >> 4;
                    if (sx != lastSecX) {
                        lastSecX = sx;
                        lastSecAir = (vy >= minY && vy < maxY) && world.isSectionAir(vx, vy, vz);
                    }
                } else if (tMaxY <= tMaxZ) {
                    t = tMaxY;
                    if (t > maxDistF) {
                        break;
                    }
                    tMaxY += tDeltaY;
                    vy += stepY;
                    hitFace = faceY;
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
                    int sy = vy >> 4;
                    if (sy != lastSecY) {
                        lastSecY = sy;
                        lastSecAir = world.isSectionAir(vx, vy, vz);
                    }
                } else {
                    t = tMaxZ;
                    if (t > maxDistF) {
                        break;
                    }
                    tMaxZ += tDeltaZ;
                    vz += stepZ;
                    hitFace = faceZ;
                    int sz = vz >> 4;
                    if (sz != lastSecZ) {
                        lastSecZ = sz;
                        lastSecAir = (vy >= minY && vy < maxY) && world.isSectionAir(vx, vy, vz);
                    }
                }

                if (!eyeInBoundsY && (vy < minY || vy >= maxY)) {
                    continue;
                }

                if (lastSecAir) {
                    inTranslucent = null;
                    int secMinX = lastSecX << 4;
                    int secMinY = lastSecY << 4;
                    int secMinZ = lastSecZ << 4;
                    int remX = stepX > 0 ? ((secMinX + 15) - vx) : (vx - secMinX);
                    int remY = stepY > 0 ? ((secMinY + 15) - vy) : (vy - secMinY);
                    int remZ = stepZ > 0 ? ((secMinZ + 15) - vz) : (vz - secMinZ);
                    float tLeaveX = tDeltaX >= 1e29f ? 1e30f : tMaxX + remX * tDeltaX;
                    float tLeaveY = tDeltaY >= 1e29f ? 1e30f : tMaxY + remY * tDeltaY;
                    float tLeaveZ = tDeltaZ >= 1e29f ? 1e30f : tMaxZ + remZ * tDeltaZ;
                    float tLeave = Math.min(tLeaveX, Math.min(tLeaveY, tLeaveZ));
                    if (tLeave > maxDistF) {
                        break;
                    }
                    if (tMaxX < tLeave && remX > 0) {
                        int kx = (int) ((tLeave - tMaxX) * absDx);
                        if (kx > remX) kx = remX;
                        if (kx > 0) {
                            float nextTx = tMaxX + kx * tDeltaX;
                            if (nextTx > tLeave) { kx--; nextTx -= tDeltaX; }
                            vx += kx * stepX;
                            tMaxX = nextTx;
                        }
                    }
                    if (tMaxY < tLeave && remY > 0) {
                        int ky = (int) ((tLeave - tMaxY) * absDy);
                        if (ky > remY) ky = remY;
                        if (ky > 0) {
                            float nextTy = tMaxY + ky * tDeltaY;
                            if (nextTy > tLeave) { ky--; nextTy -= tDeltaY; }
                            vy += ky * stepY;
                            tMaxY = nextTy;
                        }
                    }
                    if (tMaxZ < tLeave && remZ > 0) {
                        int kz = (int) ((tLeave - tMaxZ) * absDz);
                        if (kz > remZ) kz = remZ;
                        if (kz > 0) {
                            float nextTz = tMaxZ + kz * tDeltaZ;
                            if (nextTz > tLeave) { kz--; nextTz -= tDeltaZ; }
                            vz += kz * stepZ;
                            tMaxZ = nextTz;
                        }
                    }
                    continue;
                }

                VoxelMaterial mat = world.sampleBlock(vx, vy, vz);
                if (mat == null) {
                    break;
                }
                if (mat.isAir()) {
                    inTranslucent = null;
                    continue;
                }

                SurfaceKind kind = mat.surfaceKind();
                if (mat.isTranslucent() && kind == inTranslucent) {
                    if (kind == SurfaceKind.WATER) {
                        float absorb = 0.045f * remA;
                        accR += absorb * 22.0f;
                        accG += absorb * 68.0f;
                        accB += absorb * 138.0f;
                        remA *= 0.955f;
                        if (remA < 0.04f) {
                            hitOpaqueDist = t;
                            remA = 0.0f;
                            break;
                        }
                    }
                    continue;
                }

                float u, v;
                if (hitFace <= FACE_DOWN) {
                    u = clamp01(relOx + dx * t - (vx - startVx));
                    v = clamp01(relOz + dz * t - (vz - startVz));
                } else if (hitFace <= FACE_SOUTH) {
                    u = clamp01(relOx + dx * t - (vx - startVx));
                    v = clamp01(relOy + dy * t - (vy - startVy));
                } else {
                    u = clamp01(relOz + dz * t - (vz - startVz));
                    v = clamp01(relOy + dy * t - (vy - startVy));
                }

                int shaded = evaluateHitShading(
                        world, mat, kind, hitFace, u, v, vx, vy, vz,
                        t, fogStart, invFogSpan, fogRgb, hasSkyLight, skyDayScale);
                if (shaded < 0) {
                    inTranslucent = null;
                    continue;
                }

                float sr = (shaded >> 16) & 0xFF;
                float sg = (shaded >> 8) & 0xFF;
                float sb = shaded & 0xFF;

                if (mat.isTranslucent()) {
                    inTranslucent = kind;
                    if (hitTransDist > t) {
                        hitTransDist = t;
                    }
                    float alpha = computeSurfaceAlpha(kind, mat.opacity(), u, v);
                    float w = remA * alpha;
                    accR += w * sr;
                    accG += w * sg;
                    accB += w * sb;
                    remA *= (1.0f - alpha);
                    if (remA < 0.04f) {
                        hitOpaqueDist = t;
                        remA = 0.0f;
                        break;
                    }
                    continue;
                }

                accR += remA * sr;
                accG += remA * sg;
                accB += remA * sb;
                remA = 0.0f;
                hitOpaqueDist = t;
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
            if (writeDepth) {
                opaqueDepth[idx] = hitOpaqueDist;
                translucentDepth[idx] = hitTransDist;
            }
        }
    }

    private static void renderScanlineServer(
            int rowOffset,
            int width,
            ServerChunkVoxelWorld world,
            SkyParams sky,
            float rx, float ry, float rz,
            float stepRx, float stepRy, float stepRz,
            int startVx, int startVy, int startVz,
            float relOx, float relOy, float relOz,
            float fracOxPos, float fracOyPos, float fracOzPos,
            int minY, int maxY,
            float maxDistF,
            float fogStart,
            float invFogSpan,
            float skyDayScale,
            boolean eyeInWater,
            int[] rgbBuffer,
            float[] opaqueDepth,
            float[] translucentDepth
    ) {
        final boolean hasSkyLight = sky.hasSkyLight;
        final int fogRgb = sky.fogRgb;
        final boolean writeDepth = opaqueDepth != null;

        for (int px = 0; px < width; px++, rx += stepRx, ry += stepRy, rz += stepRz) {
            float invLen = (float) (1.0 / Math.sqrt(rx * rx + ry * ry + rz * rz));
            float dx = rx * invLen;
            float dy = ry * invLen;
            float dz = rz * invLen;

            int vx = startVx;
            int vy = startVy;
            int vz = startVz;

            int stepX = dx >= 0.0f ? 1 : -1;
            int stepY = dy >= 0.0f ? 1 : -1;
            int stepZ = dz >= 0.0f ? 1 : -1;
            int faceX = stepX > 0 ? FACE_WEST : FACE_EAST;
            int faceY = stepY > 0 ? FACE_DOWN : FACE_UP;
            int faceZ = stepZ > 0 ? FACE_NORTH : FACE_SOUTH;

            float absDx = dx >= 0.0f ? dx : -dx;
            float absDy = dy >= 0.0f ? dy : -dy;
            float absDz = dz >= 0.0f ? dz : -dz;

            float tDeltaX = absDx < 1e-6f ? 1e30f : 1.0f / absDx;
            float tMaxX = absDx < 1e-6f ? 1e30f : (dx > 0.0f ? fracOxPos : relOx) * tDeltaX;
            float tDeltaY = absDy < 1e-6f ? 1e30f : 1.0f / absDy;
            float tMaxY = absDy < 1e-6f ? 1e30f : (dy > 0.0f ? fracOyPos : relOy) * tDeltaY;
            float tDeltaZ = absDz < 1e-6f ? 1e30f : 1.0f / absDz;
            float tMaxZ = absDz < 1e-6f ? 1e30f : (dz > 0.0f ? fracOzPos : relOz) * tDeltaZ;

            float accR = eyeInWater ? 10.8f : 0.0f;
            float accG = eyeInWater ? 28.8f : 0.0f;
            float accB = eyeInWater ? 52.8f : 0.0f;
            float remA = eyeInWater ? 0.70f : 1.0f;

            float hitOpaqueDist = maxDistF;
            float hitTransDist = maxDistF;
            SurfaceKind inTranslucent = eyeInWater ? SurfaceKind.WATER : null;

            int lastSecX = Integer.MIN_VALUE;
            int lastSecY = Integer.MIN_VALUE;
            int lastSecZ = Integer.MIN_VALUE;
            LevelChunkSection curSec = null;
            BlockState lastState = null;
            VoxelMaterial lastStateMat = AIR_MATERIAL;

            for (;;) {
                float t;
                int hitFace;
                if (tMaxX <= tMaxY && tMaxX <= tMaxZ) {
                    t = tMaxX;
                    if (t > maxDistF) break;
                    tMaxX += tDeltaX;
                    vx += stepX;
                    hitFace = faceX;
                } else if (tMaxY <= tMaxZ) {
                    t = tMaxY;
                    if (t > maxDistF) break;
                    tMaxY += tDeltaY;
                    vy += stepY;
                    hitFace = faceY;
                    if (vy < minY) {
                        if (stepY < 0) break;
                        continue;
                    }
                    if (vy >= maxY) {
                        if (stepY > 0) break;
                        continue;
                    }
                } else {
                    t = tMaxZ;
                    if (t > maxDistF) break;
                    tMaxZ += tDeltaZ;
                    vz += stepZ;
                    hitFace = faceZ;
                }

                if (vy < minY || vy >= maxY) {
                    continue;
                }

                int sx = vx >> 4;
                int sy = vy >> 4;
                int sz = vz >> 4;
                if (sx != lastSecX || sy != lastSecY || sz != lastSecZ) {
                    lastSecX = sx;
                    lastSecY = sy;
                    lastSecZ = sz;
                    int status = world.sectionStatus(sx, sy, sz);
                    if (status == ServerChunkVoxelWorld.SEC_UNLOADED) {
                        break;
                    }
                    curSec = status == ServerChunkVoxelWorld.SEC_AIR ? null : world.sectionDirect(status);
                }

                if (curSec == null) {
                    inTranslucent = null;
                    int secMinX = sx << 4;
                    int secMinY = sy << 4;
                    int secMinZ = sz << 4;
                    int remX = stepX > 0 ? ((secMinX + 15) - vx) : (vx - secMinX);
                    int remY = stepY > 0 ? ((secMinY + 15) - vy) : (vy - secMinY);
                    int remZ = stepZ > 0 ? ((secMinZ + 15) - vz) : (vz - secMinZ);
                    float tLeave = Math.min(
                            tDeltaX >= 1e29f ? 1e30f : tMaxX + remX * tDeltaX,
                            Math.min(
                                    tDeltaY >= 1e29f ? 1e30f : tMaxY + remY * tDeltaY,
                                    tDeltaZ >= 1e29f ? 1e30f : tMaxZ + remZ * tDeltaZ));
                    if (tLeave > maxDistF) {
                        break;
                    }
                    if (tMaxX < tLeave && remX > 0) {
                        int kx = Math.min(remX, (int) ((tLeave - tMaxX) * absDx));
                        if (kx > 0) {
                            float nt = tMaxX + kx * tDeltaX;
                            if (nt > tLeave) { kx--; nt -= tDeltaX; }
                            vx += kx * stepX;
                            tMaxX = nt;
                        }
                    }
                    if (tMaxY < tLeave && remY > 0) {
                        int ky = Math.min(remY, (int) ((tLeave - tMaxY) * absDy));
                        if (ky > 0) {
                            float nt = tMaxY + ky * tDeltaY;
                            if (nt > tLeave) { ky--; nt -= tDeltaY; }
                            vy += ky * stepY;
                            tMaxY = nt;
                        }
                    }
                    if (tMaxZ < tLeave && remZ > 0) {
                        int kz = Math.min(remZ, (int) ((tLeave - tMaxZ) * absDz));
                        if (kz > 0) {
                            float nt = tMaxZ + kz * tDeltaZ;
                            if (nt > tLeave) { kz--; nt -= tDeltaZ; }
                            vz += kz * stepZ;
                            tMaxZ = nt;
                        }
                    }
                    continue;
                }

                BlockState state = curSec.getBlockState(vx & 15, vy & 15, vz & 15);
                VoxelMaterial mat;
                if (state == lastState) {
                    mat = lastStateMat;
                } else {
                    lastState = state;
                    mat = state.isAir()
                            ? AIR_MATERIAL
                            : resolveBlockStateMaterial(state, world, vx, vy, vz);
                    lastStateMat = mat;
                }
                if (mat.isAir()) {
                    inTranslucent = null;
                    continue;
                }

                SurfaceKind kind = mat.surfaceKind();
                if (mat.isTranslucent() && kind == inTranslucent) {
                    if (kind == SurfaceKind.WATER) {
                        float absorb = 0.045f * remA;
                        accR += absorb * 22.0f;
                        accG += absorb * 68.0f;
                        accB += absorb * 138.0f;
                        remA *= 0.955f;
                        if (remA < 0.04f) {
                            hitOpaqueDist = t;
                            remA = 0.0f;
                            break;
                        }
                    }
                    continue;
                }

                float u, v;
                if (hitFace <= FACE_DOWN) {
                    u = clamp01(relOx + dx * t - (vx - startVx));
                    v = clamp01(relOz + dz * t - (vz - startVz));
                } else if (hitFace <= FACE_SOUTH) {
                    u = clamp01(relOx + dx * t - (vx - startVx));
                    v = clamp01(relOy + dy * t - (vy - startVy));
                } else {
                    u = clamp01(relOz + dz * t - (vz - startVz));
                    v = clamp01(relOy + dy * t - (vy - startVy));
                }

                int shaded = evaluateHitShading(
                        world, mat, kind, hitFace, u, v, vx, vy, vz,
                        t, fogStart, invFogSpan, fogRgb, hasSkyLight, skyDayScale);
                if (shaded < 0) {
                    inTranslucent = null;
                    continue;
                }

                float sr = (shaded >> 16) & 0xFF;
                float sg = (shaded >> 8) & 0xFF;
                float sb = shaded & 0xFF;

                if (mat.isTranslucent()) {
                    inTranslucent = kind;
                    if (hitTransDist > t) {
                        hitTransDist = t;
                    }
                    float alpha = computeSurfaceAlpha(kind, mat.opacity(), u, v);
                    float w = remA * alpha;
                    accR += w * sr;
                    accG += w * sg;
                    accB += w * sb;
                    remA *= (1.0f - alpha);
                    if (remA < 0.04f) {
                        hitOpaqueDist = t;
                        remA = 0.0f;
                        break;
                    }
                    continue;
                }

                accR += remA * sr;
                accG += remA * sg;
                accB += remA * sb;
                remA = 0.0f;
                hitOpaqueDist = t;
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
            if (writeDepth) {
                opaqueDepth[idx] = hitOpaqueDist;
                translucentDepth[idx] = hitTransDist;
            }
        }
    }

    /**
     * Out-of-line voxel hit evaluation (sparse silhouette cutout, adjacent light sample,
     * material micro-shading, and horizon fog) so the hot empty-air DDA loop keeps all
     * stepping registers unspilled. Returns {@code -1} if a sparse plant/torch ray passes through.
     */
    private static int evaluateHitShading(
            VoxelWorld world,
            VoxelMaterial mat,
            SurfaceKind kind,
            int hitFace,
            float u,
            float v,
            int vx,
            int vy,
            int vz,
            float t,
            float fogStart,
            float invFogSpan,
            int fogRgb,
            boolean hasSkyLight,
            float skyDayScale
    ) {
        if (kind == SurfaceKind.TORCH) {
            if (hitFace == FACE_DOWN) {
                return -1;
            }
            if (hitFace == FACE_UP) {
                if (u < 0.40f || u > 0.60f || v < 0.40f || v > 0.60f) {
                    return -1;
                }
            } else if (u < 0.40f || u > 0.60f || v > 0.68f) {
                return -1;
            }
        } else if (kind == SurfaceKind.SPARSE_PLANT) {
            if (v > 0.72f || !sparsePlantHit(u, v, vx, vy, vz)) {
                return -1;
            }
        }

        int adjX = vx;
        int adjY = vy;
        int adjZ = vz;
        switch (hitFace) {
            case FACE_UP -> adjY = vy + 1;
            case FACE_DOWN -> adjY = vy - 1;
            case FACE_NORTH -> adjZ = vz - 1;
            case FACE_SOUTH -> adjZ = vz + 1;
            case FACE_WEST -> adjX = vx - 1;
            default -> adjX = vx + 1;
        }

        int bLight = world.blockLight(adjX, adjY, adjZ);
        int sLight = hasSkyLight ? world.skyLight(adjX, adjY, adjZ) : 0;
        int shaded = shadeMaterialRgbFast(mat, hitFace, u, v, vx, vy, vz, bLight, sLight, skyDayScale);
        if (t > fogStart) {
            float fogFrac = computeFogFactorFast(t, fogStart, invFogSpan, mat.lightEmission());
            if (fogFrac > 0.001f) {
                shaded = lerpRgb(shaded, fogRgb, fogFrac);
            }
        }
        return shaded;
    }

    // =========================================================================
    // 3. Depth-Tested 3D Entity Silhouette Projection (Zero-Allocation)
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
            float[] translucentDepth,
            int[] rectScratch,
            double[] hitScratch
    ) {
        double invWidth2 = 2.0 / width;
        double invHeight2 = 2.0 / height;
        double stepXScale = invWidth2 * cam.tanHalfH();
        double stepRx = cam.rightX() * stepXScale;
        double stepRy = cam.rightY() * stepXScale;
        double stepRz = cam.rightZ() * stepXScale;
        double fogStart = maxDist * 0.60;
        double invFogSpan = 1.0 / Math.max(1.0, maxDist - fogStart);

        for (int ei = 0, n = entities.size(); ei < n; ei++) {
            EntityBox box = entities.get(ei);
            if (!projectBoxBoundsInto(box, cam, eyeX, eyeY, eyeZ, width, height, rectScratch)) {
                continue;
            }
            int x0 = rectScratch[0];
            int y0 = rectScratch[1];
            int x1 = rectScratch[2];
            int y1 = rectScratch[3];

            // Closest possible distance from eye to this AABB for fast per-pixel occlusion reject.
            double nearX = Math.max(box.minX(), Math.min(eyeX, box.maxX())) - eyeX;
            double nearY = Math.max(box.minY(), Math.min(eyeY, box.maxY())) - eyeY;
            double nearZ = Math.max(box.minZ(), Math.min(eyeZ, box.maxZ())) - eyeZ;
            float minPossibleDist = (float) Math.sqrt(nearX * nearX + nearY * nearY + nearZ * nearZ);
            if (minPossibleDist >= maxDist) {
                continue;
            }

            double boxH = Math.max(0.05, box.maxY() - box.minY());
            double invBoxH = 1.0 / boxH;
            double invBoxWX = 1.0 / Math.max(0.01, box.maxX() - box.minX());
            double invBoxWZ = 1.0 / Math.max(0.01, box.maxZ() - box.minZ());
            double boxW = Math.max(0.05, Math.max(box.maxX() - box.minX(), box.maxZ() - box.minZ()));
            boolean humanoid = box.kind() == EntityVisualKind.PLAYER
                    || box.kind() == EntityVisualKind.COMPANION
                    || (box.kind() == EntityVisualKind.HOSTILE && boxH >= 1.35 && boxW <= 1.05);

            double xStartScale = ((x0 + 0.5) * invWidth2 - 1.0) * cam.tanHalfH();
            double offRx = cam.rightX() * xStartScale;
            double offRy = cam.rightY() * xStartScale;
            double offRz = cam.rightZ() * xStartScale;

            for (int py = y0; py < y1; py++) {
                double yScale = (1.0 - (py + 0.5) * invHeight2) * cam.tanHalfV();
                double rx = cam.fwdX() + cam.upX() * yScale + offRx;
                double ry = cam.fwdY() + cam.upY() * yScale + offRy;
                double rz = cam.fwdZ() + cam.upZ() * yScale + offRz;
                int rowOffset = py * width;

                for (int px = x0; px < x1; px++, rx += stepRx, ry += stepRy, rz += stepRz) {
                    int idx = rowOffset + px;
                    float curDepth = opaqueDepth[idx];
                    if (curDepth <= minPossibleDist) {
                        continue;
                    }

                    double invLen = 1.0 / Math.sqrt(rx * rx + ry * ry + rz * rz);
                    double dx = rx * invLen;
                    double dy = ry * invLen;
                    double dz = rz * invLen;

                    if (!intersectRayAabbInto(
                            eyeX, eyeY, eyeZ, dx, dy, dz,
                            box.minX(), box.minY(), box.minZ(),
                            box.maxX(), box.maxY(), box.maxZ(),
                            hitScratch)) {
                        continue;
                    }
                    double tHit = hitScratch[0];
                    if (tHit <= 0.05 || tHit >= curDepth || tHit >= maxDist) {
                        continue;
                    }
                    int hitFace = (int) hitScratch[1];
                    double hx = eyeX + dx * tHit;
                    double hy = eyeY + dy * tHit;
                    double hz = eyeZ + dz * tHit;

                    double v = clamp01((hy - box.minY()) * invBoxH);
                    double u = (hitFace == FACE_WEST || hitFace == FACE_EAST)
                            ? clamp01((hz - box.minZ()) * invBoxWZ)
                            : clamp01((hx - box.minX()) * invBoxWX);

                    int entityRgb = shadeEntityPixel(box.kind(), humanoid, hitFace, u, v, sky.dayFactor);
                    if (entityRgb < 0) {
                        continue;
                    }

                    if (tHit > fogStart) {
                        float fogFrac = computeFogFactorFast(tHit, fogStart, invFogSpan, 0);
                        if (fogFrac > 0.001f) {
                            entityRgb = lerpRgb(entityRgb, sky.fogRgb, fogFrac);
                        }
                    }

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
                if (hitFace != FACE_UP && hitFace != FACE_DOWN && (u < 0.22 || u > 0.78)) {
                    return -1;
                }
                baseRgb = switch (kind) {
                    case PLAYER -> {
                        if (v > 0.90) yield 0x3D2B24;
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
        // Crisp rim contrast along silhouette edges so entities stand out cleanly against foliage/stone.
        boolean border = u < 0.08 || u > 0.92 || v < 0.04 || v > 0.96;
        float light = (0.50f + 0.50f * clamp01(dayFactor)) * faceShade * (border ? 1.10f : 1.0f);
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
        int[] out = new int[4];
        return projectBoxBoundsInto(box, cam, eyeX, eyeY, eyeZ, width, height, out) ? out : null;
    }

    private static boolean projectBoxBoundsInto(
            EntityBox box,
            CameraBasis cam,
            double eyeX, double eyeY, double eyeZ,
            int width, int height,
            int[] outRect
    ) {
        double sxMin = Double.POSITIVE_INFINITY;
        double syMin = Double.POSITIVE_INFINITY;
        double sxMax = Double.NEGATIVE_INFINITY;
        double syMax = Double.NEGATIVE_INFINITY;
        int frontCorners = 0;
        int behindCorners = 0;

        double fwdX = cam.fwdX(), fwdY = cam.fwdY(), fwdZ = cam.fwdZ();
        double rightX = cam.rightX(), rightY = cam.rightY(), rightZ = cam.rightZ();
        double upX = cam.upX(), upY = cam.upY(), upZ = cam.upZ();
        double invTanH = 1.0 / cam.tanHalfH();
        double invTanV = 1.0 / cam.tanHalfV();
        double halfW = 0.5 * width;
        double halfH = 0.5 * height;

        for (int ix = 0; ix < 2; ix++) {
            double dx = (ix == 0 ? box.minX() : box.maxX()) - eyeX;
            for (int iy = 0; iy < 2; iy++) {
                double dy = (iy == 0 ? box.minY() : box.maxY()) - eyeY;
                for (int iz = 0; iz < 2; iz++) {
                    double dz = (iz == 0 ? box.minZ() : box.maxZ()) - eyeZ;
                    double zCam = dx * fwdX + dy * fwdY + dz * fwdZ;
                    if (zCam <= 0.05) {
                        behindCorners++;
                        continue;
                    }
                    frontCorners++;
                    double invZ = 1.0 / zCam;
                    double xCam = dx * rightX + dy * rightY + dz * rightZ;
                    double yCam = dx * upX + dy * upY + dz * upZ;

                    double px = (xCam * invZ * invTanH + 1.0) * halfW;
                    double py = (1.0 - yCam * invZ * invTanV) * halfH;
                    if (px < sxMin) sxMin = px;
                    if (py < syMin) syMin = py;
                    if (px > sxMax) sxMax = px;
                    if (py > syMax) syMax = py;
                }
            }
        }

        if (frontCorners == 0) {
            return false;
        }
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
            return false;
        }
        outRect[0] = x0;
        outRect[1] = y0;
        outRect[2] = x1;
        outRect[3] = y1;
        return true;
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
        double[] out = new double[2];
        return intersectRayAabbInto(ox, oy, oz, dx, dy, dz, minX, minY, minZ, maxX, maxY, maxZ, out) ? out : null;
    }

    private static boolean intersectRayAabbInto(
            double ox, double oy, double oz,
            double dx, double dy, double dz,
            double minX, double minY, double minZ,
            double maxX, double maxY, double maxZ,
            double[] out
    ) {
        double tMin = Double.NEGATIVE_INFINITY;
        double tMax = Double.POSITIVE_INFINITY;
        int hitFace = FACE_NORTH;

        // X slab
        if (Math.abs(dx) < 1e-9) {
            if (ox < minX || ox > maxX) return false;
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
            if (tMin > tMax) return false;
        }

        // Y slab
        if (Math.abs(dy) < 1e-9) {
            if (oy < minY || oy > maxY) return false;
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
            if (tMin > tMax) return false;
        }

        // Z slab
        if (Math.abs(dz) < 1e-9) {
            if (oz < minZ || oz > maxZ) return false;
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
            if (tMin > tMax) return false;
        }

        if (tMax < 0.0) {
            return false;
        }
        out[0] = tMin >= 0.0 ? tMin : tMax;
        out[1] = hitFace;
        return true;
    }

    private static CrosshairHit traceCrosshair(
            VoxelWorld world,
            List<EntityBox> entities,
            double ox, double oy, double oz,
            double dx, double dy, double dz,
            double maxDist,
            double[] hitScratch
    ) {
        int vx = floorInt(ox);
        int vy = floorInt(oy);
        int vz = floorInt(oz);
        int stepX = dx >= 0.0 ? 1 : -1;
        int stepY = dy >= 0.0 ? 1 : -1;
        int stepZ = dz >= 0.0 ? 1 : -1;

        double absDx = Math.abs(dx);
        double absDy = Math.abs(dy);
        double absDz = Math.abs(dz);

        double tDeltaX = absDx < 1e-9 ? 1e30 : 1.0 / absDx;
        double tMaxX = absDx < 1e-9 ? 1e30 : (dx > 0.0 ? (vx + 1.0 - ox) : (ox - vx)) * tDeltaX;
        double tDeltaY = absDy < 1e-9 ? 1e30 : 1.0 / absDy;
        double tMaxY = absDy < 1e-9 ? 1e30 : (dy > 0.0 ? (vy + 1.0 - oy) : (oy - vy)) * tDeltaY;
        double tDeltaZ = absDz < 1e-9 ? 1e30 : 1.0 / absDz;
        double tMaxZ = absDz < 1e-9 ? 1e30 : (dz > 0.0 ? (vz + 1.0 - oz) : (oz - vz)) * tDeltaZ;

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
            if (world.isSectionAir(vx, vy, vz)) {
                int secMinX = vx & ~15;
                int secMinY = vy & ~15;
                int secMinZ = vz & ~15;
                int remX = stepX > 0 ? ((secMinX + 15) - vx) : (vx - secMinX);
                int remY = stepY > 0 ? ((secMinY + 15) - vy) : (vy - secMinY);
                int remZ = stepZ > 0 ? ((secMinZ + 15) - vz) : (vz - secMinZ);
                double tLeave = Math.min(
                        tDeltaX >= 1e29 ? 1e30 : tMaxX + remX * tDeltaX,
                        Math.min(
                                tDeltaY >= 1e29 ? 1e30 : tMaxY + remY * tDeltaY,
                                tDeltaZ >= 1e29 ? 1e30 : tMaxZ + remZ * tDeltaZ));
                if (tLeave > maxDist) {
                    break;
                }
                if (tMaxX < tLeave && remX > 0) {
                    int kx = Math.min(remX, (int) ((tLeave - tMaxX) * absDx));
                    if (kx > 0) {
                        double nt = tMaxX + kx * tDeltaX;
                        if (nt > tLeave) { kx--; nt -= tDeltaX; }
                        vx += kx * stepX;
                        tMaxX = nt;
                    }
                }
                if (tMaxY < tLeave && remY > 0) {
                    int ky = Math.min(remY, (int) ((tLeave - tMaxY) * absDy));
                    if (ky > 0) {
                        double nt = tMaxY + ky * tDeltaY;
                        if (nt > tLeave) { ky--; nt -= tDeltaY; }
                        vy += ky * stepY;
                        tMaxY = nt;
                    }
                }
                if (tMaxZ < tLeave && remZ > 0) {
                    int kz = Math.min(remZ, (int) ((tLeave - tMaxZ) * absDz));
                    if (kz > 0) {
                        double nt = tMaxZ + kz * tDeltaZ;
                        if (nt > tLeave) { kz--; nt -= tDeltaZ; }
                        vz += kz * stepZ;
                        tMaxZ = nt;
                    }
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
        for (int i = 0, n = entities.size(); i < n; i++) {
            EntityBox box = entities.get(i);
            if (intersectRayAabbInto(
                    ox, oy, oz, dx, dy, dz,
                    box.minX(), box.minY(), box.minZ(),
                    box.maxX(), box.maxY(), box.maxZ(),
                    hitScratch) && hitScratch[0] > 0.05 && hitScratch[0] < hitEntDist) {
                hitEntDist = hitScratch[0];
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
    // 4. Pure-Java Unit-Testable Math, Sky, Shading & JPEG/PNG Helpers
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
        double lenSq = rayDirX * rayDirX + rayDirY * rayDirY + rayDirZ * rayDirZ;
        double dx, dy, dz;
        if (lenSq > 1e-18) {
            double invLen = 1.0 / Math.sqrt(lenSq);
            dx = rayDirX * invLen;
            dy = rayDirY * invLen;
            dz = rayDirZ * invLen;
        } else {
            dx = 0.0;
            dy = 0.0;
            dz = 1.0;
        }
        SkyParams sky = getCachedSkyParams(overworldClockTime, rainLevel, thunderLevel, dimensionId);
        return computeSkyRgbFast((float) dx, (float) dy, (float) dz, sky);
    }

    private static int computeSkyRgbFast(float dx, float dy, float dz, SkyParams sky) {
        int base;
        if (dy >= 0.0f) {
            float c = dy > 1.0f ? 1.0f : dy;
            float t = SKY_POW_UP_LUT[(int) (c * SKY_POW_LUT_SIZE + 0.5f)];
            base = lerpRgbUnpacked(sky.horR, sky.horG, sky.horB, sky.zenR, sky.zenG, sky.zenB, t);
        } else {
            float c = -dy > 1.0f ? 1.0f : -dy;
            float t = SKY_POW_DOWN_LUT[(int) (c * SKY_POW_LUT_SIZE + 0.5f)];
            base = lerpRgbUnpacked(sky.horR, sky.horG, sky.horB, sky.nadR, sky.nadG, sky.nadB, t);
        }

        if (sky.dimKind == DimKind.OVERWORLD) {
            // Subtle high cloud band during day/twilight so outdoor sky reads immediately.
            if (dy > 0.10f && dy < 0.62f && sky.dayFactor > 0.12f) {
                float invH = 1.4f / (dy + 0.18f);
                float cx = dx * invH;
                float cz = dz * invH;
                float wave = fastSinF(cx * 1.7f + 0.4f) * fastCosF(cz * 1.5f - 0.3f)
                        + 0.5f * fastSinF(cx * 3.3f - cz * 2.7f);
                if (wave > 0.38f) {
                    float cloudAmt = clamp01((wave - 0.38f) * 0.65f)
                            * (1.0f - Math.abs(dy - 0.32f) * 2.2f)
                            * sky.cloudScale;
                    if (cloudAmt > 0.01f) {
                        base = lerpRgb(base, sky.cloudRgb, clamp01(cloudAmt * 0.68f));
                    }
                }
            }
            // Sun disc during clear/partly-clear day, pale moon disc at night.
            if (sky.rainLevel < 0.75f) {
                float sunDot = dx * sky.sunXf + dy * sky.sunYf + dz * sky.sunZf;
                if (sky.sunYf > -0.15f && sunDot > 0.985f) {
                    float disc = clamp01((sunDot - 0.985f) * (1.0f / 0.012f)) * sky.oneMinusRain;
                    base = lerpRgb(base, 0xFFF8D0, disc);
                } else if (sky.sunYf < 0.10f && (-sunDot) > 0.990f) {
                    float moon = clamp01(((-sunDot) - 0.990f) * (1.0f / 0.008f)) * sky.oneMinusRain;
                    base = lerpRgb(base, 0xD8E4FF, moon * 0.85f);
                }
            }
        } else if (sky.dimKind == DimKind.END && dy > 0.05f) {
            int h = hash3(floorIntF(dx * 64.0f), floorIntF(dy * 64.0f), floorIntF(dz * 64.0f));
            if ((h & 0xFF) > 250) {
                base = lerpRgb(base, 0xD4B8FF, 0.55f);
            }
        }
        return base;
    }

    /**
     * Pure-Java helper: classifies a block ID + map color + light emission into a precomputed
     * {@link VoxelMaterial} with cached RGB colors and texture flags.
     * Uses a lock-free 2-way direct-mapped cache so repeated calls allocate zero objects.
     */
    public static VoxelMaterial classifyBlockMaterial(String blockId, int mapColorRgb, int lightEmission) {
        int h = mixIdKey(blockId, mapColorRgb, lightEmission);
        int idx0 = h & ID_CACHE_MASK;
        IdMaterialEntry e0 = ID_MATERIAL_CACHE[idx0];
        if (e0 != null && e0.matches(blockId, mapColorRgb, lightEmission)) {
            return e0.material;
        }
        int idx1 = idx0 ^ 1;
        IdMaterialEntry e1 = ID_MATERIAL_CACHE[idx1];
        if (e1 != null && e1.matches(blockId, mapColorRgb, lightEmission)) {
            return e1.material;
        }

        VoxelMaterial mat = classifyBlockMaterialUncached(blockId, mapColorRgb, lightEmission);
        IdMaterialEntry entry = new IdMaterialEntry(blockId, mapColorRgb, lightEmission, mat);
        if (e0 == null) {
            ID_MATERIAL_CACHE[idx0] = entry;
        } else if (e1 == null) {
            ID_MATERIAL_CACHE[idx1] = entry;
        } else {
            ID_MATERIAL_CACHE[((h >>> 10) & 1) == 0 ? idx0 : idx1] = entry;
        }
        return mat;
    }

    private static VoxelMaterial classifyBlockMaterialUncached(String blockId, int mapColorRgb, int lightEmission) {
        String low = normalizeAsciiLowerTrim(blockId);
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

        int topRgb = resolveBlockBaseRgbNormalized(low, path, mapColorRgb, FACE_UP);
        int sideRgb = resolveBlockBaseRgbNormalized(low, path, mapColorRgb, FACE_NORTH);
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
        String low = normalizeAsciiLowerTrim(blockId);
        int colon = low.indexOf(':');
        String path = colon >= 0 ? low.substring(colon + 1) : low;
        return resolveBlockBaseRgbNormalized(low, path, mapColorRgb, faceDir);
    }

    private static int resolveBlockBaseRgbNormalized(String low, String path, int mapColorRgb, int faceDir) {
        int mapRgb = mapColorRgb & 0x00FFFFFF;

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
            return 0xCBE8F6;
        }

        if (path.equals("grass_block")) {
            return faceDir == FACE_UP ? 0x5CA83C : 0x8A6340;
        }
        if (path.equals("mycelium")) {
            return faceDir == FACE_UP ? 0x7E6A7C : 0x846042;
        }
        if (path.equals("podzol")) {
            return faceDir == FACE_UP ? 0x6E4C28 : 0x846042;
        }

        boolean isLog = path.contains("log") || path.contains("_wood") || path.contains("bark");
        boolean isPlanks = path.contains("planks") || path.contains("door") || path.contains("fence")
                || path.contains("stairs") || path.contains("slab");

        if (path.contains("cherry") || path.contains("sakura") || path.contains("peach_leaves")
                || path.contains("pink_blossom") || path.contains("pink_petals")) {
            if (isLog) return 0x4A2B36;
            if (isPlanks) return 0xDF9EA8;
            return 0xF49AC0;
        }
        if (path.contains("pink") || path.contains("peony") || path.contains("blossom")
                || path.contains("flowering_azalea")) {
            return 0xEE8BB6;
        }
        if (path.contains("jacaranda") || path.contains("lavender") || path.contains("wisteria")
                || path.contains("lilac")) {
            if (isLog) return 0x5B4B6B;
            return 0xA070DC;
        }
        if (path.contains("latex")) {
            if (path.contains("white") || path.contains("pale")) return 0xE6DCF2;
            if (path.contains("dark") || path.contains("black")) return 0x3A244A;
            if (path.contains("crystal") || path.contains("stalactite") || path.contains("glow")) return 0xB87AF0;
            return 0x824EC2;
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

        if (mapRgb != 0) {
            return mapRgb;
        }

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
        float skyDayScale = (0.20f + 0.80f * clamp01(dayFactor)) * (1.0f / 15.0f);
        return shadeMaterialRgbFast(mat, faceDir, u, v, bx, by, bz, blockLight, skyLight, skyDayScale);
    }

    /**
     * Zero-allocation per-pixel block shader using precomputed {@link VoxelMaterial} fields and LUTs.
     */
    private static int shadeMaterialRgbFast(
            VoxelMaterial mat,
            int faceDir,
            double u,
            double v,
            int bx,
            int by,
            int bz,
            int blockLight,
            int skyLight,
            float skyDayScale
    ) {
        int rgb = faceDir == FACE_UP ? mat.baseRgbTop() : mat.baseRgbSide();
        int flags = mat.styleFlags();
        int lightEmission = mat.lightEmission();
        double cu = u <= 0.0 ? 0.0 : (u >= 1.0 ? 1.0 : u);
        double cv = v <= 0.0 ? 0.0 : (v >= 1.0 ? 1.0 : v);
        int tx = (int) (cu * 16.0);
        if (tx > 15) tx = 15;
        int ty = (int) (cv * 16.0);
        if (ty > 15) ty = 15;

        float patternMod = 1.0f;

        switch (mat.surfaceKind()) {
            case GRASS_BLOCK -> {
                if (faceDir == FACE_UP) {
                    int h = hash3((bx << 4) + tx, by, (bz << 4) + ty);
                    patternMod = 0.88f + (h & 0x1F) * (0.22f / 31.0f);
                } else if (faceDir != FACE_DOWN) {
                    int jagged = 11 + (hash3((bx << 4) + tx, by, bz) & 3);
                    if (ty >= jagged) {
                        rgb = (flags & FLAG_MYCELIUM) != 0 ? 0x7E6A7C
                                : ((flags & FLAG_PODZOL) != 0 ? 0x6E4C28 : 0x5CA83C);
                        patternMod = 0.92f + (hash3(tx, ty, bx ^ bz) & 0xF) * (0.16f / 15.0f);
                    } else {
                        int h = hash3((bx << 4) + tx, (by << 4) + ty, bz);
                        patternMod = 0.85f + (h & 0x1F) * (0.26f / 31.0f);
                    }
                } else {
                    int h = hash3((bx << 4) + tx, by, (bz << 4) + ty);
                    patternMod = 0.86f + (h & 0xF) * (0.22f / 15.0f);
                }
            }
            case LEAVES -> {
                int h = hash3((bx << 3) + (tx >> 1), (by << 3) + (ty >> 1), (bz << 3) + (faceDir & 7));
                patternMod = LEAF_PATTERN_LUT[h & 0x3F];
            }
            case BRICK -> {
                int row = ty >> 2;
                boolean horizMortar = (ty & 3) == 0;
                int shiftedX = (tx + ((row & 1) << 2)) & 7;
                if (horizMortar || shiftedX == 0) {
                    patternMod = 0.68f;
                } else {
                    int h = hash3((bx << 2) + (tx >> 2), (by << 2) + row, (bz << 2) + (faceDir & 3));
                    patternMod = 0.90f + (h & 0x1F) * (0.20f / 31.0f);
                }
            }
            case PLANKS -> {
                if ((flags & FLAG_CHEST) != 0 && faceDir != FACE_UP && faceDir != FACE_DOWN
                        && tx >= 6 && tx <= 9 && ty >= 8 && ty <= 11) {
                    rgb = 0xD8DCE4;
                    patternMod = 1.05f;
                } else {
                    int plankRow = ty >> 2;
                    boolean seam = (ty & 3) == 0;
                    int jointX = (hash3(bx, (by << 2) + plankRow, bz) & 7) + 4;
                    if (seam || tx == jointX) {
                        patternMod = 0.74f;
                    } else {
                        int grain = hash3((bx << 4) + (tx >> 1), (by << 4) + ty, bz + plankRow) & 0xF;
                        patternMod = 0.92f + grain * (0.16f / 15.0f);
                    }
                }
            }
            case LOG -> {
                if (faceDir == FACE_UP || faceDir == FACE_DOWN) {
                    double du = cu - 0.5;
                    double dv = cv - 0.5;
                    double distSq = du * du + dv * dv;
                    if (distSq < 0.1296) { // 0.36^2
                        double dist = Math.sqrt(distSq);
                        rgb = lerpRgb(rgb, 0xC8A472, 0.65f);
                        patternMod = ((int) (dist * 18.0) & 1) == 0 ? 0.90f : 1.06f;
                    } else {
                        patternMod = 0.80f;
                    }
                } else if ((flags & FLAG_BIRCH) != 0) {
                    int h = hash3((bx << 2) + (tx >> 2), (by << 4) + ty, (bz << 2) + faceDir);
                    patternMod = (h & 0x1F) < 4 ? 0.32f : 0.94f + (h & 7) * (0.10f / 7.0f);
                } else {
                    int stripe = hash3((bx << 4) + tx, (by << 2) + (ty >> 2), bz + faceDir) & 0xF;
                    patternMod = 0.80f + stripe * (0.32f / 15.0f);
                }
            }
            case STONE_ORE -> {
                int h = hash3((bx << 3) + (tx >> 1), (by << 3) + (ty >> 1), bz);
                if ((h & 0x1F) < 4) {
                    rgb = mat.accentRgb();
                    patternMod = 1.18f;
                } else {
                    rgb = (flags & FLAG_DEEPSLATE) != 0 ? 0x4E5058 : 0x7E8288;
                    patternMod = 0.88f + (h & 0xF) * (0.20f / 15.0f);
                }
            }
            case MACHINE -> {
                boolean border = tx == 0 || tx == 15 || ty == 0 || ty == 15;
                if (border) {
                    patternMod = 0.72f;
                } else {
                    boolean innerScreen = tx >= 3 && tx <= 12 && ty >= 4 && ty <= 11;
                    if (innerScreen && (flags & FLAG_TERMINAL) != 0) {
                        rgb = 0x52D8F2;
                        patternMod = 1.12f;
                    } else if (innerScreen && (flags & FLAG_FURNACE) != 0
                            && faceDir != FACE_UP && faceDir != FACE_DOWN) {
                        rgb = 0x2A2424;
                        patternMod = 0.90f;
                    } else {
                        int h = hash3((bx << 3) + (tx >> 1), (by << 3) + (ty >> 1), bz);
                        patternMod = 0.92f + (h & 0xF) * (0.14f / 15.0f);
                    }
                }
            }
            case GLASS, STAINED_GLASS -> {
                boolean border = cu < 0.07 || cu > 0.93 || cv < 0.07 || cv > 0.93;
                if (border) {
                    rgb = lerpRgb(rgb, 0xFFFFFF, 0.55f);
                    patternMod = 1.08f;
                } else {
                    double d = cu - cv;
                    if (Math.abs(d - 0.18) < 0.055 || Math.abs(d + 0.30) < 0.035) {
                        rgb = lerpRgb(rgb, 0xFFFFFF, 0.48f);
                        patternMod = 1.10f;
                    } else {
                        patternMod = 0.96f;
                    }
                }
            }
            case WATER -> {
                double wx = bx + cu;
                double wz = bz + cv;
                float ripple = fastSin(wx * 3.8 + wz * 2.9) * fastCos(wz * 4.1 - wx * 1.7);
                patternMod = 0.90f + ripple * 0.12f;
            }
            case EMISSIVE, TORCH -> {
                if (mat.surfaceKind() == SurfaceKind.TORCH && faceDir != FACE_UP && cv < 0.50) {
                    rgb = 0x7A5432;
                    patternMod = 0.95f;
                } else {
                    int h = hash3((bx << 3) + (tx >> 1), (by << 3) + (ty >> 1), bz);
                    patternMod = 0.96f + (h & 0xF) * (0.14f / 15.0f);
                }
            }
            default -> {
                boolean edge = tx == 0 || tx == 15 || ty == 0 || ty == 15;
                int h = hash3((bx << 3) + (tx >> 1), (by << 3) + (ty >> 1), (bz << 3) + (faceDir & 7));
                patternMod = (0.91f + (h & 0x1F) * (0.16f / 31.0f)) * (edge ? 0.93f : 1.0f);
            }
        }

        float faceShade = faceShadeMultiplier(faceDir);
        int clBlock = blockLight < 0 ? 0 : (blockLight > 15 ? 15 : blockLight);
        int clEmit = lightEmission < 0 ? 0 : (lightEmission > 15 ? 15 : lightEmission);
        int effBlockLight = clBlock >= clEmit ? clBlock : clEmit;
        int effSkyLight = skyLight < 0 ? 0 : (skyLight > 15 ? 15 : skyLight);

        float skyIntensity = effSkyLight * skyDayScale;
        float blockIntensity = INV_15_LUT[effBlockLight];
        float lightLevel;
        SurfaceKind sk = mat.surfaceKind();
        if (sk == SurfaceKind.EMISSIVE || sk == SurfaceKind.TORCH || lightEmission >= 10) {
            lightLevel = 1.05f;
            faceShade = 0.88f + 0.12f * faceShade;
        } else {
            lightLevel = 0.24f + 0.76f * (skyIntensity >= blockIntensity ? skyIntensity : blockIntensity);
        }

        float totalScale = patternMod * faceShade * lightLevel;
        int r = (int) (((rgb >> 16) & 0xFF) * totalScale + 0.5f);
        int g = (int) (((rgb >> 8) & 0xFF) * totalScale + 0.5f);
        int b = (int) ((rgb & 0xFF) * totalScale + 0.5f);

        if (blockIntensity > skyIntensity + 0.12f && sk != SurfaceKind.EMISSIVE) {
            float warm = (blockIntensity - skyIntensity) * 0.18f;
            r = (int) (r * (1.0f + warm * 0.95f) + 0.5f);
            g = (int) (g * (1.0f + warm * 0.35f) + 0.5f);
            b = (int) (b * (1.0f - warm * 0.30f) + 0.5f);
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
     * Pure-Java headless-safe baseline JPEG encoder from a packed {@code 0x00RRGGBB} pixel buffer.
     * Always produces valid {@code FF D8 ... FF D9} JFIF 1.01 JPEG bytes without allocating a
     * {@link BufferedImage} or invoking {@code ImageIO}.
     */
    public static byte[] encodeJpeg(int[] rgbPixels, int width, int height, float quality) throws IOException {
        if (width <= 0 || height <= 0) {
            throw new IllegalArgumentException("Invalid JPEG dimensions: " + width + "x" + height);
        }
        if (rgbPixels == null || rgbPixels.length < width * height) {
            throw new IllegalArgumentException("Pixel buffer too small for " + width + "x" + height);
        }
        JpegScratch scratch = borrowJpegScratch();
        try {
            return FastJpegEncoder.encode(rgbPixels, width, height, normalizeQuality(quality), scratch);
        } finally {
            releaseJpegScratch(scratch);
        }
    }

    /**
     * Pure-Java headless-safe JPEG encoder for a {@link BufferedImage}.
     */
    public static byte[] encodeJpeg(BufferedImage image, float quality) throws IOException {
        if (image == null) {
            throw new IllegalArgumentException("Image must not be null");
        }
        int w = image.getWidth();
        int h = image.getHeight();
        int type = image.getType();
        if ((type == BufferedImage.TYPE_INT_RGB || type == BufferedImage.TYPE_INT_ARGB)
                && image.getRaster().getDataBuffer() instanceof DataBufferInt dbi) {
            int[] data = dbi.getData();
            if (data.length >= w * h) {
                return encodeJpeg(data, w, h, quality);
            }
        }
        int[] pixels = new int[w * h];
        image.getRGB(0, 0, w, h, pixels, 0, w);
        return encodeJpeg(pixels, w, h, quality);
    }

    /**
     * Pure-Java headless-safe lossless 24-bit RGB PNG encoder from a packed {@code 0x00RRGGBB} buffer.
     * Produces standard PNG bytes ({@code 89 50 4E 47 0D 0A 1A 0A ... IEND}) with zero {@link BufferedImage}
     * or {@code ImageIO} allocations.
     */
    public static byte[] encodePng(int[] rgbPixels, int width, int height) throws IOException {
        if (width <= 0 || height <= 0) {
            throw new IllegalArgumentException("Invalid PNG dimensions: " + width + "x" + height);
        }
        if (rgbPixels == null || rgbPixels.length < width * height) {
            throw new IllegalArgumentException("Pixel buffer too small for " + width + "x" + height);
        }
        PngScratch scratch = borrowPngScratch();
        try {
            return FastPngEncoder.encode(rgbPixels, width, height, scratch);
        } finally {
            releasePngScratch(scratch);
        }
    }

    /**
     * Offloads JPEG encoding of a pixel buffer to the bounded low-priority daemon executor so
     * callers on the Minecraft server thread never incur encoding spikes.
     */
    public static CompletableFuture<byte[]> encodeJpegAsync(int[] rgbPixels, int width, int height, float quality) {
        if (width <= 0 || height <= 0 || rgbPixels == null || rgbPixels.length < width * height) {
            return CompletableFuture.failedFuture(new IllegalArgumentException("Invalid JPEG dimensions or buffer"));
        }
        int[] snapshot = Arrays.copyOf(rgbPixels, width * height);
        float q = normalizeQuality(quality);
        CompletableFuture<byte[]> future = new CompletableFuture<>();
        try {
            POV_ENCODE_EXECUTOR.execute(() -> {
                try {
                    future.complete(encodeJpeg(snapshot, width, height, q));
                } catch (Throwable t) {
                    future.completeExceptionally(t);
                }
            });
        } catch (RejectedExecutionException rex) {
            future.completeExceptionally(rex);
        }
        return future;
    }

    /**
     * Offloads lossless PNG encoding of a pixel buffer to the bounded low-priority daemon executor.
     */
    public static CompletableFuture<byte[]> encodePngAsync(int[] rgbPixels, int width, int height) {
        if (width <= 0 || height <= 0 || rgbPixels == null || rgbPixels.length < width * height) {
            return CompletableFuture.failedFuture(new IllegalArgumentException("Invalid PNG dimensions or buffer"));
        }
        int[] snapshot = Arrays.copyOf(rgbPixels, width * height);
        CompletableFuture<byte[]> future = new CompletableFuture<>();
        try {
            POV_ENCODE_EXECUTOR.execute(() -> {
                try {
                    future.complete(encodePng(snapshot, width, height));
                } catch (Throwable t) {
                    future.completeExceptionally(t);
                }
            });
        } catch (RejectedExecutionException rex) {
            future.completeExceptionally(rex);
        }
        return future;
    }

    // =========================================================================
    // 5. ServerLevel Snapshotter (Flat Chunk Sections, Light DataLayers & Entities)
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
        int rawSize = raw.size();
        if (rawSize == 0) {
            return List.of();
        }
        // Primitive-distance insertion sort for nearest <= 40 entities (no Comparator/lambda boxing).
        int limit = Math.min(rawSize, 40);
        Entity[] topEntities = new Entity[limit];
        double[] topDists = new double[limit];
        int count = 0;
        for (int i = 0; i < rawSize; i++) {
            Entity e = raw.get(i);
            double dSq = e.distanceToSqr(eye);
            if (count < limit) {
                int pos = count++;
                while (pos > 0 && topDists[pos - 1] > dSq) {
                    topDists[pos] = topDists[pos - 1];
                    topEntities[pos] = topEntities[pos - 1];
                    pos--;
                }
                topDists[pos] = dSq;
                topEntities[pos] = e;
            } else if (dSq < topDists[limit - 1]) {
                int pos = limit - 1;
                while (pos > 0 && topDists[pos - 1] > dSq) {
                    topDists[pos] = topDists[pos - 1];
                    topEntities[pos] = topEntities[pos - 1];
                    pos--;
                }
                topDists[pos] = dSq;
                topEntities[pos] = e;
            }
        }

        List<EntityBox> boxes = new ArrayList<>(count);
        for (int i = 0; i < count; i++) {
            Entity e = topEntities[i];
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
     * Thread-safe, read-only flat snapshot of loaded {@link LevelChunkSection}s and lighting
     * {@link DataLayer}s surrounding the companion eye. Never triggers chunk loading and never
     * calls back into {@link ServerLevel} from parallel raycast worker threads.
     */
    private static final class ServerChunkVoxelWorld implements VoxelWorld, BlockGetter {
        static final int SEC_UNLOADED = -1;
        static final int SEC_AIR = -2;

        private final int minY;
        private final int maxY;
        private final int height;
        private final int minSectionY;
        private final int sectionCount;
        private final int minChunkX;
        private final int minChunkZ;
        private final int chunkSpan;
        private final int minLightSecY;
        private final int lightSecSpan;
        private final boolean hasSkyLight;
        private final boolean[] chunkLoaded;
        private final LevelChunkSection[] sectionsFlat;
        private final int[] highestFilledSecY;
        private final DataLayer[] blockLightLayers;
        private final DataLayer[] skyLightLayers;

        private ServerChunkVoxelWorld(
                int minY,
                int maxY,
                int minSectionY,
                int sectionCount,
                int minChunkX,
                int minChunkZ,
                int chunkSpan,
                int minLightSecY,
                int lightSecSpan,
                boolean hasSkyLight,
                boolean[] chunkLoaded,
                LevelChunkSection[] sectionsFlat,
                int[] highestFilledSecY,
                DataLayer[] blockLightLayers,
                DataLayer[] skyLightLayers
        ) {
            this.minY = minY;
            this.maxY = maxY;
            this.height = maxY - minY;
            this.minSectionY = minSectionY;
            this.sectionCount = sectionCount;
            this.minChunkX = minChunkX;
            this.minChunkZ = minChunkZ;
            this.chunkSpan = chunkSpan;
            this.minLightSecY = minLightSecY;
            this.lightSecSpan = lightSecSpan;
            this.hasSkyLight = hasSkyLight;
            this.chunkLoaded = chunkLoaded;
            this.sectionsFlat = sectionsFlat;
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
            int totalChunks = span * span;

            int minY = level.getMinY();
            int maxY = level.getMaxY();
            int minSecY = minY >> 4;
            int secCount = Math.max(1, level.getSectionsCount());

            int eyeSecY = floorInt(eyeY) >> 4;
            int minLightSec = Math.max(minSecY - 1, eyeSecY - chunkRadius - 1);
            int maxLightSec = Math.min(minSecY + secCount, eyeSecY + chunkRadius + 1);
            int lightSpan = Math.max(1, maxLightSec - minLightSec + 1);

            boolean[] loaded = new boolean[totalChunks];
            LevelChunkSection[] flatSecs = new LevelChunkSection[totalChunks * secCount];
            int[] highestFilled = new int[totalChunks];
            Arrays.fill(highestFilled, minSecY - 1);
            DataLayer[] blockLights = new DataLayer[totalChunks * lightSpan];
            DataLayer[] skyLights = hasSkyLight ? new DataLayer[totalChunks * lightSpan] : null;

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
                    loaded[ci] = true;
                    LevelChunkSection[] secs = chunk.getSections();
                    int hiIdx = -1;
                    if (secs != null) {
                        int secBase = ci * secCount;
                        int copyLen = Math.min(secs.length, secCount);
                        for (int i = 0; i < copyLen; i++) {
                            LevelChunkSection s = secs[i];
                            if (s != null && !s.hasOnlyAir()) {
                                flatSecs[secBase + i] = s;
                                hiIdx = i;
                            }
                        }
                    }
                    highestFilled[ci] = hiIdx >= 0 ? (minSecY + hiIdx) : (minSecY - 1);

                    if (blockListener != null || skyListener != null) {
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
            }

            return new ServerChunkVoxelWorld(
                    minY, maxY, minSecY, secCount,
                    minCx, minCz, span,
                    minLightSec, lightSpan,
                    hasSkyLight,
                    loaded, flatSecs, highestFilled, blockLights, skyLights);
        }

        /**
         * Returns {@link #SEC_UNLOADED} if outside loaded chunks, {@link #SEC_AIR} if the section
         * contains only air, or the non-negative flat index into {@link #sectionsFlat}.
         */
        int sectionStatus(int worldSecX, int worldSecY, int worldSecZ) {
            int cx = worldSecX - minChunkX;
            int cz = worldSecZ - minChunkZ;
            if (cx < 0 || cx >= chunkSpan || cz < 0 || cz >= chunkSpan) {
                return SEC_UNLOADED;
            }
            int ci = cz * chunkSpan + cx;
            if (!chunkLoaded[ci]) {
                return SEC_UNLOADED;
            }
            int si = worldSecY - minSectionY;
            if (si < 0 || si >= sectionCount) {
                return SEC_AIR;
            }
            int flatIdx = ci * sectionCount + si;
            return sectionsFlat[flatIdx] == null ? SEC_AIR : flatIdx;
        }

        LevelChunkSection sectionDirect(int flatIdx) {
            return sectionsFlat[flatIdx];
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
            if (sec == null) {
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
            int st = sectionStatus(x >> 4, y >> 4, z >> 4);
            return st == SEC_AIR;
        }

        @Override
        public VoxelMaterial sampleBlock(int x, int y, int z) {
            int st = sectionStatus(x >> 4, y >> 4, z >> 4);
            if (st == SEC_UNLOADED) {
                return null;
            }
            if (st == SEC_AIR) {
                return AIR_MATERIAL;
            }
            BlockState state = sectionsFlat[st].getBlockState(x & 15, y & 15, z & 15);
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
            int st = sectionStatus(x >> 4, y >> 4, z >> 4);
            return st >= 0 ? sectionsFlat[st] : null;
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
                return isSky && worldSecY > highestFilledSecY[ci] ? 15 : 0;
            }
            return dl.get(x & 15, y & 15, z & 15);
        }
    }

    private static VoxelMaterial resolveBlockStateMaterial(
            BlockState state,
            BlockGetter getter,
            int x, int y, int z
    ) {
        // Lock-free 2-way identity cache (BlockStates are immutable singletons in Minecraft).
        int ih = mixInt(System.identityHashCode(state));
        int idx0 = ih & STATE_FAST_CACHE_MASK;
        StateMaterialEntry e0 = STATE_FAST_CACHE[idx0];
        if (e0 != null && e0.state == state) {
            return e0.material;
        }
        int idx1 = idx0 ^ 1;
        StateMaterialEntry e1 = STATE_FAST_CACHE[idx1];
        if (e1 != null && e1.state == state) {
            return e1.material;
        }

        VoxelMaterial cached = MATERIAL_CACHE.get(state);
        if (cached != null) {
            STATE_FAST_CACHE[e0 == null ? idx0 : (e1 == null ? idx1 : (((ih >>> 11) & 1) == 0 ? idx0 : idx1))] =
                    new StateMaterialEntry(state, cached);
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
            BlockPos.MutableBlockPos mpos = MUTABLE_POS.get();
            mpos.set(x, y, z);
            mapCol = state.getMapColor(getter, mpos).col;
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
        STATE_FAST_CACHE[e0 == null ? idx0 : (e1 == null ? idx1 : (((ih >>> 11) & 1) == 0 ? idx0 : idx1))] =
                new StateMaterialEntry(state, mat);
        return mat;
    }

    // =========================================================================
    // 6. Sky / Atmosphere Parameters, Caches & Utility Math
    // =========================================================================

    private enum DimKind {
        OVERWORLD,
        NETHER,
        END,
        LATEX
    }

    private static final class SkyParams {
        final DimKind dimKind;
        final boolean hasSkyLight;
        final float dayFactor;
        final float rainLevel;
        final float oneMinusRain;
        final float cloudScale;
        final int cloudRgb;
        final int zenR, zenG, zenB;
        final int horR, horG, horB;
        final int nadR, nadG, nadB;
        final int fogRgb;
        final float sunXf, sunYf, sunZf;

        private SkyParams(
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
            this.dimKind = dimKind;
            this.hasSkyLight = hasSkyLight;
            this.dayFactor = dayFactor;
            this.rainLevel = rainLevel;
            this.oneMinusRain = 1.0f - rainLevel;
            this.cloudScale = dayFactor * (1.0f - 0.5f * thunderLevel);
            this.cloudRgb = rainLevel > 0.3f ? 0x9CA4B0 : 0xF5F8FF;
            this.zenR = (zenithRgb >> 16) & 0xFF;
            this.zenG = (zenithRgb >> 8) & 0xFF;
            this.zenB = zenithRgb & 0xFF;
            this.horR = (horizonRgb >> 16) & 0xFF;
            this.horG = (horizonRgb >> 8) & 0xFF;
            this.horB = horizonRgb & 0xFF;
            this.nadR = (nadirRgb >> 16) & 0xFF;
            this.nadG = (nadirRgb >> 8) & 0xFF;
            this.nadB = nadirRgb & 0xFF;
            this.fogRgb = fogRgb;
            this.sunXf = (float) sunX;
            this.sunYf = (float) sunY;
            this.sunZf = (float) sunZ;
        }

        static SkyParams from(long dayTick, float rawRain, float rawThunder, String dimensionId) {
            float rain = clamp01(Float.isFinite(rawRain) ? rawRain : 0.0f);
            float thunder = clamp01(Float.isFinite(rawThunder) ? rawThunder : 0.0f);
            String dim = normalizeAsciiLowerTrim(dimensionId);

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

    private static SkyParams getCachedSkyParams(
            long overworldClockTime,
            float rainLevel,
            float thunderLevel,
            String dimensionId
    ) {
        long dayTick = (overworldClockTime >= 0L && overworldClockTime < 24_000L)
                ? overworldClockTime
                : Math.floorMod(overworldClockTime, 24_000L);
        int rBits = Float.floatToRawIntBits(rainLevel);
        int tBits = Float.floatToRawIntBits(thunderLevel);
        int dh = dimensionId != null ? dimensionId.hashCode() : 0;
        int h = mixInt((int) dayTick ^ (rBits * 31) ^ (tBits * 131) ^ (dh * 17));
        int idx0 = h & SKY_CACHE_MASK;
        SkyCacheEntry e0 = SKY_PARAMS_CACHE[idx0];
        if (e0 != null && e0.matches(dayTick, rBits, tBits, dimensionId)) {
            return e0.params;
        }
        int idx1 = idx0 ^ 1;
        SkyCacheEntry e1 = SKY_PARAMS_CACHE[idx1];
        if (e1 != null && e1.matches(dayTick, rBits, tBits, dimensionId)) {
            return e1.params;
        }
        SkyParams params = SkyParams.from(dayTick, rainLevel, thunderLevel, dimensionId);
        SkyCacheEntry entry = new SkyCacheEntry(dayTick, rBits, tBits, dimensionId, params);
        if (e0 == null) {
            SKY_PARAMS_CACHE[idx0] = entry;
        } else if (e1 == null) {
            SKY_PARAMS_CACHE[idx1] = entry;
        } else {
            SKY_PARAMS_CACHE[((h >>> 5) & 1) == 0 ? idx0 : idx1] = entry;
        }
        return params;
    }

    private static final class StateMaterialEntry {
        final BlockState state;
        final VoxelMaterial material;

        StateMaterialEntry(BlockState state, VoxelMaterial material) {
            this.state = state;
            this.material = material;
        }
    }

    private static final class IdMaterialEntry {
        final String rawBlockId;
        final int mapColorRgb;
        final int lightEmission;
        final VoxelMaterial material;

        IdMaterialEntry(String rawBlockId, int mapColorRgb, int lightEmission, VoxelMaterial material) {
            this.rawBlockId = rawBlockId;
            this.mapColorRgb = mapColorRgb;
            this.lightEmission = lightEmission;
            this.material = material;
        }

        boolean matches(String blockId, int mapColor, int emission) {
            if (this.mapColorRgb != mapColor || this.lightEmission != emission) {
                return false;
            }
            if (this.rawBlockId == blockId) {
                return true;
            }
            return this.rawBlockId != null && this.rawBlockId.equals(blockId);
        }
    }

    private static final class SkyCacheEntry {
        final long dayTick;
        final int rainBits;
        final int thunderBits;
        final String rawDim;
        final SkyParams params;

        SkyCacheEntry(long dayTick, int rainBits, int thunderBits, String rawDim, SkyParams params) {
            this.dayTick = dayTick;
            this.rainBits = rainBits;
            this.thunderBits = thunderBits;
            this.rawDim = rawDim;
            this.params = params;
        }

        boolean matches(long tick, int rBits, int tBits, String dim) {
            if (this.dayTick != tick || this.rainBits != rBits || this.thunderBits != tBits) {
                return false;
            }
            if (this.rawDim == dim) {
                return true;
            }
            return this.rawDim != null && this.rawDim.equals(dim);
        }
    }

    // =========================================================================
    // 7. Pooled Scratch Buffers (Zero Per-Frame Array Allocations)
    // =========================================================================

    private static final class RenderScratch {
        int[] rgb = new int[DEFAULT_WIDTH * DEFAULT_HEIGHT];
        float[] opaqueDepth = new float[DEFAULT_WIDTH * DEFAULT_HEIGHT];
        float[] translucentDepth = new float[DEFAULT_WIDTH * DEFAULT_HEIGHT];
        final int[] entityRect = new int[4];
        final double[] hitOut = new double[2];
        final JpegScratch jpeg = new JpegScratch();

        void ensureCapacity(int pixelCount, boolean needDepth) {
            if (rgb.length < pixelCount) {
                rgb = new int[pixelCount];
            }
            if (needDepth) {
                if (opaqueDepth.length < pixelCount) {
                    opaqueDepth = new float[pixelCount];
                }
                if (translucentDepth.length < pixelCount) {
                    translucentDepth = new float[pixelCount];
                }
            }
        }
    }

    private static RenderScratch borrowRenderScratch(int pixelCount, boolean needDepth) {
        for (int i = 0; i < SCRATCH_POOL_SIZE; i++) {
            if (RENDER_SCRATCH_POOL.get(i) != null) {
                RenderScratch s = RENDER_SCRATCH_POOL.getAndSet(i, null);
                if (s != null) {
                    s.ensureCapacity(pixelCount, needDepth);
                    return s;
                }
            }
        }
        RenderScratch s = new RenderScratch();
        s.ensureCapacity(pixelCount, needDepth);
        return s;
    }

    private static void releaseRenderScratch(RenderScratch scratch) {
        for (int i = 0; i < SCRATCH_POOL_SIZE; i++) {
            if (RENDER_SCRATCH_POOL.get(i) == null
                    && RENDER_SCRATCH_POOL.compareAndSet(i, null, scratch)) {
                return;
            }
        }
    }

    private static JpegScratch borrowJpegScratch() {
        for (int i = 0; i < SCRATCH_POOL_SIZE; i++) {
            if (JPEG_SCRATCH_POOL.get(i) != null) {
                JpegScratch s = JPEG_SCRATCH_POOL.getAndSet(i, null);
                if (s != null) {
                    return s;
                }
            }
        }
        return new JpegScratch();
    }

    private static void releaseJpegScratch(JpegScratch scratch) {
        for (int i = 0; i < SCRATCH_POOL_SIZE; i++) {
            if (JPEG_SCRATCH_POOL.get(i) == null
                    && JPEG_SCRATCH_POOL.compareAndSet(i, null, scratch)) {
                return;
            }
        }
    }

    private static PngScratch borrowPngScratch() {
        for (int i = 0; i < SCRATCH_POOL_SIZE; i++) {
            if (PNG_SCRATCH_POOL.get(i) != null) {
                PngScratch s = PNG_SCRATCH_POOL.getAndSet(i, null);
                if (s != null) {
                    return s;
                }
            }
        }
        return new PngScratch();
    }

    private static void releasePngScratch(PngScratch scratch) {
        for (int i = 0; i < SCRATCH_POOL_SIZE; i++) {
            if (PNG_SCRATCH_POOL.get(i) == null
                    && PNG_SCRATCH_POOL.compareAndSet(i, null, scratch)) {
                return;
            }
        }
    }

    // =========================================================================
    // 8. Pure-Java Baseline DCT JPEG Encoder (ITU-T T.81 / JFIF 1.01, YCbCr 4:2:0)
    // =========================================================================

    private static final class JpegSlice {
        final float[] y0 = new float[64];
        final float[] y1 = new float[64];
        final float[] y2 = new float[64];
        final float[] y3 = new float[64];
        final float[] cb = new float[64];
        final float[] cr = new float[64];
        byte[] out;
        int pos;
        long bitBuf;
        int bitCount;

        JpegSlice(int initialCap) {
            this.out = new byte[initialCap];
        }

        void reset() {
            pos = 0;
            bitBuf = 0L;
            bitCount = 0;
        }

        void ensureFree(int extra) {
            int needed = pos + extra;
            if (needed > out.length) {
                int newCap = Math.max(needed, out.length << 1);
                out = Arrays.copyOf(out, newCap);
            }
        }

        void writeByte(int b) {
            if (pos >= out.length) {
                out = Arrays.copyOf(out, out.length << 1);
            }
            out[pos++] = (byte) b;
        }

        void writeBytes(byte[] src) {
            ensureFree(src.length);
            System.arraycopy(src, 0, out, pos, src.length);
            pos += src.length;
        }

        void flushRemainingBits() {
            ensureFree(16);
            while (bitCount >= 8) {
                bitCount -= 8;
                int b = (int) (bitBuf >>> bitCount) & 0xFF;
                out[pos++] = (byte) b;
                if (b == 0xFF) {
                    out[pos++] = 0x00;
                }
            }
            if (bitCount > 0) {
                int pad = 8 - bitCount;
                int b = (((int) bitBuf << pad) | ((1 << pad) - 1)) & 0xFF;
                out[pos++] = (byte) b;
                if (b == 0xFF) {
                    out[pos++] = 0x00;
                }
                bitCount = 0;
            }
        }
    }

    private static final class JpegScratch {
        static final int MAX_SLICES = 8;
        final JpegSlice mainSlice = new JpegSlice(65536);
        final JpegSlice[] slices = new JpegSlice[MAX_SLICES];

        JpegSlice slice(int index) {
            JpegSlice sl = slices[index];
            if (sl == null) {
                sl = new JpegSlice(16384);
                slices[index] = sl;
            }
            return sl;
        }
    }

    private static final class FastJpegEncoder {

        // Natural-order index of each zigzag position 0..63.
        private static final int[] UNZIGZAG = {
                 0,  1,  8, 16,  9,  2,  3, 10,
                17, 24, 32, 25, 18, 11,  4,  5,
                12, 19, 26, 33, 40, 48, 41, 34,
                27, 20, 13,  6,  7, 14, 21, 28,
                35, 42, 49, 56, 57, 50, 43, 36,
                29, 22, 15, 23, 30, 37, 44, 51,
                58, 59, 52, 45, 38, 31, 39, 46,
                53, 60, 61, 54, 47, 55, 62, 63
        };

        // ITU-T T.81 Table K.1 (Luminance) and Table K.2 (Chrominance) in natural 8x8 order.
        private static final int[] STD_LUMA_QUANT = {
                16, 11, 10, 16,  24,  40,  51,  61,
                12, 12, 14, 19,  26,  58,  60,  55,
                14, 13, 16, 24,  40,  57,  69,  56,
                14, 17, 22, 29,  51,  87,  80,  62,
                18, 22, 37, 56,  68, 109, 103,  77,
                24, 35, 55, 64,  81, 104, 113,  92,
                49, 64, 78, 87, 103, 121, 120, 101,
                72, 92, 95, 98, 112, 100, 103,  99
        };

        private static final int[] STD_CHROMA_QUANT = {
                17, 18, 24, 47, 99, 99, 99, 99,
                18, 21, 26, 66, 99, 99, 99, 99,
                24, 26, 56, 99, 99, 99, 99, 99,
                47, 66, 99, 99, 99, 99, 99, 99,
                99, 99, 99, 99, 99, 99, 99, 99,
                99, 99, 99, 99, 99, 99, 99, 99,
                99, 99, 99, 99, 99, 99, 99, 99,
                99, 99, 99, 99, 99, 99, 99, 99
        };

        private static final float[] AAN_SCALE = {
                1.000000000f, 1.387039845f, 1.306562965f, 1.175875602f,
                1.000000000f, 0.785694958f, 0.541196100f, 0.275899379f
        };

        // Precomputed BT.601 luminance LUTs (BY_LUT includes -128.0f DCT level shift).
        private static final float[] RY_LUT = new float[256];
        private static final float[] GY_LUT = new float[256];
        private static final float[] BY_LUT = new float[256];

        // ITU-T T.81 Annex K Huffman specifications.
        private static final int[] DC_LUMA_BITS = {0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0};
        private static final int[] DC_LUMA_VALS = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11};

        private static final int[] DC_CHROMA_BITS = {0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0};
        private static final int[] DC_CHROMA_VALS = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11};

        private static final int[] AC_LUMA_BITS = {0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 125};
        private static final int[] AC_LUMA_VALS = {
                0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12,
                0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07,
                0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xA1, 0x08,
                0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1, 0xF0,
                0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0A, 0x16,
                0x17, 0x18, 0x19, 0x1A, 0x25, 0x26, 0x27, 0x28,
                0x29, 0x2A, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39,
                0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49,
                0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59,
                0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69,
                0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79,
                0x7A, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
                0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98,
                0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7,
                0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6,
                0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5,
                0xC6, 0xC7, 0xC8, 0xC9, 0xCA, 0xD2, 0xD3, 0xD4,
                0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE1, 0xE2,
                0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA,
                0xF1, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8,
                0xF9, 0xFA
        };

        private static final int[] AC_CHROMA_BITS = {0, 2, 1, 2, 4, 4, 3, 4, 7, 5, 4, 4, 0, 1, 2, 119};
        private static final int[] AC_CHROMA_VALS = {
                0x00, 0x01, 0x02, 0x03, 0x11, 0x04, 0x05, 0x21,
                0x31, 0x06, 0x12, 0x41, 0x51, 0x07, 0x61, 0x71,
                0x13, 0x22, 0x32, 0x81, 0x08, 0x14, 0x42, 0x91,
                0xA1, 0xB1, 0xC1, 0x09, 0x23, 0x33, 0x52, 0xF0,
                0x15, 0x62, 0x72, 0xD1, 0x0A, 0x16, 0x24, 0x34,
                0xE1, 0x25, 0xF1, 0x17, 0x18, 0x19, 0x1A, 0x26,
                0x27, 0x28, 0x29, 0x2A, 0x35, 0x36, 0x37, 0x38,
                0x39, 0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48,
                0x49, 0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58,
                0x59, 0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68,
                0x69, 0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78,
                0x79, 0x7A, 0x82, 0x83, 0x84, 0x85, 0x86, 0x87,
                0x88, 0x89, 0x8A, 0x92, 0x93, 0x94, 0x95, 0x96,
                0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5,
                0xA6, 0xA7, 0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4,
                0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3,
                0xC4, 0xC5, 0xC6, 0xC7, 0xC8, 0xC9, 0xCA, 0xD2,
                0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA,
                0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9,
                0xEA, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8,
                0xF9, 0xFA
        };

        private static final int[] DC_LUMA_CODE = new int[12];
        private static final int[] DC_LUMA_LEN = new int[12];
        private static final int[] DC_CHROMA_CODE = new int[12];
        private static final int[] DC_CHROMA_LEN = new int[12];
        private static final int[] AC_LUMA_CODE = new int[256];
        private static final int[] AC_LUMA_LEN = new int[256];
        private static final int[] AC_CHROMA_CODE = new int[256];
        private static final int[] AC_CHROMA_LEN = new int[256];

        // Pre-encoded static JFIF headers (SOI + APP0) and (DHT + SOS).
        private static final byte[] HEADER_SOI_APP0 = {
                (byte) 0xFF, (byte) 0xD8,
                (byte) 0xFF, (byte) 0xE0, 0x00, 0x10,
                'J', 'F', 'I', 'F', 0x00,
                0x01, 0x01, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00
        };
        private static final byte[] HEADER_DHT_SOS;

        private static final QuantTables[] QUANT_CACHE = new QuantTables[101];

        static {
            for (int i = 0; i < 256; i++) {
                RY_LUT[i] = 0.29900f * i;
                GY_LUT[i] = 0.58700f * i;
                BY_LUT[i] = 0.11400f * i - 128.0f;
            }
            buildHuffmanTable(DC_LUMA_BITS, DC_LUMA_VALS, DC_LUMA_CODE, DC_LUMA_LEN);
            buildHuffmanTable(DC_CHROMA_BITS, DC_CHROMA_VALS, DC_CHROMA_CODE, DC_CHROMA_LEN);
            buildHuffmanTable(AC_LUMA_BITS, AC_LUMA_VALS, AC_LUMA_CODE, AC_LUMA_LEN);
            buildHuffmanTable(AC_CHROMA_BITS, AC_CHROMA_VALS, AC_CHROMA_CODE, AC_CHROMA_LEN);
            HEADER_DHT_SOS = buildDhtSosHeader();
        }

        private static final class QuantTables {
            final byte[] dqtSegment;
            final float[] invY;
            final float[] invC;

            QuantTables(byte[] dqtSegment, float[] invY, float[] invC) {
                this.dqtSegment = dqtSegment;
                this.invY = invY;
                this.invC = invC;
            }
        }

        private static QuantTables quantTablesFor(float quality) {
            int qPct = clampInt((int) (quality * 100.0f + 0.5f), 1, 100);
            QuantTables cached = QUANT_CACHE[qPct];
            if (cached != null) {
                return cached;
            }
            int scale = qPct < 50 ? (5000 / qPct) : (200 - qPct * 2);
            byte[] dqt = new byte[134];
            dqt[0] = (byte) 0xFF;
            dqt[1] = (byte) 0xDB;
            dqt[2] = 0x00;
            dqt[3] = (byte) 132;
            dqt[4] = 0x00;
            dqt[69] = 0x01;

            float[] invY = new float[64];
            float[] invC = new float[64];
            for (int k = 0; k < 64; k++) {
                int nat = UNZIGZAG[k];
                int r = nat >> 3;
                int c = nat & 7;
                float aan = 8.0f * AAN_SCALE[r] * AAN_SCALE[c];

                int qy = clampInt((STD_LUMA_QUANT[nat] * scale + 50) / 100, 1, 255);
                int qc = clampInt((STD_CHROMA_QUANT[nat] * scale + 50) / 100, 1, 255);
                dqt[5 + k] = (byte) qy;
                dqt[70 + k] = (byte) qc;
                invY[k] = 1.0f / (aan * qy);
                invC[k] = 1.0f / (aan * qc);
            }
            QuantTables qt = new QuantTables(dqt, invY, invC);
            QUANT_CACHE[qPct] = qt;
            return qt;
        }

        private static void buildHuffmanTable(int[] bits, int[] vals, int[] outCode, int[] outLen) {
            int code = 0;
            int idx = 0;
            for (int len = 1; len <= 16; len++) {
                int count = bits[len - 1];
                for (int i = 0; i < count; i++) {
                    int sym = vals[idx++];
                    outCode[sym] = code;
                    outLen[sym] = len;
                    code++;
                }
                code <<= 1;
            }
        }

        private static byte[] buildDhtSosHeader() {
            int dhtPayload = (1 + 16 + DC_LUMA_VALS.length)
                    + (1 + 16 + DC_CHROMA_VALS.length)
                    + (1 + 16 + AC_LUMA_VALS.length)
                    + (1 + 16 + AC_CHROMA_VALS.length);
            int dhtLen = 2 + dhtPayload;
            byte[] buf = new byte[2 + dhtLen + 14];
            int p = 0;
            buf[p++] = (byte) 0xFF;
            buf[p++] = (byte) 0xC4;
            buf[p++] = (byte) (dhtLen >>> 8);
            buf[p++] = (byte) (dhtLen & 0xFF);
            p = writeDhtTable(buf, p, 0x00, DC_LUMA_BITS, DC_LUMA_VALS);
            p = writeDhtTable(buf, p, 0x01, DC_CHROMA_BITS, DC_CHROMA_VALS);
            p = writeDhtTable(buf, p, 0x10, AC_LUMA_BITS, AC_LUMA_VALS);
            p = writeDhtTable(buf, p, 0x11, AC_CHROMA_BITS, AC_CHROMA_VALS);

            buf[p++] = (byte) 0xFF;
            buf[p++] = (byte) 0xDA;
            buf[p++] = 0x00;
            buf[p++] = 0x0C;
            buf[p++] = 0x03;
            buf[p++] = 0x01; buf[p++] = 0x00;
            buf[p++] = 0x02; buf[p++] = 0x11;
            buf[p++] = 0x03; buf[p++] = 0x11;
            buf[p++] = 0x00;
            buf[p++] = 0x3F;
            buf[p] = 0x00;
            return buf;
        }

        private static int writeDhtTable(byte[] buf, int p, int tableClassId, int[] bits, int[] vals) {
            buf[p++] = (byte) tableClassId;
            for (int b : bits) {
                buf[p++] = (byte) b;
            }
            for (int v : vals) {
                buf[p++] = (byte) v;
            }
            return p;
        }

        private static final class JpegSliceCompleter extends CountedCompleter<Void> {
            private final int lo, hi, rowsPerSlice, mcuRows, sliceCount;
            private final int[] rgbPixels;
            private final int width, height;
            private final QuantTables qt;
            private final JpegScratch scratch;

            JpegSliceCompleter(
                    CountedCompleter<?> parent,
                    int lo, int hi, int rowsPerSlice, int mcuRows, int sliceCount,
                    int[] rgbPixels, int width, int height, QuantTables qt, JpegScratch scratch
            ) {
                super(parent);
                this.lo = lo;
                this.hi = hi;
                this.rowsPerSlice = rowsPerSlice;
                this.mcuRows = mcuRows;
                this.sliceCount = sliceCount;
                this.rgbPixels = rgbPixels;
                this.width = width;
                this.height = height;
                this.qt = qt;
                this.scratch = scratch;
            }

            @Override
            public void compute() {
                int l = lo;
                int h = hi;
                while (h - l > 1) {
                    int mid = (l + h) >>> 1;
                    addToPendingCount(1);
                    new JpegSliceCompleter(
                            this, mid, h, rowsPerSlice, mcuRows, sliceCount,
                            rgbPixels, width, height, qt, scratch).fork();
                    h = mid;
                }
                int startRow = l * rowsPerSlice;
                int endRow = Math.min(mcuRows, startRow + rowsPerSlice);
                boolean emitRst = l < (sliceCount - 1);
                encodeMcuRows(rgbPixels, width, height, startRow, endRow, qt,
                        scratch.slice(l), emitRst, l & 7);
                tryComplete();
            }
        }

        static byte[] encode(int[] rgbPixels, int width, int height, float quality, JpegScratch scratch) {
            QuantTables qt = quantTablesFor(quality);
            int mcuCols = (width + 15) >> 4;
            int mcuRows = (height + 15) >> 4;
            int commonPar = ForkJoinPool.getCommonPoolParallelism();

            // Parallel ITU-T T.81 DRI + RST0..RST7 slice encoding for standard/HD frames.
            if (commonPar > 1 && mcuRows >= 8) {
                int targetSlices = Math.min(JpegScratch.MAX_SLICES, Math.min(mcuRows >> 1, commonPar + 1));
                int rowsPerSlice = (mcuRows + targetSlices - 1) / targetSlices;
                int sliceCount = (mcuRows + rowsPerSlice - 1) / rowsPerSlice;
                int restartInterval = rowsPerSlice * mcuCols;
                if (sliceCount >= 2 && restartInterval <= 65535) {
                    // Pre-initialize slice containers on caller thread so workers never race on slices[].
                    for (int i = 0; i < sliceCount; i++) {
                        scratch.slice(i);
                    }
                    new JpegSliceCompleter(null, 0, sliceCount, rowsPerSlice, mcuRows, sliceCount,
                            rgbPixels, width, height, qt, scratch).invoke();

                    int entropyBytes = 0;
                    for (int i = 0; i < sliceCount; i++) {
                        entropyBytes += scratch.slices[i].pos;
                    }
                    // Header = SOI_APP0(20) + DQT(134) + SOF0(19) + DRI(6) + DHT_SOS + entropy + EOI(2).
                    int totalLen = HEADER_SOI_APP0.length + qt.dqtSegment.length + 19 + 6
                            + HEADER_DHT_SOS.length + entropyBytes + 2;
                    byte[] out = new byte[totalLen];
                    int p = writeHeaders(out, width, height, qt, restartInterval);
                    for (int i = 0; i < sliceCount; i++) {
                        JpegSlice sl = scratch.slices[i];
                        System.arraycopy(sl.out, 0, out, p, sl.pos);
                        p += sl.pos;
                    }
                    out[p++] = (byte) 0xFF;
                    out[p] = (byte) 0xD9;
                    return out;
                }
            }

            // Single-slice fast path (no DRI overhead for tiny frames).
            JpegSlice main = scratch.mainSlice;
            encodeMcuRows(rgbPixels, width, height, 0, mcuRows, qt, main, false, 0);
            int totalLen = HEADER_SOI_APP0.length + qt.dqtSegment.length + 19
                    + HEADER_DHT_SOS.length + main.pos + 2;
            byte[] out = new byte[totalLen];
            int p = writeHeaders(out, width, height, qt, 0);
            System.arraycopy(main.out, 0, out, p, main.pos);
            p += main.pos;
            out[p++] = (byte) 0xFF;
            out[p] = (byte) 0xD9;
            return out;
        }

        private static int writeHeaders(byte[] out, int width, int height, QuantTables qt, int restartInterval) {
            int p = 0;
            System.arraycopy(HEADER_SOI_APP0, 0, out, p, HEADER_SOI_APP0.length);
            p += HEADER_SOI_APP0.length;
            System.arraycopy(qt.dqtSegment, 0, out, p, qt.dqtSegment.length);
            p += qt.dqtSegment.length;

            // SOF0 (Baseline DCT, 8-bit, 3 components, Y 2x2 / Cb 1x1 / Cr 1x1 -> 4:2:0)
            out[p++] = (byte) 0xFF;
            out[p++] = (byte) 0xC0;
            out[p++] = 0x00;
            out[p++] = 0x11;
            out[p++] = 0x08;
            out[p++] = (byte) ((height >>> 8) & 0xFF);
            out[p++] = (byte) (height & 0xFF);
            out[p++] = (byte) ((width >>> 8) & 0xFF);
            out[p++] = (byte) (width & 0xFF);
            out[p++] = 0x03;
            out[p++] = 0x01; out[p++] = 0x22; out[p++] = 0x00;
            out[p++] = 0x02; out[p++] = 0x11; out[p++] = 0x01;
            out[p++] = 0x03; out[p++] = 0x11; out[p++] = 0x01;

            if (restartInterval > 0) {
                out[p++] = (byte) 0xFF;
                out[p++] = (byte) 0xDD;
                out[p++] = 0x00;
                out[p++] = 0x04;
                out[p++] = (byte) ((restartInterval >>> 8) & 0xFF);
                out[p++] = (byte) (restartInterval & 0xFF);
            }

            System.arraycopy(HEADER_DHT_SOS, 0, out, p, HEADER_DHT_SOS.length);
            return p + HEADER_DHT_SOS.length;
        }

        private static void encodeMcuRows(
                int[] rgbPixels, int width, int height,
                int startMcuRow, int endMcuRow,
                QuantTables qt, JpegSlice s,
                boolean emitRst, int rstIndex
        ) {
            s.reset();
            float[] y0 = s.y0;
            float[] y1 = s.y1;
            float[] y2 = s.y2;
            float[] y3 = s.y3;
            float[] cb = s.cb;
            float[] cr = s.cr;
            float[] invY = qt.invY;
            float[] invC = qt.invC;

            int dcY = 0;
            int dcCb = 0;
            int dcCr = 0;

            for (int mcuRow = startMcuRow; mcuRow < endMcuRow; mcuRow++) {
                int by = mcuRow << 4;
                boolean fullY = (by + 16) <= height;
                for (int bx = 0; bx < width; bx += 16) {
                    if (fullY && (bx + 16) <= width) {
                        extractMcu420Fast(rgbPixels, width, bx, by, y0, y1, y2, y3, cb, cr);
                    } else {
                        extractMcu420Edge(rgbPixels, width, height, bx, by, y0, y1, y2, y3, cb, cr);
                    }
                    // Pre-reserve worst-case MCU bytes (6 blocks * ~280B max stuffed) once per MCU.
                    s.ensureFree(2048);
                    dcY = encodeBlock(y0, invY, dcY, DC_LUMA_CODE, DC_LUMA_LEN, AC_LUMA_CODE, AC_LUMA_LEN, s);
                    dcY = encodeBlock(y1, invY, dcY, DC_LUMA_CODE, DC_LUMA_LEN, AC_LUMA_CODE, AC_LUMA_LEN, s);
                    dcY = encodeBlock(y2, invY, dcY, DC_LUMA_CODE, DC_LUMA_LEN, AC_LUMA_CODE, AC_LUMA_LEN, s);
                    dcY = encodeBlock(y3, invY, dcY, DC_LUMA_CODE, DC_LUMA_LEN, AC_LUMA_CODE, AC_LUMA_LEN, s);
                    dcCb = encodeBlock(cb, invC, dcCb, DC_CHROMA_CODE, DC_CHROMA_LEN, AC_CHROMA_CODE, AC_CHROMA_LEN, s);
                    dcCr = encodeBlock(cr, invC, dcCr, DC_CHROMA_CODE, DC_CHROMA_LEN, AC_CHROMA_CODE, AC_CHROMA_LEN, s);
                }
            }

            s.flushRemainingBits();
            if (emitRst) {
                s.ensureFree(2);
                s.out[s.pos++] = (byte) 0xFF;
                s.out[s.pos++] = (byte) (0xD0 + rstIndex);
            }
        }

        private static void extractMcu420Fast(
                int[] rgb, int width, int bx, int by,
                float[] y0, float[] y1, float[] y2, float[] y3,
                float[] cb, float[] cr
        ) {
            final float[] ry = RY_LUT;
            final float[] gy = GY_LUT;
            final float[] byLut = BY_LUT;
            extractQuadrant(rgb, width, bx, by, y0, cb, cr, 0, ry, gy, byLut);
            extractQuadrant(rgb, width, bx + 8, by, y1, cb, cr, 4, ry, gy, byLut);
            extractQuadrant(rgb, width, bx, by + 8, y2, cb, cr, 32, ry, gy, byLut);
            extractQuadrant(rgb, width, bx + 8, by + 8, y3, cb, cr, 36, ry, gy, byLut);
        }

        private static void extractQuadrant(
                int[] rgb, int width, int qx, int qy,
                float[] yBlk, float[] cb, float[] cr, int cBase,
                float[] ry, float[] gy, float[] byLut
        ) {
            for (int cy = 0; cy < 4; cy++) {
                int src0 = (qy + (cy << 1)) * width + qx;
                int src1 = src0 + width;
                int yRow0 = cy << 4;
                int yRow1 = yRow0 + 8;
                int cRow = cBase + (cy << 3);

                for (int cx = 0; cx < 4; cx++) {
                    int sx = cx << 1;
                    int p00 = rgb[src0 + sx];
                    int p01 = rgb[src0 + sx + 1];
                    int p10 = rgb[src1 + sx];
                    int p11 = rgb[src1 + sx + 1];

                    int r00 = (p00 >> 16) & 0xFF, g00 = (p00 >> 8) & 0xFF, b00 = p00 & 0xFF;
                    int r01 = (p01 >> 16) & 0xFF, g01 = (p01 >> 8) & 0xFF, b01 = p01 & 0xFF;
                    int r10 = (p10 >> 16) & 0xFF, g10 = (p10 >> 8) & 0xFF, b10 = p10 & 0xFF;
                    int r11 = (p11 >> 16) & 0xFF, g11 = (p11 >> 8) & 0xFF, b11 = p11 & 0xFF;

                    yBlk[yRow0 + sx] = ry[r00] + gy[g00] + byLut[b00];
                    yBlk[yRow0 + sx + 1] = ry[r01] + gy[g01] + byLut[b01];
                    yBlk[yRow1 + sx] = ry[r10] + gy[g10] + byLut[b10];
                    yBlk[yRow1 + sx + 1] = ry[r11] + gy[g11] + byLut[b11];

                    int sumR = r00 + r01 + r10 + r11;
                    int sumG = g00 + g01 + g10 + g11;
                    int sumB = b00 + b01 + b10 + b11;
                    cb[cRow + cx] = -0.042184f * sumR - 0.082816f * sumG + 0.125000f * sumB;
                    cr[cRow + cx] = 0.125000f * sumR - 0.104672f * sumG - 0.020328f * sumB;
                }
            }
        }

        private static void extractMcu420Edge(
                int[] rgb, int width, int height, int bx, int by,
                float[] y0, float[] y1, float[] y2, float[] y3,
                float[] cb, float[] cr
        ) {
            final float[] ry = RY_LUT;
            final float[] gy = GY_LUT;
            final float[] byLut = BY_LUT;
            int maxX = width - 1;
            int maxY = height - 1;
            for (int cy = 0; cy < 8; cy++) {
                float[] yLeft = cy < 4 ? y0 : y2;
                float[] yRight = cy < 4 ? y1 : y3;
                int localRow0 = (cy & 3) << 4;
                int localRow1 = localRow0 + 8;
                int py0 = Math.min(by + (cy << 1), maxY) * width;
                int py1 = Math.min(by + (cy << 1) + 1, maxY) * width;
                int cRow = cy << 3;

                for (int cx = 0; cx < 8; cx++) {
                    int px0 = Math.min(bx + (cx << 1), maxX);
                    int px1 = Math.min(bx + (cx << 1) + 1, maxX);
                    int p00 = rgb[py0 + px0];
                    int p01 = rgb[py0 + px1];
                    int p10 = rgb[py1 + px0];
                    int p11 = rgb[py1 + px1];

                    int r00 = (p00 >> 16) & 0xFF, g00 = (p00 >> 8) & 0xFF, b00 = p00 & 0xFF;
                    int r01 = (p01 >> 16) & 0xFF, g01 = (p01 >> 8) & 0xFF, b01 = p01 & 0xFF;
                    int r10 = (p10 >> 16) & 0xFF, g10 = (p10 >> 8) & 0xFF, b10 = p10 & 0xFF;
                    int r11 = (p11 >> 16) & 0xFF, g11 = (p11 >> 8) & 0xFF, b11 = p11 & 0xFF;

                    float[] yBlk = cx < 4 ? yLeft : yRight;
                    int lx = (cx & 3) << 1;
                    yBlk[localRow0 + lx] = ry[r00] + gy[g00] + byLut[b00];
                    yBlk[localRow0 + lx + 1] = ry[r01] + gy[g01] + byLut[b01];
                    yBlk[localRow1 + lx] = ry[r10] + gy[g10] + byLut[b10];
                    yBlk[localRow1 + lx + 1] = ry[r11] + gy[g11] + byLut[b11];

                    int sumR = r00 + r01 + r10 + r11;
                    int sumG = g00 + g01 + g10 + g11;
                    int sumB = b00 + b01 + b10 + b11;
                    cb[cRow + cx] = -0.042184f * sumR - 0.082816f * sumG + 0.125000f * sumB;
                    cr[cRow + cx] = 0.125000f * sumR - 0.104672f * sumG - 0.020328f * sumB;
                }
            }
        }

        /**
         * In-place AAN (Arai-Agui-Nakajima) fast 2D 8x8 forward DCT + branchless zigzag
         * quantization + register-local 64-bit Huffman entropy packing.
         */
        private static int encodeBlock(
                float[] d,
                float[] invQuantZz,
                int prevDc,
                int[] dcCode, int[] dcLen,
                int[] acCode, int[] acLen,
                JpegSlice s
        ) {
            // Pass 1: 8 horizontal 1D AAN DCTs.
            for (int off = 0; off < 64; off += 8) {
                float d0 = d[off], d1 = d[off + 1], d2 = d[off + 2], d3 = d[off + 3];
                float d4 = d[off + 4], d5 = d[off + 5], d6 = d[off + 6], d7 = d[off + 7];

                float tmp0 = d0 + d7; float tmp7 = d0 - d7;
                float tmp1 = d1 + d6; float tmp6 = d1 - d6;
                float tmp2 = d2 + d5; float tmp5 = d2 - d5;
                float tmp3 = d3 + d4; float tmp4 = d3 - d4;

                float tmp10 = tmp0 + tmp3;
                float tmp13 = tmp0 - tmp3;
                float tmp11 = tmp1 + tmp2;
                float tmp12 = tmp1 - tmp2;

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

            // Pass 2: 8 vertical 1D AAN DCTs.
            for (int c = 0; c < 8; c++) {
                float d0 = d[c], d1 = d[c + 8], d2 = d[c + 16], d3 = d[c + 24];
                float d4 = d[c + 32], d5 = d[c + 40], d6 = d[c + 48], d7 = d[c + 56];

                float tmp0 = d0 + d7; float tmp7 = d0 - d7;
                float tmp1 = d1 + d6; float tmp6 = d1 - d6;
                float tmp2 = d2 + d5; float tmp5 = d2 - d5;
                float tmp3 = d3 + d4; float tmp4 = d3 - d4;

                float tmp10 = tmp0 + tmp3;
                float tmp13 = tmp0 - tmp3;
                float tmp11 = tmp1 + tmp2;
                float tmp12 = tmp1 - tmp2;

                d[c] = tmp10 + tmp11;
                d[c + 32] = tmp10 - tmp11;

                float z1 = (tmp12 + tmp13) * 0.707106781f;
                d[c + 16] = tmp13 + z1;
                d[c + 48] = tmp13 - z1;

                tmp10 = tmp4 + tmp5;
                tmp11 = tmp5 + tmp6;
                tmp12 = tmp6 + tmp7;

                float z5 = (tmp10 - tmp12) * 0.382683433f;
                float z2 = 0.541196100f * tmp10 + z5;
                float z4 = 1.306562965f * tmp12 + z5;
                float z3 = tmp11 * 0.707106781f;

                float z11 = tmp7 + z3;
                float z13 = tmp7 - z3;

                d[c + 40] = z13 + z2;
                d[c + 24] = z13 - z2;
                d[c + 8] = z11 + z4;
                d[c + 56] = z11 - z4;
            }

            // Register-local bit writer (capacity pre-ensured for the entire MCU).
            long bitBuf = s.bitBuf;
            int bitCount = s.bitCount;
            byte[] out = s.out;
            int pos = s.pos;

            int dc = (int) (d[0] * invQuantZz[0] + 2048.5f) - 2048;
            if (dc > 1023) dc = 1023;
            else if (dc < -1023) dc = -1023;

            int diff = dc - prevDc;
            if (diff == 0) {
                int len = dcLen[0];
                bitBuf = (bitBuf << len) | dcCode[0];
                bitCount += len;
            } else {
                int absDiff = diff < 0 ? -diff : diff;
                int cat = 32 - Integer.numberOfLeadingZeros(absDiff);
                int valBits = diff < 0 ? (diff - 1) : diff;
                int len = dcLen[cat] + cat;
                long bits = ((long) dcCode[cat] << cat) | (valBits & ((1L << cat) - 1L));
                bitBuf = (bitBuf << len) | bits;
                bitCount += len;
            }
            if (bitCount >= 32) {
                int shift = bitCount - 32;
                int word = (int) (bitBuf >>> shift);
                bitCount = shift;
                pos = flushWord(out, pos, word);
            }

            final int[] unzz = UNZIGZAG;
            int zeroRun = 0;
            for (int k = 1; k < 64; k++) {
                int ac = (int) (d[unzz[k]] * invQuantZz[k] + 2048.5f) - 2048;
                if (ac == 0) {
                    zeroRun++;
                } else {
                    if (ac > 1023) ac = 1023;
                    else if (ac < -1023) ac = -1023;
                    while (zeroRun >= 16) {
                        int zLen = acLen[0xF0];
                        bitBuf = (bitBuf << zLen) | acCode[0xF0];
                        bitCount += zLen;
                        if (bitCount >= 32) {
                            int shift = bitCount - 32;
                            int word = (int) (bitBuf >>> shift);
                            bitCount = shift;
                            pos = flushWord(out, pos, word);
                        }
                        zeroRun -= 16;
                    }
                    int absAc = ac < 0 ? -ac : ac;
                    int cat = 32 - Integer.numberOfLeadingZeros(absAc);
                    int sym = (zeroRun << 4) | cat;
                    int valBits = ac < 0 ? (ac - 1) : ac;
                    int len = acLen[sym] + cat;
                    long bits = ((long) acCode[sym] << cat) | (valBits & ((1L << cat) - 1L));
                    bitBuf = (bitBuf << len) | bits;
                    bitCount += len;
                    if (bitCount >= 32) {
                        int shift = bitCount - 32;
                        int word = (int) (bitBuf >>> shift);
                        bitCount = shift;
                        pos = flushWord(out, pos, word);
                    }
                    zeroRun = 0;
                }
            }
            if (zeroRun > 0) {
                int eobLen = acLen[0x00];
                bitBuf = (bitBuf << eobLen) | acCode[0x00];
                bitCount += eobLen;
                if (bitCount >= 32) {
                    int shift = bitCount - 32;
                    int word = (int) (bitBuf >>> shift);
                    bitCount = shift;
                    pos = flushWord(out, pos, word);
                }
            }

            s.bitBuf = bitBuf;
            s.bitCount = bitCount;
            s.pos = pos;
            return dc;
        }

        private static int flushWord(byte[] out, int pos, int word) {
            int inv = ~word;
            if (((inv - 0x01010101) & ~inv & 0x80808080) == 0) {
                out[pos] = (byte) (word >>> 24);
                out[pos + 1] = (byte) (word >>> 16);
                out[pos + 2] = (byte) (word >>> 8);
                out[pos + 3] = (byte) word;
                return pos + 4;
            }
            int b0 = (word >>> 24) & 0xFF;
            out[pos++] = (byte) b0;
            if (b0 == 0xFF) out[pos++] = 0x00;
            int b1 = (word >>> 16) & 0xFF;
            out[pos++] = (byte) b1;
            if (b1 == 0xFF) out[pos++] = 0x00;
            int b2 = (word >>> 8) & 0xFF;
            out[pos++] = (byte) b2;
            if (b2 == 0xFF) out[pos++] = 0x00;
            int b3 = word & 0xFF;
            out[pos++] = (byte) b3;
            if (b3 == 0xFF) out[pos++] = 0x00;
            return pos;
        }
    }

    // =========================================================================
    // 9. Pure-Java Headless PNG Encoder (24-bit RGB, Reusable Deflater + CRC32)
    // =========================================================================

    private static final class PngScratch {
        final Deflater deflater = new Deflater(Deflater.BEST_SPEED);
        final CRC32 crc = new CRC32();
        byte[] raw = new byte[0];
        byte[] compressed = new byte[65536];
        final byte[] ihdr = new byte[13];

        void ensureRaw(int len) {
            if (raw.length < len) {
                raw = new byte[len];
            }
        }
    }

    private static final class FastPngEncoder {
        private static final byte[] PNG_SIG = {
                (byte) 0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A
        };
        private static final byte[] CHUNK_IHDR = {'I', 'H', 'D', 'R'};
        private static final byte[] CHUNK_IDAT = {'I', 'D', 'A', 'T'};
        private static final byte[] IEND_CHUNK = {
                0x00, 0x00, 0x00, 0x00,
                'I', 'E', 'N', 'D',
                (byte) 0xAE, 0x42, 0x60, (byte) 0x82
        };

        static byte[] encode(int[] rgbPixels, int width, int height, PngScratch s) {
            int rowStride = 1 + width * 3;
            int rawLen = rowStride * height;
            s.ensureRaw(rawLen);
            byte[] raw = s.raw;

            // Pack 24-bit RGB scanlines with PNG filter type 0 (None).
            for (int y = 0; y < height; y++) {
                int dst = y * rowStride;
                raw[dst++] = 0;
                int srcRow = y * width;
                for (int x = 0; x < width; x++) {
                    int px = rgbPixels[srcRow + x];
                    raw[dst++] = (byte) ((px >> 16) & 0xFF);
                    raw[dst++] = (byte) ((px >> 8) & 0xFF);
                    raw[dst++] = (byte) (px & 0xFF);
                }
            }

            Deflater def = s.deflater;
            def.reset();
            def.setInput(raw, 0, rawLen);
            def.finish();

            byte[] comp = s.compressed;
            int compLen = 0;
            while (!def.finished()) {
                if (compLen == comp.length) {
                    comp = Arrays.copyOf(comp, comp.length << 1);
                    s.compressed = comp;
                }
                int written = def.deflate(comp, compLen, comp.length - compLen);
                if (written == 0 && def.needsInput()) {
                    break;
                }
                compLen += written;
            }

            // Total PNG size = 8 (sig) + 25 (IHDR) + (12 + compLen) (IDAT) + 12 (IEND).
            byte[] out = new byte[8 + 25 + 12 + compLen + 12];
            int p = 0;
            System.arraycopy(PNG_SIG, 0, out, p, 8);
            p += 8;

            byte[] ihdr = s.ihdr;
            writeIntBE(ihdr, 0, width);
            writeIntBE(ihdr, 4, height);
            ihdr[8] = 8; // bit depth
            ihdr[9] = 2; // color type: Truecolor RGB
            ihdr[10] = 0;
            ihdr[11] = 0;
            ihdr[12] = 0;
            p = writeChunk(out, p, CHUNK_IHDR, ihdr, 0, 13, s.crc);
            p = writeChunk(out, p, CHUNK_IDAT, comp, 0, compLen, s.crc);
            System.arraycopy(IEND_CHUNK, 0, out, p, IEND_CHUNK.length);
            return out;
        }

        private static int writeChunk(byte[] out, int p, byte[] type, byte[] data, int off, int len, CRC32 crc) {
            writeIntBE(out, p, len);
            p += 4;
            System.arraycopy(type, 0, out, p, 4);
            p += 4;
            if (len > 0) {
                System.arraycopy(data, off, out, p, len);
                p += len;
            }
            crc.reset();
            crc.update(type, 0, 4);
            if (len > 0) {
                crc.update(data, off, len);
            }
            writeIntBE(out, p, (int) crc.getValue());
            return p + 4;
        }

        private static void writeIntBE(byte[] buf, int off, int v) {
            buf[off] = (byte) (v >>> 24);
            buf[off + 1] = (byte) (v >>> 16);
            buf[off + 2] = (byte) (v >>> 8);
            buf[off + 3] = (byte) v;
        }
    }

    // =========================================================================
    // 10. Low-Level Math, Color & String Helpers
    // =========================================================================

    private static final float RAD_TO_LUT_F = (float) RAD_TO_LUT;

    private static float fastSin(double rad) {
        return SIN_LUT[floorInt(rad * RAD_TO_LUT) & SIN_LUT_MASK];
    }

    private static float fastCos(double rad) {
        return SIN_LUT[(floorInt(rad * RAD_TO_LUT) + COS_LUT_OFFSET) & SIN_LUT_MASK];
    }

    private static float fastSinF(float rad) {
        return SIN_LUT[floorIntF(rad * RAD_TO_LUT_F) & SIN_LUT_MASK];
    }

    private static float fastCosF(float rad) {
        return SIN_LUT[(floorIntF(rad * RAD_TO_LUT_F) + COS_LUT_OFFSET) & SIN_LUT_MASK];
    }

    private static int floorIntF(float v) {
        int i = (int) v;
        return v < i ? i - 1 : i;
    }

    private static String normalizeAsciiLowerTrim(String s) {
        if (s == null || s.isEmpty()) {
            return "";
        }
        int len = s.length();
        int start = 0;
        while (start < len && s.charAt(start) <= ' ') {
            start++;
        }
        int end = len;
        while (end > start && s.charAt(end - 1) <= ' ') {
            end--;
        }
        boolean needsLower = false;
        for (int i = start; i < end; i++) {
            char c = s.charAt(i);
            if (c >= 'A' && c <= 'Z') {
                needsLower = true;
                break;
            }
            if (c > 127) {
                return s.substring(start, end).toLowerCase(Locale.ROOT);
            }
        }
        if (start == 0 && end == len && !needsLower) {
            return s;
        }
        if (!needsLower) {
            return s.substring(start, end);
        }
        return s.substring(start, end).toLowerCase(Locale.ROOT);
    }

    private static int mixIdKey(String blockId, int mapColorRgb, int lightEmission) {
        int h = (blockId != null ? blockId.hashCode() : 0) ^ (mapColorRgb * 0x9e3779b9) ^ (lightEmission * 0x85ebca6b);
        return mixInt(h);
    }

    private static int mixInt(int h) {
        h ^= (h >>> 16);
        h *= 0x7feb352d;
        h ^= (h >>> 15);
        h *= 0x846ca68b;
        return h ^ (h >>> 16);
    }

    private static float faceShadeMultiplier(int faceDir) {
        return (faceDir >= 0 && faceDir < 6) ? FACE_SHADE_LUT[faceDir] : 0.68f;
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

    private static float computeFogFactorFast(double distance, double fogStart, double invFogSpan, int lightEmission) {
        float raw = clamp01((float) ((distance - fogStart) * invFogSpan));
        float smooth = raw * raw * (3.0f - 2.0f * raw);
        return lightEmission >= 10 ? smooth * 0.42f : smooth * 0.85f;
    }

    private static boolean sparsePlantHit(double u, double v, int bx, int by, int bz) {
        int col = (int) (u * 12.0);
        int h = hash3(bx * 13 + col, by, bz * 17 + col);
        double maxBladeH = 0.25 + (h & 0x1F) * (0.48 / 31.0);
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
        int w = t <= 0.0f ? 0 : (t >= 1.0f ? 1024 : (int) (t * 1024.0f + 0.5f));
        int inv = 1024 - w;
        int r = (((a >> 16) & 0xFF) * inv + ((b >> 16) & 0xFF) * w + 512) >> 10;
        int g = (((a >> 8) & 0xFF) * inv + ((b >> 8) & 0xFF) * w + 512) >> 10;
        int bl = ((a & 0xFF) * inv + (b & 0xFF) * w + 512) >> 10;
        return (r << 16) | (g << 8) | bl;
    }

    private static int lerpRgbUnpacked(int ar, int ag, int ab, int br, int bg, int bb, float t) {
        int w = t <= 0.0f ? 0 : (t >= 1.0f ? 1024 : (int) (t * 1024.0f + 0.5f));
        int inv = 1024 - w;
        int r = (ar * inv + br * w + 512) >> 10;
        int g = (ag * inv + bg * w + 512) >> 10;
        int b = (ab * inv + bb * w + 512) >> 10;
        return (r << 16) | (g << 8) | b;
    }

    private static int scaleRgb(int rgb, float factor) {
        if (factor <= 0.0f) {
            return 0;
        }
        int s = (int) (factor * 256.0f + 0.5f);
        int r = (((rgb >> 16) & 0xFF) * s + 128) >> 8;
        int g = (((rgb >> 8) & 0xFF) * s + 128) >> 8;
        int b = ((rgb & 0xFF) * s + 128) >> 8;
        return packRgb(r, g, b);
    }

    private static int packRgb(int r, int g, int b) {
        int cr = r < 0 ? 0 : (r > 255 ? 255 : r);
        int cg = g < 0 ? 0 : (g > 255 ? 255 : g);
        int cb = b < 0 ? 0 : (b > 255 ? 255 : b);
        return (cr << 16) | (cg << 8) | cb;
    }

    private static int floorInt(double v) {
        int i = (int) v;
        return v < i ? i - 1 : i;
    }

    private static double clamp01(double v) {
        return v < 0.0 ? 0.0 : (v > 1.0 ? 1.0 : v);
    }

    private static float clamp01(float v) {
        return v < 0.0f ? 0.0f : (v > 1.0f ? 1.0f : v);
    }

    private static float clampFloat(float v, float min, float max) {
        return v < min ? min : (v > max ? max : v);
    }

    private static int clampInt(int v, int min, int max) {
        return v < min ? min : (v > max ? max : v);
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }
}
