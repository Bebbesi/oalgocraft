package com.oalgocraft.mind.companion.ai;

import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;

/**
 * Real-time eye/neck/head gaze tracker and interactive hug/caress partner alignment damper for
 * {@link OalgoCompanionEntity}.
 *
 * <p>Computes frame-rate-independent, smoothly damped relative gaze angles
 * {@code (relYawDeg, relPitchDeg)} in Minecraft degrees ({@code +relYawDeg} = entity's right,
 * {@code +relPitchDeg} = down), strictly clamped to {@code [-75, +75]} yaw and {@code [-45, +45]}
 * pitch, using the deterministic 5-tier priority hierarchy:
 * <ol>
 *   <li>Active hug/caress partner's eye position (soft eye contact)</li>
 *   <li>Active combat hostile target</li>
 *   <li>Active block being mined, placed, or interacted with</li>
 *   <li>Speaking owner or nearby player looking at the companion</li>
 *   <li>Gentle organic idle glance cycle (slow subtle shifts — never a dead straight stare)</li>
 * </ol>
 *
 * <p>Also provides critically damped arrival and smooth shortest-arc facing for {@code 0.72m} hug
 * and {@code 0.95m} caress partner alignment so companions never snap or overshoot their partner.
 *
 * <p>Strictly server-safe: contains ZERO {@code net.minecraft.client.*} or {@code dev.fbxskins.*}
 * imports. Core math and state transitions are pure Java for headless JUnit 5 verification.
 */
public final class CompanionGazeTracker {

    // Gaze angle bounds (degrees, Minecraft convention: +yaw right, +pitch down)
    public static final float MIN_YAW_DEG = -75.0F;
    public static final float MAX_YAW_DEG = 75.0F;
    public static final float MIN_PITCH_DEG = -45.0F;
    public static final float MAX_PITCH_DEG = 45.0F;

    // Peripheral attenuation ranges preventing ±180° flip snapping when targets pass behind
    public static final float PERIPHERAL_FADE_START_DEG = 75.0F;
    public static final float PERIPHERAL_FADE_END_DEG = 115.0F;
    public static final float WIDE_LOCK_FADE_START_DEG = 105.0F;
    public static final float WIDE_LOCK_FADE_END_DEG = 150.0F;

    // Target acquisition ranges (blocks)
    public static final double PARTNER_LOOK_RANGE = 18.0;
    public static final double COMBAT_LOOK_RANGE = 32.0;
    public static final double BLOCK_LOOK_RANGE = 10.0;
    public static final double PLAYER_LOOK_RANGE = 12.0;
    public static final double OWNER_PASSIVE_LOOK_RANGE = 8.0;

    /** Minimum dot product (~38.7° half-cone) for detecting a nearby player looking at the companion. */
    public static final double PLAYER_LOOKING_AT_DOT_THRESHOLD = 0.78;

    // Organic idle glance cycle bounds & cadence
    public static final float IDLE_GLANCE_MAX_YAW_DEG = 18.0F;
    public static final float IDLE_GLANCE_MAX_PITCH_DEG = 8.0F;
    private static final double IDLE_DWELL_SEC = 4.6;
    private static final double IDLE_TRANSITION_FRACTION = 0.24;

    // Priority-specific exponential smoothing rates (1/s) and slew caps (deg/s)
    public static final float DEFAULT_DT_SEC = 0.05F;
    private static final float RATE_PARTNER = 9.5F;
    private static final float RATE_COMBAT = 18.0F;
    private static final float RATE_BLOCK = 13.0F;
    private static final float RATE_PLAYER = 8.5F;
    private static final float RATE_IDLE = 3.2F;
    private static final float RATE_RELEASE = 6.5F;

    private static final float SLEW_PARTNER_DEG_PER_SEC = 135.0F;
    private static final float SLEW_COMBAT_DEG_PER_SEC = 260.0F;
    private static final float SLEW_BLOCK_DEG_PER_SEC = 180.0F;
    private static final float SLEW_PLAYER_DEG_PER_SEC = 120.0F;
    private static final float SLEW_IDLE_DEG_PER_SEC = 45.0F;
    private static final float SLEW_RELEASE_DEG_PER_SEC = 90.0F;

    // Hug / caress partner alignment spacing & critically damped arrival constants
    public static final double HUG_DISTANCE_BLOCKS = 0.72;
    public static final double CARESS_DISTANCE_BLOCKS = 0.95;
    public static final double PARTNER_ARRIVAL_DEADBAND = 0.08;
    public static final double PARTNER_DISTANCE_TOLERANCE = 0.10;
    public static final double PARTNER_MIN_SEPARATION_BUFFER = 0.12;
    public static final double PARTNER_DAMPED_APPROACH_RADIUS = 2.40;
    public static final double PARTNER_APPROACH_GAIN = 0.42;
    public static final double PARTNER_MAX_STEP_PER_TICK = 0.16;
    public static final double PARTNER_MAX_BACKOFF_PER_TICK = 0.06;
    public static final float PARTNER_YAW_DAMP_RATE = 8.5F;
    public static final float PARTNER_PITCH_DAMP_RATE = 7.5F;
    public static final float MAX_PARTNER_TURN_DEG_PER_TICK = 12.0F;
    public static final float MAX_PARTNER_PITCH_DEG_PER_TICK = 8.0F;

    /**
     * Explicit gaze target priority tiers, ordered from highest priority (1) to lowest (5).
     */
    public enum GazePriority {
        NONE(0),
        HUG_CARESS_PARTNER(1),
        COMBAT_HOSTILE(2),
        ACTIVE_BLOCK(3),
        SPEAKING_OWNER_OR_PLAYER(4),
        IDLE_GLANCE(5);

        private final int id;

        GazePriority(int id) {
            this.id = id;
        }

        /** Stable integer ID used for compact {@code SynchedEntityData} serialization. */
        public int id() {
            return id;
        }

        /** Returns {@code true} for targets only the server authoritatively tracks in vanilla networking. */
        public boolean isServerAuthoritative() {
            return this == COMBAT_HOSTILE || this == ACTIVE_BLOCK;
        }

        /** Resolves an encoded priority ID safely back to {@link GazePriority}, defaulting to {@link #NONE}. */
        public static GazePriority fromId(int id) {
            return switch (id) {
                case 1 -> HUG_CARESS_PARTNER;
                case 2 -> COMBAT_HOSTILE;
                case 3 -> ACTIVE_BLOCK;
                case 4 -> SPEAKING_OWNER_OR_PLAYER;
                case 5 -> IDLE_GLANCE;
                default -> NONE;
            };
        }
    }

    /**
     * Clamped relative gaze output in Minecraft degrees ({@code relYawDeg} in {@code [-75, +75]},
     * {@code relPitchDeg} in {@code [-45, +45]}).
     */
    public record GazeResult(
            float relYawDeg,
            float relPitchDeg,
            GazePriority priority,
            boolean active
    ) {
        public static final GazeResult NEUTRAL = new GazeResult(0.0F, 0.0F, GazePriority.NONE, false);

        public GazeResult {
            relYawDeg = clampYawDeg(relYawDeg);
            relPitchDeg = clampPitchDeg(relPitchDeg);
            priority = priority != null ? priority : GazePriority.NONE;
        }
    }

