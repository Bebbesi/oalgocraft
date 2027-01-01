package com.oalgocraft.mind.companion.client;

import com.mojang.blaze3d.platform.NativeImage;
import com.mojang.blaze3d.platform.Transparency;
import it.unimi.dsi.fastutil.ints.IntArrayList;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.client.Minecraft;
import net.minecraft.client.color.block.BlockColors;
import net.minecraft.client.color.block.BlockTintSource;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.block.BlockStateModelSet;
import net.minecraft.client.renderer.block.FluidModel;
import net.minecraft.client.renderer.block.FluidStateModelSet;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.renderer.block.dispatch.BlockStateModelPart;
import net.minecraft.client.renderer.chunk.ChunkSectionLayer;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.client.resources.model.ModelManager;
import net.minecraft.client.resources.model.geometry.BakedQuad;
import net.minecraft.client.resources.model.sprite.Material;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.block.LiquidBlock;
import net.minecraft.world.level.block.RenderShape;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.neoforge.client.extensions.common.IClientBlockExtensions;
import net.neoforged.neoforge.client.fluid.FluidTintSource;

/**
 * Thread-safe, GPU/shader-safe CPU texture swatch and biome-tint cache for Engine B
 * (Azy's 3D DDA client POV raymarcher).
 *
 * <p>Reads untinted block &amp; fluid sprite pixels strictly from CPU-side
 * {@link SpriteContents#getOriginalImage()} / {@link TextureAtlasSprite#getPixelARGB(int, int, int)}
 * without touching OpenGL, Vulkan, Iris, or Sodium state. Swatches are capped at
 * {@value #MAX_SWATCH_SIZE}x{@value #MAX_SWATCH_SIZE} and cached per {@code (BlockState, Direction)}
 * in a bounded LRU cache (default {@value #DEFAULT_MAX_ENTRIES} entries) so per-pixel UV sampling
 * is an O(1) array lookup.
 */
public final class ClientBlockAppearanceCache {

    /** Default maximum cached {@code (BlockState, Direction)} entries. */
    public static final int DEFAULT_MAX_ENTRIES = 4096;

    /** Maximum swatch dimension (width or height) for O(1) UV lookup and bounded memory. */
    public static final int MAX_SWATCH_SIZE = 16;

    /** 24-bit RGB sentinel representing untinted white (multiplicative identity). */
    public static final int UNTINTED_RGB = 0x00FFFFFF;

    /** Default fallback RGB when neither sprite nor MapColor is available. */
    private static final int FALLBACK_NEUTRAL_RGB = 0x00808080;

    private static final ClientBlockAppearanceCache INSTANCE = new ClientBlockAppearanceCache(DEFAULT_MAX_ENTRIES);

    private final BoundedLruCache<FaceCacheKey, FaceTextureSample> faceCache;

    /** Returns the shared client singleton cache instance. */
    public static ClientBlockAppearanceCache get() {
        return INSTANCE;
    }

    /** Creates an isolated cache instance with the default capacity ({@value #DEFAULT_MAX_ENTRIES}). */
    public ClientBlockAppearanceCache() {
        this(DEFAULT_MAX_ENTRIES);
    }

    /** Creates an isolated cache instance with a custom bounded LRU capacity. */
    public ClientBlockAppearanceCache(int maxEntries) {
        this.faceCache = new BoundedLruCache<>(Math.max(1, maxEntries));
    }

    /** Cache key identifying a block state and face direction. */
    public record FaceCacheKey(BlockState state, Direction face) {
    }

