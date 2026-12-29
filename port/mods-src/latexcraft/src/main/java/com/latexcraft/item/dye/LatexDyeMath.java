package com.latexcraft.item.dye;

import com.latexcraft.ModIds;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import org.jetbrains.annotations.Nullable;

/**
 * Pure-Java dyeing, color blending, gloss tier cycling, cauldron-wash, and tooltip metadata rules.
 *
 * <p>Strictly avoids Minecraft registry/bootstrap initialization in {@code <clinit>} so JUnit 5
 * tests can verify all formulas and wearable tables directly without launching the game.
 */
public final class LatexDyeMath {
    /** Default opaque obsidian jet-black tint matching {@code ModDataComponents.DEFAULT_LATEX_COLOR}. */
    public static final int DEFAULT_LATEX_COLOR = 0xFF14161A;

    /** 24-bit RGB portion of {@link #DEFAULT_LATEX_COLOR}. */
    public static final int DEFAULT_LATEX_RGB = DEFAULT_LATEX_COLOR & 0x00FFFFFF;

    /** Default glossy finish matching {@code ModDataComponents.DEFAULT_LATEX_GLOSS}. */
    public static final float DEFAULT_LATEX_GLOSS = 0.92f;

    /** Tolerance when deciding whether a gloss float differs from {@link #DEFAULT_LATEX_GLOSS}. */
    public static final float GLOSS_EPSILON = 0.005f;

    /** Maximum polishing agents accepted in one craft (1..3 steps so 4 never wastes items on a no-op). */
    public static final int MAX_POLISH_STEPS = 3;

    /** Minimum worn latex / rubber-steel pieces needed to activate Rubber Insulation Set Synergy. */
    public static final int RUBBER_INSULATION_THRESHOLD = 3;

    /** Squared RGB distance tolerance for identifying an exact canonical Minecraft dye shade. */
    public static final int EXACT_DYE_DISTANCE_SQ = 16;

    /** Canonical polish agent item IDs accepted by {@link LatexPolishRecipe}. */
    public static final Set<String> POLISH_AGENT_IDS = Set.of(
            "minecraft:honeycomb",
            ModIds.MOD_ID + ":" + ModIds.RAW_LATEX_BOTTLE
    );

    /**
     * All 11 dyeable, polishable, and cauldron-washable LatexCraft wearables (8 armor/accessory
     * wearables + 2 collars + 1 elastic leash).
     */
    public static final Set<String> DYEABLE_WEARABLE_IDS = Set.of(
            ModIds.GAS_MASK,
            ModIds.TACTICAL_GAS_MASK,
            ModIds.LATEX_CATSUIT_CHEST,
            ModIds.LATEX_CATSUIT_LEGGINGS,
            ModIds.LATEX_HARNESS,
            ModIds.LATEX_GLOVES,
            ModIds.LATEX_BOOTS,
            ModIds.LATEX_HEELS,
            ModIds.LATEX_COLLAR,
            ModIds.REINFORCED_COLLAR,
            ModIds.LATEX_LEASH
    );

    /**
     * All 14 wearable pieces participating in the Rubber Insulation Set Synergy (10 worn latex
     * wearables + 4 Rubber-Steel composite armor pieces).
     */
    public static final Set<String> INSULATION_SET_IDS = Set.of(
            ModIds.GAS_MASK,
            ModIds.TACTICAL_GAS_MASK,
            ModIds.LATEX_CATSUIT_CHEST,
            ModIds.LATEX_CATSUIT_LEGGINGS,
            ModIds.LATEX_HARNESS,
            ModIds.LATEX_GLOVES,
            ModIds.LATEX_BOOTS,
            ModIds.LATEX_HEELS,
            ModIds.LATEX_COLLAR,
            ModIds.REINFORCED_COLLAR,
            ModIds.RUBBER_STEEL_HELMET,
            ModIds.RUBBER_STEEL_CHESTPLATE,
            ModIds.RUBBER_STEEL_LEGGINGS,
            ModIds.RUBBER_STEEL_BOOTS
    );

