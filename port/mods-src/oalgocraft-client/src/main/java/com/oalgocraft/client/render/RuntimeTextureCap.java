package com.oalgocraft.client.render;

import com.mojang.blaze3d.platform.NativeImage;
import com.mojang.logging.LogUtils;
import com.oalgocraft.client.mixin.SpriteContentsCapAccessor;
import com.oalgocraft.client.util.PotatoMode;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.client.renderer.texture.MipmapStrategy;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.client.renderer.texture.TextureContents;
import net.minecraft.client.renderer.texture.atlas.SpriteResourceLoader;
import net.minecraft.client.resources.metadata.animation.AnimationMetadataSection;
import net.minecraft.client.resources.metadata.animation.FrameSize;
import net.minecraft.client.resources.metadata.texture.TextureMetadataSection;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.metadata.MetadataSectionType;
import net.minecraft.server.packs.resources.Resource;
import net.minecraft.util.Mth;
import net.neoforged.neoforge.client.textures.SpriteContentsConstructor;
import org.lwjgl.system.MemoryUtil;
import org.slf4j.Logger;

/**
 * Generic runtime texture/sprite resolution cap and post-upload mipmap CPU-buffer release for
 * Minecraft 26.4 (RenderPearl/Vulkan).
 *
 * <p>Modpacks can contain oversized block/item textures (up to 2560x2560 or larger, including
 * third-party ARR mods that must never be repackaged) as well as 2K-8K sky/moon/title textures.
 * Without a runtime cap, a handful of oversized sprites pushes {@code blocks.png} (and Iris's
 * matching {@code _n}/{@code _s} LabPBR atlases) from {@code 8192x8192x2} (~341 MiB each) up to
 * {@code 16384x16384x2} (~1,365 MiB each = &gt;4 GiB VRAM + CPU staging).</p>
 *
 * <p>This helper:
 * <ul>
 *   <li>Wraps {@link SpriteResourceLoader} while <em>always delegating</em> to the upstream loader
 *       so Fusion CTM and custom {@link SpriteContentsConstructor} hooks stay intact.</li>
 *   <li>Caps oversized stitched atlas sprites to {@code maxBlocksAtlasSpriteSize} (default
 *       {@code 128px} for {@code blocks.png} so ~49k modded sprites stay strictly inside
 *       {@code 8192x8192x2} with anisotropy padding) and {@code maxAtlasSpriteSize} (default
 *       {@code 256px} for {@code items.png}, {@code particles.png}, {@code paintings.png}, etc.;
 *       {@code celestials.png} uses {@code maxCelestialSpriteSize}, default {@code 1024px}) while
 *       skipping {@code gui.png} and {@code map_decorations.png}.</li>
 *   <li>Preserves animation strip frame counts and aspect ratios, resizing tile-by-tile so frames
 *       never bleed across tile boundaries, and updates {@link AnimationMetadataSection} frame
 *       dimensions accordingly.</li>
 *   <li>Preserves pixel-art crispness and cutout edges on exact integer RGBA downscales via an
 *       alpha-weighted box filter (avoiding black fringes on transparent borders); uses straight
 *       linear resampling for LabPBR {@code _n}/{@code _s} data maps and non-integer ratios.</li>
 *   <li>Caps oversized standalone textures loaded via {@link TextureContents#load} to
 *       {@code maxStandaloneTextureSize} (default {@code 1024px}), skipping fonts, GUI icons,
 *       container backgrounds, colormaps, maps, and logos safely.</li>
 *   <li>Releases CPU {@link NativeImage} mip levels {@code byMipLevel[1..n]} immediately after
 *       {@code TextureAtlas.upload()} finishes GPU transfer, keeping {@code byMipLevel[0]} alive
 *       for downstream CPU readers (Distant Horizons, FallingLeaves, JourneyMap, JEI, Jade).</li>
 * </ul>
 */
public final class RuntimeTextureCap {
    public static final String PROP_ENABLED = "oalgocraft.client.textureCap";
    public static final String PROP_MAX_BLOCKS_ATLAS_SPRITE_SIZE = "oalgocraft.client.maxBlocksAtlasSpriteSize";
    public static final String PROP_MAX_ATLAS_SPRITE_SIZE = "oalgocraft.client.maxAtlasSpriteSize";
    public static final String PROP_MAX_STANDALONE_SIZE = "oalgocraft.client.maxStandaloneTextureSize";
    public static final String PROP_MAX_CELESTIAL_SIZE = "oalgocraft.client.maxCelestialSpriteSize";
    public static final String PROP_RELEASE_MIP_BUFFERS = "oalgocraft.client.releaseMipBuffers";

    public static final int DEFAULT_MAX_BLOCKS_ATLAS_SPRITE_SIZE = 128;
    public static final int DEFAULT_MAX_ATLAS_SPRITE_SIZE = 256;
    public static final int DEFAULT_MAX_STANDALONE_SIZE = 1024;
    public static final int MIN_ATLAS_SPRITE_SIZE = 16;
    public static final int MIN_STANDALONE_SIZE = 64;
    public static final int BLOCKS_MIP_ALIGNMENT = 4;

