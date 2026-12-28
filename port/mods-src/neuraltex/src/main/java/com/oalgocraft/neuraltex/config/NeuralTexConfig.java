package com.oalgocraft.neuraltex.config;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.Reader;
import java.io.Writer;
import java.nio.file.Files;
import java.nio.file.Path;

/**
 * Persistent configuration for OalgoCraft NeuralTex 256x PBR.
 */
public final class NeuralTexConfig {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgoneuraltex");
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();

    public enum Mode {
        HYBRID,       // Mathematical 4D-torus seamless for rock/wood/soil/ore/bricks + Local Neural AI for everything else
        MATH_ONLY,    // Pure mathematical seamless PBR for all blocks
        NEURAL_ONLY,  // Local DLSS5-style Neural Texture Reconstruction for all blocks
        OFF           // Passthrough vanilla textures
    }

    public boolean enabled = true;
    public Mode mode = Mode.HYBRID;

    /** Maximum close-up reconstructed resolution per tile (256, 128, or 64). */
    public int targetResolution = 256;

    /**
     * Maximum number of block sprites promoted to high-resolution slots in blocks.png.
     * At 256x256, 900-1024 sprites plus ~44K modded 16x16 sprites fits comfortably inside a
     * 16384x16384 Vulkan texture atlas without exceeding GPU limits or blowing VRAM.
     */
    public int maxHighResAtlasSprites = 1200;

    /** Enable real-time distance-based dynamic LOD upscaling and downscaling. */
    public boolean dynamicDistanceLod = true;

    /** Distance thresholds in blocks for LOD tiers: 256 -> 128 -> 64 -> 32 -> 16. */
    public float lodDist256 = 18.0f;
    public float lodDist128 = 36.0f;
    public float lodDist64 = 68.0f;
    public float lodDist32 = 112.0f;

    /** Hysteresis band in blocks to prevent LOD oscillation when standing on a tier boundary. */
    public float lodHysteresis = 4.0f;

    /** Maximum dynamic GPU sub-region uploads per client frame to keep frame times rock-solid. */
    public int maxUploadsPerFrame = 6;

    /** Persist reconstructed 256x Albedo/Normal/Specular triples on disk for near-instant reloads. */
    public boolean diskCacheEnabled = true;

    /** Number of background worker threads for local neural & mathematical synthesis. */
    public int workerThreads = Math.max(2, Math.min(12, Runtime.getRuntime().availableProcessors() / 2));

    private static volatile NeuralTexConfig instance = new NeuralTexConfig();
    private static volatile Path configPath;

    public static NeuralTexConfig get() {
        return instance;
    }

    public static void load(Path path) {
        configPath = path;
        if (Files.exists(path)) {
            try (Reader r = Files.newBufferedReader(path)) {
                NeuralTexConfig loaded = GSON.fromJson(r, NeuralTexConfig.class);
                if (loaded != null) {
                    loaded.sanitize();
                    instance = loaded;
                    LOGGER.info("[oalgoneuraltex] Loaded config from {}: mode={} targetRes={} maxSprites={} dynamicLod={}",
                            path, loaded.mode, loaded.targetResolution, loaded.maxHighResAtlasSprites, loaded.dynamicDistanceLod);
                    return;
                }
            } catch (Exception e) {
                LOGGER.warn("[oalgoneuraltex] Failed reading config {}, using defaults: {}", path, e.getMessage());
            }
        }
        instance = new NeuralTexConfig();
        instance.sanitize();
        save();
    }

    public static void save() {
        Path p = configPath;
        if (p == null) return;
        try {
            Files.createDirectories(p.getParent());
            try (Writer w = Files.newBufferedWriter(p)) {
                GSON.toJson(instance, w);
            }
        } catch (Exception e) {
            LOGGER.warn("[oalgoneuraltex] Failed saving config {}: {}", p, e.getMessage());
        }
    }

    public void sanitize() {
        if (mode == null) mode = Mode.HYBRID;
        if (targetResolution != 64 && targetResolution != 128 && targetResolution != 256) {
            targetResolution = 256;
        }
        maxHighResAtlasSprites = Math.max(64, Math.min(2048, maxHighResAtlasSprites));
        lodDist256 = Math.max(4.0f, lodDist256);
        lodDist128 = Math.max(lodDist256 + 4.0f, lodDist128);
        lodDist64 = Math.max(lodDist128 + 8.0f, lodDist64);
        lodDist32 = Math.max(lodDist64 + 8.0f, lodDist32);
        lodHysteresis = Math.max(1.0f, Math.min(12.0f, lodHysteresis));
        maxUploadsPerFrame = Math.max(1, Math.min(32, maxUploadsPerFrame));
        workerThreads = Math.max(1, Math.min(24, workerThreads));
    }

    /** Computes target resolution for a given distance and previous resolution (with hysteresis). */
    public int resolveLodResolution(float distanceBlocks, int currentRes) {
        if (!dynamicDistanceLod) {
            return targetResolution;
        }
        int maxR = targetResolution;
        float h = lodHysteresis;

        // Hysteresis biases slightly toward keeping currentRes to avoid rapid switching
        float d256 = currentRes >= 256 ? lodDist256 + h : Math.max(2.0f, lodDist256 - h * 0.5f);
        float d128 = currentRes >= 128 ? lodDist128 + h : Math.max(d256 + 2.0f, lodDist128 - h * 0.5f);
        float d64 = currentRes >= 64 ? lodDist64 + h : Math.max(d128 + 2.0f, lodDist64 - h * 0.5f);
        float d32 = currentRes >= 32 ? lodDist32 + h : Math.max(d64 + 2.0f, lodDist32 - h * 0.5f);

        int wanted;
        if (distanceBlocks <= d256) {
            wanted = 256;
        } else if (distanceBlocks <= d128) {
            wanted = 128;
        } else if (distanceBlocks <= d64) {
            wanted = 64;
        } else if (distanceBlocks <= d32) {
            wanted = 32;
        } else {
            wanted = 16;
        }
        return Math.min(maxR, wanted);
    }
}
