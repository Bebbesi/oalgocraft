package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.client.render.DeferredSpriteCloseHelper;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import org.spongepowered.asm.mixin.Mixin;

/**
 * Guards Distant Horizons' {@code TextureAtlasSpriteWrapper.getPixelARGB} against reading a
 * freed {@code NativeImage} during live resource reloads by retrying against the live atlas sprite
 * (or returning {@code 0} cleanly instead of propagating {@link IllegalStateException} and baking
 * hot-pink LOD blocks).
 */
@Mixin(targets = "com.seibel.distanthorizons.common.wrappers.block.TextureAtlasSpriteWrapper", remap = false)
public abstract class DhSpritePixelGuardMixin {
    @WrapMethod(method = "getPixelARGB", remap = false)
    private static int oalgocraft$guardFreedSpritePixelRead(
            TextureAtlasSprite sprite, int frameIndex, int x, int y, Operation<Integer> original) {
        try {
            return original.call(sprite, frameIndex, x, y);
        } catch (IllegalStateException ex) {
            TextureAtlasSprite live = DeferredSpriteCloseHelper.resolveInBoundsLiveSprite(sprite, x, y);
            if (live == null) {
                return 0;
            }
            try {
                return original.call(live, frameIndex, x, y);
            } catch (RuntimeException ignored) {
                return 0;
            }
        }
    }
}
