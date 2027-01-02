package com.latexcraft.client.fbx;

import java.util.Arrays;
import java.util.Collections;
import java.util.Locale;
import java.util.Map;
import java.util.WeakHashMap;
import org.jetbrains.annotations.Nullable;
import org.joml.Matrix4f;
import org.joml.Quaternionf;
import org.joml.Vector3f;

/**
 * Pure-Java skeletal retargeting engine mapping a skinned FBX wearable onto ANY live
 * {@code fbxskins} player avatar pose ({@code SkinPose.matrices}, 12 floats per bone).
 *
 * <p>Deliberately free of {@code dev.fbxskins.*} and Minecraft rendering imports so unit tests can
 * verify exact bone-matrix invariants without launching Minecraft or requiring {@code fbxskins} on
 * the test runtime classpath.
 *
 * <h3>Matrix Convention (matches {@code dev.fbxskins.model.SkinPose} exactly)</h3>
 * Each bone matrix occupies {@value #FLOATS_PER_MATRIX} consecutive floats storing a column-major
 * 3x4 affine skinning delta matrix:
 * <pre>
 *   [m00, m01, m02,   // column 0
 *    m10, m11, m12,   // column 1
 *    m20, m21, m22,   // column 2
 *    m30, m31, m32]   // column 3 (translation)
 * </pre>
 * Transforming a rest-pose vertex {@code v_rest} by bone {@code b} gives
 * {@code v_posed = D[b] * v_rest}, where {@code D[b] = T(p_posed) * R_posed * S(avatarScale) * T(-p_rest)}.
 *
 * <h3>Retargeting Modes</h3>
 * <ul>
 *   <li><strong>Matching rig (Callie / identical proportions):</strong> 1:1 millimeter-exact
 *       transfer ({@code M_out = D_target} when rest pivots and scale match, or
 *       {@code M_out = D_target * T(p_target) * S(globalScale) * T(-p_source)} when {@code SkinBaker}
 *       baked an accessory at a different uniform scale).</li>
 *   <li><strong>Arbitrary player avatar (different height / limb proportions):</strong> maps every
 *       bone by {@link BoneRole} with canonical missing-bone fallbacks, computes target-to-source
 *       limb-length scale ratios and optional rest-limb swing alignment, and anchors each bone onto
 *       the target avatar's live pivot.</li>
 *   <li><strong>Non-FBX vanilla player:</strong> returns {@code false} cleanly so vanilla fallback
 *       armor overlays render instead.</li>
 * </ul>
 */
public final class FbxRetargeter {
    /** Number of floats per packed 3x4 column-major bone matrix in {@code SkinPose.matrices}. */
    public static final int FLOATS_PER_MATRIX = 12;

    /** Minimum valid bone/segment length to avoid division by zero. */
    private static final float MIN_SEGMENT_LEN = 1.0e-4f;

    /**
     * Clamped global scale ratio bounds — wide enough to accommodate {@code SkinBaker}
     * {@code onHead=true} wearables (~3.5-4x baked scale) even on petite/chibi or giant avatars.
     */
    private static final float MIN_SCALE_RATIO = 0.05f;
    private static final float MAX_SCALE_RATIO = 20.00f;

    /** Tolerance for treating a target rig as proportionally identical to the source rig. */
    private static final float PROPORTIONAL_TOLERANCE = 1.5e-3f;

    /** Tolerance for bit-exact identity copy when source and target pivots & scale match. */
    private static final float EXACT_MATCH_EPS = 1.0e-5f;

    /** BoneKind constants matching {@code dev.fbxskins.model.BoneKind} ordinals. */
    public static final byte KIND_NONE = 0;
    public static final byte KIND_FINGER = 1;
    public static final byte KIND_THUMB = 2;

    /** Reusable per-thread scratch workspace to avoid per-frame GC allocations during rendering. */
    private static final ThreadLocal<RetargetWorkspace> WORKSPACE = new ThreadLocal<>();

    private static RetargetWorkspace workspace() {
        RetargetWorkspace ws = WORKSPACE.get();
        if (ws == null) {
            ws = new RetargetWorkspace();
            WORKSPACE.set(ws);
        }
        return ws;
    }

    /** Hoisted fallback root role search order (avoids per-call array allocation). */
    private static final BoneRole[] FALLBACK_ROOT_ORDER = {
            BoneRole.HIPS, BoneRole.SPINE, BoneRole.CHEST, BoneRole.NECK, BoneRole.HEAD
    };

    /**
     * Weak two-level cache: {@code targetAvatar -> (sourceWearable -> RetargetPlan)}.
     *
     * <p>{@link RetargetPlan} stores only primitive arrays and copied quaternions (ZERO strong
     * references back to either {@link RigDescriptor}), so plans auto-evict cleanly on avatar skin
     * swap or resource reload without leaking memory.
     */
    private static final Map<RigDescriptor, Map<RigDescriptor, RetargetPlan>> PLAN_CACHE =
            Collections.synchronizedMap(new WeakHashMap<>());

    /** Generation bumped on clearPlanCache() so lock-free per-thread fast caches invalidate cleanly. */
    private static final java.util.concurrent.atomic.AtomicInteger PLAN_CACHE_GEN =
            new java.util.concurrent.atomic.AtomicInteger(1);

    private static final int FAST_CACHE_SIZE = 8;
    private static final int FAST_CACHE_MASK = FAST_CACHE_SIZE - 1;

    private static final class FastPlanCache {
        int generation;
        final RigDescriptor[] targets = new RigDescriptor[FAST_CACHE_SIZE];
        final RigDescriptor[] sources = new RigDescriptor[FAST_CACHE_SIZE];
        final RetargetPlan[] plans = new RetargetPlan[FAST_CACHE_SIZE];
        int cursor;

        @Nullable RetargetPlan get(RigDescriptor source, RigDescriptor target, int gen) {
            if (generation != gen) {
                Arrays.fill(targets, null);
                Arrays.fill(sources, null);
                Arrays.fill(plans, null);
                generation = gen;
                cursor = 0;
                return null;
            }
            for (int i = 0; i < FAST_CACHE_SIZE; i++) {
                if (targets[i] == target && sources[i] == source) {
                    return plans[i];
                }
            }
            return null;
        }

        void put(RigDescriptor source, RigDescriptor target, RetargetPlan plan, int gen) {
            if (generation != gen) {
                Arrays.fill(targets, null);
                Arrays.fill(sources, null);
                Arrays.fill(plans, null);
                generation = gen;
                cursor = 0;
            }
            int slot = cursor & FAST_CACHE_MASK;
            cursor++;
            targets[slot] = target;
            sources[slot] = source;
            plans[slot] = plan;
        }

        void clear(int gen) {
            Arrays.fill(targets, null);
            Arrays.fill(sources, null);
            Arrays.fill(plans, null);
            generation = gen;
            cursor = 0;
        }

        boolean hasAnyEntry() {
            for (int i = 0; i < FAST_CACHE_SIZE; i++) {
                if (targets[i] != null || sources[i] != null || plans[i] != null) {
                    return true;
                }
            }
            return false;
        }
    }

    /**
     * Precomputed immutable per-bone retargeting schedule for a fixed
     * {@code (sourceWearable, targetAvatar)} rest-rig pair.
     */
    private static final class RetargetPlan {
        final int srcCount;
        final int[] srcToTarget;
        final boolean[] exactCopy;
        final float[] boneScale;
        final @Nullable Quaternionf[] boneAlign;
        final float[] srcAnchorPivots;
        final float[] tgtAnchorPivots;

        RetargetPlan(
                int srcCount,
                int[] srcToTarget,
                boolean[] exactCopy,
                float[] boneScale,
                @Nullable Quaternionf[] boneAlign,
                float[] srcAnchorPivots,
                float[] tgtAnchorPivots
        ) {
            this.srcCount = srcCount;
            this.srcToTarget = srcToTarget;
            this.exactCopy = exactCopy;
            this.boneScale = boneScale;
            this.boneAlign = boneAlign;
            this.srcAnchorPivots = srcAnchorPivots;
            this.tgtAnchorPivots = tgtAnchorPivots;
        }
    }

