package com.latexcraft.config;

import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;
import net.neoforged.fml.ModContainer;
import net.neoforged.fml.config.ModConfig;
import net.neoforged.fml.event.config.ModConfigEvent;
import net.neoforged.neoforge.common.ModConfigSpec;
import org.apache.commons.lang3.tuple.Pair;
import org.jetbrains.annotations.Nullable;

/**
 * Dedicated client-side FBX wearable tuning &amp; shader polish configuration stored in its own
 * file ({@value #CONFIG_FILE_NAME}) so it never collides with
 * {@link com.latexcraft.ModConfig#CLIENT_SPEC}.
 *
 * <p><strong>Dedicated-server safety:</strong> this class contains ZERO references to
 * {@code net.minecraft.client.*} or {@code dev.fbxskins.*} classes and can be registered safely
 * from common mod init as well as tested directly under standalone JUnit 5 without Minecraft
 * bootstrap.
 *
 * <p><strong>Render-thread performance:</strong> all frequently read toggles, offsets, scales, and
 * specular multipliers are mirrored into volatile primitive fields/arrays so per-frame render
 * checks allocate zero objects and avoid {@code ModConfigSpec} map lookups on the hot path.
 */
public final class LatexClientConfig {
    /** Distinct TOML filename avoiding any conflict with {@code latexcraft-client.toml}. */
    public static final String CONFIG_FILE_NAME = "latexcraft-fbx-client.toml";

    public static final boolean DEFAULT_ENABLE_FBX_WEARABLES = true;
    public static final boolean DEFAULT_SHOW_PIECE = true;
    public static final double DEFAULT_OFFSET = 0.0;
    public static final double MIN_OFFSET = -0.5;
    public static final double MAX_OFFSET = 0.5;
    public static final double DEFAULT_SCALE = 1.0;
    public static final double MIN_SCALE = 0.75;
    public static final double MAX_SCALE = 1.25;
    public static final double DEFAULT_GLOSS_SPECULAR_BOOST = 1.0;
    public static final double MIN_GLOSS_SPECULAR_BOOST = 0.0;
    public static final double MAX_GLOSS_SPECULAR_BOOST = 2.0;
    public static final boolean DEFAULT_FIRST_PERSON_HIDE_HEAD_WEARABLES = true;
    public static final boolean DEFAULT_IRIS_SAFE_SHADOW_PASS = true;
    public static final boolean DEFAULT_AUTO_HIDE_AVATAR_FLUFF = true;
    public static final String PROFILE_AUTO = "auto";
    public static final String PROFILE_DEFAULT = "default";
    public static final String PROFILE_HUMANOID_SLIM = "humanoid_slim";
    public static final String DEFAULT_AVATAR_PROFILE_OVERRIDE = PROFILE_AUTO;

    /**
     * Canonical FBX wearable piece keys (pure Java, zero client-class dependency).
     */
    public enum PieceKey {
        GAS_MASK("gas_mask", "Gas Mask"),
        TACTICAL_GAS_MASK("tactical_gas_mask", "Tactical Gas Mask"),
        CATSUIT("catsuit", "Latex Catsuit"),
        HARNESS("harness", "Latex Harness"),
        GLOVES("gloves", "Latex Gloves"),
        BOOTS("boots", "Latex Boots"),
        HEELS("heels", "Latex Heels"),
        COLLAR("collar", "Latex Collar"),
        REINFORCED_COLLAR("reinforced_collar", "Reinforced Collar"),
        RUBBER_STEEL_HELMET("rubber_steel_helmet", "Rubber-Steel Helmet"),
        RUBBER_STEEL_CHESTPLATE("rubber_steel_chestplate", "Rubber-Steel Chestplate"),
        RUBBER_STEEL_LEGGINGS("rubber_steel_leggings", "Rubber-Steel Leggings"),
        RUBBER_STEEL_BOOTS("rubber_steel_boots", "Rubber-Steel Boots");

        private static final PieceKey[] VALUES = values();

        private final String key;
        private final String displayName;

        PieceKey(String key, String displayName) {
            this.key = key;
            this.displayName = displayName;
        }

        public String key() {
            return key;
        }

        public String displayName() {
            return displayName;
        }

        public boolean isFootwear() {
            return this == BOOTS || this == HEELS;
        }

        public boolean isHeadWearable() {
            return this == GAS_MASK || this == TACTICAL_GAS_MASK || this == RUBBER_STEEL_HELMET;
        }

        public boolean isRubberSteel() {
            return this == RUBBER_STEEL_HELMET
                    || this == RUBBER_STEEL_CHESTPLATE
                    || this == RUBBER_STEEL_LEGGINGS
                    || this == RUBBER_STEEL_BOOTS;
        }

