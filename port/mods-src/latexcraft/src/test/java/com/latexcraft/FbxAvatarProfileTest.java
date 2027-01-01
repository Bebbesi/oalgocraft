package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.client.fbx.FbxAvatarProfile;
import com.latexcraft.client.fbx.FbxAvatarProfileDetector;
import com.latexcraft.client.fbx.FbxAvatarProfileDetector.ProfileMetrics;
import com.latexcraft.client.fbx.FbxRetargeter.BoneRole;
import com.latexcraft.client.fbx.FbxRetargeter.RigDescriptor;
import com.latexcraft.client.fbx.FbxWearableLayer;
import com.latexcraft.client.fbx.FbxWearableManager;
import com.latexcraft.client.fbx.FbxWearableManager.AssetKey;
import com.latexcraft.client.fbx.FbxWearableSlot;
import com.latexcraft.config.LatexClientConfig;
import java.lang.ref.WeakReference;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import org.joml.Vector3f;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java unit tests for multi-profile FBX avatar detection, weak-cache eviction,
 * {@code DEFAULT} fallback resolution, profile-aware slot paths, and client config overrides.
 */
class FbxAvatarProfileTest {

    private static RigDescriptor buildSyntheticRig(
            float hipsToHead,
            float legLength,
            float footY,
            float eyeFwdFromHead,
            boolean includeEyes
    ) {
        // 11 bones: 0=HIPS, 1=SPINE, 2=CHEST, 3=NECK, 4=HEAD, 5=L_EYE, 6=R_EYE,
        //           7=L_UPPER_LEG, 8=L_FOOT, 9=R_UPPER_LEG, 10=R_FOOT
        int[] parents = {-1, 0, 1, 2, 3, 4, 4, 0, 7, 0, 9};
        float upperLegY = footY - legLength;
        float hipsY = upperLegY - 0.04f;
        float headY = hipsY - hipsToHead; // +Y down in SkinModel space
        float eyeY = headY - hipsToHead * 0.14f;
        float eyeZ = -eyeFwdFromHead; // -Z is forward in SkinModel space

        float[] pivots = {
                0.0f, hipsY, 0.0f,
                0.0f, hipsY - hipsToHead * 0.25f, 0.0f,
                0.0f, hipsY - hipsToHead * 0.55f, 0.0f,
                0.0f, hipsY - hipsToHead * 0.84f, 0.0f,
                0.0f, headY, 0.0f,
                -0.045f, eyeY, eyeZ,
                0.045f, eyeY, eyeZ,
                -0.09f, upperLegY, 0.0f,
                -0.09f, footY, 0.0f,
                0.09f, upperLegY, 0.0f,
                0.09f, footY, 0.0f
        };
        int[] roleToBone = new int[BoneRole.COUNT];
        Arrays.fill(roleToBone, -1);
        roleToBone[BoneRole.HIPS.ordinal()] = 0;
        roleToBone[BoneRole.SPINE.ordinal()] = 1;
        roleToBone[BoneRole.CHEST.ordinal()] = 2;
        roleToBone[BoneRole.NECK.ordinal()] = 3;
        roleToBone[BoneRole.HEAD.ordinal()] = 4;
        if (includeEyes) {
            roleToBone[BoneRole.LEFT_EYE.ordinal()] = 5;
            roleToBone[BoneRole.RIGHT_EYE.ordinal()] = 6;
        }
        roleToBone[BoneRole.LEFT_UPPER_LEG.ordinal()] = 7;
        roleToBone[BoneRole.LEFT_FOOT.ordinal()] = 8;
        roleToBone[BoneRole.RIGHT_UPPER_LEG.ordinal()] = 9;
        roleToBone[BoneRole.RIGHT_FOOT.ordinal()] = 10;
        return RigDescriptor.of(parents, pivots, roleToBone);
    }

    private static SyntheticFace buildSyntheticLowerFace(RigDescriptor rig, float muzzlePastEye) {
        int headBone = rig.bone(BoneRole.HEAD);
        int eyeBone = rig.bone(BoneRole.LEFT_EYE);
        float hx = rig.pivots()[headBone * 3];
        float hy = rig.pivots()[headBone * 3 + 1];
        float eyeY = eyeBone >= 0 ? rig.pivots()[eyeBone * 3 + 1] : hy - 0.08f;
        float eyeZ = eyeBone >= 0 ? rig.pivots()[eyeBone * 3 + 2] : -0.05f;

        int total = 40;
        float[] verts = new float[total * FbxAvatarProfileDetector.VERTEX_FLOATS];
        short[] boneIndices = new short[total * FbxAvatarProfileDetector.INFLUENCES];
        float[] boneWeights = new float[total * FbxAvatarProfileDetector.INFLUENCES];

        for (int i = 0; i < total; i++) {
            float t = (float) (i + 1) / total;
            float vx = hx + ((i % 5) - 2) * 0.008f;
            float vy = eyeY + (hy - eyeY) * (0.2f + 0.6f * (i % 4) / 3.0f);
            float vz = eyeZ - muzzlePastEye * (0.35f + 0.65f * t);

            int vo = i * FbxAvatarProfileDetector.VERTEX_FLOATS;
            verts[vo] = vx;
            verts[vo + 1] = vy;
            verts[vo + 2] = vz;
            verts[vo + 5] = -1.0f;

            int io = i * FbxAvatarProfileDetector.INFLUENCES;
            boneIndices[io] = (short) headBone;
            boneWeights[io] = 1.0f;
        }
        return new SyntheticFace(verts, boneIndices, boneWeights);
    }

