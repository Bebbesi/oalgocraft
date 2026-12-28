package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/** Exposes {@link PoseStack}'s current stack depth index for O(1) leak detection. */
@Mixin(PoseStack.class)
public interface PoseStackAccessor {
    @Accessor("lastIndex")
    int oalgo$getLastIndex();
}
