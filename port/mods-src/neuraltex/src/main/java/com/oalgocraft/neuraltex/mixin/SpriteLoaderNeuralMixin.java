package com.oalgocraft.neuraltex.mixin;

import com.mojang.blaze3d.platform.NativeImage;
import com.oalgocraft.neuraltex.config.NeuralTexConfig;
import com.oalgocraft.neuraltex.math.MaterialClassifier;
import com.oalgocraft.neuraltex.pipeline.DynamicLodStreamingManager;
import com.oalgocraft.neuraltex.pipeline.HybridTexturePipeline;
import com.oalgocraft.neuraltex.pipeline.TextureMaterialTriple;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.SpriteLoader;
import net.minecraft.client.resources.metadata.animation.FrameSize;
import net.minecraft.resources.Identifier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ForkJoinPool;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Intercepts {@code blocks.png} sprite stitching to reconstruct ALL eligible vanilla &amp; modded
 * block textures using tiered multi-resolution seamless PBR allocation inside a single 16384x16384
 * Vulkan atlas:
 * <ul>
 *   <li>Tier 1 ({@code 256x256}): All vanilla blocks + highest-priority biome/worldgen/building modded blocks</li>
 *   <li>Tier 2 ({@code 128x128}): Next 2,400 major biome, worldgen, tech &amp; magic modded blocks</li>
 *   <li>Tier 3 ({@code 64x64}): Next 8,000 modded block sprites</li>
 *   <li>Tier 4 ({@code 32x32}): Every remaining modded block sprite within safe 16384x16384 packing budget</li>
 * </ul>
 * Registers Tier 1 &amp; Tier 2 sprites with {@link DynamicLodStreamingManager} for real-time distance-based
 * upscaling &amp; downscaling while supplying full LabPBR 1.3 {@code _n} + {@code _s} to Iris for every upgraded sprite.
 */
@Mixin(SpriteLoader.class)
public abstract class SpriteLoaderNeuralMixin {
    @Unique
    private static final Logger NEURALTEX$LOG = LoggerFactory.getLogger("oalgoneuraltex");
    @Unique
    private static final Identifier NEURALTEX$BLOCKS_ATLAS =
            Identifier.withDefaultNamespace("textures/atlas/blocks.png");

    // Safe padded pixel budget inside 16384x16384 (268.4M px) leaving ~22% headroom for Stitcher packing
    @Unique
    private static final long NEURALTEX$MAX_ATLAS_PADDED_PIXELS = 210_000_000L;
    @Unique
    private static final int NEURALTEX$SLOT_PADDING = 8; // 4px on each side (mipLevel=2)

    @Unique
    private static final Set<String> NEURALTEX$PRIORITY_BIOME_MODS = Set.of(
            "biomesoplenty", "regions_unexplored", "terralith", "oh_the_biomes_weve_gone",
            "biomeswevegone", "natures_spirit", "atmospheric", "autumnity", "environmental",
            "upgrade_aquatic", "twilightforest", "deeperdarker", "aether", "blue_skies",
            "undergarden", "alexscaves", "gardens_of_the_dead", "netherexp", "caverns_and_chasms"
    );

    @Unique
    private static final Set<String> NEURALTEX$PRIORITY_CONTENT_MODS = Set.of(
            "create", "quark", "supplementaries", "farmersdelight", "ars_nouveau",
            "botania", "malum", "mekanism", "ae2", "immersiveengineering", "cataclysm",
            "forbidden_arcanus", "embers", "oreganized", "mysticalagriculture",
            "pneumaticcraft", "ad_astra", "creatingspace", "chipped", "framedblocks", "domum_ornamentum"
    );

    @Shadow
    @Final
    private Identifier location;