    private static final Logger LOGGER = LogUtils.getLogger();

    private static final Identifier BLOCKS_ATLAS =
            Identifier.withDefaultNamespace("textures/atlas/blocks.png");
    private static final Identifier GUI_ATLAS =
            Identifier.withDefaultNamespace("textures/atlas/gui.png");
    private static final Identifier MAP_DECORATIONS_ATLAS =
            Identifier.withDefaultNamespace("textures/atlas/map_decorations.png");
    private static final Identifier CELESTIALS_ATLAS =
            Identifier.withDefaultNamespace("textures/atlas/celestials.png");

    private RuntimeTextureCap() {}

    public static boolean isEnabled() {
        return parseBoolean(System.getProperty(PROP_ENABLED), true);
    }

    public static boolean shouldReleaseMipBuffers() {
        return parseBoolean(System.getProperty(PROP_RELEASE_MIP_BUFFERS), true);
    }

    public static int configuredMaxBlocksAtlasSpriteSize() {
        return resolveMaxBlocksAtlasSpriteSize(
                System.getProperty(PROP_MAX_BLOCKS_ATLAS_SPRITE_SIZE),
                System.getProperty(PROP_MAX_ATLAS_SPRITE_SIZE));
    }

    static int resolveMaxBlocksAtlasSpriteSize(String rawBlocksProp, String rawAtlasProp) {
        if (rawBlocksProp != null && !rawBlocksProp.isBlank()) {
            return parseMaxSize(
                    rawBlocksProp, DEFAULT_MAX_BLOCKS_ATLAS_SPRITE_SIZE, MIN_ATLAS_SPRITE_SIZE);
        }
        if (rawAtlasProp != null && !rawAtlasProp.isBlank()) {
            return parseMaxSize(
                    rawAtlasProp, DEFAULT_MAX_ATLAS_SPRITE_SIZE, MIN_ATLAS_SPRITE_SIZE);
        }
        return DEFAULT_MAX_BLOCKS_ATLAS_SPRITE_SIZE;
    }

    public static int configuredMaxAtlasSpriteSize() {
        return parseMaxSize(
                System.getProperty(PROP_MAX_ATLAS_SPRITE_SIZE),
                DEFAULT_MAX_ATLAS_SPRITE_SIZE,
                MIN_ATLAS_SPRITE_SIZE);
    }

    public static int configuredMaxStandaloneSize() {
        return parseMaxSize(
                System.getProperty(PROP_MAX_STANDALONE_SIZE),
                DEFAULT_MAX_STANDALONE_SIZE,
                MIN_STANDALONE_SIZE);
    }

    public static int configuredMaxCelestialSpriteSize() {
        String raw = System.getProperty(PROP_MAX_CELESTIAL_SIZE);
        if (raw == null || raw.isBlank()) {
            return configuredMaxStandaloneSize();
        }
        return parseMaxSize(raw, DEFAULT_MAX_STANDALONE_SIZE, MIN_STANDALONE_SIZE);
    }

    static boolean parseBoolean(String raw, boolean defaultValue) {
        if (raw == null || raw.isBlank()) {
            return defaultValue;
        }
        String trimmed = raw.trim();
        if ("false".equalsIgnoreCase(trimmed)
                || "off".equalsIgnoreCase(trimmed)
                || "0".equals(trimmed)) {
            return false;
        }
        if ("true".equalsIgnoreCase(trimmed)
                || "on".equalsIgnoreCase(trimmed)
                || "1".equals(trimmed)) {
            return true;
        }
        return defaultValue;
    }

    static int parseMaxSize(String raw, int defaultValue, int minAllowed) {
        if (raw == null || raw.isBlank()) {
            return defaultValue;
        }
        String trimmed = raw.trim();
        if ("off".equalsIgnoreCase(trimmed)
                || "false".equalsIgnoreCase(trimmed)
                || "0".equals(trimmed)) {
            return 0;
        }
        try {
            int parsed = Integer.parseInt(trimmed);
            if (parsed <= 0) {
                return 0;
            }
            return Math.max(minAllowed, parsed);
        } catch (NumberFormatException ignored) {
            return defaultValue;
        }
    }

    /**
     * Returns the sprite frame cap for the given atlas location, or {@code 0} if that atlas should
     * be skipped (such as {@code gui.png} or {@code map_decorations.png}).
     */
    public static int maxSpriteSizeForAtlas(Identifier atlasLocation) {
        return maxSpriteSizeForAtlas(
                atlasLocation,
                isEnabled(),
                configuredMaxBlocksAtlasSpriteSize(),
                configuredMaxAtlasSpriteSize(),
                configuredMaxCelestialSpriteSize());
    }