        /**
         * Parses a user-facing piece token across all 13 FBX wearable slots (e.g.
         * {@code "gas_mask"}, {@code "tactical_gas_mask"}, {@code "latex_catsuit"},
         * {@code "reinforced_collar"}, {@code "rubber_steel_chestplate"}).
         */
        public static @Nullable PieceKey parse(@Nullable String raw) {
            if (raw == null || raw.isBlank()) {
                return null;
            }
            String norm = raw.trim().toLowerCase(Locale.ROOT);
            if (norm.startsWith("latexcraft:")) {
                norm = norm.substring("latexcraft:".length());
            }
            return switch (norm) {
                case "gas_mask", "gasmask", "mask" -> GAS_MASK;
                case "tactical_gas_mask", "tactical_mask", "tact_mask", "tacticalgasmask" -> TACTICAL_GAS_MASK;
                case "catsuit", "latex_catsuit", "latex_catsuit_chest", "latex_catsuit_leggings" -> CATSUIT;
                case "harness", "latex_harness" -> HARNESS;
                case "gloves", "latex_gloves", "glove" -> GLOVES;
                case "boots", "latex_boots", "boot" -> BOOTS;
                case "heels", "latex_heels", "heel" -> HEELS;
                case "collar", "latex_collar" -> COLLAR;
                case "reinforced_collar", "reinf_collar", "reinforcedcollar" -> REINFORCED_COLLAR;
                case "rubber_steel_helmet", "rs_helmet", "rs_helm", "rubbersteelhelmet" -> RUBBER_STEEL_HELMET;
                case "rubber_steel_chestplate", "rs_chestplate", "rs_chest", "rubbersteelchestplate" -> RUBBER_STEEL_CHESTPLATE;
                case "rubber_steel_leggings", "rs_leggings", "rs_legs", "rubbersteelleggings" -> RUBBER_STEEL_LEGGINGS;
                case "rubber_steel_boots", "rs_boots", "rubbersteelboots" -> RUBBER_STEEL_BOOTS;
                default -> null;
            };
        }

        public static PieceKey[] all() {
            return VALUES;
        }
    }

    private static final int PIECE_COUNT = PieceKey.all().length;

    public static final Values VALUES;
    public static final ModConfigSpec SPEC;

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    // Render-thread zero-allocation primitive cache (always valid even when SPEC is unloaded)
    private static volatile boolean cachedEnableFbxWearables = DEFAULT_ENABLE_FBX_WEARABLES;
    private static volatile boolean cachedShowBootsHeels = DEFAULT_SHOW_PIECE;
    private static volatile float cachedGlossSpecularBoost = (float) DEFAULT_GLOSS_SPECULAR_BOOST;
    private static volatile boolean cachedFirstPersonHideHead = DEFAULT_FIRST_PERSON_HIDE_HEAD_WEARABLES;
    private static volatile boolean cachedIrisSafeShadowPass = DEFAULT_IRIS_SAFE_SHADOW_PASS;
    private static volatile boolean cachedAutoHideAvatarFluff = DEFAULT_AUTO_HIDE_AVATAR_FLUFF;
    private static volatile String cachedAvatarProfileOverride = DEFAULT_AVATAR_PROFILE_OVERRIDE;

    private static final boolean[] CACHED_PIECE_VISIBLE = new boolean[PIECE_COUNT];
    private static final float[] CACHED_OFFSET_X = new float[PIECE_COUNT];
    private static final float[] CACHED_OFFSET_Y = new float[PIECE_COUNT];
    private static final float[] CACHED_OFFSET_Z = new float[PIECE_COUNT];
    private static final float[] CACHED_SCALE = new float[PIECE_COUNT];

    static {
        Pair<Values, ModConfigSpec> pair = new ModConfigSpec.Builder().configure(Values::new);
        VALUES = pair.getLeft();
        SPEC = pair.getRight();
        initDefaultCache();
    }

    private LatexClientConfig() {}

    /**
     * Registers {@link #SPEC} under {@value #CONFIG_FILE_NAME}. Idempotent and safe on both client
     * and dedicated server.
     */
    public static void register(@Nullable ModContainer modContainer) {
        if (modContainer == null) {
            return;
        }
        if (REGISTERED.compareAndSet(false, true)) {
            modContainer.registerConfig(ModConfig.Type.CLIENT, SPEC, CONFIG_FILE_NAME);
        }
    }

    /** Mod-bus listener keeping the zero-GC primitive cache synchronized with disk reloads. */
    public static void onConfigEvent(ModConfigEvent event) {
        if (event != null && event.getConfig() != null && event.getConfig().getSpec() == SPEC) {
            reloadFromSpec();
        }
    }

