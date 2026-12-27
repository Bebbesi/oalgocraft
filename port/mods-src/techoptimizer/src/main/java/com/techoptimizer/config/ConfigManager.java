package com.techoptimizer.config;

import com.techoptimizer.api.LodLevel;
import com.techoptimizer.api.OptimizationPreset;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.stream.Collectors;
import net.neoforged.neoforge.common.ModConfigSpec;
import org.apache.commons.lang3.tuple.Pair;

/**
 * Client-side configuration specification and runtime query helpers for TechOptimizer.
 * Registered under {@link net.neoforged.fml.config.ModConfig.Type#CLIENT}.
 */
public final class ConfigManager {
    private static final String PREFIX_GENERAL = "general";
    private static final String PREFIX_DISTANCES = "lod_distances";
    private static final String PREFIX_INTERVALS = "update_intervals";
    private static final String PREFIX_FILTERS = "filters";

    private final ModConfigSpec spec;
    private final ClientConfig config;

    public ConfigManager() {
        Pair<ClientConfig, ModConfigSpec> pair = new ModConfigSpec.Builder().configure(ClientConfig::new);
        this.config = pair.getLeft();
        this.spec = pair.getRight();
    }

    public ModConfigSpec getSpec() {
        return spec;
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

    public double getEffectiveDistance(LodLevel level) {
        double scale = getPreset().getDistanceScale();
        return switch (level) {
            case LOD0 -> config.lod0MaxDistance.get() * scale;
            case LOD1 -> config.lod1MaxDistance.get() * scale;
            case LOD2 -> config.lod2MaxDistance.get() * scale;
            case LOD3 -> config.lod3MaxDistance.get() * scale;
            case SUSPENDED -> Double.MAX_VALUE;
        };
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

    public LodLevel resolveLodForDistanceSq(double distanceSq) {
        if (!isLodEnabled()) {
            return LodLevel.LOD0;
        }
        double d0 = getEffectiveDistance(LodLevel.LOD0);
        if (distanceSq <= d0 * d0) {
            return LodLevel.LOD0;
        }
        double d1 = getEffectiveDistance(LodLevel.LOD1);
        if (distanceSq <= d1 * d1) {
            return LodLevel.LOD1;
        }
        double d2 = getEffectiveDistance(LodLevel.LOD2);
        if (distanceSq <= d2 * d2) {
            return LodLevel.LOD2;
        }
        double d3 = getEffectiveDistance(LodLevel.LOD3);
        if (distanceSq <= d3 * d3) {
            return LodLevel.LOD3;
        }
        return LodLevel.SUSPENDED;
    }

    public Set<String> getMachineWhitelist() {
        return normalizeList(config.machineWhitelist.get());
    }

    public Set<String> getMachineBlacklist() {
        return normalizeList(config.machineBlacklist.get());
    }

    public Set<String> getExcludedMods() {
        return normalizeList(config.excludedMods.get());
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
        if (candidate == null || candidate.isBlank()) {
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
                .comment("Enable debug HUD telemetry and verbose optimization logging.")
                .define("debugMode", false);
            builder.pop();

            builder.push(PREFIX_DISTANCES);
            lod0MaxDistance = builder
                .comment("Maximum block distance for LOD0 full detail (default 16, range 0-16).")
                .defineInRange("lod0MaxDistance", 16, 4, 64);
            lod1MaxDistance = builder
                .comment("Maximum block distance for LOD1 medium detail (default 32, range 16-32).")
                .defineInRange("lod1MaxDistance", 32, 8, 128);
            lod2MaxDistance = builder
                .comment("Maximum block distance for LOD2 low detail (default 64, range 32-64).")
                .defineInRange("lod2MaxDistance", 64, 16, 256);
            lod3MaxDistance = builder
                .comment("Maximum block distance for LOD3 minimal detail (default 128, >128 becomes SUSPENDED).")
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
