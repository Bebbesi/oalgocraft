package com.latexcraft.client.render;

import com.latexcraft.ModDataComponents;
import net.minecraft.core.particles.DustColorTransitionOptions;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;

/**
 * Glossy drip, goo splat, rubber bounce, shockwave, whip arc, electric arc, mirror-wet glint,
 * heel spark, and vulcanizer steam particle helpers for LatexCraft.
 *
 * <p>Reuses vanilla {@link DustParticleOptions}, {@link DustColorTransitionOptions}, slime, drip,
 * glint, smoke, and spark particle types so no extra particle description JSONs or atlas sprites
 * are required, while supporting arbitrary dyed latex ARGB colors with bounded, zero-alloc bursts.
 */
public final class LatexParticles {
    /** Creamy raw liquid latex tint (ARGB). */
    public static final int RAW_LATEX_CREAM = 0xFFF4F1E6;

    /** Glossy electric cyan-white highlight tint for baton/maul shockwaves (ARGB). */
    public static final int SHOCKWAVE_CYAN = 0xFF7CE8FF;

    /** Warm metallic gold-white tint for stiletto heel strike sparks (ARGB). */
    public static final int HEEL_SPARK_GOLD = 0xFFFFE6A8;

    /** Crisp white-cyan sheen tint for Mirror-Wet high-gloss glints (ARGB). */
    public static final int MIRROR_GLINT_WHITE = 0xFFF4FAFF;

    /** Default glossy dark goo tint (ARGB). */
    public static final int DEFAULT_GOO_COLOR = ModDataComponents.DEFAULT_LATEX_COLOR;

    private static final int MAX_BURST_PARTICLES = 64;
    public static final int MAX_WHIP_ARC_STEPS = 18;
    public static final int MAX_ELECTRIC_ARC_SEGMENTS = 16;
    public static final int MAX_STEAM_PARTICLES = 12;

    /**
     * Lazy inner holder keeping Minecraft particle-option construction out of {@link LatexParticles}
     * {@code <clinit>} so pure-Java JUnit 5 tests can run without game bootstrap, while ensuring
     * steady-state bursts allocate ZERO objects.
     */
    private static final class Presets {
        static final DustColorTransitionOptions ELECTRIC_CYAN_DUST =
                new DustColorTransitionOptions(toRgb24(MIRROR_GLINT_WHITE), toRgb24(SHOCKWAVE_CYAN), 0.85f);
        static final DustParticleOptions MIRROR_WHITE_DUST =
                new DustParticleOptions(toRgb24(MIRROR_GLINT_WHITE), 0.42f);
        static final DustParticleOptions HEEL_SPARK_DUST =
                new DustParticleOptions(toRgb24(HEEL_SPARK_GOLD), 0.48f);
        static final DustParticleOptions STEAM_CREAM_DUST =
                new DustParticleOptions(toRgb24(RAW_LATEX_CREAM), 0.80f);
        static final DustColorTransitionOptions DEFAULT_WHIP_DUST =
                new DustColorTransitionOptions(
                        computeSpecularHighlightRgb(DEFAULT_GOO_COLOR),
                        toRgb24(DEFAULT_GOO_COLOR),
                        0.78f
                );

        // Single-slot lock-free volatile caches avoid per-call allocations for dyed steady-state gear.
        private static volatile int cachedGlintRgb = toRgb24(MIRROR_GLINT_WHITE);
        private static volatile DustParticleOptions cachedGlintDust = MIRROR_WHITE_DUST;

        private static volatile int cachedWhipRgb = toRgb24(DEFAULT_GOO_COLOR);
        private static volatile DustColorTransitionOptions cachedWhipDust = DEFAULT_WHIP_DUST;

        private static volatile int cachedDripRgb = toRgb24(DEFAULT_GOO_COLOR);
        private static volatile DustColorTransitionOptions cachedDripDust =
                new DustColorTransitionOptions(computeSpecularHighlightRgb(DEFAULT_GOO_COLOR), toRgb24(DEFAULT_GOO_COLOR), 0.72f);

        private static volatile int cachedSplatRgb = toRgb24(DEFAULT_GOO_COLOR);
        private static volatile DustColorTransitionOptions cachedSplatDust =
                new DustColorTransitionOptions(computeSpecularHighlightRgb(DEFAULT_GOO_COLOR), toRgb24(DEFAULT_GOO_COLOR), 1.05f);

