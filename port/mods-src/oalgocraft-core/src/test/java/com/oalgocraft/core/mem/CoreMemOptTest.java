package com.oalgocraft.core.mem;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.concurrent.atomic.AtomicReferenceArray;
import java.util.function.Function;
import java.util.stream.Stream;
import net.minecraft.core.Direction;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.Registry;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ChunkLevel;
import net.minecraft.server.level.ChunkResult;
import net.minecraft.util.EncoderCache;
import net.minecraft.world.flag.FeatureFlagSet;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.WallSide;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.phys.shapes.BooleanOp;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.junit.jupiter.api.Test;

class CoreMemOptTest {

    @Test
    void wallShapeTableMatchesVanillaForAll162StatesAndDeduplicatesFunctions() {
        WallShapeTable.clearForTest();
        for (float[] pair : new float[][] {{16.0F, 14.0F}, {24.0F, 24.0F}}) {
            float postHeight = pair[0];
            float wallTop = pair[1];
            VoxelShape[] table = WallShapeTable.buildTable(postHeight, wallTop);
            assertEquals(WallShapeTable.TABLE_SIZE, table.length);

            VoxelShape post = Block.column(8.0, 0.0, postHeight);
            Map<Direction, VoxelShape> low =
                    Shapes.rotateHorizontal(Block.boxZ(6.0, 0.0, wallTop, 0.0, 11.0));
            Map<Direction, VoxelShape> tall =
                    Shapes.rotateHorizontal(Block.boxZ(6.0, 0.0, postHeight, 0.0, 11.0));

            WallSide[] sides = WallSide.values();
            for (int upInt = 0; upInt < 2; upInt++) {
                boolean up = upInt == 1;
                for (WallSide n : sides) {
                    for (WallSide e : sides) {
                        for (WallSide s : sides) {
                            for (WallSide w : sides) {
                                VoxelShape expected = up ? post : Shapes.empty();
                                expected = Shapes.or(expected, sideShape(n, low.get(Direction.NORTH), tall.get(Direction.NORTH)));
                                expected = Shapes.or(expected, sideShape(e, low.get(Direction.EAST), tall.get(Direction.EAST)));
                                expected = Shapes.or(expected, sideShape(s, low.get(Direction.SOUTH), tall.get(Direction.SOUTH)));
                                expected = Shapes.or(expected, sideShape(w, low.get(Direction.WEST), tall.get(Direction.WEST)));

                                VoxelShape actual = table[WallShapeTable.indexOf(up, n, e, s, w)];
                                assertFalse(
                                        Shapes.joinIsNotEmpty(expected, actual, BooleanOp.NOT_SAME),
                                        () -> "Shape mismatch for (" + postHeight + "," + wallTop
                                                + ") up=" + up + " N=" + n + " E=" + e + " S=" + s + " W=" + w);
                            }
                        }
                    }
                }
            }
        }

        Function<BlockState, VoxelShape> first = WallShapeTable.getOrBuild(16.0F, 14.0F);
        Function<BlockState, VoxelShape> second = WallShapeTable.getOrBuild(16.0F, 14.0F);
        Function<BlockState, VoxelShape> collision = WallShapeTable.getOrBuild(24.0F, 24.0F);
        assertSame(first, second);
        assertEquals(2, WallShapeTable.cachedTableCount());
        assertSame(collision, WallShapeTable.getOrBuild(24.0F, 24.0F));
    }

    @Test
    void creativeTabMemoCacheMatchesIdentityAndInvalidatesOnEpochBump() {
        HolderLookup.Provider providerA = emptyProvider();
        HolderLookup.Provider providerB = emptyProvider();
        FeatureFlagSet features = FeatureFlagSet.of();

        CreativeTabMemoCache.TabMemoState state =
                CreativeTabMemoCache.capture(features, false, providerA);
        int epoch = CreativeTabMemoCache.currentEpoch();

        assertTrue(state.matches(epoch, features, false, providerA));
        assertFalse(state.matches(epoch, features, true, providerA));
        assertFalse(state.matches(epoch, features, false, providerB));
        assertFalse(state.matches(epoch, features, false, null));

        CreativeTabMemoCache.invalidateAll();
        assertFalse(state.matches(CreativeTabMemoCache.currentEpoch(), features, false, providerA));
    }