    private record SyntheticFace(float[] vertices, short[] boneIndices, float[] boneWeights) {}

    @Test
    void detectsAnthroMuzzleAsDefaultAndHumanoidSlimAsHumanoidSlim() {
        // Anthro-muzzled baseline proportions (digitigrade + protruding muzzle)
        RigDescriptor anthroRig = buildSyntheticRig(0.62158f, 0.81228f, 1.501f - 0.22292f, 0.04154f, true);
        SyntheticFace anthroFace = buildSyntheticLowerFace(anthroRig, 0.09217f);
        ProfileMetrics anthroMetrics = FbxAvatarProfileDetector.measure(
                anthroRig, anthroFace.vertices(), anthroFace.boneIndices(), anthroFace.boneWeights()
        );
        assertTrue(anthroMetrics.valid());
        assertTrue(anthroMetrics.hasEyes() && anthroMetrics.hasMuzzleSample() && anthroMetrics.hasLegs());
        assertEquals(0, anthroMetrics.matchedCriteria(), "Anthro baseline must match 0/4 humanoid_slim criteria");
        assertEquals(FbxAvatarProfile.DEFAULT, FbxAvatarProfileDetector.classify(anthroMetrics));
        assertEquals(FbxAvatarProfile.DEFAULT, FbxAvatarProfileDetector.detect(
                anthroRig, anthroFace.vertices(), anthroFace.boneIndices(), anthroFace.boneWeights()
        ));

        // Humanoid-slim baseline proportions (plantigrade + flat non-muzzle human face)
        RigDescriptor slimRig = buildSyntheticRig(0.59346f, 0.96399f, 1.501f - 0.12731f, 0.07606f, true);
        SyntheticFace slimFace = buildSyntheticLowerFace(slimRig, 0.05395f);
        ProfileMetrics slimMetrics = FbxAvatarProfileDetector.measure(
                slimRig, slimFace.vertices(), slimFace.boneIndices(), slimFace.boneWeights()
        );
        assertTrue(slimMetrics.valid());
        assertTrue(slimMetrics.hasEyes() && slimMetrics.hasMuzzleSample() && slimMetrics.hasLegs());
        assertEquals(4, slimMetrics.matchedCriteria(), "Humanoid-slim baseline must match 4/4 criteria");
        assertEquals(FbxAvatarProfile.HUMANOID_SLIM, FbxAvatarProfileDetector.classify(slimMetrics));
        assertEquals(FbxAvatarProfile.HUMANOID_SLIM, FbxAvatarProfileDetector.detect(
                slimRig, slimFace.vertices(), slimFace.boneIndices(), slimFace.boneWeights()
        ));
    }

    @Test
    void skeletalFallbackWorksWhenEyeBonesAreAbsent() {
        RigDescriptor slimNoEyes = buildSyntheticRig(0.593f, 0.964f, 1.501f - 0.130f, 0.0f, false);
        assertEquals(
                FbxAvatarProfile.HUMANOID_SLIM,
                FbxAvatarProfileDetector.detect(slimNoEyes, null, null, null)
        );

        RigDescriptor anthroNoEyes = buildSyntheticRig(0.622f, 0.812f, 1.501f - 0.223f, 0.0f, false);
        assertEquals(
                FbxAvatarProfile.DEFAULT,
                FbxAvatarProfileDetector.detect(anthroNoEyes, null, null, null)
        );
    }

    @Test
    void invalidOrSparseGeometryFallsBackSafelyToDefault() {
        assertEquals(FbxAvatarProfile.DEFAULT, FbxAvatarProfileDetector.detect(null, null, null, null));
        assertFalse(FbxAvatarProfileDetector.measure(null, new float[0], new short[0], null).valid());
        assertEquals(FbxAvatarProfile.DEFAULT, FbxAvatarProfileDetector.classify(ProfileMetrics.INVALID));
    }