    static int maxSpriteSizeForAtlas(
            Identifier atlasLocation,
            boolean enabled,
            int blocksCap,
            int atlasCap,
            int celestialCap) {
        if (!enabled || atlasLocation == null) {
            return 0;
        }
        if (GUI_ATLAS.equals(atlasLocation) || MAP_DECORATIONS_ATLAS.equals(atlasLocation)) {
            return 0;
        }
        String path = atlasLocation.getPath().toLowerCase(Locale.ROOT);
        if (path.contains("gui") || path.contains("font") || path.contains("map_decorations")) {
            return 0;
        }
        if (CELESTIALS_ATLAS.equals(atlasLocation) || path.endsWith("/celestials.png")) {
            return celestialCap;
        }
        if (BLOCKS_ATLAS.equals(atlasLocation) || path.endsWith("/blocks.png")) {
            return blocksCap;
        }
        return atlasCap;
    }

    static int mipAlignmentForAtlas(Identifier atlasLocation) {
        return BLOCKS_ATLAS.equals(atlasLocation) ? BLOCKS_MIP_ALIGNMENT : 1;
    }

    /**
     * Returns {@code true} if a standalone texture loaded via {@link TextureContents#load} is
     * eligible for capping (skips fonts, GUI icons/sprites/containers, colormaps, maps, effects,
     * atlases, and crisp title logos).
     */
    public static boolean shouldCapStandaloneTexture(Identifier location) {
        if (location == null) {
            return false;
        }
        String path = location.getPath().toLowerCase(Locale.ROOT);
        if (path.isBlank()) {
            return false;
        }
        if (path.startsWith("font/") || path.contains("/font/")) {
            return false;
        }
        if (path.contains("/gui/sprites/")
                || path.startsWith("textures/gui/sprites/")
                || path.contains("/gui/container/")
                || path.startsWith("textures/gui/container/")
                || path.contains("/gui/advancements/")
                || path.contains("/gui/hanging_signs/")
                || path.contains("/gui/presets/")
                || path.contains("/gui/icons")) {
            return false;
        }
        if (path.contains("/colormap/")
                || path.startsWith("textures/colormap/")
                || path.contains("/textures/map/")
                || path.startsWith("textures/map/")
                || path.contains("/textures/atlas/")
                || path.startsWith("textures/atlas/")
                || path.contains("/textures/mob_effect/")
                || path.startsWith("textures/mob_effect/")
                || path.contains("/textures/effect/")
                || path.startsWith("textures/effect/")) {
            return false;
        }
        if (path.endsWith("/logo.png")
                || path.equals("logo.png")
                || path.equals("textures/gui/title/minecraft.png")
                || path.equals("textures/gui/title/edition.png")) {
            return false;
        }
        return true;
    }

    /**
     * Detects LabPBR normal ({@code _n}) and specular ({@code _s}) data maps where the alpha
     * channel carries non-opacity payload (emission/porosity/height) and must NOT be used to weight
     * RGB channels during downscaling.
     */
    public static boolean isPbrDataTexture(Identifier location) {
        if (location == null) {
            return false;
        }
        String path = location.getPath().toLowerCase(Locale.ROOT);
        return path.endsWith("_n.png")
                || path.endsWith("_s.png")
                || path.endsWith("_n")
                || path.endsWith("_s");
    }

    /**
     * Computes aspect-preserving capped frame dimensions so {@code max(dstW, dstH) <= maxSize},
     * aligning dimensions to multiples of {@code mipAlign} clamped to {@code [mipAlign, maxSize]}
     * when {@code mipAlign > 1} (including sprites already {@code <= maxSize} whose frame width or
     * height is not divisible by {@code mipAlign}, such as {@code 11x11 -> 12x12} paintings injected
     * into {@code blocks.png}) so {@code blocks.png} never drops below {@code mipLevel = 2}.
     *
     * @return {@code {dstW, dstH}}, or {@code null} if neither downscaling nor mip-alignment is needed.
     */
    public static int[] computeCappedFrameSize(int width, int height, int maxSize, int mipAlign) {
        if (maxSize <= 0 || width <= 0 || height <= 0) {
            return null;
        }
        int longest = Math.max(width, height);
        if (longest <= maxSize) {
            if (mipAlign > 1 && (width % mipAlign != 0 || height % mipAlign != 0)) {
                int dstW = alignToMultiple(width, mipAlign, maxSize);
                int dstH = alignToMultiple(height, mipAlign, maxSize);
                if (dstW != width || dstH != height) {
                    return new int[] {dstW, dstH};
                }
            }
            return null;
        }
        int dstW;
        int dstH;
        if (width >= height) {
            dstW = maxSize;
            dstH = Math.max(1, (int) Math.round((double) height * maxSize / width));
        } else {
            dstH = maxSize;
            dstW = Math.max(1, (int) Math.round((double) width * maxSize / height));
        }
        if (mipAlign > 1) {
            dstW = alignToMultiple(dstW, mipAlign, maxSize);
            dstH = alignToMultiple(dstH, mipAlign, maxSize);
        }
        return new int[] {dstW, dstH};
    }

