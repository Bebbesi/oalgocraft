package com.oalgocraft.client.adastra;

import java.util.List;
import net.minecraft.client.renderer.block.dispatch.BlockStateModelPart;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.world.level.block.state.BlockState;

/** A block with a moving part. */
class PartsState extends BlockEntityRenderState {
    BlockState block;
    float movement;
    List<BlockStateModelPart> parts = List.of();
    List<BlockStateModelPart> moreParts = List.of();
}
