package com.simibubi.create.content.contraptions;

import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.levelgen.structure.templatesystem.StructureTemplate;

public abstract class Contraption {
    public Map<BlockPos, StructureTemplate.StructureBlockInfo> getBlocks() {
        throw new AssertionError("stub");
    }
}