    private static int alignToMultiple(int value, int align, int maxAllowed) {
        if (value <= 0 || align <= 1) {
            return value;
        }
        if (value < align) {
            return Math.min(align, maxAllowed);
        }
        if (value % align == 0) {
            return value;
        }
        int floor = (value / align) * align;
        int ceil = floor + align;
        if (ceil <= maxAllowed && (ceil - value) < (value - floor)) {
            return ceil;
        }
        return Math.max(align, floor);
    }

    /**
     * Adjusts {@link AnimationMetadataSection} frame dimensions after resizing a sprite frame while
     * preserving frame order, durations, default frame time, and interpolation flag verbatim.
     */
    public static Optional<AnimationMetadataSection> adjustAnimationMetadata(
            Optional<AnimationMetadataSection> animationInfo,
            FrameSize originalFrame,
            FrameSize cappedFrame) {
        if (animationInfo == null || animationInfo.isEmpty()) {
            return Optional.empty();
        }
        AnimationMetadataSection src = animationInfo.get();
        boolean nonSquare = cappedFrame.width() != cappedFrame.height();
        Optional<Integer> newW = (src.frameWidth().isPresent() || nonSquare)
                ? Optional.of(cappedFrame.width())
                : Optional.empty();
        Optional<Integer> newH = (src.frameHeight().isPresent() || nonSquare)
                ? Optional.of(cappedFrame.height())
                : Optional.empty();
        if (newW.equals(src.frameWidth()) && newH.equals(src.frameHeight())) {
            return animationInfo;
        }
        return Optional.of(new AnimationMetadataSection(
                src.frames(), newW, newH, src.defaultFrameTime(), src.interpolatedFrames()));
    }

    /**
     * Wraps {@code delegate} for Normal-mode atlas sprite capping while delegating every load call
     * through {@code delegate} so Fusion CTM and custom sprite-loader mixins continue to run.
     */
    public static SpriteResourceLoader wrapSpriteLoader(
            Identifier atlasLocation, SpriteResourceLoader delegate) {
        if (delegate == null || PotatoMode.isEnabled()) {
            return delegate;
        }
        int maxSize = maxSpriteSizeForAtlas(atlasLocation);
        if (maxSize <= 0) {
            return delegate;
        }
        int mipAlign = mipAlignmentForAtlas(atlasLocation);
        return new CappingLoader(atlasLocation, delegate, maxSize, mipAlign, new Stats());
    }

    public static void logStatsIfTracked(SpriteResourceLoader loader) {
        if (loader instanceof CappingLoader capping) {
            capping.logSummary();
        }
    }

