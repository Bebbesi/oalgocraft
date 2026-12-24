package com.oalgocraft.core.client;

import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.Stitcher;

/**
 * Lightweight {@link Stitcher} subclass backed by a cached atlas layout.
 *
 * <p>Replays precomputed sprite placements in {@link #gatherSprites} in O(N) without running
 * bin-packing, allowing {@code SpriteLoader.getStitchedSprites} to run cleanly to its real
 * {@code RETURN} so mod hooks such as Fusion's {@code TextureCreationHandler.afterLoadSprites}
 * execute identically to a vanilla stitch.</p>
 */
public final class CachedLayoutStitcher extends Stitcher<SpriteContents> {
    private final int cachedWidth;
    private final int cachedHeight;
    private final int cachedPadding;
    private final SpriteContents[] sprites;
    private final int[] xs;
    private final int[] ys;

    public CachedLayoutStitcher(
            int atlasWidth,
            int atlasHeight,
            int mipLevel,
            int anisotropyBit,
            int padding,
            SpriteContents[] sprites,
            int[] xs,
            int[] ys
    ) {
        super(atlasWidth, atlasHeight, mipLevel, anisotropyBit);
        this.cachedWidth = atlasWidth;
        this.cachedHeight = atlasHeight;
        this.cachedPadding = padding;
        this.sprites = sprites;
        this.xs = xs;
        this.ys = ys;
    }

    @Override
    public int getWidth() {
        return this.cachedWidth;
    }

    @Override
    public int getHeight() {
        return this.cachedHeight;
    }

    @Override
    public void gatherSprites(Stitcher.SpriteLoader<SpriteContents> loader) {
        for (int i = 0; i < this.sprites.length; i++) {
            loader.load(this.sprites[i], this.xs[i], this.ys[i], this.cachedPadding);
        }
    }
}