    /** Refreshes the cached primitive snapshot from {@link #SPEC} when loaded. */
    public static synchronized void reloadFromSpec() {
        if (!SPEC.isLoaded()) {
            return;
        }
        cachedEnableFbxWearables = VALUES.enableFbxWearables.get();
        cachedShowBootsHeels = VALUES.showBootsHeels.get();
        cachedGlossSpecularBoost = clampGlossSpecularBoost(VALUES.glossSpecularBoost.get());
        cachedFirstPersonHideHead = VALUES.firstPersonHideHeadWearables.get();
        cachedIrisSafeShadowPass = VALUES.irisSafeShadowPass.get();
        cachedAutoHideAvatarFluff = VALUES.autoHideAvatarFluff.get();
        cachedAvatarProfileOverride = normalizeAvatarProfileOverride(VALUES.avatarProfileOverride.get());

        CACHED_PIECE_VISIBLE[PieceKey.GAS_MASK.ordinal()] = VALUES.showGasMask.get();
        CACHED_PIECE_VISIBLE[PieceKey.TACTICAL_GAS_MASK.ordinal()] = VALUES.showTacticalGasMask.get();
        CACHED_PIECE_VISIBLE[PieceKey.CATSUIT.ordinal()] = VALUES.showCatsuit.get();
        CACHED_PIECE_VISIBLE[PieceKey.HARNESS.ordinal()] = VALUES.showHarness.get();
        CACHED_PIECE_VISIBLE[PieceKey.GLOVES.ordinal()] = VALUES.showGloves.get();
        CACHED_PIECE_VISIBLE[PieceKey.BOOTS.ordinal()] = VALUES.showBoots.get();
        CACHED_PIECE_VISIBLE[PieceKey.HEELS.ordinal()] = VALUES.showHeels.get();
        CACHED_PIECE_VISIBLE[PieceKey.COLLAR.ordinal()] = VALUES.showCollar.get();
        CACHED_PIECE_VISIBLE[PieceKey.REINFORCED_COLLAR.ordinal()] = VALUES.showReinforcedCollar.get();
        CACHED_PIECE_VISIBLE[PieceKey.RUBBER_STEEL_HELMET.ordinal()] = VALUES.showRubberSteelHelmet.get();
        CACHED_PIECE_VISIBLE[PieceKey.RUBBER_STEEL_CHESTPLATE.ordinal()] = VALUES.showRubberSteelChestplate.get();
        CACHED_PIECE_VISIBLE[PieceKey.RUBBER_STEEL_LEGGINGS.ordinal()] = VALUES.showRubberSteelLeggings.get();
        CACHED_PIECE_VISIBLE[PieceKey.RUBBER_STEEL_BOOTS.ordinal()] = VALUES.showRubberSteelBoots.get();

        for (PieceKey piece : PieceKey.all()) {
            int idx = piece.ordinal();
            PieceTuning tuning = VALUES.pieceTuning[idx];
            CACHED_OFFSET_X[idx] = clampOffset(tuning.offsetX.get());
            CACHED_OFFSET_Y[idx] = clampOffset(tuning.offsetY.get());
            CACHED_OFFSET_Z[idx] = clampOffset(tuning.offsetZ.get());
            CACHED_SCALE[idx] = clampScale(tuning.scale.get());
        }
    }

    // -------------------------------------------------------------------------
    // Safe fallback getters (zero allocation on hot path, safe in JUnit 5)
    // -------------------------------------------------------------------------

    public static boolean enableFbxWearables() {
        return cachedEnableFbxWearables;
    }

    public static boolean showGasMask() {
        return CACHED_PIECE_VISIBLE[PieceKey.GAS_MASK.ordinal()];
    }

    public static boolean showTacticalGasMask() {
        return CACHED_PIECE_VISIBLE[PieceKey.TACTICAL_GAS_MASK.ordinal()];
    }

    public static boolean showCatsuit() {
        return CACHED_PIECE_VISIBLE[PieceKey.CATSUIT.ordinal()];
    }

    public static boolean showHarness() {
        return CACHED_PIECE_VISIBLE[PieceKey.HARNESS.ordinal()];
    }

    public static boolean showGloves() {
        return CACHED_PIECE_VISIBLE[PieceKey.GLOVES.ordinal()];
    }

    public static boolean showBootsHeels() {
        return cachedShowBootsHeels;
    }

    public static boolean showBoots() {
        return cachedShowBootsHeels && CACHED_PIECE_VISIBLE[PieceKey.BOOTS.ordinal()];
    }

    public static boolean showHeels() {
        return cachedShowBootsHeels && CACHED_PIECE_VISIBLE[PieceKey.HEELS.ordinal()];
    }

