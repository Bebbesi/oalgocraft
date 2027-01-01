package com.latexcraft.client.fbx;

import com.latexcraft.LatexCraft;
import com.latexcraft.ModIds;
import com.mojang.blaze3d.vertex.PoseStack;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.resources.Identifier;
import net.neoforged.fml.ModList;
import org.jetbrains.annotations.Nullable;
import org.joml.Matrix4f;
import org.joml.Vector3f;

/**
 * Classload-isolated soft-integration facade bridging LatexCraft with {@code fbxskins} and
 * {@code Iris}.
 *
 * <p><strong>Zero hard classloading guarantee:</strong> this class contains ZERO direct references
 * to {@code dev.fbxskins.*} or {@code net.irisshaders.*} in its bytecode constant pool. All direct
 * {@code dev.fbxskins.*} calls are confined strictly inside {@link FbxSkinsRuntime}, which is only
 * loaded after {@link ModList#isLoaded(String)} confirms {@code "fbxskins"} is present.
 */
public final class FbxSkinsBridge {
    private static volatile Boolean fbxAvailable;

    // Safe reflection cache for IrisApi (used when fbxskins is absent or as fallback)
    private static volatile boolean irisChecked;
    private static @Nullable Object irisApiInstance;
    private static @Nullable MethodHandle irisShaderPackInUse;
    private static @Nullable MethodHandle irisShadowPass;

    // Reusable per-frame matrix snapshot pool (reset on RenderFrameEvent.Pre) to avoid GC churn
    // while keeping each deferred SubmitNodeCollector draw call's bone buffer distinct within a frame.
    private static final List<float[]> FRAME_MATRIX_POOL = new ArrayList<>(32);
    private static int framePoolCursor = 0;

    private static volatile @Nullable FbxAvatarProfile lastLocalDetectedProfile;
    private static volatile @Nullable FbxAvatarProfile lastLocalEffectiveProfile;

    private FbxSkinsBridge() {}

    /**
     * Pure-Java snapshot of an active player's live {@code fbxskins} pose for the current frame.
     */
    public record PlayerFbxPose(
            FbxRetargeter.RigDescriptor avatarRig,
            float[] poseMatrices,
            @Nullable Matrix4f leftHand,
            @Nullable Matrix4f rightHand,
            boolean hasLeftHand,
            boolean hasRightHand,
            boolean replacesBody,
            boolean isFirstPersonAnimated,
            FbxAvatarProfile detectedProfile
    ) {}

    /** Records the local player's most recently observed detected &amp; effective avatar profiles. */
    static void recordLocalPlayerProfile(FbxAvatarProfile detected, FbxAvatarProfile effective) {
        lastLocalDetectedProfile = detected;
        lastLocalEffectiveProfile = effective;
    }

    /** Returns the local player's last auto-detected {@link FbxAvatarProfile}, or {@code null} if unseen. */
    public static @Nullable FbxAvatarProfile lastLocalDetectedProfile() {
        return lastLocalDetectedProfile;
    }

    /** Returns the local player's last effective {@link FbxAvatarProfile}, or {@code null} if unseen. */
    public static @Nullable FbxAvatarProfile lastLocalEffectiveProfile() {
        return lastLocalEffectiveProfile;
    }

    /**
     * Returns {@code true} iff {@code fbxskins} is loaded in NeoForge and its runtime bridge
     * initialized cleanly. Never throws when {@code fbxskins} is absent.
     */
    public static boolean isAvailable() {
        Boolean cached = fbxAvailable;
        if (cached != null) {
            return cached;
        }
        boolean ok = false;
        try {
            ModList modList = ModList.get();
            if (modList != null && modList.isLoaded(ModIds.MOD_FBXSKINS)) {
                Class.forName("dev.fbxskins.client.SkinRenderer", false, FbxSkinsBridge.class.getClassLoader());
                ok = FbxSkinsRuntime.init();
            }
        } catch (Throwable t) {
            LatexCraft.LOGGER.warn("LatexCraft FBX integration disabled (fbxskins unavailable or incompatible): {}", t.toString());
            ok = false;
        }
        fbxAvailable = ok;
        return ok;
    }

    /**
     * Resets the per-frame matrix snapshot pool at the start of each render frame so deferred
     * {@link SubmitNodeCollector} callbacks reuse existing {@code float[]} arrays without heap churn.
     */
    public static void beginFrame() {
        framePoolCursor = 0;
        if (Boolean.TRUE.equals(fbxAvailable)) {
            FbxSkinsRuntime.beginFrame();
        }
    }

