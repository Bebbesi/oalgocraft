package com.oalgocraft.core.mixin;

import net.minecraft.world.inventory.AbstractCraftingMenu;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.ResultContainer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(AbstractCraftingMenu.class)
public interface AbstractCraftingMenuAccessor {
    @Accessor("craftSlots")
    CraftingContainer oalgocraft$getCraftSlots();

    @Accessor("resultSlots")
    ResultContainer oalgocraft$getResultSlots();
}
