package com.latexcraft.client.fbx;

import com.latexcraft.LatexCraft;
import com.latexcraft.ModConfig;
import com.latexcraft.client.fbx.polish.FbxMaterialPolisher;
import com.latexcraft.config.LatexClientConfig;
import com.mojang.blaze3d.platform.NativeImage;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import dev.fbxskins.client.IrisPbr;
import dev.fbxskins.client.SkinFeatureRenderer;
import dev.fbxskins.client.SkinRenderer;
import dev.fbxskins.model.BoneKind;
import dev.fbxskins.model.ModelSettings;
import dev.fbxskins.model.Role;
import dev.fbxskins.model.SkinBaker;
import dev.fbxskins.model.SkinModel;
import dev.fbxskins.model.SkinPose;
import dev.fbxskins.model.TextureData;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.WeakHashMap;
import java.util.concurrent.ConcurrentHashMap;
import javax.imageio.ImageIO;
import net.minecraft.client.Minecraft;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.texture.MipmapStrategy;
import net.minecraft.client.renderer.texture.TextureContents;
import net.minecraft.client.renderer.texture.TextureManager;
import net.minecraft.client.renderer.texture.TextureProviderMipped2d;
import net.minecraft.client.renderer.texture.TextureResources;
import net.minecraft.client.resources.metadata.texture.TextureMetadataSection;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.util.ARGB;
import net.minecraft.util.LightCoordsUtil;
import org.jetbrains.annotations.Nullable;
import org.joml.Matrix3f;
import org.joml.Matrix4f;
import org.joml.Vector3f;

/**
 * Isolated {@code dev.fbxskins.*} runtime bridge.
 *
 * <p><strong>IMPORTANT:</strong> This is the ONLY class in {@code com.latexcraft.client.fbx} that
 * imports {@code dev.fbxskins.*} types. It is ONLY loaded by {@link FbxSkinsBridge} after
 * {@code ModList.get().isLoaded("fbxskins")} returns {@code true}.
 *
 * <p>Verified against {@code libs/fbxskins-1.3.0.jar} via {@code javap}:
 * <ul>
 *   <li>{@code SkinRenderer.KEY} ({@code public static final ContextKey<SkinRenderer$Worn>})</li>
 *   <li>{@code SkinRenderer$Worn.active} (package-private {@code ClientSkins$Active})</li>
 *   <li>{@code SkinRenderer$Worn.pose(AvatarRenderState, PlayerModel)} (package-private lazy/cached {@code SkinPose})</li>
 *   <li>{@code ClientSkins$Active.skin()} ({@code SkinInstance}) -&gt; {@code SkinInstance.model} ({@code SkinModel})</li>
 *   <li>{@code SkinPose.matrices} ({@code public final float[]}, 12 floats/bone column-major 3x4)</li>
 *   <li>{@code SkinBaker.bake(byte[], ModelSettings, SkinBaker$Images, int)}</li>
 *   <li>{@code IrisPbr.isRenderingLevelWithShaders()}, {@code IrisPbr.supportsTrianglePipelines()},
 *       {@code IrisPbr.isShadowPass()}, {@code IrisPbr.track(GpuTexture, IrisPbr$PbrKey)}</li>
 * </ul>
 */
final class FbxSkinsRuntime {
    private static final int MAX_TEXTURE_SIZE = 1024;

    private static volatile boolean initialized;
    private static volatile boolean reflectionOk;

    private static @Nullable MethodHandle wornActiveGetter;
    private static @Nullable MethodHandle wornPoseInvoker;
    private static @Nullable MethodHandle activeSkinInvoker;
    private static @Nullable MethodHandle skinInstanceModelGetter;
    private static @Nullable MethodHandle animatedFirstPersonInvoker;
    private static @Nullable MethodHandle submitCpuFallbackInvoker;
    private static @Nullable MethodHandle submitNodeSkinGetter;
    private static @Nullable MethodHandle submitNodePartIndexGetter;

    // Weak cache: SkinModel -> pure-Java RigDescriptor (auto-freed when player switches skins)
    private static final Map<SkinModel, FbxRetargeter.RigDescriptor> RIG_CACHE =
            Collections.synchronizedMap(new WeakHashMap<>());

    // Weak cache: SkinModel -> per-part elbow/leg fluff mask plans (auto-freed on skin switch)
    private static final Map<SkinModel, FbxFluffMaskMath.PartFluffPlan[]> FLUFF_PLAN_CACHE =
            Collections.synchronizedMap(new WeakHashMap<>());

    // Render-thread 4-slot direct-mapped fast-path caches (avoid synchronized WeakHashMap lock thrashing with 2+ FBX players)
    private static final int FAST_CACHE_SLOTS = 4;
    private static final int FAST_CACHE_MASK = FAST_CACHE_SLOTS - 1;
    private static final SkinModel[] FAST_RIG_MODELS = new SkinModel[FAST_CACHE_SLOTS];
    private static final FbxRetargeter.RigDescriptor[] FAST_RIG_DESCS =
            new FbxRetargeter.RigDescriptor[FAST_CACHE_SLOTS];
    private static final SkinModel[] FAST_FLUFF_MODELS = new SkinModel[FAST_CACHE_SLOTS];
    private static final FbxFluffMaskMath.PartFluffPlan[][] FAST_FLUFF_PLANS =
            new FbxFluffMaskMath.PartFluffPlan[FAST_CACHE_SLOTS][];
    private static final SkinModel[] FAST_PROFILE_MODELS = new SkinModel[FAST_CACHE_SLOTS];
    private static final FbxAvatarProfile[] FAST_PROFILES = new FbxAvatarProfile[FAST_CACHE_SLOTS];

    // Pooled per-frame custom geometry draw callbacks (reset in beginFrame(), zero per-part lambda alloc)
    private static final java.util.ArrayList<WearableDrawCall> DRAW_CALL_POOL = new java.util.ArrayList<>(32);
    private static int drawCallPoolCursor;

    // Render-thread per-tick cache for local player's first-person arm fluff hide mask
    private static int lastArmMaskPlayerId = Integer.MIN_VALUE;
    private static int lastArmMaskTickCount = Integer.MIN_VALUE;
    private static int lastArmMaskSlotBits = -1;
    private static int lastArmMaskValue = FbxFluffMaskMath.HIDE_NONE;

    // Render-thread outfit fluff hide-mask stack + overflow counter + re-entrancy guard
    private static final int[] FLUFF_MASK_STACK = new int[16];
    private static int fluffMaskDepth;
    private static int fluffMaskOverflowDepth;
    private static boolean submittingFilteredFluff;
    private static boolean skipNextArmOutline;

