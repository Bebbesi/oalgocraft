package com.oalgocraft.core.safety;

import net.minecraft.world.Difficulty;
import net.minecraft.world.DifficultyInstance;

/**
 * Pure policy helpers for {@link com.oalgocraft.core.mixin.ServerLevelDifficultyDeadlockMixin}.
 *
 * <p>Calling {@code ServerLevel.getCurrentDifficultyAt(BlockPos)} from an off-thread worker
 * (such as {@code Worker-Main-*} during worldgen or a Distant Horizons worldgen thread) invokes
 * {@code ServerLevel.getChunk(cx, cz, ChunkStatus.FULL, false)}, which marshals onto the Server
 * thread via {@code CompletableFuture.supplyAsync(..., mainThreadProcessor).join()}. If the Server
 * thread is concurrently waiting on chunk/worldgen work, this causes a permanent deadlock and
 * {@code ServerWatchdog} crash.
 */
public final class ServerLevelDifficultyGuard {
    private ServerLevelDifficultyGuard() {}

    @FunctionalInterface
    public interface FloatSupplier {
        float getAsFloat();
    }

    /**
     * Returns {@code true} when the caller is NOT running on the Server thread and must bypass
     * {@code ServerLevel.getChunk(cx, cz, ChunkStatus.FULL, false)}.
     */
    public static boolean shouldGuardOffThread(Thread currentThread, Thread serverThread) {
        return serverThread == null || currentThread != serverThread;
    }

    /**
     * Builds a {@link DifficultyInstance} without blocking on chunk loading.
     *
     * <p>Matches vanilla {@code ServerLevel.getCurrentDifficultyAt(BlockPos)} semantics: when a
     * {@code ChunkStatus.FULL} chunk is already present, both its inhabited time and moon
     * brightness are used; when unavailable, both default to {@code 0L} and {@code 0.0F} and
     * {@code moonBrightnessSupplier} is not invoked.
     */
    public static DifficultyInstance resolveOffThreadDifficulty(
            Difficulty difficulty,
            long overworldClockTime,
            boolean fullChunkPresent,
            long inhabitedTime,
            FloatSupplier moonBrightnessSupplier
    ) {
        float moonBrightness = 0.0F;
        if (fullChunkPresent && moonBrightnessSupplier != null) {
            try {
                moonBrightness = moonBrightnessSupplier.getAsFloat();
            } catch (NullPointerException ignored) {
                // ValueSampler.getDimensionValue reads non-volatile cachedTickValue twice while
                // the Server thread calls invalidateTickCache().
                moonBrightness = 0.0F;
            }
        }
        return resolveOffThreadDifficulty(difficulty, overworldClockTime, fullChunkPresent, inhabitedTime, moonBrightness);
    }

    /**
     * Zero-allocation overload for {@link com.oalgocraft.core.mixin.ServerLevelDifficultyDeadlockMixin}
     * (avoids synthetic lambda generation inside the {@code @Mixin} class).
     */
    public static DifficultyInstance resolveOffThreadDifficulty(
            Difficulty difficulty,
            long overworldClockTime,
            boolean fullChunkPresent,
            long inhabitedTime,
            float moonBrightness
    ) {
        return new DifficultyInstance(
                difficulty,
                overworldClockTime,
                fullChunkPresent ? inhabitedTime : 0L,
                fullChunkPresent ? moonBrightness : 0.0F
        );
    }
}
