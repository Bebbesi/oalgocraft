package earth.terrarium.adastra.common.blockentities.flag;

import earth.terrarium.adastra.common.blockentities.flag.content.FlagContent;
import net.minecraft.core.BlockPos;
import net.minecraft.world.item.component.ResolvableProfile;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockState;

/** Compile-only stub of a class in Ad Astra. */
public class FlagBlockEntity extends BlockEntity {
    public FlagBlockEntity(BlockEntityType<?> type, BlockPos pos, BlockState state) {
        super(type, pos, state);
    }

    public ResolvableProfile getOwner() {
        throw new UnsupportedOperationException();
    }

    public FlagContent getContent() {
        throw new UnsupportedOperationException();
    }
}