    @Test
    void weakCacheHitsAndEvictsOnGc() {
        FbxAvatarProfileDetector.clearCache();
        try {
            Object retainedKey = new Object();
            AtomicInteger calls = new AtomicInteger();

            assertEquals(
                    FbxAvatarProfile.HUMANOID_SLIM,
                    FbxAvatarProfileDetector.getOrDetect(retainedKey, () -> {
                        calls.incrementAndGet();
                        return FbxAvatarProfile.HUMANOID_SLIM;
                    })
            );
            assertEquals(
                    FbxAvatarProfile.HUMANOID_SLIM,
                    FbxAvatarProfileDetector.getOrDetect(retainedKey, () -> {
                        calls.incrementAndGet();
                        return FbxAvatarProfile.DEFAULT;
                    })
            );
            assertEquals(1, calls.get(), "Second lookup for same model must hit WeakHashMap cache");

            Object ephemeralKey = new Object();
            WeakReference<Object> ref = new WeakReference<>(ephemeralKey);
            FbxAvatarProfileDetector.getOrDetect(ephemeralKey, () -> FbxAvatarProfile.DEFAULT);
            assertEquals(2, FbxAvatarProfileDetector.cachedCount());

            ephemeralKey = null;
            for (int i = 0; i < 12 && ref.get() != null; i++) {
                System.gc();
                try {
                    Thread.sleep(15);
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                }
            }
            if (ref.get() == null) {
                assertEquals(1, FbxAvatarProfileDetector.cachedCount(), "Collected model key must evict from WeakHashMap");
            }
            assertNotNull(retainedKey);
        } finally {
            FbxAvatarProfileDetector.clearCache();
        }
    }

    @Test
    void profileSlotPathsAndDefaultFallbackResolution() {
        for (FbxWearableSlot slot : FbxWearableSlot.values()) {
            assertEquals(slot.modelPath(), slot.modelPath(FbxAvatarProfile.DEFAULT));
            assertEquals(slot.baseTexturePath(), slot.baseTexturePath(FbxAvatarProfile.DEFAULT));
            assertEquals(slot.normalTexturePath(), slot.normalTexturePath(FbxAvatarProfile.DEFAULT));
            assertEquals(slot.specularTexturePath(), slot.specularTexturePath(FbxAvatarProfile.DEFAULT));
            assertEquals(slot.registeredTextureId(), slot.registeredTextureId(FbxAvatarProfile.DEFAULT));

            assertEquals(
                    "models/fbx/humanoid_slim/" + slot.pieceName() + ".fbx",
                    slot.modelPath(FbxAvatarProfile.HUMANOID_SLIM).getPath()
            );
            assertEquals(
                    "textures/fbx/humanoid_slim/" + slot.pieceName() + "_base.png",
                    slot.baseTexturePath(FbxAvatarProfile.HUMANOID_SLIM).getPath()
            );
            assertEquals(
                    "textures/fbx/humanoid_slim/" + slot.pieceName() + "_n.png",
                    slot.normalTexturePath(FbxAvatarProfile.HUMANOID_SLIM).getPath()
            );
            assertEquals(
                    "textures/fbx/humanoid_slim/" + slot.pieceName() + "_s.png",
                    slot.specularTexturePath(FbxAvatarProfile.HUMANOID_SLIM).getPath()
            );
            assertEquals(
                    "fbx_wearable/humanoid_slim/" + slot.pieceName(),
                    slot.registeredTextureId(FbxAvatarProfile.HUMANOID_SLIM).getPath()
            );
        }

        Map<AssetKey, String> assets = new HashMap<>();
        assets.put(new AssetKey(FbxAvatarProfile.DEFAULT, FbxWearableSlot.GAS_MASK), "default_gas_mask");
        assets.put(new AssetKey(FbxAvatarProfile.DEFAULT, FbxWearableSlot.CATSUIT), "default_catsuit");
        assets.put(new AssetKey(FbxAvatarProfile.HUMANOID_SLIM, FbxWearableSlot.GAS_MASK), "slim_gas_mask");

        assertEquals(
                "slim_gas_mask",
                FbxWearableManager.resolveWithDefaultFallback(assets, FbxAvatarProfile.HUMANOID_SLIM, FbxWearableSlot.GAS_MASK)
        );
        assertEquals(
                "default_catsuit",
                FbxWearableManager.resolveWithDefaultFallback(assets, FbxAvatarProfile.HUMANOID_SLIM, FbxWearableSlot.CATSUIT),
                "Missing humanoid_slim piece must automatically fall back to DEFAULT"
        );
        assertNull(
                FbxWearableManager.resolveWithDefaultFallback(assets, FbxAvatarProfile.HUMANOID_SLIM, FbxWearableSlot.COLLAR)
        );
    }

