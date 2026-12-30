package com.techoptimizer.config;

import com.techoptimizer.api.LodLevel;
import com.techoptimizer.api.OptimizationPreset;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.stream.Collectors;
import net.neoforged.neoforge.common.ModConfigSpec;
import org.apache.commons.lang3.tuple.Pair;
import org.jspecify.annotations.Nullable;

/**
 * Client-side configuration specification and runtime query helpers for TechOptimizer.
 * Registered under {@link net.neoforged.fml.config.ModConfig.Type#CLIENT}.
 */
public final class ConfigManager {
    private static final String PREFIX_GENERAL = "general";
    private static final String PREFIX_DISTANCES = "lod_distances";
    private static final String PREFIX_INTERVALS = "update_intervals";
    private static final String PREFIX_CACHE = "cache";
    private static final String PREFIX_FILTERS = "filters";

    private final ModConfigSpec spec;
    private final ClientConfig config;

    private volatile @Nullable Set<String> cachedWhitelist;
    private volatile @Nullable Set<String> cachedBlacklist;
    private volatile @Nullable Set<String> cachedExcludedMods;

    public ConfigManager() {
        Pair<ClientConfig, ModConfigSpec> pair = new ModConfigSpec.Builder().configure(ClientConfig::new);
        this.config = pair.getLeft();
        this.spec = pair.getRight();
    }

    public ModConfigSpec getSpec() {
        return spec;
    }

    /**
     * Clears cached normalized filter sets (called on {@code ModConfigEvent.Loading} /
     * {@code Reloading} and {@code /techoptimizer reload}).
     */
    public void invalidateFilterCaches() {
        cachedWhitelist = null;
        cachedBlacklist = null;
        cachedExcludedMods = null;
    }

    public boolean isAdaptiveUpdatesEnabled() {
        return config.enableAdaptiveUpdates.get();
    }

    public boolean isLodEnabled() {
        return config.enableLod.get();
    }

    public boolean isOcclusionCullingEnabled() {
        return config.enableOcclusionCulling.get();
    }

    public boolean isAnimationOptimizationEnabled() {
        return config.enableAnimationOptimization.get();
    }

    public boolean isRenderStateCacheEnabled() {
        return config.enableRenderStateCache.get();
    }

    public int getMaxCachedRenderStates() {
        return config.maxCachedRenderStates.get();
    }

    public int getRenderStateCacheTtlTicks() {
        return config.renderStateCacheTtlTicks.get();
    }

    public int getMaxTrackedAnimations() {
        return config.maxTrackedAnimations.get();
    }

    public OptimizationPreset getPreset() {
        return config.preset.get();
    }

    public void setPreset(OptimizationPreset preset) {
        config.preset.set(preset);
        config.preset.save();
    }

    public boolean isDebugMode() {
        return config.debugMode.get();
    }

    public void setDebugMode(boolean enabled) {
        config.debugMode.set(enabled);
        config.debugMode.save();
    }

    /**
     * Returns the preset-scaled, monotonically non-decreasing distance threshold for {@code level}.
     */
    public double getEffectiveDistance(LodLevel level) {
        double scale = getPreset().getDistanceScale();
        double d0 = Math.max(0.0, config.lod0MaxDistance.get() * scale);
        if (level == LodLevel.LOD0) {
            return d0;
        }
        double d1 = Math.max(d0, config.lod1MaxDistance.get() * scale);
        if (level == LodLevel.LOD1) {
            return d1;
        }
        double d2 = Math.max(d1, config.lod2MaxDistance.get() * scale);
        if (level == LodLevel.LOD2) {
            return d2;
        }
        double d3 = Math.max(d2, config.lod3MaxDistance.get() * scale);
        if (level == LodLevel.LOD3) {
            return d3;
        }
        return Double.MAX_VALUE;
    }

    public int getEffectiveIntervalTicks(LodLevel level) {
        double scale = getPreset().getIntervalScale();
        int base = switch (level) {
            case LOD0 -> config.lod0IntervalTicks.get();
            case LOD1 -> config.lod1IntervalTicks.get();
            case LOD2 -> config.lod2IntervalTicks.get();
            case LOD3 -> config.lod3IntervalTicks.get();
            case SUSPENDED -> config.suspendedIntervalTicks.get();
        };
        return Math.max(1, (int) Math.round(base * scale));
    }

