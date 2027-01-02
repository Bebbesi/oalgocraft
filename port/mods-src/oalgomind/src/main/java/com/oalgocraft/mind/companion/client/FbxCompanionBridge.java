package com.oalgocraft.mind.companion.client;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.core.OalgoMindConfig;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicReferenceArray;
import java.util.function.BiConsumer;
import java.util.function.Consumer;
import java.util.stream.Stream;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.world.entity.LivingEntity;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Strictly isolated, reflection/MethodHandle-only optional client bridge to FBXCraft's
 * {@code dev.fbxskins.client.FbxEntityApi}.
 *
 * <p>Contains ZERO compile-time {@code dev.fbxskins.*} imports or bytecode references so
 * OalgoMind compiles, boots, renders 64x64 PNG companion skins, and passes 100% of unit tests
 * even when {@code fbxskins} is not installed or an older version is present.
 */
public final class FbxCompanionBridge {
    public static final String DEFAULT_API_CLASS = "dev.fbxskins.client.FbxEntityApi";
    public static final String DEFAULT_ENTITY_GOGOLOCO_JSON =
            "{\"pose\":\"off\",\"heightOffset\":0.0,\"poseLock\":false}";
    public static final String DEFAULT_ANIMATIONS_CATALOG_JSON =
            "{\"count\":0,\"totalCount\":0,\"packCount\":0,\"categories\":[],\"clips\":[]}";
    public static final String DEFAULT_ENTITY_ANIMATION_STATE_JSON =
            "{\"active\":false,\"explicitBase\":false,\"explicitOverlay\":false,"
                    + "\"blending\":false,\"baseWeight\":0.0,\"overlayWeight\":0.0}";
    public static final String DEFAULT_CLIP_SOURCE_INFO_JSON =
            "{\"totalCount\":0,\"bakedCount\":0,\"proceduralCount\":0,\"loadedBakedCount\":0,"
                    + "\"packCount\":0,\"bakedRatio\":0.0,\"categories\":[]}";
    public static final float MIN_GOGOLOCO_HEIGHT_OFFSET = -1.0f;
    public static final float MAX_GOGOLOCO_HEIGHT_OFFSET = 1.5f;
    public static final float DEFAULT_ANIMATION_SPEED = 1.0f;
    public static final float MIN_ANIMATION_SPEED = 0.1f;
    public static final float MAX_ANIMATION_SPEED = 4.0f;
    public static final float DEFAULT_ANIMATION_BLEND_SEC = 0.30f;
    public static final float MIN_ANIMATION_BLEND_SEC = 0.0f;
    public static final float MAX_ANIMATION_BLEND_SEC = 3.0f;
    public static final float MIN_EXPRESSION_BLEND_SEC = 0.05f;
    public static final float MAX_EXPRESSION_BLEND_SEC = 2.0f;
    public static final float DEFAULT_EXPRESSION_BLEND_SEC = 0.25f;
    public static final float MAX_LOOK_YAW_DEG = 75.0f;
    public static final float MAX_LOOK_PITCH_DEG = 45.0f;
    public static final double DEFAULT_OWNER_LOOK_RANGE = 12.0;
    public static final double EXPLICIT_TARGET_LOOK_RANGE = 18.0;

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.fbx");
    private static final int MAX_MOUTH_CACHE_ENTRIES = 256;
    private static final int PARSE_CACHE_SIZE = 16;
    private static final int PARSE_CACHE_MASK = PARSE_CACHE_SIZE - 1;
    private static final String DEFAULT_GOGOLOCO_STORAGE_JSON =
            "{\"heightOffset\":0.0,\"poseLock\":false,\"autoStand\":true}";

    private static final ConcurrentHashMap<UUID, EntityBridgeState> ENTITY_STATE =
            new ConcurrentHashMap<>();
    private static volatile EntityBridgeState lastEntityState = null;

    private static final AtomicReferenceArray<GoGoParseCacheSlot> GOGO_PARSE_CACHE =
            new AtomicReferenceArray<>(PARSE_CACHE_SIZE);
    private static final AtomicReferenceArray<AnimParseCacheSlot> ANIM_PARSE_CACHE =
            new AtomicReferenceArray<>(PARSE_CACHE_SIZE);
    private static final AtomicReferenceArray<ExprParseCacheSlot> EXPR_PARSE_CACHE =
            new AtomicReferenceArray<>(PARSE_CACHE_SIZE);
    private static final AtomicReferenceArray<EffectiveMenuCacheSlot> EFFECTIVE_MENU_CACHE =
            new AtomicReferenceArray<>(PARSE_CACHE_SIZE);
    private static final Object INIT_LOCK = new Object();

    private static final class EntityBridgeState {
        final UUID entityId;
        volatile float mouthOpenness = 0.0f;
        volatile boolean mouthTracked = false;
        volatile boolean speakingTracked = false;
        volatile String lastSyncedModel = null;
        volatile String lastSyncedMenuJson = null;
        volatile SyncedAnimationSnapshot lastSyncedAnim = null;
        volatile SyncedExpressionSnapshot lastSyncedExpr = null;
        volatile String lastSyncedExprJson = null;
        volatile int lastSyncedExprJsonHash = 0;
        volatile boolean lastSyncedExprJsonSet = false;
        volatile boolean hasSmoothLook = false;
        volatile float smoothLookYaw = 0.0f;
        volatile float smoothLookPitch = 0.0f;
        volatile float smoothLookLastAge = 0.0f;

        EntityBridgeState(UUID entityId) {
            this.entityId = entityId;
        }

        boolean isTrackedForClear() {
            return mouthTracked
                    || speakingTracked
                    || lastSyncedModel != null
                    || lastSyncedAnim != null
                    || lastSyncedExpr != null
                    || hasSmoothLook;
        }
    }

    private record GoGoParseCacheSlot(String raw, int hash, GoGoLocoRenderParams params) {
    }

    private record AnimParseCacheSlot(String raw, int hash, AnimationRenderParams params) {
    }

    private record ExprParseCacheSlot(String raw, int hash, ExpressionWeightsRenderParams params) {
    }

    private record EffectiveMenuCacheSlot(
            String menuJson,
            int menuHash,
            String legacyPath,
            EffectiveMenuState result
    ) {
    }

    /**
     * Cached client render-frame menu key and effective overrides after optional v5 legacy
     * fallback expression stripping.
     */
    public record EffectiveMenuState(String menuKey, Map<String, Float> menuOverrides) {
        public static final EffectiveMenuState EMPTY = new EffectiveMenuState("{}", Map.of());
    }

    private record SyncedExpressionSnapshot(Map<String, Float> weights, float blendSec) {
    }

    private record SyncedAnimationSnapshot(
            String animId,
            float speed,
            float blendSec,
            boolean loop,
            String layer,
            long startedAtTick,
            boolean active
    ) {
    }

    private static final ApiHandles ABSENT = new ApiHandles(
            null, null, null, null, null, null, null, null, null, null, null, null,
            null, null, null, null, null, null, null,
            null, null,
            null, null, null, null, null,
            null, null, null,
            false, false, false, false, false
    );

    private static volatile String apiClassName = DEFAULT_API_CLASS;
    private static volatile ApiHandles handles = null;

    private FbxCompanionBridge() {
    }

    /**
     * Parsed client-side GoGoLoco render parameters extracted from the entity's synced
     * {@code fbxGoGoLocoJson}.
     */
    public record GoGoLocoRenderParams(float heightOffset, boolean poseLock, boolean autoStand) {
        public static final GoGoLocoRenderParams DEFAULT = new GoGoLocoRenderParams(0.0f, false, true);

        public GoGoLocoRenderParams {
            heightOffset = clampGoGoLocoHeightOffset(heightOffset);
        }
    }

    /**
     * Parsed client-side Wave 2 v4 skeletal animation parameters extracted from the entity's
     * synced {@code animationJson}.
     */
    public record AnimationRenderParams(
            String animId,
            float speed,
            float blendSec,
            boolean loop,
            String layer,
            long startedAtTick,
            float durationSec,
            String expressionHint,
            String targetUuid,
            Float targetYaw,
            Float targetPitch
    ) {
        public static final AnimationRenderParams EMPTY = new AnimationRenderParams(
                "",
                DEFAULT_ANIMATION_SPEED,
                DEFAULT_ANIMATION_BLEND_SEC,
                false,
                "FULL_BODY",
                0L,
                0.0f,
                "",
                "",
                null,
                null
        );

        public AnimationRenderParams {
            animId = animId == null ? "" : animId.trim();
            speed = clampAnimationSpeed(speed);
            blendSec = clampAnimationBlendSec(blendSec);
            layer = (layer == null || layer.isBlank()) ? "FULL_BODY" : layer.trim().toUpperCase(Locale.ROOT);
            startedAtTick = Math.max(0L, startedAtTick);
            durationSec = (Float.isFinite(durationSec) && durationSec > 0.0f) ? durationSec : 0.0f;
            expressionHint = expressionHint == null ? "" : expressionHint.trim();
            targetUuid = targetUuid == null ? "" : targetUuid.trim();
            targetYaw = (targetYaw != null && Float.isFinite(targetYaw)) ? wrapDegrees(targetYaw) : null;
            targetPitch = (targetPitch != null && Float.isFinite(targetPitch))
                    ? Math.max(-85.0f, Math.min(85.0f, targetPitch)) : null;
        }

        public boolean isClearToken() {
            return isClearAnimationToken(animId);
        }

        public boolean hasActiveAnimation() {
            return !animId.isEmpty() && !isClearToken();
        }

        public boolean hasLookTarget() {
            return targetYaw != null || targetPitch != null;
        }
    }

    /**
     * Parsed client-side FBXCraft v5 smooth expression crossfade parameters synced from the
     * server's {@code CompanionAutoEmoteController} via {@code OalgoCompanionEntity}.
     */
    public record ExpressionWeightsRenderParams(
            Map<String, Float> weights,
            float blendSec,
            String legacyFallbackPath,
            boolean active
    ) {
        public static final ExpressionWeightsRenderParams EMPTY =
                new ExpressionWeightsRenderParams(Map.of(), DEFAULT_EXPRESSION_BLEND_SEC, "", false);

        public ExpressionWeightsRenderParams {
            weights = weights == null || weights.isEmpty() ? Map.of() : Collections.unmodifiableMap(new LinkedHashMap<>(weights));
            blendSec = clampExpressionBlendSec(blendSec);
            legacyFallbackPath = legacyFallbackPath == null ? "" : legacyFallbackPath.trim();
        }
    }

    /**
     * Smoothed relative head/eye gaze target in Minecraft degrees ({@code +relYawDeg} = entity's right,
     * {@code +relPitchDeg} = down).
     */
    public record LookTargetAngles(float relYawDeg, float relPitchDeg, boolean active) {
        public static final LookTargetAngles INACTIVE = new LookTargetAngles(0.0f, 0.0f, false);

        public LookTargetAngles {
            relYawDeg = clampLookYawDeg(relYawDeg);
            relPitchDeg = clampLookPitchDeg(relPitchDeg);
        }
    }

    private record ApiHandles(
            MethodHandle isAvailable,
            MethodHandle registerExternalModel,
            MethodHandle hasModel,
            MethodHandle preloadModel,
            MethodHandle attach,
            MethodHandle createLayer,
            MethodHandle listAvailableModels,
            MethodHandle listMenuItems,
            MethodHandle listPoses,
            MethodHandle setEntityMenuValue,
            MethodHandle getEntityMenuState,
            MethodHandle clearEntityState,
            // Optional v2 FbxEntityApi extensions (gracefully null on older fbxskins builds)
            MethodHandle getMenuCatalogJson,
            MethodHandle applyEntityPreset,
            MethodHandle setEntityMenuBatch,
            MethodHandle resetEntityMenu,
            MethodHandle getGoGoLocoOptionsJson,
            MethodHandle setEntityGoGoLoco,
            MethodHandle getEntityGoGoLocoJson,
            // Optional v3 FbxEntityApi extensions (gracefully null on v1/v2 fbxskins builds)
            MethodHandle openEntityRadialMenu,
            MethodHandle renderEntityPreview,
            // Optional v4 FbxEntityApi extensions (gracefully null on v1/v2/v3 fbxskins builds)
            MethodHandle setEntityAnimation,
            MethodHandle clearEntityAnimation,
            MethodHandle listAnimationsJson,
            MethodHandle getEntityAnimationStateJson,
            MethodHandle setEntityLookTarget,
            // Optional v5 FbxEntityApi extensions (gracefully null on v1/v2/v3/v4 fbxskins builds)
            MethodHandle setEntitySpeakingState,
            MethodHandle setEntityExpressionWeights,
            MethodHandle getClipSourceInfoJson,
            // Precomputed capability flags (trusted final record fields)
            boolean hasV3Radial,
            boolean hasV3Preview,
            boolean hasV4Anim,
            boolean hasV4Look,
            boolean hasV5
    ) {
    }

    private static ApiHandles resolveHandles() {
        ApiHandles h = handles;
        if (h != null) {
            return h == ABSENT ? null : h;
        }
        return resolveHandlesSlow();
    }

    private static ApiHandles resolveHandlesSlow() {
        synchronized (INIT_LOCK) {
            ApiHandles h = handles;
            if (h != null) {
                return h == ABSENT ? null : h;
            }
            ApiHandles resolved = lookupApiHandles(apiClassName);
            handles = (resolved != null) ? resolved : ABSENT;
            return resolved;
        }
    }

