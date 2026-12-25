package com.oalgocraft.core.mixin;

import com.oalgocraft.core.compat.LegacyInterpolation;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.InterpolationHandler;
import net.minecraft.world.entity.LinearInterpolationHandler;
import net.neoforged.neoforge.attachment.AttachmentType;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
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

    /**
     * Suppresses attachment sync packets once the entity has been removed from the level
     * (e.g. a dead player past {@code deathTime >= 20} whose client entity is already gone),
     * while leaving {@code !isAlive()} entities with {@code !isRemoved()} intact for death-tick
     * updates and still letting {@code AttachmentHolder.setData} update server-side state.
     */
    @Inject(
            method = "syncData(Lnet/neoforged/neoforge/attachment/AttachmentType;)V",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgocraft$skipSyncDataWhenRemoved(AttachmentType<?> type, CallbackInfo ci) {
        if (((Entity) (Object) this).isRemoved()) {
            ci.cancel();
        }
    }

    /**
     * Gives vehicles and projectiles of ported mods the smooth movement they used to do in {@code lerpTo}.
     * Entities with a handler of their own override this method and are not affected.
     */
    @Inject(method = "createInterpolationHandler", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$smoothLegacyEntities(CallbackInfoReturnable<InterpolationHandler> cir) {
        if (LegacyInterpolation.overridesLerpTo(this.getClass())) {
            cir.setReturnValue(LinearInterpolationHandler.create((Entity) (Object) this));
        }
    }
}
