package com.oalgocraft.mind.companion.client;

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
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.Stream;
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
 * even when {@code fbxskins} is not installed.
 */
public final class FbxCompanionBridge {
    public static final String DEFAULT_API_CLASS = "dev.fbxskins.client.FbxEntityApi";
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.fbx");
    private static final int MAX_MOUTH_CACHE_ENTRIES = 256;

    private static final ConcurrentHashMap<UUID, Float> MOUTH_STATE = new ConcurrentHashMap<>();
    private static final Object INIT_LOCK = new Object();

    private static volatile String apiClassName = DEFAULT_API_CLASS;
    private static volatile boolean initialized = false;
    private static volatile ApiHandles handles = null;

    private FbxCompanionBridge() {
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
            MethodHandle clearEntityState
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

            LOG.info("[oalgomind] Optional FBXCraft bridge bound to {}", className);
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
                    clearEntityState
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
    // Public Bridge API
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
            Map<String, Float> copy = new java.util.LinkedHashMap<>();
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

    // -------------------------------------------------------------------------
    // Model Resolution, Speech Lip-Sync & Disk Fallback Helpers (pure Java)
    // -------------------------------------------------------------------------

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

    /**
     * Computes smooth speech mouth openness in {@code [0.0, 1.0]} for FBX viseme lip-sync.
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
     * Updates and returns the per-entity smoothed mouth openness on the client render thread.
     */
    public static float updateEntityMouthOpenness(UUID entityId, boolean speaking, float ageTicks) {
        if (entityId == null) {
            return computeSpeechMouthOpenness(speaking, ageTicks, 0.0f);
        }
        if (MOUTH_STATE.size() > MAX_MOUTH_CACHE_ENTRIES) {
            MOUTH_STATE.clear();
        }
        float prev = MOUTH_STATE.getOrDefault(entityId, 0.0f);
        float next = computeSpeechMouthOpenness(speaking, ageTicks, prev);
        if (next <= 0.0f && !speaking) {
            MOUTH_STATE.remove(entityId);
        } else {
            MOUTH_STATE.put(entityId, next);
        }
        return next;
    }

    public static void clearClientCaches() {
        MOUTH_STATE.clear();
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
    }
}
