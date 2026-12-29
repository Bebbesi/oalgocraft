package com.oalgocraft.createcontrol.mixin;

import com.oalgocraft.createcontrol.server.MachineOwners;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.chunk.LevelChunk;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(LevelChunk.class)
abstract class LevelChunkMixin {
    @Inject(method = "addAndRegisterBlockEntity", at = @At("TAIL"))
    private void createControl$recordPlacer(BlockEntity blockEntity, CallbackInfo ci) {
        MachineOwners.onBlockEntityAdded(blockEntity);
    }
}
