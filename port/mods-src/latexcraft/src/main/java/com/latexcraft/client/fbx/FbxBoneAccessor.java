package com.latexcraft.client.fbx;

import com.latexcraft.ModConfig;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.LongSupplier;
import net.minecraft.world.entity.HumanoidArm;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;

/**
 * Thread-safe per-player cache of live world-space 3D FBX bone anchor positions:
 * <ul>
 *   <li>{@code NECK} front D-ring anchor — lets {@code LatexLeashRenderer} attach the glossy cord
 *       directly to Callie's real 3D collar D-ring.</li>
 *   <li>{@code LEFT_HAND} / {@code RIGHT_HAND} grip anchors — lets {@code LatexLeashRenderer}
 *       attach the holder end directly to the player's 3D FBX hand grip.</li>
 * </ul>
 *
 * <p>Entries expire automatically after {@value #DEFAULT_STALE_TIMEOUT_MS} ms (or the configured
 * {@link ModConfig#fbxBoneCacheTimeoutMs()}) so disconnected, off-screen, or non-FBX players fall
 * back smoothly to vanilla entity anchor coordinates.
 */
public final class FbxBoneAccessor {
    /** Default stale expiry timeout in milliseconds. */
    public static final long DEFAULT_STALE_TIMEOUT_MS = ModConfig.DEFAULT_FBX_BONE_CACHE_TIMEOUT_MS;

    private static final LongSupplier MONOTONIC_CLOCK_MS = () -> System.nanoTime() / 1_000_000L;

    private static final FbxBoneAccessor INSTANCE = new FbxBoneAccessor(MONOTONIC_CLOCK_MS, -1L);

    private final ConcurrentHashMap<Integer, AnchorSnapshot> anchors = new ConcurrentHashMap<>();
    private volatile LongSupplier clockMs;
    private final long fixedTimeoutMs;

    private FbxBoneAccessor(LongSupplier clockMs, long fixedTimeoutMs) {
        this.clockMs = clockMs;
        this.fixedTimeoutMs = fixedTimeoutMs;
    }

    /**
     * Creates an isolated {@link FbxBoneAccessor} instance with an injectable monotonic clock and
     * explicit timeout for deterministic unit tests.
     */
    public static FbxBoneAccessor createForTesting(LongSupplier clockMs, long timeoutMs) {
        if (clockMs == null) {
            throw new IllegalArgumentException("clockMs must be non-null");
        }
        return new FbxBoneAccessor(clockMs, Math.max(1L, timeoutMs));
    }

    /** Returns the shared global client bone accessor instance. */
    public static FbxBoneAccessor getInstance() {
        return INSTANCE;
    }

    /** Overrides the clock on the shared global instance (intended for unit tests only). */
    public static void setClockForTesting(LongSupplier clockMs) {
        INSTANCE.clockMs = clockMs != null ? clockMs : MONOTONIC_CLOCK_MS;
    }

    /** Restores the default monotonic nanosecond clock on the shared global instance. */
    public static void resetClock() {
        INSTANCE.clockMs = MONOTONIC_CLOCK_MS;
    }

    /** Immutable snapshot of world-space anchor coordinates cached from the latest render frame. */
    public record AnchorSnapshot(
            @Nullable Vec3 collarDRing,
            @Nullable Vec3 leftHandGrip,
            @Nullable Vec3 rightHandGrip,
            long timestampMs
    ) {}

    // -------------------------------------------------------------------------
    // Static convenience facade (delegating to shared global INSTANCE)
    // -------------------------------------------------------------------------

    /**
     * Updates cached live world-space anchors for {@code entityId}. Non-finite vectors are ignored.
     */
    public static void updateAnchors(
            int entityId,
            @Nullable Vec3 collarDRingWorld,
            @Nullable Vec3 leftHandWorld,
            @Nullable Vec3 rightHandWorld
    ) {
        INSTANCE.putAnchors(entityId, collarDRingWorld, leftHandWorld, rightHandWorld);
    }

    /** Updates only the {@code NECK} front D-ring world anchor while preserving any fresh hand anchors. */
    public static void updateCollarAnchor(int entityId, @Nullable Vec3 collarDRingWorld) {
        INSTANCE.putCollarAnchor(entityId, collarDRingWorld);
    }

    /** Updates only hand grip anchors while preserving any fresh collar D-ring anchor. */
    public static void updateHandAnchors(
            int entityId,
            @Nullable Vec3 leftHandWorld,
            @Nullable Vec3 rightHandWorld
    ) {
        INSTANCE.putHandAnchors(entityId, leftHandWorld, rightHandWorld);
    }

    /**
     * Returns the live world-space {@code NECK} front D-ring position for {@code entityId}, or
     * {@code null} if unavailable or stale ({@code >= timeoutMs}).
     */
    public static @Nullable Vec3 getCollarAnchor(int entityId) {
        return INSTANCE.collarAnchor(entityId);
    }

    /** {@link Optional} variant of {@link #getCollarAnchor(int)}. */
    public static Optional<Vec3> findCollarAnchor(int entityId) {
        return Optional.ofNullable(INSTANCE.collarAnchor(entityId));
    }

    /**
     * Returns the live world-space right-hand (or fallback left-hand) grip position for
     * {@code entityId}, or {@code null} if unavailable or stale.
     */
    public static @Nullable Vec3 getHandAnchor(int entityId) {
        return INSTANCE.handAnchor(entityId, true);
    }

    /**
     * Returns the live world-space grip position for the specified hand of {@code entityId},
     * falling back to the opposite hand if only one is present, or {@code null} if stale/absent.
     */
    public static @Nullable Vec3 getHandAnchor(int entityId, boolean rightHand) {
        return INSTANCE.handAnchor(entityId, rightHand);
    }

