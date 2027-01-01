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
    public static final float MIN_GOGOLOCO_HEIGHT_OFFSET = -1.0f;
    public static final float MAX_GOGOLOCO_HEIGHT_OFFSET = 1.5f;

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.fbx");
    private static final int MAX_MOUTH_CACHE_ENTRIES = 256;

    private static final ConcurrentHashMap<UUID, Float> MOUTH_STATE = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<UUID, SyncedMenuSnapshot> LAST_SYNCED_MENU_STATE =
            new ConcurrentHashMap<>();
    private static final Object INIT_LOCK = new Object();

    private record SyncedMenuSnapshot(String modelKey, String menuJson) {
    }

    private static volatile String apiClassName = DEFAULT_API_CLASS;
    private static volatile boolean initialized = false;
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
            MethodHandle renderEntityPreview
    ) {
    }

    private static ApiHandles resolveHandles() {
        if (initialized) {
            return handles;
        }
        synchronized (INIT_LOCK) {
            if (initialized) {
                return handles;
            }
            handles = lookupApiHandles(apiClassName);
            initialized = true;
            return handles;
        }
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

            LOG.info("[oalgomind] Optional FBXCraft bridge bound to {} (v2={}, v3Radial={}, v3Preview={})",
                    className,
                    setEntityGoGoLoco != null && applyEntityPreset != null,
                    openEntityRadialMenu != null,
                    renderEntityPreview != null);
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
                    renderEntityPreview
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
        ApiHandles h = resolveHandles();
        if (h == null) {
            return false;
        }
        try {
            return (boolean) h.isAvailable.invokeExact();
        } catch (Throwable t) {
            LOG.debug("[oalgomind] FbxEntityApi.isAvailable failed: {}", t.toString());
            return false;
        }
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
        if (entity == null || state == null || modelKey == null || modelKey.isBlank()
                || CompanionProfile.isFbxExplicitlyDisabled(modelKey)) {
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
            String safePose = (poseName == null || poseName.isBlank()) ? null : poseName;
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
        MOUTH_STATE.remove(entityId);
        LAST_SYNCED_MENU_STATE.remove(entityId);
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
        if (entityId == null) {
            return;
        }
        if (LAST_SYNCED_MENU_STATE.containsKey(entityId) || MOUTH_STATE.containsKey(entityId)) {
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
            String safePose = (pose == null || pose.isBlank()) ? "off" : pose.trim();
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
        if (h == null || h.openEntityRadialMenu == null) {
            return false;
        }
        return isAvailable();
    }

    /**
     * Returns {@code true} when FBXCraft v3's {@code renderEntityPreview} MethodHandle is bound
     * and FBXCraft reports available.
     */
    public static boolean supportsEntityPreview() {
        ApiHandles h = resolveHandles();
        if (h == null || h.renderEntityPreview == null) {
            return false;
        }
        return isAvailable();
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
    // Model Resolution, GoGoLoco Helpers, Speech Lip-Sync & Disk Fallback (pure Java)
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
        if (json == null || json.isBlank()) {
            return GoGoLocoRenderParams.DEFAULT;
        }
        try {
            JsonElement parsed = JsonParser.parseString(json);
            if (!parsed.isJsonObject()) {
                return GoGoLocoRenderParams.DEFAULT;
            }
            JsonObject obj = parsed.getAsJsonObject();
            float height = readFloatField(obj, "heightOffset", "height_offset", 0.0f);
            boolean poseLock = readBooleanField(obj, "poseLock", "pose_lock", false);
            boolean autoStand = readBooleanField(obj, "autoStand", "auto_stand", true);
            return new GoGoLocoRenderParams(height, poseLock, autoStand);
        } catch (Throwable ignored) {
            return GoGoLocoRenderParams.DEFAULT;
        }
    }

    /**
     * Computes the world-space Y adjustment (in blocks) for the companion's {@code [AI] Name}
     * nameplate and Speaking/Listening/Task badge so they hug the avatar head crisply across
     * standing, sitting, crouching, laying, floating, and GoGoLoco {@code heightOffset} states
     * without drifting high into open sky (minimizing Iris Bliss-Vulkan TAA sky blur).
     */
    public static float computeNameplateOffsetY(String fbxPose, float heightOffset) {
        float poseDelta = -0.08f;
        if (fbxPose != null && !fbxPose.isBlank()) {
            String p = fbxPose.trim().toLowerCase(Locale.ROOT);
            if (p.equals("sit_ledge")) {
                poseDelta = -0.42f;
            } else if (p.startsWith("sit_") || p.equals("sit") || p.equals("afk_sit")) {
                poseDelta = -0.68f;
            } else if (p.startsWith("crouch_") || p.equals("crouch")
                    || p.equals("kneel") || p.equals("one_knee") || p.equals("cat_crouch")) {
                poseDelta = -0.48f;
            } else if (p.startsWith("lay_") || p.equals("lay") || p.equals("lie")
                    || p.startsWith("prone_") || p.equals("afk_lay")) {
                poseDelta = -1.12f;
            } else if (p.equals("float_meditate") || p.equals("float_sit") || p.equals("afk_float")) {
                poseDelta = 0.12f;
            } else if (p.startsWith("float_") || p.equals("float")) {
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

    /**
     * Resolves the effective FBX model key for a companion from its synced {@code entityFbxModel}
     * and the configured {@link OalgoMindConfig#defaultFbxModel()}.
     *
     * <p>Returns {@code ""} when FBX should not be used (either explicitly disabled via
     * {@code "none"} or neither entity nor config specifies a model).
     */
    public static String resolveEffectiveModel(String entityFbxModel) {
        String configDefault = MindContext.get()
                .findService(OalgoMindConfig.class)
                .map(OalgoMindConfig::defaultFbxModel)
                .orElse("");
        return resolveEffectiveModel(entityFbxModel, configDefault);
    }

    public static String resolveEffectiveModel(String entityFbxModel, String configDefaultFbxModel) {
        String normEntity = CompanionProfile.normalizeFbxModel(entityFbxModel);
        if (CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normEntity)) {
            return "";
        }
        if (!normEntity.isEmpty()) {
            return normEntity;
        }
        String normDefault = CompanionProfile.normalizeFbxModel(configDefaultFbxModel);
        if (CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normDefault)) {
            return "";
        }
        return normDefault;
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
        if (MOUTH_STATE.size() > MAX_MOUTH_CACHE_ENTRIES) {
            MOUTH_STATE.clear();
        }
        float prev = MOUTH_STATE.getOrDefault(entityId, 0.0f);
        float next = computeSpeechMouthOpenness(speaking, voiceAmplitude, ageTicks, prev);
        if (next <= 0.0f && !speaking) {
            MOUTH_STATE.remove(entityId);
        } else {
            MOUTH_STATE.put(entityId, next);
        }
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
        if (entityId == null || modelKey == null || modelKey.isBlank()) {
            return;
        }
        String normModel = CompanionProfile.normalizeFbxModel(modelKey);
        if (normModel.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normModel)) {
            clearEntityStateIfTracked(entityId);
            return;
        }
        String normJson = (syncedMenuJson == null || syncedMenuJson.isBlank()) ? "{}" : syncedMenuJson;
        SyncedMenuSnapshot prev = LAST_SYNCED_MENU_STATE.get(entityId);
        boolean modelChanged = prev != null && !prev.modelKey().equalsIgnoreCase(normModel);
        boolean jsonChanged = prev == null || !prev.menuJson().equals(normJson);

        if (modelChanged) {
            clearEntityState(entityId);
        }

        boolean emptyOverrides = (menuOverrides == null || menuOverrides.isEmpty());
        if (emptyOverrides) {
            if (modelChanged || jsonChanged || !getEntityMenuState(entityId).isEmpty()) {
                resetEntityMenu(entityId, normModel);
                recordSyncedMenuState(entityId, normModel, normJson);
            }
            return;
        }
        if (modelChanged || jsonChanged) {
            Map<String, Float> currentClient = getEntityMenuState(entityId);
            if (!menuMapsEqual(currentClient, menuOverrides)) {
                if (!currentClient.isEmpty()) {
                    resetEntityMenu(entityId, normModel);
                }
                setEntityMenuBatch(entityId, normModel, menuOverrides);
            }
            recordSyncedMenuState(entityId, normModel, normJson);
        }
    }

    private static void recordSyncedMenuState(UUID entityId, String normModel, String normJson) {
        if (LAST_SYNCED_MENU_STATE.size() > MAX_MOUTH_CACHE_ENTRIES) {
            LAST_SYNCED_MENU_STATE.clear();
        }
        LAST_SYNCED_MENU_STATE.put(entityId, new SyncedMenuSnapshot(normModel, normJson));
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
        MOUTH_STATE.clear();
        LAST_SYNCED_MENU_STATE.clear();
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
            initialized = false;
            handles = null;
        }
    }

    public static void resetForTest() {
        synchronized (INIT_LOCK) {
            apiClassName = DEFAULT_API_CLASS;
            initialized = false;
            handles = null;
        }
        MOUTH_STATE.clear();
        LAST_SYNCED_MENU_STATE.clear();
    }
}
