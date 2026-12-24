package com.oalgocraft.core.client;

import com.mojang.blaze3d.platform.NativeImage;
import com.oalgocraft.core.mixin.client.SpriteContentsOriginalImageAccessor;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.resources.Identifier;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ForkJoinTask;
import java.util.concurrent.RecursiveAction;
import java.util.function.IntConsumer;

/**
 * Parallelizes per-sprite CPU mipmap generation in {@code SpriteLoader.stitch()}.
 *
 * <p>In MC 26.4, {@code SpriteLoader} runs {@code map.values().forEach(s -> s.contents().increaseMipLevel(mip))}
 * on a single worker thread for all sprites in an atlas (25k+ sprites in {@code blocks.png-atlas}
 * at {@code mip=4}). {@code SpriteContents.increaseMipLevel} / {@code MipmapGenerator.generateMipLevels}
 * operates solely on each sprite's own {@code NativeImage[]} with zero shared mutable state, so
 * chunked ForkJoin work-stealing produces bit-identical mipmaps across all available cores.
 */
public final class ParallelMipmapRunner {
    static final int MIN_PARALLEL_SPRITES = 64;
    static final int MIN_CHUNK_SIZE = 16;

    private ParallelMipmapRunner() {
    }

    /**
     * Generates mipmaps for all sprites in parallel when the atlas is large enough to benefit.
     *
     * @return {@code true} if handled in parallel; {@code false} to let vanilla sequential loop run.
     */
    public static boolean generateMipmaps(Map<Identifier, TextureAtlasSprite> sprites, int mipLevel) {
        if (sprites == null || mipLevel <= 0 || sprites.size() < MIN_PARALLEL_SPRITES) {
            return false;
        }
        int cores = Runtime.getRuntime().availableProcessors();
        if (cores <= 1) {
            return false;
        }

        TextureAtlasSprite[] array = sprites.values().toArray(TextureAtlasSprite[]::new);
        runIndexed(array.length, cores, index -> {
            SpriteContents sc = array[index].contents();
            int safeMip = safeMipLevelForSprite(sc, mipLevel);
            sc.increaseMipLevel(safeMip);
        });
        return true;
    }

    /**
     * Computes a safe mip level for a {@link SpriteContents} by clamping against both its
     * logical frame dimensions and its actual backing {@code originalImage} dimensions.
     */
    public static int safeMipLevelForSprite(SpriteContents sc, int requestedMipLevel) {
        if (sc == null) {
            return 0;
        }
        int frameW = sc.width();
        int frameH = sc.height();
        int imageW = frameW;
        int imageH = frameH;
        if (sc instanceof SpriteContentsOriginalImageAccessor accessor) {
            NativeImage orig = accessor.oalgo$getOriginalImage();
            if (orig != null) {
                imageW = orig.getWidth();
                imageH = orig.getHeight();
            }
        }
        return safeMipLevelForSpriteDimensions(frameW, frameH, imageW, imageH, requestedMipLevel);
    }

    /**
     * Clamps {@code requestedMipLevel} against the minimum of logical frame dimensions and
     * backing image dimensions so {@code width >> mip >= 1} and {@code height >> mip >= 1}.
     */
    public static int safeMipLevelForSpriteDimensions(
            int frameWidth, int frameHeight, int imageWidth, int imageHeight, int requestedMipLevel
    ) {
        return safeMipLevelForDimensions(
                Math.min(frameWidth, imageWidth),
                Math.min(frameHeight, imageHeight),
                requestedMipLevel
        );
    }

    /**
     * Clamps {@code requestedMipLevel} so {@code width >> mip >= 1} and {@code height >> mip >= 1},
     * preventing {@code NativeImage.<init>: Invalid texture size: 0x0} on sub-4x4 sprites.
     */
    public static int safeMipLevelForDimensions(int width, int height, int requestedMipLevel) {
        if (requestedMipLevel <= 0 || width <= 1 || height <= 1) {
            return 0;
        }
        int minDim = Math.min(width, height);
        int maxPossible = 31 - Integer.numberOfLeadingZeros(minDim);
        return Math.min(requestedMipLevel, maxPossible);
    }

    static void runIndexed(int count, int parallelism, IntConsumer action) {
        if (count <= 0) {
            return;
        }
        int targetChunks = Math.max(1, parallelism * 4);
        int chunkSize = Math.max(MIN_CHUNK_SIZE, (count + targetChunks - 1) / targetChunks);
        if (chunkSize >= count) {
            for (int i = 0; i < count; i++) {
                action.accept(i);
            }
            return;
        }

        List<RecursiveAction> tasks = new ArrayList<>((count + chunkSize - 1) / chunkSize);
        for (int start = 0; start < count; start += chunkSize) {
            final int from = start;
            final int to = Math.min(count, start + chunkSize);
            tasks.add(new RecursiveAction() {
                @Override
                protected void compute() {
                    for (int i = from; i < to; i++) {
                        action.accept(i);
                    }
                }
            });
        }
        ForkJoinTask.invokeAll(tasks);
    }
}
