package com.oalgocraft.mind.companion.client;

import com.mojang.blaze3d.platform.NativeImage;
import com.mojang.blaze3d.platform.Transparency;
import it.unimi.dsi.fastutil.ints.IntArrayList;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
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
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.server.packs.resources.ResourceManagerReloadListener;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.LiquidBlock;
import net.minecraft.world.level.block.RenderShape;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.neoforge.client.extensions.common.IClientBlockExtensions;
import net.neoforged.neoforge.client.fluid.FluidTintSource;

/**
 * Thread-safe, lock-free, GPU/shader-safe CPU texture swatch, micro-mipmap, and biome-tint cache
 * for Engine B (Azy's 3D DDA client POV raymarcher).
 *
 * <p>Reads untinted block &amp; fluid sprite pixels strictly from CPU-side
 * {@link SpriteContents#getOriginalImage()} / {@link TextureAtlasSprite#getPixelARGB(int, int, int)}
 * without touching OpenGL, Vulkan, Iris, or Sodium state.
 *
 * <p>Hot-path raymarching lookups are 100% lock-free and zero-GC:
 * <ul>
 *   <li>Dual lock-free tables: an L1-friendly open-addressed identity table keyed by
 *       {@link BlockState} reference ({@code ==}) and a 2-level flat paged array indexed by
 *       {@link Block#getId(BlockState)}.</li>
 *   <li>Per-{@link BlockState} {@link BlockAppearance} bundles all 6 cardinal faces, pre-baked
 *       {@link MicroMipmap} pyramids (16x16 -&gt; 8x8 -&gt; 4x4 -&gt; 2x2 -&gt; 1x1), and pre-baked
 *       {@code averageRgb}/{@code topRgb}/{@code sideRgb}/{@code bottomRgb} summary colors.</li>
 *   <li>Automatic and explicit invalidation on resource-pack reload (detects MC 26.4
 *       {@link ModelManager} model-set swaps in O(1) and implements
 *       {@link ResourceManagerReloadListener}).</li>
 *   <li>Precomputed lightmap LUTs and exact integer alpha/tint kernels preserve bit-accurate visual
 *       quality with zero visual degradation.</li>
 * </ul>
 */
public final class ClientBlockAppearanceCache implements ResourceManagerReloadListener {

    /** Default maximum cached {@code (BlockState, Direction)} entries. */
    public static final int DEFAULT_MAX_ENTRIES = 4096;

    /** Maximum swatch dimension (width or height) for O(1) UV lookup and bounded memory. */
    public static final int MAX_SWATCH_SIZE = 16;

    /** 24-bit RGB sentinel representing untinted white (multiplicative identity). */
    public static final int UNTINTED_RGB = 0x00FFFFFF;

    /** Number of cardinal faces per block ({@link Direction#values()}). */
    public static final int FACE_COUNT = 6;

    /** Default fallback RGB when neither sprite nor MapColor is available. */
    private static final int FALLBACK_NEUTRAL_RGB = 0x00808080;

    /** Ambient light floor keeping dark interiors legible for Azy Vision. */
    private static final float AMBIENT_FLOOR = 0.11f;

    /** Direction ordinals cached as static constants for branchless RGB aggregation. */
    private static final int ORD_DOWN = Direction.DOWN.ordinal();
    private static final int ORD_UP = Direction.UP.ordinal();
    private static final int ORD_NORTH = Direction.NORTH.ordinal();
    private static final int ORD_SOUTH = Direction.SOUTH.ordinal();
    private static final int ORD_WEST = Direction.WEST.ordinal();
    private static final int ORD_EAST = Direction.EAST.ordinal();
    private static final Direction[] ALL_DIRECTIONS = Direction.values();

    private static final int[] EMPTY_INTS = new int[0];

    /** Acquire/release array element handle for JMM-safe lock-free reads (plain MOV on x86-64). */
    private static final VarHandle OBJ_ARRAY_VH = MethodHandles.arrayElementVarHandle(Object[].class);

    /** Precomputed 16-level block-light and sky-light curves (exact original formulas). */
    private static final float[] BLOCK_LIGHT_R = new float[16];
    private static final float[] BLOCK_LIGHT_G = new float[16];
    private static final float[] BLOCK_LIGHT_B = new float[16];
    private static final float[] INV_BLOCK_LIGHT_R = new float[16];
    private static final float[] INV_BLOCK_LIGHT_G = new float[16];
    private static final float[] INV_BLOCK_LIGHT_B = new float[16];
    private static final float[] SKY_CURVE = new float[16];

    static {
        for (int i = 0; i < 16; i++) {
            float blNorm = i / 15.0f;
            float blockIntensity = blNorm * blNorm * 0.65f + blNorm * 0.35f;
            float br = Math.min(1.0f, blockIntensity);
            float bg = Math.min(1.0f, blockIntensity * 0.94f);
            float bb = Math.min(1.0f, blockIntensity * 0.84f);
            BLOCK_LIGHT_R[i] = br;
            BLOCK_LIGHT_G[i] = bg;
            BLOCK_LIGHT_B[i] = bb;
            INV_BLOCK_LIGHT_R[i] = 1.0f - br;
            INV_BLOCK_LIGHT_G[i] = 1.0f - bg;
            INV_BLOCK_LIGHT_B[i] = 1.0f - bb;

            float slNorm = i / 15.0f;
            SKY_CURVE[i] = slNorm * slNorm * 0.60f + slNorm * 0.40f;
        }
    }

    /** Immutable 256-entry precomputed lightmap for the active frame's {@code skyDarken}. */
    private static volatile SkyDarkenLightmap cachedLightmap = new SkyDarkenLightmap(0.0f);

    /** Two-step debounce so single probe calls with varying {@code skyDarken} allocate 0 bytes. */
    private static volatile float lastMissSkyDarken = Float.NaN;

    /** Scratch buffers for cold-miss extraction (cleared in {@code finally} to retain zero refs). */
    private static final ThreadLocal<ArrayList<BlockStateModelPart>> MODEL_PARTS_SCRATCH =
            ThreadLocal.withInitial(() -> new ArrayList<>(4));
    private static final ThreadLocal<IntArrayList> DYNAMIC_TINT_SCRATCH =
            ThreadLocal.withInitial(() -> new IntArrayList(4));

    /** Shared fallback sample for null {@link BlockState} inputs (zero-GC). */
    private static final FaceTextureSample NULL_STATE_FALLBACK =
            FaceTextureSample.solidColor(FALLBACK_NEUTRAL_RGB, false, false, 0);

    private static final ClientBlockAppearanceCache INSTANCE = new ClientBlockAppearanceCache(DEFAULT_MAX_ENTRIES);

    private final AppearanceStore<BlockState> store;
    private final Object reloadSyncLock = new Object();
    private volatile Object observedBlockModelSet;
    private volatile Object observedFluidModelSet;

    /** Returns the shared client singleton cache instance. */
    public static ClientBlockAppearanceCache get() {
        return INSTANCE;
    }

    /** Creates an isolated cache instance with the default capacity ({@value #DEFAULT_MAX_ENTRIES}). */
    public ClientBlockAppearanceCache() {
        this(DEFAULT_MAX_ENTRIES);
    }

    /** Creates an isolated cache instance with a custom bounded capacity. */
    public ClientBlockAppearanceCache(int maxEntries) {
        this.store = new AppearanceStore<>(Math.max(1, maxEntries));
    }

