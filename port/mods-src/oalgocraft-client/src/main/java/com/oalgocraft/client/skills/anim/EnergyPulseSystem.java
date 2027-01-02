package com.oalgocraft.client.skills.anim;

/**
 * Zero-allocation animation system for constellation energy flow and unlock effects:
 * <ul>
 *   <li>Continuous direction-aware energy pulses traveling outward along unlocked, frontier,
 *       and outer bridge-ring constellation edges.</li>
 *   <li>Fixed circular-buffer pool of bright edge surges triggered on unlocks.</li>
 *   <li>Expanding shockwave rings and radial spark burst particles tinted in the unlocked
 *       branch's hex color, strictly capped via a zero-allocation circular buffer.</li>
 * </ul>
 *
 * <p>Zero Minecraft, OpenGL, or GLFW dependencies.
 */
public final class EnergyPulseSystem {
    public static final int DEFAULT_MAX_PARTICLES = 256;
    public static final int DEFAULT_MAX_SHOCKWAVES = 16;
    public static final int DEFAULT_MAX_EDGE_SURGES = 128;
    public static final double MAX_DT = 0.05;

    private static final long DEFAULT_SEED = 0xE4E7679B15E5L;
    private static final float TWO_PI = (float) (Math.PI * 2.0);
    private static final float GOLDEN_CONJUGATE = 0.61803398875f;
    private static final float BRIDGE_ARC_BULGE = 10.0f;
    private static final int BRIDGE_STARLIGHT_RGB = 0xE8F0FF;

    /** Flow style for continuous pulses along active constellation edges. */
    public enum EdgeFlowKind {
        UNLOCKED(0.34f, 0.90f),
        FRONTIER(0.22f, 0.55f),
        BRIDGE_RING(0.28f, 0.85f);

        private final float cyclesPerSecond;
        private final float peakAlpha;

        EdgeFlowKind(float cyclesPerSecond, float peakAlpha) {
            this.cyclesPerSecond = cyclesPerSecond;
            this.peakAlpha = peakAlpha;
        }

        public float cyclesPerSecond() {
            return cyclesPerSecond;
        }

        public float peakAlpha() {
            return peakAlpha;
        }
    }

    /** Visual burst intensity scaled by node tier on skill unlock. */
    public enum BurstTier {
        NEXUS(18.0f, 112.0f, 0.85f, 48, true),
        MINOR(12.0f, 56.0f, 0.52f, 18, false),
        NOTABLE(14.0f, 72.0f, 0.60f, 26, false),
        BRIDGE(14.0f, 78.0f, 0.65f, 28, true),
        KEYSTONE(16.0f, 98.0f, 0.78f, 42, true);

        private final float startRadius;
        private final float maxRadius;
        private final float duration;
        private final int sparkCount;
        private final boolean doubleRing;

        BurstTier(float startRadius, float maxRadius, float duration, int sparkCount, boolean doubleRing) {
            this.startRadius = startRadius;
            this.maxRadius = maxRadius;
            this.duration = duration;
            this.sparkCount = sparkCount;
            this.doubleRing = doubleRing;
        }
    }

    // ---- Particle circular buffer (zero allocations after construction) ----
    private final int maxParticles;
    private final boolean[] pActive;
    private final float[] pX;
    private final float[] pY;
    private final float[] pVx;
    private final float[] pVy;
    private final float[] pAge;
    private final float[] pLifetime;
    private final float[] pSize;
    private final float[] pDrag;
    private final int[] pRgb;
    private int particleCursor;
    private int activeParticleCount;

    // ---- Shockwave circular buffer ----
    private final int maxShockwaves;
    private final boolean[] swActive;
    private final float[] swX;
    private final float[] swY;
    private final float[] swAge;
    private final float[] swDuration;
    private final float[] swStartRadius;
    private final float[] swMaxRadius;
    private final int[] swRgb;
    private int shockwaveCursor;
    private int activeShockwaveCount;

    // ---- Edge surge circular buffer ----
    private final int maxEdgeSurges;
    private final boolean[] esActive;
    private final float[] esFromX;
    private final float[] esFromY;
    private final float[] esToX;
    private final float[] esToY;
    private final float[] esAge;
    private final float[] esDuration;
    private final boolean[] esBridgeArc;
    private final int[] esRgb;
    private int edgeSurgeCursor;
    private int activeEdgeSurgeCount;

    private long rngState;
    private double time;
    private boolean reducedMotion;