    public static boolean showCollar() {
        return CACHED_PIECE_VISIBLE[PieceKey.COLLAR.ordinal()];
    }

    public static boolean showReinforcedCollar() {
        return CACHED_PIECE_VISIBLE[PieceKey.REINFORCED_COLLAR.ordinal()];
    }

    public static boolean showRubberSteelHelmet() {
        return CACHED_PIECE_VISIBLE[PieceKey.RUBBER_STEEL_HELMET.ordinal()];
    }

    public static boolean showRubberSteelChestplate() {
        return CACHED_PIECE_VISIBLE[PieceKey.RUBBER_STEEL_CHESTPLATE.ordinal()];
    }

    public static boolean showRubberSteelLeggings() {
        return CACHED_PIECE_VISIBLE[PieceKey.RUBBER_STEEL_LEGGINGS.ordinal()];
    }

    public static boolean showRubberSteelBoots() {
        return CACHED_PIECE_VISIBLE[PieceKey.RUBBER_STEEL_BOOTS.ordinal()];
    }

    /** Returns effective visibility for a single wearable piece (incorporating {@code showBootsHeels}). */
    public static boolean isPieceVisible(@Nullable PieceKey piece) {
        if (piece == null) {
            return true;
        }
        if (piece.isFootwear() && !cachedShowBootsHeels) {
            return false;
        }
        return CACHED_PIECE_VISIBLE[piece.ordinal()];
    }

    public static float pieceOffsetX(@Nullable PieceKey piece) {
        return piece != null ? CACHED_OFFSET_X[piece.ordinal()] : 0.0f;
    }

    public static float pieceOffsetY(@Nullable PieceKey piece) {
        return piece != null ? CACHED_OFFSET_Y[piece.ordinal()] : 0.0f;
    }

    public static float pieceOffsetZ(@Nullable PieceKey piece) {
        return piece != null ? CACHED_OFFSET_Z[piece.ordinal()] : 0.0f;
    }

    public static float pieceScale(@Nullable PieceKey piece) {
        return piece != null ? CACHED_SCALE[piece.ordinal()] : (float) DEFAULT_SCALE;
    }

    public static float glossSpecularBoost() {
        return cachedGlossSpecularBoost;
    }

    public static boolean firstPersonHideHeadWearables() {
        return cachedFirstPersonHideHead;
    }

    public static boolean irisSafeShadowPass() {
        return cachedIrisSafeShadowPass;
    }

    public static boolean autoHideAvatarFluff() {
        return cachedAutoHideAvatarFluff;
    }

    /**
     * Returns the configured wearable avatar profile override: {@code "auto"}, {@code "default"},
     * or {@code "humanoid_slim"}.
     */
    public static String avatarProfileOverride() {
        return cachedAvatarProfileOverride;
    }

    // -------------------------------------------------------------------------
    // Live-tuning mutators (safe in-game and in headless JUnit 5)
    // -------------------------------------------------------------------------

    public static synchronized void setEnableFbxWearables(boolean enabled) {
        cachedEnableFbxWearables = enabled;
        if (SPEC.isLoaded()) {
            VALUES.enableFbxWearables.set(enabled);
            saveQuietly();
        }
    }

    public static synchronized void setFirstPersonHideHeadWearables(boolean hide) {
        cachedFirstPersonHideHead = hide;
        if (SPEC.isLoaded()) {
            VALUES.firstPersonHideHeadWearables.set(hide);
            saveQuietly();
        }
    }

    public static synchronized void setIrisSafeShadowPass(boolean safe) {
        cachedIrisSafeShadowPass = safe;
        if (SPEC.isLoaded()) {
            VALUES.irisSafeShadowPass.set(safe);
            saveQuietly();
        }
    }

    public static synchronized void setAutoHideAvatarFluff(boolean hide) {
        cachedAutoHideAvatarFluff = hide;
        if (SPEC.isLoaded()) {
            VALUES.autoHideAvatarFluff.set(hide);
            saveQuietly();
        }
    }

    public static synchronized String setAvatarProfileOverride(@Nullable String mode) {
        String normalized = normalizeAvatarProfileOverride(mode);
        cachedAvatarProfileOverride = normalized;
        if (SPEC.isLoaded()) {
            VALUES.avatarProfileOverride.set(normalized);
            saveQuietly();
        }
        return normalized;
    }

    public static synchronized float setGlossSpecularBoost(double boost) {
        float clamped = clampGlossSpecularBoost(boost);
        cachedGlossSpecularBoost = clamped;
        if (SPEC.isLoaded()) {
            VALUES.glossSpecularBoost.set((double) clamped);
            saveQuietly();
        }
        return clamped;
    }