    /**
     * Pure-Java snapshot of all 5 priority gaze candidates at an instant in time.
     */
    public record GazeInput(
            Vec3 companionEyePos,
            float bodyYawDeg,
            double ageTicks,
            long seedHash,
            boolean gazeSuppressed,
            Vec3 partnerEyePos,
            Vec3 combatTargetEyePos,
            Vec3 activeBlockPos,
            Vec3 speakingOwnerOrPlayerEyePos,
            boolean playerSpeakingOrLooking
    ) {
        public static Builder builder(Vec3 companionEyePos, float bodyYawDeg) {
            return new Builder(companionEyePos, bodyYawDeg);
        }

        public static final class Builder {
            private final Vec3 companionEyePos;
            private final float bodyYawDeg;
            private double ageTicks = 0.0;
            private long seedHash = 0L;
            private boolean gazeSuppressed = false;
            private Vec3 partnerEyePos;
            private Vec3 combatTargetEyePos;
            private Vec3 activeBlockPos;
            private Vec3 speakingOwnerOrPlayerEyePos;
            private boolean playerSpeakingOrLooking = false;

            private Builder(Vec3 companionEyePos, float bodyYawDeg) {
                this.companionEyePos = companionEyePos;
                this.bodyYawDeg = bodyYawDeg;
            }

            public Builder tickCount(long tickCount) {
                this.ageTicks = Math.max(0L, tickCount);
                return this;
            }

            public Builder ageTicks(double ageTicks) {
                this.ageTicks = Double.isFinite(ageTicks) ? Math.max(0.0, ageTicks) : 0.0;
                return this;
            }

            public Builder seedHash(long seedHash) {
                this.seedHash = seedHash;
                return this;
            }

            public Builder gazeSuppressed(boolean suppressed) {
                this.gazeSuppressed = suppressed;
                return this;
            }

            public Builder partnerEyePos(Vec3 pos) {
                this.partnerEyePos = pos;
                return this;
            }

            public Builder combatTargetEyePos(Vec3 pos) {
                this.combatTargetEyePos = pos;
                return this;
            }

            public Builder activeBlockPos(Vec3 pos) {
                this.activeBlockPos = pos;
                return this;
            }

            public Builder activeBlock(BlockPos pos) {
                this.activeBlockPos = pos != null ? Vec3.atCenterOf(pos) : null;
                return this;
            }

            public Builder speakingOwnerOrPlayerEyePos(Vec3 pos) {
                this.speakingOwnerOrPlayerEyePos = pos;
                return this;
            }

            public Builder playerSpeakingOrLooking(boolean speakingOrLooking) {
                this.playerSpeakingOrLooking = speakingOrLooking;
                return this;
            }

            public GazeInput build() {
                return new GazeInput(
                        companionEyePos,
                        bodyYawDeg,
                        ageTicks,
                        seedHash,
                        gazeSuppressed,
                        partnerEyePos,
                        combatTargetEyePos,
                        activeBlockPos,
                        speakingOwnerOrPlayerEyePos,
                        playerSpeakingOrLooking
                );
            }
        }
    }

    /**
     * Critically damped single-tick partner alignment step for {@code 0.72m} hug and {@code 0.95m}
     * caress interactions, preventing arrival overshoot, collision jitter, and yaw snapping.
     */
    public record PartnerAlignmentStep(
            double standX,
            double standY,
            double standZ,
            double nextVelX,
            double nextVelZ,
            double moveSpeedScale,
            float nextBodyYawDeg,
            float nextHeadPitchDeg,
            double distanceToPartner,
            double distanceToStand,
            boolean arrived,
            boolean tooClose
    ) {
    }

    // Per-instance smooth filter state (owned directly by each companion entity, zero static leaks)
    private float smoothedYawDeg = 0.0F;
    private float smoothedPitchDeg = 0.0F;
    private GazePriority currentPriority = GazePriority.NONE;
    private boolean active = false;
    private double lastAgeTicks = Double.NaN;

    public CompanionGazeTracker() {
    }

    /** Creates a builder for {@link GazeInput}. */
    public static GazeInput.Builder input(Vec3 companionEyePos, float bodyYawDeg) {
        return GazeInput.builder(companionEyePos, bodyYawDeg);
    }

    // -------------------------------------------------------------------------
    // Stateful Smoother API
    // -------------------------------------------------------------------------

    /**
     * Evaluates priority gaze candidates from {@code input} and smoothly integrates them over
     * {@code dtSec} seconds using priority-tuned exponential damping and slew limiting.
     */
    public GazeResult update(GazeInput input, float dtSec) {
        GazeResult raw = evaluateRaw(input);
        return smoothToward(raw, dtSec);
    }

    /**
     * Frame-rate-independent update keyed by monotonic {@code ageTicks} ({@code tickCount + partialTick}).
     * Safe to invoke from both 20 TPS entity ticks and 60–500 FPS render passes without tug-of-war:
     * non-advancing timestamps return the already-current smoothed state cleanly.
     */
    public GazeResult updateAtAge(GazeInput input, double ageTicks) {
        double safeAge = Double.isFinite(ageTicks) ? Math.max(0.0, ageTicks) : 0.0;
        if (Double.isFinite(this.lastAgeTicks)) {
            double deltaTicks = safeAge - this.lastAgeTicks;
            if (deltaTicks < -2.0) {
                // World clock rewind / respawn: resync cleanly without jump.
                this.lastAgeTicks = safeAge;
                return update(input, DEFAULT_DT_SEC);
            }
            if (deltaTicks <= 1e-4) {
                // Render pass already advanced past current integer tick; preserve C1 continuity.
                return currentResult();
            }
            float dtSec = (float) Math.min(0.25, deltaTicks / 20.0);
            this.lastAgeTicks = safeAge;
            return update(input, dtSec);
        }
        this.lastAgeTicks = safeAge;
        return update(input, DEFAULT_DT_SEC);
    }