    /**
     * Clears the weak retarget plan cache AND immediately clears + removes the calling thread's
     * {@link RetargetWorkspace} {@code FastPlanCache} so disconnecting or unloading a client level
     * drops all {@link RigDescriptor} references immediately instead of holding them until the
     * next {@link #retarget} call.
     */
    public static void clearPlanCache() {
        int gen = PLAN_CACHE_GEN.incrementAndGet();
        PLAN_CACHE.clear();
        clearCurrentThreadWorkspace(gen);
    }

    /** Immediately clears and removes the calling thread's {@link RetargetWorkspace} cache. */
    public static void clearWorkspaceForCurrentThread() {
        clearCurrentThreadWorkspace(PLAN_CACHE_GEN.get());
    }

    private static void clearCurrentThreadWorkspace(int gen) {
        RetargetWorkspace ws = WORKSPACE.get();
        if (ws != null) {
            ws.clearRefs(gen);
            WORKSPACE.remove();
        }
    }

    static boolean hasWorkspaceOnCurrentThread() {
        return WORKSPACE.get() != null;
    }

    static boolean hasFastPlanCacheEntriesOnCurrentThread() {
        RetargetWorkspace ws = WORKSPACE.get();
        return ws != null && ws.fastCache.hasAnyEntry();
    }

    private static final class RetargetWorkspace {
        final FastPlanCache fastCache = new FastPlanCache();
        BoneRole[] srcBoneRole = new BoneRole[0];
        int[] srcToTarget = new int[0];
        boolean[] directAnchor = new boolean[0];
        int[] anchorSrcBone = new int[0];
        int[] anchorTgtBone = new int[0];
        BoneRole[] effectiveRole = new BoneRole[0];
        @Nullable String[] normalizedTargetNames = new String[0];
        @Nullable RigDescriptor normalizedTargetRig;
        final float[] roleScales = new float[BoneRole.COUNT];
        final Quaternionf[] roleAligns = new Quaternionf[BoneRole.COUNT];
        final Quaternionf[] alignPool = new Quaternionf[BoneRole.COUNT];
        final float[] ratios = new float[GLOBAL_SCALE_PAIRS.length];
        final int[] sharedRoles = new int[BoneRole.COUNT];
        final Matrix4f targetMat = new Matrix4f();
        final Matrix4f retargetMat = new Matrix4f();
        final Vector3f vA = new Vector3f();
        final Vector3f vB = new Vector3f();
        final Vector3f vC = new Vector3f();
        final Vector3f vD = new Vector3f();

        RetargetWorkspace() {
            for (int i = 0; i < BoneRole.COUNT; i++) {
                alignPool[i] = new Quaternionf();
            }
        }

        void ensureBoneCapacity(int srcCount) {
            if (srcToTarget.length < srcCount) {
                srcBoneRole = new BoneRole[srcCount];
                srcToTarget = new int[srcCount];
                directAnchor = new boolean[srcCount];
                anchorSrcBone = new int[srcCount];
                anchorTgtBone = new int[srcCount];
                effectiveRole = new BoneRole[srcCount];
            }
            Arrays.fill(srcBoneRole, 0, srcCount, null);
            Arrays.fill(srcToTarget, 0, srcCount, -1);
            Arrays.fill(directAnchor, 0, srcCount, false);
            Arrays.fill(effectiveRole, 0, srcCount, null);
            Arrays.fill(roleAligns, null);
        }

        void clearRefs(int gen) {
            fastCache.clear(gen);
            normalizedTargetRig = null;
            Arrays.fill(normalizedTargetNames, null);
            Arrays.fill(srcBoneRole, null);
            Arrays.fill(effectiveRole, null);
            Arrays.fill(roleAligns, null);
        }
    }

    private FbxRetargeter() {}

    /**
     * Humanoid bone roles in the exact ordinal order of {@code dev.fbxskins.model.Role} (29 roles).
     */
    public enum BoneRole {
        HIPS,
        SPINE,
        NECK,
        HEAD,
        LEFT_UPPER_ARM,
        LEFT_LOWER_ARM,
        LEFT_HAND,
        RIGHT_UPPER_ARM,
        RIGHT_LOWER_ARM,
        RIGHT_HAND,
        LEFT_UPPER_LEG,
        LEFT_LOWER_LEG,
        LEFT_FOOT,
        RIGHT_UPPER_LEG,
        RIGHT_LOWER_LEG,
        RIGHT_FOOT,
        CHEST,
        LEFT_SHOULDER,
        RIGHT_SHOULDER,
        LEFT_EYE,
        RIGHT_EYE,
        LEFT_EXTRA_SHOULDER,
        RIGHT_EXTRA_SHOULDER,
        LEFT_EXTRA_UPPER_ARM,
        LEFT_EXTRA_LOWER_ARM,
        LEFT_EXTRA_HAND,
        RIGHT_EXTRA_UPPER_ARM,
        RIGHT_EXTRA_LOWER_ARM,
        RIGHT_EXTRA_HAND;

        public static final BoneRole[] VALUES = values();
        public static final int COUNT = VALUES.length;

        public static @Nullable BoneRole byOrdinal(int ordinal) {
            return ordinal >= 0 && ordinal < VALUES.length ? VALUES[ordinal] : null;
        }
    }

    /**
     * Immutable pure-Java rest-pose skeleton descriptor extracted from a baked {@code SkinModel}
     * (or constructed directly in unit tests).
     */
    public record RigDescriptor(
            int[] parents,
            float[] pivots,
            int[] roleToBone,
            @Nullable String[] boneNames,
            @Nullable byte[] boneKinds
    ) {
        public RigDescriptor {
            if (parents == null || pivots == null || roleToBone == null) {
                throw new IllegalArgumentException("parents, pivots, and roleToBone must be non-null");
            }
            if (pivots.length < parents.length * 3) {
                throw new IllegalArgumentException("pivots length must be >= boneCount * 3");
            }
            if (roleToBone.length < BoneRole.COUNT) {
                int[] padded = new int[BoneRole.COUNT];
                Arrays.fill(padded, -1);
                System.arraycopy(roleToBone, 0, padded, 0, roleToBone.length);
                roleToBone = padded;
            }
        }

        public static RigDescriptor of(int[] parents, float[] pivots, int[] roleToBone) {
            return new RigDescriptor(parents, pivots, roleToBone, null, null);
        }

        public int boneCount() {
            return parents.length;
        }

        public int bone(BoneRole role) {
            int idx = roleToBone[role.ordinal()];
            return (idx >= 0 && idx < parents.length) ? idx : -1;
        }

        public boolean has(BoneRole role) {
            return bone(role) >= 0;
        }

        public Vector3f pivot(int boneIndex, Vector3f dest) {
            int o = boneIndex * 3;
            return dest.set(pivots[o], pivots[o + 1], pivots[o + 2]);
        }

        public byte kind(int boneIndex) {
            if (boneKinds == null || boneIndex < 0 || boneIndex >= boneKinds.length) {
                return KIND_NONE;
            }
            return boneKinds[boneIndex];
        }

        public @Nullable String name(int boneIndex) {
            if (boneNames == null || boneIndex < 0 || boneIndex >= boneNames.length) {
                return null;
            }
            return boneNames[boneIndex];
        }

        /** Computes the Euclidean distance between two role pivots, or {@code -1f} if absent. */
        public float segmentLength(BoneRole a, BoneRole b) {
            int ia = bone(a);
            int ib = bone(b);
            if (ia < 0 || ib < 0) {
                return -1.0f;
            }
            float dx = pivots[ib * 3] - pivots[ia * 3];
            float dy = pivots[ib * 3 + 1] - pivots[ia * 3 + 1];
            float dz = pivots[ib * 3 + 2] - pivots[ia * 3 + 2];
            float len = (float) Math.sqrt(dx * dx + dy * dy + dz * dz);
            return Float.isFinite(len) ? len : -1.0f;
        }

        /** Returns the number of valid assigned humanoid roles in this rig. */
        public int mappedRoleCount() {
            int count = 0;
            for (int i = 0; i < BoneRole.COUNT; i++) {
                int b = roleToBone[i];
                if (b >= 0 && b < parents.length) {
                    count++;
                }
            }
            return count;
        }
    }

