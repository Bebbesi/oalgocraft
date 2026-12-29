package com.simibubi.create.content.trains.entity;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;

public class Train {
    public UUID id;
    public UUID owner;
    public Component name;
    public boolean invalid;

    public List<ResourceKey<Level>> getPresentDimensions() {
        throw new AssertionError("stub");
    }

    public Optional<BlockPos> getPositionInDimension(ResourceKey<Level> dimension) {
        throw new AssertionError("stub");
    }
}