    /**
     * Fallback pass run at {@code SpriteLoader.stitch} HEAD (priority 900, before
     * {@code oalgocraft-core}'s {@code AtlasStitchCacheMixin} at priority 1100) to catch any
     * oversized non-animated vanilla {@link SpriteContents} produced by custom sprite sources that
     * bypassed {@link SpriteResourceLoader#loadSprite}.
     */
    public static List<SpriteContents> capOversizedSpritesForStitch(
            Identifier atlasLocation, List<SpriteContents> sprites) {
        if (PotatoMode.isEnabled() || sprites == null || sprites.isEmpty()) {
            return sprites;
        }
        int maxSize = maxSpriteSizeForAtlas(atlasLocation);
        if (maxSize <= 0) {
            return sprites;
        }
        int mipAlign = mipAlignmentForAtlas(atlasLocation);
        List<SpriteContents> updated = null;
        int downscaledCount = 0;
        long savedPixels = 0L;
        for (int i = 0, n = sprites.size(); i < n; i++) {
            SpriteContents sc = sprites.get(i);
            if (sc == null) {
                if (updated != null) {
                    updated.add(null);
                }
                continue;
            }
            boolean needsMipAlign =
                    mipAlign > 1 && (sc.width() % mipAlign != 0 || sc.height() % mipAlign != 0);
            if (!needsMipAlign && sc.width() <= maxSize && sc.height() <= maxSize) {
                if (updated != null) {
                    updated.add(sc);
                }
                continue;
            }
            if (sc.getClass() != SpriteContents.class || sc.isAnimated()) {
                LOGGER.debug(
                        "[oalgocraft-client] RuntimeTextureCap: skipping stitch-stage cap for {} ({}x{}, class={}, animated={})",
                        sc.name(),
                        sc.width(),
                        sc.height(),
                        sc.getClass().getSimpleName(),
                        sc.isAnimated());
                if (updated != null) {
                    updated.add(sc);
                }
                continue;
            }
            NativeImage orig = sc.getOriginalImage();
            if (orig == null || orig.isClosed()) {
                if (updated != null) {
                    updated.add(sc);
                }
                continue;
            }
            FrameSize origFrame = new FrameSize(sc.width(), sc.height());
            if (!Mth.isMultipleOf(orig.getWidth(), origFrame.width())
                    || !Mth.isMultipleOf(orig.getHeight(), origFrame.height())
                    || orig.getWidth() != origFrame.width()
                    || orig.getHeight() != origFrame.height()) {
                if (updated != null) {
                    updated.add(sc);
                }
                continue;
            }
            int[] capped = computeCappedFrameSize(origFrame.width(), origFrame.height(), maxSize, mipAlign);
            if (capped == null) {
                if (updated != null) {
                    updated.add(sc);
                }
                continue;
            }
            FrameSize newFrame = new FrameSize(capped[0], capped[1]);
            NativeImage resized = null;
            SpriteContents replacement = null;
            try {
                resized = downscaleImageFrameAware(
                        orig, origFrame, newFrame, isPbrDataTexture(sc.name()));
                List<MetadataSectionType.WithValue<?>> extraMeta = List.of();
                Optional<TextureMetadataSection> texMeta = Optional.empty();
                if (sc instanceof SpriteContentsCapAccessor accessor) {
                    List<MetadataSectionType.WithValue<?>> found = accessor.oalgocraft$getAdditionalMetadata();
                    if (found != null) {
                        extraMeta = found;
                    }
                    MipmapStrategy strategy = accessor.oalgocraft$getMipmapStrategy();
                    float bias = accessor.oalgocraft$getAlphaCutoffBias();
                    if (strategy != null && (strategy != MipmapStrategy.AUTO || bias != 0.0F)) {
                        texMeta = Optional.of(new TextureMetadataSection(false, false, strategy, bias));
                    }
                }
                replacement = new SpriteContents(
                        sc.name(), newFrame, resized, Optional.empty(), extraMeta, texMeta);
                resized = null; // owned by replacement
            } catch (Throwable t) {
                if (resized != null) {
                    try {
                        resized.close();
                    } catch (Throwable ignored) {
                    }
                }
                LOGGER.warn(
                        "[oalgocraft-client] RuntimeTextureCap: stitch fallback failed for {} ({}x{}): {}",
                        sc.name(),
                        origFrame.width(),
                        origFrame.height(),
                        t.toString());
                if (updated != null) {
                    updated.add(sc);
                }
                continue;
            }
            if (updated == null) {
                updated = new ArrayList<>(n);
                for (int j = 0; j < i; j++) {
                    updated.add(sprites.get(j));
                }
            }
            savedPixels += Math.max(
                    0L,
                    (long) orig.getWidth() * orig.getHeight()
                            - (long) newFrame.width() * newFrame.height());
            downscaledCount++;
            try {
                sc.close();
            } catch (Throwable ignored) {
            }
            updated.add(replacement);
        }
        if (updated != null) {
            LOGGER.info(
                    "[oalgocraft-client] RuntimeTextureCap stitch fallback on {}: capped={} (max={}px), savedPixelsMiB={}",
                    atlasLocation,
                    downscaledCount,
                    maxSize,
                    formatMiB(savedPixels * 4L));
            return updated;
        }
        return sprites;
    }

    /**
     * Caps oversized standalone textures returned by {@link TextureContents#load}, preserving
     * aspect ratio and {@link TextureMetadataSection} while closing the original buffer.
     */
    public static TextureContents capStandaloneTextureIfNeeded(
            Identifier location, TextureContents loaded) {
        if (loaded == null || !isEnabled() || !shouldCapStandaloneTexture(location)) {
            return loaded;
        }
        int maxSize = configuredMaxStandaloneSize();
        if (maxSize <= 0) {
            return loaded;
        }
        NativeImage source = loaded.image();
        if (source == null || source.isClosed()) {
            return loaded;
        }
        int w = source.getWidth();
        int h = source.getHeight();
        int[] capped = computeCappedFrameSize(w, h, maxSize, 1);
        if (capped == null) {
            return loaded;
        }
        FrameSize origFrame = new FrameSize(w, h);
        FrameSize dstFrame = new FrameSize(capped[0], capped[1]);
        NativeImage resized = null;
        try {
            resized = downscaleImageFrameAware(
                    source, origFrame, dstFrame, isPbrDataTexture(location));
            TextureContents result = new TextureContents(resized, loaded.metadata());
            resized = null; // owned by result
            try {
                source.close();
            } catch (Throwable ignored) {
            }
            LOGGER.debug(
                    "[oalgocraft-client] RuntimeTextureCap standalone {}: {}x{} -> {}x{}",
                    location,
                    w,
                    h,
                    dstFrame.width(),
                    dstFrame.height());
            return result;
        } catch (Throwable t) {
            if (resized != null) {
                try {
                    resized.close();
                } catch (Throwable ignored) {
                }
            }
            LOGGER.warn(
                    "[oalgocraft-client] RuntimeTextureCap standalone failed for {} ({}x{}): {}",
                    location,
                    w,
                    h,
                    t.toString());
            return loaded;
        }
    }

