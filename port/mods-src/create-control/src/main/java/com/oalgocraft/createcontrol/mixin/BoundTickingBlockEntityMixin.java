package com.oalgocraft.createcontrol.mixin;

import com.oalgocraft.createcontrol.server.MachineScanner;
import com.oalgocraft.createcontrol.server.TickSampler;
import net.minecraft.world.level.block.entity.BlockEntity;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Measures Create block entity ticks. Costs one boolean check while nobody has the screen open. */
@Mixin(targets = "net.minecraft.world.level.chunk.LevelChunk$BoundTickingBlockEntity")
abstract class BoundTickingBlockEntityMixin {
    @Shadow
    @Final
    private BlockEntity blockEntity;

    @Unique
    private long createControl$start;

    @Inject(method = "tick", at = @At("HEAD"))
    private void createControl$begin(CallbackInfo ci) {
        if (!TickSampler.INSTANCE.isActive() || !MachineScanner.isCreateMachine(this.blockEntity)) {
            this.createControl$start = 0L;
            return;
        }
        this.createControl$start = TickSampler.INSTANCE.begin();
    }

    @Inject(method = "tick", at = @At("RETURN"))
    private void createControl$end(CallbackInfo ci) {
        long start = this.createControl$start;
        if (start != 0L) {
            this.createControl$start = 0L;
            TickSampler.INSTANCE.end(this.blockEntity, start);
        }
    }
}
