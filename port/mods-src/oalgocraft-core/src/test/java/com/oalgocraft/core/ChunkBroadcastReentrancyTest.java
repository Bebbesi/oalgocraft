package com.oalgocraft.core;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import it.unimi.dsi.fastutil.shorts.ShortOpenHashSet;
import it.unimi.dsi.fastutil.shorts.ShortSet;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.core.BlockPos;
import net.minecraft.network.protocol.Packet;
import net.minecraft.server.level.ChunkHolder;
import net.minecraft.server.level.ChunkResult;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.network.ServerGamePacketListenerImpl;
import net.minecraft.util.profiling.InactiveProfiler;
import net.minecraft.util.profiling.ProfilerFiller;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.LevelChunk;
import org.junit.jupiter.api.Test;
import sun.misc.Unsafe;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class ChunkBroadcastReentrancyTest {
    private static final class RecordingConnection extends ServerGamePacketListenerImpl {
        List<Packet<?>> sent;

        private RecordingConnection() {
            super(null, null, null, null);
        }

        @Override
        public void send(Packet<?> packet) {
            this.sent.add(packet);
        }
    }

    private static final class AirLevel extends ServerLevel {
        BlockState state;

        private AirLevel() {
            super(null, null, null, null, null, null, List.of(), false);
        }

        @Override
        public BlockState getBlockState(BlockPos pos) {
            return this.state;
        }
    }

    private static Unsafe unsafe() throws Exception {
        Field f = Unsafe.class.getDeclaredField("theUnsafe");
        f.setAccessible(true);
        return (Unsafe) f.get(null);
    }

    private static void setField(Object target, Class<?> owner, String name, Object value) throws Exception {
        Field f = owner.getDeclaredField(name);
        f.setAccessible(true);
        f.set(target, value);
    }

    @SuppressWarnings("unchecked")
    private static <T> T getField(Object target, Class<?> owner, String name) throws Exception {
        Field f = owner.getDeclaredField(name);
        f.setAccessible(true);
        return (T) f.get(target);
    }

    private static LevelHeightAccessor overworldHeight(Runnable onSection16Broadcast) {
        return new LevelHeightAccessor() {
            @Override
            public int getHeight() {
                return 384;
            }

            @Override
            public int getMinY() {
                return -64;
            }

            @Override
            public int getSectionYFromSectionIndex(int sectionIndex) {
                if (sectionIndex == 16 && onSection16Broadcast != null) {
                    onSection16Broadcast.run();
                }
                return LevelHeightAccessor.super.getSectionYFromSectionIndex(sectionIndex);
            }
        };
    }

    private static LevelChunk fakeChunk(Unsafe u, ChunkPos pos, BlockState state) throws Exception {
        AirLevel level = (AirLevel) u.allocateInstance(AirLevel.class);
        level.state = state;
        LevelChunk chunk = (LevelChunk) u.allocateInstance(LevelChunk.class);
        setField(chunk, LevelChunk.class, "level", level);
        setField(chunk, ChunkAccess.class, "chunkPos", pos);
        return chunk;
    }

    private static ServerPlayer fakePlayer(Unsafe u, List<Packet<?>> sent) throws Exception {
        RecordingConnection conn = (RecordingConnection) u.allocateInstance(RecordingConnection.class);
        conn.sent = sent;
        ServerPlayer player = (ServerPlayer) u.allocateInstance(ServerPlayer.class);
        player.connection = conn;
        return player;
    }

    @Test
    void mixinConfigRegistersChunkBroadcastMixinsAndTargetsMatchMc26_4() throws Exception {
        try (InputStream in = ChunkBroadcastReentrancyTest.class.getClassLoader()
                .getResourceAsStream("oalgocraft.mixins.json")) {
            assertNotNull(in, "oalgocraft.mixins.json missing from classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray mixins = root.getAsJsonArray("mixins");
            Set<String> names = new HashSet<>();
            for (JsonElement el : mixins) {
                names.add(el.getAsString());
            }
            assertTrue(names.contains("ChunkHolderMixin"), "ChunkHolderMixin must be registered");
            assertTrue(names.contains("ServerChunkCacheMixin"), "ServerChunkCacheMixin must be registered");
        }

        Field hasChanged = ChunkHolder.class.getDeclaredField("hasChangedSections");
        assertSame(boolean.class, hasChanged.getType());
        Field perSec = ChunkHolder.class.getDeclaredField("changedBlocksPerSection");
        assertSame(ShortSet[].class, perSec.getType());
        assertNotNull(ChunkHolder.class.getDeclaredMethod("broadcastChanges", LevelChunk.class));
        assertSame(boolean.class, ChunkHolder.class.getDeclaredMethod("blockChanged", BlockPos.class).getReturnType());

        Field toBroadcast = ServerChunkCache.class.getDeclaredField("chunkHoldersToBroadcast");
        assertSame(Set.class, toBroadcast.getType());
        Method bcc = ServerChunkCache.class.getDeclaredMethod("broadcastChangedChunks", ProfilerFiller.class);
        assertSame(void.class, bcc.getReturnType());
    }

    @Test
    void reentrantBlockChangedDuringBroadcastPreservesFlagAndDrainsNextTick() throws Exception {
        Unsafe u = unsafe();
        ChunkPos chunkPos = new ChunkPos(0, 0);
        BlockPos pos = new BlockPos(2, 200, 6); // sectionY = 12, sectionIndex = 16
        List<Packet<?>> sent = new ArrayList<>();
        ServerPlayer player = fakePlayer(u, sent);
        LevelChunk chunk = fakeChunk(u, chunkPos, Blocks.AIR.defaultBlockState());

        ServerChunkCache cache = (ServerChunkCache) u.allocateInstance(ServerChunkCache.class);
        // HashSet also catches missing snapshot/clear via ConcurrentModificationException.
        Set<ChunkHolder> toBroadcast = new HashSet<>();
        setField(cache, ServerChunkCache.class, "chunkHoldersToBroadcast", toBroadcast);

        ChunkHolder[] holderRef = new ChunkHolder[1];
        AtomicInteger reentrantCalls = new AtomicInteger();
        AtomicBoolean reentrantReturnedTrue = new AtomicBoolean();
        AtomicBoolean reentrantTriggered = new AtomicBoolean();

        LevelHeightAccessor height = overworldHeight(() -> {
            if (reentrantTriggered.compareAndSet(false, true)) {
                reentrantCalls.incrementAndGet();
                // Mirrors ServerChunkCache.blockChanged invoked inside broadcastChanges after
                // changedBlocksPerSection[16] has been cleared to null.
                boolean queued = holderRef[0].blockChanged(pos);
                reentrantReturnedTrue.set(queued);
                if (queued) {
                    toBroadcast.add(holderRef[0]);
                }
            }
        });

        ChunkHolder holder = new ChunkHolder(
                chunkPos, 31, height, null, (p, g, i, s) -> {}, (p, boundaryOnly) -> List.of(player));
        setField(holder, ChunkHolder.class, "tickingChunkFuture",
                CompletableFuture.completedFuture(ChunkResult.of(chunk)));
        holderRef[0] = holder;

        Method broadcastChangedChunks = ServerChunkCache.class.getDeclaredMethod(
                "broadcastChangedChunks", ProfilerFiller.class);
        broadcastChangedChunks.setAccessible(true);

        // Initial change in section 16.
        assertTrue(holder.blockChanged(pos));
        toBroadcast.add(holder);
        assertTrue(ChunkBroadcastReentrancyTest.<Boolean>getField(holder, ChunkHolder.class, "hasChangedSections"));

        // Tick 1: broadcast fires re-entrant blockChanged(pos) after section 16 is nulled.
        broadcastChangedChunks.invoke(cache, InactiveProfiler.INSTANCE);
        assertEquals(1, reentrantCalls.get());
        assertTrue(reentrantReturnedTrue.get(), "Re-entrant blockChanged must return true so holder is re-queued");
        assertTrue(ChunkBroadcastReentrancyTest.<Boolean>getField(holder, ChunkHolder.class, "hasChangedSections"),
                "hasChangedSections must stay true after re-entrant blockChanged");
        ShortSet[] secAfterTick1 = getField(holder, ChunkHolder.class, "changedBlocksPerSection");
        assertNotNull(secAfterTick1[16], "Re-entrant change must remain in changedBlocksPerSection[16]");
        assertEquals(1, secAfterTick1[16].size());
        assertTrue(toBroadcast.contains(holder), "Holder must remain queued in chunkHoldersToBroadcast");
        assertEquals(1, sent.size());

        // Tick 2: drains completely with no further re-entrancy.
        broadcastChangedChunks.invoke(cache, InactiveProfiler.INSTANCE);
        assertFalse(ChunkBroadcastReentrancyTest.<Boolean>getField(holder, ChunkHolder.class, "hasChangedSections"),
                "hasChangedSections must be false once drained");
        ShortSet[] secAfterTick2 = getField(holder, ChunkHolder.class, "changedBlocksPerSection");
        assertNull(secAfterTick2[16]);
        assertTrue(toBroadcast.isEmpty(), "chunkHoldersToBroadcast must be empty after drain");
        assertEquals(2, sent.size(), "Re-entrant block change must have been broadcast on tick 2");

        // Tick 3: subsequent normal change still queues and broadcasts cleanly.
        assertTrue(holder.blockChanged(pos));
        toBroadcast.add(holder);
        broadcastChangedChunks.invoke(cache, InactiveProfiler.INSTANCE);
        assertFalse(ChunkBroadcastReentrancyTest.<Boolean>getField(holder, ChunkHolder.class, "hasChangedSections"));
        assertTrue(toBroadcast.isEmpty());
        assertEquals(3, sent.size());
    }

    @Test
    void blockChangedHealsPreexistingSectionSetWithFalseFlag() throws Exception {
        Unsafe u = unsafe();
        ChunkPos chunkPos = new ChunkPos(1, 0);
        BlockPos pos = new BlockPos(22, 200, 2);
        LevelChunk chunk = fakeChunk(u, chunkPos, Blocks.AIR.defaultBlockState());

        ChunkHolder holder = new ChunkHolder(
                chunkPos, 31, overworldHeight(null), null, (p, g, i, s) -> {}, (p, b) -> List.of());
        setField(holder, ChunkHolder.class, "tickingChunkFuture",
                CompletableFuture.completedFuture(ChunkResult.of(chunk)));

        // Simulate poisoned invariant: non-null section set while hasChangedSections == false.
        ShortSet[] perSec = getField(holder, ChunkHolder.class, "changedBlocksPerSection");
        perSec[16] = new ShortOpenHashSet();
        setField(holder, ChunkHolder.class, "hasChangedSections", false);

        assertTrue(holder.blockChanged(pos), "Must return true because hasChangedSections was false");
        assertTrue(ChunkBroadcastReentrancyTest.<Boolean>getField(holder, ChunkHolder.class, "hasChangedSections"),
                "blockChanged must restore hasChangedSections == true even when ShortSet already exists");
        assertEquals(1, perSec[16].size());

        // Subsequent edit while flag is already true returns false and keeps flag true.
        assertFalse(holder.blockChanged(pos.east()));
        assertTrue(ChunkBroadcastReentrancyTest.<Boolean>getField(holder, ChunkHolder.class, "hasChangedSections"));
        assertEquals(2, perSec[16].size());
    }
}