    /**
     * Releases CPU {@link NativeImage} mip levels {@code byMipLevel[1..n]} after
     * {@code TextureAtlas.upload()} has transferred all levels to the GPU. Level {@code 0}
     * ({@code originalImage}) is intentionally retained so Distant Horizons, FallingLeaves,
     * JourneyMap, JEI, Jade, and MoreCulling continue reading base pixels safely.
     */
    public static int releaseSpriteMipBuffers(
            Identifier atlasLocation, List<TextureAtlasSprite> sprites) {
        if (!shouldReleaseMipBuffers() || sprites == null || sprites.isEmpty()) {
            return 0;
        }
        int releasedImages = 0;
        long releasedBytes = 0L;
        for (int i = 0, n = sprites.size(); i < n; i++) {
            TextureAtlasSprite sprite = sprites.get(i);
            if (sprite == null) {
                continue;
            }
            SpriteContents sc = sprite.contents();
            if (sc == null) {
                continue;
            }
            NativeImage[] levels = sc.byMipLevel;
            if (levels == null || levels.length <= 1) {
                continue;
            }
            NativeImage base = levels[0];
            for (int lvl = 1; lvl < levels.length; lvl++) {
                NativeImage mip = levels[lvl];
                if (mip == null || mip == base || mip.isClosed()) {
                    continue;
                }
                releasedBytes += (long) mip.getWidth() * mip.getHeight() * mip.format().components();
                try {
                    mip.close();
                    releasedImages++;
                } catch (Throwable t) {
                    LOGGER.debug(
                            "[oalgocraft-client] Ignoring error closing mip level {} of {}",
                            lvl,
                            sc.name(),
                            t);
                }
            }
            sc.byMipLevel = new NativeImage[] {base};
        }
        if (releasedImages > 0) {
            LOGGER.info(
                    "[oalgocraft-client] Released {} post-upload CPU mip NativeImages for {} ({} MiB freed)",
                    releasedImages,
                    atlasLocation,
                    formatMiB(releasedBytes));
        }
        return releasedImages;
    }

    /**
     * Pure compaction helper for unit tests: closes entries {@code [1..n]} (skipping {@code null}
     * and aliases to slot {@code 0}) and returns a length-1 array containing {@code entries[0]}.
     */
    static <T extends AutoCloseable> int compactMipArrayForTest(T[] entries, List<T> outBase) {
        if (entries == null || entries.length <= 1) {
            if (entries != null && entries.length == 1) {
                outBase.add(entries[0]);
            }
            return 0;
        }
        T base = entries[0];
        int closed = 0;
        for (int i = 1; i < entries.length; i++) {
            T item = entries[i];
            if (item == null || item == base) {
                continue;
            }
            try {
                item.close();
                closed++;
            } catch (Throwable ignored) {
            }
        }
        outBase.add(base);
        return closed;
    }

    /**
     * Resizes {@code source} tile-by-tile across its frame grid ({@code cols x rows}) so animated
     * sprite strips never bleed across frame boundaries and {@link NativeImage#resizeSubRectTo}'s
     * zero-output-stride contract is respected.
     */
    static NativeImage downscaleImageFrameAware(
            NativeImage source, FrameSize origFrame, FrameSize dstFrame, boolean pbrData) {
        int srcW = source.getWidth();
        int srcH = source.getHeight();
        int origFW = origFrame.width();
        int origFH = origFrame.height();
        int dstFW = dstFrame.width();
        int dstFH = dstFrame.height();
        int cols = srcW / origFW;
        int rows = srcH / origFH;
        NativeImage.Format format = source.format();
        int outW = dstFW * cols;
        int outH = dstFH * rows;
        boolean useAlphaBox = !pbrData
                && format == NativeImage.Format.RGBA
                && origFW >= dstFW
                && origFH >= dstFH
                && (origFW % dstFW == 0)
                && (origFH % dstFH == 0);

        NativeImage output = new NativeImage(format, outW, outH, false);
        NativeImage tileScratch = null;
        try {
            if (cols == 1 && rows == 1) {
                if (useAlphaBox) {
                    downscaleNativeRectAlphaBox(source, 0, 0, origFW, origFH, output, 0, 0, dstFW, dstFH);
                } else {
                    source.resizeSubRectTo(0, 0, origFW, origFH, output);
                }
                return output;
            }
            if (!useAlphaBox) {
                tileScratch = new NativeImage(format, dstFW, dstFH, false);
            }
            for (int row = 0; row < rows; row++) {
                int sy = row * origFH;
                int dy = row * dstFH;
                for (int col = 0; col < cols; col++) {
                    int sx = col * origFW;
                    int dx = col * dstFW;
                    if (useAlphaBox) {
                        downscaleNativeRectAlphaBox(
                                source, sx, sy, origFW, origFH, output, dx, dy, dstFW, dstFH);
                    } else {
                        source.resizeSubRectTo(sx, sy, origFW, origFH, tileScratch);
                        tileScratch.copyRect(output, 0, 0, dx, dy, dstFW, dstFH, false, false);
                    }
                }
            }
            return output;
        } catch (Throwable t) {
            output.close();
            throw t;
        } finally {
            if (tileScratch != null) {
                tileScratch.close();
            }
        }
    }

