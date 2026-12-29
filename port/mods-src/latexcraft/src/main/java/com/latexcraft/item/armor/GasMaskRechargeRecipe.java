package com.latexcraft.item.armor;

import com.mojang.serialization.MapCodec;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.CustomRecipe;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.level.Level;

/**
 * Special crafting recipe recharging any {@link GasMaskItem} or {@link TacticalGasMaskItem} with
 * one or more {@code latexcraft:filter_cartridge} items while preserving all enchantments, tint
 * color, gloss, and Tactical Night Vision state.
 */
public final class GasMaskRechargeRecipe extends CustomRecipe {
    public static final GasMaskRechargeRecipe INSTANCE = new GasMaskRechargeRecipe();
    public static final MapCodec<GasMaskRechargeRecipe> MAP_CODEC = MapCodec.unit(INSTANCE);
    public static final StreamCodec<RegistryFriendlyByteBuf, GasMaskRechargeRecipe> STREAM_CODEC =
            StreamCodec.unit(INSTANCE);
    public static final RecipeSerializer<GasMaskRechargeRecipe> SERIALIZER =
            new RecipeSerializer<>(MAP_CODEC, STREAM_CODEC);

    private GasMaskRechargeRecipe() {}

    @Override
    public boolean matches(CraftingInput input, Level level) {
        ItemStack mask = ItemStack.EMPTY;
        int cartridges = 0;

        for (int i = 0; i < input.size(); i++) {
            ItemStack stack = input.getItem(i);
            if (stack.isEmpty()) {
                continue;
            }
            if (stack.getItem() instanceof GasMaskItem) {
                if (!mask.isEmpty()) {
                    return false;
                }
                mask = stack;
            } else if (GasMaskItem.isFilterCartridge(stack)) {
                cartridges++;
            } else {
                return false;
            }
        }

        return !mask.isEmpty()
                && cartridges > 0
                && GasMaskItem.getFilterCharge(mask) < GasMaskItem.getMaxFilterCharge(mask);
    }

    @Override
    public ItemStack assemble(CraftingInput input) {
        ItemStack mask = ItemStack.EMPTY;
        int cartridges = 0;

        for (int i = 0; i < input.size(); i++) {
            ItemStack stack = input.getItem(i);
            if (stack.isEmpty()) {
                continue;
            }
            if (stack.getItem() instanceof GasMaskItem) {
                if (!mask.isEmpty()) {
                    return ItemStack.EMPTY;
                }
                mask = stack;
            } else if (GasMaskItem.isFilterCartridge(stack)) {
                cartridges++;
            } else {
                return ItemStack.EMPTY;
            }
        }

        if (mask.isEmpty() || cartridges <= 0) {
            return ItemStack.EMPTY;
        }

        ItemStack result = mask.copyWithCount(1);
        GasMaskItem.rechargeFilter(result, cartridges);
        return result;
    }

    @Override
    public RecipeSerializer<? extends CustomRecipe> getSerializer() {
        return WearableRegistry.GAS_MASK_RECHARGE_SERIALIZER.get();
    }
}