    private static boolean isHandleAvailable(ApiHandles h) {
        if (h == null || h.isAvailable == null) {
            return false;
        }
        try {
            return (boolean) h.isAvailable.invokeExact();
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.isAvailable failed: {}", t.toString());
            return false;
        }
    }

    private static EntityBridgeState getEntityState(UUID entityId) {
        if (entityId == null) {
            return null;
        }
        EntityBridgeState cached = lastEntityState;
        if (cached != null && entityId.equals(cached.entityId)) {
            return cached;
        }
        EntityBridgeState st = ENTITY_STATE.get(entityId);
        if (st != null) {
            lastEntityState = st;
        }
        return st;
    }

    private static EntityBridgeState getOrCreateEntityState(UUID entityId) {
        EntityBridgeState cached = lastEntityState;
        if (cached != null && entityId.equals(cached.entityId)) {
            return cached;
        }
        EntityBridgeState st = ENTITY_STATE.get(entityId);
        if (st == null) {
            if (ENTITY_STATE.size() > MAX_MOUTH_CACHE_ENTRIES) {
                ENTITY_STATE.clear();
                lastEntityState = null;
            }
            st = ENTITY_STATE.computeIfAbsent(entityId, EntityBridgeState::new);
        }
        lastEntityState = st;
        return st;
    }

    private static ApiHandles lookupApiHandles(String className) {
        if (className == null || className.isBlank()) {
            return null;
        }
        try {
            ClassLoader cl = FbxCompanionBridge.class.getClassLoader();
            Class<?> apiClass = Class.forName(className, false, cl);
            MethodHandles.Lookup lookup = MethodHandles.publicLookup();

            MethodHandle isAvailable = lookup.findStatic(apiClass, "isAvailable",
                    MethodType.methodType(boolean.class));
            MethodHandle registerExternalModel = findOptionalStatic(lookup, apiClass, "registerExternalModel",
                    MethodType.methodType(void.class, String.class, Path.class));
            MethodHandle hasModel = findOptionalStatic(lookup, apiClass, "hasModel",
                    MethodType.methodType(boolean.class, String.class));
            MethodHandle preloadModel = findOptionalStatic(lookup, apiClass, "preloadModel",
                    MethodType.methodType(void.class, String.class));
            MethodHandle attach = lookup.findStatic(apiClass, "attach",
                    MethodType.methodType(boolean.class,
                            LivingEntity.class,
                            AvatarRenderState.class,
                            String.class,
                            float.class,
                            String.class,
                            Map.class));
            MethodHandle createLayer = lookup.findStatic(apiClass, "createLayer",
                    MethodType.methodType(RenderLayer.class, RenderLayerParent.class));
            MethodHandle listAvailableModels = findOptionalStatic(lookup, apiClass, "listAvailableModels",
                    MethodType.methodType(List.class));
            MethodHandle listMenuItems = findOptionalStatic(lookup, apiClass, "listMenuItems",
                    MethodType.methodType(List.class, String.class));
            MethodHandle listPoses = findOptionalStatic(lookup, apiClass, "listPoses",
                    MethodType.methodType(List.class));
            MethodHandle setEntityMenuValue = findOptionalStatic(lookup, apiClass, "setEntityMenuValue",
                    MethodType.methodType(boolean.class, UUID.class, String.class, String.class, float.class));
            MethodHandle getEntityMenuState = findOptionalStatic(lookup, apiClass, "getEntityMenuState",
                    MethodType.methodType(Map.class, UUID.class));
            MethodHandle clearEntityState = findOptionalStatic(lookup, apiClass, "clearEntityState",
                    MethodType.methodType(void.class, UUID.class));

            // Optional v2 FbxEntityApi methods (null-safe on older fbxskins versions)
            MethodHandle getMenuCatalogJson = findOptionalStatic(lookup, apiClass, "getMenuCatalogJson",
                    MethodType.methodType(String.class, String.class));
            MethodHandle applyEntityPreset = findOptionalStatic(lookup, apiClass, "applyEntityPreset",
                    MethodType.methodType(boolean.class, UUID.class, String.class, String.class));
            MethodHandle setEntityMenuBatch = findOptionalStatic(lookup, apiClass, "setEntityMenuBatch",
                    MethodType.methodType(boolean.class, UUID.class, String.class, Map.class));
            MethodHandle resetEntityMenu = findOptionalStatic(lookup, apiClass, "resetEntityMenu",
                    MethodType.methodType(boolean.class, UUID.class, String.class));
            MethodHandle getGoGoLocoOptionsJson = findOptionalStatic(lookup, apiClass, "getGoGoLocoOptionsJson",
                    MethodType.methodType(String.class));
            MethodHandle setEntityGoGoLoco = findOptionalStatic(lookup, apiClass, "setEntityGoGoLoco",
                    MethodType.methodType(boolean.class, UUID.class, String.class, float.class, boolean.class));
            MethodHandle getEntityGoGoLocoJson = findOptionalStatic(lookup, apiClass, "getEntityGoGoLocoJson",
                    MethodType.methodType(String.class, UUID.class));

            // Optional v3 FbxEntityApi methods (null-safe on v1/v2 fbxskins builds)
            MethodHandle openEntityRadialMenu = findOptionalStatic(lookup, apiClass, "openEntityRadialMenu",
                    MethodType.methodType(boolean.class,
                            Screen.class,
                            LivingEntity.class,
                            String.class,
                            String.class,
                            BiConsumer.class,
                            Consumer.class,
                            Runnable.class,
                            Consumer.class));
            MethodHandle renderEntityPreview = findOptionalStatic(lookup, apiClass, "renderEntityPreview",
                    MethodType.methodType(boolean.class,
                            GuiGraphicsExtractor.class,
                            int.class,
                            int.class,
                            int.class,
                            float.class,
                            float.class,
                            UUID.class,
                            String.class,
                            String.class,
                            Map.class));

            // Optional v4 FbxEntityApi methods (null-safe on v1/v2/v3 fbxskins builds)
            MethodHandle setEntityAnimation = findOptionalStatic(lookup, apiClass, "setEntityAnimation",
                    MethodType.methodType(boolean.class,
                            UUID.class,
                            String.class,
                            float.class,
                            float.class,
                            boolean.class,
                            String.class));
            MethodHandle clearEntityAnimation = findOptionalStatic(lookup, apiClass, "clearEntityAnimation",
                    MethodType.methodType(boolean.class, UUID.class, String.class, float.class));
            MethodHandle listAnimationsJson = findOptionalStatic(lookup, apiClass, "listAnimationsJson",
                    MethodType.methodType(String.class));
            MethodHandle getEntityAnimationStateJson = findOptionalStatic(lookup, apiClass, "getEntityAnimationStateJson",
                    MethodType.methodType(String.class, UUID.class));
            MethodHandle setEntityLookTarget = findOptionalStatic(lookup, apiClass, "setEntityLookTarget",
                    MethodType.methodType(boolean.class, UUID.class, float.class, float.class));

            // Optional v5 FbxEntityApi methods (null-safe on v1/v2/v3/v4 fbxskins builds)
            MethodHandle setEntitySpeakingState = findOptionalStatic(lookup, apiClass, "setEntitySpeakingState",
                    MethodType.methodType(boolean.class, UUID.class, boolean.class, float.class));
            MethodHandle setEntityExpressionWeights = findOptionalStatic(lookup, apiClass, "setEntityExpressionWeights",
                    MethodType.methodType(boolean.class, UUID.class, Map.class, float.class));
            MethodHandle getClipSourceInfoJson = findOptionalStatic(lookup, apiClass, "getClipSourceInfoJson",
                    MethodType.methodType(String.class));

            boolean hasV3Radial = openEntityRadialMenu != null;
            boolean hasV3Preview = renderEntityPreview != null;
            boolean hasV4Anim = setEntityAnimation != null && clearEntityAnimation != null;
            boolean hasV4Look = setEntityLookTarget != null;
            boolean v5Api = setEntitySpeakingState != null
                    && setEntityExpressionWeights != null
                    && getClipSourceInfoJson != null;
            LOG.info("[oalgomind] Optional FBXCraft bridge bound to {} (v2={}, v3Radial={}, v3Preview={}, v4Anim={}, v5Api={})",
                    className,
                    setEntityGoGoLoco != null && applyEntityPreset != null,
                    hasV3Radial,
                    hasV3Preview,
                    hasV4Anim && hasV4Look,
                    v5Api);
            return new ApiHandles(
                    isAvailable,
                    registerExternalModel,
                    hasModel,
                    preloadModel,
                    attach,
                    createLayer,
                    listAvailableModels,
                    listMenuItems,
                    listPoses,
                    setEntityMenuValue,
                    getEntityMenuState,
                    clearEntityState,
                    getMenuCatalogJson,
                    applyEntityPreset,
                    setEntityMenuBatch,
                    resetEntityMenu,
                    getGoGoLocoOptionsJson,
                    setEntityGoGoLoco,
                    getEntityGoGoLocoJson,
                    openEntityRadialMenu,
                    renderEntityPreview,
                    setEntityAnimation,
                    clearEntityAnimation,
                    listAnimationsJson,
                    getEntityAnimationStateJson,
                    setEntityLookTarget,
                    setEntitySpeakingState,
                    setEntityExpressionWeights,
                    getClipSourceInfoJson,
                    hasV3Radial,
                    hasV3Preview,
                    hasV4Anim,
                    hasV4Look,
                    v5Api
            );
        } catch (ClassNotFoundException | NoClassDefFoundError ignored) {
            LOG.debug("[oalgomind] Optional FBXCraft API ({}) not present; using 64x64 PNG companion skins", className);
            return null;
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Optional FBXCraft bridge binding failed ({}): {}", className, t.toString());
            return null;
        }
    }

    private static MethodHandle findOptionalStatic(
            MethodHandles.Lookup lookup,
            Class<?> cls,
            String name,
            MethodType type
    ) {
        try {
            return lookup.findStatic(cls, name, type);
        } catch (NoSuchMethodException | IllegalAccessException ignored) {
            return null;
        }
    }

    // -------------------------------------------------------------------------
    // Public Bridge API (v1 core)
    // -------------------------------------------------------------------------

    /** Returns {@code true} when FBXCraft's {@code FbxEntityApi} is installed and active. */
    public static boolean isAvailable() {
        return isHandleAvailable(resolveHandles());
    }

    public static void registerExternalModel(String modelKey, Path modelDir) {
        ApiHandles h = resolveHandles();
        if (h == null || h.registerExternalModel == null || modelKey == null || modelKey.isBlank()) {
            return;
        }
        try {
            h.registerExternalModel.invokeExact(modelKey, modelDir);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.registerExternalModel({}) failed: {}", modelKey, t.toString());
        }
    }

    public static boolean hasModel(String modelKey) {
        ApiHandles h = resolveHandles();
        if (h == null || h.hasModel == null || modelKey == null || modelKey.isBlank()) {
            return false;
        }
        try {
            return (boolean) h.hasModel.invokeExact(modelKey);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.hasModel({}) failed: {}", modelKey, t.toString());
            return false;
        }
    }

    public static void preloadModel(String modelKey) {
        ApiHandles h = resolveHandles();
        if (h == null || h.preloadModel == null || modelKey == null || modelKey.isBlank()) {
            return;
        }
        try {
            h.preloadModel.invokeExact(modelKey);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.preloadModel({}) failed: {}", modelKey, t.toString());
        }
    }

    @SuppressWarnings("unchecked")
    public static RenderLayer<AvatarRenderState, PlayerModel> createLayer(
            RenderLayerParent<AvatarRenderState, PlayerModel> parent
    ) {
        if (parent == null) {
            return null;
        }
        ApiHandles h = resolveHandles();
        if (h == null) {
            return null;
        }
        try {
            RenderLayer<?, ?> layer = (RenderLayer<?, ?>) h.createLayer.invokeExact((RenderLayerParent<?, ?>) parent);
            return (RenderLayer<AvatarRenderState, PlayerModel>) layer;
        } catch (Throwable t) {
            LOG.warn("[oalgomind] FbxEntityApi.createLayer failed: {}", t.toString());
            return null;
        }
    }