    /** Canonical ordered bone pairs used to establish global body scale ratio. */
    private static final BoneRole[][] GLOBAL_SCALE_PAIRS = {
            {BoneRole.HIPS, BoneRole.HEAD},
            {BoneRole.HIPS, BoneRole.NECK},
            {BoneRole.HIPS, BoneRole.CHEST},
            {BoneRole.SPINE, BoneRole.HEAD},
            {BoneRole.LEFT_UPPER_LEG, BoneRole.LEFT_FOOT},
            {BoneRole.RIGHT_UPPER_LEG, BoneRole.RIGHT_FOOT},
            {BoneRole.LEFT_UPPER_ARM, BoneRole.LEFT_HAND},
            {BoneRole.RIGHT_UPPER_ARM, BoneRole.RIGHT_HAND},
            {BoneRole.LEFT_UPPER_ARM, BoneRole.RIGHT_UPPER_ARM},
            {BoneRole.LEFT_UPPER_LEG, BoneRole.RIGHT_UPPER_LEG},
            {BoneRole.NECK, BoneRole.HEAD},
            {BoneRole.LEFT_UPPER_LEG, BoneRole.LEFT_LOWER_LEG},
            {BoneRole.RIGHT_UPPER_LEG, BoneRole.RIGHT_LOWER_LEG},
            {BoneRole.LEFT_UPPER_ARM, BoneRole.LEFT_LOWER_ARM},
            {BoneRole.RIGHT_UPPER_ARM, BoneRole.RIGHT_LOWER_ARM}
    };

    /** Canonical fallback chains when an optional role is absent on the target avatar. */
    private static final BoneRole[][] ROLE_FALLBACKS = new BoneRole[BoneRole.COUNT][];

    static {
        setFallback(BoneRole.HIPS, BoneRole.SPINE, BoneRole.CHEST);
        setFallback(BoneRole.SPINE, BoneRole.HIPS, BoneRole.CHEST);
        setFallback(BoneRole.CHEST, BoneRole.SPINE, BoneRole.HIPS);
        setFallback(BoneRole.NECK, BoneRole.CHEST, BoneRole.SPINE, BoneRole.HEAD, BoneRole.HIPS);
        setFallback(BoneRole.HEAD, BoneRole.NECK, BoneRole.CHEST, BoneRole.SPINE, BoneRole.HIPS);

        setFallback(BoneRole.LEFT_SHOULDER, BoneRole.CHEST, BoneRole.SPINE, BoneRole.LEFT_UPPER_ARM, BoneRole.HIPS);
        setFallback(BoneRole.RIGHT_SHOULDER, BoneRole.CHEST, BoneRole.SPINE, BoneRole.RIGHT_UPPER_ARM, BoneRole.HIPS);

        setFallback(BoneRole.LEFT_UPPER_ARM, BoneRole.LEFT_SHOULDER, BoneRole.CHEST, BoneRole.SPINE, BoneRole.HIPS);
        setFallback(BoneRole.LEFT_LOWER_ARM, BoneRole.LEFT_UPPER_ARM, BoneRole.LEFT_SHOULDER, BoneRole.CHEST, BoneRole.HIPS);
        setFallback(BoneRole.LEFT_HAND, BoneRole.LEFT_LOWER_ARM, BoneRole.LEFT_UPPER_ARM, BoneRole.CHEST, BoneRole.HIPS);

        setFallback(BoneRole.RIGHT_UPPER_ARM, BoneRole.RIGHT_SHOULDER, BoneRole.CHEST, BoneRole.SPINE, BoneRole.HIPS);
        setFallback(BoneRole.RIGHT_LOWER_ARM, BoneRole.RIGHT_UPPER_ARM, BoneRole.RIGHT_SHOULDER, BoneRole.CHEST, BoneRole.HIPS);
        setFallback(BoneRole.RIGHT_HAND, BoneRole.RIGHT_LOWER_ARM, BoneRole.RIGHT_UPPER_ARM, BoneRole.CHEST, BoneRole.HIPS);

        setFallback(BoneRole.LEFT_UPPER_LEG, BoneRole.HIPS, BoneRole.SPINE);
        setFallback(BoneRole.LEFT_LOWER_LEG, BoneRole.LEFT_UPPER_LEG, BoneRole.HIPS);
        setFallback(BoneRole.LEFT_FOOT, BoneRole.LEFT_LOWER_LEG, BoneRole.LEFT_UPPER_LEG, BoneRole.HIPS);

        setFallback(BoneRole.RIGHT_UPPER_LEG, BoneRole.HIPS, BoneRole.SPINE);
        setFallback(BoneRole.RIGHT_LOWER_LEG, BoneRole.RIGHT_UPPER_LEG, BoneRole.HIPS);
        setFallback(BoneRole.RIGHT_FOOT, BoneRole.RIGHT_LOWER_LEG, BoneRole.RIGHT_UPPER_LEG, BoneRole.HIPS);

        setFallback(BoneRole.LEFT_EYE, BoneRole.HEAD, BoneRole.NECK, BoneRole.CHEST, BoneRole.HIPS);
        setFallback(BoneRole.RIGHT_EYE, BoneRole.HEAD, BoneRole.NECK, BoneRole.CHEST, BoneRole.HIPS);

        setFallback(BoneRole.LEFT_EXTRA_SHOULDER, BoneRole.LEFT_SHOULDER, BoneRole.CHEST, BoneRole.HIPS);
        setFallback(BoneRole.RIGHT_EXTRA_SHOULDER, BoneRole.RIGHT_SHOULDER, BoneRole.CHEST, BoneRole.HIPS);
        setFallback(BoneRole.LEFT_EXTRA_UPPER_ARM, BoneRole.LEFT_UPPER_ARM, BoneRole.CHEST, BoneRole.HIPS);
        setFallback(BoneRole.LEFT_EXTRA_LOWER_ARM, BoneRole.LEFT_LOWER_ARM, BoneRole.LEFT_UPPER_ARM, BoneRole.HIPS);
        setFallback(BoneRole.LEFT_EXTRA_HAND, BoneRole.LEFT_HAND, BoneRole.LEFT_LOWER_ARM, BoneRole.HIPS);
        setFallback(BoneRole.RIGHT_EXTRA_UPPER_ARM, BoneRole.RIGHT_UPPER_ARM, BoneRole.CHEST, BoneRole.HIPS);
        setFallback(BoneRole.RIGHT_EXTRA_LOWER_ARM, BoneRole.RIGHT_LOWER_ARM, BoneRole.RIGHT_UPPER_ARM, BoneRole.HIPS);
        setFallback(BoneRole.RIGHT_EXTRA_HAND, BoneRole.RIGHT_HAND, BoneRole.RIGHT_LOWER_ARM, BoneRole.HIPS);
    }

    private static void setFallback(BoneRole role, BoneRole... chain) {
        ROLE_FALLBACKS[role.ordinal()] = chain;
    }

    /**
     * Computes rest-pose inverse bind matrices ({@code M_bind^-1 = T(-pivot)}) for every bone in a
     * rig descriptor.
     */
    public static Matrix4f[] computeInverseBindMatrices(RigDescriptor rig) {
        int count = rig.boneCount();
        Matrix4f[] invBinds = new Matrix4f[count];
        for (int i = 0; i < count; i++) {
            float px = rig.pivots()[i * 3];
            float py = rig.pivots()[i * 3 + 1];
            float pz = rig.pivots()[i * 3 + 2];
            invBinds[i] = new Matrix4f().translation(
                    sanitize(px, 0.0f) == 0.0f ? 0.0f : -sanitize(px, 0.0f),
                    sanitize(py, 0.0f) == 0.0f ? 0.0f : -sanitize(py, 0.0f),
                    sanitize(pz, 0.0f) == 0.0f ? 0.0f : -sanitize(pz, 0.0f)
            );
        }
        return invBinds;
    }

