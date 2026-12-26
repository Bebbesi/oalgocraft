package com.oalgocraft.core.mixin;

import com.oalgocraft.core.resources.LegacyItemMethods;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemInstance;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackTemplate;
import net.neoforged.neoforge.common.extensions.IItemExtension;
import org.jspecify.annotations.Nullable;
import org.spongepowered.asm.mixin.Mixin;

/**
 * Asks {@code getCraftingRemainingItem} of ported mods what stays in the crafting grid. The method overrides the
 * default of NeoForge; items with an own {@code getCraftingRemainder} are not affected.
 */
@Mixin(Item.class)
public abstract class LegacyCraftingRemainderMixin implements IItemExtension {
    @Override
    public @Nullable ItemStackTemplate getCraftingRemainder(ItemInstance instance) {
        Item self = (Item) (Object) this;
        if (instance instanceof ItemStack stack
                && !stack.isEmpty()
                && LegacyItemMethods.hasLegacyRemainder(self, stack)) {
            ItemStack remainder = LegacyItemMethods.legacyRemainder(self, stack);
            return remainder.isEmpty() ? null : ItemStackTemplate.fromNonEmptyStack(remainder, 1);
        }
        return IItemExtension.super.getCraftingRemainder(instance);
    }
}
