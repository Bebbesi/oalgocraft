package com.oalgocraft.core.mixin;

import com.oalgocraft.core.perf.ValueInterner;
import net.minecraft.world.level.biome.Climate;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Deduplicates immutable {@link Climate.Parameter} records across modded biome slices (collapsing
 * ~900K duplicate records down to a few thousand canonical instances).
 */
@Mixin(Climate.Parameter.class)
public abstract class ClimateParameterMixin {
    @Inject(
            method = "span(FF)Lnet/minecraft/world/level/biome/Climate$Parameter;",
            at = @At("RETURN"),
            cancellable = true)
    private static void oalgocraft$internSpanFloat(
            float min, float max, CallbackInfoReturnable<Climate.Parameter> cir) {
        Climate.Parameter p = cir.getReturnValue();
        Climate.Parameter canonical = ValueInterner.internClimateParameter(p);
        if (canonical != p) {
            cir.setReturnValue(canonical);
        }
    }

    @Inject(
            method = "span(Lnet/minecraft/world/level/biome/Climate$Parameter;Lnet/minecraft/world/level/biome/Climate$Parameter;)Lnet/minecraft/world/level/biome/Climate$Parameter;",
            at = @At("RETURN"),
            cancellable = true)
    private static void oalgocraft$internSpanPair(
            Climate.Parameter min, Climate.Parameter max, CallbackInfoReturnable<Climate.Parameter> cir) {
        Climate.Parameter p = cir.getReturnValue();
        Climate.Parameter canonical = ValueInterner.internClimateParameter(p);
        if (canonical != p) {
            cir.setReturnValue(canonical);
        }
    }

    @Inject(
            method = "span(Lnet/minecraft/world/level/biome/Climate$Parameter;)Lnet/minecraft/world/level/biome/Climate$Parameter;",
            at = @At("RETURN"),
            cancellable = true)
    private void oalgocraft$internSpanInstance(
            Climate.Parameter other, CallbackInfoReturnable<Climate.Parameter> cir) {
        Climate.Parameter p = cir.getReturnValue();
        Climate.Parameter canonical = ValueInterner.internClimateParameter(p);
        if (canonical != p) {
            cir.setReturnValue(canonical);
        }
    }
}
