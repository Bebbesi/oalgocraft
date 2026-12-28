package com.oalgocraft.client.mixin;

import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.shapes.CollisionContext;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Typed access to {@link ClipContext}'s private shape/collision parameters so
 * {@link com.oalgocraft.client.sable.SableSubLevelClip} can project rays into Sable sublevel
 * coordinates without reflection.
 */
@Mixin(ClipContext.class)
public interface OalgoClipContextAccessor {
    @Accessor("block")
    ClipContext.Block oalgo$getBlock();

    @Accessor("fluid")
    ClipContext.Fluid oalgo$getFluid();

    @Accessor("collisionContext")
    CollisionContext oalgo$getCollisionContext();
}
