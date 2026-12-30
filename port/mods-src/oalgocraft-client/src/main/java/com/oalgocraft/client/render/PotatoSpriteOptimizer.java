package com.oalgocraft.client.render;

import com.mojang.blaze3d.platform.NativeImage;
import com.mojang.logging.LogUtils;
import com.oalgocraft.client.util.PotatoMode;
import java.io.IOException;
import java.io.InputStream;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.atlas.SpriteResourceLoader;
import net.minecraft.client.resources.metadata.animation.AnimationMetadataSection;
import net.minecraft.client.resources.metadata.animation.FrameSize;
import net.minecraft.client.resources.metadata.texture.TextureMetadataSection;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.metadata.MetadataSectionType;
import net.minecraft.server.packs.resources.Resource;
import net.minecraft.server.packs.resources.ResourceMetadata;
import net.minecraft.server.packs.resources.ResourceProvider;
import net.minecraft.util.Mth;
import net.neoforged.neoforge.client.textures.SpriteContentsConstructor;
import org.slf4j.Logger;

/**
 * Low-VRAM sprite loader optimization for Extreme Potato Mode ({@code -Doalgocraft.potato=true}).
 *
 * <p>In Minecraft 26.4's native Vulkan renderer (RenderPearl), every animated atlas sprite allocates
 * one persistent GPU texture and texture view per unique animation frame inside
 * {@code SpriteContents$AnimatedTexture.createAnimationState}. Across a modded pack, that creates
 * tens of thousands of individual {@code VkImage} allocations that sit unused in VRAM while Potato
 * Mode has animations disabled. In addition, oversized HD block/item sprites (64x64 to 2048x2048)
 * and the 4096x1024 particle atlas add hundreds of MiB of VRAM and native staging overhead.
 *
 * <p>When Potato Mode is active, this loader:
 * <ul>
 *   <li>Replaces {@code particles.png} sprites with 1x1 transparent stubs (0 PNG decodes, ~16 MiB
 *       to 16 KiB VRAM, zero missing-sprite warnings).</li>
 *   <li>Skips paired LabPBR normal ({@code _n}) and specular ({@code _s}) maps on
 *       {@code blocks.png} and {@code items.png} when their sibling diffuse texture exists (0 PNG
 *       decodes, 0 dead atlas tiles) — matching Iris's {@code MixinDirectoryLister} when Potato
 *       Mode strips Iris.</li>
 *   <li>Crops animated sprite strips to frame 0 and drops {@code AnimationMetadataSection} so
 *       {@code TextureAtlas} creates zero animation frame {@code VkImage}s and zero sprite UBOs.</li>
 *   <li>Downscales oversized HD sprites (&gt; {@code maxSpriteSize}, default 32px) on
 *       {@code blocks.png} and {@code items.png} preserving aspect ratio, skipping any sprite with
 *       custom additional metadata sections.</li>
 * </ul>
 */
public final class PotatoSpriteOptimizer {
    public static final String PROP_STATIC_SPRITES = "oalgocraft.potato.staticSprites";
    public static final String PROP_EMPTY_PARTICLES = "oalgocraft.potato.emptyParticles";
    public static final String PROP_SKIP_PBR_SPRITES = "oalgocraft.potato.skipPbrSprites";
    public static final String PROP_MAX_SPRITE_SIZE = "oalgocraft.potato.maxSpriteSize";
    public static final int DEFAULT_MAX_SPRITE_SIZE = 32;

    private static final Logger LOGGER = LogUtils.getLogger();
    private static final Identifier BLOCKS_ATLAS =
            Identifier.withDefaultNamespace("textures/atlas/blocks.png");
    private static final Identifier ITEMS_ATLAS =
            Identifier.withDefaultNamespace("textures/atlas/items.png");
    private static final Identifier PARTICLES_ATLAS =
            Identifier.withDefaultNamespace("textures/atlas/particles.png");

    private PotatoSpriteOptimizer() {}

    public static boolean shouldFreezeAnimations() {
        return PotatoMode.isEnabled() && parseBooleanProperty(PROP_STATIC_SPRITES, true);
    }

