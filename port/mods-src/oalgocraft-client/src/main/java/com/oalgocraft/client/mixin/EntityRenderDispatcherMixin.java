package com.oalgocraft.client.mixin;

import net.minecraft.client.renderer.entity.EntityRenderDispatcher;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.world.entity.Entity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Pack-wide MC 26.4 guard for client-side display/preview entities (spawners,
 * pedestals, jars, JEI previews, etc.) created without calling {@code setId(...)}.
 *
 * <p>In MC 26.4, {@link Entity#getId()} throws {@code IllegalStateException}
 * ("Tried to access entity ID before ID assignment") when {@code id == 0}.
 * Assigning vanilla's {@code BaseSpawner.SPAWNER_ENTITY_ID} sentinel ({@code -1})
 * before render-state extraction prevents client CTDs across all mods.
 */
@Mixin(EntityRenderDispatcher.class)
public abstract class EntityRenderDispatcherMixin {
    @Inject(method = "extractEntity", at = @At("HEAD"))
    private <E extends Entity> void oalgo$ensureDisplayEntityHasId(
            E entity, float partialTick, CallbackInfoReturnable<EntityRenderState> cir) {
        if (entity != null && ((EntityIdAccessor) entity).oalgo$getRawId() == 0) {
            entity.setId(-1);
        }
    }
}
