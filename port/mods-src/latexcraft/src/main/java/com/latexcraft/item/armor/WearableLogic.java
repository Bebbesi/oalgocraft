package com.latexcraft.item.armor;

import java.util.Locale;
import java.util.Set;

/**
 * Pure-Java wearable, armor, filter-durability, dye-tint, and heel-click logic with ZERO
 * {@code net.minecraft.*} imports so standalone JUnit 5 tests can execute without Minecraft
 * bootstrapping.
 *
 * <p>All item classes ({@link GasMaskItem}, {@link LatexHeelsItem}, {@link RubberSteelArmorItem},
 * {@link WearableHelper}) delegate their pure math/predicate methods directly to this class.
 */
public final class WearableLogic {
    /** Default opaque obsidian-black latex tint (matches {@code ModDataComponents.DEFAULT_LATEX_COLOR}). */
    public static final int DEFAULT_LATEX_COLOR = 0xFF14161A;

    /** Canonical Minecraft status effect IDs blocked by an active gas mask filter. */
    public static final Set<String> GAS_MASK_IMMUNE_EFFECT_IDS = Set.of(
            "minecraft:poison",
            "minecraft:wither",
            "minecraft:nausea",
            "minecraft:blindness",
            "minecraft:darkness"
    );

    /** Canonical LatexCraft item paths that grant full goo trap & solid-goo immunity. */
    public static final Set<String> GOO_IMMUNE_ITEM_IDS = Set.of(
            "latex_boots",
            "latex_heels",
            "rubber_steel_boots"
    );

    public static final float BOOTS_FALL_DAMAGE_MULTIPLIER = 0.50f;
    public static final float HEELS_FALL_DAMAGE_MULTIPLIER = 0.85f;
    public static final float HEELS_STOMP_CRIT_BONUS = 0.15f;
    public static final float CATSUIT_LIGHTNING_REDUCTION_PER_PIECE = 0.35f;
    public static final float RUBBER_STEEL_ELECTRICITY_REDUCTION_PER_PIECE = 0.20f;
    public static final float MIN_LIGHTNING_DAMAGE_MULTIPLIER = 0.15f;
    public static final int RUBBER_STEEL_REBOUND_MIN_PIECES = 2;

    /** Soft surface sound-set / block paths that muffle stiletto heel clicks. */
    private static final Set<String> SOFT_SURFACE_TOKENS = Set.of(
            "grass", "wet_grass", "wool", "carpet", "sand", "soul_sand", "soul_soil",
            "snow", "powder_snow", "gravel", "slime", "slime_block", "honey", "honey_block",
            "moss", "mud", "dirt", "rooted_dirt", "leaves", "azalea", "sponge", "wet_sponge",
            "lily_pad", "scaffolding", "crop", "hard_crop", "vine", "wart", "wart_block",
            "fungus", "nylium", "roots", "shroomlight", "sweet_berry_bush", "bamboo_sapling",
            "pink_petals", "leaf_litter", "hay", "cobweb", "padded_latex_block",
            "solid_goo_block", "latex_goo_trap", "rubber_block", "pressure_goo_mine"
    );

    /** Hard surface sound-set / block paths that trigger crisp stiletto heel clicks. */
    private static final Set<String> HARD_SURFACE_TOKENS = Set.of(
            "stone", "metal", "glass", "wood", "bamboo_wood", "cherry_wood", "nether_wood",
            "anvil", "basalt", "deepslate", "deepslate_bricks", "deepslate_tiles",
            "polished_deepslate", "nether_bricks", "mud_bricks", "tuff", "tuff_bricks",
            "polished_tuff", "copper", "copper_bulb", "copper_grate", "calcite", "amethyst",
            "amethyst_cluster", "netherite_block", "ancient_debris", "lodestone", "chain",
            "bone_block", "lantern", "heavy_core", "vault", "trial_spawner", "dripstone_block",
            "pointed_dripstone", "gilded_blackstone", "nether_gold_ore", "nether_ore",
            "coral_block", "bamboo", "iron", "gold", "obsidian", "quartz", "terracotta",
            "concrete", "ice", "packed_ice", "blue_ice", "prismarine", "purpur", "sandstone",
            "blackstone", "end_stone", "cobblestone", "granite", "diorite", "andesite",
            "polished", "brick", "tile", "latex_panel", "latex_tiles", "rubber_steel_block",
            "rubber_steel_grate", "hazard_rubber_block", "black_latex_block",
            "crimson_latex_block", "pink_latex_block", "cyan_latex_block",
            "white_latex_block", "smoked_latex_block"
    );