    /**
     * Smoothly steps internal gaze state toward a pre-resolved {@link GazeResult} target over
     * {@code dtSec} seconds, strictly clamping output angles to {@code [-75, +75]} / {@code [-45, +45]}.
     */
    public GazeResult smoothToward(GazeResult target, float dtSec) {
        GazeResult safeTarget = target != null ? target : GazeResult.NEUTRAL;
        float dt = (Float.isFinite(dtSec) && dtSec > 0.0F)
                ? Math.max(0.001F, Math.min(0.25F, dtSec))
                : DEFAULT_DT_SEC;

        if (!safeTarget.active()) {
            if (!this.active && Math.abs(this.smoothedYawDeg) < 0.01F && Math.abs(this.smoothedPitchDeg) < 0.01F) {
                this.smoothedYawDeg = 0.0F;
                this.smoothedPitchDeg = 0.0F;
                this.currentPriority = GazePriority.NONE;
                return GazeResult.NEUTRAL;
            }
            float alpha = 1.0F - (float) Math.exp(-RATE_RELEASE * dt);
            float maxStep = SLEW_RELEASE_DEG_PER_SEC * dt;
            this.smoothedYawDeg = stepDamped(this.smoothedYawDeg, 0.0F, alpha, maxStep);
            this.smoothedPitchDeg = stepDamped(this.smoothedPitchDeg, 0.0F, alpha, maxStep);
            if (Math.abs(this.smoothedYawDeg) < 0.20F && Math.abs(this.smoothedPitchDeg) < 0.20F) {
                this.smoothedYawDeg = 0.0F;
                this.smoothedPitchDeg = 0.0F;
                this.currentPriority = GazePriority.NONE;
                this.active = false;
                return GazeResult.NEUTRAL;
            }
            this.currentPriority = GazePriority.NONE;
            this.active = true;
            return new GazeResult(this.smoothedYawDeg, this.smoothedPitchDeg, GazePriority.NONE, true);
        }

        float rate = smoothingRateFor(safeTarget.priority());
        float maxStep = slewLimitFor(safeTarget.priority()) * dt;
        float alpha = 1.0F - (float) Math.exp(-rate * dt);

        this.smoothedYawDeg = clampYawDeg(stepDamped(this.smoothedYawDeg, safeTarget.relYawDeg(), alpha, maxStep));
        this.smoothedPitchDeg = clampPitchDeg(stepDamped(this.smoothedPitchDeg, safeTarget.relPitchDeg(), alpha, maxStep));
        this.currentPriority = safeTarget.priority();
        this.active = true;
        return new GazeResult(this.smoothedYawDeg, this.smoothedPitchDeg, this.currentPriority, true);
    }

    /**
     * Smoothly steps toward a pre-resolved {@link GazeResult} keyed by monotonic {@code ageTicks}.
     */
    public GazeResult smoothTowardAtAge(GazeResult target, double ageTicks) {
        double safeAge = Double.isFinite(ageTicks) ? Math.max(0.0, ageTicks) : 0.0;
        if (Double.isFinite(this.lastAgeTicks)) {
            double deltaTicks = safeAge - this.lastAgeTicks;
            if (deltaTicks < -2.0) {
                this.lastAgeTicks = safeAge;
                return smoothToward(target, DEFAULT_DT_SEC);
            }
            if (deltaTicks <= 1e-4) {
                return currentResult();
            }
            float dtSec = (float) Math.min(0.25, deltaTicks / 20.0);
            this.lastAgeTicks = safeAge;
            return smoothToward(target, dtSec);
        }
        this.lastAgeTicks = safeAge;
        return smoothToward(target, DEFAULT_DT_SEC);
    }

    public GazeResult currentResult() {
        return active
                ? new GazeResult(smoothedYawDeg, smoothedPitchDeg, currentPriority, true)
                : GazeResult.NEUTRAL;
    }

    public float currentYawDeg() {
        return smoothedYawDeg;
    }

    public float currentPitchDeg() {
        return smoothedPitchDeg;
    }

    public GazePriority currentPriority() {
        return currentPriority;
    }

    public boolean isActive() {
        return active;
    }

    public void reset() {
        this.smoothedYawDeg = 0.0F;
        this.smoothedPitchDeg = 0.0F;
        this.currentPriority = GazePriority.NONE;
        this.active = false;
        this.lastAgeTicks = Double.NaN;
    }

    // -------------------------------------------------------------------------
    // Pure-Java Priority Evaluation & Gaze Math
    // -------------------------------------------------------------------------

    /**
     * Evaluates the instantaneous (unsmoothed) target gaze according to the 5-tier priority order:
     * <ol>
     *   <li>{@link GazePriority#HUG_CARESS_PARTNER}</li>
     *   <li>{@link GazePriority#COMBAT_HOSTILE}</li>
     *   <li>{@link GazePriority#ACTIVE_BLOCK}</li>
     *   <li>{@link GazePriority#SPEAKING_OWNER_OR_PLAYER}</li>
     *   <li>{@link GazePriority#IDLE_GLANCE}</li>
     * </ol>
     */
    public static GazeResult evaluateRaw(GazeInput input) {
        if (input == null || !isFiniteVec(input.companionEyePos()) || !Float.isFinite(input.bodyYawDeg())) {
            return GazeResult.NEUTRAL;
        }
        if (input.gazeSuppressed()) {
            return GazeResult.NEUTRAL;
        }

        Vec3 eye = input.companionEyePos();
        float bodyYaw = input.bodyYawDeg();
        double safeAge = Double.isFinite(input.ageTicks()) ? Math.max(0.0, input.ageTicks()) : 0.0;

        // Priority 1: Active hug/caress partner's eye position (soft eye contact)
        if (isFiniteVec(input.partnerEyePos())) {
            float[] rel = computeRelativeAngles(eye, bodyYaw, input.partnerEyePos(), PARTNER_LOOK_RANGE, true);
            if (rel != null) {
                // Subtle warm eye-contact micro-sway so close affection feels tender rather than rigid
                double tSec = safeAge * 0.05;
                float microYaw = (float) (Math.sin(tSec * 0.85 + seedPhase(input.seedHash(), 11L)) * 1.1);
                float microPitch = (float) (Math.sin(tSec * 0.62 + seedPhase(input.seedHash(), 23L)) * 0.7);
                return new GazeResult(
                        clampYawDeg(rel[0] + microYaw),
                        clampPitchDeg(rel[1] + microPitch),
                        GazePriority.HUG_CARESS_PARTNER,
                        true
                );
            }
        }

        // Priority 2: Active combat hostile target
        if (isFiniteVec(input.combatTargetEyePos())) {
            float[] rel = computeRelativeAngles(eye, bodyYaw, input.combatTargetEyePos(), COMBAT_LOOK_RANGE, true);
            if (rel != null) {
                return new GazeResult(rel[0], rel[1], GazePriority.COMBAT_HOSTILE, true);
            }
        }

        // Priority 3: Active block being mined, placed, or interacted with
        if (isFiniteVec(input.activeBlockPos())) {
            float[] rel = computeRelativeAngles(eye, bodyYaw, input.activeBlockPos(), BLOCK_LOOK_RANGE, true);
            if (rel != null) {
                return new GazeResult(rel[0], rel[1], GazePriority.ACTIVE_BLOCK, true);
            }
        }

        // Priority 4: Speaking owner / nearby player looking at companion
        if (isFiniteVec(input.speakingOwnerOrPlayerEyePos())) {
            float[] rel = computeRelativeAngles(eye, bodyYaw, input.speakingOwnerOrPlayerEyePos(),
                    PLAYER_LOOK_RANGE, false);
            if (rel != null) {
                return new GazeResult(rel[0], rel[1], GazePriority.SPEAKING_OWNER_OR_PLAYER, true);
            }
        }

        // Priority 5: Gentle organic idle glance cycle (prevents dead straight-ahead stare)
        return computeIdleGlance(safeAge, input.seedHash());
    }

