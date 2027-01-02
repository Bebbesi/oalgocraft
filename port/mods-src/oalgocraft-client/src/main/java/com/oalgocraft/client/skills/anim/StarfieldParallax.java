package com.oalgocraft.client.skills.anim;

import java.util.List;

/**
 * Deterministic seeded multi-layer celestial starfield with 3 parallax depth layers,
 * per-star twinkling phase, slowly rotating astrolabe compass rings, and 10 radial
 * branch nebula glow specifications matching the Wave 10 constellation palette.
 *
 * <p>Zero per-frame allocations and zero Minecraft/OpenGL dependencies.
 */
public final class StarfieldParallax {
    public static final long DEFAULT_SEED = 0x0A160C7AF757A75L;
    public static final int DEFAULT_STAR_COUNT = 192;
    public static final int LAYER_COUNT = 3;
    public static final double MAX_DT = 0.05;

    private static final float TWO_PI = (float) (Math.PI * 2.0);
    private static final float DEFAULT_NEBULA_ORBIT_RADIUS = 310.0f;
    private static final float DEFAULT_NEBULA_GLOW_RADIUS = 175.0f;

    private static final int[] STAR_PALETTE = {
            0xFFF4E4, // warm starlight
            0xCFE6FF, // cool ice blue
            0xFFE8A3, // nexus pale gold
            0xE8F0FF, // bridge starlight
            0xDFD0FF  // soft arcane lavender
    };

    private static final float[] DEFAULT_RING_RADII = {108.0f, 250.0f, 392.0f, 480.0f};
    private static final float[] DEFAULT_RING_VELOCITIES = {0.018f, -0.012f, 0.008f, -0.005f};
    private static final int[] DEFAULT_RING_TICKS = {10, 20, 40, 60};
    private static final int[] DEFAULT_RING_RGB = {0x445577, 0x334466, 0x445577, 0x334466};
    private static final float[] DEFAULT_RING_ALPHA = {0.24f, 0.18f, 0.26f, 0.15f};

    /** Immutable radial nebula glow specification for a skill branch sector. */
    public record NebulaSpec(
            String branchId,
            float worldX,
            float worldY,
            float radius,
            float angleDeg,
            int accentRgb,
            int nebulaRgb,
            float phase,
            float baseAlpha
    ) {}

    private final long seed;
    private final int starCount;

    // Structure-of-Arrays star storage for zero-allocation iteration.
    private final float[] starNormX;
    private final float[] starNormY;
    private final byte[] starLayer;
    private final float[] starParallax;
    private final float[] starPhase;
    private final float[] starTwinkleSpeed;
    private final float[] starBaseAlpha;
    private final byte[] starSize;
    private final int[] starRgb;

    // Astrolabe compass rings.
    private int ringCount;
    private float[] ringRadius;
    private float[] ringVelocity;
    private float[] ringAngle;
    private int[] ringTicks;
    private int[] ringRgb;
    private float[] ringBaseAlpha;

    // Radial branch nebula glow specs (10 branches by default).
    private NebulaSpec[] nebulae;

    private double time;
    private boolean reducedMotion;

    public StarfieldParallax() {
        this(DEFAULT_SEED, DEFAULT_STAR_COUNT);
    }

    public StarfieldParallax(long seed) {
        this(seed, DEFAULT_STAR_COUNT);
    }

