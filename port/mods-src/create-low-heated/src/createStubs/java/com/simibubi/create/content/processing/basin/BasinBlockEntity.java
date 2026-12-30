package com.simibubi.create.content.processing.basin;

import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockState;

public class BasinBlockEntity extends BlockEntity {
    public BasinBlockEntity(BlockEntityType<?> type, BlockPos pos, BlockState state) {
        super(type, pos, state);
    }

    public void notifyChangeOfContents() {
        throw new UnsupportedOperationException("stub");
    }
}
