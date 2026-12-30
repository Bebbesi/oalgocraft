package com.oalgocraft.client.ctl;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientChunkCache;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;

import java.lang.management.BufferPoolMXBean;
import java.lang.management.GarbageCollectorMXBean;
import java.lang.management.ManagementFactory;
import java.lang.management.MemoryMXBean;
import java.lang.management.MemoryPoolMXBean;
import java.lang.management.MemoryUsage;
import java.lang.reflect.Field;
import java.util.Comparator;
import java.util.ConcurrentModificationException;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReferenceArray;

/**
 * Collects JVM, Netty/NIO buffer pool, client world, integrated server, and sound/atlas memory statistics.
 */
public final class MemoryCensus {
    private static final int TOP_LIMIT = 20;

    private MemoryCensus() {}

    /**
     * Collects pure JVM metrics (safe to call from any thread, including headless unit tests).
     */
    public static JsonObject collectJvmMetrics() {
        JsonObject root = new JsonObject();

        MemoryMXBean mem = ManagementFactory.getMemoryMXBean();
        root.add("heap", memoryUsageToJson(mem.getHeapMemoryUsage()));
        root.add("nonHeap", memoryUsageToJson(mem.getNonHeapMemoryUsage()));

        JsonArray gcs = new JsonArray();
        for (GarbageCollectorMXBean gc : ManagementFactory.getGarbageCollectorMXBeans()) {
            JsonObject g = new JsonObject();
            g.addProperty("name", gc.getName());
            g.addProperty("count", gc.getCollectionCount());
            g.addProperty("timeMs", gc.getCollectionTime());
            gcs.add(g);
        }
        root.add("gc", gcs);

        JsonArray pools = new JsonArray();
        for (BufferPoolMXBean bp : ManagementFactory.getPlatformMXBeans(BufferPoolMXBean.class)) {
            JsonObject p = new JsonObject();
            p.addProperty("name", bp.getName());
            p.addProperty("count", bp.getCount());
            p.addProperty("memoryUsedBytes", bp.getMemoryUsed());
            p.addProperty("totalCapacityBytes", bp.getTotalCapacity());
            p.addProperty("memoryUsedMiB", round2(bp.getMemoryUsed() / (1024.0 * 1024.0)));
            pools.add(p);
        }
        root.add("bufferPools", pools);

        JsonArray memoryPools = new JsonArray();
        for (MemoryPoolMXBean mp : ManagementFactory.getMemoryPoolMXBeans()) {
            MemoryUsage usage = mp.getUsage();
            if (usage == null) {
                continue;
            }
            JsonObject mpo = new JsonObject();
            mpo.addProperty("name", mp.getName());
            mpo.addProperty("type", mp.getType() != null ? mp.getType().name() : "UNKNOWN");
            mpo.addProperty("usedMiB", round2(usage.getUsed() / (1024.0 * 1024.0)));
            mpo.addProperty("committedMiB", round2(usage.getCommitted() / (1024.0 * 1024.0)));
            mpo.addProperty("maxMiB", usage.getMax() > 0 ? round2(usage.getMax() / (1024.0 * 1024.0)) : -1.0);
            memoryPools.add(mpo);
        }
        root.add("memoryPools", memoryPools);

        root.addProperty("uptimeMs", ManagementFactory.getRuntimeMXBean().getUptime());
        root.addProperty("threadCount", ManagementFactory.getThreadMXBean().getThreadCount());
        root.addProperty("availableProcessors", Runtime.getRuntime().availableProcessors());
        return root;
    }

