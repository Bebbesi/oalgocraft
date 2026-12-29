package com.latexcraft.item.dye;

import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import com.mojang.serialization.MapCodec;
import net.minecraft.core.NonNullList;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.crafting.CraftingBookCategory;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.CustomRecipe;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.level.Level;
import org.jetbrains.annotations.Nullable;

/**
 * Custom MC 26.4 crafting recipe polishing any dyeable LatexCraft wearable with
 * {@code minecraft:honeycomb} or {@code latexcraft:raw_latex_bottle}.
 *
 * <p>Cycles {@link ModDataComponents#LATEX_GLOSS} across the 4 crisp {@link GlossTier} levels:
 * <ul>
 *   <li>Tier 0: {@link GlossTier#MATTE} ({@code 0.25f})</li>
 *   <li>Tier 1: {@link GlossTier#GLOSSY} ({@code 0.60f})</li>
 *   <li>Tier 2: {@link GlossTier#HIGH_GLOSS} ({@code 0.85f}; default {@code 0.92f} starts here)</li>
 *   <li>Tier 3: {@link GlossTier#MIRROR_WET} ({@code 1.00f})</li>
 * </ul>
 *
 * <p>Accepts 1–3 polishing agents in one craft (advancing 1–3 tiers cleanly without allowing a
 * wasted 4-item no-op wrap) and returns empty {@link Items#GLASS_BOTTLE} remainders when using
 * {@code latexcraft:raw_latex_bottle}.
 */
public final class LatexPolishRecipe extends CustomRecipe {
    public static final LatexPolishRecipe INSTANCE = new LatexPolishRecipe();
    public static final MapCodec<LatexPolishRecipe> MAP_CODEC = MapCodec.unit(INSTANCE);
    public static final StreamCodec<RegistryFriendlyByteBuf, LatexPolishRecipe> STREAM_CODEC =
            StreamCodec.unit(INSTANCE);
    public static final RecipeSerializer<LatexPolishRecipe> SERIALIZER =
            new RecipeSerializer<>(MAP_CODEC, STREAM_CODEC);

    private static final Identifier RAW_LATEX_BOTTLE_ID = ModIds.id(ModIds.RAW_LATEX_BOTTLE);

    private LatexPolishRecipe() {}

    @Override
    public CraftingBookCategory category() {
        return CraftingBookCategory.EQUIPMENT;
    }

    /** Returns {@code true} if {@code stack} is {@code minecraft:honeycomb} or {@code latexcraft:raw_latex_bottle}. */
    public static boolean isPolishAgent(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        return stack.is(Items.HONEYCOMB) || isRawLatexBottle(stack);
    }

    /** Returns {@code true} if {@code stack} is {@code latexcraft:raw_latex_bottle}. */
    public static boolean isRawLatexBottle(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return RAW_LATEX_BOTTLE_ID.equals(key);
    }

    /**
     * Produces a polished copy of {@code wearable} advanced by {@code steps} gloss tiers while
     * preserving color, enchantments, durability, and all other components.
     */
    public static ItemStack applyPolish(ItemStack wearable, int steps) {
        if (!LatexDyeRecipe.isDyeableLatexWearable(wearable)
                || !LatexDyeMath.isValidPolishAgentCount(steps)) {
            return ItemStack.EMPTY;
        }

        Float existing = wearable.get(ModDataComponents.LATEX_GLOSS.get());
        float currentGloss = existing != null
                ? ModDataComponents.clampGloss(existing)
                : ModDataComponents.DEFAULT_LATEX_GLOSS;

        GlossTier nextTier = LatexDyeMath.resolveNextGlossTier(currentGloss, steps);
        ItemStack result = wearable.copyWithCount(1);
        result.set(ModDataComponents.LATEX_GLOSS.get(), nextTier.glossValue());
        return result;
    }

    @Override
    public boolean matches(CraftingInput input, Level level) {
        int count = input.ingredientCount();
        if (count < 2 || count > 1 + LatexDyeMath.MAX_POLISH_STEPS) {
            return false;
        }

        boolean hasWearable = false;
        int polishAgents = 0;

        for (int slot = 0; slot < input.size(); slot++) {
            ItemStack stack = input.getItem(slot);
            if (stack.isEmpty()) {
                continue;
            }
            if (LatexDyeRecipe.isDyeableLatexWearable(stack)) {
                if (hasWearable) {
                    return false;
                }
                hasWearable = true;
            } else if (isPolishAgent(stack)) {
                polishAgents++;
            } else {
                return false;
            }
        }

        return hasWearable && LatexDyeMath.isValidPolishAgentCount(polishAgents);
    }

    @Override
    public ItemStack assemble(CraftingInput input) {
        ItemStack wearable = ItemStack.EMPTY;
        int polishAgents = 0;

        for (int slot = 0; slot < input.size(); slot++) {
            ItemStack stack = input.getItem(slot);
            if (stack.isEmpty()) {
                continue;
            }
            if (LatexDyeRecipe.isDyeableLatexWearable(stack)) {
                if (!wearable.isEmpty()) {
                    return ItemStack.EMPTY;
                }
                wearable = stack;
            } else if (isPolishAgent(stack)) {
                polishAgents++;
            } else {
                return ItemStack.EMPTY;
            }
        }

        if (wearable.isEmpty() || !LatexDyeMath.isValidPolishAgentCount(polishAgents)) {
            return ItemStack.EMPTY;
        }
        return applyPolish(wearable, polishAgents);
    }

    @Override
    public NonNullList<ItemStack> getRemainingItems(CraftingInput input) {
        NonNullList<ItemStack> remaining = CraftingRecipe.defaultCraftingReminder(input);
        for (int slot = 0; slot < input.size(); slot++) {
            if (remaining.get(slot).isEmpty() && isRawLatexBottle(input.getItem(slot))) {
                remaining.set(slot, new ItemStack(Items.GLASS_BOTTLE));
            }
        }
        return remaining;
    }

    @Override
    public RecipeSerializer<? extends CustomRecipe> getSerializer() {
        return LatexDyeInit.SPECIAL_LATEX_POLISH_SERIALIZER.get();
    }
}