    public static synchronized void setShowBootsHeels(boolean visible) {
        cachedShowBootsHeels = visible;
        if (SPEC.isLoaded()) {
            VALUES.showBootsHeels.set(visible);
            saveQuietly();
        }
    }

    public static synchronized boolean toggleBootsHeels() {
        boolean next = !cachedShowBootsHeels;
        setShowBootsHeels(next);
        return next;
    }

    public static synchronized void setPieceVisible(PieceKey piece, boolean visible) {
        if (piece == null) {
            return;
        }
        CACHED_PIECE_VISIBLE[piece.ordinal()] = visible;
        if (visible && piece.isFootwear() && !cachedShowBootsHeels) {
            cachedShowBootsHeels = true;
            if (SPEC.isLoaded()) {
                VALUES.showBootsHeels.set(true);
            }
        }
        if (SPEC.isLoaded()) {
            visibilityValueFor(piece).set(visible);
            saveQuietly();
        }
    }

    public static synchronized boolean togglePiece(PieceKey piece) {
        boolean next = !isPieceVisible(piece);
        setPieceVisible(piece, next);
        return next;
    }

    public static synchronized void setPieceOffset(PieceKey piece, double x, double y, double z) {
        if (piece == null) {
            return;
        }
        float cx = clampOffset(x);
        float cy = clampOffset(y);
        float cz = clampOffset(z);
        int idx = piece.ordinal();
        CACHED_OFFSET_X[idx] = cx;
        CACHED_OFFSET_Y[idx] = cy;
        CACHED_OFFSET_Z[idx] = cz;
        if (SPEC.isLoaded()) {
            PieceTuning tuning = VALUES.pieceTuning[idx];
            tuning.offsetX.set((double) cx);
            tuning.offsetY.set((double) cy);
            tuning.offsetZ.set((double) cz);
            saveQuietly();
        }
    }

    public static synchronized float setPieceScale(PieceKey piece, double scale) {
        if (piece == null) {
            return (float) DEFAULT_SCALE;
        }
        float clamped = clampScale(scale);
        int idx = piece.ordinal();
        CACHED_SCALE[idx] = clamped;
        if (SPEC.isLoaded()) {
            VALUES.pieceTuning[idx].scale.set((double) clamped);
            saveQuietly();
        }
        return clamped;
    }

    public static synchronized void resetPiece(PieceKey piece) {
        if (piece == null) {
            return;
        }
        int idx = piece.ordinal();
        CACHED_PIECE_VISIBLE[idx] = DEFAULT_SHOW_PIECE;
        CACHED_OFFSET_X[idx] = (float) DEFAULT_OFFSET;
        CACHED_OFFSET_Y[idx] = (float) DEFAULT_OFFSET;
        CACHED_OFFSET_Z[idx] = (float) DEFAULT_OFFSET;
        CACHED_SCALE[idx] = (float) DEFAULT_SCALE;
        if (piece.isFootwear()) {
            cachedShowBootsHeels = DEFAULT_SHOW_PIECE;
        }
        if (SPEC.isLoaded()) {
            visibilityValueFor(piece).set(DEFAULT_SHOW_PIECE);
            if (piece.isFootwear()) {
                VALUES.showBootsHeels.set(DEFAULT_SHOW_PIECE);
            }
            PieceTuning tuning = VALUES.pieceTuning[idx];
            tuning.offsetX.set(DEFAULT_OFFSET);
            tuning.offsetY.set(DEFAULT_OFFSET);
            tuning.offsetZ.set(DEFAULT_OFFSET);
            tuning.scale.set(DEFAULT_SCALE);
            saveQuietly();
        }
    }