    @ModifyVariable(
            method = "stitch(Ljava/util/List;ILjava/util/concurrent/Executor;)Lnet/minecraft/client/renderer/texture/SpriteLoader$Preparations;",
            at = @At("HEAD"),
            argsOnly = true,
            ordinal = 0)
    private List<SpriteContents> neuraltex$reconstructBlockSprites(List<SpriteContents> sprites) {
        if (!NEURALTEX$BLOCKS_ATLAS.equals(this.location)) {
            return sprites;
        }
        NeuralTexConfig cfg = NeuralTexConfig.get();
        if (!cfg.enabled || cfg.mode == NeuralTexConfig.Mode.OFF || sprites == null || sprites.isEmpty()) {
            return sprites;
        }

        long t0 = System.nanoTime();
        Path gameDir = Minecraft.getInstance() != null ? Minecraft.getInstance().gameDirectory.toPath() : null;
        HybridTexturePipeline pipeline = HybridTexturePipeline.getOrInit(gameDir);
        pipeline.clearRegistry();
        DynamicLodStreamingManager lodMgr = DynamicLodStreamingManager.get();
        lodMgr.resetForAtlasReload();

        int tier1Res = cfg.targetResolution;
        int tier2Res = Math.min(tier1Res, 128);
        int tier3Res = Math.min(tier1Res, 64);
        int tier4Res = Math.min(tier1Res, 32);

        int maxTier1 = cfg.maxHighResAtlasSprites;
        int maxTier2 = 2400;
        int maxTier3 = 8000;

        // Baseline area already occupied by non-candidate sprites (items, animated strips, >32px sprites, or missing source images)
        long usedPaddedPixels = 0L;
        List<Integer> candidateIndices = new ArrayList<>();
        for (int i = 0; i < sprites.size(); i++) {
            SpriteContents sc = sprites.get(i);
            if (sc == null) continue;
            NativeImage origImg = sc.getOriginalImage();
            boolean hasValidImage = origImg != null
                    && origImg.getWidth() >= sc.width()
                    && origImg.getHeight() >= sc.height();
            boolean eligible = hasValidImage
                    && !sc.isAnimated()
                    && sc.width() == sc.height()
                    && sc.width() >= 8 && sc.width() <= 32
                    && sc.width() < tier1Res
                    && sc.name().getPath().startsWith("block/");
            if (eligible) {
                candidateIndices.add(i);
            } else {
                long pw = sc.width() + NEURALTEX$SLOT_PADDING;
                long ph = sc.height() + NEURALTEX$SLOT_PADDING;
                usedPaddedPixels += pw * ph;
            }
        }

        candidateIndices.sort(Comparator.comparingInt(idx -> neuraltex$priorityScore(sprites.get(idx).name())));

        // Assign each eligible block sprite its highest resolution tier that safely fits inside 16384x16384
        int totalCandidates = candidateIndices.size();
        int[] assignedRes = new int[totalCandidates];
        // Reserve baseline 16x16 padded area for all candidates upfront, then pay the incremental upgrade delta
        long baseCandidateArea = 0L;
        for (int k = 0; k < totalCandidates; k++) {
            SpriteContents sc = sprites.get(candidateIndices.get(k));
            long p = sc.width() + NEURALTEX$SLOT_PADDING;
            baseCandidateArea += p * p;
        }
        long projectedPixels = usedPaddedPixels + baseCandidateArea;

        int t1Count = 0, t2Count = 0, t3Count = 0, t4Count = 0;
        for (int k = 0; k < totalCandidates; k++) {
            SpriteContents sc = sprites.get(candidateIndices.get(k));
            long origArea = (long) (sc.width() + NEURALTEX$SLOT_PADDING) * (sc.width() + NEURALTEX$SLOT_PADDING);

            int wanted;
            if (t1Count < maxTier1) {
                wanted = tier1Res;
            } else if (t2Count < maxTier2) {
                wanted = tier2Res;
            } else if (t3Count < maxTier3) {
                wanted = tier3Res;
            } else {
                wanted = tier4Res;
            }

            // Step down cleanly if needed to stay strictly within the 16384x16384 Vulkan atlas budget
            int chosen = 0;
            for (int r = wanted; r >= 32; r >>= 1) {
                if (r <= sc.width()) break;
                long newArea = (long) (r + NEURALTEX$SLOT_PADDING) * (r + NEURALTEX$SLOT_PADDING);
                if (projectedPixels - origArea + newArea <= NEURALTEX$MAX_ATLAS_PADDED_PIXELS) {
                    projectedPixels = projectedPixels - origArea + newArea;
                    chosen = r;
                    break;
                }
            }
            assignedRes[k] = chosen;
            if (chosen >= 256) t1Count++;
            else if (chosen >= 128) t2Count++;
            else if (chosen >= 64) t3Count++;
            else if (chosen >= 32) t4Count++;
        }

        List<SpriteContents> mutable = new ArrayList<>(sprites);
        AtomicInteger upgraded = new AtomicInteger();
        AtomicInteger mathCnt = new AtomicInteger();
        AtomicInteger neuralCnt = new AtomicInteger();
        AtomicInteger failed = new AtomicInteger();

        // Parallelize reconstruction across all CPU cores!
        List<CompletableFuture<Void>> futures = new ArrayList<>(totalCandidates);
        for (int k = 0; k < totalCandidates; k++) {
            final int slotRes = assignedRes[k];
            if (slotRes <= 0) continue;
            final int listIndex = candidateIndices.get(k);
            final SpriteContents orig = sprites.get(listIndex);
            futures.add(CompletableFuture.runAsync(() -> {
                try {
                    NativeImage srcImg = orig.getOriginalImage();
                    int sw = orig.width();
                    int sh = orig.height();
                    if (srcImg == null || srcImg.getWidth() < sw || srcImg.getHeight() < sh) {
                        return;
                    }
                    int[] srcArgb = new int[sw * sh];
                    for (int y = 0; y < sh; y++) {
                        int row = y * sw;
                        for (int x = 0; x < sw; x++) {
                            srcArgb[row + x] = srcImg.getPixel(x, y);
                        }
                    }

                    Identifier id = orig.name();
                    String key = id.toString();
                    // Disk-cache heavy 128x/256x sprites; synthesize lightweight 64x/32x directly in RAM
                    boolean useCache = cfg.diskCacheEnabled && slotRes >= 128;
                    TextureMaterialTriple triple = pipeline.processSprite(
                            key, srcArgb, sw, sh, sw, sh, slotRes, cfg.mode, useCache);

                    NativeImage outImg = new NativeImage(NativeImage.Format.RGBA, triple.width, triple.height, false);
                    for (int y = 0; y < triple.height; y++) {
                        int row = y * triple.width;
                        for (int x = 0; x < triple.width; x++) {
                            outImg.setPixel(x, y, triple.albedoArgb[row + x]);
                        }
                    }

                    SpriteContents replacement = new SpriteContents(
                            id,
                            new FrameSize(triple.width, triple.height),
                            outImg,
                            Optional.empty(),
                            List.of(),
                            Optional.empty());

                    synchronized (mutable) {
                        mutable.set(listIndex, replacement);
                    }
                    orig.close();

                    pipeline.registerPbr(key, triple);
                    // Stream dynamic distance-based LOD on all Tier 1 (256x) & Tier 2 (128x) sprites
                    if (slotRes >= 128) {
                        lodMgr.registerManagedSprite(new DynamicLodStreamingManager.ManagedSprite(
                                id, sw, sh, srcArgb, slotRes, false, slotRes, triple));
                    }

                    upgraded.incrementAndGet();
                    if (triple.route == MaterialClassifier.PipelineRoute.MATHEMATICAL_SEAMLESS) {
                        mathCnt.incrementAndGet();
                    } else {
                        neuralCnt.incrementAndGet();
                    }
                } catch (Throwable t) {
                    failed.incrementAndGet();
                    NEURALTEX$LOG.debug("[oalgoneuraltex] Failed reconstructing {}: {}", orig.name(), t.getMessage());
                }
            }, ForkJoinPool.commonPool()));
        }

        CompletableFuture.allOf(futures.toArray(new CompletableFuture[0])).join();
        double elapsedSec = (System.nanoTime() - t0) / 1_000_000_000.0;
        NEURALTEX$LOG.info(
                "[oalgoneuraltex] Reconstructed {}/{} block sprites in {}s (256x={}, 128x={}, 64x={}, 32x={} | math={}, neural={}, cacheHits={}, failed={}, atlasEst={}M px, mode={})",
                upgraded.get(), sprites.size(),
                String.format(Locale.ROOT, "%.2f", elapsedSec),
                t1Count, t2Count, t3Count, t4Count,
                mathCnt.get(), neuralCnt.get(), pipeline.cacheHitCount(), failed.get(),
                projectedPixels / 1_000_000L, cfg.mode);

        return mutable;
    }

    @Unique
    private static int neuraltex$priorityScore(Identifier id) {
        String ns = id.getNamespace();
        int modTier;
        if ("minecraft".equals(ns)) {
            modTier = 0;
        } else if (NEURALTEX$PRIORITY_BIOME_MODS.contains(ns)) {
            modTier = 10;
        } else if (NEURALTEX$PRIORITY_CONTENT_MODS.contains(ns)) {
            modTier = 20;
        } else {
            modTier = 30;
        }

        MaterialClassifier.MaterialKind kind = MaterialClassifier.classify(id.getPath());
        int kindRank = switch (kind) {
            case ROCK_STRATIFIED, COBBLE_MASONRY, SOIL_ORGANIC, SAND_GRAVEL -> 0;
            case WOOD_GRAIN, FOLIAGE_FABRIC, METAL_ORE -> 1;
            case ICE_SNOW_CRYSTAL, EMISSIVE_CRYSTAL -> 2;
            case NEURAL_RECONSTRUCT -> 3;
        };
        return modTier + kindRank;
    }
}
