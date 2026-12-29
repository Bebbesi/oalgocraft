package com.simibubi.create.content.kinetics.belt;

import com.simibubi.create.content.kinetics.base.KineticBlockEntity;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockState;

public class BeltBlockEntity extends KineticBlockEntity {
    public BeltBlockEntity(BlockEntityType<?> type, BlockPos pos, BlockState state) {
        super(type, pos, state);
    }

    public BeltBlockEntity getControllerBE() {
        throw new AssertionError("stub");
    }

    public boolean isController() {
        throw new AssertionError("stub");
    }
}
