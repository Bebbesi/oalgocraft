package com.latexcraft.client.fbx;

import com.latexcraft.ModIds;
import java.util.Arrays;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import net.minecraft.resources.Identifier;
import org.jetbrains.annotations.Nullable;

/**
 * Canonical 13-slot 3D FBX wearable registry supported by LatexCraft's soft-integrated
 * {@code fbxskins} rendering layer, covering 100% of all 14 wearable items ({@link #CATSUIT}
 * covers both {@code latex_catsuit_chest} and {@code latex_catsuit_leggings}).
 *
 * <p>Each slot maps to a rigged FBX asset under {@code assets/latexcraft/models/fbx/<piece>.fbx}
 * and paired LabPBR-compatible textures under
 * {@code assets/latexcraft/textures/fbx/<piece>_{base,n,s}.png}.
 */
public enum FbxWearableSlot {
    CATSUIT(
            "latex_catsuit",
            FbxRetargeter.BoneRole.CHEST,
            false,
            0,
            List.of(ModIds.LATEX_CATSUIT_CHEST, ModIds.LATEX_CATSUIT_LEGGINGS)
    ),
    BOOTS(
            "latex_boots",
            FbxRetargeter.BoneRole.LEFT_FOOT,
            false,
            2,
            List.of(ModIds.LATEX_BOOTS)
    ),
    HEELS(
            "latex_heels",
            FbxRetargeter.BoneRole.LEFT_FOOT,
            false,
            2,
            List.of(ModIds.LATEX_HEELS)
    ),
    HARNESS(
            "latex_harness",
            FbxRetargeter.BoneRole.CHEST,
            false,
            3,
            List.of(ModIds.LATEX_HARNESS)
    ),
    GLOVES(
            "latex_gloves",
            FbxRetargeter.BoneRole.LEFT_HAND,
            false,
            4,
            List.of(ModIds.LATEX_GLOVES)
    ),
    GAS_MASK(
            "gas_mask",
            FbxRetargeter.BoneRole.HEAD,
            true,
            6,
            List.of(ModIds.GAS_MASK)
    ),
    TACTICAL_GAS_MASK(
            "tactical_gas_mask",
            FbxRetargeter.BoneRole.HEAD,
            true,
            6,
            List.of(ModIds.TACTICAL_GAS_MASK)
    ),
    COLLAR(
            "latex_collar",
            FbxRetargeter.BoneRole.NECK,
            false,
            5,
            List.of(ModIds.LATEX_COLLAR)
    ),
    REINFORCED_COLLAR(
            "reinforced_collar",
            FbxRetargeter.BoneRole.NECK,
            false,
            5,
            List.of(ModIds.REINFORCED_COLLAR)
    ),
    RUBBER_STEEL_HELMET(
            "rubber_steel_helmet",
            FbxRetargeter.BoneRole.HEAD,
            true,
            6,
            List.of(ModIds.RUBBER_STEEL_HELMET)
    ),
    RUBBER_STEEL_CHESTPLATE(
            "rubber_steel_chestplate",
            FbxRetargeter.BoneRole.CHEST,
            false,
            1,
            List.of(ModIds.RUBBER_STEEL_CHESTPLATE)
    ),
    RUBBER_STEEL_LEGGINGS(
            "rubber_steel_leggings",
            FbxRetargeter.BoneRole.HIPS,
            false,
            1,
            List.of(ModIds.RUBBER_STEEL_LEGGINGS)
    ),
    RUBBER_STEEL_BOOTS(
            "rubber_steel_boots",
            FbxRetargeter.BoneRole.LEFT_FOOT,
            false,
            2,
            List.of(ModIds.RUBBER_STEEL_BOOTS)
    );

    private static final FbxWearableSlot[] VALUES = values();
    private static final FbxWearableSlot[] RENDER_ORDERED = buildRenderOrdered();

    private static FbxWearableSlot[] buildRenderOrdered() {
        FbxWearableSlot[] sorted = VALUES.clone();
        Arrays.sort(sorted, Comparator.comparingInt(FbxWearableSlot::renderOrder));
        return sorted;
    }