    public static synchronized void resetAll() {
        initDefaultCache();
        if (SPEC.isLoaded()) {
            VALUES.enableFbxWearables.set(DEFAULT_ENABLE_FBX_WEARABLES);
            VALUES.showGasMask.set(DEFAULT_SHOW_PIECE);
            VALUES.showTacticalGasMask.set(DEFAULT_SHOW_PIECE);
            VALUES.showCatsuit.set(DEFAULT_SHOW_PIECE);
            VALUES.showHarness.set(DEFAULT_SHOW_PIECE);
            VALUES.showGloves.set(DEFAULT_SHOW_PIECE);
            VALUES.showBootsHeels.set(DEFAULT_SHOW_PIECE);
            VALUES.showBoots.set(DEFAULT_SHOW_PIECE);
            VALUES.showHeels.set(DEFAULT_SHOW_PIECE);
            VALUES.showCollar.set(DEFAULT_SHOW_PIECE);
            VALUES.showReinforcedCollar.set(DEFAULT_SHOW_PIECE);
            VALUES.showRubberSteelHelmet.set(DEFAULT_SHOW_PIECE);
            VALUES.showRubberSteelChestplate.set(DEFAULT_SHOW_PIECE);
            VALUES.showRubberSteelLeggings.set(DEFAULT_SHOW_PIECE);
            VALUES.showRubberSteelBoots.set(DEFAULT_SHOW_PIECE);
            VALUES.glossSpecularBoost.set(DEFAULT_GLOSS_SPECULAR_BOOST);
            VALUES.firstPersonHideHeadWearables.set(DEFAULT_FIRST_PERSON_HIDE_HEAD_WEARABLES);
            VALUES.irisSafeShadowPass.set(DEFAULT_IRIS_SAFE_SHADOW_PASS);
            VALUES.autoHideAvatarFluff.set(DEFAULT_AUTO_HIDE_AVATAR_FLUFF);
            VALUES.avatarProfileOverride.set(DEFAULT_AVATAR_PROFILE_OVERRIDE);
            for (PieceTuning tuning : VALUES.pieceTuning) {
                tuning.offsetX.set(DEFAULT_OFFSET);
                tuning.offsetY.set(DEFAULT_OFFSET);
                tuning.offsetZ.set(DEFAULT_OFFSET);
                tuning.scale.set(DEFAULT_SCALE);
            }
            saveQuietly();
        }
    }

    // -------------------------------------------------------------------------
    // Pure clamping helpers (NaN / Inf safe, unit-testable)
    // -------------------------------------------------------------------------

    public static float clampOffset(double value) {
        if (!Double.isFinite(value)) {
            return (float) DEFAULT_OFFSET;
        }
        return (float) Math.max(MIN_OFFSET, Math.min(MAX_OFFSET, value));
    }

    public static float clampScale(double value) {
        if (!Double.isFinite(value)) {
            return (float) DEFAULT_SCALE;
        }
        return (float) Math.max(MIN_SCALE, Math.min(MAX_SCALE, value));
    }

    public static float clampGlossSpecularBoost(double value) {
        if (!Double.isFinite(value)) {
            return (float) DEFAULT_GLOSS_SPECULAR_BOOST;
        }
        return (float) Math.max(MIN_GLOSS_SPECULAR_BOOST, Math.min(MAX_GLOSS_SPECULAR_BOOST, value));
    }

    /**
     * Parses a user-facing avatar profile override token ({@code "auto"}, {@code "default"},
     * {@code "humanoid_slim"}), or returns {@code null} if unrecognized.
     */
    public static @Nullable String parseAvatarProfileOverride(@Nullable String raw) {
        if (raw == null || raw.isBlank()) {
            return null;
        }
        return switch (raw.trim().toLowerCase(Locale.ROOT)) {
            case PROFILE_AUTO -> PROFILE_AUTO;
            case PROFILE_DEFAULT -> PROFILE_DEFAULT;
            case PROFILE_HUMANOID_SLIM, "humanoid-slim", "slim" -> PROFILE_HUMANOID_SLIM;
            default -> null;
        };
    }

    /** Normalizes any config string into {@code "auto"}, {@code "default"}, or {@code "humanoid_slim"}. */
    public static String normalizeAvatarProfileOverride(@Nullable String raw) {
        String parsed = parseAvatarProfileOverride(raw);
        return parsed != null ? parsed : DEFAULT_AVATAR_PROFILE_OVERRIDE;
    }

    private static void initDefaultCache() {
        cachedEnableFbxWearables = DEFAULT_ENABLE_FBX_WEARABLES;
        cachedShowBootsHeels = DEFAULT_SHOW_PIECE;
        cachedGlossSpecularBoost = (float) DEFAULT_GLOSS_SPECULAR_BOOST;
        cachedFirstPersonHideHead = DEFAULT_FIRST_PERSON_HIDE_HEAD_WEARABLES;
        cachedIrisSafeShadowPass = DEFAULT_IRIS_SAFE_SHADOW_PASS;
        cachedAutoHideAvatarFluff = DEFAULT_AUTO_HIDE_AVATAR_FLUFF;
        cachedAvatarProfileOverride = DEFAULT_AVATAR_PROFILE_OVERRIDE;
        for (int i = 0; i < PIECE_COUNT; i++) {
            CACHED_PIECE_VISIBLE[i] = DEFAULT_SHOW_PIECE;
            CACHED_OFFSET_X[i] = (float) DEFAULT_OFFSET;
            CACHED_OFFSET_Y[i] = (float) DEFAULT_OFFSET;
            CACHED_OFFSET_Z[i] = (float) DEFAULT_OFFSET;
            CACHED_SCALE[i] = (float) DEFAULT_SCALE;
        }
    }