    @Test
    void encoderCacheRegistryTracksAndClearsEpoch() {
        EncoderCacheRegistry.resetForTest();
        EncoderCache cache = new EncoderCache(16);
        EncoderCacheRegistry.register(cache);
        assertEquals(1, EncoderCacheRegistry.trackedCount());

        int epochBefore = CreativeTabMemoCache.currentEpoch();
        EncoderCacheRegistry.clearAll("unit-test");
        assertTrue(CreativeTabMemoCache.currentEpoch() > epochBefore);

        // attachClearOnCompletion must fire only once the async resource load finishes (normal or exceptional).
        assertNull(EncoderCacheRegistry.attachClearOnCompletion(null, "null-future"));

        CompletableFuture<String> pendingOk = new CompletableFuture<>();
        CompletableFuture<String> hookedOk =
                EncoderCacheRegistry.attachClearOnCompletion(pendingOk, "server-resources-loaded");
        int epochBeforeComplete = CreativeTabMemoCache.currentEpoch();
        assertEquals(epochBeforeComplete, CreativeTabMemoCache.currentEpoch());
        pendingOk.complete("loaded");
        assertEquals("loaded", hookedOk.join());
        assertTrue(CreativeTabMemoCache.currentEpoch() > epochBeforeComplete);

        CompletableFuture<String> pendingFail = new CompletableFuture<>();
        CompletableFuture<String> hookedFail =
                EncoderCacheRegistry.attachClearOnCompletion(pendingFail, "server-resources-failed");
        int epochBeforeFail = CreativeTabMemoCache.currentEpoch();
        pendingFail.completeExceptionally(new IllegalStateException("boom"));
        assertTrue(hookedFail.isCompletedExceptionally());
        assertTrue(CreativeTabMemoCache.currentEpoch() > epochBeforeFail);

        EncoderCacheRegistry.resetForTest();
    }

    @Test
    void protoChunkReleaseHelperGuardsAndClearsAtomicState() {
        assertFalse(ProtoChunkReleaseHelper.isProtoOnlyTicketLevel(31));
        assertFalse(ProtoChunkReleaseHelper.isProtoOnlyTicketLevel(32));
        assertFalse(ProtoChunkReleaseHelper.isProtoOnlyTicketLevel(33));
        assertTrue(ProtoChunkReleaseHelper.isProtoOnlyTicketLevel(34));
        assertTrue(ProtoChunkReleaseHelper.isProtoOnlyTicketLevel(ChunkLevel.MAX_LEVEL));
        assertFalse(ProtoChunkReleaseHelper.isProtoOnlyTicketLevel(ChunkLevel.MAX_LEVEL + 1));

        assertEquals(8, ProtoChunkReleaseHelper.NEIGHBOR_GUARD_RADIUS);
        assertEquals(200, ProtoChunkReleaseHelper.IDLE_TICKS_BEFORE_RELEASE);
        assertFalse(ProtoChunkReleaseHelper.isIdleLongEnough(199));
        assertTrue(ProtoChunkReleaseHelper.isIdleLongEnough(200));

        // Neighbor blocking predicate: ticketLevel <= 33 OR task != null OR generationRefCount > 0.
        assertTrue(ProtoChunkReleaseHelper.isNeighborBlocking(33, null, 0));
        assertTrue(ProtoChunkReleaseHelper.isNeighborBlocking(31, null, 0));
        assertTrue(ProtoChunkReleaseHelper.isNeighborBlocking(34, new Object(), 0));
        assertTrue(ProtoChunkReleaseHelper.isNeighborBlocking(34, null, 1));
        assertFalse(ProtoChunkReleaseHelper.isNeighborBlocking(34, null, 0));
        assertFalse(ProtoChunkReleaseHelper.isNeighborBlocking(44, null, 0));

        assertTrue(ProtoChunkReleaseHelper.canReleaseState(34, true, null, new AtomicInteger(0), true, 200, false));
        assertFalse(ProtoChunkReleaseHelper.canReleaseState(34, true, null, new AtomicInteger(0), true, 199, false));
        assertFalse(ProtoChunkReleaseHelper.canReleaseState(34, true, null, new AtomicInteger(0), true, 200, true));
        assertFalse(ProtoChunkReleaseHelper.canReleaseState(33, true, null, new AtomicInteger(0), true, 200, false));
        assertFalse(ProtoChunkReleaseHelper.canReleaseState(34, false, null, new AtomicInteger(0), true, 200, false));
        assertFalse(ProtoChunkReleaseHelper.canReleaseState(
                34, true, new Object(), new AtomicInteger(0), true, 200, false));
        assertFalse(ProtoChunkReleaseHelper.canReleaseState(34, true, null, new AtomicInteger(1), true, 200, false));
        assertFalse(ProtoChunkReleaseHelper.canReleaseState(34, true, null, new AtomicInteger(0), false, 200, false));

        // Concentric ring scan must visit every unique coordinate in [-8..8]^2 \ {(0,0)} exactly once (288 cells).
        Set<Long> visited = new HashSet<>();
        int centerX = 10;
        int centerZ = -5;
        assertFalse(ProtoChunkReleaseHelper.hasBlockingNeighbor(
                centerX, centerZ, ProtoChunkReleaseHelper.NEIGHBOR_GUARD_RADIUS,
                packed -> {
                    assertTrue(visited.add(packed), "Duplicate neighbor coordinate visited");
                    int dx = Math.abs(ChunkPos.getX(packed) - centerX);
                    int dz = Math.abs(ChunkPos.getZ(packed) - centerZ);
                    int dist = Math.max(dx, dz);
                    assertTrue(dist >= 1 && dist <= 8, "Out-of-radius neighbor scanned: " + dist);
                    return false;
                }));
        assertEquals(17 * 17 - 1, visited.size());
        assertFalse(visited.contains(ChunkPos.pack(centerX, centerZ)));

        // Blocking neighbor at radius 8 corner/edge blocks; blocking neighbor at radius 9 does not block.
        long cornerAtRadius8 = ChunkPos.pack(centerX + 8, centerZ - 8);
        assertTrue(ProtoChunkReleaseHelper.hasBlockingNeighbor(
                centerX, centerZ, ProtoChunkReleaseHelper.NEIGHBOR_GUARD_RADIUS,
                packed -> packed == cornerAtRadius8));

        long outsideRadius9 = ChunkPos.pack(centerX + 9, centerZ);
        assertFalse(ProtoChunkReleaseHelper.hasBlockingNeighbor(
                centerX, centerZ, ProtoChunkReleaseHelper.NEIGHBOR_GUARD_RADIUS,
                packed -> packed == outsideRadius9));

        // Adjacent blocking neighbor at radius 1 short-circuits immediately instead of scanning all 288 cells.
        AtomicInteger probes = new AtomicInteger();
        long adjacent = ChunkPos.pack(centerX, centerZ - 1);
        assertTrue(ProtoChunkReleaseHelper.hasBlockingNeighbor(
                centerX, centerZ, ProtoChunkReleaseHelper.NEIGHBOR_GUARD_RADIUS,
                packed -> {
                    probes.incrementAndGet();
                    return packed == adjacent;
                }));
        assertTrue(probes.get() <= 8, "Expected ring-1 short-circuit, probes=" + probes.get());

        AtomicReference<ChunkStatus> startedWork = new AtomicReference<>(ChunkStatus.EMPTY);
        AtomicReferenceArray<CompletableFuture<ChunkResult<ChunkAccess>>> futures =
                new AtomicReferenceArray<>(4);
        for (int i = 0; i < futures.length(); i++) {
            futures.set(i, new CompletableFuture<>());
        }
        ProtoChunkReleaseHelper.clearHolderState(startedWork, futures);
        assertNull(startedWork.get());
        for (int i = 0; i < futures.length(); i++) {
            assertNull(futures.get(i));
        }
    }

