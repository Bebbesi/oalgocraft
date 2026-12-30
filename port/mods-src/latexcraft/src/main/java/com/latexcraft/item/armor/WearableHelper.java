package com.latexcraft.item.armor;

import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import com.latexcraft.compat.curios.CuriosCompat;
import com.latexcraft.leash.LatexCollarItem;
import com.latexcraft.v2.relic.SovereignAbyssalArmorItem;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.function.Predicate;
import net.minecraft.core.component.DataComponents;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.DyedItemColor;
import net.minecraft.world.item.equipment.ArmorType;

/**
 * Shared wearable query, goo-immunity, color/gloss tint, and balance calculation utilities.
 *
 * <p>Cross-module consumers:
 * <ul>
 *   <li>{@code lc-blocks-traps}: {@link #hasGooImmunity(LivingEntity)}</li>
 *   <li>{@code lc-fbx-engine} / {@code lc-vanilla-render-fx}: {@link #getEquippedColor(ItemStack)},
 *       {@link #getEquippedGloss(ItemStack)}, {@link #findEquippedWearables(LivingEntity)}</li>
 *   <li>{@code lc-collar-leash}: {@link #hasHarnessCollarSynergy(LivingEntity)}</li>
 * </ul>
 *
 * <p>Pure static helpers avoid touching Minecraft registries in {@code <clinit>} so JUnit 5 tests
 * can run directly without game bootstrap.
 */
public final class WearableHelper {
    /** Canonical item IDs that confer full immunity to latex goo traps and solid goo sinking. */
    public static final Set<String> GOO_IMMUNE_ITEM_IDS = Set.of(
            ModIds.LATEX_BOOTS,
            ModIds.LATEX_HEELS,
            ModIds.RUBBER_STEEL_BOOTS
    );

    /** Canonical collar item IDs recognized for harness-collar synergy without hard class coupling. */
    public static final Set<String> COLLAR_ITEM_IDS = Set.of(
            ModIds.LATEX_COLLAR,
            ModIds.REINFORCED_COLLAR
    );

    /** Minimum remaining lightning/shock damage multiplier even with stacked insulation. */
    public static final float MIN_LIGHTNING_DAMAGE_MULTIPLIER = 0.15f;

    // Reusable hot-path predicates (zero per-tick lambda allocations for Curios queries)
    static final Predicate<ItemStack> IS_LATEX_WEARABLE = WearableHelper::isLatexCraftWearable;
    private static final Predicate<ItemStack> IS_GOO_IMMUNE = WearableHelper::isGooImmuneStack;
    private static final Predicate<ItemStack> IS_GAS_MASK =
            stack -> !stack.isEmpty() && stack.getItem() instanceof GasMaskItem;
    private static final Predicate<ItemStack> IS_CATSUIT_CHEST =
            stack -> !stack.isEmpty() && stack.getItem() instanceof LatexCatsuitItem;
    private static final Predicate<ItemStack> IS_HARNESS =
            stack -> !stack.isEmpty() && stack.getItem() instanceof LatexHarnessItem;
    private static final Predicate<ItemStack> IS_GLOVES =
            stack -> !stack.isEmpty() && stack.getItem() instanceof LatexGlovesItem;
    private static final Predicate<ItemStack> IS_LATEX_BOOTS =
            stack -> !stack.isEmpty() && stack.getItem() instanceof LatexBootsItem;
    private static final Predicate<ItemStack> IS_LATEX_HEELS =
            stack -> !stack.isEmpty() && stack.getItem() instanceof LatexHeelsItem;
    private static final Predicate<ItemStack> IS_COLLAR = WearableHelper::isCollarStack;

    private WearableHelper() {}

    // -------------------------------------------------------------------------
    // Pure-Java helpers (safe in unit tests without Minecraft bootstrap)
    // -------------------------------------------------------------------------

    /**
     * Checks whether a canonical item path or namespaced ID (e.g., {@code "latex_boots"} or
     * {@code "latexcraft:rubber_steel_boots"}) confers latex goo trap immunity.
     */
    public static boolean isGooImmuneItemId(String itemId) {
        return WearableLogic.isGooImmuneItemId(itemId);
    }

