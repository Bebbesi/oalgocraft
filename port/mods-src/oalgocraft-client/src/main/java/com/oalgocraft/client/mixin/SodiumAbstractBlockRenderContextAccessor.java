package com.oalgocraft.client.mixin;

import net.minecraft.client.renderer.block.BlockAndTintGetter;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes the chunk meshing {@link BlockAndTintGetter} stored on Sodium's
 * {@code AbstractBlockRenderContext} without using {@code @Shadow} on an inherited field.
 */
@Pseudo
@Mixin(targets = "net.caffeinemc.mods.sodium.client.render.model.AbstractBlockRenderContext")
public interface SodiumAbstractBlockRenderContextAccessor {
    @Accessor(value = "level", remap = false)
    BlockAndTintGetter oalgo$getLevel();
}
