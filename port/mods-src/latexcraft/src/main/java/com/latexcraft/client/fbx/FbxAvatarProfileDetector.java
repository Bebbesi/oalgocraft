package com.latexcraft.client.fbx;

import com.latexcraft.client.fbx.FbxRetargeter.BoneRole;
import com.latexcraft.client.fbx.FbxRetargeter.RigDescriptor;
import java.util.Arrays;
import java.util.Collections;
import java.util.Locale;
import java.util.Map;
import java.util.WeakHashMap;
import java.util.function.Supplier;
import org.jetbrains.annotations.Nullable;

/**
 * Pure-Java avatar geometry &amp; rig proportion classifier selecting {@link FbxAvatarProfile}
 * ({@link FbxAvatarProfile#HUMANOID_SLIM} vs {@link FbxAvatarProfile#DEFAULT}) directly from a
 * baked {@code SkinModel}'s rest vertices and bone hierarchy.
 *
 * <p><strong>Zero {@code dev.fbxskins.*} imports:</strong> operates purely on primitive arrays and
 * {@link RigDescriptor}, so it works identically on local and remote multiplayer players (where
 * original FBX filenames/material names are not preserved) and is 100% unit-testable without
 * Minecraft or {@code fbxskins}.
 *
 * <p><strong>Scale-invariant 4-criterion geometric fingerprint:</strong>
 * <ol>
 *   <li>{@code muzzlePastEyeP95 / eyeFwdFromHead < 1.35} (flat human face vs protruding anthro muzzle)</li>
 *   <li>{@code eyeFwdFromHead / hipsToHead > 0.098} (forward-set human eye sockets)</li>
 *   <li>{@code legLen / hipsToHead > 1.46} (slim humanoid leg-to-torso proportion)</li>
 *   <li>{@code (GROUND - avgFootY) / legLen < 0.21} (plantigrade ankle height vs digitigrade)</li>
 * </ol>
 * Classifies as {@link FbxAvatarProfile#HUMANOID_SLIM} when {@code >= 3/4} criteria match (or
 * {@code 2/2} skeletal criteria when eye bones are absent), and defaults safely to
 * {@link FbxAvatarProfile#DEFAULT} otherwise.
 *
 * <p><strong>Caching:</strong> per-{@code SkinModel} detection results are cached in a synchronized
 * {@link WeakHashMap} keyed by opaque model identity so entries auto-evict cleanly on avatar swap
 * or GC without leaking memory.
 */
public final class FbxAvatarProfileDetector {
    /** Vertex stride in baked {@code SkinModel.vertices}: {@code x, y, z, nx, ny, nz, u, v}. */
    public static final int VERTEX_FLOATS = 8;
    /** Bone-influence stride in baked {@code SkinModel.boneIndices} / {@code boneWeights}. */
    public static final int INFLUENCES = 4;
    /** Ground plane Y in baked {@code SkinModel} coordinates (matches {@code SkinModel.GROUND}). */
    public static final float SKIN_MODEL_GROUND = 1.501f;

    /** Criterion 1 threshold: lower-face P95 protrusion past eyes divided by eye forward offset. */
    public static final float MUZZLE_TO_EYE_MAX = 1.35f;
    /** Criterion 2 threshold: eye forward offset from HEAD pivot divided by HIPS->HEAD span. */
    public static final float EYE_FORWARD_TO_HIPS_HEAD_MIN = 0.098f;
    /** Criterion 3 threshold: average upper-leg-to-foot span divided by HIPS->HEAD span. */
    public static final float LEG_TO_HIPS_HEAD_MIN = 1.46f;
    /** Criterion 4 threshold: foot-pivot height above ground divided by leg length. */
    public static final float ANKLE_HEIGHT_TO_LEG_MAX = 0.21f;

    /** Facial midline lateral half-band as a fraction of {@code HIPS -> HEAD} span. */
    static final float FACIAL_MIDLINE_HALF_BAND_RATIO = 0.075f;
    /** Minimum lower-face midline vertices required to compute P95 muzzle protrusion. */
    static final int MIN_MIDLINE_FACE_VERTS = 8;

    private static final Map<Object, FbxAvatarProfile> MODEL_PROFILE_CACHE =
            Collections.synchronizedMap(new WeakHashMap<>());

    private FbxAvatarProfileDetector() {}