    /**
     * Zero-heap-allocation alpha-weighted box downscale for exact integer RGBA reductions directly
     * over {@link NativeImage} native pointers (byte order R, G, B, A in little-endian int).
     */
    private static void downscaleNativeRectAlphaBox(
            NativeImage src,
            int srcX,
            int srcY,
            int srcW,
            int srcH,
            NativeImage dst,
            int dstX,
            int dstY,
            int dstW,
            int dstH) {
        int scaleX = srcW / dstW;
        int scaleY = srcH / dstH;
        int blockArea = scaleX * scaleY;
        long srcPtr = src.getPointer();
        long dstPtr = dst.getPointer();
        int srcStride = src.getWidth();
        int dstStride = dst.getWidth();
        for (int dy = 0; dy < dstH; dy++) {
            int baseSY = srcY + dy * scaleY;
            long dstRowPtr = dstPtr + (long) (dstY + dy) * dstStride * 4L;
            for (int dx = 0; dx < dstW; dx++) {
                int baseSX = srcX + dx * scaleX;
                long sumR = 0L;
                long sumG = 0L;
                long sumB = 0L;
                long sumA = 0L;
                long unweightedR = 0L;
                long unweightedG = 0L;
                long unweightedB = 0L;
                for (int ky = 0; ky < scaleY; ky++) {
                    long srcRowPtr = srcPtr + (long) (baseSY + ky) * srcStride * 4L;
                    for (int kx = 0; kx < scaleX; kx++) {
                        int abgr = MemoryUtil.memGetInt(srcRowPtr + (long) (baseSX + kx) * 4L);
                        int r = abgr & 0xFF;
                        int g = (abgr >>> 8) & 0xFF;
                        int b = (abgr >>> 16) & 0xFF;
                        int a = (abgr >>> 24) & 0xFF;
                        sumA += a;
                        if (a > 0) {
                            sumR += (long) r * a;
                            sumG += (long) g * a;
                            sumB += (long) b * a;
                        }
                        unweightedR += r;
                        unweightedG += g;
                        unweightedB += b;
                    }
                }
                int outA = (int) ((sumA + blockArea / 2) / blockArea);
                int outR;
                int outG;
                int outB;
                if (sumA > 0L) {
                    outR = clampByte((sumR + sumA / 2L) / sumA);
                    outG = clampByte((sumG + sumA / 2L) / sumA);
                    outB = clampByte((sumB + sumA / 2L) / sumA);
                } else {
                    outR = clampByte((unweightedR + blockArea / 2) / blockArea);
                    outG = clampByte((unweightedG + blockArea / 2) / blockArea);
                    outB = clampByte((unweightedB + blockArea / 2) / blockArea);
                }
                int outAbgr = (outA << 24) | (outB << 16) | (outG << 8) | outR;
                MemoryUtil.memPutInt(dstRowPtr + (long) (dstX + dx) * 4L, outAbgr);
            }
        }
    }

    /**
     * Pure-Java alpha-weighted box downscale matching {@link #downscaleNativeRectAlphaBox} for
     * deterministic headless unit tests without LWJGL native memory.
     */
    static int[] downscalePixelsAlphaBox(int[] src, int srcW, int srcH, int dstW, int dstH) {
        if (srcW <= 0 || srcH <= 0 || dstW <= 0 || dstH <= 0
                || srcW % dstW != 0 || srcH % dstH != 0) {
            throw new IllegalArgumentException("Expected exact integer downscale factors");
        }
        int scaleX = srcW / dstW;
        int scaleY = srcH / dstH;
        int blockArea = scaleX * scaleY;
        int[] dst = new int[dstW * dstH];
        for (int dy = 0; dy < dstH; dy++) {
            int baseSY = dy * scaleY;
            for (int dx = 0; dx < dstW; dx++) {
                int baseSX = dx * scaleX;
                long sumR = 0L;
                long sumG = 0L;
                long sumB = 0L;
                long sumA = 0L;
                long unweightedR = 0L;
                long unweightedG = 0L;
                long unweightedB = 0L;
                for (int ky = 0; ky < scaleY; ky++) {
                    int rowOff = (baseSY + ky) * srcW;
                    for (int kx = 0; kx < scaleX; kx++) {
                        int abgr = src[rowOff + baseSX + kx];
                        int r = abgr & 0xFF;
                        int g = (abgr >>> 8) & 0xFF;
                        int b = (abgr >>> 16) & 0xFF;
                        int a = (abgr >>> 24) & 0xFF;
                        sumA += a;
                        if (a > 0) {
                            sumR += (long) r * a;
                            sumG += (long) g * a;
                            sumB += (long) b * a;
                        }
                        unweightedR += r;
                        unweightedG += g;
                        unweightedB += b;
                    }
                }
                int outA = (int) ((sumA + blockArea / 2) / blockArea);
                int outR;
                int outG;
                int outB;
                if (sumA > 0L) {
                    outR = clampByte((sumR + sumA / 2L) / sumA);
                    outG = clampByte((sumG + sumA / 2L) / sumA);
                    outB = clampByte((sumB + sumA / 2L) / sumA);
                } else {
                    outR = clampByte((unweightedR + blockArea / 2) / blockArea);
                    outG = clampByte((unweightedG + blockArea / 2) / blockArea);
                    outB = clampByte((unweightedB + blockArea / 2) / blockArea);
                }
                dst[dy * dstW + dx] = (outA << 24) | (outB << 16) | (outG << 8) | outR;
            }
        }
        return dst;
    }

