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
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Client-side camera aiming controller for Minecraft 26.4 / NeoForge 26.4.
 *
 * <p>Supports smooth critically-damped jitter-free per-tick yaw/pitch tracking (0 B/tick math)
 * or instant snap, shortest-arc angle wrapping into {@code [-180, +180)}, ballistic gravity-arc
 * pitch calculation, and iterative moving-target lead prediction ({@code pos + vel * tof}).
 */
public final class AimController {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.aim");
    private static final float ALIGN_EPSILON_DEG = 0.05f;
    private static final double DEFAULT_SPEED_DEG_PER_TICK = 18.0;
    private static final double MAX_LEAD_TICKS = 100.0;
    private static final long MAIN_THREAD_TIMEOUT_MS = 3_000L;

    /**
     * Default critically-damped smooth time in ticks ({@code omega = 2 / T = 2.0 tick^-1}).
     * Satisfies {@code (1 + omega)^2 * exp(-omega) > 1}, guaranteeing zero overshoot even when
     * decelerating out of full-speed angular cruise.
     */
    public static final float DEFAULT_SMOOTH_TIME_TICKS = 1.0f;

    /**
     * Sub-pixel micro-jitter deadband in degrees: when error is within this band and angular
     * velocity has settled, continuous tracking holds rock-steady without chasing noise.
     */
    public static final float JITTER_DEADBAND_DEG = 0.02f;

    private static final float JITTER_VEL_EPS = 0.05f;
    private static final double RAD_TO_DEG = 180.0 / Math.PI;
    private static final double DEG_TO_RAD = Math.PI / 180.0;

    private final Object stateLock = new Object();
    private final AtomicBoolean registered = new AtomicBoolean(false);

    // Volatile fast-path flag checked on every client tick before touching stateLock.
    private volatile boolean active = false;

    // Target parameters protected by stateLock (primitive fields => 0 B allocated on target updates).
    private long targetGeneration = 0L;
    private Mode targetMode = Mode.DIR;
    private float targetYaw = 0.0f;
    private float targetPitch = 0.0f;
    private double targetX = 0.0;
    private double targetY = 0.0;
    private double targetZ = 0.0;
    private int targetEntityId = -1;
    private UUID targetEntityUuid = null;
    private AimPoint targetAimPoint = AimPoint.CENTER;
    private boolean targetPredictLead = false;
    private double targetProjectileSpeed = 0.0;
    private double targetGravity = 0.0;
    private double targetSpeedDegPerTick = 0.0;
    private float targetSmoothTimeTicks = DEFAULT_SMOOTH_TIME_TICKS;
    private boolean targetLinear = false;
    private boolean targetHold = false;

    // Client-thread-only zero-allocation tracking state & scratch buffers.
    private final float[] aimVelocity = new float[2]; // [0] = yaw deg/tick, [1] = pitch deg/tick
    private final float[] resolvedAngles = new float[2]; // [0] = desiredYaw, [1] = desiredPitch
    private final double[] leadScratch = new double[4]; // [px, py, pz, tof]
    private Mode lastTickMode = null;
    private int lastTickEntityId = -1;
    private UUID lastTickEntityUuid = null;
    private int cachedUuidEntityId = -1;
    private UUID cachedUuidKey = null;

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
     * Fast overflow-safe Euclidean hypot using hardware {@code sqrtsd} for normal world coordinates.
     */
    private static double fastHypot(double a, double b) {
        double aa = Math.abs(a);
        double ab = Math.abs(b);
        if (aa > 1e150 || ab > 1e150 || (aa > 0.0 && aa < 1e-150) || (ab > 0.0 && ab < 1e-150)) {
            return Math.hypot(a, b);
        }
        return Math.sqrt(a * a + b * b);
    }