    /**
     * Pure-Java untinted texture swatch for one block or fluid face.
     *
     * <p>{@code argbPixels} holds row-major {@code 0xAARRGGBB} texels (length {@code width * height})
     * so UV sampling is an O(1) array lookup. {@code tintIndex >= 0} indicates biome/block tinting
     * should be resolved via {@link #resolveTintRgb(ClientLevel, BlockPos, BlockState, int)}.
     */
    public record FaceTextureSample(
            int width,
            int height,
            int[] argbPixels,
            int averageRgb,
            int tintIndex,
            boolean translucent,
            boolean cutout,
            int lightEmission
    ) {
        public FaceTextureSample {
            width = Math.max(0, width);
            height = Math.max(0, height);
            argbPixels = (argbPixels != null) ? argbPixels : new int[0];
            averageRgb = averageRgb & 0x00FFFFFF;
            lightEmission = Math.max(0, Math.min(15, lightEmission));
        }

        /** Returns true when this face requires biome/block tint resolution. */
        public boolean isTinted() {
            return tintIndex >= 0;
        }

        /**
         * Samples an ARGB texel at normalized face UV coordinates {@code (u, v)} in {@code [0, 1]}
         * using clamped coordinates (O(1) array lookup).
         */
        public int sampleArgb(float u, float v) {
            if (width <= 0 || height <= 0 || argbPixels.length < width * height) {
                return 0xFF000000 | averageRgb;
            }
            float cu = Float.isFinite(u) ? Math.max(0.0f, Math.min(1.0f, u)) : 0.5f;
            float cv = Float.isFinite(v) ? Math.max(0.0f, Math.min(1.0f, v)) : 0.5f;
            int px = Math.min(width - 1, (int) (cu * width));
            int py = Math.min(height - 1, (int) (cv * height));
            return argbPixels[py * width + px];
        }

        /**
         * Samples an ARGB texel at repeating UV coordinates {@code (u, v)} wrapped into {@code [0, 1)}.
         */
        public int sampleArgbWrapped(float u, float v) {
            float wu = Float.isFinite(u) ? (u - (float) Math.floor(u)) : 0.5f;
            float wv = Float.isFinite(v) ? (v - (float) Math.floor(v)) : 0.5f;
            return sampleArgb(wu, wv);
        }

        /** Creates a 1x1 solid fallback swatch from a 24-bit RGB color. */
        public static FaceTextureSample solidColor(int rgb, boolean translucent, boolean cutout, int lightEmission) {
            int cleanRgb = rgb & 0x00FFFFFF;
            int alpha = translucent ? 0xB0 : 0xFF;
            int argb = (alpha << 24) | cleanRgb;
            return new FaceTextureSample(1, 1, new int[]{argb}, cleanRgb, -1, translucent, cutout, lightEmission);
        }

        /** Creates a 1x1 swatch from a full 32-bit ARGB color. */
        public static FaceTextureSample solidColorArgb(
                int argb, int tintIndex, boolean translucent, boolean cutout, int lightEmission) {
            return new FaceTextureSample(
                    1, 1, new int[]{argb}, argb & 0x00FFFFFF, tintIndex, translucent, cutout, lightEmission);
        }
    }

    /**
     * Thread-safe bounded LRU cache backed by an access-ordered {@link LinkedHashMap}.
     * Exposed as a reusable pure-Java primitive for direct unit testing and cache backing.
     */
    public static final class BoundedLruCache<K, V> {
        private final int maxEntries;
        private final LinkedHashMap<K, V> map;

        public BoundedLruCache(int maxEntries) {
            this.maxEntries = Math.max(1, maxEntries);
            int initialCapacity = Math.min(256, Math.max(16, this.maxEntries));
            this.map = new LinkedHashMap<>(initialCapacity, 0.75f, true) {
                @Override
                protected boolean removeEldestEntry(Map.Entry<K, V> eldest) {
                    return size() > BoundedLruCache.this.maxEntries;
                }
            };
        }

        public synchronized V get(K key) {
            return map.get(key);
        }

        public synchronized V put(K key, V value) {
            Objects.requireNonNull(key, "key");
            Objects.requireNonNull(value, "value");
            return map.put(key, value);
        }

        public synchronized boolean containsKey(K key) {
            return map.containsKey(key);
        }

        public synchronized void clear() {
            map.clear();
        }

        public synchronized int size() {
            return map.size();
        }

        public int maxEntries() {
            return maxEntries;
        }
    }

    /**
     * Resolves and caches the untinted {@link FaceTextureSample} for {@code (state, hitFace)}.
     *
     * <p>Never holds the cache lock while querying Minecraft models or reading sprite pixels,
     * keeping concurrent scanline raymarching fast and deadlock-free. Gracefully falls back to
     * {@code state.getMapColor(level, pos).col} if a sprite's {@link NativeImage} is null or closed.
     */
    public FaceTextureSample sampleBlockFace(ClientLevel level, BlockPos pos, BlockState state, Direction hitFace) {
        if (state == null) {
            return FaceTextureSample.solidColor(FALLBACK_NEUTRAL_RGB, false, false, 0);
        }
        Direction face = (hitFace != null) ? hitFace : Direction.UP;
        FaceCacheKey key = new FaceCacheKey(state, face);

        FaceTextureSample cached = faceCache.get(key);
        if (cached != null) {
            return cached;
        }

        FaceTextureSample resolved = extractBlockFaceUncached(level, pos, state, face);
        faceCache.put(key, resolved);
        return resolved;
    }

    /**
     * Resolves the 24-bit biome/world tint RGB ({@code 0x00RRGGBB}) for a block or fluid at {@code pos}.
     *
     * <p>Guards {@code tintIndex >= 0} before calling MC 26.4's
     * {@link BlockColors#getTintSource(BlockState, int)} (which only bounds-checks upper size),
     * supports {@link FluidTintSource} for fluids, and supports NeoForge's
     * {@link IClientBlockExtensions#collectDynamicTintValues} fallback.
     *
     * @return 24-bit RGB color ({@code 0x00RRGGBB}), or {@link #UNTINTED_RGB} ({@code 0x00FFFFFF}) if untinted.
     */
    public int resolveTintRgb(ClientLevel level, BlockPos pos, BlockState state, int tintIndex) {
        if (tintIndex < 0 || level == null || pos == null || state == null) {
            return UNTINTED_RGB;
        }
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null) {
                return UNTINTED_RGB;
            }

