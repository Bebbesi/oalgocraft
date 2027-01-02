package com.latexcraft.client.fbx;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.client.fbx.FbxRetargeter.BoneRole;
import com.latexcraft.client.fbx.FbxRetargeter.RigDescriptor;
import java.lang.reflect.Method;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.event.level.LevelEvent;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

/**
 * Verifies L-22 client disconnect / client level unload cleanup in {@link FbxClientHooks},
 * {@link FbxSkinsBridge}, and {@link FbxRetargeter}'s per-thread {@code WORKSPACE}
 * {@code FastPlanCache}.
 */
class FbxDisconnectCleanupTest {

    @AfterEach
    void tearDown() {
        FbxClientHooks.clearClientTransientCaches();
    }

    private static RigDescriptor minimalRig(float scale) {
        int[] parents = {-1, 0, 1};
        float[] pivots = {
                0.0f, 0.90f * scale, 0.0f,
                0.0f, 1.35f * scale, 0.0f,
                0.0f, 1.65f * scale, 0.0f
        };
        int[] roles = new int[BoneRole.COUNT];
        Arrays.fill(roles, -1);
        roles[BoneRole.HIPS.ordinal()] = 0;
        roles[BoneRole.CHEST.ordinal()] = 1;
        roles[BoneRole.HEAD.ordinal()] = 2;
        return RigDescriptor.of(parents, pivots, roles);
    }

    private static float[] identityPose(int boneCount) {
        float[] matrices = new float[boneCount * FbxRetargeter.FLOATS_PER_MATRIX];
        for (int b = 0; b < boneCount; b++) {
            FbxRetargeter.writeIdentity(matrices, b * FbxRetargeter.FLOATS_PER_MATRIX);
        }
        return matrices;
    }

    @Test
    void clearPlanCacheImmediatelyReleasesWorkspaceFastPlanCache() {
        RigDescriptor src = minimalRig(1.0f);
        RigDescriptor tgt = minimalRig(1.2f);
        float[] pose = identityPose(tgt.boneCount());

        FbxRetargeter.clearPlanCache();
        assertFalse(FbxRetargeter.hasWorkspaceOnCurrentThread(),
                "clearPlanCache() on a clean thread must not lazily allocate WORKSPACE");

        float[] first = FbxRetargeter.retarget(src, tgt, pose);
        assertNotNull(first);
        assertTrue(FbxRetargeter.hasWorkspaceOnCurrentThread());
        assertTrue(FbxRetargeter.hasFastPlanCacheEntriesOnCurrentThread());

        FbxRetargeter.clearPlanCache();
        assertFalse(FbxRetargeter.hasWorkspaceOnCurrentThread(),
                "clearPlanCache() must remove ThreadLocal WORKSPACE immediately");
        assertFalse(FbxRetargeter.hasFastPlanCacheEntriesOnCurrentThread());

        // Retargeting after disconnect/clear must rebuild cleanly with identical results.
        float[] rebuilt = FbxRetargeter.retarget(src, tgt, pose);
        assertNotNull(rebuilt);
        assertArrayEquals(first, rebuilt, 1.0e-6f);
    }

    @Test
    void clearPlanCacheOnUnusedThreadDoesNotAllocateWorkspace() throws Exception {
        AtomicBoolean hadWorkspace = new AtomicBoolean(true);
        Thread worker = new Thread(() -> {
            FbxRetargeter.clearPlanCache();
            hadWorkspace.set(FbxRetargeter.hasWorkspaceOnCurrentThread());
        });
        worker.start();
        worker.join(5_000L);
        assertFalse(hadWorkspace.get());
    }

    @Test
    void clientTransientCleanupClearsBoneAnchorsProfilesAndRetargeterWorkspace() {
        RigDescriptor src = minimalRig(1.0f);
        RigDescriptor tgt = minimalRig(1.1f);
        float[] pose = identityPose(tgt.boneCount());
        assertNotNull(FbxRetargeter.retarget(src, tgt, pose));

        FbxBoneAccessor.updateAnchors(42, new Vec3(1.0, 2.0, 3.0), null, null);
        FbxSkinsBridge.recordLocalPlayerProfile(FbxAvatarProfile.DEFAULT, FbxAvatarProfile.DEFAULT);
        FbxSkinsBridge.borrowFrameMatrices(36);
        assertNotNull(FbxBoneAccessor.getCollarAnchor(42));
        assertNotNull(FbxSkinsBridge.lastLocalDetectedProfile());
        assertTrue(FbxRetargeter.hasWorkspaceOnCurrentThread());

        FbxClientHooks.clearClientTransientCaches();

        assertNull(FbxBoneAccessor.getCollarAnchor(42));
        assertNull(FbxSkinsBridge.lastLocalDetectedProfile());
        assertNull(FbxSkinsBridge.lastLocalEffectiveProfile());
        assertFalse(FbxRetargeter.hasWorkspaceOnCurrentThread());
        assertFalse(FbxRetargeter.hasFastPlanCacheEntriesOnCurrentThread());
    }

    @Test
    void fbxClientHooksDeclaresBothLogoutAndLevelUnloadHandlers() throws Exception {
        Method logout = FbxClientHooks.class.getDeclaredMethod(
                "onClientLogout", ClientPlayerNetworkEvent.LoggingOut.class);
        Method unload = FbxClientHooks.class.getDeclaredMethod(
                "onLevelUnload", LevelEvent.Unload.class);
        assertNotNull(logout);
        assertNotNull(unload);
    }
}
