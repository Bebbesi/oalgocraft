package com.latexcraft;

import net.neoforged.fml.event.config.ModConfigEvent;
import net.neoforged.neoforge.common.ModConfigSpec;
import org.apache.commons.lang3.tuple.Pair;

/**
 * NeoForge configuration specs for LatexCraft ({@link Common} and {@link Client}).
 *
 * <p>Safe accessor methods fall back to canonical defaults whenever the config spec has not been
 * loaded (for example during standalone JUnit 5 tests).
 */
public final class ModConfig {
    public static final int DEFAULT_TAP_DRIP_INTERVAL_TICKS = 100;
    public static final int DEFAULT_TAP_DRIP_AMOUNT_MB = 50;
    public static final int DEFAULT_VAT_CAPACITY_MB = 4000;
    public static final int DEFAULT_VULCANIZER_BASE_TICKS = 200;
    public static final int DEFAULT_VULCANIZER_FE_PER_TICK = 20;
    public static final int DEFAULT_GAS_MASK_FILTER_TICKS = 6000;
    public static final double DEFAULT_LEASH_LENGTH = 6.0;
    public static final double DEFAULT_REINFORCED_LEASH_LENGTH = 8.0;
    public static final double DEFAULT_LEASH_SNAP_DISTANCE = 24.0;
    public static final int DEFAULT_GOO_TEMPORARY_DECAY_TICKS = 400;
    public static final int DEFAULT_FBX_BONE_CACHE_TIMEOUT_MS = 500;

    public static final Common COMMON;
    public static final ModConfigSpec COMMON_SPEC;

    public static final Client CLIENT;
    public static final ModConfigSpec CLIENT_SPEC;

    // Zero-GC volatile primitive mirrors refreshed on ModConfigEvent (falls back cleanly to defaults).
    private static volatile int cachedTapDripIntervalTicks = DEFAULT_TAP_DRIP_INTERVAL_TICKS;
    private static volatile int cachedTapDripAmountMb = DEFAULT_TAP_DRIP_AMOUNT_MB;
    private static volatile int cachedVatCapacityMb = DEFAULT_VAT_CAPACITY_MB;
    private static volatile int cachedVulcanizerBaseTicks = DEFAULT_VULCANIZER_BASE_TICKS;
    private static volatile int cachedVulcanizerFePerTick = DEFAULT_VULCANIZER_FE_PER_TICK;
    private static volatile int cachedGasMaskFilterTicks = DEFAULT_GAS_MASK_FILTER_TICKS;
    private static volatile double cachedLeashDefaultLength = DEFAULT_LEASH_LENGTH;
    private static volatile double cachedLeashReinforcedLength = DEFAULT_REINFORCED_LEASH_LENGTH;
    private static volatile double cachedLeashSnapDistance = DEFAULT_LEASH_SNAP_DISTANCE;
    private static volatile int cachedGooTemporaryDecayTicks = DEFAULT_GOO_TEMPORARY_DECAY_TICKS;
    private static volatile boolean cachedEnableIfCompat = true;
    private static volatile boolean cachedEnableCuriosCompat = true;

    private static volatile boolean cachedEnableFbxWearables = true;
    private static volatile boolean cachedEnableGasMaskHudOverlay = true;
    private static volatile boolean cachedEnableLatexAmbientSounds = true;
    private static volatile int cachedFbxBoneCacheTimeoutMs = DEFAULT_FBX_BONE_CACHE_TIMEOUT_MS;

    static {
        Pair<Common, ModConfigSpec> commonPair = new ModConfigSpec.Builder().configure(Common::new);
        COMMON = commonPair.getLeft();
        COMMON_SPEC = commonPair.getRight();

        Pair<Client, ModConfigSpec> clientPair = new ModConfigSpec.Builder().configure(Client::new);
        CLIENT = clientPair.getLeft();
        CLIENT_SPEC = clientPair.getRight();
    }

    private ModConfig() {}

    /** Refreshes volatile primitive mirrors when either common or client config loads/reloads. */
    public static void onConfigEvent(ModConfigEvent event) {
        if (event == null || event.getConfig() == null) {
            return;
        }
        var spec = event.getConfig().getSpec();
        if (spec == COMMON_SPEC) {
            reloadCommonFromSpec();
        } else if (spec == CLIENT_SPEC) {
            reloadClientFromSpec();
        }
    }