    private static int clampByte(long value) {
        if (value <= 0L) {
            return 0;
        }
        if (value >= 255L) {
            return 255;
        }
        return (int) value;
    }

    private static String formatMiB(long bytes) {
        return String.format(Locale.ROOT, "%.2f", bytes / (1024.0 * 1024.0));
    }

    private static final class Stats {
        final AtomicInteger downscaledSprites = new AtomicInteger();
        final AtomicInteger downscaledAnimated = new AtomicInteger();
        final AtomicLong savedPixels = new AtomicLong();
    }

    private static final class CappingLoader implements SpriteResourceLoader {
        private final Identifier atlasLocation;
        private final SpriteResourceLoader delegate;
        private final int maxSpriteSize;
        private final int mipAlign;
        private final Stats stats;

        private CappingLoader(
                Identifier atlasLocation,
                SpriteResourceLoader delegate,
                int maxSpriteSize,
                int mipAlign,
                Stats stats) {
            this.atlasLocation = atlasLocation;
            this.delegate = delegate;
            this.maxSpriteSize = maxSpriteSize;
            this.mipAlign = mipAlign;
            this.stats = stats;
        }

        @Override
        public SpriteContents loadSprite(
                Identifier spriteId,
                Resource resource,
                SpriteContentsConstructor constructor) {
            SpriteContentsConstructor targetCtor = constructor != null ? constructor : SpriteContents::new;
            SpriteContentsConstructor cappingCtor = (name, frameSize, image, animInfo, extraMeta, texMeta) -> {
                if (image == null || image.isClosed() || frameSize == null) {
                    return targetCtor.create(name, frameSize, image, animInfo, extraMeta, texMeta);
                }
                int[] capped = computeCappedFrameSize(
                        frameSize.width(), frameSize.height(), this.maxSpriteSize, this.mipAlign);
                if (capped == null) {
                    return targetCtor.create(name, frameSize, image, animInfo, extraMeta, texMeta);
                }
                int imgW = image.getWidth();
                int imgH = image.getHeight();
                if (!Mth.isMultipleOf(imgW, frameSize.width())
                        || !Mth.isMultipleOf(imgH, frameSize.height())) {
                    return targetCtor.create(name, frameSize, image, animInfo, extraMeta, texMeta);
                }
                FrameSize dstFrame = new FrameSize(capped[0], capped[1]);
                NativeImage resized = null;
                try {
                    resized = downscaleImageFrameAware(
                            image, frameSize, dstFrame, isPbrDataTexture(name));
                    Optional<AnimationMetadataSection> adjustedAnim =
                            adjustAnimationMetadata(animInfo, frameSize, dstFrame);
                    this.stats.downscaledSprites.incrementAndGet();
                    if (imgW != frameSize.width() || imgH != frameSize.height()) {
                        this.stats.downscaledAnimated.incrementAndGet();
                    }
                    long saved = (long) imgW * imgH - (long) resized.getWidth() * resized.getHeight();
                    if (saved > 0L) {
                        this.stats.savedPixels.addAndGet(saved);
                    }
                    image.close();
                    return targetCtor.create(name, dstFrame, resized, adjustedAnim, extraMeta, texMeta);
                } catch (Throwable t) {
                    if (resized != null) {
                        try {
                            resized.close();
                        } catch (Throwable ignored) {
                        }
                    }
                    LOGGER.warn(
                            "[oalgocraft-client] RuntimeTextureCap: failed to cap {} ({}x{} -> {}x{}): {}",
                            name,
                            frameSize.width(),
                            frameSize.height(),
                            dstFrame.width(),
                            dstFrame.height(),
                            t.toString());
                    if (!image.isClosed()) {
                        return targetCtor.create(name, frameSize, image, animInfo, extraMeta, texMeta);
                    }
                    throw t;
                }
            };
            return this.delegate.loadSprite(spriteId, resource, cappingCtor);
        }

        void logSummary() {
            int capped = this.stats.downscaledSprites.get();
            if (capped > 0) {
                LOGGER.info(
                        "[oalgocraft-client] RuntimeTextureCap atlas {}: capped={} (animated={}, max={}px, align={}), savedSourcePixelsMiB={}",
                        this.atlasLocation,
                        capped,
                        this.stats.downscaledAnimated.get(),
                        this.maxSpriteSize,
                        this.mipAlign,
                        formatMiB(this.stats.savedPixels.get() * 4L));
            }
        }
    }
}
