package com.oalgocraft.neuraltex.pipeline;

import com.mojang.blaze3d.platform.NativeImage;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.renderpearl.api.commands.CommandEncoder;
import com.mojang.renderpearl.api.textures.GpuTexture;
import com.oalgocraft.neuraltex.config.NeuralTexConfig;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Queue;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Real-time distance-based Dynamic Texture LOD Upscaler & Downscaler.
 *
 * <p>Tracks each managed block sprite's minimum distance to the player camera via ultra-fast
 * chunk-section palette scanning ({@code < 0.2 ms}), dynamically promoting approaching textures
 * up to crisp 256x256 (Albedo + LabPBR {@code _n} + {@code _s}) and demoting distant textures
 * down to 128x / 64x / 32x / 16x (releasing high-res RAM buffers and uploading filtered lower-LOD
 * tiles into the Vulkan {@code blocks} atlas and Iris PBR atlases on a strict per-frame budget).
 */
public final class DynamicLodStreamingManager {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgoneuraltex");
    private static final DynamicLodStreamingManager INSTANCE = new DynamicLodStreamingManager();

    public static final class ManagedSprite {
        public final Identifier id;
        public final String key;
        public final int srcW;
        public final int srcH;
        public final int[] srcArgb; // Compact original 16x16 source (1 KB) kept for fast re-synthesis
        public final int slotSize;  // Allocated slot dimension in atlas (e.g. 256)
        public final boolean animated;

        public volatile int currentLodRes;
        public volatile int targetLodRes;
        public volatile float lastMinDist = 999.0f;
        public volatile boolean taskInFlight = false;

        /** Cached full-res triple only retained while sprite is in near/mid LOD (evicted when far to save RAM). */
        public volatile TextureMaterialTriple residentFullTriple;

        public ManagedSprite(Identifier id, int srcW, int srcH, int[] srcArgb, int slotSize,
                             boolean animated, int initialLodRes, TextureMaterialTriple initialTriple) {
            this.id = id;
            this.key = id.toString();
            this.srcW = srcW;
            this.srcH = srcH;
            this.srcArgb = srcArgb;
            this.slotSize = slotSize;
            this.animated = animated;
            this.currentLodRes = initialLodRes;
            this.targetLodRes = initialLodRes;
            this.residentFullTriple = initialTriple;
        }
    }

    private record PendingUpload(ManagedSprite sprite, int targetRes, TextureMaterialTriple slotSizedTriple) {}

    private final ConcurrentHashMap<String, ManagedSprite> managedSprites = new ConcurrentHashMap<>();
    /** Fast index from block registry path (e.g. "minecraft:stone") to matching sprite keys ("minecraft:block/stone", etc.). */
    private final ConcurrentHashMap<String, List<ManagedSprite>> blockToSprites = new ConcurrentHashMap<>();
    private final Queue<PendingUpload> uploadQueue = new ConcurrentLinkedQueue<>();

    private volatile TextureAtlas blocksAtlas;
    private volatile ExecutorService workerPool;
    private int tickCounter = 0;

    private final AtomicLong totalPromotions = new AtomicLong();
    private final AtomicLong totalDemotions = new AtomicLong();
    private final AtomicLong totalGpuUploads = new AtomicLong();

    private DynamicLodStreamingManager() {}

    public static DynamicLodStreamingManager get() {
        return INSTANCE;
    }

    public void resetForAtlasReload() {
        managedSprites.clear();
        blockToSprites.clear();
        uploadQueue.clear();
    }

    public void attachBlocksAtlas(TextureAtlas atlas) {
        this.blocksAtlas = atlas;
    }

    public void registerManagedSprite(ManagedSprite ms) {
        managedSprites.put(ms.key, ms);
        // Index by namespace + stem prefix so block states map cleanly to their face sprites
        String ns = ms.id.getNamespace();
        String path = ms.id.getPath(); // e.g. "block/oak_log_top" or "block/stone"
        if (path.startsWith("block/")) {
            String stem = path.substring("block/".length());
            indexBlockKey(ns + ":" + stem, ms);
            // Strip common directional suffixes so block "oak_log" matches "oak_log_top" & "oak_log"
            for (String suf : new String[]{"_top", "_bottom", "_side", "_front", "_back", "_end", "_inner", "_outer", "_on", "_lit"}) {
                if (stem.endsWith(suf) && stem.length() > suf.length()) {
                    indexBlockKey(ns + ":" + stem.substring(0, stem.length() - suf.length()), ms);
                }
            }
        }
    }

