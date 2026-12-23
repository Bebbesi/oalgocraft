package com.oalgocraft.core.mixin;

import com.oalgocraft.core.perf.ValueInterner;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Deduplicates identical immutable {@link AttributeSupplier} tables across entity types.
 */
@Mixin(AttributeSupplier.Builder.class)
public abstract class AttributeSupplierBuilderMixin {
    @Inject(method = "build", at = @At("RETURN"), cancellable = true)
    private void oalgocraft$internAttributeSupplier(CallbackInfoReturnable<AttributeSupplier> cir) {
        AttributeSupplier supplier = cir.getReturnValue();
        if (supplier == null) {
            return;
        }
        AttributeSupplier canonical = ValueInterner.internAttributeSupplier(
                supplier, ((AttributeSupplierAccessor) supplier).oalgocraft$getInstances());
        if (canonical != supplier) {
            cir.setReturnValue(canonical);
        }
    }
}