    /**
     * Computes canonical rest limb lengths indexed by {@link BoneRole#ordinal()} for diagnostics and
     * caching on {@link FbxWearableAsset}.
     */
    public static float[] computeRestLimbLengths(RigDescriptor rig) {
        float[] lengths = new float[BoneRole.COUNT];
        for (BoneRole role : BoneRole.VALUES) {
            BoneRole child = primaryChildRole(role);
            if (child != null) {
                float len = rig.segmentLength(role, child);
                lengths[role.ordinal()] = len > 0.0f ? len : 0.0f;
            }
        }
        return lengths;
    }

    /**
     * Retargets every bone of {@code sourceWearable} onto the live {@code targetAvatar} pose.
     *
     * @param sourceWearable       wearable rest skeleton
     * @param targetAvatar         player's live FBX avatar skeleton (may be {@code null} for vanilla players)
     * @param targetPoseMatrices   live {@code SkinPose.matrices} ({@code >= targetAvatar.boneCount() * 12} floats)
     * @param outWearableMatrices  output buffer ({@code >= sourceWearable.boneCount() * 12} floats)
     * @return {@code true} if retargeting succeeded, or {@code false} if the player is a non-FBX
     *         vanilla player (caller should let vanilla fallback armor layers draw instead)
     */
    public static boolean retarget(
            @Nullable RigDescriptor sourceWearable,
            @Nullable RigDescriptor targetAvatar,
            @Nullable float[] targetPoseMatrices,
            @Nullable float[] outWearableMatrices
    ) {
        if (sourceWearable == null
                || targetAvatar == null
                || targetPoseMatrices == null
                || outWearableMatrices == null) {
            return false;
        }
        int srcCount = sourceWearable.boneCount();
        int tgtCount = targetAvatar.boneCount();
        if (srcCount <= 0 || tgtCount <= 0) {
            return false;
        }
        if (targetPoseMatrices.length < tgtCount * FLOATS_PER_MATRIX
                || outWearableMatrices.length < srcCount * FLOATS_PER_MATRIX) {
            return false;
        }

        RetargetWorkspace ws = workspace();
        RetargetPlan plan = getOrBuildPlan(sourceWearable, targetAvatar, ws);
        Matrix4f targetMat = ws.targetMat;
        Matrix4f retargetMat = ws.retargetMat;

        // Steady-state O(srcCount) pass: zero allocations, zero sqrts, zero rig analysis
        int[] srcToTarget = plan.srcToTarget;
        boolean[] exactCopy = plan.exactCopy;
        float[] boneScale = plan.boneScale;
        Quaternionf[] boneAlign = plan.boneAlign;
        float[] srcPivots = plan.srcAnchorPivots;
        float[] tgtPivots = plan.tgtAnchorPivots;

        for (int wb = 0; wb < srcCount; wb++) {
            int tb = srcToTarget[wb];
            if (tb < 0 || tb >= tgtCount) {
                writeIdentity(outWearableMatrices, wb * FLOATS_PER_MATRIX);
                continue;
            }
            if (exactCopy[wb]) {
                copySanitizedMatrix(targetPoseMatrices, tb * FLOATS_PER_MATRIX, outWearableMatrices, wb * FLOATS_PER_MATRIX);
                continue;
            }
            if (!readMatrix4f(targetPoseMatrices, tb * FLOATS_PER_MATRIX, targetMat)) {
                writeIdentity(outWearableMatrices, wb * FLOATS_PER_MATRIX);
                continue;
            }

            int po = wb * 3;
            retargetMat.set(targetMat).translate(tgtPivots[po], tgtPivots[po + 1], tgtPivots[po + 2]);
            Quaternionf align = boneAlign[wb];
            if (align != null) {
                retargetMat.rotate(align);
            }
            retargetMat.scale(boneScale[wb]).translate(-srcPivots[po], -srcPivots[po + 1], -srcPivots[po + 2]);

            writeSanitizedMatrix4f(retargetMat, outWearableMatrices, wb * FLOATS_PER_MATRIX);
        }

        return true;
    }

    private static RetargetPlan getOrBuildPlan(
            RigDescriptor sourceWearable,
            RigDescriptor targetAvatar,
            RetargetWorkspace ws
    ) {
        int gen = PLAN_CACHE_GEN.get();
        RetargetPlan fast = ws.fastCache.get(sourceWearable, targetAvatar, gen);
        if (fast != null) {
            return fast;
        }

        synchronized (PLAN_CACHE) {
            Map<RigDescriptor, RetargetPlan> inner = PLAN_CACHE.get(targetAvatar);
            if (inner != null) {
                RetargetPlan existing = inner.get(sourceWearable);
                if (existing != null) {
                    ws.fastCache.put(sourceWearable, targetAvatar, existing, gen);
                    return existing;
                }
            }
        }

        RetargetPlan built = buildPlan(sourceWearable, targetAvatar, ws);

        RetargetPlan winner;
        synchronized (PLAN_CACHE) {
            Map<RigDescriptor, RetargetPlan> inner = PLAN_CACHE.computeIfAbsent(targetAvatar, k -> new WeakHashMap<>());
            RetargetPlan raced = inner.putIfAbsent(sourceWearable, built);
            winner = raced != null ? raced : built;
        }
        ws.fastCache.put(sourceWearable, targetAvatar, winner, PLAN_CACHE_GEN.get());
        return winner;
    }