    /**
     * Scale-invariant head-muzzle and skeletal proportion metrics extracted from a baked avatar.
     */
    public record ProfileMetrics(
            float hipsToHead,
            float legLength,
            float legToHipsHead,
            float ankleHeightToLeg,
            float eyeFwdFromHead,
            float eyeFwdToHipsHead,
            float muzzlePastEyeP95,
            float muzzleToEyeRatio,
            boolean hasEyes,
            boolean hasMuzzleSample,
            boolean hasLegs,
            int midlineFaceVertexCount,
            int matchedCriteria,
            boolean valid
    ) {
        public static final ProfileMetrics INVALID = new ProfileMetrics(
                0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f,
                false, false, false, 0, 0, false
        );
    }

    /**
     * Measures the 4 scale-invariant geometric criteria from a baked avatar's pure-Java rest
     * buffers ({@code -Z} forward, {@code +Y} down, {@code GROUND = 1.501}).
     */
    public static ProfileMetrics measure(
            @Nullable RigDescriptor rig,
            @Nullable float[] vertices,
            @Nullable short[] boneIndices,
            @Nullable float[] boneWeights
    ) {
        if (rig == null || rig.boneCount() <= 0) {
            return ProfileMetrics.INVALID;
        }
        int headBone = rig.bone(BoneRole.HEAD);
        if (headBone < 0) {
            return ProfileMetrics.INVALID;
        }

        float hipsToHead = resolveHipsToHeadSpan(rig);
        if (!Float.isFinite(hipsToHead) || hipsToHead <= 1.0e-3f) {
            return ProfileMetrics.INVALID;
        }

        float headX = rig.pivots()[headBone * 3];
        float headY = rig.pivots()[headBone * 3 + 1];
        float headZ = rig.pivots()[headBone * 3 + 2];
        if (!Float.isFinite(headX) || !Float.isFinite(headY) || !Float.isFinite(headZ)) {
            return ProfileMetrics.INVALID;
        }

        // Skeletal criteria 3 & 4: leg-to-torso ratio and plantigrade ankle height ratio
        float leftLeg = rig.segmentLength(BoneRole.LEFT_UPPER_LEG, BoneRole.LEFT_FOOT);
        float rightLeg = rig.segmentLength(BoneRole.RIGHT_UPPER_LEG, BoneRole.RIGHT_FOOT);
        int leftFoot = rig.bone(BoneRole.LEFT_FOOT);
        int rightFoot = rig.bone(BoneRole.RIGHT_FOOT);

        float legLength = 0.0f;
        float avgFootY = Float.NaN;
        if (leftLeg > 1.0e-3f && rightLeg > 1.0e-3f) {
            legLength = 0.5f * (leftLeg + rightLeg);
            avgFootY = 0.5f * (rig.pivots()[leftFoot * 3 + 1] + rig.pivots()[rightFoot * 3 + 1]);
        } else if (leftLeg > 1.0e-3f) {
            legLength = leftLeg;
            avgFootY = rig.pivots()[leftFoot * 3 + 1];
        } else if (rightLeg > 1.0e-3f) {
            legLength = rightLeg;
            avgFootY = rig.pivots()[rightFoot * 3 + 1];
        }

        boolean hasLegs = legLength > 1.0e-3f && Float.isFinite(avgFootY);
        float legToHipsHead = hasLegs ? (legLength / hipsToHead) : 0.0f;
        float ankleHeightToLeg = hasLegs ? ((SKIN_MODEL_GROUND - avgFootY) / legLength) : 0.0f;

        // Eye criteria 1 & 2: eye forward offset + lower-face P95 protrusion past eyes
        int leftEye = rig.bone(BoneRole.LEFT_EYE);
        int rightEye = rig.bone(BoneRole.RIGHT_EYE);
        boolean hasEyes = false;
        float avgEyeY = 0.0f;
        float avgEyeZ = 0.0f;
        if (leftEye >= 0 && rightEye >= 0) {
            avgEyeY = 0.5f * (rig.pivots()[leftEye * 3 + 1] + rig.pivots()[rightEye * 3 + 1]);
            avgEyeZ = 0.5f * (rig.pivots()[leftEye * 3 + 2] + rig.pivots()[rightEye * 3 + 2]);
            hasEyes = Float.isFinite(avgEyeY) && Float.isFinite(avgEyeZ);
        } else if (leftEye >= 0) {
            avgEyeY = rig.pivots()[leftEye * 3 + 1];
            avgEyeZ = rig.pivots()[leftEye * 3 + 2];
            hasEyes = Float.isFinite(avgEyeY) && Float.isFinite(avgEyeZ);
        } else if (rightEye >= 0) {
            avgEyeY = rig.pivots()[rightEye * 3 + 1];
            avgEyeZ = rig.pivots()[rightEye * 3 + 2];
            hasEyes = Float.isFinite(avgEyeY) && Float.isFinite(avgEyeZ);
        }

        float eyeFwdFromHead = hasEyes ? (headZ - avgEyeZ) : 0.0f;
        if (hasEyes && eyeFwdFromHead <= 1.0e-4f) {
            hasEyes = false;
            eyeFwdFromHead = 0.0f;
        }
        float eyeFwdToHipsHead = hasEyes ? (eyeFwdFromHead / hipsToHead) : 0.0f;

        float muzzlePastEyeP95 = 0.0f;
        float muzzleToEyeRatio = 0.0f;
        int midlineCount = 0;
        boolean hasMuzzleSample = false;

        if (hasEyes && vertices != null && boneIndices != null) {
            int vertCount = vertices.length / VERTEX_FLOATS;
            if (vertCount > 0 && boneIndices.length >= vertCount * INFLUENCES) {
                boolean hasWeights = boneWeights != null && boneWeights.length >= vertCount * INFLUENCES;
                float halfBandX = hipsToHead * FACIAL_MIDLINE_HALF_BAND_RATIO;
                float minY = Math.min(avgEyeY, headY);
                float maxY = Math.max(avgEyeY, headY);

                float[] samples = new float[64];
                int n = 0;
                for (int v = 0; v < vertCount; v++) {
                    int io = v * INFLUENCES;
                    int primaryBone = boneIndices[io] & 0xFFFF;
                    if (primaryBone != headBone) {
                        continue;
                    }
                    if (hasWeights && boneWeights[io] <= 0.0f) {
                        continue;
                    }
                    int vo = v * VERTEX_FLOATS;
                    float vx = vertices[vo];
                    float vy = vertices[vo + 1];
                    float vz = vertices[vo + 2];
                    if (!Float.isFinite(vx) || !Float.isFinite(vy) || !Float.isFinite(vz)) {
                        continue;
                    }
                    if (Math.abs(vx - headX) <= halfBandX && vy >= minY && vy <= maxY) {
                        float pastEye = avgEyeZ - vz; // -Z is forward
                        if (pastEye > 0.0f) {
                            if (n == samples.length) {
                                samples = Arrays.copyOf(samples, samples.length * 2);
                            }
                            samples[n++] = pastEye;
                        }
                    }
                }
                midlineCount = n;
                if (n >= MIN_MIDLINE_FACE_VERTS) {
                    Arrays.sort(samples, 0, n);
                    int p95Idx = Math.min(n - 1, (int) Math.floor((n - 1) * 0.95));
                    muzzlePastEyeP95 = samples[p95Idx];
                    muzzleToEyeRatio = muzzlePastEyeP95 / eyeFwdFromHead;
                    hasMuzzleSample = Float.isFinite(muzzleToEyeRatio);
                }
            }
        }

        int matched = 0;
        if (hasMuzzleSample && muzzleToEyeRatio < MUZZLE_TO_EYE_MAX) {
            matched++;
        }
        if (hasEyes && eyeFwdToHipsHead > EYE_FORWARD_TO_HIPS_HEAD_MIN) {
            matched++;
        }
        if (hasLegs && legToHipsHead > LEG_TO_HIPS_HEAD_MIN) {
            matched++;
        }
        if (hasLegs && ankleHeightToLeg < ANKLE_HEIGHT_TO_LEG_MAX) {
            matched++;
        }

        boolean valid = hasLegs || hasEyes;
        return new ProfileMetrics(
                hipsToHead,
                legLength,
                legToHipsHead,
                ankleHeightToLeg,
                eyeFwdFromHead,
                eyeFwdToHipsHead,
                muzzlePastEyeP95,
                muzzleToEyeRatio,
                hasEyes,
                hasMuzzleSample,
                hasLegs,
                midlineCount,
                matched,
                valid
        );
    }

