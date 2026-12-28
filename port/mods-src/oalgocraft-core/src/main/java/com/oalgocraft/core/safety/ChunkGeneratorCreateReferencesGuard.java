package com.oalgocraft.core.safety;

import com.oalgocraft.core.OalgoCraft;
import java.util.Collections;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.BiConsumer;
import java.util.function.Supplier;
import net.minecraft.ReportedException;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.levelgen.structure.StructureStart;

/**
 * Guards {@link net.minecraft.world.level.chunk.ChunkGenerator#createReferences} against missing
 * outer neighbor chunks in {@code [-8..+8]} during world generation (e.g. Nether {@code /forceload}).
 *
 * <p>When {@code WorldGenRegion.getChunk(cx, cz)} throws {@link ReportedException} or
 * {@link IllegalStateException} on a {@code Worker-Main} thread, the chunk generation future is
 * left incomplete and permanently deadlocks {@code Server thread} inside
 * {@code ForceLoadCommand -> ServerChunkCache.getChunk}. Returning {@code null} and treating it as
 * an empty start map allows reference linking to complete cleanly for all available neighbors.
 */
public final class ChunkGeneratorCreateReferencesGuard {
    static final int MAX_WARN_LOGS = 5;
    private static final AtomicInteger WARN_COUNT = new AtomicInteger();

    private ChunkGeneratorCreateReferencesGuard() {
    }

    public static ChunkAccess getChunkSafely(WorldGenLevel level, int chunkX, int chunkZ) {
        if (level == null) {
            return null;
        }
        try {
            return level.getChunk(chunkX, chunkZ);
        } catch (ReportedException | IllegalStateException e) {
            int count = WARN_COUNT.incrementAndGet();
            if (count <= MAX_WARN_LOGS) {
                OalgoCraft.LOG.warn(
                        "[oalgocraft] Skipping unavailable neighbor chunk ({}, {}) during ChunkGenerator.createReferences (occurrence {}/{}): {}",
                        chunkX,
                        chunkZ,
                        count,
                        MAX_WARN_LOGS,
                        e.getMessage()
                );
            }
            return null;
        }
    }

    public static Map<Structure, StructureStart> getAllStartsSafely(ChunkAccess chunk) {
        return chunk == null ? Collections.emptyMap() : chunk.getAllStarts();
    }

    static <T> T getChunkSafely(Supplier<T> getter, int chunkX, int chunkZ, BiConsumer<Integer, Throwable> onWarn) {
        if (getter == null) {
            return null;
        }
        try {
            return getter.get();
        } catch (ReportedException | IllegalStateException e) {
            int count = WARN_COUNT.incrementAndGet();
            if (count <= MAX_WARN_LOGS && onWarn != null) {
                onWarn.accept(count, e);
            }
            return null;
        }
    }

    static void resetForTest() {
        WARN_COUNT.set(0);
    }
}