    @Test
    void configOverrideAndEffectiveProfileResolution() {
        try {
            LatexClientConfig.resetAll();
            assertEquals(LatexClientConfig.PROFILE_AUTO, LatexClientConfig.avatarProfileOverride());

            assertEquals(
                    FbxAvatarProfile.HUMANOID_SLIM,
                    FbxAvatarProfileDetector.resolveEffectiveProfile(FbxAvatarProfile.HUMANOID_SLIM, "auto")
            );
            assertEquals(
                    FbxAvatarProfile.DEFAULT,
                    FbxAvatarProfileDetector.resolveEffectiveProfile(FbxAvatarProfile.DEFAULT, "auto")
            );
            assertEquals(
                    FbxAvatarProfile.DEFAULT,
                    FbxAvatarProfileDetector.resolveEffectiveProfile(FbxAvatarProfile.HUMANOID_SLIM, "default")
            );
            assertEquals(
                    FbxAvatarProfile.HUMANOID_SLIM,
                    FbxAvatarProfileDetector.resolveEffectiveProfile(FbxAvatarProfile.DEFAULT, "humanoid_slim")
            );

            assertEquals("humanoid_slim", LatexClientConfig.setAvatarProfileOverride("humanoid_slim"));
            assertEquals("humanoid_slim", LatexClientConfig.avatarProfileOverride());
            assertEquals("default", LatexClientConfig.setAvatarProfileOverride("default"));
            assertEquals("default", LatexClientConfig.avatarProfileOverride());
            assertEquals("auto", LatexClientConfig.setAvatarProfileOverride("invalid_mode"));
            assertNull(LatexClientConfig.parseAvatarProfileOverride("invalid_mode"));

            LatexClientConfig.setAvatarProfileOverride("humanoid_slim");
            LatexClientConfig.resetAll();
            assertEquals(LatexClientConfig.PROFILE_AUTO, LatexClientConfig.avatarProfileOverride());
        } finally {
            LatexClientConfig.resetAll();
        }
    }

    @Test
    void collarAnchorsExistForBothProfiles() {
        Vector3f defCollar = FbxWearableLayer.getDefaultCollarDRingOffset(
                FbxAvatarProfile.DEFAULT, FbxWearableSlot.COLLAR, new Vector3f()
        );
        Vector3f slimCollar = FbxWearableLayer.getDefaultCollarDRingOffset(
                FbxAvatarProfile.HUMANOID_SLIM, FbxWearableSlot.COLLAR, new Vector3f()
        );
        Vector3f slimReinf = FbxWearableLayer.getDefaultCollarDRingOffset(
                FbxAvatarProfile.HUMANOID_SLIM, FbxWearableSlot.REINFORCED_COLLAR, new Vector3f()
        );
        assertTrue(defCollar.z < 0.0f && slimCollar.z < 0.0f && slimReinf.z < 0.0f);
        assertEquals(FbxWearableLayer.HUMANOID_SLIM_NECK_DRING_OFFSET_Z, slimCollar.z, 1.0e-5f);
        assertEquals(FbxWearableLayer.HUMANOID_SLIM_REINFORCED_NECK_DRING_OFFSET_Z, slimReinf.z, 1.0e-5f);
        assertTrue(FbxWearableLayer.referenceHipsToHead(FbxAvatarProfile.DEFAULT) > 0.1f);
        assertEquals(0.59346f, FbxWearableLayer.referenceHipsToHead(FbxAvatarProfile.HUMANOID_SLIM), 1.0e-5f);
    }

    @Test
    void all13HumanoidSlimModelsAnd39PbrTexturesExistOnClasspath() throws Exception {
        ClassLoader cl = FbxAvatarProfileTest.class.getClassLoader();
        for (FbxWearableSlot slot : FbxWearableSlot.values()) {
            String[] paths = {
                    "assets/latexcraft/" + slot.modelPath(FbxAvatarProfile.HUMANOID_SLIM).getPath(),
                    "assets/latexcraft/" + slot.baseTexturePath(FbxAvatarProfile.HUMANOID_SLIM).getPath(),
                    "assets/latexcraft/" + slot.normalTexturePath(FbxAvatarProfile.HUMANOID_SLIM).getPath(),
                    "assets/latexcraft/" + slot.specularTexturePath(FbxAvatarProfile.HUMANOID_SLIM).getPath()
            };
            for (String resPath : paths) {
                try (var in = cl.getResourceAsStream(resPath)) {
                    assertNotNull(in, "Missing humanoid_slim wearable resource: " + resPath);
                    byte[] header = in.readNBytes(16);
                    assertTrue(header.length >= 8, "Empty humanoid_slim wearable resource: " + resPath);
                }
            }
        }
    }
}
