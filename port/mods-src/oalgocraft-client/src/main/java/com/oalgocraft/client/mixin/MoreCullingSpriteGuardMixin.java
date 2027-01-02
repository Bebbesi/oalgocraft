package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.mojang.blaze3d.platform.NativeImage;
import com.oalgocraft.client.render.MoreCullingSpriteGuardHelper;
import java.util.List;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.Coerce;

/**
 * Guards MoreCulling's {@code SpriteUtils} pixel-scanning methods against closed/unallocated
 * {@link NativeImage} instances on {@code Chunk Render Task Executor} worker threads during live
 * resource reloads and on non-reader atlases whose CPU images were released.
 *
 * <p>Safe when MoreCulling is absent: marked {@link Pseudo}, gated by
 * {@link OalgoClientMixinPlugin}, and uses {@code require = 0} with {@link Coerce} for
 * {@code QuadBounds} parameters.
 */
@Pseudo
@Mixin(targets = "ca.fxco.moreculling.utils.SpriteUtils", remap = false)
public abstract class MoreCullingSpriteGuardMixin {
    @WrapMethod(
            method = "doesHaveTransparency(Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;)Z",
            remap = false,
            require = 0)
    private static boolean oalgocraft$guardSpriteTransparency(
            TextureAtlasSprite sprite, Operation<Boolean> original) {
        if (sprite == null) {
            return true;
        }
        TextureAtlasSprite target = sprite;
        if (MoreCullingSpriteGuardHelper.isSpriteImageClosed(sprite)) {
            TextureAtlasSprite live = MoreCullingSpriteGuardHelper.resolveOpenLiveSprite(sprite);
            if (live == null) {
                return MoreCullingSpriteGuardHelper.fallbackHasTransparency(sprite);
            }
            target = live;
        }
        try {
            return original.call(target);
        } catch (IllegalStateException ex) {
            if (target == sprite) {
                TextureAtlasSprite live = MoreCullingSpriteGuardHelper.resolveOpenLiveSprite(sprite);
                if (live != null) {
                    try {
                        return original.call(live);
                    } catch (IllegalStateException ignored) {
                        return MoreCullingSpriteGuardHelper.fallbackHasTransparency(sprite);
                    }
                }
            }
            return MoreCullingSpriteGuardHelper.fallbackHasTransparency(sprite);
        }
    }

    @WrapMethod(
            method = "doesHaveTransparency(Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;"
                    + "Lca/fxco/moreculling/api/data/QuadBounds;)Z",
            remap = false,
            require = 0)
    private static boolean oalgocraft$guardSpriteQuadTransparency(
            TextureAtlasSprite sprite, @Coerce Object bounds, Operation<Boolean> original) {
        if (sprite == null) {
            return true;
        }
        TextureAtlasSprite target = sprite;
        if (MoreCullingSpriteGuardHelper.isSpriteImageClosed(sprite)) {
            TextureAtlasSprite live =
                    MoreCullingSpriteGuardHelper.resolveOpenLiveSpriteMatchingDimensions(sprite);
            if (live == null) {
                return MoreCullingSpriteGuardHelper.fallbackHasTransparency(sprite);
            }
            target = live;
        }
        try {
            return original.call(target, bounds);
        } catch (IllegalStateException ex) {
            if (target == sprite) {
                TextureAtlasSprite live =
                        MoreCullingSpriteGuardHelper.resolveOpenLiveSpriteMatchingDimensions(sprite);
                if (live != null) {
                    try {
                        return original.call(live, bounds);
                    } catch (IllegalStateException ignored) {
                        return MoreCullingSpriteGuardHelper.fallbackHasTransparency(sprite);
                    }
                }
            }
            return MoreCullingSpriteGuardHelper.fallbackHasTransparency(sprite);
        }
    }

