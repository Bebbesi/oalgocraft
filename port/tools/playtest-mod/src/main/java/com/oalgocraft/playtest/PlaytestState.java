package com.oalgocraft.playtest;

import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.entity.BlockEntityType;

/**
 * Shared volatile handoff between the integrated server thread and client render thread.
 * Contains zero client-only imports so it is safe to load on dedicated servers.
 */
public final class PlaytestState {
    public static volatile boolean active;
    public static volatile String currentPhase = "";
    public static volatile String currentEntryId = "";

    public static final Map<Long, String> ARENA_BLOCKS = new ConcurrentHashMap<>();
    public static final Set<Integer> TRACKED_ENTITY_IDS = ConcurrentHashMap.newKeySet();
    public static final Map<Integer, String> ENTITY_ID_TO_KEY = new ConcurrentHashMap<>();

    // Menu handoff (server opens menu -> client observes open & counts rendered frames)
    public static volatile String pendingMenuBlockId = "";
    public static volatile boolean menuOpenExpected;
    public static volatile boolean menuScreenOpened;
    public static volatile int menuFramesRendered;
    public static volatile boolean menuFailed;

    // Client-side phase triggers (executed on ClientTickEvent.Post)
    private static final AtomicInteger CLIENT_TICKS_OBSERVED = new AtomicInteger();
    public static volatile boolean dismissInitialScreenRequested;
    public static volatile boolean clientCloseScreenRequested;
    public static volatile boolean clientInitPhaseRequested;
    public static volatile boolean clientInitPhaseDone;
    public static volatile boolean clientTooltipPhaseRequested;
    public static volatile boolean clientTooltipPhaseDone;

    // Client-BE sync handoff (published immutable maps per batch before inspecting/opening menus)
    public static volatile Map<BlockPos, BlockEntityType<?>> expectedClientBlockEntities;
    public static volatile Map<BlockPos, String> expectedClientBlockIds;
    public static volatile boolean clientBeSyncRequested;
    public static volatile boolean clientBeSyncMatched;
    public static volatile int clientBeSyncMismatchCount = -1;
    public static volatile int clientBeSyncMismatch00 = -1;
    public static volatile int clientBeSyncMismatch10 = -1;
    public static volatile String clientBeSyncSampleMismatch = "";

    private PlaytestState() {
    }

    public static synchronized void reset() {
        active = false;
        currentPhase = "";
        currentEntryId = "";
        ARENA_BLOCKS.clear();
        TRACKED_ENTITY_IDS.clear();
        ENTITY_ID_TO_KEY.clear();
        pendingMenuBlockId = "";
        menuOpenExpected = false;
        menuScreenOpened = false;
        menuFramesRendered = 0;
        menuFailed = false;
        CLIENT_TICKS_OBSERVED.set(0);
        dismissInitialScreenRequested = false;
        clientCloseScreenRequested = false;
        clientInitPhaseRequested = false;
        clientInitPhaseDone = false;
        clientTooltipPhaseRequested = false;
        clientTooltipPhaseDone = false;
        endClientBeSync();
    }

    public static boolean isArenaPos(BlockPos pos) {
        if (!active || pos == null || ARENA_BLOCKS.isEmpty()) {
            return false;
        }
        int y = pos.getY();
        if (y < PlaytestConfig.ARENA_ORIGIN_Y - 1 || y > PlaytestConfig.ARENA_ORIGIN_Y + 3) {
            return false;
        }
        return ARENA_BLOCKS.containsKey(pos.asLong());
    }

    public static String arenaBlockId(BlockPos pos) {
        if (pos == null) {
            return currentEntryId;
        }
        String id = ARENA_BLOCKS.get(pos.asLong());
        return id != null ? id : currentEntryId;
    }

    public static boolean isTrackedEntity(int entityId) {
        return active && TRACKED_ENTITY_IDS.contains(entityId);
    }

    public static String trackedEntityKey(int entityId) {
        String key = ENTITY_ID_TO_KEY.get(entityId);
        return key != null ? key : currentEntryId;
    }

    public static synchronized void beginMenuWait(String blockId) {
        pendingMenuBlockId = blockId != null ? blockId : "";
        clientCloseScreenRequested = false;
        menuScreenOpened = false;
        menuFramesRendered = 0;
        menuFailed = false;
        menuOpenExpected = true;
    }

    public static synchronized void endMenuWait() {
        menuOpenExpected = false;
        pendingMenuBlockId = "";
        clientCloseScreenRequested = true;
    }

    /**
     * Atomically consumes a pending client close request only when no menu open is expected,
     * preventing a stale out-of-band flag from clearing a newly opened screen.
     */
    public static synchronized boolean consumeClientCloseScreenRequest() {
        if (menuOpenExpected || !clientCloseScreenRequested) {
            return false;
        }
        clientCloseScreenRequested = false;
        return true;
    }

    public static int recordClientTick() {
        return CLIENT_TICKS_OBSERVED.incrementAndGet();
    }

    public static int clientTicksObserved() {
        return CLIENT_TICKS_OBSERVED.get();
    }

    public static void beginClientBeSync(Map<BlockPos, BlockEntityType<?>> expected) {
        beginClientBeSync(expected, Map.of());
    }

    public static void beginClientBeSync(
            Map<BlockPos, BlockEntityType<?>> expected,
            Map<BlockPos, String> expectedBlocks
    ) {
        expectedClientBlockEntities = expected;
        expectedClientBlockIds = expectedBlocks;
        clientBeSyncMismatchCount = -1;
        clientBeSyncMismatch00 = -1;
        clientBeSyncMismatch10 = -1;
        clientBeSyncSampleMismatch = "";
        clientBeSyncMatched = false;
        clientBeSyncRequested = true;
    }

    public static void endClientBeSync() {
        clientBeSyncRequested = false;
        clientBeSyncMatched = false;
        clientBeSyncMismatchCount = -1;
        clientBeSyncMismatch00 = -1;
        clientBeSyncMismatch10 = -1;
        clientBeSyncSampleMismatch = "";
        expectedClientBlockEntities = null;
        expectedClientBlockIds = null;
    }
}