    private final String pieceName;
    private final FbxRetargeter.BoneRole primaryRole;
    private final boolean hideInLocalFirstPerson;
    private final int renderOrder;
    private final List<String> itemIds;
    private volatile @Nullable Identifier modelPath;
    private volatile @Nullable Identifier baseTexturePath;
    private volatile @Nullable Identifier normalTexturePath;
    private volatile @Nullable Identifier specularTexturePath;
    private volatile @Nullable Identifier registeredTextureId;

    FbxWearableSlot(
            String pieceName,
            FbxRetargeter.BoneRole primaryRole,
            boolean hideInLocalFirstPerson,
            int renderOrder,
            List<String> itemIds
    ) {
        this.pieceName = pieceName;
        this.primaryRole = primaryRole;
        this.hideInLocalFirstPerson = hideInLocalFirstPerson;
        this.renderOrder = renderOrder;
        this.itemIds = List.copyOf(itemIds);
    }

    /** Resource stem shared by the FBX mesh and its {@code _base}/{@code _n}/{@code _s} textures. */
    public String pieceName() {
        return pieceName;
    }

    /** Primary humanoid bone role anchoring this wearable piece. */
    public FbxRetargeter.BoneRole primaryRole() {
        return primaryRole;
    }

    /** Whether this piece should be hidden on the local player in first-person camera view. */
    public boolean hideInLocalFirstPerson() {
        return hideInLocalFirstPerson;
    }

    /** Layered render order (inner body layers first, outer hardware layers last). */
    public int renderOrder() {
        return renderOrder;
    }

    /** Canonical LatexCraft item registry paths mapped to this 3D wearable slot. */
    public List<String> itemIds() {
        return itemIds;
    }

    /** Returns {@code true} for {@link #COLLAR} and {@link #REINFORCED_COLLAR}. */
    public boolean isCollarSlot() {
        return this == COLLAR || this == REINFORCED_COLLAR;
    }

    /** Returns {@code true} for {@link #GAS_MASK} and {@link #TACTICAL_GAS_MASK}. */
    public boolean isGasMaskSlot() {
        return this == GAS_MASK || this == TACTICAL_GAS_MASK;
    }

    /** Returns {@code true} for all four {@code RUBBER_STEEL_*} armored exosuit slots. */
    public boolean isRubberSteelSlot() {
        return this == RUBBER_STEEL_HELMET
                || this == RUBBER_STEEL_CHESTPLATE
                || this == RUBBER_STEEL_LEGGINGS
                || this == RUBBER_STEEL_BOOTS;
    }

    /** Returns {@code true} for head-mounted slots hidden in local first-person view. */
    public boolean isHeadSlot() {
        return hideInLocalFirstPerson;
    }

    /**
     * Returns all 13 wearable slots pre-sorted by ascending {@link #renderOrder()} (inner body
     * layers first, outer hardware and translucent head visors last).
     */
    public static FbxWearableSlot[] renderOrderedValues() {
        return RENDER_ORDERED.clone();
    }

    /** Zero-allocation package-internal view of render-ordered slots for the render loop. */
    static FbxWearableSlot[] renderOrderedInternal() {
        return RENDER_ORDERED;
    }

    /** {@code latexcraft:models/fbx/<piece>.fbx} */
    public Identifier modelPath() {
        Identifier id = modelPath;
        if (id == null) {
            id = ModIds.id("models/fbx/" + pieceName + ".fbx");
            modelPath = id;
        }
        return id;
    }

    /** {@code latexcraft:textures/fbx/<piece>_base.png} */
    public Identifier baseTexturePath() {
        Identifier id = baseTexturePath;
        if (id == null) {
            id = ModIds.id("textures/fbx/" + pieceName + "_base.png");
            baseTexturePath = id;
        }
        return id;
    }

    /** {@code latexcraft:textures/fbx/<piece>_n.png} */
    public Identifier normalTexturePath() {
        Identifier id = normalTexturePath;
        if (id == null) {
            id = ModIds.id("textures/fbx/" + pieceName + "_n.png");
            normalTexturePath = id;
        }
        return id;
    }

    /** {@code latexcraft:textures/fbx/<piece>_s.png} */
    public Identifier specularTexturePath() {
        Identifier id = specularTexturePath;
        if (id == null) {
            id = ModIds.id("textures/fbx/" + pieceName + "_s.png");
            specularTexturePath = id;
        }
        return id;
    }