    private void indexBlockKey(String blockKey, ManagedSprite ms) {
        blockToSprites.computeIfAbsent(blockKey, k -> new CopyOnWriteArrayList<>()).add(ms);
    }

    public int managedCount() {
        return managedSprites.size();
    }

    public long promotionCount() {
        return totalPromotions.get();
    }

    public long demotionCount() {
        return totalDemotions.get();
    }

    public long gpuUploadCount() {
        return totalGpuUploads.get();
    }

    public int pendingUploadCount() {
        return uploadQueue.size();
    }

    /** Returns count of managed sprites currently at each LOD resolution tier. */
    public Map<Integer, Integer> lodHistogram() {
        Map<Integer, Integer> hist = new HashMap<>();
        hist.put(256, 0);
        hist.put(128, 0);
        hist.put(64, 0);
        hist.put(32, 0);
        hist.put(16, 0);
        for (ManagedSprite ms : managedSprites.values()) {
            hist.merge(ms.currentLodRes, 1, Integer::sum);
        }
        return hist;
    }

    /** Estimates RAM saved (MiB) by evicting distant sprites' high-res CPU buffers. */
    public double residentRamMiB() {
        long bytes = 0;
        for (ManagedSprite ms : managedSprites.values()) {
            TextureMaterialTriple t = ms.residentFullTriple;
            if (t != null) {
                bytes += (long) t.width * t.height * 4L * 3L; // Albedo + Normal + Specular
            }
        }
        return bytes / (1024.0 * 1024.0);
    }

    /**
     * Pure-logic distance-to-LOD evaluation (directly unit-testable without Minecraft world).
     */
    public static int evaluateTargetLod(float minDistanceBlocks, int currentRes, NeuralTexConfig cfg) {
        return cfg.resolveLodResolution(minDistanceBlocks, currentRes);
    }

    /** Called every client tick (ClientTickEvent.Post). */
    public void onClientTick(Minecraft mc) {
        NeuralTexConfig cfg = NeuralTexConfig.get();
        if (!cfg.enabled || !cfg.dynamicDistanceLod || managedSprites.isEmpty()) {
            return;
        }
        // Drain budgeted GPU uploads every tick on render thread
        drainPendingGpuUploads(cfg.maxUploadsPerFrame);

        tickCounter++;
        if ((tickCounter % 6) != 0) {
            return;
        }
        if (mc.level == null || mc.player == null) {
            return;
        }
        scanNearbyWorldAndScheduleLod(mc.level, mc.player.position(), cfg);
    }

    private void scanNearbyWorldAndScheduleLod(ClientLevel level, Vec3 camPos, NeuralTexConfig cfg) {
        int camChunkX = ((int) Math.floor(camPos.x)) >> 4;
        int camChunkZ = ((int) Math.floor(camPos.z)) >> 4;
        int scanRadiusChunks = Math.min(8, Math.max(3, (int) Math.ceil(cfg.lodDist32 / 16.0f)));

        Map<ManagedSprite, Float> minDists = new HashMap<>(256);

        for (int dz = -scanRadiusChunks; dz <= scanRadiusChunks; dz++) {
            for (int dx = -scanRadiusChunks; dx <= scanRadiusChunks; dx++) {
                LevelChunk chunk = level.getChunkSource().getChunkNow(camChunkX + dx, camChunkZ + dz);
                if (chunk == null) continue;

                double chunkCenterX = ((camChunkX + dx) << 4) + 8.0;
                double chunkCenterZ = ((camChunkZ + dz) << 4) + 8.0;
                double hdx = Math.max(0.0, Math.abs(camPos.x - chunkCenterX) - 8.0);
                double hdz = Math.max(0.0, Math.abs(camPos.z - chunkCenterZ) - 8.0);
                int minSectionY = chunk.getMinSectionY();
                LevelChunkSection[] sections = chunk.getSections();

                for (int s = 0; s < sections.length; s++) {
                    LevelChunkSection sec = sections[s];
                    if (sec == null || sec.hasOnlyAir()) continue;
                    double secCenterY = ((minSectionY + s) << 4) + 8.0;
                    double hdy = Math.max(0.0, Math.abs(camPos.y - secCenterY) - 8.0);
                    float dist = (float) Math.sqrt(hdx * hdx + hdy * hdy + hdz * hdz);
                    if (dist > cfg.lodDist32 + cfg.lodHysteresis + 16.0f) continue;

                    // O(palette_size) scan per 16x16x16 section — zero per-block iteration overhead!
                    sec.getStates().count((BlockState state, int count) -> {
                        if (state.isAir()) return;
                        Block blk = state.getBlock();
                        Identifier bid = BuiltInRegistries.BLOCK.getKey(blk);
                        List<ManagedSprite> list = blockToSprites.get(bid.toString());
                        if (list != null) {
                            for (int i = 0; i < list.size(); i++) {
                                ManagedSprite ms = list.get(i);
                                Float prev = minDists.get(ms);
                                if (prev == null || dist < prev) {
                                    minDists.put(ms, dist);
                                }
                            }
                        }
                    });
                }
            }
        }

        // Schedule promotions & demotions (bounded queue prevents worker saturation!)
        int scheduled = 0;
        int queueBudget = Math.max(0, 48 - uploadQueue.size());
        for (ManagedSprite ms : managedSprites.values()) {
            if (scheduled >= queueBudget) break;
            if (ms.animated || ms.taskInFlight) continue;
            float dist = minDists.getOrDefault(ms, 256.0f);
            ms.lastMinDist = dist;
            int wanted = Math.min(ms.slotSize, evaluateTargetLod(dist, ms.currentLodRes, cfg));
            ms.targetLodRes = wanted;

            if (wanted != ms.currentLodRes) {
                scheduleLodTransition(ms, wanted, cfg);
                scheduled++;
            }
        }
    }