    /** {@link HumanoidArm} overload of {@link #getHandAnchor(int, boolean)}. */
    public static @Nullable Vec3 getHandAnchor(int entityId, HumanoidArm arm) {
        return INSTANCE.handAnchor(entityId, arm != HumanoidArm.LEFT);
    }

    /** {@link Optional} variant of {@link #getHandAnchor(int, boolean)}. */
    public static Optional<Vec3> findHandAnchor(int entityId, boolean rightHand) {
        return Optional.ofNullable(INSTANCE.handAnchor(entityId, rightHand));
    }

    /** Returns the live world-space left-hand grip position, or {@code null} if absent/stale. */
    public static @Nullable Vec3 getLeftHandAnchor(int entityId) {
        AnchorSnapshot snap = INSTANCE.freshSnapshot(entityId);
        return snap != null ? snap.leftHandGrip() : null;
    }

    /** Returns the live world-space right-hand grip position, or {@code null} if absent/stale. */
    public static @Nullable Vec3 getRightHandAnchor(int entityId) {
        AnchorSnapshot snap = INSTANCE.freshSnapshot(entityId);
        return snap != null ? snap.rightHandGrip() : null;
    }

    /** Returns {@code true} iff {@code entityId} has a non-expired anchor snapshot. */
    public static boolean hasFreshAnchors(int entityId) {
        return INSTANCE.freshSnapshot(entityId) != null;
    }

    /** Removes cached anchors for a specific entity ID. */
    public static void remove(int entityId) {
        INSTANCE.removeEntity(entityId);
    }

    /** Evicts all expired entries across the cache. */
    public static void evictStale() {
        INSTANCE.evictExpired();
    }

    /** Clears all cached entries (called on client logout / dimension unload). */
    public static void clear() {
        INSTANCE.clearAll();
    }

    // -------------------------------------------------------------------------
    // Instance methods (also usable directly on test instances)
    // -------------------------------------------------------------------------

    public void putAnchors(
            int entityId,
            @Nullable Vec3 collarDRingWorld,
            @Nullable Vec3 leftHandWorld,
            @Nullable Vec3 rightHandWorld
    ) {
        Vec3 collar = sanitize(collarDRingWorld);
        Vec3 left = sanitize(leftHandWorld);
        Vec3 right = sanitize(rightHandWorld);
        if (collar == null && left == null && right == null) {
            return;
        }
        long now = clockMs.getAsLong();
        if (collar != null && left != null && right != null) {
            anchors.put(entityId, new AnchorSnapshot(collar, left, right, now));
            return;
        }
        anchors.compute(entityId, (id, prev) -> {
            boolean prevFresh = prev != null && !isExpired(prev.timestampMs(), now);
            Vec3 mergedCollar = collar != null ? collar : (prevFresh ? prev.collarDRing() : null);
            Vec3 mergedLeft = left != null ? left : (prevFresh ? prev.leftHandGrip() : null);
            Vec3 mergedRight = right != null ? right : (prevFresh ? prev.rightHandGrip() : null);
            return new AnchorSnapshot(mergedCollar, mergedLeft, mergedRight, now);
        });
    }

    public void putCollarAnchor(int entityId, @Nullable Vec3 collarDRingWorld) {
        putAnchors(entityId, collarDRingWorld, null, null);
    }

    public void putHandAnchors(int entityId, @Nullable Vec3 leftHandWorld, @Nullable Vec3 rightHandWorld) {
        putAnchors(entityId, null, leftHandWorld, rightHandWorld);
    }

    public @Nullable Vec3 collarAnchor(int entityId) {
        AnchorSnapshot snap = freshSnapshot(entityId);
        return snap != null ? snap.collarDRing() : null;
    }

    public @Nullable Vec3 handAnchor(int entityId, boolean rightHand) {
        AnchorSnapshot snap = freshSnapshot(entityId);
        if (snap == null) {
            return null;
        }
        if (rightHand) {
            return snap.rightHandGrip() != null ? snap.rightHandGrip() : snap.leftHandGrip();
        }
        return snap.leftHandGrip() != null ? snap.leftHandGrip() : snap.rightHandGrip();
    }

    public @Nullable AnchorSnapshot freshSnapshot(int entityId) {
        AnchorSnapshot snap = anchors.get(entityId);
        if (snap == null) {
            return null;
        }
        long now = clockMs.getAsLong();
        if (isExpired(snap.timestampMs(), now)) {
            anchors.remove(entityId, snap);
            return null;
        }
        return snap;
    }

    public void removeEntity(int entityId) {
        anchors.remove(entityId);
    }

    public void evictExpired() {
        long now = clockMs.getAsLong();
        anchors.entrySet().removeIf(entry -> isExpired(entry.getValue().timestampMs(), now));
    }

    public void clearAll() {
        anchors.clear();
    }

    public int cachedCount() {
        return anchors.size();
    }

    public long timeoutMs() {
        if (fixedTimeoutMs > 0L) {
            return fixedTimeoutMs;
        }
        try {
            return Math.max(1L, ModConfig.fbxBoneCacheTimeoutMs());
        } catch (Throwable ignored) {
            return DEFAULT_STALE_TIMEOUT_MS;
        }
    }

    private boolean isExpired(long timestampMs, long nowMs) {
        long age = nowMs - timestampMs;
        return age < 0L || age >= timeoutMs();
    }

    private static @Nullable Vec3 sanitize(@Nullable Vec3 v) {
        if (v == null) {
            return null;
        }
        if (!Double.isFinite(v.x) || !Double.isFinite(v.y) || !Double.isFinite(v.z)) {
            return null;
        }
        return v;
    }
}
