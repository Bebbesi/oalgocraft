package com.latexcraft;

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

    static {
        Pair<Common, ModConfigSpec> commonPair = new ModConfigSpec.Builder().configure(Common::new);
        COMMON = commonPair.getLeft();
        COMMON_SPEC = commonPair.getRight();

        Pair<Client, ModConfigSpec> clientPair = new ModConfigSpec.Builder().configure(Client::new);
        CLIENT = clientPair.getLeft();
        CLIENT_SPEC = clientPair.getRight();
    }

    private ModConfig() {}

    public static int tapDripIntervalTicks() {
        return COMMON_SPEC.isLoaded() ? COMMON.tapDripIntervalTicks.get() : DEFAULT_TAP_DRIP_INTERVAL_TICKS;
    }

    public static int tapDripAmountMb() {
        return COMMON_SPEC.isLoaded() ? COMMON.tapDripAmountMb.get() : DEFAULT_TAP_DRIP_AMOUNT_MB;
    }

    public static int vatCapacityMb() {
        return COMMON_SPEC.isLoaded() ? COMMON.vatCapacityMb.get() : DEFAULT_VAT_CAPACITY_MB;
    }

    public static int vulcanizerBaseTicks() {
        return COMMON_SPEC.isLoaded() ? COMMON.vulcanizerBaseTicks.get() : DEFAULT_VULCANIZER_BASE_TICKS;
    }

    public static int vulcanizerFePerTick() {
        return COMMON_SPEC.isLoaded() ? COMMON.vulcanizerFePerTick.get() : DEFAULT_VULCANIZER_FE_PER_TICK;
    }

    public static int gasMaskFilterDurationTicks() {
        return COMMON_SPEC.isLoaded() ? COMMON.gasMaskFilterDurationTicks.get() : DEFAULT_GAS_MASK_FILTER_TICKS;
    }

    public static double leashDefaultLength() {
        return COMMON_SPEC.isLoaded() ? COMMON.leashDefaultLength.get() : DEFAULT_LEASH_LENGTH;
    }

    public static double leashReinforcedLength() {
        return COMMON_SPEC.isLoaded() ? COMMON.leashReinforcedLength.get() : DEFAULT_REINFORCED_LEASH_LENGTH;
    }

    public static double leashSnapDistance() {
        return COMMON_SPEC.isLoaded() ? COMMON.leashSnapDistance.get() : DEFAULT_LEASH_SNAP_DISTANCE;
    }

    public static int gooTemporaryDecayTicks() {
        return COMMON_SPEC.isLoaded() ? COMMON.gooTemporaryDecayTicks.get() : DEFAULT_GOO_TEMPORARY_DECAY_TICKS;
    }

    public static boolean enableIfCompat() {
        return !COMMON_SPEC.isLoaded() || COMMON.enableIfCompat.get();
    }

    public static boolean enableCuriosCompat() {
        return !COMMON_SPEC.isLoaded() || COMMON.enableCuriosCompat.get();
    }

    public static boolean enableFbxWearables() {
        return !CLIENT_SPEC.isLoaded() || CLIENT.enableFbxWearables.get();
    }

    public static boolean enableGasMaskHudOverlay() {
        return !CLIENT_SPEC.isLoaded() || CLIENT.enableGasMaskHudOverlay.get();
    }

    public static boolean enableLatexAmbientSounds() {
        return !CLIENT_SPEC.isLoaded() || CLIENT.enableLatexAmbientSounds.get();
    }

    public static int fbxBoneCacheTimeoutMs() {
        return CLIENT_SPEC.isLoaded() ? CLIENT.fbxBoneCacheTimeoutMs.get() : DEFAULT_FBX_BONE_CACHE_TIMEOUT_MS;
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