    public StarfieldParallax(long seed, int starCount) {
        this.seed = seed;
        this.starCount = Math.max(0, Math.min(2048, starCount));

        this.starNormX = new float[this.starCount];
        this.starNormY = new float[this.starCount];
        this.starLayer = new byte[this.starCount];
        this.starParallax = new float[this.starCount];
        this.starPhase = new float[this.starCount];
        this.starTwinkleSpeed = new float[this.starCount];
        this.starBaseAlpha = new float[this.starCount];
        this.starSize = new byte[this.starCount];
        this.starRgb = new int[this.starCount];

        long[] rngState = {seed == 0L ? DEFAULT_SEED : seed};
        int layer0Limit = (this.starCount * 47) / 100;
        int layer1Limit = (this.starCount * 81) / 100;

        for (int i = 0; i < this.starCount; i++) {
            int layer = i < layer0Limit ? 0 : (i < layer1Limit ? 1 : 2);
            starLayer[i] = (byte) layer;
            starNormX[i] = nextUnitFloat(rngState);
            starNormY[i] = nextUnitFloat(rngState);
            starPhase[i] = nextUnitFloat(rngState) * TWO_PI;

            if (layer == 0) {
                starParallax[i] = 0.12f;
                starTwinkleSpeed[i] = 0.45f + nextUnitFloat(rngState) * 0.50f;
                starBaseAlpha[i] = 0.24f + nextUnitFloat(rngState) * 0.28f;
                starSize[i] = 1;
            } else if (layer == 1) {
                starParallax[i] = 0.28f;
                starTwinkleSpeed[i] = 0.75f + nextUnitFloat(rngState) * 0.70f;
                starBaseAlpha[i] = 0.40f + nextUnitFloat(rngState) * 0.34f;
                starSize[i] = nextUnitFloat(rngState) < 0.72f ? (byte) 1 : (byte) 2;
            } else {
                starParallax[i] = 0.50f;
                starTwinkleSpeed[i] = 1.05f + nextUnitFloat(rngState) * 0.85f;
                starBaseAlpha[i] = 0.62f + nextUnitFloat(rngState) * 0.33f;
                starSize[i] = 2;
            }

            int paletteIdx = (int) (nextLong(rngState) & 0x7FFF_FFFFL) % STAR_PALETTE.length;
            starRgb[i] = STAR_PALETTE[paletteIdx];
        }

        // Initialize default astrolabe rings matching constellation_meta.json.
        this.ringCount = DEFAULT_RING_RADII.length;
        this.ringRadius = DEFAULT_RING_RADII.clone();
        this.ringVelocity = DEFAULT_RING_VELOCITIES.clone();
        this.ringAngle = new float[this.ringCount];
        this.ringTicks = DEFAULT_RING_TICKS.clone();
        this.ringRgb = DEFAULT_RING_RGB.clone();
        this.ringBaseAlpha = DEFAULT_RING_ALPHA.clone();
        for (int i = 0; i < this.ringCount; i++) {
            this.ringAngle[i] = nextUnitFloat(rngState) * TWO_PI;
        }

        // Initialize 10 radial branch nebula glow specs matching W10 constellation_meta.json.
        this.nebulae = createDefaultBranchNebulae();
    }

    /** Advances star twinkling, nebula breathing, and astrolabe ring rotation with zero allocations. */
    public void update(double dt) {
        if (!Double.isFinite(dt) || dt <= 0.0) {
            return;
        }
        double clampedDt = Math.min(dt, MAX_DT);
        if (reducedMotion) {
            return;
        }
        time += clampedDt;
        float fdt = (float) clampedDt;
        for (int i = 0; i < ringCount; i++) {
            float next = ringAngle[i] + ringVelocity[i] * fdt;
            next %= TWO_PI;
            if (next < 0.0f) {
                next += TWO_PI;
            }
            ringAngle[i] = next;
        }
    }

    public void setReducedMotion(boolean reducedMotion) {
        this.reducedMotion = reducedMotion;
    }

    public boolean isReducedMotion() {
        return reducedMotion;
    }

    public double getTime() {
        return time;
    }

    public long getSeed() {
        return seed;
    }

    // ---- Starfield Accessors (zero allocation) ----

    public int getStarCount() {
        return starCount;
    }

    public int getStarLayer(int index) {
        return starLayer[index];
    }

    public float getStarParallax(int index) {
        return starParallax[index];
    }

    public float getStarNormX(int index) {
        return starNormX[index];
    }

    public float getStarNormY(int index) {
        return starNormY[index];
    }

    public int getStarSize(int index) {
        return starSize[index];
    }

    public int getStarRgb(int index) {
        return starRgb[index];
    }

    /**
     * Computes wrapped viewport X coordinate for star {@code index} with depth parallax.
     * Guaranteed finite and in {@code [0, viewportW)} whenever {@code viewportW > 0}.
     */
    public float getStarScreenX(int index, double cameraX, int viewportW) {
        if (viewportW <= 0) {
            return 0.0f;
        }
        double safeCam = Double.isFinite(cameraX) ? cameraX : 0.0;
        double raw = starNormX[index] * viewportW - safeCam * starParallax[index];
        return positiveMod(raw, viewportW);
    }

