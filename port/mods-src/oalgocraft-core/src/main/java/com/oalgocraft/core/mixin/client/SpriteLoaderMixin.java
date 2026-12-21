package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.ParallelMipmapRunner;
import net.minecraft.client.renderer.texture.SpriteLoader;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

import java.util.Map;

@Mixin(SpriteLoader.class)
public abstract class SpriteLoaderMixin {
    @Inject(method = "lambda$stitch$2(Ljava/util/Map;I)V", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$parallelMipmapGeneration(
            Map<Identifier, TextureAtlasSprite> sprites,
            int mipLevel,
            CallbackInfo ci
    ) {
        if (ParallelMipmapRunner.generateMipmaps(sprites, mipLevel)) {
            ci.cancel();
        }
    }
}