    // Reusable per-render-thread skinning scratch buffers for vanilla glossy vertex submission
    private static float[] posMatScratch = new float[0];
    private static float[] normMatScratch = new float[0];
    private static float[] vertScratch = new float[0];

    private FbxSkinsRuntime() {}

    static synchronized boolean init() {
        if (initialized) {
            return reflectionOk;
        }
        initialized = true;
        try {
            MethodHandles.Lookup lookup = MethodHandles.lookup();

            Class<?> wornCls = SkinRenderer.Worn.class;
            Field activeField = wornCls.getDeclaredField("active");
            activeField.setAccessible(true);
            wornActiveGetter = lookup.unreflectGetter(activeField)
                    .asType(MethodType.methodType(Object.class, SkinRenderer.Worn.class));

            Method poseMethod = wornCls.getDeclaredMethod("pose", AvatarRenderState.class, PlayerModel.class);
            poseMethod.setAccessible(true);
            wornPoseInvoker = lookup.unreflect(poseMethod)
                    .asType(MethodType.methodType(SkinPose.class, SkinRenderer.Worn.class, AvatarRenderState.class, PlayerModel.class));

            Class<?> activeCls = Class.forName("dev.fbxskins.client.ClientSkins$Active");
            Method skinMethod = activeCls.getDeclaredMethod("skin");
            skinMethod.setAccessible(true);
            activeSkinInvoker = lookup.unreflect(skinMethod)
                    .asType(MethodType.methodType(Object.class, Object.class));

            Class<?> instanceCls = Class.forName("dev.fbxskins.client.SkinInstance");
            Field modelField = instanceCls.getDeclaredField("model");
            modelField.setAccessible(true);
            skinInstanceModelGetter = lookup.unreflectGetter(modelField)
                    .asType(MethodType.methodType(SkinModel.class, Object.class));

            try {
                Class<?> animatedCls = Class.forName("dev.fbxskins.client.Animated");
                Method fpMethod = animatedCls.getDeclaredMethod("firstPerson", AvatarRenderState.class);
                fpMethod.setAccessible(true);
                animatedFirstPersonInvoker = lookup.unreflect(fpMethod)
                        .asType(MethodType.methodType(boolean.class, AvatarRenderState.class));
            } catch (Throwable ignored) {
                animatedFirstPersonInvoker = null;
            }

            try {
                Method cpuSubmit = null;
                boolean hasPassFlag = false;
                try {
                    cpuSubmit = SkinRenderer.class.getDeclaredMethod(
                            "submit",
                            PoseStack.class,
                            SubmitNodeCollector.class,
                            instanceCls,
                            int.class,
                            SkinPose.class,
                            float.class,
                            float.class,
                            int[].class,
                            int.class,
                            int.class,
                            boolean.class,
                            int.class
                    );
                    hasPassFlag = true;
                } catch (NoSuchMethodException ignored) {
                    cpuSubmit = SkinRenderer.class.getDeclaredMethod(
                            "submit",
                            PoseStack.class,
                            SubmitNodeCollector.class,
                            instanceCls,
                            int.class,
                            SkinPose.class,
                            float.class,
                            float.class,
                            int[].class,
                            int.class,
                            int.class,
                            boolean.class
                    );
                }
                cpuSubmit.setAccessible(true);
                MethodHandle raw = lookup.unreflect(cpuSubmit);
                if (!hasPassFlag) {
                    raw = MethodHandles.dropArguments(raw, 11, int.class);
                }
                submitCpuFallbackInvoker = raw.asType(MethodType.methodType(
                        void.class,
                        PoseStack.class,
                        SubmitNodeCollector.class,
                        Object.class,
                        int.class,
                        SkinPose.class,
                        float.class,
                        float.class,
                        int[].class,
                        int.class,
                        int.class,
                        boolean.class,
                        int.class
                ));
                LatexCraft.LOGGER.info(
                        "LatexCraft fluff filtered-quad submit invoker bound (arity={})",
                        hasPassFlag ? 12 : 11
                );
            } catch (Throwable t) {
                submitCpuFallbackInvoker = null;
                LatexCraft.LOGGER.warn("LatexCraft fluff filtered-quad submit invoker unavailable: {}", t.toString());
            }

            try {
                Class<?> submitNodeCls = Class.forName("dev.fbxskins.client.SkinFeatureRenderer$Submit");
                Method skinGetter = submitNodeCls.getDeclaredMethod("skin");
                skinGetter.setAccessible(true);
                submitNodeSkinGetter = lookup.unreflect(skinGetter)
                        .asType(MethodType.methodType(Object.class, Object.class));

                Method partIdxGetter = submitNodeCls.getDeclaredMethod("partIndex");
                partIdxGetter.setAccessible(true);
                submitNodePartIndexGetter = lookup.unreflect(partIdxGetter)
                        .asType(MethodType.methodType(int.class, Object.class));
            } catch (Throwable t) {
                submitNodeSkinGetter = null;
                submitNodePartIndexGetter = null;
                LatexCraft.LOGGER.warn("LatexCraft fluff submitArm node getters unavailable: {}", t.toString());
            }

            reflectionOk = true;
            LatexCraft.LOGGER.info("LatexCraft FbxSkinsRuntime initialized against dev.fbxskins 1.3.0 (MethodHandle fast-path)");
        } catch (Throwable t) {
            reflectionOk = false;
            LatexCraft.LOGGER.warn("LatexCraft FbxSkinsRuntime reflection init failed: {}", t.toString());
        }
        return reflectionOk;
    }

    static void beginFrame() {
        for (int i = 0; i < drawCallPoolCursor; i++) {
            DRAW_CALL_POOL.get(i).clearRefs();
        }
        drawCallPoolCursor = 0;
    }

    static void clearCache() {
        clearCaches();
    }

    static void clearCaches() {
        RIG_CACHE.clear();
        FLUFF_PLAN_CACHE.clear();
        Arrays.fill(FAST_RIG_MODELS, null);
        Arrays.fill(FAST_RIG_DESCS, null);
        Arrays.fill(FAST_FLUFF_MODELS, null);
        Arrays.fill(FAST_FLUFF_PLANS, null);
        Arrays.fill(FAST_PROFILE_MODELS, null);
        Arrays.fill(FAST_PROFILES, null);
        FbxAvatarProfileDetector.clearCache();
        for (int i = 0; i < DRAW_CALL_POOL.size(); i++) {
            DRAW_CALL_POOL.get(i).clearRefs();
        }
        DRAW_CALL_POOL.clear();
        drawCallPoolCursor = 0;
        lastArmMaskPlayerId = Integer.MIN_VALUE;
        lastArmMaskTickCount = Integer.MIN_VALUE;
        lastArmMaskSlotBits = -1;
        lastArmMaskValue = FbxFluffMaskMath.HIDE_NONE;
        fluffMaskDepth = 0;
        fluffMaskOverflowDepth = 0;
        submittingFilteredFluff = false;
        skipNextArmOutline = false;
        posMatScratch = new float[0];
        normMatScratch = new float[0];
        vertScratch = new float[0];
    }