    /** Clears transient runtime caches on disconnect or resource reload. */
    public static void clearRuntimeCaches() {
        framePoolCursor = 0;
        FRAME_MATRIX_POOL.clear();
        lastLocalDetectedProfile = null;
        lastLocalEffectiveProfile = null;
        FbxAvatarProfileDetector.clearCache();
        FbxRetargeter.clearPlanCache();
        if (Boolean.TRUE.equals(fbxAvailable)) {
            try {
                FbxSkinsRuntime.clearCaches();
            } catch (Throwable ignored) {
            }
        }
    }

    /**
     * Borrows a {@code float[]} of at least {@code minLength} floats valid for the duration of the
     * current render frame (until the next {@link #beginFrame()}).
     */
    public static float[] borrowFrameMatrices(int minLength) {
        if (framePoolCursor < FRAME_MATRIX_POOL.size()) {
            float[] buf = FRAME_MATRIX_POOL.get(framePoolCursor);
            if (buf.length >= minLength) {
                framePoolCursor++;
                return buf;
            }
            buf = new float[minLength];
            FRAME_MATRIX_POOL.set(framePoolCursor++, buf);
            return buf;
        }
        float[] buf = new float[minLength];
        FRAME_MATRIX_POOL.add(buf);
        framePoolCursor++;
        return buf;
    }

    /** Fast check for whether the rendered player has an active {@code fbxskins} avatar. */
    public static boolean hasActiveFbxSkin(AvatarRenderState state) {
        if (!isAvailable() || state == null) {
            return false;
        }
        try {
            return FbxSkinsRuntime.hasActiveFbxSkin(state);
        } catch (Throwable t) {
            return false;
        }
    }

    /**
     * Extracts the live {@code fbxskins} avatar rig and {@code SkinPose.matrices} for the rendered
     * player, or returns {@code null} for vanilla (non-FBX) players.
     */
    public static @Nullable PlayerFbxPose extractPlayerPose(AvatarRenderState state, PlayerModel model) {
        if (!isAvailable() || state == null || model == null) {
            return null;
        }
        try {
            return FbxSkinsRuntime.extractPlayerPose(state, model);
        } catch (Throwable t) {
            LatexCraft.LOGGER.debug("Failed to extract fbxskins player pose: {}", t.toString());
            return null;
        }
    }

    /**
     * Bakes a single FBX wearable asset using {@code dev.fbxskins.model.SkinBaker.bake(...)}
     * under {@link FbxAvatarProfile#DEFAULT}.
     */
    public static @Nullable FbxWearableAsset bakeWearable(
            FbxWearableSlot slot,
            byte[] fbxBytes,
            @Nullable byte[] basePng,
            @Nullable byte[] normalPng,
            @Nullable byte[] specularPng
    ) {
        return bakeWearable(FbxAvatarProfile.DEFAULT, slot, fbxBytes, basePng, normalPng, specularPng);
    }

    /**
     * Bakes a single profile-specific FBX wearable asset using
     * {@code dev.fbxskins.model.SkinBaker.bake(...)}. Returns {@code null} if {@code fbxskins} is
     * absent or baking fails.
     */
    public static @Nullable FbxWearableAsset bakeWearable(
            FbxAvatarProfile profile,
            FbxWearableSlot slot,
            byte[] fbxBytes,
            @Nullable byte[] basePng,
            @Nullable byte[] normalPng,
            @Nullable byte[] specularPng
    ) {
        if (!isAvailable()) {
            return null;
        }
        FbxAvatarProfile p = profile != null ? profile : FbxAvatarProfile.DEFAULT;
        try {
            return FbxSkinsRuntime.bakeWearable(p, slot, fbxBytes, basePng, normalPng, specularPng);
        } catch (Throwable t) {
            LatexCraft.LOGGER.error(
                    "Failed to bake FBX wearable '{}' (profile={}): {}",
                    slot.pieceName(),
                    p.id(),
                    t.toString()
            );
            return null;
        }
    }

    /**
     * Registers crisp mipped PNG textures under {@link FbxAvatarProfile#DEFAULT}.
     */
    public static Identifier registerWearableTexture(
            FbxWearableSlot slot,
            @Nullable byte[] basePng,
            @Nullable byte[] normalPng,
            @Nullable byte[] specularPng
    ) {
        return registerWearableTexture(FbxAvatarProfile.DEFAULT, slot, basePng, normalPng, specularPng);
    }