    private static ModConfigSpec.BooleanValue visibilityValueFor(PieceKey piece) {
        return switch (piece) {
            case GAS_MASK -> VALUES.showGasMask;
            case TACTICAL_GAS_MASK -> VALUES.showTacticalGasMask;
            case CATSUIT -> VALUES.showCatsuit;
            case HARNESS -> VALUES.showHarness;
            case GLOVES -> VALUES.showGloves;
            case BOOTS -> VALUES.showBoots;
            case HEELS -> VALUES.showHeels;
            case COLLAR -> VALUES.showCollar;
            case REINFORCED_COLLAR -> VALUES.showReinforcedCollar;
            case RUBBER_STEEL_HELMET -> VALUES.showRubberSteelHelmet;
            case RUBBER_STEEL_CHESTPLATE -> VALUES.showRubberSteelChestplate;
            case RUBBER_STEEL_LEGGINGS -> VALUES.showRubberSteelLeggings;
            case RUBBER_STEEL_BOOTS -> VALUES.showRubberSteelBoots;
        };
    }

    private static void saveQuietly() {
        try {
            SPEC.save();
        } catch (RuntimeException ignored) {
            // In headless / test environments without a backing file, keep in-memory state updated.
        }
    }

    /** Per-piece fine XYZ offset &amp; uniform scale config entries. */
    public static final class PieceTuning {
        public final ModConfigSpec.DoubleValue offsetX;
        public final ModConfigSpec.DoubleValue offsetY;
        public final ModConfigSpec.DoubleValue offsetZ;
        public final ModConfigSpec.DoubleValue scale;

        private PieceTuning(ModConfigSpec.Builder builder, PieceKey piece) {
            builder.push(piece.key());
            offsetX = builder
                    .comment("Fine X-axis translation offset (meters) for " + piece.displayName() + ".")
                    .defineInRange("offsetX", DEFAULT_OFFSET, MIN_OFFSET, MAX_OFFSET);
            offsetY = builder
                    .comment("Fine Y-axis translation offset (meters) for " + piece.displayName() + ".")
                    .defineInRange("offsetY", DEFAULT_OFFSET, MIN_OFFSET, MAX_OFFSET);
            offsetZ = builder
                    .comment("Fine Z-axis translation offset (meters) for " + piece.displayName() + ".")
                    .defineInRange("offsetZ", DEFAULT_OFFSET, MIN_OFFSET, MAX_OFFSET);
            scale = builder
                    .comment("Uniform fine scale multiplier (0.75..1.25) for " + piece.displayName() + ".")
                    .defineInRange("scale", DEFAULT_SCALE, MIN_SCALE, MAX_SCALE);
            builder.pop();
        }
    }

    /** NeoForge {@link ModConfigSpec} tree written to {@code config/latexcraft-fbx-client.toml}. */
    public static final class Values {
        public final ModConfigSpec.BooleanValue enableFbxWearables;
        public final ModConfigSpec.DoubleValue glossSpecularBoost;
        public final ModConfigSpec.BooleanValue firstPersonHideHeadWearables;
        public final ModConfigSpec.BooleanValue irisSafeShadowPass;
        public final ModConfigSpec.BooleanValue autoHideAvatarFluff;
        public final ModConfigSpec.ConfigValue<String> avatarProfileOverride;

        public final ModConfigSpec.BooleanValue showGasMask;
        public final ModConfigSpec.BooleanValue showTacticalGasMask;
        public final ModConfigSpec.BooleanValue showCatsuit;
        public final ModConfigSpec.BooleanValue showHarness;
        public final ModConfigSpec.BooleanValue showGloves;
        public final ModConfigSpec.BooleanValue showBootsHeels;
        public final ModConfigSpec.BooleanValue showBoots;
        public final ModConfigSpec.BooleanValue showHeels;
        public final ModConfigSpec.BooleanValue showCollar;
        public final ModConfigSpec.BooleanValue showReinforcedCollar;
        public final ModConfigSpec.BooleanValue showRubberSteelHelmet;
        public final ModConfigSpec.BooleanValue showRubberSteelChestplate;
        public final ModConfigSpec.BooleanValue showRubberSteelLeggings;
        public final ModConfigSpec.BooleanValue showRubberSteelBoots;

        public final PieceTuning[] pieceTuning;

