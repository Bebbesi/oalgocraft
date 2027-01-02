package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.projectile.ProjectileUtil;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Server-safe gaze, head, and body aiming controller for {@link OalgoCompanionEntity}.
 *
 * <p>Provides exact Minecraft yaw/pitch calculations, owner-gaze raycast projection (including
 * transparent window/glass pass-through and open-sky fallback), entity/player eye tracking,
 * world-coordinate aiming, explicit angle aiming, and cardinal/vertical direction aiming so
 * synced clients see Azy naturally turn her head AND her POV camera aims straight at the target.
 *
 * <p>Strictly zero {@code net.minecraft.client.*} imports. Core math helpers are pure Java and
 * directly unit-testable without booting Minecraft.
 */
public final class CompanionGazeController {
    public static final float MIN_PITCH = -89.0F;
    public static final float MAX_PITCH = 89.0F;
    public static final double DEFAULT_OWNER_GAZE_RANGE = 96.0;
    public static final double MIN_GAZE_RANGE = 4.0;
    public static final double MAX_GAZE_RANGE = 128.0;
    public static final double DEFAULT_DIRECTION_PROJECTION_DIST = 16.0;
    public static final double ENTITY_SEARCH_RADIUS = 48.0;
    private static final int MAX_GLASS_PASSTHROUGH_STEPS = 8;
    private static final double MIN_DISTINCT_TARGET_DIST_SQ = 0.04;
    private static final Vec3 SOUTH_UNIT_VEC = new Vec3(0.0, 0.0, 1.0);
    private static final String[] TRANSPARENT_WINDOW_EXCLUSIONS = {
            "cutter", "blower", "table", "furnace", "bench", "machine",
            "generator", "spyglass", "hourglass", "bottle"
    };
    private static final Map<String, GazeAngles> HORIZONTAL_DIRECTION_CACHE = buildHorizontalDirectionCache();

    private static Map<String, GazeAngles> buildHorizontalDirectionCache() {
        GazeAngles north = new GazeAngles(-180.0F, 0.0F, lookDirectionFromAngles(-180.0F, 0.0F), "direction:north");
        GazeAngles south = new GazeAngles(0.0F, 0.0F, lookDirectionFromAngles(0.0F, 0.0F), "direction:south");
        GazeAngles east = new GazeAngles(-90.0F, 0.0F, lookDirectionFromAngles(-90.0F, 0.0F), "direction:east");
        GazeAngles west = new GazeAngles(90.0F, 0.0F, lookDirectionFromAngles(90.0F, 0.0F), "direction:west");
        GazeAngles ne = new GazeAngles(-135.0F, 0.0F, lookDirectionFromAngles(-135.0F, 0.0F), "direction:northeast");
        GazeAngles se = new GazeAngles(-45.0F, 0.0F, lookDirectionFromAngles(-45.0F, 0.0F), "direction:southeast");
        GazeAngles sw = new GazeAngles(45.0F, 0.0F, lookDirectionFromAngles(45.0F, 0.0F), "direction:southwest");
        GazeAngles nw = new GazeAngles(135.0F, 0.0F, lookDirectionFromAngles(135.0F, 0.0F), "direction:northwest");

        Map<String, GazeAngles> m = new HashMap<>(64);
        putDirAliases(m, north, "north", "nord", "n");
        putDirAliases(m, south, "south", "sud", "s");
        putDirAliases(m, east, "east", "est", "e");
        putDirAliases(m, west, "west", "ovest", "w", "o");
        putDirAliases(m, ne, "northeast", "north_east", "nordest", "nord_est", "ne");
        putDirAliases(m, se, "southeast", "south_east", "sudest", "sud_est", "se");
        putDirAliases(m, sw, "southwest", "south_west", "sudovest", "sud_ovest", "sw", "so");
        putDirAliases(m, nw, "northwest", "north_west", "nordovest", "nord_ovest", "nw", "no");
        return Map.copyOf(m);
    }

    private static void putDirAliases(Map<String, GazeAngles> m, GazeAngles angles, String... keys) {
        for (String k : keys) {
            m.put(k, angles);
        }
    }

    private CompanionGazeController() {
    }

    /**
     * Resolved Minecraft look orientation and normalized world look direction vector.
     *
     * @param yaw           Minecraft yaw in degrees wrapped to {@code [-180, 180)}
     *                      ({@code 0 = south (+Z)}, {@code -90 = east (+X)}, {@code 90 = west (-X)},
     *                      {@code -180 = north (-Z)})
     * @param pitch         Minecraft pitch in degrees clamped to {@code [-89, 89]}
     *                      (negative = up, positive = down)
     * @param lookDir       unit vector matching {@code (yaw, pitch)} in Minecraft coordinates
     * @param targetSummary concise human-readable description of what the companion is looking at
     */
    public record GazeAngles(float yaw, float pitch, Vec3 lookDir, String targetSummary) {
    }

    /**
     * Computes exact Minecraft yaw and pitch angles looking from {@code eyePos} to {@code targetPos}.
     *
     * <p>Uses {@code yaw = atan2(-dx, dz)} in degrees (wrapped to {@code [-180, 180)}) and
     * {@code pitch = atan2(-dy, hypot(dx, dz))} in degrees clamped to {@code [-89, 89]}.
     */
    public static GazeAngles computeLookAngles(Vec3 eyePos, Vec3 targetPos) {
        String summary = isFiniteVec(targetPos) ? formatCoords(targetPos) : "default";
        return computeLookAngles(eyePos, targetPos, summary);
    }

