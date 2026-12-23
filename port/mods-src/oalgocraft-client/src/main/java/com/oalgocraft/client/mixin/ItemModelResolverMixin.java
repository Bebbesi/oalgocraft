package com.oalgocraft.client.mixin;

import net.minecraft.client.renderer.item.ItemModelResolver;
import net.minecraft.client.renderer.item.ItemStackRenderState;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemDisplayContext;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Pack-wide MC 26.4 guard for direct {@link ItemModelResolver#updateForLiving}
 * callers passing a client-side dummy/preview {@link LivingEntity} whose entity
 * ID is still unassigned ({@code 0}).
 */
@Mixin(ItemModelResolver.class)
public abstract class ItemModelResolverMixin {
    @Inject(method = "updateForLiving", at = @At("HEAD"))
    private void oalgo$ensureLivingEntityHasId(
            ItemStackRenderState state,
            ItemStack stack,
            ItemDisplayContext displayContext,
            LivingEntity entity,
            CallbackInfo ci) {
        if (entity != null && ((EntityIdAccessor) entity).oalgo$getRawId() == 0) {
            entity.setId(-1);
        }
    }
}