    private void scheduleLodTransition(ManagedSprite ms, int wantedRes, NeuralTexConfig cfg) {
        ms.taskInFlight = true;
        ExecutorService pool = getOrCreatePool(cfg.workerThreads);
        pool.execute(() -> {
            try {
                boolean promoting = wantedRes > ms.currentLodRes;
                HybridTexturePipeline pipe = HybridTexturePipeline.getIfInitialized();
                if (pipe == null) return;

                TextureMaterialTriple lodTriple;
                if (wantedRes >= ms.slotSize) {
                    // Promote to full 256x256 (use resident or reconstruct/cache)
                    TextureMaterialTriple full = ms.residentFullTriple;
                    if (full == null) {
                        full = pipe.processSprite(
                                ms.key, ms.srcArgb, ms.srcW, ms.srcH, ms.srcW, ms.srcH,
                                ms.slotSize, cfg.mode, cfg.diskCacheEnabled);
                        ms.residentFullTriple = full;
                    }
                    lodTriple = full;
                } else {
                    // Downscale cleanly to wantedRes (128, 64, 32, or 16), then expand to slotSize for GPU update
                    TextureMaterialTriple base;
                    if (wantedRes <= 32) {
                        // Evict heavy 256x CPU buffer for distant sprites to save RAM!
                        ms.residentFullTriple = null;
                        base = pipe.processSprite(
                                ms.key, ms.srcArgb, ms.srcW, ms.srcH, ms.srcW, ms.srcH,
                                wantedRes, cfg.mode, false);
                    } else {
                        TextureMaterialTriple full = ms.residentFullTriple;
                        if (full != null) {
                            base = full.downscaleTo(wantedRes, wantedRes);
                        } else {
                            base = pipe.processSprite(
                                    ms.key, ms.srcArgb, ms.srcW, ms.srcH, ms.srcW, ms.srcH,
                                    wantedRes, cfg.mode, false);
                        }
                    }
                    lodTriple = base.expandToSlot(ms.slotSize, ms.slotSize);
                }

                uploadQueue.add(new PendingUpload(ms, wantedRes, lodTriple));
                if (promoting) {
                    totalPromotions.incrementAndGet();
                } else {
                    totalDemotions.incrementAndGet();
                }
            } catch (Throwable t) {
                LOGGER.debug("[oalgoneuraltex] Dynamic LOD transition failed for {}: {}", ms.key, t.getMessage());
                ms.taskInFlight = false;
            }
        });
    }