    public EnergyPulseSystem() {
        this(DEFAULT_MAX_PARTICLES, DEFAULT_MAX_SHOCKWAVES, DEFAULT_MAX_EDGE_SURGES, DEFAULT_SEED);
    }

    public EnergyPulseSystem(int maxParticles) {
        this(maxParticles, DEFAULT_MAX_SHOCKWAVES, DEFAULT_MAX_EDGE_SURGES, DEFAULT_SEED);
    }

    public EnergyPulseSystem(int maxParticles, int maxShockwaves, int maxEdgeSurges, long seed) {
        this.maxParticles = Math.max(1, maxParticles);
        this.pActive = new boolean[this.maxParticles];
        this.pX = new float[this.maxParticles];
        this.pY = new float[this.maxParticles];
        this.pVx = new float[this.maxParticles];
        this.pVy = new float[this.maxParticles];
        this.pAge = new float[this.maxParticles];
        this.pLifetime = new float[this.maxParticles];
        this.pSize = new float[this.maxParticles];
        this.pDrag = new float[this.maxParticles];
        this.pRgb = new int[this.maxParticles];

        this.maxShockwaves = Math.max(1, maxShockwaves);
        this.swActive = new boolean[this.maxShockwaves];
        this.swX = new float[this.maxShockwaves];
        this.swY = new float[this.maxShockwaves];
        this.swAge = new float[this.maxShockwaves];
        this.swDuration = new float[this.maxShockwaves];
        this.swStartRadius = new float[this.maxShockwaves];
        this.swMaxRadius = new float[this.maxShockwaves];
        this.swRgb = new int[this.maxShockwaves];

        this.maxEdgeSurges = Math.max(1, maxEdgeSurges);
        this.esActive = new boolean[this.maxEdgeSurges];
        this.esFromX = new float[this.maxEdgeSurges];
        this.esFromY = new float[this.maxEdgeSurges];
        this.esToX = new float[this.maxEdgeSurges];
        this.esToY = new float[this.maxEdgeSurges];
        this.esAge = new float[this.maxEdgeSurges];
        this.esDuration = new float[this.maxEdgeSurges];
        this.esBridgeArc = new boolean[this.maxEdgeSurges];
        this.esRgb = new int[this.maxEdgeSurges];

        this.rngState = seed == 0L ? DEFAULT_SEED : seed;
    }

    /** Advances all flowing edge pulses, surges, shockwaves, and sparks by {@code dt} seconds (clamped to {@link #MAX_DT}). */
    public void update(double dt) {
        if (!Double.isFinite(dt) || dt <= 0.0) {
            return;
        }
        double clampedDt = Math.min(dt, MAX_DT);
        float fdt = (float) clampedDt;
        if (!reducedMotion) {
            time += clampedDt;
        }

        // Update particles.
        if (activeParticleCount > 0) {
            for (int i = 0; i < maxParticles; i++) {
                if (!pActive[i]) {
                    continue;
                }
                float nextAge = pAge[i] + fdt;
                if (nextAge >= pLifetime[i]) {
                    pActive[i] = false;
                    activeParticleCount--;
                    continue;
                }
                pAge[i] = nextAge;
                float dragDecay = (float) Math.exp(-pDrag[i] * clampedDt);
                pVx[i] *= dragDecay;
                pVy[i] *= dragDecay;
                pX[i] += pVx[i] * fdt;
                pY[i] += pVy[i] * fdt;
            }
        }

        // Update shockwaves.
        if (activeShockwaveCount > 0) {
            for (int i = 0; i < maxShockwaves; i++) {
                if (!swActive[i]) {
                    continue;
                }
                float nextAge = swAge[i] + fdt;
                if (nextAge >= swDuration[i]) {
                    swActive[i] = false;
                    activeShockwaveCount--;
                } else {
                    swAge[i] = nextAge;
                }
            }
        }

        // Update edge surges.
        if (activeEdgeSurgeCount > 0) {
            for (int i = 0; i < maxEdgeSurges; i++) {
                if (!esActive[i]) {
                    continue;
                }
                float nextAge = esAge[i] + fdt;
                if (nextAge >= esDuration[i]) {
                    esActive[i] = false;
                    activeEdgeSurgeCount--;
                } else {
                    esAge[i] = nextAge;
                }
            }
        }
    }

