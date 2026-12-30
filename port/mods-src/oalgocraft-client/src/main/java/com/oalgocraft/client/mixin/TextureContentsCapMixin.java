package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.RuntimeTextureCap;
import net.minecraft.client.renderer.texture.TextureContents;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceProvider;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Applies {@link RuntimeTextureCap}'s generic standalone texture cap (default {@code <= 1024px})
 * to sky, moon, sun, title parallax, scope overlay, and other oversized textures loaded through
 * {@link TextureContents#load}, safely skipping fonts, GUI icons/sprites, colormaps, maps, and logos.
 */
@Mixin(TextureContents.class)
public abstract class TextureContentsCapMixin {
    @Inject(
            method = "load(Lnet/minecraft/server/packs/resources/ResourceProvider;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/client/renderer/texture/TextureContents;",
            at = @At("RETURN"),
            cancellable = true)
    private static void oalgocraft$capStandaloneTexture(
            ResourceProvider resourceProvider,
            Identifier location,
            CallbackInfoReturnable<TextureContents> cir) {
        TextureContents loaded = cir.getReturnValue();
        TextureContents capped = RuntimeTextureCap.capStandaloneTextureIfNeeded(location, loaded);
        if (capped != loaded) {
            cir.setReturnValue(capped);
        }
    }
}
