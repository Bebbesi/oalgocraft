package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.Entity;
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
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.ClipContext;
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

    public EntityRadar() {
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
    // Live MC 26.4 scanning
    // -------------------------------------------------------------------------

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

            List<ScannedEntity> entries = collectEntities(level, player, r, normFilter, normType, checkLos);
            entries.sort(Comparator.comparingDouble(ScannedEntity::distance));

            JsonArray arr = new JsonArray();
            int limit = Math.min(cap, entries.size());
            for (int i = 0; i < limit; i++) {
                arr.add(entries.get(i).json());
            }

            JsonObject out = JsonUtil.ok();
            out.addProperty("radius", r);
            out.addProperty("filter", normFilter);
            out.addProperty("totalMatched", entries.size());
            out.addProperty("returned", limit);
            out.add("entities", arr);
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

            List<ScannedEntity> entries = collectEntities(level, player, r, "all", "", true);
            List<ScannedEntity> threatList = new ArrayList<>();
            for (ScannedEntity se : entries) {
                if (se.threatScore() > 0.0) {
                    threatList.add(se);
                }
            }
            threatList.sort(Comparator.comparingDouble(ScannedEntity::threatScore).reversed()
                    .thenComparingDouble(ScannedEntity::distance));

            JsonArray arr = new JsonArray();
            int limit = Math.min(cap, threatList.size());
            for (int i = 0; i < limit; i++) {
                arr.add(threatList.get(i).json());
            }

            double maxScore = threatList.isEmpty() ? 0.0 : threatList.get(0).threatScore();
            JsonObject out = JsonUtil.ok();
            out.addProperty("radius", r);
            out.addProperty("threatCount", threatList.size());
            out.addProperty("highestThreatScore", maxScore);
            out.add("threats", arr);
            return out;
        });
    }

    private List<ScannedEntity> collectEntities(
            ClientLevel level,
            LocalPlayer player,
            double radius,
            String filter,
            String typeContains,
            boolean checkLos
    ) {
        double px = player.getX();
        double py = player.getY();
        double pz = player.getZ();
        float yaw = player.getYRot();
        Vec3 eyePos = player.getEyePosition();
        double radiusSq = radius * radius;

        // First collect distance-sorted candidates so expensive LOS raycasts prioritize closest entities.
        List<Candidate> candidates = new ArrayList<>();
        for (Entity entity : level.entitiesForRendering()) {
            if (entity == null || entity == player || entity.isRemoved()) {
                continue;
            }
            double dx = entity.getX() - px;
            double dy = entity.getY() - py;
            double dz = entity.getZ() - pz;
            double distSq = dx * dx + dy * dy + dz * dz;
            if (distSq > radiusSq) {
                continue;
            }
            Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType());
            String typeId = key != null ? key.toString() : "";
            if (!typeContains.isEmpty() && !typeId.toLowerCase(Locale.ROOT).contains(typeContains)) {
                continue;
            }
            candidates.add(new Candidate(entity, typeId, Math.sqrt(distSq)));
        }
        candidates.sort(Comparator.comparingDouble(Candidate::distance));

        List<ScannedEntity> results = new ArrayList<>();
        int losChecked = 0;

        for (Candidate c : candidates) {
            Entity entity = c.entity();
            String fullClass = entity.getClass().getName();
            String vehicleModHint = detectVehicleModHint(fullClass);

            boolean isPlayer = entity instanceof Player;
            boolean isItem = entity instanceof ItemEntity;
            boolean isProjectile = entity instanceof Projectile;
            boolean isHostile = entity instanceof Enemy
                    || entity.getType().getCategory() == MobCategory.MONSTER
                    || (entity instanceof Mob mob && mob.isAggressive());
            boolean isPassive = !isHostile && !isPlayer
                    && (entity instanceof Animal
                    || entity instanceof AmbientCreature
                    || entity instanceof AbstractVillager
                    || (entity instanceof LivingEntity && entity.getType().getCategory().isFriendly()));
            boolean isVehicle = entity instanceof VehicleEntity
                    || entity instanceof AbstractBoat
                    || entity instanceof AbstractMinecart
                    || entity.isVehicle()
                    || !vehicleModHint.isEmpty();

            boolean isExplosive = false;
            int fuseTicks = -1;
            float creeperSwelling = 0.0f;
            if (entity instanceof PrimedTnt tnt) {
                isExplosive = true;
                fuseTicks = tnt.getFuse();
            } else if (entity instanceof EndCrystal) {
                isExplosive = true;
            } else if (entity instanceof Creeper creeper) {
                creeperSwelling = creeper.getSwelling(1.0f);
                if (creeper.getSwellDir() > 0 || creeper.isIgnited() || creeperSwelling > 0.05f) {
                    isExplosive = true;
                }
            }

            if (!matchesFilter(filter, isHostile, isPassive, isItem, isProjectile, isPlayer, isVehicle, isExplosive)) {
                continue;
            }

            double ex = entity.getX();
            double ey = entity.getY();
            double ez = entity.getZ();
            Vec3 vel = entity.getDeltaMovement();
            double speed = vel.length();

            double bearing = computeRelativeBearingDeg(px, pz, yaw, ex, ez);
            double elev = computeElevationDeg(ex - px, entity.getEyePosition().y - eyePos.y, ez - pz);

            double incomingEtaSec = -1.0;
            boolean incomingThreat = false;
            if (isProjectile) {
                incomingEtaSec = computeProjectileEtaSeconds(
                        px - ex, eyePos.y - ey, pz - ez,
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
                Vec3 targetPos = entity.getBoundingBox().getCenter();
                HitResult hit = level.clip(new ClipContext(
                        eyePos, targetPos,
                        ClipContext.Block.COLLIDER,
                        ClipContext.Fluid.NONE,
                        player
                ));
                hasLos = hit.getType() == HitResult.Type.MISS;
            }

            double threatScore = computeThreatScore(
                    isHostile, isExplosive, isProjectile, incomingEtaSec, c.distance(), losEvaluated && hasLos);

            JsonObject o = new JsonObject();
            o.addProperty("id", entity.getId());
            o.addProperty("uuid", entity.getUUID().toString());
            o.addProperty("typeId", c.typeId());
            o.addProperty("className", entity.getClass().getSimpleName());
            Component custom = entity.getCustomName();
            o.addProperty("customName", custom != null ? custom.getString() : "");
            Component disp = entity.getDisplayName();
            o.addProperty("displayName", disp != null ? disp.getString() : entity.getName().getString());

            o.addProperty("x", round3(ex));
            o.addProperty("y", round3(ey));
            o.addProperty("z", round3(ez));
            o.addProperty("vx", round4(vel.x));
            o.addProperty("vy", round4(vel.y));
            o.addProperty("vz", round4(vel.z));
            o.addProperty("speed", round4(speed));
            o.addProperty("distance", round2(c.distance()));
            o.addProperty("relativeBearingDeg", round1(bearing));
            o.addProperty("elevationDeg", round1(elev));

            o.addProperty("isHostile", isHostile);
            o.addProperty("isPassive", isPassive);
            o.addProperty("isItem", isItem);
            o.addProperty("isProjectile", isProjectile);
            o.addProperty("isPlayer", isPlayer);
            o.addProperty("isVehicle", isVehicle);
            o.addProperty("isExplosive", isExplosive);
            o.addProperty("vs2Hint", "valkyrienskies".equals(vehicleModHint) || "eureka".equals(vehicleModHint));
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

            results.add(new ScannedEntity(c.distance(), threatScore, o));
        }

        return results;
    }

    private static boolean matchesFilter(
            String filter,
            boolean isHostile,
            boolean isPassive,
            boolean isItem,
            boolean isProjectile,
            boolean isPlayer,
            boolean isVehicle,
            boolean isExplosive
    ) {
        if (filter == null || filter.isEmpty() || filter.equals("all")) {
            return true;
        }
        return switch (filter) {
            case "hostile", "enemy", "mob" -> isHostile;
            case "passive", "friendly", "animal" -> isPassive;
            case "item", "items", "drop" -> isItem;
            case "projectile", "projectiles" -> isProjectile;
            case "player", "players" -> isPlayer;
            case "vehicle", "vehicles", "ship" -> isVehicle;
            case "explosive", "explosives" -> isExplosive;
            case "threat", "threats" -> isHostile || isExplosive || isProjectile;
            default -> true;
        };
    }

    private static JsonObject summarizeItem(ItemStack stack) {
        JsonObject o = new JsonObject();
        if (stack == null || stack.isEmpty()) {
            o.addProperty("empty", true);
            o.addProperty("id", "");
            o.addProperty("count", 0);
            return o;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        o.addProperty("empty", false);
        o.addProperty("id", key != null ? key.toString() : "");
        o.addProperty("count", stack.getCount());
        Component hover = stack.getHoverName();
        o.addProperty("name", hover != null ? hover.getString() : "");
        return o;
    }

    private record Candidate(Entity entity, String typeId, double distance) {
    }

    private record ScannedEntity(double distance, double threatScore, JsonObject json) {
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