    private WearableLogic() {}

    // -------------------------------------------------------------------------
    // Gas Mask immunity & filter charge math
    // -------------------------------------------------------------------------

    public static Set<String> getGasMaskImmuneEffectIds() {
        return GAS_MASK_IMMUNE_EFFECT_IDS;
    }

    public static boolean isGasMaskBlockedEffectId(String effectId) {
        if (effectId == null || effectId.isBlank()) {
            return false;
        }
        String normalized = effectId.trim().toLowerCase(Locale.ROOT);
        if (!normalized.contains(":")) {
            normalized = "minecraft:" + normalized;
        }
        return GAS_MASK_IMMUNE_EFFECT_IDS.contains(normalized);
    }

    public static int computeRemainingFilterCharge(int currentCharge, int drainTicks) {
        if (drainTicks <= 0) {
            return Math.max(0, currentCharge);
        }
        return Math.max(0, currentCharge - drainTicks);
    }

    public static int computeRechargedFilterAmount(int currentCharge, int maxCharge, int restoreAmount) {
        if (maxCharge <= 0) {
            return 0;
        }
        int clampedCurrent = Math.max(0, Math.min(currentCharge, maxCharge));
        int delta = Math.max(0, restoreAmount);
        long sum = (long) clampedCurrent + delta;
        return (int) Math.min(maxCharge, sum);
    }

    public static float computeFilterChargeRatio(int currentCharge, int maxCharge) {
        if (maxCharge <= 0 || currentCharge <= 0) {
            return 0.0f;
        }
        return Math.min(1.0f, (float) currentCharge / (float) maxCharge);
    }

    public static int computeFilterBarWidth(int currentCharge, int maxCharge) {
        return Math.round(computeFilterChargeRatio(currentCharge, maxCharge) * 13.0f);
    }

    public static int computeFilterBarColor(int currentCharge, int maxCharge) {
        float ratio = computeFilterChargeRatio(currentCharge, maxCharge);
        if (ratio > 0.5f) {
            return 0x2CE6C8;
        }
        if (ratio > 0.2f) {
            return 0xF5B82E;
        }
        return 0xE63946;
    }

    public static boolean isFilterActive(int charge) {
        return charge > 0;
    }

    // -------------------------------------------------------------------------
    // Goo immunity & damage/rebound rules
    // -------------------------------------------------------------------------

    public static boolean isGooImmuneItemId(String itemId) {
        if (itemId == null || itemId.isBlank()) {
            return false;
        }
        String normalized = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = normalized.indexOf(':');
        if (colon >= 0) {
            String ns = normalized.substring(0, colon);
            if (!"latexcraft".equals(ns)) {
                return false;
            }
            normalized = normalized.substring(colon + 1);
        }
        return GOO_IMMUNE_ITEM_IDS.contains(normalized);
    }

    public static float computeFallDamageMultiplier(boolean wearingLatexBoots, boolean wearingLatexHeels) {
        if (wearingLatexBoots) {
            return BOOTS_FALL_DAMAGE_MULTIPLIER;
        }
        if (wearingLatexHeels) {
            return HEELS_FALL_DAMAGE_MULTIPLIER;
        }
        return 1.0f;
    }

    public static float computeLightningDamageMultiplier(int catsuitPieces, int rubberSteelPieces) {
        int catsuit = Math.max(0, Math.min(2, catsuitPieces));
        int steel = Math.max(0, Math.min(4, rubberSteelPieces));
        float reduction = catsuit * CATSUIT_LIGHTNING_REDUCTION_PER_PIECE
                + steel * RUBBER_STEEL_ELECTRICITY_REDUCTION_PER_PIECE;
        return Math.max(MIN_LIGHTNING_DAMAGE_MULTIPLIER, 1.0f - reduction);
    }

    public static float computeRubberSteelElectricityMultiplier(int pieces) {
        int clamped = Math.max(0, Math.min(4, pieces));
        return Math.max(0.20f, 1.0f - clamped * RUBBER_STEEL_ELECTRICITY_REDUCTION_PER_PIECE);
    }