        private static volatile int cachedRingRgb = toRgb24(DEFAULT_GOO_COLOR);
        private static volatile DustColorTransitionOptions cachedRingDust =
                new DustColorTransitionOptions(toRgb24(SHOCKWAVE_CYAN), toRgb24(DEFAULT_GOO_COLOR), 1.2f);

        private static volatile int cachedBounceRgb = toRgb24(DEFAULT_GOO_COLOR);
        private static volatile DustParticleOptions cachedBounceDust =
                new DustParticleOptions(toRgb24(DEFAULT_GOO_COLOR), 0.9f);

        private static volatile int cachedTrailRgb = toRgb24(DEFAULT_GOO_COLOR);
        private static volatile DustColorTransitionOptions cachedTrailDust =
                new DustColorTransitionOptions(computeSpecularHighlightRgb(DEFAULT_GOO_COLOR), toRgb24(DEFAULT_GOO_COLOR), 0.65f);

        private static volatile int cachedSparkleRgb = toRgb24(MIRROR_GLINT_WHITE);
        private static volatile DustParticleOptions cachedSparkleDust =
                new DustParticleOptions(computeSpecularHighlightRgb(MIRROR_GLINT_WHITE), 0.65f);

        static DustParticleOptions mirrorGlintDust(int argbColor) {
            int highlightRgb = computeSpecularHighlightRgb(argbColor);
            if (highlightRgb == cachedGlintRgb) {
                return cachedGlintDust;
            }
            DustParticleOptions created = new DustParticleOptions(highlightRgb, 0.42f);
            cachedGlintRgb = highlightRgb;
            cachedGlintDust = created;
            return created;
        }

        static DustColorTransitionOptions whipArcDust(int argbColor) {
            int baseRgb = toRgb24(argbColor);
            if (baseRgb == cachedWhipRgb) {
                return cachedWhipDust;
            }
            DustColorTransitionOptions created =
                    new DustColorTransitionOptions(computeSpecularHighlightRgb(argbColor), baseRgb, 0.78f);
            cachedWhipRgb = baseRgb;
            cachedWhipDust = created;
            return created;
        }

        static DustColorTransitionOptions dripDust(int argbColor) {
            int baseRgb = toRgb24(argbColor);
            if (baseRgb == cachedDripRgb) {
                return cachedDripDust;
            }
            DustColorTransitionOptions created =
                    new DustColorTransitionOptions(computeSpecularHighlightRgb(argbColor), baseRgb, 0.72f);
            cachedDripRgb = baseRgb;
            cachedDripDust = created;
            return created;
        }

        static DustColorTransitionOptions splatDust(int argbColor) {
            int baseRgb = toRgb24(argbColor);
            if (baseRgb == cachedSplatRgb) {
                return cachedSplatDust;
            }
            DustColorTransitionOptions created =
                    new DustColorTransitionOptions(computeSpecularHighlightRgb(argbColor), baseRgb, 1.05f);
            cachedSplatRgb = baseRgb;
            cachedSplatDust = created;
            return created;
        }

        static DustColorTransitionOptions ringDust(int argbColor) {
            int baseRgb = toRgb24(argbColor);
            if (baseRgb == cachedRingRgb) {
                return cachedRingDust;
            }
            DustColorTransitionOptions created =
                    new DustColorTransitionOptions(toRgb24(SHOCKWAVE_CYAN), baseRgb, 1.2f);
            cachedRingRgb = baseRgb;
            cachedRingDust = created;
            return created;
        }

        static DustParticleOptions bounceDust(int argbColor) {
            int baseRgb = toRgb24(argbColor);
            if (baseRgb == cachedBounceRgb) {
                return cachedBounceDust;
            }
            DustParticleOptions created = new DustParticleOptions(baseRgb, 0.9f);
            cachedBounceRgb = baseRgb;
            cachedBounceDust = created;
            return created;
        }