    /**
     * Computes exact Minecraft look angles from {@code eyePos} to {@code targetPos} with a custom
     * {@code targetSummary}.
     */
    public static GazeAngles computeLookAngles(Vec3 eyePos, Vec3 targetPos, String targetSummary) {
        String safeSummary = (targetSummary == null || targetSummary.isBlank()) ? "target" : targetSummary;
        if (!isFiniteVec(eyePos) || !isFiniteVec(targetPos)) {
            return new GazeAngles(0.0F, 0.0F, SOUTH_UNIT_VEC, safeSummary);
        }
        double dx = targetPos.x - eyePos.x;
        double dy = targetPos.y - eyePos.y;
        double dz = targetPos.z - eyePos.z;
        double horiz = Math.hypot(dx, dz);

        if (horiz < 1e-9 && Math.abs(dy) < 1e-9) {
            return new GazeAngles(0.0F, 0.0F, SOUTH_UNIT_VEC, safeSummary);
        }

        float yaw;
        if (horiz < 1e-9) {
            yaw = 0.0F;
        } else {
            double negDx = (dx == 0.0) ? 0.0 : -dx;
            yaw = wrapDegrees((float) Math.toDegrees(Math.atan2(negDx, dz)));
        }

        double negDy = (dy == 0.0) ? 0.0 : -dy;
        float pitch = clampPitch((float) Math.toDegrees(Math.atan2(negDy, horiz)));
        Vec3 lookDir = lookDirectionFromAngles(yaw, pitch);
        return new GazeAngles(yaw, pitch, lookDir, safeSummary);
    }

    /**
     * Converts Minecraft {@code (yawDeg, pitchDeg)} into the exact corresponding unit look vector:
     * {@code (-sin(yaw) * cos(pitch), -sin(pitch), cos(yaw) * cos(pitch))}.
     */
    public static Vec3 lookDirectionFromAngles(float yawDeg, float pitchDeg) {
        float safeYaw = wrapDegrees(yawDeg);
        float safePitch = clampPitch(pitchDeg);
        double yawRad = Math.toRadians(safeYaw);
        double pitchRad = Math.toRadians(safePitch);
        double cosPitch = Math.cos(pitchRad);
        double x = -Math.sin(yawRad) * cosPitch;
        double y = -Math.sin(pitchRad);
        double z = Math.cos(yawRad) * cosPitch;
        return new Vec3(cleanZero(x), cleanZero(y), cleanZero(z));
    }

    /**
     * Normalizes an angle in degrees into {@code [-180, 180)} with non-finite values mapped to
     * {@code 0.0f} and negative zero normalized to {@code +0.0f}.
     */
    public static float wrapDegrees(float deg) {
        if (!Float.isFinite(deg)) {
            return 0.0F;
        }
        double d = deg % 360.0;
        if (d >= 180.0) {
            d -= 360.0;
        }
        if (d < -180.0) {
            d += 360.0;
        }
        float out = (float) d;
        return out == 0.0F ? 0.0F : out;
    }

    /**
     * Clamps pitch in degrees to {@code [-89, 89]} (avoiding gimbal lock at +/-90°), mapping
     * non-finite values to {@code 0.0f} and negative zero to {@code +0.0f}.
     */
    public static float clampPitch(float pitch) {
        if (!Float.isFinite(pitch)) {
            return 0.0F;
        }
        float clamped = Math.max(MIN_PITCH, Math.min(MAX_PITCH, pitch));
        return clamped == 0.0F ? 0.0F : clamped;
    }

    /**
     * Pure-Java cardinal / intercardinal / vertical direction parser supporting English and Italian
     * direction names ({@code north/south/east/west/up/down}, {@code ne/se/sw/nw},
     * {@code nord/sud/est/ovest/su/giu}).
     *
     * <p>For {@code up} and {@code down}, preserves {@code fallbackYaw} so the companion tilts her
     * head vertically without spinning her body unnecessarily. Returns {@code null} when
     * {@code rawDirection} is unrecognized.
     */
    public static GazeAngles anglesFromDirection(String rawDirection, float fallbackYaw) {
        if (rawDirection == null || rawDirection.isEmpty()) {
            return null;
        }
        GazeAngles direct = HORIZONTAL_DIRECTION_CACHE.get(rawDirection);
        if (direct != null) {
            return direct;
        }
        int start = 0;
        int end = rawDirection.length();
        while (start < end && rawDirection.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && rawDirection.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start >= end) {
            return null;
        }

        // Fast zero-alloc check for vertical directions before normalizing compound keys
        int len = end - start;
        if (len <= 6) {
            if (equalsIgnoreCaseSlice(rawDirection, start, end, "up")
                    || equalsIgnoreCaseSlice(rawDirection, start, end, "su")
                    || equalsIgnoreCaseSlice(rawDirection, start, end, "alto")
                    || equalsIgnoreCaseSlice(rawDirection, start, end, "sky")
                    || equalsIgnoreCaseSlice(rawDirection, start, end, "cielo")) {
                float yaw = wrapDegrees(fallbackYaw);
                return new GazeAngles(yaw, MIN_PITCH, lookDirectionFromAngles(yaw, MIN_PITCH), "direction:up");
            }
            if (equalsIgnoreCaseSlice(rawDirection, start, end, "down")
                    || equalsIgnoreCaseSlice(rawDirection, start, end, "giu")
                    || equalsIgnoreCaseSlice(rawDirection, start, end, "gi\u00f9")
                    || equalsIgnoreCaseSlice(rawDirection, start, end, "basso")
                    || equalsIgnoreCaseSlice(rawDirection, start, end, "ground")
                    || equalsIgnoreCaseSlice(rawDirection, start, end, "terra")) {
                float yaw = wrapDegrees(fallbackYaw);
                return new GazeAngles(yaw, MAX_PITCH, lookDirectionFromAngles(yaw, MAX_PITCH), "direction:down");
            }
        }

        // Normalize ASCII lowercase + '-'/' ' -> '_' once
        char[] buf = new char[len];
        for (int i = 0; i < len; i++) {
            char c = rawDirection.charAt(start + i);
            if (c == '-' || c == ' ') {
                buf[i] = '_';
            } else if (c >= 'A' && c <= 'Z') {
                buf[i] = (char) (c + 32);
            } else {
                buf[i] = Character.toLowerCase(c);
            }
        }
        return HORIZONTAL_DIRECTION_CACHE.get(new String(buf));
    }

