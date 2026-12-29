package com.latexcraft.item.dye;

import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import com.latexcraft.item.armor.LatexWearableArmorItem;
import com.latexcraft.leash.LatexCollarItem;
import com.latexcraft.leash.LatexLeashItem;
import com.mojang.serialization.MapCodec;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.resources.Identifier;
import net.minecraft.util.CommonColors;
import net.minecraft.world.item.DyeColor;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.DyedItemColor;
import net.minecraft.world.item.crafting.CraftingBookCategory;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.CustomRecipe;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.level.Level;
import org.jetbrains.annotations.Nullable;

/**
 * Custom MC 26.4 crafting recipe dyeing any dyeable LatexCraft wearable with one or more of the
 * 16 Minecraft dyes (or tagged {@code #c:dyes/<color>} dyes).
 *
 * <p>Blends multiple dyes cleanly using {@link LatexDyeMath#blendDyeColors} and writes BOTH
 * {@link ModDataComponents#LATEX_COLOR} (opaque ARGB) and vanilla {@link DataComponents#DYED_COLOR}
 * (24-bit RGB) so FBX wearables, vanilla fallback overlays, collars/leashes, and vanilla tint
 * consumers stay 100% synchronized. All other stack components (gloss tier, filter charge,
 * enchantments, durability, custom name) are preserved intact.
 */
public final class LatexDyeRecipe extends CustomRecipe {
    public static final LatexDyeRecipe INSTANCE = new LatexDyeRecipe();
    public static final MapCodec<LatexDyeRecipe> MAP_CODEC = MapCodec.unit(INSTANCE);
    public static final StreamCodec<RegistryFriendlyByteBuf, LatexDyeRecipe> STREAM_CODEC =
            StreamCodec.unit(INSTANCE);
    public static final RecipeSerializer<LatexDyeRecipe> SERIALIZER =
            new RecipeSerializer<>(MAP_CODEC, STREAM_CODEC);

    private LatexDyeRecipe() {}

    @Override
    public CraftingBookCategory category() {
        return CraftingBookCategory.EQUIPMENT;
    }

    /**
     * Returns {@code true} if {@code stack} is a dyeable/polishable LatexCraft wearable.
     */
    public static boolean isDyeableLatexWearable(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Item item = stack.getItem();
        if (item instanceof LatexWearableArmorItem
                || item instanceof LatexCollarItem
                || item instanceof LatexLeashItem) {
            return true;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(item);
        return ModIds.MOD_ID.equals(key.getNamespace())
                && LatexDyeMath.DYEABLE_WEARABLE_IDS.contains(key.getPath());
    }

    /**
     * Resolves a {@link DyeColor} from any vanilla or {@code #c:dyes/<color>} dye stack.
     */
    public static @Nullable DyeColor extractDyeColor(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return null;
        }
        return DyeColor.getColor(stack);
    }

    /**
     * Resolves the 24-bit RGB tint for a Minecraft {@link DyeColor} using MC 26.4
     * {@link CommonColors#TEXTURE_TINT_COLORS}.
     */
    public static int resolveDyeRgb(DyeColor dye) {
        Integer tint = CommonColors.TEXTURE_TINT_COLORS.pick(dye);
        if (tint != null) {
            return LatexDyeMath.extractRgb(tint);
        }
        return LatexDyeMath.getVanillaDyeRgb(dye.getName());
    }

    /**
     * Applies one or more dyes to a copy of {@code wearable}, blending with any existing custom
     * tint (while letting undyed default jet-black items adopt the pure target dye color).
     */
    public static ItemStack applyDyes(ItemStack wearable, List<DyeColor> dyes) {
        if (!isDyeableLatexWearable(wearable) || dyes == null || dyes.isEmpty()) {
            return ItemStack.EMPTY;
        }

        Integer existingCustom = resolveExistingCustomColor(wearable);
        int[] dyeRgbs = new int[dyes.size()];
        for (int i = 0; i < dyes.size(); i++) {
            dyeRgbs[i] = resolveDyeRgb(dyes.get(i));
        }

        int blendedArgb = LatexDyeMath.blendDyeColors(existingCustom, dyeRgbs);
        int blendedRgb = LatexDyeMath.extractRgb(blendedArgb);

        ItemStack result = wearable.copyWithCount(1);
        result.set(ModDataComponents.LATEX_COLOR.get(), blendedArgb);
        result.set(DataComponents.DYED_COLOR, new DyedItemColor(blendedRgb));
        return result;
    }

    /**
     * Returns the item's existing custom color if it has already been dyed, or {@code null} if it
     * is still at default undyed obsidian jet-black.
     */
    public static @Nullable Integer resolveExistingCustomColor(ItemStack stack) {
        DyedItemColor dyed = stack.get(DataComponents.DYED_COLOR);
        if (dyed != null) {
            return ModDataComponents.normalizeArgb(dyed.rgb());
        }
        Integer latexColor = stack.get(ModDataComponents.LATEX_COLOR.get());
        if (latexColor != null) {
            int normalized = ModDataComponents.normalizeArgb(latexColor);
            if (normalized != ModDataComponents.DEFAULT_LATEX_COLOR) {
                return normalized;
            }
        }
        return null;
    }

    @Override
    public boolean matches(CraftingInput input, Level level) {
        if (input.ingredientCount() < 2) {
            return false;
        }

        boolean hasWearable = false;
        boolean hasDye = false;

        for (int slot = 0; slot < input.size(); slot++) {
            ItemStack stack = input.getItem(slot);
            if (stack.isEmpty()) {
                continue;
            }
            if (isDyeableLatexWearable(stack)) {
                if (hasWearable) {
                    return false;
                }
                hasWearable = true;
            } else if (extractDyeColor(stack) != null) {
                hasDye = true;
            } else {
                return false;
            }
        }

        return hasWearable && hasDye;
    }

    @Override
    public ItemStack assemble(CraftingInput input) {
        ItemStack wearable = ItemStack.EMPTY;
        List<DyeColor> dyes = new ArrayList<>(4);

        for (int slot = 0; slot < input.size(); slot++) {
            ItemStack stack = input.getItem(slot);
            if (stack.isEmpty()) {
                continue;
            }
            if (isDyeableLatexWearable(stack)) {
                if (!wearable.isEmpty()) {
                    return ItemStack.EMPTY;
                }
                wearable = stack;
            } else {
                DyeColor dye = extractDyeColor(stack);
                if (dye == null) {
                    return ItemStack.EMPTY;
                }
                dyes.add(dye);
            }
        }

        if (wearable.isEmpty() || dyes.isEmpty()) {
            return ItemStack.EMPTY;
        }
        return applyDyes(wearable, dyes);
    }

    @Override
    public RecipeSerializer<? extends CustomRecipe> getSerializer() {
        return LatexDyeInit.SPECIAL_LATEX_DYE_SERIALIZER.get();
    }
}