        static DustColorTransitionOptions trailDust(int argbColor) {
            int baseRgb = toRgb24(argbColor);
            if (baseRgb == cachedTrailRgb) {
                return cachedTrailDust;
            }
            DustColorTransitionOptions created =
                    new DustColorTransitionOptions(computeSpecularHighlightRgb(argbColor), baseRgb, 0.65f);
            cachedTrailRgb = baseRgb;
            cachedTrailDust = created;
            return created;
        }

        static DustParticleOptions sparkleDust(int argbColor) {
            int highlightRgb = computeSpecularHighlightRgb(argbColor);
            if (highlightRgb == cachedSparkleRgb) {
                return cachedSparkleDust;
            }
            DustParticleOptions created = new DustParticleOptions(highlightRgb, 0.65f);
            cachedSparkleRgb = highlightRgb;
            cachedSparkleDust = created;
            return created;
        }
    }

    private LatexParticles() {}

    /**
     * Spawns a glossy hanging/falling latex drip at {@code (x, y, z)}.
     */
    public static void spawnLatexDrip(Level level, double x, double y, double z, int argbColor) {
        if (level == null) {
            return;
        }
        emit(level, Presets.dripDust(argbColor), x, y, z, 0.0, -0.05, 0.0);
        emit(level, ParticleTypes.FALLING_DRIPSTONE_WATER, x, y - 0.04, z, 0.0, -0.02, 0.0);
    }

    /**
     * Spawns a radial glossy goo splat burst (dyed dust droplets + slime sheen globs).
     */
    public static void spawnGooSplat(Level level, double x, double y, double z, int argbColor, int count) {
        if (level == null) {
            return;
        }
        int clamped = clampCount(count);
        DustColorTransitionOptions glossyBlob = Presets.splatDust(argbColor);
        RandomSource random = level.getRandom();

        for (int i = 0; i < clamped; i++) {
            double angle = (Math.PI * 2.0 * i) / clamped + (random.nextDouble() - 0.5) * 0.35;
            double speed = 0.08 + random.nextDouble() * 0.16;
            double vx = Math.cos(angle) * speed;
            double vy = 0.06 + random.nextDouble() * 0.16;
            double vz = Math.sin(angle) * speed;

            emit(level, glossyBlob, x + vx * 0.4, y + 0.05, z + vz * 0.4, vx, vy, vz);
            if ((i & 1) == 0) {
                emit(level, ParticleTypes.ITEM_SLIME, x, y + 0.06, z, vx * 0.7, vy * 0.85, vz * 0.7);
            }
        }
    }

    /**
     * Spawns an expanding horizontal shockwave ring (used by Rubber-Steel Baton/Maul and Whip).
     */
    public static void spawnShockwaveRing(
            Level level,
            double x,
            double y,
            double z,
            double radius,
            int argbColor
    ) {
        if (level == null) {
            return;
        }
        double safeRadius = sanitizeRadius(radius);
        int points = clampCount((int) Math.round(12 + safeRadius * 6));
        double step = (Math.PI * 2.0) / points;
        DustColorTransitionOptions ringDust = Presets.ringDust(argbColor);

        for (int i = 0; i < points; i++) {
            double theta = step * i;
            double cos = Math.cos(theta);
            double sin = Math.sin(theta);
            double ox = cos * safeRadius;
            double oz = sin * safeRadius;
            double vx = cos * 0.22;
            double vz = sin * 0.22;

            emit(level, ringDust, x + ox * 0.35, y + 0.12, z + oz * 0.35, vx, 0.04, vz);
            if ((i % 3) == 0) {
                emit(level, ParticleTypes.ELECTRIC_SPARK, x + ox * 0.55, y + 0.18, z + oz * 0.55, vx * 0.8, 0.09, vz * 0.8);
            }
        }
        emit(level, ParticleTypes.SMALL_GUST, x, y + 0.15, z, 0.0, 0.05, 0.0);
    }

    /**
     * Spawns an elastic rubber rebound ring when an entity bounces off rubber blocks or traps.
     */
    public static void spawnBounceBurst(Level level, double x, double y, double z, int argbColor) {
        if (level == null) {
            return;
        }
        DustParticleOptions dust = Presets.bounceDust(argbColor);
        double step = (Math.PI * 2.0) / 12.0;
        for (int i = 0; i < 12; i++) {
            double theta = step * i;
            double ox = Math.cos(theta) * 0.55;
            double oz = Math.sin(theta) * 0.55;
            emit(level, dust, x + ox, y + 0.08, z + oz, ox * 0.18, 0.14, oz * 0.18);
        }
        emit(level, ParticleTypes.CLOUD, x, y + 0.05, z, 0.0, 0.04, 0.0);
    }

