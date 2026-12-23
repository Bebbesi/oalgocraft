package com.oalgocraft.core.mixin.client;

import com.mojang.blaze3d.vertex.PoseStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Alex's Caves: {@code translateToHead} pops a {@link PoseStack} it created and never pushed. MC 26.4 throws on that,
 * so the client crashed as soon as a Teletor holding a weapon was in view. The stack is thrown away right after, so
 * the pop can be skipped.
 */
@Pseudo
@Mixin(targets = "com.github.alexmodguy.alexscaves.client.model.TeletorModel")
public abstract class TeletorModelMixin {
    @Redirect(method = "translateToHead",
            at = @At(value = "INVOKE", target = "Lcom/mojang/blaze3d/vertex/PoseStack;popPose()V"))
    private void oalgocraft$skipUnmatchedPop(PoseStack localStack) {
    }
}
