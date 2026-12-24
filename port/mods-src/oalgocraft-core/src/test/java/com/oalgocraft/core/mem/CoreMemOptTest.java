package com.oalgocraft.core.mem;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Map;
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

        assertTrue(ProtoChunkReleaseHelper.canReleaseState(34, true, null, new AtomicInteger(0), true));
        assertFalse(ProtoChunkReleaseHelper.canReleaseState(33, true, null, new AtomicInteger(0), true));
        assertFalse(ProtoChunkReleaseHelper.canReleaseState(34, false, null, new AtomicInteger(0), true));
        assertFalse(ProtoChunkReleaseHelper.canReleaseState(34, true, new Object(), new AtomicInteger(0), true));
        assertFalse(ProtoChunkReleaseHelper.canReleaseState(34, true, null, new AtomicInteger(1), true));
        assertFalse(ProtoChunkReleaseHelper.canReleaseState(34, true, null, new AtomicInteger(0), false));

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
