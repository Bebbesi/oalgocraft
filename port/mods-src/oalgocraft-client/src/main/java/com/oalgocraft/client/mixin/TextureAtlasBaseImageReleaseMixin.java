package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.AtlasBaseImageReleaser;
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
 * Releases post-upload CPU-side base {@code NativeImage} buffers for an explicit allowlist of
 * verified non-reader atlases (such as {@code gui.png}, {@code particles.png},
 * {@code shield_patterns.png}, {@code chest.png}, and {@code draconicevolution:gui.png}) after
 * {@link TextureAtlas#upload} finishes GPU transfer and fires {@code TextureAtlasStitchedEvent}.
 *
 * <p>{@code blocks.png}, {@code items.png}, and {@code paintings.png} are strictly untouched.
 */
@Mixin(value = TextureAtlas.class, priority = 1100)
public abstract class TextureAtlasBaseImageReleaseMixin {
    @Shadow
    @Final
    private Identifier location;

    @Shadow
    private List<TextureAtlasSprite> sprites;

    @Inject(
            method = "upload(Lnet/minecraft/client/renderer/texture/SpriteLoader$Preparations;)V",
            at = @At("RETURN"))
    private void oalgocraft$releaseAllowlistedAtlasBaseImages(
            SpriteLoader.Preparations preparations, CallbackInfo ci) {
        AtlasBaseImageReleaser.releaseBaseImagesAfterUpload(this.location, this.sprites);
    }
}