    /**
     * Computes relative Minecraft gaze angles {@code [relYawDeg, relPitchDeg]} from {@code fromEye}
     * to {@code targetPoint} relative to {@code bodyYawDeg}, clamped to {@code [-75, +75]} /
     * {@code [-45, +45]} with smooth peripheral attenuation behind the companion's shoulders.
     *
     * @return {@code float[2]} {@code {relYawDeg, relPitchDeg}} or {@code null} when out of range
     *         or outside the forward/peripheral cone
     */
    public static float[] computeRelativeAngles(
            Vec3 fromEye,
            float bodyYawDeg,
            Vec3 targetPoint,
            double maxRangeBlocks,
            boolean wideLock
    ) {
        if (!isFiniteVec(fromEye) || !isFiniteVec(targetPoint) || !Float.isFinite(bodyYawDeg)
                || !Double.isFinite(maxRangeBlocks) || maxRangeBlocks <= 0.0) {
            return null;
        }
        double dx = targetPoint.x - fromEye.x;
        double dy = targetPoint.y - fromEye.y;
        double dz = targetPoint.z - fromEye.z;
        double distSq = dx * dx + dy * dy + dz * dz;
        if (distSq < 1e-4 || distSq > maxRangeBlocks * maxRangeBlocks) {
            return null;
        }
        double horiz = Math.hypot(dx, dz);
        float worldYaw = horiz > 1e-5 ? (float) Math.toDegrees(Math.atan2(-dx, dz)) : bodyYawDeg;
        float rawRelYaw = wrapDegrees(worldYaw - bodyYawDeg);
        float rawPitch = (float) -Math.toDegrees(Math.atan2(dy, Math.max(1e-4, horiz)));
        float absYaw = Math.abs(rawRelYaw);

        float fadeStart = wideLock ? WIDE_LOCK_FADE_START_DEG : PERIPHERAL_FADE_START_DEG;
        float fadeEnd = wideLock ? WIDE_LOCK_FADE_END_DEG : PERIPHERAL_FADE_END_DEG;
        if (absYaw > fadeEnd) {
            return null;
        }

        float clampedPitch = clampPitchDeg(rawPitch);
        if (absYaw <= fadeStart) {
            return new float[]{clampYawDeg(rawRelYaw), clampedPitch};
        }

        // Smoothstep peripheral falloff back toward forward neutral -> zero ±180° flip snapping
        float u = (absYaw - fadeStart) / (fadeEnd - fadeStart);
        float smooth = u * u * (3.0F - 2.0F * u);
        float fade = Math.max(0.0F, Math.min(1.0F, 1.0F - smooth));
        float fadedYaw = Math.copySign(MAX_YAW_DEG * fade, rawRelYaw);
        float fadedPitch = clampedPitch * fade;
        return new float[]{clampYawDeg(fadedYaw), clampPitchDeg(fadedPitch)};
    }

    /**
     * Pure-Java organic idle glance generator (discrete tick overload).
     */
    public static GazeResult computeIdleGlance(long tickCount, long seedHash) {
        return computeIdleGlance((double) Math.max(0L, tickCount), seedHash);
    }

    /**
     * Computes a deterministic, C1-smooth organic idle glance cycle so an idle companion gently
     * shifts her eyes and head around her surroundings instead of maintaining a dead straight stare.
     */
    public static GazeResult computeIdleGlance(double ageTicks, long seedHash) {
        double safeTicks = Double.isFinite(ageTicks) ? Math.max(0.0, ageTicks) : 0.0;
        double tSec = safeTicks * 0.05;
        double phaseSec = seedPhase(seedHash, 7L) * 2.5;
        double shifted = tSec + phaseSec;

        long window = (long) Math.floor(shifted / IDLE_DWELL_SEC);
        double frac = (shifted / IDLE_DWELL_SEC) - window;

        float prevYaw = idleWindowYaw(seedHash, window - 1L);
        float prevPitch = idleWindowPitch(seedHash, window - 1L);
        float nextYaw = idleWindowYaw(seedHash, window);
        float nextPitch = idleWindowPitch(seedHash, window);

        float blend;
        if (frac < IDLE_TRANSITION_FRACTION) {
            double r = Math.max(0.0, Math.min(1.0, frac / IDLE_TRANSITION_FRACTION));
            // Quintic smootherstep (zero velocity and zero acceleration at endpoints)
            blend = (float) (r * r * r * (r * (r * 6.0 - 15.0) + 10.0));
        } else {
            blend = 1.0F;
        }

        float baseYaw = prevYaw + (nextYaw - prevYaw) * blend;
        float basePitch = prevPitch + (nextPitch - prevPitch) * blend;

        // Subtle continuous breathing / horizon micro-drift so even dwell plateaus stay alive
        float driftYaw = (float) (Math.sin(tSec * 0.43 + seedPhase(seedHash, 31L)) * 1.8);
        float driftPitch = (float) (Math.sin(tSec * 0.31 + seedPhase(seedHash, 47L)) * 1.1);

        float finalYaw = Math.max(-IDLE_GLANCE_MAX_YAW_DEG, Math.min(IDLE_GLANCE_MAX_YAW_DEG, baseYaw + driftYaw));
        float finalPitch = Math.max(-IDLE_GLANCE_MAX_PITCH_DEG, Math.min(IDLE_GLANCE_MAX_PITCH_DEG, basePitch + driftPitch));
        return new GazeResult(finalYaw, finalPitch, GazePriority.IDLE_GLANCE, true);
    }

    /**
     * Pure-Java detector returning {@code true} when a player at {@code playerEyePos} looking along
     * {@code playerLookDir} is within {@code maxRangeBlocks} and visually oriented toward
     * {@code companionEyePos}.
     */
    public static boolean isPlayerLookingAtCompanion(
            Vec3 playerEyePos,
            Vec3 playerLookDir,
            Vec3 companionEyePos,
            double maxRangeBlocks
    ) {
        if (!isFiniteVec(playerEyePos) || !isFiniteVec(playerLookDir) || !isFiniteVec(companionEyePos)
                || !Double.isFinite(maxRangeBlocks) || maxRangeBlocks <= 0.0) {
            return false;
        }
        Vec3 toComp = companionEyePos.subtract(playerEyePos);
        double distSq = toComp.lengthSqr();
        if (distSq < 0.0025 || distSq > maxRangeBlocks * maxRangeBlocks) {
            return false;
        }
        double lookLenSq = playerLookDir.lengthSqr();
        if (lookLenSq < 1e-8) {
            return false;
        }
        double dot = toComp.dot(playerLookDir) / Math.sqrt(distSq * lookLenSq);
        return dot >= PLAYER_LOOKING_AT_DOT_THRESHOLD;
    }

    /**
     * Returns {@code true} when gaze should relax to neutral (e.g. sleeping, laying/prone poses,
     * or full-body dance choreography). Does NOT suppress combat, work, hugs, caresses, or idle.
     */
    public static boolean shouldSuppressGaze(String animId, String fbxPose, boolean sleeping) {
        if (sleeping) {
            return true;
        }
        if (animId != null && !animId.isBlank()) {
            String a = animId.trim().toLowerCase(Locale.ROOT);
            if (a.startsWith("dance_") || a.startsWith("pose_lay_") || "surv_sleep_breathe".equals(a)) {
                return true;
            }
        }
        if (fbxPose != null && !fbxPose.isBlank()) {
            String p = fbxPose.trim().toLowerCase(Locale.ROOT);
            if (p.startsWith("dance_") || p.startsWith("lay_") || p.startsWith("prone_")
                    || "lay".equals(p) || "lie".equals(p) || "afk_lay".equals(p)) {
                return true;
            }
        }
        return false;
    }

