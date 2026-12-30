package com.oalgocraft.createcontrol.mixin;

import com.oalgocraft.createcontrol.server.TickSampler;
import com.simibubi.create.content.contraptions.AbstractContraptionEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Measures contraptions. NeoForge's entity tick event would miss the ones on a minecart: it skips passengers. */
@Mixin(AbstractContraptionEntity.class)
abstract class AbstractContraptionEntityMixin {
    @Unique
    private long createControl$start;

    @Inject(method = "tick", at = @At("HEAD"))
    private void createControl$begin(CallbackInfo ci) {
        if (!TickSampler.INSTANCE.isActive()) {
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
            TickSampler.INSTANCE.end(this, start);
        }
    }
}