    /**
     * Classifies measured {@link ProfileMetrics} into {@link FbxAvatarProfile#HUMANOID_SLIM} or
     * {@link FbxAvatarProfile#DEFAULT}.
     *
     * <p>Requires {@code >= 3/4} primary criteria when eyes are present (or {@code 2/2} skeletal
     * criteria when eye pivots are absent). Defaults safely to {@link FbxAvatarProfile#DEFAULT}
     * when geometry is invalid or ambiguous.
     */
    public static FbxAvatarProfile classify(@Nullable ProfileMetrics metrics) {
        if (metrics == null || !metrics.valid()) {
            return FbxAvatarProfile.DEFAULT;
        }
        if (metrics.hasEyes()) {
            if (metrics.hasMuzzleSample() && metrics.hasLegs()) {
                return metrics.matchedCriteria() >= 3
                        ? FbxAvatarProfile.HUMANOID_SLIM
                        : FbxAvatarProfile.DEFAULT;
            }
            if (metrics.hasMuzzleSample()) {
                boolean c1 = metrics.muzzleToEyeRatio() < MUZZLE_TO_EYE_MAX;
                boolean c2 = metrics.eyeFwdToHipsHead() > EYE_FORWARD_TO_HIPS_HEAD_MIN;
                return (c1 && c2) ? FbxAvatarProfile.HUMANOID_SLIM : FbxAvatarProfile.DEFAULT;
            }
        }
        if (metrics.hasLegs()) {
            boolean c3 = metrics.legToHipsHead() > LEG_TO_HIPS_HEAD_MIN;
            boolean c4 = metrics.ankleHeightToLeg() < ANKLE_HEIGHT_TO_LEG_MAX;
            return (c3 && c4) ? FbxAvatarProfile.HUMANOID_SLIM : FbxAvatarProfile.DEFAULT;
        }
        return FbxAvatarProfile.DEFAULT;
    }