    public Set<String> getMachineWhitelist() {
        Set<String> cached = cachedWhitelist;
        if (cached != null) {
            return cached;
        }
        Set<String> normalized = normalizeList(config.machineWhitelist.get());
        cachedWhitelist = normalized;
        return normalized;
    }

    public Set<String> getMachineBlacklist() {
        Set<String> cached = cachedBlacklist;
        if (cached != null) {
            return cached;
        }
        Set<String> normalized = normalizeList(config.machineBlacklist.get());
        cachedBlacklist = normalized;
        return normalized;
    }

    public Set<String> getExcludedMods() {
        Set<String> cached = cachedExcludedMods;
        if (cached != null) {
            return cached;
        }
        Set<String> normalized = normalizeList(config.excludedMods.get());
        cachedExcludedMods = normalized;
        return normalized;
    }

    public boolean isWhitelisted(String blockEntityId) {
        return matchesNormalized(getMachineWhitelist(), blockEntityId);
    }

    public boolean isBlacklisted(String blockEntityId) {
        return matchesNormalized(getMachineBlacklist(), blockEntityId);
    }

    public boolean isModExcluded(String modId) {
        return matchesNormalized(getExcludedMods(), modId);
    }

    static Set<String> normalizeList(List<? extends String> values) {
        return values.stream()
            .filter(s -> s != null && !s.isBlank())
            .map(s -> s.trim().toLowerCase(Locale.ROOT))
            .collect(Collectors.toUnmodifiableSet());
    }

    static boolean matchesNormalized(Set<String> normalizedValues, String candidate) {
        if (candidate == null || candidate.isBlank() || normalizedValues.isEmpty()) {
            return false;
        }
        return normalizedValues.contains(candidate.trim().toLowerCase(Locale.ROOT));
    }

    private static final class ClientConfig {
        final ModConfigSpec.BooleanValue enableAdaptiveUpdates;
        final ModConfigSpec.BooleanValue enableLod;
        final ModConfigSpec.BooleanValue enableOcclusionCulling;
        final ModConfigSpec.BooleanValue enableAnimationOptimization;
        final ModConfigSpec.EnumValue<OptimizationPreset> preset;
        final ModConfigSpec.BooleanValue debugMode;

        final ModConfigSpec.IntValue lod0MaxDistance;
        final ModConfigSpec.IntValue lod1MaxDistance;
        final ModConfigSpec.IntValue lod2MaxDistance;
        final ModConfigSpec.IntValue lod3MaxDistance;

        final ModConfigSpec.IntValue lod0IntervalTicks;
        final ModConfigSpec.IntValue lod1IntervalTicks;
        final ModConfigSpec.IntValue lod2IntervalTicks;
        final ModConfigSpec.IntValue lod3IntervalTicks;
        final ModConfigSpec.IntValue suspendedIntervalTicks;

        final ModConfigSpec.BooleanValue enableRenderStateCache;
        final ModConfigSpec.IntValue maxCachedRenderStates;
        final ModConfigSpec.IntValue renderStateCacheTtlTicks;
        final ModConfigSpec.IntValue maxTrackedAnimations;

        final ModConfigSpec.ConfigValue<List<? extends String>> machineWhitelist;
        final ModConfigSpec.ConfigValue<List<? extends String>> machineBlacklist;
        final ModConfigSpec.ConfigValue<List<? extends String>> excludedMods;