    public static void reloadCommonFromSpec() {
        if (!COMMON_SPEC.isLoaded()) {
            return;
        }
        cachedTapDripIntervalTicks = COMMON.tapDripIntervalTicks.get();
        cachedTapDripAmountMb = COMMON.tapDripAmountMb.get();
        cachedVatCapacityMb = COMMON.vatCapacityMb.get();
        cachedVulcanizerBaseTicks = COMMON.vulcanizerBaseTicks.get();
        cachedVulcanizerFePerTick = COMMON.vulcanizerFePerTick.get();
        cachedGasMaskFilterTicks = COMMON.gasMaskFilterDurationTicks.get();
        cachedLeashDefaultLength = COMMON.leashDefaultLength.get();
        cachedLeashReinforcedLength = COMMON.leashReinforcedLength.get();
        cachedLeashSnapDistance = COMMON.leashSnapDistance.get();
        cachedGooTemporaryDecayTicks = COMMON.gooTemporaryDecayTicks.get();
        cachedEnableIfCompat = COMMON.enableIfCompat.get();
        cachedEnableCuriosCompat = COMMON.enableCuriosCompat.get();
    }

    public static void reloadClientFromSpec() {
        if (!CLIENT_SPEC.isLoaded()) {
            return;
        }
        cachedEnableFbxWearables = CLIENT.enableFbxWearables.get();
        cachedEnableGasMaskHudOverlay = CLIENT.enableGasMaskHudOverlay.get();
        cachedEnableLatexAmbientSounds = CLIENT.enableLatexAmbientSounds.get();
        cachedFbxBoneCacheTimeoutMs = CLIENT.fbxBoneCacheTimeoutMs.get();
    }

    public static int tapDripIntervalTicks() {
        return cachedTapDripIntervalTicks;
    }

    public static int tapDripAmountMb() {
        return cachedTapDripAmountMb;
    }

    public static int vatCapacityMb() {
        return cachedVatCapacityMb;
    }

    public static int vulcanizerBaseTicks() {
        return cachedVulcanizerBaseTicks;
    }

    public static int vulcanizerFePerTick() {
        return cachedVulcanizerFePerTick;
    }

    public static int gasMaskFilterDurationTicks() {
        return cachedGasMaskFilterTicks;
    }

    public static double leashDefaultLength() {
        return cachedLeashDefaultLength;
    }

    public static double leashReinforcedLength() {
        return cachedLeashReinforcedLength;
    }

    public static double leashSnapDistance() {
        return cachedLeashSnapDistance;
    }

    public static int gooTemporaryDecayTicks() {
        return cachedGooTemporaryDecayTicks;
    }

    public static boolean enableIfCompat() {
        return cachedEnableIfCompat;
    }

    public static boolean enableCuriosCompat() {
        return cachedEnableCuriosCompat;
    }

    public static boolean enableFbxWearables() {
        return cachedEnableFbxWearables;
    }

    public static boolean enableGasMaskHudOverlay() {
        return cachedEnableGasMaskHudOverlay;
    }

    public static boolean enableLatexAmbientSounds() {
        return cachedEnableLatexAmbientSounds;
    }

    public static int fbxBoneCacheTimeoutMs() {
        return cachedFbxBoneCacheTimeoutMs;
    }

    public static final class Common {
        public final ModConfigSpec.IntValue tapDripIntervalTicks;
        public final ModConfigSpec.IntValue tapDripAmountMb;
        public final ModConfigSpec.IntValue vatCapacityMb;
        public final ModConfigSpec.IntValue vulcanizerBaseTicks;
        public final ModConfigSpec.IntValue vulcanizerFePerTick;
        public final ModConfigSpec.IntValue gasMaskFilterDurationTicks;
        public final ModConfigSpec.DoubleValue leashDefaultLength;
        public final ModConfigSpec.DoubleValue leashReinforcedLength;
        public final ModConfigSpec.DoubleValue leashSnapDistance;
        public final ModConfigSpec.IntValue gooTemporaryDecayTicks;
        public final ModConfigSpec.BooleanValue enableIfCompat;
        public final ModConfigSpec.BooleanValue enableCuriosCompat;