    /**
     * All 10 wearable items backed by rigged 3D FBX avatar meshes (aligned 1:1 with
     * {@code FbxWearableSlot} without importing any client-only class).
     */
    public static final Set<String> FBX_3D_WEARABLE_IDS = Set.of(
            ModIds.GAS_MASK,
            ModIds.TACTICAL_GAS_MASK,
            ModIds.LATEX_CATSUIT_CHEST,
            ModIds.LATEX_CATSUIT_LEGGINGS,
            ModIds.LATEX_HARNESS,
            ModIds.LATEX_GLOVES,
            ModIds.LATEX_BOOTS,
            ModIds.LATEX_HEELS,
            ModIds.LATEX_COLLAR,
            ModIds.REINFORCED_COLLAR
    );

    /**
     * Optional Curios slot identifier per wearable item path (aligned 1:1 with
     * {@code data/curios/tags/item/*.json}).
     */
    public static final Map<String, String> CURIOS_SLOT_BY_ITEM_ID = Map.of(
            ModIds.GAS_MASK, "head",
            ModIds.TACTICAL_GAS_MASK, "head",
            ModIds.LATEX_COLLAR, "necklace",
            ModIds.REINFORCED_COLLAR, "necklace",
            ModIds.LATEX_HARNESS, "body",
            ModIds.LATEX_CATSUIT_CHEST, "body",
            ModIds.LATEX_GLOVES, "hands",
            ModIds.LATEX_BOOTS, "feet",
            ModIds.LATEX_HEELS, "feet"
    );

    /**
     * Canonical 16 Minecraft dye RGB tint values matching MC 26.4
     * {@code CommonColors.TEXTURE_TINT_COLORS} 1:1.
     */
    public static final Map<String, Integer> VANILLA_DYE_RGB;

    private static final Map<String, String> COLOR_FALLBACK_NAMES;

    static {
        Map<String, Integer> dyes = new LinkedHashMap<>();
        dyes.put("white", 0xF9FFFE);
        dyes.put("orange", 0xF9801D);
        dyes.put("magenta", 0xC74EBD);
        dyes.put("light_blue", 0x3AB3DA);
        dyes.put("yellow", 0xFED83D);
        dyes.put("lime", 0x80C71F);
        dyes.put("pink", 0xF38BAA);
        dyes.put("gray", 0x474F52);
        dyes.put("light_gray", 0x9D9D97);
        dyes.put("cyan", 0x169C9C);
        dyes.put("purple", 0x8932B8);
        dyes.put("blue", 0x3C44AA);
        dyes.put("brown", 0x835432);
        dyes.put("green", 0x5E7C16);
        dyes.put("red", 0xB02E26);
        dyes.put("black", 0x1D1D21);
        VANILLA_DYE_RGB = Map.copyOf(dyes);

        Map<String, String> names = new LinkedHashMap<>();
        names.put("jet_black", "Jet Black");
        names.put("custom", "Custom");
        names.put("white", "White");
        names.put("orange", "Orange");
        names.put("magenta", "Magenta");
        names.put("light_blue", "Light Blue");
        names.put("yellow", "Yellow");
        names.put("lime", "Lime");
        names.put("pink", "Pink");
        names.put("gray", "Gray");
        names.put("light_gray", "Light Gray");
        names.put("cyan", "Cyan");
        names.put("purple", "Purple");
        names.put("blue", "Blue");
        names.put("brown", "Brown");
        names.put("green", "Green");
        names.put("red", "Red");
        names.put("black", "Obsidian Black");
        COLOR_FALLBACK_NAMES = Map.copyOf(names);
    }

    private LatexDyeMath() {}

