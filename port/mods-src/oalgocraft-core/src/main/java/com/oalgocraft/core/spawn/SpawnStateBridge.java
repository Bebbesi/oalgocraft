package com.oalgocraft.core.spawn;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.reflect.Method;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.random.WeightedList;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.NaturalSpawner;
import net.minecraft.world.level.StructureManager;
import net.minecraft.world.level.biome.MobSpawnSettings;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.ChunkGenerator;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Cached {@link MethodHandle} bridge to vanilla {@link NaturalSpawner} and
 * {@link NaturalSpawner.SpawnState} private helper methods used strictly on the Server thread
 * during the Commit phase.
 *
 * <p>If any handle fails to bind (for example under a future Minecraft version rename),
 * {@link #isAvailable()} returns {@code false} and {@link ParallelSpawnCoordinator} cleanly falls
 * back to vanilla {@link NaturalSpawner#spawnForChunk}.
 */
final class SpawnStateBridge {
    private static final Logger LOGGER = LoggerFactory.getLogger(SpawnStateBridge.class);

    private static final MethodHandle CAN_SPAWN_FOR_CATEGORY_LOCAL;
    private static final MethodHandle CAN_SPAWN;
    private static final MethodHandle AFTER_SPAWN;
    private static final MethodHandle MOBS_AT;
    private static final MethodHandle IS_RIGHT_DISTANCE;
    private static final MethodHandle IS_VALID_SPAWN_POSITION_FOR_TYPE;
    private static final MethodHandle GET_MOB_FOR_SPAWN;
    private static final MethodHandle IS_VALID_POSITION_FOR_MOB;
    private static final boolean AVAILABLE;

    static {
        MethodHandle canSpawnLocal = null;
        MethodHandle canSpawn = null;
        MethodHandle afterSpawn = null;
        MethodHandle mobsAt = null;
        MethodHandle isRightDist = null;
        MethodHandle isValidSpawnPos = null;
        MethodHandle getMobForSpawn = null;
        MethodHandle isValidPosForMob = null;
        boolean ok = false;

        try {
            MethodHandles.Lookup lookup = MethodHandles.lookup();
            canSpawnLocal = unreflect(
                    lookup,
                    NaturalSpawner.SpawnState.class,
                    "canSpawnForCategoryLocal",
                    MobCategory.class,
                    ChunkPos.class);
            canSpawn = unreflect(
                    lookup,
                    NaturalSpawner.SpawnState.class,
                    "canSpawn",
                    EntityType.class,
                    Level.class,
                    BlockPos.class,
                    ChunkAccess.class);
            afterSpawn = unreflect(
                    lookup,
                    NaturalSpawner.SpawnState.class,
                    "afterSpawn",
                    Mob.class,
                    ChunkAccess.class);
            mobsAt = unreflect(
                    lookup,
                    NaturalSpawner.class,
                    "mobsAt",
                    ServerLevel.class,
                    StructureManager.class,
                    ChunkGenerator.class,
                    MobCategory.class,
                    BlockPos.class);
            isRightDist = unreflect(
                    lookup,
                    NaturalSpawner.class,
                    "isRightDistanceToPlayerAndSpawnPoint",
                    ServerLevel.class,
                    ChunkAccess.class,
                    BlockPos.MutableBlockPos.class,
                    double.class);
            isValidSpawnPos = unreflect(
                    lookup,
                    NaturalSpawner.class,
                    "isValidSpawnPostitionForType",
                    ServerLevel.class,
                    MobCategory.class,
                    StructureManager.class,
                    ChunkGenerator.class,
                    MobSpawnSettings.SpawnerData.class,
                    BlockPos.MutableBlockPos.class,
                    double.class);
            getMobForSpawn = unreflect(
                    lookup,
                    NaturalSpawner.class,
                    "getMobForSpawn",
                    ServerLevel.class,
                    EntityType.class);
            isValidPosForMob = unreflect(
                    lookup,
                    NaturalSpawner.class,
                    "isValidPositionForMob",
                    ServerLevel.class,
                    Mob.class,
                    double.class);
            ok = true;
        } catch (Throwable t) {
            LOGGER.warn(
                    "[ParallelSpawn] Failed to bind NaturalSpawner handles; falling back to vanilla serial spawning.",
                    t);
        }

        CAN_SPAWN_FOR_CATEGORY_LOCAL = canSpawnLocal;
        CAN_SPAWN = canSpawn;
        AFTER_SPAWN = afterSpawn;
        MOBS_AT = mobsAt;
        IS_RIGHT_DISTANCE = isRightDist;
        IS_VALID_SPAWN_POSITION_FOR_TYPE = isValidSpawnPos;
        GET_MOB_FOR_SPAWN = getMobForSpawn;
        IS_VALID_POSITION_FOR_MOB = isValidPosForMob;
        AVAILABLE = ok;
    }

    private SpawnStateBridge() {}

    private static MethodHandle unreflect(
            MethodHandles.Lookup lookup, Class<?> owner, String name, Class<?>... params)
            throws NoSuchMethodException, IllegalAccessException {
        Method m = owner.getDeclaredMethod(name, params);
        m.setAccessible(true);
        return lookup.unreflect(m);
    }

    static boolean isAvailable() {
        return AVAILABLE;
    }

    static boolean canSpawnForCategoryLocal(
            NaturalSpawner.SpawnState state, MobCategory category, ChunkPos pos) throws Throwable {
        return (boolean) CAN_SPAWN_FOR_CATEGORY_LOCAL.invokeExact(state, category, pos);
    }

    static boolean canSpawn(
            NaturalSpawner.SpawnState state,
            EntityType<?> type,
            Level level,
            BlockPos pos,
            ChunkAccess chunk)
            throws Throwable {
        return (boolean) CAN_SPAWN.invokeExact(state, type, level, pos, chunk);
    }

    static void afterSpawn(NaturalSpawner.SpawnState state, Mob mob, ChunkAccess chunk)
            throws Throwable {
        AFTER_SPAWN.invokeExact(state, mob, chunk);
    }

    @SuppressWarnings("unchecked")
    static WeightedList<MobSpawnSettings.SpawnerData> mobsAt(
            ServerLevel level,
            StructureManager structureManager,
            ChunkGenerator generator,
            MobCategory category,
            BlockPos pos)
            throws Throwable {
        return (WeightedList<MobSpawnSettings.SpawnerData>)
                MOBS_AT.invokeExact(level, structureManager, generator, category, pos);
    }

    static boolean isRightDistanceToPlayerAndSpawnPoint(
            ServerLevel level,
            ChunkAccess chunk,
            BlockPos.MutableBlockPos pos,
            double nearestPlayerDistSqr)
            throws Throwable {
        return (boolean) IS_RIGHT_DISTANCE.invokeExact(level, chunk, pos, nearestPlayerDistSqr);
    }

    static boolean isValidSpawnPositionForType(
            ServerLevel level,
            MobCategory category,
            StructureManager structureManager,
            ChunkGenerator generator,
            MobSpawnSettings.SpawnerData spawnerData,
            BlockPos.MutableBlockPos pos,
            double nearestPlayerDistSqr)
            throws Throwable {
        return (boolean) IS_VALID_SPAWN_POSITION_FOR_TYPE.invokeExact(
                level, category, structureManager, generator, spawnerData, pos, nearestPlayerDistSqr);
    }

    static Mob getMobForSpawn(ServerLevel level, EntityType<?> type) throws Throwable {
        return (Mob) GET_MOB_FOR_SPAWN.invokeExact(level, type);
    }

    static boolean isValidPositionForMob(
            ServerLevel level, Mob mob, double nearestPlayerDistSqr) throws Throwable {
        return (boolean) IS_VALID_POSITION_FOR_MOB.invokeExact(level, mob, nearestPlayerDistSqr);
    }
}