        private Common(ModConfigSpec.Builder builder) {
            builder.push("fluids");
            tapDripIntervalTicks = builder
                    .comment("Ticks between liquid latex drips from a Latex Tap mounted on a log.")
                    .defineInRange("tapDripIntervalTicks", DEFAULT_TAP_DRIP_INTERVAL_TICKS, 10, 2400);
            tapDripAmountMb = builder
                    .comment("Millibuckets of liquid latex produced per tap drip.")
                    .defineInRange("tapDripAmountMb", DEFAULT_TAP_DRIP_AMOUNT_MB, 1, 1000);
            vatCapacityMb = builder
                    .comment("Maximum liquid latex capacity of a Latex Vat in millibuckets.")
                    .defineInRange("vatCapacityMb", DEFAULT_VAT_CAPACITY_MB, 1000, 64000);
            builder.pop();

            builder.push("vulcanizer");
            vulcanizerBaseTicks = builder
                    .comment("Base curing duration in ticks for a standard Vulcanizer recipe.")
                    .defineInRange("vulcanizerBaseTicks", DEFAULT_VULCANIZER_BASE_TICKS, 20, 2400);
            vulcanizerFePerTick = builder
                    .comment("Optional FE consumed per tick when powering the Vulcanizer with energy.")
                    .defineInRange("vulcanizerFePerTick", DEFAULT_VULCANIZER_FE_PER_TICK, 0, 1000);
            builder.pop();

            builder.push("wearables");
            gasMaskFilterDurationTicks = builder
                    .comment("Total active protection ticks provided by a full gas mask filter charge.")
                    .defineInRange("gasMaskFilterDurationTicks", DEFAULT_GAS_MASK_FILTER_TICKS, 200, 72000);
            builder.pop();

            builder.push("leash");
            leashDefaultLength = builder
                    .comment("Elastic slack length in blocks for a standard Latex Collar.")
                    .defineInRange("leashDefaultLength", DEFAULT_LEASH_LENGTH, 2.0, 16.0);
            leashReinforcedLength = builder
                    .comment("Elastic slack length in blocks for a Reinforced Collar.")
                    .defineInRange("leashReinforcedLength", DEFAULT_REINFORCED_LEASH_LENGTH, 2.0, 20.0);
            leashSnapDistance = builder
                    .comment("Hard safety snap distance in blocks at which an active leash detaches.")
                    .defineInRange("leashSnapDistance", DEFAULT_LEASH_SNAP_DISTANCE, 8.0, 64.0);
            builder.pop();

            builder.push("traps");
            gooTemporaryDecayTicks = builder
                    .comment("Lifetime in ticks of temporary goo puddles spawned by the Goo Sprayer or Goo Mine.")
                    .defineInRange("gooTemporaryDecayTicks", DEFAULT_GOO_TEMPORARY_DECAY_TICKS, 40, 6000);
            builder.pop();

            builder.push("compat");
            enableIfCompat = builder
                    .comment("Enable optional Industrial Foregoing latex fluid and recipe interoperability.")
                    .define("enableIfCompat", true);
            enableCuriosCompat = builder
                    .comment("Enable optional Curios equipment slot interoperability.")
                    .define("enableCuriosCompat", true);
            builder.pop();
        }
    }

    public static final class Client {
        public final ModConfigSpec.BooleanValue enableFbxWearables;
        public final ModConfigSpec.BooleanValue enableGasMaskHudOverlay;
        public final ModConfigSpec.BooleanValue enableLatexAmbientSounds;
        public final ModConfigSpec.IntValue fbxBoneCacheTimeoutMs;

        private Client(ModConfigSpec.Builder builder) {
            builder.push("rendering");
            enableFbxWearables = builder
                    .comment("Render 3D FBX latex wearables on players using fbxskins avatars.")
                    .define("enableFbxWearables", true);
            enableGasMaskHudOverlay = builder
                    .comment("Show subtle translucent visor rim overlay in first person while wearing a gas mask.")
                    .define("enableGasMaskHudOverlay", true);
            enableLatexAmbientSounds = builder
                    .comment("Play subtle ambient heel click, squeak, and breathing cues for latex gear.")
                    .define("enableLatexAmbientSounds", true);
            fbxBoneCacheTimeoutMs = builder
                    .comment("Expiry timeout in milliseconds for cached world-space FBX collar/hand bone anchors.")
                    .defineInRange("fbxBoneCacheTimeoutMs", DEFAULT_FBX_BONE_CACHE_TIMEOUT_MS, 100, 5000);
            builder.pop();
        }
    }
}