    /** Convenience helper combining {@link #measure} and {@link #classify}. */
    public static FbxAvatarProfile detect(
            @Nullable RigDescriptor rig,
            @Nullable float[] vertices,
            @Nullable short[] boneIndices,
            @Nullable float[] boneWeights
    ) {
        return classify(measure(rig, vertices, boneIndices, boneWeights));
    }

    /**
     * Resolves the effective profile given an auto-detected profile and the client config override
     * string ({@code "auto"} | {@code "default"} | {@code "humanoid_slim"}).
     */
    public static FbxAvatarProfile resolveEffectiveProfile(
            @Nullable FbxAvatarProfile detected,
            @Nullable String configOverride
    ) {
        if (configOverride != null && !configOverride.isBlank()) {
            String norm = configOverride.trim().toLowerCase(Locale.ROOT);
            if (!"auto".equals(norm)) {
                FbxAvatarProfile forced = FbxAvatarProfile.parse(norm);
                if (forced != null) {
                    return forced;
                }
            }
        }
        return detected != null ? detected : FbxAvatarProfile.DEFAULT;
    }

    /**
     * Returns the cached {@link FbxAvatarProfile} for opaque {@code modelKey} (e.g. a baked
     * {@code SkinModel}), computing and caching it via {@code detector} on first lookup.
     */
    public static FbxAvatarProfile getOrDetect(
            @Nullable Object modelKey,
            Supplier<FbxAvatarProfile> detector
    ) {
        if (modelKey == null) {
            return FbxAvatarProfile.DEFAULT;
        }
        FbxAvatarProfile cached = MODEL_PROFILE_CACHE.get(modelKey);
        if (cached != null) {
            return cached;
        }
        FbxAvatarProfile computed = detector.get();
        if (computed == null) {
            computed = FbxAvatarProfile.DEFAULT;
        }
        MODEL_PROFILE_CACHE.put(modelKey, computed);
        return computed;
    }

    /** Clears the weak per-model profile cache (called on resource reload / disconnect). */
    public static void clearCache() {
        MODEL_PROFILE_CACHE.clear();
    }

    /** Returns the current number of live weak-cached model entries (for diagnostics &amp; tests). */
    public static int cachedCount() {
        return MODEL_PROFILE_CACHE.size();
    }

    private static float resolveHipsToHeadSpan(RigDescriptor rig) {
        float span = rig.segmentLength(BoneRole.HIPS, BoneRole.HEAD);
        if (Float.isFinite(span) && span > 1.0e-3f) {
            return span;
        }
        float spineToHead = rig.segmentLength(BoneRole.SPINE, BoneRole.HEAD);
        if (Float.isFinite(spineToHead) && spineToHead > 1.0e-3f) {
            return spineToHead * 1.15f;
        }
        float chestToHead = rig.segmentLength(BoneRole.CHEST, BoneRole.HEAD);
        if (Float.isFinite(chestToHead) && chestToHead > 1.0e-3f) {
            return chestToHead * 1.55f;
        }
        return -1.0f;
    }
}