    /**
     * Computes wrapped viewport Y coordinate for star {@code index} with depth parallax.
     * Guaranteed finite and in {@code [0, viewportH)} whenever {@code viewportH > 0}.
     */
    public float getStarScreenY(int index, double cameraY, int viewportH) {
        if (viewportH <= 0) {
            return 0.0f;
        }
        double safeCam = Double.isFinite(cameraY) ? cameraY : 0.0;
        double raw = starNormY[index] * viewportH - safeCam * starParallax[index];
        return positiveMod(raw, viewportH);
    }

    /** Returns current twinkling alpha in {@code [0, 1]} for star {@code index}. */
    public float getStarAlpha(int index) {
        float base = starBaseAlpha[index];
        if (reducedMotion) {
            return base;
        }
        float twinkle = 0.65f + 0.35f * (float) Math.sin(time * starTwinkleSpeed[index] + starPhase[index]);
        return NodeGlowClock.clamp01(base * twinkle);
    }

    /** Returns packed ARGB color for star {@code index} scaled by {@code globalAlpha}. */
    public int getStarArgb(int index, float globalAlpha) {
        return NodeGlowClock.withAlpha(starRgb[index], getStarAlpha(index) * NodeGlowClock.clamp01(globalAlpha));
    }

    // ---- Astrolabe Compass Ring Accessors ----

    public int getRingCount() {
        return ringCount;
    }

    public float getRingRadius(int index) {
        return ringRadius[index];
    }

    public float getRingAngle(int index) {
        return ringAngle[index];
    }

    public float getRingAngularVelocity(int index) {
        return ringVelocity[index];
    }

    public int getRingTickCount(int index) {
        return ringTicks[index];
    }

    public int getRingRgb(int index) {
        return ringRgb[index];
    }

    public float getRingAlpha(int index) {
        return ringBaseAlpha[index];
    }

    public int getRingArgb(int index, float globalAlpha) {
        return NodeGlowClock.withAlpha(ringRgb[index], ringBaseAlpha[index] * NodeGlowClock.clamp01(globalAlpha));
    }

    /** Optionally replaces astrolabe ring radii (e.g., synchronized from {@code constellation_meta.json}). */
    public void configureRingRadii(float[] radii) {
        if (radii == null || radii.length == 0) {
            return;
        }
        int n = radii.length;
        float[] newRadii = new float[n];
        float[] newVel = new float[n];
        float[] newAngle = new float[n];
        int[] newTicks = new int[n];
        int[] newRgb = new int[n];
        float[] newAlpha = new float[n];
        for (int i = 0; i < n; i++) {
            float r = radii[i];
            newRadii[i] = Float.isFinite(r) && r > 0.0f ? r : DEFAULT_RING_RADII[i % DEFAULT_RING_RADII.length];
            newVel[i] = DEFAULT_RING_VELOCITIES[i % DEFAULT_RING_VELOCITIES.length];
            newAngle[i] = i < this.ringCount ? this.ringAngle[i] : (i * 0.62831855f);
            newTicks[i] = DEFAULT_RING_TICKS[i % DEFAULT_RING_TICKS.length];
            newRgb[i] = DEFAULT_RING_RGB[i % DEFAULT_RING_RGB.length];
            newAlpha[i] = DEFAULT_RING_ALPHA[i % DEFAULT_RING_ALPHA.length];
        }
        this.ringCount = n;
        this.ringRadius = newRadii;
        this.ringVelocity = newVel;
        this.ringAngle = newAngle;
        this.ringTicks = newTicks;
        this.ringRgb = newRgb;
        this.ringBaseAlpha = newAlpha;
    }

    // ---- 10 Radial Branch Nebula Glow Specs ----

    public int getNebulaCount() {
        return nebulae.length;
    }

    /** Returns the pre-allocated immutable nebula specification at {@code index} (zero allocation). */
    public NebulaSpec getNebulaSpec(int index) {
        return nebulae[index];
    }

    public String getNebulaBranchId(int index) {
        return nebulae[index].branchId();
    }

    public float getNebulaWorldX(int index) {
        return nebulae[index].worldX();
    }

    public float getNebulaWorldY(int index) {
        return nebulae[index].worldY();
    }

    public float getNebulaRadius(int index) {
        return nebulae[index].radius();
    }

    public float getNebulaAngleDeg(int index) {
        return nebulae[index].angleDeg();
    }