            FluidState fluidState = state.getFluidState();
            boolean pureFluid = isPureFluidState(state, fluidState);

            if (pureFluid) {
                int fluidColor = resolveFluidTintRgb(mc, level, pos, state, fluidState);
                if (fluidColor != -1) {
                    return fluidColor & 0x00FFFFFF;
                }
            }

            BlockColors blockColors = mc.getBlockColors();
            if (blockColors != null) {
                BlockTintSource source = blockColors.getTintSource(state, tintIndex);
                if (source != null) {
                    int color = source.colorInWorld(state, level, pos);
                    if (color != -1) {
                        return color & 0x00FFFFFF;
                    }
                } else if (blockColors.getTintSources(state).isEmpty()) {
                    int dynamicColor = resolveDynamicTintRgb(level, pos, state, tintIndex);
                    if (dynamicColor != -1) {
                        return dynamicColor & 0x00FFFFFF;
                    }
                }
            }

            // Waterlogged block fallback when block itself has no BlockTintSource
            if (!pureFluid && !fluidState.isEmpty()) {
                int fluidColor = resolveFluidTintRgb(mc, level, pos, state, fluidState);
                if (fluidColor != -1) {
                    return fluidColor & 0x00FFFFFF;
                }
            }
        } catch (Throwable ignored) {
            // Never allow a misbehaving modded tint source to abort POV raymarching.
        }
        return UNTINTED_RGB;
    }

    /** Clears all cached face swatches. Call on client resource reload or logout/disconnect. */
    public void clearCache() {
        faceCache.clear();
    }

    /** Returns the current number of cached face entries. */
    public int cacheSize() {
        return faceCache.size();
    }

    /** Returns the maximum bounded LRU entry count for this cache instance. */
    public int maxEntries() {
        return faceCache.maxEntries();
    }

    /**
     * Pure-Java ARGB tinting, directional cardinal face shading, and Minecraft block/sky lightmap math.
     *
     * <p>Preserves the input alpha channel unchanged.
     *
     * @param argb       raw untinted texel in {@code 0xAARRGGBB} format
     * @param tintRgb    24-bit RGB tint ({@code 0x00RRGGBB}); {@code -1} or {@code 0x00FFFFFF} means untinted white
     * @param shade      directional face shade multiplier (e.g. {@code 1.0} up, {@code 0.8} N/S, {@code 0.6} E/W, {@code 0.5} down)
     * @param blockLight block light level in {@code [0, 15]}
     * @param skyLight   sky light level in {@code [0, 15]}
     * @param skyDarken  sky darkness in {@code [0.0, 1.0]} ({@code 0.0} = noon daylight, {@code 1.0} = midnight);
     *                   values {@code > 1.0} (raw {@code ClientLevel.getSkyDarken()} in {@code 0..11}) are
     *                   automatically normalized by {@code / 11.0f}
     * @return shaded {@code 0xAARRGGBB} pixel
     */
    public static int applyTintAndLight(
            int argb,
            int tintRgb,
            float shade,
            int blockLight,
            int skyLight,
            float skyDarken
    ) {
        int a = (argb >>> 24) & 0xFF;
        int r = (argb >>> 16) & 0xFF;
        int g = (argb >>> 8) & 0xFF;
        int b = argb & 0xFF;

        // 1. Apply biome/block RGB tint (skip identity white / -1)
        int maskedTint = tintRgb & 0x00FFFFFF;
        if (tintRgb != -1 && maskedTint != UNTINTED_RGB) {
            int tr = (maskedTint >>> 16) & 0xFF;
            int tg = (maskedTint >>> 8) & 0xFF;
            int tb = maskedTint & 0xFF;
            r = (r * tr + 127) / 255;
            g = (g * tg + 127) / 255;
            b = (b * tb + 127) / 255;
        }

        // 2. Normalize light & shade inputs
        float clampedShade = Float.isFinite(shade) ? Math.max(0.0f, Math.min(2.0f, shade)) : 1.0f;
        int clampedBlock = Math.max(0, Math.min(15, blockLight));
        int clampedSky = Math.max(0, Math.min(15, skyLight));
        float darken;
        if (!Float.isFinite(skyDarken) || skyDarken <= 0.0f) {
            darken = 0.0f;
        } else if (skyDarken > 1.0f) {
            darken = Math.min(1.0f, skyDarken / 11.0f);
        } else {
            darken = skyDarken;
        }

        // 3. Minecraft-inspired non-linear lightmap curve with subtle warm torch / cool moonlight hue
        float blNorm = clampedBlock / 15.0f;
        float blockIntensity = blNorm * blNorm * 0.65f + blNorm * 0.35f;

        float slNorm = clampedSky / 15.0f;
        float skyScale = 1.0f - 0.65f * darken;
        float skyIntensity = (slNorm * slNorm * 0.60f + slNorm * 0.40f) * skyScale;

        // Warm torch light vs crisp daylight / subtle blue-white moonlight
        float blockR = blockIntensity * 1.00f;
        float blockG = blockIntensity * 0.94f;
        float blockB = blockIntensity * 0.84f;

        float skyR = skyIntensity * (1.0f - 0.12f * darken);
        float skyG = skyIntensity * (1.0f - 0.05f * darken);
        float skyB = skyIntensity * (1.0f + 0.06f * darken);

        // Soft screen-like combination + readable ambient floor so night/dim interiors stay legible to Vision
        float ambientFloor = 0.11f;
        float lightR = Math.min(1.0f, Math.max(ambientFloor, combineLight(skyR, blockR)));
        float lightG = Math.min(1.0f, Math.max(ambientFloor, combineLight(skyG, blockG)));
        float lightB = Math.min(1.0f, Math.max(ambientFloor, combineLight(skyB, blockB)));

        int outR = clampByte(Math.round(r * lightR * clampedShade));
        int outG = clampByte(Math.round(g * lightG * clampedShade));
        int outB = clampByte(Math.round(b * lightB * clampedShade));
        return (a << 24) | (outR << 16) | (outG << 8) | outB;
    }

    /**
     * Standard Porter-Duff source-over alpha compositing ({@code fgArgb} over {@code bgArgb}).
     * Useful for compositing translucent glass, water, or foliage over background pixels.
     */
    public static int alphaBlendOver(int fgArgb, int bgArgb) {
        int fa = (fgArgb >>> 24) & 0xFF;
        if (fa == 0) {
            return bgArgb;
        }
        if (fa == 255) {
            return fgArgb;
        }
        int ba = (bgArgb >>> 24) & 0xFF;
        if (ba == 0) {
            return fgArgb;
        }

        float aF = fa / 255.0f;
        float aB = ba / 255.0f;
        float invAF = 1.0f - aF;
        float outA = aF + aB * invAF;
        if (outA <= 1e-6f) {
            return 0;
        }

        int fr = (fgArgb >>> 16) & 0xFF;
        int fg = (fgArgb >>> 8) & 0xFF;
        int fb = fgArgb & 0xFF;

        int br = (bgArgb >>> 16) & 0xFF;
        int bg = (bgArgb >>> 8) & 0xFF;
        int bb = bgArgb & 0xFF;

        float weightB = aB * invAF;
        int outR = clampByte(Math.round((fr * aF + br * weightB) / outA));
        int outG = clampByte(Math.round((fg * aF + bg * weightB) / outA));
        int outB = clampByte(Math.round((fb * aF + bb * weightB) / outA));
        int outAByte = clampByte(Math.round(outA * 255.0f));
        return (outAByte << 24) | (outR << 16) | (outG << 8) | outB;
    }

    /**
     * Front-to-back compositing for DDA raymarching: accumulates {@code behindArgb} behind an
     * already-accumulated {@code frontArgb} translucent prefix (equivalent to {@code frontArgb OVER behindArgb}).
     */
    public static int blendFrontToBack(int frontArgb, int behindArgb) {
        return alphaBlendOver(frontArgb, behindArgb);
    }

    /**
     * Area-averages an ARGB pixel buffer from {@code srcW x srcH} down to {@code dstW x dstH}
     * using alpha-weighted RGB accumulation so transparent texels do not bleed dark fringes.
     */
    public static int[] downsampleArgb(int[] srcPixels, int srcW, int srcH, int dstW, int dstH) {
        if (srcPixels == null || srcW <= 0 || srcH <= 0 || dstW <= 0 || dstH <= 0) {
            return new int[0];
        }
        if (srcPixels.length < srcW * srcH) {
            return new int[0];
        }
        if (srcW == dstW && srcH == dstH) {
            int[] copy = new int[srcW * srcH];
            System.arraycopy(srcPixels, 0, copy, 0, copy.length);
            return copy;
        }

        int[] dst = new int[dstW * dstH];
        for (int dy = 0; dy < dstH; dy++) {
            int sy0 = (dy * srcH) / dstH;
            int sy1 = Math.max(sy0 + 1, ((dy + 1) * srcH) / dstH);
            sy1 = Math.min(srcH, sy1);
            for (int dx = 0; dx < dstW; dx++) {
                int sx0 = (dx * srcW) / dstW;
                int sx1 = Math.max(sx0 + 1, ((dx + 1) * srcW) / dstW);
                sx1 = Math.min(srcW, sx1);

                long sumA = 0;
                long sumRWeighted = 0;
                long sumGWeighted = 0;
                long sumBWeighted = 0;
                long sumAlphaWeight = 0;
                long sumRPlain = 0;
                long sumGPlain = 0;
                long sumBPlain = 0;
                int count = 0;

                for (int sy = sy0; sy < sy1; sy++) {
                    int rowOffset = sy * srcW;
                    for (int sx = sx0; sx < sx1; sx++) {
                        int argb = srcPixels[rowOffset + sx];
                        int a = (argb >>> 24) & 0xFF;
                        int r = (argb >>> 16) & 0xFF;
                        int g = (argb >>> 8) & 0xFF;
                        int b = argb & 0xFF;

                        sumA += a;
                        sumRPlain += r;
                        sumGPlain += g;
                        sumBPlain += b;
                        if (a > 0) {
                            sumRWeighted += (long) r * a;
                            sumGWeighted += (long) g * a;
                            sumBWeighted += (long) b * a;
                            sumAlphaWeight += a;
                        }
                        count++;
                    }
                }

                int outA = count > 0 ? clampByte((int) ((sumA + count / 2) / count)) : 0;
                int outR;
                int outG;
                int outB;
                if (sumAlphaWeight > 0) {
                    outR = clampByte((int) ((sumRWeighted + sumAlphaWeight / 2) / sumAlphaWeight));
                    outG = clampByte((int) ((sumGWeighted + sumAlphaWeight / 2) / sumAlphaWeight));
                    outB = clampByte((int) ((sumBWeighted + sumAlphaWeight / 2) / sumAlphaWeight));
                } else if (count > 0) {
                    outR = clampByte((int) ((sumRPlain + count / 2) / count));
                    outG = clampByte((int) ((sumGPlain + count / 2) / count));
                    outB = clampByte((int) ((sumBPlain + count / 2) / count));
                } else {
                    outR = 0;
                    outG = 0;
                    outB = 0;
                }
                dst[dy * dstW + dx] = (outA << 24) | (outR << 16) | (outG << 8) | outB;
            }
        }
        return dst;
    }

    /**
     * Computes an alpha-weighted average 24-bit RGB color over non-transparent pixels
     * (falling back to an unweighted average if all pixels are transparent).
     */
    public static int computeAverageRgb(int[] argbPixels) {
        if (argbPixels == null || argbPixels.length == 0) {
            return FALLBACK_NEUTRAL_RGB;
        }
        long sumR = 0;
        long sumG = 0;
        long sumB = 0;
        long weight = 0;

        long fallbackR = 0;
        long fallbackG = 0;
        long fallbackB = 0;

        for (int argb : argbPixels) {
            int a = (argb >>> 24) & 0xFF;
            int r = (argb >>> 16) & 0xFF;
            int g = (argb >>> 8) & 0xFF;
            int b = argb & 0xFF;
            fallbackR += r;
            fallbackG += g;
            fallbackB += b;
            if (a > 16) {
                sumR += (long) r * a;
                sumG += (long) g * a;
                sumB += (long) b * a;
                weight += a;
            }
        }

        int avgR;
        int avgG;
        int avgB;
        if (weight > 0) {
            avgR = clampByte((int) ((sumR + weight / 2) / weight));
            avgG = clampByte((int) ((sumG + weight / 2) / weight));
            avgB = clampByte((int) ((sumB + weight / 2) / weight));
        } else {
            int n = argbPixels.length;
            avgR = clampByte((int) ((fallbackR + n / 2) / n));
            avgG = clampByte((int) ((fallbackG + n / 2) / n));
            avgB = clampByte((int) ((fallbackB + n / 2) / n));
        }
        return (avgR << 16) | (avgG << 8) | avgB;
    }

    /**
     * Pure-Java builder that downsamples a raw sprite pixel array to at most
     * {@value #MAX_SWATCH_SIZE}x{@value #MAX_SWATCH_SIZE}, computes alpha-weighted {@code averageRgb},
     * and classifies {@code translucent} / {@code cutout} flags from both layer hints and actual texel alpha.
     */
    public static FaceTextureSample buildSampleFromPixels(
            int[] srcPixels,
            int srcW,
            int srcH,
            int tintIndex,
            boolean layerTranslucent,
            boolean layerCutout,
            int lightEmission
    ) {
        if (srcPixels == null || srcW <= 0 || srcH <= 0 || srcPixels.length < srcW * srcH) {
            return FaceTextureSample.solidColor(FALLBACK_NEUTRAL_RGB, layerTranslucent, layerCutout, lightEmission);
        }

        int dstW = srcW;
        int dstH = srcH;
        if (srcW > MAX_SWATCH_SIZE || srcH > MAX_SWATCH_SIZE) {
            float scale = (float) MAX_SWATCH_SIZE / (float) Math.max(srcW, srcH);
            dstW = Math.max(1, Math.min(MAX_SWATCH_SIZE, Math.round(srcW * scale)));
            dstH = Math.max(1, Math.min(MAX_SWATCH_SIZE, Math.round(srcH * scale)));
        }

        int[] pixels = downsampleArgb(srcPixels, srcW, srcH, dstW, dstH);

        boolean hasTransparentHoles = false;
        boolean hasPartialAlpha = false;
        for (int argb : pixels) {
            int a = (argb >>> 24) & 0xFF;
            if (a < 16) {
                hasTransparentHoles = true;
            } else if (a < 245) {
                hasPartialAlpha = true;
            }
        }

        boolean translucent = layerTranslucent || hasPartialAlpha;
        boolean cutout = !translucent && (layerCutout || hasTransparentHoles);
        int avgRgb = computeAverageRgb(pixels);

        return new FaceTextureSample(dstW, dstH, pixels, avgRgb, tintIndex, translucent, cutout, lightEmission);
    }

    // -------------------------------------------------------------------------
    // Minecraft 26.4 Client Extraction Helpers (CPU-only, zero GPU/shader calls)
    // -------------------------------------------------------------------------

    private FaceTextureSample extractBlockFaceUncached(
            ClientLevel level, BlockPos pos, BlockState state, Direction hitFace) {
        int blockLightEmission = safeLightEmission(state);
        try {
            Minecraft mc = Minecraft.getInstance();
            ModelManager modelManager = (mc != null) ? mc.getModelManager() : null;
            if (modelManager != null) {
                FluidState fluidState = state.getFluidState();
                boolean pureFluid = isPureFluidState(state, fluidState);

                if (pureFluid) {
                    FaceTextureSample fluidSample = extractFluidSample(modelManager, fluidState, hitFace, blockLightEmission);
                    if (fluidSample != null) {
                        return fluidSample;
                    }
                } else {
                    FaceTextureSample blockSample = extractBlockModelSample(
                            mc, modelManager, level, pos, state, hitFace, blockLightEmission);
                    if (blockSample != null) {
                        return blockSample;
                    }
                    // Waterlogged block whose model had no readable sprite: fall back to fluid swatch
                    if (!fluidState.isEmpty()) {
                        FaceTextureSample fluidSample = extractFluidSample(modelManager, fluidState, hitFace, blockLightEmission);
                        if (fluidSample != null) {
                            return fluidSample;
                        }
                    }
                }
            }
        } catch (Throwable ignored) {
            // Fall through to MapColor fallback below.
        }
        return buildMapColorFallback(level, pos, state, blockLightEmission);
    }

    private FaceTextureSample extractFluidSample(
            ModelManager modelManager, FluidState fluidState, Direction hitFace, int blockLightEmission) {
        FluidStateModelSet fluidSet = modelManager.getFluidStateModelSet();
        if (fluidSet == null) {
            return null;
        }
        FluidModel fluidModel = fluidSet.get(fluidState);
        if (fluidModel == null) {
            return null;
        }

        Material.Baked mat = (hitFace == Direction.UP || hitFace == Direction.DOWN)
                ? fluidModel.stillMaterial()
                : fluidModel.flowingMaterial();
        if (mat == null || mat.sprite() == null) {
            mat = (mat == fluidModel.stillMaterial()) ? fluidModel.flowingMaterial() : fluidModel.stillMaterial();
        }
        if (mat == null || mat.sprite() == null) {
            return null;
        }

        ChunkSectionLayer layer = fluidModel.layer();
        boolean layerTranslucent = (layer != null && layer.translucent()) || mat.forceTranslucent();
        boolean layerCutout = (layer == ChunkSectionLayer.CUTOUT);
        int tintIndex = (fluidModel.fluidTintSource() != null || fluidModel.tintSource() != null) ? 0 : -1;

        return extractSpriteSample(mat.sprite(), tintIndex, layerTranslucent, layerCutout, blockLightEmission);
    }

    private FaceTextureSample extractBlockModelSample(
            Minecraft mc,
            ModelManager modelManager,
            ClientLevel level,
            BlockPos pos,
            BlockState state,
            Direction hitFace,
            int blockLightEmission
    ) {
        BlockStateModelSet modelSet = modelManager.getBlockStateModelSet();
        if (modelSet == null) {
            return null;
        }
        BlockStateModel model = modelSet.get(state);
        if (model == null) {
            return null;
        }

        BlockPos safePos = (pos != null) ? pos : BlockPos.ZERO;
        RandomSource random = RandomSource.create(state.getSeed(safePos));
        List<BlockStateModelPart> parts = new ArrayList<>(4);
        if (level != null) {
            model.collectParts(level, safePos, state, random, parts);
        }
        if (parts.isEmpty()) {
            model.collectParts(random, parts);
        }

        BakedQuad chosen = selectRepresentativeQuad(parts, hitFace);
        if (chosen != null) {
            BakedQuad.MaterialInfo info = chosen.materialInfo();
            if (info != null && info.sprite() != null) {
                ChunkSectionLayer layer = info.layer();
                boolean layerTranslucent = (layer != null && layer.translucent());
                boolean layerCutout = (layer == ChunkSectionLayer.CUTOUT);
                int emission = Math.max(blockLightEmission, info.lightEmission());
                FaceTextureSample sample = extractSpriteSample(
                        info.sprite(), info.tintIndex(), layerTranslucent, layerCutout, emission);
                if (sample != null) {
                    return sample;
                }
            }
        }

        // Particle sprite fallback (e.g. chests, banners, custom block entities, or empty face quads)
        Material.Baked particleMat = (level != null)
                ? modelSet.getParticleMaterial(state, level, safePos)
                : modelSet.getParticleMaterial(state);
        if (particleMat == null || particleMat.sprite() == null) {
            particleMat = (level != null)
                    ? model.particleMaterial(level, safePos, state)
                    : model.particleMaterial();
        }
        if (particleMat != null && particleMat.sprite() != null) {
            BlockColors blockColors = mc.getBlockColors();
            int tintIndex = (blockColors != null && !blockColors.getTintSources(state).isEmpty()) ? 0 : -1;
            boolean forceTranslucent = particleMat.forceTranslucent();
            Transparency transparency = particleMat.sprite().transparency();
            boolean spriteTranslucent = forceTranslucent || (transparency != null && transparency.hasTranslucent());
            boolean spriteCutout = !spriteTranslucent && (transparency != null && transparency.hasTransparent());
            return extractSpriteSample(
                    particleMat.sprite(), tintIndex, spriteTranslucent, spriteCutout, blockLightEmission);
        }

        return null;
    }

    /**
     * Selects the best representative {@link BakedQuad} for {@code hitFace}:
     * <ol>
     *   <li>Quads from {@code part.getQuads(hitFace)}.</li>
     *   <li>Fallback: quads from {@code part.getQuads(null)} whose {@code direction() == hitFace}.</li>
     *   <li>Fallback: any quad from {@code part.getQuads(null)} (cross models, flowers, torches).</li>
     * </ol>
     * When multiple quads exist on the same face (e.g. {@code grass_block} side base + tinted overlay),
     * prefers an opaque/solid base quad so ray hits do not sample transparent holes from an overlay layer.
     */
    private static BakedQuad selectRepresentativeQuad(List<BlockStateModelPart> parts, Direction hitFace) {
        if (parts.isEmpty()) {
            return null;
        }

        List<BakedQuad> faceQuads = new ArrayList<>(4);
        for (BlockStateModelPart part : parts) {
            if (part == null) {
                continue;
            }
            List<BakedQuad> q = part.getQuads(hitFace);
            if (q != null && !q.isEmpty()) {
                faceQuads.addAll(q);
            }
        }

        if (faceQuads.isEmpty()) {
            for (BlockStateModelPart part : parts) {
                if (part == null) {
                    continue;
                }
                List<BakedQuad> unculled = part.getQuads(null);
                if (unculled == null || unculled.isEmpty()) {
                    continue;
                }
                for (BakedQuad quad : unculled) {
                    if (quad != null && quad.direction() == hitFace) {
                        faceQuads.add(quad);
                    }
                }
            }
        }

        if (faceQuads.isEmpty()) {
            for (BlockStateModelPart part : parts) {
                if (part == null) {
                    continue;
                }
                List<BakedQuad> unculled = part.getQuads(null);
                if (unculled != null && !unculled.isEmpty()) {
                    faceQuads.addAll(unculled);
                }
            }
        }

        if (faceQuads.isEmpty()) {
            return null;
        }
        if (faceQuads.size() == 1) {
            return hasReadableSprite(faceQuads.get(0)) ? faceQuads.get(0) : null;
        }

        // Prefer a readable solid/opaque base quad over a mostly-transparent overlay quad.
        BakedQuad firstReadable = null;
        for (BakedQuad quad : faceQuads) {
            if (!hasReadableSprite(quad)) {
                continue;
            }
            if (firstReadable == null) {
                firstReadable = quad;
            }
            BakedQuad.MaterialInfo info = quad.materialInfo();
            if (info.layer() == ChunkSectionLayer.SOLID) {
                return quad;
            }
            Transparency tr = info.sprite().transparency();
            if (tr != null && tr.isOpaque()) {
                return quad;
            }
        }
        return firstReadable;
    }

    private static boolean hasReadableSprite(BakedQuad quad) {
        if (quad == null || quad.materialInfo() == null) {
            return false;
        }
        TextureAtlasSprite sprite = quad.materialInfo().sprite();
        if (sprite == null) {
            return false;
        }
        SpriteContents contents = sprite.contents();
        if (contents == null || contents.width() <= 0 || contents.height() <= 0) {
            return false;
        }
        NativeImage img = contents.getOriginalImage();
        return img != null && !img.isClosed();
    }

    private static FaceTextureSample extractSpriteSample(
            TextureAtlasSprite sprite,
            int tintIndex,
            boolean layerTranslucent,
            boolean layerCutout,
            int lightEmission
    ) {
        if (sprite == null) {
            return null;
        }
        SpriteContents contents = sprite.contents();
        if (contents == null) {
            return null;
        }
        NativeImage img = contents.getOriginalImage();
        if (img == null || img.isClosed()) {
            return null;
        }
        int srcW = contents.width();
        int srcH = contents.height();
        if (srcW <= 0 || srcH <= 0) {
            return null;
        }

        try {
            int[] rawPixels = new int[srcW * srcH];
            for (int y = 0; y < srcH; y++) {
                int rowOffset = y * srcW;
                for (int x = 0; x < srcW; x++) {
                    rawPixels[rowOffset + x] = sprite.getPixelARGB(0, x, y);
                }
            }
            return buildSampleFromPixels(
                    rawPixels, srcW, srcH, tintIndex, layerTranslucent, layerCutout, lightEmission);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static FaceTextureSample buildMapColorFallback(
            ClientLevel level, BlockPos pos, BlockState state, int lightEmission) {
        int rgb = FALLBACK_NEUTRAL_RGB;
        boolean translucent = false;
        try {
            if (level != null && pos != null) {
                MapColor mapColor = state.getMapColor(level, pos);
                if (mapColor != null && mapColor.col != 0) {
                    rgb = mapColor.col & 0x00FFFFFF;
                }
            }
            FluidState fluid = state.getFluidState();
            if (!fluid.isEmpty()) {
                translucent = true;
            }
        } catch (Throwable ignored) {
            // Keep default neutral fallback.
        }
        return FaceTextureSample.solidColor(rgb, translucent, false, lightEmission);
    }

    private static int resolveFluidTintRgb(
            Minecraft mc, ClientLevel level, BlockPos pos, BlockState state, FluidState fluidState) {
        ModelManager mm = mc.getModelManager();
        if (mm == null) {
            return -1;
        }
        FluidStateModelSet fluidSet = mm.getFluidStateModelSet();
        if (fluidSet == null) {
            return -1;
        }
        FluidModel fluidModel = fluidSet.get(fluidState);
        if (fluidModel == null) {
            return -1;
        }
        FluidTintSource fluidTint = fluidModel.fluidTintSource();
        if (fluidTint != null) {
            return fluidTint.colorInWorld(fluidState, state, level, pos);
        }
        BlockTintSource blockTint = fluidModel.tintSource();
        if (blockTint != null) {
            return blockTint.colorInWorld(state, level, pos);
        }
        return -1;
    }

    private static int resolveDynamicTintRgb(ClientLevel level, BlockPos pos, BlockState state, int tintIndex) {
        IntArrayList dynamicTints = new IntArrayList(4);
        IClientBlockExtensions.of(state).collectDynamicTintValues(state, level, pos, dynamicTints);
        if (tintIndex >= 0 && tintIndex < dynamicTints.size()) {
            return dynamicTints.getInt(tintIndex);
        }
        return -1;
    }

    private static boolean isPureFluidState(BlockState state, FluidState fluidState) {
        if (fluidState == null || fluidState.isEmpty()) {
            return false;
        }
        return state.getRenderShape() == RenderShape.INVISIBLE || state.getBlock() instanceof LiquidBlock;
    }

    private static int safeLightEmission(BlockState state) {
        try {
            return Math.max(0, Math.min(15, state.getLightEmission()));
        } catch (Throwable ignored) {
            return 0;
        }
    }

    private static float combineLight(float skyComponent, float blockComponent) {
        // Screen-like blend: 1 - (1 - s) * (1 - b) keeps peak <= 1.0 while smoothly combining torch + sky
        float s = Math.max(0.0f, Math.min(1.0f, skyComponent));
        float b = Math.max(0.0f, Math.min(1.0f, blockComponent));
        return 1.0f - (1.0f - s) * (1.0f - b);
    }

    private static int clampByte(int value) {
        return Math.max(0, Math.min(255, value));
    }
}