        ClientConfig(ModConfigSpec.Builder builder) {
            builder.push(PREFIX_GENERAL);
            enableAdaptiveUpdates = builder
                .comment("Enable adaptive visual update throttling based on distance and frame time.")
                .define("enableAdaptiveUpdates", true);
            enableLod = builder
                .comment("Enable distance-based visual Level-of-Detail (LOD0..LOD3, SUSPENDED).")
                .define("enableLod", true);
            enableOcclusionCulling = builder
                .comment("Enable frustum and occlusion culling for off-screen/hidden BlockEntities.")
                .define("enableOcclusionCulling", true);
            enableAnimationOptimization = builder
                .comment("Enable animation and particle throttling for distant or occluded machines.")
                .define("enableAnimationOptimization", true);
            preset = builder
                .comment("Optimization preset balancing FPS vs visual fidelity: PERFORMANCE, BALANCED, QUALITY.")
                .defineEnum("preset", OptimizationPreset.BALANCED);
            debugMode = builder
                .comment("Display the in-game TechOptimizer debug telemetry HUD overlay.")
                .define("debugMode", false);
            builder.pop();

            builder.push(PREFIX_DISTANCES);
            lod0MaxDistance = builder
                .comment("Maximum block distance for LOD0 full detail (default 16, range 4-64).")
                .defineInRange("lod0MaxDistance", 16, 4, 64);
            lod1MaxDistance = builder
                .comment("Maximum block distance for LOD1 medium detail (default 32, range 8-128; clamped >= lod0).")
                .defineInRange("lod1MaxDistance", 32, 8, 128);
            lod2MaxDistance = builder
                .comment("Maximum block distance for LOD2 low detail (default 64, range 16-256; clamped >= lod1).")
                .defineInRange("lod2MaxDistance", 64, 16, 256);
            lod3MaxDistance = builder
                .comment("Maximum block distance for LOD3 minimal detail (default 128, range 32-512; clamped >= lod2; beyond becomes SUSPENDED).")
                .defineInRange("lod3MaxDistance", 128, 32, 512);
            builder.pop();

            builder.push(PREFIX_INTERVALS);
            lod0IntervalTicks = builder
                .comment("Visual update interval in ticks for LOD0 (1 = every tick).")
                .defineInRange("lod0IntervalTicks", 1, 1, 20);
            lod1IntervalTicks = builder
                .comment("Visual update interval in ticks for LOD1.")
                .defineInRange("lod1IntervalTicks", 2, 1, 40);
            lod2IntervalTicks = builder
                .comment("Visual update interval in ticks for LOD2.")
                .defineInRange("lod2IntervalTicks", 5, 1, 80);
            lod3IntervalTicks = builder
                .comment("Visual update interval in ticks for LOD3.")
                .defineInRange("lod3IntervalTicks", 15, 1, 120);
            suspendedIntervalTicks = builder
                .comment("Re-evaluation interval in ticks for SUSPENDED BlockEntities (>128 blocks).")
                .defineInRange("suspendedIntervalTicks", 40, 5, 200);
            builder.pop();

            builder.push(PREFIX_CACHE);
            enableRenderStateCache = builder
                .comment("Cache extracted BlockEntityRenderStates on throttled LOD1-LOD3 frames.")
                .define("enableRenderStateCache", true);
            maxCachedRenderStates = builder
                .comment("Maximum number of cached BlockEntityRenderStates (LRU eviction).")
                .defineInRange("maxCachedRenderStates", 2048, 128, 16384);
            renderStateCacheTtlTicks = builder
                .comment("Maximum age in client ticks before a cached BlockEntityRenderState must refresh.")
                .defineInRange("renderStateCacheTtlTicks", 20, 1, 120);
            maxTrackedAnimations = builder
                .comment("Maximum number of tracked AnimationManager entries (LRU eviction).")
                .defineInRange("maxTrackedAnimations", 2048, 128, 16384);
            builder.pop();

            builder.push(PREFIX_FILTERS);
            machineWhitelist = builder
                .comment("BlockEntity registry IDs that always render at LOD0 (e.g., \"minecraft:beacon\").")
                .defineListAllowEmpty("machineWhitelist", List.of(), () -> "", o -> o instanceof String);
            machineBlacklist = builder
                .comment("BlockEntity registry IDs that are aggressively culled/suspended when not nearby.")
                .defineListAllowEmpty("machineBlacklist", List.of(), () -> "", o -> o instanceof String);
            excludedMods = builder
                .comment("Mod IDs completely excluded from TechOptimizer visual throttling.")
                .defineListAllowEmpty("excludedMods", List.of(), () -> "", o -> o instanceof String);
            builder.pop();
        }
    }
}