    public static boolean shouldStubParticles(Identifier atlasLocation) {
        return PotatoMode.isEnabled()
                && PARTICLES_ATLAS.equals(atlasLocation)
                && parseBooleanProperty(PROP_EMPTY_PARTICLES, true);
    }

    public static boolean shouldCapAtlasSprites(Identifier atlasLocation) {
        return BLOCKS_ATLAS.equals(atlasLocation) || ITEMS_ATLAS.equals(atlasLocation);
    }

    public static boolean shouldSkipPbrSprites(Identifier atlasLocation) {
        return PotatoMode.isEnabled()
                && shouldCapAtlasSprites(atlasLocation)
                && parseBooleanProperty(PROP_SKIP_PBR_SPRITES, true);
    }

    /**
     * Strips a trailing LabPBR normal ({@code _n}) or specular ({@code _s}) suffix from a sprite
     * path (without file extension), returning {@code null} for non-PBR paths or bare suffix names
     * such as {@code block/_n}.
     */
    public static String stripLabPbrSuffix(String spritePath) {
        if (spritePath == null || spritePath.length() <= 2) {
            return null;
        }
        if (spritePath.endsWith("_n") || spritePath.endsWith("_s")) {
            int baseEnd = spritePath.length() - 2;
            if (spritePath.charAt(baseEnd - 1) == '/') {
                return null;
            }
            return spritePath.substring(0, baseEnd);
        }
        return null;
    }

    /**
     * Matches Iris's {@code MixinDirectoryLister} LabPBR exclusion predicate: returns {@code true}
     * when {@code spriteId} ends with {@code _n} or {@code _s} and both its own texture file and
     * its sibling base diffuse texture ({@code textures/<base>.png}) exist in {@code resources}.
     *
     * <p>Because Extreme Potato Mode strips Iris, vanilla {@code DirectoryLister} would otherwise
     * decode and stitch hundreds of unreferenced LabPBR maps (700+ in LatexCraft, 48 in TaCZ) into
     * {@code blocks.png} and {@code items.png}. Requiring the sibling base file preserves orphan
     * non-PBR sprites (e.g. {@code haunted_glass_n.png}) that have no base texture.
     */
    public static boolean isPairedLabPbrSprite(Identifier spriteId, ResourceProvider resources) {
        if (spriteId == null || resources == null) {
            return false;
        }
        String basePath = stripLabPbrSuffix(spriteId.getPath());
        if (basePath == null) {
            return false;
        }
        Identifier baseFile = spriteId.withPath("textures/" + basePath + ".png");
        if (resources.getResource(baseFile).isEmpty()) {
            return false;
        }
        Identifier selfFile = spriteId.withPath("textures/" + spriteId.getPath() + ".png");
        return resources.getResource(selfFile).isPresent();
    }

    public static int configuredMaxSpriteSize() {
        return parseMaxSpriteSize(System.getProperty(PROP_MAX_SPRITE_SIZE));
    }

    static int parseMaxSpriteSize(String raw) {
        if (raw == null || raw.isBlank()) {
            return DEFAULT_MAX_SPRITE_SIZE;
        }
        String trimmed = raw.trim();
        if ("off".equalsIgnoreCase(trimmed) || "false".equalsIgnoreCase(trimmed)) {
            return 0;
        }
        try {
            int parsed = Integer.parseInt(trimmed);
            if (parsed <= 0) {
                return 0;
            }
            return Math.max(8, parsed);
        } catch (NumberFormatException ignored) {
            return DEFAULT_MAX_SPRITE_SIZE;
        }
    }

    static boolean parseBooleanProperty(String key, boolean defaultValue) {
        String raw = System.getProperty(key);
        if (raw == null || raw.isBlank()) {
            return defaultValue;
        }
        return Boolean.parseBoolean(raw.trim());
    }

