package com.oalgocraft.core.spawn;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.world.entity.MobCategory;
import org.junit.jupiter.api.Test;

class SpawnStateBridgeTest {

    @Test
    void allNaturalSpawnerHandlesBindOnMc264() {
        assertTrue(
                SpawnStateBridge.isAvailable(),
                "SpawnStateBridge must bind all NaturalSpawner / SpawnState MethodHandles on MC 26.4");
    }

    @Test
    void serverChunkCacheLoadsWithBothMixinsApplied() {
        assertNotNull(ServerChunkCache.class.getDeclaredMethods());
        assertTrue(ParallelSpawnCoordinator.shouldRunParallel(
                ParallelSpawnConfig.THRESHOLD, List.of(MobCategory.MONSTER)));
        assertFalse(ParallelSpawnCoordinator.shouldRunParallel(
                ParallelSpawnConfig.THRESHOLD - 1, List.of(MobCategory.MONSTER)));
        assertFalse(ParallelSpawnCoordinator.shouldRunParallel(
                ParallelSpawnConfig.THRESHOLD, List.of()));
        assertFalse(ParallelSpawnCoordinator.hasEligiblePlayers(null));
        assertFalse(ParallelSpawnCoordinator.shouldRunParallel(
                null, ParallelSpawnConfig.THRESHOLD, List.of(MobCategory.MONSTER)));
    }
}