    /**
     * Spawns a subtle in-flight glossy droplet behind a moving goo projectile.
     */
    public static void spawnGooTrail(
            Level level,
            double x,
            double y,
            double z,
            double vx,
            double vy,
            double vz,
            int argbColor
    ) {
        if (level == null) {
            return;
        }
        emit(level, Presets.trailDust(argbColor), x, y, z, -vx * 0.08, -vy * 0.08 - 0.01, -vz * 0.08);
    }

    /**
     * Spawns a small metallic glint burst when a leash snaps onto or detaches from a collar D-ring.
     */
    public static void spawnLeashSparkle(Level level, Vec3 pos, int argbColor) {
        if (level == null || pos == null) {
            return;
        }
        emit(level, Presets.sparkleDust(argbColor), pos.x, pos.y, pos.z, 0.0, 0.04, 0.0);
        emit(level, ParticleTypes.WAX_ON, pos.x, pos.y, pos.z, 0.0, 0.03, 0.0);
    }

    /**
     * Spawns a curved glossy whip lash arc from {@code start} to {@code end} with a sharp tip
     * crack burst. Bounded and zero-alloc in steady state.
     */
    public static void spawnWhipArc(Level level, Vec3 start, Vec3 end, int argbColor) {
        if (start == null || end == null) {
            return;
        }
        spawnWhipArc(level, start.x, start.y, start.z, end.x, end.y, end.z, argbColor);
    }

    /**
     * Spawns a curved glossy whip lash arc between two 3D points with a sharp crack burst at the
     * tip. Uses only vanilla particle types and cached options for zero-alloc emission.
     */
    public static void spawnWhipArc(
            Level level,
            double startX,
            double startY,
            double startZ,
            double endX,
            double endY,
            double endZ,
            int argbColor
    ) {
        if (level == null || !areFinite(startX, startY, startZ) || !areFinite(endX, endY, endZ)) {
            return;
        }
        double dx = endX - startX;
        double dy = endY - startY;
        double dz = endZ - startZ;
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (dist < 1.0e-4) {
            emit(level, ParticleTypes.CRIT, endX, endY, endZ, 0.0, 0.05, 0.0);
            emit(level, ParticleTypes.END_ROD, endX, endY, endZ, 0.0, 0.02, 0.0);
            return;
        }

        int steps = computeWhipArcSteps(dist);
        double horiz = Math.hypot(dx, dz);
        double sideX = horiz > 1.0e-4 ? (-dz / horiz) : 1.0;
        double sideZ = horiz > 1.0e-4 ? (dx / horiz) : 0.0;
        double archAmp = Math.min(0.45, dist * 0.085);
        double whipAmp = Math.min(0.32, dist * 0.065);
        DustColorTransitionOptions lashDust = Presets.whipArcDust(argbColor);

        for (int i = 1; i <= steps; i++) {
            double t = (double) i / steps;
            double lift = sampleWhipArchOffset(t, archAmp);
            double wave = Math.sin(Math.PI * 2.0 * t) * (1.0 - t) * whipAmp;
            double px = startX + dx * t + sideX * wave;
            double py = startY + dy * t + lift;
            double pz = startZ + dz * t + sideZ * wave;

            emit(level, lashDust, px, py, pz, sideX * wave * 0.06, 0.015, sideZ * wave * 0.06);
            if (i == (steps >> 1)) {
                emit(level, ParticleTypes.CLOUD, px, py, pz, 0.0, 0.01, 0.0);
            }
        }

        // Sharp supersonic crack flash at the lash tip
        double invDist = 1.0 / dist;
        double tipVx = dx * invDist * 0.14;
        double tipVy = dy * invDist * 0.10 + 0.04;
        double tipVz = dz * invDist * 0.14;
        emit(level, ParticleTypes.CRIT, endX, endY, endZ, tipVx, tipVy, tipVz);
        emit(level, ParticleTypes.CRIT, endX, endY, endZ, -sideX * 0.10, 0.07, -sideZ * 0.10);
        emit(level, ParticleTypes.CRIT, endX, endY, endZ, sideX * 0.10, 0.07, sideZ * 0.10);
        emit(level, ParticleTypes.END_ROD, endX, endY, endZ, 0.0, 0.03, 0.0);
    }

