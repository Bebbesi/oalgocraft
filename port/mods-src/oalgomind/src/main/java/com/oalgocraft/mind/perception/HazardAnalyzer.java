package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.boss.enderdragon.EndCrystal;
import net.minecraft.world.entity.item.FallingBlockEntity;
import net.minecraft.world.entity.item.PrimedTnt;
import net.minecraft.world.entity.monster.Creeper;
import net.minecraft.world.entity.projectile.FireworkRocketEntity;
import net.minecraft.world.entity.projectile.Projectile;
import net.minecraft.world.entity.projectile.hurtingprojectile.DragonFireball;
import net.minecraft.world.entity.projectile.hurtingprojectile.LargeFireball;
import net.minecraft.world.entity.projectile.hurtingprojectile.WitherSkull;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CampfireBlock;
import net.minecraft.world.level.block.Fallable;
import net.minecraft.world.level.block.FallingBlock;
import net.minecraft.world.level.block.PointedDripstoneBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;

/**
 * Real-time environmental hazard detection for MC 26.4 (NeoForge 26.4.0.32-beta).
 * Provides both live ClientLevel scanning for RPCs / SurvivalReflexEngine / SafeMinerTask
 * and pure-logic static evaluation helpers usable from JUnit without booting Minecraft.
 */
public final class HazardAnalyzer {
    private static final HazardAnalyzer INSTANCE = new HazardAnalyzer();

    public static final int DEFAULT_RADIUS_X = 8;
    public static final int DEFAULT_RADIUS_Y = 6;
    public static final int DEFAULT_RADIUS_Z = 8;
    public static final int MAX_RADIUS_X = 16;
    public static final int MAX_RADIUS_Y = 10;
    public static final int MAX_RADIUS_Z = 16;
    public static final int OVERHEAD_CHECK_DEPTH = 3;
    public static final int PLAYER_OVERHEAD_SCAN_DEPTH = 12;
    public static final int UNDERFOOT_CHECK_DEPTH = 16;
    public static final int DROP_HAZARD_THRESHOLD = 4;
    public static final int VOID_DROP_THRESHOLD = 10;
    public static final double FALLING_BLOCK_MAX_HEIGHT = 32.0;
    public static final double PROJECTILE_STD_HIT_RADIUS = 1.45;
    public static final double PROJECTILE_EXPLOSIVE_HIT_RADIUS = 2.75;
    public static final int PROJECTILE_MAX_SIM_TICKS = 60;

    private static final Direction[] ALL_DIRECTIONS = Direction.values();
    private static final int[] HORIZONTAL_OFFSETS_XZ = {1, 0, -1, 0, 0, 1, 0, -1};

    // Packed drop-probe bitflags (zero-alloc return value for measureDropBelow)
    private static final long DROP_AIR_MASK = 0xFFFFL;
    private static final long DROP_FLAG_VOID = 1L << 16;
    private static final long DROP_FLAG_LAVA = 1L << 17;
    private static final long DROP_FLAG_WATER = 1L << 18;

    private static final int MAX_BLOCK_TICK_CACHE_ENTRIES = 128;

    private static final ConcurrentHashMap<Block, BlockHazardMeta> BLOCK_HAZARD_CACHE = new ConcurrentHashMap<>(512);
    private static final ConcurrentHashMap<Fluid, Boolean> LAVA_FLUID_CACHE = new ConcurrentHashMap<>(32);
    private static final ConcurrentHashMap<EntityType<?>, String> ENTITY_TYPE_ID_CACHE = new ConcurrentHashMap<>(128);
    private static final Comparator<RankedHazard> RANKED_HAZARD_BY_DIST_SQ =
            (a, b) -> Double.compare(a.distSq, b.distSq);

    private static final Set<String> BLOCKING_BREAK_CODES = Set.of(
            "IN_LAVA",
            "LAVA_ADJACENT",
            "LAVA_ABOVE",
            "LAVA_BELOW",
            "LAVA_PROXIMITY",
            "WATER_BREACH",
            "WATER_ABOVE",
            "OVERHEAD_GRAVEL",
            "OVERHEAD_SAND",
            "OVERHEAD_ANVIL",
            "OVERHEAD_FALLING_BLOCK",
            "FALLING_ANVIL_IMPACT",
            "FALLING_DRIPSTONE_IMPACT",
            "OVERHEAD_FALLING_FLUID",
            "DRIPSTONE_ABOVE",
            "VOID_BELOW",
            "CLIFF_DROP",
            "UNDERFOOT_DROP",
            "PRIMED_TNT",
            "CREEPER_FUSE",
            "EXPLOSIVE_ENTITY",
            "INCOMING_PROJECTILE",
            "EXPLOSIVE_PROJECTILE"
    );

    // Per-tick caches on the client thread (cleared automatically when tick or level changes)
    private WeakReference<ClientLevel> checkBlockCacheLevelRef;
    private long checkBlockCacheTick = Long.MIN_VALUE;
    private final Long2ObjectOpenHashMap<HazardReport> checkBlockTickCache = new Long2ObjectOpenHashMap<>(32);
    private volatile AreaScanTickCache areaScanTickCache;

    public record CreeperThreat(
            String code,
            double blastRadius,
            boolean insideBlastRadius,
            double estimatedFuseSec,
            boolean imminent
    ) {
    }

    public record ProjectileThreat(
            String code,
            double etaSec,
            int etaTicks,
            double missDistance,
            double speed,
            boolean explosive
    ) {
    }

    public record FallingBlockThreat(
            String code,
            double etaSec,
            double horizontalMiss,
            double fallHeight
    ) {
    }

