package zeh.createlowheated;

import com.simibubi.create.content.kinetics.mechanicalArm.AllArmInteractionPointTypes;
import com.simibubi.create.content.kinetics.mechanicalArm.ArmBlockEntity;
import com.simibubi.create.content.kinetics.mechanicalArm.ArmInteractionPoint;
import com.simibubi.create.content.kinetics.mechanicalArm.ArmInteractionPointType;
import net.minecraft.core.BlockPos;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;

/** Lets Mechanical Arms deposit fuel into the burner without ever extracting unburned fuel. */
final class BasicBurnerArmPoint extends ArmInteractionPointType {
    @Override
    public boolean canCreatePoint(Level level, BlockPos pos, BlockState state) {
        return state.is(CreateLowHeated.BASIC_BURNER);
    }

    @Override
    public ArmInteractionPoint createPoint(Level level, BlockPos pos, BlockState state) {
        return new BasicBurnerDepositPoint(this, level, pos, state);
    }

    static final class BasicBurnerDepositPoint extends AllArmInteractionPointTypes.DepositOnlyArmInteractionPoint {
        BasicBurnerDepositPoint(ArmInteractionPointType type, Level level, BlockPos pos, BlockState state) {
            super(type, level, pos, state);
        }

        @Override
        public void cycleMode() {
            // Deposit-only: never switch to TAKE mode.
        }

        @Override
        public ItemStack extract(ArmBlockEntity arm, int slot, int amount, boolean simulate) {
            return ItemStack.EMPTY;
        }

        @Override
        public int getSlotCount(ArmBlockEntity arm) {
            return 0;
        }
    }
}
