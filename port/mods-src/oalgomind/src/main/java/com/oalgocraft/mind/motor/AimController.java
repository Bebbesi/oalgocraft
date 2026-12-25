package com.oalgocraft.mind.motor;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Client-side camera aiming controller for Minecraft 26.4 / NeoForge 26.4.
 *
 * <p>Supports smooth human-like per-tick yaw/pitch interpolation or instant snap, shortest-arc
 * angle wrapping into {@code [-180, +180)}, ballistic gravity-arc pitch calculation, and iterative
 * moving-target lead prediction ({@code pos + vel * tof}).
 */
public final class AimController {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.aim");
    private static final float ALIGN_EPSILON_DEG = 0.05f;
    private static final double DEFAULT_SPEED_DEG_PER_TICK = 18.0;
    private static final double MAX_LEAD_TICKS = 100.0;
    private static final long MAIN_THREAD_TIMEOUT_MS = 3_000L;

    private final Object stateLock = new Object();
    private final AtomicBoolean registered = new AtomicBoolean(false);

    // Protected by stateLock
    private AimTarget activeTarget = null;

    private enum Mode {
        DIR,
        POINT,
        ENTITY
    }

    private enum AimPoint {
        EYE,
        CENTER,
        FEET
    }

    private record AimTarget(
            Mode mode,
            float targetYaw,
            float targetPitch,
            double tx,
            double ty,
            double tz,
            int entityId,
            UUID entityUuid,
            AimPoint aimPoint,
            boolean predictLead,
            double projectileSpeed,
            double gravity,
            double speedDegPerTick,
            boolean hold
    ) {
    }

    public AimController() {
    }

    /**
     * Idempotently registers this service, its RPC handlers, and the NeoForge client tick listener.
     */
    public void register() {
        if (!registered.compareAndSet(false, true)) {
            return;
        }
        MindContext ctx = MindContext.get();
        ctx.registerService(AimController.class, this);
        registerRpcs(ctx);
        NeoForge.EVENT_BUS.register(this);
        LOG.info("[oalgomind] AimController registered");
    }

    public void unregister() {
        if (!registered.compareAndSet(true, false)) {
            return;
        }
        try {
            NeoForge.EVENT_BUS.unregister(this);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Failed to unregister AimController: {}", t.toString());
        }
        stop();
    }

    public void registerRpcs(MindContext ctx) {
        if (ctx == null) {
            return;
        }
        ctx.registerRpc("aim.look", this::handleAimLook);
        ctx.registerRpc("aim.look_at", this::handleAimLookAt);
        ctx.registerRpc("aim.look_entity", this::handleAimLookEntity);
        ctx.registerRpc("aim.stop", this::handleAimStop);
    }

    // ------------------------------------------------------------------
    // Pure static math helpers (unit-testable without booting Minecraft)
    // ------------------------------------------------------------------

    /**
     * Normalizes an angle in degrees into {@code [-180, 180)}.
     */
    public static float wrapDegrees(float deg) {
        if (!Float.isFinite(deg)) {
            return 0.0f;
        }
        double d = deg % 360.0;
        if (d >= 180.0) {
            d -= 360.0;
        }
        if (d < -180.0) {
            d += 360.0;
        }
        return (float) d;
    }

    /**
     * Normalizes an angle in degrees into {@code [-180, 180)}.
     */
    public static double wrapDegrees(double deg) {
        if (!Double.isFinite(deg)) {
            return 0.0;
        }
        double d = deg % 360.0;
        if (d >= 180.0) {
            d -= 360.0;
        }
        if (d < -180.0) {
            d += 360.0;
        }
        return d;
    }

    /**
     * Clamps pitch to Minecraft's valid range {@code [-90, +90]} (negative = up, positive = down).
     */
    public static float clampPitch(float pitch) {
        if (!Float.isFinite(pitch)) {
            return 0.0f;
        }
        return Math.max(-90.0f, Math.min(90.0f, pitch));
    }

    /**
     * Returns the signed shortest-arc delta in {@code [-180, 180)} from {@code fromDeg} to {@code toDeg}.
     */
    public static float shortestAngleDelta(float fromDeg, float toDeg) {
        return wrapDegrees(toDeg - fromDeg);
    }