    private static RetargetPlan buildPlan(
            RigDescriptor sourceWearable,
            RigDescriptor targetAvatar,
            RetargetWorkspace ws
    ) {
        int srcCount = sourceWearable.boneCount();
        int tgtCount = targetAvatar.boneCount();
        ws.ensureBoneCapacity(srcCount);
        ws.normalizedTargetRig = null;

        BoneRole[] srcBoneRole = ws.srcBoneRole;
        fillBoneToRole(sourceWearable, srcBoneRole);

        float globalScale = computeGlobalScale(sourceWearable, targetAvatar, ws.ratios, ws.sharedRoles);
        boolean proportionalRig = isProportionalRig(sourceWearable, targetAvatar, globalScale, ws);

        float[] roleScales = ws.roleScales;
        Quaternionf[] roleAligns = ws.roleAligns;
        if (proportionalRig) {
            Arrays.fill(roleScales, globalScale);
        } else {
            computePerRoleScalesAndAlignments(sourceWearable, targetAvatar, globalScale, roleScales, roleAligns, ws);
        }

        int[] srcToTarget = ws.srcToTarget;
        boolean[] directAnchor = ws.directAnchor;
        int[] anchorSrcBone = ws.anchorSrcBone;
        int[] anchorTgtBone = ws.anchorTgtBone;
        BoneRole[] effectiveRole = ws.effectiveRole;

        int fallbackRootTgt = resolveFallbackRoot(targetAvatar);

        // Pass 1: direct role matches (including role fallback chains)
        for (int wb = 0; wb < srcCount; wb++) {
            BoneRole role = srcBoneRole[wb];
            if (role != null) {
                int exact = targetAvatar.bone(role);
                if (exact >= 0) {
                    srcToTarget[wb] = exact;
                    directAnchor[wb] = true;
                    anchorSrcBone[wb] = wb;
                    anchorTgtBone[wb] = exact;
                    effectiveRole[wb] = role;
                } else {
                    int fb = resolveRoleFallback(targetAvatar, role, fallbackRootTgt);
                    srcToTarget[wb] = fb;
                    directAnchor[wb] = false;
                    effectiveRole[wb] = findRoleOfBone(targetAvatar, fb);
                    anchorSrcBone[wb] = wb;
                    anchorTgtBone[wb] = fb;
                }
            }
        }

        // Pass 2: non-role bones (fingers, toes, sub-bones, root)
        for (int wb = 0; wb < srcCount; wb++) {
            if (srcToTarget[wb] >= 0) {
                continue;
            }
            BoneRole nearestRole = findNearestAncestorRole(sourceWearable, srcBoneRole, wb);
            int namedOrFingerMatch = findMatchingSubBone(sourceWearable, targetAvatar, wb, nearestRole, globalScale, ws);
            if (namedOrFingerMatch >= 0) {
                srcToTarget[wb] = namedOrFingerMatch;
                directAnchor[wb] = true;
                anchorSrcBone[wb] = wb;
                anchorTgtBone[wb] = namedOrFingerMatch;
                effectiveRole[wb] = nearestRole;
                continue;
            }

            int anc = findNearestDirectMappedAncestor(sourceWearable, srcToTarget, directAnchor, wb);
            if (anc >= 0) {
                srcToTarget[wb] = srcToTarget[anc];
                directAnchor[wb] = false;
                anchorSrcBone[wb] = anchorSrcBone[anc];
                anchorTgtBone[wb] = anchorTgtBone[anc];
                effectiveRole[wb] = effectiveRole[anc];
            } else {
                srcToTarget[wb] = fallbackRootTgt;
                directAnchor[wb] = false;
                int srcRef = resolveFallbackRoot(sourceWearable);
                anchorSrcBone[wb] = srcRef >= 0 ? srcRef : wb;
                anchorTgtBone[wb] = fallbackRootTgt;
                effectiveRole[wb] = findRoleOfBone(targetAvatar, fallbackRootTgt);
            }
        }

        for (int wb = 0; wb < srcCount; wb++) {
            if (!directAnchor[wb] && srcBoneRole[wb] != null) {
                int anc = findNearestDirectMappedAncestor(sourceWearable, srcToTarget, directAnchor, wb);
                if (anc >= 0 && srcToTarget[anc] == srcToTarget[wb]) {
                    anchorSrcBone[wb] = anchorSrcBone[anc];
                    anchorTgtBone[wb] = anchorTgtBone[anc];
                }
            }
        }

        int[] planTarget = Arrays.copyOf(srcToTarget, srcCount);
        boolean[] planExact = new boolean[srcCount];
        float[] planScale = new float[srcCount];
        Quaternionf[] planAlign = new Quaternionf[srcCount];
        float[] planSrcPivots = new float[srcCount * 3];
        float[] planTgtPivots = new float[srcCount * 3];

        Vector3f srcPivot = ws.vA;
        Vector3f tgtPivot = ws.vB;
        for (int wb = 0; wb < srcCount; wb++) {
            int tb = planTarget[wb];
            if (tb < 0 || tb >= tgtCount) {
                planTarget[wb] = -1;
                planScale[wb] = 1.0f;
                continue;
            }
            sourceWearable.pivot(anchorSrcBone[wb], srcPivot);
            targetAvatar.pivot(anchorTgtBone[wb], tgtPivot);
            int po = wb * 3;
            planSrcPivots[po] = srcPivot.x;
            planSrcPivots[po + 1] = srcPivot.y;
            planSrcPivots[po + 2] = srcPivot.z;
            planTgtPivots[po] = tgtPivot.x;
            planTgtPivots[po + 1] = tgtPivot.y;
            planTgtPivots[po + 2] = tgtPivot.z;

            BoneRole role = effectiveRole[wb];
            float scale = role != null ? roleScales[role.ordinal()] : globalScale;
            Quaternionf align = (!proportionalRig && role != null) ? roleAligns[role.ordinal()] : null;
            planScale[wb] = scale;
            if (align != null) {
                planAlign[wb] = new Quaternionf(align);
            }
            planExact[wb] = align == null
                    && Math.abs(scale - 1.0f) <= EXACT_MATCH_EPS
                    && Math.abs(tgtPivot.x - srcPivot.x) <= EXACT_MATCH_EPS
                    && Math.abs(tgtPivot.y - srcPivot.y) <= EXACT_MATCH_EPS
                    && Math.abs(tgtPivot.z - srcPivot.z) <= EXACT_MATCH_EPS;
        }

        return new RetargetPlan(srcCount, planTarget, planExact, planScale, planAlign, planSrcPivots, planTgtPivots);
    }

    /**
     * Convenience overload allocating and returning a fresh matrix array, or {@code null} when the
     * target is a non-FBX vanilla player.
     */
    public static @Nullable float[] retarget(
            @Nullable RigDescriptor sourceWearable,
            @Nullable RigDescriptor targetAvatar,
            @Nullable float[] targetPoseMatrices
    ) {
        if (sourceWearable == null || sourceWearable.boneCount() <= 0) {
            return null;
        }
        float[] out = new float[sourceWearable.boneCount() * FLOATS_PER_MATRIX];
        return retarget(sourceWearable, targetAvatar, targetPoseMatrices, out) ? out : null;
    }

    /**
     * Computes the global target-to-source uniform scale ratio using shared canonical bone pairs.
     */
    public static float computeGlobalScale(RigDescriptor source, RigDescriptor target) {
        RetargetWorkspace ws = workspace();
        return computeGlobalScale(source, target, ws.ratios, ws.sharedRoles);
    }

    private static float computeGlobalScale(RigDescriptor source, RigDescriptor target, float[] ratios, int[] sharedRoles) {
        int count = 0;
        for (BoneRole[] pair : GLOBAL_SCALE_PAIRS) {
            float srcLen = source.segmentLength(pair[0], pair[1]);
            float tgtLen = target.segmentLength(pair[0], pair[1]);
            if (srcLen > MIN_SEGMENT_LEN && tgtLen > MIN_SEGMENT_LEN) {
                float r = tgtLen / srcLen;
                if (Float.isFinite(r) && r > 0.0f) {
                    ratios[count++] = clampScale(r);
                }
            }
        }
        if (count == 0) {
            // Fallback: check any pair of shared roles if none of the canonical pairs were present
            return computeAnySharedPairScale(source, target, sharedRoles);
        }
        // Median is robust to single outlier limb proportions (e.g. long ears/legs)
        Arrays.sort(ratios, 0, count);
        if ((count & 1) == 1) {
            return ratios[count / 2];
        }
        return 0.5f * (ratios[count / 2 - 1] + ratios[count / 2]);
    }

    private static float computeAnySharedPairScale(RigDescriptor source, RigDescriptor target, int[] sharedRoles) {
        int n = 0;
        for (int i = 0; i < BoneRole.COUNT; i++) {
            BoneRole r = BoneRole.VALUES[i];
            if (source.has(r) && target.has(r)) {
                sharedRoles[n++] = i;
            }
        }
        if (n < 2) {
            return 1.0f;
        }
        float sum = 0.0f;
        int pairs = 0;
        for (int i = 0; i < n; i++) {
            BoneRole ra = BoneRole.VALUES[sharedRoles[i]];
            for (int j = i + 1; j < n; j++) {
                BoneRole rb = BoneRole.VALUES[sharedRoles[j]];
                float sl = source.segmentLength(ra, rb);
                float tl = target.segmentLength(ra, rb);
                if (sl > MIN_SEGMENT_LEN && tl > MIN_SEGMENT_LEN) {
                    sum += clampScale(tl / sl);
                    pairs++;
                }
            }
        }
        return pairs > 0 ? clampScale(sum / pairs) : 1.0f;
    }

    /**
     * Checks whether all shared role pivot offsets in {@code target} match
     * {@code globalScale * source} within {@value #PROPORTIONAL_TOLERANCE}.
     */
    public static boolean isProportionalRig(RigDescriptor source, RigDescriptor target, float globalScale) {
        return isProportionalRig(source, target, globalScale, workspace());
    }