    /**
     * Pure-Java owner-gaze projection onto the companion's eye frame:
     * <ul>
     *   <li>When {@code rayHitPos} is finite and distinct from {@code companionEye}, aims the
     *       companion directly at {@code rayHitPos} (correcting parallax between owner and Azy).</li>
     *   <li>When {@code rayHitPos} is {@code null} (open sky) or coincides with {@code companionEye},
     *       matches the owner's exact {@code (ownerYaw, ownerPitch)} (wrapped and clamped).</li>
     * </ul>
     */
    public static GazeAngles projectOwnerGaze(
            Vec3 companionEye,
            Vec3 ownerEye,
            float ownerYaw,
            float ownerPitch,
            Vec3 rayHitPos,
            String hitLabel
    ) {
        String cleanLabel = (hitLabel == null) ? "" : hitLabel.trim();
        if (isFiniteVec(companionEye) && isFiniteVec(rayHitPos)
                && rayHitPos.distanceToSqr(companionEye) >= MIN_DISTINCT_TARGET_DIST_SQ) {
            String summary = cleanLabel.isEmpty()
                    ? "owner_gaze -> " + formatCoords(rayHitPos)
                    : "owner_gaze -> " + cleanLabel + " " + formatCoords(rayHitPos);
            return computeLookAngles(companionEye, rayHitPos, summary);
        }

        float yaw = wrapDegrees(ownerYaw);
        float pitch = clampPitch(ownerPitch);
        Vec3 dir = lookDirectionFromAngles(yaw, pitch);
        String summary = cleanLabel.isEmpty() ? "owner_gaze -> sky" : "owner_gaze -> " + cleanLabel;
        return new GazeAngles(yaw, pitch, dir, summary);
    }

    /**
     * Resolves a concrete 3D world look-target point for {@code LookControl.setLookAt(...)} and
     * JSON output: returns {@code explicitHitPos} when valid and distinct from {@code companionEye},
     * otherwise projects {@code projectionRange} blocks ahead along {@code angles.lookDir()}.
     */
    public static Vec3 resolveTargetPoint(
            Vec3 companionEye,
            GazeAngles angles,
            Vec3 explicitHitPos,
            double projectionRange
    ) {
        if (isFiniteVec(companionEye) && isFiniteVec(explicitHitPos)
                && explicitHitPos.distanceToSqr(companionEye) >= MIN_DISTINCT_TARGET_DIST_SQ) {
            return explicitHitPos;
        }
        double ex = isFiniteVec(companionEye) ? companionEye.x : 0.0;
        double ey = isFiniteVec(companionEye) ? companionEye.y : 0.0;
        double ez = isFiniteVec(companionEye) ? companionEye.z : 0.0;
        double dx = 0.0;
        double dy = 0.0;
        double dz = 1.0;
        if (angles != null && isFiniteVec(angles.lookDir())) {
            Vec3 d = angles.lookDir();
            double lenSq = d.x * d.x + d.y * d.y + d.z * d.z;
            if (lenSq > 1e-8) {
                if (Math.abs(lenSq - 1.0) < 1e-7) {
                    dx = d.x;
                    dy = d.y;
                    dz = d.z;
                } else {
                    double invLen = 1.0 / Math.sqrt(lenSq);
                    dx = d.x * invLen;
                    dy = d.y * invLen;
                    dz = d.z * invLen;
                }
            }
        }
        double dist = (Double.isFinite(projectionRange) && projectionRange > 0.5)
                ? projectionRange
                : DEFAULT_DIRECTION_PROJECTION_DIST;
        return new Vec3(ex + dx * dist, ey + dy * dist, ez + dz * dist);
    }

