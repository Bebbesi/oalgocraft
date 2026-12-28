package com.oalgocraft.core.mixin;

import com.oalgocraft.core.perf.EmptyDimensionTickGuard;
import com.oalgocraft.core.spawn.ParallelSpawnConfig;
import com.oalgocraft.core.spawn.ParallelSpawnCoordinator;
import com.oalgocraft.core.spawn.ParallelSpawnMetrics;
import java.util.List;
import net.minecraft.server.level.DistanceManager;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.profiling.ProfilerFiller;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.level.NaturalSpawner;
import net.minecraft.world.level.chunk.LevelChunk;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Intercepts {@link ServerChunkCache#tickChunks(ProfilerFiller)} to:
 * <ol>
 *   <li>Skip redundant empty-dimension spawn/custom-spawner work when a dimension has zero players
 *       and zero chunk tickets (preserving chunkloaded farms and dimension state).</li>
 *   <li>Dispatch natural spawning through {@link ParallelSpawnCoordinator} ("Propose in parallel ->
 *       Commit serially") whenever enabled ({@code -Doalgocraft.parallel_spawn=true}) and candidate
 *       chunks meet the configured threshold.</li>
 * </ol>
 */
@Mixin(ServerChunkCache.class)
public abstract class ParallelNaturalSpawnerMixin {
    @Unique
    private static final int OALGOCRAFT$BATCH_IDLE = 0;

    @Unique
    private static final int OALGOCRAFT$BATCH_HANDLED_PARALLEL = 1;

    @Unique
    private static final int OALGOCRAFT$BATCH_PASSTHROUGH_VANILLA = 2;

    @Shadow
    @Final
    private ServerLevel level;

    @Shadow
    @Final
    private DistanceManager distanceManager;

    @Shadow
    @Final
    private List<LevelChunk> spawningChunks;

    @Shadow
    private NaturalSpawner.SpawnState lastSpawnState;

    @Shadow
    public abstract boolean hasActiveTickets();

    @Shadow
    private void tickSpawningChunk(
            LevelChunk chunk,
            List<MobCategory> categories,
            NaturalSpawner.SpawnState spawnState) {}

    @Unique
    private int oalgocraft$parallelSpawnState;

    @Inject(
            method = "tickChunks(Lnet/minecraft/util/profiling/ProfilerFiller;)V",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$resetParallelSpawnBatchHead(ProfilerFiller profiler, CallbackInfo ci) {
        this.oalgocraft$parallelSpawnState = OALGOCRAFT$BATCH_IDLE;
        if (EmptyDimensionTickGuard.shouldSkipEmptyDimensionTickChunks(
                this.level.players().isEmpty(),
                this.hasActiveTickets(),
                this.distanceManager.hasTickets(),
                this.lastSpawnState != null)) {
            ci.cancel();
        }
    }

    @Inject(
            method = "tickChunks(Lnet/minecraft/util/profiling/ProfilerFiller;)V",
            at = @At("RETURN"))
    private void oalgocraft$resetParallelSpawnBatchReturn(
            ProfilerFiller profiler, CallbackInfo ci) {
        this.oalgocraft$parallelSpawnState = OALGOCRAFT$BATCH_IDLE;
    }

    @Redirect(
            method = "tickChunks(Lnet/minecraft/util/profiling/ProfilerFiller;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/server/level/ServerChunkCache;tickSpawningChunk(Lnet/minecraft/world/level/chunk/LevelChunk;Ljava/util/List;Lnet/minecraft/world/level/NaturalSpawner$SpawnState;)V"))
    private void oalgocraft$redirectTickSpawningChunk(
            ServerChunkCache self,
            LevelChunk chunk,
            List<MobCategory> categories,
            NaturalSpawner.SpawnState spawnState) {
        if (!ParallelSpawnConfig.ENABLED) {
            this.tickSpawningChunk(chunk, categories, spawnState);
            return;
        }
        int state = this.oalgocraft$parallelSpawnState;
        if (state == OALGOCRAFT$BATCH_HANDLED_PARALLEL) {
            return;
        }
        if (state == OALGOCRAFT$BATCH_IDLE) {
            if (ParallelSpawnCoordinator.shouldRunParallel(this.level, this.spawningChunks.size(), categories)) {
                this.oalgocraft$parallelSpawnState = OALGOCRAFT$BATCH_HANDLED_PARALLEL;
                ParallelSpawnCoordinator.runBatch(
                        this.level,
                        this.distanceManager,
                        this.spawningChunks,
                        categories,
                        spawnState);
                return;
            }
            this.oalgocraft$parallelSpawnState = OALGOCRAFT$BATCH_PASSTHROUGH_VANILLA;
            ParallelSpawnMetrics.global().recordBatchBypassed();
        }
        this.tickSpawningChunk(chunk, categories, spawnState);
    }
}