    private static boolean isProportionalRig(
            RigDescriptor source,
            RigDescriptor target,
            float globalScale,
            RetargetWorkspace ws
    ) {
        int[] shared = ws.sharedRoles;
        int n = 0;
        for (int i = 0; i < BoneRole.COUNT; i++) {
            BoneRole role = BoneRole.VALUES[i];
            if (source.has(role) && target.has(role)) {
                shared[n++] = i;
            }
        }
        if (n < 2) {
            return true;
        }
        Vector3f sa = ws.vA;
        Vector3f sb = ws.vB;
        Vector3f ta = ws.vC;
        Vector3f tb = ws.vD;
        for (int i = 0; i < n; i++) {
            BoneRole ra = BoneRole.VALUES[shared[i]];
            source.pivot(source.bone(ra), sa);
            target.pivot(target.bone(ra), ta);
            for (int j = i + 1; j < n; j++) {
                BoneRole rb = BoneRole.VALUES[shared[j]];
                source.pivot(source.bone(rb), sb);
                target.pivot(target.bone(rb), tb);
                float sdx = (sb.x - sa.x) * globalScale;
                float sdy = (sb.y - sa.y) * globalScale;
                float sdz = (sb.z - sa.z) * globalScale;
                float tdx = tb.x - ta.x;
                float tdy = tb.y - ta.y;
                float tdz = tb.z - ta.z;
                float distT = (float) Math.sqrt(tdx * tdx + tdy * tdy + tdz * tdz);
                float ex = tdx - sdx;
                float ey = tdy - sdy;
                float ez = tdz - sdz;
                float err = (float) Math.sqrt(ex * ex + ey * ey + ez * ez);
                if (err > PROPORTIONAL_TOLERANCE * Math.max(0.25f, distT)) {
                    return false;
                }
            }
        }
        return true;
    }

    private static void computePerRoleScalesAndAlignments(
            RigDescriptor source,
            RigDescriptor target,
            float globalScale,
            float[] roleScales,
            Quaternionf[] roleAligns,
            RetargetWorkspace ws
    ) {
        Arrays.fill(roleScales, globalScale);

        // Compute direct limb/trunk segment ratios
        float shoulderWidthRatio = ratioOrDefault(source, target, BoneRole.LEFT_UPPER_ARM, BoneRole.RIGHT_UPPER_ARM, globalScale);
        float hipWidthRatio = ratioOrDefault(source, target, BoneRole.LEFT_UPPER_LEG, BoneRole.RIGHT_UPPER_LEG, globalScale);

        float lUpperArm = ratioOrDefault(source, target, BoneRole.LEFT_UPPER_ARM, BoneRole.LEFT_LOWER_ARM, globalScale);
        float lLowerArm = ratioOrDefault(source, target, BoneRole.LEFT_LOWER_ARM, BoneRole.LEFT_HAND, lUpperArm);
        float rUpperArm = ratioOrDefault(source, target, BoneRole.RIGHT_UPPER_ARM, BoneRole.RIGHT_LOWER_ARM, globalScale);
        float rLowerArm = ratioOrDefault(source, target, BoneRole.RIGHT_LOWER_ARM, BoneRole.RIGHT_HAND, rUpperArm);

        float lUpperLeg = ratioOrDefault(source, target, BoneRole.LEFT_UPPER_LEG, BoneRole.LEFT_LOWER_LEG, globalScale);
        float lLowerLeg = ratioOrDefault(source, target, BoneRole.LEFT_LOWER_LEG, BoneRole.LEFT_FOOT, lUpperLeg);
        float rUpperLeg = ratioOrDefault(source, target, BoneRole.RIGHT_UPPER_LEG, BoneRole.RIGHT_LOWER_LEG, globalScale);
        float rLowerLeg = ratioOrDefault(source, target, BoneRole.RIGHT_LOWER_LEG, BoneRole.RIGHT_FOOT, rUpperLeg);

        float hipsSeg = ratioOrDefault(source, target, BoneRole.HIPS, BoneRole.SPINE,
                ratioOrDefault(source, target, BoneRole.HIPS, BoneRole.CHEST, globalScale));
        float spineSeg = ratioOrDefault(source, target, BoneRole.SPINE, BoneRole.CHEST,
                ratioOrDefault(source, target, BoneRole.SPINE, BoneRole.NECK, globalScale));
        float chestSeg = ratioOrDefault(source, target, BoneRole.CHEST, BoneRole.NECK, spineSeg);
        float neckSeg = ratioOrDefault(source, target, BoneRole.NECK, BoneRole.HEAD, globalScale);

        roleScales[BoneRole.HIPS.ordinal()] = blendClamped(hipsSeg, hipWidthRatio, 0.45f, globalScale);
        roleScales[BoneRole.SPINE.ordinal()] = blendClamped(spineSeg, globalScale, 0.30f, globalScale);
        roleScales[BoneRole.CHEST.ordinal()] = blendClamped(chestSeg, shoulderWidthRatio, 0.50f, globalScale);
        roleScales[BoneRole.NECK.ordinal()] = blendClamped(neckSeg, globalScale, 0.60f, globalScale);
        roleScales[BoneRole.HEAD.ordinal()] = blendClamped(neckSeg, globalScale, 0.70f, globalScale);
        roleScales[BoneRole.LEFT_EYE.ordinal()] = roleScales[BoneRole.HEAD.ordinal()];
        roleScales[BoneRole.RIGHT_EYE.ordinal()] = roleScales[BoneRole.HEAD.ordinal()];

        roleScales[BoneRole.LEFT_SHOULDER.ordinal()] = blendClamped(
                ratioOrDefault(source, target, BoneRole.LEFT_SHOULDER, BoneRole.LEFT_UPPER_ARM, shoulderWidthRatio),
                shoulderWidthRatio, 0.50f, globalScale);
        roleScales[BoneRole.RIGHT_SHOULDER.ordinal()] = blendClamped(
                ratioOrDefault(source, target, BoneRole.RIGHT_SHOULDER, BoneRole.RIGHT_UPPER_ARM, shoulderWidthRatio),
                shoulderWidthRatio, 0.50f, globalScale);

        roleScales[BoneRole.LEFT_UPPER_ARM.ordinal()] = clampRelative(lUpperArm, globalScale);
        roleScales[BoneRole.LEFT_LOWER_ARM.ordinal()] = clampRelative(lLowerArm, globalScale);
        roleScales[BoneRole.LEFT_HAND.ordinal()] = blendClamped(lLowerArm, globalScale, 0.35f, globalScale);

        roleScales[BoneRole.RIGHT_UPPER_ARM.ordinal()] = clampRelative(rUpperArm, globalScale);
        roleScales[BoneRole.RIGHT_LOWER_ARM.ordinal()] = clampRelative(rLowerArm, globalScale);
        roleScales[BoneRole.RIGHT_HAND.ordinal()] = blendClamped(rLowerArm, globalScale, 0.35f, globalScale);

        roleScales[BoneRole.LEFT_UPPER_LEG.ordinal()] = clampRelative(lUpperLeg, globalScale);
        roleScales[BoneRole.LEFT_LOWER_LEG.ordinal()] = clampRelative(lLowerLeg, globalScale);
        roleScales[BoneRole.LEFT_FOOT.ordinal()] = blendClamped(lLowerLeg, globalScale, 0.35f, globalScale);

        roleScales[BoneRole.RIGHT_UPPER_LEG.ordinal()] = clampRelative(rUpperLeg, globalScale);
        roleScales[BoneRole.RIGHT_LOWER_LEG.ordinal()] = clampRelative(rLowerLeg, globalScale);
        roleScales[BoneRole.RIGHT_FOOT.ordinal()] = blendClamped(rLowerLeg, globalScale, 0.35f, globalScale);

        // Minimal rest-pose swing alignment for limbs (handles T-pose vs A-pose avatars cleanly)
        computeLimbAlignment(source, target, BoneRole.LEFT_UPPER_ARM, BoneRole.LEFT_LOWER_ARM, roleAligns, ws);
        computeLimbAlignment(source, target, BoneRole.LEFT_LOWER_ARM, BoneRole.LEFT_HAND, roleAligns, ws);
        computeLimbAlignment(source, target, BoneRole.RIGHT_UPPER_ARM, BoneRole.RIGHT_LOWER_ARM, roleAligns, ws);
        computeLimbAlignment(source, target, BoneRole.RIGHT_LOWER_ARM, BoneRole.RIGHT_HAND, roleAligns, ws);
        computeLimbAlignment(source, target, BoneRole.LEFT_UPPER_LEG, BoneRole.LEFT_LOWER_LEG, roleAligns, ws);
        computeLimbAlignment(source, target, BoneRole.LEFT_LOWER_LEG, BoneRole.LEFT_FOOT, roleAligns, ws);
        computeLimbAlignment(source, target, BoneRole.RIGHT_UPPER_LEG, BoneRole.RIGHT_LOWER_LEG, roleAligns, ws);
        computeLimbAlignment(source, target, BoneRole.RIGHT_LOWER_LEG, BoneRole.RIGHT_FOOT, roleAligns, ws);
    }

