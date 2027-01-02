package com.oalgocraft.client.render;

import com.mojang.blaze3d.platform.NativeImage;
import com.mojang.blaze3d.platform.Transparency;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Function;
import java.util.function.Predicate;
import java.util.function.ToIntFunction;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;

/**
 * Pure helper backing {@link com.oalgocraft.client.mixin.MoreCullingSpriteGuardMixin} and
 * {@link com.oalgocraft.client.mixin.MoreCullingTextureAtlasSpriteGuardMixin}.
 *
 * <p>Implements a 3-tier recovery path whenever MoreCulling inspects a sprite whose CPU
 * {@link NativeImage} has been closed (either across a live F3+T resource reload on Sodium
 * {@code Chunk Render Task Executor} worker threads or on non-reader atlases freed by
 * {@link AtlasBaseImageReleaser}):
 * <ol>
 *   <li>Retry once against the live atlas sprite via {@link DeferredSpriteCloseHelper#resolveLiveSprite}.</li>
 *   <li>Fall back in O(1) to MC 26.4's precomputed {@link SpriteContents#transparency()} record
 *       ({@code !isOpaque()} for translucency, {@code hasTransparent()} for transparency).</li>
 *   <li>Fall back conservatively to {@code true} so MoreCulling never falsely culls a visible face.</li>
 * </ol>
 */
public final class MoreCullingSpriteGuardHelper {
    private MoreCullingSpriteGuardHelper() {}

    public static boolean isUnallocated(NativeImage image) {
        return image == null || image.isClosed();
    }

    public static boolean isSpriteImageClosed(TextureAtlasSprite sprite) {
        if (sprite == null) {
            return true;
        }
        SpriteContents contents = sprite.contents();
        return contents == null || isUnallocated(contents.getOriginalImage());
    }

    public static TextureAtlasSprite resolveOpenLiveSprite(TextureAtlasSprite staleSprite) {
        return resolveOpenLive(
                staleSprite,
                MoreCullingSpriteGuardHelper::safeLookupLiveSprite,
                sprite -> !isSpriteImageClosed(sprite));
    }

    public static TextureAtlasSprite resolveOpenLiveSpriteMatchingDimensions(
            TextureAtlasSprite staleSprite) {
        return resolveOpenLiveMatchingDimensions(
                staleSprite,
                MoreCullingSpriteGuardHelper::safeLookupLiveSprite,
                sprite -> !isSpriteImageClosed(sprite),
                sprite -> sprite.contents() != null ? sprite.contents().width() : -1,
                sprite -> sprite.contents() != null ? sprite.contents().height() : -1);
    }

    public static NativeImage resolveOpenLiveImage(TextureAtlasSprite staleSprite) {
        TextureAtlasSprite live = resolveOpenLiveSprite(staleSprite);
        if (live == null) {
            return null;
        }
        SpriteContents contents = live.contents();
        if (contents == null) {
            return null;
        }
        NativeImage image = contents.getOriginalImage();
        return isUnallocated(image) ? null : image;
    }

    public static boolean hasAnyOpenImage(TextureAtlasSprite sprite) {
        if (!isSpriteImageClosed(sprite)) {
            return true;
        }
        return resolveOpenLiveImage(sprite) != null;
    }

    public static boolean fallbackHasTranslucency(TextureAtlasSprite sprite) {
        Transparency liveTransparency = resolveLiveTransparency(sprite);
        Transparency ownTransparency = readTransparency(sprite);
        return resolveTranslucencyFallback(liveTransparency, ownTransparency);
    }

    public static boolean fallbackHasTransparency(TextureAtlasSprite sprite) {
        Transparency liveTransparency = resolveLiveTransparency(sprite);
        Transparency ownTransparency = readTransparency(sprite);
        return resolveTransparencyFallback(liveTransparency, ownTransparency);
    }

    /**
     * Filters out {@code null} or closed {@link NativeImage} entries from MoreCulling's
     * {@code orMatch} list without allocating when all entries are already open (or list is
     * {@code null}/empty).
     */
    public static List<NativeImage> filterOpenImages(List<NativeImage> images) {
        return filterOpen(images, img -> !isUnallocated(img));
    }

    private static TextureAtlasSprite safeLookupLiveSprite(TextureAtlasSprite staleSprite) {
        try {
            return DeferredSpriteCloseHelper.resolveLiveSprite(staleSprite);
        } catch (RuntimeException ignored) {
            return null;
        }
    }

    private static Transparency resolveLiveTransparency(TextureAtlasSprite staleSprite) {
        if (staleSprite == null) {
            return null;
        }
        TextureAtlasSprite live = safeLookupLiveSprite(staleSprite);
        if (live == null || live == staleSprite) {
            return null;
        }
        return readTransparency(live);
    }

    private static Transparency readTransparency(TextureAtlasSprite sprite) {
        if (sprite == null) {
            return null;
        }
        SpriteContents contents = sprite.contents();
        return contents != null ? contents.transparency() : null;
    }

    static boolean resolveTranslucencyFallback(
            Transparency liveTransparency, Transparency ownTransparency) {
        Transparency resolved = liveTransparency != null ? liveTransparency : ownTransparency;
        return resolved == null || !resolved.isOpaque();
    }

    static boolean resolveTransparencyFallback(
            Transparency liveTransparency, Transparency ownTransparency) {
        Transparency resolved = liveTransparency != null ? liveTransparency : ownTransparency;
        return resolved == null || resolved.hasTransparent();
    }

    static <T> T resolveOpenLive(
            T staleSprite, Function<T, T> liveLookup, Predicate<T> isOpen) {
        if (staleSprite == null || liveLookup == null || isOpen == null) {
            return null;
        }
        try {
            T live = liveLookup.apply(staleSprite);
            if (live == null || live == staleSprite) {
                return null;
            }
            return isOpen.test(live) ? live : null;
        } catch (RuntimeException ignored) {
            return null;
        }
    }

    static <T> T resolveOpenLiveMatchingDimensions(
            T staleSprite,
            Function<T, T> liveLookup,
            Predicate<T> isOpen,
            ToIntFunction<T> widthFn,
            ToIntFunction<T> heightFn) {
        T live = resolveOpenLive(staleSprite, liveLookup, isOpen);
        if (live == null) {
            return null;
        }
        int staleW = widthFn.applyAsInt(staleSprite);
        int staleH = heightFn.applyAsInt(staleSprite);
        int liveW = widthFn.applyAsInt(live);
        int liveH = heightFn.applyAsInt(live);
        if (staleW <= 0 || staleH <= 0 || liveW != staleW || liveH != staleH) {
            return null;
        }
        return live;
    }

    static <T> List<T> filterOpen(List<T> items, Predicate<T> isOpen) {
        if (items == null || items.isEmpty()) {
            return items;
        }
        List<T> filtered = null;
        for (int i = 0, n = items.size(); i < n; i++) {
            T item = items.get(i);
            boolean open = item != null && isOpen.test(item);
            if (!open) {
                if (filtered == null) {
                    filtered = new ArrayList<>(Math.max(0, n - 1));
                    for (int j = 0; j < i; j++) {
                        filtered.add(items.get(j));
                    }
                }
            } else if (filtered != null) {
                filtered.add(item);
            }
        }
        return filtered != null ? filtered : items;
    }
}
