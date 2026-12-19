package com.oalgocraft.core.mixin;

import net.minecraft.world.entity.Entity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Prevents {@link Entity#equals(Object)} and {@link Entity#hashCode()} from calling
 * {@link Entity#getId()} while {@link #id} is still {@link Entity#INVALID_ENTITY_ID} ({@code 0}),
 * which in MC 26.4 throws {@link IllegalStateException} when removing unassigned client-side
 * multipart {@code PartEntity} instances or comparing freshly constructed entities.
 */
@Mixin(Entity.class)
public abstract class EntityMixin {
    @Shadow
    private int id;

    @Inject(method = "equals(Ljava/lang/Object;)Z", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$equalsBeforeIdAssignment(Object other, CallbackInfoReturnable<Boolean> cir) {
        if ((Object) this == other) {
            cir.setReturnValue(true);
            return;
        }
        if (!(other instanceof Entity)) {
            cir.setReturnValue(false);
            return;
        }
        if (this.id == Entity.INVALID_ENTITY_ID || ((EntityMixin) other).id == Entity.INVALID_ENTITY_ID) {
            cir.setReturnValue(false);
        }
    }

    @Inject(method = "hashCode()I", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$hashCodeBeforeIdAssignment(CallbackInfoReturnable<Integer> cir) {
        if (this.id == Entity.INVALID_ENTITY_ID) {
            cir.setReturnValue(System.identityHashCode(this));
        }
    }
}
