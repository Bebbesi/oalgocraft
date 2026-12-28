package com.oalgocraft.neuraltex.pipeline;

import com.oalgocraft.neuraltex.config.NeuralTexConfig;
import com.oalgocraft.neuraltex.math.MaterialClassifier;
import com.oalgocraft.neuraltex.math.MathematicalSeamlessEngine;
import com.oalgocraft.neuraltex.nn.NeuralTextureReconstructor;
import com.oalgocraft.neuraltex.nn.NtrWeights;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.zip.DeflaterOutputStream;
import java.util.zip.InflaterInputStream;

/**
 * Unified hybrid texture reconstruction pipeline combining:
 * <ul>
 *   <li>4D-torus Mathematical Seamless Procedural PBR ({@link MathematicalSeamlessEngine}) for
 *       natural geological, masonry, wood, organic, crystal, and ore materials</li>
 *   <li>Local RTX 5090-trained DLSS5-style Neural Texture Reconstruction ({@link NeuralTextureReconstructor})
 *       for all other crafted, machine, decorative, and modded textures</li>
 *   <li>Animated vertical strip handling (each frame reconstructed cleanly at target resolution)</li>
 *   <li>Content-hashed compressed disk cache for instant reloads</li>
 * </ul>
 */
public final class HybridTexturePipeline {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgoneuraltex");
    private static final int CACHE_MAGIC = 0x4E544331; // "NTC1"
    private static final int CACHE_SCHEMA = 3;

    private final NeuralTextureReconstructor neural;
    private final Path cacheDir;

    /** Registry of generated full-res LabPBR triples (normal + specular) keyed by sprite Identifier string. */
    private final ConcurrentHashMap<String, TextureMaterialTriple> pbrRegistry = new ConcurrentHashMap<>();

    private final AtomicInteger mathGenerated = new AtomicInteger();
    private final AtomicInteger neuralGenerated = new AtomicInteger();
    private final AtomicInteger cacheHits = new AtomicInteger();
    private final AtomicLong totalComputeNanos = new AtomicLong();

    private static volatile HybridTexturePipeline singleton;

    public HybridTexturePipeline(NeuralTextureReconstructor neural, Path cacheDir) {
        this.neural = neural;
        this.cacheDir = cacheDir;
    }

    public static synchronized HybridTexturePipeline getOrInit(Path gameDir) {
        if (singleton != null) {
            return singleton;
        }
        try {
            NtrWeights weights = NtrWeights.loadFromClasspath();
            NeuralTextureReconstructor recon = new NeuralTextureReconstructor(weights);
            Path cache = gameDir != null ? gameDir.resolve(".oalgoneuraltex-cache") : null;
            singleton = new HybridTexturePipeline(recon, cache);
            LOGGER.info("[oalgoneuraltex] Initialized local NeuralTexReconNet ({} float32 params, {} tensors) + 4D Torus Mathematical Seamless Engine",
                    weights.totalParameters(), weights.tensorCount());
        } catch (IOException e) {
            throw new RuntimeException("Failed to load bundled NeuralTexReconNet weights", e);
        }
        return singleton;
    }

    public static HybridTexturePipeline getIfInitialized() {
        return singleton;
    }

    public NeuralTextureReconstructor neural() {
        return neural;
    }

    public TextureMaterialTriple getRegisteredPbr(String spriteKey) {
        return pbrRegistry.get(spriteKey);
    }

    public void registerPbr(String spriteKey, TextureMaterialTriple triple) {
        if (spriteKey != null && triple != null) {
            // Strip albedoArgb from PBR registry to cut heap overhead by 33% across universal modded atlases
            TextureMaterialTriple pbrOnly = new TextureMaterialTriple(
                    triple.width, triple.height, null, triple.normalArgb, triple.specularArgb, triple.route, triple.kind);
            pbrRegistry.put(spriteKey, pbrOnly);
        }
    }

    public int registeredCount() {
        return pbrRegistry.size();
    }

    public int mathGeneratedCount() {
        return mathGenerated.get();
    }

    public int neuralGeneratedCount() {
        return neuralGenerated.get();
    }

    public int cacheHitCount() {
        return cacheHits.get();
    }