    /**
     * Registers crisp mipped PNG textures (with LabPBR normal &amp; specular tracking under Iris when
     * {@code fbxskins} is present) for {@code (profile, slot)}. Must be invoked on the client
     * render thread.
     */
    public static Identifier registerWearableTexture(
            FbxAvatarProfile profile,
            FbxWearableSlot slot,
            @Nullable byte[] basePng,
            @Nullable byte[] normalPng,
            @Nullable byte[] specularPng
    ) {
        FbxAvatarProfile p = profile != null ? profile : FbxAvatarProfile.DEFAULT;
        if (!isAvailable() || basePng == null || basePng.length == 0) {
            return slot.baseTexturePath(p);
        }
        try {
            return FbxSkinsRuntime.registerWearableTexture(p, slot, basePng, normalPng, specularPng);
        } catch (Throwable t) {
            LatexCraft.LOGGER.warn(
                    "Falling back to vanilla resource texture for '{}' (profile={}): {}",
                    slot.pieceName(),
                    p.id(),
                    t.toString()
            );
            return slot.baseTexturePath(p);
        }
    }

    /** Releases a previously registered dynamic GPU texture. */
    public static void releaseTexture(Identifier textureId) {
        if (!isAvailable() || textureId == null) {
            return;
        }
        try {
            FbxSkinsRuntime.releaseTexture(textureId);
        } catch (Throwable ignored) {
        }
    }

    /**
     * Submits a retargeted wearable mesh to Minecraft's {@link SubmitNodeCollector} using
     * vanilla-and-Iris-safe {@link RenderType}s, hardware-preserving selective dyeing, and
     * ultra-glossy latex specular highlights.
     */
    public static void submitWearable(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            FbxWearableAsset asset,
            float[] retargetedMatrices,
            @Nullable int[][] quadOverrides,
            int tintArgb,
            float gloss,
            float specularBoost,
            int light,
            int overlay
    ) {
        submitWearable(
                poseStack,
                collector,
                asset,
                retargetedMatrices,
                quadOverrides,
                tintArgb,
                gloss,
                specularBoost,
                light,
                overlay,
                false
        );
    }

    /**
     * Submits a retargeted wearable mesh with optional full-bright emissive optics activation
     * (e.g. cyan Night Vision rings on {@code tactical_gas_mask}).
     */
    public static void submitWearable(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            FbxWearableAsset asset,
            float[] retargetedMatrices,
            @Nullable int[][] quadOverrides,
            int tintArgb,
            float gloss,
            float specularBoost,
            int light,
            int overlay,
            boolean emissiveActive
    ) {
        if (!isAvailable() || asset == null || retargetedMatrices == null) {
            return;
        }
        try {
            FbxSkinsRuntime.submitWearable(
                    poseStack,
                    collector,
                    asset,
                    retargetedMatrices,
                    quadOverrides,
                    tintArgb,
                    gloss,
                    specularBoost,
                    light,
                    overlay,
                    emissiveActive
            );
        } catch (Throwable t) {
            LatexCraft.LOGGER.debug("Failed to submit FBX wearable '{}': {}", asset.slot().pieceName(), t.toString());
        }
    }

    /**
     * Creates an Iris-compatible triangle-pipeline {@link RenderType} via {@code fbxskins}'s
     * {@code IrisPbr}, or returns {@code null} when unavailable.
     */
    public static @Nullable RenderType createIrisRenderType(Identifier textureId, boolean translucent) {
        if (!isAvailable() || textureId == null) {
            return null;
        }
        try {
            return FbxSkinsRuntime.createIrisRenderType(textureId, translucent);
        } catch (Throwable t) {
            return null;
        }
    }

    /** Safe reflective check for whether an Iris/Oculus shader pack is currently active. */
    public static boolean isIrisShaderPackInUse() {
        if (Boolean.TRUE.equals(fbxAvailable)) {
            try {
                return FbxSkinsRuntime.isIrisShaderPackInUse();
            } catch (Throwable ignored) {
            }
        }
        ensureIrisReflection();
        if (irisApiInstance != null && irisShaderPackInUse != null) {
            try {
                return (boolean) irisShaderPackInUse.invokeExact(irisApiInstance);
            } catch (Throwable ignored) {
            }
        }
        return false;
    }

