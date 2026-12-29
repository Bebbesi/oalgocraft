package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.client.render.DeferredSpriteCloseHelper;
import java.util.List;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Defers closing old {@link TextureAtlasSprite} CPU image buffers during live in-world resource
 * reloads while letting {@link TextureAtlas#clearTextureData()} immediately free all GPU
 * resources ({@code mipViews}, {@code TextureResources}, {@code animatedTexturesStates},
 * {@code spriteUbos}).
 */
@Mixin(TextureAtlas.class)
public abstract class TextureAtlasDeferredCloseMixin {
    @Shadow
    private List<TextureAtlasSprite> sprites;

    @WrapOperation(
            method = "upload(Lnet/minecraft/client/renderer/texture/SpriteLoader$Preparations;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/texture/TextureAtlas;clearTextureData()V"))
    private void oalgocraft$deferOldSpriteCloseOnUpload(TextureAtlas instance, Operation<Void> original) {
        List<TextureAtlasSprite> oldSprites = this.sprites;
        if (DeferredSpriteCloseHelper.deferIfReloading(oldSprites, DeferredSpriteCloseHelper.isReloadingInWorld())) {
            this.sprites = List.of();
        }
        original.call(instance);
    }
}