    public double avgComputeMs() {
        int total = mathGenerated.get() + neuralGenerated.get();
        if (total == 0) return 0.0;
        return (totalComputeNanos.get() / 1_000_000.0) / total;
    }

    public void clearRegistry() {
        pbrRegistry.clear();
    }

    /**
     * Reconstructs a single tile or vertical animated sprite strip ({@code srcH = frames * frameH})
     * to {@code targetRes x (frames * targetRes)} according to the active {@link NeuralTexConfig.Mode}.
     */
    public TextureMaterialTriple processSprite(
            String spriteKey,
            int[] srcArgb,
            int srcW,
            int srcH,
            int frameW,
            int frameH,
            int targetRes,
            NeuralTexConfig.Mode mode,
            boolean useDiskCache) {

        if (srcW <= 0 || srcH <= 0 || frameW <= 0 || frameH <= 0) {
            throw new IllegalArgumentException("Invalid sprite dimensions: " + srcW + "x" + srcH);
        }

        int frameCount = Math.max(1, srcH / frameH);
        int outFrameW = targetRes;
        int outFrameH = Math.max(1, (int) Math.round(targetRes * ((double) frameH / frameW)));
        int outTotalH = outFrameH * frameCount;

        MaterialClassifier.MaterialKind kind = MaterialClassifier.classify(spriteKey);
        MaterialClassifier.PipelineRoute route = resolveRoute(kind, mode);

        String cacheKey = null;
        if (useDiskCache && cacheDir != null) {
            cacheKey = computeCacheKey(spriteKey, srcArgb, srcW, srcH, outFrameW, outTotalH, route);
            TextureMaterialTriple cached = readFromCache(cacheKey, route, kind);
            if (cached != null) {
                cacheHits.incrementAndGet();
                return cached;
            }
        }

        long t0 = System.nanoTime();
        TextureMaterialTriple result;
        if (frameCount == 1) {
            result = synthesizeSingleFrame(spriteKey, srcArgb, srcW, srcH, outFrameW, outFrameH, kind, route);
        } else {
            // Reconstruct each animation frame cleanly so animated blocks (water, lava, lanterns, prismarine, magma)
            // preserve exact frame count and seamless per-frame PBR!
            int totalOut = outFrameW * outTotalH;
            int[] fullAlb = new int[totalOut];
            int[] fullNorm = new int[totalOut];
            int[] fullSpec = new int[totalOut];
            int srcFramePixels = srcW * frameH;
            int outFramePixels = outFrameW * outFrameH;
            int[] frameBuf = new int[srcFramePixels];

            for (int f = 0; f < frameCount; f++) {
                System.arraycopy(srcArgb, f * srcFramePixels, frameBuf, 0, srcFramePixels);
                TextureMaterialTriple ft = synthesizeSingleFrame(
                        spriteKey, frameBuf, srcW, frameH, outFrameW, outFrameH, kind, route);
                int dstOff = f * outFramePixels;
                System.arraycopy(ft.albedoArgb, 0, fullAlb, dstOff, outFramePixels);
                System.arraycopy(ft.normalArgb, 0, fullNorm, dstOff, outFramePixels);
                System.arraycopy(ft.specularArgb, 0, fullSpec, dstOff, outFramePixels);
            }
            result = new TextureMaterialTriple(outFrameW, outTotalH, fullAlb, fullNorm, fullSpec, route, kind);
        }
        long elapsed = System.nanoTime() - t0;
        totalComputeNanos.addAndGet(elapsed);

        if (route == MaterialClassifier.PipelineRoute.MATHEMATICAL_SEAMLESS) {
            mathGenerated.incrementAndGet();
        } else {
            neuralGenerated.incrementAndGet();
        }

        if (cacheKey != null) {
            writeToCache(cacheKey, result);
        }
        return result;
    }

    private TextureMaterialTriple synthesizeSingleFrame(
            String spriteKey,
            int[] frameArgb,
            int w,
            int h,
            int outW,
            int outH,
            MaterialClassifier.MaterialKind kind,
            MaterialClassifier.PipelineRoute route) {
        if (route == MaterialClassifier.PipelineRoute.MATHEMATICAL_SEAMLESS) {
            return MathematicalSeamlessEngine.generate(spriteKey, frameArgb, w, h, outW, outH, kind);
        }
        return neural.reconstruct(spriteKey, frameArgb, w, h, outW, outH, kind);
    }