    /** Safe reflective check for whether Iris/Oculus is currently rendering a shadow pass. */
    public static boolean isIrisShadowPass() {
        if (Boolean.TRUE.equals(fbxAvailable)) {
            try {
                return FbxSkinsRuntime.isIrisShadowPass();
            } catch (Throwable ignored) {
            }
        }
        ensureIrisReflection();
        if (irisApiInstance != null && irisShadowPass != null) {
            try {
                return (boolean) irisShadowPass.invokeExact(irisApiInstance);
            } catch (Throwable ignored) {
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // Outfit-driven avatar elbow/leg fluff hiding (delegates strictly to FbxSkinsRuntime)
    // -------------------------------------------------------------------------

    public static void pushAvatarFluffMask(@Nullable AvatarRenderState state) {
        if (Boolean.TRUE.equals(fbxAvailable)) {
            FbxSkinsRuntime.pushAvatarFluffMask(state);
        }
    }

    public static void popAvatarFluffMask() {
        if (Boolean.TRUE.equals(fbxAvailable)) {
            FbxSkinsRuntime.popAvatarFluffMask();
        }
    }

    public static void pushLocalArmFluffMask() {
        if (Boolean.TRUE.equals(fbxAvailable)) {
            FbxSkinsRuntime.pushLocalArmFluffMask();
        }
    }

    public static void popLocalArmFluffMask() {
        if (Boolean.TRUE.equals(fbxAvailable)) {
            FbxSkinsRuntime.popLocalArmFluffMask();
        }
    }

    public static int currentFluffMask() {
        return Boolean.TRUE.equals(fbxAvailable) ? FbxSkinsRuntime.currentFluffMask() : FbxFluffMaskMath.HIDE_NONE;
    }

    public static boolean isSubmittingFilteredFluff() {
        return Boolean.TRUE.equals(fbxAvailable) && FbxSkinsRuntime.isSubmittingFilteredFluff();
    }

    public static boolean consumeSkipArmOutline() {
        return Boolean.TRUE.equals(fbxAvailable) && FbxSkinsRuntime.consumeSkipArmOutline();
    }

    public static boolean shouldHideArmSubmitNode(@Nullable Object submitNode, int hideMask) {
        return Boolean.TRUE.equals(fbxAvailable) && FbxSkinsRuntime.shouldHideArmSubmitNode(submitNode, hideMask);
    }

    public static boolean interceptFluffPartDraw(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            @Nullable Object skinInstance,
            int partIndex,
            @Nullable Object pose,
            float blink,
            float mouth,
            int light,
            int overlay,
            boolean shadowPass,
            boolean allowFilteredResubmit
    ) {
        return interceptFluffPartDraw(
                poseStack, collector, skinInstance, partIndex, pose,
                blink, mouth, light, overlay, shadowPass, 0, allowFilteredResubmit
        );
    }

    public static boolean interceptFluffPartDraw(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            @Nullable Object skinInstance,
            int partIndex,
            @Nullable Object pose,
            float blink,
            float mouth,
            int light,
            int overlay,
            boolean shadowPass,
            int passFlag,
            boolean allowFilteredResubmit
    ) {
        return Boolean.TRUE.equals(fbxAvailable)
                && FbxSkinsRuntime.interceptFluffPartDraw(
                        poseStack, collector, skinInstance, partIndex, pose,
                        blink, mouth, light, overlay, shadowPass, passFlag, allowFilteredResubmit
                );
    }

    /** Computes the posed model-space position of a bone pivot or local point. */
    public static @Nullable Vector3f computeBonePointModelSpace(
            FbxRetargeter.RigDescriptor rig,
            float[] poseMatrices,
            FbxRetargeter.BoneRole role,
            float offsetX,
            float offsetY,
            float offsetZ,
            Vector3f dest
    ) {
        int bone = rig.bone(role);
        if (bone < 0 || poseMatrices.length < (bone + 1) * FbxRetargeter.FLOATS_PER_MATRIX) {
            return null;
        }
        float px = rig.pivots()[bone * 3] + offsetX;
        float py = rig.pivots()[bone * 3 + 1] + offsetY;
        float pz = rig.pivots()[bone * 3 + 2] + offsetZ;
        FbxRetargeter.transformPoint(poseMatrices, bone, px, py, pz, dest);
        return Float.isFinite(dest.x) && Float.isFinite(dest.y) && Float.isFinite(dest.z) ? dest : null;
    }

    private static void ensureIrisReflection() {
        if (irisChecked) {
            return;
        }
        synchronized (FbxSkinsBridge.class) {
            if (irisChecked) {
                return;
            }
            try {
                Class<?> apiCls = Class.forName("net.irisshaders.iris.api.v0.IrisApi");
                MethodHandles.Lookup lookup = MethodHandles.publicLookup();
                MethodHandle getInstance = lookup.findStatic(apiCls, "getInstance", MethodType.methodType(apiCls));
                Object api = getInstance.invoke();
                if (api != null) {
                    irisApiInstance = api;
                    try {
                        irisShaderPackInUse = lookup.findVirtual(apiCls, "isShaderPackInUse", MethodType.methodType(boolean.class))
                                .asType(MethodType.methodType(boolean.class, Object.class));
                    } catch (Throwable ignored) {
                    }
                    try {
                        irisShadowPass = lookup.findVirtual(apiCls, "isRenderingShadowPass", MethodType.methodType(boolean.class))
                                .asType(MethodType.methodType(boolean.class, Object.class));
                    } catch (Throwable ignored) {
                    }
                }
            } catch (Throwable ignored) {
                // Iris not installed — totally fine!
            } finally {
                irisChecked = true;
            }
        }
    }
}