    @WrapMethod(
            method = "doesHaveTransparency(Lcom/mojang/blaze3d/platform/NativeImage;)Z",
            remap = false,
            require = 0)
    private static boolean oalgocraft$guardImageTransparency(
            NativeImage image, Operation<Boolean> original) {
        if (MoreCullingSpriteGuardHelper.isUnallocated(image)) {
            return true;
        }
        try {
            return original.call(image);
        } catch (IllegalStateException ex) {
            return true;
        }
    }

    @WrapMethod(
            method = "doesHaveTransparency(Lcom/mojang/blaze3d/platform/NativeImage;"
                    + "Lca/fxco/moreculling/api/data/QuadBounds;)Z",
            remap = false,
            require = 0)
    private static boolean oalgocraft$guardImageQuadTransparency(
            NativeImage image, @Coerce Object bounds, Operation<Boolean> original) {
        if (MoreCullingSpriteGuardHelper.isUnallocated(image)) {
            return true;
        }
        try {
            return original.call(image, bounds);
        } catch (IllegalStateException ex) {
            return true;
        }
    }

    @WrapMethod(
            method = "doesHaveTranslucency(Lcom/mojang/blaze3d/platform/NativeImage;Ljava/util/List;)Z",
            remap = false,
            require = 0)
    private static boolean oalgocraft$guardImageTranslucency(
            NativeImage image, List<NativeImage> orMatch, Operation<Boolean> original) {
        if (MoreCullingSpriteGuardHelper.isUnallocated(image)) {
            return true;
        }
        return original.call(image, orMatch);
    }

    @WrapMethod(
            method = "doesHaveTranslucency(Lcom/mojang/blaze3d/platform/NativeImage;"
                    + "Lca/fxco/moreculling/api/data/QuadBounds;Ljava/util/List;)Z",
            remap = false,
            require = 0)
    private static boolean oalgocraft$guardImageQuadTranslucency(
            NativeImage image,
            @Coerce Object bounds,
            List<NativeImage> orMatch,
            Operation<Boolean> original) {
        if (MoreCullingSpriteGuardHelper.isUnallocated(image)) {
            return true;
        }
        return original.call(image, bounds, orMatch);
    }

    @WrapMethod(
            method = "doesHaveTranslucency(Lcom/mojang/blaze3d/platform/NativeImage;Ljava/util/List;IIII)Z",
            remap = false,
            require = 0)
    private static boolean oalgocraft$guardImageRectTranslucency(
            NativeImage image,
            List<NativeImage> orMatch,
            int minX,
            int maxX,
            int minY,
            int maxY,
            Operation<Boolean> original) {
        if (MoreCullingSpriteGuardHelper.isUnallocated(image)) {
            return true;
        }
        List<NativeImage> safeOrMatch = MoreCullingSpriteGuardHelper.filterOpenImages(orMatch);
        try {
            return original.call(image, safeOrMatch, minX, maxX, minY, maxY);
        } catch (IllegalStateException ex) {
            return true;
        }
    }

    @WrapMethod(
            method = "printOpacity(Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;"
                    + "Lca/fxco/moreculling/api/data/QuadBounds;)V",
            remap = false,
            require = 0)
    private static void oalgocraft$guardPrintSpriteOpacity(
            TextureAtlasSprite sprite, @Coerce Object bounds, Operation<Void> original) {
        if (sprite == null || !MoreCullingSpriteGuardHelper.hasAnyOpenImage(sprite)) {
            return;
        }
        try {
            original.call(sprite, bounds);
        } catch (IllegalStateException ignored) {
            // Skip debug print when image closes concurrently.
        }
    }

    @WrapMethod(
            method = "printOpacity(Lcom/mojang/blaze3d/platform/NativeImage;"
                    + "Lca/fxco/moreculling/api/data/QuadBounds;)V",
            remap = false,
            require = 0)
    private static void oalgocraft$guardPrintImageOpacity(
            NativeImage image, @Coerce Object bounds, Operation<Void> original) {
        if (MoreCullingSpriteGuardHelper.isUnallocated(image)) {
            return;
        }
        try {
            original.call(image, bounds);
        } catch (IllegalStateException ignored) {
            // Skip debug print when image closes concurrently.
        }
    }
}