    // -------------------------------------------------------------------------
    // Outfit-driven avatar elbow/leg fluff hiding (called via FbxSkinsBridge)
    // -------------------------------------------------------------------------

    static void pushAvatarFluffMask(@Nullable AvatarRenderState state) {
        int mask = computeAvatarFluffMask(state);
        pushFluffMaskValue(mask);
    }

    static void pushLocalArmFluffMask() {
        // Guard against nested 7-arg -> 8-arg submitArm re-entry on updated fbxskins-1.3.0
        int mask = (fluffMaskDepth > 0)
                ? FLUFF_MASK_STACK[fluffMaskDepth - 1]
                : computeLocalPlayerArmFluffMask();
        pushFluffMaskValue(mask);
        skipNextArmOutline = false;
    }

    private static void pushFluffMaskValue(int mask) {
        if (fluffMaskDepth < FLUFF_MASK_STACK.length) {
            FLUFF_MASK_STACK[fluffMaskDepth++] = mask;
        } else {
            fluffMaskOverflowDepth++;
        }
    }

    static void popAvatarFluffMask() {
        if (fluffMaskOverflowDepth > 0) {
            fluffMaskOverflowDepth--;
        } else if (fluffMaskDepth > 0) {
            fluffMaskDepth--;
        }
    }

    static void popLocalArmFluffMask() {
        skipNextArmOutline = false;
        popAvatarFluffMask();
    }

    static int currentFluffMask() {
        return fluffMaskDepth > 0 ? FLUFF_MASK_STACK[fluffMaskDepth - 1] : FbxFluffMaskMath.HIDE_NONE;
    }

    static boolean isSubmittingFilteredFluff() {
        return submittingFilteredFluff;
    }

    static boolean consumeSkipArmOutline() {
        if (skipNextArmOutline) {
            skipNextArmOutline = false;
            return true;
        }
        return false;
    }

    static int computeAvatarFluffMask(@Nullable AvatarRenderState state) {
        if (state == null || !ModConfig.enableFbxWearables()
                || !LatexClientConfig.enableFbxWearables()
                || !LatexClientConfig.autoHideAvatarFluff()) {
            return FbxFluffMaskMath.HIDE_NONE;
        }
        FbxWearableRenderData equipped = state.getRenderData(FbxWearableRenderData.KEY);
        if (equipped == null) {
            equipped = FbxWearableRenderData.extractFallbackFromState(state);
        }
        return FbxFluffMaskMath.computeHideMaskFromRenderData(
                equipped,
                FbxWearableLayer.isSlotVisibleForFluff(FbxWearableSlot.CATSUIT),
                FbxWearableLayer.isSlotVisibleForFluff(FbxWearableSlot.GLOVES),
                FbxWearableLayer.isSlotVisibleForFluff(FbxWearableSlot.BOOTS),
                FbxWearableLayer.isSlotVisibleForFluff(FbxWearableSlot.RUBBER_STEEL_LEGGINGS),
                FbxWearableLayer.isSlotVisibleForFluff(FbxWearableSlot.RUBBER_STEEL_BOOTS)
        );
    }

    static int computeLocalPlayerArmFluffMask() {
        if (!ModConfig.enableFbxWearables()
                || !LatexClientConfig.enableFbxWearables()
                || !LatexClientConfig.autoHideAvatarFluff()) {
            return FbxFluffMaskMath.HIDE_NONE;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.player == null) {
            return FbxFluffMaskMath.HIDE_NONE;
        }
        boolean catsuitVis = FbxWearableLayer.isSlotVisibleForFluff(FbxWearableSlot.CATSUIT);
        boolean glovesVis = FbxWearableLayer.isSlotVisibleForFluff(FbxWearableSlot.GLOVES);
        int slotBits = (catsuitVis ? 1 : 0) | (glovesVis ? 2 : 0);
        int playerId = mc.player.getId();
        int tickCount = mc.player.tickCount;
        if (playerId == lastArmMaskPlayerId
                && tickCount == lastArmMaskTickCount
                && slotBits == lastArmMaskSlotBits) {
            return lastArmMaskValue;
        }
        FbxWearableRenderData equipped = FbxWearableRenderData.extractFromEntity(mc.player);
        int full = FbxFluffMaskMath.computeHideMaskFromRenderData(
                equipped,
                catsuitVis,
                glovesVis,
                false,
                false,
                false
        );
        int mask = full & FbxFluffMaskMath.HIDE_ELBOW_FLUFF;
        lastArmMaskPlayerId = playerId;
        lastArmMaskTickCount = tickCount;
        lastArmMaskSlotBits = slotBits;
        lastArmMaskValue = mask;
        return mask;
    }

    static boolean shouldHideArmSubmitNode(@Nullable Object submitNode, int hideMask) {
        skipNextArmOutline = false;
        if (hideMask == FbxFluffMaskMath.HIDE_NONE || submitNode == null
                || submitNodeSkinGetter == null || submitNodePartIndexGetter == null
                || skinInstanceModelGetter == null) {
            return false;
        }
        try {
            Object skinInstance = (Object) submitNodeSkinGetter.invokeExact(submitNode);
            if (skinInstance == null) {
                return false;
            }
            SkinModel model = (SkinModel) skinInstanceModelGetter.invokeExact(skinInstance);
            if (model == null) {
                return false;
            }
            int partIndex = (int) submitNodePartIndexGetter.invokeExact(submitNode);
            FbxFluffMaskMath.PartFluffPlan plan = fluffPlanFor(model, partIndex);
            if (plan.isFluffPart() && plan.hasElbow() && (hideMask & FbxFluffMaskMath.HIDE_ELBOW_FLUFF) != 0) {
                skipNextArmOutline = true;
                return true;
            }
        } catch (Throwable ignored) {
        }
        return false;
    }