    /**
     * Normalizes an RGB or ARGB tint to an opaque ARGB color ({@code 0xFFRRGGBB}) when alpha is 0.
     */
    public static int normalizeArgb(int rgbOrArgb) {
        return WearableLogic.normalizeArgb(rgbOrArgb);
    }

    /**
     * Extracts the 24-bit RGB portion ({@code 0x00RRGGBB}) from an ARGB integer.
     */
    public static int extractRgb(int argb) {
        return WearableLogic.extractRgb(argb);
    }

    /**
     * Packs clamped RGB channel values {@code [0..255]} into an opaque ARGB integer.
     */
    public static int rgbToArgb(int red, int green, int blue) {
        return WearableLogic.rgbToArgb(red, green, blue);
    }

    /**
     * Linearly blends two ARGB colors by {@code t} clamped to {@code [0.0f, 1.0f]}.
     */
    public static int blendArgb(int argbA, int argbB, float t) {
        return WearableLogic.blendArgb(argbA, argbB, t);
    }

    /**
     * Computes fall damage multiplier from equipped latex footwear ({@code 0.50f} for boots,
     * {@code 0.85f} for heels, {@code 1.0f} otherwise).
     */
    public static float computeFallDamageMultiplier(boolean wearingLatexBoots, boolean wearingLatexHeels) {
        return WearableLogic.computeFallDamageMultiplier(wearingLatexBoots, wearingLatexHeels);
    }

    /**
     * Computes combined lightning/electricity damage multiplier from equipped Latex Catsuit pieces
     * ({@code 0..2}) and Rubber-Steel armor pieces ({@code 0..4}), floored at
     * {@link #MIN_LIGHTNING_DAMAGE_MULTIPLIER}.
     */
    public static float computeLightningDamageMultiplier(int catsuitPieces, int rubberSteelPieces) {
        return WearableLogic.computeLightningDamageMultiplier(catsuitPieces, rubberSteelPieces);
    }

    // -------------------------------------------------------------------------
    // Runtime ItemStack & LivingEntity helpers
    // -------------------------------------------------------------------------

    /**
     * Returns all equipped wearable stacks on {@code entity} across vanilla armor slots, optional
     * Curios slots, and Curio-less offhand fallback wearables.
     */
    public static List<ItemStack> findEquippedWearables(LivingEntity entity) {
        return CuriosCompat.findEquippedWearables(entity);
    }

    /**
     * Returns {@code true} if {@code entity} is wearing {@code latex_boots}, {@code latex_heels},
     * or {@code rubber_steel_boots} in either the vanilla {@link EquipmentSlot#FEET} slot or an
     * optional Curios {@code feet} slot.
     */
    public static boolean hasGooImmunity(LivingEntity entity) {
        if (entity == null) {
            return false;
        }
        if (isGooImmuneStack(entity.getItemBySlot(EquipmentSlot.FEET))) {
            return true;
        }
        return CuriosCompat.hasCurioInSlot(entity, CuriosCompat.SLOT_FEET, IS_GOO_IMMUNE);
    }

