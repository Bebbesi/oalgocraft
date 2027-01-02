package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.vertex.BufferBuilder;
import com.oalgocraft.client.render.BufferBuilderMissingElementsHelper;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

/**
 * Fixes vanilla MC 26.4 {@code BufferBuilder.lambda$endLastVertex$0(int)} testing
 * {@code (this.elementsToFill & i) != 0} instead of {@code (this.elementsToFill & (1 << i)) != 0}
 * so {@code IllegalStateException("Missing elements in vertex: ...")} accurately lists missing
 * {@code UV1}, {@code UV2}, {@code UV3}, {@code Normal}, and {@code LineWidth} elements.
 */
@Mixin(BufferBuilder.class)
public abstract class BufferBuilderMissingElementsMixin {
    @ModifyVariable(
            method = "lambda$endLastVertex$0(I)Z",
            at = @At("HEAD"),
            argsOnly = true,
            ordinal = 0)
    private int oalgocraft$convertElementIndexToBitmask(int elementIndex) {
        return BufferBuilderMissingElementsHelper.elementBitMask(elementIndex);
    }
}