    /**
     * Pure-Java detector for transparent glass/window blocks that gaze raycasts should look through
     * rather than stopping on the pane itself. Zero-allocation ASCII scan.
     */
    public static boolean isTransparentWindowBlockId(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return false;
        }
        int start = 0;
        int end = blockId.length();
        while (start < end && blockId.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && blockId.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start >= end) {
            return false;
        }
        int colon = blockId.indexOf(':', start);
        int pathStart = (colon >= 0 && colon < end) ? (colon + 1) : start;
        if (pathStart >= end) {
            return false;
        }
        if (!containsIgnoreCaseAscii(blockId, pathStart, end, "glass")
                && !containsIgnoreCaseAscii(blockId, pathStart, end, "window")) {
            return false;
        }
        for (String excl : TRANSPARENT_WINDOW_EXCLUSIONS) {
            if (containsIgnoreCaseAscii(blockId, pathStart, end, excl)) {
                return false;
            }
        }
        return true;
    }

    /**
     * Advances a ray point cleanly across the exit face of unit voxel {@code pos} along unit
     * {@code rayDir} in O(1), preventing multi-step stalling inside a glass block or pane.
     */
    public static Vec3 stepPastBlock(Vec3 hitLoc, Vec3 rayDir, BlockPos pos) {
        if (!isFiniteVec(hitLoc) || !isFiniteVec(rayDir) || pos == null) {
            return hitLoc != null ? hitLoc : Vec3.ZERO;
        }
        double tMinExit = Double.POSITIVE_INFINITY;
        if (Math.abs(rayDir.x) > 1e-7) {
            double plane = rayDir.x > 0.0 ? (pos.getX() + 1.0) : pos.getX();
            double t = (plane - hitLoc.x) / rayDir.x;
            if (t > 1e-5) {
                tMinExit = Math.min(tMinExit, t);
            }
        }
        if (Math.abs(rayDir.y) > 1e-7) {
            double plane = rayDir.y > 0.0 ? (pos.getY() + 1.0) : pos.getY();
            double t = (plane - hitLoc.y) / rayDir.y;
            if (t > 1e-5) {
                tMinExit = Math.min(tMinExit, t);
            }
        }
        if (Math.abs(rayDir.z) > 1e-7) {
            double plane = rayDir.z > 0.0 ? (pos.getZ() + 1.0) : pos.getZ();
            double t = (plane - hitLoc.z) / rayDir.z;
            if (t > 1e-5) {
                tMinExit = Math.min(tMinExit, t);
            }
        }
        double step = (Double.isFinite(tMinExit) && tMinExit > 0.0)
                ? Math.max(0.05, Math.min(tMinExit + 0.02, 2.0))
                : 0.25;
        return new Vec3(
                hitLoc.x + rayDir.x * step,
                hitLoc.y + rayDir.y * step,
                hitLoc.z + rayDir.z * step
        );
    }

    /**
     * Applies resolved gaze angles cleanly to {@code companion}'s head, body, pitch, and
     * {@code LookControl} so synced multiplayer clients immediately see her turn her head AND her
     * POV camera aims straight at {@code targetPos}. Zero-allocation hot path.
     */
    public static void applyGaze(OalgoCompanionEntity companion, GazeAngles angles, Vec3 targetPos) {
        if (companion == null || angles == null) {
            return;
        }
        float yaw = wrapDegrees(angles.yaw());
        float pitch = clampPitch(angles.pitch());
        double ex = companion.getX();
        double ey = companion.getEyeY();
        double ez = companion.getZ();
        double tx;
        double ty;
        double tz;
        if (isFiniteVec(targetPos) && Double.isFinite(ex) && Double.isFinite(ey) && Double.isFinite(ez)) {
            double ddx = targetPos.x - ex;
            double ddy = targetPos.y - ey;
            double ddz = targetPos.z - ez;
            if (ddx * ddx + ddy * ddy + ddz * ddz >= MIN_DISTINCT_TARGET_DIST_SQ) {
                tx = targetPos.x;
                ty = targetPos.y;
                tz = targetPos.z;
            } else {
                Vec3 dir = angles.lookDir();
                double lx = 0.0;
                double ly = 0.0;
                double lz = 1.0;
                if (isFiniteVec(dir)) {
                    double lenSq = dir.x * dir.x + dir.y * dir.y + dir.z * dir.z;
                    if (lenSq > 1e-8) {
                        double inv = Math.abs(lenSq - 1.0) < 1e-7 ? 1.0 : (1.0 / Math.sqrt(lenSq));
                        lx = dir.x * inv;
                        ly = dir.y * inv;
                        lz = dir.z * inv;
                    }
                }
                tx = ex + lx * DEFAULT_DIRECTION_PROJECTION_DIST;
                ty = ey + ly * DEFAULT_DIRECTION_PROJECTION_DIST;
                tz = ez + lz * DEFAULT_DIRECTION_PROJECTION_DIST;
            }
        } else {
            double baseX = Double.isFinite(ex) ? ex : 0.0;
            double baseY = Double.isFinite(ey) ? ey : 0.0;
            double baseZ = Double.isFinite(ez) ? ez : 0.0;
            Vec3 dir = angles.lookDir();
            double lx = 0.0;
            double ly = 0.0;
            double lz = 1.0;
            if (isFiniteVec(dir)) {
                double lenSq = dir.x * dir.x + dir.y * dir.y + dir.z * dir.z;
                if (lenSq > 1e-8) {
                    double inv = Math.abs(lenSq - 1.0) < 1e-7 ? 1.0 : (1.0 / Math.sqrt(lenSq));
                    lx = dir.x * inv;
                    ly = dir.y * inv;
                    lz = dir.z * inv;
                }
            }
            tx = baseX + lx * DEFAULT_DIRECTION_PROJECTION_DIST;
            ty = baseY + ly * DEFAULT_DIRECTION_PROJECTION_DIST;
            tz = baseZ + lz * DEFAULT_DIRECTION_PROJECTION_DIST;
        }

        companion.setYRot(yaw);
        companion.setYBodyRot(yaw);
        companion.setYHeadRot(yaw);
        companion.setXRot(pitch);
        companion.getLookControl().setLookAt(tx, ty, tz, 180.0F, 90.0F);
    }

    /**
     * Aims {@code companion}'s head, body, and POV camera at the requested target.
     *
     * <p>Supported parameters in {@code params}:
     * <ul>
     *   <li>{@code mode="owner_gaze"} (also default when {@code target="owner_gaze"} /
     *       {@code "window"} / empty): raycasts from the online owner's eyes along
     *       {@code owner.getLookAngle()} (up to 48 blocks, looking cleanly through glass windows)
     *       and aims Azy at the hit world point (or matches the owner's exact yaw/pitch if sky).</li>
     *   <li>{@code target="owner"} or player/entity name or UUID: aims Azy's eyes at that entity's
     *       eye position.</li>
     *   <li>Explicit {@code x, y, z} (or {@code pos:[x,y,z]}): aims Azy's head at {@code (x,y,z)}.</li>
     *   <li>Explicit {@code yaw, pitch}: sets head/body yaw and pitch directly.</li>
     *   <li>Cardinal/vertical {@code direction} ({@code north/south/east/west/up/down}, intercardinals,
     *       or Italian equivalents).</li>
     * </ul>
     *
     * @return {@code {ok:true, yaw, pitch, targetSummary, targetPos:[x,y,z], companionEye:[x,y,z]}}
     *         (or {@code {ok:false, code, error}} on failure)
     */
    public static JsonObject lookAt(
            ServerLevel level,
            OalgoCompanionEntity companion,
            JsonObject params
    ) {
        if (level == null || companion == null) {
            return JsonUtil.err("NO_LEVEL", "ServerLevel and companion are required");
        }
        JsonObject p = params != null ? params : new JsonObject();
        Vec3 companionEye = companion.getEyePosition();

        String rawMode = JsonUtil.getString(p, "mode", "").trim().toLowerCase(Locale.ROOT);
        String rawTarget = JsonUtil.getString(p, "target",
                JsonUtil.getString(p, "entity", "")).trim();
        String normTarget = rawTarget.toLowerCase(Locale.ROOT);
        String rawDir = JsonUtil.getString(p, "direction",
                JsonUtil.getString(p, "dir", "")).trim();

        boolean hasCoords = hasExplicitCoords(p);
        boolean hasYaw = hasFiniteNumber(p, "yaw");
        boolean hasPitch = hasFiniteNumber(p, "pitch");

        // 1. Explicit world coordinates (x, y, z) or mode="coords"/"position"/"point"/"block"
        if ("coords".equals(rawMode) || "position".equals(rawMode)
                || "point".equals(rawMode) || "block".equals(rawMode)
                || (rawMode.isEmpty() && hasCoords)) {
            Vec3 coords = extractCoords(p);
            if (coords == null) {
                return JsonUtil.err("INVALID_PARAMS", "Finite x, y, z coordinates are required");
            }
            String summary = "point " + formatCoords(coords);
            GazeAngles angles = computeLookAngles(companionEye, coords, summary);
            return finishLook(companion, companionEye, angles, coords, "coords", null, null);
        }

        // 2. Explicit yaw / pitch angles
        if ("angles".equals(rawMode) || "rotation".equals(rawMode)
                || (rawMode.isEmpty() && (hasYaw || hasPitch))) {
            float yaw = hasYaw
                    ? wrapDegrees((float) JsonUtil.getDouble(p, "yaw", 0.0))
                    : wrapDegrees(companion.getYHeadRot());
            float pitch = hasPitch
                    ? clampPitch((float) JsonUtil.getDouble(p, "pitch", 0.0))
                    : (hasYaw ? 0.0F : clampPitch(companion.getXRot()));
            Vec3 lookDir = lookDirectionFromAngles(yaw, pitch);
            String summary = formatAnglesSummary(yaw, pitch);
            GazeAngles angles = new GazeAngles(yaw, pitch, lookDir, summary);
            Vec3 targetPos = resolveTargetPoint(companionEye, angles, null, DEFAULT_DIRECTION_PROJECTION_DIST);
            return finishLook(companion, companionEye, angles, targetPos, "angles", null, null);
        }

        // 3. Explicit direction parameter (north/south/east/west/up/down + Italian/diagonals)
        if ("direction".equals(rawMode) || "cardinal".equals(rawMode)
                || (rawMode.isEmpty() && !rawDir.isEmpty())) {
            String dirInput = !rawDir.isEmpty() ? rawDir : rawTarget;
            GazeAngles angles = anglesFromDirection(dirInput, companion.getYHeadRot());
            if (angles == null) {
                return JsonUtil.err("INVALID_DIRECTION", "Unsupported look direction: " + dirInput);
            }
            Vec3 targetPos = resolveTargetPoint(companionEye, angles, null, DEFAULT_DIRECTION_PROJECTION_DIST);
            return finishLook(companion, companionEye, angles, targetPos, "direction", null, null);
        }

        // 4. Owner gaze mode (explicit mode or target="owner_gaze"/"window" or empty default)
        boolean wantsOwnerGaze = "owner_gaze".equals(rawMode)
                || "window".equals(rawMode)
                || "owner_look".equals(rawMode)
                || "owner_gaze".equals(normTarget)
                || "window".equals(normTarget)
                || "finestra".equals(normTarget)
                || "owner_look".equals(normTarget)
                || (rawMode.isEmpty() && rawTarget.isEmpty());
        if (wantsOwnerGaze) {
            return executeOwnerGaze(level, companion, companionEye, p);
        }

        // 5. Entity / owner / player target (or fallback cardinal direction passed in `target`)
        return executeEntityOrTargetLook(level, companion, companionEye, rawMode, rawTarget, p);
    }

    private static JsonObject executeOwnerGaze(
            ServerLevel level,
            OalgoCompanionEntity companion,
            Vec3 companionEye,
            JsonObject p
    ) {
        ServerPlayer owner = resolveOwnerForGaze(level, companion, p);
        if (owner == null) {
            return JsonUtil.err("OWNER_OFFLINE", "Companion owner is not online in this dimension");
        }

        double maxRange = clampRange(JsonUtil.getDouble(p, "maxDistance",
                JsonUtil.getDouble(p, "range",
                        JsonUtil.getDouble(p, "distance", DEFAULT_OWNER_GAZE_RANGE))));

        Vec3 ownerEye = owner.getEyePosition();
        float ownerYaw = wrapDegrees(owner.getYRot());
        float ownerPitch = clampPitch(owner.getXRot());
        Vec3 ownerLook = owner.getLookAngle();
        double lx;
        double ly;
        double lz;
        if (!isFiniteVec(ownerLook)) {
            ownerLook = lookDirectionFromAngles(ownerYaw, ownerPitch);
            lx = ownerLook.x;
            ly = ownerLook.y;
            lz = ownerLook.z;
        } else {
            double lenSq = ownerLook.x * ownerLook.x + ownerLook.y * ownerLook.y + ownerLook.z * ownerLook.z;
            if (lenSq < 1e-8) {
                ownerLook = lookDirectionFromAngles(ownerYaw, ownerPitch);
                lx = ownerLook.x;
                ly = ownerLook.y;
                lz = ownerLook.z;
            } else if (Math.abs(lenSq - 1.0) < 1e-7) {
                lx = ownerLook.x;
                ly = ownerLook.y;
                lz = ownerLook.z;
            } else {
                double inv = 1.0 / Math.sqrt(lenSq);
                lx = ownerLook.x * inv;
                ly = ownerLook.y * inv;
                lz = ownerLook.z * inv;
                ownerLook = new Vec3(lx, ly, lz);
            }
        }

        // Raycast blocks from owner's eyes, stepping transparently through glass/window blocks.
        Vec3 rayEnd = new Vec3(
                ownerEye.x + lx * maxRange,
                ownerEye.y + ly * maxRange,
                ownerEye.z + lz * maxRange
        );
        Vec3 segStart = ownerEye;
        double remaining = maxRange;
        double maxAdvSq = (maxRange - 0.1) * (maxRange - 0.1);
        BlockHitResult finalBlockHit = null;
        String hitBlockId = null;
        boolean throughWindow = false;

        for (int pass = 0; pass < MAX_GLASS_PASSTHROUGH_STEPS && remaining > 0.25; pass++) {
            BlockHitResult hit = level.clip(new ClipContext(
                    segStart,
                    rayEnd,
                    ClipContext.Block.OUTLINE,
                    ClipContext.Fluid.NONE,
                    owner
            ));
            if (hit.getType() != HitResult.Type.BLOCK) {
                break;
            }
            BlockPos bPos = hit.getBlockPos();
            BlockState state = level.getBlockState(bPos);
            Identifier key = BuiltInRegistries.BLOCK.getKey(state.getBlock());
            String blockId = key != null ? key.toString() : "unknown";
            if (isTransparentWindowBlockId(blockId)) {
                throughWindow = true;
                Vec3 nextStart = stepPastBlock(hit.getLocation(), ownerLook, bPos);
                double advSq = nextStart.distanceToSqr(ownerEye);
                if (advSq >= maxAdvSq) {
                    break;
                }
                segStart = nextStart;
                remaining = maxRange - Math.sqrt(advSq);
                continue;
            }
            finalBlockHit = hit;
            hitBlockId = blockId;
            break;
        }

        // Also check entities along the owner's gaze up to the block hit distance (excluding owner & Azy).
        double blockDist = finalBlockHit != null
                ? finalBlockHit.getLocation().distanceTo(ownerEye)
                : maxRange;
        Vec3 entEnd = finalBlockHit != null
                ? new Vec3(ownerEye.x + lx * blockDist, ownerEye.y + ly * blockDist, ownerEye.z + lz * blockDist)
                : rayEnd;
        AABB searchBox = owner.getBoundingBox().expandTowards(lx * blockDist, ly * blockDist, lz * blockDist).inflate(1.0);
        EntityHitResult entityHit = ProjectileUtil.getEntityHitResult(
                owner,
                ownerEye,
                entEnd,
                searchBox,
                e -> e != null && e.isAlive() && !e.isRemoved() && !e.isSpectator()
                        && e.isPickable() && e != owner && e != companion,
                blockDist * blockDist
        );

        Vec3 hitPos;
        String hitLabel;
        boolean hitSky = false;
        if (entityHit != null && entityHit.getEntity() != null) {
            Entity targetEnt = entityHit.getEntity();
            hitPos = targetEnt.getEyePosition();
            hitLabel = "entity:" + targetEnt.getName().getString()
                    + (throughWindow ? " (through window)" : "");
        } else if (finalBlockHit != null) {
            hitPos = finalBlockHit.getLocation();
            hitLabel = (hitBlockId != null ? hitBlockId : "block")
                    + (throughWindow ? " (through window)" : "");
        } else {
            hitPos = null;
            hitLabel = throughWindow ? "sky (through window)" : "sky";
            hitSky = true;
        }

        GazeAngles angles = projectOwnerGaze(
                companionEye, ownerEye, ownerYaw, ownerPitch, hitPos, hitLabel);
        Vec3 targetPos = resolveTargetPoint(companionEye, angles, hitPos, maxRange);
        return finishLook(companion, companionEye, angles, targetPos, "owner_gaze", throughWindow, hitSky);
    }

    private static JsonObject executeEntityOrTargetLook(
            ServerLevel level,
            OalgoCompanionEntity companion,
            Vec3 companionEye,
            String rawMode,
            String rawTarget,
            JsonObject p
    ) {
        String effectiveTarget = rawTarget;
        if (effectiveTarget.isEmpty() && ("owner".equals(rawMode) || "self".equals(rawMode))) {
            effectiveTarget = "owner";
        }
        if (effectiveTarget.isEmpty()) {
            String playerAlias = JsonUtil.getString(p, "player", "").trim();
            if (!playerAlias.isEmpty()) {
                effectiveTarget = playerAlias;
            }
        }
        if (effectiveTarget.isEmpty()) {
            return JsonUtil.err("INVALID_PARAMS", "target entity, player name, or UUID is required");
        }

        String lower = effectiveTarget.toLowerCase(Locale.ROOT);

        // 1. Explicit owner target ("owner", "me", "proprietario")
        if ("owner".equals(lower) || "me".equals(lower) || "proprietario".equals(lower)) {
            ServerPlayer owner = resolveOwnerForGaze(level, companion, p);
            if (owner == null) {
                return JsonUtil.err("TARGET_NOT_FOUND", "Companion owner is not online in this dimension");
            }
            Vec3 targetEye = owner.getEyePosition();
            GazeAngles angles = computeLookAngles(companionEye, targetEye, "owner:" + owner.getName().getString());
            return finishLook(companion, companionEye, angles, targetEye, "entity", null, null);
        }

        // 2. UUID lookup (player or entity in same level)
        Entity resolved = resolveEntityByUuid(level, companion, effectiveTarget);
        if (resolved != null) {
            Vec3 targetEye = resolved.getEyePosition();
            String prefix = resolved instanceof ServerPlayer ? "player:" : "entity:";
            GazeAngles angles = computeLookAngles(companionEye, targetEye, prefix + resolved.getName().getString());
            return finishLook(companion, companionEye, angles, targetEye, "entity", null, null);
        }

        // 3. Online player by name in same level
        ServerPlayer playerMatch = resolvePlayerByName(level, effectiveTarget);
        if (playerMatch != null) {
            Vec3 targetEye = playerMatch.getEyePosition();
            GazeAngles angles = computeLookAngles(companionEye, targetEye, "player:" + playerMatch.getName().getString());
            return finishLook(companion, companionEye, angles, targetEye, "entity", null, null);
        }

        // 4. Cardinal/vertical direction passed via `target` (only when not strictly mode="entity")
        if (!"entity".equals(rawMode)) {
            GazeAngles dirAngles = anglesFromDirection(effectiveTarget, companion.getYHeadRot());
            if (dirAngles != null) {
                Vec3 targetPos = resolveTargetPoint(
                        companionEye, dirAngles, null, DEFAULT_DIRECTION_PROJECTION_DIST);
                return finishLook(companion, companionEye, dirAngles, targetPos, "direction", null, null);
            }
        }

        // 5. Nearby entity by name or entity type ID within ENTITY_SEARCH_RADIUS
        Entity nearbyMatch = resolveNearbyEntityByNameOrType(level, companion, effectiveTarget);
        if (nearbyMatch != null) {
            Vec3 targetEye = nearbyMatch.getEyePosition();
            GazeAngles angles = computeLookAngles(companionEye, targetEye, "entity:" + nearbyMatch.getName().getString());
            return finishLook(companion, companionEye, angles, targetEye, "entity", null, null);
        }

        return JsonUtil.err("TARGET_NOT_FOUND", "Could not find look target: " + effectiveTarget);
    }

    private static JsonObject finishLook(
            OalgoCompanionEntity companion,
            Vec3 companionEye,
            GazeAngles angles,
            Vec3 targetPos,
            String mode,
            Boolean throughWindow,
            Boolean hitSky
    ) {
        applyGaze(companion, angles, targetPos);

        JsonObject out = JsonUtil.ok();
        out.addProperty("yaw", round3(angles.yaw()));
        out.addProperty("pitch", round3(angles.pitch()));
        out.addProperty("targetSummary", angles.targetSummary());
        out.add("targetPos", vec3Array(targetPos));
        out.add("companionEye", vec3Array(companionEye));
        out.add("lookDir", vec3Array4(angles.lookDir()));
        out.addProperty("mode", mode);
        if (throughWindow != null) {
            out.addProperty("throughWindow", throughWindow);
        }
        if (hitSky != null) {
            out.addProperty("hitSky", hitSky);
        }
        return out;
    }

    // -------------------------------------------------------------------------
    // Entity & Parameter Resolution Helpers
    // -------------------------------------------------------------------------

    private static ServerPlayer resolveOwnerForGaze(
            ServerLevel level,
            OalgoCompanionEntity companion,
            JsonObject p
    ) {
        String explicitPlayer = JsonUtil.getString(p, "player", "").trim();
        if (!explicitPlayer.isEmpty()
                && !"owner".equalsIgnoreCase(explicitPlayer)
                && !"owner_gaze".equalsIgnoreCase(explicitPlayer)
                && !"window".equalsIgnoreCase(explicitPlayer)) {
            ServerPlayer named = resolvePlayerByName(level, explicitPlayer);
            if (named != null) {
                return named;
            }
        }

        Optional<ServerPlayer> ownerOpt = companion.findOnlineOwner();
        if (ownerOpt.isPresent()) {
            ServerPlayer owner = ownerOpt.get();
            if (owner.level() == level) {
                return owner;
            }
            return null;
        }

        // Only fall back to nearest player in the same level when companion has no owner bound.
        if (companion.getOwnerUuid() == null) {
            ServerPlayer nearest = null;
            double bestDistSq = 64.0 * 64.0;
            for (ServerPlayer player : level.players()) {
                if (player == null || !player.isAlive() || player.isSpectator()) {
                    continue;
                }
                double dSq = companion.distanceToSqr(player);
                if (dSq < bestDistSq) {
                    bestDistSq = dSq;
                    nearest = player;
                }
            }
            return nearest;
        }
        return null;
    }

    private static Entity resolveEntityByUuid(
            ServerLevel level,
            OalgoCompanionEntity companion,
            String raw
    ) {
        UUID uuid;
        try {
            uuid = UUID.fromString(raw);
        } catch (IllegalArgumentException ignored) {
            return null;
        }
        ServerPlayer player = level.getServer().getPlayerList().getPlayer(uuid);
        if (player != null && player.level() == level && player.isAlive() && !player.isRemoved()) {
            return player;
        }
        Entity ent = level.getEntity(uuid);
        if (ent != null && ent != companion && ent.isAlive() && !ent.isRemoved()) {
            return ent;
        }
        return null;
    }

    private static ServerPlayer resolvePlayerByName(ServerLevel level, String query) {
        ServerPlayer partial = null;
        for (ServerPlayer player : level.players()) {
            if (player == null || !player.isAlive() || player.isRemoved()) {
                continue;
            }
            String name = player.getName().getString();
            if (name.equalsIgnoreCase(query)) {
                return player;
            }
            if (partial == null && containsIgnoreCase(name, query)) {
                partial = player;
            }
        }
        return partial;
    }

    private static Entity resolveNearbyEntityByNameOrType(
            ServerLevel level,
            OalgoCompanionEntity companion,
            String query
    ) {
        AABB box = companion.getBoundingBox().inflate(ENTITY_SEARCH_RADIUS);
        List<Entity> candidates = level.getEntities(
                companion,
                box,
                e -> e != null && e != companion && e.isAlive() && !e.isRemoved() && !e.isSpectator()
        );

        Entity bestExact = null;
        double bestExactDistSq = Double.POSITIVE_INFINITY;
        Entity bestPartial = null;
        int bestPartialPriority = Integer.MAX_VALUE;
        double bestPartialDistSq = Double.POSITIVE_INFINITY;

        for (int i = 0, n = candidates.size(); i < n; i++) {
            Entity e = candidates.get(i);
            double dSq = companion.distanceToSqr(e);
            String name = e.getName().getString();
            Identifier typeKey = BuiltInRegistries.ENTITY_TYPE.getKey(e.getType());
            String typeId = typeKey != null ? typeKey.toString() : "";
            String typePath = typeKey != null ? typeKey.getPath() : "";

            if (name.equalsIgnoreCase(query) || typeId.equalsIgnoreCase(query) || typePath.equalsIgnoreCase(query)) {
                if (dSq < bestExactDistSq) {
                    bestExactDistSq = dSq;
                    bestExact = e;
                }
                continue;
            }
            if (bestExact == null) {
                int priority = (e instanceof LivingEntity) ? 0 : 1;
                if (priority < bestPartialPriority
                        || (priority == bestPartialPriority && dSq < bestPartialDistSq)) {
                    if (containsIgnoreCase(name, query)
                            || containsIgnoreCase(typeId, query)
                            || containsIgnoreCase(typePath, query)) {
                        bestPartialPriority = priority;
                        bestPartialDistSq = dSq;
                        bestPartial = e;
                    }
                }
            }
        }
        return bestExact != null ? bestExact : bestPartial;
    }

    private static boolean hasExplicitCoords(JsonObject p) {
        if (hasFiniteNumber(p, "x") && hasFiniteNumber(p, "y") && hasFiniteNumber(p, "z")) {
            return true;
        }
        if (p.has("pos") && p.get("pos").isJsonArray()) {
            JsonArray arr = p.getAsJsonArray("pos");
            return arr.size() >= 3
                    && isFiniteJsonNumber(arr.get(0))
                    && isFiniteJsonNumber(arr.get(1))
                    && isFiniteJsonNumber(arr.get(2));
        }
        return false;
    }

    private static Vec3 extractCoords(JsonObject p) {
        if (hasFiniteNumber(p, "x") && hasFiniteNumber(p, "y") && hasFiniteNumber(p, "z")) {
            double x = p.get("x").getAsDouble();
            double y = p.get("y").getAsDouble();
            double z = p.get("z").getAsDouble();
            return new Vec3(x, y, z);
        }
        if (p.has("pos") && p.get("pos").isJsonArray()) {
            JsonArray arr = p.getAsJsonArray("pos");
            if (arr.size() >= 3
                    && isFiniteJsonNumber(arr.get(0))
                    && isFiniteJsonNumber(arr.get(1))
                    && isFiniteJsonNumber(arr.get(2))) {
                return new Vec3(
                        arr.get(0).getAsDouble(),
                        arr.get(1).getAsDouble(),
                        arr.get(2).getAsDouble()
                );
            }
        }
        return null;
    }

    private static boolean hasFiniteNumber(JsonObject obj, String key) {
        if (obj == null || !obj.has(key)) {
            return false;
        }
        return isFiniteJsonNumber(obj.get(key));
    }

    private static boolean isFiniteJsonNumber(JsonElement el) {
        if (el == null || el.isJsonNull() || !el.isJsonPrimitive()) {
            return false;
        }
        try {
            double v = el.getAsDouble();
            return Double.isFinite(v);
        } catch (Exception ignored) {
            return false;
        }
    }

    private static boolean isFiniteVec(Vec3 v) {
        return v != null
                && Double.isFinite(v.x)
                && Double.isFinite(v.y)
                && Double.isFinite(v.z);
    }

    private static double clampRange(double raw) {
        if (!Double.isFinite(raw) || raw <= 0.0) {
            return DEFAULT_OWNER_GAZE_RANGE;
        }
        return Math.max(MIN_GAZE_RANGE, Math.min(MAX_GAZE_RANGE, raw));
    }

    private static double cleanZero(double v) {
        return (Math.abs(v) < 1e-12 || v == 0.0) ? 0.0 : v;
    }

    private static String formatCoords(Vec3 pos) {
        if (Math.abs(pos.x) > 1e14 || Math.abs(pos.y) > 1e14 || Math.abs(pos.z) > 1e14) {
            return String.format(Locale.ROOT, "(%.2f, %.2f, %.2f)", pos.x, pos.y, pos.z);
        }
        StringBuilder sb = new StringBuilder(32);
        sb.append('(');
        appendFixed2(sb, pos.x);
        sb.append(", ");
        appendFixed2(sb, pos.y);
        sb.append(", ");
        appendFixed2(sb, pos.z);
        sb.append(')');
        return sb.toString();
    }

    private static String formatAnglesSummary(float yaw, float pitch) {
        StringBuilder sb = new StringBuilder(36);
        sb.append("angles (yaw=");
        appendFixed1(sb, yaw);
        sb.append(", pitch=");
        appendFixed1(sb, pitch);
        sb.append(')');
        return sb.toString();
    }

    private static void appendFixed2(StringBuilder sb, double v) {
        if (!Double.isFinite(v)) {
            sb.append("0.00");
            return;
        }
        if (v < 0.0 || Double.doubleToRawLongBits(v) < 0L) {
            sb.append('-');
        }
        long scaled = Math.round(Math.abs(v) * 100.0);
        long whole = scaled / 100L;
        long frac = scaled % 100L;
        sb.append(whole).append('.');
        if (frac < 10L) {
            sb.append('0');
        }
        sb.append(frac);
    }

    private static void appendFixed1(StringBuilder sb, float v) {
        if (!Float.isFinite(v)) {
            sb.append("0.0");
            return;
        }
        if (v < 0.0F || Float.floatToRawIntBits(v) < 0) {
            sb.append('-');
        }
        long scaled = Math.round(Math.abs((double) v) * 10.0);
        sb.append(scaled / 10L).append('.').append(scaled % 10L);
    }

    private static boolean equalsIgnoreCaseSlice(String s, int start, int end, String lowerNeedle) {
        int nLen = lowerNeedle.length();
        if (end - start != nLen) {
            return false;
        }
        for (int i = 0; i < nLen; i++) {
            char c = s.charAt(start + i);
            char nc = lowerNeedle.charAt(i);
            if (c != nc) {
                char lc = (c >= 'A' && c <= 'Z') ? (char) (c + 32) : Character.toLowerCase(c);
                if (lc != nc) {
                    return false;
                }
            }
        }
        return true;
    }

    private static boolean containsIgnoreCaseAscii(String haystack, int hStart, int hEnd, String lowerNeedle) {
        int nLen = lowerNeedle.length();
        if (nLen == 0) {
            return true;
        }
        int limit = hEnd - nLen;
        if (limit < hStart) {
            return false;
        }
        char first = lowerNeedle.charAt(0);
        char firstUpper = (first >= 'a' && first <= 'z') ? (char) (first - 32) : first;
        for (int i = hStart; i <= limit; i++) {
            char c = haystack.charAt(i);
            if (c == first || c == firstUpper) {
                int j = 1;
                while (j < nLen) {
                    char hc = haystack.charAt(i + j);
                    char nc = lowerNeedle.charAt(j);
                    if (hc != nc && (hc < 'A' || hc > 'Z' || (char) (hc + 32) != nc)) {
                        break;
                    }
                    j++;
                }
                if (j == nLen) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean containsIgnoreCase(String haystack, String needle) {
        if (haystack == null || needle == null) {
            return false;
        }
        int nLen = needle.length();
        if (nLen == 0) {
            return true;
        }
        int hLen = haystack.length();
        if (nLen > hLen) {
            return false;
        }
        int limit = hLen - nLen;
        for (int i = 0; i <= limit; i++) {
            if (haystack.regionMatches(true, i, needle, 0, nLen)) {
                return true;
            }
        }
        return false;
    }

    private static JsonArray vec3Array(Vec3 v) {
        JsonArray arr = new JsonArray(3);
        arr.add(round3(v.x));
        arr.add(round3(v.y));
        arr.add(round3(v.z));
        return arr;
    }

    private static JsonArray vec3Array4(Vec3 v) {
        JsonArray arr = new JsonArray(3);
        arr.add(round4(v.x));
        arr.add(round4(v.y));
        arr.add(round4(v.z));
        return arr;
    }

    private static double round3(double v) {
        if (!Double.isFinite(v)) {
            return 0.0;
        }
        double r = Math.round(v * 1000.0) / 1000.0;
        return r == 0.0 ? 0.0 : r;
    }

    private static double round4(double v) {
        if (!Double.isFinite(v)) {
            return 0.0;
        }
        double r = Math.round(v * 10000.0) / 10000.0;
        return r == 0.0 ? 0.0 : r;
    }
}