    /** Returns {@code true} when {@code animId} is an interactive hug/caress/affection clip. */
    public static boolean isAffectionClipId(String animId) {
        if (animId == null || animId.isBlank()) {
            return false;
        }
        String a = animId.trim().toLowerCase(Locale.ROOT);
        return a.startsWith("hug_") || a.startsWith("caress_") || a.startsWith("headpat_")
                || a.startsWith("cuddle_") || a.startsWith("nuzzle_")
                || a.startsWith("hold_hands_") || a.startsWith("kiss_") || a.startsWith("lean_on_");
    }

    /**
     * Returns the exact affectionate partner spacing in blocks: {@code 0.95m} for caress/headpat/
     * hold-hands clips and {@code 0.72m} for hug/cuddle/nuzzle/kiss clips.
     */
    public static double desiredAffectionDistance(String animId) {
        if (animId != null && !animId.isBlank()) {
            String a = animId.trim().toLowerCase(Locale.ROOT);
            if (a.startsWith("caress_") || a.startsWith("headpat_") || a.startsWith("hold_hands_")) {
                return CARESS_DISTANCE_BLOCKS;
            }
        }
        return HUG_DISTANCE_BLOCKS;
    }

    /** Returns {@code true} when {@code animId} aligns behind the partner (e.g. {@code hug_from_behind}). */
    public static boolean isBehindPartnerClipId(String animId) {
        return animId != null && "hug_from_behind".equalsIgnoreCase(animId.trim());
    }

    /**
     * Returns {@code true} when the companion's active task/status indicates mining, chopping,
     * placing, building, farming, or interacting with a block.
     */
    public static boolean isBlockWorkContext(String activeTask, String statusText) {
        return matchesWorkKeyword(activeTask) || matchesWorkKeyword(statusText);
    }

    private static boolean matchesWorkKeyword(String text) {
        if (text == null || text.isBlank()) {
            return false;
        }
        String low = text.trim().toLowerCase(Locale.ROOT);
        return low.contains("mine") || low.contains("mining") || low.contains("dig")
                || low.contains("chop") || low.contains("place") || low.contains("build")
                || low.contains("schematic") || low.contains("farm") || low.contains("harvest")
                || low.contains("craft") || low.contains("smelt") || low.contains("chest")
                || low.contains("interact") || low.contains("use_block") || low.contains("break");
    }

    // -------------------------------------------------------------------------
    // Critically Damped Hug (0.72m) / Caress (0.95m) Partner Alignment Polish
    // -------------------------------------------------------------------------

    /**
     * Computes a critically damped single-tick partner alignment step for {@code 0.72m} hug and
     * {@code 0.95m} caress spacing with smooth exponential shortest-arc facing and zero overshoot.
     *
     * <p>Inside the final approach zone ({@code <= 2.4m}), horizontal step magnitude is strictly
     * bounded to {@code <= 0.48 * errDist} so discrete position integration converges monotonically
     * onto the target stand point without ever overshooting or bouncing off the partner's hitbox.
     */
    public static PartnerAlignmentStep computePartnerAlignmentStep(
            double compX,
            double compY,
            double compZ,
            double compVelX,
            double compVelZ,
            float compYawDeg,
            float compPitchDeg,
            double compEyeHeight,
            double partnerX,
            double partnerY,
            double partnerZ,
            float partnerYawDeg,
            double partnerEyeHeight,
            double desiredDistance,
            boolean behindPartner,
            float dtSec
    ) {
        double safeCx = Double.isFinite(compX) ? compX : 0.0;
        double safeCy = Double.isFinite(compY) ? compY : 0.0;
        double safeCz = Double.isFinite(compZ) ? compZ : 0.0;
        double safeVx = Double.isFinite(compVelX) ? compVelX : 0.0;
        double safeVz = Double.isFinite(compVelZ) ? compVelZ : 0.0;
        float safeCompYaw = wrapDegrees(compYawDeg);
        float safeCompPitch = clampPitchDeg(compPitchDeg);
        double safeCompEye = (Double.isFinite(compEyeHeight) && compEyeHeight > 0.1)
                ? compEyeHeight : OalgoCompanionEntity.EYE_HEIGHT;

        double safePx = Double.isFinite(partnerX) ? partnerX : safeCx;
        double safePy = Double.isFinite(partnerY) ? partnerY : safeCy;
        double safePz = Double.isFinite(partnerZ) ? partnerZ : safeCz;
        float safePartnerYaw = wrapDegrees(partnerYawDeg);
        double safePartnerEye = (Double.isFinite(partnerEyeHeight) && partnerEyeHeight > 0.1)
                ? partnerEyeHeight : OalgoCompanionEntity.EYE_HEIGHT;

        double safeDist = (Double.isFinite(desiredDistance) && desiredDistance >= 0.45 && desiredDistance <= 2.5)
                ? desiredDistance : HUG_DISTANCE_BLOCKS;
        float dt = (Float.isFinite(dtSec) && dtSec > 0.0F)
                ? Math.max(0.001F, Math.min(0.25F, dtSec))
                : DEFAULT_DT_SEC;

        // Compute ideal stand point directly in front of (or behind) partner at exact desiredDistance
        double partnerRad = Math.toRadians(safePartnerYaw);
        double fwdX = -Math.sin(partnerRad);
        double fwdZ = Math.cos(partnerRad);
        double sign = behindPartner ? -1.0 : 1.0;

        double standX = safePx + fwdX * safeDist * sign;
        double standY = safePy;
        double standZ = safePz + fwdZ * safeDist * sign;

        double errX = standX - safeCx;
        double errZ = standZ - safeCz;
        double distToStand = Math.hypot(errX, errZ);

        double toPartnerX = safePx - safeCx;
        double toPartnerZ = safePz - safeCz;
        double distToPartner = Math.hypot(toPartnerX, toPartnerZ);

        // Smooth shortest-arc exponential facing toward partner's eyes/face
        double aimY = safePy + safePartnerEye * 0.94;
        double dy = aimY - (safeCy + safeCompEye);
        float targetYaw = distToPartner > 1e-4
                ? wrapDegrees((float) Math.toDegrees(Math.atan2(-toPartnerX, toPartnerZ)))
                : wrapDegrees(behindPartner ? safePartnerYaw : safePartnerYaw + 180.0F);
        float targetPitch = clampPitchDeg((float) -Math.toDegrees(Math.atan2(dy, Math.max(0.25, distToPartner))));

        float yawDiff = wrapDegrees(targetYaw - safeCompYaw);
        float yawAlpha = 1.0F - (float) Math.exp(-PARTNER_YAW_DAMP_RATE * dt);
        float yawStep = clampAbs(yawDiff * yawAlpha, MAX_PARTNER_TURN_DEG_PER_TICK * (dt / DEFAULT_DT_SEC));
        float nextYaw = wrapDegrees(safeCompYaw + yawStep);

        float pitchDiff = targetPitch - safeCompPitch;
        float pitchAlpha = 1.0F - (float) Math.exp(-PARTNER_PITCH_DAMP_RATE * dt);
        float pitchStep = clampAbs(pitchDiff * pitchAlpha, MAX_PARTNER_PITCH_DEG_PER_TICK * (dt / DEFAULT_DT_SEC));
        float nextPitch = clampPitchDeg(safeCompPitch + pitchStep);

        double nextVx;
        double nextVz;
        double moveSpeedScale;
        boolean arrived = false;
        boolean tooClose = false;

        if (distToPartner < safeDist - PARTNER_MIN_SEPARATION_BUFFER) {
            // Gently back off to preserve clean hug/caress spacing without clipping partner hitbox
            tooClose = true;
            double awayX;
            double awayZ;
            if (distToPartner > 1e-4) {
                awayX = -toPartnerX / distToPartner;
                awayZ = -toPartnerZ / distToPartner;
            } else {
                awayX = fwdX * sign;
                awayZ = fwdZ * sign;
            }
            double deficit = safeDist - distToPartner;
            double pushMag = Math.min(deficit * 0.38, PARTNER_MAX_BACKOFF_PER_TICK);
            nextVx = awayX * pushMag;
            nextVz = awayZ * pushMag;
            moveSpeedScale = 0.0;
        } else if (distToStand <= PARTNER_ARRIVAL_DEADBAND
                && Math.abs(distToPartner - safeDist) <= PARTNER_DISTANCE_TOLERANCE) {
            // Arrived: smoothly damp out residual horizontal velocity to zero (zero jitter/drift)
            arrived = true;
            nextVx = Math.abs(safeVx) < 0.005 ? 0.0 : safeVx * 0.35;
            nextVz = Math.abs(safeVz) < 0.005 ? 0.0 : safeVz * 0.35;
            moveSpeedScale = 0.0;
        } else if (distToStand <= PARTNER_DAMPED_APPROACH_RADIUS) {
            // Critically damped final approach: strictly bounded step guarantees zero overshoot
            double dirX = errX / Math.max(1e-6, distToStand);
            double dirZ = errZ / Math.max(1e-6, distToStand);
            double desiredMag = Math.min(distToStand * PARTNER_APPROACH_GAIN, PARTNER_MAX_STEP_PER_TICK);
            double targetVx = dirX * desiredMag;
            double targetVz = dirZ * desiredMag;

            // Blend with existing velocity for smooth acceleration, then cap strictly <= 0.48 * err
            double blendedVx = safeVx * 0.40 + targetVx * 0.60;
            double blendedVz = safeVz * 0.40 + targetVz * 0.60;
            // Remove any transverse/overshoot component that exceeds the monotonic convergence bound
            double maxSafeStep = Math.min(distToStand * 0.48, PARTNER_MAX_STEP_PER_TICK);
            double blendedMag = Math.hypot(blendedVx, blendedVz);
            if (blendedMag > maxSafeStep && blendedMag > 1e-6) {
                double scale = maxSafeStep / blendedMag;
                blendedVx *= scale;
                blendedVz *= scale;
            }
            // Project gently toward stand vector so residual sideways velocity never orbits partner
            double proj = blendedVx * dirX + blendedVz * dirZ;
            if (proj <= 0.0) {
                blendedVx = targetVx;
                blendedVz = targetVz;
            }
            nextVx = blendedVx;
            nextVz = blendedVz;
            moveSpeedScale = Math.max(0.18, Math.min(0.82, distToStand * 0.55));
        } else {
            // Farther than damped approach radius: let normal navigator approach smoothly
            nextVx = safeVx;
            nextVz = safeVz;
            moveSpeedScale = 1.0;
        }

        return new PartnerAlignmentStep(
                standX,
                standY,
                standZ,
                nextVx,
                nextVz,
                moveSpeedScale,
                nextYaw,
                nextPitch,
                distToPartner,
                distToStand,
                arrived,
                tooClose
        );
    }