    public static double computeRubberSteelReboundStrength(int pieces) {
        if (pieces < RUBBER_STEEL_REBOUND_MIN_PIECES) {
            return 0.0;
        }
        int clamped = Math.min(4, pieces);
        return 0.35 + 0.15 * clamped;
    }

    public static float computeStompCritMultiplier(float baseMultiplier) {
        return Math.max(1.0f, baseMultiplier) + HEELS_STOMP_CRIT_BONUS;
    }

    // -------------------------------------------------------------------------
    // ARGB tint color helpers
    // -------------------------------------------------------------------------

    public static int normalizeArgb(int rgbOrArgb) {
        return (rgbOrArgb & 0xFF000000) == 0 ? (0xFF000000 | rgbOrArgb) : rgbOrArgb;
    }

    public static int extractRgb(int argb) {
        return argb & 0x00FFFFFF;
    }

    public static int rgbToArgb(int red, int green, int blue) {
        int r = Math.max(0, Math.min(255, red));
        int g = Math.max(0, Math.min(255, green));
        int b = Math.max(0, Math.min(255, blue));
        return 0xFF000000 | (r << 16) | (g << 8) | b;
    }

    public static int blendArgb(int argbA, int argbB, float t) {
        float clamped = Float.isFinite(t) ? Math.max(0.0f, Math.min(1.0f, t)) : 0.0f;
        int a = normalizeArgb(argbA);
        int b = normalizeArgb(argbB);
        int rA = (a >> 16) & 0xFF;
        int gA = (a >> 8) & 0xFF;
        int bA = a & 0xFF;
        int rB = (b >> 16) & 0xFF;
        int gB = (b >> 8) & 0xFF;
        int bB = b & 0xFF;
        int r = Math.round(rA + (rB - rA) * clamped);
        int g = Math.round(gA + (gB - gA) * clamped);
        int bl = Math.round(bA + (bB - bA) * clamped);
        return rgbToArgb(r, g, bl);
    }

    // -------------------------------------------------------------------------
    // Stiletto heel-click surface gating
    // -------------------------------------------------------------------------

    public static boolean isSoftSurfaceToken(String path) {
        return path != null && SOFT_SURFACE_TOKENS.contains(normalizePath(path));
    }

    public static boolean isHardSurfaceToken(String path) {
        return path != null && HARD_SURFACE_TOKENS.contains(normalizePath(path));
    }

    public static boolean isHardSurfaceSoundId(String soundSetId) {
        if (soundSetId == null || soundSetId.isBlank()) {
            return false;
        }
        String path = normalizePath(soundSetId);
        if (SOFT_SURFACE_TOKENS.contains(path)) {
            return false;
        }
        if (HARD_SURFACE_TOKENS.contains(path)) {
            return true;
        }
        if (path.contains("wool") || path.contains("grass") || path.contains("sand")
                || path.contains("snow") || path.contains("slime") || path.contains("honey")
                || (path.contains("mud") && !path.contains("brick"))
                || path.contains("moss") || path.contains("dirt") || path.contains("leaves")
                || path.contains("padded") || path.contains("goo") || path.contains("sponge")
                || path.contains("carpet") || path.contains("gravel")) {
            return false;
        }
        return path.contains("stone")
                || path.contains("metal")
                || path.contains("glass")
                || path.contains("wood")
                || path.contains("brick")
                || path.contains("tile")
                || path.contains("copper")
                || path.contains("iron")
                || path.contains("steel")
                || path.contains("deepslate")
                || path.contains("basalt")
                || path.contains("tuff")
                || path.contains("amethyst")
                || path.contains("crystal")
                || path.contains("ice")
                || path.contains("quartz")
                || path.contains("terracotta")
                || path.contains("concrete")
                || path.contains("obsidian")
                || path.contains("anvil")
                || path.contains("chain")
                || path.contains("netherite")
                || path.contains("polished")
                || path.contains("plank")
                || path.contains("slab")
                || path.contains("panel");
    }

    private static String normalizePath(String id) {
        String lower = id.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        return colon >= 0 ? lower.substring(colon + 1) : lower;
    }
}