    /**
     * Steps {@code currentDeg} toward {@code targetDeg} by at most {@code maxStepDeg} degrees
     * along the shortest wrapped arc. A non-positive or non-finite {@code maxStepDeg} snaps instantly.
     */
    public static float stepAngle(float currentDeg, float targetDeg, float maxStepDeg) {
        float target = wrapDegrees(targetDeg);
        if (!Float.isFinite(maxStepDeg) || maxStepDeg <= 0.0f) {
            return target;
        }
        float delta = shortestAngleDelta(currentDeg, target);
        if (Math.abs(delta) <= maxStepDeg) {
            return target;
        }
        return wrapDegrees(currentDeg + Math.copySign(maxStepDeg, delta));
    }

    /**
     * Steps pitch linearly toward clamped {@code targetPitch} by at most {@code maxStepDeg}.
     */
    public static float stepPitch(float currentPitch, float targetPitch, float maxStepDeg) {
        float target = clampPitch(targetPitch);
        if (!Float.isFinite(maxStepDeg) || maxStepDeg <= 0.0f) {
            return target;
        }
        float delta = target - currentPitch;
        if (Math.abs(delta) <= maxStepDeg) {
            return target;
        }
        return clampPitch(currentPitch + Math.copySign(maxStepDeg, delta));
    }

    /**
     * Computes Minecraft {@code {yaw, pitch}} in degrees looking from {@code (sx, sy, sz)}
     * toward {@code (tx, ty, tz)}.
     */
    public static float[] computeYawPitch(
            double sx, double sy, double sz,
            double tx, double ty, double tz) {
        double dx = tx - sx;
        double dy = ty - sy;
        double dz = tz - sz;
        double horiz = Math.hypot(dx, dz);
        float yaw = wrapDegrees((float) Math.toDegrees(Math.atan2(-dx, dz)));
        float pitch = horiz < 1e-9
                ? (dy >= 0.0 ? -90.0f : 90.0f)
                : clampPitch((float) -Math.toDegrees(Math.atan2(dy, horiz)));
        return new float[]{yaw, pitch};
    }

