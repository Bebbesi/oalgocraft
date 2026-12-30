package com.simibubi.create.api.equipment.goggles;

import java.util.List;
import net.minecraft.network.chat.Component;

public interface IHaveGoggleInformation {
    default boolean addToGoggleTooltip(List<Component> tooltip, boolean isPlayerSneaking) {
        throw new UnsupportedOperationException("stub");
    }
}
