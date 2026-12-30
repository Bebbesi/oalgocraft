package com.simibubi.create.content.kinetics.mechanicalArm;

import net.minecraft.core.BlockPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;

public abstract class ArmInteractionPointType {
    public abstract boolean canCreatePoint(Level level, BlockPos pos, BlockState state);

    public abstract ArmInteractionPoint createPoint(Level level, BlockPos pos, BlockState state);
}