    private static void computeLimbAlignment(
            RigDescriptor source,
            RigDescriptor target,
            BoneRole start,
            BoneRole end,
            Quaternionf[] roleAligns,
            RetargetWorkspace ws
    ) {
        int s0 = source.bone(start);
        int s1 = source.bone(end);
        int t0 = target.bone(start);
        int t1 = target.bone(end);
        if (s0 < 0 || s1 < 0 || t0 < 0 || t1 < 0) {
            return;
        }
        Vector3f dirS = ws.vA.set(
                source.pivots()[s1 * 3] - source.pivots()[s0 * 3],
                source.pivots()[s1 * 3 + 1] - source.pivots()[s0 * 3 + 1],
                source.pivots()[s1 * 3 + 2] - source.pivots()[s0 * 3 + 2]
        );
        Vector3f dirT = ws.vB.set(
                target.pivots()[t1 * 3] - target.pivots()[t0 * 3],
                target.pivots()[t1 * 3 + 1] - target.pivots()[t0 * 3 + 1],
                target.pivots()[t1 * 3 + 2] - target.pivots()[t0 * 3 + 2]
        );
        float lenS = dirS.length();
        float lenT = dirT.length();
        if (lenS < 0.02f || lenT < 0.02f || !Float.isFinite(lenS) || !Float.isFinite(lenT)) {
            return;
        }
        dirS.div(lenS);
        dirT.div(lenT);
        float dot = dirS.dot(dirT);
        // Only align meaningful moderate rest-pose differences (between ~0.3 deg and ~75 deg)
        if (dot > 0.25f && dot < 0.999985f) {
            Quaternionf q = ws.alignPool[start.ordinal()].identity().rotationTo(dirS, dirT);
            if (Float.isFinite(q.x) && Float.isFinite(q.y) && Float.isFinite(q.z) && Float.isFinite(q.w)) {
                roleAligns[start.ordinal()] = q;
            }
        }
    }

    private static @Nullable BoneRole primaryChildRole(BoneRole role) {
        return switch (role) {
            case HIPS -> BoneRole.SPINE;
            case SPINE -> BoneRole.CHEST;
            case CHEST -> BoneRole.NECK;
            case NECK -> BoneRole.HEAD;
            case LEFT_SHOULDER -> BoneRole.LEFT_UPPER_ARM;
            case RIGHT_SHOULDER -> BoneRole.RIGHT_UPPER_ARM;
            case LEFT_UPPER_ARM -> BoneRole.LEFT_LOWER_ARM;
            case LEFT_LOWER_ARM -> BoneRole.LEFT_HAND;
            case RIGHT_UPPER_ARM -> BoneRole.RIGHT_LOWER_ARM;
            case RIGHT_LOWER_ARM -> BoneRole.RIGHT_HAND;
            case LEFT_UPPER_LEG -> BoneRole.LEFT_LOWER_LEG;
            case LEFT_LOWER_LEG -> BoneRole.LEFT_FOOT;
            case RIGHT_UPPER_LEG -> BoneRole.RIGHT_LOWER_LEG;
            case RIGHT_LOWER_LEG -> BoneRole.RIGHT_FOOT;
            default -> null;
        };
    }

    private static float ratioOrDefault(RigDescriptor src, RigDescriptor tgt, BoneRole a, BoneRole b, float fallback) {
        float sl = src.segmentLength(a, b);
        float tl = tgt.segmentLength(a, b);
        if (sl <= MIN_SEGMENT_LEN || tl <= MIN_SEGMENT_LEN) {
            return fallback;
        }
        float r = tl / sl;
        return Float.isFinite(r) ? clampScale(r) : fallback;
    }

    private static float blendClamped(float primary, float secondary, float secondaryWeight, float globalScale) {
        float blended = primary * (1.0f - secondaryWeight) + secondary * secondaryWeight;
        return clampRelative(blended, globalScale);
    }

    private static float clampRelative(float value, float globalScale) {
        float lo = Math.max(MIN_SCALE_RATIO, globalScale * 0.45f);
        float hi = Math.min(MAX_SCALE_RATIO, globalScale * 2.25f);
        if (!Float.isFinite(value)) {
            return globalScale;
        }
        return Math.max(lo, Math.min(hi, value));
    }

    private static float clampScale(float s) {
        if (!Float.isFinite(s) || s <= 0.0f) {
            return 1.0f;
        }
        return Math.max(MIN_SCALE_RATIO, Math.min(MAX_SCALE_RATIO, s));
    }

    private static void fillBoneToRole(RigDescriptor rig, BoneRole[] out) {
        int count = rig.boneCount();
        for (BoneRole role : BoneRole.VALUES) {
            int b = rig.bone(role);
            if (b >= 0 && b < count && out[b] == null) {
                out[b] = role;
            }
        }
    }

    private static @Nullable BoneRole findRoleOfBone(RigDescriptor rig, int boneIndex) {
        if (boneIndex < 0) {
            return null;
        }
        for (BoneRole role : BoneRole.VALUES) {
            if (rig.bone(role) == boneIndex) {
                return role;
            }
        }
        return null;
    }

    private static int resolveFallbackRoot(RigDescriptor rig) {
        for (BoneRole r : FALLBACK_ROOT_ORDER) {
            int b = rig.bone(r);
            if (b >= 0) {
                return b;
            }
        }
        return rig.boneCount() > 0 ? 0 : -1;
    }

    private static int resolveRoleFallback(RigDescriptor target, BoneRole missingRole, int fallbackRoot) {
        BoneRole[] chain = ROLE_FALLBACKS[missingRole.ordinal()];
        if (chain != null) {
            for (BoneRole candidate : chain) {
                int b = target.bone(candidate);
                if (b >= 0) {
                    return b;
                }
            }
        }
        return fallbackRoot;
    }

    private static @Nullable BoneRole findNearestAncestorRole(RigDescriptor rig, BoneRole[] boneToRole, int bone) {
        int cur = rig.parents()[bone];
        int guard = rig.boneCount();
        while (cur >= 0 && cur < rig.boneCount() && guard-- > 0) {
            if (boneToRole[cur] != null) {
                return boneToRole[cur];
            }
            cur = rig.parents()[cur];
        }
        return null;
    }

    private static int findNearestDirectMappedAncestor(
            RigDescriptor rig,
            int[] srcToTarget,
            boolean[] directAnchor,
            int bone
    ) {
        int cur = rig.parents()[bone];
        int guard = rig.boneCount();
        int anyMapped = -1;
        while (cur >= 0 && cur < rig.boneCount() && guard-- > 0) {
            if (srcToTarget[cur] >= 0) {
                if (directAnchor[cur]) {
                    return cur;
                }
                if (anyMapped < 0) {
                    anyMapped = cur;
                }
            }
            cur = rig.parents()[cur];
        }
        return anyMapped;
    }