    /**
     * Normalizes an angle in degrees into {@code [-180, 180)}.
     */
    public static float wrapDegrees(float deg) {
        if (deg >= -180.0f && deg < 180.0f) {
            return deg;
        }
        if (!Float.isFinite(deg)) {
            return 0.0f;
        }
        double d = deg;
        if (d >= 180.0 && d < 540.0) {
            return (float) (d - 360.0);
        }
        if (d < -180.0 && d >= -540.0) {
            return (float) (d + 360.0);
        }
        d %= 360.0;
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
        if (deg >= -180.0 && deg < 180.0) {
            return deg;
        }
        if (!Double.isFinite(deg)) {
            return 0.0;
        }
        if (deg >= 180.0 && deg < 540.0) {
            return deg - 360.0;
        }
        if (deg < -180.0 && deg >= -540.0) {
            return deg + 360.0;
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
        if (pitch < -90.0f) {
            return -90.0f;
        }
        return pitch > 90.0f ? 90.0f : pitch;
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
     * Advances {@code currentDeg} toward {@code targetDeg} along the shortest wrapped arc using an
     * exact analytical critically-damped spring ({@code zeta = 1}), updating
     * {@code velocityInOut[velIndex]} in place with {@code 0 B} heap allocation.
     *
     * <p>Unconditionally stable for any positive {@code smoothTimeTicks} and {@code dtTicks},
     * strictly honors {@code |step| <= maxSpeedDegPerTick * dtTicks}, prevents overshoot into
     * stationary targets, and rejects sub-pixel micro-jitter inside {@link #JITTER_DEADBAND_DEG}.
     */
    public static float stepAngleCriticallyDamped(
            float currentDeg,
            float targetDeg,
            float[] velocityInOut,
            int velIndex,
            float maxSpeedDegPerTick,
            float smoothTimeTicks,
            float dtTicks) {
        float current = wrapDegrees(currentDeg);
        float target = wrapDegrees(targetDeg);
        boolean hasVelSlot = velocityInOut != null && velIndex >= 0 && velIndex < velocityInOut.length;

        if (!Float.isFinite(maxSpeedDegPerTick) || maxSpeedDegPerTick <= 0.0f
                || !Float.isFinite(smoothTimeTicks) || smoothTimeTicks <= 0.0f) {
            if (hasVelSlot) {
                velocityInOut[velIndex] = 0.0f;
            }
            return target;
        }
        if (!Float.isFinite(dtTicks) || dtTicks <= 0.0f) {
            return current;
        }

        float vel = hasVelSlot ? velocityInOut[velIndex] : 0.0f;
        if (!Float.isFinite(vel)) {
            vel = 0.0f;
        }

        float toTarget = shortestAngleDelta(current, target);
        float absErr = Math.abs(toTarget);
        if (absErr <= JITTER_DEADBAND_DEG && Math.abs(vel) <= JITTER_VEL_EPS) {
            if (hasVelSlot) {
                velocityInOut[velIndex] = 0.0f;
            }
            return current;
        }

        double maxSpeed = maxSpeedDegPerTick;
        double v = vel;
        if (v > maxSpeed) {
            v = maxSpeed;
        } else if (v < -maxSpeed) {
            v = -maxSpeed;
        }

        double dt = dtTicks;
        double omega = 2.0 / Math.max(1e-4, smoothTimeTicks);
        double e = -toTarget; // signed shortest-arc error (current - target)
        double decay = Math.exp(-omega * dt);
        double c2 = v + omega * e;
        double eNext = (e + c2 * dt) * decay;
        double vNext = (v - omega * c2 * dt) * decay;

        double delta = eNext - e;
        double maxStep = maxSpeed * dt;
        if (delta > maxStep) {
            delta = maxStep;
            vNext = maxSpeed;
        } else if (delta < -maxStep) {
            delta = -maxStep;
            vNext = -maxSpeed;
        }

        // Prevent crossing past target (zero overshoot even after abrupt target jumps).
        double newErr = e + delta;
        if ((e < 0.0 && newErr > 0.0) || (e > 0.0 && newErr < 0.0)) {
            delta = -e;
            vNext = 0.0;
        } else if (vNext > maxSpeed) {
            vNext = maxSpeed;
        } else if (vNext < -maxSpeed) {
            vNext = -maxSpeed;
        }

        if (hasVelSlot) {
            velocityInOut[velIndex] = (float) vNext;
        }
        return wrapDegrees((float) (current + delta));
    }

    /**
     * Advances {@code currentPitch} toward clamped {@code targetPitch} using an exact analytical
     * critically-damped spring ({@code zeta = 1}), updating {@code velocityInOut[velIndex]} in
     * place with {@code 0 B} heap allocation.
     */
    public static float stepPitchCriticallyDamped(
            float currentPitch,
            float targetPitch,
            float[] velocityInOut,
            int velIndex,
            float maxSpeedDegPerTick,
            float smoothTimeTicks,
            float dtTicks) {
        float current = clampPitch(currentPitch);
        float target = clampPitch(targetPitch);
        boolean hasVelSlot = velocityInOut != null && velIndex >= 0 && velIndex < velocityInOut.length;

        if (!Float.isFinite(maxSpeedDegPerTick) || maxSpeedDegPerTick <= 0.0f
                || !Float.isFinite(smoothTimeTicks) || smoothTimeTicks <= 0.0f) {
            if (hasVelSlot) {
                velocityInOut[velIndex] = 0.0f;
            }
            return target;
        }
        if (!Float.isFinite(dtTicks) || dtTicks <= 0.0f) {
            return current;
        }

        float vel = hasVelSlot ? velocityInOut[velIndex] : 0.0f;
        if (!Float.isFinite(vel)) {
            vel = 0.0f;
        }

        float toTarget = target - current;
        if (Math.abs(toTarget) <= JITTER_DEADBAND_DEG && Math.abs(vel) <= JITTER_VEL_EPS) {
            if (hasVelSlot) {
                velocityInOut[velIndex] = 0.0f;
            }
            return current;
        }

        double maxSpeed = maxSpeedDegPerTick;
        double v = vel;
        if (v > maxSpeed) {
            v = maxSpeed;
        } else if (v < -maxSpeed) {
            v = -maxSpeed;
        }

        double dt = dtTicks;
        double omega = 2.0 / Math.max(1e-4, smoothTimeTicks);
        double e = -toTarget;
        double decay = Math.exp(-omega * dt);
        double c2 = v + omega * e;
        double eNext = (e + c2 * dt) * decay;
        double vNext = (v - omega * c2 * dt) * decay;

        double delta = eNext - e;
        double maxStep = maxSpeed * dt;
        if (delta > maxStep) {
            delta = maxStep;
            vNext = maxSpeed;
        } else if (delta < -maxStep) {
            delta = -maxStep;
            vNext = -maxSpeed;
        }

        double newErr = e + delta;
        if ((e < 0.0 && newErr > 0.0) || (e > 0.0 && newErr < 0.0)) {
            delta = -e;
            vNext = 0.0;
        } else if (vNext > maxSpeed) {
            vNext = maxSpeed;
        } else if (vNext < -maxSpeed) {
            vNext = -maxSpeed;
        }

        float rawNext = (float) (current + delta);
        float clamped = clampPitch(rawNext);
        if ((clamped == -90.0f && vNext < 0.0) || (clamped == 90.0f && vNext > 0.0)) {
            vNext = 0.0;
        }
        if (hasVelSlot) {
            velocityInOut[velIndex] = (float) vNext;
        }
        return clamped;
    }

    /**
     * Zero-allocation scalar Minecraft yaw computation for offset {@code (dx, dz)}.
     */
    public static float computeYaw(double dx, double dz) {
        return wrapDegrees((float) (Math.atan2(-dx, dz) * RAD_TO_DEG));
    }

    /**
     * Zero-allocation scalar Minecraft pitch computation for offset {@code (dx, dy, dz)}.
     */
    public static float computePitch(double dx, double dy, double dz) {
        double horiz = fastHypot(dx, dz);
        return horiz < 1e-9
                ? (dy >= 0.0 ? -90.0f : 90.0f)
                : clampPitch((float) (-Math.atan2(dy, horiz) * RAD_TO_DEG));
    }

    /**
     * Zero-allocation Minecraft {@code {yaw, pitch}} writer into {@code outYawPitch[0..1]}.
     */
    public static void computeYawPitchInto(
            double sx, double sy, double sz,
            double tx, double ty, double tz,
            float[] outYawPitch) {
        double dx = tx - sx;
        double dy = ty - sy;
        double dz = tz - sz;
        double horiz = fastHypot(dx, dz);
        outYawPitch[0] = wrapDegrees((float) (Math.atan2(-dx, dz) * RAD_TO_DEG));
        outYawPitch[1] = horiz < 1e-9
                ? (dy >= 0.0 ? -90.0f : 90.0f)
                : clampPitch((float) (-Math.atan2(dy, horiz) * RAD_TO_DEG));
    }

    /**
     * Computes Minecraft {@code {yaw, pitch}} in degrees looking from {@code (sx, sy, sz)}
     * toward {@code (tx, ty, tz)}.
     */
    public static float[] computeYawPitch(
            double sx, double sy, double sz,
            double tx, double ty, double tz) {
        float[] out = new float[2];
        computeYawPitchInto(sx, sy, sz, tx, ty, tz, out);
        return out;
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
        double r = fastHypot(dx, dz);
        if (r < 1e-9) {
            if (Math.abs(dy) < 1e-9) {
                return 0.0;
            }
            return dy > 0.0 ? -90.0 : 90.0;
        }
        if (gravity <= 0.0) {
            return -Math.atan2(dy, r) * RAD_TO_DEG;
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
        double pitch = -elevationRad * RAD_TO_DEG;
        if (pitch < -90.0) {
            return -90.0;
        }
        return pitch > 90.0 ? 90.0 : pitch;
    }

    /**
     * Zero-allocation iterative intercept predictor {@code pos + vel * tof} writing
     * {@code [predX, predY, predZ, tofTicks]} into {@code outPosAndTof} (length >= 4) and
     * returning {@code tofTicks}.
     */
    public static double predictLeadPositionInto(
            double sx, double sy, double sz,
            double tx, double ty, double tz,
            double vx, double vy, double vz,
            double projectileSpeed, double gravity,
            double[] outPosAndTof) {
        if (!Double.isFinite(projectileSpeed) || projectileSpeed <= 0.0) {
            if (outPosAndTof != null && outPosAndTof.length >= 4) {
                outPosAndTof[0] = tx;
                outPosAndTof[1] = ty;
                outPosAndTof[2] = tz;
                outPosAndTof[3] = 0.0;
            }
            return 0.0;
        }

        boolean stationary = (vx == 0.0 && vy == 0.0 && vz == 0.0);
        int maxIter = stationary ? 1 : 4;
        double px = tx;
        double py = ty;
        double pz = tz;
        double tof = 0.0;
        double invSpeed = 1.0 / projectileSpeed;

        for (int i = 0; i < maxIter; i++) {
            double dx = px - sx;
            double dy = py - sy;
            double dz = pz - sz;
            double horiz = fastHypot(dx, dz);
            double prevTof = tof;

            double pitch = gravity > 0.0 ? computeBallisticPitch(dx, dy, dz, projectileSpeed, gravity) : Double.NaN;
            if (Double.isFinite(pitch)) {
                double cosPitch = Math.cos(-pitch * DEG_TO_RAD);
                double vxProj = Math.max(0.05, projectileSpeed * cosPitch);
                tof = horiz / vxProj;
            } else {
                double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
                tof = dist * invSpeed;
            }
            if (tof < 0.0) {
                tof = 0.0;
            } else if (tof > MAX_LEAD_TICKS) {
                tof = MAX_LEAD_TICKS;
            }
            if (!stationary) {
                px = tx + vx * tof;
                py = ty + vy * tof;
                pz = tz + vz * tof;
                if (i >= 1 && Math.abs(tof - prevTof) < 1e-5) {
                    break;
                }
            }
        }

        if (outPosAndTof != null && outPosAndTof.length >= 4) {
            outPosAndTof[0] = px;
            outPosAndTof[1] = py;
            outPosAndTof[2] = pz;
            outPosAndTof[3] = tof;
        }
        return tof;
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
        double[] out = new double[4];
        predictLeadPositionInto(sx, sy, sz, tx, ty, tz, vx, vy, vz, projectileSpeed, gravity, out);
        return out;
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
        lookDir(yaw, pitch, speedDegPerTick, hold, DEFAULT_SMOOTH_TIME_TICKS, false);
    }

    private void lookDir(
            float yaw, float pitch, double speedDegPerTick, boolean hold,
            float smoothTimeTicks, boolean linear) {
        float wYaw = wrapDegrees(yaw);
        float cPitch = clampPitch(pitch);
        long gen;
        synchronized (stateLock) {
            gen = ++this.targetGeneration;
            this.targetMode = Mode.DIR;
            this.targetYaw = wYaw;
            this.targetPitch = cPitch;
            this.targetX = 0.0;
            this.targetY = 0.0;
            this.targetZ = 0.0;
            this.targetEntityId = -1;
            this.targetEntityUuid = null;
            this.targetAimPoint = AimPoint.CENTER;
            this.targetPredictLead = false;
            this.targetProjectileSpeed = 0.0;
            this.targetGravity = 0.0;
            this.targetSpeedDegPerTick = speedDegPerTick;
            this.targetSmoothTimeTicks = smoothTimeTicks;
            this.targetLinear = linear;
            this.targetHold = hold;
            this.active = true;
        }
        if (speedDegPerTick <= 0.0) {
            Minecraft mc = getClientSafe();
            if (mc != null && mc.isSameThread() && mc.player != null) {
                resetClientTrackingState();
                applyRotation(mc.player, wYaw, cPitch);
                if (!hold) {
                    clearIfSameGeneration(gen);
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
        lookAt(tx, ty, tz, speedDegPerTick, projectileSpeed, gravity, hold, DEFAULT_SMOOTH_TIME_TICKS, false);
    }

    private void lookAt(
            double tx, double ty, double tz,
            double speedDegPerTick, double projectileSpeed, double gravity, boolean hold,
            float smoothTimeTicks, boolean linear) {
        synchronized (stateLock) {
            ++this.targetGeneration;
            this.targetMode = Mode.POINT;
            this.targetYaw = 0.0f;
            this.targetPitch = 0.0f;
            this.targetX = tx;
            this.targetY = ty;
            this.targetZ = tz;
            this.targetEntityId = -1;
            this.targetEntityUuid = null;
            this.targetAimPoint = AimPoint.CENTER;
            this.targetPredictLead = false;
            this.targetProjectileSpeed = projectileSpeed;
            this.targetGravity = gravity;
            this.targetSpeedDegPerTick = speedDegPerTick;
            this.targetSmoothTimeTicks = smoothTimeTicks;
            this.targetLinear = linear;
            this.targetHold = hold;
            this.active = true;
        }
        if (speedDegPerTick <= 0.0) {
            Minecraft mc = getClientSafe();
            if (mc != null && mc.isSameThread() && mc.player != null && mc.level != null) {
                stepToward(mc, true);
            }
        }
    }

    public void lookEntity(
            int entityId, double speedDegPerTick, boolean predictLead,
            double projectileSpeed, double gravity, boolean headOffset, boolean hold) {
        lookEntityInternal(
                entityId, null, headOffset ? AimPoint.EYE : AimPoint.CENTER,
                speedDegPerTick, predictLead, projectileSpeed, gravity, hold,
                DEFAULT_SMOOTH_TIME_TICKS, false);
    }

    public void lookEntity(
            UUID entityUuid, double speedDegPerTick, boolean predictLead,
            double projectileSpeed, double gravity, boolean headOffset, boolean hold) {
        lookEntityInternal(
                -1, entityUuid, headOffset ? AimPoint.EYE : AimPoint.CENTER,
                speedDegPerTick, predictLead, projectileSpeed, gravity, hold,
                DEFAULT_SMOOTH_TIME_TICKS, false);
    }

    private void lookEntityInternal(
            int entityId, UUID entityUuid, AimPoint aimPoint,
            double speedDegPerTick, boolean predictLead,
            double projectileSpeed, double gravity, boolean hold,
            float smoothTimeTicks, boolean linear) {
        synchronized (stateLock) {
            ++this.targetGeneration;
            this.targetMode = Mode.ENTITY;
            this.targetYaw = 0.0f;
            this.targetPitch = 0.0f;
            this.targetX = 0.0;
            this.targetY = 0.0;
            this.targetZ = 0.0;
            this.targetEntityId = entityId;
            this.targetEntityUuid = entityUuid;
            this.targetAimPoint = aimPoint;
            this.targetPredictLead = predictLead;
            this.targetProjectileSpeed = projectileSpeed;
            this.targetGravity = gravity;
            this.targetSpeedDegPerTick = speedDegPerTick;
            this.targetSmoothTimeTicks = smoothTimeTicks;
            this.targetLinear = linear;
            this.targetHold = hold;
            this.active = true;
        }
        if (speedDegPerTick <= 0.0) {
            Minecraft mc = getClientSafe();
            if (mc != null && mc.isSameThread() && mc.player != null && mc.level != null) {
                stepToward(mc, true);
            }
        }
    }

    public void stop() {
        synchronized (stateLock) {
            ++this.targetGeneration;
            this.active = false;
            this.targetEntityUuid = null;
            this.targetEntityId = -1;
        }
        Minecraft mc = getClientSafe();
        if (mc != null && mc.isSameThread()) {
            resetClientTrackingState();
        }
    }

    public boolean isActive() {
        return this.active;
    }

    /**
     * Returns current critically-damped angular velocity for yaw in deg/tick (client thread).
     */
    public float getYawVelocityDegPerTick() {
        return this.aimVelocity[0];
    }

    /**
     * Returns current critically-damped angular velocity for pitch in deg/tick (client thread).
     */
    public float getPitchVelocityDegPerTick() {
        return this.aimVelocity[1];
    }

    public boolean isAligned(float toleranceDeg) {
        if (!this.active) {
            return true;
        }
        Mode mode;
        float tYaw;
        float tPitch;
        double tx;
        double ty;
        double tz;
        int entId;
        UUID entUuid;
        AimPoint aimPoint;
        boolean predictLead;
        double projSpeed;
        double gravity;
        synchronized (stateLock) {
            if (!this.active) {
                return true;
            }
            mode = this.targetMode;
            tYaw = this.targetYaw;
            tPitch = this.targetPitch;
            tx = this.targetX;
            ty = this.targetY;
            tz = this.targetZ;
            entId = this.targetEntityId;
            entUuid = this.targetEntityUuid;
            aimPoint = this.targetAimPoint;
            predictLead = this.targetPredictLead;
            projSpeed = this.targetProjectileSpeed;
            gravity = this.targetGravity;
        }
        Minecraft mc = getClientSafe();
        if (mc == null || mc.player == null || mc.level == null) {
            return false;
        }

        float desiredYaw;
        float desiredPitch;
        if (mode == Mode.DIR) {
            desiredYaw = tYaw;
            desiredPitch = tPitch;
        } else {
            double ex = mc.player.getX();
            double ey = mc.player.getEyeY();
            double ez = mc.player.getZ();
            double vx = 0.0;
            double vy = 0.0;
            double vz = 0.0;
            if (mode == Mode.ENTITY) {
                Entity entity = findEntityStateless(mc, entId, entUuid);
                if (entity == null || entity.isRemoved() || !entity.isAlive()) {
                    return false;
                }
                if (aimPoint == AimPoint.EYE) {
                    tx = entity.getX();
                    ty = entity.getEyeY();
                    tz = entity.getZ();
                } else if (aimPoint == AimPoint.FEET) {
                    tx = entity.getX();
                    ty = entity.getY();
                    tz = entity.getZ();
                } else {
                    AABB bb = entity.getBoundingBox();
                    tx = (bb.minX + bb.maxX) * 0.5;
                    ty = (bb.minY + bb.maxY) * 0.5;
                    tz = (bb.minZ + bb.maxZ) * 0.5;
                }
                if (predictLead) {
                    Vec3 vel = entity.getDeltaMovement();
                    vx = vel.x;
                    vy = vel.y;
                    vz = vel.z;
                }
            }
            if (predictLead && projSpeed > 0.0) {
                boolean stationary = (vx == 0.0 && vy == 0.0 && vz == 0.0);
                int iters = stationary ? 1 : 4;
                double px = tx;
                double py = ty;
                double pz = tz;
                double tof = 0.0;
                double invSpeed = 1.0 / projSpeed;
                for (int i = 0; i < iters; i++) {
                    double dx = px - ex;
                    double dy = py - ey;
                    double dz = pz - ez;
                    double horiz = fastHypot(dx, dz);
                    double prevTof = tof;
                    double bp = gravity > 0.0 ? computeBallisticPitch(dx, dy, dz, projSpeed, gravity) : Double.NaN;
                    if (Double.isFinite(bp)) {
                        double cosP = Math.cos(-bp * DEG_TO_RAD);
                        tof = horiz / Math.max(0.05, projSpeed * cosP);
                    } else {
                        tof = Math.sqrt(dx * dx + dy * dy + dz * dz) * invSpeed;
                    }
                    if (tof < 0.0) {
                        tof = 0.0;
                    } else if (tof > MAX_LEAD_TICKS) {
                        tof = MAX_LEAD_TICKS;
                    }
                    if (!stationary) {
                        px = tx + vx * tof;
                        py = ty + vy * tof;
                        pz = tz + vz * tof;
                        if (i >= 1 && Math.abs(tof - prevTof) < 1e-5) {
                            break;
                        }
                    }
                }
                tx = px;
                ty = py;
                tz = pz;
            }
            double dx = tx - ex;
            double dy = ty - ey;
            double dz = tz - ez;
            desiredYaw = computeYaw(dx, dz);
            desiredPitch = computePitch(dx, dy, dz);
            if (gravity > 0.0 && projSpeed > 0.0) {
                double bPitch = computeBallisticPitch(dx, dy, dz, projSpeed, gravity);
                if (Double.isFinite(bPitch)) {
                    desiredPitch = clampPitch((float) bPitch);
                }
            }
        }

        float dYaw = Math.abs(shortestAngleDelta(mc.player.getYRot(), desiredYaw));
        float dPitch = Math.abs(mc.player.getXRot() - desiredPitch);
        return dYaw <= toleranceDeg && dPitch <= toleranceDeg;
    }

    // ------------------------------------------------------------------
    // Per-tick critically-damped tracking (0 B/tick)
    // ------------------------------------------------------------------

    @SubscribeEvent
    public void onClientTick(ClientTickEvent.Post event) {
        if (!this.active) {
            if (this.lastTickMode != null) {
                resetClientTrackingState();
            }
            return;
        }
        Minecraft mc = getClientSafe();
        if (mc == null || mc.player == null || mc.level == null) {
            stop();
            return;
        }
        stepToward(mc, false);
    }

    private void stepToward(Minecraft mc, boolean forceSnap) {
        long gen;
        Mode mode;
        float tYaw;
        float tPitch;
        double tx;
        double ty;
        double tz;
        int entId;
        UUID entUuid;
        AimPoint aimPoint;
        boolean predictLead;
        double projSpeed;
        double gravity;
        double speedDegPerTick;
        float smoothTimeTicks;
        boolean linear;
        boolean hold;

        synchronized (stateLock) {
            if (!this.active) {
                return;
            }
            gen = this.targetGeneration;
            mode = this.targetMode;
            tYaw = this.targetYaw;
            tPitch = this.targetPitch;
            tx = this.targetX;
            ty = this.targetY;
            tz = this.targetZ;
            entId = this.targetEntityId;
            entUuid = this.targetEntityUuid;
            aimPoint = this.targetAimPoint;
            predictLead = this.targetPredictLead;
            projSpeed = this.targetProjectileSpeed;
            gravity = this.targetGravity;
            speedDegPerTick = this.targetSpeedDegPerTick;
            smoothTimeTicks = this.targetSmoothTimeTicks;
            linear = this.targetLinear;
            hold = this.targetHold;
        }

        // Reset spring velocity only on fresh activation, mode switch, or switching to a different entity.
        // Continuous target updates within the same mode/entity preserve angular velocity for smooth tracking.
        boolean targetSwitched = (this.lastTickMode != mode)
                || (mode == Mode.ENTITY && isDifferentEntityTarget(entId, entUuid));
        if (targetSwitched || forceSnap || speedDegPerTick <= 0.0) {
            this.aimVelocity[0] = 0.0f;
            this.aimVelocity[1] = 0.0f;
        }
        this.lastTickMode = mode;
        this.lastTickEntityId = entId;
        this.lastTickEntityUuid = entUuid;

        LocalPlayer player = mc.player;
        if (!resolveDesiredAnglesClient(
                mc, mode, tYaw, tPitch, tx, ty, tz,
                entId, entUuid, aimPoint, predictLead, projSpeed, gravity)) {
            resetClientTrackingState();
            clearIfSameGeneration(gen);
            return;
        }

        float desiredYaw = this.resolvedAngles[0];
        float desiredPitch = this.resolvedAngles[1];
        float maxStep = (forceSnap || speedDegPerTick <= 0.0) ? 0.0f : (float) speedDegPerTick;

        float nextYaw;
        float nextPitch;
        if (maxStep <= 0.0f) {
            this.aimVelocity[0] = 0.0f;
            this.aimVelocity[1] = 0.0f;
            nextYaw = desiredYaw;
            nextPitch = desiredPitch;
        } else if (linear || smoothTimeTicks <= 0.0f) {
            this.aimVelocity[0] = 0.0f;
            this.aimVelocity[1] = 0.0f;
            nextYaw = stepAngle(player.getYRot(), desiredYaw, maxStep);
            nextPitch = stepPitch(player.getXRot(), desiredPitch, maxStep);
        } else {
            nextYaw = stepAngleCriticallyDamped(
                    player.getYRot(), desiredYaw, this.aimVelocity, 0, maxStep, smoothTimeTicks, 1.0f);
            nextPitch = stepPitchCriticallyDamped(
                    player.getXRot(), desiredPitch, this.aimVelocity, 1, maxStep, smoothTimeTicks, 1.0f);
        }

        float remYaw = Math.abs(shortestAngleDelta(nextYaw, desiredYaw));
        float remPitch = Math.abs(nextPitch - desiredPitch);
        if (!hold && remYaw <= ALIGN_EPSILON_DEG && remPitch <= ALIGN_EPSILON_DEG) {
            // Land exact on final settle tick for one-shot aim requests.
            applyRotation(player, desiredYaw, desiredPitch);
            resetClientTrackingState();
            clearIfSameGeneration(gen);
            return;
        }

        applyRotation(player, nextYaw, nextPitch);
    }

    private boolean isDifferentEntityTarget(int entId, UUID entUuid) {
        if (entId >= 0 && this.lastTickEntityId >= 0) {
            return entId != this.lastTickEntityId;
        }
        if (entUuid != null && this.lastTickEntityUuid != null) {
            return !entUuid.equals(this.lastTickEntityUuid);
        }
        return entId != this.lastTickEntityId || entUuid != this.lastTickEntityUuid;
    }

    private void clearIfSameGeneration(long gen) {
        synchronized (stateLock) {
            if (this.targetGeneration == gen) {
                this.active = false;
            }
        }
    }

    private void resetClientTrackingState() {
        this.aimVelocity[0] = 0.0f;
        this.aimVelocity[1] = 0.0f;
        this.lastTickMode = null;
        this.lastTickEntityId = -1;
        this.lastTickEntityUuid = null;
        this.cachedUuidEntityId = -1;
        this.cachedUuidKey = null;
    }

    /**
     * Resolves desired yaw/pitch directly into {@link #resolvedAngles} with 0 B heap allocation.
     */
    private boolean resolveDesiredAnglesClient(
            Minecraft mc,
            Mode mode,
            float tYaw,
            float tPitch,
            double tx,
            double ty,
            double tz,
            int entId,
            UUID entUuid,
            AimPoint aimPoint,
            boolean predictLead,
            double projSpeed,
            double gravity) {
        if (mode == Mode.DIR) {
            this.resolvedAngles[0] = tYaw;
            this.resolvedAngles[1] = tPitch;
            return true;
        }
        LocalPlayer player = mc.player;
        double ex = player.getX();
        double ey = player.getEyeY();
        double ez = player.getZ();
        double vx = 0.0;
        double vy = 0.0;
        double vz = 0.0;

        if (mode == Mode.ENTITY) {
            Entity entity = findEntityClient(mc, entId, entUuid);
            if (entity == null || entity.isRemoved() || !entity.isAlive()) {
                return false;
            }
            if (aimPoint == AimPoint.EYE) {
                tx = entity.getX();
                ty = entity.getEyeY();
                tz = entity.getZ();
            } else if (aimPoint == AimPoint.FEET) {
                tx = entity.getX();
                ty = entity.getY();
                tz = entity.getZ();
            } else {
                AABB bb = entity.getBoundingBox();
                tx = (bb.minX + bb.maxX) * 0.5;
                ty = (bb.minY + bb.maxY) * 0.5;
                tz = (bb.minZ + bb.maxZ) * 0.5;
            }
            if (predictLead) {
                Vec3 vel = entity.getDeltaMovement();
                vx = vel.x;
                vy = vel.y;
                vz = vel.z;
            }
        }

        if (predictLead && projSpeed > 0.0) {
            predictLeadPositionInto(
                    ex, ey, ez,
                    tx, ty, tz,
                    vx, vy, vz,
                    projSpeed,
                    gravity,
                    this.leadScratch
            );
            tx = this.leadScratch[0];
            ty = this.leadScratch[1];
            tz = this.leadScratch[2];
        }

        computeYawPitchInto(ex, ey, ez, tx, ty, tz, this.resolvedAngles);
        if (gravity > 0.0 && projSpeed > 0.0) {
            double bPitch = computeBallisticPitch(tx - ex, ty - ey, tz - ez, projSpeed, gravity);
            if (Double.isFinite(bPitch)) {
                this.resolvedAngles[1] = clampPitch((float) bPitch);
            }
        }
        return true;
    }

    private Entity findEntityClient(Minecraft mc, int entityId, UUID uuid) {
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
            if (this.cachedUuidEntityId >= 0 && uuid.equals(this.cachedUuidKey)) {
                Entity cached = mc.level.getEntity(this.cachedUuidEntityId);
                if (cached != null && uuid.equals(cached.getUUID())) {
                    return cached;
                }
            }
            Entity byUuid = mc.level.getEntity(uuid);
            if (byUuid != null) {
                this.cachedUuidEntityId = byUuid.getId();
                this.cachedUuidKey = uuid;
                return byUuid;
            }
        }
        return null;
    }

    private static Entity findEntityStateless(Minecraft mc, int entityId, UUID uuid) {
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
            return mc.level.getEntity(uuid);
        }
        return null;
    }

    private static void applyRotation(LocalPlayer player, float yaw, float pitch) {
        float wYaw = wrapDegrees(yaw);
        float cPitch = clampPitch(pitch);
        // Keep previous-tick yaw continuous across the +-180 deg seam so sub-tick camera
        // interpolation never spins 360 degrees for a single render frame.
        float diffO = wYaw - player.yRotO;
        if (diffO > 180.0f) {
            player.yRotO += 360.0f;
        } else if (diffO < -180.0f) {
            player.yRotO -= 360.0f;
        }
        float headDiffO = wYaw - player.yHeadRotO;
        if (headDiffO > 180.0f) {
            player.yHeadRotO += 360.0f;
        } else if (headDiffO < -180.0f) {
            player.yHeadRotO -= 360.0f;
        }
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
        float smoothTime = readSmoothTime(params, DEFAULT_SMOOTH_TIME_TICKS);
        boolean linear = JsonUtil.getBool(params, "linear", false);

        return runOnClientThread(() -> {
            Minecraft mc = getClientSafe();
            if (mc == null || mc.player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
            }
            lookDir(yaw, pitch, speed, hold, smoothTime, linear);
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
        float smoothTime = readSmoothTime(params, DEFAULT_SMOOTH_TIME_TICKS);
        boolean linear = JsonUtil.getBool(params, "linear", false);

        return runOnClientThread(() -> {
            Minecraft mc = getClientSafe();
            if (mc == null || mc.player == null || mc.level == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
            }
            lookAt(x, y, z, speed, projSpeed, gravity, hold, smoothTime, linear);
            double ex = mc.player.getX();
            double ey = mc.player.getEyeY();
            double ez = mc.player.getZ();
            double dx = x - ex;
            double dy = y - ey;
            double dz = z - ez;
            float resYaw = computeYaw(dx, dz);
            float resPitch = computePitch(dx, dy, dz);
            if (gravity > 0.0 && projSpeed > 0.0) {
                double bp = computeBallisticPitch(dx, dy, dz, projSpeed, gravity);
                if (Double.isFinite(bp)) {
                    resPitch = clampPitch((float) bp);
                }
            }
            JsonObject res = JsonUtil.ok();
            res.addProperty("targetYaw", resYaw);
            res.addProperty("targetPitch", resPitch);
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
        float smoothTime = readSmoothTime(params, DEFAULT_SMOOTH_TIME_TICKS);
        boolean linear = JsonUtil.getBool(params, "linear", false);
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
            Entity entity = findEntityClient(mc, entityId, finalUuid);
            if (entity == null || entity.isRemoved()) {
                return JsonUtil.err("ENTITY_NOT_FOUND", "Target entity not found in client level");
            }
            lookEntityInternal(
                    entity.getId(), entity.getUUID(), aimPoint,
                    speed, predictLead, projSpeed, gravity, hold,
                    smoothTime, linear);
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

    private static float readSmoothTime(JsonObject params, float fallback) {
        if (params.has("smoothTimeTicks")) {
            return (float) JsonUtil.getDouble(params, "smoothTimeTicks", fallback);
        }
        if (params.has("smoothTime")) {
            return (float) JsonUtil.getDouble(params, "smoothTime", fallback);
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
