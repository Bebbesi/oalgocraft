package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.Container;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Pure-Java + strictly server-safe semantic visual scene analyzer complementing Azy's POV JPEG
 * with structured, hallucination-proof Italian perception (ZERO {@code net.minecraft.client.*}
 * imports!).
 * <p>
 * Casts a structured {@code 7x5} perspective FOV fan ({@code 78°} horizontal x {@code 50°}
 * vertical) via exact 3D Amanatides-Woo voxel DDA from {@code companion.getEyePosition()} along
 * {@code (yaw, pitch)}, detecting:
 * <ul>
 *   <li>Indoor vs. outdoor environment and whether Azy is looking through a glass window at the
 *       outdoors (sky/trees/foliage beyond glass).</li>
 *   <li>Exact center crosshair target (entity, block with Italian color &amp; distance, or sky).</li>
 *   <li>Clustered visible tree, foliage, and flower colors using {@code state.getMapColor(level, pos).col}
 *       + {@link CompanionWorldQuery#describeBlockColorIt(String, int)}.</li>
 *   <li>Visible machines, workstations, chests, and digital storage terminals (Create, XenoFlux,
 *       AE2, RS2, Mekanism, Furnaces, Chests).</li>
 *   <li>Visible entities with {@code hasLineOfSight == true}, distance, and relative Italian
 *       direction ({@code davanti}, {@code a sinistra}, {@code a destra}).</li>
 * </ul>
 */
public final class CompanionSceneAnalyzer {
    public static final int GRID_COLS = 7;
    public static final int GRID_ROWS = 5;
    public static final float HORIZONTAL_FOV_DEG = 78.0F;
    public static final float VERTICAL_FOV_DEG = 50.0F;
    public static final int DEFAULT_RANGE = 80;
    public static final int MIN_RANGE = 8;
    public static final int MAX_RANGE = 112;

    private static final int MAX_TREE_CLUSTERS = 10;
    private static final int MAX_VISIBLE_MACHINES = 16;
    private static final int MAX_VISIBLE_STORAGE = 16;
    private static final int MAX_VISIBLE_ENTITIES = 16;
    private static final int MAX_GLASS_LAYERS_PER_RAY = 3;
    private static final int MAX_LEAF_DEPTH_PER_RAY = 2;
    private static final int ROOF_CHECK_HEIGHT = 16;
    private static final double ENTITY_RAY_INFLATE = 0.15;

    private static final double TAN_HALF_H_FOV = Math.tan(Math.toRadians(HORIZONTAL_FOV_DEG * 0.5));
    private static final double TAN_HALF_V_FOV = Math.tan(Math.toRadians(VERTICAL_FOV_DEG * 0.5));

    // Precomputed block semantic flags (cached once per Block singleton — zero string allocations in DDA)
    private static final int SEM_GLASS = 1;
    private static final int SEM_FOLIAGE_ID = 1 << 1;
    private static final int SEM_MODDED_LOG = 1 << 2;
    private static final int SEM_TERMINAL = 1 << 3;
    private static final int SEM_STORAGE_ID = 1 << 4;
    private static final int SEM_MACHINE = 1 << 5;
    private static final int SEM_WORKSTATION = 1 << 6;

    private static final int[] OVERHEAD_OFFSETS_XZ = {2, 0, -2, 0, 0, 2, 0, -2};
    private static final int MAX_TICK_CACHE_ENTRIES = 32;

    private static final ConcurrentHashMap<Block, BlockSemantics> BLOCK_SEMANTICS_CACHE = new ConcurrentHashMap<>(512);
    private static final ConcurrentHashMap<EntityType<?>, EntityTypeMeta> ENTITY_TYPE_CACHE = new ConcurrentHashMap<>(128);
    private static final ConcurrentHashMap<Integer, SceneTickCacheEntry> SCENE_TICK_CACHE = new ConcurrentHashMap<>(16);
    private static final ConcurrentHashMap<Integer, EntityBroadphaseTickCache> ENTITY_TICK_CACHE = new ConcurrentHashMap<>(16);

    // Zero-allocation static predicates & comparators for hot scans
    private static final Predicate<Entity> ALIVE_CANDIDATE_PREDICATE =
            e -> e != null && e.isAlive() && !e.isRemoved();

    private static final Comparator<ColorCluster> COLOR_CLUSTER_COMPARATOR = (a, b) -> {
        int cmp = Integer.compare(b.count, a.count);
        return cmp != 0 ? cmp : Double.compare(a.nearestDist, b.nearestDist);
    };

    private static final Comparator<VisibleBlockHit> VISIBLE_BLOCK_COMPARATOR = (a, b) -> {
        int cmp = Double.compare(a.distance(), b.distance());
        return cmp != 0 ? cmp : a.blockId().compareTo(b.blockId());
    };

    private static final Comparator<Map.Entry<String, Integer>> BLOCK_COUNT_ENTRY_COMPARATOR = (a, b) -> {
        int cmp = Integer.compare(b.getValue(), a.getValue());
        return cmp != 0 ? cmp : a.getKey().compareTo(b.getKey());
    };

    private static final Comparator<EntityCandidate> ENTITY_CANDIDATE_DIST_COMPARATOR =
            (a, b) -> Double.compare(a.distSq, b.distSq);

    private CompanionSceneAnalyzer() {
    }

    /**
     * Clears per-tick scene and entity broadphase caches (useful for deterministic unit tests).
     */
    public static void clearTickCaches() {
        SCENE_TICK_CACHE.clear();
        ENTITY_TICK_CACHE.clear();
    }

    // =========================================================================
    // Public Server-Safe Entry Point
    // =========================================================================

    /**
     * Analyzes Azy's first-person POV scene from {@code companion.getEyePosition()} along
     * {@code (yaw, pitch)} up to {@code range} (clamped {@code 8..112}, default {@code 80}).
     */
    public static JsonObject analyzePovScene(
            ServerLevel level,
            OalgoCompanionEntity companion,
            int range,
            float yaw,
            float pitch
    ) {
        long startNs = System.nanoTime();
        if (level == null || companion == null) {
            return JsonUtil.err("NO_LEVEL", "ServerLevel and companion are required");
        }

        int clampedRange = clamp(range <= 0 ? DEFAULT_RANGE : range, MIN_RANGE, MAX_RANGE);
        float effectiveYaw = Float.isFinite(yaw) ? yaw : companion.getYHeadRot();
        float effectivePitch = clampFloat(Float.isFinite(pitch) ? pitch : companion.getXRot(), -89.5F, 89.5F);

        Vec3 eyePos = companion.getEyePosition();
        long gameTime = level.getGameTime();
        int companionId = companion.getId();

        ScenePoseKey poseKey = ScenePoseKey.of(
                gameTime, clampedRange, eyePos.x, eyePos.y, eyePos.z, effectiveYaw, effectivePitch);
        SceneTickCacheEntry cachedEntry = SCENE_TICK_CACHE.get(companionId);
        if (cachedEntry != null && cachedEntry.matches(level, poseKey)) {
            JsonObject copy = cachedEntry.snapshot.deepCopy();
            copy.addProperty("elapsedMs", 0L);
            return copy;
        }

        BlockPos eyeBlock = BlockPos.containing(eyePos);
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        BlockPos.MutableBlockPos auxCursor = new BlockPos.MutableBlockPos();

        // 1. Environment metadata (biome, time of day, weather, indoor/outdoor overhead probe).
        String biome = level.getBiome(eyeBlock).unwrapKey()
                .map(k -> k.identifier().toString())
                .orElse("unknown");
        String dimension = level.dimension().identifier().toString();
        long dayTime = Math.floorMod(level.getOverworldClockTime(), 24_000L);
        String timeOfDay = classifyTimeOfDayIt(dayTime);
        String weather = classifyWeatherIt(level.isRaining(), level.isThundering());

        OverheadProbe overhead = probeOverhead(level, eyeBlock, cursor);

        // 2. Cast 7x5 perspective FOV ray fan via exact 3D Amanatides-Woo voxel DDA with chunk-section fast path.
        Map<String, ColorCluster> colorClusters = new LinkedHashMap<>();
        Long2ObjectOpenHashMap<VisibleBlockHit> visibleMachinesMap = new Long2ObjectOpenHashMap<>(16);
        Long2ObjectOpenHashMap<VisibleBlockHit> visibleStorageMap = new Long2ObjectOpenHashMap<>(16);
        LongOpenHashSet visitedFoliageVoxels = new LongOpenHashSet(256);

        // Precompute camera orthonormal basis ONCE for all 35 rays (zero per-ray Vec3/trig allocations).
        double yawRad = Math.toRadians(effectiveYaw);
        double pitchRad = Math.toRadians(effectivePitch);
        double sinYaw = Math.sin(yawRad);
        double cosYaw = Math.cos(yawRad);
        double sinPitch = Math.sin(pitchRad);
        double cosPitch = Math.cos(pitchRad);

        double fx = -sinYaw * cosPitch;
        double fy = -sinPitch;
        double fz = cosYaw * cosPitch;

        double rx = -cosYaw;
        double rz = -sinYaw;

        // up = normalize(right x forward), where ry = 0
        double rawUx = -rz * fy;
        double rawUy = rz * fx - rx * fz;
        double rawUz = rx * fy;
        double uLen = Math.sqrt(rawUx * rawUx + rawUy * rawUy + rawUz * rawUz);
        double invULen = uLen > 1e-12 ? (1.0 / uLen) : 0.0;
        double ux = rawUx * invULen;
        double uy = rawUy * invULen;
        double uz = rawUz * invULen;

        int glassRays = 0;
        int windowOutdoorRays = 0;
        boolean centerSawGlass = false;
        CenterRayResult centerResult = null;

        RayChunkCursor chunkCursor = new RayChunkCursor(level.getChunkSource(), level.getMinY(), level.getMaxY());
        RayTraceScratch rayScratch = new RayTraceScratch();

        int centerCol = GRID_COLS / 2;
        int centerRow = GRID_ROWS / 2;
        double invCenterRow = 1.0 / centerRow;
        double invCenterCol = 1.0 / centerCol;

        for (int row = 0; row < GRID_ROWS; row++) {
            double vTan = ((centerRow - row) * invCenterRow) * TAN_HALF_V_FOV;
            double vUx = ux * vTan;
            double vUy = uy * vTan;
            double vUz = uz * vTan;
            for (int col = 0; col < GRID_COLS; col++) {
                double uTan = ((col - centerCol) * invCenterCol) * TAN_HALF_H_FOV;
                boolean isCenter = (col == centerCol && row == centerRow);

                double ddx = fx + rx * uTan + vUx;
                double ddy = fy + vUy;
                double ddz = fz + rz * uTan + vUz;
                double dLen = Math.sqrt(ddx * ddx + ddy * ddy + ddz * ddz);
                if (dLen > 1e-9) {
                    double invD = 1.0 / dLen;
                    ddx *= invD;
                    ddy *= invD;
                    ddz *= invD;
                } else {
                    ddx = fx;
                    ddy = fy;
                    ddz = fz;
                }

                rayScratch.reset();
                traceSceneRay(
                        level, chunkCursor, eyePos.x, eyePos.y, eyePos.z, ddx, ddy, ddz,
                        clampedRange, effectiveYaw, isCenter,
                        cursor, auxCursor, visitedFoliageVoxels, colorClusters,
                        visibleMachinesMap, visibleStorageMap, rayScratch
                );

                if (rayScratch.sawGlass) {
                    glassRays++;
                    if (isCenter) {
                        centerSawGlass = true;
                    }
                    if (rayScratch.sawOutdoorBeyondGlass) {
                        windowOutdoorRays++;
                    }
                }
                if (isCenter) {
                    centerResult = rayScratch.centerResult;
                }
            }
        }

        // 3. Determine indoor / outdoor / lookingThroughWindow semantics.
        boolean lookingThroughWindow = isLookingThroughWindow(glassRays, windowOutdoorRays, centerSawGlass);
        boolean indoor = classifyIndoorState(
                overhead.skyDirectlyAbove,
                overhead.overheadIsNaturalCanopy,
                overhead.nearbySkyColumns,
                overhead.totalNearbyColumns,
                lookingThroughWindow
        );

        // 4. Single tick-cached AABB entity broadphase shared by crosshair hit & visible entity collection.
        int entRange = Math.min(clampedRange, 36);
        double crosshairMaxDist = (centerResult != null && centerResult.hitBlock())
                ? Math.min(clampedRange, centerResult.distance())
                : clampedRange;
        List<Entity> broadphaseEntities = getTickCachedNearbyEntities(
                level, companion, companionId, gameTime, eyePos, fx, fy, fz, crosshairMaxDist, entRange
        );

        CrosshairEntityHit crosshairEntity = findCrosshairEntity(
                companion, broadphaseEntities, eyePos.x, eyePos.y, eyePos.z,
                fx, fy, fz, crosshairMaxDist, centerResult
        );
        JsonObject crosshairJson = buildCrosshairJson(
                crosshairEntity, centerResult, clampedRange, timeOfDay, weather
        );

        // 5. Visible entities with line of sight in forward visual hemisphere.
        List<VisibleEntityHit> visibleEntities = collectVisibleEntities(
                companion, broadphaseEntities, eyePos.x, eyePos.y, eyePos.z,
                effectiveYaw, clampedRange, entRange
        );

        // 6. Sort & serialize clustered tree colors, machines, storage, and entities (zero lambda comparators).
        List<ColorCluster> sortedColors = new ArrayList<>(colorClusters.values());
        if (sortedColors.size() > 1) {
            sortedColors.sort(COLOR_CLUSTER_COMPARATOR);
        }

        List<VisibleBlockHit> sortedMachines = new ArrayList<>(visibleMachinesMap.size());
        for (VisibleBlockHit hit : visibleMachinesMap.values()) {
            sortedMachines.add(hit);
        }
        if (sortedMachines.size() > 1) {
            sortedMachines.sort(VISIBLE_BLOCK_COMPARATOR);
        }

        List<VisibleBlockHit> sortedStorage = new ArrayList<>(visibleStorageMap.size());
        for (VisibleBlockHit hit : visibleStorageMap.values()) {
            sortedStorage.add(hit);
        }
        if (sortedStorage.size() > 1) {
            sortedStorage.sort(VISIBLE_BLOCK_COMPARATOR);
        }

        JsonArray treeColorsArr = new JsonArray();
        int treeLimit = Math.min(MAX_TREE_CLUSTERS, sortedColors.size());
        for (int i = 0; i < treeLimit; i++) {
            treeColorsArr.add(sortedColors.get(i).toJson());
        }

        JsonArray machinesArr = new JsonArray();
        int machLimit = Math.min(MAX_VISIBLE_MACHINES, sortedMachines.size());
        for (int i = 0; i < machLimit; i++) {
            machinesArr.add(sortedMachines.get(i).toJson());
        }

        JsonArray storageArr = new JsonArray();
        int storLimit = Math.min(MAX_VISIBLE_STORAGE, sortedStorage.size());
        for (int i = 0; i < storLimit; i++) {
            storageArr.add(sortedStorage.get(i).toJson());
        }

        JsonArray entitiesArr = new JsonArray();
        int entLimit = Math.min(MAX_VISIBLE_ENTITIES, visibleEntities.size());
        for (int i = 0; i < entLimit; i++) {
            entitiesArr.add(visibleEntities.get(i).toJson());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("indoor", indoor);
        out.addProperty("outdoor", !indoor);
        out.addProperty("lookingThroughWindow", lookingThroughWindow);
        out.addProperty("biome", biome);
        out.addProperty("dimension", dimension);
        out.addProperty("timeOfDay", timeOfDay);
        out.addProperty("weather", weather);
        out.addProperty("yaw", round2(effectiveYaw));
        out.addProperty("pitch", round2(effectivePitch));
        out.addProperty("range", clampedRange);
        out.add("crosshair", crosshairJson);
        out.add("treeColors", treeColorsArr);
        out.add("visibleMachines", machinesArr);
        out.add("visibleStorage", storageArr);
        out.add("visibleEntities", entitiesArr);
        out.addProperty("summaryIt", summarizeSceneIt(out));
        out.addProperty("elapsedMs", (System.nanoTime() - startNs) / 1_000_000L);

        if (SCENE_TICK_CACHE.size() >= MAX_TICK_CACHE_ENTRIES) {
            SCENE_TICK_CACHE.clear();
        }
        SCENE_TICK_CACHE.put(companionId, new SceneTickCacheEntry(level, poseKey, out.deepCopy()));
        return out;
    }

    // =========================================================================
    // Pure-Java Public Unit-Testable Helpers
    // =========================================================================

    /**
     * Classifies a horizontal target offset {@code (dx, dz)} relative to an observer's Minecraft
     * yaw (degrees: {@code 0°=+Z South, 90°=-X West, 180°=-Z North, -90°=+X East}) into natural
     * Italian direction labels: {@code "davanti"}, {@code "a sinistra"}, {@code "a destra"}, or
     * {@code "dietro"}.
     */
    public static String classifyRelativeDirection(float observerYawDeg, double dx, double dz) {
        if ((dx * dx + dz * dz) < 1e-8) {
            return "davanti";
        }
        double targetYawDeg = Math.toDegrees(Math.atan2(-dx, dz));
        double delta = wrapDegrees(targetYawDeg - observerYawDeg);
        if (Math.abs(delta) <= 22.5) {
            return "davanti";
        }
        if (delta > 22.5 && delta <= 120.0) {
            return "a destra";
        }
        if (delta < -22.5 && delta >= -120.0) {
            return "a sinistra";
        }
        return "dietro";
    }

    /**
     * Computes a normalized 3D perspective ray direction for Minecraft camera angles
     * {@code (yawDeg, pitchDeg)} and normalized screen coordinates {@code u in [-1, 1]}
     * (left to right) and {@code v in [-1, 1]} (bottom to top) using the analyzer's
     * {@code 78° x 50°} FOV frustum.
     */
    public static Vec3 computeFovRayDirection(float yawDeg, float pitchDeg, double u, double v) {
        double yawRad = Math.toRadians(yawDeg);
        double pitchRad = Math.toRadians(pitchDeg);
        double sinYaw = Math.sin(yawRad);
        double cosYaw = Math.cos(yawRad);
        double sinPitch = Math.sin(pitchRad);
        double cosPitch = Math.cos(pitchRad);

        // MC forward look vector
        double fx = -sinYaw * cosPitch;
        double fy = -sinPitch;
        double fz = cosYaw * cosPitch;

        // Horizontal camera right vector (never singular at ±90° pitch, ry == 0)
        double rvx = -cosYaw;
        double rvz = -sinYaw;

        // Camera up vector = normalize(right x forward)
        double rawUx = -rvz * fy;
        double rawUy = rvz * fx - rvx * fz;
        double rawUz = rvx * fy;
        double uLen = Math.sqrt(rawUx * rawUx + rawUy * rawUy + rawUz * rawUz);
        double invU = uLen > 1e-12 ? (1.0 / uLen) : 0.0;

        double uScale = u * TAN_HALF_H_FOV;
        double vScale = v * TAN_HALF_V_FOV;
        double rx = fx + rvx * uScale + (rawUx * invU) * vScale;
        double ry = fy + (rawUy * invU) * vScale;
        double rz = fz + rvz * uScale + (rawUz * invU) * vScale;
        double len = Math.sqrt(rx * rx + ry * ry + rz * rz);
        if (len < 1e-9) {
            return new Vec3(fx, fy, fz);
        }
        double invLen = 1.0 / len;
        return new Vec3(rx * invLen, ry * invLen, rz * invLen);
    }

    /**
     * Zero-allocation primitive ray-vs-AABB slab intersection test.
     *
     * @return entry distance {@code t in [0, maxDist]} (returns {@code 0.0} if origin is inside box),
     *         or {@code -1.0} if the ray misses or intersects beyond {@code maxDist}.
     */
    public static double intersectRayAabb(
            double ox, double oy, double oz,
            double dx, double dy, double dz,
            double minX, double minY, double minZ,
            double maxX, double maxY, double maxZ,
            double maxDist
    ) {
        if (ox >= minX && ox <= maxX && oy >= minY && oy <= maxY && oz >= minZ && oz <= maxZ) {
            return 0.0;
        }
        double tMin = 0.0;
        double tMax = maxDist;

        if (Math.abs(dx) < 1e-12) {
            if (ox < minX || ox > maxX) {
                return -1.0;
            }
        } else {
            double invD = 1.0 / dx;
            double t1 = (minX - ox) * invD;
            double t2 = (maxX - ox) * invD;
            if (t1 > t2) {
                double tmp = t1;
                t1 = t2;
                t2 = tmp;
            }
            if (t1 > tMin) {
                tMin = t1;
            }
            if (t2 < tMax) {
                tMax = t2;
            }
            if (tMin > tMax) {
                return -1.0;
            }
        }

        if (Math.abs(dy) < 1e-12) {
            if (oy < minY || oy > maxY) {
                return -1.0;
            }
        } else {
            double invD = 1.0 / dy;
            double t1 = (minY - oy) * invD;
            double t2 = (maxY - oy) * invD;
            if (t1 > t2) {
                double tmp = t1;
                t1 = t2;
                t2 = tmp;
            }
            if (t1 > tMin) {
                tMin = t1;
            }
            if (t2 < tMax) {
                tMax = t2;
            }
            if (tMin > tMax) {
                return -1.0;
            }
        }

        if (Math.abs(dz) < 1e-12) {
            if (oz < minZ || oz > maxZ) {
                return -1.0;
            }
        } else {
            double invD = 1.0 / dz;
            double t1 = (minZ - oz) * invD;
            double t2 = (maxZ - oz) * invD;
            if (t1 > t2) {
                double tmp = t1;
                t1 = t2;
                t2 = tmp;
            }
            if (t1 > tMin) {
                tMin = t1;
            }
            if (t2 < tMax) {
                tMax = t2;
            }
            if (tMin > tMax) {
                return -1.0;
            }
        }

        return (tMin >= 0.0 && tMin <= maxDist) ? tMin : -1.0;
    }

    /**
     * Quantized per-tick pose key for scene cache hits &amp; unit testing.
     */
    public record ScenePoseKey(
            long gameTime,
            int range,
            long qEyeX,
            long qEyeY,
            long qEyeZ,
            int qYaw,
            int qPitch
    ) {
        public static ScenePoseKey of(
                long gameTime, int range,
                double eyeX, double eyeY, double eyeZ,
                float yaw, float pitch
        ) {
            return new ScenePoseKey(
                    gameTime,
                    range,
                    Math.round(eyeX * 16.0),
                    Math.round(eyeY * 16.0),
                    Math.round(eyeZ * 16.0),
                    Math.round(yaw * 10.0f),
                    Math.round(pitch * 10.0f)
            );
        }
    }

    /**
     * Returns {@code true} if {@code blockId} represents a transparent glass block, glass pane,
     * framed window, or modded structural/quartz glass that Azy can look through.
     */
    public static boolean isGlassBlockId(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return false;
        }
        String low = normalizeLowerTrimmed(blockId);
        if (low.isEmpty()) {
            return false;
        }
        int colon = low.indexOf(':');
        String path = colon >= 0 ? low.substring(colon + 1) : low;
        return isGlassPath(path);
    }

    private static boolean isGlassPath(String path) {
        // Exclude non-window items/blocks that contain "glass"
        if (path.contains("spyglass") || path.contains("glass_bottle") || path.contains("hourglass")
                || path.contains("glass_cutter") || path.contains("glass_dust")
                || path.contains("fiberglass") || path.contains("looking_glass")
                || path.contains("sunglass") || path.contains("eyeglass")
                || path.contains("window_sill") || path.contains("shutter")) {
            return false;
        }

        if (path.equals("glass") || path.equals("glass_pane") || path.equals("tinted_glass")
                || path.equals("fused_quartz") || path.equals("bifrost_perm")) {
            return true;
        }
        return path.contains("_glass") || path.contains("glass_")
                || path.contains("stained_glass") || path.contains("clear_glass")
                || path.contains("quartz_glass") || path.contains("structural_glass")
                || path.contains("reactor_glass") || path.contains("mana_glass")
                || path.contains("elf_glass") || path.contains("framed_glass")
                || path.contains("tiled_glass") || path.contains("window_pane")
                || path.endsWith("_window");
    }

    /**
     * Returns {@code true} if {@code blockId} represents visible tree foliage, blossoms, petals,
     * or flowers whose color should be clustered in {@code treeColors}.
     */
    public static boolean isFoliageOrFlowerBlockId(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return false;
        }
        String low = normalizeLowerTrimmed(blockId);
        if (low.isEmpty()) {
            return false;
        }
        int colon = low.indexOf(':');
        String path = colon >= 0 ? low.substring(colon + 1) : low;

        if (path.contains("planks") || path.contains("stairs") || path.contains("slab")
                || path.contains("fence") || path.contains("door") || path.contains("trapdoor")
                || path.contains("button") || path.contains("pressure_plate") || path.contains("sign")
                || path.contains("boat") || path.contains("chest") || path.contains("glass")
                || path.contains("window") || path.contains("wood") || path.contains("log")) {
            return false;
        }
        return path.contains("leaves") || path.contains("foliage") || path.contains("blossom")
                || path.contains("flower") || path.contains("petals") || path.contains("azalea")
                || path.contains("sapling") || path.contains("rose") || path.contains("tulip")
                || path.contains("poppy") || path.contains("dandelion") || path.contains("orchid")
                || path.contains("allium") || path.contains("peony") || path.contains("lilac")
                || path.contains("lavender") || path.contains("wisteria") || path.contains("sunflower")
                || path.contains("cornflower") || path.contains("lily_of_the_valley")
                || path.contains("wither_rose") || path.contains("torchflower")
                || path.contains("pitcher_plant") || path.contains("cherry_blossom")
                || path.contains("sakura") || path.contains("jacaranda");
    }

    /**
     * Returns {@code true} if {@code blockId} represents a storage chest, barrel, shulker box,
     * drawer, vault, or digital storage terminal/grid/controller (AE2, RS2, SSN, Sophisticated
     * Storage, Functional Storage, Storage Drawers, Create Item Vault / Stock Ticker, Vanilla).
     */
    public static boolean isStorageBlockId(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return false;
        }
        String low = normalizeLowerTrimmed(blockId);
        if (low.isEmpty()) {
            return false;
        }
        if (CompanionWorldQuery.isStorageTerminalBlockId(low)) {
            return true;
        }
        int colon = low.indexOf(':');
        String ns = colon >= 0 ? low.substring(0, colon) : "minecraft";
        String path = colon >= 0 ? low.substring(colon + 1) : low;

        // Avoid false positives like chestnut wood/leaves or armor items
        if (path.contains("chestnut") || path.contains("chestplate")) {
            return false;
        }
        if (path.equals("chest") || path.endsWith("_chest") || path.contains("shulker_box")
                || path.equals("barrel") || path.endsWith("_barrel")
                || path.contains("drawer") || path.equals("item_vault")
                || path.equals("crate") || path.endsWith("_crate")
                || path.equals("hopper") || path.equals("ender_chest")
                || path.equals("trapped_chest")) {
            return true;
        }
        if ("mekanism".equals(ns) && (path.endsWith("_bin") || path.endsWith("_fluid_tank"))) {
            return true;
        }
        return ("storagedrawers".equals(ns) || "functionalstorage".equals(ns))
                && !path.contains("trim") && !path.contains("upgrade");
    }

    /**
     * Returns {@code true} if {@code blockId} represents a visible machine, generator, reactor,
     * furnace, or processing workstation across Create, XenoFlux, AE2, RS2, Mekanism, Vanilla,
     * and common tech mods.
     */
    public static boolean isMachineBlockId(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return false;
        }
        String low = normalizeLowerTrimmed(blockId);
        if (low.isEmpty()) {
            return false;
        }
        int colon = low.indexOf(':');
        String ns = colon >= 0 ? low.substring(0, colon) : "minecraft";
        String path = colon >= 0 ? low.substring(colon + 1) : low;
        if (isGlassPath(path)) {
            return false;
        }

        // Exclude structural/decorative building parts and natural blocks
        if (path.endsWith("_ore") || path.endsWith("_stairs") || path.endsWith("_slab")
                || path.endsWith("_wall") || path.endsWith("_fence") || path.endsWith("_planks")
                || path.endsWith("_bricks") || path.endsWith("_tiles") || path.endsWith("_leaves")
                || path.endsWith("_log") || path.endsWith("_ingot") || path.endsWith("_casing")
                || path.equals("cobblestone") || path.equals("stone") || path.equals("dirt")) {
            return false;
        }

        // Vanilla workstations & furnaces
        if (path.equals("furnace") || path.equals("blast_furnace") || path.equals("smoker")
                || path.equals("crafting_table") || path.endsWith("_crafting_table")
                || path.equals("crafting_station") || path.equals("crafter")
                || path.equals("stonecutter") || path.equals("smithing_table")
                || path.equals("anvil") || path.equals("chipped_anvil") || path.equals("damaged_anvil")
                || path.equals("grindstone") || path.equals("brewing_stand")
                || path.equals("enchanting_table") || path.equals("loom")
                || path.equals("cartography_table") || path.equals("beacon")) {
            return true;
        }

        // Create machines & kinetic processors
        if ("create".equals(ns)) {
            return path.startsWith("mechanical_") || path.equals("crushing_wheel")
                    || path.equals("basin") || path.equals("millstone")
                    || path.equals("deployer") || path.equals("spout")
                    || path.equals("blaze_burner") || path.equals("steam_engine")
                    || path.equals("water_wheel") || path.equals("large_water_wheel")
                    || path.equals("windmill_bearing") || path.equals("encased_fan")
                    || path.equals("rotation_speed_controller") || path.equals("speedometer")
                    || path.equals("stressometer") || path.equals("flywheel")
                    || path.equals("item_drain") || path.equals("hose_pulley")
                    || path.equals("fluid_pump") || path.equals("depot")
                    || path.equals("weighted_ejector") || path.equals("gearbox")
                    || path.equals("belt");
        }

        // XenoFlux tech machines & reactors
        if ("xenoflux".equals(ns)) {
            return path.contains("machine") || path.contains("reactor") || path.contains("generator")
                    || path.contains("turbine") || path.contains("infuser") || path.contains("assembler")
                    || path.contains("fabricator") || path.contains("extractor") || path.contains("refinery")
                    || path.contains("converter") || path.contains("processor") || path.contains("crusher")
                    || path.contains("smelter") || path.contains("furnace") || path.contains("compressor")
                    || path.contains("centrifuge") || path.contains("capacitor") || path.contains("battery")
                    || path.contains("chamber") || path.contains("foundry") || path.contains("synthesizer")
                    || path.contains("stabilizer") || path.contains("harvester") || path.contains("miner")
                    || path.contains("quarry") || path.contains("charger") || path.contains("injector")
                    || path.contains("transformer") || path.contains("teleporter") || path.contains("laser")
                    || path.contains("core") || path.contains("console");
        }

        // AE2 processing & autocrafting blocks
        if ("ae2".equals(ns)) {
            return path.contains("inscriber") || path.contains("charger")
                    || path.contains("molecular_assembler") || path.contains("pattern_provider")
                    || path.contains("crafting_unit") || path.contains("crafting_storage")
                    || path.contains("crafting_accelerator") || path.contains("crafting_monitor")
                    || path.contains("energy_acceptor") || path.contains("energy_cell")
                    || path.contains("vibration_chamber") || path.contains("growth_accelerator")
                    || path.contains("condenser") || path.contains("io_port")
                    || path.contains("quantum_ring") || path.contains("quantum_link");
        }

        // Refined Storage 2 automation blocks
        if ("refinedstorage".equals(ns)) {
            return path.contains("autocrafter") || path.contains("importer") || path.contains("exporter")
                    || path.contains("constructor") || path.contains("destructor")
                    || path.contains("interface") || path.contains("wireless_transmitter")
                    || path.contains("network_transmitter") || path.contains("network_receiver");
        }

        // Mekanism & Mekanism Generators
        if ("mekanism".equals(ns) || "mekanismgenerators".equals(ns)) {
            return path.contains("infuser") || path.contains("chamber") || path.contains("crusher")
                    || path.contains("smelter") || path.contains("compressor") || path.contains("combiner")
                    || path.contains("separator") || path.contains("condensentrator")
                    || path.contains("centrifuge") || path.contains("activator") || path.contains("miner")
                    || path.contains("sawmill") || path.contains("factory") || path.contains("generator")
                    || path.contains("reactor") || path.contains("turbine") || path.contains("boiler")
                    || path.contains("energy_cube") || path.contains("induction") || path.contains("teleporter")
                    || path.contains("laser") || path.contains("pump") || path.contains("chargepad")
                    || path.contains("formulaic") || path.contains("oxidizer") || path.contains("crystallizer")
                    || path.contains("dissolution") || path.contains("washer") || path.contains("solar")
                    || path.contains("evaporation") || path.contains("nucleosynthesizer")
                    || path.contains("antiprotonic") || path.contains("sps_");
        }

        // Generic modded machines across Thermal / IE / EnderIO / Powah / Flux Networks / etc.
        return path.contains("alloy_foundry") || path.contains("alloy_smelter")
                || path.contains("electric_furnace") || path.contains("arc_furnace")
                || path.contains("coke_oven") || path.contains("pulverizer")
                || path.contains("macerator") || path.contains("metallurgic_infuser")
                || path.contains("enrichment_chamber") || path.contains("molecular_assembler")
                || path.contains("autocrafter") || path.contains("auto_crafter")
                || path.contains("digital_miner") || path.contains("quarry")
                || path.contains("generator") || path.contains("reactor")
                || path.contains("turbine") || path.contains("dynamo")
                || path.contains("centrifuge") || path.contains("refinery")
                || path.contains("distillery") || path.contains("fermenter")
                || path.contains("squeezer") || path.contains("capacitor_bank")
                || path.contains("energy_cube") || path.contains("solar_panel")
                || path.contains("flux_controller") || path.contains("flux_plug")
                || path.contains("flux_point") || path.contains("mechanical_press")
                || path.contains("mechanical_mixer") || path.contains("crushing_wheel")
                || path.contains("inscriber") || path.contains("smelter");
    }

    /**
     * Pure-Java indoor/outdoor classifier distinguishing enclosed rooms from standing outdoors
     * under a natural tree canopy.
     */
    public static boolean classifyIndoorState(
            boolean skyDirectlyAbove,
            boolean overheadIsNaturalCanopy,
            int nearbySkyColumns,
            int totalNearbyColumns,
            boolean lookingThroughWindow
    ) {
        if (skyDirectlyAbove) {
            return false;
        }
        if (lookingThroughWindow) {
            return true;
        }
        if (overheadIsNaturalCanopy && totalNearbyColumns > 0 && nearbySkyColumns > 0) {
            return false;
        }
        return true;
    }

    /**
     * Pure-Java window-gaze detector: returns {@code true} when FOV rays hit glass followed by
     * outdoor sky or outdoor foliage/blocks beyond the glass.
     */
    public static boolean isLookingThroughWindow(int glassRays, int windowOutdoorRays, boolean centerSawGlass) {
        if (windowOutdoorRays <= 0 || glassRays <= 0) {
            return false;
        }
        return windowOutdoorRays >= 2 || (centerSawGlass && windowOutdoorRays >= 1);
    }

    /**
     * Pure-Java Italian scene summarizer from the structured scene {@link JsonObject}.
     */
    public static String summarizeSceneIt(JsonObject scene) {
        if (scene == null) {
            return "Nessun dato visivo disponibile.";
        }
        boolean indoor = scene.has("indoor") && scene.get("indoor").getAsBoolean();
        boolean lookingThroughWindow = scene.has("lookingThroughWindow")
                && scene.get("lookingThroughWindow").getAsBoolean();
        String biome = JsonUtil.getString(scene, "biome", "unknown");
        String timeOfDay = JsonUtil.getString(scene, "timeOfDay", "");
        String weather = JsonUtil.getString(scene, "weather", "");

        String crosshairDesc = describeCrosshairIt(
                scene.has("crosshair") && scene.get("crosshair").isJsonObject()
                        ? scene.getAsJsonObject("crosshair")
                        : null
        );
        List<String> treeColorParts = extractTreeColorSummaries(scene.getAsJsonArray("treeColors"));
        List<String> machineParts = extractBlockListSummaries(scene.getAsJsonArray("visibleMachines"), 3);
        List<String> storageParts = extractBlockListSummaries(scene.getAsJsonArray("visibleStorage"), 3);
        List<String> entityParts = extractEntitySummaries(scene.getAsJsonArray("visibleEntities"), 4);

        return summarizeSceneIt(
                indoor, lookingThroughWindow, biome, timeOfDay, weather,
                crosshairDesc, treeColorParts, machineParts, storageParts, entityParts
        );
    }

    /**
     * Pure-Java typed Italian scene summarizer producing a concise, truthful visual description
     * for Azy's conversational perception.
     */
    public static String summarizeSceneIt(
            boolean indoor,
            boolean lookingThroughWindow,
            String biome,
            String timeOfDay,
            String weather,
            String crosshairSummaryIt,
            List<String> treeColorSummaries,
            List<String> machineSummaries,
            List<String> storageSummaries,
            List<String> entitySummaries
    ) {
        StringBuilder sb = new StringBuilder();
        if (lookingThroughWindow && indoor) {
            sb.append("Sono al chiuso e guardo fuori attraverso una finestra");
        } else if (lookingThroughWindow) {
            sb.append("Guardo attraverso un vetro verso l'esterno");
        } else if (indoor) {
            sb.append("Sono al chiuso");
        } else {
            sb.append("Sono all'aperto");
        }

        List<String> envBits = new ArrayList<>(3);
        if (biome != null && !biome.isBlank() && !"unknown".equalsIgnoreCase(biome)) {
            envBits.add("bioma " + shortBlockName(biome));
        }
        if (timeOfDay != null && !timeOfDay.isBlank()) {
            envBits.add(timeOfDay.trim());
        }
        if (weather != null && !weather.isBlank()) {
            envBits.add(weather.trim());
        }
        if (!envBits.isEmpty()) {
            sb.append(" (").append(String.join(", ", envBits)).append(')');
        }
        sb.append('.');

        if (crosshairSummaryIt != null && !crosshairSummaryIt.isBlank()) {
            sb.append(" Al centro dello sguardo: ").append(crosshairSummaryIt.trim()).append('.');
        }
        if (treeColorSummaries != null && !treeColorSummaries.isEmpty()) {
            sb.append(" Alberi/foglie visibili: ").append(joinUpTo(treeColorSummaries, 3)).append('.');
        }
        if (machineSummaries != null && !machineSummaries.isEmpty()) {
            sb.append(" Macchinari visibili: ").append(joinUpTo(machineSummaries, 3)).append('.');
        }
        if (storageSummaries != null && !storageSummaries.isEmpty()) {
            sb.append(" Depositi/terminali visibili: ").append(joinUpTo(storageSummaries, 3)).append('.');
        }
        if (entitySummaries != null && !entitySummaries.isEmpty()) {
            sb.append(" Entità visibili: ").append(joinUpTo(entitySummaries, 4)).append('.');
        }
        return sb.toString();
    }

    // =========================================================================
    // Internal Raycasting & Scene Extraction
    // =========================================================================

    private record BlockSemantics(String blockId, int flags) {
    }

    private record EntityTypeMeta(String typeId, boolean ignoredMarker, String categoryName) {
    }

    private static final class SceneTickCacheEntry {
        final WeakReference<ServerLevel> levelRef;
        final ScenePoseKey key;
        final JsonObject snapshot;

        SceneTickCacheEntry(ServerLevel level, ScenePoseKey key, JsonObject snapshot) {
            this.levelRef = new WeakReference<>(level);
            this.key = key;
            this.snapshot = snapshot;
        }

        boolean matches(ServerLevel level, ScenePoseKey otherKey) {
            return this.levelRef.get() == level && this.key.equals(otherKey);
        }
    }

    private static final class EntityBroadphaseTickCache {
        final WeakReference<ServerLevel> levelRef;
        final long gameTime;
        final AABB box;
        final List<Entity> entities;

        EntityBroadphaseTickCache(ServerLevel level, long gameTime, AABB box, List<Entity> entities) {
            this.levelRef = new WeakReference<>(level);
            this.gameTime = gameTime;
            this.box = box;
            this.entities = entities;
        }

        boolean covers(ServerLevel level, long tick, AABB req) {
            return this.levelRef.get() == level
                    && this.gameTime == tick
                    && req.minX >= box.minX && req.maxX <= box.maxX
                    && req.minY >= box.minY && req.maxY <= box.maxY
                    && req.minZ >= box.minZ && req.maxZ <= box.maxZ;
        }
    }

    private static final class EntityCandidate {
        final Entity entity;
        final EntityTypeMeta meta;
        final double distSq;
        final String relDir;

        EntityCandidate(Entity entity, EntityTypeMeta meta, double distSq, String relDir) {
            this.entity = entity;
            this.meta = meta;
            this.distSq = distSq;
            this.relDir = relDir;
        }
    }

    private static final class RayTraceScratch {
        boolean sawGlass;
        boolean sawOutdoorBeyondGlass;
        CenterRayResult centerResult;

        void reset() {
            sawGlass = false;
            sawOutdoorBeyondGlass = false;
            centerResult = null;
        }
    }

    private static final class RayChunkCursor {
        private final ServerChunkCache chunkSource;
        private final int minY;
        private final int maxY;
        private int lastChunkX = Integer.MIN_VALUE;
        private int lastChunkZ = Integer.MIN_VALUE;
        private LevelChunk lastChunk;
        private LevelChunkSection[] lastSections;

        RayChunkCursor(ServerChunkCache chunkSource, int minY, int maxY) {
            this.chunkSource = chunkSource;
            this.minY = minY;
            this.maxY = maxY;
        }

        boolean selectChunk(int chunkX, int chunkZ) {
            if (chunkX != lastChunkX || chunkZ != lastChunkZ) {
                lastChunkX = chunkX;
                lastChunkZ = chunkZ;
                lastChunk = chunkSource.getChunkNow(chunkX, chunkZ);
                lastSections = lastChunk != null ? lastChunk.getSections() : null;
            }
            return lastChunk != null;
        }

        BlockState getBlockStateOrNullIfAirSection(int x, int y, int z) {
            if (y < minY || y >= maxY || lastChunk == null) {
                return null;
            }
            int secIdx = lastChunk.getSectionIndex(y);
            if (lastSections != null && secIdx >= 0 && secIdx < lastSections.length) {
                LevelChunkSection sec = lastSections[secIdx];
                if (sec == null || sec.hasOnlyAir()) {
                    return null;
                }
                return sec.getBlockState(x & 15, y & 15, z & 15);
            }
            return null;
        }
    }

    private record OverheadProbe(
            boolean skyDirectlyAbove,
            boolean overheadIsNaturalCanopy,
            int nearbySkyColumns,
            int totalNearbyColumns
    ) {
    }

    private record CenterRayResult(
            String blockId,
            String colorIt,
            double distance,
            int x,
            int y,
            int z,
            boolean hitBlock,
            boolean throughGlass,
            String glassBlockId,
            double glassDistance
    ) {
    }

    private record CrosshairEntityHit(
            String name,
            String entityType,
            String uuid,
            double distance,
            boolean throughGlass
    ) {
    }

    private record VisibleBlockHit(
            String blockId,
            String category,
            int x,
            int y,
            int z,
            double distance,
            String direction,
            boolean throughGlass
    ) {
        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("blockId", blockId);
            o.addProperty("category", category);
            o.addProperty("x", x);
            o.addProperty("y", y);
            o.addProperty("z", z);
            o.addProperty("distance", round2(distance));
            o.addProperty("direction", direction);
            o.addProperty("throughGlass", throughGlass);
            return o;
        }
    }

    private record VisibleEntityHit(
            String uuid,
            String type,
            String name,
            String category,
            double distance,
            String direction,
            boolean hasLineOfSight,
            boolean hostile,
            boolean isPlayer
    ) {
        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("uuid", uuid);
            o.addProperty("type", type);
            o.addProperty("name", name);
            o.addProperty("category", category);
            o.addProperty("distance", round2(distance));
            o.addProperty("direction", direction);
            o.addProperty("hasLineOfSight", hasLineOfSight);
            o.addProperty("hostile", hostile);
            return o;
        }
    }

    private static final class ColorCluster {
        final String color;
        int count = 0;
        double nearestDist = Double.MAX_VALUE;
        String nearestDir = "davanti";
        boolean throughGlass = false;
        final Map<String, Integer> blockCounts = new LinkedHashMap<>();

        ColorCluster(String color) {
            this.color = color;
        }

        void record(String blockId, double dist, String dir, boolean viaGlass) {
            count++;
            Integer prev = blockCounts.get(blockId);
            blockCounts.put(blockId, prev == null ? 1 : prev + 1);
            if (dist < nearestDist) {
                nearestDist = dist;
                nearestDir = dir;
            }
            if (viaGlass) {
                throughGlass = true;
            }
        }

        String primaryBlockId() {
            String best = "";
            int bestCount = -1;
            for (Map.Entry<String, Integer> e : blockCounts.entrySet()) {
                if (e.getValue() > bestCount) {
                    bestCount = e.getValue();
                    best = e.getKey();
                }
            }
            return best;
        }

        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("color", color);
            o.addProperty("blockId", primaryBlockId());
            o.addProperty("count", count);
            o.addProperty("distance", round2(nearestDist));
            o.addProperty("direction", nearestDir);
            o.addProperty("throughGlass", throughGlass);
            JsonArray blocks = new JsonArray();
            if (blockCounts.size() <= 1) {
                for (String key : blockCounts.keySet()) {
                    blocks.add(key);
                }
            } else {
                List<Map.Entry<String, Integer>> sorted = new ArrayList<>(blockCounts.entrySet());
                sorted.sort(BLOCK_COUNT_ENTRY_COMPARATOR);
                int limit = Math.min(3, sorted.size());
                for (int i = 0; i < limit; i++) {
                    blocks.add(sorted.get(i).getKey());
                }
            }
            o.add("blocks", blocks);
            return o;
        }
    }

    private static OverheadProbe probeOverhead(ServerLevel level, BlockPos eyeBlock, BlockPos.MutableBlockPos cursor) {
        int ex = eyeBlock.getX();
        int ey = eyeBlock.getY();
        int ez = eyeBlock.getZ();
        cursor.set(ex, ey + 1, ez);
        boolean skyDirectlyAbove = level.isLoaded(cursor) && level.canSeeSky(cursor);
        boolean overheadIsNaturalCanopy = false;

        if (!skyDirectlyAbove) {
            int maxY = Math.min(level.getMaxY() - 1, ey + ROOF_CHECK_HEIGHT);
            for (int y = ey + 1; y <= maxY; y++) {
                cursor.set(ex, y, ez);
                if (!level.isLoaded(cursor)) {
                    break;
                }
                BlockState state = level.getBlockState(cursor);
                if (state.isAir()) {
                    continue;
                }
                BlockSemantics sem = getBlockSemantics(state.getBlock());
                if (state.is(BlockTags.LEAVES) || state.is(BlockTags.LOGS)
                        || (sem.flags() & (SEM_FOLIAGE_ID | SEM_MODDED_LOG)) != 0) {
                    overheadIsNaturalCanopy = true;
                }
                break;
            }
        }

        // Probe 4 nearby columns (distance 2 in cardinal directions) to distinguish tree shade from a roof.
        int nearbySky = 0;
        int totalChecked = 0;
        for (int i = 0; i < OVERHEAD_OFFSETS_XZ.length; i += 2) {
            cursor.set(ex + OVERHEAD_OFFSETS_XZ[i], ey + 1, ez + OVERHEAD_OFFSETS_XZ[i + 1]);
            if (level.isLoaded(cursor)) {
                totalChecked++;
                if (level.canSeeSky(cursor)) {
                    nearbySky++;
                }
            }
        }
        return new OverheadProbe(skyDirectlyAbove, overheadIsNaturalCanopy, nearbySky, totalChecked);
    }

    /**
     * Exact 3D Amanatides-Woo voxel DDA ray tracer for one POV ray using direct chunk-section reads
     * and pre-cached {@link BlockSemantics} bitflags.
     */
    private static void traceSceneRay(
            ServerLevel level,
            RayChunkCursor chunkCursor,
            double originX,
            double originY,
            double originZ,
            double dx,
            double dy,
            double dz,
            int maxRange,
            float observerYawDeg,
            boolean isCenter,
            BlockPos.MutableBlockPos cursor,
            BlockPos.MutableBlockPos auxCursor,
            LongOpenHashSet visitedFoliageVoxels,
            Map<String, ColorCluster> colorClusters,
            Long2ObjectOpenHashMap<VisibleBlockHit> visibleMachinesMap,
            Long2ObjectOpenHashMap<VisibleBlockHit> visibleStorageMap,
            RayTraceScratch out
    ) {
        int ix = (int) Math.floor(originX);
        int iy = (int) Math.floor(originY);
        int iz = (int) Math.floor(originZ);

        int stepX = dx > 0 ? 1 : (dx < 0 ? -1 : 0);
        int stepY = dy > 0 ? 1 : (dy < 0 ? -1 : 0);
        int stepZ = dz > 0 ? 1 : (dz < 0 ? -1 : 0);

        double tDeltaX = stepX != 0 ? Math.abs(1.0 / dx) : Double.POSITIVE_INFINITY;
        double tDeltaY = stepY != 0 ? Math.abs(1.0 / dy) : Double.POSITIVE_INFINITY;
        double tDeltaZ = stepZ != 0 ? Math.abs(1.0 / dz) : Double.POSITIVE_INFINITY;

        double tMaxX = stepX > 0 ? ((ix + 1.0 - originX) * tDeltaX)
                : (stepX < 0 ? ((originX - ix) * tDeltaX) : Double.POSITIVE_INFINITY);
        double tMaxY = stepY > 0 ? ((iy + 1.0 - originY) * tDeltaY)
                : (stepY < 0 ? ((originY - iy) * tDeltaY) : Double.POSITIVE_INFINITY);
        double tMaxZ = stepZ > 0 ? ((iz + 1.0 - originZ) * tDeltaZ)
                : (stepZ < 0 ? ((originZ - iz) * tDeltaZ) : Double.POSITIVE_INFINITY);

        String relDir = classifyRelativeDirection(observerYawDeg, dx, dz);
        int minY = level.getMinY();
        int maxY = level.getMaxY();

        boolean sawGlass = false;
        boolean sawOutdoorBeyondGlass = false;
        int glassLayers = 0;
        int leafDepth = 0;
        String firstGlassId = null;
        double firstGlassDist = 0.0;
        int firstGlassX = ix;
        int firstGlassY = iy;
        int firstGlassZ = iz;
        CenterRayResult centerResult = null;

        double t = 0.0;
        int maxSteps = maxRange * 3 + 8;

        for (int step = 0; step < maxSteps && t <= maxRange; step++) {
            if (iy < minY || iy >= maxY) {
                break;
            }
            if (!chunkCursor.selectChunk(ix >> 4, iz >> 4)) {
                break;
            }

            BlockState state = chunkCursor.getBlockStateOrNullIfAirSection(ix, iy, iz);
            if (state != null && !state.isAir()) {
                cursor.set(ix, iy, iz);
                BlockSemantics sem = getBlockSemantics(state.getBlock());
                String blockId = sem.blockId();
                int flags = sem.flags();
                boolean isGlass = (flags & SEM_GLASS) != 0;

                if (isGlass) {
                    if (!sawGlass) {
                        sawGlass = true;
                        firstGlassId = blockId;
                        firstGlassDist = Math.max(0.1, t);
                        firstGlassX = ix;
                        firstGlassY = iy;
                        firstGlassZ = iz;
                    }
                    glassLayers++;
                    // Continue tracing beyond glass (up to MAX_GLASS_LAYERS_PER_RAY) to inspect outdoors!
                    if (glassLayers > MAX_GLASS_LAYERS_PER_RAY) {
                        if (isCenter && centerResult == null) {
                            String color = describeColor(level, cursor, state, blockId);
                            centerResult = new CenterRayResult(
                                    blockId, color, Math.max(0.1, t), ix, iy, iz,
                                    true, false, firstGlassId, firstGlassDist
                            );
                        }
                        break;
                    }
                } else {
                    boolean isLeavesTag = state.is(BlockTags.LEAVES);
                    boolean isFoliage = isLeavesTag
                            || (flags & SEM_FOLIAGE_ID) != 0
                            || state.is(BlockTags.FLOWERS)
                            || state.is(BlockTags.SAPLINGS);
                    boolean isLog = (flags & SEM_MODDED_LOG) != 0 || state.is(BlockTags.LOGS);
                    boolean isTerminal = (flags & SEM_TERMINAL) != 0;
                    boolean isStorage = isTerminal || (flags & SEM_STORAGE_ID) != 0
                            || isContainerBlockEntity(level, cursor, state, blockId, flags);
                    boolean isMachine = (flags & SEM_MACHINE) != 0;

                    if (sawGlass && !sawOutdoorBeyondGlass) {
                        if (isFoliage || isLog || canSeeSkyAbove(level, auxCursor, ix, iy, iz)) {
                            sawOutdoorBeyondGlass = true;
                        }
                    }

                    // Cluster visible foliage/tree/flower colors.
                    if (isFoliage) {
                        long packed = cursor.asLong();
                        if (visitedFoliageVoxels.add(packed)) {
                            String color = describeColor(level, cursor, state, blockId);
                            ColorCluster cluster = colorClusters.get(color);
                            if (cluster == null) {
                                cluster = new ColorCluster(color);
                                colorClusters.put(color, cluster);
                            }
                            cluster.record(blockId, Math.max(0.1, t), relDir, sawGlass);
                        }
                    }

                    // Record visible machines and storage/terminals.
                    if (isStorage) {
                        long packed = cursor.asLong();
                        String cat = isTerminal ? "terminal" : "storage";
                        double hitDist = Math.max(0.1, t);
                        VisibleBlockHit existing = visibleStorageMap.get(packed);
                        if (existing == null || hitDist < existing.distance()) {
                            visibleStorageMap.put(packed, new VisibleBlockHit(
                                    blockId, cat, ix, iy, iz, hitDist, relDir, sawGlass
                            ));
                        }
                    }
                    if (isMachine) {
                        long packed = cursor.asLong();
                        String cat = (flags & SEM_WORKSTATION) != 0 ? "workstation" : "machine";
                        double hitDist = Math.max(0.1, t);
                        VisibleBlockHit existing = visibleMachinesMap.get(packed);
                        if (existing == null || hitDist < existing.distance()) {
                            visibleMachinesMap.put(packed, new VisibleBlockHit(
                                    blockId, cat, ix, iy, iz, hitDist, relDir, sawGlass
                            ));
                        }
                    }

                    // Determine if this block stops the ray.
                    boolean passablePlant = state.getCollisionShape(level, cursor).isEmpty()
                            && state.getFluidState().isEmpty();
                    boolean stopRay;
                    if (isFoliage && isLeavesTag) {
                        leafDepth++;
                        stopRay = leafDepth >= MAX_LEAF_DEPTH_PER_RAY;
                    } else if (passablePlant) {
                        stopRay = false;
                    } else {
                        // Avoid stopping on eye's own non-opaque voxel at t == 0
                        stopRay = t > 0.0 || state.isSolidRender();
                    }

                    if (isCenter && centerResult == null && (stopRay || isFoliage || isMachine || isStorage)) {
                        String color = describeColor(level, cursor, state, blockId);
                        centerResult = new CenterRayResult(
                                blockId, color, Math.max(0.1, t), ix, iy, iz,
                                true, sawGlass, firstGlassId, firstGlassDist
                        );
                    }

                    if (stopRay) {
                        out.sawGlass = sawGlass;
                        out.sawOutdoorBeyondGlass = sawOutdoorBeyondGlass;
                        out.centerResult = centerResult;
                        return;
                    }
                }
            } else if (sawGlass && !sawOutdoorBeyondGlass && t >= firstGlassDist + 1.0) {
                // Air voxel beyond glass: check if it opens to outdoor sky!
                cursor.set(ix, iy, iz);
                if (level.canSeeSky(cursor)) {
                    sawOutdoorBeyondGlass = true;
                }
            }

            // Advance 3D DDA to the next voxel boundary.
            if (tMaxX < tMaxY) {
                if (tMaxX < tMaxZ) {
                    ix += stepX;
                    t = tMaxX;
                    tMaxX += tDeltaX;
                } else {
                    iz += stepZ;
                    t = tMaxZ;
                    tMaxZ += tDeltaZ;
                }
            } else {
                if (tMaxY < tMaxZ) {
                    iy += stepY;
                    t = tMaxY;
                    tMaxY += tDeltaY;
                } else {
                    iz += stepZ;
                    t = tMaxZ;
                    tMaxZ += tDeltaZ;
                }
            }
        }

        // Ray reached maxRange into open sky/air.
        if (isCenter && centerResult == null && sawGlass && firstGlassId != null) {
            cursor.set(firstGlassX, firstGlassY, firstGlassZ);
            BlockState gs = level.isLoaded(cursor) ? level.getBlockState(cursor) : Blocks.GLASS.defaultBlockState();
            String color = describeColor(level, cursor, gs, firstGlassId);
            centerResult = new CenterRayResult(
                    firstGlassId, color, firstGlassDist, firstGlassX, firstGlassY, firstGlassZ,
                    false, true, firstGlassId, firstGlassDist
            );
        }
        out.sawGlass = sawGlass;
        out.sawOutdoorBeyondGlass = sawOutdoorBeyondGlass;
        out.centerResult = centerResult;
    }

    private static List<Entity> getTickCachedNearbyEntities(
            ServerLevel level,
            OalgoCompanionEntity companion,
            int companionId,
            long gameTime,
            Vec3 eyePos,
            double fx,
            double fy,
            double fz,
            double crosshairMaxDist,
            int entRange
    ) {
        double ox = eyePos.x;
        double oy = eyePos.y;
        double oz = eyePos.z;
        double endX = ox + fx * crosshairMaxDist;
        double endY = oy + fy * crosshairMaxDist;
        double endZ = oz + fz * crosshairMaxDist;

        int originX = (int) Math.floor(ox);
        int originY = (int) Math.floor(oy);
        int originZ = (int) Math.floor(oz);

        double minX = Math.min(originX - entRange, Math.min(ox, endX) - 1.0);
        double maxX = Math.max(originX + entRange + 1.0, Math.max(ox, endX) + 1.0);
        double minY = Math.max(level.getMinY(), Math.min(originY - 16.0, Math.min(oy, endY) - 1.0));
        double maxY = Math.min(level.getMaxY() + 1.0, Math.max(originY + 16.0, Math.max(oy, endY) + 1.0));
        double minZ = Math.min(originZ - entRange, Math.min(oz, endZ) - 1.0);
        double maxZ = Math.max(originZ + entRange + 1.0, Math.max(oz, endZ) + 1.0);
        AABB unionBox = new AABB(minX, minY, minZ, maxX, maxY, maxZ);

        EntityBroadphaseTickCache cached = ENTITY_TICK_CACHE.get(companionId);
        if (cached != null && cached.covers(level, gameTime, unionBox)) {
            return cached.entities;
        }

        List<Entity> fetched = level.getEntities(companion, unionBox, ALIVE_CANDIDATE_PREDICATE);
        if (ENTITY_TICK_CACHE.size() >= MAX_TICK_CACHE_ENTRIES) {
            ENTITY_TICK_CACHE.clear();
        }
        ENTITY_TICK_CACHE.put(companionId, new EntityBroadphaseTickCache(level, gameTime, unionBox, fetched));
        return fetched;
    }

    private static CrosshairEntityHit findCrosshairEntity(
            OalgoCompanionEntity companion,
            List<Entity> candidates,
            double ox,
            double oy,
            double oz,
            double dx,
            double dy,
            double dz,
            double maxDist,
            CenterRayResult centerBlock
    ) {
        if (candidates == null || candidates.isEmpty()) {
            return null;
        }
        Entity bestEntity = null;
        double bestDist = maxDist;

        for (int i = 0, n = candidates.size(); i < n; i++) {
            Entity e = candidates.get(i);
            if (e == companion || !e.isAlive() || e.isRemoved()) {
                continue;
            }
            AABB bb = e.getBoundingBox();
            double t = intersectRayAabb(
                    ox, oy, oz, dx, dy, dz,
                    bb.minX - ENTITY_RAY_INFLATE, bb.minY - ENTITY_RAY_INFLATE, bb.minZ - ENTITY_RAY_INFLATE,
                    bb.maxX + ENTITY_RAY_INFLATE, bb.maxY + ENTITY_RAY_INFLATE, bb.maxZ + ENTITY_RAY_INFLATE,
                    bestDist
            );
            if (t >= 0.0 && t < bestDist) {
                bestDist = t;
                bestEntity = e;
            }
        }
        if (bestEntity == null) {
            return null;
        }
        boolean viaGlass = centerBlock != null
                && centerBlock.glassBlockId() != null
                && bestDist > centerBlock.glassDistance();
        EntityTypeMeta meta = getEntityTypeMeta(bestEntity.getType());
        return new CrosshairEntityHit(
                bestEntity.getName().getString(),
                meta.typeId(),
                bestEntity.getStringUUID(),
                bestDist,
                viaGlass
        );
    }

    private static JsonObject buildCrosshairJson(
            CrosshairEntityHit entityHit,
            CenterRayResult blockHit,
            int range,
            String timeOfDay,
            String weather
    ) {
        JsonObject o = new JsonObject();
        if (entityHit != null) {
            o.addProperty("type", "entity");
            o.addProperty("entity", entityHit.name());
            o.addProperty("entityType", entityHit.entityType());
            o.addProperty("entityUuid", entityHit.uuid());
            o.addProperty("distance", round2(entityHit.distance()));
            o.addProperty("throughGlass", entityHit.throughGlass());
            return o;
        }
        if (blockHit != null && blockHit.hitBlock()) {
            o.addProperty("type", "block");
            o.addProperty("blockId", blockHit.blockId());
            o.addProperty("colorIt", blockHit.colorIt());
            o.addProperty("distance", round2(blockHit.distance()));
            o.addProperty("x", blockHit.x());
            o.addProperty("y", blockHit.y());
            o.addProperty("z", blockHit.z());
            o.addProperty("throughGlass", blockHit.throughGlass());
            if (blockHit.glassBlockId() != null) {
                o.addProperty("windowBlockId", blockHit.glassBlockId());
                o.addProperty("windowDistance", round2(blockHit.glassDistance()));
            }
            return o;
        }
        if (blockHit != null && blockHit.throughGlass() && blockHit.glassBlockId() != null) {
            o.addProperty("type", "window_sky");
            o.addProperty("blockId", blockHit.glassBlockId());
            o.addProperty("colorIt", blockHit.colorIt());
            o.addProperty("distance", round2(blockHit.glassDistance()));
            o.addProperty("x", blockHit.x());
            o.addProperty("y", blockHit.y());
            o.addProperty("z", blockHit.z());
            o.addProperty("throughGlass", true);
            o.addProperty("skyColorIt", describeSkyColorIt(timeOfDay, weather));
            return o;
        }
        o.addProperty("type", "sky");
        o.addProperty("blockId", "minecraft:air");
        o.addProperty("colorIt", describeSkyColorIt(timeOfDay, weather));
        o.addProperty("distance", (double) range);
        o.addProperty("throughGlass", false);
        return o;
    }

    private static List<VisibleEntityHit> collectVisibleEntities(
            OalgoCompanionEntity companion,
            List<Entity> broadphase,
            double eyeX,
            double eyeY,
            double eyeZ,
            float observerYawDeg,
            int range,
            int entRange
    ) {
        if (broadphase == null || broadphase.isEmpty()) {
            return List.of();
        }
        double rangeSq = (double) range * range;
        double horizLimit = entRange + 1.0;
        List<EntityCandidate> candidates = new ArrayList<>(Math.min(32, broadphase.size()));

        // Fast broadphase + forward-hemisphere prefilter BEFORE sorting and expensive hasLineOfSight raycasts.
        for (int i = 0, n = broadphase.size(); i < n; i++) {
            Entity e = broadphase.get(i);
            if (e == companion || !e.isAlive() || e.isRemoved() || e.isInvisible() || e.isSpectator()) {
                continue;
            }
            double dx = e.getX() - eyeX;
            double dz = e.getZ() - eyeZ;
            if (Math.abs(dx) > horizLimit || Math.abs(dz) > horizLimit) {
                continue;
            }
            double dy = e.getEyeY() - eyeY;
            if (Math.abs(dy) > 17.0) {
                continue;
            }
            double distSq = dx * dx + dy * dy + dz * dz;
            if (distSq > rangeSq) {
                continue;
            }
            EntityTypeMeta meta = getEntityTypeMeta(e.getType());
            if (meta.ignoredMarker()) {
                continue;
            }
            // Exclude entities behind Azy's POV BEFORE running line-of-sight checks.
            String relDir = classifyRelativeDirection(observerYawDeg, dx, dz);
            if ("dietro".equals(relDir)) {
                continue;
            }
            candidates.add(new EntityCandidate(e, meta, distSq, relDir));
        }

        if (candidates.isEmpty()) {
            return List.of();
        }
        if (candidates.size() > 1) {
            candidates.sort(ENTITY_CANDIDATE_DIST_COMPARATOR);
        }

        List<VisibleEntityHit> visible = new ArrayList<>(Math.min(MAX_VISIBLE_ENTITIES, candidates.size()));
        for (int i = 0, n = candidates.size(); i < n; i++) {
            EntityCandidate c = candidates.get(i);
            Entity e = c.entity;
            if (!companion.hasLineOfSight(e)) {
                continue;
            }
            boolean isPlayer = e instanceof Player;
            boolean hostile = e instanceof Enemy;
            String cat = isPlayer ? "player" : (hostile ? "hostile" : c.meta.categoryName());
            visible.add(new VisibleEntityHit(
                    e.getStringUUID(),
                    c.meta.typeId(),
                    e.getName().getString(),
                    cat,
                    Math.sqrt(c.distSq),
                    c.relDir,
                    true,
                    hostile,
                    isPlayer
            ));
            if (visible.size() >= MAX_VISIBLE_ENTITIES) {
                break;
            }
        }
        return visible;
    }

    // =========================================================================
    // Low-Level Utility Helpers & Zero-Alloc Semantic Caches
    // =========================================================================

    private static BlockSemantics getBlockSemantics(Block block) {
        BlockSemantics sem = BLOCK_SEMANTICS_CACHE.get(block);
        if (sem != null) {
            return sem;
        }
        Identifier key = BuiltInRegistries.BLOCK.getKey(block);
        String blockId = key != null ? key.toString() : "unknown";
        int flags = 0;
        if (isGlassBlockId(blockId)) {
            flags |= SEM_GLASS;
        } else {
            if (isFoliageOrFlowerBlockId(blockId)) {
                flags |= SEM_FOLIAGE_ID;
            }
            if (CompanionActionExecutor.isModdedLogId(blockId)) {
                flags |= SEM_MODDED_LOG;
            }
            if (CompanionWorldQuery.isStorageTerminalBlockId(blockId)) {
                flags |= SEM_TERMINAL | SEM_STORAGE_ID;
            } else if (isStorageBlockId(blockId)) {
                flags |= SEM_STORAGE_ID;
            }
            if (isMachineBlockId(blockId)) {
                flags |= SEM_MACHINE;
            }
            if (isFurnaceOrWorkstation(blockId)) {
                flags |= SEM_WORKSTATION;
            }
        }
        sem = new BlockSemantics(blockId, flags);
        BLOCK_SEMANTICS_CACHE.putIfAbsent(block, sem);
        return sem;
    }

    private static EntityTypeMeta getEntityTypeMeta(EntityType<?> type) {
        EntityTypeMeta meta = ENTITY_TYPE_CACHE.get(type);
        if (meta != null) {
            return meta;
        }
        Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(type);
        String id = key != null ? key.toString() : "unknown";
        String low = normalizeLowerTrimmed(id);
        boolean ignored = low.contains("mts:builder_")
                || low.endsWith(":marker")
                || low.endsWith(":interaction")
                || low.endsWith("_display")
                || low.endsWith(":area_effect_cloud");
        meta = new EntityTypeMeta(id, ignored, type.getCategory().getName());
        ENTITY_TYPE_CACHE.putIfAbsent(type, meta);
        return meta;
    }

    private static String normalizeLowerTrimmed(String s) {
        int len = s.length();
        int start = 0;
        while (start < len && s.charAt(start) <= ' ') {
            start++;
        }
        int end = len;
        while (end > start && s.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start == end) {
            return "";
        }
        boolean needsLower = false;
        for (int i = start; i < end; i++) {
            char c = s.charAt(i);
            if (c >= 'A' && c <= 'Z') {
                needsLower = true;
                break;
            }
        }
        if (start == 0 && end == len && !needsLower) {
            return s;
        }
        String sub = (start == 0 && end == len) ? s : s.substring(start, end);
        return needsLower ? sub.toLowerCase(Locale.ROOT) : sub;
    }

    private static String describeColor(ServerLevel level, BlockPos pos, BlockState state, String blockId) {
        int rgbHex = 0;
        try {
            rgbHex = state.getMapColor(level, pos).col;
        } catch (Throwable ignored) {
        }
        return CompanionWorldQuery.describeBlockColorIt(blockId, rgbHex);
    }

    private static boolean isContainerBlockEntity(
            ServerLevel level,
            BlockPos pos,
            BlockState state,
            String blockId,
            int blockFlags
    ) {
        if (!state.hasBlockEntity() || (blockFlags & (SEM_WORKSTATION | SEM_MACHINE)) != 0
                || CompanionStorageNetworkBridge.isProtectedNonStorageBlockId(blockId)) {
            return false;
        }
        try {
            BlockEntity be = level.getBlockEntity(pos);
            return be instanceof Container
                    && !CompanionStorageNetworkBridge.isProtectedNonStorageContainer(state, be, blockId);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean isFurnaceOrWorkstation(String blockId) {
        String path = normalizeLowerTrimmed(shortBlockName(blockId));
        return path.equals("furnace") || path.equals("blast_furnace") || path.equals("smoker")
                || path.equals("crafting_table") || path.endsWith("_crafting_table")
                || path.equals("crafting_station") || path.equals("stonecutter")
                || path.equals("smithing_table") || path.equals("anvil")
                || path.equals("grindstone") || path.equals("brewing_stand")
                || path.equals("enchanting_table") || path.equals("loom")
                || path.equals("cartography_table");
    }

    private static boolean canSeeSkyAbove(ServerLevel level, BlockPos.MutableBlockPos auxCursor, int x, int y, int z) {
        auxCursor.set(x, Math.min(level.getMaxY() - 1, y + 1), z);
        return level.isLoaded(auxCursor) && level.canSeeSky(auxCursor);
    }

    static String classifyTimeOfDayIt(long dayTimeMod24000) {
        long t = Math.floorMod(dayTimeMod24000, 24_000L);
        if (t < 1000L) {
            return "alba";
        }
        if (t < 12_000L) {
            return "giorno";
        }
        if (t < 13_500L) {
            return "tramonto";
        }
        return "notte";
    }

    static String classifyWeatherIt(boolean raining, boolean thundering) {
        if (thundering) {
            return "temporale";
        }
        if (raining) {
            return "pioggia";
        }
        return "sereno";
    }

    private static String describeSkyColorIt(String timeOfDay, String weather) {
        if ("notte".equals(timeOfDay)) {
            return "blu scuro/notte";
        }
        if ("temporale".equals(weather) || "pioggia".equals(weather)) {
            return "grigio/nuvoloso";
        }
        if ("alba".equals(timeOfDay) || "tramonto".equals(timeOfDay)) {
            return "arancione/tramonto";
        }
        return "blu/azzurro";
    }

    private static String describeCrosshairIt(JsonObject crosshair) {
        if (crosshair == null) {
            return "";
        }
        String type = JsonUtil.getString(crosshair, "type", "");
        boolean viaGlass = crosshair.has("throughGlass") && crosshair.get("throughGlass").getAsBoolean();
        double dist = crosshair.has("distance") ? crosshair.get("distance").getAsDouble() : 0.0;
        String distStr = dist > 0.0 ? String.format(Locale.ROOT, "%.1fm", dist) : "";

        if ("entity".equals(type)) {
            String ent = JsonUtil.getString(crosshair, "entity", "entità");
            return ent + " (" + distStr + (viaGlass ? ", oltre il vetro)" : ")");
        }
        if ("window_sky".equals(type)) {
            return "cielo attraverso la finestra (" + shortBlockName(JsonUtil.getString(crosshair, "blockId", "glass"))
                    + ", " + distStr + ")";
        }
        if ("sky".equals(type)) {
            return "cielo (" + JsonUtil.getString(crosshair, "colorIt", "blu/azzurro") + ")";
        }
        String blockId = JsonUtil.getString(crosshair, "blockId", "");
        if (blockId.isEmpty()) {
            return "";
        }
        String color = JsonUtil.getString(crosshair, "colorIt", "");
        StringBuilder sb = new StringBuilder(shortBlockName(blockId));
        sb.append(" (");
        if (!color.isEmpty()) {
            sb.append(color).append(", ");
        }
        sb.append(distStr);
        if (viaGlass) {
            sb.append(", oltre la finestra");
        }
        sb.append(')');
        return sb.toString();
    }

    private static List<String> extractTreeColorSummaries(JsonArray arr) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<String> out = new ArrayList<>();
        for (JsonElement el : arr) {
            if (!el.isJsonObject()) {
                continue;
            }
            JsonObject o = el.getAsJsonObject();
            String color = JsonUtil.getString(o, "color", "");
            if (color.isEmpty()) {
                continue;
            }
            String dir = JsonUtil.getString(o, "direction", "davanti");
            double dist = o.has("distance") ? o.get("distance").getAsDouble() : 0.0;
            boolean viaGlass = o.has("throughGlass") && o.get("throughGlass").getAsBoolean();
            StringBuilder sb = new StringBuilder(color).append(" (").append(dir);
            if (dist > 0.0) {
                sb.append(", ").append((int) Math.round(dist)).append('m');
            }
            if (viaGlass) {
                sb.append(", fuori dalla finestra");
            }
            sb.append(')');
            out.add(sb.toString());
        }
        return out;
    }

    private static List<String> extractBlockListSummaries(JsonArray arr, int cap) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<String> out = new ArrayList<>();
        Set<String> seenIds = new LinkedHashSet<>();
        for (JsonElement el : arr) {
            if (out.size() >= cap) {
                break;
            }
            if (!el.isJsonObject()) {
                continue;
            }
            JsonObject o = el.getAsJsonObject();
            String blockId = JsonUtil.getString(o, "blockId", "");
            if (blockId.isEmpty() || !seenIds.add(blockId)) {
                continue;
            }
            String dir = JsonUtil.getString(o, "direction", "davanti");
            double dist = o.has("distance") ? o.get("distance").getAsDouble() : 0.0;
            out.add(shortBlockName(blockId) + " (" + dir + ", " + (int) Math.round(dist) + "m)");
        }
        return out;
    }

    private static List<String> extractEntitySummaries(JsonArray arr, int cap) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<String> out = new ArrayList<>();
        for (JsonElement el : arr) {
            if (out.size() >= cap) {
                break;
            }
            if (!el.isJsonObject()) {
                continue;
            }
            JsonObject o = el.getAsJsonObject();
            String name = JsonUtil.getString(o, "name", "");
            if (name.isEmpty()) {
                continue;
            }
            String dir = JsonUtil.getString(o, "direction", "davanti");
            double dist = o.has("distance") ? o.get("distance").getAsDouble() : 0.0;
            out.add(name + " (" + dir + ", " + String.format(Locale.ROOT, "%.1fm", dist) + ")");
        }
        return out;
    }

    private static String shortBlockName(String id) {
        if (id == null) {
            return "";
        }
        int colon = id.indexOf(':');
        return colon >= 0 && colon + 1 < id.length() ? id.substring(colon + 1) : id;
    }

    private static String joinUpTo(List<String> items, int cap) {
        StringBuilder sb = new StringBuilder();
        int limit = Math.min(cap, items.size());
        for (int i = 0; i < limit; i++) {
            if (i > 0) {
                sb.append(", ");
            }
            sb.append(items.get(i));
        }
        return sb.toString();
    }

    private static double wrapDegrees(double deg) {
        double d = deg % 360.0;
        if (d >= 180.0) {
            d -= 360.0;
        }
        if (d < -180.0) {
            d += 360.0;
        }
        return d;
    }

    private static int clamp(int val, int min, int max) {
        return Math.max(min, Math.min(max, val));
    }

    private static float clampFloat(float val, float min, float max) {
        return Math.max(min, Math.min(max, val));
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }
}
