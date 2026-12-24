package com.oalgocraft.core.mixin.client;

import com.mojang.blaze3d.platform.NativeImage;
import net.minecraft.client.renderer.texture.SpriteContents;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes {@link SpriteContents#originalImage} so mipmap clamping can inspect the actual
 * backing {@link NativeImage} dimensions in addition to {@link SpriteContents#width()} /
 * {@link SpriteContents#height()} (e.g. mod dummy sprites with 16x16 frame size backed by 1x1 image).
 */
@Mixin(SpriteContents.class)
public interface SpriteContentsOriginalImageAccessor {
    @Accessor("originalImage")
    NativeImage oalgo$getOriginalImage();
}
