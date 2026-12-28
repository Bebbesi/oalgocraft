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
import java.util.Optional;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ForkJoinPool;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Intercepts {@code blocks.png} sprite stitching to reconstruct eligible block textures to
 * 256x256 seamless Albedo + LabPBR 1.3 Normal/AO/Height + Specular maps using our hybrid
 * 4D-torus Mathematical Engine + local RTX 5090-trained DLSS5-style Neural Texture Reconstruction model,
 * and registers them with {@link DynamicLodStreamingManager} for real-time distance-based LOD streaming.
 */
@Mixin(SpriteLoader.class)
public abstract class SpriteLoaderNeuralMixin {
    @Unique
    private static final Logger NEURALTEX$LOG = LoggerFactory.getLogger("oalgoneuraltex");
    @Unique
    private static final Identifier NEURALTEX$BLOCKS_ATLAS =
            Identifier.withDefaultNamespace("textures/atlas/blocks.png");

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

        int targetRes = cfg.targetResolution;
        int maxSprites = cfg.maxHighResAtlasSprites;

        // Prioritize vanilla block textures first, then modded terrain/stone/wood/ore blocks,
        // keeping total atlas area strictly inside GPU Vulkan max texture bounds (<= 16384x16384).
        List<Integer> candidateIndices = new ArrayList<>();
        for (int i = 0; i < sprites.size(); i++) {
            SpriteContents sc = sprites.get(i);
            if (sc == null || sc.isAnimated()) continue;
            if (sc.width() != sc.height()) continue;
            if (sc.width() < 8 || sc.width() > 32 || sc.width() >= targetRes) continue;
            Identifier id = sc.name();
            if (!id.getPath().startsWith("block/")) continue;
            candidateIndices.add(i);
        }

        candidateIndices.sort(Comparator.comparingInt(idx -> neuraltex$priorityScore(sprites.get(idx).name())));
        int limit = Math.min(candidateIndices.size(), maxSprites);

        List<SpriteContents> mutable = new ArrayList<>(sprites);
        AtomicInteger upgraded = new AtomicInteger();
        AtomicInteger mathCnt = new AtomicInteger();
        AtomicInteger neuralCnt = new AtomicInteger();
        AtomicInteger failed = new AtomicInteger();

        // Parallelize reconstruction across the Stitch executor for multi-core speed!
        List<CompletableFuture<Void>> futures = new ArrayList<>(limit);
        for (int k = 0; k < limit; k++) {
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
                    TextureMaterialTriple triple = pipeline.processSprite(
                            key, srcArgb, sw, sh, sw, sh, targetRes, cfg.mode, cfg.diskCacheEnabled);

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
                    lodMgr.registerManagedSprite(new DynamicLodStreamingManager.ManagedSprite(
                            id, sw, sh, srcArgb, targetRes, false, targetRes, triple));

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
                "[oalgoneuraltex] Reconstructed {}/{} block sprites to {}x{} in {}s (math-seamless={}, neural-ai={}, cacheHits={}, failed={}, mode={})",
                upgraded.get(), sprites.size(), targetRes, targetRes,
                String.format("%.2f", elapsedSec),
                mathCnt.get(), neuralCnt.get(), pipeline.cacheHitCount(), failed.get(), cfg.mode);

        return mutable;
    }

    @Unique
    private static int neuraltex$priorityScore(Identifier id) {
        boolean isVanilla = "minecraft".equals(id.getNamespace());
        MaterialClassifier.MaterialKind kind = MaterialClassifier.classify(id.getPath());
        int kindRank = switch (kind) {
            case ROCK_STRATIFIED, COBBLE_MASONRY, SOIL_ORGANIC, SAND_GRAVEL -> 0;
            case WOOD_GRAIN, METAL_ORE, ICE_SNOW_CRYSTAL -> 1;
            case EMISSIVE_CRYSTAL, FOLIAGE_FABRIC -> 2;
            case NEURAL_RECONSTRUCT -> 3;
        };
        return (isVanilla ? 0 : 10) + kindRank;
    }
}