    /**
     * Spawns a jagged electric shock arc between {@code start} and {@code end} using default
     * bounded segment density.
     */
    public static void spawnElectricArc(Level level, Vec3 start, Vec3 end) {
        if (start == null || end == null) {
            return;
        }
        spawnElectricArc(level, start.x, start.y, start.z, end.x, end.y, end.z, 10);
    }

    /**
     * Spawns a bounded, zero-alloc jagged high-voltage stun arc between two 3D points.
     */
    public static void spawnElectricArc(
            Level level,
            double startX,
            double startY,
            double startZ,
            double endX,
            double endY,
            double endZ,
            int segments
    ) {
        if (level == null || !areFinite(startX, startY, startZ) || !areFinite(endX, endY, endZ)) {
            return;
        }
        int clamped = clampElectricArcSegments(segments);
        double dx = endX - startX;
        double dy = endY - startY;
        double dz = endZ - startZ;
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
        double horiz = Math.hypot(dx, dz);
        double sideX = horiz > 1.0e-4 ? (-dz / horiz) : 1.0;
        double sideZ = horiz > 1.0e-4 ? (dx / horiz) : 0.0;
        double jitterAmp = Math.min(0.32, Math.max(0.06, dist * 0.075));
        RandomSource random = level.getRandom();

        for (int i = 0; i <= clamped; i++) {
            double t = (double) i / clamped;
            double envelope = 4.0 * t * (1.0 - t); // zero jitter at endpoints
            double sideJit = (random.nextDouble() * 2.0 - 1.0) * jitterAmp * envelope;
            double vertJit = (random.nextDouble() * 2.0 - 1.0) * jitterAmp * 0.75 * envelope;

            double px = startX + dx * t + sideX * sideJit;
            double py = startY + dy * t + vertJit;
            double pz = startZ + dz * t + sideZ * sideJit;

            emit(level, ParticleTypes.ELECTRIC_SPARK, px, py, pz, sideX * sideJit * 0.15, 0.02, sideZ * sideJit * 0.15);
            if ((i & 1) == 1) {
                emit(level, Presets.ELECTRIC_CYAN_DUST, px, py, pz, 0.0, 0.01, 0.0);
            }
        }
        emit(level, ParticleTypes.GLOW, endX, endY, endZ, 0.0, 0.02, 0.0);
    }

    /**
     * Spawns a subtle, bounded Mirror-Wet specular sheen glint sparkle with neutral white highlight.
     */
    public static void spawnMirrorWetGlint(Level level, double x, double y, double z) {
        spawnMirrorWetGlint(level, x, y, z, MIRROR_GLINT_WHITE);
    }

    /**
     * Spawns a subtle, bounded Mirror-Wet glossy specular glint sparkle (2 particles max,
     * zero-alloc in steady state) matching the equipped wearable's highlight hue.
     */
    public static void spawnMirrorWetGlint(Level level, double x, double y, double z, int argbColor) {
        if (level == null || !areFinite(x, y, z)) {
            return;
        }
        emit(level, ParticleTypes.END_ROD, x, y, z, 0.0, 0.012, 0.0);
        emit(level, Presets.mirrorGlintDust(argbColor), x, y + 0.03, z, 0.0, 0.008, 0.0);
    }

    /**
     * Spawns low-cost stiletto heel strike sparks on hard stone/metal surfaces.
     */
    public static void spawnHeelSpark(Level level, double x, double y, double z, boolean landing) {
        spawnHeelSpark(level, x, y, z, 0.0, 0.0, landing);
    }

