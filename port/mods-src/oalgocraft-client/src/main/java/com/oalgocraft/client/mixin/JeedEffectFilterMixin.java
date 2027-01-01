package com.oalgocraft.client.mixin;

import com.oalgocraft.client.jei.JeedEffectFilter;
import java.util.List;
import net.minecraft.core.Holder;
import net.minecraft.world.effect.MobEffect;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Filters JEED's {@code Jeed.getEffectList()} return value so internal technical timers
 * and mob effects missing a GUI atlas sprite cannot appear as purple/black checkerboards in JEI.
 */
@Pseudo
@Mixin(targets = "net.mehvahdjukaar.jeed.Jeed", remap = false)
public abstract class JeedEffectFilterMixin {
    @Inject(method = "getEffectList", at = @At("RETURN"), cancellable = true, remap = false, require = 0)
    private static void oalgo$filterMissingOrTechnicalEffects(
            CallbackInfoReturnable<List<Holder.Reference<MobEffect>>> cir) {
        List<Holder.Reference<MobEffect>> original = cir.getReturnValue();
        List<Holder.Reference<MobEffect>> filtered = JeedEffectFilter.filterEffects(original);
        if (filtered != original) {
            cir.setReturnValue(filtered);
        }
    }
}