    public record HazardFlag(
            String code,
            String severity,
            String detail,
            int x,
            int y,
            int z
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("code", code != null ? code : "");
            o.addProperty("severity", severity != null ? severity : "LOW");
            o.addProperty("detail", detail != null ? detail : "");
            o.addProperty("x", x);
            o.addProperty("y", y);
            o.addProperty("z", z);
            return o;
        }
    }

    public record HazardReport(
            boolean safeToBreak,
            int riskScore,
            String riskLevel,
            List<String> reasons,
            List<HazardFlag> flags,
            String recommendation
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("safeToBreak", safeToBreak);
            o.addProperty("riskScore", riskScore);
            o.addProperty("riskLevel", riskLevel != null ? riskLevel : "SAFE");
            o.addProperty("recommendation", recommendation != null ? recommendation : "");
            JsonArray rArr = new JsonArray();
            if (reasons != null) {
                for (String r : reasons) {
                    rArr.add(r);
                }
            }
            o.add("reasons", rArr);
            JsonArray fArr = new JsonArray();
            if (flags != null) {
                for (HazardFlag f : flags) {
                    fArr.add(f.toJson());
                }
            }
            o.add("flags", fArr);
            return o;
        }
    }

    public HazardAnalyzer() {
    }

    public void clearTickCaches() {
        checkBlockCacheLevelRef = null;
        checkBlockCacheTick = Long.MIN_VALUE;
        checkBlockTickCache.clear();
        areaScanTickCache = null;
    }

    public static HazardAnalyzer get() {
        return INSTANCE;
    }

    public static void registerAll() {
        INSTANCE.register();
    }

    public void register() {
        MindContext ctx = MindContext.get();
        ctx.registerService(HazardAnalyzer.class, this);
        ctx.registerRpc("hazard.scan", this::handleScanRpc);
        ctx.registerRpc("hazard.check_block", this::handleCheckBlockRpc);
    }

    private JsonObject handleScanRpc(JsonObject params) {
        int baseRadius = JsonUtil.getInt(params, "radius", -1);
        int rx = JsonUtil.getInt(params, "rx", baseRadius > 0 ? baseRadius : DEFAULT_RADIUS_X);
        int ry = JsonUtil.getInt(params, "ry", baseRadius > 0 ? Math.min(baseRadius, MAX_RADIUS_Y) : DEFAULT_RADIUS_Y);
        int rz = JsonUtil.getInt(params, "rz", baseRadius > 0 ? baseRadius : DEFAULT_RADIUS_Z);
        int maxHazards = clamp(JsonUtil.getInt(params, "maxHazards", 64), 1, 256);
        boolean includeDarkZones = JsonUtil.getBool(params, "includeDarkZones", true);
        return scanArea(rx, ry, rz, maxHazards, includeDarkZones);
    }

    private JsonObject handleCheckBlockRpc(JsonObject params) {
        if (params == null || !params.has("x") || !params.has("y") || !params.has("z")) {
            return JsonUtil.err("MISSING_PARAMS", "hazard.check_block requires integer x, y, z");
        }
        int x = JsonUtil.getInt(params, "x", Integer.MIN_VALUE);
        int y = JsonUtil.getInt(params, "y", Integer.MIN_VALUE);
        int z = JsonUtil.getInt(params, "z", Integer.MIN_VALUE);
        if (x == Integer.MIN_VALUE || y == Integer.MIN_VALUE || z == Integer.MIN_VALUE) {
            return JsonUtil.err("INVALID_PARAMS", "Invalid block coordinates");
        }
        return checkBlockJson(x, y, z);
    }

    // -------------------------------------------------------------------------
    // Pure-logic static helpers (safe to invoke in JUnit without Minecraft)
    // -------------------------------------------------------------------------

    public static int computeRiskScore(Collection<String> hazardCodes) {
        if (hazardCodes == null || hazardCodes.isEmpty()) {
            return 0;
        }
        int total = 0;
        for (String raw : hazardCodes) {
            if (raw == null || raw.isBlank()) {
                continue;
            }
            total += riskWeight(raw.trim().toUpperCase(Locale.ROOT));
        }
        return Math.min(100, total);
    }

    public static int riskWeight(String code) {
        if (code == null) {
            return 0;
        }
        return switch (code.toUpperCase(Locale.ROOT)) {
            case "IN_LAVA", "PRIMED_TNT", "EXPLOSIVE_PROJECTILE" -> 95;
            case "CREEPER_FUSE", "LAVA_ABOVE", "FALLING_ANVIL_IMPACT" -> 90;
            case "VOID_BELOW", "LAVA_BELOW", "EXPLOSIVE_ENTITY", "INCOMING_PROJECTILE", "FALLING_DRIPSTONE_IMPACT" -> 85;
            case "LAVA_ADJACENT" -> 80;
            case "SUFFOCATION_RISK", "OVERHEAD_ANVIL" -> 75;
            case "DROWNING_RISK", "OVERHEAD_FALLING_FLUID" -> 70;
            case "OVERHEAD_GRAVEL", "OVERHEAD_SAND", "OVERHEAD_FALLING_BLOCK", "CREEPER_PROXIMITY" -> 60;
            case "DRIPSTONE_ABOVE", "WATER_ABOVE" -> 55;
            case "WATER_BREACH", "CLIFF_DROP" -> 50;
            case "UNDERFOOT_DROP", "LAVA_PROXIMITY", "VOID_EDGE" -> 45;
            case "FIRE_ADJACENT", "WITHER_ROSE_ADJACENT" -> 40;
            case "FREEZING_RISK" -> 35;
            case "MAGMA_ADJACENT", "POWDER_SNOW_ADJACENT" -> 30;
            case "CAMPFIRE_ADJACENT", "CACTUS_ADJACENT", "PORTAL_ADJACENT" -> 25;
            case "SWEET_BERRY_ADJACENT" -> 15;
            case "DARK_ZONE" -> 10;
            default -> 15;
        };
    }

    public static String riskLevelForScore(int score) {
        if (score >= 80) {
            return "CRITICAL";
        }
        if (score >= 50) {
            return "HIGH";
        }
        if (score >= 25) {
            return "MEDIUM";
        }
        if (score > 0) {
            return "LOW";
        }
        return "SAFE";
    }

    public static String severityForCode(String code) {
        int w = riskWeight(code);
        if (w >= 80) {
            return "CRITICAL";
        }
        if (w >= 50) {
            return "HIGH";
        }
        if (w >= 25) {
            return "MEDIUM";
        }
        return "LOW";
    }

    public static String normalizeBlockId(String rawId) {
        if (rawId == null || rawId.isBlank()) {
            return "";
        }
        String lower = rawId.trim().toLowerCase(Locale.ROOT);
        int bracket = lower.indexOf('[');
        if (bracket >= 0) {
            lower = lower.substring(0, bracket);
        }
        return lower;
    }

    private static String blockPath(String rawId) {
        String id = normalizeBlockId(rawId);
        int colon = id.indexOf(':');
        return colon >= 0 ? id.substring(colon + 1) : id;
    }

    public static boolean isLavaId(String rawId) {
        String path = blockPath(rawId);
        if (path.isEmpty()) {
            return false;
        }
        if (path.equals("lava") || path.equals("flowing_lava") || path.equals("lava_cauldron")
                || path.equals("liquid_lava") || path.equals("blazing_blood") || path.equals("blaze_lava")) {
            return true;
        }
        if ((path.startsWith("molten_") || path.endsWith("_lava"))
                && !path.contains("lamp") && !path.contains("sponge") && !path.contains("brick")
                && !path.contains("stone") && !path.contains("plank") && !path.contains("glass")
                && !path.contains("door") && !path.contains("stairs") && !path.contains("slab")
                && !path.contains("ore") && !path.contains("crystal") && !path.contains("ingot")
                && !path.contains("nugget") && !path.contains("core") && !path.contains("bucket")
                && !path.endsWith("_block")) {
            return true;
        }
        return false;
    }

    /**
     * Pure-Java creeper blast &amp; proximity threat evaluator. Detects BOTH fusing creepers
     * (with blast-radius exposure &amp; remaining fuse seconds) AND non-fusing creepers closing
     * within immediate detonation danger distance (doubled for charged/powered creepers).
     */
    public static CreeperThreat evaluateCreeperHazard(
            double dist,
            boolean powered,
            boolean ignited,
            int swellDir,
            float swelling,
            double closingSpeedBlocksPerTick
    ) {
        if (!Double.isFinite(dist) || dist < 0.0) {
            return null;
        }
        double blastRadius = powered ? 12.0 : 7.0;
        boolean fusing = ignited || swellDir > 0 || swelling > 0.05f;
        if (fusing) {
            double clampedSwell = Math.max(0.0, Math.min(1.0, swelling));
            double remainingSec = Math.max(0.0, (1.0 - clampedSwell) * 1.5);
            return new CreeperThreat("CREEPER_FUSE", blastRadius, dist <= blastRadius, round2(remainingSec), true);
        }
        double proxRadius = powered ? 9.0 : 6.0;
        if (dist <= proxRadius || (dist <= blastRadius && closingSpeedBlocksPerTick >= 0.08)) {
            boolean imminent = dist <= (powered ? 7.5 : 4.5);
            return new CreeperThreat("CREEPER_PROXIMITY", blastRadius, dist <= blastRadius, -1.0, imminent);
        }
        return null;
    }

    /**
     * Pure-Java zero-allocation ballistic &amp; linear incoming projectile threat detector.
     * Uses exact linear CPA for zero-gravity projectiles (fireballs, wither skulls, wind charges)
     * and exact segment-swept gravity+drag stepping for ballistic projectiles (arrows, tridents,
     * potions) so arcing shots and high-speed rounds never tunnel past the player hitbox.
     */
    public static ProjectileThreat evaluateProjectileHazard(
            double px, double py, double pz,
            double vx, double vy, double vz,
            double targetX, double targetY, double targetZ,
            double gravityPerTick,
            double dragPerTick,
            double hitRadius,
            boolean explosive
    ) {
        double vSq = vx * vx + vy * vy + vz * vz;
        if (vSq < 1e-4) {
            return null;
        }
        double dx0 = targetX - px;
        double dy0 = targetY - py;
        double dz0 = targetZ - pz;
        double hitRadiusSq = hitRadius * hitRadius;
        double speed = Math.sqrt(vSq);
        String code = explosive ? "EXPLOSIVE_PROJECTILE" : "INCOMING_PROJECTILE";

        // Fast O(1) analytical linear CPA for straight-flying / zero-gravity projectiles
        if (gravityPerTick <= 1e-6) {
            double rv = dx0 * vx + dy0 * vy + dz0 * vz;
            if (rv <= 0.0) {
                return null;
            }
            double tTicks = rv / vSq;
            if (tTicks < 0.0 || tTicks > PROJECTILE_MAX_SIM_TICKS) {
                return null;
            }
            double mx = dx0 - vx * tTicks;
            double my = dy0 - vy * tTicks;
            double mz = dz0 - vz * tTicks;
            double missSq = mx * mx + my * my + mz * mz;
            if (missSq > hitRadiusSq) {
                return null;
            }
            return new ProjectileThreat(
                    code,
                    round2(tTicks / 20.0),
                    Math.max(1, (int) Math.round(tTicks)),
                    round2(Math.sqrt(missSq)),
                    round3(speed),
                    explosive
            );
        }

        // Quick horizontal reject: if projectile moves horizontally away and is already outside hit radius, bail fast
        double horizDot = dx0 * vx + dz0 * vz;
        double horizDistSq = dx0 * dx0 + dz0 * dz0;
        if (horizDot <= 0.0 && horizDistSq > hitRadiusSq) {
            return null;
        }

        // Segment-swept ballistic simulation (zero heap allocation)
        double curX = px;
        double curY = py;
        double curZ = pz;
        double curVx = vx;
        double curVy = vy;
        double curVz = vz;
        double drag = (dragPerTick > 0.0 && dragPerTick <= 1.0) ? dragPerTick : 0.99;

        for (int tick = 1; tick <= PROJECTILE_MAX_SIM_TICKS; tick++) {
            double nextX = curX + curVx;
            double nextY = curY + curVy;
            double nextZ = curZ + curVz;

            // Closest point on tick segment [cur -> next] to target
            double sx = nextX - curX;
            double sy = nextY - curY;
            double sz = nextZ - curZ;
            double segLenSq = sx * sx + sy * sy + sz * sz;
            double frac = 0.0;
            if (segLenSq > 1e-12) {
                frac = ((targetX - curX) * sx + (targetY - curY) * sy + (targetZ - curZ) * sz) / segLenSq;
                if (frac < 0.0) {
                    frac = 0.0;
                } else if (frac > 1.0) {
                    frac = 1.0;
                }
            }
            double cx = curX + sx * frac - targetX;
            double cy = curY + sy * frac - targetY;
            double cz = curZ + sz * frac - targetZ;
            double missSq = cx * cx + cy * cy + cz * cz;
            if (missSq <= hitRadiusSq) {
                double exactTicks = (tick - 1) + frac;
                return new ProjectileThreat(
                        code,
                        round2(exactTicks / 20.0),
                        Math.max(1, (int) Math.round(exactTicks)),
                        round2(Math.sqrt(missSq)),
                        round3(speed),
                        explosive
                );
            }

            // Early exit once falling well below target elevation
            if (nextY < targetY - hitRadius - 2.0 && curVy <= 0.0) {
                break;
            }
            curX = nextX;
            curY = nextY;
            curZ = nextZ;
            curVx *= drag;
            curVy = curVy * drag - gravityPerTick;
            curVz *= drag;
        }
        return null;
    }

    /**
     * Pure-Java falling-block impact predictor (anvils, dripstone stalactites, gravel, sand)
     * supporting high drops up to {@link #FALLING_BLOCK_MAX_HEIGHT} blocks overhead.
     */
    public static FallingBlockThreat evaluateFallingBlockImpact(
            double fx, double fy, double fz,
            double vx, double vy, double vz,
            double targetX, double targetHeadY, double targetZ,
            String blockId
    ) {
        double fallHeight = fy - targetHeadY;
        if (fallHeight < -0.5 || fallHeight > FALLING_BLOCK_MAX_HEIGHT) {
            return null;
        }
        // Quick horizontal broadphase before stepping physics
        double initHorizSq = (fx - targetX) * (fx - targetX) + (fz - targetZ) * (fz - targetZ);
        if (initHorizSq > 16.0 && (vx * vx + vz * vz) < 1e-4) {
            return null;
        }

        double x = fx;
        double y = fy;
        double z = fz;
        double curVx = vx;
        double curVy = vy;
        double curVz = vz;

        int hitTick = -1;
        for (int tick = 0; tick <= PROJECTILE_MAX_SIM_TICKS; tick++) {
            if (y <= targetHeadY + 0.5) {
                hitTick = tick;
                break;
            }
            curVy = curVy * 0.98 - 0.04;
            curVx *= 0.98;
            curVz *= 0.98;
            x += curVx;
            y += curVy;
            z += curVz;
        }
        if (hitTick < 0) {
            return null;
        }
        double horizMiss = Math.hypot(x - targetX, z - targetZ);
        if (horizMiss > 1.35) {
            return null;
        }

        String path = blockPath(blockId);
        String code;
        if (isAnvilId(path)) {
            code = "FALLING_ANVIL_IMPACT";
        } else if ("pointed_dripstone".equals(path)) {
            code = "FALLING_DRIPSTONE_IMPACT";
        } else {
            code = "OVERHEAD_FALLING_BLOCK";
        }
        return new FallingBlockThreat(code, round2(hitTick / 20.0), round2(horizMiss), round2(Math.max(0.0, fallHeight)));
    }

    /**
     * Pure-Java void / cliff / thin-floor / lava-below hazard evaluator.
     */
    public static List<String> evaluateVoidAndDropRisk(
            int originY,
            int minY,
            int dropAir,
            boolean hitVoidBottom,
            boolean fluidBelowIsLava,
            int floorThickness,
            int subFloorDropAir,
            boolean subFloorVoidOrLava,
            int maxAdjacentEdgeDrop,
            boolean adjacentEdgeVoidOrLava
    ) {
        List<String> codes = new ArrayList<>(3);
        boolean flaggedVoid = false;
        if (dropAir >= DROP_HAZARD_THRESHOLD || hitVoidBottom) {
            if (hitVoidBottom || fluidBelowIsLava || dropAir >= VOID_DROP_THRESHOLD) {
                codes.add("VOID_BELOW");
                flaggedVoid = true;
            } else {
                codes.add("CLIFF_DROP");
            }
        } else if (fluidBelowIsLava) {
            codes.add("LAVA_BELOW");
        } else if (floorThickness == 1 && (subFloorVoidOrLava || subFloorDropAir >= VOID_DROP_THRESHOLD)) {
            if (originY <= minY + 4 && subFloorVoidOrLava) {
                codes.add("VOID_BELOW");
                flaggedVoid = true;
            } else {
                codes.add("UNDERFOOT_DROP");
            }
        }
        if (!flaggedVoid && (adjacentEdgeVoidOrLava || maxAdjacentEdgeDrop >= VOID_DROP_THRESHOLD)) {
            codes.add("VOID_EDGE");
        }
        return codes;
    }

    public static boolean isWaterId(String rawId) {
        String path = blockPath(rawId);
        return path.equals("water") || path.equals("flowing_water") || path.equals("bubble_column");
    }

    public static boolean isGravelId(String rawId) {
        String path = blockPath(rawId);
        return path.equals("gravel") || path.equals("suspicious_gravel");
    }

    public static boolean isSandId(String rawId) {
        String path = blockPath(rawId);
        return path.equals("sand") || path.equals("red_sand") || path.equals("suspicious_sand");
    }

    public static boolean isAnvilId(String rawId) {
        String path = blockPath(rawId);
        return path.equals("anvil") || path.equals("chipped_anvil") || path.equals("damaged_anvil");
    }

    public static boolean isFallingBlockId(String rawId) {
        String path = blockPath(rawId);
        return isGravelId(path)
                || isSandId(path)
                || isAnvilId(path)
                || path.endsWith("_concrete_powder")
                || path.equals("dragon_egg");
    }

    public static HazardReport evaluateBreakRisk(
            String targetBlockId,
            List<String> adjacentFaceIds,
            List<String> overheadIds,
            int dropDepthBelow,
            boolean fluidBelowIsLava,
            int blockLight
    ) {
        return evaluateBreakRisk(targetBlockId, adjacentFaceIds, overheadIds,
                false, dropDepthBelow, fluidBelowIsLava, blockLight);
    }

    public static HazardReport evaluateBreakRisk(
            String targetBlockId,
            List<String> adjacentFaceIds,
            List<String> overheadIds,
            boolean overheadFallingFluid,
            int dropDepthBelow,
            boolean fluidBelowIsLava,
            int blockLight
    ) {
        Set<String> reasonSet = new LinkedHashSet<>();
        List<HazardFlag> flags = new ArrayList<>();

        String targetPath = blockPath(targetBlockId);
        if (isLavaId(targetPath)) {
            addReason(reasonSet, flags, "IN_LAVA", "Target block is lava: " + targetBlockId, 0, 0, 0);
        }

        if (adjacentFaceIds != null) {
            for (int i = 0; i < adjacentFaceIds.size(); i++) {
                String id = adjacentFaceIds.get(i);
                String path = blockPath(id);
                if (path.isEmpty() || path.equals("air") || path.equals("cave_air") || path.equals("void_air")) {
                    continue;
                }
                if (isLavaId(path)) {
                    addReason(reasonSet, flags, "LAVA_ADJACENT", "Adjacent lava block: " + id, 0, 0, 0);
                } else if (isWaterId(path)) {
                    addReason(reasonSet, flags, "WATER_BREACH", "Adjacent water block: " + id, 0, 0, 0);
                } else if (path.equals("fire") || path.equals("soul_fire")) {
                    addReason(reasonSet, flags, "FIRE_ADJACENT", "Adjacent fire: " + id, 0, 0, 0);
                } else if (path.equals("magma_block")) {
                    addReason(reasonSet, flags, "MAGMA_ADJACENT", "Adjacent magma block", 0, 0, 0);
                } else if (path.equals("cactus")) {
                    addReason(reasonSet, flags, "CACTUS_ADJACENT", "Adjacent cactus", 0, 0, 0);
                } else if (path.equals("powder_snow")) {
                    addReason(reasonSet, flags, "POWDER_SNOW_ADJACENT", "Adjacent powder snow", 0, 0, 0);
                } else if (path.equals("wither_rose")) {
                    addReason(reasonSet, flags, "WITHER_ROSE_ADJACENT", "Adjacent wither rose", 0, 0, 0);
                } else if (path.equals("campfire") || path.equals("soul_campfire")) {
                    addReason(reasonSet, flags, "CAMPFIRE_ADJACENT", "Adjacent campfire: " + id, 0, 0, 0);
                } else if (path.equals("sweet_berry_bush")) {
                    addReason(reasonSet, flags, "SWEET_BERRY_ADJACENT", "Adjacent sweet berry bush", 0, 0, 0);
                } else if (path.equals("nether_portal") || path.equals("end_portal")) {
                    addReason(reasonSet, flags, "PORTAL_ADJACENT", "Adjacent portal: " + id, 0, 0, 0);
                }
            }
        }

        if (overheadFallingFluid) {
            addReason(reasonSet, flags, "OVERHEAD_FALLING_FLUID", "Falling fluid detected overhead", 0, 1, 0);
        }

        if (overheadIds != null) {
            for (int i = 0; i < overheadIds.size(); i++) {
                String id = overheadIds.get(i);
                String path = blockPath(id);
                if (path.isEmpty() || path.equals("air") || path.equals("cave_air") || path.equals("void_air")) {
                    continue;
                }
                int dy = i + 1;
                if (isLavaId(path)) {
                    addReason(reasonSet, flags, "LAVA_ABOVE", "Lava " + dy + " block(s) above", 0, dy, 0);
                } else if (isWaterId(path)) {
                    addReason(reasonSet, flags, "WATER_ABOVE", "Water " + dy + " block(s) above", 0, dy, 0);
                } else if (isGravelId(path)) {
                    addReason(reasonSet, flags, "OVERHEAD_GRAVEL", "Gravel " + dy + " block(s) above: " + id, 0, dy, 0);
                } else if (isSandId(path)) {
                    addReason(reasonSet, flags, "OVERHEAD_SAND", "Sand " + dy + " block(s) above: " + id, 0, dy, 0);
                } else if (isAnvilId(path)) {
                    addReason(reasonSet, flags, "OVERHEAD_ANVIL", "Anvil " + dy + " block(s) above: " + id, 0, dy, 0);
                } else if (isFallingBlockId(path)) {
                    addReason(reasonSet, flags, "OVERHEAD_FALLING_BLOCK", "Falling block " + dy + " above: " + id, 0, dy, 0);
                } else if (path.equals("pointed_dripstone")) {
                    addReason(reasonSet, flags, "DRIPSTONE_ABOVE", "Pointed dripstone " + dy + " above", 0, dy, 0);
                }
            }
        }

        if (dropDepthBelow >= DROP_HAZARD_THRESHOLD) {
            if (fluidBelowIsLava || dropDepthBelow >= VOID_DROP_THRESHOLD) {
                addReason(reasonSet, flags, "VOID_BELOW",
                        (fluidBelowIsLava ? "Drop into lava (" : "Deep void/cave drop (")
                                + dropDepthBelow + " blocks)",
                        0, -dropDepthBelow, 0);
            } else {
                addReason(reasonSet, flags, "CLIFF_DROP",
                        "Open drop below (" + dropDepthBelow + " blocks)",
                        0, -dropDepthBelow, 0);
            }
        } else if (fluidBelowIsLava) {
            addReason(reasonSet, flags, "LAVA_BELOW",
                    "Lava below floor (" + dropDepthBelow + " air block(s))",
                    0, -Math.max(1, dropDepthBelow + 1), 0);
        }

        if (blockLight <= 0) {
            addReason(reasonSet, flags, "DARK_ZONE", "Unlit block light (" + blockLight + ")", 0, 0, 0);
        }

        List<String> reasons = List.copyOf(reasonSet);
        int score = computeRiskScore(reasons);
        boolean blocking = false;
        for (String code : reasons) {
            if (BLOCKING_BREAK_CODES.contains(code)) {
                blocking = true;
                break;
            }
        }
        boolean safeToBreak = !blocking && score < 50;
        String level = riskLevelForScore(score);
        String recommendation = recommendAction(reasons, safeToBreak);
        return new HazardReport(safeToBreak, score, level, reasons, List.copyOf(flags), recommendation);
    }

    private static String recommendAction(List<String> reasons, boolean safeToBreak) {
        if (safeToBreak) {
            return reasons.contains("DARK_ZONE") ? "SAFE_PLACE_TORCH" : "SAFE_TO_BREAK";
        }
        if (reasons.contains("LAVA_ABOVE") || reasons.contains("LAVA_ADJACENT")
                || reasons.contains("LAVA_BELOW") || reasons.contains("IN_LAVA")) {
            return "SEAL_LAVA_FIRST";
        }
        if (reasons.contains("OVERHEAD_GRAVEL") || reasons.contains("OVERHEAD_SAND")
                || reasons.contains("OVERHEAD_ANVIL") || reasons.contains("OVERHEAD_FALLING_BLOCK")
                || reasons.contains("FALLING_ANVIL_IMPACT") || reasons.contains("FALLING_DRIPSTONE_IMPACT")
                || reasons.contains("DRIPSTONE_ABOVE")) {
            return "SUPPORT_OR_CLEAR_OVERHEAD";
        }
        if (reasons.contains("OVERHEAD_FALLING_FLUID") || reasons.contains("WATER_ABOVE")
                || reasons.contains("WATER_BREACH")) {
            return "PLUG_FLUID_SOURCE";
        }
        if (reasons.contains("VOID_BELOW") || reasons.contains("CLIFF_DROP") || reasons.contains("UNDERFOOT_DROP")) {
            return "ABORT_OR_BRIDGE_FLOOR";
        }
        return "ABORT_UNSAFE";
    }

    private static void addReason(Set<String> reasons, List<HazardFlag> flags,
                                  String code, String detail, int x, int y, int z) {
        reasons.add(code);
        flags.add(new HazardFlag(code, severityForCode(code), detail, x, y, z));
    }

    // -------------------------------------------------------------------------
    // Live MC 26.4 inspection
    // -------------------------------------------------------------------------

    @SuppressWarnings("deprecation")
    public HazardReport checkBlock(ClientLevel level, BlockPos pos) {
        if (level == null || pos == null || !level.isInWorldBounds(pos) || !level.isLoaded(pos)) {
            return new HazardReport(false, 50, "HIGH",
                    List.of("UNLOADED_CHUNK"),
                    List.of(new HazardFlag("UNLOADED_CHUNK", "HIGH", "Block outside loaded bounds",
                            pos != null ? pos.getX() : 0, pos != null ? pos.getY() : 0, pos != null ? pos.getZ() : 0)),
                    "WAIT_FOR_CHUNK");
        }

        // Per-tick immutable report cache (O(1) zero-alloc on repeated same-tick queries)
        long gameTime = level.getGameTime();
        long packedPos = pos.asLong();
        if (checkBlockCacheLevelRef != null
                && checkBlockCacheLevelRef.get() == level
                && checkBlockCacheTick == gameTime) {
            HazardReport cached = checkBlockTickCache.get(packedPos);
            if (cached != null) {
                return cached;
            }
        } else {
            checkBlockCacheLevelRef = new WeakReference<>(level);
            checkBlockCacheTick = gameTime;
            checkBlockTickCache.clear();
        }

        int px = pos.getX();
        int py = pos.getY();
        int pz = pos.getZ();

        BlockState targetState = level.getBlockState(pos);
        String targetId = blockId(targetState);
        Set<String> reasonSet = new LinkedHashSet<>();
        List<HazardFlag> flags = new ArrayList<>();

        if (isLavaState(targetState)) {
            addReason(reasonSet, flags, "IN_LAVA", "Target block is lava: " + targetId, px, py, pz);
        }

        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int i = 0; i < ALL_DIRECTIONS.length; i++) {
            Direction dir = ALL_DIRECTIONS[i];
            cursor.set(px + dir.getStepX(), py + dir.getStepY(), pz + dir.getStepZ());
            if (!level.isInWorldBounds(cursor) || !level.isLoaded(cursor)) {
                continue;
            }
            BlockState adj = level.getBlockState(cursor);
            String adjCode = classifyAdjacentHazardCode(adj);
            if (adjCode != null) {
                addReason(reasonSet, flags, adjCode,
                        dir.getName() + ": " + blockId(adj),
                        cursor.getX(), cursor.getY(), cursor.getZ());
            }
        }

        int maxY = level.getMaxY();
        boolean directlyAbovePassable = false;
        for (int dy = 1; dy <= OVERHEAD_CHECK_DEPTH; dy++) {
            int y = py + dy;
            if (y > maxY) {
                break;
            }
            cursor.set(px, y, pz);
            if (!level.isLoaded(cursor)) {
                break;
            }
            BlockState above = level.getBlockState(cursor);
            FluidState aboveFluid = above.getFluidState();
            if (!aboveFluid.isEmpty()) {
                if (isLavaFluid(aboveFluid)) {
                    addReason(reasonSet, flags, "LAVA_ABOVE", "Lava " + dy + " above",
                            cursor.getX(), cursor.getY(), cursor.getZ());
                } else if (aboveFluid.is(FluidTags.WATER)) {
                    addReason(reasonSet, flags, "WATER_ABOVE", "Water " + dy + " above",
                            cursor.getX(), cursor.getY(), cursor.getZ());
                }
                if (aboveFluid.isFalling()) {
                    addReason(reasonSet, flags, "OVERHEAD_FALLING_FLUID",
                            "Falling fluid " + dy + " above: " + blockId(above),
                            cursor.getX(), cursor.getY(), cursor.getZ());
                }
            }
            String fallCode = classifyOverheadFallingBlock(above);
            if (fallCode != null) {
                addReason(reasonSet, flags, fallCode,
                        blockId(above) + " " + dy + " block(s) above",
                        cursor.getX(), cursor.getY(), cursor.getZ());
            }
            if (dy == 1 && (above.isAir() || (!isSolidSupport(level, cursor, above) && aboveFluid.isEmpty()))) {
                directlyAbovePassable = true;
            }
            if (!above.isAir() && aboveFluid.isEmpty() && fallCode == null && isSolidSupport(level, cursor, above)) {
                // Solid non-falling roof stops any higher falling blocks or fluids from cascading down.
                break;
            }
        }

        // Sharper lava breach check: if (x, y+1, z) is open air/passable, lava resting on an adjacent ledge at y+1 can pour in.
        if (directlyAbovePassable && py + 1 <= maxY) {
            for (int i = 0; i < HORIZONTAL_OFFSETS_XZ.length; i += 2) {
                cursor.set(px + HORIZONTAL_OFFSETS_XZ[i], py + 1, pz + HORIZONTAL_OFFSETS_XZ[i + 1]);
                if (!level.isLoaded(cursor)) {
                    continue;
                }
                BlockState ledge = level.getBlockState(cursor);
                if (isLavaState(ledge)) {
                    addReason(reasonSet, flags, "LAVA_ABOVE",
                            "Lava ledge diagonally above (" + blockId(ledge) + ")",
                            cursor.getX(), cursor.getY(), cursor.getZ());
                    break;
                }
            }
        }

        int minY = level.getMinY();
        long dropPacked = measureDropBelow(level, px, py, pz, UNDERFOOT_CHECK_DEPTH, cursor);
        int dropAir = (int) (dropPacked & DROP_AIR_MASK);
        boolean fluidBelowIsLava = (dropPacked & DROP_FLAG_LAVA) != 0L;
        boolean hitVoidBottom = (dropPacked & DROP_FLAG_VOID) != 0L;

        if (dropAir >= DROP_HAZARD_THRESHOLD || hitVoidBottom) {
            if (fluidBelowIsLava || hitVoidBottom || dropAir >= VOID_DROP_THRESHOLD) {
                addReason(reasonSet, flags, "VOID_BELOW",
                        hitVoidBottom ? "Drop into void below world minY"
                                : (fluidBelowIsLava ? "Drop into lava (" + dropAir + " air blocks)"
                                : "Deep cave/void drop (" + dropAir + " blocks)"),
                        px, Math.max(minY, py - dropAir), pz);
            } else {
                addReason(reasonSet, flags, "CLIFF_DROP",
                        "Cliff/cave drop (" + dropAir + " air blocks below)",
                        px, py - dropAir, pz);
            }
        } else if (fluidBelowIsLava) {
            addReason(reasonSet, flags, "LAVA_BELOW",
                    "Lava below block (" + dropAir + " air block(s))",
                    px, py - Math.max(1, dropAir + 1), pz);
        }

        int blockLight = level.getBrightness(LightLayer.BLOCK, pos);
        if (blockLight <= 0) {
            addReason(reasonSet, flags, "DARK_ZONE", "Block light is 0", px, py, pz);
        }

        List<String> reasons = List.copyOf(reasonSet);
        int score = computeRiskScore(reasons);
        boolean blocking = false;
        for (int i = 0, n = reasons.size(); i < n; i++) {
            if (BLOCKING_BREAK_CODES.contains(reasons.get(i))) {
                blocking = true;
                break;
            }
        }
        boolean safe = !blocking && score < 50;
        HazardReport report = new HazardReport(safe, score, riskLevelForScore(score), reasons, List.copyOf(flags),
                recommendAction(reasons, safe));
        if (checkBlockTickCache.size() < MAX_BLOCK_TICK_CACHE_ENTRIES) {
            checkBlockTickCache.put(packedPos, report);
        }
        return report;
    }

    public JsonObject checkBlockJson(int x, int y, int z) {
        Minecraft mc = safeMinecraft();
        if (mc == null) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client instance unavailable");
        }
        return runOnMainThread(mc, () -> {
            ClientLevel level = mc.level;
            LocalPlayer player = mc.player;
            if (level == null || player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not currently in a world");
            }
            BlockPos pos = new BlockPos(x, y, z);
            BlockState state = level.isInWorldBounds(pos) && level.isLoaded(pos) ? level.getBlockState(pos) : null;
            HazardReport report = checkBlock(level, pos);
            JsonObject out = JsonUtil.ok();
            out.addProperty("x", x);
            out.addProperty("y", y);
            out.addProperty("z", z);
            out.addProperty("blockId", state != null ? blockId(state) : "");
            out.addProperty("blockLight", state != null ? level.getBrightness(LightLayer.BLOCK, pos) : -1);
            out.addProperty("skyLight", state != null ? level.getBrightness(LightLayer.SKY, pos) : -1);
            out.add("report", report.toJson());
            // Flatten convenience fields for callers checking top-level safeToBreak / riskScore
            out.addProperty("safeToBreak", report.safeToBreak());
            out.addProperty("riskScore", report.riskScore());
            out.addProperty("riskLevel", report.riskLevel());
            return out;
        });
    }

    @SuppressWarnings("deprecation")
    public JsonObject scanArea(int radiusX, int radiusY, int radiusZ, int maxHazards, boolean includeDarkZones) {
        Minecraft mc = safeMinecraft();
        if (mc == null) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client instance unavailable");
        }
        int rx = clamp(radiusX, 1, MAX_RADIUS_X);
        int ry = clamp(radiusY, 1, MAX_RADIUS_Y);
        int rz = clamp(radiusZ, 1, MAX_RADIUS_Z);
        int cap = clamp(maxHazards, 1, 256);

        return runOnMainThread(mc, () -> {
            ClientLevel level = mc.level;
            LocalPlayer player = mc.player;
            if (level == null || player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not currently in a world");
            }

            BlockPos feet = player.blockPosition();
            int fx = feet.getX();
            int fy = feet.getY();
            int fz = feet.getZ();
            int headY = fy + 1;
            long gameTime = level.getGameTime();
            int playerId = player.getId();
            boolean inLava = player.isInLava();
            boolean onFire = player.isOnFire();
            boolean freezing = player.isFreezing();
            boolean inWaterHead = player.isEyeInFluid(FluidTags.WATER) || player.isUnderWater();
            int air = player.getAirSupply();
            int maxAir = Math.max(1, player.getMaxAirSupply());

            AreaScanTickCache cachedArea = areaScanTickCache;
            if (cachedArea != null && cachedArea.matches(
                    level, gameTime, playerId, fx, fy, fz, rx, ry, rz, cap, includeDarkZones,
                    inLava, onFire, freezing, inWaterHead, air)) {
                return cachedArea.result.deepCopy();
            }

            int minY = level.getMinY();
            int maxY = level.getMaxY();

            Set<String> overallReasons = new LinkedHashSet<>();
            List<HazardFlag> immediateFlags = new ArrayList<>();
            Map<String, Integer> countsByType = new LinkedHashMap<>();
            List<RankedHazard> found = new ArrayList<>();
            List<int[]> darkZoneSamples = new ArrayList<>();
            int darkZoneCount = 0;

            BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
            BlockPos.MutableBlockPos auxCursor = new BlockPos.MutableBlockPos();

            // Player self-state hazards
            if (inLava) {
                addReason(overallReasons, immediateFlags, "IN_LAVA", "Player is inside lava", fx, fy, fz);
                increment(countsByType, "IN_LAVA");
            }
            if (onFire) {
                addReason(overallReasons, immediateFlags, "FIRE_ADJACENT", "Player is burning", fx, fy, fz);
                increment(countsByType, "FIRE_ADJACENT");
            }
            if (freezing) {
                addReason(overallReasons, immediateFlags, "FREEZING_RISK", "Player is freezing in powder snow", fx, fy, fz);
                increment(countsByType, "FREEZING_RISK");
            }
            if (inWaterHead && air < Math.min(120, maxAir / 2)) {
                addReason(overallReasons, immediateFlags, "DROWNING_RISK",
                        "Underwater with air " + air + "/" + maxAir, fx, headY, fz);
                increment(countsByType, "DROWNING_RISK");
            }
            cursor.set(fx, headY, fz);
            if (level.isInWorldBounds(cursor) && level.isLoaded(cursor)) {
                BlockState headState = level.getBlockState(cursor);
                if (headState.isSuffocating(level, cursor) || headState.is(BlockTags.CAUSES_SUFFOCATION)) {
                    addReason(overallReasons, immediateFlags, "SUFFOCATION_RISK",
                            "Head inside suffocating block: " + blockId(headState), fx, headY, fz);
                    increment(countsByType, "SUFFOCATION_RISK");
                }
            }

            // 6-face adjacency around player feet & head (zero array clones, single getBlockState per neighbor)
            for (int bodyOffset = 0; bodyOffset <= 1; bodyOffset++) {
                int by = fy + bodyOffset;
                for (int i = 0; i < ALL_DIRECTIONS.length; i++) {
                    Direction dir = ALL_DIRECTIONS[i];
                    cursor.set(fx + dir.getStepX(), by + dir.getStepY(), fz + dir.getStepZ());
                    if (!level.isInWorldBounds(cursor) || !level.isLoaded(cursor)) {
                        continue;
                    }
                    BlockState adjState = level.getBlockState(cursor);
                    String code = classifyAdjacentHazardCode(adjState);
                    if (code != null && !code.equals("WATER_BREACH")) {
                        addReason(overallReasons, immediateFlags, code,
                                dir.getName() + " of player: " + blockId(adjState),
                                cursor.getX(), cursor.getY(), cursor.getZ());
                    }
                }
            }

            // Overhead falling blocks, hanging stalactites & falling fluids up to 12 blocks above player head
            for (int dy = 1; dy <= PLAYER_OVERHEAD_SCAN_DEPTH; dy++) {
                int y = headY + dy;
                if (y > maxY) {
                    break;
                }
                cursor.set(fx, y, fz);
                if (!level.isLoaded(cursor)) {
                    break;
                }
                BlockState above = level.getBlockState(cursor);
                FluidState aboveFluid = above.getFluidState();
                if (!aboveFluid.isEmpty() && (aboveFluid.isFalling() || isLavaFluid(aboveFluid))) {
                    String c = isLavaFluid(aboveFluid) ? "LAVA_ABOVE" : "OVERHEAD_FALLING_FLUID";
                    addReason(overallReasons, immediateFlags, c,
                            blockId(above) + " " + dy + " above head",
                            cursor.getX(), cursor.getY(), cursor.getZ());
                    increment(countsByType, c);
                }
                String fallCode = classifyOverheadFallingBlock(above);
                if (fallCode != null) {
                    addReason(overallReasons, immediateFlags, fallCode,
                            blockId(above) + " " + dy + " above head",
                            cursor.getX(), cursor.getY(), cursor.getZ());
                    increment(countsByType, fallCode);
                }
                if (!above.isAir() && aboveFluid.isEmpty() && fallCode == null && isSolidSupport(level, cursor, above)) {
                    break;
                }
            }

            // Sharper underfoot drop, lava-below, thin-floor void, and cardinal cliff/void edge checks
            long dropPacked = measureDropBelow(level, fx, fy, fz, UNDERFOOT_CHECK_DEPTH, cursor);
            int dropUnderFeet = (int) (dropPacked & DROP_AIR_MASK);
            boolean hitVoidUnderFeet = (dropPacked & DROP_FLAG_VOID) != 0L;
            boolean lavaUnderFeet = (dropPacked & DROP_FLAG_LAVA) != 0L;

            int floorThickness = 0;
            int subFloorDropAir = 0;
            boolean subFloorVoidOrLava = false;
            boolean waterUnderFeet = (dropPacked & DROP_FLAG_WATER) != 0L;
            if (dropUnderFeet == 0 && !hitVoidUnderFeet && !lavaUnderFeet && !waterUnderFeet && fy - 1 >= minY) {
                // Standing on solid floor at fy - 1: check if it's a 1-block-thin bridge over void or lava!
                floorThickness = 1;
                long subPacked = measureDropBelow(level, fx, fy - 1, fz, UNDERFOOT_CHECK_DEPTH, cursor);
                subFloorDropAir = (int) (subPacked & DROP_AIR_MASK);
                subFloorVoidOrLava = (subPacked & (DROP_FLAG_VOID | DROP_FLAG_LAVA)) != 0L;
            }

            int maxAdjEdgeDrop = 0;
            boolean adjEdgeVoidOrLava = false;
            int edgeX = fx;
            int edgeZ = fz;
            for (int i = 0; i < HORIZONTAL_OFFSETS_XZ.length; i += 2) {
                int nx = fx + HORIZONTAL_OFFSETS_XZ[i];
                int nz = fz + HORIZONTAL_OFFSETS_XZ[i + 1];
                cursor.set(nx, fy, nz);
                if (!level.isLoaded(cursor)) {
                    continue;
                }
                if (isSolidSupport(level, cursor, level.getBlockState(cursor))) {
                    continue;
                }
                long edgePacked = measureDropBelow(level, nx, fy, nz, UNDERFOOT_CHECK_DEPTH, cursor);
                int edgeDrop = (int) (edgePacked & DROP_AIR_MASK);
                boolean edgeDangerous = (edgePacked & (DROP_FLAG_VOID | DROP_FLAG_LAVA)) != 0L;
                if (edgeDangerous || edgeDrop > maxAdjEdgeDrop) {
                    if (edgeDangerous && !adjEdgeVoidOrLava) {
                        adjEdgeVoidOrLava = true;
                        edgeX = nx;
                        edgeZ = nz;
                    }
                    if (edgeDrop > maxAdjEdgeDrop) {
                        maxAdjEdgeDrop = edgeDrop;
                        if (!adjEdgeVoidOrLava) {
                            edgeX = nx;
                            edgeZ = nz;
                        }
                    }
                }
            }

            List<String> voidCodes = evaluateVoidAndDropRisk(
                    fy, minY, dropUnderFeet, hitVoidUnderFeet, lavaUnderFeet,
                    floorThickness, subFloorDropAir, subFloorVoidOrLava,
                    maxAdjEdgeDrop, adjEdgeVoidOrLava
            );
            for (int i = 0, n = voidCodes.size(); i < n; i++) {
                String vc = voidCodes.get(i);
                int vx = "VOID_EDGE".equals(vc) ? edgeX : fx;
                int vz = "VOID_EDGE".equals(vc) ? edgeZ : fz;
                int vy = "VOID_EDGE".equals(vc) ? Math.max(minY, fy - Math.max(1, maxAdjEdgeDrop))
                        : ("UNDERFOOT_DROP".equals(vc) ? Math.max(minY, fy - 1 - subFloorDropAir)
                        : Math.max(minY, fy - Math.max(1, dropUnderFeet)));
                String detail = switch (vc) {
                    case "VOID_BELOW" -> hitVoidUnderFeet
                            ? "Drop into void below world minY"
                            : (lavaUnderFeet ? "Drop into lava (" + dropUnderFeet + " air blocks)"
                            : dropUnderFeet + " air blocks under player feet");
                    case "LAVA_BELOW" -> "Lava directly below player (" + dropUnderFeet + " air block(s))";
                    case "UNDERFOOT_DROP" -> subFloorVoidOrLava
                            ? "1-block thin floor directly above void/lava (" + subFloorDropAir + " blocks)"
                            : "1-block thin floor above " + subFloorDropAir + "-block drop";
                    case "VOID_EDGE" -> adjEdgeVoidOrLava
                            ? "Adjacent step leads into void/lava (" + maxAdjEdgeDrop + " blocks)"
                            : "Adjacent step leads to " + maxAdjEdgeDrop + "-block drop";
                    default -> dropUnderFeet + " air blocks under player feet";
                };
                addReason(overallReasons, immediateFlags, vc, detail, vx, vy, vz);
                increment(countsByType, vc);
            }

            // Direct chunk-section area voxel scan (cached LevelChunk + empty-section fast skip)
            double px = fx + 0.5;
            double py = fy + 0.5;
            double pz = fz + 0.5;
            int yStart = Math.max(minY, fy - ry);
            int yEnd = Math.min(maxY, fy + ry);
            int minChunkX = (fx - rx) >> 4;
            int maxChunkX = (fx + rx) >> 4;
            int minChunkZ = (fz - rz) >> 4;
            int maxChunkZ = (fz + rz) >> 4;
            int xMin = fx - rx;
            int xMax = fx + rx;
            int zMin = fz - rz;
            int zMax = fz + rz;

            var chunkSource = level.getChunkSource();
            for (int cx = minChunkX; cx <= maxChunkX; cx++) {
                int bx0 = Math.max(xMin, cx << 4);
                int bx1 = Math.min(xMax, (cx << 4) + 15);
                for (int cz = minChunkZ; cz <= maxChunkZ; cz++) {
                    LevelChunk chunk = chunkSource.getChunkNow(cx, cz);
                    if (chunk == null) {
                        continue;
                    }
                    LevelChunkSection[] sections = chunk.getSections();
                    int bz0 = Math.max(zMin, cz << 4);
                    int bz1 = Math.min(zMax, (cz << 4) + 15);

                    int secStart = Math.max(0, chunk.getSectionIndex(yStart));
                    int secEnd = Math.min(sections.length - 1, chunk.getSectionIndex(yEnd));

                    for (int si = secStart; si <= secEnd; si++) {
                        LevelChunkSection sec = sections[si];
                        boolean onlyAir = (sec == null || sec.hasOnlyAir());
                        if (onlyAir && !includeDarkZones) {
                            continue;
                        }
                        int secBaseY = chunk.getMinY() + (si << 4);
                        int sy0 = Math.max(yStart, secBaseY);
                        int sy1 = Math.min(yEnd, secBaseY + 15);

                        for (int x = bx0; x <= bx1; x++) {
                            int lx = x & 15;
                            double dx = x + 0.5 - px;
                            double dxSq = dx * dx;
                            for (int z = bz0; z <= bz1; z++) {
                                int lz = z & 15;
                                double dz = z + 0.5 - pz;
                                double dxzSq = dxSq + dz * dz;
                                for (int y = sy0; y <= sy1; y++) {
                                    BlockState st = onlyAir ? Blocks.AIR.defaultBlockState()
                                            : sec.getBlockState(lx, y & 15, lz);
                                    if (st.isAir()) {
                                        if (includeDarkZones && y > minY) {
                                            cursor.set(x, y, z);
                                            if (level.getBrightness(LightLayer.BLOCK, cursor) <= 0) {
                                                auxCursor.set(x, y - 1, z);
                                                BlockState floor = (y - 1 >= secBaseY && !onlyAir)
                                                        ? sec.getBlockState(lx, (y - 1) & 15, lz)
                                                        : chunk.getBlockState(auxCursor);
                                                if (isSolidSupport(level, auxCursor, floor) && !isHazardBlock(floor)) {
                                                    darkZoneCount++;
                                                    if (darkZoneSamples.size() < 24) {
                                                        darkZoneSamples.add(new int[]{x, y, z});
                                                    }
                                                }
                                            }
                                        }
                                        continue;
                                    }

                                    String hazCode = classifyAreaHazard(st);
                                    if (hazCode != null) {
                                        double dy = y + 0.5 - py;
                                        double distSq = dxzSq + dy * dy;
                                        increment(countsByType, hazCode);
                                        if (hazCode.equals("LAVA_PROXIMITY")) {
                                            if (distSq <= 16.0) {
                                                overallReasons.add("LAVA_PROXIMITY");
                                            }
                                            if (distSq <= 6.25 && !inLava) {
                                                immediateFlags.add(new HazardFlag(
                                                        "LAVA_PROXIMITY",
                                                        severityForCode("LAVA_PROXIMITY"),
                                                        "Lava within " + round2(Math.sqrt(distSq)) + "m: " + blockId(st),
                                                        x, y, z
                                                ));
                                            }
                                        }
                                        found.add(new RankedHazard(
                                                hazCode,
                                                severityForCode(hazCode),
                                                blockId(st),
                                                x, y, z,
                                                distSq
                                        ));
                                    }
                                }
                            }
                        }
                    }
                }
            }

            if (darkZoneCount > 0 && includeDarkZones) {
                overallReasons.add("DARK_ZONE");
                countsByType.put("DARK_ZONE", darkZoneCount);
            }

            // Tick-cached AABB broadphase entity hazard scan: explosives, creepers, projectiles, high-altitude falling blocks
            double entityScanRadius = Math.max(Math.max(Math.max(rx, rz), 12) + 8.0, FALLING_BLOCK_MAX_HEIGHT);
            double entityScanRadiusSq = entityScanRadius * entityScanRadius;
            double playerX = player.getX();
            double playerY = player.getY();
            double playerZ = player.getZ();
            double playerEyeY = player.getEyeY();
            double playerTargetY = playerY + (playerEyeY - playerY) * 0.65;

            List<Entity> nearbyEntities = EntityRadar.queryEntitiesInRadius(level, player, entityScanRadius);
            JsonArray explosiveEntities = new JsonArray();
            JsonArray incomingProjectiles = new JsonArray();

            for (int i = 0, n = nearbyEntities.size(); i < n; i++) {
                Entity entity = nearbyEntities.get(i);
                if (entity == null || entity == player || entity.isRemoved()) {
                    continue;
                }
                double ex = entity.getX();
                double ey = entity.getY();
                double ez = entity.getZ();
                double dx = ex - playerX;
                double dy = ey - playerY;
                double dz = ez - playerZ;
                double distSq = dx * dx + dy * dy + dz * dz;
                if (distSq > entityScanRadiusSq) {
                    continue;
                }
                int bx = Mth.floor(ex);
                int by = Mth.floor(ey);
                int bz = Mth.floor(ez);

                if (entity instanceof PrimedTnt tnt) {
                    double dist = Math.sqrt(distSq);
                    int fuse = tnt.getFuse();
                    JsonObject eo = baseEntityHazardJson(entity, "PRIMED_TNT", dist);
                    eo.addProperty("fuseTicks", fuse);
                    eo.addProperty("estimatedFuseSec", round2(fuse / 20.0));
                    eo.addProperty("insideBlastRadius", dist <= 8.5);
                    explosiveEntities.add(eo);
                    increment(countsByType, "PRIMED_TNT");
                    addReason(overallReasons, immediateFlags, "PRIMED_TNT",
                            "Primed TNT fuse=" + fuse + " dist=" + round2(dist), bx, by, bz);
                } else if (entity instanceof Creeper creeper) {
                    double dist = Math.sqrt(distSq);
                    float swell = creeper.getSwelling(1.0f);
                    Vec3 vel = creeper.getDeltaMovement();
                    double closingSpeed = dist > 1e-4 ? ((-dx * vel.x - dz * vel.z) / dist) : 0.0;
                    CreeperThreat ct = evaluateCreeperHazard(
                            dist, creeper.isPowered(), creeper.isIgnited(),
                            creeper.getSwellDir(), swell, closingSpeed
                    );
                    if (ct != null) {
                        JsonObject eo = baseEntityHazardJson(entity, ct.code(), dist);
                        eo.addProperty("swelling", round2(swell));
                        eo.addProperty("powered", creeper.isPowered());
                        eo.addProperty("blastRadius", ct.blastRadius());
                        eo.addProperty("insideBlastRadius", ct.insideBlastRadius());
                        if (ct.estimatedFuseSec() >= 0.0) {
                            eo.addProperty("estimatedFuseSec", ct.estimatedFuseSec());
                        }
                        eo.addProperty("closingSpeed", round3(closingSpeed));
                        explosiveEntities.add(eo);
                        increment(countsByType, ct.code());
                        String detail = "CREEPER_FUSE".equals(ct.code())
                                ? "Creeper fusing swell=" + round2(swell) + " eta=" + ct.estimatedFuseSec() + "s dist=" + round2(dist)
                                : "Creeper approaching dist=" + round2(dist) + (creeper.isPowered() ? " (powered)" : "");
                        addReason(overallReasons, immediateFlags, ct.code(), detail, bx, by, bz);
                    }
                } else if (entity instanceof EndCrystal && distSq <= 64.0) {
                    double dist = Math.sqrt(distSq);
                    JsonObject eo = baseEntityHazardJson(entity, "EXPLOSIVE_ENTITY", dist);
                    explosiveEntities.add(eo);
                    increment(countsByType, "EXPLOSIVE_ENTITY");
                    if (dist <= 6.0) {
                        addReason(overallReasons, immediateFlags, "EXPLOSIVE_ENTITY",
                                "End Crystal nearby dist=" + round2(dist), bx, by, bz);
                    }
                } else if (entity instanceof FallingBlockEntity fbe) {
                    Vec3 vel = fbe.getDeltaMovement();
                    String fallId = blockId(fbe.getBlockState());
                    FallingBlockThreat ft = evaluateFallingBlockImpact(
                            ex, ey, ez, vel.x, vel.y, vel.z,
                            playerX, playerEyeY, playerZ, fallId
                    );
                    if (ft != null) {
                        addReason(overallReasons, immediateFlags, ft.code(),
                                "Falling " + fallId + " overhead height=" + ft.fallHeight()
                                        + "m eta=" + ft.etaSec() + "s",
                                bx, by, bz);
                        increment(countsByType, ft.code());
                    }
                } else if (entity instanceof Projectile proj) {
                    Vec3 vel = proj.getDeltaMovement();
                    double vSq = vel.lengthSqr();
                    if (vSq < 1e-4 || (proj.onGround() && vSq < 0.01)) {
                        continue;
                    }
                    boolean explosiveProj = isExplosiveProjectile(proj);
                    if (!explosiveProj && proj.getOwner() == player) {
                        continue;
                    }
                    double hitRadius = explosiveProj ? PROJECTILE_EXPLOSIVE_HIT_RADIUS : PROJECTILE_STD_HIT_RADIUS;
                    double gravity = proj.getGravity();
                    ProjectileThreat pt = evaluateProjectileHazard(
                            ex, ey, ez, vel.x, vel.y, vel.z,
                            playerX, playerTargetY, playerZ,
                            gravity, 0.99, hitRadius, explosiveProj
                    );
                    if (pt != null) {
                        double dist = Math.sqrt(distSq);
                        JsonObject po = baseEntityHazardJson(entity, pt.code(), dist);
                        po.addProperty("etaSec", pt.etaSec());
                        po.addProperty("etaTicks", pt.etaTicks());
                        po.addProperty("missDistance", pt.missDistance());
                        po.addProperty("speed", pt.speed());
                        po.addProperty("explosive", pt.explosive());
                        incomingProjectiles.add(po);
                        if (pt.explosive()) {
                            explosiveEntities.add(po.deepCopy());
                        }
                        increment(countsByType, pt.code());
                        addReason(overallReasons, immediateFlags, pt.code(),
                                "Incoming " + po.get("typeId").getAsString()
                                        + " eta=" + pt.etaSec() + "s dist=" + round2(dist),
                                bx, by, bz);
                    }
                }
            }

            if (found.size() > 1) {
                found.sort(RANKED_HAZARD_BY_DIST_SQ);
            }
            JsonArray nearestHazards = new JsonArray();
            int limit = Math.min(cap, found.size());
            for (int i = 0; i < limit; i++) {
                nearestHazards.add(found.get(i).toJson());
            }

            JsonObject countsObj = new JsonObject();
            for (Map.Entry<String, Integer> e : countsByType.entrySet()) {
                countsObj.addProperty(e.getKey(), e.getValue());
            }

            JsonArray darkArr = new JsonArray();
            for (int i = 0, n = darkZoneSamples.size(); i < n; i++) {
                int[] p = darkZoneSamples.get(i);
                JsonObject dp = new JsonObject();
                dp.addProperty("x", p[0]);
                dp.addProperty("y", p[1]);
                dp.addProperty("z", p[2]);
                darkArr.add(dp);
            }

            JsonArray immArr = new JsonArray();
            for (int i = 0, n = immediateFlags.size(); i < n; i++) {
                immArr.add(immediateFlags.get(i).toJson());
            }

            int score = computeRiskScore(overallReasons);
            String levelStr = riskLevelForScore(score);

            JsonObject out = JsonUtil.ok();
            out.addProperty("originX", fx);
            out.addProperty("originY", fy);
            out.addProperty("originZ", fz);
            out.addProperty("radiusX", rx);
            out.addProperty("radiusY", ry);
            out.addProperty("radiusZ", rz);
            out.addProperty("riskScore", score);
            out.addProperty("riskLevel", levelStr);
            out.addProperty("safeToStand", score < 50);
            out.addProperty("inLava", inLava);
            out.addProperty("onFire", onFire);
            out.addProperty("freezing", freezing);
            out.addProperty("underWater", inWaterHead);
            out.addProperty("airSupply", air);
            out.addProperty("maxAirSupply", maxAir);
            out.addProperty("dropUnderFeet", dropUnderFeet);
            out.addProperty("darkZoneCount", darkZoneCount);
            out.addProperty("totalHazardBlocksFound", found.size());
            out.add("countsByType", countsObj);
            out.add("immediateThreats", immArr);
            out.add("explosiveEntities", explosiveEntities);
            out.add("incomingProjectiles", incomingProjectiles);
            out.add("hazards", nearestHazards);
            out.add("darkZoneSamples", darkArr);

            areaScanTickCache = new AreaScanTickCache(
                    level, gameTime, playerId, fx, fy, fz, rx, ry, rz, cap, includeDarkZones,
                    inLava, onFire, freezing, inWaterHead, air, out.deepCopy()
            );
            return out;
        });
    }

    @SuppressWarnings("deprecation")
    private static long measureDropBelow(
            ClientLevel level, int x, int startY, int z, int maxDepth, BlockPos.MutableBlockPos cursor
    ) {
        int minY = level.getMinY();
        int airCount = 0;
        long flags = 0L;
        for (int dy = 1; dy <= maxDepth; dy++) {
            int y = startY - dy;
            if (y < minY) {
                flags |= DROP_FLAG_VOID;
                airCount = Math.max(airCount, maxDepth);
                break;
            }
            cursor.set(x, y, z);
            if (!level.isLoaded(cursor)) {
                break;
            }
            BlockState st = level.getBlockState(cursor);
            FluidState fs = st.getFluidState();
            if (isLavaFluid(fs) || isLavaState(st)) {
                flags |= DROP_FLAG_LAVA;
                break;
            }
            if (!fs.isEmpty() && fs.is(FluidTags.WATER)) {
                flags |= DROP_FLAG_WATER;
                break;
            }
            if (isSolidSupport(level, cursor, st)) {
                break;
            }
            airCount++;
        }
        return (airCount & DROP_AIR_MASK) | flags;
    }

    private static boolean isExplosiveProjectile(Projectile proj) {
        return proj instanceof LargeFireball
                || proj instanceof WitherSkull
                || proj instanceof DragonFireball
                || proj instanceof FireworkRocketEntity;
    }

    private static boolean isSolidSupport(ClientLevel level, BlockPos pos, BlockState state) {
        if (state == null || state.isAir() || !state.getFluidState().isEmpty()) {
            return false;
        }
        return !state.getCollisionShape(level, pos).isEmpty() || state.is(BlockTags.BLOCKS_MOTION);
    }

    @SuppressWarnings("deprecation")
    private static boolean isLavaFluid(FluidState fluid) {
        if (fluid == null || fluid.isEmpty()) {
            return false;
        }
        Fluid type = fluid.getType();
        Boolean cached = LAVA_FLUID_CACHE.get(type);
        if (cached != null) {
            return cached;
        }
        boolean lava = fluid.is(FluidTags.LAVA);
        if (!lava) {
            Identifier key = BuiltInRegistries.FLUID.getKey(type);
            if (key != null && isLavaId(key.toString())) {
                lava = true;
            }
        }
        LAVA_FLUID_CACHE.putIfAbsent(type, lava);
        return lava;
    }

    @SuppressWarnings("deprecation")
    private static boolean isLavaState(BlockState state) {
        if (state == null || state.isAir()) {
            return false;
        }
        if (getBlockHazardMeta(state.getBlock()).isLavaBlock()) {
            return true;
        }
        return isLavaFluid(state.getFluidState());
    }

    private static boolean isHazardBlock(BlockState state) {
        return classifyAreaHazard(state) != null;
    }

    @SuppressWarnings("deprecation")
    private static String classifyAdjacentHazardCode(BlockState state) {
        if (state == null || state.isAir()) {
            return null;
        }
        BlockHazardMeta meta = getBlockHazardMeta(state.getBlock());
        if (meta.isLavaBlock()) {
            return "LAVA_ADJACENT";
        }
        FluidState fluid = state.getFluidState();
        if (!fluid.isEmpty()) {
            if (isLavaFluid(fluid)) {
                return "LAVA_ADJACENT";
            }
            if (fluid.is(FluidTags.WATER)) {
                return "WATER_BREACH";
            }
        }
        if (meta.isCampfire()) {
            return CampfireBlock.isLitCampfire(state) ? "CAMPFIRE_ADJACENT" : null;
        }
        return meta.adjacentCode();
    }

    private static String classifyAreaHazard(BlockState state) {
        if (state == null || state.isAir()) {
            return null;
        }
        BlockHazardMeta meta = getBlockHazardMeta(state.getBlock());
        if (meta.isLavaBlock()) {
            return "LAVA_PROXIMITY";
        }
        FluidState fluid = state.getFluidState();
        if (!fluid.isEmpty() && isLavaFluid(fluid)) {
            return "LAVA_PROXIMITY";
        }
        if (meta.isCampfire()) {
            return CampfireBlock.isLitCampfire(state) ? "CAMPFIRE_ADJACENT" : null;
        }
        return meta.areaCode();
    }

    private static String classifyOverheadFallingBlock(BlockState state) {
        if (state == null || state.isAir()) {
            return null;
        }
        BlockHazardMeta meta = getBlockHazardMeta(state.getBlock());
        if (meta.isDripstone()) {
            // Only hanging stalactites (TIP_DIRECTION == DOWN) fall on entities below; upward stalagmites do not.
            if (state.hasProperty(PointedDripstoneBlock.TIP_DIRECTION)
                    && state.getValue(PointedDripstoneBlock.TIP_DIRECTION) == Direction.UP) {
                return null;
            }
            return "DRIPSTONE_ABOVE";
        }
        return meta.overheadFallCode();
    }

    private static BlockHazardMeta getBlockHazardMeta(Block block) {
        BlockHazardMeta meta = BLOCK_HAZARD_CACHE.get(block);
        if (meta != null) {
            return meta;
        }
        Identifier key = BuiltInRegistries.BLOCK.getKey(block);
        String id = key != null ? key.toString() : "";
        boolean isLava = block == Blocks.LAVA || block == Blocks.LAVA_CAULDRON || isLavaId(id);
        boolean isCampfire = block == Blocks.CAMPFIRE || block == Blocks.SOUL_CAMPFIRE;
        boolean isDripstone = block == Blocks.POINTED_DRIPSTONE || block instanceof PointedDripstoneBlock;

        String adj = null;
        String area = null;
        if (block == Blocks.FIRE || block == Blocks.SOUL_FIRE) {
            adj = "FIRE_ADJACENT";
            area = "FIRE_ADJACENT";
        } else if (block == Blocks.MAGMA_BLOCK) {
            adj = "MAGMA_ADJACENT";
            area = "MAGMA_ADJACENT";
        } else if (block == Blocks.CACTUS) {
            adj = "CACTUS_ADJACENT";
            area = "CACTUS_ADJACENT";
        } else if (block == Blocks.POWDER_SNOW) {
            adj = "POWDER_SNOW_ADJACENT";
            area = "POWDER_SNOW_ADJACENT";
        } else if (block == Blocks.WITHER_ROSE) {
            adj = "WITHER_ROSE_ADJACENT";
            area = "WITHER_ROSE_ADJACENT";
        } else if (block == Blocks.SWEET_BERRY_BUSH) {
            adj = "SWEET_BERRY_ADJACENT";
            area = "SWEET_BERRY_ADJACENT";
        } else if (block == Blocks.NETHER_PORTAL || block == Blocks.END_PORTAL) {
            adj = "PORTAL_ADJACENT";
            area = "PORTAL_ADJACENT";
        } else if (isDripstone) {
            area = "DRIPSTONE_ABOVE";
        }

        String fall = null;
        if (block == Blocks.GRAVEL || block == Blocks.SUSPICIOUS_GRAVEL) {
            fall = "OVERHEAD_GRAVEL";
        } else if (block == Blocks.SAND || block == Blocks.RED_SAND || block == Blocks.SUSPICIOUS_SAND) {
            fall = "OVERHEAD_SAND";
        } else if (block == Blocks.ANVIL || block == Blocks.CHIPPED_ANVIL || block == Blocks.DAMAGED_ANVIL) {
            fall = "OVERHEAD_ANVIL";
        } else if (isDripstone) {
            fall = "DRIPSTONE_ABOVE";
        } else if (block instanceof FallingBlock || block instanceof Fallable || isFallingBlockId(id)) {
            fall = "OVERHEAD_FALLING_BLOCK";
        }

        meta = new BlockHazardMeta(id, adj, area, fall, isLava, isCampfire, isDripstone);
        BLOCK_HAZARD_CACHE.putIfAbsent(block, meta);
        return meta;
    }

    private static String blockId(BlockState state) {
        if (state == null) {
            return "";
        }
        return getBlockHazardMeta(state.getBlock()).blockId();
    }

    private static String entityTypeId(EntityType<?> type) {
        if (type == null) {
            return "";
        }
        String cached = ENTITY_TYPE_ID_CACHE.get(type);
        if (cached != null) {
            return cached;
        }
        Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(type);
        String resolved = key != null ? key.toString() : "";
        ENTITY_TYPE_ID_CACHE.putIfAbsent(type, resolved);
        return resolved;
    }

    private static JsonObject baseEntityHazardJson(Entity entity, String code, double dist) {
        JsonObject o = new JsonObject();
        o.addProperty("code", code);
        o.addProperty("severity", severityForCode(code));
        o.addProperty("id", entity.getId());
        o.addProperty("uuid", entity.getUUID().toString());
        o.addProperty("typeId", entityTypeId(entity.getType()));
        o.addProperty("x", round2(entity.getX()));
        o.addProperty("y", round2(entity.getY()));
        o.addProperty("z", round2(entity.getZ()));
        o.addProperty("distance", round2(dist));
        return o;
    }

    private record BlockHazardMeta(
            String blockId,
            String adjacentCode,
            String areaCode,
            String overheadFallCode,
            boolean isLavaBlock,
            boolean isCampfire,
            boolean isDripstone
    ) {
    }

    private static final class AreaScanTickCache {
        final WeakReference<ClientLevel> levelRef;
        final long gameTime;
        final int playerId;
        final int fx, fy, fz;
        final int rx, ry, rz;
        final int cap;
        final boolean includeDarkZones;
        final boolean inLava, onFire, freezing, inWaterHead;
        final int air;
        final JsonObject result;

        AreaScanTickCache(
                ClientLevel level, long gameTime, int playerId,
                int fx, int fy, int fz, int rx, int ry, int rz,
                int cap, boolean includeDarkZones,
                boolean inLava, boolean onFire, boolean freezing, boolean inWaterHead, int air,
                JsonObject result
        ) {
            this.levelRef = new WeakReference<>(level);
            this.gameTime = gameTime;
            this.playerId = playerId;
            this.fx = fx;
            this.fy = fy;
            this.fz = fz;
            this.rx = rx;
            this.ry = ry;
            this.rz = rz;
            this.cap = cap;
            this.includeDarkZones = includeDarkZones;
            this.inLava = inLava;
            this.onFire = onFire;
            this.freezing = freezing;
            this.inWaterHead = inWaterHead;
            this.air = air;
            this.result = result;
        }

        boolean matches(
                ClientLevel level, long tick, int pid,
                int x, int y, int z, int radiusX, int radiusY, int radiusZ,
                int maxHaz, boolean dark,
                boolean lava, boolean fire, boolean freeze, boolean water, int airSup
        ) {
            return levelRef.get() == level
                    && gameTime == tick
                    && playerId == pid
                    && fx == x && fy == y && fz == z
                    && rx == radiusX && ry == radiusY && rz == radiusZ
                    && cap == maxHaz && includeDarkZones == dark
                    && inLava == lava && onFire == fire && freezing == freeze
                    && inWaterHead == water && air == airSup;
        }
    }

    private static final class RankedHazard {
        final String code;
        final String severity;
        final String blockId;
        final int x;
        final int y;
        final int z;
        final double distSq;

        RankedHazard(String code, String severity, String blockId, int x, int y, int z, double distSq) {
            this.code = code;
            this.severity = severity;
            this.blockId = blockId;
            this.x = x;
            this.y = y;
            this.z = z;
            this.distSq = distSq;
        }

        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("code", code);
            o.addProperty("severity", severity);
            o.addProperty("blockId", blockId);
            o.addProperty("x", x);
            o.addProperty("y", y);
            o.addProperty("z", z);
            o.addProperty("distance", round2(Math.sqrt(distSq)));
            return o;
        }
    }

    private static void increment(Map<String, Integer> map, String key) {
        Integer prev = map.get(key);
        map.put(key, prev == null ? 1 : prev + 1);
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }

    private static double round3(double v) {
        return Math.round(v * 1000.0) / 1000.0;
    }

    private static int clamp(int v, int lo, int hi) {
        return Math.max(lo, Math.min(hi, v));
    }

    private static Minecraft safeMinecraft() {
        try {
            return Minecraft.getInstance();
        } catch (Throwable t) {
            return null;
        }
    }

    private static <T> T runOnMainThread(Minecraft mc, Supplier<T> action) {
        if (mc == null || mc.isSameThread()) {
            return action.get();
        }
        CompletableFuture<T> future = new CompletableFuture<>();
        mc.execute(() -> {
            try {
                future.complete(action.get());
            } catch (Throwable t) {
                future.completeExceptionally(t);
            }
        });
        try {
            return future.get(3, TimeUnit.SECONDS);
        } catch (Exception e) {
            throw new IllegalStateException("HazardAnalyzer main-thread call failed: " + e.getMessage(), e);
        }
    }
}