    /**
     * Spawns bounded, zero-alloc stiletto heel strike sparks on stone/metal surfaces, kicking
     * cleanly backward on sprint strides or radially outward on impactful landings.
     */
    public static void spawnHeelSpark(
            Level level,
            double x,
            double y,
            double z,
            double dirX,
            double dirZ,
            boolean landing
    ) {
        if (level == null || !areFinite(x, y, z)) {
            return;
        }
        double safeDx = Double.isFinite(dirX) ? dirX : 0.0;
        double safeDz = Double.isFinite(dirZ) ? dirZ : 0.0;
        int count = computeHeelSparkCount(landing);
        RandomSource random = level.getRandom();

        if (landing) {
            double stepAngle = (Math.PI * 2.0) / count;
            double baseAngle = random.nextDouble() * Math.PI * 2.0;
            for (int i = 0; i < count; i++) {
                double theta = baseAngle + stepAngle * i;
                double cos = Math.cos(theta);
                double sin = Math.sin(theta);
                double speed = 0.09 + random.nextDouble() * 0.06;
                ParticleOptions type = (i & 1) == 0 ? ParticleTypes.ELECTRIC_SPARK : ParticleTypes.CRIT;
                emit(level, type, x + cos * 0.14, y + 0.04, z + sin * 0.14, cos * speed, 0.06 + random.nextDouble() * 0.05, sin * speed);
            }
            emit(level, Presets.HEEL_SPARK_DUST, x, y + 0.05, z, 0.0, 0.04, 0.0);
            return;
        }

        double len = Math.hypot(safeDx, safeDz);
        double backX = len > 1.0e-4 ? (-safeDx / len) : (random.nextDouble() - 0.5);
        double backZ = len > 1.0e-4 ? (-safeDz / len) : (random.nextDouble() - 0.5);
        double perpX = -backZ;
        double perpZ = backX;

        for (int i = 0; i < count; i++) {
            double spread = (i == 0 ? 0.35 : -0.35) * (0.6 + random.nextDouble() * 0.5);
            double vx = (backX * 0.11) + (perpX * spread * 0.06);
            double vy = 0.045 + random.nextDouble() * 0.04;
            double vz = (backZ * 0.11) + (perpZ * spread * 0.06);
            ParticleOptions type = (i == 0) ? ParticleTypes.ELECTRIC_SPARK : Presets.HEEL_SPARK_DUST;
            emit(level, type, x, y + 0.03, z, vx, vy, vz);
        }
    }

    /**
     * Spawns buoyant Vulcanizer curing steam puffs using the default puff count.
     */
    public static void spawnVulcanizerSteam(Level level, double x, double y, double z) {
        spawnVulcanizerSteam(level, x, y, z, 4);
    }

    /**
     * Spawns bounded, zero-alloc Vulcanizer curing steam puffs rising smoothly from the curing
     * chamber ({@code CAMPFIRE_COSY_SMOKE}, {@code WHITE_SMOKE}, subtle cream vapor &amp; ember).
     */
    public static void spawnVulcanizerSteam(Level level, double x, double y, double z, int count) {
        if (level == null || !areFinite(x, y, z)) {
            return;
        }
        int clamped = clampSteamCount(count);
        RandomSource random = level.getRandom();

        for (int i = 0; i < clamped; i++) {
            double ox = (random.nextDouble() - 0.5) * 0.28;
            double oy = random.nextDouble() * 0.08;
            double oz = (random.nextDouble() - 0.5) * 0.28;
            double vx = (random.nextDouble() - 0.5) * 0.015;
            double vy = 0.042 + random.nextDouble() * 0.028;
            double vz = (random.nextDouble() - 0.5) * 0.015;

            ParticleOptions steamType = (i % 3 == 0)
                    ? ParticleTypes.CAMPFIRE_COSY_SMOKE
                    : ParticleTypes.WHITE_SMOKE;
            emit(level, steamType, x + ox, y + oy, z + oz, vx, vy, vz);
        }
        emit(level, Presets.STEAM_CREAM_DUST, x, y + 0.06, z, 0.0, 0.03, 0.0);
        if (clamped >= 4) {
            double ex = (random.nextDouble() - 0.5) * 0.16;
            double ez = (random.nextDouble() - 0.5) * 0.16;
            emit(level, ParticleTypes.SMALL_FLAME, x + ex, y + 0.02, z + ez, 0.0, 0.02, 0.0);
        }
    }

    private static boolean areFinite(double x, double y, double z) {
        return Double.isFinite(x) && Double.isFinite(y) && Double.isFinite(z);
    }

