package com.oalgocraft.client.mixin;

import net.minecraft.client.renderer.texture.Stitcher;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Mutable;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Eliminates MC 26.4 Stitcher's unintended {@code 1 << 0 = 1 px/side} padding on non-mipmapped
 * atlases ({@code mipLevel == 0}: {@code items.png}, {@code particles.png}, {@code gui.png}).
 *
 * <p>Padding is only needed to prevent cross-tile bleed when mipmaps or anisotropic filtering are active.
 * On unmipmapped atlases, adding +2 px to every 16x16 sprite inflates area by +27%, pushing
 * {@code items.png} from 4096x4096 (64 MiB) to 8192x4096 (128 MiB) and {@code gui.png}/{@code particles.png}
 * from 2048x2048 (16 MiB) to 4096x2048 (32 MiB).
 */
@Mixin(Stitcher.class)
public abstract class StitcherMixin {
    @Unique
    private static final boolean OALGOCRAFT$ATLAS_OPT_ENABLED =
            Boolean.parseBoolean(System.getProperty("oalgocraft.perf.atlas_padding", "true"));

    @Shadow
    @Final
    @Mutable
    private int padding;

    @Inject(method = "<init>(IIII)V", at = @At("RETURN"))
    private void oalgocraft$zeroPaddingForUnmipmappedAtlas(
            int maxWidth, int maxHeight, int mipLevel, int maxAnisotropyBit, CallbackInfo ci) {
        if (OALGOCRAFT$ATLAS_OPT_ENABLED && mipLevel <= 0) {
            this.padding = 0;
        }
    }
}