    /** Cache key identifying a block state and face direction (kept for API compatibility). */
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
            argbPixels = (argbPixels != null) ? argbPixels : EMPTY_INTS;
            averageRgb = averageRgb & 0x00FFFFFF;
            lightEmission = Math.max(0, Math.min(15, lightEmission));
        }

        /** Returns true when this face requires biome/block tint resolution. */
        public boolean isTinted() {
            return tintIndex >= 0;
        }

        /**
         * Samples an ARGB texel at normalized face UV coordinates {@code (u, v)} in {@code [0, 1]}
         * using clamped coordinates (O(1) array lookup, zero-GC).
         */
        public int sampleArgb(float u, float v) {
            int[] pixels = argbPixels;
            if (width == 16 && height == 16 && pixels.length >= 256) {
                int px = (u >= 0.0f && u < 1.0f) ? (int) (u * 16.0f) : clampTexCoordSlow(u, 16);
                int py = (v >= 0.0f && v < 1.0f) ? (int) (v * 16.0f) : clampTexCoordSlow(v, 16);
                return pixels[(py << 4) | px];
            }
            return sampleArgbGeneral(u, v);
        }

        private int sampleArgbGeneral(float u, float v) {
            int w = width;
            int h = height;
            int[] pixels = argbPixels;
            if (w <= 0 || h <= 0 || pixels.length < w * h) {
                return 0xFF000000 | averageRgb;
            }
            if (w == 1 && h == 1) {
                return pixels[0];
            }
            int px = (u >= 0.0f && u < 1.0f) ? (int) (u * w) : clampTexCoordSlow(u, w);
            int py = (v >= 0.0f && v < 1.0f) ? (int) (v * h) : clampTexCoordSlow(v, h);
            if (px >= w) {
                px = w - 1;
            }
            if (py >= h) {
                py = h - 1;
            }
            return pixels[py * w + px];
        }

        /**
         * Samples an ARGB texel at repeating UV coordinates {@code (u, v)} wrapped into {@code [0, 1)}.
         */
        public int sampleArgbWrapped(float u, float v) {
            return sampleArgb(wrapUnitCoord(u), wrapUnitCoord(v));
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
     * Compact, immutable, zero-GC micro-mipmap pyramid for a single face swatch.
     *
     * <p>Shares the full-resolution level-0 {@code argbPixels} array directly (no duplicate copy)
     * and packs reduced alpha-weighted mip levels (e.g. {@code 8x8 -> 4x4 -> 2x2 -> 1x1} for a
     * {@code 16x16} swatch = 85 ints) into a single flat primitive array for L1-resident sampling.
     */
    public static final class MicroMipmap {
        private static final int[] MIP16_TAIL_OFFSETS = {0, 64, 80, 84};
        private static final int MIP16_TAIL_LENGTH = 85;

        private final int baseWidth;
        private final int baseHeight;
        private final int[] level0;
        private final int[] mipTail;
        private final int levelCount;
        private final int[] levelWidths;
        private final int[] levelHeights;
        private final int[] tailOffsets;
        private final boolean square16FastPath;
        private final int averageArgb;

        private MicroMipmap(
                int baseWidth,
                int baseHeight,
                int[] level0,
                int[] mipTail,
                int levelCount,
                int[] levelWidths,
                int[] levelHeights,
                int[] tailOffsets,
                boolean square16FastPath,
                int averageArgb
        ) {
            this.baseWidth = baseWidth;
            this.baseHeight = baseHeight;
            this.level0 = level0;
            this.mipTail = mipTail;
            this.levelCount = levelCount;
            this.levelWidths = levelWidths;
            this.levelHeights = levelHeights;
            this.tailOffsets = tailOffsets;
            this.square16FastPath = square16FastPath;
            this.averageArgb = averageArgb;
        }

        /** Builds a micro-mipmap pyramid from a {@link FaceTextureSample}. */
        public static MicroMipmap fromSample(FaceTextureSample sample) {
            if (sample == null) {
                int fallback = 0xFF000000 | FALLBACK_NEUTRAL_RGB;
                return build(new int[]{fallback}, 1, 1);
            }
            if (sample.width() <= 0 || sample.height() <= 0
                    || sample.argbPixels().length < sample.width() * sample.height()) {
                int fallback = 0xFF000000 | sample.averageRgb();
                return build(new int[]{fallback}, 1, 1);
            }
            return build(sample.argbPixels(), sample.width(), sample.height());
        }

        /** Builds a micro-mipmap pyramid from a row-major {@code 0xAARRGGBB} pixel buffer. */
        public static MicroMipmap build(int[] level0Pixels, int width, int height) {
            if (level0Pixels == null || width <= 0 || height <= 0 || level0Pixels.length < width * height) {
                int fallback = 0xFF000000 | FALLBACK_NEUTRAL_RGB;
                int[] one = {fallback};
                return new MicroMipmap(1, 1, one, EMPTY_INTS, 1, new int[]{1}, new int[]{1},
                        new int[]{0}, false, fallback);
            }
            if (width == 1 && height == 1) {
                int px = level0Pixels[0];
                return new MicroMipmap(1, 1, level0Pixels, EMPTY_INTS, 1, new int[]{1}, new int[]{1},
                        new int[]{0}, false, px);
            }

            // Fast dedicated 16x16 pyramid: level0 (16x16) + flat 85-int tail (8x8, 4x4, 2x2, 1x1)
            if (width == 16 && height == 16) {
                int[] tail = new int[MIP16_TAIL_LENGTH];
                downsample2x2Into(level0Pixels, 16, 16, tail, 0, 8, 8);
                downsample2x2Into(tail, 0, 8, 8, tail, 64, 4, 4);
                downsample2x2Into(tail, 64, 4, 4, tail, 80, 2, 2);
                downsample2x2Into(tail, 80, 2, 2, tail, 84, 1, 1);
                return new MicroMipmap(
                        16, 16, level0Pixels, tail, 5,
                        new int[]{16, 8, 4, 2, 1},
                        new int[]{16, 8, 4, 2, 1},
                        new int[]{0, 0, 64, 80, 84},
                        true,
                        tail[84]
                );
            }

            // General pyramid for arbitrary dimensions (e.g. 8x8, 16x8, 12x12, 2x2)
            int count = 1;
            int cw = width;
            int ch = height;
            int tailLen = 0;
            while (cw > 1 || ch > 1) {
                cw = Math.max(1, cw >>> 1);
                ch = Math.max(1, ch >>> 1);
                tailLen += cw * ch;
                count++;
            }

            int[] widths = new int[count];
            int[] heights = new int[count];
            int[] offsets = new int[count];
            int[] tail = new int[tailLen];

            widths[0] = width;
            heights[0] = height;
            offsets[0] = 0;

            int[] prevBuf = level0Pixels;
            int prevOff = 0;
            int prevW = width;
            int prevH = height;
            int cursor = 0;

            for (int lvl = 1; lvl < count; lvl++) {
                int nw = Math.max(1, prevW >>> 1);
                int nh = Math.max(1, prevH >>> 1);
                widths[lvl] = nw;
                heights[lvl] = nh;
                offsets[lvl] = cursor;
                if (prevW == (nw << 1) && prevH == (nh << 1)) {
                    downsample2x2Into(prevBuf, prevOff, prevW, prevH, tail, cursor, nw, nh);
                } else {
                    downsampleGeneralInto(prevBuf, prevOff, prevW, prevH, tail, cursor, nw, nh);
                }
                prevBuf = tail;
                prevOff = cursor;
                prevW = nw;
                prevH = nh;
                cursor += nw * nh;
            }

            int avgArgb = tail[offsets[count - 1]];
            return new MicroMipmap(width, height, level0Pixels, tail, count, widths, heights, offsets, false, avgArgb);
        }

        /** Maps ray hit distance in blocks to an anti-aliased micro-mipmap level (0 = crisp full res). */
        public static int selectMipLevelForDistance(float distanceBlocks) {
            if (!(distanceBlocks > 16.0f)) {
                return 0;
            }
            if (distanceBlocks <= 32.0f) {
                return 1;
            }
            if (distanceBlocks <= 56.0f) {
                return 2;
            }
            if (distanceBlocks <= 96.0f) {
                return 3;
            }
            return 4;
        }

        /** Returns the number of mip levels (e.g. 5 for 16x16, 1 for 1x1). */
        public int levelCount() {
            return levelCount;
        }

        /** Returns the width of the requested mip level (clamped to valid range). */
        public int levelWidth(int mipLevel) {
            int lvl = clampLevel(mipLevel);
            return levelWidths[lvl];
        }

        /** Returns the height of the requested mip level (clamped to valid range). */
        public int levelHeight(int mipLevel) {
            int lvl = clampLevel(mipLevel);
            return levelHeights[lvl];
        }

        /** Returns the pre-baked 1x1 average ARGB texel at the coarsest mip level. */
        public int averageArgb() {
            return averageArgb;
        }

        /** Samples an ARGB texel at normalized UV {@code (u, v)} using distance-based mip selection (zero-GC). */
        public int sampleArgbByDistance(float u, float v, float distanceBlocks) {
            return sampleArgb(u, v, selectMipLevelForDistance(distanceBlocks));
        }

        /** Samples an ARGB texel at normalized UV {@code (u, v)} and explicit {@code mipLevel} (zero-GC). */
        public int sampleArgb(float u, float v, int mipLevel) {
            if (!square16FastPath) {
                return sampleArgbGeneral(u, v, mipLevel);
            }
            if (mipLevel <= 0) {
                int px = (u >= 0.0f && u < 1.0f) ? (int) (u * 16.0f) : clampTexCoordSlow(u, 16);
                int py = (v >= 0.0f && v < 1.0f) ? (int) (v * 16.0f) : clampTexCoordSlow(v, 16);
                return level0[(py << 4) | px];
            }
            if (mipLevel >= 4) {
                return mipTail[84];
            }
            int shift = 4 - mipLevel;
            int dim = 1 << shift;
            int px = (u >= 0.0f && u < 1.0f) ? (int) (u * dim) : clampTexCoordSlow(u, dim);
            int py = (v >= 0.0f && v < 1.0f) ? (int) (v * dim) : clampTexCoordSlow(v, dim);
            return mipTail[MIP16_TAIL_OFFSETS[mipLevel - 1] + ((py << shift) | px)];
        }

        private int sampleArgbGeneral(float u, float v, int mipLevel) {
            int lvl = clampLevel(mipLevel);
            int w = levelWidths[lvl];
            int h = levelHeights[lvl];
            if (w == 1 && h == 1) {
                return (lvl == 0) ? level0[0] : mipTail[tailOffsets[lvl]];
            }
            int px = (u >= 0.0f && u < 1.0f) ? (int) (u * w) : clampTexCoordSlow(u, w);
            int py = (v >= 0.0f && v < 1.0f) ? (int) (v * h) : clampTexCoordSlow(v, h);
            if (px >= w) {
                px = w - 1;
            }
            if (py >= h) {
                py = h - 1;
            }
            if (lvl == 0) {
                return level0[py * w + px];
            }
            return mipTail[tailOffsets[lvl] + py * w + px];
        }

        /** Samples a repeating wrapped UV {@code (u, v)} at the requested mip level (zero-GC). */
        public int sampleArgbWrapped(float u, float v, int mipLevel) {
            return sampleArgb(wrapUnitCoord(u), wrapUnitCoord(v), mipLevel);
        }

        private int clampLevel(int mipLevel) {
            if (mipLevel <= 0) {
                return 0;
            }
            return (mipLevel >= levelCount) ? (levelCount - 1) : mipLevel;
        }
    }

    /**
     * Pre-baked per-{@code BlockState} appearance bundling all 6 cardinal {@link FaceTextureSample}s,
     * their {@link MicroMipmap} pyramids, and pre-baked {@code averageRgb} / {@code topRgb} /
     * {@code sideRgb} / {@code bottomRgb} summary colors.
     *
     * <p>All hot read methods are lock-free and allocate zero objects.
     */
    public static final class BlockAppearance {
        private static final int ALL_FACES_MASK = (1 << FACE_COUNT) - 1;

        private final Object[] faces = new Object[FACE_COUNT];
        private final Object[] mipmaps = new Object[FACE_COUNT];

        private volatile int topRgb = FALLBACK_NEUTRAL_RGB;
        private volatile int bottomRgb = FALLBACK_NEUTRAL_RGB;
        private volatile int sideRgb = FALLBACK_NEUTRAL_RGB;
        private volatile int averageRgb = FALLBACK_NEUTRAL_RGB;
        private volatile int bakedFaceMask;

        public BlockAppearance() {
        }

        /** Creates a fully pre-baked appearance from all 6 cardinal face swatches. */
        public static BlockAppearance fromFaceSamples(
                FaceTextureSample down,
                FaceTextureSample up,
                FaceTextureSample north,
                FaceTextureSample south,
                FaceTextureSample west,
                FaceTextureSample east
        ) {
            BlockAppearance entry = new BlockAppearance();
            if (down != null) {
                entry.installFaceLocked(ORD_DOWN, down, MicroMipmap.fromSample(down));
            }
            if (up != null) {
                entry.installFaceLocked(ORD_UP, up, MicroMipmap.fromSample(up));
            }
            if (north != null) {
                entry.installFaceLocked(ORD_NORTH, north, MicroMipmap.fromSample(north));
            }
            if (south != null) {
                entry.installFaceLocked(ORD_SOUTH, south, MicroMipmap.fromSample(south));
            }
            if (west != null) {
                entry.installFaceLocked(ORD_WEST, west, MicroMipmap.fromSample(west));
            }
            if (east != null) {
                entry.installFaceLocked(ORD_EAST, east, MicroMipmap.fromSample(east));
            }
            return entry;
        }

        /** Creates a fully pre-baked appearance from top, shared side, and bottom swatches. */
        public static BlockAppearance fromTopSideBottom(
                FaceTextureSample top,
                FaceTextureSample side,
                FaceTextureSample bottom
        ) {
            FaceTextureSample effectiveTop = (top != null) ? top : (side != null ? side : bottom);
            FaceTextureSample effectiveSide = (side != null) ? side : effectiveTop;
            FaceTextureSample effectiveBottom = (bottom != null) ? bottom : effectiveTop;
            if (effectiveTop == null) {
                return solidColor(FALLBACK_NEUTRAL_RGB, false, false, 0);
            }
            MicroMipmap topMip = MicroMipmap.fromSample(effectiveTop);
            MicroMipmap sideMip = (effectiveSide == effectiveTop) ? topMip : MicroMipmap.fromSample(effectiveSide);
            MicroMipmap bottomMip = (effectiveBottom == effectiveTop)
                    ? topMip
                    : ((effectiveBottom == effectiveSide) ? sideMip : MicroMipmap.fromSample(effectiveBottom));

            BlockAppearance entry = new BlockAppearance();
            entry.installFaceLocked(ORD_DOWN, effectiveBottom, bottomMip);
            entry.installFaceLocked(ORD_UP, effectiveTop, topMip);
            entry.installFaceLocked(ORD_NORTH, effectiveSide, sideMip);
            entry.installFaceLocked(ORD_SOUTH, effectiveSide, sideMip);
            entry.installFaceLocked(ORD_WEST, effectiveSide, sideMip);
            entry.installFaceLocked(ORD_EAST, effectiveSide, sideMip);
            return entry;
        }

        /** Creates a uniform 6-face solid-color appearance. */
        public static BlockAppearance solidColor(int rgb, boolean translucent, boolean cutout, int lightEmission) {
            FaceTextureSample sample = FaceTextureSample.solidColor(rgb, translucent, cutout, lightEmission);
            return fromTopSideBottom(sample, sample, sample);
        }

        /** Lock-free O(1) lookup of a cached face swatch ({@code null} if that face is not yet baked). */
        public FaceTextureSample faceSample(Direction face) {
            return faceSample((face != null) ? face.ordinal() : ORD_UP);
        }

        /** Lock-free O(1) lookup of a cached face swatch by {@link Direction#ordinal()}. */
        public FaceTextureSample faceSample(int faceOrdinal) {
            if (faceOrdinal < 0 || faceOrdinal >= FACE_COUNT) {
                return null;
            }
            return (FaceTextureSample) OBJ_ARRAY_VH.getAcquire(faces, faceOrdinal);
        }

        /** Lock-free O(1) lookup of a face's pre-baked {@link MicroMipmap} ({@code null} if not yet baked). */
        public MicroMipmap faceMipmap(Direction face) {
            return faceMipmap((face != null) ? face.ordinal() : ORD_UP);
        }

        /** Lock-free O(1) lookup of a face's pre-baked {@link MicroMipmap} by {@link Direction#ordinal()}. */
        public MicroMipmap faceMipmap(int faceOrdinal) {
            if (faceOrdinal < 0 || faceOrdinal >= FACE_COUNT) {
                return null;
            }
            return (MicroMipmap) OBJ_ARRAY_VH.getAcquire(mipmaps, faceOrdinal);
        }

        /** Pre-baked 24-bit average RGB across all baked faces ({@code 0x00RRGGBB}, zero-GC). */
        public int averageRgb() {
            return averageRgb;
        }

        /** Pre-baked 24-bit top ({@link Direction#UP}) RGB ({@code 0x00RRGGBB}, zero-GC). */
        public int topRgb() {
            return topRgb;
        }

        /** Pre-baked 24-bit horizontal side (N/S/W/E average) RGB ({@code 0x00RRGGBB}, zero-GC). */
        public int sideRgb() {
            return sideRgb;
        }

        /** Pre-baked 24-bit bottom ({@link Direction#DOWN}) RGB ({@code 0x00RRGGBB}, zero-GC). */
        public int bottomRgb() {
            return bottomRgb;
        }

        /** Returns the best pre-baked 24-bit RGB for {@code face} without allocation. */
        public int rgbForFace(Direction face) {
            if (face == null) {
                return averageRgb;
            }
            int ord = face.ordinal();
            FaceTextureSample sample = (FaceTextureSample) OBJ_ARRAY_VH.getAcquire(faces, ord);
            if (sample != null) {
                return sample.averageRgb();
            }
            if (ord == ORD_UP) {
                return topRgb;
            }
            if (ord == ORD_DOWN) {
                return bottomRgb;
            }
            return sideRgb;
        }

        /** Zero-GC level-0 UV sample for {@code face}, falling back to pre-baked face RGB if absent. */
        public int sampleArgb(Direction face, float u, float v) {
            FaceTextureSample sample = faceSample(face);
            return (sample != null) ? sample.sampleArgb(u, v) : (0xFF000000 | rgbForFace(face));
        }

        /** Zero-GC micro-mipmap UV sample at explicit {@code mipLevel}. */
        public int sampleMipArgb(Direction face, float u, float v, int mipLevel) {
            MicroMipmap mip = faceMipmap(face);
            return (mip != null) ? mip.sampleArgb(u, v, mipLevel) : (0xFF000000 | rgbForFace(face));
        }

        /** Zero-GC micro-mipmap UV sample using distance-based mip selection. */
        public int sampleMipArgbByDistance(Direction face, float u, float v, float distanceBlocks) {
            MicroMipmap mip = faceMipmap(face);
            return (mip != null)
                    ? mip.sampleArgbByDistance(u, v, distanceBlocks)
                    : (0xFF000000 | rgbForFace(face));
        }

        /** Returns true when all 6 cardinal faces and summary RGBs have been baked. */
        public boolean hasAllFacesBaked() {
            return (bakedFaceMask & ALL_FACES_MASK) == ALL_FACES_MASK;
        }

        /** Returns the number of baked faces in {@code [0, 6]}. */
        public int bakedFaceCount() {
            return Integer.bitCount(bakedFaceMask & ALL_FACES_MASK);
        }

        /**
         * Installs a face swatch + pre-baked micro-mipmap under the store's writer lock.
         * Publishes mipmap and pre-baked RGBs BEFORE releasing the face reference so lock-free
         * readers observing a non-null face are guaranteed to see consistent mipmaps and RGBs.
         *
         * @return {@code true} if this slot transitioned from {@code null} to non-null.
         */
        boolean installFaceLocked(int faceOrdinal, FaceTextureSample sample, MicroMipmap mipmap) {
            FaceTextureSample existing = (FaceTextureSample) OBJ_ARRAY_VH.getAcquire(faces, faceOrdinal);
            if (existing != null) {
                return false;
            }
            MicroMipmap resolvedMip = (mipmap != null) ? mipmap : MicroMipmap.fromSample(sample);
            OBJ_ARRAY_VH.setRelease(mipmaps, faceOrdinal, resolvedMip);
            recomputePrebakedRgbsLocked(faceOrdinal, sample);
            OBJ_ARRAY_VH.setRelease(faces, faceOrdinal, sample);
            bakedFaceMask = bakedFaceMask | (1 << faceOrdinal);
            return true;
        }

        private void recomputePrebakedRgbsLocked(int newFaceOrdinal, FaceTextureSample newSample) {
            int sumR = 0;
            int sumG = 0;
            int sumB = 0;
            int count = 0;

            int sideSumR = 0;
            int sideSumG = 0;
            int sideSumB = 0;
            int sideCount = 0;

            int resolvedTop = -1;
            int resolvedBottom = -1;

            for (int ord = 0; ord < FACE_COUNT; ord++) {
                FaceTextureSample s = (ord == newFaceOrdinal)
                        ? newSample
                        : (FaceTextureSample) OBJ_ARRAY_VH.getAcquire(faces, ord);
                if (s == null) {
                    continue;
                }
                int rgb = s.averageRgb();
                int r = (rgb >>> 16) & 0xFF;
                int g = (rgb >>> 8) & 0xFF;
                int b = rgb & 0xFF;
                sumR += r;
                sumG += g;
                sumB += b;
                count++;

                if (ord == ORD_UP) {
                    resolvedTop = rgb;
                } else if (ord == ORD_DOWN) {
                    resolvedBottom = rgb;
                } else {
                    sideSumR += r;
                    sideSumG += g;
                    sideSumB += b;
                    sideCount++;
                }
            }

            int avg = (count > 0) ? packRoundedAverageRgb(sumR, sumG, sumB, count) : FALLBACK_NEUTRAL_RGB;
            int side = (sideCount > 0) ? packRoundedAverageRgb(sideSumR, sideSumG, sideSumB, sideCount) : avg;
            this.averageRgb = avg;
            this.sideRgb = side;
            this.topRgb = (resolvedTop >= 0) ? resolvedTop : avg;
            this.bottomRgb = (resolvedBottom >= 0) ? resolvedBottom : avg;
        }
    }

    /**
     * Lock-free reader / mutex-serialized writer open-addressed identity hash table.
     *
     * <p>Keys are compared strictly by reference identity ({@code ==}) using
     * {@link System#identityHashCode(Object)}. Lookups allocate zero objects, acquire zero locks,
     * and remain linearizable across concurrent writes, resizes, and atomic {@link #clear()} swaps.
     */
    public static final class LockFreeIdentityTable<K, V> {
        private static final int MIN_CAPACITY = 16;

        private static final class Table {
            final Object[] keys;
            final Object[] values;
            final int mask;
            final int maxOccupancy;
            int size;

            Table(int capacity) {
                int cap = nextPowerOfTwo(Math.max(MIN_CAPACITY, capacity));
                this.keys = new Object[cap];
                this.values = new Object[cap];
                this.mask = cap - 1;
                // Maintain <= 50% load factor so linear probe stays ~1.08 avg probes and always terminates
                this.maxOccupancy = cap >>> 1;
            }
        }

        private final Object writeLock = new Object();
        private final int initialCapacity;
        private volatile Table table;

        public LockFreeIdentityTable(int initialCapacity) {
            this.initialCapacity = nextPowerOfTwo(Math.max(MIN_CAPACITY, initialCapacity));
            this.table = new Table(this.initialCapacity);
        }

        /** Lock-free, zero-GC O(1) identity lookup. */
        @SuppressWarnings("unchecked")
        public V get(K key) {
            if (key == null) {
                return null;
            }
            Table t = this.table;
            Object[] keys = t.keys;
            int mask = t.mask;
            int idx = mixIdentityHash(System.identityHashCode(key)) & mask;
            while (true) {
                Object k = OBJ_ARRAY_VH.getAcquire(keys, idx);
                if (k == key) {
                    return (V) OBJ_ARRAY_VH.getAcquire(t.values, idx);
                }
                if (k == null) {
                    return null;
                }
                idx = (idx + 1) & mask;
            }
        }

        /** Inserts or updates {@code key -> value} under the writer lock. */
        @SuppressWarnings("unchecked")
        public V put(K key, V value) {
            Objects.requireNonNull(key, "key");
            Objects.requireNonNull(value, "value");
            synchronized (writeLock) {
                Table t = this.table;
                int idx = findSlotForWrite(t, key);
                if (t.keys[idx] == key) {
                    V prev = (V) t.values[idx];
                    OBJ_ARRAY_VH.setRelease(t.values, idx, value);
                    return prev;
                }
                if (t.size >= t.maxOccupancy) {
                    t = growLocked(t);
                    idx = findSlotForWrite(t, key);
                }
                // Release value BEFORE key so lock-free readers seeing key always observe value
                OBJ_ARRAY_VH.setRelease(t.values, idx, value);
                OBJ_ARRAY_VH.setRelease(t.keys, idx, key);
                t.size++;
                return null;
            }
        }

        /** Inserts {@code value} only if {@code key} is absent; returns the canonical stored value. */
        @SuppressWarnings("unchecked")
        public V putIfAbsent(K key, V value) {
            Objects.requireNonNull(key, "key");
            Objects.requireNonNull(value, "value");
            synchronized (writeLock) {
                Table t = this.table;
                int idx = findSlotForWrite(t, key);
                if (t.keys[idx] == key) {
                    return (V) t.values[idx];
                }
                if (t.size >= t.maxOccupancy) {
                    t = growLocked(t);
                    idx = findSlotForWrite(t, key);
                }
                OBJ_ARRAY_VH.setRelease(t.values, idx, value);
                OBJ_ARRAY_VH.setRelease(t.keys, idx, key);
                t.size++;
                return value;
            }
        }

        /** Atomically drops all entries without mutating any snapshot visible to active readers. */
        public void clear() {
            synchronized (writeLock) {
                this.table = new Table(this.initialCapacity);
            }
        }

        /** Returns the approximate current number of mapped identity keys. */
        public int size() {
            return this.table.size;
        }

        private static int findSlotForWrite(Table t, Object key) {
            Object[] keys = t.keys;
            int mask = t.mask;
            int idx = mixIdentityHash(System.identityHashCode(key)) & mask;
            while (true) {
                Object k = keys[idx];
                if (k == null || k == key) {
                    return idx;
                }
                idx = (idx + 1) & mask;
            }
        }

        private Table growLocked(Table oldTable) {
            int newCap = oldTable.keys.length << 1;
            Table next = new Table(newCap);
            Object[] oldKeys = oldTable.keys;
            Object[] oldValues = oldTable.values;
            for (int i = 0; i < oldKeys.length; i++) {
                Object k = oldKeys[i];
                if (k != null) {
                    int idx = findSlotForWrite(next, k);
                    next.keys[idx] = k;
                    next.values[idx] = oldValues[i];
                    next.size++;
                }
            }
            this.table = next;
            return next;
        }
    }

    /**
     * Lock-free reader / mutex-serialized writer 2-level flat paged array indexed by dense integer
     * state IDs (such as {@link Block#getId(BlockState)}).
     *
     * <p>Reads execute in 2 direct array loads with zero hashing, zero locking, and zero allocations,
     * while allocating pages lazily (256 slots = 1 KB/page) to stay lean even in 300+ mod packs.
     */
    public static final class LockFreePagedIdTable<V> {
        static final int PAGE_SHIFT = 8;
        static final int PAGE_SIZE = 1 << PAGE_SHIFT;
        static final int PAGE_MASK = PAGE_SIZE - 1;
        static final int MAX_SUPPORTED_ID = (4096 * PAGE_SIZE) - 1; // 1,048,575 max block states

        private static final Object[][] EMPTY_PAGES = new Object[0][];

        private final Object writeLock = new Object();
        private volatile Object[][] pages = EMPTY_PAGES;

        /** Lock-free, zero-GC O(1) lookup by dense integer ID (2 array loads). */
        @SuppressWarnings("unchecked")
        public V get(int id) {
            if (id < 0) {
                return null;
            }
            Object[][] dir = this.pages;
            int pageIdx = id >>> PAGE_SHIFT;
            if (pageIdx >= dir.length) {
                return null;
            }
            Object[] page = (Object[]) OBJ_ARRAY_VH.getAcquire(dir, pageIdx);
            if (page == null) {
                return null;
            }
            return (V) OBJ_ARRAY_VH.getAcquire(page, id & PAGE_MASK);
        }

        /** Stores {@code value} at {@code id} under the writer lock. */
        public void put(int id, V value) {
            if (id < 0 || id > MAX_SUPPORTED_ID || value == null) {
                return;
            }
            synchronized (writeLock) {
                int pageIdx = id >>> PAGE_SHIFT;
                Object[][] dir = this.pages;
                if (pageIdx >= dir.length) {
                    int newLen = Math.max(pageIdx + 1, Math.max(8, dir.length << 1));
                    Object[][] expanded = new Object[newLen][];
                    System.arraycopy(dir, 0, expanded, 0, dir.length);
                    this.pages = expanded;
                    dir = expanded;
                }
                Object[] page = (Object[]) OBJ_ARRAY_VH.getAcquire(dir, pageIdx);
                if (page == null) {
                    page = new Object[PAGE_SIZE];
                    OBJ_ARRAY_VH.setRelease(dir, pageIdx, page);
                }
                OBJ_ARRAY_VH.setRelease(page, id & PAGE_MASK, value);
            }
        }

        /** Atomically drops all pages in O(1) without interfering with active readers. */
        public void clear() {
            synchronized (writeLock) {
                this.pages = EMPTY_PAGES;
            }
        }
    }

    /**
     * Pure-Java dual-indexed bounded appearance store combining {@link LockFreeIdentityTable}
     * (reference-identity lookup), {@link LockFreePagedIdTable} (flat integer ID lookup),
     * bounded capacity eviction, and O(1) reload-token invalidation.
     */
    public static final class AppearanceStore<K> {
        private record TrackedEntry<K>(K key, int stateId, BlockAppearance appearance) {
        }

        private final int maxEntries;
        private final Object writeLock = new Object();
        private final AtomicInteger faceCount = new AtomicInteger(0);
        private final AtomicLong generation = new AtomicLong(0L);
        private final ArrayList<TrackedEntry<K>> insertionOrder = new ArrayList<>(128);

        private volatile LockFreeIdentityTable<K, BlockAppearance> identityTable;
        private volatile LockFreePagedIdTable<BlockAppearance> idTable;
        private volatile Object reloadToken;

        public AppearanceStore(int maxEntries) {
            this.maxEntries = Math.max(1, maxEntries);
            int initialTableCap = Math.min(1024, nextPowerOfTwo(Math.max(32, this.maxEntries)));
            this.identityTable = new LockFreeIdentityTable<>(initialTableCap);
            this.idTable = new LockFreePagedIdTable<>();
        }

        /** Lock-free, zero-GC identity lookup of the {@link BlockAppearance} for {@code key}. */
        public BlockAppearance getByKey(K key) {
            return identityTable.get(key);
        }

        /** Lock-free, zero-GC flat-array lookup by dense integer ID. */
        public BlockAppearance getById(int stateId) {
            return idTable.get(stateId);
        }

        /** Lock-free, zero-GC lookup of one cached face by reference identity. */
        public FaceTextureSample getFaceByKey(K key, int faceOrdinal) {
            BlockAppearance entry = identityTable.get(key);
            return (entry != null) ? entry.faceSample(faceOrdinal) : null;
        }

        /** Lock-free, zero-GC lookup of one cached face by dense integer ID. */
        public FaceTextureSample getFaceById(int stateId, int faceOrdinal) {
            BlockAppearance entry = idTable.get(stateId);
            return (entry != null) ? entry.faceSample(faceOrdinal) : null;
        }

        /**
         * Stores a face swatch (and its pre-baked micro-mipmap) for {@code (key, stateId, faceOrdinal)},
         * enforcing {@link #maxEntries()} without blocking concurrent readers.
         *
         * @return the canonical {@link FaceTextureSample} stored for this face.
         */
        public FaceTextureSample putFace(K key, int stateId, int faceOrdinal, FaceTextureSample sample) {
            Objects.requireNonNull(key, "key");
            Objects.requireNonNull(sample, "sample");
            MicroMipmap mip = MicroMipmap.fromSample(sample);
            synchronized (writeLock) {
                BlockAppearance entry = identityTable.get(key);
                if (entry != null) {
                    FaceTextureSample existing = entry.faceSample(faceOrdinal);
                    if (existing != null) {
                        return existing;
                    }
                }
                if (faceCount.get() >= maxEntries) {
                    evictOldestHalfLocked();
                    entry = identityTable.get(key);
                    if (entry != null) {
                        FaceTextureSample existing = entry.faceSample(faceOrdinal);
                        if (existing != null) {
                            return existing;
                        }
                    }
                }
                if (entry == null) {
                    entry = new BlockAppearance();
                    identityTable.put(key, entry);
                    if (stateId >= 0) {
                        idTable.put(stateId, entry);
                    }
                    insertionOrder.add(new TrackedEntry<>(key, stateId, entry));
                } else if (stateId >= 0 && idTable.get(stateId) == null) {
                    idTable.put(stateId, entry);
                }
                if (entry.installFaceLocked(faceOrdinal, sample, mip)) {
                    faceCount.incrementAndGet();
                }
                FaceTextureSample canonical = entry.faceSample(faceOrdinal);
                return (canonical != null) ? canonical : sample;
            }
        }

        /**
         * Stores a complete pre-baked {@link BlockAppearance} for {@code (key, stateId)} under the
         * writer lock, enforcing {@link #maxEntries()}.
         */
        public BlockAppearance putAppearance(K key, int stateId, BlockAppearance appearance) {
            Objects.requireNonNull(key, "key");
            Objects.requireNonNull(appearance, "appearance");
            synchronized (writeLock) {
                int incomingFaces = Math.max(1, appearance.bakedFaceCount());
                if (faceCount.get() + incomingFaces > maxEntries) {
                    evictToFitLocked(incomingFaces);
                }
                BlockAppearance existing = identityTable.get(key);
                if (existing != null) {
                    int delta = 0;
                    for (int ord = 0; ord < FACE_COUNT; ord++) {
                        FaceTextureSample s = appearance.faceSample(ord);
                        if (s != null && existing.installFaceLocked(ord, s, appearance.faceMipmap(ord))) {
                            delta++;
                        }
                    }
                    if (delta > 0) {
                        faceCount.addAndGet(delta);
                    }
                    if (stateId >= 0 && idTable.get(stateId) == null) {
                        idTable.put(stateId, existing);
                    }
                    return existing;
                }
                identityTable.put(key, appearance);
                if (stateId >= 0) {
                    idTable.put(stateId, appearance);
                }
                insertionOrder.add(new TrackedEntry<>(key, stateId, appearance));
                faceCount.addAndGet(appearance.bakedFaceCount());
                return appearance;
            }
        }

        /**
         * Clears all cached entries if {@code token} differs by identity from the last observed
         * reload token. Returns {@code true} if an invalidation occurred.
         *
         * <p>Zero-GC, lock-free fast path when {@code token == reloadToken}.
         */
        public boolean invalidateIfTokenChanged(Object token) {
            if (token == null || token == this.reloadToken) {
                return false;
            }
            synchronized (writeLock) {
                if (token == this.reloadToken) {
                    return false;
                }
                boolean hadToken = (this.reloadToken != null);
                this.reloadToken = token;
                if (hadToken || faceCount.get() > 0) {
                    clearLocked();
                    return true;
                }
                return false;
            }
        }

        /** Clears all cached entries atomically and bumps {@link #generation()}. */
        public void clear() {
            synchronized (writeLock) {
                clearLocked();
            }
        }

        /** Returns the current number of cached {@code (state, face)} entries. */
        public int size() {
            return faceCount.get();
        }

        /** Returns the maximum bounded face entry count. */
        public int maxEntries() {
            return maxEntries;
        }

        /** Returns the monotonic invalidation generation counter. */
        public long generation() {
            return generation.get();
        }

        private void clearLocked() {
            int initialTableCap = Math.min(1024, nextPowerOfTwo(Math.max(32, maxEntries)));
            this.identityTable = new LockFreeIdentityTable<>(initialTableCap);
            this.idTable = new LockFreePagedIdTable<>();
            this.insertionOrder.clear();
            this.faceCount.set(0);
            this.generation.incrementAndGet();
        }

        private void evictOldestHalfLocked() {
            int targetKeep = maxEntries >>> 1;
            evictToTargetLocked(targetKeep);
        }

        private void evictToFitLocked(int incomingFaces) {
            int targetKeep = Math.max(0, Math.min(maxEntries - incomingFaces, maxEntries >>> 1));
            evictToTargetLocked(targetKeep);
        }

        private void evictToTargetLocked(int targetKeepFaces) {
            if (targetKeepFaces <= 0 || insertionOrder.isEmpty()) {
                clearLocked();
                return;
            }
            int keepFrom = insertionOrder.size();
            int keptFaces = 0;
            for (int i = insertionOrder.size() - 1; i >= 0; i--) {
                int entryFaces = insertionOrder.get(i).appearance.bakedFaceCount();
                if (keptFaces + entryFaces > targetKeepFaces) {
                    break;
                }
                keptFaces += entryFaces;
                keepFrom = i;
            }

            int initialTableCap = Math.min(1024, nextPowerOfTwo(Math.max(32, Math.max(maxEntries, keptFaces * 2))));
            LockFreeIdentityTable<K, BlockAppearance> freshIdentity = new LockFreeIdentityTable<>(initialTableCap);
            LockFreePagedIdTable<BlockAppearance> freshIds = new LockFreePagedIdTable<>();
            ArrayList<TrackedEntry<K>> retained = new ArrayList<>(insertionOrder.size() - keepFrom + 16);

            for (int i = keepFrom; i < insertionOrder.size(); i++) {
                TrackedEntry<K> e = insertionOrder.get(i);
                freshIdentity.put(e.key, e.appearance);
                if (e.stateId >= 0) {
                    freshIds.put(e.stateId, e.appearance);
                }
                retained.add(e);
            }

            this.identityTable = freshIdentity;
            this.idTable = freshIds;
            this.insertionOrder.clear();
            this.insertionOrder.addAll(retained);
            this.faceCount.set(keptFaces);
        }
    }

    /**
     * Thread-safe bounded LRU cache backed by an access-ordered {@link LinkedHashMap}.
     * Exposed as a reusable pure-Java primitive for direct unit testing and compatibility.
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

    // -------------------------------------------------------------------------
    // Hot-Path Lookups (Lock-Free, Zero-GC on Cache Hit)
    // -------------------------------------------------------------------------

    /**
     * Resolves and caches the untinted {@link FaceTextureSample} for {@code (state, hitFace)}.
     *
     * <p>Hot cache hits are 100% lock-free and zero-GC via reference-identity lookup (no
     * {@link FaceCacheKey} allocation and no synchronized lock). Never holds any lock while
     * querying Minecraft models or reading sprite pixels, and automatically invalidates on
     * resource-pack reloads.
     */
    public FaceTextureSample sampleBlockFace(ClientLevel level, BlockPos pos, BlockState state, Direction hitFace) {
        if (state == null) {
            return NULL_STATE_FALLBACK;
        }
        if (level != null) {
            syncMinecraftModelSetsIfNeeded();
        }
        Direction face = (hitFace != null) ? hitFace : Direction.UP;
        int faceOrdinal = face.ordinal();

        FaceTextureSample cached = store.getFaceByKey(state, faceOrdinal);
        if (cached != null) {
            return cached;
        }
        return sampleBlockFaceMiss(level, pos, state, face, faceOrdinal);
    }

    private FaceTextureSample sampleBlockFaceMiss(
            ClientLevel level, BlockPos pos, BlockState state, Direction face, int faceOrdinal) {
        FaceTextureSample resolved = extractBlockFaceUncached(level, pos, state, face);
        int stateId = safeBlockStateId(state);
        return store.putFace(state, stateId, faceOrdinal, resolved);
    }

    /**
     * Fast flat-array ID-indexed variant of {@link #sampleBlockFace(ClientLevel, BlockPos, BlockState, Direction)}
     * for callers that already hold {@code stateId = Block.getId(state)}.
     *
     * <p>Tries the 2-load flat paged array first (zero hashing, zero locks, zero GC) and falls back
     * seamlessly to identity lookup and cold extraction on miss.
     */
    public FaceTextureSample sampleBlockFaceById(
            ClientLevel level, BlockPos pos, int stateId, BlockState state, Direction hitFace) {
        if (state == null) {
            return NULL_STATE_FALLBACK;
        }
        if (level != null) {
            syncMinecraftModelSetsIfNeeded();
        }
        Direction face = (hitFace != null) ? hitFace : Direction.UP;
        int faceOrdinal = face.ordinal();

        if (stateId >= 0) {
            FaceTextureSample byId = store.getFaceById(stateId, faceOrdinal);
            if (byId != null) {
                return byId;
            }
        }
        return sampleBlockFace(level, pos, state, face);
    }

    /**
     * Lock-free, zero-GC cache-only lookup by {@link BlockState} identity and {@link Direction}.
     * Returns {@code null} on cache miss without triggering model extraction.
     */
    public FaceTextureSample getCachedFace(BlockState state, Direction hitFace) {
        if (state == null) {
            return null;
        }
        int faceOrdinal = (hitFace != null) ? hitFace.ordinal() : ORD_UP;
        return store.getFaceByKey(state, faceOrdinal);
    }

    /**
     * Lock-free, zero-GC cache-only lookup by flat {@link Block#getId(BlockState)} index and face.
     * Returns {@code null} on cache miss.
     */
    public FaceTextureSample getCachedFaceByStateId(int stateId, Direction hitFace) {
        int faceOrdinal = (hitFace != null) ? hitFace.ordinal() : ORD_UP;
        return store.getFaceById(stateId, faceOrdinal);
    }

    /**
     * Lock-free, zero-GC cache-only lookup of a {@link BlockAppearance} by {@link BlockState} identity.
     */
    public BlockAppearance getCachedAppearance(BlockState state) {
        return (state != null) ? store.getByKey(state) : null;
    }

    /**
     * Lock-free, zero-GC cache-only lookup of a {@link BlockAppearance} by flat {@link Block#getId(BlockState)}.
     */
    public BlockAppearance getCachedAppearanceByStateId(int stateId) {
        return store.getById(stateId);
    }

    /**
     * Returns a fully pre-baked 6-face {@link BlockAppearance} (all 6 swatches, micro-mipmaps, and
     * pre-baked {@code averageRgb}/{@code topRgb}/{@code sideRgb}/{@code bottomRgb}) for {@code state}.
     *
     * <p>Zero-GC and lock-free once baked.
     */
    public BlockAppearance getBlockAppearance(ClientLevel level, BlockPos pos, BlockState state) {
        if (state == null) {
            return BlockAppearance.solidColor(FALLBACK_NEUTRAL_RGB, false, false, 0);
        }
        if (level != null) {
            syncMinecraftModelSetsIfNeeded();
        }
        BlockAppearance existing = store.getByKey(state);
        if (existing != null && existing.hasAllFacesBaked()) {
            return existing;
        }
        int stateId = safeBlockStateId(state);
        for (Direction dir : ALL_DIRECTIONS) {
            int ord = dir.ordinal();
            if (existing == null || existing.faceSample(ord) == null) {
                FaceTextureSample sample = extractBlockFaceUncached(level, pos, state, dir);
                store.putFace(state, stateId, ord, sample);
            }
        }
        BlockAppearance baked = store.getByKey(state);
        return (baked != null) ? baked : BlockAppearance.solidColor(FALLBACK_NEUTRAL_RGB, false, false, 0);
    }

    /**
     * Zero-GC hot lookup sampling a distance-selected micro-mipmap texel for {@code (state, hitFace)}.
     */
    public int sampleBlockFaceMipArgb(
            ClientLevel level,
            BlockPos pos,
            BlockState state,
            Direction hitFace,
            float u,
            float v,
            float distanceBlocks
    ) {
        if (state == null) {
            return 0xFF000000 | FALLBACK_NEUTRAL_RGB;
        }
        if (level != null) {
            syncMinecraftModelSetsIfNeeded();
        }
        Direction face = (hitFace != null) ? hitFace : Direction.UP;
        int ord = face.ordinal();
        BlockAppearance appearance = store.getByKey(state);
        if (appearance != null) {
            MicroMipmap mip = appearance.faceMipmap(ord);
            if (mip != null) {
                return mip.sampleArgbByDistance(u, v, distanceBlocks);
            }
        }
        FaceTextureSample sample = sampleBlockFace(level, pos, state, face);
        appearance = store.getByKey(state);
        if (appearance != null) {
            MicroMipmap mip = appearance.faceMipmap(ord);
            if (mip != null) {
                return mip.sampleArgbByDistance(u, v, distanceBlocks);
            }
        }
        return sample.sampleArgb(u, v);
    }

    /** Returns the pre-baked 24-bit average RGB across all 6 faces of {@code state} (zero-GC on hit). */
    public int sampleAverageRgb(ClientLevel level, BlockPos pos, BlockState state) {
        return getBlockAppearance(level, pos, state).averageRgb();
    }

    /** Returns the pre-baked 24-bit top ({@link Direction#UP}) RGB of {@code state} (zero-GC on hit). */
    public int sampleTopRgb(ClientLevel level, BlockPos pos, BlockState state) {
        return getBlockAppearance(level, pos, state).topRgb();
    }

    /** Returns the pre-baked 24-bit side (N/S/W/E average) RGB of {@code state} (zero-GC on hit). */
    public int sampleSideRgb(ClientLevel level, BlockPos pos, BlockState state) {
        return getBlockAppearance(level, pos, state).sideRgb();
    }

    /** Returns the pre-baked 24-bit bottom ({@link Direction#DOWN}) RGB of {@code state} (zero-GC on hit). */
    public int sampleBottomRgb(ClientLevel level, BlockPos pos, BlockState state) {
        return getBlockAppearance(level, pos, state).bottomRgb();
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

    // -------------------------------------------------------------------------
    // Resource-Pack Reload Invalidation & Cache Management
    // -------------------------------------------------------------------------

    /** Clears all cached swatches, micro-mipmaps, and pre-baked RGBs on resource-pack reload. */
    @Override
    public void onResourceManagerReload(ResourceManager resourceManager) {
        clearCache();
    }

    /**
     * Checks Minecraft's active {@link ModelManager} for a swapped {@link BlockStateModelSet} or
     * {@link FluidStateModelSet} (which MC 26.4 replaces atomically on every resource-pack reload)
     * and invalidates cached entries if a reload occurred.
     *
     * @return {@code true} if the cache was invalidated due to a detected reload.
     */
    public boolean checkResourceReload() {
        try {
            return syncMinecraftModelSetsIfNeeded();
        } catch (Throwable ignored) {
            return false;
        }
    }

    /**
     * Pure-Java reload-token invalidation hook: clears the cache if {@code reloadToken} differs
     * by object identity from the previously observed token.
     */
    public boolean invalidateIfTokenChanged(Object reloadToken) {
        return store.invalidateIfTokenChanged(reloadToken);
    }

    /** Clears all cached face swatches. Call on client resource reload or logout/disconnect. */
    public void clearCache() {
        synchronized (reloadSyncLock) {
            this.observedBlockModelSet = null;
            this.observedFluidModelSet = null;
            store.clear();
        }
    }

    /** Returns the current number of cached face entries. */
    public int cacheSize() {
        return store.size();
    }

    /** Returns the maximum bounded face entry count for this cache instance. */
    public int maxEntries() {
        return store.maxEntries();
    }

    /** Returns the monotonic invalidation generation counter (bumped on every clear/reload). */
    public long reloadGeneration() {
        return store.generation();
    }

    private boolean syncMinecraftModelSetsIfNeeded() {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return false;
        }
        ModelManager mm = mc.getModelManager();
        if (mm == null) {
            return false;
        }
        BlockStateModelSet currentBlocks = mm.getBlockStateModelSet();
        FluidStateModelSet currentFluids = mm.getFluidStateModelSet();
        if (currentBlocks == this.observedBlockModelSet && currentFluids == this.observedFluidModelSet) {
            return false;
        }
        synchronized (reloadSyncLock) {
            if (currentBlocks == this.observedBlockModelSet && currentFluids == this.observedFluidModelSet) {
                return false;
            }
            boolean hadPriorModelSet = (this.observedBlockModelSet != null || this.observedFluidModelSet != null);
            this.observedBlockModelSet = currentBlocks;
            this.observedFluidModelSet = currentFluids;
            if (hadPriorModelSet || store.size() > 0) {
                store.clear();
                return true;
            }
            return false;
        }
    }

    // -------------------------------------------------------------------------
    // High-Throughput Per-Pixel Shading, Blending & Downsampling Kernels
    // -------------------------------------------------------------------------

    /**
     * Pure-Java ARGB tinting, directional cardinal face shading, and Minecraft block/sky lightmap math.
     *
     * <p>Preserves the input alpha channel unchanged and uses precomputed lightmap LUTs and exact
     * integer division-free tint multiplication for zero-GC, bit-accurate shading.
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
        int a = argb & 0xFF000000;
        int r = (argb >>> 16) & 0xFF;
        int g = (argb >>> 8) & 0xFF;
        int b = argb & 0xFF;

        // 1. Apply biome/block RGB tint (exact bit-for-bit equivalent of (c * tc + 127) / 255)
        if (tintRgb != -1) {
            int maskedTint = tintRgb & 0x00FFFFFF;
            if (maskedTint != UNTINTED_RGB) {
                int pr = r * ((maskedTint >>> 16) & 0xFF) + 128;
                int pg = g * ((maskedTint >>> 8) & 0xFF) + 128;
                int pb = b * (maskedTint & 0xFF) + 128;
                r = (pr + (pr >>> 8)) >>> 8;
                g = (pg + (pg >>> 8)) >>> 8;
                b = (pb + (pb >>> 8)) >>> 8;
            }
        }

        // 2. Fast range clamping
        float clampedShade = (shade >= 0.0f && shade <= 2.0f) ? shade : clampShadeSlow(shade);
        int clampedBlock = ((blockLight & ~15) == 0) ? blockLight : (blockLight < 0 ? 0 : 15);
        int clampedSky = ((skyLight & ~15) == 0) ? skyLight : (skyLight < 0 ? 0 : 15);

        // 3. Hot path: precomputed 256-entry frame lightmap (stride-4 shift index, < 220B for C2 inlining)
        SkyDarkenLightmap lm = cachedLightmap;
        if (lm.rawSkyDarken != skyDarken) {
            return applyTintAndLightMiss(a, r, g, b, clampedShade, clampedBlock, clampedSky, skyDarken);
        }
        int off = ((clampedBlock << 4) | clampedSky) << 2;
        float[] tbl = lm.rgbTable;
        int outR = (int) (r * tbl[off] * clampedShade + 0.5f);
        int outG = (int) (g * tbl[off + 1] * clampedShade + 0.5f);
        int outB = (int) (b * tbl[off + 2] * clampedShade + 0.5f);
        if (outR > 255) {
            outR = 255;
        }
        if (outG > 255) {
            outG = 255;
        }
        if (outB > 255) {
            outB = 255;
        }
        return a | (outR << 16) | (outG << 8) | outB;
    }

    private static int applyTintAndLightMiss(
            int a, int r, int g, int b, float clampedShade, int clampedBlock, int clampedSky, float skyDarken) {
        float lightR;
        float lightG;
        float lightB;
        if (skyDarken == lastMissSkyDarken && Float.isFinite(skyDarken)) {
            SkyDarkenLightmap lm = new SkyDarkenLightmap(skyDarken);
            cachedLightmap = lm;
            int off = ((clampedBlock << 4) | clampedSky) << 2;
            float[] tbl = lm.rgbTable;
            lightR = tbl[off];
            lightG = tbl[off + 1];
            lightB = tbl[off + 2];
        } else {
            lastMissSkyDarken = skyDarken;
            float darken = normalizeSkyDarken(skyDarken);
            float skyIntensity = SKY_CURVE[clampedSky] * (1.0f - 0.65f * darken);
            float skyR = skyIntensity * (1.0f - 0.12f * darken);
            float skyG = skyIntensity * (1.0f - 0.05f * darken);
            float skyB = skyIntensity * (1.0f + 0.06f * darken);
            lightR = combineLightFast(skyR, BLOCK_LIGHT_R[clampedBlock], INV_BLOCK_LIGHT_R[clampedBlock]);
            lightG = combineLightFast(skyG, BLOCK_LIGHT_G[clampedBlock], INV_BLOCK_LIGHT_G[clampedBlock]);
            lightB = combineLightFast(skyB, BLOCK_LIGHT_B[clampedBlock], INV_BLOCK_LIGHT_B[clampedBlock]);
        }
        int outR = (int) (r * lightR * clampedShade + 0.5f);
        int outG = (int) (g * lightG * clampedShade + 0.5f);
        int outB = (int) (b * lightB * clampedShade + 0.5f);
        if (outR > 255) {
            outR = 255;
        }
        if (outG > 255) {
            outG = 255;
        }
        if (outB > 255) {
            outB = 255;
        }
        return a | (outR << 16) | (outG << 8) | outB;
    }

    /**
     * Standard Porter-Duff source-over alpha compositing ({@code fgArgb} over {@code bgArgb}).
     * Uses exact integer shift math for opaque backgrounds (compact for C2 inlining) and exact
     * scaled integer Porter-Duff for translucent-over-translucent compositing.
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
        if (ba == 255) {
            int invFa = 255 - fa;
            int pr = ((fgArgb >>> 16) & 0xFF) * fa + ((bgArgb >>> 16) & 0xFF) * invFa + 128;
            int pg = ((fgArgb >>> 8) & 0xFF) * fa + ((bgArgb >>> 8) & 0xFF) * invFa + 128;
            int pb = (fgArgb & 0xFF) * fa + (bgArgb & 0xFF) * invFa + 128;
            int outR = (pr + (pr >>> 8)) >>> 8;
            int outG = (pg + (pg >>> 8)) >>> 8;
            int outB = (pb + (pb >>> 8)) >>> 8;
            return 0xFF000000 | (outR << 16) | (outG << 8) | outB;
        }
        return alphaBlendTranslucentOverTranslucent(fa, ba, fgArgb, bgArgb);
    }

    private static int alphaBlendTranslucentOverTranslucent(int fa, int ba, int fgArgb, int bgArgb) {
        int invFa = 255 - fa;
        int wF = fa * 255;
        int wB = ba * invFa;
        int outAScaled = wF + wB; // in [1 .. 65025]
        int half = outAScaled >>> 1;
        int outR = (((fgArgb >>> 16) & 0xFF) * wF + ((bgArgb >>> 16) & 0xFF) * wB + half) / outAScaled;
        int outG = (((fgArgb >>> 8) & 0xFF) * wF + ((bgArgb >>> 8) & 0xFF) * wB + half) / outAScaled;
        int outB = ((fgArgb & 0xFF) * wF + (bgArgb & 0xFF) * wB + half) / outAScaled;
        int pa = outAScaled + 128;
        int outAByte = (pa + (pa >>> 8)) >>> 8;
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
            return EMPTY_INTS;
        }
        if (srcPixels.length < srcW * srcH) {
            return EMPTY_INTS;
        }
        if (srcW == dstW && srcH == dstH) {
            int[] copy = new int[srcW * srcH];
            System.arraycopy(srcPixels, 0, copy, 0, copy.length);
            return copy;
        }

        int[] dst = new int[dstW * dstH];
        if (srcW == (dstW << 1) && srcH == (dstH << 1)) {
            downsample2x2Into(srcPixels, 0, srcW, srcH, dst, 0, dstW, dstH);
            return dst;
        }
        downsampleGeneralInto(srcPixels, 0, srcW, srcH, dst, 0, dstW, dstH);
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
        int n = argbPixels.length;
        // 32-bit int fast path for swatches <= 32,768 pixels (max weighted sum < 2^31)
        if (n <= 32768) {
            int sumR = 0;
            int sumG = 0;
            int sumB = 0;
            int weight = 0;
            int fallbackR = 0;
            int fallbackG = 0;
            int fallbackB = 0;

            for (int i = 0; i < n; i++) {
                int argb = argbPixels[i];
                int a = (argb >>> 24) & 0xFF;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                int b = argb & 0xFF;
                fallbackR += r;
                fallbackG += g;
                fallbackB += b;
                if (a > 16) {
                    sumR += r * a;
                    sumG += g * a;
                    sumB += b * a;
                    weight += a;
                }
            }
            if (weight > 0) {
                int half = weight >>> 1;
                return (clampByte((sumR + half) / weight) << 16)
                        | (clampByte((sumG + half) / weight) << 8)
                        | clampByte((sumB + half) / weight);
            }
            int half = n >>> 1;
            return (clampByte((fallbackR + half) / n) << 16)
                    | (clampByte((fallbackG + half) / n) << 8)
                    | clampByte((fallbackB + half) / n);
        }

        long sumR = 0;
        long sumG = 0;
        long sumB = 0;
        long weight = 0;
        long fallbackR = 0;
        long fallbackG = 0;
        long fallbackB = 0;

        for (int i = 0; i < n; i++) {
            int argb = argbPixels[i];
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
        if (weight > 0) {
            long half = weight >>> 1;
            return (clampByte((int) ((sumR + half) / weight)) << 16)
                    | (clampByte((int) ((sumG + half) / weight)) << 8)
                    | clampByte((int) ((sumB + half) / weight));
        }
        int half = n >>> 1;
        return (clampByte((int) ((fallbackR + half) / n)) << 16)
                | (clampByte((int) ((fallbackG + half) / n)) << 8)
                | clampByte((int) ((fallbackB + half) / n));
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
        return finalizeSampleFromOwnedPixels(pixels, dstW, dstH, tintIndex, layerTranslucent, layerCutout, lightEmission);
    }

    /**
     * Single-pass alpha classification + alpha-weighted {@code averageRgb} computation over an
     * already-sized swatch buffer (eliminates redundant passes and extra copies on sprite extract).
     */
    private static FaceTextureSample finalizeSampleFromOwnedPixels(
            int[] pixels,
            int dstW,
            int dstH,
            int tintIndex,
            boolean layerTranslucent,
            boolean layerCutout,
            int lightEmission
    ) {
        int n = pixels.length;
        boolean hasTransparentHoles = false;
        boolean hasPartialAlpha = false;
        int sumR = 0;
        int sumG = 0;
        int sumB = 0;
        int weight = 0;
        int fallbackR = 0;
        int fallbackG = 0;
        int fallbackB = 0;

        for (int i = 0; i < n; i++) {
            int argb = pixels[i];
            int a = (argb >>> 24) & 0xFF;
            int r = (argb >>> 16) & 0xFF;
            int g = (argb >>> 8) & 0xFF;
            int b = argb & 0xFF;

            fallbackR += r;
            fallbackG += g;
            fallbackB += b;

            if (a < 16) {
                hasTransparentHoles = true;
            } else {
                if (a < 245) {
                    hasPartialAlpha = true;
                }
                if (a > 16) {
                    sumR += r * a;
                    sumG += g * a;
                    sumB += b * a;
                    weight += a;
                }
            }
        }

        int avgRgb;
        if (weight > 0) {
            int half = weight >>> 1;
            avgRgb = (clampByte((sumR + half) / weight) << 16)
                    | (clampByte((sumG + half) / weight) << 8)
                    | clampByte((sumB + half) / weight);
        } else if (n > 0) {
            int half = n >>> 1;
            avgRgb = (clampByte((fallbackR + half) / n) << 16)
                    | (clampByte((fallbackG + half) / n) << 8)
                    | clampByte((fallbackB + half) / n);
        } else {
            avgRgb = FALLBACK_NEUTRAL_RGB;
        }

        boolean translucent = layerTranslucent || hasPartialAlpha;
        boolean cutout = !translucent && (layerCutout || hasTransparentHoles);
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
        ArrayList<BlockStateModelPart> parts = MODEL_PARTS_SCRATCH.get();
        parts.clear();
        BakedQuad chosen;
        try {
            if (level != null) {
                model.collectParts(level, safePos, state, random, parts);
            }
            if (parts.isEmpty()) {
                model.collectParts(random, parts);
            }
            chosen = selectRepresentativeQuad(parts, hitFace);
        } finally {
            parts.clear();
        }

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
     * Selects the best representative {@link BakedQuad} for {@code hitFace} with zero list allocations:
     * <ol>
     *   <li>Quads from {@code part.getQuads(hitFace)}.</li>
     *   <li>Fallback: quads from {@code part.getQuads(null)} whose {@code direction() == hitFace}.</li>
     *   <li>Fallback: any quad from {@code part.getQuads(null)} (cross models, flowers, torches).</li>
     * </ol>
     * Prefers an opaque/solid base quad over a mostly-transparent overlay quad (e.g. grass side).
     */
    private static BakedQuad selectRepresentativeQuad(List<BlockStateModelPart> parts, Direction hitFace) {
        int partCount = parts.size();
        if (partCount == 0) {
            return null;
        }

        // Pass 1: directional face quads
        BakedQuad firstReadable = null;
        boolean foundAnyFaceQuad = false;
        for (int i = 0; i < partCount; i++) {
            BlockStateModelPart part = parts.get(i);
            if (part == null) {
                continue;
            }
            List<BakedQuad> q = part.getQuads(hitFace);
            if (q == null || q.isEmpty()) {
                continue;
            }
            foundAnyFaceQuad = true;
            for (int j = 0, qSize = q.size(); j < qSize; j++) {
                BakedQuad quad = q.get(j);
                if (!hasReadableSprite(quad)) {
                    continue;
                }
                if (firstReadable == null) {
                    firstReadable = quad;
                }
                if (isSolidOrOpaqueQuad(quad)) {
                    return quad;
                }
            }
        }
        if (foundAnyFaceQuad) {
            return firstReadable;
        }

        // Pass 2: unculled quads facing hitFace
        boolean foundMatchingUnculled = false;
        for (int i = 0; i < partCount; i++) {
            BlockStateModelPart part = parts.get(i);
            if (part == null) {
                continue;
            }
            List<BakedQuad> unculled = part.getQuads(null);
            if (unculled == null || unculled.isEmpty()) {
                continue;
            }
            for (int j = 0, uSize = unculled.size(); j < uSize; j++) {
                BakedQuad quad = unculled.get(j);
                if (quad == null || quad.direction() != hitFace) {
                    continue;
                }
                foundMatchingUnculled = true;
                if (!hasReadableSprite(quad)) {
                    continue;
                }
                if (firstReadable == null) {
                    firstReadable = quad;
                }
                if (isSolidOrOpaqueQuad(quad)) {
                    return quad;
                }
            }
        }
        if (foundMatchingUnculled) {
            return firstReadable;
        }

        // Pass 3: any unculled quad (cross models, flowers, torches)
        for (int i = 0; i < partCount; i++) {
            BlockStateModelPart part = parts.get(i);
            if (part == null) {
                continue;
            }
            List<BakedQuad> unculled = part.getQuads(null);
            if (unculled == null || unculled.isEmpty()) {
                continue;
            }
            for (int j = 0, uSize = unculled.size(); j < uSize; j++) {
                BakedQuad quad = unculled.get(j);
                if (!hasReadableSprite(quad)) {
                    continue;
                }
                if (firstReadable == null) {
                    firstReadable = quad;
                }
                if (isSolidOrOpaqueQuad(quad)) {
                    return quad;
                }
            }
        }
        return firstReadable;
    }

    private static boolean isSolidOrOpaqueQuad(BakedQuad quad) {
        BakedQuad.MaterialInfo info = quad.materialInfo();
        if (info.layer() == ChunkSectionLayer.SOLID) {
            return true;
        }
        Transparency tr = info.sprite().transparency();
        return tr != null && tr.isOpaque();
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
            if (srcW <= MAX_SWATCH_SIZE && srcH <= MAX_SWATCH_SIZE) {
                return finalizeSampleFromOwnedPixels(
                        rawPixels, srcW, srcH, tintIndex, layerTranslucent, layerCutout, lightEmission);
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
        IntArrayList dynamicTints = DYNAMIC_TINT_SCRATCH.get();
        dynamicTints.clear();
        try {
            IClientBlockExtensions.of(state).collectDynamicTintValues(state, level, pos, dynamicTints);
            if (tintIndex >= 0 && tintIndex < dynamicTints.size()) {
                return dynamicTints.getInt(tintIndex);
            }
            return -1;
        } finally {
            dynamicTints.clear();
        }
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

    /**
     * Resolves a verified dense {@link Block#getId(BlockState)} integer ID, distinguishing genuine
     * ID 0 ({@code air}) from unregistered states (which map to {@code -1}).
     */
    static int safeBlockStateId(BlockState state) {
        if (state == null) {
            return -1;
        }
        try {
            int id = Block.getId(state);
            if (id > 0) {
                return id;
            }
            return (id == 0 && Block.BLOCK_STATE_REGISTRY.byId(0) == state) ? 0 : -1;
        } catch (Throwable ignored) {
            return -1;
        }
    }

    // -------------------------------------------------------------------------
    // Internal Math, Lightmap & Downsampling Primitives
    // -------------------------------------------------------------------------

    private static final class SkyDarkenLightmap {
        final float rawSkyDarken;
        final float[] rgbTable; // 256 * 4 = 1024 floats (stride-4 shift index): [r, g, b, 0]

        SkyDarkenLightmap(float rawSkyDarken) {
            this.rawSkyDarken = rawSkyDarken;
            float darken = normalizeSkyDarken(rawSkyDarken);
            float skyScale = 1.0f - 0.65f * darken;
            float skyRTint = 1.0f - 0.12f * darken;
            float skyGTint = 1.0f - 0.05f * darken;
            float skyBTint = 1.0f + 0.06f * darken;
            float[] table = new float[256 * 4];
            for (int bl = 0; bl < 16; bl++) {
                float br = BLOCK_LIGHT_R[bl];
                float bg = BLOCK_LIGHT_G[bl];
                float bb = BLOCK_LIGHT_B[bl];
                float invBr = INV_BLOCK_LIGHT_R[bl];
                float invBg = INV_BLOCK_LIGHT_G[bl];
                float invBb = INV_BLOCK_LIGHT_B[bl];
                for (int sl = 0; sl < 16; sl++) {
                    float skyIntensity = SKY_CURVE[sl] * skyScale;
                    float skyR = skyIntensity * skyRTint;
                    float skyG = skyIntensity * skyGTint;
                    float skyB = skyIntensity * skyBTint;
                    int off = ((bl << 4) | sl) << 2;
                    table[off] = combineLightFast(skyR, br, invBr);
                    table[off + 1] = combineLightFast(skyG, bg, invBg);
                    table[off + 2] = combineLightFast(skyB, bb, invBb);
                }
            }
            this.rgbTable = table;
        }
    }

    private static float normalizeSkyDarken(float skyDarken) {
        if (!Float.isFinite(skyDarken) || skyDarken <= 0.0f) {
            return 0.0f;
        }
        if (skyDarken > 1.0f) {
            return Math.min(1.0f, skyDarken / 11.0f);
        }
        return skyDarken;
    }

    private static float clampShadeSlow(float shade) {
        if (!Float.isFinite(shade)) {
            return 1.0f;
        }
        return (shade < 0.0f) ? 0.0f : 2.0f;
    }

    /**
     * Exact screen-like blend {@code max(AMBIENT_FLOOR, min(1.0, 1 - (1 - s) * (1 - b)))} where
     * {@code s, b in [0, 1]} and {@code invB = 1 - b}.
     */
    private static float combineLightFast(float skyComponent, float blockComponent, float invBlockComponent) {
        float s = (skyComponent < 0.0f) ? 0.0f : ((skyComponent > 1.0f) ? 1.0f : skyComponent);
        float combined = 1.0f - (1.0f - s) * invBlockComponent;
        if (combined < AMBIENT_FLOOR) {
            return AMBIENT_FLOOR;
        }
        return (combined > 1.0f) ? 1.0f : combined;
    }

    private static int clampTexCoordSlow(float coord, int dim) {
        if (!Float.isFinite(coord)) {
            return dim >>> 1;
        }
        return (coord <= 0.0f) ? 0 : (dim - 1);
    }

    private static float wrapUnitCoord(float coord) {
        if (coord >= 0.0f && coord < 1.0f) {
            return coord;
        }
        if (!Float.isFinite(coord)) {
            return 0.5f;
        }
        float floored;
        if (coord >= -1.0e7f && coord <= 1.0e7f) {
            int floor = (int) coord;
            if (coord < floor) {
                floor--;
            }
            floored = floor;
        } else {
            floored = (float) Math.floor(coord);
        }
        float frac = coord - floored;
        return (frac >= 1.0f) ? 0.0f : frac;
    }

    /** Specialized zero-allocation 2x2 alpha-weighted box filter (bit-exact with general path). */
    private static void downsample2x2Into(
            int[] src, int srcW, int srcH,
            int[] dst, int dstOff, int dstW, int dstH
    ) {
        downsample2x2Into(src, 0, srcW, srcH, dst, dstOff, dstW, dstH);
    }

    private static void downsample2x2Into(
            int[] src, int srcOff, int srcW, int srcH,
            int[] dst, int dstOff, int dstW, int dstH
    ) {
        for (int dy = 0; dy < dstH; dy++) {
            int row0 = srcOff + ((dy << 1) * srcW);
            int row1 = row0 + srcW;
            int dstRow = dstOff + dy * dstW;
            for (int dx = 0; dx < dstW; dx++) {
                int sx = dx << 1;
                int p00 = src[row0 + sx];
                int p01 = src[row0 + sx + 1];
                int p10 = src[row1 + sx];
                int p11 = src[row1 + sx + 1];

                int a0 = (p00 >>> 24) & 0xFF;
                int a1 = (p01 >>> 24) & 0xFF;
                int a2 = (p10 >>> 24) & 0xFF;
                int a3 = (p11 >>> 24) & 0xFF;

                // Opaque fast path (~90% of blocks): shift-only average, zero multiplications/divisions
                if ((a0 & a1 & a2 & a3) == 0xFF) {
                    int outR = (((p00 >>> 16) & 0xFF) + ((p01 >>> 16) & 0xFF)
                            + ((p10 >>> 16) & 0xFF) + ((p11 >>> 16) & 0xFF) + 2) >>> 2;
                    int outG = (((p00 >>> 8) & 0xFF) + ((p01 >>> 8) & 0xFF)
                            + ((p10 >>> 8) & 0xFF) + ((p11 >>> 8) & 0xFF) + 2) >>> 2;
                    int outB = ((p00 & 0xFF) + (p01 & 0xFF) + (p10 & 0xFF) + (p11 & 0xFF) + 2) >>> 2;
                    dst[dstRow + dx] = 0xFF000000 | (outR << 16) | (outG << 8) | outB;
                    continue;
                }

                int sumA = a0 + a1 + a2 + a3;
                int outA = (sumA + 2) >>> 2;
                int outR;
                int outG;
                int outB;
                if (sumA > 0) {
                    int half = sumA >>> 1;
                    int rw = ((p00 >>> 16) & 0xFF) * a0 + ((p01 >>> 16) & 0xFF) * a1
                            + ((p10 >>> 16) & 0xFF) * a2 + ((p11 >>> 16) & 0xFF) * a3;
                    int gw = ((p00 >>> 8) & 0xFF) * a0 + ((p01 >>> 8) & 0xFF) * a1
                            + ((p10 >>> 8) & 0xFF) * a2 + ((p11 >>> 8) & 0xFF) * a3;
                    int bw = (p00 & 0xFF) * a0 + (p01 & 0xFF) * a1
                            + (p10 & 0xFF) * a2 + (p11 & 0xFF) * a3;
                    outR = (rw + half) / sumA;
                    outG = (gw + half) / sumA;
                    outB = (bw + half) / sumA;
                } else {
                    outR = (((p00 >>> 16) & 0xFF) + ((p01 >>> 16) & 0xFF)
                            + ((p10 >>> 16) & 0xFF) + ((p11 >>> 16) & 0xFF) + 2) >>> 2;
                    outG = (((p00 >>> 8) & 0xFF) + ((p01 >>> 8) & 0xFF)
                            + ((p10 >>> 8) & 0xFF) + ((p11 >>> 8) & 0xFF) + 2) >>> 2;
                    outB = ((p00 & 0xFF) + (p01 & 0xFF) + (p10 & 0xFF) + (p11 & 0xFF) + 2) >>> 2;
                }
                dst[dstRow + dx] = (outA << 24) | (outR << 16) | (outG << 8) | outB;
            }
        }
    }

    /** General arbitrary-ratio alpha-weighted area average into a pre-allocated destination slice. */
    private static void downsampleGeneralInto(
            int[] srcPixels, int srcOff, int srcW, int srcH,
            int[] dst, int dstOff, int dstW, int dstH
    ) {
        for (int dy = 0; dy < dstH; dy++) {
            int sy0 = (dy * srcH) / dstH;
            int sy1 = Math.max(sy0 + 1, ((dy + 1) * srcH) / dstH);
            sy1 = Math.min(srcH, sy1);
            int dstRow = dstOff + dy * dstW;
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
                    int rowOffset = srcOff + sy * srcW;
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
                    long half = sumAlphaWeight >>> 1;
                    outR = clampByte((int) ((sumRWeighted + half) / sumAlphaWeight));
                    outG = clampByte((int) ((sumGWeighted + half) / sumAlphaWeight));
                    outB = clampByte((int) ((sumBWeighted + half) / sumAlphaWeight));
                } else if (count > 0) {
                    int half = count >>> 1;
                    outR = clampByte((int) ((sumRPlain + half) / count));
                    outG = clampByte((int) ((sumGPlain + half) / count));
                    outB = clampByte((int) ((sumBPlain + half) / count));
                } else {
                    outR = 0;
                    outG = 0;
                    outB = 0;
                }
                dst[dstRow + dx] = (outA << 24) | (outR << 16) | (outG << 8) | outB;
            }
        }
    }

    private static int packRoundedAverageRgb(int sumR, int sumG, int sumB, int count) {
        int half = count >>> 1;
        int r = clampByte((sumR + half) / count);
        int g = clampByte((sumG + half) / count);
        int b = clampByte((sumB + half) / count);
        return (r << 16) | (g << 8) | b;
    }

    private static int mixIdentityHash(int h) {
        h ^= (h >>> 16);
        return h;
    }

    private static int nextPowerOfTwo(int value) {
        int n = value - 1;
        n |= n >>> 1;
        n |= n >>> 2;
        n |= n >>> 4;
        n |= n >>> 8;
        n |= n >>> 16;
        return (n < 0) ? 1 : (n >= (1 << 30)) ? (1 << 30) : n + 1;
    }

    private static int clampByte(int value) {
        return (value <= 0) ? 0 : ((value >= 255) ? 255 : value);
    }
}