    @Test
    void memOptConfigKillSwitchesAndRecipeBookPolicy() {
        assertTrue(MemOptConfig.parseBoolean(null, true));
        assertFalse(MemOptConfig.parseBoolean("false", true));
        assertFalse(MemOptConfig.parseBoolean("0", true));
        assertFalse(MemOptConfig.parseBoolean("off", true));
        assertTrue(MemOptConfig.parseBoolean("true", false));
        assertTrue(MemOptConfig.parseBoolean("1", false));

        // ClientRecipeBook skip requires BOTH disableRecipeBook=true AND JEI loaded.
        assertTrue(MemOptConfig.shouldSkipClientRecipeBook(true, true));
        assertFalse(MemOptConfig.shouldSkipClientRecipeBook(false, true));
        assertFalse(MemOptConfig.shouldSkipClientRecipeBook(true, false));
        assertFalse(MemOptConfig.shouldSkipClientRecipeBook(false, false));
    }

    private static VoxelShape sideShape(WallSide side, VoxelShape low, VoxelShape tall) {
        return switch (side) {
            case NONE -> Shapes.empty();
            case LOW -> low;
            case TALL -> tall;
        };
    }

    private static HolderLookup.Provider emptyProvider() {
        return new HolderLookup.Provider() {
            @Override
            public Stream<ResourceKey<? extends Registry<?>>> listRegistryKeys() {
                return Stream.empty();
            }

            @Override
            public <T> java.util.Optional<HolderLookup.RegistryLookup<T>> lookup(
                    ResourceKey<? extends Registry<? extends T>> registryKey) {
                return java.util.Optional.empty();
            }
        };
    }
}