    /** Clears all active particles, shockwaves, and edge surges. */
    public void clear() {
        for (int i = 0; i < maxParticles; i++) {
            pActive[i] = false;
        }
        activeParticleCount = 0;
        particleCursor = 0;

        for (int i = 0; i < maxShockwaves; i++) {
            swActive[i] = false;
        }
        activeShockwaveCount = 0;
        shockwaveCursor = 0;

        for (int i = 0; i < maxEdgeSurges; i++) {
            esActive[i] = false;
        }
        activeEdgeSurgeCount = 0;
        edgeSurgeCursor = 0;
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

    public boolean hasActiveEffects() {
        return activeParticleCount > 0 || activeShockwaveCount > 0 || activeEdgeSurgeCount > 0;
    }

    // ---- Continuous Edge Pulse Sampling (stateless, zero allocation) ----

    /**
     * Evaluates normalized progress {@code t in [0, 1)} for an energy pulse flowing
     * outward along edge {@code edgeIndex}.
     */
    public float sampleEdgePulseT(int edgeIndex, EdgeFlowKind kind) {
        if (reducedMotion) {
            return 0.5f;
        }
        EdgeFlowKind k = kind != null ? kind : EdgeFlowKind.UNLOCKED;
        double phase = Math.floorMod(edgeIndex, 4096) * (double) GOLDEN_CONJUGATE;
        double raw = (time * k.cyclesPerSecond() + phase) % 1.0;
        if (raw < 0.0) {
            raw += 1.0;
        }
        return (float) raw;
    }

    /**
     * Evaluates a staggered second pulse half a cycle behind {@link #sampleEdgePulseT},
     * or returns {@code -1.0f} when reduced motion is enabled.
     */
    public float sampleEdgePulseSecondaryT(int edgeIndex, EdgeFlowKind kind) {
        if (reducedMotion) {
            return -1.0f;
        }
        float primary = sampleEdgePulseT(edgeIndex, kind);
        float secondary = primary + 0.5f;
        return secondary >= 1.0f ? secondary - 1.0f : secondary;
    }

    /** Returns smooth bell-shaped intensity {@code [0, 1]} peaking mid-edge so pulses fade cleanly at endpoints. */
    public float sampleEdgePulseAlpha(float t, EdgeFlowKind kind) {
        if (!Float.isFinite(t) || t < 0.0f || t > 1.0f) {
            return 0.0f;
        }
        if (reducedMotion) {
            return 0.35f;
        }
        EdgeFlowKind k = kind != null ? kind : EdgeFlowKind.UNLOCKED;
        return (float) Math.sin(Math.PI * t) * k.peakAlpha();
    }

    /** Returns true if {@code (from -> to)} flows outward away from {@code origin_nexus (0, 0)}. */
    public static boolean isOutwardDirection(float fromX, float fromY, float toX, float toY) {
        double rFromSq = (double) fromX * fromX + (double) fromY * fromY;
        double rToSq = (double) toX * toX + (double) toY * toY;
        return rFromSq <= rToSq;
    }

    /**
     * Evaluates world X along a straight constellation edge or a curved outer bridge-ring arc
     * at normalized parameter {@code t in [0, 1]}.
     */
    public static float evaluateEdgeX(float fromX, float fromY, float toX, float toY, float t, boolean bridgeArc) {
        float u = NodeGlowClock.clamp01(t);
        if (!bridgeArc) {
            return fromX + (toX - fromX) * u;
        }
        double r0 = Math.hypot(fromX, fromY);
        double r1 = Math.hypot(toX, toY);
        if (r0 < 1e-4 || r1 < 1e-4) {
            return fromX + (toX - fromX) * u;
        }
        double a0 = Math.atan2(fromY, fromX);
        double a1 = Math.atan2(toY, toX);
        double da = shortestAngleDelta(a0, a1);
        double r = r0 + (r1 - r0) * u + BRIDGE_ARC_BULGE * 4.0 * u * (1.0 - u);
        return (float) (Math.cos(a0 + da * u) * r);
    }

    /**
     * Evaluates world Y along a straight constellation edge or a curved outer bridge-ring arc
     * at normalized parameter {@code t in [0, 1]}.
     */
    public static float evaluateEdgeY(float fromX, float fromY, float toX, float toY, float t, boolean bridgeArc) {
        float u = NodeGlowClock.clamp01(t);
        if (!bridgeArc) {
            return fromY + (toY - fromY) * u;
        }
        double r0 = Math.hypot(fromX, fromY);
        double r1 = Math.hypot(toX, toY);
        if (r0 < 1e-4 || r1 < 1e-4) {
            return fromY + (toY - fromY) * u;
        }
        double a0 = Math.atan2(fromY, fromX);
        double a1 = Math.atan2(toY, toX);
        double da = shortestAngleDelta(a0, a1);
        double r = r0 + (r1 - r0) * u + BRIDGE_ARC_BULGE * 4.0 * u * (1.0 - u);
        return (float) (Math.sin(a0 + da * u) * r);
    }

    // ---- Unlock Burst, Shockwaves, Sparks & Edge Surges ----

    /** Fires a MINOR-tier shockwave + radial spark burst at {@code (worldX, worldY)} in {@code branchRgb}. */
    public void triggerUnlockBurst(float worldX, float worldY, int branchRgb) {
        triggerUnlockBurst(worldX, worldY, branchRgb, BurstTier.MINOR);
    }

    /** Fires an expanding shockwave ring (or twin rings for high tiers) and radial sparks in {@code branchRgb}. */
    public void triggerUnlockBurst(float worldX, float worldY, int branchRgb, BurstTier tier) {
        if (!Float.isFinite(worldX) || !Float.isFinite(worldY)) {
            return;
        }
        BurstTier t = tier != null ? tier : BurstTier.MINOR;
        int cleanRgb = branchRgb & 0x00FFFFFF;

        if (reducedMotion) {
            spawnShockwave(worldX, worldY, cleanRgb, t.startRadius, t.maxRadius * 0.6f, 0.32f);
            for (int i = 0; i < 4; i++) {
                float angle = (TWO_PI * i) / 4.0f;
                float speed = 34.0f;
                spawnSpark(worldX, worldY, (float) Math.cos(angle) * speed, (float) Math.sin(angle) * speed,
                        0.32f, 2.0f, 3.2f, cleanRgb);
            }
            return;
        }

        spawnShockwave(worldX, worldY, cleanRgb, t.startRadius, t.maxRadius, t.duration);
        if (t.doubleRing) {
            int secondaryRgb = t == BurstTier.BRIDGE ? BRIDGE_STARLIGHT_RGB : brightenRgb(cleanRgb, 0.45f);
            spawnShockwave(worldX, worldY, secondaryRgb, t.startRadius * 0.65f, t.maxRadius * 0.68f, t.duration * 0.72f);
        }

        int count = t.sparkCount;
        for (int i = 0; i < count; i++) {
            float baseAngle = (TWO_PI * i) / count;
            float jitter = (nextUnitFloat() - 0.5f) * (TWO_PI / count) * 0.75f;
            float angle = baseAngle + jitter;
            float speed = (48.0f + nextUnitFloat() * 110.0f) * (t.doubleRing ? 1.25f : 1.0f);
            float vx = (float) Math.cos(angle) * speed;
            float vy = (float) Math.sin(angle) * speed;
            float life = 0.38f + nextUnitFloat() * 0.42f;
            float size = nextUnitFloat() < 0.35f ? 3.0f : 2.0f;
            float drag = 2.6f + nextUnitFloat() * 1.8f;
            int sparkRgb = nextUnitFloat() < 0.25f ? brightenRgb(cleanRgb, 0.55f) : cleanRgb;
            spawnSpark(worldX, worldY, vx, vy, life, size, drag, sparkRgb);
        }
    }

    /** Spawns a single expanding shockwave ring into the fixed circular buffer. */
    public void spawnShockwave(float worldX, float worldY, int rgb,
                               float startRadius, float maxRadius, float durationSec) {
        if (!Float.isFinite(worldX) || !Float.isFinite(worldY)
                || !Float.isFinite(durationSec) || durationSec <= 0.0f) {
            return;
        }
        int slot = shockwaveCursor;
        shockwaveCursor = (slot + 1) % maxShockwaves;
        if (!swActive[slot]) {
            swActive[slot] = true;
            activeShockwaveCount++;
        }
        float safeStart = Float.isFinite(startRadius) ? Math.max(0.0f, startRadius) : 0.0f;
        float safeMax = Float.isFinite(maxRadius) ? Math.max(safeStart, maxRadius) : safeStart + 40.0f;
        swX[slot] = worldX;
        swY[slot] = worldY;
        swAge[slot] = 0.0f;
        swDuration[slot] = durationSec;
        swStartRadius[slot] = safeStart;
        swMaxRadius[slot] = safeMax;
        swRgb[slot] = rgb & 0x00FFFFFF;
    }

    /** Spawns a single spark particle into the capped zero-allocation circular buffer. */
    public void spawnSpark(float worldX, float worldY, float vx, float vy,
                           float lifetimeSec, float sizePx, float drag, int rgb) {
        if (!Float.isFinite(worldX) || !Float.isFinite(worldY)
                || !Float.isFinite(vx) || !Float.isFinite(vy)
                || !Float.isFinite(lifetimeSec) || lifetimeSec <= 0.0f) {
            return;
        }
        int slot = particleCursor;
        particleCursor = (slot + 1) % maxParticles;
        if (!pActive[slot]) {
            pActive[slot] = true;
            activeParticleCount++;
        }
        pX[slot] = worldX;
        pY[slot] = worldY;
        pVx[slot] = vx;
        pVy[slot] = vy;
        pAge[slot] = 0.0f;
        pLifetime[slot] = lifetimeSec;
        pSize[slot] = Float.isFinite(sizePx) && sizePx > 0.0f ? sizePx : 2.0f;
        pDrag[slot] = Float.isFinite(drag) && drag >= 0.0f ? drag : 2.5f;
        pRgb[slot] = rgb & 0x00FFFFFF;
    }

    /** Launches a fast bright energy bolt along an edge into the capped circular buffer. */
    public void spawnEdgeSurge(float fromX, float fromY, float toX, float toY, int rgb, boolean bridgeArc) {
        spawnEdgeSurge(fromX, fromY, toX, toY, rgb, bridgeArc, 0.45f);
    }

    /** Launches an energy bolt along an edge with a custom travel duration. */
    public void spawnEdgeSurge(float fromX, float fromY, float toX, float toY,
                               int rgb, boolean bridgeArc, float durationSec) {
        if (!Float.isFinite(fromX) || !Float.isFinite(fromY)
                || !Float.isFinite(toX) || !Float.isFinite(toY)
                || !Float.isFinite(durationSec) || durationSec <= 0.0f) {
            return;
        }
        int slot = edgeSurgeCursor;
        edgeSurgeCursor = (slot + 1) % maxEdgeSurges;
        if (!esActive[slot]) {
            esActive[slot] = true;
            activeEdgeSurgeCount++;
        }
        esFromX[slot] = fromX;
        esFromY[slot] = fromY;
        esToX[slot] = toX;
        esToY[slot] = toY;
        esAge[slot] = 0.0f;
        esDuration[slot] = reducedMotion ? Math.min(durationSec, 0.25f) : durationSec;
        esBridgeArc[slot] = bridgeArc;
        esRgb[slot] = rgb & 0x00FFFFFF;
    }

    // ---- Particle Read Accessors (zero allocation) ----

    public int getParticleCapacity() {
        return maxParticles;
    }

    public int getActiveParticleCount() {
        return activeParticleCount;
    }

    public boolean isParticleActive(int slot) {
        return pActive[slot];
    }

    public float getParticleX(int slot) {
        return pX[slot];
    }

    public float getParticleY(int slot) {
        return pY[slot];
    }

    public float getParticleSize(int slot) {
        return pSize[slot];
    }

    public float getParticleProgress(int slot) {
        if (!pActive[slot] || pLifetime[slot] <= 0.0f) {
            return 1.0f;
        }
        return NodeGlowClock.clamp01(pAge[slot] / pLifetime[slot]);
    }

    public float getParticleAlpha(int slot) {
        if (!pActive[slot]) {
            return 0.0f;
        }
        float u = getParticleProgress(slot);
        float fadeIn = u < 0.10f ? (u / 0.10f) : 1.0f;
        float fadeOut = (1.0f - u) * (1.0f - u);
        return NodeGlowClock.clamp01(fadeIn * fadeOut);
    }

    public int getParticleRgb(int slot) {
        return pRgb[slot];
    }

    public int getParticleArgb(int slot, float globalAlpha) {
        return NodeGlowClock.withAlpha(pRgb[slot], getParticleAlpha(slot) * NodeGlowClock.clamp01(globalAlpha));
    }

    // ---- Shockwave Read Accessors (zero allocation) ----

    public int getShockwaveCapacity() {
        return maxShockwaves;
    }

    public int getActiveShockwaveCount() {
        return activeShockwaveCount;
    }

    public boolean isShockwaveActive(int slot) {
        return swActive[slot];
    }

    public float getShockwaveX(int slot) {
        return swX[slot];
    }

    public float getShockwaveY(int slot) {
        return swY[slot];
    }

    public float getShockwaveProgress(int slot) {
        if (!swActive[slot] || swDuration[slot] <= 0.0f) {
            return 1.0f;
        }
        return NodeGlowClock.clamp01(swAge[slot] / swDuration[slot]);
    }

    public float getShockwaveRadius(int slot) {
        float eased = NodeGlowClock.easeOutCubic(getShockwaveProgress(slot));
        return NodeGlowClock.lerp(swStartRadius[slot], swMaxRadius[slot], eased);
    }

    public float getShockwaveAlpha(int slot) {
        if (!swActive[slot]) {
            return 0.0f;
        }
        float inv = 1.0f - getShockwaveProgress(slot);
        return NodeGlowClock.clamp01(inv * inv);
    }

    public int getShockwaveRgb(int slot) {
        return swRgb[slot];
    }

    public int getShockwaveArgb(int slot, float globalAlpha) {
        return NodeGlowClock.withAlpha(swRgb[slot], getShockwaveAlpha(slot) * NodeGlowClock.clamp01(globalAlpha));
    }

    // ---- Edge Surge Read Accessors (zero allocation) ----

    public int getEdgeSurgeCapacity() {
        return maxEdgeSurges;
    }

    public int getActiveEdgeSurgeCount() {
        return activeEdgeSurgeCount;
    }

    public boolean isEdgeSurgeActive(int slot) {
        return esActive[slot];
    }

    public float getEdgeSurgeProgress(int slot) {
        if (!esActive[slot] || esDuration[slot] <= 0.0f) {
            return 1.0f;
        }
        return NodeGlowClock.clamp01(esAge[slot] / esDuration[slot]);
    }

    public float getEdgeSurgeX(int slot) {
        float eased = NodeGlowClock.easeOutCubic(getEdgeSurgeProgress(slot));
        return evaluateEdgeX(esFromX[slot], esFromY[slot], esToX[slot], esToY[slot], eased, esBridgeArc[slot]);
    }

    public float getEdgeSurgeY(int slot) {
        float eased = NodeGlowClock.easeOutCubic(getEdgeSurgeProgress(slot));
        return evaluateEdgeY(esFromX[slot], esFromY[slot], esToX[slot], esToY[slot], eased, esBridgeArc[slot]);
    }

    public float getEdgeSurgeAlpha(int slot) {
        if (!esActive[slot]) {
            return 0.0f;
        }
        float u = getEdgeSurgeProgress(slot);
        return NodeGlowClock.clamp01((float) Math.sin(Math.PI * u));
    }

    public int getEdgeSurgeRgb(int slot) {
        return esRgb[slot];
    }

    public int getEdgeSurgeArgb(int slot, float globalAlpha) {
        return NodeGlowClock.withAlpha(esRgb[slot], getEdgeSurgeAlpha(slot) * NodeGlowClock.clamp01(globalAlpha));
    }

    // ---- Helpers ----

    private static double shortestAngleDelta(double fromRad, double toRad) {
        double delta = (toRad - fromRad) % (Math.PI * 2.0);
        if (delta > Math.PI) {
            delta -= Math.PI * 2.0;
        } else if (delta < -Math.PI) {
            delta += Math.PI * 2.0;
        }
        return delta;
    }

    private static int brightenRgb(int rgb, float blendToWhite) {
        float t = NodeGlowClock.clamp01(blendToWhite);
        int r = (rgb >>> 16) & 0xFF;
        int g = (rgb >>> 8) & 0xFF;
        int b = rgb & 0xFF;
        int nr = Math.min(255, Math.round(r + (255 - r) * t));
        int ng = Math.min(255, Math.round(g + (255 - g) * t));
        int nb = Math.min(255, Math.round(b + (255 - b) * t));
        return (nr << 16) | (ng << 8) | nb;
    }

    private float nextUnitFloat() {
        long z = (rngState += 0x9E3779B97F4A7C15L);
        z = (z ^ (z >>> 30)) * 0xBF58476D1CE4E5B9L;
        z = (z ^ (z >>> 27)) * 0x94D049BB133111EBL;
        z ^= (z >>> 31);
        return ((z >>> 40) & 0xFFFFFFL) / (float) (1 << 24);
    }
}
