package com.oalgocraft.core.mixin.client;

import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes {@link TextureAtlasSprite#padding} so {@link AtlasStitchCacheMixin} persists the
 * exact post-stitch sprite padding produced by {@code Stitcher} (including mod overrides such
 * as {@code oalgocraft-client}'s zero-padding optimization on {@code mipLevel == 0} atlases).
 */
@Mixin(TextureAtlasSprite.class)
public interface TextureAtlasSpritePaddingAccessor {
    @Accessor("padding")
    int oalgo$getPadding();
}
