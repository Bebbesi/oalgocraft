package com.oalgocraft.client.mixin;

import net.minecraft.world.entity.Entity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes the raw {@code Entity.id} field so client render guards can detect
 * unassigned dummy/display entities ({@code id == 0}) without triggering
 * {@link Entity#getId()}'s {@code IllegalStateException} in MC 26.4.
 */
@Mixin(Entity.class)
public interface EntityIdAccessor {
    @Accessor("id")
    int oalgo$getRawId();
}