    static boolean interceptFluffPartDraw(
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
        int hideMask = currentFluffMask();
        if (hideMask == FbxFluffMaskMath.HIDE_NONE || skinInstance == null || skinInstanceModelGetter == null) {
            return false;
        }
        SkinModel model;
        try {
            model = (SkinModel) skinInstanceModelGetter.invokeExact(skinInstance);
        } catch (Throwable ignored) {
            return false;
        }
        if (model == null) {
            return false;
        }
        FbxFluffMaskMath.PartFluffPlan plan = fluffPlanFor(model, partIndex);
        FbxFluffMaskMath.PartAction action = plan.actionForMask(hideMask);
        if (action == FbxFluffMaskMath.PartAction.PASS_THROUGH) {
            return false;
        }
        if (action == FbxFluffMaskMath.PartAction.HIDE_ALL) {
            return true;
        }
        if (!allowFilteredResubmit || submitCpuFallbackInvoker == null || !(pose instanceof SkinPose skinPose)) {
            return false;
        }
        int[] filtered = plan.quadsForMask(hideMask);
        if (filtered == null || filtered.length == 0) {
            return true;
        }
        boolean prev = submittingFilteredFluff;
        submittingFilteredFluff = true;
        try {
            submitCpuFallbackInvoker.invokeExact(
                    poseStack, collector, skinInstance, partIndex, skinPose,
                    blink, mouth, filtered, light, overlay, shadowPass, passFlag
            );
            return true;
        } catch (Throwable t) {
            LatexCraft.LOGGER.warn("LatexCraft filtered fluff draw failed: {}", t.toString());
            return false;
        } finally {
            submittingFilteredFluff = prev;
        }
    }

    private static FbxFluffMaskMath.PartFluffPlan fluffPlanFor(SkinModel model, int partIndex) {
        if (partIndex < 0 || partIndex >= model.parts.size()) {
            return FbxFluffMaskMath.PartFluffPlan.PASS_THROUGH_PLAN;
        }
        int slot = System.identityHashCode(model) & FAST_CACHE_MASK;
        FbxFluffMaskMath.PartFluffPlan[] plans = (FAST_FLUFF_MODELS[slot] == model) ? FAST_FLUFF_PLANS[slot] : null;
        if (plans == null) {
            plans = FLUFF_PLAN_CACHE.get(model);
            if (plans == null) {
                FbxRetargeter.RigDescriptor rig = rigDescriptorFor(model, null);
                int[] roleToBone = rig.roleToBone();
                int count = model.parts.size();
                plans = new FbxFluffMaskMath.PartFluffPlan[count];
                for (int i = 0; i < count; i++) {
                    SkinModel.Part part = model.parts.get(i);
                    plans[i] = FbxFluffMaskMath.analyzePart(
                            roleToBone,
                            model.boneIndices,
                            part.firstVertex(),
                            part.vertexCount(),
                            part.quads()
                    );
                }
                FLUFF_PLAN_CACHE.put(model, plans);
            }
            FAST_FLUFF_MODELS[slot] = model;
            FAST_FLUFF_PLANS[slot] = plans;
        }
        return partIndex < plans.length ? plans[partIndex] : FbxFluffMaskMath.PartFluffPlan.PASS_THROUGH_PLAN;
    }

    static boolean hasActiveFbxSkin(AvatarRenderState state) {
        if (!reflectionOk) {
            return false;
        }
        SkinRenderer.Worn worn = state.getRenderData(SkinRenderer.KEY);
        return worn != null;
    }

    static @Nullable FbxSkinsBridge.PlayerFbxPose extractPlayerPose(AvatarRenderState state, PlayerModel model) {
        if (!reflectionOk || wornActiveGetter == null || wornPoseInvoker == null
                || activeSkinInvoker == null || skinInstanceModelGetter == null) {
            return null;
        }
        SkinRenderer.Worn worn = state.getRenderData(SkinRenderer.KEY);
        if (worn == null) {
            return null;
        }
        try {
            Object active = (Object) wornActiveGetter.invokeExact(worn);
            if (active == null) {
                return null;
            }
            Object skinInstance = (Object) activeSkinInvoker.invokeExact(active);
            if (skinInstance == null) {
                return null;
            }
            SkinModel targetModel = (SkinModel) skinInstanceModelGetter.invokeExact(skinInstance);
            if (targetModel == null || targetModel.boneCount() <= 0) {
                return null;
            }

            // Worn.pose(state, model) lazily computes and caches the frame's exact SkinPose once.
            SkinPose pose = (SkinPose) wornPoseInvoker.invokeExact(worn, state, model);
            if (pose == null || pose.matrices == null) {
                return null;
            }

            boolean fpAnimated = false;
            if (animatedFirstPersonInvoker != null) {
                try {
                    fpAnimated = (boolean) animatedFirstPersonInvoker.invokeExact(state);
                } catch (Throwable ignored) {
                }
            }

            FbxRetargeter.RigDescriptor rig = rigDescriptorFor(targetModel, null);
            FbxAvatarProfile detectedProfile = detectProfileFor(targetModel, rig);
            return new FbxSkinsBridge.PlayerFbxPose(
                    rig,
                    pose.matrices,
                    pose.hasLeftHand ? pose.leftHand : null,
                    pose.hasRightHand ? pose.rightHand : null,
                    pose.hasLeftHand,
                    pose.hasRightHand,
                    worn.replacesBody(),
                    fpAnimated,
                    detectedProfile
            );
        } catch (Throwable t) {
            LatexCraft.LOGGER.debug("extractPlayerPose reflective access failed: {}", t.toString());
            return null;
        }
    }

    private static FbxAvatarProfile detectProfileFor(SkinModel model, FbxRetargeter.RigDescriptor rig) {
        int slot = System.identityHashCode(model) & FAST_CACHE_MASK;
        if (FAST_PROFILE_MODELS[slot] == model && FAST_PROFILES[slot] != null) {
            return FAST_PROFILES[slot];
        }
        FbxAvatarProfile detected = FbxAvatarProfileDetector.getOrDetect(
                model,
                () -> FbxAvatarProfileDetector.detect(rig, model.vertices, model.boneIndices, model.boneWeights)
        );
        FAST_PROFILE_MODELS[slot] = model;
        FAST_PROFILES[slot] = detected;
        return detected;
    }

