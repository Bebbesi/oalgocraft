package com.oalgocraft.client.mixin;

import java.util.Collection;
import java.util.Set;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes the backing display item collections on {@link CreativeModeTab} so
 * {@link CreativeModeTabsMixin} can safely consolidate Farmer's Delight addon
 * tabs into the canonical {@code farmersdelight:farmersdelight} tab.
 */
@Mixin(CreativeModeTab.class)
public interface CreativeModeTabAccessor {
    @Accessor("displayItems")
    Collection<ItemStack> oalgocraft$getDisplayItems();

    @Accessor("displayItems")
    void oalgocraft$setDisplayItems(Collection<ItemStack> displayItems);

    @Accessor("displayItemsSearchTab")
    Set<ItemStack> oalgocraft$getDisplayItemsSearchTab();

    @Accessor("displayItemsSearchTab")
    void oalgocraft$setDisplayItemsSearchTab(Set<ItemStack> displayItemsSearchTab);
}
