package com.simibubi.create.content.kinetics.mechanicalArm;

import net.minecraft.core.BlockPos;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;

public class ArmInteractionPoint {
    public ArmInteractionPoint(ArmInteractionPointType type, Level level, BlockPos pos, BlockState state) {
    }

    public void cycleMode() {
        throw new UnsupportedOperationException("stub");
    }

    public ItemStack extract(ArmBlockEntity arm, int slot, int amount, boolean simulate) {
        throw new UnsupportedOperationException("stub");
    }

    public int getSlotCount(ArmBlockEntity arm) {
        throw new UnsupportedOperationException("stub");
    }
}
