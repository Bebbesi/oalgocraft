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
 * Wraps the {@code SpriteOpacity} methods mixed onto {@link TextureAtlasSprite} by MoreCulling's
 * {@code TextureAtlasSprite_opacityMixin} (default priority 1000) at priority 1100.
 *
 * <p>When a stale pre-reload sprite's CPU {@link NativeImage} is closed, retries once against the
 * live atlas sprite (preserving exact per-{@code QuadBounds} culling accuracy during F3+T reloads)
 * and falls back in O(1) to {@code SpriteContents.transparency()} (or conservative {@code true})
 * when the image is unavailable (e.g., non-reader atlases released by
 * {@link com.oalgocraft.client.render.AtlasBaseImageReleaser}).
 *
 * <p>Safe when MoreCulling is absent: gated by {@link OalgoClientMixinPlugin} on
 * {@code ca.fxco.moreculling.utils.SpriteUtils} and {@code ca.fxco.moreculling.api.sprite.SpriteOpacity}.
 */
@Pseudo
@Mixin(value = TextureAtlasSprite.class, priority = 1100)
public abstract class MoreCullingTextureAtlasSpriteGuardMixin {
    @WrapMethod(
            method = "moreculling$getUnmipmappedImage()Lcom/mojang/blaze3d/platform/NativeImage;",
            remap = false,
            require = 0)
    private NativeImage oalgocraft$preferLiveUnmipmappedImage(Operation<NativeImage> original) {
        NativeImage image = original.call();
        if (MoreCullingSpriteGuardHelper.isUnallocated(image)) {
            NativeImage live = MoreCullingSpriteGuardHelper.resolveOpenLiveImage(
                    (TextureAtlasSprite) (Object) this);
            if (live != null) {
                return live;
            }
        }
        return image;
    }

    @WrapMethod(method = "moreculling$hasTransparency()Z", remap = false, require = 0)
    private boolean oalgocraft$guardHasTransparency(Operation<Boolean> original) {
        TextureAtlasSprite self = (TextureAtlasSprite) (Object) this;
        if (!MoreCullingSpriteGuardHelper.hasAnyOpenImage(self)) {
            return MoreCullingSpriteGuardHelper.fallbackHasTransparency(self);
        }
        try {
            return original.call();
        } catch (IllegalStateException ex) {
            return MoreCullingSpriteGuardHelper.fallbackHasTransparency(self);
        }
    }

    @WrapMethod(
            method = "moreculling$hasTransparency(Lca/fxco/moreculling/api/data/QuadBounds;)Z",
            remap = false,
            require = 0)
    private boolean oalgocraft$guardHasTransparencyQuad(
            @Coerce Object bounds, Operation<Boolean> original) {
        TextureAtlasSprite self = (TextureAtlasSprite) (Object) this;
        if (!MoreCullingSpriteGuardHelper.hasAnyOpenImage(self)) {
            return MoreCullingSpriteGuardHelper.fallbackHasTransparency(self);
        }
        try {
            return original.call(bounds);
        } catch (IllegalStateException ex) {
            return MoreCullingSpriteGuardHelper.fallbackHasTransparency(self);
        }
    }

    @WrapMethod(
            method = "moreculling$hasTranslucency(Ljava/util/List;)Z",
            remap = false,
            require = 0)
    private boolean oalgocraft$guardHasTranslucency(
            List<NativeImage> toMatch, Operation<Boolean> original) {
        TextureAtlasSprite self = (TextureAtlasSprite) (Object) this;
        if (!MoreCullingSpriteGuardHelper.hasAnyOpenImage(self)) {
            return MoreCullingSpriteGuardHelper.fallbackHasTranslucency(self);
        }
        try {
            return original.call(toMatch);
        } catch (IllegalStateException ex) {
            return MoreCullingSpriteGuardHelper.fallbackHasTranslucency(self);
        }
    }

    @WrapMethod(
            method = "moreculling$hasTranslucency(Lca/fxco/moreculling/api/data/QuadBounds;Ljava/util/List;)Z",
            remap = false,
            require = 0)
    private boolean oalgocraft$guardHasTranslucencyQuad(
            @Coerce Object bounds, List<NativeImage> toMatch, Operation<Boolean> original) {
        TextureAtlasSprite self = (TextureAtlasSprite) (Object) this;
        if (!MoreCullingSpriteGuardHelper.hasAnyOpenImage(self)) {
            return MoreCullingSpriteGuardHelper.fallbackHasTranslucency(self);
        }
        try {
            return original.call(bounds, toMatch);
        } catch (IllegalStateException ex) {
            return MoreCullingSpriteGuardHelper.fallbackHasTranslucency(self);
        }
    }
}
