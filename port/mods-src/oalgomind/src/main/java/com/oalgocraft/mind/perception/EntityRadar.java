package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.function.Predicate;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.ambient.AmbientCreature;
import net.minecraft.world.entity.animal.Animal;
import net.minecraft.world.entity.boss.enderdragon.EndCrystal;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.item.PrimedTnt;
import net.minecraft.world.entity.monster.Creeper;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.npc.villager.AbstractVillager;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.projectile.Projectile;
import net.minecraft.world.entity.vehicle.VehicleEntity;
import net.minecraft.world.entity.vehicle.boat.AbstractBoat;
import net.minecraft.world.entity.vehicle.minecart.AbstractMinecart;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Real-time entity, projectile, explosive, item, player, and modded vehicle radar for MC 26.4.
 * Registers RPCs: entity.scan, entity.nearest, entity.threats.
 */
public final class EntityRadar {
    private static final EntityRadar INSTANCE = new EntityRadar();

    public static final double DEFAULT_RADIUS = 48.0;
    public static final double MAX_RADIUS = 96.0;
    public static final int DEFAULT_MAX_RESULTS = 64;
    public static final int MAX_RESULTS = 256;
    public static final int MAX_LOS_CHECKS = 48;
    public static final double PROJECTILE_HIT_RADIUS = 1.75;
    public static final double PROJECTILE_MAX_ETA_SEC = 10.0;

    // Entity classification bitflags (avoids repeated instanceof / boolean boxing)
    private static final int CAT_HOSTILE = 1;
    private static final int CAT_PASSIVE = 1 << 1;
    private static final int CAT_ITEM = 1 << 2;
    private static final int CAT_PROJECTILE = 1 << 3;
    private static final int CAT_PLAYER = 1 << 4;
    private static final int CAT_VEHICLE = 1 << 5;
    private static final int CAT_EXPLOSIVE = 1 << 6;

    // Zero-allocation static predicates & comparators for hot scans
    private static final Predicate<Entity> ACTIVE_ENTITY_PREDICATE =
            e -> e != null && !e.isRemoved();

    private static final Comparator<Candidate> CANDIDATE_BY_DIST_SQ =
            (a, b) -> Double.compare(a.distSq, b.distSq);

    private static final Comparator<ThreatCandidate> THREAT_BY_SCORE_THEN_DIST = (a, b) -> {
        int cmp = Double.compare(b.threatScore, a.threatScore);
        return cmp != 0 ? cmp : Double.compare(a.distSq, b.distSq);
    };

    // Per-class and per-registry-entry static metadata caches (computed once per class/type)
    private static final ClassValue<EntityClassMeta> ENTITY_CLASS_CACHE = new ClassValue<>() {
        @Override
        protected EntityClassMeta computeValue(Class<?> type) {
            String hint = detectVehicleModHint(type.getName());
            boolean vs2 = "valkyrienskies".equals(hint) || "eureka".equals(hint);
            return new EntityClassMeta(type.getSimpleName(), hint, vs2);
        }
    };

    private static final ConcurrentHashMap<EntityType<?>, EntityTypeMeta> ENTITY_TYPE_CACHE =
            new ConcurrentHashMap<>(128);
    private static final ConcurrentHashMap<Item, String> ITEM_ID_CACHE =
            new ConcurrentHashMap<>(256);

    // Tick-cached AABB broadphase shared across EntityRadar & HazardAnalyzer on the client thread
    private static volatile BroadphaseTickSnapshot broadphaseTickCache;

    // Per-tick result cache for identical repeated scan / threats calls on the same client tick
    private volatile ScanTickCache scanTickCache;
    private volatile ThreatsTickCache threatsTickCache;

    public EntityRadar() {
    }

    /**
     * Clears tick-scoped broadphase and query caches (useful for deterministic unit tests).
     */
    public static void clearTickCaches() {
        broadphaseTickCache = null;
        INSTANCE.scanTickCache = null;
        INSTANCE.threatsTickCache = null;
    }

    public static EntityRadar get() {
        return INSTANCE;
    }

    public static void registerAll() {
        INSTANCE.register();
    }

    public void register() {
        MindContext ctx = MindContext.get();
        ctx.registerService(EntityRadar.class, this);
        ctx.registerRpc("entity.scan", this::handleScanRpc);
        ctx.registerRpc("entity.nearest", this::handleNearestRpc);
        ctx.registerRpc("entity.threats", this::handleThreatsRpc);
    }

    private JsonObject handleScanRpc(JsonObject params) {
        double radius = clampDouble(JsonUtil.getDouble(params, "radius", DEFAULT_RADIUS), 1.0, MAX_RADIUS);
        String filter = JsonUtil.getString(params, "filter", "all");
        String typeContains = JsonUtil.getString(params, "typeContains", "");
        int maxResults = clampInt(JsonUtil.getInt(params, "maxResults", DEFAULT_MAX_RESULTS), 1, MAX_RESULTS);
        boolean checkLos = JsonUtil.getBool(params, "checkLos", true);
        return scan(radius, filter, typeContains, maxResults, checkLos);
    }