    /** Dynamic GPU texture identifier registered with {@code TextureManager} (+ Iris LabPBR). */
    public Identifier registeredTextureId() {
        Identifier id = registeredTextureId;
        if (id == null) {
            id = ModIds.id("fbx_wearable/" + pieceName);
            registeredTextureId = id;
        }
        return id;
    }

    /**
     * Resolves a canonical LatexCraft item path (e.g. {@code "gas_mask"}, {@code "latex_collar"})
     * or full ID ({@code "latexcraft:gas_mask"}) to its corresponding 3D wearable slot.
     */
    public static @Nullable FbxWearableSlot fromItemId(@Nullable String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return null;
        }
        String path = itemId.toLowerCase(Locale.ROOT);
        int colon = path.indexOf(':');
        if (colon >= 0) {
            String ns = path.substring(0, colon);
            if (!ModIds.MOD_ID.equals(ns)) {
                return null;
            }
            path = path.substring(colon + 1);
        }
        for (FbxWearableSlot slot : VALUES) {
            for (String candidate : slot.itemIds) {
                if (candidate.equals(path)) {
                    return slot;
                }
            }
        }
        return null;
    }

    /** Resolves an item {@link Identifier} to its 3D wearable slot with zero String allocation. */
    public static @Nullable FbxWearableSlot fromItemId(@Nullable Identifier itemId) {
        if (itemId == null || !ModIds.MOD_ID.equals(itemId.getNamespace())) {
            return null;
        }
        return switch (itemId.getPath()) {
            case ModIds.GAS_MASK -> GAS_MASK;
            case ModIds.TACTICAL_GAS_MASK -> TACTICAL_GAS_MASK;
            case ModIds.LATEX_CATSUIT_CHEST, ModIds.LATEX_CATSUIT_LEGGINGS -> CATSUIT;
            case ModIds.LATEX_HARNESS -> HARNESS;
            case ModIds.LATEX_GLOVES -> GLOVES;
            case ModIds.LATEX_BOOTS -> BOOTS;
            case ModIds.LATEX_HEELS -> HEELS;
            case ModIds.LATEX_COLLAR -> COLLAR;
            case ModIds.REINFORCED_COLLAR -> REINFORCED_COLLAR;
            case ModIds.RUBBER_STEEL_HELMET -> RUBBER_STEEL_HELMET;
            case ModIds.RUBBER_STEEL_CHESTPLATE -> RUBBER_STEEL_CHESTPLATE;
            case ModIds.RUBBER_STEEL_LEGGINGS -> RUBBER_STEEL_LEGGINGS;
            case ModIds.RUBBER_STEEL_BOOTS -> RUBBER_STEEL_BOOTS;
            default -> null;
        };
    }

    public static boolean isGasMaskItem(@Nullable Identifier itemId) {
        if (itemId == null || !ModIds.MOD_ID.equals(itemId.getNamespace())) {
            return false;
        }
        String path = itemId.getPath();
        return ModIds.GAS_MASK.equals(path) || ModIds.TACTICAL_GAS_MASK.equals(path);
    }

    public static boolean isTacticalGasMaskItem(@Nullable Identifier itemId) {
        return itemId != null
                && ModIds.MOD_ID.equals(itemId.getNamespace())
                && ModIds.TACTICAL_GAS_MASK.equals(itemId.getPath());
    }

    public static boolean isCatsuitChestItem(@Nullable Identifier itemId) {
        return itemId != null
                && ModIds.MOD_ID.equals(itemId.getNamespace())
                && ModIds.LATEX_CATSUIT_CHEST.equals(itemId.getPath());
    }

    public static boolean isCatsuitLeggingsItem(@Nullable Identifier itemId) {
        return itemId != null
                && ModIds.MOD_ID.equals(itemId.getNamespace())
                && ModIds.LATEX_CATSUIT_LEGGINGS.equals(itemId.getPath());
    }

    public static boolean isReinforcedCollarItem(@Nullable Identifier itemId) {
        return itemId != null
                && ModIds.MOD_ID.equals(itemId.getNamespace())
                && ModIds.REINFORCED_COLLAR.equals(itemId.getPath());
    }
}