    // -------------------------------------------------------------------------
    // Live Entity Snapshot & Client/Server Evaluation Helpers
    // -------------------------------------------------------------------------

    /**
     * Builds a server-side {@link GazeInput} from a live {@link OalgoCompanionEntity}, inspecting
     * all 5 priority sources (hug/caress partner, combat target, active mined/placed/interacted
     * block, speaking owner or player looking at companion, and organic idle glance).
     */
    public static GazeInput buildServerInput(OalgoCompanionEntity companion, ServerLevel level) {
        Vec3 compEye = companion.getEyePosition();
        float bodyYaw = companion.yBodyRot;
        long seedHash = seedHashFor(companion.getUUID());
        String animId = companion.getActiveAnimationIdFast();
        boolean suppressed = shouldSuppressGaze(animId, companion.getFbxPose(), companion.isSleeping());

        GazeInput.Builder builder = GazeInput.builder(compEye, bodyYaw)
                .ageTicks(companion.tickCount)
                .seedHash(seedHash)
                .gazeSuppressed(suppressed);

        if (suppressed) {
            return builder.build();
        }

        // Priority 1: Active hug/caress partner eye position
        UUID partnerUuid = companion.resolveActiveGazePartnerUuid();
        if (partnerUuid != null) {
            Entity partner = resolveEntityInLevel(level, partnerUuid);
            if (partner instanceof LivingEntity living && living.isAlive() && living != companion) {
                builder.partnerEyePos(new Vec3(
                        living.getX(),
                        living.getY() + living.getEyeHeight() * 0.94,
                        living.getZ()
                ));
            }
        }

        // Priority 2: Active combat hostile target
        LivingEntity hostile = companion.getTarget();
        if (hostile == null && companion.isRecentlyInCombat()) {
            LivingEntity attacker = companion.getLastHurtByMob();
            if (attacker != null && attacker.isAlive() && !companion.isOwner(attacker)
                    && !(attacker instanceof OalgoCompanionEntity)) {
                hostile = attacker;
            }
        }
        if (hostile != null && hostile.isAlive() && hostile.level() == level) {
            builder.combatTargetEyePos(new Vec3(
                    hostile.getX(),
                    hostile.getY() + hostile.getEyeHeight() * 0.88,
                    hostile.getZ()
            ));
        }

        // Priority 3: Active block being mined, placed, or interacted with
        BlockPos focusBlock = companion.getActiveBlockFocus();
        if (focusBlock != null) {
            builder.activeBlock(focusBlock);
        } else if (isBlockWorkContext(companion.getActiveTask(), companion.getStatusText())
                && companion.getLookControl() != null && companion.getLookControl().isLookingAtTarget()) {
            Vec3 wanted = companion.getLookControl().getWantedPosition();
            if (isFiniteVec(wanted) && wanted.distanceToSqr(compEye) <= BLOCK_LOOK_RANGE * BLOCK_LOOK_RANGE) {
                builder.activeBlockPos(wanted);
            }
        }

        // Priority 4: Speaking owner / nearby player looking at companion
        PlayerFocus focus = findBestPlayerFocus(companion, level, compEye, 1.0F);
        if (focus != null) {
            builder.speakingOwnerOrPlayerEyePos(focus.eyePos())
                    .playerSpeakingOrLooking(focus.speakingOrLooking());
        }

        return builder.build();
    }