    private JsonObject handleNearestRpc(JsonObject params) {
        double radius = clampDouble(JsonUtil.getDouble(params, "radius", DEFAULT_RADIUS), 1.0, MAX_RADIUS);
        String filter = JsonUtil.getString(params, "filter", "all");
        String typeContains = JsonUtil.getString(params, "typeContains", "");
        return nearest(radius, filter, typeContains);
    }

    private JsonObject handleThreatsRpc(JsonObject params) {
        double radius = clampDouble(JsonUtil.getDouble(params, "radius", DEFAULT_RADIUS), 1.0, MAX_RADIUS);
        int maxResults = clampInt(JsonUtil.getInt(params, "maxResults", 16), 1, 64);
        return threats(radius, maxResults);
    }

    // -------------------------------------------------------------------------
    // Pure-logic geometry & classification helpers (testable without MC)
    // -------------------------------------------------------------------------

    public static double normalizeAngleDeg(double deg) {
        double a = deg % 360.0;
        if (a <= -180.0) {
            a += 360.0;
        } else if (a > 180.0) {
            a -= 360.0;
        }
        return a;
    }

    /**
     * Relative bearing in degrees (-180..+180] using Minecraft yaw convention:
     * 0 = straight ahead, +90 = right, -90 = left, +/-180 = directly behind.
     */
    public static double computeRelativeBearingDeg(double px, double pz, float playerYawDeg, double ex, double ez) {
        double dx = ex - px;
        double dz = ez - pz;
        if (Math.abs(dx) < 1e-9 && Math.abs(dz) < 1e-9) {
            return 0.0;
        }
        double targetYawDeg = Math.toDegrees(Math.atan2(-dx, dz));
        return normalizeAngleDeg(targetYawDeg - playerYawDeg);
    }

    public static double computeElevationDeg(double dx, double dy, double dz) {
        double horiz = Math.hypot(dx, dz);
        if (horiz < 1e-9 && Math.abs(dy) < 1e-9) {
            return 0.0;
        }
        return Math.toDegrees(Math.atan2(dy, horiz));
    }

    /**
     * Linear closest-point-of-approach ETA in seconds for a projectile moving at (vx,vy,vz)
     * blocks/tick toward a target at relative displacement (dxToPlayer, dyToPlayer, dzToPlayer).
     * Returns -1.0 when not approaching or outside hitRadius / max ETA window.
     */
    public static double computeProjectileEtaSeconds(
            double dxToPlayer, double dyToPlayer, double dzToPlayer,
            double vx, double vy, double vz,
            double hitRadius
    ) {
        double vSq = vx * vx + vy * vy + vz * vz;
        if (vSq < 1e-6) {
            return -1.0;
        }
        double rv = dxToPlayer * vx + dyToPlayer * vy + dzToPlayer * vz;
        if (rv <= 0.0) {
            return -1.0;
        }
        double tTicks = rv / vSq;
        if (tTicks < 0.0 || tTicks > PROJECTILE_MAX_ETA_SEC * 20.0) {
            return -1.0;
        }
        double missX = dxToPlayer - vx * tTicks;
        double missY = dyToPlayer - vy * tTicks;
        double missZ = dzToPlayer - vz * tTicks;
        double missSq = missX * missX + missY * missY + missZ * missZ;
        if (missSq > hitRadius * hitRadius) {
            return -1.0;
        }
        return tTicks / 20.0;
    }

    public static String detectVehicleModHint(String fullClassName) {
        if (fullClassName == null || fullClassName.isBlank()) {
            return "";
        }
        String c = fullClassName.toLowerCase(Locale.ROOT);
        if (c.contains("valkyrienskies") || c.contains(".vs_core.") || c.contains(".vs2.")) {
            return "valkyrienskies";
        }
        if (c.contains("eureka") || c.contains("vs_eureka")) {
            return "eureka";
        }
        if (c.contains("immersivevehicles") || c.contains("minecrafttransport") || c.contains(".mts.")) {
            return "immersive_vehicles";
        }
        if (c.contains("man_of_many_planes") || c.contains("simpleplanes") || c.contains("immersive_aircraft")) {
            return "aircraft";
        }
        if (c.contains("trackwork")) {
            return "trackwork";
        }
        if (c.contains("create") && (c.contains("contraption") || c.contains("carriage") || c.contains("train"))) {
            return "create_contraption";
        }
        if (c.contains("stellaris") && (c.contains("rocket") || c.contains("lander") || c.contains("rover"))) {
            return "stellaris";
        }
        if (c.contains("automobility") || c.contains("drivable") || c.contains(".vehicle.")) {
            return "modded_vehicle";
        }
        return "";
    }

    public static boolean isModdedVehicleClassName(String fullClassName) {
        return !detectVehicleModHint(fullClassName).isEmpty();
    }