    /**
     * Attempts to match non-role sub-bones (such as Callie's finger bones for gloves) by exact
     * normalized bone name or finger spatial proximity under the same hand role.
     */
    private static int findMatchingSubBone(
            RigDescriptor source,
            RigDescriptor target,
            int srcBone,
            @Nullable BoneRole nearestRole,
            float globalScale,
            RetargetWorkspace ws
    ) {
        // 1. Exact bone name match (when both rigs expose names; target names normalized once per buildPlan)
        String srcName = source.name(srcBone);
        if (srcName != null && !srcName.isEmpty() && target.boneNames() != null) {
            if (ws.normalizedTargetRig != target) {
                int tgtCount = target.boneCount();
                if (ws.normalizedTargetNames.length < tgtCount) {
                    ws.normalizedTargetNames = new String[tgtCount];
                }
                for (int tb = 0; tb < tgtCount; tb++) {
                    String tn = target.name(tb);
                    ws.normalizedTargetNames[tb] = (tn != null && !tn.isEmpty()) ? normalizeBoneName(tn) : null;
                }
                ws.normalizedTargetRig = target;
            }
            String norm = normalizeBoneName(srcName);
            int tgtCount = target.boneCount();
            for (int tb = 0; tb < tgtCount; tb++) {
                String tgtNorm = ws.normalizedTargetNames[tb];
                if (tgtNorm != null && tgtNorm.equals(norm)) {
                    return tb;
                }
            }
        }

        // 2. Finger/thumb spatial match under LEFT_HAND / RIGHT_HAND (works even without bone names)
        byte kind = source.kind(srcBone);
        if ((kind == KIND_FINGER || kind == KIND_THUMB)
                && (nearestRole == BoneRole.LEFT_HAND || nearestRole == BoneRole.RIGHT_HAND)) {
            int srcHand = source.bone(nearestRole);
            int tgtHand = target.bone(nearestRole);
            if (srcHand >= 0 && tgtHand >= 0) {
                float sdx = (source.pivots()[srcBone * 3] - source.pivots()[srcHand * 3]) * globalScale;
                float sdy = (source.pivots()[srcBone * 3 + 1] - source.pivots()[srcHand * 3 + 1]) * globalScale;
                float sdz = (source.pivots()[srcBone * 3 + 2] - source.pivots()[srcHand * 3 + 2]) * globalScale;
                int srcDepth = depthBelow(source, srcBone, srcHand);

                int best = -1;
                float bestDistSq = 0.04f * 0.04f * globalScale * globalScale;
                for (int tb = 0; tb < target.boneCount(); tb++) {
                    if (target.kind(tb) != kind) {
                        continue;
                    }
                    if (depthBelow(target, tb, tgtHand) != srcDepth) {
                        continue;
                    }
                    float tdx = target.pivots()[tb * 3] - target.pivots()[tgtHand * 3];
                    float tdy = target.pivots()[tb * 3 + 1] - target.pivots()[tgtHand * 3 + 1];
                    float tdz = target.pivots()[tb * 3 + 2] - target.pivots()[tgtHand * 3 + 2];
                    float ex = tdx - sdx;
                    float ey = tdy - sdy;
                    float ez = tdz - sdz;
                    float d2 = ex * ex + ey * ey + ez * ez;
                    if (d2 < bestDistSq) {
                        bestDistSq = d2;
                        best = tb;
                    }
                }
                return best;
            }
        }
        return -1;
    }

    private static int depthBelow(RigDescriptor rig, int bone, int ancestor) {
        int cur = bone;
        int depth = 0;
        int guard = rig.boneCount();
        while (cur >= 0 && cur < rig.boneCount() && guard-- > 0) {
            if (cur == ancestor) {
                return depth;
            }
            cur = rig.parents()[cur];
            depth++;
        }
        return -1;
    }

    private static String normalizeBoneName(String name) {
        return name.trim().toLowerCase(Locale.ROOT).replace(' ', '_').replace('-', '_');
    }

    /** Reads a packed 12-float column-major 3x4 affine matrix into a JOML {@link Matrix4f}. */
    public static boolean readMatrix4f(float[] matrices12, int offset, Matrix4f dest) {
        for (int i = 0; i < FLOATS_PER_MATRIX; i++) {
            if (!Float.isFinite(matrices12[offset + i])) {
                return false;
            }
        }
        dest.set(
                matrices12[offset],      matrices12[offset + 1],  matrices12[offset + 2],  0.0f,
                matrices12[offset + 3],  matrices12[offset + 4],  matrices12[offset + 5],  0.0f,
                matrices12[offset + 6],  matrices12[offset + 7],  matrices12[offset + 8],  0.0f,
                matrices12[offset + 9],  matrices12[offset + 10], matrices12[offset + 11], 1.0f
        );
        return true;
    }

    /** Stores a JOML {@link Matrix4f} into {@code out[offset..offset+11]} with NaN/Inf sanitization. */
    public static void writeSanitizedMatrix4f(Matrix4f mat, float[] out, int offset) {
        float m00 = mat.m00(), m01 = mat.m01(), m02 = mat.m02();
        float m10 = mat.m10(), m11 = mat.m11(), m12 = mat.m12();
        float m20 = mat.m20(), m21 = mat.m21(), m22 = mat.m22();
        float m30 = mat.m30(), m31 = mat.m31(), m32 = mat.m32();
        if (!Float.isFinite(m00) || !Float.isFinite(m01) || !Float.isFinite(m02)
                || !Float.isFinite(m10) || !Float.isFinite(m11) || !Float.isFinite(m12)
                || !Float.isFinite(m20) || !Float.isFinite(m21) || !Float.isFinite(m22)
                || !Float.isFinite(m30) || !Float.isFinite(m31) || !Float.isFinite(m32)) {
            writeIdentity(out, offset);
            return;
        }
        out[offset] = m00;
        out[offset + 1] = m01;
        out[offset + 2] = m02;
        out[offset + 3] = m10;
        out[offset + 4] = m11;
        out[offset + 5] = m12;
        out[offset + 6] = m20;
        out[offset + 7] = m21;
        out[offset + 8] = m22;
        out[offset + 9] = m30;
        out[offset + 10] = m31;
        out[offset + 11] = m32;
    }

    /** Writes an identity 3x4 column-major matrix at {@code out[offset..offset+11]}. */
    public static void writeIdentity(float[] out, int offset) {
        out[offset] = 1.0f;
        out[offset + 1] = 0.0f;
        out[offset + 2] = 0.0f;
        out[offset + 3] = 0.0f;
        out[offset + 4] = 1.0f;
        out[offset + 5] = 0.0f;
        out[offset + 6] = 0.0f;
        out[offset + 7] = 0.0f;
        out[offset + 8] = 1.0f;
        out[offset + 9] = 0.0f;
        out[offset + 10] = 0.0f;
        out[offset + 11] = 0.0f;
    }

    private static void copySanitizedMatrix(float[] src, int srcOff, float[] dst, int dstOff) {
        for (int i = 0; i < FLOATS_PER_MATRIX; i++) {
            if (!Float.isFinite(src[srcOff + i])) {
                writeIdentity(dst, dstOff);
                return;
            }
        }
        System.arraycopy(src, srcOff, dst, dstOff, FLOATS_PER_MATRIX);
    }

    /**
     * Transforms a 3D point {@code (x, y, z)} by bone {@code boneIndex}'s 3x4 column-major skinning
     * matrix in {@code matrices12}.
     */
    public static Vector3f transformPoint(
            float[] matrices12,
            int boneIndex,
            float x,
            float y,
            float z,
            Vector3f dest
    ) {
        int o = boneIndex * FLOATS_PER_MATRIX;
        float tx = matrices12[o] * x + matrices12[o + 3] * y + matrices12[o + 6] * z + matrices12[o + 9];
        float ty = matrices12[o + 1] * x + matrices12[o + 4] * y + matrices12[o + 7] * z + matrices12[o + 10];
        float tz = matrices12[o + 2] * x + matrices12[o + 5] * y + matrices12[o + 8] * z + matrices12[o + 11];
        return dest.set(tx, ty, tz);
    }

    /** Returns {@code true} iff every float in the matrix array is finite (no NaN or Infinity). */
    public static boolean allFinite(float[] matrices) {
        if (matrices == null) {
            return false;
        }
        for (float v : matrices) {
            if (!Float.isFinite(v)) {
                return false;
            }
        }
        return true;
    }

    private static float sanitize(float v, float fallback) {
        return Float.isFinite(v) ? v : fallback;
    }
}