    /**
     * Evaluates the live client-side gaze target for {@code companion} (safe for both 20 TPS client
     * ticks and 60–500 FPS interpolated render frames), seamlessly fusing live interpolated client
     * partner/player eye positions with server-synced combat/block targets and the organic idle
     * glance cycle.
     */
    public static GazeResult evaluateClientFrame(
            OalgoCompanionEntity companion,
            float bodyYawDeg,
            float partialTick,
            String animId,
            String targetUuidStr,
            Float explicitTargetYaw,
            Float explicitTargetPitch,
            String fbxPose
    ) {
        if (companion == null) {
            return GazeResult.NEUTRAL;
        }
        if (shouldSuppressGaze(animId, fbxPose, companion.isSleeping())) {
            return GazeResult.NEUTRAL;
        }

        Level level = companion.level();
        float safePartial = Float.isFinite(partialTick) ? Math.max(0.0F, Math.min(1.0F, partialTick)) : 1.0F;
        Vec3 compPos = companion.getPosition(safePartial);
        Vec3 compEye = new Vec3(compPos.x, compPos.y + companion.getEyeHeight(), compPos.z);
        double ageTicks = companion.tickCount + safePartial;
        long seedHash = seedHashFor(companion.getUUID());
        GazePriority serverPriority = companion.getSyncedGazePriority();

        // Priority 1: Active hug/caress partner eye position (live interpolated on client, zero latency)
        UUID partnerUuid = parseUuidSafe(targetUuidStr);
        if (partnerUuid == null) {
            partnerUuid = companion.resolveActiveGazePartnerUuid();
        }
        if (level != null && partnerUuid != null) {
            Player partnerPlayer = level.getPlayerByUUID(partnerUuid);
            if (partnerPlayer != null && partnerPlayer.isAlive() && !partnerPlayer.isSpectator()) {
                Vec3 partnerPos = partnerPlayer.getPosition(safePartial);
                Vec3 partnerEye = new Vec3(
                        partnerPos.x,
                        partnerPos.y + partnerPlayer.getEyeHeight() * 0.94,
                        partnerPos.z
                );
                float[] rel = computeRelativeAngles(compEye, bodyYawDeg, partnerEye, PARTNER_LOOK_RANGE, true);
                if (rel != null) {
                    double tSec = ageTicks * 0.05;
                    float microYaw = (float) (Math.sin(tSec * 0.85 + seedPhase(seedHash, 11L)) * 1.1);
                    float microPitch = (float) (Math.sin(tSec * 0.62 + seedPhase(seedHash, 23L)) * 0.7);
                    return new GazeResult(
                            clampYawDeg(rel[0] + microYaw),
                            clampPitchDeg(rel[1] + microPitch),
                            GazePriority.HUG_CARESS_PARTNER,
                            true
                    );
                }
            }
        }
        if (serverPriority == GazePriority.HUG_CARESS_PARTNER) {
            return new GazeResult(
                    companion.getSyncedGazeYawDeg(),
                    companion.getSyncedGazePitchDeg(),
                    GazePriority.HUG_CARESS_PARTNER,
                    true
            );
        }

        // Priority 2: Active combat hostile target (authoritatively synced from server)
        if (serverPriority == GazePriority.COMBAT_HOSTILE) {
            return new GazeResult(
                    companion.getSyncedGazeYawDeg(),
                    companion.getSyncedGazePitchDeg(),
                    GazePriority.COMBAT_HOSTILE,
                    true
            );
        }

        // Priority 3: Active block being mined, placed, or interacted with (authoritatively synced from server)
        if (serverPriority == GazePriority.ACTIVE_BLOCK) {
            return new GazeResult(
                    companion.getSyncedGazeYawDeg(),
                    companion.getSyncedGazePitchDeg(),
                    GazePriority.ACTIVE_BLOCK,
                    true
            );
        }

        // Explicit look-target angles synced in animationJson (e.g. scripted interaction look)
        if (explicitTargetYaw != null || explicitTargetPitch != null) {
            float yaw = explicitTargetYaw != null ? explicitTargetYaw : 0.0F;
            float pitch = explicitTargetPitch != null ? explicitTargetPitch : 0.0F;
            return new GazeResult(yaw, pitch, GazePriority.HUG_CARESS_PARTNER, true);
        }

        // Priority 4: Speaking owner / nearby player looking at companion (live interpolated on client)
        if (level != null) {
            PlayerFocus focus = findBestPlayerFocus(companion, level, compEye, safePartial);
            if (focus != null) {
                float[] rel = computeRelativeAngles(compEye, bodyYawDeg, focus.eyePos(), PLAYER_LOOK_RANGE, false);
                if (rel != null) {
                    return new GazeResult(rel[0], rel[1], GazePriority.SPEAKING_OWNER_OR_PLAYER, true);
                }
            }
        }
        if (serverPriority == GazePriority.SPEAKING_OWNER_OR_PLAYER) {
            return new GazeResult(
                    companion.getSyncedGazeYawDeg(),
                    companion.getSyncedGazePitchDeg(),
                    GazePriority.SPEAKING_OWNER_OR_PLAYER,
                    true
            );
        }

        // Priority 5: Gentle organic idle glance cycle
        return computeIdleGlance(ageTicks, seedHash);
    }

    // -------------------------------------------------------------------------
    // Angle & Utility Helpers
    // -------------------------------------------------------------------------

    /** Clamps relative gaze yaw in degrees strictly to {@code [-75.0f, +75.0f]}. */
    public static float clampYawDeg(float relYawDeg) {
        if (!Float.isFinite(relYawDeg)) {
            return 0.0F;
        }
        float wrapped = wrapDegrees(relYawDeg);
        float clamped = Math.max(MIN_YAW_DEG, Math.min(MAX_YAW_DEG, wrapped));
        return clamped == -0.0F ? 0.0F : clamped;
    }

    /** Clamps relative gaze pitch in degrees strictly to {@code [-45.0f, +45.0f]}. */
    public static float clampPitchDeg(float relPitchDeg) {
        if (!Float.isFinite(relPitchDeg)) {
            return 0.0F;
        }
        float clamped = Math.max(MIN_PITCH_DEG, Math.min(MAX_PITCH_DEG, relPitchDeg));
        return clamped == -0.0F ? 0.0F : clamped;
    }

    /** Wraps an angle in degrees cleanly into {@code [-180.0f, +180.0f)}. */
    public static float wrapDegrees(float deg) {
        if (!Float.isFinite(deg)) {
            return 0.0F;
        }
        float v = deg % 360.0F;
        if (v >= 180.0F) {
            v -= 360.0F;
        }
        if (v < -180.0F) {
            v += 360.0F;
        }
        return v == -0.0F ? 0.0F : v;
    }