    /**
     * Strips an optional {@code "latexcraft:"} namespace prefix; returns {@code null} for blank
     * strings or identifiers belonging to another namespace.
     */
    public static @Nullable String normalizeLatexPath(@Nullable String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return null;
        }
        String normalized = itemId.toLowerCase(Locale.ROOT);
        int colon = normalized.indexOf(':');
        if (colon >= 0) {
            if (!ModIds.MOD_ID.equals(normalized.substring(0, colon))) {
                return null;
            }
            return normalized.substring(colon + 1);
        }
        return normalized;
    }

    public static boolean isDyeableWearableId(@Nullable String itemId) {
        String path = normalizeLatexPath(itemId);
        return path != null && DYEABLE_WEARABLE_IDS.contains(path);
    }

    public static boolean isInsulationSetId(@Nullable String itemId) {
        String path = normalizeLatexPath(itemId);
        return path != null && INSULATION_SET_IDS.contains(path);
    }

    public static boolean hasFbx3dModelId(@Nullable String itemId) {
        String path = normalizeLatexPath(itemId);
        return path != null && FBX_3D_WEARABLE_IDS.contains(path);
    }

    public static @Nullable String getCuriosSlotForItemId(@Nullable String itemId) {
        String path = normalizeLatexPath(itemId);
        return path != null ? CURIOS_SLOT_BY_ITEM_ID.get(path) : null;
    }

    public static boolean isPolishAgentId(@Nullable String fullItemId) {
        if (fullItemId == null || fullItemId.isEmpty()) {
            return false;
        }
        return POLISH_AGENT_IDS.contains(fullItemId.toLowerCase(Locale.ROOT));
    }

    /** Normalizes a 24-bit RGB or 32-bit ARGB color to an opaque ARGB value ({@code 0xFFRRGGBB}). */
    public static int normalizeArgb(int rgbOrArgb) {
        return (rgbOrArgb & 0xFF000000) == 0 ? (0xFF000000 | rgbOrArgb) : rgbOrArgb;
    }

    /** Extracts the 24-bit RGB value ({@code 0x00RRGGBB}). */
    public static int extractRgb(int argb) {
        return argb & 0x00FFFFFF;
    }

    /** Formats an RGB/ARGB integer as uppercase {@code "#RRGGBB"}. */
    public static String formatHexRgb(int rgbOrArgb) {
        return String.format(Locale.ROOT, "#%06X", extractRgb(rgbOrArgb));
    }

    /** Clamps gloss to {@code [0.0f, 1.0f]}, substituting {@link #DEFAULT_LATEX_GLOSS} for NaN/Inf. */
    public static float clampGloss(float gloss) {
        if (!Float.isFinite(gloss)) {
            return DEFAULT_LATEX_GLOSS;
        }
        return Math.max(0.0f, Math.min(1.0f, gloss));
    }

    /** Returns {@code true} when gloss matches {@link #DEFAULT_LATEX_GLOSS} within tolerance. */
    public static boolean isDefaultGloss(float gloss) {
        return Math.abs(clampGloss(gloss) - DEFAULT_LATEX_GLOSS) <= GLOSS_EPSILON;
    }

    /**
     * Returns {@code true} when an item carries no custom dye and sits at default jet-black
     * ({@link #DEFAULT_LATEX_COLOR}).
     */
    public static boolean isDefaultColor(@Nullable Integer latexColor, boolean hasDyedColorComponent) {
        if (hasDyedColorComponent) {
            return false;
        }
        return latexColor == null || normalizeArgb(latexColor) == DEFAULT_LATEX_COLOR;
    }

    /**
     * Returns {@code true} if washing this wearable in a water cauldron would change either its
     * dye color or its gloss finish back to defaults.
     */
    public static boolean needsCauldronWash(
            @Nullable Integer latexColor,
            boolean hasDyedColorComponent,
            @Nullable Float latexGloss
    ) {
        if (!isDefaultColor(latexColor, hasDyedColorComponent)) {
            return true;
        }
        return latexGloss != null && !isDefaultGloss(latexGloss);
    }

    /**
     * Intensity-preserving multi-dye RGB blending matching Minecraft's leather dyeing algorithm,
     * hardened against division-by-zero on pure black inputs.
     *
     * <p>Pass {@code existingCustomArgb == null} for undyed default jet-black items so applying a
     * single dye yields that dye's vibrant target hue rather than muddying it with black.
     *
     * @param existingCustomArgb existing custom ARGB/RGB color, or {@code null} if currently undyed
     * @param dyeRgbValues       one or more 24-bit or 32-bit dye colors to blend
     * @return opaque ARGB ({@code 0xFFRRGGBB}) blended color
     */
    public static int blendDyeColors(@Nullable Integer existingCustomArgb, int... dyeRgbValues) {
        if (dyeRgbValues == null || dyeRgbValues.length == 0) {
            return existingCustomArgb != null ? normalizeArgb(existingCustomArgb) : DEFAULT_LATEX_COLOR;
        }

        int redTotal = 0;
        int greenTotal = 0;
        int blueTotal = 0;
        int intensityTotal = 0;
        int colorCount = 0;

        if (existingCustomArgb != null) {
            int rgb = extractRgb(existingCustomArgb);
            int r = (rgb >> 16) & 0xFF;
            int g = (rgb >> 8) & 0xFF;
            int b = rgb & 0xFF;
            intensityTotal += Math.max(r, Math.max(g, b));
            redTotal += r;
            greenTotal += g;
            blueTotal += b;
            colorCount++;
        }

        for (int dyeColor : dyeRgbValues) {
            int rgb = extractRgb(dyeColor);
            int r = (rgb >> 16) & 0xFF;
            int g = (rgb >> 8) & 0xFF;
            int b = rgb & 0xFF;
            intensityTotal += Math.max(r, Math.max(g, b));
            redTotal += r;
            greenTotal += g;
            blueTotal += b;
            colorCount++;
        }

        int red = redTotal / colorCount;
        int green = greenTotal / colorCount;
        int blue = blueTotal / colorCount;

        int resultIntensity = Math.max(red, Math.max(green, blue));
        if (resultIntensity > 0) {
            float averageIntensity = (float) intensityTotal / (float) colorCount;
            float scale = averageIntensity / (float) resultIntensity;
            red = clampByte(Math.round(red * scale));
            green = clampByte(Math.round(green * scale));
            blue = clampByte(Math.round(blue * scale));
        }

        return 0xFF000000 | (red << 16) | (green << 8) | blue;
    }

    /** List overload of {@link #blendDyeColors(Integer, int...)}. */
    public static int blendDyeColors(@Nullable Integer existingCustomArgb, List<Integer> dyeRgbValues) {
        if (dyeRgbValues == null || dyeRgbValues.isEmpty()) {
            return existingCustomArgb != null ? normalizeArgb(existingCustomArgb) : DEFAULT_LATEX_COLOR;
        }
        int[] arr = new int[dyeRgbValues.size()];
        for (int i = 0; i < dyeRgbValues.size(); i++) {
            Integer v = dyeRgbValues.get(i);
            arr[i] = v != null ? v : DEFAULT_LATEX_RGB;
        }
        return blendDyeColors(existingCustomArgb, arr);
    }

    /** Looks up a canonical vanilla dye RGB color by lowercase dye name (e.g. {@code "red"}). */
    public static int getVanillaDyeRgb(@Nullable String dyeName) {
        if (dyeName == null) {
            return DEFAULT_LATEX_RGB;
        }
        Integer rgb = VANILLA_DYE_RGB.get(dyeName.toLowerCase(Locale.ROOT));
        return rgb != null ? rgb : DEFAULT_LATEX_RGB;
    }

    /** Returns {@code true} when {@code polishAgentCount} is a valid polish craft count ({@code 1..3}). */
    public static boolean isValidPolishAgentCount(int polishAgentCount) {
        return polishAgentCount >= 1 && polishAgentCount <= MAX_POLISH_STEPS;
    }

    /** Resolves the target {@link GlossTier} after applying {@code polishAgentCount} polishing agents. */
    public static GlossTier resolveNextGlossTier(float currentGloss, int polishAgentCount) {
        return GlossTier.fromGloss(currentGloss).advance(polishAgentCount);
    }

    /** Resolves the resulting float gloss value after applying {@code polishAgentCount} polishing agents. */
    public static float computePolishedGloss(float currentGloss, int polishAgentCount) {
        return resolveNextGlossTier(currentGloss, polishAgentCount).glossValue();
    }

    /**
     * Resolves a stable color name identifier for tooltips:
     * <ul>
     *   <li>{@code "jet_black"} for {@link #DEFAULT_LATEX_RGB} ({@code #14161A})</li>
     *   <li>Canonical dye name ({@code "white"}..{@code "black"}) when within
     *       {@link #EXACT_DYE_DISTANCE_SQ} of a vanilla dye color</li>
     *   <li>{@code "custom"} for arbitrary multi-dye blends</li>
     * </ul>
     */
    public static String resolveColorNameId(int rgbOrArgb) {
        int rgb = extractRgb(rgbOrArgb);
        if (rgb == DEFAULT_LATEX_RGB) {
            return "jet_black";
        }
        int r = (rgb >> 16) & 0xFF;
        int g = (rgb >> 8) & 0xFF;
        int b = rgb & 0xFF;

        String bestName = null;
        int bestDistSq = EXACT_DYE_DISTANCE_SQ + 1;
        for (Map.Entry<String, Integer> entry : VANILLA_DYE_RGB.entrySet()) {
            int ref = entry.getValue();
            int dr = r - ((ref >> 16) & 0xFF);
            int dg = g - ((ref >> 8) & 0xFF);
            int db = b - (ref & 0xFF);
            int distSq = dr * dr + dg * dg + db * db;
            if (distSq < bestDistSq) {
                bestDistSq = distSq;
                bestName = entry.getKey();
            }
        }
        return bestName != null ? bestName : "custom";
    }

    /** Translation key for a resolved color name ({@code tooltip.latexcraft.color.<id>}). */
    public static String getColorTranslationKey(int rgbOrArgb) {
        return "tooltip.latexcraft.color." + resolveColorNameId(rgbOrArgb);
    }

    /** English fallback display name for a resolved color name. */
    public static String getColorFallbackName(int rgbOrArgb) {
        String id = resolveColorNameId(rgbOrArgb);
        return COLOR_FALLBACK_NAMES.getOrDefault(id, "Custom");
    }

    /**
     * Lifts very dark shades (such as obsidian Jet Black {@code #14161A}) just enough to stay
     * legible against Minecraft's dark tooltip background while keeping vivid dyed colors exact.
     */
    public static int computeReadableTooltipRgb(int rgbOrArgb) {
        int rgb = extractRgb(rgbOrArgb);
        int r = (rgb >> 16) & 0xFF;
        int g = (rgb >> 8) & 0xFF;
        int b = rgb & 0xFF;
        int max = Math.max(r, Math.max(g, b));
        if (max >= 96) {
            return rgb;
        }
        if (max == 0) {
            return 0x8A92A0;
        }
        // Preserve hue proportions while lifting floor to ~128 for crisp contrast on dark tooltip panels
        float scale = 128.0f / (float) max;
        int nr = clampByte(Math.round(r * scale));
        int ng = clampByte(Math.round(g * scale));
        int nb = clampByte(Math.round(b * scale));
        return (nr << 16) | (ng << 8) | nb;
    }

    /** Translation key for a Curios slot badge label ({@code tooltip.latexcraft.curios_slot.<slot>}). */
    public static String getCuriosSlotTranslationKey(String slotId) {
        return "tooltip.latexcraft.curios_slot." + slotId;
    }

    /** English fallback label for a Curios slot identifier. */
    public static String getCuriosSlotFallbackName(String slotId) {
        if (slotId == null || slotId.isEmpty()) {
            return "";
        }
        return switch (slotId) {
            case "head" -> "Head";
            case "necklace" -> "Necklace";
            case "body" -> "Body";
            case "hands" -> "Hands";
            case "feet" -> "Feet";
            default -> Character.toUpperCase(slotId.charAt(0)) + slotId.substring(1);
        };
    }

    private static int clampByte(int value) {
        return Math.max(0, Math.min(255, value));
    }
}