    private static MaterialClassifier.PipelineRoute resolveRoute(
            MaterialClassifier.MaterialKind kind, NeuralTexConfig.Mode mode) {
        return switch (mode) {
            case MATH_ONLY -> MaterialClassifier.PipelineRoute.MATHEMATICAL_SEAMLESS;
            case NEURAL_ONLY -> MaterialClassifier.PipelineRoute.NEURAL_RECONSTRUCT;
            case HYBRID, OFF -> MaterialClassifier.routeFor(kind);
        };
    }

    private static String computeCacheKey(
            String spriteKey, int[] srcArgb, int srcW, int srcH,
            int outW, int outH, MaterialClassifier.PipelineRoute route) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            md.update((CACHE_SCHEMA + "|" + spriteKey + "|" + srcW + "x" + srcH + "->" + outW + "x" + outH + "|" + route.name()).getBytes());
            byte[] row = new byte[Math.min(srcArgb.length, 4096) * 4];
            int step = Math.max(1, srcArgb.length / 4096);
            int p = 0;
            for (int i = 0; i < srcArgb.length && p + 3 < row.length; i += step) {
                int v = srcArgb[i];
                row[p++] = (byte) (v >>> 24);
                row[p++] = (byte) (v >>> 16);
                row[p++] = (byte) (v >>> 8);
                row[p++] = (byte) v;
            }
            md.update(row, 0, p);
            return HexFormat.of().formatHex(md.digest()).substring(0, 24);
        } catch (Exception e) {
            return Integer.toHexString((spriteKey + outW + "x" + outH).hashCode());
        }
    }

    private TextureMaterialTriple readFromCache(
            String key, MaterialClassifier.PipelineRoute route, MaterialClassifier.MaterialKind kind) {
        if (cacheDir == null) return null;
        Path file = cacheDir.resolve(key.substring(0, 2)).resolve(key + ".ntc");
        if (!Files.exists(file)) return null;
        try (DataInputStream dis = new DataInputStream(
                new BufferedInputStream(new InflaterInputStream(Files.newInputStream(file)), 32768))) {
            int magic = dis.readInt();
            int schema = dis.readInt();
            if (magic != CACHE_MAGIC || schema != CACHE_SCHEMA) {
                return null;
            }
            int w = dis.readInt();
            int h = dis.readInt();
            if (w <= 0 || h <= 0 || w > 1024 || h > 32768) {
                return null;
            }
            int n = w * h;
            int[] alb = new int[n];
            int[] norm = new int[n];
            int[] spec = new int[n];
            for (int i = 0; i < n; i++) alb[i] = dis.readInt();
            for (int i = 0; i < n; i++) norm[i] = dis.readInt();
            for (int i = 0; i < n; i++) spec[i] = dis.readInt();
            return new TextureMaterialTriple(w, h, alb, norm, spec, route, kind);
        } catch (Exception e) {
            try { Files.deleteIfExists(file); } catch (IOException ignored) {}
            return null;
        }
    }

    private void writeToCache(String key, TextureMaterialTriple triple) {
        if (cacheDir == null) return;
        Path sub = cacheDir.resolve(key.substring(0, 2));
        Path file = sub.resolve(key + ".ntc");
        Path tmp = sub.resolve(key + ".tmp");
        try {
            Files.createDirectories(sub);
            try (DataOutputStream dos = new DataOutputStream(
                    new BufferedOutputStream(new DeflaterOutputStream(Files.newOutputStream(tmp)), 32768))) {
                dos.writeInt(CACHE_MAGIC);
                dos.writeInt(CACHE_SCHEMA);
                dos.writeInt(triple.width);
                dos.writeInt(triple.height);
                int n = triple.width * triple.height;
                for (int i = 0; i < n; i++) dos.writeInt(triple.albedoArgb[i]);
                for (int i = 0; i < n; i++) dos.writeInt(triple.normalArgb[i]);
                for (int i = 0; i < n; i++) dos.writeInt(triple.specularArgb[i]);
            }
            Files.move(tmp, file, java.nio.file.StandardCopyOption.REPLACE_EXISTING);
        } catch (Exception e) {
            try { Files.deleteIfExists(tmp); } catch (IOException ignored) {}
        }
    }
}
