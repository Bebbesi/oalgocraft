package com.simibubi.create.api.boiler;

import com.simibubi.create.api.registry.SimpleRegistry;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

@FunctionalInterface
public interface BoilerHeater {
    BoilerHeater BLAZE_BURNER = null;
    SimpleRegistry<Block, BoilerHeater> REGISTRY = null;

    float getHeat(Level level, BlockPos pos, BlockState state);
}
