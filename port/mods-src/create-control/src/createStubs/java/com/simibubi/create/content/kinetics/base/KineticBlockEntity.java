package com.simibubi.create.content.kinetics.base;

import com.simibubi.create.foundation.blockEntity.SmartBlockEntity;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockState;

public class KineticBlockEntity extends SmartBlockEntity {
    public KineticBlockEntity(BlockEntityType<?> type, BlockPos pos, BlockState state) {
        super(type, pos, state);
    }

    public float getSpeed() {
        throw new AssertionError("stub");
    }

    public float getTheoreticalSpeed() {
        throw new AssertionError("stub");
    }

    public float getGeneratedSpeed() {
        throw new AssertionError("stub");
    }

    public float calculateStressApplied() {
        throw new AssertionError("stub");
    }

    public float calculateAddedStressCapacity() {
        throw new AssertionError("stub");
    }
}