    public int getNebulaAccentRgb(int index) {
        return nebulae[index].accentRgb();
    }

    public int getNebulaRgb(int index) {
        return nebulae[index].nebulaRgb();
    }

    /** Returns subtle breathing nebula glow alpha in {@code [0, 1]} (static under reduced motion). */
    public float getNebulaAlpha(int index) {
        NebulaSpec spec = nebulae[index];
        if (reducedMotion) {
            return spec.baseAlpha();
        }
        float breath = 0.84f + 0.16f * (float) Math.sin(time * 0.55 + spec.phase());
        return NodeGlowClock.clamp01(spec.baseAlpha() * breath);
    }

    /** Returns packed ARGB for the nebula glow tint scaled by {@code globalAlpha}. */
    public int getNebulaArgb(int index, float globalAlpha) {
        return NodeGlowClock.withAlpha(nebulae[index].accentRgb(),
                getNebulaAlpha(index) * NodeGlowClock.clamp01(globalAlpha));
    }

    /** Replaces branch nebula specs at setup time (e.g., from {@code constellation_meta.json}). */
    public void configureNebulae(List<NebulaSpec> specs) {
        if (specs == null || specs.isEmpty()) {
            return;
        }
        NebulaSpec[] copy = new NebulaSpec[specs.size()];
        for (int i = 0; i < specs.size(); i++) {
            NebulaSpec s = specs.get(i);
            copy[i] = s != null ? s : defaultNebula(i);
        }
        this.nebulae = copy;
    }

    private static NebulaSpec[] createDefaultBranchNebulae() {
        return new NebulaSpec[] {
                branchNebula("engineer", -72.0f, 0xE08E45, 0x5E3514, 0),
                branchNebula("miner", -36.0f, 0xD4C36A, 0x544B1F, 1),
                branchNebula("explorer", 0.0f, 0xF07C9C, 0x5E2438, 2),
                branchNebula("artisan", 36.0f, 0x48C9B0, 0x164F45, 3),
                branchNebula("scholar", 72.0f, 0x6ECBF5, 0x1B4A63, 4),
                branchNebula("arcanist", 108.0f, 0xA77BF3, 0x3A2263, 5),
                branchNebula("ranger", 144.0f, 0xF2B138, 0x5E400E, 6),
                branchNebula("alchemist", 180.0f, 0x4CD495, 0x145238, 7),
                branchNebula("sentinel", -144.0f, 0x5DA9E9, 0x1A3D5E, 8),
                branchNebula("vanguard", -108.0f, 0xE85D5D, 0x5C1C1C, 9)
        };
    }

    private static NebulaSpec defaultNebula(int idx) {
        NebulaSpec[] defaults = createDefaultBranchNebulae();
        return defaults[Math.floorMod(idx, defaults.length)];
    }

    private static NebulaSpec branchNebula(String id, float angleDeg, int accentRgb, int nebulaRgb, int ordinal) {
        double rad = Math.toRadians(angleDeg);
        float wx = (float) (Math.cos(rad) * DEFAULT_NEBULA_ORBIT_RADIUS);
        float wy = (float) (Math.sin(rad) * DEFAULT_NEBULA_ORBIT_RADIUS);
        float phase = ordinal * (TWO_PI / 10.0f);
        return new NebulaSpec(id, wx, wy, DEFAULT_NEBULA_GLOW_RADIUS, angleDeg, accentRgb, nebulaRgb, phase, 0.14f);
    }

    private static float positiveMod(double value, int modulus) {
        double m = modulus;
        double r = value % m;
        if (r < 0.0) {
            r += m;
        }
        float f = (float) r;
        if (!Float.isFinite(f) || f >= modulus || f < 0.0f) {
            return 0.0f;
        }
        return f;
    }

    // Deterministic SplitMix64 PRNG (identical output across all JVM builds).
    private static long nextLong(long[] state) {
        long z = (state[0] += 0x9E3779B97F4A7C15L);
        z = (z ^ (z >>> 30)) * 0xBF58476D1CE4E5B9L;
        z = (z ^ (z >>> 27)) * 0x94D049BB133111EBL;
        return z ^ (z >>> 31);
    }

    private static float nextUnitFloat(long[] state) {
        return ((nextLong(state) >>> 40) & 0xFFFFFFL) / (float) (1 << 24);
    }
}
