package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.RuntimeTextureCap;
import java.util.List;
import net.minecraft.client.renderer.texture.SpriteLoader;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Releases CPU {@code NativeImage} mip buffers ({@code byMipLevel[1..n]}) immediately after
 * {@link TextureAtlas#upload} finishes transferring all mip levels to the GPU and firing
 * {@code TextureAtlasStitchedEvent}, while retaining {@code byMipLevel[0]} ({@code originalImage})
 * for downstream CPU pixel readers (Distant Horizons, FallingLeaves, JourneyMap, JEI, Jade).
 */
@Mixin(TextureAtlas.class)
public abstract class TextureAtlasMipReleaseMixin {
    @Shadow
    @Final
    private Identifier location;

    @Shadow
    private List<TextureAtlasSprite> sprites;

    @Inject(
            method = "upload(Lnet/minecraft/client/renderer/texture/SpriteLoader$Preparations;)V",
            at = @At("RETURN"))
    private void oalgocraft$releaseCpuMipBuffersAfterUpload(
            SpriteLoader.Preparations preparations, CallbackInfo ci) {
        RuntimeTextureCap.releaseSpriteMipBuffers(this.location, this.sprites);
    }
}