    private static void emit(
            Level level,
            ParticleOptions options,
            double x,
            double y,
            double z,
            double vx,
            double vy,
            double vz
    ) {
        if (level instanceof ServerLevel serverLevel) {
            serverLevel.sendParticles(options, x, y, z, 1, vx, vy, vz, 0.02);
        } else {
            level.addParticle(options, x, y, z, vx, vy, vz);
        }
    }

    // -------------------------------------------------------------------------
    // Pure-Java math helpers (unit-testable without booting Minecraft)
    // -------------------------------------------------------------------------

    /** Masks an ARGB or RGB int down to 24-bit {@code 0xRRGGBB}. */
    public static int toRgb24(int argbOrRgb) {
        return argbOrRgb & 0x00FFFFFF;
    }

    /**
     * Computes a brightened glossy specular highlight RGB tint from a base latex color so even
     * obsidian-black latex produces a crisp sheen highlight.
     */
    public static int computeSpecularHighlightRgb(int argbOrRgb) {
        int rgb = toRgb24(argbOrRgb);
        int r = (rgb >> 16) & 0xFF;
        int g = (rgb >> 8) & 0xFF;
        int b = rgb & 0xFF;

        int hr = Math.min(255, (int) Math.round(r * 0.45 + 255 * 0.55));
        int hg = Math.min(255, (int) Math.round(g * 0.45 + 255 * 0.55));
        int hb = Math.min(255, (int) Math.round(b * 0.45 + 255 * 0.55));
        return (hr << 16) | (hg << 8) | hb;
    }

    /** Clamps a requested burst particle count safely to {@code [1, 64]}. */
    public static int clampCount(int count) {
        return Math.max(1, Math.min(MAX_BURST_PARTICLES, count));
    }

    /** Sanitizes a shockwave radius to finite values in {@code [0.1, 16.0]}. */
    public static double sanitizeRadius(double radius) {
        if (!Double.isFinite(radius)) {
            return 1.0;
        }
        return Math.max(0.1, Math.min(16.0, radius));
    }

    /**
     * Computes bounded whip lash arc sampling steps in {@code [4, MAX_WHIP_ARC_STEPS]} from
     * world-space lash distance.
     */
    public static int computeWhipArcSteps(double distance) {
        if (!Double.isFinite(distance) || distance <= 0.0) {
            return 4;
        }
        int computed = (int) Math.round(4.0 + distance * 2.4);
        return Math.max(4, Math.min(MAX_WHIP_ARC_STEPS, computed));
    }

    /**
     * Evaluates the smooth vertical arch displacement along a whip lash at {@code t in [0, 1]}.
     * Zero at both endpoints and peaking at {@code t = 0.5}.
     */
    public static double sampleWhipArchOffset(double t, double amplitude) {
        if (!Double.isFinite(t) || !Double.isFinite(amplitude)) {
            return 0.0;
        }
        double clampedT = Math.max(0.0, Math.min(1.0, t));
        return Math.sin(Math.PI * clampedT) * amplitude;
    }

    /** Clamps electric arc segment count safely to {@code [2, MAX_ELECTRIC_ARC_SEGMENTS]}. */
    public static int clampElectricArcSegments(int segments) {
        return Math.max(2, Math.min(MAX_ELECTRIC_ARC_SEGMENTS, segments));
    }

    /** Returns the bounded heel spark count ({@code 5} for landing impacts, {@code 2} for strides). */
    public static int computeHeelSparkCount(boolean landing) {
        return landing ? 5 : 2;
    }

    /** Clamps Vulcanizer curing steam puff count safely to {@code [1, MAX_STEAM_PARTICLES]}. */
    public static int clampSteamCount(int count) {
        return Math.max(1, Math.min(MAX_STEAM_PARTICLES, count));
    }

    /**
     * Computes evenly distributed horizontal {@code (dx, dz)} offsets around a ring of {@code radius}.
     */
    public static double[][] computeRingOffsets(int count, double radius) {
        int n = clampCount(count);
        double r = sanitizeRadius(radius);
        double[][] out = new double[n][2];
        for (int i = 0; i < n; i++) {
            double theta = (Math.PI * 2.0 * i) / n;
            out[i][0] = Math.cos(theta) * r;
            out[i][1] = Math.sin(theta) * r;
        }
        return out;
    }
}
