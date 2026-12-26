package com.oalgocraft.mind.guard.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes MC 26.4 {@link PoseStack}'s internal {@code lastIndex} depth cursor so
 * {@link BlockEntityRendererGuardMixin} can unwind leaked {@code pushPose()} frames
 * without allocating on the normal render path.
 */
@Mixin(PoseStack.class)
public interface PoseStackAccessor {
    @Accessor("lastIndex")
    int oalgomind$getLastIndex();
}