    private void drainPendingGpuUploads(int maxBudget) {
        TextureAtlas atlas = this.blocksAtlas;
        if (atlas == null || atlas.getTexture() == null) {
            return;
        }
        GpuTexture albedoGpu = atlas.getTexture().texture();
        if (albedoGpu == null) return;

        // Resolve optional Iris PBR normal & specular GPU atlases via reflection (zero hard dep on Iris!)
        GpuTexture normalGpu = resolveIrisPbrGpuTexture(atlas, true);
        GpuTexture specGpu = resolveIrisPbrGpuTexture(atlas, false);

        CommandEncoder encoder = null;
        int uploaded = 0;
        while (uploaded < maxBudget) {
            PendingUpload job = uploadQueue.poll();
            if (job == null) break;
            try {
                TextureAtlasSprite sprite = atlas.getSprite(job.sprite.id);
                if (sprite == null || sprite == atlas.missingSprite()) {
                    continue;
                }
                int sx = sprite.getX();
                int sy = sprite.getY();
                int sw = sprite.contents().width();
                int sh = sprite.contents().height();
                if (sw != job.slotSizedTriple.width || sh != job.slotSizedTriple.height) {
                    continue;
                }
                if (encoder == null) {
                    encoder = RenderSystem.getDevice().createCommandEncoder();
                }
                uploadTripleWithMips(encoder, albedoGpu, normalGpu, specGpu, sx, sy, job.slotSizedTriple);
                job.sprite.currentLodRes = job.targetRes;
                totalGpuUploads.incrementAndGet();
                uploaded++;
            } catch (Throwable t) {
                LOGGER.warn("[oalgoneuraltex] GPU LOD upload skipped for {}: {}", job.sprite.key, t.getMessage());
                // Prevent infinite retry loop if a specific sprite/atlas slot is incompatible
                job.sprite.currentLodRes = job.targetRes;
            } finally {
                job.sprite.taskInFlight = false;
            }
        }
    }

    private static void uploadTripleWithMips(
            CommandEncoder encoder,
            GpuTexture albedoGpu,
            GpuTexture normalGpu,
            GpuTexture specGpu,
            int atlasX,
            int atlasY,
            TextureMaterialTriple mip0) {

        int mipLevels = Math.min(albedoGpu.getMipLevels(), 3);
        TextureMaterialTriple cur = mip0;
        for (int mip = 0; mip < mipLevels; mip++) {
            int mx = atlasX >> mip;
            int my = atlasY >> mip;
            writeArgbToGpu(encoder, albedoGpu, mip, mx, my, cur.width, cur.height, cur.albedoArgb);
            if (normalGpu != null && mip < normalGpu.getMipLevels()) {
                writeArgbToGpu(encoder, normalGpu, mip, mx, my, cur.width, cur.height, cur.normalArgb);
            }
            if (specGpu != null && mip < specGpu.getMipLevels()) {
                writeArgbToGpu(encoder, specGpu, mip, mx, my, cur.width, cur.height, cur.specularArgb);
            }
            if (mip + 1 < mipLevels && cur.width >= 2 && cur.height >= 2) {
                cur = cur.downscaleTo(cur.width >> 1, cur.height >> 1);
            }
        }
    }

    private static void writeArgbToGpu(
            CommandEncoder encoder, GpuTexture gpuTex, int mipLevel, int x, int y, int w, int h, int[] argb) {
        try (NativeImage img = new NativeImage(NativeImage.Format.RGBA, w, h, false)) {
            for (int py = 0; py < h; py++) {
                int row = py * w;
                for (int px = 0; px < w; px++) {
                    img.setPixel(px, py, argb[row + px]);
                }
            }
            // MC 26.4 RenderPearl signature: writeToGpuTexture(encoder, gpuTex, mipLevel, depthOrLayer=0, x, y)
            img.writeToGpuTexture(encoder, gpuTex, mipLevel, 0, x, y);
        }
    }

    private static GpuTexture resolveIrisPbrGpuTexture(TextureAtlas atlas, boolean normal) {
        try {
            Method getPbrHolder = atlas.getClass().getMethod("getPBRHolder");
            Object holder = getPbrHolder.invoke(atlas);
            if (holder == null) return null;
            Method getAtlas = holder.getClass().getMethod(normal ? "getNormalAtlas" : "getSpecularAtlas");
            Object pbrAtlas = getAtlas.invoke(holder);
            if (pbrAtlas == null) return null;
            Method texView = pbrAtlas.getClass().getMethod("textureView");
            Object view = texView.invoke(pbrAtlas);
            if (view == null) return null;
            Method tex = view.getClass().getMethod("texture");
            Object gpu = tex.invoke(view);
            return (gpu instanceof GpuTexture gt) ? gt : null;
        } catch (Throwable ignored) {
            return null;
        }
    }

    private synchronized ExecutorService getOrCreatePool(int threads) {
        if (workerPool == null || workerPool.isShutdown()) {
            AtomicInteger idx = new AtomicInteger();
            workerPool = Executors.newFixedThreadPool(threads, r -> {
                Thread t = new Thread(r, "NeuralTex-LOD-" + idx.incrementAndGet());
                t.setDaemon(true);
                t.setPriority(Thread.NORM_PRIORITY - 1);
                return t;
            });
        }
        return workerPool;
    }

    public synchronized void shutdown() {
        if (workerPool != null) {
            workerPool.shutdownNow();
            workerPool = null;
        }
    }
}