    static @Nullable FbxWearableAsset bakeWearable(
            FbxAvatarProfile profile,
            FbxWearableSlot slot,
            byte[] fbxBytes,
            @Nullable byte[] basePng,
            @Nullable byte[] normalPng,
            @Nullable byte[] specularPng
    ) throws IOException {
        FbxAvatarProfile effectiveProfile = profile != null ? profile : FbxAvatarProfile.DEFAULT;
        ModelSettings settings = new ModelSettings();
        settings.hideBody = "no";
        settings.scale = 1.0f;

        WearableImages images = new WearableImages(slot.pieceName(), basePng, normalPng, specularPng);
        SkinBaker.Result result = SkinBaker.bake(fbxBytes, settings, images, MAX_TEXTURE_SIZE);
        SkinModel model = result.model();
        if (model == null || model.vertexCount() <= 0 || model.boneCount() <= 0) {
            LatexCraft.LOGGER.warn("SkinBaker returned empty model for '{}' (profile={})", slot.pieceName(), effectiveProfile.id());
            return null;
        }

        String[] boneNames = result.boneNames() != null
                ? result.boneNames().toArray(new String[0])
                : null;
        FbxRetargeter.RigDescriptor rig = rigDescriptorFor(model, boneNames);

        int partCount = model.parts.size();
        String[] partNames = new String[partCount];
        boolean[] partDyeable = new boolean[partCount];
        boolean[] partEmissive = new boolean[partCount];
        if (result.looks() != null) {
            for (SkinBaker.Look look : result.looks()) {
                int idx = look.part();
                if (idx >= 0 && idx < partCount) {
                    partNames[idx] = look.name();
                }
            }
        }
        for (int i = 0; i < partCount; i++) {
            SkinModel.Part part = model.parts.get(i);
            String name = partNames[i];
            partEmissive[i] = FbxMaterialPolisher.isEmissivePartName(name);
            partDyeable[i] = FbxMaterialPolisher.shouldTintPart(name, part.translucent());
        }

        Vector3f collarAnchor = slot.isCollarSlot() ? computeCollarFrontDRing(model, effectiveProfile, slot) : null;
        int[][] upperQuads = null;
        int[][] lowerQuads = null;
        if (slot == FbxWearableSlot.CATSUIT) {
            upperQuads = computeCatsuitSubQuads(model, true);
            lowerQuads = computeCatsuitSubQuads(model, false);
        }

        boolean hasPbr = normalPng != null && normalPng.length > 0 && specularPng != null && specularPng.length > 0;
        // Texture registration is finalized on the client render thread by FbxWearableManager;
        // default to baseTexturePath until GPU upload runs.
        Identifier initialTexId = slot.baseTexturePath(effectiveProfile);

        return new FbxWearableAsset(
                effectiveProfile,
                slot,
                model,
                rig,
                model.vertexCount(),
                model.quadCount(),
                initialTexId,
                hasPbr,
                collarAnchor,
                upperQuads,
                lowerQuads,
                partNames,
                partDyeable,
                partEmissive
        );
    }