    /**
     * Attaches an FBX avatar render state to {@code state} if FBXCraft is installed and
     * {@code modelKey} resolves cleanly; returns {@code false} to fall back gracefully to the
     * 64x64 PNG companion skin.
     */
    @SuppressWarnings("rawtypes")
    public static boolean attach(
            LivingEntity entity,
            AvatarRenderState state,
            String modelKey,
            float mouthOpenness,
            String poseName,
            Map<String, Float> menuOverrides
    ) {
        if (entity == null || state == null || modelKey == null || isBlankFast(modelKey)
                || isFbxDisabledFast(modelKey)) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null) {
            return false;
        }
        try {
            if (!(boolean) h.isAvailable.invokeExact()) {
                return false;
            }
            float clampedMouth = Float.isFinite(mouthOpenness)
                    ? Math.max(0.0f, Math.min(1.0f, mouthOpenness))
                    : 0.0f;
            String safePose = (poseName == null || isBlankFast(poseName)) ? null : poseName;
            Map<String, Float> safeMenu = (menuOverrides == null || menuOverrides.isEmpty()) ? null : menuOverrides;
            return (boolean) h.attach.invokeExact(entity, state, modelKey, clampedMouth, safePose, (Map) safeMenu);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.attach({}) failed: {}", modelKey, t.toString());
            return false;
        }
    }

    public static List<String> listAvailableModels() {
        ApiHandles h = resolveHandles();
        if (h == null || h.listAvailableModels == null) {
            return List.of();
        }
        try {
            List<?> raw = (List<?>) h.listAvailableModels.invokeExact();
            return copyStringList(raw);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.listAvailableModels failed: {}", t.toString());
            return List.of();
        }
    }

    public static List<String> listMenuItems(String modelKey) {
        if (modelKey == null || modelKey.isBlank() || CompanionProfile.isFbxExplicitlyDisabled(modelKey)) {
            return List.of();
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.listMenuItems == null) {
            return List.of();
        }
        try {
            List<?> raw = (List<?>) h.listMenuItems.invokeExact(modelKey);
            return copyStringList(raw);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.listMenuItems({}) failed: {}", modelKey, t.toString());
            return List.of();
        }
    }

    public static List<String> listPoses() {
        ApiHandles h = resolveHandles();
        if (h == null || h.listPoses == null) {
            return List.of();
        }
        try {
            List<?> raw = (List<?>) h.listPoses.invokeExact();
            return copyStringList(raw);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.listPoses failed: {}", t.toString());
            return List.of();
        }
    }

    public static boolean setEntityMenuValue(UUID entityId, String modelKey, String path, float value) {
        if (entityId == null || modelKey == null || modelKey.isBlank() || path == null || path.isBlank()) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.setEntityMenuValue == null) {
            return false;
        }
        try {
            float safeVal = Float.isFinite(value) ? Math.max(0.0f, Math.min(10.0f, value)) : 0.0f;
            return (boolean) h.setEntityMenuValue.invokeExact(entityId, modelKey, path, safeVal);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.setEntityMenuValue failed: {}", t.toString());
            return false;
        }
    }

    public static Map<String, Float> getEntityMenuState(UUID entityId) {
        if (entityId == null) {
            return Map.of();
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.getEntityMenuState == null) {
            return Map.of();
        }
        try {
            Map<?, ?> raw = (Map<?, ?>) h.getEntityMenuState.invokeExact(entityId);
            if (raw == null || raw.isEmpty()) {
                return Map.of();
            }
            Map<String, Float> copy = new LinkedHashMap<>();
            for (Map.Entry<?, ?> e : raw.entrySet()) {
                if (e.getKey() instanceof String k && e.getValue() instanceof Number n) {
                    float f = n.floatValue();
                    if (Float.isFinite(f)) {
                        copy.put(k, f);
                    }
                }
            }
            return Collections.unmodifiableMap(copy);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.getEntityMenuState failed: {}", t.toString());
            return Map.of();
        }
    }

    public static void clearEntityState(UUID entityId) {
        if (entityId == null) {
            return;
        }
        ENTITY_STATE.remove(entityId);
        EntityBridgeState cached = lastEntityState;
        if (cached != null && entityId.equals(cached.entityId)) {
            lastEntityState = null;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.clearEntityState == null) {
            return;
        }
        try {
            h.clearEntityState.invokeExact(entityId);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.clearEntityState failed: {}", t.toString());
        }
    }

    /**
     * Evicts per-entity FBXCraft state only if this client has previously synced or animated
     * {@code entityId} (e.g. when a companion switches from an FBX model back to {@code "none"} PNG).
     */
    public static void clearEntityStateIfTracked(UUID entityId) {
        EntityBridgeState st = getEntityState(entityId);
        if (st != null && st.isTrackedForClear()) {
            clearEntityState(entityId);
        }
    }

    // -------------------------------------------------------------------------
    // Public Bridge API (v2 optional extensions — safe fallback on older builds)
    // -------------------------------------------------------------------------

    /**
     * Returns the rich menu catalog JSON array for {@code modelKey}, or {@code "[]"} if FBXCraft
     * is absent, older than v2, or {@code modelKey} is unavailable.
     */
    public static String getMenuCatalogJson(String modelKey) {
        if (modelKey == null || modelKey.isBlank() || CompanionProfile.isFbxExplicitlyDisabled(modelKey)) {
            return "[]";
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.getMenuCatalogJson == null) {
            return "[]";
        }
        try {
            String raw = (String) h.getMenuCatalogJson.invokeExact(modelKey);
            return (raw == null || raw.isBlank()) ? "[]" : raw;
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.getMenuCatalogJson({}) failed: {}", modelKey, t.toString());
            return "[]";
        }
    }

    /**
     * Atomically applies an Outfit Set preset on {@code entityId}; returns {@code false} if
     * FBXCraft is absent, older than v2, or the preset could not be matched.
     */
    public static boolean applyEntityPreset(UUID entityId, String modelKey, String presetPath) {
        if (entityId == null || modelKey == null || modelKey.isBlank()
                || CompanionProfile.isFbxExplicitlyDisabled(modelKey)
                || presetPath == null || presetPath.isBlank()) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.applyEntityPreset == null) {
            return false;
        }
        try {
            return (boolean) h.applyEntityPreset.invokeExact(entityId, modelKey, presetPath);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.applyEntityPreset({}, {}) failed: {}",
                    modelKey, presetPath, t.toString());
            return false;
        }
    }

    /**
     * Atomically applies multiple menu overrides to {@code entityId} in a single async bake;
     * returns {@code false} if any entry is invalid or if FBXCraft is absent / older than v2.
     */
    @SuppressWarnings("rawtypes")
    public static boolean setEntityMenuBatch(UUID entityId, String modelKey, Map<String, Float> values) {
        if (entityId == null || modelKey == null || modelKey.isBlank()
                || CompanionProfile.isFbxExplicitlyDisabled(modelKey)
                || values == null || values.isEmpty()) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.setEntityMenuBatch == null) {
            return false;
        }
        Map<String, Float> sanitized = new LinkedHashMap<>(values.size());
        for (Map.Entry<String, Float> e : values.entrySet()) {
            String k = e.getKey();
            Float v = e.getValue();
            if (k == null || k.isBlank() || v == null || !Float.isFinite(v)) {
                return false;
            }
            sanitized.put(k.trim(), Math.max(0.0f, Math.min(10.0f, v)));
        }
        try {
            return (boolean) h.setEntityMenuBatch.invokeExact(entityId, modelKey, (Map) sanitized);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.setEntityMenuBatch({}) failed: {}", modelKey, t.toString());
            return false;
        }
    }

    /**
     * Resets all stored menu overrides on {@code entityId} back to {@code modelKey}'s defaults
     * while preserving GoGoLoco state; returns {@code false} when unavailable.
     */
    public static boolean resetEntityMenu(UUID entityId, String modelKey) {
        if (entityId == null || modelKey == null || modelKey.isBlank()
                || CompanionProfile.isFbxExplicitlyDisabled(modelKey)) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.resetEntityMenu == null) {
            return false;
        }
        try {
            return (boolean) h.resetEntityMenu.invokeExact(entityId, modelKey);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.resetEntityMenu({}) failed: {}", modelKey, t.toString());
            return false;
        }
    }

    /**
     * Returns the JSON descriptor of all GoGoLoco poses, height offset bounds, and poseLock support,
     * or {@code "{}"} if FBXCraft is absent or older than v2.
     */
    public static String getGoGoLocoOptionsJson() {
        ApiHandles h = resolveHandles();
        if (h == null || h.getGoGoLocoOptionsJson == null) {
            return "{}";
        }
        try {
            String raw = (String) h.getGoGoLocoOptionsJson.invokeExact();
            return (raw == null || raw.isBlank()) ? "{}" : raw;
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.getGoGoLocoOptionsJson failed: {}", t.toString());
            return "{}";
        }
    }

    /**
     * Updates per-entity GoGoLoco state ({@code pose}, {@code heightOffset} clamped to
     * {@code [-1.0, 1.5]}, and {@code poseLock}) in FBXCraft before {@link #attach}.
     * Returns {@code false} gracefully when FBXCraft is absent or older than v2.
     */
    public static boolean setEntityGoGoLoco(UUID entityId, String pose, float heightOffset, boolean poseLock) {
        if (entityId == null) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.setEntityGoGoLoco == null) {
            return false;
        }
        try {
            String safePose = (pose == null || isBlankFast(pose)) ? "off" : trimFast(pose);
            float clampedHeight = clampGoGoLocoHeightOffset(heightOffset);
            return (boolean) h.setEntityGoGoLoco.invokeExact(entityId, safePose, clampedHeight, poseLock);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.setEntityGoGoLoco failed: {}", t.toString());
            return false;
        }
    }

    /**
     * Returns the current per-entity GoGoLoco state JSON from FBXCraft, or
     * {@link #DEFAULT_ENTITY_GOGOLOCO_JSON} when unavailable.
     */
    public static String getEntityGoGoLocoJson(UUID entityId) {
        if (entityId == null) {
            return DEFAULT_ENTITY_GOGOLOCO_JSON;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.getEntityGoGoLocoJson == null) {
            return DEFAULT_ENTITY_GOGOLOCO_JSON;
        }
        try {
            String raw = (String) h.getEntityGoGoLocoJson.invokeExact(entityId);
            return (raw == null || raw.isBlank()) ? DEFAULT_ENTITY_GOGOLOCO_JSON : raw;
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.getEntityGoGoLocoJson failed: {}", t.toString());
            return DEFAULT_ENTITY_GOGOLOCO_JSON;
        }
    }

    // -------------------------------------------------------------------------
    // Public Bridge API (v3 optional extensions — Companion Radial & Live 3D GUI Preview)
    // -------------------------------------------------------------------------

    /**
     * Returns {@code true} when FBXCraft v3's {@code openEntityRadialMenu} MethodHandle is bound
     * and FBXCraft reports available.
     */
    public static boolean supportsEntityRadialMenu() {
        ApiHandles h = resolveHandles();
        return h != null && h.hasV3Radial && isHandleAvailable(h);
    }

    /**
     * Returns {@code true} when FBXCraft v3's {@code renderEntityPreview} MethodHandle is bound
     * and FBXCraft reports available.
     */
    public static boolean supportsEntityPreview() {
        ApiHandles h = resolveHandles();
        return h != null && h.hasV3Preview && isHandleAvailable(h);
    }

    /**
     * Opens FBXCraft's entity-bound radial expressions &amp; GoGoLoco wheel directly on
     * {@code entity}, invoking the supplied JDK callbacks on every toggle/slider/preset/reset/GoGoLoco
     * change. Gracefully returns {@code false} (no-op) when {@code fbxskins} is absent or older than v3.
     */
    @SuppressWarnings("rawtypes")
    public static boolean openEntityRadialMenu(
            Screen parent,
            LivingEntity entity,
            String modelKey,
            String title,
            BiConsumer<String, Float> onMenuValue,
            Consumer<String> onPreset,
            Runnable onResetMenu,
            Consumer<String> onGoGoLocoJson
    ) {
        if (entity == null || modelKey == null || modelKey.isBlank()
                || CompanionProfile.isFbxExplicitlyDisabled(modelKey)) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.openEntityRadialMenu == null) {
            return false;
        }
        try {
            if (!(boolean) h.isAvailable.invokeExact()) {
                return false;
            }
            String safeTitle = (title == null || title.isBlank()) ? null : title;
            return (boolean) h.openEntityRadialMenu.invokeExact(
                    parent,
                    entity,
                    modelKey,
                    safeTitle,
                    (BiConsumer) onMenuValue,
                    (Consumer) onPreset,
                    onResetMenu,
                    (Consumer) onGoGoLocoJson
            );
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.openEntityRadialMenu({}) failed: {}", modelKey, t.toString());
            return false;
        }
    }

    /**
     * Renders a live rotating 3D FBX avatar preview inside a GUI viewport (respecting the active
     * {@code GuiGraphicsExtractor} scissor stack). Gracefully returns {@code false} when
     * {@code fbxskins} is absent, older than v3, or the model is still baking asynchronously.
     */
    @SuppressWarnings("rawtypes")
    public static boolean renderEntityPreview(
            GuiGraphicsExtractor graphics,
            int centerX,
            int bottomY,
            int scale,
            float yawDeg,
            float pitchDeg,
            UUID entityId,
            String modelKey,
            String poseName,
            Map<String, Float> menuOverrides
    ) {
        if (graphics == null || scale <= 0 || modelKey == null || modelKey.isBlank()
                || CompanionProfile.isFbxExplicitlyDisabled(modelKey)) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.renderEntityPreview == null) {
            return false;
        }
        try {
            if (!(boolean) h.isAvailable.invokeExact()) {
                return false;
            }
            float safeYaw = Float.isFinite(yawDeg) ? yawDeg : 0.0f;
            float safePitch = Float.isFinite(pitchDeg) ? Math.max(-65.0f, Math.min(65.0f, pitchDeg)) : 0.0f;
            String safePose = (poseName == null || poseName.isBlank()) ? null : poseName;
            Map<String, Float> safeMenu = (menuOverrides == null || menuOverrides.isEmpty()) ? null : menuOverrides;
            return (boolean) h.renderEntityPreview.invokeExact(
                    graphics,
                    centerX,
                    bottomY,
                    scale,
                    safeYaw,
                    safePitch,
                    entityId,
                    modelKey,
                    safePose,
                    (Map) safeMenu
            );
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.renderEntityPreview({}) failed: {}", modelKey, t.toString());
            return false;
        }
    }

    // -------------------------------------------------------------------------
    // Public Bridge API (v4 optional extensions — Skeletal Animation & Look Target)
    // -------------------------------------------------------------------------

    /**
     * Returns {@code true} when FBXCraft v4's skeletal animation playback MethodHandles
     * ({@code setEntityAnimation} and {@code clearEntityAnimation}) are bound and FBXCraft is active.
     */
    public static boolean supportsEntityAnimations() {
        ApiHandles h = resolveHandles();
        return h != null && h.hasV4Anim && isHandleAvailable(h);
    }

    /**
     * Returns {@code true} when FBXCraft v4's {@code setEntityLookTarget} MethodHandle is bound
     * and FBXCraft is active.
     */
    public static boolean supportsEntityLookTarget() {
        ApiHandles h = resolveHandles();
        return h != null && h.hasV4Look && isHandleAvailable(h);
    }

    /**
     * Plays a smooth cross-faded skeletal animation clip (or bilingual IT/EN alias) on {@code entityId}.
     * Gracefully returns {@code false} (no-op) when {@code fbxskins} is absent, older than v4, or
     * inputs are null/blank/non-finite.
     */
    public static boolean setEntityAnimation(
            UUID entityId,
            String animId,
            float speed,
            float blendSec,
            boolean loop,
            String layer
    ) {
        if (entityId == null || animId == null || animId.isBlank()
                || !Float.isFinite(speed) || !Float.isFinite(blendSec)) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.setEntityAnimation == null) {
            return false;
        }
        try {
            if (!(boolean) h.isAvailable.invokeExact()) {
                return false;
            }
            String safeAnim = animId.trim();
            float safeSpeed = clampAnimationSpeed(speed);
            float safeBlend = clampAnimationBlendSec(blendSec);
            String safeLayer = (layer == null || layer.isBlank()) ? null : layer.trim();
            boolean ok = (boolean) h.setEntityAnimation.invokeExact(
                    entityId, safeAnim, safeSpeed, safeBlend, loop, safeLayer);
            if (ok) {
                if (isClearAnimationToken(safeAnim)) {
                    EntityBridgeState st = getEntityState(entityId);
                    if (st != null) {
                        st.lastSyncedAnim = null;
                    }
                } else {
                    recordSyncedAnimState(entityId, new SyncedAnimationSnapshot(
                            safeAnim,
                            safeSpeed,
                            safeBlend,
                            loop,
                            safeLayer == null ? "FULL_BODY" : safeLayer.toUpperCase(Locale.ROOT),
                            -1L,
                            true
                    ));
                }
            }
            return ok;
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.setEntityAnimation({}) failed: {}", animId, t.toString());
            return false;
        }
    }

    /**
     * Smoothly clears explicit animation playback on {@code entityId}'s {@code layer}
     * ({@code "FULL_BODY"}/{@code "BASE"}, {@code "UPPER_BODY"}/{@code "OVERLAY"}, or {@code null}/{@code "all"})
     * over {@code blendSec} seconds back to automatic locomotion/idle.
     * Gracefully returns {@code false} when {@code fbxskins} is absent or older than v4.
     */
    public static boolean clearEntityAnimation(UUID entityId, String layer, float blendSec) {
        if (entityId == null || !Float.isFinite(blendSec)) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.clearEntityAnimation == null) {
            return false;
        }
        try {
            if (!(boolean) h.isAvailable.invokeExact()) {
                return false;
            }
            String safeLayer = normalizeClearLayer(layer);
            float safeBlend = clampAnimationBlendSec(blendSec);
            boolean cleared = (boolean) h.clearEntityAnimation.invokeExact(entityId, safeLayer, safeBlend);
            EntityBridgeState st = getEntityState(entityId);
            if (st != null) {
                if (safeLayer == null || "all".equalsIgnoreCase(safeLayer) || "both".equalsIgnoreCase(safeLayer)) {
                    st.lastSyncedAnim = null;
                } else {
                    SyncedAnimationSnapshot prev = st.lastSyncedAnim;
                    if (prev != null && prev.active() && isSameAnimationLayerBucket(prev.layer(), safeLayer)) {
                        st.lastSyncedAnim = null;
                    }
                }
            }
            return cleared;
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.clearEntityAnimation failed: {}", t.toString());
            return false;
        }
    }

    /**
     * Returns the cached v4 skeletal animation catalog JSON from FBXCraft, or
     * {@link #DEFAULT_ANIMATIONS_CATALOG_JSON} when {@code fbxskins} is absent or older than v4.
     */
    public static String listAnimationsJson() {
        ApiHandles h = resolveHandles();
        if (h == null || h.listAnimationsJson == null) {
            return DEFAULT_ANIMATIONS_CATALOG_JSON;
        }
        try {
            if (!(boolean) h.isAvailable.invokeExact()) {
                return DEFAULT_ANIMATIONS_CATALOG_JSON;
            }
            String raw = (String) h.listAnimationsJson.invokeExact();
            return (raw == null || raw.isBlank()) ? DEFAULT_ANIMATIONS_CATALOG_JSON : raw;
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.listAnimationsJson failed: {}", t.toString());
            return DEFAULT_ANIMATIONS_CATALOG_JSON;
        }
    }

    /**
     * Returns the current per-entity v4 animation playback and gaze-target JSON from FBXCraft, or
     * {@link #DEFAULT_ENTITY_ANIMATION_STATE_JSON} when {@code fbxskins} is absent or older than v4.
     */
    public static String getEntityAnimationStateJson(UUID entityId) {
        if (entityId == null) {
            return DEFAULT_ENTITY_ANIMATION_STATE_JSON;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.getEntityAnimationStateJson == null) {
            return DEFAULT_ENTITY_ANIMATION_STATE_JSON;
        }
        try {
            if (!(boolean) h.isAvailable.invokeExact()) {
                return DEFAULT_ENTITY_ANIMATION_STATE_JSON;
            }
            String raw = (String) h.getEntityAnimationStateJson.invokeExact(entityId);
            return (raw == null || raw.isBlank()) ? DEFAULT_ENTITY_ANIMATION_STATE_JSON : raw;
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.getEntityAnimationStateJson failed: {}", t.toString());
            return DEFAULT_ENTITY_ANIMATION_STATE_JSON;
        }
    }

    /**
     * Forwards a relative head/neck/eye gaze target in Minecraft degrees ({@code +relYaw} = entity's right,
     * {@code +relPitch} = down, clamped to {@code [-75, 75]} and {@code [-45, 45]}) to FBXCraft v4.
     * Gracefully returns {@code false} when {@code fbxskins} is absent, older than v4, or inputs are non-finite.
     */
    public static boolean setEntityLookTarget(UUID entityId, float relYaw, float relPitch) {
        if (entityId == null || !Float.isFinite(relYaw) || !Float.isFinite(relPitch)) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.setEntityLookTarget == null) {
            return false;
        }
        try {
            if (!(boolean) h.isAvailable.invokeExact()) {
                return false;
            }
            float safeYaw = clampLookYawDeg(relYaw);
            float safePitch = clampLookPitchDeg(relPitch);
            return (boolean) h.setEntityLookTarget.invokeExact(entityId, safeYaw, safePitch);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.setEntityLookTarget failed: {}", t.toString());
            return false;
        }
    }

    // -------------------------------------------------------------------------
    // Public Bridge API (v5 optional extensions — Speaking State, Smooth Expressions & Clip Sources)
    // -------------------------------------------------------------------------

    /**
     * Returns {@code true} when all three FBXCraft v5 optional MethodHandles
     * ({@code setEntitySpeakingState}, {@code setEntityExpressionWeights}, and
     * {@code getClipSourceInfoJson}) are bound and FBXCraft reports available.
     */
    public static boolean isV5Available() {
        ApiHandles h = resolveHandles();
        return h != null && h.hasV5 && isHandleAvailable(h);
    }

    /**
     * Forwards per-entity speaking status and normalized RMS amplitude ({@code [0.0, 1.0]}) to
     * FBXCraft v5 so lip-sync, conversational head-nods, and breathing modulation run natively on
     * the client with automatic 1.5 s TTL expiry.
     *
     * <p>Passing {@code speaking == false} clears active speaking state immediately (passing
     * {@code 0.0f} amplitude). Gracefully returns {@code false} when {@code fbxskins} is absent,
     * older than v5, {@code entityId} is {@code null}, or {@code amplitude} is non-finite.
     */
    public static boolean setEntitySpeakingState(UUID entityId, boolean speaking, float amplitude) {
        if (entityId == null || !Float.isFinite(amplitude)) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.setEntitySpeakingState == null) {
            return false;
        }
        try {
            if (!(boolean) h.isAvailable.invokeExact()) {
                return false;
            }
            float clamped = speaking ? clampUnitFloat(amplitude) : 0.0f;
            boolean ok = (boolean) h.setEntitySpeakingState.invokeExact(entityId, speaking, clamped);
            if (ok) {
                if (speaking) {
                    getOrCreateEntityState(entityId).speakingTracked = true;
                } else {
                    EntityBridgeState st = getEntityState(entityId);
                    if (st != null) {
                        st.speakingTracked = false;
                    }
                }
            }
            return ok;
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.setEntitySpeakingState failed: {}", t.toString());
            return false;
        }
    }

    /**
     * Smoothly crossfades per-entity expression/blendshape weights in {@code [0.0, 1.0]} over
     * {@code blendSec} (clamped to {@code [0.05, 2.0]} seconds) via FBXCraft v5. Passing an empty
     * map smoothly fades all active expressions back to neutral.
     *
     * <p>Strictly atomic: returns {@code false} without invoking FBXCraft if {@code entityId} or
     * {@code weights} is {@code null}, {@code blendSec} is non-finite, any entry has a null/blank
     * key or null/non-finite weight, or {@code fbxskins} is absent / older than v5.
     */
    @SuppressWarnings("rawtypes")
    public static boolean setEntityExpressionWeights(
            UUID entityId,
            Map<String, Float> weights,
            float blendSec
    ) {
        if (entityId == null || weights == null || !Float.isFinite(blendSec)) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || h.setEntityExpressionWeights == null) {
            return false;
        }
        Map<String, Float> sanitized;
        if (weights.isEmpty()) {
            sanitized = Map.of();
        } else {
            sanitized = new LinkedHashMap<>(weights.size());
            for (Map.Entry<String, Float> e : weights.entrySet()) {
                String k = e.getKey();
                Float v = e.getValue();
                if (k == null || k.isBlank() || v == null || !Float.isFinite(v)) {
                    return false;
                }
                sanitized.put(k.trim(), clampUnitFloat(v));
            }
        }
        return invokeSetEntityExpressionWeightsSanitized(h, entityId, sanitized, blendSec);
    }

    @SuppressWarnings("rawtypes")
    private static boolean invokeSetEntityExpressionWeightsSanitized(
            ApiHandles h,
            UUID entityId,
            Map<String, Float> sanitizedWeights,
            float blendSec
    ) {
        try {
            if (!(boolean) h.isAvailable.invokeExact()) {
                return false;
            }
            float safeBlend = clampExpressionBlendSec(blendSec);
            return (boolean) h.setEntityExpressionWeights.invokeExact(entityId, (Map) sanitizedWeights, safeBlend);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.setEntityExpressionWeights failed: {}", t.toString());
            return false;
        }
    }

    /**
     * Returns FBXCraft v5's clip-source summary JSON (total, baked {@code .fbxanim} vs procedural
     * counts, loaded baked count, pack count, baked ratio, and per-category breakdowns), or
     * {@link #DEFAULT_CLIP_SOURCE_INFO_JSON} when {@code fbxskins} is absent or older than v5.
     */
    public static String getClipSourceInfoJson() {
        ApiHandles h = resolveHandles();
        if (h == null || h.getClipSourceInfoJson == null) {
            return DEFAULT_CLIP_SOURCE_INFO_JSON;
        }
        try {
            if (!(boolean) h.isAvailable.invokeExact()) {
                return DEFAULT_CLIP_SOURCE_INFO_JSON;
            }
            String raw = (String) h.getClipSourceInfoJson.invokeExact();
            return (raw == null || raw.isBlank()) ? DEFAULT_CLIP_SOURCE_INFO_JSON : raw;
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.getClipSourceInfoJson failed: {}", t.toString());
            return DEFAULT_CLIP_SOURCE_INFO_JSON;
        }
    }

    /** Clamps an expression crossfade duration to {@code [0.05f, 2.0f]}, mapping non-finite to {@code 0.25f}. */
    public static float clampExpressionBlendSec(float blendSec) {
        if (!Float.isFinite(blendSec)) {
            return DEFAULT_EXPRESSION_BLEND_SEC;
        }
        float clamped = Math.max(MIN_EXPRESSION_BLEND_SEC, Math.min(MAX_EXPRESSION_BLEND_SEC, blendSec));
        return clamped == -0.0f ? 0.0f : clamped;
    }

    /**
     * Resolves the effective normalized speaking amplitude in {@code [0.0, 1.0]} from a companion's
     * synced speaking flag and {@code voiceAmplitude} (falling back to cached mouth openness or
     * synthetic syllable modulation when {@code voiceAmplitude < 0.0f}).
     */
    public static float resolveEffectiveSpeakingAmplitude(
            UUID entityId,
            boolean speaking,
            float voiceAmplitude,
            float ageTicks
    ) {
        if (!speaking) {
            return 0.0f;
        }
        if (Float.isFinite(voiceAmplitude) && voiceAmplitude >= 0.0f) {
            return clampUnitFloat(voiceAmplitude);
        }
        EntityBridgeState st = getEntityState(entityId);
        if (st != null && st.mouthTracked) {
            float cachedMouth = st.mouthOpenness;
            if (Float.isFinite(cachedMouth) && cachedMouth > 0.0f) {
                return clampUnitFloat(cachedMouth);
            }
        }
        return computeSpeechMouthOpenness(true, ageTicks, 0.45f);
    }

    /**
     * Synchronizes a companion's synced speaking state and amplitude into FBXCraft v5 on client
     * ticks and render passes. Refreshes continuously while {@code speaking == true} (keeping
     * FBXCraft's 1.5 s TTL alive with real-time amplitude), immediately sends a single
     * {@code speaking=false} clear on silence transition, and stays zero-cost when idle.
     */
    public static boolean syncEntitySpeakingState(
            UUID entityId,
            boolean speaking,
            float voiceAmplitude,
            float ageTicks
    ) {
        if (entityId == null) {
            return false;
        }
        if (speaking) {
            float effectiveAmp = resolveEffectiveSpeakingAmplitude(entityId, true, voiceAmplitude, ageTicks);
            return setEntitySpeakingState(entityId, true, effectiveAmp);
        }
        EntityBridgeState st = getEntityState(entityId);
        if (st != null && st.speakingTracked) {
            return setEntitySpeakingState(entityId, false, 0.0f);
        }
        return false;
    }

    /**
     * Parses the server-synced smooth expression weight payload JSON produced by
     * {@code CompanionAutoEmoteController.encodeSyncedExpressionWeightsJson(...)}.
     * Returns {@link ExpressionWeightsRenderParams#EMPTY} on null, blank, or malformed input.
     * Results are cached by JSON string hash so steady-state frames allocate zero objects.
     */
    public static ExpressionWeightsRenderParams parseExpressionWeightsJson(String json) {
        if (json == null || isBlankFast(json)) {
            return ExpressionWeightsRenderParams.EMPTY;
        }
        int hash = json.hashCode();
        int idx = hash & PARSE_CACHE_MASK;
        ExprParseCacheSlot cached = EXPR_PARSE_CACHE.getAcquire(idx);
        if (cached != null && cached.hash() == hash
                && (json == cached.raw() || json.equals(cached.raw()))) {
            return cached.params();
        }
        ExpressionWeightsRenderParams parsed = parseExpressionWeightsJsonUncached(json);
        EXPR_PARSE_CACHE.setRelease(idx, new ExprParseCacheSlot(json, hash, parsed));
        return parsed;
    }

    private static ExpressionWeightsRenderParams parseExpressionWeightsJsonUncached(String json) {
        try {
            JsonElement parsed = JsonParser.parseString(json);
            if (!parsed.isJsonObject()) {
                return ExpressionWeightsRenderParams.EMPTY;
            }
            JsonObject obj = parsed.getAsJsonObject();
            float blendSec = DEFAULT_EXPRESSION_BLEND_SEC;
            JsonElement blendEl = obj.get("blendSec");
            if (blendEl != null && blendEl.isJsonPrimitive() && blendEl.getAsJsonPrimitive().isNumber()) {
                blendSec = clampExpressionBlendSec(blendEl.getAsFloat());
            }
            String legacyPath = "";
            JsonElement legacyEl = obj.get("legacyPath");
            if (legacyEl != null && legacyEl.isJsonPrimitive() && legacyEl.getAsJsonPrimitive().isString()) {
                legacyPath = legacyEl.getAsString().trim();
            }
            Map<String, Float> weights = Map.of();
            JsonElement weightsEl = obj.get("weights");
            if (weightsEl != null && weightsEl.isJsonObject()) {
                JsonObject wObj = weightsEl.getAsJsonObject();
                if (!wObj.isEmpty()) {
                    Map<String, Float> parsedWeights = new LinkedHashMap<>(wObj.size());
                    for (Map.Entry<String, JsonElement> e : wObj.entrySet()) {
                        String k = e.getKey();
                        JsonElement v = e.getValue();
                        if (k != null && !k.isBlank() && v != null && v.isJsonPrimitive()
                                && v.getAsJsonPrimitive().isNumber()) {
                            float f = v.getAsFloat();
                            if (Float.isFinite(f)) {
                                float clamped = clampUnitFloat(f);
                                if (clamped > 0.0f) {
                                    parsedWeights.put(k.trim(), clamped);
                                }
                            }
                        }
                    }
                    if (!parsedWeights.isEmpty()) {
                        weights = parsedWeights;
                    }
                }
            }
            return new ExpressionWeightsRenderParams(weights, blendSec, legacyPath, true);
        } catch (Throwable ignored) {
            return ExpressionWeightsRenderParams.EMPTY;
        }
    }

    /**
     * Zero-allocation hot-path synchronization of raw synced expression-weight JSON into FBXCraft v5.
     * Caches the last synced expression JSON hash per entity so unchanged frames and 20 TPS client
     * ticks skip JSON parsing, {@code HashMap} allocation, and MethodHandle invocation completely.
     */
    public static boolean syncEntityExpressionWeightsJson(UUID entityId, String expressionWeightsJson) {
        if (entityId == null) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || !h.hasV5 || !isHandleAvailable(h)) {
            return false;
        }
        EntityBridgeState st = getEntityState(entityId);
        if (expressionWeightsJson == null || isBlankFast(expressionWeightsJson)) {
            if (st == null || st.lastSyncedExpr == null) {
                return false;
            }
            st.lastSyncedExpr = null;
            st.lastSyncedExprJson = null;
            st.lastSyncedExprJsonHash = 0;
            st.lastSyncedExprJsonSet = false;
            return invokeSetEntityExpressionWeightsSanitized(
                    h, entityId, Map.of(), DEFAULT_EXPRESSION_BLEND_SEC);
        }
        int hash = expressionWeightsJson.hashCode();
        if (st != null
                && st.lastSyncedExprJsonSet
                && st.lastSyncedExprJsonHash == hash
                && (expressionWeightsJson == st.lastSyncedExprJson
                        || expressionWeightsJson.equals(st.lastSyncedExprJson))) {
            return false;
        }
        ExpressionWeightsRenderParams params = parseExpressionWeightsJson(expressionWeightsJson);
        return syncEntityExpressionWeightsInternal(h, entityId, params, expressionWeightsJson, hash);
    }

    /**
     * Synchronizes server-computed smooth expression weights into FBXCraft v5 on client ticks and
     * render passes. Deduplicates unchanged payloads for zero-cost steady-state ticks, restores
     * active expressions immediately after model switches, and cleanly releases back to neutral
     * when transitioning from active auto-expressions to inactive/manual.
     */
    public static boolean syncEntityExpressionWeights(
            UUID entityId,
            ExpressionWeightsRenderParams params
    ) {
        if (entityId == null) {
            return false;
        }
        ApiHandles h = resolveHandles();
        if (h == null || !h.hasV5 || !isHandleAvailable(h)) {
            return false;
        }
        return syncEntityExpressionWeightsInternal(h, entityId, params, null, 0);
    }

    private static boolean syncEntityExpressionWeightsInternal(
            ApiHandles h,
            UUID entityId,
            ExpressionWeightsRenderParams params,
            String rawJson,
            int rawJsonHash
    ) {
        EntityBridgeState st = getEntityState(entityId);
        if (params == null || !params.active()) {
            if (st != null && st.lastSyncedExpr != null) {
                st.lastSyncedExpr = null;
                boolean ok = invokeSetEntityExpressionWeightsSanitized(
                        h, entityId, Map.of(), DEFAULT_EXPRESSION_BLEND_SEC);
                if (rawJson != null) {
                    st.lastSyncedExprJson = rawJson;
                    st.lastSyncedExprJsonHash = rawJsonHash;
                    st.lastSyncedExprJsonSet = true;
                } else {
                    st.lastSyncedExprJson = null;
                    st.lastSyncedExprJsonHash = 0;
                    st.lastSyncedExprJsonSet = false;
                }
                return ok;
            }
            if (rawJson != null) {
                EntityBridgeState target = getOrCreateEntityState(entityId);
                target.lastSyncedExprJson = rawJson;
                target.lastSyncedExprJsonHash = rawJsonHash;
                target.lastSyncedExprJsonSet = true;
            }
            return false;
        }
        SyncedExpressionSnapshot prev = st != null ? st.lastSyncedExpr : null;
        if (prev != null
                && Math.abs(prev.blendSec() - params.blendSec()) < 1e-4f
                && menuMapsEqual(prev.weights(), params.weights())) {
            if (rawJson != null && st != null) {
                st.lastSyncedExprJson = rawJson;
                st.lastSyncedExprJsonHash = rawJsonHash;
                st.lastSyncedExprJsonSet = true;
            }
            return false;
        }
        boolean ok = invokeSetEntityExpressionWeightsSanitized(h, entityId, params.weights(), params.blendSec());
        if (ok) {
            EntityBridgeState target = getOrCreateEntityState(entityId);
            target.lastSyncedExpr = new SyncedExpressionSnapshot(params.weights(), params.blendSec());
            if (rawJson != null) {
                target.lastSyncedExprJson = rawJson;
                target.lastSyncedExprJsonHash = rawJsonHash;
                target.lastSyncedExprJsonSet = true;
            } else {
                target.lastSyncedExprJson = null;
                target.lastSyncedExprJsonHash = 0;
                target.lastSyncedExprJsonSet = false;
            }
        }
        return ok;
    }

    /**
     * Resolves and caches the effective render-frame menu key and overrides from synced
     * {@code fbxMenuJson} and {@code exprParams}, avoiding per-frame JSON re-parsing,
     * {@code LinkedHashMap} copying, and {@code String} concatenation on unchanged render frames.
     */
    public static EffectiveMenuState resolveEffectiveMenuForRender(
            String syncedMenuJson,
            ExpressionWeightsRenderParams exprParams,
            boolean v5Available
    ) {
        if (syncedMenuJson == null || isBlankFast(syncedMenuJson) || "{}".equals(syncedMenuJson)) {
            return EffectiveMenuState.EMPTY;
        }
        String legacyPath = (v5Available && exprParams != null && exprParams.active())
                ? exprParams.legacyFallbackPath()
                : "";
        int menuHash = syncedMenuJson.hashCode();
        int idx = (menuHash ^ legacyPath.hashCode()) & PARSE_CACHE_MASK;
        EffectiveMenuCacheSlot cached = EFFECTIVE_MENU_CACHE.getAcquire(idx);
        if (cached != null
                && cached.menuHash() == menuHash
                && (syncedMenuJson == cached.menuJson() || syncedMenuJson.equals(cached.menuJson()))
                && (legacyPath == cached.legacyPath() || legacyPath.equals(cached.legacyPath()))) {
            return cached.result();
        }
        Map<String, Float> rawOverrides = CompanionProfile.parseFbxMenuOverrides(syncedMenuJson);
        Map<String, Float> effectiveOverrides = v5Available
                ? stripLegacyFallbackExpression(rawOverrides, exprParams)
                : rawOverrides;
        String effectiveKey = (effectiveOverrides == rawOverrides)
                ? syncedMenuJson
                : (syncedMenuJson + "|v5expr:" + legacyPath);
        EffectiveMenuState resolved = new EffectiveMenuState(effectiveKey, effectiveOverrides);
        EFFECTIVE_MENU_CACHE.setRelease(idx, new EffectiveMenuCacheSlot(syncedMenuJson, menuHash, legacyPath, resolved));
        return resolved;
    }

    /**
     * Removes ONLY the server's pre-v5 legacy fallback expression toggle from a client-local copy
     * of {@code menuOverrides} when FBXCraft v5 smooth expression crossfading is active, so binary
     * {@code fbxMenu} compatibility overrides for older clients never stomp v5 smooth weight blends
     * while preserving all outfit toggles and manual player radial expressions intact.
     */
    public static Map<String, Float> stripLegacyFallbackExpression(
            Map<String, Float> menuOverrides,
            ExpressionWeightsRenderParams params
    ) {
        if (menuOverrides == null || menuOverrides.isEmpty() || params == null || !params.active()) {
            return menuOverrides;
        }
        String legacyPath = params.legacyFallbackPath();
        if (legacyPath.isEmpty() || !menuOverrides.containsKey(legacyPath)) {
            return menuOverrides;
        }
        Map<String, Float> filtered = new LinkedHashMap<>(menuOverrides);
        filtered.remove(legacyPath);
        return Collections.unmodifiableMap(filtered);
    }

    private static float clampUnitFloat(float value) {
        if (!Float.isFinite(value)) {
            return 0.0f;
        }
        float clamped = Math.max(0.0f, Math.min(1.0f, value));
        return clamped == -0.0f ? 0.0f : clamped;
    }

    // -------------------------------------------------------------------------
    // Model Resolution, GoGoLoco Helpers, Animation/Gaze Helpers, Speech Lip-Sync & Disk Fallback
    // -------------------------------------------------------------------------

    /** Clamps a GoGoLoco vertical height offset to {@code [-1.0f, 1.5f]}, mapping non-finite to {@code 0.0f}. */
    public static float clampGoGoLocoHeightOffset(float heightOffset) {
        if (!Float.isFinite(heightOffset)) {
            return 0.0f;
        }
        float clamped = Math.max(MIN_GOGOLOCO_HEIGHT_OFFSET, Math.min(MAX_GOGOLOCO_HEIGHT_OFFSET, heightOffset));
        return clamped == -0.0f ? 0.0f : clamped;
    }

    /**
     * Parses a synced {@code fbxGoGoLocoJson} blob ({@code {"heightOffset":0.0,"poseLock":false,"autoStand":true}})
     * cleanly without throwing on null, blank, or malformed input.
     */
    public static GoGoLocoRenderParams parseGoGoLocoJson(String json) {
        if (json == null || isBlankFast(json) || "{}".equals(json) || DEFAULT_GOGOLOCO_STORAGE_JSON.equals(json)) {
            return GoGoLocoRenderParams.DEFAULT;
        }
        int hash = json.hashCode();
        int idx = hash & PARSE_CACHE_MASK;
        GoGoParseCacheSlot cached = GOGO_PARSE_CACHE.getAcquire(idx);
        if (cached != null && cached.hash() == hash
                && (json == cached.raw() || json.equals(cached.raw()))) {
            return cached.params();
        }
        GoGoLocoRenderParams result = GoGoLocoRenderParams.DEFAULT;
        try {
            JsonElement parsed = JsonParser.parseString(json);
            if (parsed.isJsonObject()) {
                JsonObject obj = parsed.getAsJsonObject();
                float height = readFloatField(obj, "heightOffset", "height_offset", 0.0f);
                boolean poseLock = readBooleanField(obj, "poseLock", "pose_lock", false);
                boolean autoStand = readBooleanField(obj, "autoStand", "auto_stand", true);
                if (height != 0.0f || poseLock || !autoStand) {
                    result = new GoGoLocoRenderParams(height, poseLock, autoStand);
                }
            }
        } catch (Throwable ignored) {
            result = GoGoLocoRenderParams.DEFAULT;
        }
        GOGO_PARSE_CACHE.setRelease(idx, new GoGoParseCacheSlot(json, hash, result));
        return result;
    }

    /**
     * Computes the world-space Y adjustment (in blocks) for the companion's {@code [AI] Name}
     * nameplate and Speaking/Listening/Task badge so they hug the avatar head crisply across
     * standing, sitting, crouching, laying, floating, and GoGoLoco {@code heightOffset} states
     * without drifting high into open sky (minimizing Iris Bliss-Vulkan TAA sky blur).
     */
    public static float computeNameplateOffsetY(String fbxPose, float heightOffset) {
        float poseDelta = -0.08f;
        if (fbxPose != null && !isBlankFast(fbxPose)) {
            String p = trimFast(fbxPose);
            if (p.equalsIgnoreCase("sit_ledge")) {
                poseDelta = -0.42f;
            } else if (startsWithIgnoreCase(p, "sit_") || p.equalsIgnoreCase("sit")
                    || p.equalsIgnoreCase("afk_sit")) {
                poseDelta = -0.68f;
            } else if (startsWithIgnoreCase(p, "crouch_") || p.equalsIgnoreCase("crouch")
                    || p.equalsIgnoreCase("kneel") || p.equalsIgnoreCase("one_knee")
                    || p.equalsIgnoreCase("cat_crouch")) {
                poseDelta = -0.48f;
            } else if (startsWithIgnoreCase(p, "lay_") || p.equalsIgnoreCase("lay")
                    || p.equalsIgnoreCase("lie") || startsWithIgnoreCase(p, "prone_")
                    || p.equalsIgnoreCase("afk_lay")) {
                poseDelta = -1.12f;
            } else if (p.equalsIgnoreCase("float_meditate") || p.equalsIgnoreCase("float_sit")
                    || p.equalsIgnoreCase("afk_float")) {
                poseDelta = 0.12f;
            } else if (startsWithIgnoreCase(p, "float_") || p.equalsIgnoreCase("float")) {
                poseDelta = 0.22f;
            }
        }
        float total = poseDelta + clampGoGoLocoHeightOffset(heightOffset);
        float clamped = Math.max(-1.45f, Math.min(1.85f, total));
        return clamped == -0.0f ? 0.0f : clamped;
    }

    private static float readFloatField(JsonObject obj, String primary, String fallback, float defaultVal) {
        JsonElement el = obj.has(primary) ? obj.get(primary) : obj.get(fallback);
        if (el != null && el.isJsonPrimitive() && el.getAsJsonPrimitive().isNumber()) {
            try {
                float v = el.getAsFloat();
                return Float.isFinite(v) ? v : defaultVal;
            } catch (RuntimeException ignored) {
                return defaultVal;
            }
        }
        return defaultVal;
    }

    private static boolean readBooleanField(JsonObject obj, String primary, String fallback, boolean defaultVal) {
        JsonElement el = obj.has(primary) ? obj.get(primary) : obj.get(fallback);
        if (el != null && el.isJsonPrimitive() && el.getAsJsonPrimitive().isBoolean()) {
            try {
                return el.getAsBoolean();
            } catch (RuntimeException ignored) {
                return defaultVal;
            }
        }
        return defaultVal;
    }

    private static String readStringField(JsonObject obj, String primary, String fallback, String defaultVal) {
        JsonElement el = obj.has(primary) ? obj.get(primary) : obj.get(fallback);
        if (el != null && el.isJsonPrimitive() && el.getAsJsonPrimitive().isString()) {
            try {
                String s = el.getAsString();
                return s != null ? s : defaultVal;
            } catch (RuntimeException ignored) {
                return defaultVal;
            }
        }
        return defaultVal;
    }

    private static long readLongField(JsonObject obj, String primary, String fallback, long defaultVal) {
        JsonElement el = obj.has(primary) ? obj.get(primary) : obj.get(fallback);
        if (el != null && el.isJsonPrimitive() && el.getAsJsonPrimitive().isNumber()) {
            try {
                return el.getAsLong();
            } catch (RuntimeException ignored) {
                return defaultVal;
            }
        }
        return defaultVal;
    }

    private static Float readOptionalFloatField(JsonObject obj, String primary, String fallback) {
        JsonElement el = obj.has(primary) ? obj.get(primary) : obj.get(fallback);
        if (el != null && el.isJsonPrimitive() && el.getAsJsonPrimitive().isNumber()) {
            try {
                float v = el.getAsFloat();
                return Float.isFinite(v) ? v : null;
            } catch (RuntimeException ignored) {
                return null;
            }
        }
        return null;
    }

    /** Clamps animation playback speed to {@code [0.1f, 4.0f]}, mapping non-finite values to {@code 1.0f}. */
    public static float clampAnimationSpeed(float speed) {
        if (!Float.isFinite(speed) || speed <= 0.0f) {
            return DEFAULT_ANIMATION_SPEED;
        }
        return Math.max(MIN_ANIMATION_SPEED, Math.min(MAX_ANIMATION_SPEED, speed));
    }

    /** Clamps animation cross-fade duration to {@code [0.0f, 3.0f]}, mapping non-finite values to {@code 0.30f}. */
    public static float clampAnimationBlendSec(float blendSec) {
        if (!Float.isFinite(blendSec)) {
            return DEFAULT_ANIMATION_BLEND_SEC;
        }
        float clamped = Math.max(MIN_ANIMATION_BLEND_SEC, Math.min(MAX_ANIMATION_BLEND_SEC, blendSec));
        return clamped == -0.0f ? 0.0f : clamped;
    }

    /** Clamps relative gaze yaw in Minecraft degrees to {@code [-75.0f, 75.0f]}. */
    public static float clampLookYawDeg(float relYawDeg) {
        if (!Float.isFinite(relYawDeg)) {
            return 0.0f;
        }
        float wrapped = wrapDegrees(relYawDeg);
        float clamped = Math.max(-MAX_LOOK_YAW_DEG, Math.min(MAX_LOOK_YAW_DEG, wrapped));
        return clamped == -0.0f ? 0.0f : clamped;
    }

    /** Clamps relative gaze pitch in Minecraft degrees to {@code [-45.0f, 45.0f]}. */
    public static float clampLookPitchDeg(float relPitchDeg) {
        if (!Float.isFinite(relPitchDeg)) {
            return 0.0f;
        }
        float clamped = Math.max(-MAX_LOOK_PITCH_DEG, Math.min(MAX_LOOK_PITCH_DEG, relPitchDeg));
        return clamped == -0.0f ? 0.0f : clamped;
    }

    /** Wraps an angle in degrees cleanly into {@code [-180.0f, 180.0f)}. */
    public static float wrapDegrees(float deg) {
        if (!Float.isFinite(deg)) {
            return 0.0f;
        }
        float v = deg % 360.0f;
        if (v >= 180.0f) {
            v -= 360.0f;
        }
        if (v < -180.0f) {
            v += 360.0f;
        }
        return v == -0.0f ? 0.0f : v;
    }

    /** Returns {@code true} if {@code animId} is a return-to-auto/clear token ({@code auto/off/none/clear/stop}). */
    public static boolean isClearAnimationToken(String animId) {
        if (animId == null || isBlankFast(animId)) {
            return false;
        }
        String s = trimFast(animId);
        return switch (s.length()) {
            case 3 -> "off".equalsIgnoreCase(s);
            case 4 -> "auto".equalsIgnoreCase(s) || "none".equalsIgnoreCase(s) || "stop".equalsIgnoreCase(s);
            case 5 -> "clear".equalsIgnoreCase(s);
            default -> false;
        };
    }

    /**
     * Parses a synced {@code OalgoCompanionEntity.getAnimationJson()} payload safely without throwing
     * on null, blank, or malformed JSON. Results are cached by JSON hash for zero-alloc steady-state frames.
     */
    public static AnimationRenderParams parseAnimationJson(String json) {
        if (json == null || isBlankFast(json) || "{}".equals(json)) {
            return AnimationRenderParams.EMPTY;
        }
        int hash = json.hashCode();
        int idx = hash & PARSE_CACHE_MASK;
        AnimParseCacheSlot cached = ANIM_PARSE_CACHE.getAcquire(idx);
        if (cached != null && cached.hash() == hash
                && (json == cached.raw() || json.equals(cached.raw()))) {
            return cached.params();
        }
        AnimationRenderParams parsed = parseAnimationJsonUncached(json);
        ANIM_PARSE_CACHE.setRelease(idx, new AnimParseCacheSlot(json, hash, parsed));
        return parsed;
    }

    private static AnimationRenderParams parseAnimationJsonUncached(String json) {
        String trimmed = trimFast(json);
        if ("{}".equals(trimmed)) {
            return AnimationRenderParams.EMPTY;
        }
        try {
            JsonElement parsed = JsonParser.parseString(trimmed);
            if (parsed == null || !parsed.isJsonObject()) {
                return AnimationRenderParams.EMPTY;
            }
            JsonObject obj = parsed.getAsJsonObject();
            if (obj.isEmpty()) {
                return AnimationRenderParams.EMPTY;
            }
            String animId = readStringField(obj, "animId", "anim_id", "").trim();
            float speed = readFloatField(obj, "speed", "playback_speed", DEFAULT_ANIMATION_SPEED);
            float blendSec = readFloatField(obj, "blendSec", "blend_sec", DEFAULT_ANIMATION_BLEND_SEC);
            boolean loop = readBooleanField(obj, "loop", "looping", false);
            String layer = readStringField(obj, "layer", "mask", "FULL_BODY");
            long startedAtTick = readLongField(obj, "startedAtTick", "started_at_tick", 0L);
            float durationSec = readFloatField(obj, "durationSec", "duration_sec", 0.0f);
            String expressionHint = readStringField(obj, "expressionHint", "expression_hint", "");
            String targetUuid = readStringField(obj, "targetUuid", "target_uuid", "");
            Float targetYaw = readOptionalFloatField(obj, "targetYaw", "target_yaw");
            Float targetPitch = readOptionalFloatField(obj, "targetPitch", "target_pitch");
            if (animId.isEmpty() && targetUuid.isEmpty() && targetYaw == null && targetPitch == null) {
                return AnimationRenderParams.EMPTY;
            }
            return new AnimationRenderParams(
                    animId,
                    speed,
                    blendSec,
                    loop,
                    layer,
                    startedAtTick,
                    durationSec,
                    expressionHint,
                    targetUuid,
                    targetYaw,
                    targetPitch
            );
        } catch (Throwable ignored) {
            return AnimationRenderParams.EMPTY;
        }
    }

    /**
     * Synchronizes a companion's parsed {@link AnimationRenderParams} with FBXCraft v4's per-entity
     * {@code MotionBlender} with zero per-frame MethodHandle churn when unchanged, clean layer switching
     * between {@code FULL_BODY} and {@code UPPER_BODY} overlays, and smooth fade-out via
     * {@link #clearEntityAnimation} when cleared or switched to {@code "auto"}.
     */
    public static boolean syncEntityAnimationState(UUID entityId, AnimationRenderParams params) {
        if (entityId == null) {
            return false;
        }
        AnimationRenderParams safe = params == null ? AnimationRenderParams.EMPTY : params;
        EntityBridgeState st = getEntityState(entityId);
        SyncedAnimationSnapshot prev = st != null ? st.lastSyncedAnim : null;

        if (safe.hasActiveAnimation()) {
            boolean sameRequest = prev != null
                    && prev.animId().equalsIgnoreCase(safe.animId())
                    && Math.abs(prev.speed() - safe.speed()) <= 1e-3f
                    && Math.abs(prev.blendSec() - safe.blendSec()) <= 1e-3f
                    && prev.loop() == safe.loop()
                    && prev.layer().equalsIgnoreCase(safe.layer())
                    && prev.startedAtTick() == safe.startedAtTick();
            if (sameRequest) {
                return prev.active();
            }
            if (!supportsEntityAnimations()) {
                return false;
            }
            if (prev != null && prev.active() && !isSameAnimationLayerBucket(prev.layer(), safe.layer())) {
                clearEntityAnimation(entityId, prev.layer(), safe.blendSec());
            }
            boolean ok = setEntityAnimation(
                    entityId,
                    safe.animId(),
                    safe.speed(),
                    safe.blendSec(),
                    safe.loop(),
                    safe.layer()
            );
            recordSyncedAnimState(entityId, new SyncedAnimationSnapshot(
                    safe.animId(),
                    safe.speed(),
                    safe.blendSec(),
                    safe.loop(),
                    safe.layer(),
                    safe.startedAtTick(),
                    ok
            ));
            return ok;
        }

        if (safe.isClearToken()) {
            boolean alreadyCleared = prev != null
                    && !prev.active()
                    && prev.animId().equalsIgnoreCase(safe.animId())
                    && prev.startedAtTick() == safe.startedAtTick();
            if (alreadyCleared) {
                return false;
            }
            String clearLayer;
            if (prev != null && prev.active() && !isSameAnimationLayerBucket(prev.layer(), safe.layer())) {
                clearLayer = null;
            } else if (prev == null && "FULL_BODY".equalsIgnoreCase(safe.layer())) {
                clearLayer = null;
            } else {
                clearLayer = safe.layer();
            }
            boolean cleared = clearEntityAnimation(entityId, clearLayer, safe.blendSec());
            recordSyncedAnimState(entityId, new SyncedAnimationSnapshot(
                    safe.animId(),
                    safe.speed(),
                    safe.blendSec(),
                    false,
                    safe.layer(),
                    safe.startedAtTick(),
                    false
            ));
            return cleared;
        }

        if (prev != null && prev.active()) {
            boolean cleared = clearEntityAnimation(entityId, null, DEFAULT_ANIMATION_BLEND_SEC);
            if (st != null) {
                st.lastSyncedAnim = null;
            }
            return cleared;
        }
        if (prev != null && st != null) {
            st.lastSyncedAnim = null;
        }
        return false;
    }

    private static void recordSyncedAnimState(UUID entityId, SyncedAnimationSnapshot snapshot) {
        getOrCreateEntityState(entityId).lastSyncedAnim = snapshot;
    }

    private static boolean isSameAnimationLayerBucket(String layerA, String layerB) {
        return isOverlayLayerName(layerA) == isOverlayLayerName(layerB);
    }

    private static String normalizeClearLayer(String layer) {
        if (layer == null || layer.isBlank()) {
            return null;
        }
        String trimmed = layer.trim();
        String norm = trimmed.toLowerCase(Locale.ROOT).replace('-', '_').replace(' ', '_');
        return switch (norm) {
            case "left_arm_only" -> "left_arm";
            case "right_arm_only" -> "right_arm";
            case "tail_ears_only" -> "tail_ears";
            default -> trimmed;
        };
    }

    private static boolean isOverlayLayerName(String layer) {
        if (layer == null || layer.isBlank()) {
            return false;
        }
        String norm = layer.trim().toLowerCase(Locale.ROOT).replace('-', '_').replace(' ', '_');
        return switch (norm) {
            case "overlay", "upper", "upper_body", "action", "arms", "arms_only",
                    "left_arm", "left_arm_only", "right_arm", "right_arm_only",
                    "head", "head_only", "hands", "hands_only",
                    "tail", "tail_ears", "tail_ears_only", "additive" -> true;
            default -> false;
        };
    }

    /**
     * Pure-Java predicate determining whether the companion should naturally track her owner's
     * (or nearest player's) eyes when no explicit look target is present in {@code animationJson}.
     * Yields to choreography, combat aiming, work actions, and sleeping/laying poses.
     */
    public static boolean shouldAutoTrackOwnerLook(
            String animId,
            String fbxPose,
            boolean sleeping,
            boolean usingItem,
            boolean swinging,
            String activeTask
    ) {
        if (sleeping || usingItem || swinging) {
            return false;
        }
        if (animId != null && !animId.isBlank()) {
            String a = animId.trim().toLowerCase(Locale.ROOT);
            if (a.startsWith("dance_") || a.startsWith("combat_") || a.startsWith("work_")
                    || a.startsWith("pose_lay_") || "surv_sleep_breathe".equals(a)) {
                return false;
            }
        }
        if (fbxPose != null && !fbxPose.isBlank()) {
            String p = fbxPose.trim().toLowerCase(Locale.ROOT);
            if (p.startsWith("dance_") || p.startsWith("lay_") || p.startsWith("prone_")
                    || "lay".equals(p) || "lie".equals(p) || "afk_lay".equals(p)) {
                return false;
            }
        }
        if (activeTask != null && !activeTask.isBlank()) {
            String t = activeTask.trim().toLowerCase(Locale.ROOT);
            if (t.contains("attack") || t.contains("combat") || t.contains("shoot")
                    || t.contains("mine") || t.contains("dig") || t.contains("build")
                    || t.contains("schematic") || t.contains("chop") || t.contains("farm")) {
                return false;
            }
        }
        return true;
    }

    /**
     * Computes relative Minecraft gaze angles ({@code +relYawDeg} right, {@code +relPitchDeg} down)
     * from a companion's eyes to a world-space focus point, with smooth peripheral attenuation
     * between {@code 75°} and {@code 110°} so walking behind the companion never snaps her head.
     */
    public static LookTargetAngles computeRelativeLookAngles(
            double fromX,
            double fromEyeY,
            double fromZ,
            float bodyYawDeg,
            double toX,
            double toAimY,
            double toZ,
            double maxRangeBlocks
    ) {
        if (!Double.isFinite(fromX) || !Double.isFinite(fromEyeY) || !Double.isFinite(fromZ)
                || !Float.isFinite(bodyYawDeg)
                || !Double.isFinite(toX) || !Double.isFinite(toAimY) || !Double.isFinite(toZ)
                || !Double.isFinite(maxRangeBlocks) || maxRangeBlocks <= 0.0) {
            return LookTargetAngles.INACTIVE;
        }
        double dx = toX - fromX;
        double dy = toAimY - fromEyeY;
        double dz = toZ - fromZ;
        double distSq = dx * dx + dy * dy + dz * dz;
        if (distSq < 1e-4 || distSq > maxRangeBlocks * maxRangeBlocks) {
            return LookTargetAngles.INACTIVE;
        }
        double horiz = Math.hypot(dx, dz);
        float worldYaw = horiz > 1e-5 ? (float) Math.toDegrees(Math.atan2(-dx, dz)) : bodyYawDeg;
        float rawRelYaw = wrapDegrees(worldYaw - bodyYawDeg);
        float rawPitch = (float) -Math.toDegrees(Math.atan2(dy, Math.max(1e-4, horiz)));
        float absYaw = Math.abs(rawRelYaw);

        if (absYaw > 110.0f) {
            return LookTargetAngles.INACTIVE;
        }
        float clampedPitch = clampLookPitchDeg(rawPitch);
        if (absYaw <= MAX_LOOK_YAW_DEG) {
            return new LookTargetAngles(rawRelYaw, clampedPitch, true);
        }
        // Smooth peripheral falloff [75° .. 110°] back toward forward neutral -> zero ±180° flip snapping
        float u = (absYaw - MAX_LOOK_YAW_DEG) / (110.0f - MAX_LOOK_YAW_DEG);
        float smooth = u * u * (3.0f - 2.0f * u);
        float fade = Math.max(0.0f, Math.min(1.0f, 1.0f - smooth));
        float fadedYaw = Math.copySign(MAX_LOOK_YAW_DEG * fade, rawRelYaw);
        float fadedPitch = clampedPitch * fade;
        return new LookTargetAngles(fadedYaw, fadedPitch, true);
    }

    /**
     * Frame-rate-independent per-entity exponential gaze smoother ensuring zero head/eye snapping
     * when acquiring, tracking, or releasing a look target.
     */
    public static LookTargetAngles updateEntitySmoothLookTarget(
            UUID entityId,
            boolean hasTarget,
            float targetRelYawDeg,
            float targetRelPitchDeg,
            float ageTicks
    ) {
        float safeAge = Float.isFinite(ageTicks) ? Math.max(0.0f, ageTicks) : 0.0f;
        float safeTargetYaw = clampLookYawDeg(targetRelYawDeg);
        float safeTargetPitch = clampLookPitchDeg(targetRelPitchDeg);

        if (entityId == null) {
            return hasTarget
                    ? new LookTargetAngles(safeTargetYaw, safeTargetPitch, true)
                    : LookTargetAngles.INACTIVE;
        }
        EntityBridgeState st = getEntityState(entityId);

        if (!hasTarget) {
            if (st == null || !st.hasSmoothLook) {
                return LookTargetAngles.INACTIVE;
            }
            float dtSec = computeLookDtSec(st.smoothLookLastAge, safeAge);
            float alpha = dtSec <= 0.0f ? 0.0f : (1.0f - (float) Math.exp(-7.0 * dtSec));
            float nextYaw = st.smoothLookYaw * (1.0f - alpha);
            float nextPitch = st.smoothLookPitch * (1.0f - alpha);
            if (Math.abs(nextYaw) < 0.25f && Math.abs(nextPitch) < 0.25f) {
                st.hasSmoothLook = false;
                st.smoothLookYaw = 0.0f;
                st.smoothLookPitch = 0.0f;
                return LookTargetAngles.INACTIVE;
            }
            st.smoothLookYaw = nextYaw;
            st.smoothLookPitch = nextPitch;
            st.smoothLookLastAge = safeAge;
            return new LookTargetAngles(nextYaw, nextPitch, true);
        }

        EntityBridgeState target = st != null ? st : getOrCreateEntityState(entityId);
        boolean hadPrev = target.hasSmoothLook;
        float curYaw = hadPrev ? target.smoothLookYaw : 0.0f;
        float curPitch = hadPrev ? target.smoothLookPitch : 0.0f;
        float dtSec = hadPrev ? computeLookDtSec(target.smoothLookLastAge, safeAge) : 0.05f;
        float alpha = dtSec <= 0.0f ? 0.0f : (1.0f - (float) Math.exp(-12.0 * dtSec));
        float nextYaw = clampLookYawDeg(curYaw + (safeTargetYaw - curYaw) * alpha);
        float nextPitch = clampLookPitchDeg(curPitch + (safeTargetPitch - curPitch) * alpha);
        target.smoothLookYaw = nextYaw;
        target.smoothLookPitch = nextPitch;
        target.smoothLookLastAge = safeAge;
        target.hasSmoothLook = true;
        return new LookTargetAngles(nextYaw, nextPitch, true);
    }

    private static float computeLookDtSec(float prevAgeTicks, float currentAgeTicks) {
        if (!Float.isFinite(prevAgeTicks) || !Float.isFinite(currentAgeTicks)) {
            return 0.05f;
        }
        float deltaTicks = currentAgeTicks - prevAgeTicks;
        if (deltaTicks < 0.0f) {
            return 0.05f;
        }
        float clampedTicks = Math.min(4.0f, deltaTicks);
        return clampedTicks / 20.0f;
    }

    /**
     * Resolves the effective FBX model key for a companion from its synced {@code entityFbxModel}
     * and the configured {@link OalgoMindConfig#defaultFbxModel()}.
     *
     * <p>Returns {@code ""} when FBX should not be used (either explicitly disabled via
     * {@code "none"} or neither entity nor config specifies a model).
     */
    public static String resolveEffectiveModel(String entityFbxModel) {
        if (entityFbxModel != null && !entityFbxModel.isEmpty()) {
            String normEntity = fastNormalizeFbxModel(entityFbxModel);
            if (CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normEntity)) {
                return "";
            }
            if (!normEntity.isEmpty()) {
                return normEntity;
            }
        }
        OalgoMindConfig cfg = MindContext.get().findService(OalgoMindConfig.class).orElse(null);
        String configDefault = cfg != null ? cfg.defaultFbxModel() : "";
        return resolveEffectiveModel("", configDefault);
    }

    public static String resolveEffectiveModel(String entityFbxModel, String configDefaultFbxModel) {
        String normEntity = fastNormalizeFbxModel(entityFbxModel);
        if (CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normEntity)) {
            return "";
        }
        if (!normEntity.isEmpty()) {
            return normEntity;
        }
        String normDefault = fastNormalizeFbxModel(configDefaultFbxModel);
        if (CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normDefault)) {
            return "";
        }
        return normDefault;
    }

    private static String fastNormalizeFbxModel(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        String trimmed = trimFast(raw);
        int len = trimmed.length();
        if (len == 0) {
            return "";
        }
        switch (len) {
            case 3 -> {
                if ("off".equalsIgnoreCase(trimmed) || "png".equalsIgnoreCase(trimmed)) {
                    return CompanionProfile.FBX_MODEL_NONE;
                }
            }
            case 4 -> {
                if ("none".equalsIgnoreCase(trimmed)) {
                    return CompanionProfile.FBX_MODEL_NONE;
                }
                if ("auto".equalsIgnoreCase(trimmed)) {
                    return "";
                }
            }
            case 7 -> {
                if ("vanilla".equalsIgnoreCase(trimmed)) {
                    return CompanionProfile.FBX_MODEL_NONE;
                }
                if ("default".equalsIgnoreCase(trimmed) || "inherit".equalsIgnoreCase(trimmed)) {
                    return "";
                }
            }
            case 11 -> {
                if ("default_png".equalsIgnoreCase(trimmed)) {
                    return CompanionProfile.FBX_MODEL_NONE;
                }
            }
            default -> {
            }
        }
        char prev = 0;
        for (int i = 0; i < len; i++) {
            char ch = trimmed.charAt(i);
            if (ch == '/' || ch == '\\' || ch == '\0' || (ch == '.' && prev == '.')) {
                return "";
            }
            prev = ch;
        }
        return len > 64 ? trimmed.substring(0, 64) : trimmed;
    }

    private static boolean isFbxDisabledFast(String modelKey) {
        return CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(fastNormalizeFbxModel(modelKey));
    }

    private static boolean isBlankFast(String s) {
        int len = s.length();
        for (int i = 0; i < len; i++) {
            if (!Character.isWhitespace(s.charAt(i))) {
                return false;
            }
        }
        return true;
    }

    private static String trimFast(String s) {
        int len = s.length();
        if (len == 0) {
            return s;
        }
        if (s.charAt(0) > ' ' && s.charAt(len - 1) > ' ') {
            return s;
        }
        return s.trim();
    }

    private static boolean startsWithIgnoreCase(String s, String prefix) {
        int plen = prefix.length();
        return s.length() >= plen && s.regionMatches(true, 0, prefix, 0, plen);
    }

    public static final float LIPSYNC_ATTACK_ALPHA = 0.55f;
    public static final float LIPSYNC_DECAY_ALPHA = 0.28f;

    /**
     * Computes smooth speech mouth openness in {@code [0.0, 1.0]} for FBX viseme lip-sync
     * using the synthetic syllable fallback wave when no live audio envelope is provided.
     *
     * <p>When {@code speaking} is {@code true}, generates natural syllable-like multi-frequency
     * modulation smoothed against {@code previousMouth}. When {@code false}, smoothly decays back
     * to {@code 0.0f} with a snap-to-zero threshold to avoid subnormal tail drift.
     */
    public static float computeSpeechMouthOpenness(boolean speaking, float ageTicks, float previousMouth) {
        float prev = Float.isFinite(previousMouth) ? Math.max(0.0f, Math.min(1.0f, previousMouth)) : 0.0f;
        float t = Float.isFinite(ageTicks) ? Math.max(0.0f, ageTicks) : 0.0f;
        if (!speaking) {
            float decayed = prev * 0.72f;
            return decayed < 0.01f ? 0.0f : decayed;
        }
        // Syllable-rate primary oscillation (~2.8 Hz at 20 TPS) + harmonic modulation for organic speech.
        double primary = 0.5 + 0.5 * Math.sin(t * 0.88);
        double harmonic = 0.5 + 0.5 * Math.sin(t * 1.93 + 1.1);
        double envelope = 0.65 + 0.35 * Math.sin(t * 0.31 + 0.4);
        float target = (float) ((0.18 + 0.78 * (0.65 * primary + 0.35 * harmonic)) * envelope);
        target = Math.max(0.12f, Math.min(0.98f, target));
        float smoothed = prev + (target - prev) * 0.38f;
        return Math.max(0.0f, Math.min(1.0f, smoothed));
    }

    /**
     * Computes real-time audio-driven FBX mouth openness in {@code [0.0, 1.0]}.
     *
     * <p>When {@code speaking} is {@code true} and {@code voiceAmplitude >= 0.0f}, drives the mouth
     * directly from live audio loudness with fast attack ({@value #LIPSYNC_ATTACK_ALPHA}) and natural
     * decay ({@value #LIPSYNC_DECAY_ALPHA}), closing cleanly to {@code 0.0f} during mid-sentence
     * silence pauses. Falls back to the synthetic syllable wave ONLY when {@code voiceAmplitude < 0.0f}.</p>
     */
    public static float computeSpeechMouthOpenness(
            boolean speaking,
            float voiceAmplitude,
            float ageTicks,
            float previousMouth
    ) {
        float prev = Float.isFinite(previousMouth) ? Math.max(0.0f, Math.min(1.0f, previousMouth)) : 0.0f;
        if (!speaking) {
            float decayed = prev * 0.72f;
            return decayed < 0.01f ? 0.0f : decayed;
        }
        if (Float.isFinite(voiceAmplitude) && voiceAmplitude >= 0.0f) {
            float target = Math.max(0.0f, Math.min(1.0f, voiceAmplitude));
            float alpha = target >= prev ? LIPSYNC_ATTACK_ALPHA : LIPSYNC_DECAY_ALPHA;
            float next = prev + (target - prev) * alpha;
            if (target < 0.01f && next < 0.01f) {
                return 0.0f;
            }
            return Math.max(0.0f, Math.min(1.0f, next));
        }
        return computeSpeechMouthOpenness(true, ageTicks, prev);
    }

    /**
     * Updates and returns the per-entity smoothed mouth openness on the client render thread
     * (backward-compatible 3-arg overload using synthetic syllable fallback).
     */
    public static float updateEntityMouthOpenness(UUID entityId, boolean speaking, float ageTicks) {
        return updateEntityMouthOpenness(entityId, speaking, -1.0f, ageTicks);
    }

    /**
     * Updates and returns the per-entity smoothed mouth openness on the client render thread,
     * driving directly from {@code voiceAmplitude} when {@code >= 0.0f} and falling back to
     * synthetic syllables only when {@code voiceAmplitude < 0.0f}.
     */
    public static float updateEntityMouthOpenness(
            UUID entityId,
            boolean speaking,
            float voiceAmplitude,
            float ageTicks
    ) {
        if (entityId == null) {
            return computeSpeechMouthOpenness(speaking, voiceAmplitude, ageTicks, 0.0f);
        }
        EntityBridgeState st = getEntityState(entityId);
        if (!speaking) {
            if (st == null || !st.mouthTracked) {
                return 0.0f;
            }
            float next = computeSpeechMouthOpenness(false, voiceAmplitude, ageTicks, st.mouthOpenness);
            if (next <= 0.0f) {
                st.mouthOpenness = 0.0f;
                st.mouthTracked = false;
            } else {
                st.mouthOpenness = next;
            }
            return next;
        }
        EntityBridgeState target = st != null ? st : getOrCreateEntityState(entityId);
        float prev = target.mouthTracked ? target.mouthOpenness : 0.0f;
        float next = computeSpeechMouthOpenness(true, voiceAmplitude, ageTicks, prev);
        target.mouthOpenness = next;
        target.mouthTracked = true;
        return next;
    }

    /**
     * Keeps FBXCraft's client-side {@code ENTITY_MENU_STATE} strictly synchronized with the
     * authoritative synced {@code DATA_FBX_MENU_JSON} on {@code OalgoCompanionEntity}.
     * Prevents stale preset/override keys from lingering after {@code /mind resetoutfit},
     * {@code /mind outfit ... reset}, or remote multiplayer sync updates.
     */
    public static void syncEntityMenuState(
            UUID entityId,
            String modelKey,
            String syncedMenuJson,
            Map<String, Float> menuOverrides
    ) {
        if (entityId == null || modelKey == null || isBlankFast(modelKey)) {
            return;
        }
        String normModel = fastNormalizeFbxModel(modelKey);
        if (normModel.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normModel)) {
            clearEntityStateIfTracked(entityId);
            return;
        }
        String normJson = (syncedMenuJson == null || isBlankFast(syncedMenuJson)) ? "{}" : syncedMenuJson;
        EntityBridgeState st = getEntityState(entityId);
        String prevModel = st != null ? st.lastSyncedModel : null;
        String prevJson = st != null ? st.lastSyncedMenuJson : null;
        boolean modelChanged = prevModel != null && !prevModel.equalsIgnoreCase(normModel);
        boolean jsonChanged = prevModel == null || (normJson != prevJson && !normJson.equals(prevJson));

        if (modelChanged) {
            clearEntityState(entityId);
        }

        boolean emptyOverrides = (menuOverrides == null || menuOverrides.isEmpty());
        if (emptyOverrides) {
            if (modelChanged || jsonChanged || !isEntityMenuStateEmpty(entityId)) {
                resetEntityMenu(entityId, normModel);
                recordSyncedMenuState(entityId, normModel, normJson);
            }
            return;
        }
        if (modelChanged || jsonChanged) {
            Map<?, ?> rawClient = getRawEntityMenuState(entityId);
            if (!rawMenuMapsEqual(rawClient, menuOverrides)) {
                if (rawClient != null && !rawClient.isEmpty()) {
                    resetEntityMenu(entityId, normModel);
                }
                setEntityMenuBatch(entityId, normModel, menuOverrides);
            }
            recordSyncedMenuState(entityId, normModel, normJson);
        }
    }

    private static boolean isEntityMenuStateEmpty(UUID entityId) {
        Map<?, ?> raw = getRawEntityMenuState(entityId);
        return raw == null || raw.isEmpty();
    }

    private static Map<?, ?> getRawEntityMenuState(UUID entityId) {
        ApiHandles h = resolveHandles();
        if (h == null || h.getEntityMenuState == null) {
            return null;
        }
        try {
            return (Map<?, ?>) h.getEntityMenuState.invokeExact(entityId);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.getEntityMenuState failed: {}", t.toString());
            return null;
        }
    }

    private static boolean rawMenuMapsEqual(Map<?, ?> raw, Map<String, Float> target) {
        if (raw == target) {
            return true;
        }
        if (raw == null || target == null) {
            return (raw == null || raw.isEmpty()) && (target == null || target.isEmpty());
        }
        if (raw.size() != target.size()) {
            return false;
        }
        for (Map.Entry<String, Float> e : target.entrySet()) {
            Object rv = raw.get(e.getKey());
            Float tv = e.getValue();
            if (!(rv instanceof Number n) || tv == null) {
                return false;
            }
            float rf = n.floatValue();
            if (!Float.isFinite(rf) || Math.abs(rf - tv) > 1e-3f) {
                return false;
            }
        }
        return true;
    }

    private static void recordSyncedMenuState(UUID entityId, String normModel, String normJson) {
        EntityBridgeState target = getOrCreateEntityState(entityId);
        target.lastSyncedModel = normModel;
        target.lastSyncedMenuJson = normJson;
    }

    private static boolean menuMapsEqual(Map<String, Float> a, Map<String, Float> b) {
        if (a == b) {
            return true;
        }
        if (a == null || b == null || a.size() != b.size()) {
            return false;
        }
        for (Map.Entry<String, Float> e : a.entrySet()) {
            Float other = b.get(e.getKey());
            Float cur = e.getValue();
            if (other == null || cur == null || Math.abs(cur - other) > 1e-3f) {
                return false;
            }
        }
        return true;
    }

    public static void clearClientCaches() {
        ENTITY_STATE.clear();
        lastEntityState = null;
        clearParseCaches();
    }

    private static void clearParseCaches() {
        for (int i = 0; i < PARSE_CACHE_SIZE; i++) {
            GOGO_PARSE_CACHE.setRelease(i, null);
            ANIM_PARSE_CACHE.setRelease(i, null);
            EXPR_PARSE_CACHE.setRelease(i, null);
            EFFECTIVE_MENU_CACHE.setRelease(i, null);
        }
    }

    /**
     * Pure-Java directory scanner discovering FBX/BFX avatar models under
     * {@code <gameDir>/config/fbxskins/} and {@code <gameDir>/fbxskins/}.
     */
    public static List<String> scanModelsOnDisk(Path gameDir) {
        if (gameDir == null) {
            return List.of();
        }
        Set<String> found = new LinkedHashSet<>();
        scanSingleRoot(gameDir.resolve("config").resolve("fbxskins"), found);
        scanSingleRoot(gameDir.resolve("fbxskins"), found);
        List<String> out = new ArrayList<>(found);
        out.sort(String.CASE_INSENSITIVE_ORDER);
        return Collections.unmodifiableList(out);
    }

    private static void scanSingleRoot(Path dir, Set<String> out) {
        if (dir == null || !Files.isDirectory(dir)) {
            return;
        }
        try (Stream<Path> stream = Files.list(dir)) {
            stream.forEach(entry -> {
                String name = entry.getFileName().toString();
                if (Files.isDirectory(entry)) {
                    if (directoryContainsModel(entry)) {
                        String clean = CompanionProfile.normalizeFbxModel(name);
                        if (!clean.isEmpty() && !CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(clean)) {
                            out.add(clean);
                        }
                    }
                } else if (Files.isRegularFile(entry) && isModelFileName(name)) {
                    int dot = name.lastIndexOf('.');
                    String stem = dot > 0 ? name.substring(0, dot) : name;
                    String clean = CompanionProfile.normalizeFbxModel(stem);
                    if (!clean.isEmpty() && !CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(clean)) {
                        out.add(clean);
                    }
                }
            });
        } catch (Throwable ignored) {
        }
    }

    private static boolean directoryContainsModel(Path dir) {
        try (Stream<Path> stream = Files.list(dir)) {
            return stream.anyMatch(p -> Files.isRegularFile(p) && isModelFileName(p.getFileName().toString()));
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean isModelFileName(String name) {
        if (name == null) {
            return false;
        }
        String lower = name.toLowerCase(Locale.ROOT);
        return lower.endsWith(".fbx") || lower.endsWith(".bfx");
    }

    private static List<String> copyStringList(List<?> raw) {
        if (raw == null || raw.isEmpty()) {
            return List.of();
        }
        List<String> out = new ArrayList<>(raw.size());
        for (Object item : raw) {
            if (item instanceof String s && !s.isBlank()) {
                out.add(s);
            }
        }
        return Collections.unmodifiableList(out);
    }

    // -------------------------------------------------------------------------
    // Test Hooks (package-private / public for unit tests only)
    // -------------------------------------------------------------------------

    public static void setApiClassNameForTest(String className) {
        synchronized (INIT_LOCK) {
            apiClassName = (className == null || className.isBlank()) ? DEFAULT_API_CLASS : className;
            handles = null;
        }
    }

    public static void resetForTest() {
        synchronized (INIT_LOCK) {
            apiClassName = DEFAULT_API_CLASS;
            handles = null;
        }
        clearClientCaches();
    }
}