    /**
     * Checks whether a single {@link ItemStack} confers goo trap immunity.
     */
    public static boolean isGooImmuneStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Item item = stack.getItem();
        if (item instanceof LatexBootsItem || item instanceof LatexHeelsItem) {
            return true;
        }
        if (item instanceof RubberSteelArmorItem rs && rs.getArmorType() == ArmorType.BOOTS) {
            return true;
        }
        return item instanceof SovereignAbyssalArmorItem sa && sa.getArmorType() == ArmorType.BOOTS;
    }

    /**
     * Resolves the opaque ARGB tint color ({@code 0xFFRRGGBB}) for an equipped wearable stack.
     *
     * <p>Respects vanilla {@link DataComponents#DYED_COLOR} first (so standard MC 26.4 dyeing works
     * immediately), then {@link ModDataComponents#LATEX_COLOR}, falling back to
     * {@link ModDataComponents#DEFAULT_LATEX_COLOR}.
     */
    public static int getEquippedColor(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return WearableLogic.DEFAULT_LATEX_COLOR;
        }
        DyedItemColor dyed = stack.get(DataComponents.DYED_COLOR);
        if (dyed != null) {
            return normalizeArgb(dyed.rgb());
        }
        Integer latexColor = stack.get(ModDataComponents.LATEX_COLOR.get());
        if (latexColor != null) {
            return normalizeArgb(latexColor);
        }
        return WearableLogic.DEFAULT_LATEX_COLOR;
    }

    /**
     * Resolves the clamped specular gloss intensity ({@code 0.0f..1.0f}) for a wearable stack.
     */
    public static float getEquippedGloss(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return 0.92f;
        }
        Float gloss = stack.get(ModDataComponents.LATEX_GLOSS.get());
        return gloss != null ? ModDataComponents.clampGloss(gloss) : ModDataComponents.DEFAULT_LATEX_GLOSS;
    }

    /**
     * Sets both {@link ModDataComponents#LATEX_COLOR} and {@link DataComponents#DYED_COLOR} in sync
     * so vanilla item tinting and FBX/overlay rendering always agree.
     */
    public static void setLatexColor(ItemStack stack, int rgbOrArgb) {
        if (stack == null || stack.isEmpty()) {
            return;
        }
        int argb = normalizeArgb(rgbOrArgb);
        stack.set(ModDataComponents.LATEX_COLOR.get(), argb);
        stack.set(DataComponents.DYED_COLOR, new DyedItemColor(extractRgb(argb)));
    }

    /**
     * Zero-allocation hot-path variant returning the equipped {@link GasMaskItem} stack directly,
     * or {@link ItemStack#EMPTY} when none is equipped.
     */
    static ItemStack getEquippedGasMaskStack(LivingEntity entity) {
        if (entity == null) {
            return ItemStack.EMPTY;
        }
        ItemStack head = entity.getItemBySlot(EquipmentSlot.HEAD);
        if (!head.isEmpty() && head.getItem() instanceof GasMaskItem) {
            return head;
        }
        if (!CuriosCompat.isCuriosLoaded()) {
            return ItemStack.EMPTY;
        }
        return CuriosCompat.findFirstCurioInSlot(entity, CuriosCompat.SLOT_HEAD, IS_GAS_MASK)
                .orElse(ItemStack.EMPTY);
    }

    /**
     * Finds the first equipped {@link GasMaskItem} (vanilla head slot preferred over Curios head).
     */
    public static Optional<ItemStack> getEquippedGasMask(LivingEntity entity) {
        ItemStack stack = getEquippedGasMaskStack(entity);
        return stack.isEmpty() ? Optional.empty() : Optional.of(stack);
    }

    public static boolean isWearingGasMask(LivingEntity entity) {
        return getEquippedGasMask(entity).isPresent();
    }

    public static boolean isWearingTacticalGasMask(LivingEntity entity) {
        return getEquippedGasMask(entity)
                .map(stack -> stack.getItem() instanceof TacticalGasMaskItem)
                .orElse(false);
    }

    public static boolean isWearingCatsuitChest(LivingEntity entity) {
        if (entity == null) {
            return false;
        }
        ItemStack chest = entity.getItemBySlot(EquipmentSlot.CHEST);
        if (!chest.isEmpty() && chest.getItem() instanceof LatexCatsuitItem) {
            return true;
        }
        return CuriosCompat.hasCurioInSlot(entity, CuriosCompat.SLOT_BODY, IS_CATSUIT_CHEST);
    }

    public static int countCatsuitPieces(LivingEntity entity) {
        if (entity == null) {
            return 0;
        }
        int count = 0;
        if (isWearingCatsuitChest(entity)) {
            count++;
        }
        ItemStack legs = entity.getItemBySlot(EquipmentSlot.LEGS);
        if (!legs.isEmpty() && legs.getItem() instanceof LatexCatsuitItem) {
            count++;
        }
        return count;
    }

    public static boolean hasCatsuitPair(LivingEntity entity) {
        return countCatsuitPieces(entity) >= 2;
    }

    public static boolean isWearingHarness(LivingEntity entity) {
        if (entity == null) {
            return false;
        }
        ItemStack chest = entity.getItemBySlot(EquipmentSlot.CHEST);
        if (!chest.isEmpty() && chest.getItem() instanceof LatexHarnessItem) {
            return true;
        }
        return CuriosCompat.hasCurioInSlot(entity, CuriosCompat.SLOT_BODY, IS_HARNESS);
    }

    public static boolean isWearingGloves(LivingEntity entity) {
        if (entity == null) {
            return false;
        }
        ItemStack offhand = entity.getItemBySlot(EquipmentSlot.OFFHAND);
        if (!offhand.isEmpty() && offhand.getItem() instanceof LatexGlovesItem) {
            return true;
        }
        return CuriosCompat.hasCurioInSlot(entity, CuriosCompat.SLOT_HANDS, IS_GLOVES);
    }

    public static boolean isWearingLatexBoots(LivingEntity entity) {
        if (entity == null) {
            return false;
        }
        ItemStack feet = entity.getItemBySlot(EquipmentSlot.FEET);
        if (!feet.isEmpty() && feet.getItem() instanceof LatexBootsItem) {
            return true;
        }
        return CuriosCompat.hasCurioInSlot(entity, CuriosCompat.SLOT_FEET, IS_LATEX_BOOTS);
    }

    public static boolean isWearingLatexHeels(LivingEntity entity) {
        if (entity == null) {
            return false;
        }
        ItemStack feet = entity.getItemBySlot(EquipmentSlot.FEET);
        if (!feet.isEmpty() && feet.getItem() instanceof LatexHeelsItem) {
            return true;
        }
        return CuriosCompat.hasCurioInSlot(entity, CuriosCompat.SLOT_FEET, IS_LATEX_HEELS);
    }

    /**
     * Checks whether {@code entity} is wearing a {@code latex_collar} or {@code reinforced_collar}
     * in Curios {@code necklace}, armor {@code HEAD}, or offhand fallback.
     */
    public static boolean isWearingCollar(LivingEntity entity) {
        if (entity == null) {
            return false;
        }
        if (isCollarStack(entity.getItemBySlot(EquipmentSlot.HEAD))
                || isCollarStack(entity.getItemBySlot(EquipmentSlot.OFFHAND))) {
            return true;
        }
        return CuriosCompat.hasCurioInSlot(entity, CuriosCompat.SLOT_NECKLACE, IS_COLLAR);
    }

    public static boolean isCollarStack(ItemStack stack) {
        return stack != null && !stack.isEmpty() && stack.getItem() instanceof LatexCollarItem;
    }

    /**
     * Returns {@code true} when {@code entity} wears both {@code latex_harness} and a collar,
     * activating attachment stability synergy.
     */
    public static boolean hasHarnessCollarSynergy(LivingEntity entity) {
        return isWearingHarness(entity) && isWearingCollar(entity);
    }

    public static int countRubberSteelPieces(LivingEntity entity) {
        if (entity == null) {
            return 0;
        }
        int count = 0;
        if (entity.getItemBySlot(EquipmentSlot.HEAD).getItem() instanceof RubberSteelArmorItem) {
            count++;
        }
        if (entity.getItemBySlot(EquipmentSlot.CHEST).getItem() instanceof RubberSteelArmorItem) {
            count++;
        }
        if (entity.getItemBySlot(EquipmentSlot.LEGS).getItem() instanceof RubberSteelArmorItem) {
            count++;
        }
        if (entity.getItemBySlot(EquipmentSlot.FEET).getItem() instanceof RubberSteelArmorItem) {
            count++;
        }
        return count;
    }

    public static boolean hasFullRubberSteelSet(LivingEntity entity) {
        return countRubberSteelPieces(entity) == 4;
    }

    /**
     * Fast check used by {@link WearableEvents} to skip non-player entities carrying no LatexCraft
     * gear without allocating lists every tick.
     */
    static boolean hasAnyLatexCraftArmor(LivingEntity entity) {
        return isLatexCraftWearable(entity.getItemBySlot(EquipmentSlot.HEAD))
                || isLatexCraftWearable(entity.getItemBySlot(EquipmentSlot.CHEST))
                || isLatexCraftWearable(entity.getItemBySlot(EquipmentSlot.LEGS))
                || isLatexCraftWearable(entity.getItemBySlot(EquipmentSlot.FEET))
                || isLatexCraftWearable(entity.getItemBySlot(EquipmentSlot.OFFHAND));
    }

    static boolean isLatexCraftWearable(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Item item = stack.getItem();
        return item instanceof LatexWearableArmorItem
                || item instanceof RubberSteelArmorItem
                || isCollarStack(stack);
    }
}
