package com.oalgocraft.createcontrol.server;

import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;

/** What a row stands for. Stays on the server; clients only know the row's id. */
public sealed interface MachineTarget {
    /** @param block checked again before deleting, in case something else was built there in the meantime */
    record OfBlock(ResourceKey<Level> dimension, BlockPos pos, Block block) implements MachineTarget {
    }

    record OfContraption(ResourceKey<Level> dimension, UUID entity) implements MachineTarget {
    }

    record OfTrain(UUID train) implements MachineTarget {
    }
}