    /**
     * Collects full client + JVM + optional integrated server census. Must be called on the Render thread.
     */
    public static JsonObject collectFullCensus(Minecraft mc) {
        JsonObject root = new JsonObject();
        root.addProperty("initialized", mc != null);
        root.add("jvm", collectJvmMetrics());

        if (mc == null) {
            return root;
        }

        // Client world census
        ClientLevel level = mc.level;
        if (level != null) {
            JsonObject clientWorld = new JsonObject();
            if (level.dimension() != null && level.dimension().identifier() != null) {
                clientWorld.addProperty("dimension", level.dimension().identifier().toString());
            }
            ClientChunkCache chunkSource = level.getChunkSource();
            clientWorld.addProperty("loadedChunks", chunkSource != null ? chunkSource.getLoadedChunksCount() : 0);
            clientWorld.addProperty("maxChunks", chunkSource != null ? chunkSource.getMaxChunksCount() : 0);

            // Entities (top 20 by type)
            Map<String, Integer> entityCounts = new HashMap<>();
            int totalEntities = 0;
            for (Entity e : level.entitiesForRendering()) {
                totalEntities++;
                var keyId = BuiltInRegistries.ENTITY_TYPE.getKey(e.getType());
                String key = keyId != null ? keyId.toString() : e.getType().toString();
                entityCounts.merge(key, 1, Integer::sum);
            }
            clientWorld.addProperty("entityCount", totalEntities);
            clientWorld.add("topEntities", topEntriesToJson(entityCounts, TOP_LIMIT));

            // Loaded chunk sections + block entities (top 20 by type)
            int totalSections = 0;
            int nonEmptySections = 0;
            int totalBlockEntities = 0;
            Map<String, Integer> beCounts = new HashMap<>();
            AtomicReferenceArray<LevelChunk> chunks = extractClientChunkArray(chunkSource);
            if (chunks != null) {
                for (int i = 0; i < chunks.length(); i++) {
                    LevelChunk chunk = chunks.get(i);
                    if (chunk == null) {
                        continue;
                    }
                    LevelChunkSection[] sections = chunk.getSections();
                    if (sections != null) {
                        totalSections += sections.length;
                        for (LevelChunkSection sec : sections) {
                            if (sec != null && !sec.hasOnlyAir()) {
                                nonEmptySections++;
                            }
                        }
                    }
                    for (BlockEntity be : chunk.getBlockEntities().values()) {
                        totalBlockEntities++;
                        var id = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(be.getType());
                        String key = id != null ? id.toString() : be.getClass().getName();
                        beCounts.merge(key, 1, Integer::sum);
                    }
                }
            }
            clientWorld.addProperty("totalSections", totalSections);
            clientWorld.addProperty("nonEmptySections", nonEmptySections);
            clientWorld.addProperty("blockEntityCount", totalBlockEntities);
            clientWorld.add("topBlockEntities", topEntriesToJson(beCounts, TOP_LIMIT));
            root.add("clientWorld", clientWorld);
        }

        // Integrated server census (SP only)
        IntegratedServer server = mc.getSingleplayerServer();
        if (server != null) {
            JsonObject sp = new JsonObject();
            double avgTickMs = server.getAverageTickTimeNanos() / 1_000_000.0;
            sp.addProperty("avgTickMs", round2(avgTickMs));
            sp.addProperty("tps", round2(avgTickMs > 0.0 ? Math.min(20.0, 1000.0 / avgTickMs) : 20.0));
            JsonArray levels = new JsonArray();
            for (ServerLevel sl : server.getAllLevels()) {
                JsonObject lo = new JsonObject();
                if (sl.dimension() != null && sl.dimension().identifier() != null) {
                    lo.addProperty("dimension", sl.dimension().identifier().toString());
                }
                lo.addProperty("loadedChunks", sl.getChunkSource() != null ? sl.getChunkSource().getLoadedChunksCount() : 0);
                int serverEntities = 0;
                try {
                    for (Entity ignored : sl.getAllEntities()) {
                        serverEntities++;
                    }
                } catch (ConcurrentModificationException ignored) {
                    serverEntities = -1;
                }
                lo.addProperty("entityCount", serverEntities);
                levels.add(lo);
            }
            sp.add("levels", levels);
            root.add("integratedServer", sp);
        }

        // Sound & atlas stats
        JsonObject resources = new JsonObject();
        try {
            Object soundMgr = mc.getSoundManager();
            if (soundMgr != null) {
                Object reg = readField(soundMgr, "registry");
                if (reg instanceof Map<?, ?> m) {
                    resources.addProperty("registeredSoundEvents", m.size());
                }
                Object engine = readField(soundMgr, "soundEngine");
                if (engine != null) {
                    Object debug = engine.getClass().getMethod("getDebugString").invoke(engine);
                    if (debug != null) {
                        resources.addProperty("soundEngineDebug", debug.toString());
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        try {
            Object texMgr = mc.getTextureManager();
            if (texMgr != null) {
                Object byPath = readField(texMgr, "byPath");
                if (byPath instanceof Map<?, ?> m) {
                    resources.addProperty("loadedTextures", m.size());
                }
            }
            Object atlasMgr = mc.getAtlasManager();
            if (atlasMgr != null) {
                Object atlases = readField(atlasMgr, "atlasByTexture");
                if (atlases == null) {
                    atlases = readField(atlasMgr, "atlasById");
                }
                if (atlases instanceof Map<?, ?> m) {
                    resources.addProperty("loadedAtlases", m.size());
                }
            }
        } catch (Throwable ignored) {
        }
        root.add("resources", resources);

        return root;
    }

    @SuppressWarnings("unchecked")
    private static AtomicReferenceArray<LevelChunk> extractClientChunkArray(ClientChunkCache chunkSource) {
        try {
            Object storage = readField(chunkSource, "storage");
            if (storage != null) {
                Object chunks = readField(storage, "chunks");
                if (chunks instanceof AtomicReferenceArray<?> arr) {
                    return (AtomicReferenceArray<LevelChunk>) arr;
                }
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    private static Object readField(Object target, String name) {
        Class<?> cls = target.getClass();
        while (cls != null) {
            try {
                Field f = cls.getDeclaredField(name);
                f.setAccessible(true);
                return f.get(target);
            } catch (NoSuchFieldException e) {
                cls = cls.getSuperclass();
            } catch (Throwable t) {
                return null;
            }
        }
        return null;
    }

    private static JsonObject memoryUsageToJson(MemoryUsage usage) {
        JsonObject o = new JsonObject();
        o.addProperty("usedBytes", usage.getUsed());
        o.addProperty("committedBytes", usage.getCommitted());
        o.addProperty("maxBytes", usage.getMax());
        o.addProperty("usedMiB", round2(usage.getUsed() / (1024.0 * 1024.0)));
        o.addProperty("committedMiB", round2(usage.getCommitted() / (1024.0 * 1024.0)));
        o.addProperty("maxMiB", usage.getMax() > 0 ? round2(usage.getMax() / (1024.0 * 1024.0)) : -1.0);
        return o;
    }

    static JsonArray topEntriesToJson(Map<String, Integer> counts, int limit) {
        List<Map.Entry<String, Integer>> sorted = counts.entrySet().stream()
                .sorted(Map.Entry.<String, Integer>comparingByValue(Comparator.reverseOrder())
                        .thenComparing(Map.Entry.comparingByKey()))
                .limit(limit)
                .toList();
        JsonArray arr = new JsonArray();
        for (Map.Entry<String, Integer> entry : sorted) {
            JsonObject item = new JsonObject();
            item.addProperty("type", entry.getKey());
            item.addProperty("count", entry.getValue());
            arr.add(item);
        }
        return arr;
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }
}