    /**
     * Computes the ballistic low-arc Minecraft pitch (in degrees, where {@code -90} is straight up
     * and {@code +90} is straight down) required for a projectile launched at {@code speed}
     * (blocks/tick) under downward {@code gravity} (blocks/tick²) to hit offset {@code (dx, dy, dz)}.
     *
     * <p>Returns {@link Double#NaN} if the target is out of ballistic range or {@code speed <= 0}.
     * When {@code gravity <= 0}, returns the direct line-of-sight pitch.
     */
    public static double computeBallisticPitch(double dx, double dy, double dz, double speed, double gravity) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)
                || !Double.isFinite(speed) || !Double.isFinite(gravity) || speed <= 0.0) {
            return Double.NaN;
        }
        double r = Math.hypot(dx, dz);
        if (r < 1e-9) {
            if (Math.abs(dy) < 1e-9) {
                return 0.0;
            }
            return dy > 0.0 ? -90.0 : 90.0;
        }
        if (gravity <= 0.0) {
            return -Math.toDegrees(Math.atan2(dy, r));
        }

        double v2 = speed * speed;
        double v4 = v2 * v2;
        double disc = v4 - gravity * (gravity * r * r + 2.0 * dy * v2);
        if (disc < 0.0) {
            return Double.NaN;
        }
        double tanTheta = (v2 - Math.sqrt(disc)) / (gravity * r);
        double elevationRad = Math.atan(tanTheta);
        // Convert positive-up elevation angle into Minecraft's negative-up pitch convention.
        return Math.max(-90.0, Math.min(90.0, -Math.toDegrees(elevationRad)));
    }

    /**
     * Iteratively predicts target intercept position {@code pos + vel * tof} for a moving target.
     *
     * @return {@code double[]{predX, predY, predZ, tofTicks}}.
     */
    public static double[] predictLeadPosition(
            double sx, double sy, double sz,
            double tx, double ty, double tz,
            double vx, double vy, double vz,
            double projectileSpeed, double gravity) {
        if (!Double.isFinite(projectileSpeed) || projectileSpeed <= 0.0) {
            return new double[]{tx, ty, tz, 0.0};
        }
        double px = tx;
        double py = ty;
        double pz = tz;
        double tof = 0.0;

        for (int i = 0; i < 4; i++) {
            double dx = px - sx;
            double dy = py - sy;
            double dz = pz - sz;
            double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
            double pitch = gravity > 0.0 ? computeBallisticPitch(dx, dy, dz, projectileSpeed, gravity) : Double.NaN;
            if (Double.isFinite(pitch)) {
                double cosPitch = Math.cos(Math.toRadians(-pitch));
                double horiz = Math.hypot(dx, dz);
                double vxProj = Math.max(0.05, projectileSpeed * cosPitch);
                tof = horiz / vxProj;
            } else {
                tof = dist / projectileSpeed;
            }
            tof = Math.max(0.0, Math.min(MAX_LEAD_TICKS, tof));
            px = tx + vx * tof;
            py = ty + vy * tof;
            pz = tz + vz * tof;
        }
        return new double[]{px, py, pz, tof};
    }

    // ------------------------------------------------------------------
    // Programmatic aim API
    // ------------------------------------------------------------------

    /**
     * Snaps the player camera immediately to {@code (yaw, pitch)}.
     */
    public void lookDir(float yaw, float pitch) {
        lookDir(yaw, pitch, 0.0, false);
    }

    public void lookDir(float yaw, float pitch, double speedDegPerTick) {
        lookDir(yaw, pitch, speedDegPerTick, false);
    }

    public void lookDir(float yaw, float pitch, double speedDegPerTick, boolean hold) {
        float wYaw = wrapDegrees(yaw);
        float cPitch = clampPitch(pitch);
        AimTarget target = new AimTarget(
                Mode.DIR, wYaw, cPitch, 0.0, 0.0, 0.0,
                -1, null, AimPoint.CENTER, false, 0.0, 0.0,
                speedDegPerTick, hold
        );
        synchronized (stateLock) {
            this.activeTarget = target;
        }
        if (speedDegPerTick <= 0.0) {
            Minecraft mc = getClientSafe();
            if (mc != null && mc.isSameThread() && mc.player != null) {
                applyRotation(mc.player, wYaw, cPitch);
                if (!hold) {
                    synchronized (stateLock) {
                        if (this.activeTarget == target) {
                            this.activeTarget = null;
                        }
                    }
                }
            }
        }
    }

    /**
     * Aims smoothly (or snaps when {@code speedDegPerTick <= 0}) at world coordinate {@code (tx, ty, tz)}.
     */
    public void lookAt(double tx, double ty, double tz, double speedDegPerTick) {
        lookAt(tx, ty, tz, speedDegPerTick, 0.0, 0.0, false);
    }

    public void lookAt(
            double tx, double ty, double tz,
            double speedDegPerTick, double projectileSpeed, double gravity, boolean hold) {
        AimTarget target = new AimTarget(
                Mode.POINT, 0.0f, 0.0f, tx, ty, tz,
                -1, null, AimPoint.CENTER, false, projectileSpeed, gravity,
                speedDegPerTick, hold
        );
        synchronized (stateLock) {
            this.activeTarget = target;
        }
        if (speedDegPerTick <= 0.0) {
            Minecraft mc = getClientSafe();
            if (mc != null && mc.isSameThread() && mc.player != null && mc.level != null) {
                stepToward(mc, target, true);
            }
        }
    }

    public void lookEntity(
            int entityId, double speedDegPerTick, boolean predictLead,
            double projectileSpeed, double gravity, boolean headOffset, boolean hold) {
        AimTarget target = new AimTarget(
                Mode.ENTITY, 0.0f, 0.0f, 0.0, 0.0, 0.0,
                entityId, null, headOffset ? AimPoint.EYE : AimPoint.CENTER,
                predictLead, projectileSpeed, gravity, speedDegPerTick, hold
        );
        synchronized (stateLock) {
            this.activeTarget = target;
        }
        if (speedDegPerTick <= 0.0) {
            Minecraft mc = getClientSafe();
            if (mc != null && mc.isSameThread() && mc.player != null && mc.level != null) {
                stepToward(mc, target, true);
            }
        }
    }

    public void lookEntity(
            UUID entityUuid, double speedDegPerTick, boolean predictLead,
            double projectileSpeed, double gravity, boolean headOffset, boolean hold) {
        AimTarget target = new AimTarget(
                Mode.ENTITY, 0.0f, 0.0f, 0.0, 0.0, 0.0,
                -1, entityUuid, headOffset ? AimPoint.EYE : AimPoint.CENTER,
                predictLead, projectileSpeed, gravity, speedDegPerTick, hold
        );
        synchronized (stateLock) {
            this.activeTarget = target;
        }
        if (speedDegPerTick <= 0.0) {
            Minecraft mc = getClientSafe();
            if (mc != null && mc.isSameThread() && mc.player != null && mc.level != null) {
                stepToward(mc, target, true);
            }
        }
    }

    public void stop() {
        synchronized (stateLock) {
            this.activeTarget = null;
        }
    }

    public boolean isActive() {
        synchronized (stateLock) {
            return this.activeTarget != null;
        }
    }

    public boolean isAligned(float toleranceDeg) {
        Minecraft mc = getClientSafe();
        AimTarget target;
        synchronized (stateLock) {
            target = this.activeTarget;
        }
        if (target == null) {
            return true;
        }
        if (mc == null || mc.player == null || mc.level == null) {
            return false;
        }
        float[] desired = resolveDesiredAngles(mc, target);
        if (desired == null) {
            return false;
        }
        float dYaw = Math.abs(shortestAngleDelta(mc.player.getYRot(), desired[0]));
        float dPitch = Math.abs(mc.player.getXRot() - desired[1]);
        return dYaw <= toleranceDeg && dPitch <= toleranceDeg;
    }

    // ------------------------------------------------------------------
    // Per-tick interpolation
    // ------------------------------------------------------------------

    @SubscribeEvent
    public void onClientTick(ClientTickEvent.Post event) {
        Minecraft mc = getClientSafe();
        AimTarget target;
        synchronized (stateLock) {
            target = this.activeTarget;
        }
        if (target == null) {
            return;
        }
        if (mc == null || mc.player == null || mc.level == null) {
            stop();
            return;
        }
        stepToward(mc, target, false);
    }

    private void stepToward(Minecraft mc, AimTarget target, boolean forceSnap) {
        LocalPlayer player = mc.player;
        float[] desired = resolveDesiredAngles(mc, target);
        if (desired == null) {
            synchronized (stateLock) {
                if (this.activeTarget == target) {
                    this.activeTarget = null;
                }
            }
            return;
        }

        float maxStep = forceSnap || target.speedDegPerTick() <= 0.0
                ? 0.0f
                : (float) target.speedDegPerTick();

        float nextYaw = stepAngle(player.getYRot(), desired[0], maxStep);
        float nextPitch = stepPitch(player.getXRot(), desired[1], maxStep);
        applyRotation(player, nextYaw, nextPitch);

        float remYaw = Math.abs(shortestAngleDelta(nextYaw, desired[0]));
        float remPitch = Math.abs(nextPitch - desired[1]);
        if (!target.hold() && remYaw <= ALIGN_EPSILON_DEG && remPitch <= ALIGN_EPSILON_DEG) {
            synchronized (stateLock) {
                if (this.activeTarget == target) {
                    this.activeTarget = null;
                }
            }
        }
    }

    private float[] resolveDesiredAngles(Minecraft mc, AimTarget target) {
        if (target.mode() == Mode.DIR) {
            return new float[]{target.targetYaw(), target.targetPitch()};
        }
        Vec3 eye = mc.player.getEyePosition();
        double tx;
        double ty;
        double tz;
        double vx = 0.0;
        double vy = 0.0;
        double vz = 0.0;

        if (target.mode() == Mode.ENTITY) {
            Entity entity = findEntity(mc, target.entityId(), target.entityUuid());
            if (entity == null || entity.isRemoved() || !entity.isAlive()) {
                return null;
            }
            Vec3 aimPos = switch (target.aimPoint()) {
                case EYE -> entity.getEyePosition();
                case FEET -> entity.position();
                case CENTER -> entity.getBoundingBox().getCenter();
            };
            tx = aimPos.x;
            ty = aimPos.y;
            tz = aimPos.z;
            if (target.predictLead()) {
                Vec3 vel = entity.getDeltaMovement();
                vx = vel.x;
                vy = vel.y;
                vz = vel.z;
            }
        } else {
            tx = target.tx();
            ty = target.ty();
            tz = target.tz();
        }

        if (target.predictLead() && target.projectileSpeed() > 0.0) {
            double[] lead = predictLeadPosition(
                    eye.x, eye.y, eye.z,
                    tx, ty, tz,
                    vx, vy, vz,
                    target.projectileSpeed(),
                    target.gravity()
            );
            tx = lead[0];
            ty = lead[1];
            tz = lead[2];
        }

        float[] yp = computeYawPitch(eye.x, eye.y, eye.z, tx, ty, tz);
        if (target.gravity() > 0.0 && target.projectileSpeed() > 0.0) {
            double bPitch = computeBallisticPitch(
                    tx - eye.x, ty - eye.y, tz - eye.z,
                    target.projectileSpeed(), target.gravity()
            );
            if (Double.isFinite(bPitch)) {
                yp[1] = clampPitch((float) bPitch);
            }
        }
        return yp;
    }

    private static Entity findEntity(Minecraft mc, int entityId, UUID uuid) {
        if (mc.level == null) {
            return null;
        }
        if (entityId >= 0) {
            Entity e = mc.level.getEntity(entityId);
            if (e != null) {
                return e;
            }
        }
        if (uuid != null) {
            for (Entity e : mc.level.entitiesForRendering()) {
                if (uuid.equals(e.getUUID())) {
                    return e;
                }
            }
        }
        return null;
    }

    private static void applyRotation(LocalPlayer player, float yaw, float pitch) {
        float wYaw = wrapDegrees(yaw);
        float cPitch = clampPitch(pitch);
        player.setYRot(wYaw);
        player.setXRot(cPitch);
        player.setYHeadRot(wYaw);
    }

    // ------------------------------------------------------------------
    // RPC Handlers
    // ------------------------------------------------------------------

    private JsonObject handleAimLook(JsonObject params) {
        if (params == null || !params.has("yaw") || !params.has("pitch")) {
            return JsonUtil.err("INVALID_PARAMS", "yaw and pitch are required");
        }
        float yaw = wrapDegrees((float) JsonUtil.getDouble(params, "yaw", 0.0));
        float pitch = clampPitch((float) JsonUtil.getDouble(params, "pitch", 0.0));
        boolean instant = JsonUtil.getBool(params, "instant", false);
        double speed = instant ? 0.0 : readSpeed(params, 0.0);
        boolean hold = JsonUtil.getBool(params, "hold", false);

        return runOnClientThread(() -> {
            Minecraft mc = getClientSafe();
            if (mc == null || mc.player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
            }
            lookDir(yaw, pitch, speed, hold);
            JsonObject res = JsonUtil.ok();
            res.addProperty("yaw", yaw);
            res.addProperty("pitch", pitch);
            res.addProperty("speedDegPerTick", speed);
            res.addProperty("hold", hold);
            return res;
        });
    }

    private JsonObject handleAimLookAt(JsonObject params) {
        if (params == null || !params.has("x") || !params.has("y") || !params.has("z")) {
            return JsonUtil.err("INVALID_PARAMS", "x, y, and z are required");
        }
        double x = JsonUtil.getDouble(params, "x", 0.0);
        double y = JsonUtil.getDouble(params, "y", 0.0);
        double z = JsonUtil.getDouble(params, "z", 0.0);
        boolean instant = JsonUtil.getBool(params, "instant", false);
        double speed = instant ? 0.0 : readSpeed(params, DEFAULT_SPEED_DEG_PER_TICK);
        double projSpeed = JsonUtil.getDouble(params, "projectileSpeed", 0.0);
        double gravity = JsonUtil.getDouble(params, "gravity", 0.0);
        boolean hold = JsonUtil.getBool(params, "hold", false);

        return runOnClientThread(() -> {
            Minecraft mc = getClientSafe();
            if (mc == null || mc.player == null || mc.level == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
            }
            lookAt(x, y, z, speed, projSpeed, gravity, hold);
            Vec3 eye = mc.player.getEyePosition();
            float[] yp = computeYawPitch(eye.x, eye.y, eye.z, x, y, z);
            if (gravity > 0.0 && projSpeed > 0.0) {
                double bp = computeBallisticPitch(x - eye.x, y - eye.y, z - eye.z, projSpeed, gravity);
                if (Double.isFinite(bp)) {
                    yp[1] = clampPitch((float) bp);
                }
            }
            JsonObject res = JsonUtil.ok();
            res.addProperty("targetYaw", yp[0]);
            res.addProperty("targetPitch", yp[1]);
            res.addProperty("speedDegPerTick", speed);
            res.addProperty("hold", hold);
            return res;
        });
    }

    private JsonObject handleAimLookEntity(JsonObject params) {
        if (params == null || (!params.has("id") && !params.has("entityId") && !params.has("uuid"))) {
            return JsonUtil.err("INVALID_PARAMS", "id, entityId, or uuid is required");
        }
        int entityId = params.has("id")
                ? JsonUtil.getInt(params, "id", -1)
                : JsonUtil.getInt(params, "entityId", -1);
        UUID uuid = null;
        if (params.has("uuid")) {
            try {
                uuid = UUID.fromString(JsonUtil.getString(params, "uuid", ""));
            } catch (IllegalArgumentException e) {
                return JsonUtil.err("INVALID_UUID", "Malformed entity uuid");
            }
        }
        boolean instant = JsonUtil.getBool(params, "instant", false);
        double speed = instant ? 0.0 : readSpeed(params, DEFAULT_SPEED_DEG_PER_TICK);
        boolean predictLead = JsonUtil.getBool(params, "predictLead", false);
        double projSpeed = JsonUtil.getDouble(params, "projectileSpeed", 0.0);
        double gravity = JsonUtil.getDouble(params, "gravity", 0.0);
        boolean hold = JsonUtil.getBool(params, "hold", true);
        String aimPointStr = JsonUtil.getString(params, "aimPoint", "center").toLowerCase(Locale.ROOT);
        AimPoint aimPoint = switch (aimPointStr) {
            case "eye", "head" -> AimPoint.EYE;
            case "feet", "base" -> AimPoint.FEET;
            default -> AimPoint.CENTER;
        };

        final UUID finalUuid = uuid;
        return runOnClientThread(() -> {
            Minecraft mc = getClientSafe();
            if (mc == null || mc.player == null || mc.level == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
            }
            Entity entity = findEntity(mc, entityId, finalUuid);
            if (entity == null || entity.isRemoved()) {
                return JsonUtil.err("ENTITY_NOT_FOUND", "Target entity not found in client level");
            }
            AimTarget target = new AimTarget(
                    Mode.ENTITY, 0.0f, 0.0f, 0.0, 0.0, 0.0,
                    entity.getId(), entity.getUUID(), aimPoint,
                    predictLead, projSpeed, gravity, speed, hold
            );
            synchronized (stateLock) {
                this.activeTarget = target;
            }
            if (speed <= 0.0) {
                stepToward(mc, target, true);
            }
            JsonObject res = JsonUtil.ok();
            res.addProperty("entityId", entity.getId());
            res.addProperty("uuid", entity.getUUID().toString());
            res.addProperty("aimPoint", aimPoint.name().toLowerCase(Locale.ROOT));
            res.addProperty("predictLead", predictLead);
            res.addProperty("speedDegPerTick", speed);
            res.addProperty("hold", hold);
            return res;
        });
    }

    private JsonObject handleAimStop(JsonObject params) {
        stop();
        JsonObject res = JsonUtil.ok();
        res.addProperty("stopped", true);
        return res;
    }

    private static double readSpeed(JsonObject params, double fallback) {
        if (params.has("speedDegPerTick")) {
            return JsonUtil.getDouble(params, "speedDegPerTick", fallback);
        }
        if (params.has("speed")) {
            return JsonUtil.getDouble(params, "speed", fallback);
        }
        return fallback;
    }

    private static Minecraft getClientSafe() {
        try {
            return Minecraft.getInstance();
        } catch (Throwable t) {
            return null;
        }
    }

    private static JsonObject runOnClientThread(Supplier<JsonObject> supplier) {
        Minecraft mc = getClientSafe();
        if (mc == null) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client not available");
        }
        if (mc.isSameThread()) {
            try {
                return supplier.get();
            } catch (Throwable t) {
                return JsonUtil.err("CLIENT_ERROR", String.valueOf(t.getMessage()));
            }
        }
        CompletableFuture<JsonObject> future = new CompletableFuture<>();
        mc.execute(() -> {
            try {
                future.complete(supplier.get());
            } catch (Throwable t) {
                future.complete(JsonUtil.err("CLIENT_ERROR", String.valueOf(t.getMessage())));
            }
        });
        try {
            return future.get(MAIN_THREAD_TIMEOUT_MS, TimeUnit.MILLISECONDS);
        } catch (Exception e) {
            return JsonUtil.err("TIMEOUT", "Timed out waiting for client thread: " + e.getMessage());
        }
    }
}
