package earth.terrarium.adastra.common.blockentities;

import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockState;

/** Compile-only stub of a class in Ad Astra. */
public class GlobeBlockEntity extends BlockEntity {
    public GlobeBlockEntity(BlockEntityType<?> type, BlockPos pos, BlockState state) {
        super(type, pos, state);
    }

    public float yRot() {
        throw new UnsupportedOperationException();
    }

    public float lastYRot() {
        throw new UnsupportedOperationException();
    }
}