        private Values(ModConfigSpec.Builder builder) {
            builder.push("general");
            enableFbxWearables = builder
                    .comment("Master toggle for LatexCraft 3D FBX wearables on fbxskins player avatars.")
                    .define("enableFbxWearables", DEFAULT_ENABLE_FBX_WEARABLES);
            glossSpecularBoost = builder
                    .comment("Specular gloss boost multiplier (0.0..2.0) applied to glossy latex materials.")
                    .defineInRange(
                            "glossSpecularBoost",
                            DEFAULT_GLOSS_SPECULAR_BOOST,
                            MIN_GLOSS_SPECULAR_BOOST,
                            MAX_GLOSS_SPECULAR_BOOST
                    );
            firstPersonHideHeadWearables = builder
                    .comment("Hide head-mounted FBX wearables (e.g. Gas Mask) in local first-person view to prevent camera-inside-mask clipping (including with better-camera).")
                    .define("firstPersonHideHeadWearables", DEFAULT_FIRST_PERSON_HIDE_HEAD_WEARABLES);
            irisSafeShadowPass = builder
                    .comment("Detect Iris/Oculus shadow passes and skip redundant 3D wearable specular/draw work during shadow rendering.")
                    .define("irisSafeShadowPass", DEFAULT_IRIS_SAFE_SHADOW_PASS);
            autoHideAvatarFluff = builder
                    .comment("Automatically hide avatar elbow and leg/calf fluff when covered by catsuit, gloves, boots, or rubber-steel legs/boots.")
                    .define("autoHideAvatarFluff", DEFAULT_AUTO_HIDE_AVATAR_FLUFF);
            avatarProfileOverride = builder
                    .comment("Wearable avatar fit profile override: 'auto' (geometry-detected), 'default' (standard anthro/muzzled), or 'humanoid_slim' (human-proportioned non-muzzle humanoid).")
                    .define(
                            "avatarProfileOverride",
                            DEFAULT_AVATAR_PROFILE_OVERRIDE,
                            v -> v instanceof String s && parseAvatarProfileOverride(s) != null
                    );
            builder.pop();

            builder.push("visibility");
            showGasMask = builder
                    .comment("Show 3D FBX Gas Mask wearable.")
                    .define("showGasMask", DEFAULT_SHOW_PIECE);
            showTacticalGasMask = builder
                    .comment("Show 3D FBX Tactical Gas Mask wearable (with emissive cyan NV optics).")
                    .define("showTacticalGasMask", DEFAULT_SHOW_PIECE);
            showCatsuit = builder
                    .comment("Show 3D FBX Latex Catsuit wearables.")
                    .define("showCatsuit", DEFAULT_SHOW_PIECE);
            showHarness = builder
                    .comment("Show 3D FBX Latex Harness wearable.")
                    .define("showHarness", DEFAULT_SHOW_PIECE);
            showGloves = builder
                    .comment("Show 3D FBX Latex Gloves wearable.")
                    .define("showGloves", DEFAULT_SHOW_PIECE);
            showBootsHeels = builder
                    .comment("Master toggle showing 3D FBX Latex Boots and Latex Heels wearables.")
                    .define("showBootsHeels", DEFAULT_SHOW_PIECE);
            showBoots = builder
                    .comment("Show 3D FBX Latex Boots wearable (requires showBootsHeels=true).")
                    .define("showBoots", DEFAULT_SHOW_PIECE);
            showHeels = builder
                    .comment("Show 3D FBX Latex Heels wearable (requires showBootsHeels=true).")
                    .define("showHeels", DEFAULT_SHOW_PIECE);
            showCollar = builder
                    .comment("Show 3D FBX Latex Collar wearable.")
                    .define("showCollar", DEFAULT_SHOW_PIECE);
            showReinforcedCollar = builder
                    .comment("Show 3D FBX Reinforced Collar wearable.")
                    .define("showReinforcedCollar", DEFAULT_SHOW_PIECE);
            showRubberSteelHelmet = builder
                    .comment("Show 3D FBX Rubber-Steel Helmet wearable.")
                    .define("showRubberSteelHelmet", DEFAULT_SHOW_PIECE);
            showRubberSteelChestplate = builder
                    .comment("Show 3D FBX Rubber-Steel Chestplate wearable.")
                    .define("showRubberSteelChestplate", DEFAULT_SHOW_PIECE);
            showRubberSteelLeggings = builder
                    .comment("Show 3D FBX Rubber-Steel Leggings wearable.")
                    .define("showRubberSteelLeggings", DEFAULT_SHOW_PIECE);
            showRubberSteelBoots = builder
                    .comment("Show 3D FBX Rubber-Steel Boots wearable.")
                    .define("showRubberSteelBoots", DEFAULT_SHOW_PIECE);
            builder.pop();

            builder.push("pieces");
            PieceKey[] all = PieceKey.all();
            pieceTuning = new PieceTuning[all.length];
            for (int i = 0; i < all.length; i++) {
                pieceTuning[i] = new PieceTuning(builder, all[i]);
            }
            builder.pop();
        }
    }
}
