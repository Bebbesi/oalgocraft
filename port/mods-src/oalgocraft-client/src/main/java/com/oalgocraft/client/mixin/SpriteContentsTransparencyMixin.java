package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.blaze3d.platform.NativeImage;
import com.mojang.blaze3d.platform.Transparency;
import com.oalgocraft.client.render.SpriteContentsTransparencyHelper;
import net.minecraft.client.renderer.texture.SpriteContents;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Prevents {@code IllegalStateException: Image is not allocated.} when lazy-baked models
 * (such as Mekanism {@code RobitSkinManager.bake()} or mods baking across an F3+T reload)
 * call {@link SpriteContents#computeTransparency(float, float, float, float)} after
 * {@code originalImage} has been closed.
 */
@Mixin(SpriteContents.class)
public abstract class SpriteContentsTransparencyMixin {
    @Shadow
    @Final
    private NativeImage originalImage;

    @Shadow
    @Final
    private Transparency transparency;

    @Unique
    private volatile Transparency oalgocraft$cachedTransparency;

    @Inject(method = "close()V", at = @At("HEAD"))
    private void oalgocraft$cacheTransparencyBeforeClose(CallbackInfo ci) {
        this.oalgocraft$cachedTransparency = SpriteContentsTransparencyHelper.captureBeforeClose(
                this.oalgocraft$cachedTransparency, this.transparency, this.originalImage);
    }

    @Inject(
            method = "computeTransparency(FFFF)Lcom/mojang/blaze3d/platform/Transparency;",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$returnCachedTransparencyWhenClosed(
            float u0, float v0, float u1, float v1, CallbackInfoReturnable<Transparency> cir) {
        if (SpriteContentsTransparencyHelper.isUnallocated(this.originalImage)) {
            cir.setReturnValue(SpriteContentsTransparencyHelper.resolveFallback(
                    this.oalgocraft$cachedTransparency, this.transparency));
        }
    }

    @WrapOperation(
            method = "computeTransparency(FFFF)Lcom/mojang/blaze3d/platform/Transparency;",
            at = @At(
                    value = "INVOKE",
                    target = "Lcom/mojang/blaze3d/platform/NativeImage;computeTransparency(IIII)Lcom/mojang/blaze3d/platform/Transparency;"))
    private Transparency oalgocraft$guardConcurrentClose(
            NativeImage image, int x0, int y0, int x1, int y1, Operation<Transparency> original) {
        if (SpriteContentsTransparencyHelper.isUnallocated(image)) {
            return SpriteContentsTransparencyHelper.resolveFallback(
                    this.oalgocraft$cachedTransparency, this.transparency);
        }
        try {
            return original.call(image, x0, y0, x1, y1);
        } catch (IllegalStateException ex) {
            if (SpriteContentsTransparencyHelper.isUnallocated(image)) {
                return SpriteContentsTransparencyHelper.resolveFallback(
                        this.oalgocraft$cachedTransparency, this.transparency);
            }
            throw ex;
        }
    }
}