    /** Derives a deterministic 64-bit seed hash from an entity UUID (safe for null). */
    public static long seedHashFor(UUID uuid) {
        if (uuid == null) {
            return 0x9E3779B97F4A7C15L;
        }
        return mix64(uuid.getMostSignificantBits() ^ Long.rotateLeft(uuid.getLeastSignificantBits(), 29));
    }

    private record PlayerFocus(Vec3 eyePos, boolean speakingOrLooking) {
    }

    private static PlayerFocus findBestPlayerFocus(
            OalgoCompanionEntity companion,
            Level level,
            Vec3 compEye,
            float partialTick
    ) {
        List<? extends Player> players = level.players();
        if (players == null || players.isEmpty()) {
            return null;
        }

        UUID ownerUuid = companion.getOwnerUuid();
        boolean ownerSpeakingOrListening = companion.isVoiceHearing() || companion.isSpeaking();

        Player speakingOwner = null;
        Player lookingOwner = null;
        Player nearestLookingPlayer = null;
        double bestLookingDistSq = PLAYER_LOOK_RANGE * PLAYER_LOOK_RANGE;
        Player closeOwner = null;

        double maxRangeSq = PLAYER_LOOK_RANGE * PLAYER_LOOK_RANGE;
        double passiveOwnerSq = OWNER_PASSIVE_LOOK_RANGE * OWNER_PASSIVE_LOOK_RANGE;

        for (Player player : players) {
            if (player == null || !player.isAlive() || player.isSpectator()) {
                continue;
            }
            Vec3 pPos = partialTick >= 0.999F ? player.position() : player.getPosition(partialTick);
            Vec3 pEye = new Vec3(pPos.x, pPos.y + player.getEyeHeight() * 0.95, pPos.z);
            double distSq = pEye.distanceToSqr(compEye);
            if (distSq < 1e-4 || distSq > maxRangeSq) {
                continue;
            }

            boolean isOwner = ownerUuid != null && ownerUuid.equals(player.getUUID());
            if (isOwner && ownerSpeakingOrListening) {
                speakingOwner = player;
                break;
            }

            Vec3 lookDir = player.getLookAngle();
            boolean lookingAtCompanion = isPlayerLookingAtCompanion(pEye, lookDir, compEye, PLAYER_LOOK_RANGE);
            if (isOwner && lookingAtCompanion) {
                lookingOwner = player;
            } else if (lookingAtCompanion && distSq < bestLookingDistSq) {
                bestLookingDistSq = distSq;
                nearestLookingPlayer = player;
            } else if (isOwner && distSq <= passiveOwnerSq) {
                closeOwner = player;
            }
        }

        Player chosen = speakingOwner != null ? speakingOwner
                : (lookingOwner != null ? lookingOwner
                : (nearestLookingPlayer != null ? nearestLookingPlayer : closeOwner));
        if (chosen == null) {
            return null;
        }
        Vec3 pos = partialTick >= 0.999F ? chosen.position() : chosen.getPosition(partialTick);
        Vec3 eye = new Vec3(pos.x, pos.y + chosen.getEyeHeight() * 0.95, pos.z);
        boolean activeInteraction = (chosen == speakingOwner) || (chosen == lookingOwner) || (chosen == nearestLookingPlayer);
        return new PlayerFocus(eye, activeInteraction);
    }

    private static Entity resolveEntityInLevel(ServerLevel level, UUID uuid) {
        if (level == null || uuid == null) {
            return null;
        }
        Player player = level.getPlayerByUUID(uuid);
        if (player != null) {
            return player;
        }
        return level.getEntity(uuid);
    }

    private static UUID parseUuidSafe(String raw) {
        if (raw == null || raw.isBlank()) {
            return null;
        }
        try {
            return UUID.fromString(raw.trim());
        } catch (IllegalArgumentException ignored) {
            return null;
        }
    }

    private static float smoothingRateFor(GazePriority priority) {
        return switch (priority) {
            case HUG_CARESS_PARTNER -> RATE_PARTNER;
            case COMBAT_HOSTILE -> RATE_COMBAT;
            case ACTIVE_BLOCK -> RATE_BLOCK;
            case SPEAKING_OWNER_OR_PLAYER -> RATE_PLAYER;
            case IDLE_GLANCE -> RATE_IDLE;
            case NONE -> RATE_RELEASE;
        };
    }

    private static float slewLimitFor(GazePriority priority) {
        return switch (priority) {
            case HUG_CARESS_PARTNER -> SLEW_PARTNER_DEG_PER_SEC;
            case COMBAT_HOSTILE -> SLEW_COMBAT_DEG_PER_SEC;
            case ACTIVE_BLOCK -> SLEW_BLOCK_DEG_PER_SEC;
            case SPEAKING_OWNER_OR_PLAYER -> SLEW_PLAYER_DEG_PER_SEC;
            case IDLE_GLANCE -> SLEW_IDLE_DEG_PER_SEC;
            case NONE -> SLEW_RELEASE_DEG_PER_SEC;
        };
    }

    private static float stepDamped(float current, float target, float alpha, float maxStep) {
        float diff = target - current;
        float delta = clampAbs(diff * alpha, maxStep);
        return current + delta;
    }

    private static float clampAbs(float value, float maxAbs) {
        float lim = Math.max(0.0F, maxAbs);
        return Math.max(-lim, Math.min(lim, value));
    }

    private static float idleWindowYaw(long seedHash, long window) {
        long h = mix64(seedHash ^ (window * 0x9E3779B97F4A7C15L));
        // Normalized [-1, +1], biased away from dead-center 0 so every dwell has subtle natural life
        double u = ((h >>> 11) * (1.0 / (1L << 53))) * 2.0 - 1.0;
        double sign = (window & 1L) == 0L ? (u >= 0.0 ? 1.0 : -1.0) : (u >= 0.0 ? -1.0 : 1.0);
        double mag = 3.5 + Math.abs(u) * 12.0; // 3.5° .. 15.5°
        return (float) (sign * mag);
    }

    private static float idleWindowPitch(long seedHash, long window) {
        long h = mix64((seedHash + 0xBF58476D1CE4E5B9L) ^ (window * 0x94D049BB133111EBL));
        double u = ((h >>> 11) * (1.0 / (1L << 53))) * 2.0 - 1.0;
        // Soft vertical horizon variation [-6.0°, +4.5°] (slight preference for eye-level / upward glance)
        return (float) (u * 5.25 - 0.75);
    }

    private static double seedPhase(long seedHash, long salt) {
        long h = mix64(seedHash ^ (salt * 0x517CC1B727220A95L));
        return ((h >>> 11) * (1.0 / (1L << 53))) * (Math.PI * 2.0);
    }

    private static long mix64(long z) {
        z = (z ^ (z >>> 30)) * 0xBF58476D1CE4E5B9L;
        z = (z ^ (z >>> 27)) * 0x94D049BB133111EBL;
        return z ^ (z >>> 31);
    }

    private static boolean isFiniteVec(Vec3 v) {
        return v != null && Double.isFinite(v.x) && Double.isFinite(v.y) && Double.isFinite(v.z);
    }
}
