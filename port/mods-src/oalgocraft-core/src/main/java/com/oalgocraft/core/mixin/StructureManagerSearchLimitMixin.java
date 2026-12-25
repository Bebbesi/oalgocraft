package com.oalgocraft.core.mixin;

import com.oalgocraft.core.worldgen.locate.StructureSearchLimit;
import net.minecraft.world.level.StructureManager;
import net.minecraft.world.level.levelgen.structure.StructureCheckResult;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Every structure search asks this method about each place. Without time left, the answer is no. */
@Mixin(StructureManager.class)
public abstract class StructureManagerSearchLimitMixin {
    @Inject(method = "checkStructurePresence", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$endSearch(CallbackInfoReturnable<StructureCheckResult> cir) {
        if (StructureSearchLimit.isOver()) cir.setReturnValue(StructureCheckResult.START_NOT_PRESENT);
    }
}