    /**
     * Computes aspect-preserving capped sprite dimensions so {@code max(w, h) <= maxSize},
     * never returning dimensions below 1. Returns {@code null} if no downscaling is needed.
     */
    public static int[] computeCappedSize(int width, int height, int maxSize) {
        if (maxSize <= 0 || width <= 0 || height <= 0) {
            return null;
        }
        int longest = Math.max(width, height);
        if (longest <= maxSize) {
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
        return new int[] {dstW, dstH};
    }

    public static SpriteResourceLoader wrapLoader(
            Identifier atlasLocation,
            Set<MetadataSectionType<?>> additionalMetadata,
            SpriteResourceLoader delegate) {
        return wrapLoader(atlasLocation, additionalMetadata, delegate, null);
    }

    public static SpriteResourceLoader wrapLoader(
            Identifier atlasLocation,
            Set<MetadataSectionType<?>> additionalMetadata,
            SpriteResourceLoader delegate,
            ResourceProvider resourceProvider) {
        if (!PotatoMode.isEnabled() || atlasLocation == null) {
            return delegate;
        }
        final boolean stubParticles = shouldStubParticles(atlasLocation);
        final boolean skipPbrSprites = resourceProvider != null && shouldSkipPbrSprites(atlasLocation);
        final boolean freezeAnimations = shouldFreezeAnimations();
        final int maxSpriteSize = shouldCapAtlasSprites(atlasLocation) ? configuredMaxSpriteSize() : 0;
        if (!stubParticles && !skipPbrSprites && !freezeAnimations && maxSpriteSize <= 0) {
            return delegate;
        }
        final Stats stats = new Stats();
        return new TrackedLoader(
                atlasLocation,
                additionalMetadata,
                resourceProvider,
                stubParticles,
                skipPbrSprites,
                freezeAnimations,
                maxSpriteSize,
                stats);
    }

    public static void logStatsIfTracked(SpriteResourceLoader loader) {
        if (loader instanceof TrackedLoader tracked) {
            tracked.logSummary();
        }
    }

    static final class Stats {
        final AtomicInteger stubbedParticles = new AtomicInteger();
        final AtomicInteger skippedPbrSprites = new AtomicInteger();
        final AtomicInteger frozenAnimations = new AtomicInteger();
        final AtomicInteger downscaledSprites = new AtomicInteger();
        final AtomicLong savedSourcePixels = new AtomicLong();
    }

    private static final class TrackedLoader implements SpriteResourceLoader {
        private final Identifier atlasLocation;
        private final Set<MetadataSectionType<?>> additionalMetadataTypes;
        private final ResourceProvider resourceProvider;
        private final boolean stubParticles;
        private final boolean skipPbrSprites;
        private final boolean freezeAnimations;
        private final int maxSpriteSize;
        private final Stats stats;

        private TrackedLoader(
                Identifier atlasLocation,
                Set<MetadataSectionType<?>> additionalMetadataTypes,
                ResourceProvider resourceProvider,
                boolean stubParticles,
                boolean skipPbrSprites,
                boolean freezeAnimations,
                int maxSpriteSize,
                Stats stats) {
            this.atlasLocation = atlasLocation;
            this.additionalMetadataTypes = additionalMetadataTypes;
            this.resourceProvider = resourceProvider;
            this.stubParticles = stubParticles;
            this.skipPbrSprites = skipPbrSprites;
            this.freezeAnimations = freezeAnimations;
            this.maxSpriteSize = maxSpriteSize;
            this.stats = stats;
        }

        @Override
        public SpriteContents loadSprite(
                Identifier spriteId,
                Resource resource,
                SpriteContentsConstructor constructor) {
            SpriteContentsConstructor ctor = constructor != null ? constructor : SpriteContents::new;
            if (this.stubParticles) {
                this.stats.stubbedParticles.incrementAndGet();
                return ctor.create(
                        spriteId,
                        new FrameSize(1, 1),
                        new NativeImage(NativeImage.Format.RGBA, 1, 1, true),
                        Optional.empty(),
                        List.of(),
                        Optional.empty());
            }
            if (this.skipPbrSprites && isPairedLabPbrSprite(spriteId, this.resourceProvider)) {
                this.stats.skippedPbrSprites.incrementAndGet();
                return null;
            }

            Optional<AnimationMetadataSection> animationMeta;
            Optional<TextureMetadataSection> textureMeta;
            List<MetadataSectionType.WithValue<?>> extraMeta;
            try {
                ResourceMetadata metadata = resource.metadata();
                animationMeta = metadata.getSection(AnimationMetadataSection.TYPE);
                textureMeta = metadata.getSection(TextureMetadataSection.TYPE);
                extraMeta = metadata.getTypedSections(this.additionalMetadataTypes);
            } catch (Exception ex) {
                LOGGER.error("Unable to parse metadata from {}", spriteId, ex);
                return null;
            }

            NativeImage image;
            try (InputStream stream = resource.open()) {
                image = NativeImage.read(stream);
            } catch (IOException ex) {
                LOGGER.error("Using missing texture, unable to load {}", spriteId, ex);
                return null;
            }

            try {
                int imgW = image.getWidth();
                int imgH = image.getHeight();
                FrameSize frameSize;
                if (animationMeta.isPresent()) {
                    frameSize = animationMeta.get().calculateFrameSize(imgW, imgH);
                    if (!Mth.isMultipleOf(imgW, frameSize.width())
                            || !Mth.isMultipleOf(imgH, frameSize.height())) {
                        LOGGER.error(
                                "Image {} size {},{} is not multiple of frame size {},{}",
                                spriteId,
                                imgW,
                                imgH,
                                frameSize.width(),
                                frameSize.height());
                        image.close();
                        return null;
                    }
                    if (this.freezeAnimations) {
                        int frameW = frameSize.width();
                        int frameH = frameSize.height();
                        if (imgW != frameW || imgH != frameH) {
                            NativeImage firstFrame = new NativeImage(image.format(), frameW, frameH, false);
                            try {
                                image.copyRect(firstFrame, 0, 0, 0, 0, frameW, frameH, false, false);
                            } catch (Throwable t) {
                                firstFrame.close();
                                throw t;
                            }
                            image.close();
                            image = firstFrame;
                            this.stats.savedSourcePixels.addAndGet((long) imgW * imgH - (long) frameW * frameH);
                        }
                        animationMeta = Optional.empty();
                        this.stats.frozenAnimations.incrementAndGet();
                    }
                } else {
                    frameSize = new FrameSize(imgW, imgH);
                }

                if (this.maxSpriteSize > 0
                        && animationMeta.isEmpty()
                        && (extraMeta == null || extraMeta.isEmpty())) {
                    int[] capped = computeCappedSize(frameSize.width(), frameSize.height(), this.maxSpriteSize);
                    if (capped != null) {
                        int dstW = capped[0];
                        int dstH = capped[1];
                        NativeImage scaled = new NativeImage(image.format(), dstW, dstH, false);
                        try {
                            image.resizeSubRectTo(0, 0, frameSize.width(), frameSize.height(), scaled);
                        } catch (Throwable t) {
                            scaled.close();
                            throw t;
                        }
                        this.stats.savedSourcePixels.addAndGet(
                                (long) frameSize.width() * frameSize.height() - (long) dstW * dstH);
                        image.close();
                        image = scaled;
                        frameSize = new FrameSize(dstW, dstH);
                        this.stats.downscaledSprites.incrementAndGet();
                    }
                }

                return ctor.create(spriteId, frameSize, image, animationMeta, extraMeta, textureMeta);
            } catch (Throwable t) {
                try {
                    image.close();
                } catch (Throwable ignored) {
                }
                throw t;
            }
        }

        void logSummary() {
            int stubbed = this.stats.stubbedParticles.get();
            int skippedPbr = this.stats.skippedPbrSprites.get();
            int frozen = this.stats.frozenAnimations.get();
            int downscaled = this.stats.downscaledSprites.get();
            if (stubbed > 0 || skippedPbr > 0 || frozen > 0 || downscaled > 0) {
                double savedMiB = (this.stats.savedSourcePixels.get() * 4.0) / (1024.0 * 1024.0);
                LOGGER.info(
                        "[oalgocraft-client] Potato Mode atlas {}: skippedPbr={}, frozenAnim={}, downscaled={}, stubbedParticles={}, savedSourcePixelsMiB={}",
                        this.atlasLocation,
                        skippedPbr,
                        frozen,
                        downscaled,
                        stubbed,
                        String.format(java.util.Locale.ROOT, "%.2f", savedMiB));
            }
        }
    }
}
