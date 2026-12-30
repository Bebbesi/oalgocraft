package com.simibubi.create.foundation.item;

import com.simibubi.create.api.registry.SimpleRegistry;
import net.minecraft.world.item.Item;

public interface TooltipModifier {
    SimpleRegistry<Item, TooltipModifier> REGISTRY = null;
}
