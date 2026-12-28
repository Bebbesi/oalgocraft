package com.oalgocraft.core.perf;

/**
 * Pure guard for skipping idle empty-dimension work in
 * {@link net.minecraft.server.level.ServerChunkCache#tickChunks(net.minecraft.util.profiling.ProfilerFiller)}.
 *
 * <p>On heavily modded servers with 40+ dimensions, vanilla still allocates
 * {@code LocalMobCapCalculator}, {@code NaturalSpawner.SpawnState}, {@code PotentialCalculator},
 * scans entities, filters spawning categories, iterates ticking chunks, and ticks every custom
 * spawner on every empty dimension every tick.
 *
 * <p>Skipping {@code tickChunks(ProfilerFiller)} is safe ONLY when:
 * <ol>
 *   <li>there are zero players in the dimension,</li>
 *   <li>the dimension has no active keep-alive tickets ({@code hasActiveTickets() == false}),</li>
 *   <li>the {@code DistanceManager} has zero chunk tickets of any kind (guaranteeing zero
 *       entity-ticking, block-ticking, forceloaded, or chunkloaded chunks), and</li>
 *   <li>{@code lastSpawnState} has already been initialized non-null.</li>
 * </ol>
 *
 * <p>Kill-switch: {@code -Doalgocraft.empty_dim_tick_opt=false}.
 */
public final class EmptyDimensionTickGuard {
    private static volatile boolean enabled =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.empty_dim_tick_opt", "true"));

    private EmptyDimensionTickGuard() {
    }

    public static boolean isEnabled() {
        return enabled;
    }

    public static boolean shouldSkipEmptyDimensionTickChunks(
            boolean playersEmpty,
            boolean hasActiveTickets,
            boolean distanceManagerHasTickets,
            boolean hasLastSpawnState) {
        return shouldSkipEmptyDimensionTickChunks(
                enabled, playersEmpty, hasActiveTickets, distanceManagerHasTickets, hasLastSpawnState);
    }

    public static boolean shouldSkipEmptyDimensionTickChunks(
            boolean optEnabled,
            boolean playersEmpty,
            boolean hasActiveTickets,
            boolean distanceManagerHasTickets,
            boolean hasLastSpawnState) {
        return optEnabled
                && playersEmpty
                && !hasActiveTickets
                && !distanceManagerHasTickets
                && hasLastSpawnState;
    }

    static void setEnabledForTest(boolean value) {
        enabled = value;
    }
}