    /**
     * Pure-Java fast AABB-vs-sphere broadphase check (zero allocations).
     */
    public static boolean aabbIntersectsSphere(
            double minX, double minY, double minZ,
            double maxX, double maxY, double maxZ,
            double cx, double cy, double cz,
            double radiusSq
    ) {
        double dx = cx < minX ? (minX - cx) : (cx > maxX ? (cx - maxX) : 0.0);
        double dy = cy < minY ? (minY - cy) : (cy > maxY ? (cy - maxY) : 0.0);
        double dz = cz < minZ ? (minZ - cz) : (cz > maxZ ? (cz - maxZ) : 0.0);
        return (dx * dx + dy * dy + dz * dz) <= radiusSq;
    }

    /**
     * Evaluates whether a cached tick broadphase snapshot can satisfy a new query without re-scanning.
     */
    public static boolean canReuseBroadphaseCache(
            long cachedTick, long currentTick,
            double cachedPx, double cachedPy, double cachedPz,
            double currentPx, double currentPy, double currentPz,
            double cachedRadius, double requestedRadius
    ) {
        if (cachedTick != currentTick || requestedRadius > cachedRadius) {
            return false;
        }
        double dx = currentPx - cachedPx;
        double dy = currentPy - cachedPy;
        double dz = currentPz - cachedPz;
        return (dx * dx + dy * dy + dz * dz) <= 1e-6;
    }

    public static double computeThreatScore(
            boolean isHostile,
            boolean isExplosive,
            boolean isProjectile,
            double incomingEtaSec,
            double distance,
            boolean hasLos
    ) {
        double score = 0.0;
        if (isExplosive) {
            score = Math.max(score, 100.0 - Math.min(40.0, distance * 3.0));
        }
        if (isProjectile && incomingEtaSec >= 0.0) {
            double projScore = 95.0 - Math.min(45.0, incomingEtaSec * 12.0);
            score = Math.max(score, projScore);
        }
        if (isHostile) {
            double distFactor = Math.max(0.0, 1.0 - (distance / 48.0));
            double mobScore = 20.0 + 60.0 * distFactor + (hasLos ? 12.0 : 0.0);
            score = Math.max(score, mobScore);
        }
        return Math.min(100.0, Math.max(0.0, round2(score)));
    }

    // -------------------------------------------------------------------------
    // Live MC 26.4 scanning (tick-cached AABB broadphase + zero-lambda hot loops)
    // -------------------------------------------------------------------------

    /**
     * Package-private tick-cached AABB entity broadphase shared by {@link EntityRadar} and
     * {@link HazardAnalyzer} on the client main thread. Uses {@link ClientLevel#getEntities}
     * spatial section broadphase instead of iterating {@code entitiesForRendering()} over the
     * whole loaded world.
     */
    static List<Entity> queryEntitiesInRadius(ClientLevel level, LocalPlayer player, double radius) {
        long tick = level.getGameTime();
        int playerId = player.getId();
        double px = player.getX();
        double py = player.getY();
        double pz = player.getZ();

        BroadphaseTickSnapshot snap = broadphaseTickCache;
        if (snap != null
                && snap.levelRef.get() == level
                && snap.playerId == playerId
                && canReuseBroadphaseCache(snap.gameTime, tick, snap.px, snap.py, snap.pz, px, py, pz, snap.radius, radius)) {
            return snap.entities;
        }

        double pad = radius + 2.0;
        AABB box = new AABB(px - pad, py - pad, pz - pad, px + pad, py + pad, pz + pad);
        List<Entity> fetched = level.getEntities(player, box, ACTIVE_ENTITY_PREDICATE);
        broadphaseTickCache = new BroadphaseTickSnapshot(level, tick, playerId, px, py, pz, radius, fetched);
        return fetched;
    }

    public JsonObject scan(double radius, String categoryFilter, String typeContains, int maxResults, boolean checkLos) {
        Minecraft mc = safeMinecraft();
        if (mc == null) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client instance unavailable");
        }
        double r = clampDouble(radius, 1.0, MAX_RADIUS);
        String normFilter = categoryFilter != null ? categoryFilter.trim().toLowerCase(Locale.ROOT) : "all";
        String normType = typeContains != null ? typeContains.trim().toLowerCase(Locale.ROOT) : "";
        int cap = clampInt(maxResults, 1, MAX_RESULTS);