    static Identifier registerWearableTexture(
            FbxAvatarProfile profile,
            FbxWearableSlot slot,
            byte[] basePng,
            @Nullable byte[] normalPng,
            @Nullable byte[] specularPng
    ) {
        FbxAvatarProfile effectiveProfile = profile != null ? profile : FbxAvatarProfile.DEFAULT;
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.getTextureManager() == null) {
            return slot.baseTexturePath(effectiveProfile);
        }
        Identifier texId = slot.registeredTextureId(effectiveProfile);
        IrisPbr.PbrKey pbrKey = (normalPng != null && normalPng.length > 0
                && specularPng != null && specularPng.length > 0)
                ? new IrisPbr.PbrKey(normalPng, specularPng)
                : null;
        TextureManager tm = mc.getTextureManager();
        tm.registerProvider(texId, new WearablePbrTextureProvider(basePng, pbrKey));
        return texId;
    }

    static void releaseTexture(Identifier textureId) {
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc != null && mc.getTextureManager() != null) {
                mc.getTextureManager().release(textureId);
            }
        } catch (Throwable ignored) {
        }
    }

    static boolean isIrisShaderPackInUse() {
        return IrisPbr.isShaderPackInUse();
    }

    static boolean isIrisShadowPass() {
        return IrisPbr.isShadowPass();
    }

    static @Nullable RenderType createIrisRenderType(Identifier textureId, boolean translucent) {
        if (!IrisPbr.supportsTrianglePipelines()) {
            return null;
        }
        return translucent ? IrisPbr.irisTranslucent(textureId, false) : IrisPbr.irisCutout(textureId, false);
    }

    static void submitWearable(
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
        SkinModel model = (SkinModel) asset.rawSkinModel();
        if (model == null || model.parts.isEmpty()) {
            return;
        }

        boolean irisLevelShaders = IrisPbr.isRenderingLevelWithShaders();
        boolean useIrisTriangles = irisLevelShaders && IrisPbr.supportsTrianglePipelines();
        boolean isShadowPass = IrisPbr.isShadowPass();
        float effectiveGloss = FbxMaterialPolisher.computeEffectiveGloss(gloss, specularBoost, isShadowPass);

        for (int partIdx = 0; partIdx < model.parts.size(); partIdx++) {
            SkinModel.Part part = model.parts.get(partIdx);
            int[] quads = (quadOverrides != null && partIdx < quadOverrides.length)
                    ? quadOverrides[partIdx]
                    : part.quads();
            if (quads == null || quads.length == 0) {
                continue;
            }

            boolean partEmissive = asset.isPartEmissive(partIdx);
            boolean partDyeable = asset.isPartDyeable(partIdx);

            // Hardware-preserving selective dyeing + full-bright cyan NV optics:
            //  - Emissive parts (e.g. TactMask_Emissive): full-bright when NV ON, subtly dimmed cyan when OFF
            //  - Hardware/steel/chrome/buckle/ring/zipper/sole/crimson/visor parts: ALWAYS un-tinted (0xFFFFFFFF)
            //  - Latex/rubber body parts: tinted with wearable dye + gloss polish
            final int partColor;
            final int partLight;
            final float partGloss;
            if (partEmissive) {
                int emissiveTint = emissiveActive
                        ? FbxMaterialPolisher.UNTINTED_WHITE
                        : FbxMaterialPolisher.EMISSIVE_NV_OFF_TINT;
                partColor = ARGB.multiply(part.color(), emissiveTint);
                partLight = emissiveActive ? LightCoordsUtil.FULL_BRIGHT : light;
                partGloss = 0.0f;
            } else if (!partDyeable || part.translucent()) {
                partColor = part.color();
                partLight = light;
                partGloss = part.translucent() ? 0.0f : effectiveGloss;
            } else {
                partColor = ARGB.multiply(part.color(), tintArgb);
                partLight = light;
                partGloss = effectiveGloss;
            }

            RenderType renderType = useIrisTriangles
                    ? asset.irisRenderType(part.translucent())
                    : asset.vanillaRenderType(part.translucent());

            WearableDrawCall drawCall = borrowDrawCall();
            drawCall.set(
                    model,
                    retargetedMatrices,
                    part,
                    quads,
                    partColor,
                    partGloss,
                    partLight,
                    overlay,
                    irisLevelShaders,
                    useIrisTriangles
            );
            collector.submitCustomGeometry(poseStack, renderType, drawCall);
        }
    }

    private static WearableDrawCall borrowDrawCall() {
        if (drawCallPoolCursor < DRAW_CALL_POOL.size()) {
            return DRAW_CALL_POOL.get(drawCallPoolCursor++);
        }
        WearableDrawCall call = new WearableDrawCall();
        DRAW_CALL_POOL.add(call);
        drawCallPoolCursor++;
        return call;
    }

    private static final class WearableDrawCall implements SubmitNodeCollector.CustomGeometryRenderer {
        private SkinModel model;
        private float[] retargetedMatrices;
        private SkinModel.Part part;
        private int[] quads;
        private int partColor;
        private float partGloss;
        private int partLight;
        private int overlay;
        private boolean irisLevelShaders;
        private boolean useIrisTriangles;

        void set(
                SkinModel model,
                float[] retargetedMatrices,
                SkinModel.Part part,
                int[] quads,
                int partColor,
                float partGloss,
                int partLight,
                int overlay,
                boolean irisLevelShaders,
                boolean useIrisTriangles
        ) {
            this.model = model;
            this.retargetedMatrices = retargetedMatrices;
            this.part = part;
            this.quads = quads;
            this.partColor = partColor;
            this.partGloss = partGloss;
            this.partLight = partLight;
            this.overlay = overlay;
            this.irisLevelShaders = irisLevelShaders;
            this.useIrisTriangles = useIrisTriangles;
        }

        void clearRefs() {
            this.model = null;
            this.retargetedMatrices = null;
            this.part = null;
            this.quads = null;
        }

        @Override
        public void render(PoseStack.Pose pose, VertexConsumer consumer) {
            if (irisLevelShaders) {
                SkinRenderer.draw(
                        pose,
                        consumer,
                        model,
                        retargetedMatrices,
                        0.0f,
                        0.0f,
                        part,
                        quads,
                        partColor,
                        partLight,
                        overlay,
                        useIrisTriangles
                );
            } else {
                drawVanillaGlossy(
                        pose,
                        consumer,
                        model,
                        retargetedMatrices,
                        part,
                        quads,
                        partColor,
                        partGloss,
                        partLight,
                        overlay
                );
            }
        }
    }

    /**
     * Skins a {@link SkinModel.Part} in vanilla quad mode with crisp view-space Blinn-Phong latex
     * specular rim highlights (modulated by {@code LATEX_GLOSS}) without mutating shared
     * {@link SkinModel} buffers.
     */
    private static void drawVanillaGlossy(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            SkinModel model,
            float[] boneMatrices,
            SkinModel.Part part,
            int[] quads,
            int baseColorArgb,
            float glossStrength,
            int light,
            int overlay
    ) {
        int boneCount = model.boneCount();
        if (posMatScratch.length < boneCount * 12) {
            posMatScratch = new float[boneCount * 12];
        }
        if (normMatScratch.length < boneCount * 9) {
            normMatScratch = new float[boneCount * 9];
        }
        Matrix4f poseMat = pose.pose();
        Matrix3f normMat = pose.normal();
        SkinFeatureRenderer.premultiplyBones(boneMatrices, boneCount, poseMat, normMat, posMatScratch, normMatScratch);

        int firstVert = part.firstVertex();
        int vertCount = part.vertexCount();
        if (vertScratch.length < vertCount * 6) {
            vertScratch = new float[vertCount * 6];
        }

        float[] verts = model.vertices;
        short[] indices = model.boneIndices;
        float[] weights = model.boneWeights;

        // Skin all vertices of this part once
        for (int local = 0; local < vertCount; local++) {
            int vi = firstVert + local;
            int vo = vi * SkinModel.VERTEX_FLOATS;
            int io = vi * SkinModel.INFLUENCES;
            float vx = verts[vo];
            float vy = verts[vo + 1];
            float vz = verts[vo + 2];
            float nx = verts[vo + 3];
            float ny = verts[vo + 4];
            float nz = verts[vo + 5];

            float px = 0.0f, py = 0.0f, pz = 0.0f;
            float tnx = 0.0f, tny = 0.0f, tnz = 0.0f;

            float w0 = weights[io];
            float w1 = weights[io + 1];
            if (w1 == 0.0f) {
                int b = indices[io] & 0xFFFF;
                if (b >= boneCount) {
                    b = 0;
                }
                int pm = b * 12;
                int nm = b * 9;
                px = posMatScratch[pm] * vx + posMatScratch[pm + 3] * vy + posMatScratch[pm + 6] * vz + posMatScratch[pm + 9];
                py = posMatScratch[pm + 1] * vx + posMatScratch[pm + 4] * vy + posMatScratch[pm + 7] * vz + posMatScratch[pm + 10];
                pz = posMatScratch[pm + 2] * vx + posMatScratch[pm + 5] * vy + posMatScratch[pm + 8] * vz + posMatScratch[pm + 11];
                tnx = normMatScratch[nm] * nx + normMatScratch[nm + 3] * ny + normMatScratch[nm + 6] * nz;
                tny = normMatScratch[nm + 1] * nx + normMatScratch[nm + 4] * ny + normMatScratch[nm + 7] * nz;
                tnz = normMatScratch[nm + 2] * nx + normMatScratch[nm + 5] * ny + normMatScratch[nm + 8] * nz;
            } else {
                for (int k = 0; k < SkinModel.INFLUENCES; k++) {
                    float w = weights[io + k];
                    if (w <= 0.0f) {
                        continue;
                    }
                    int b = indices[io + k] & 0xFFFF;
                    if (b >= boneCount) {
                        b = 0;
                    }
                    int pm = b * 12;
                    int nm = b * 9;
                    px += w * (posMatScratch[pm] * vx + posMatScratch[pm + 3] * vy + posMatScratch[pm + 6] * vz + posMatScratch[pm + 9]);
                    py += w * (posMatScratch[pm + 1] * vx + posMatScratch[pm + 4] * vy + posMatScratch[pm + 7] * vz + posMatScratch[pm + 10]);
                    pz += w * (posMatScratch[pm + 2] * vx + posMatScratch[pm + 5] * vy + posMatScratch[pm + 8] * vz + posMatScratch[pm + 11]);
                    tnx += w * (normMatScratch[nm] * nx + normMatScratch[nm + 3] * ny + normMatScratch[nm + 6] * nz);
                    tny += w * (normMatScratch[nm + 1] * nx + normMatScratch[nm + 4] * ny + normMatScratch[nm + 7] * nz);
                    tnz += w * (normMatScratch[nm + 2] * nx + normMatScratch[nm + 5] * ny + normMatScratch[nm + 8] * nz);
                }
            }

            float nLen = (float) Math.sqrt(tnx * tnx + tny * tny + tnz * tnz);
            if (nLen > 1.0e-5f) {
                float inv = 1.0f / nLen;
                tnx *= inv;
                tny *= inv;
                tnz *= inv;
            } else {
                tnx = 0.0f;
                tny = 1.0f;
                tnz = 0.0f;
            }

            int so = local * 6;
            vertScratch[so] = px;
            vertScratch[so + 1] = py;
            vertScratch[so + 2] = pz;
            vertScratch[so + 3] = tnx;
            vertScratch[so + 4] = tny;
            vertScratch[so + 5] = tnz;
        }

        int baseA = (baseColorArgb >>> 24) & 0xFF;
        int baseR = (baseColorArgb >>> 16) & 0xFF;
        int baseG = (baseColorArgb >>> 8) & 0xFF;
        int baseB = baseColorArgb & 0xFF;
        boolean applyGloss = glossStrength > 0.02f && !part.translucent();

        // Key light half-vector in view-aligned space for crisp wet latex specular sheen
        final float hx = 0.28f;
        final float hy = 0.72f;
        final float hz = 0.635f;

        for (int q = 0; q < quads.length; q++) {
            int vi = quads[q];
            int local = vi - firstVert;
            if (local < 0 || local >= vertCount) {
                continue;
            }
            int so = local * 6;
            int vo = vi * SkinModel.VERTEX_FLOATS;
            float px = vertScratch[so];
            float py = vertScratch[so + 1];
            float pz = vertScratch[so + 2];
            float tnx = vertScratch[so + 3];
            float tny = vertScratch[so + 4];
            float tnz = vertScratch[so + 5];

            int argb = baseColorArgb;
            if (applyGloss) {
                float ndoth = Math.max(0.0f, tnx * hx + tny * hy + tnz * hz);
                // Sharp tight Blinn-Phong highlight + soft Fresnel edge sheen
                float spec = ndoth * ndoth;
                spec *= spec;
                spec *= spec; // pow 8
                spec *= spec; // pow 16
                float fresnel = 1.0f - Math.min(1.0f, Math.abs(tnz));
                fresnel = fresnel * fresnel * 0.14f;
                float boost = Math.min(0.65f, (spec * 0.55f + fresnel) * glossStrength);
                int r = Math.min(255, baseR + Math.round((255 - baseR) * boost));
                int g = Math.min(255, baseG + Math.round((255 - baseG) * boost));
                int b = Math.min(255, baseB + Math.round((255 - baseB) * boost));
                argb = (baseA << 24) | (r << 16) | (g << 8) | b;
            }

            consumer.addVertex(
                    px, py, pz,
                    argb,
                    verts[vo + 6], verts[vo + 7],
                    overlay,
                    light,
                    tnx, tny, tnz
            );
        }
    }

    private static FbxRetargeter.RigDescriptor rigDescriptorFor(SkinModel model, @Nullable String[] boneNames) {
        int slot = System.identityHashCode(model) & FAST_CACHE_MASK;
        if (boneNames == null) {
            if (FAST_RIG_MODELS[slot] == model && FAST_RIG_DESCS[slot] != null) {
                return FAST_RIG_DESCS[slot];
            }
            FbxRetargeter.RigDescriptor cached = RIG_CACHE.get(model);
            if (cached != null) {
                FAST_RIG_MODELS[slot] = model;
                FAST_RIG_DESCS[slot] = cached;
                return cached;
            }
        }
        int[] rolesCopy = new int[FbxRetargeter.BoneRole.COUNT];
        Arrays.fill(rolesCopy, -1);
        int copyLen = Math.min(model.roles.length, rolesCopy.length);
        System.arraycopy(model.roles, 0, rolesCopy, 0, copyLen);

        byte[] kinds = (model.extras != null && model.extras.kinds() != null)
                ? model.extras.kinds()
                : null;

        FbxRetargeter.RigDescriptor descriptor = new FbxRetargeter.RigDescriptor(
                model.parents,
                model.pivots,
                rolesCopy,
                boneNames,
                kinds
        );
        if (boneNames == null) {
            RIG_CACHE.put(model, descriptor);
            FAST_RIG_MODELS[slot] = model;
            FAST_RIG_DESCS[slot] = descriptor;
        }
        return descriptor;
    }

    /**
     * Computes the exact front chrome D-ring bottom-wire leash anchor on {@code latex_collar.fbx}
     * or {@code reinforced_collar.fbx} in the baked collar's own {@code SkinModel} coordinates
     * ({@code -Z} forward, {@code +Y} down).
     *
     * <p>Uses the slot's calibrated NECK offset ({@link FbxWearableLayer#getDefaultCollarDRingOffset})
     * scaled by the baked collar's {@code HIPS -> HEAD} span relative to Callie's reference span so
     * {@link FbxRetargeter} maps it dead-center onto the chrome D-ring bottom wire on Callie
     * (sub-micrometer accuracy) and scales it proportionally on every custom player avatar. Falls
     * back to the anterior-most {@code -Z} vertex cluster if humanoid roles are absent.
     */
    private static Vector3f computeCollarFrontDRing(
            SkinModel model,
            FbxAvatarProfile profile,
            FbxWearableSlot slot
    ) {
        Vector3f calibrated = FbxWearableLayer.getDefaultCollarDRingOffset(profile, slot, new Vector3f());
        float refHipsToHead = FbxWearableLayer.referenceHipsToHead(profile);
        int neck = model.bone(Role.NECK);
        int hips = model.bone(Role.HIPS);
        int head = model.bone(Role.HEAD);
        if (neck >= 0 && hips >= 0 && head >= 0) {
            Vector3f pHips = model.pivot(hips, new Vector3f());
            Vector3f pHead = model.pivot(head, new Vector3f());
            float hipsToHead = pHips.distance(pHead);
            if (Float.isFinite(hipsToHead) && hipsToHead > 1.0e-3f) {
                float scaleToCollar = hipsToHead / refHipsToHead;
                Vector3f pNeck = model.pivot(neck, new Vector3f());
                return pNeck.add(
                        calibrated.x * scaleToCollar,
                        calibrated.y * scaleToCollar,
                        calibrated.z * scaleToCollar
                );
            }
        }

        int vCount = model.vertexCount();
        float minZ = Float.POSITIVE_INFINITY;
        for (int i = 0; i < vCount; i++) {
            float z = model.vertices[i * SkinModel.VERTEX_FLOATS + 2];
            if (Float.isFinite(z) && z < minZ) {
                minZ = z;
            }
        }
        if (!Float.isFinite(minZ)) {
            if (neck >= 0) {
                Vector3f p = model.pivot(neck, new Vector3f());
                return p.add(calibrated.x, calibrated.y, calibrated.z);
            }
            return new Vector3f(calibrated.x, 0.08f, calibrated.z);
        }

        float sx = 0.0f, sy = 0.0f, sz = 0.0f;
        int hits = 0;
        float threshold = minZ + 0.015f;
        for (int i = 0; i < vCount; i++) {
            int o = i * SkinModel.VERTEX_FLOATS;
            float z = model.vertices[o + 2];
            if (z <= threshold) {
                sx += model.vertices[o];
                sy += model.vertices[o + 1];
                sz += z;
                hits++;
            }
        }
        if (hits > 0) {
            return new Vector3f(sx / hits, sy / hits, sz / hits);
        }
        return new Vector3f(0.0f, 0.08f, minZ);
    }

    /**
     * Splits {@code latex_catsuit.fbx} quads cleanly into upper-body (chestpiece) and lower-body
     * (leggings) subsets so wearing only {@code latex_catsuit_chest} OR {@code latex_catsuit_leggings}
     * renders only the equipped half while wearing both renders the seamless full suit.
     */
    private static int[][] computeCatsuitSubQuads(SkinModel model, boolean upperHalf) {
        int leftLeg = model.bone(Role.LEFT_UPPER_LEG);
        int rightLeg = model.bone(Role.RIGHT_UPPER_LEG);
        boolean[] legBones = new boolean[model.boneCount()];
        if (leftLeg >= 0) {
            boolean[] sub = model.subtree(leftLeg);
            for (int i = 0; i < sub.length; i++) {
                legBones[i] |= sub[i];
            }
        }
        if (rightLeg >= 0) {
            boolean[] sub = model.subtree(rightLeg);
            for (int i = 0; i < sub.length; i++) {
                legBones[i] |= sub[i];
            }
        }

        int hipsBone = model.bone(Role.HIPS);
        float waistY = hipsBone >= 0 ? model.pivots[hipsBone * 3 + 1] : 0.75f;

        int[][] result = new int[model.parts.size()][];
        for (int p = 0; p < model.parts.size(); p++) {
            int[] srcQuads = model.parts.get(p).quads();
            int[] filtered = new int[srcQuads.length];
            int out = 0;
            for (int q = 0; q + 3 < srcQuads.length; q += 4) {
                int legVotes = 0;
                float avgY = 0.0f;
                for (int c = 0; c < 4; c++) {
                    int vi = srcQuads[q + c];
                    int primaryBone = model.boneIndices[vi * SkinModel.INFLUENCES] & 0xFFFF;
                    if (primaryBone < legBones.length && legBones[primaryBone]) {
                        legVotes++;
                    }
                    avgY += model.vertices[vi * SkinModel.VERTEX_FLOATS + 1];
                }
                avgY *= 0.25f;
                // In SkinModel Y-down space, larger Y is lower toward feet.
                boolean isLower = legVotes >= 2 || avgY > waistY + 0.03f;
                if (upperHalf != isLower) {
                    filtered[out++] = srcQuads[q];
                    filtered[out++] = srcQuads[q + 1];
                    filtered[out++] = srcQuads[q + 2];
                    filtered[out++] = srcQuads[q + 3];
                }
            }
            result[p] = Arrays.copyOf(filtered, out);
        }
        return result;
    }

    /**
     * In-memory {@link SkinBaker.Images} adapter feeding our resource-pack PNG bytes directly into
     * {@link SkinBaker#bake(byte[], ModelSettings, SkinBaker.Images, int)}.
     */
    private static final class WearableImages implements SkinBaker.Images {
        private final String modelName;
        private final Map<String, byte[]> files = new ConcurrentHashMap<>();
        private final Map<String, SkinBaker.Ready> cache = new ConcurrentHashMap<>();

        WearableImages(
                String modelName,
                @Nullable byte[] basePng,
                @Nullable byte[] normalPng,
                @Nullable byte[] specularPng
        ) {
            this.modelName = modelName;
            if (basePng != null && basePng.length > 0) {
                files.put(modelName + "_base.png", basePng);
            }
            if (normalPng != null && normalPng.length > 0) {
                files.put(modelName + "_n.png", normalPng);
            }
            if (specularPng != null && specularPng.length > 0) {
                files.put(modelName + "_s.png", specularPng);
            }
        }

        @Override
        public @Nullable String locate(List<String> wanted) {
            if (wanted != null) {
                for (String w : wanted) {
                    if (w == null) {
                        continue;
                    }
                    String low = w.toLowerCase(Locale.ROOT);
                    for (String key : files.keySet()) {
                        if (low.endsWith(key.toLowerCase(Locale.ROOT))) {
                            return key;
                        }
                    }
                }
            }
            String baseKey = modelName + "_base.png";
            return files.containsKey(baseKey) ? baseKey : null;
        }

        @Override
        public Collection<String> guessable() {
            return files.keySet();
        }

        @Override
        public @Nullable byte[] read(String key) {
            return key != null ? files.get(key) : null;
        }

        @Override
        public String model() {
            return modelName;
        }

        @Override
        public @Nullable TextureData decode(byte[] bytes) {
            if (bytes == null || bytes.length == 0) {
                return null;
            }
            try {
                BufferedImage img = ImageIO.read(new ByteArrayInputStream(bytes));
                if (img == null) {
                    return null;
                }
                int w = img.getWidth();
                int h = img.getHeight();
                int[] argb = img.getRGB(0, 0, w, h, null, 0, w);
                return new TextureData(w, h, argb);
            } catch (IOException | RuntimeException e) {
                return null;
            }
        }

        @Override
        public byte[] encodePng(TextureData data) throws IOException {
            BufferedImage img = new BufferedImage(data.width(), data.height(), BufferedImage.TYPE_INT_ARGB);
            img.setRGB(0, 0, data.width(), data.height(), data.argb(), 0, data.width());
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            ImageIO.write(img, "png", baos);
            return baos.toByteArray();
        }

        @Override
        public Map<String, SkinBaker.Ready> cache() {
            return cache;
        }
    }

    /**
     * Mipped GPU texture provider matching {@code SkinInstance$PngTexture} that uploads crisp
     * base PNG textures and hooks paired LabPBR normal+specular maps directly into {@link IrisPbr}.
     */
    private static final class WearablePbrTextureProvider extends TextureProviderMipped2d {
        private final byte[] png;
        private final @Nullable IrisPbr.PbrKey pbrKey;

        WearablePbrTextureProvider(byte[] png, @Nullable IrisPbr.PbrKey pbrKey) {
            super(4);
            this.png = png;
            this.pbrKey = pbrKey;
        }

        @Override
        public TextureContents prepareState(ResourceManager resourceManager, Identifier id) throws IOException {
            return new TextureContents(
                    NativeImage.read(png),
                    new TextureMetadataSection(true, false, MipmapStrategy.AUTO, 0.0f)
            );
        }

        @Override
        public TextureResources createTexture(TextureContents contents, Identifier id) {
            TextureResources resources = super.createTexture(contents, id);
            if (pbrKey != null) {
                IrisPbr.track(resources.texture(), pbrKey);
            }
            return resources;
        }

        @Override
        public void releaseTexture(TextureResources resources) {
            if (pbrKey != null) {
                IrisPbr.release(resources.texture());
            }
            super.releaseTexture(resources);
        }
    }
}