        return runOnMainThread(mc, () -> {
            ClientLevel level = mc.level;
            LocalPlayer player = mc.player;
            if (level == null || player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not currently in a world");
            }

            long tick = level.getGameTime();
            int playerId = player.getId();
            double px = player.getX();
            double py = player.getY();
            double pz = player.getZ();
            float yaw = player.getYRot();

            ScanTickCache cached = scanTickCache;
            if (cached != null && cached.matches(level, tick, playerId, px, py, pz, yaw, r, normFilter, normType, cap, checkLos)) {
                return cached.result.deepCopy();
            }

            JsonObject out = executeScan(level, player, px, py, pz, yaw, r, normFilter, normType, cap, checkLos);
            scanTickCache = new ScanTickCache(level, tick, playerId, px, py, pz, yaw, r, normFilter, normType, cap, checkLos, out.deepCopy());
            return out;
        });
    }

    public JsonObject nearest(double radius, String categoryFilter, String typeContains) {
        JsonObject scanRes = scan(radius, categoryFilter, typeContains, 1, true);
        if (!scanRes.get("ok").getAsBoolean()) {
            return scanRes;
        }
        JsonObject out = JsonUtil.ok();
        JsonArray arr = scanRes.getAsJsonArray("entities");
        out.addProperty("found", arr != null && !arr.isEmpty());
        if (arr != null && !arr.isEmpty()) {
            out.add("entity", arr.get(0));
        }
        return out;
    }

    public JsonObject threats(double radius, int maxResults) {
        Minecraft mc = safeMinecraft();
        if (mc == null) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client instance unavailable");
        }
        double r = clampDouble(radius, 1.0, MAX_RADIUS);
        int cap = clampInt(maxResults, 1, 64);

        return runOnMainThread(mc, () -> {
            ClientLevel level = mc.level;
            LocalPlayer player = mc.player;
            if (level == null || player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not currently in a world");
            }

            long tick = level.getGameTime();
            int playerId = player.getId();
            double px = player.getX();
            double py = player.getY();
            double pz = player.getZ();
            float yaw = player.getYRot();

            ThreatsTickCache cached = threatsTickCache;
            if (cached != null && cached.matches(level, tick, playerId, px, py, pz, yaw, r, cap)) {
                return cached.result.deepCopy();
            }

            JsonObject out = executeThreats(level, player, px, py, pz, yaw, r, cap);
            threatsTickCache = new ThreatsTickCache(level, tick, playerId, px, py, pz, yaw, r, cap, out.deepCopy());
            return out;
        });
    }

    private JsonObject executeScan(
            ClientLevel level,
            LocalPlayer player,
            double px,
            double py,
            double pz,
            float yaw,
            double radius,
            String filter,
            String typeContains,
            int cap,
            boolean checkLos
    ) {
        Vec3 eyePos = player.getEyePosition();
        double radiusSq = radius * radius;
        boolean hasTypeFilter = !typeContains.isEmpty();
        boolean allFilter = filter == null || filter.isEmpty() || "all".equals(filter);

        List<Entity> broadphase = queryEntitiesInRadius(level, player, radius);
        List<Candidate> matched = new ArrayList<>(Math.min(64, broadphase.size()));

        for (int i = 0, n = broadphase.size(); i < n; i++) {
            Entity entity = broadphase.get(i);
            if (entity == null || entity == player || entity.isRemoved()) {
                continue;
            }
            double ex = entity.getX();
            double ey = entity.getY();
            double ez = entity.getZ();
            double dx = ex - px;
            double dy = ey - py;
            double dz = ez - pz;
            double distSq = dx * dx + dy * dy + dz * dz;
            if (distSq > radiusSq) {
                continue;
            }
            EntityTypeMeta typeMeta = getEntityTypeMeta(entity.getType());
            if (hasTypeFilter && !typeMeta.typeIdLower().contains(typeContains)) {
                continue;
            }

            EntityClassMeta classMeta = ENTITY_CLASS_CACHE.get(entity.getClass());
            int flags = classifyEntityFlags(entity, classMeta);
            if (!allFilter && !matchesFilterFlags(filter, flags)) {
                continue;
            }
            matched.add(new Candidate(entity, typeMeta, classMeta, flags, ex, ey, ez, distSq));
        }

        if (matched.size() > 1) {
            matched.sort(CANDIDATE_BY_DIST_SQ);
        }

        // Only evaluate expensive LOS raycasts and serialize JsonObject for the top `cap` closest matches!
        int totalMatched = matched.size();
        int limit = Math.min(cap, totalMatched);
        JsonArray arr = new JsonArray();
        int losChecked = 0;

        for (int i = 0; i < limit; i++) {
            Candidate c = matched.get(i);
            Entity entity = c.entity;
            double dist = Math.sqrt(c.distSq);

            int fuseTicks = -1;
            float creeperSwelling = 0.0f;
            if ((c.flags & CAT_EXPLOSIVE) != 0) {
                if (entity instanceof PrimedTnt tnt) {
                    fuseTicks = tnt.getFuse();
                } else if (entity instanceof Creeper creeper) {
                    creeperSwelling = creeper.getSwelling(1.0f);
                }
            } else if (entity instanceof Creeper creeper) {
                creeperSwelling = creeper.getSwelling(1.0f);
            }

            Vec3 vel = entity.getDeltaMovement();
            double incomingEtaSec = -1.0;
            boolean incomingThreat = false;
            if ((c.flags & CAT_PROJECTILE) != 0) {
                incomingEtaSec = computeProjectileEtaSeconds(
                        px - c.ex, eyePos.y - c.ey, pz - c.ez,
                        vel.x, vel.y, vel.z,
                        PROJECTILE_HIT_RADIUS
                );
                incomingThreat = incomingEtaSec >= 0.0;
            }

            boolean losEvaluated = false;
            boolean hasLos = false;
            if (checkLos && losChecked < MAX_LOS_CHECKS) {
                losChecked++;
                losEvaluated = true;
                hasLos = hasLineOfSight(level, player, eyePos, entity);
            }

            double threatScore = computeThreatScore(
                    (c.flags & CAT_HOSTILE) != 0,
                    (c.flags & CAT_EXPLOSIVE) != 0,
                    (c.flags & CAT_PROJECTILE) != 0,
                    incomingEtaSec,
                    dist,
                    losEvaluated && hasLos
            );

            arr.add(serializeEntityJson(
                    c, px, pz, yaw, eyePos.y, vel, dist,
                    fuseTicks, creeperSwelling, incomingEtaSec, incomingThreat,
                    losEvaluated, hasLos, threatScore
            ));
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("radius", radius);
        out.addProperty("filter", filter);
        out.addProperty("totalMatched", totalMatched);
        out.addProperty("returned", limit);
        out.add("entities", arr);
        return out;
    }

    private JsonObject executeThreats(
            ClientLevel level,
            LocalPlayer player,
            double px,
            double py,
            double pz,
            float yaw,
            double radius,
            int cap
    ) {
        Vec3 eyePos = player.getEyePosition();
        double radiusSq = radius * radius;

        List<Entity> broadphase = queryEntitiesInRadius(level, player, radius);
        List<Candidate> threatCandidates = new ArrayList<>(Math.min(32, broadphase.size()));

        // Strictly pre-filter to potential threats (hostile, explosive, projectile) BEFORE LOS or JSON serialization.
        for (int i = 0, n = broadphase.size(); i < n; i++) {
            Entity entity = broadphase.get(i);
            if (entity == null || entity == player || entity.isRemoved()) {
                continue;
            }
            double ex = entity.getX();
            double ey = entity.getY();
            double ez = entity.getZ();
            double dx = ex - px;
            double dy = ey - py;
            double dz = ez - pz;
            double distSq = dx * dx + dy * dy + dz * dz;
            if (distSq > radiusSq) {
                continue;
            }
            EntityClassMeta classMeta = ENTITY_CLASS_CACHE.get(entity.getClass());
            int flags = classifyEntityFlags(entity, classMeta);
            if ((flags & (CAT_HOSTILE | CAT_EXPLOSIVE | CAT_PROJECTILE)) == 0) {
                continue;
            }
            EntityTypeMeta typeMeta = getEntityTypeMeta(entity.getType());
            threatCandidates.add(new Candidate(entity, typeMeta, classMeta, flags, ex, ey, ez, distSq));
        }

        if (threatCandidates.size() > 1) {
            threatCandidates.sort(CANDIDATE_BY_DIST_SQ);
        }

        List<ThreatCandidate> scored = new ArrayList<>(threatCandidates.size());
        int losChecked = 0;

        for (int i = 0, n = threatCandidates.size(); i < n; i++) {
            Candidate c = threatCandidates.get(i);
            Entity entity = c.entity;
            boolean isHostile = (c.flags & CAT_HOSTILE) != 0;
            boolean isExplosive = (c.flags & CAT_EXPLOSIVE) != 0;
            boolean isProjectile = (c.flags & CAT_PROJECTILE) != 0;

            Vec3 vel = entity.getDeltaMovement();
            double incomingEtaSec = -1.0;
            if (isProjectile) {
                incomingEtaSec = computeProjectileEtaSeconds(
                        px - c.ex, eyePos.y - c.ey, pz - c.ez,
                        vel.x, vel.y, vel.z,
                        PROJECTILE_HIT_RADIUS
                );
            }
            // Non-incoming projectiles without hostile/explosive flags have score 0 — skip LOS and JSON completely!
            if (!isHostile && !isExplosive && incomingEtaSec < 0.0) {
                continue;
            }

            double dist = Math.sqrt(c.distSq);
            boolean losEvaluated = false;
            boolean hasLos = false;
            if (losChecked < MAX_LOS_CHECKS) {
                losChecked++;
                losEvaluated = true;
                hasLos = hasLineOfSight(level, player, eyePos, entity);
            }

            double threatScore = computeThreatScore(
                    isHostile, isExplosive, isProjectile, incomingEtaSec, dist, losEvaluated && hasLos);
            if (threatScore <= 0.0) {
                continue;
            }

            int fuseTicks = (entity instanceof PrimedTnt tnt) ? tnt.getFuse() : -1;
            float creeperSwelling = (entity instanceof Creeper creeper) ? creeper.getSwelling(1.0f) : 0.0f;
            scored.add(new ThreatCandidate(
                    c, vel, dist, c.distSq, fuseTicks, creeperSwelling,
                    incomingEtaSec, incomingEtaSec >= 0.0, losEvaluated, hasLos, threatScore
            ));
        }

        if (scored.size() > 1) {
            scored.sort(THREAT_BY_SCORE_THEN_DIST);
        }

        JsonArray arr = new JsonArray();
        int limit = Math.min(cap, scored.size());
        for (int i = 0; i < limit; i++) {
            ThreatCandidate tc = scored.get(i);
            arr.add(serializeEntityJson(
                    tc.candidate, px, pz, yaw, eyePos.y, tc.vel, tc.dist,
                    tc.fuseTicks, tc.creeperSwelling, tc.incomingEtaSec, tc.incomingThreat,
                    tc.losEvaluated, tc.hasLos, tc.threatScore
            ));
        }

        double maxScore = scored.isEmpty() ? 0.0 : scored.get(0).threatScore;
        JsonObject out = JsonUtil.ok();
        out.addProperty("radius", radius);
        out.addProperty("threatCount", scored.size());
        out.addProperty("highestThreatScore", maxScore);
        out.add("threats", arr);
        return out;
    }

    private static int classifyEntityFlags(Entity entity, EntityClassMeta classMeta) {
        int flags = 0;
        if (entity instanceof Player) {
            flags |= CAT_PLAYER;
        }
        if (entity instanceof ItemEntity) {
            flags |= CAT_ITEM;
        }
        if (entity instanceof Projectile) {
            flags |= CAT_PROJECTILE;
        }
        boolean isHostile = entity instanceof Enemy
                || entity.getType().getCategory() == MobCategory.MONSTER
                || (entity instanceof Mob mob && mob.isAggressive());
        if (isHostile) {
            flags |= CAT_HOSTILE;
        } else if ((flags & CAT_PLAYER) == 0
                && (entity instanceof Animal
                || entity instanceof AmbientCreature
                || entity instanceof AbstractVillager
                || (entity instanceof LivingEntity && entity.getType().getCategory().isFriendly()))) {
            flags |= CAT_PASSIVE;
        }
        if (entity instanceof VehicleEntity
                || entity instanceof AbstractBoat
                || entity instanceof AbstractMinecart
                || entity.isVehicle()
                || !classMeta.vehicleModHint().isEmpty()) {
            flags |= CAT_VEHICLE;
        }
        if (entity instanceof PrimedTnt || entity instanceof EndCrystal) {
            flags |= CAT_EXPLOSIVE;
        } else if (entity instanceof Creeper creeper) {
            if (creeper.getSwellDir() > 0 || creeper.isIgnited() || creeper.getSwelling(1.0f) > 0.05f) {
                flags |= CAT_EXPLOSIVE;
            }
        }
        return flags;
    }

    private static boolean hasLineOfSight(ClientLevel level, LocalPlayer player, Vec3 eyePos, Entity entity) {
        Vec3 targetPos = entity.getBoundingBox().getCenter();
        HitResult hit = level.clip(new ClipContext(
                eyePos, targetPos,
                ClipContext.Block.COLLIDER,
                ClipContext.Fluid.NONE,
                player
        ));
        return hit.getType() == HitResult.Type.MISS;
    }

    private static JsonObject serializeEntityJson(
            Candidate c,
            double px,
            double pz,
            float yaw,
            double eyeY,
            Vec3 vel,
            double dist,
            int fuseTicks,
            float creeperSwelling,
            double incomingEtaSec,
            boolean incomingThreat,
            boolean losEvaluated,
            boolean hasLos,
            double threatScore
    ) {
        Entity entity = c.entity;
        int flags = c.flags;
        boolean isHostile = (flags & CAT_HOSTILE) != 0;
        boolean isPassive = (flags & CAT_PASSIVE) != 0;
        boolean isItem = (flags & CAT_ITEM) != 0;
        boolean isProjectile = (flags & CAT_PROJECTILE) != 0;
        boolean isPlayer = (flags & CAT_PLAYER) != 0;
        boolean isVehicle = (flags & CAT_VEHICLE) != 0;
        boolean isExplosive = (flags & CAT_EXPLOSIVE) != 0;

        double speed = vel.length();
        double bearing = computeRelativeBearingDeg(px, pz, yaw, c.ex, c.ez);
        double elev = computeElevationDeg(c.ex - px, entity.getEyeY() - eyeY, c.ez - pz);
        String vehicleModHint = c.classMeta.vehicleModHint();

        JsonObject o = new JsonObject();
        o.addProperty("id", entity.getId());
        o.addProperty("uuid", entity.getUUID().toString());
        o.addProperty("typeId", c.typeMeta.typeId());
        o.addProperty("className", c.classMeta.simpleName());
        Component custom = entity.getCustomName();
        o.addProperty("customName", custom != null ? custom.getString() : "");
        Component disp = entity.getDisplayName();
        o.addProperty("displayName", disp != null ? disp.getString() : entity.getName().getString());

        o.addProperty("x", round3(c.ex));
        o.addProperty("y", round3(c.ey));
        o.addProperty("z", round3(c.ez));
        o.addProperty("vx", round4(vel.x));
        o.addProperty("vy", round4(vel.y));
        o.addProperty("vz", round4(vel.z));
        o.addProperty("speed", round4(speed));
        o.addProperty("distance", round2(dist));
        o.addProperty("relativeBearingDeg", round1(bearing));
        o.addProperty("elevationDeg", round1(elev));

        o.addProperty("isHostile", isHostile);
        o.addProperty("isPassive", isPassive);
        o.addProperty("isItem", isItem);
        o.addProperty("isProjectile", isProjectile);
        o.addProperty("isPlayer", isPlayer);
        o.addProperty("isVehicle", isVehicle);
        o.addProperty("isExplosive", isExplosive);
        o.addProperty("vs2Hint", c.classMeta.vs2Hint());
        if (!vehicleModHint.isEmpty()) {
            o.addProperty("vehicleModHint", vehicleModHint);
        } else if (isVehicle) {
            o.addProperty("vehicleModHint", "vanilla");
        }
        if (entity.isPassenger() && entity.getVehicle() != null) {
            o.addProperty("ridingEntityId", entity.getVehicle().getId());
        }

        o.addProperty("losChecked", losEvaluated);
        if (losEvaluated) {
            o.addProperty("hasLos", hasLos);
        }
        o.addProperty("threatScore", threatScore);

        if (fuseTicks >= 0) {
            o.addProperty("fuseTicks", fuseTicks);
        }
        if (entity instanceof Creeper creeper) {
            o.addProperty("creeperSwelling", round2(creeperSwelling));
            o.addProperty("creeperPowered", creeper.isPowered());
        }

        if (entity instanceof LivingEntity le) {
            o.addProperty("hp", round2(le.getHealth()));
            o.addProperty("maxHp", round2(le.getMaxHealth()));
            o.addProperty("armor", le.getArmorValue());
            o.addProperty("isAlive", le.isAlive());
            o.addProperty("isBlocking", le.isBlocking());
            o.add("mainhand", summarizeItem(le.getMainHandItem()));
            o.add("offhand", summarizeItem(le.getOffhandItem()));
        }

        if (entity instanceof ItemEntity ie) {
            o.add("item", summarizeItem(ie.getItem()));
        }

        if (entity instanceof Projectile proj) {
            Entity owner = proj.getOwner();
            if (owner != null) {
                o.addProperty("ownerUuid", owner.getUUID().toString());
                o.addProperty("ownerId", owner.getId());
            }
            o.addProperty("incomingThreat", incomingThreat);
            if (incomingThreat) {
                o.addProperty("incomingEtaSec", round2(incomingEtaSec));
                o.addProperty("incomingEtaTicks", Math.round(incomingEtaSec * 20.0));
            }
        }
        return o;
    }

    private static boolean matchesFilterFlags(String filter, int flags) {
        return switch (filter) {
            case "hostile", "enemy", "mob" -> (flags & CAT_HOSTILE) != 0;
            case "passive", "friendly", "animal" -> (flags & CAT_PASSIVE) != 0;
            case "item", "items", "drop" -> (flags & CAT_ITEM) != 0;
            case "projectile", "projectiles" -> (flags & CAT_PROJECTILE) != 0;
            case "player", "players" -> (flags & CAT_PLAYER) != 0;
            case "vehicle", "vehicles", "ship" -> (flags & CAT_VEHICLE) != 0;
            case "explosive", "explosives" -> (flags & CAT_EXPLOSIVE) != 0;
            case "threat", "threats" -> (flags & (CAT_HOSTILE | CAT_EXPLOSIVE | CAT_PROJECTILE)) != 0;
            default -> true;
        };
    }

    private static EntityTypeMeta getEntityTypeMeta(EntityType<?> type) {
        EntityTypeMeta meta = ENTITY_TYPE_CACHE.get(type);
        if (meta != null) {
            return meta;
        }
        Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(type);
        String id = key != null ? key.toString() : "";
        meta = new EntityTypeMeta(id, id.toLowerCase(Locale.ROOT));
        ENTITY_TYPE_CACHE.putIfAbsent(type, meta);
        return meta;
    }

    private static String getItemId(Item item) {
        String id = ITEM_ID_CACHE.get(item);
        if (id != null) {
            return id;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(item);
        id = key != null ? key.toString() : "";
        ITEM_ID_CACHE.putIfAbsent(item, id);
        return id;
    }

    private static JsonObject summarizeItem(ItemStack stack) {
        JsonObject o = new JsonObject();
        if (stack == null || stack.isEmpty()) {
            o.addProperty("empty", true);
            o.addProperty("id", "");
            o.addProperty("count", 0);
            return o;
        }
        o.addProperty("empty", false);
        o.addProperty("id", getItemId(stack.getItem()));
        o.addProperty("count", stack.getCount());
        Component hover = stack.getHoverName();
        o.addProperty("name", hover != null ? hover.getString() : "");
        return o;
    }

    private record EntityClassMeta(String simpleName, String vehicleModHint, boolean vs2Hint) {
    }

    private record EntityTypeMeta(String typeId, String typeIdLower) {
    }

    private static final class BroadphaseTickSnapshot {
        final WeakReference<ClientLevel> levelRef;
        final long gameTime;
        final int playerId;
        final double px;
        final double py;
        final double pz;
        final double radius;
        final List<Entity> entities;

        BroadphaseTickSnapshot(
                ClientLevel level, long gameTime, int playerId,
                double px, double py, double pz, double radius,
                List<Entity> entities
        ) {
            this.levelRef = new WeakReference<>(level);
            this.gameTime = gameTime;
            this.playerId = playerId;
            this.px = px;
            this.py = py;
            this.pz = pz;
            this.radius = radius;
            this.entities = entities;
        }
    }

    private static final class ScanTickCache {
        final WeakReference<ClientLevel> levelRef;
        final long gameTime;
        final int playerId;
        final double px, py, pz;
        final float yaw;
        final double radius;
        final String filter;
        final String typeContains;
        final int cap;
        final boolean checkLos;
        final JsonObject result;

        ScanTickCache(
                ClientLevel level, long gameTime, int playerId,
                double px, double py, double pz, float yaw,
                double radius, String filter, String typeContains, int cap, boolean checkLos,
                JsonObject result
        ) {
            this.levelRef = new WeakReference<>(level);
            this.gameTime = gameTime;
            this.playerId = playerId;
            this.px = px;
            this.py = py;
            this.pz = pz;
            this.yaw = yaw;
            this.radius = radius;
            this.filter = filter;
            this.typeContains = typeContains;
            this.cap = cap;
            this.checkLos = checkLos;
            this.result = result;
        }

        boolean matches(
                ClientLevel level, long tick, int pid,
                double x, double y, double z, float yRot,
                double r, String f, String tc, int max, boolean los
        ) {
            return levelRef.get() == level
                    && gameTime == tick
                    && playerId == pid
                    && Double.compare(px, x) == 0
                    && Double.compare(py, y) == 0
                    && Double.compare(pz, z) == 0
                    && Float.compare(yaw, yRot) == 0
                    && Double.compare(radius, r) == 0
                    && cap == max
                    && checkLos == los
                    && filter.equals(f)
                    && typeContains.equals(tc);
        }
    }

    private static final class ThreatsTickCache {
        final WeakReference<ClientLevel> levelRef;
        final long gameTime;
        final int playerId;
        final double px, py, pz;
        final float yaw;
        final double radius;
        final int cap;
        final JsonObject result;

        ThreatsTickCache(
                ClientLevel level, long gameTime, int playerId,
                double px, double py, double pz, float yaw,
                double radius, int cap, JsonObject result
        ) {
            this.levelRef = new WeakReference<>(level);
            this.gameTime = gameTime;
            this.playerId = playerId;
            this.px = px;
            this.py = py;
            this.pz = pz;
            this.yaw = yaw;
            this.radius = radius;
            this.cap = cap;
            this.result = result;
        }

        boolean matches(
                ClientLevel level, long tick, int pid,
                double x, double y, double z, float yRot,
                double r, int max
        ) {
            return levelRef.get() == level
                    && gameTime == tick
                    && playerId == pid
                    && Double.compare(px, x) == 0
                    && Double.compare(py, y) == 0
                    && Double.compare(pz, z) == 0
                    && Float.compare(yaw, yRot) == 0
                    && Double.compare(radius, r) == 0
                    && cap == max;
        }
    }

    private static final class Candidate {
        final Entity entity;
        final EntityTypeMeta typeMeta;
        final EntityClassMeta classMeta;
        final int flags;
        final double ex, ey, ez;
        final double distSq;

        Candidate(
                Entity entity, EntityTypeMeta typeMeta, EntityClassMeta classMeta,
                int flags, double ex, double ey, double ez, double distSq
        ) {
            this.entity = entity;
            this.typeMeta = typeMeta;
            this.classMeta = classMeta;
            this.flags = flags;
            this.ex = ex;
            this.ey = ey;
            this.ez = ez;
            this.distSq = distSq;
        }
    }

    private static final class ThreatCandidate {
        final Candidate candidate;
        final Vec3 vel;
        final double dist;
        final double distSq;
        final int fuseTicks;
        final float creeperSwelling;
        final double incomingEtaSec;
        final boolean incomingThreat;
        final boolean losEvaluated;
        final boolean hasLos;
        final double threatScore;

        ThreatCandidate(
                Candidate candidate, Vec3 vel, double dist, double distSq,
                int fuseTicks, float creeperSwelling,
                double incomingEtaSec, boolean incomingThreat,
                boolean losEvaluated, boolean hasLos, double threatScore
        ) {
            this.candidate = candidate;
            this.vel = vel;
            this.dist = dist;
            this.distSq = distSq;
            this.fuseTicks = fuseTicks;
            this.creeperSwelling = creeperSwelling;
            this.incomingEtaSec = incomingEtaSec;
            this.incomingThreat = incomingThreat;
            this.losEvaluated = losEvaluated;
            this.hasLos = hasLos;
            this.threatScore = threatScore;
        }
    }

    private static double round1(double v) {
        return Math.round(v * 10.0) / 10.0;
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }

    private static double round3(double v) {
        return Math.round(v * 1000.0) / 1000.0;
    }

    private static double round4(double v) {
        return Math.round(v * 10000.0) / 10000.0;
    }

    private static int clampInt(int v, int lo, int hi) {
        return Math.max(lo, Math.min(hi, v));
    }

    private static double clampDouble(double v, double lo, double hi) {
        if (!Double.isFinite(v)) {
            return lo;
        }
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
            throw new IllegalStateException("EntityRadar main-thread call failed: " + e.getMessage(), e);
        }
    }
}
