package com.oalgocraft.mind.core;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.io.File;
import java.io.IOException;
import java.net.SocketAddress;
import java.nio.file.DirectoryStream;
import java.nio.file.FileVisitResult;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.SimpleFileVisitor;
import java.nio.file.attribute.BasicFileAttributes;
import java.nio.file.attribute.FileTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.OptionalLong;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.ScheduledThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.BiConsumer;
import java.util.function.Function;
import java.util.regex.Pattern;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.ConnectScreen;
import net.minecraft.client.gui.screens.DeathScreen;
import net.minecraft.client.gui.screens.DisconnectedScreen;
import net.minecraft.client.gui.screens.GenericMessageScreen;
import net.minecraft.client.gui.screens.LevelLoadingScreen;
import net.minecraft.client.gui.screens.Overlay;
import net.minecraft.client.gui.screens.PauseScreen;
import net.minecraft.client.gui.screens.ProgressScreen;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.client.gui.screens.worldselection.WorldOpenFlows;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.client.multiplayer.MultiPlayerGameMode;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraft.client.multiplayer.resolver.ServerAddress;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.Connection;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.Difficulty;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.LevelSettings;
import net.minecraft.world.level.WorldDataConfiguration;
import net.minecraft.world.level.levelgen.WorldDimensions;
import net.minecraft.world.level.levelgen.WorldOptions;
import net.minecraft.world.level.levelgen.presets.WorldPreset;
import net.minecraft.world.level.levelgen.presets.WorldPresets;
import net.minecraft.world.level.storage.LevelData;
import net.minecraft.world.level.storage.LevelStorageSource;

/**
 * Zero-restart world and server session controller for MC 26.4 (NeoForge 26.4.0.32-beta).
 * <p>
 * Manages singleplayer opening/creation, multiplayer server joining, clean disconnects back to
 * {@link TitleScreen}, command execution with optional tick wait and log delta capture,
 * state configuration helpers, chunked arena resets, respawn, and pause dismissal.
 * <p>
 * All {@link Minecraft} references live inside the nested {@link ClientBridge} class so this
 * controller can be constructed, registered, and unit-tested cleanly on a pure JVM without
 * booting the Minecraft client or tripping dedicated-server classloading.
 */
public final class WorldSessionController implements AutoCloseable {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.world_session");

    public static final String DEFAULT_FLAT_WORLD_NAME = "oalgomind_qa_flat";
    public static final int VANILLA_FILL_LIMIT = 32_768;
    public static final int DEFAULT_FILL_BOX_VOLUME = 32_000;
    public static final int DEFAULT_MAX_ARENA_COMMANDS = 512;
    public static final int DEFAULT_ARENA_CLEAR_HEIGHT = 12;
    public static final int MAX_WAIT_TICKS = 200;
    public static final long PRECHECK_TIMEOUT_MS = 5_000L;
    public static final long TRANSITION_TIMEOUT_MS = 120_000L;
    public static final long DISCONNECT_TIMEOUT_MS = 60_000L;
    private static final long WATCHDOG_KEEPALIVE_SECONDS = 30L;

    /**
     * Global re-entrancy guard preventing concurrent or retry world transitions from executing
     * inside {@code Minecraft.doWorldLoad() -> BlockableEventLoop.managedBlock()}.
     */
    private static final Object TRANSITION_LOCK = new Object();
    private static final AtomicBoolean TRANSITION_IN_PROGRESS = new AtomicBoolean(false);
    private static final AtomicLong TRANSITION_GENERATION = new AtomicLong(0L);
    private static volatile String activeTransition = null;
    private static volatile long activeTransitionStartedMs = 0L;
    private static volatile long activeTransitionStartedNanos = 0L;
    private static volatile long activeTransitionDeadlineNanos = 0L;
    private static volatile long activeTransitionToken = 0L;
    private static volatile ScheduledFuture<?> activeWatchdogFuture = null;
    private static volatile ScheduledThreadPoolExecutor watchdogExecutor = null;

    private static final Pattern SAFE_IDENTIFIER_PATTERN = Pattern.compile("^[a-zA-Z0-9_.:-]+$");
    private static final Pattern SAFE_RULE_VALUE_PATTERN = Pattern.compile("^[a-zA-Z0-9_.-]+$");
    private static final Pattern SAFE_TIME_TOKEN_PATTERN = Pattern.compile("^(day|noon|night|midnight|[0-9]+)$");
    private static final Set<String> VALID_GAME_MODES = Set.of("survival", "creative", "adventure", "spectator");
    private static final Set<String> VALID_DIFFICULTIES = Set.of("peaceful", "easy", "normal", "hard");
    private static final Set<String> VALID_WEATHERS = Set.of("clear", "rain", "thunder");
    private static final Set<String> RESERVED_WINDOWS_NAMES = Set.of(
            "CON", "PRN", "AUX", "NUL",
            "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
            "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"
    );

    private final MindContext context;
    private final MindMainThreadExecutor executor;
    private final AtomicBoolean closed = new AtomicBoolean(false);
    private final CountDownLatch shutdownLatch = new CountDownLatch(1);

    public WorldSessionController() {
        this(MindContext.get(), resolveExecutor(MindContext.get()), true);
    }

    public WorldSessionController(MindMainThreadExecutor executor) {
        this(MindContext.get(), executor != null ? executor : resolveExecutor(MindContext.get()), true);
    }

    public WorldSessionController(
            MindContext context,
            MindMainThreadExecutor executor,
            boolean registerInContext
    ) {
        if (context == null) {
            throw new IllegalArgumentException("MindContext must not be null");
        }
        if (executor == null) {
            throw new IllegalArgumentException("MindMainThreadExecutor must not be null");
        }
        this.context = context;
        this.executor = executor;
        if (registerInContext) {
            register();
        }
    }

    /**
     * Registers this controller as a service and binds all {@code world.*} RPC handlers in the
     * configured {@link MindContext}.
     */
    public void register() {
        context.registerService(WorldSessionController.class, this);
        context.registerRpc("world.status", this::rpcStatus);
        context.registerRpc("world.list_saves", this::rpcListSaves);
        context.registerRpc("world.open", this::rpcOpen);
        context.registerRpc("world.create_flat", this::rpcCreateFlat);
        context.registerRpc("world.join_server", this::rpcJoinServer);
        context.registerRpc("world.disconnect", this::rpcDisconnect);
        context.registerRpc("world.command", this::rpcCommand);
        context.registerRpc("world.set_state", this::rpcSetState);
        context.registerRpc("world.reset_arena", this::rpcResetArena);
        context.registerRpc("world.respawn", this::rpcRespawn);
        context.registerRpc("world.dismiss_pause", this::rpcDismissPause);
    }

    /**
     * Returns {@code true} while an asynchronous world transition (open/create/join/disconnect)
     * is scheduled or actively executing on the client thread.
     */
    public static boolean isTransitionInProgress() {
        if (!TRANSITION_IN_PROGRESS.get()) {
            return false;
        }
        reclaimExpiredTransitionIfNeeded();
        return TRANSITION_IN_PROGRESS.get();
    }

    /**
     * Returns the currently active transition kind ({@code open}, {@code create_flat},
     * {@code join_server}, {@code disconnect}), or {@code null} when idle.
     */
    public static String getActiveTransition() {
        reclaimExpiredTransitionIfNeeded();
        return activeTransition;
    }

    /**
     * Returns {@code true} if the bounded daemon transition watchdog executor is currently running.
     */
    public static boolean isWatchdogRunning() {
        ScheduledThreadPoolExecutor exec = watchdogExecutor;
        return exec != null && !exec.isShutdown() && !exec.isTerminated();
    }

    public boolean isClosed() {
        return closed.get();
    }

    /**
     * Unblocks any waiting tick-poll loops immediately, cancels any active transition watchdog,
     * and shuts down the bounded daemon watchdog executor. Idempotent.
     */
    public void shutdown() {
        if (!closed.compareAndSet(false, true)) {
            return;
        }
        shutdownLatch.countDown();
        shutdownWatchdog();
    }

    @Override
    public void close() {
        shutdown();
    }

    /**
     * Clears any active world transition and terminates the bounded daemon watchdog executor.
     */
    public static void shutdownWatchdog() {
        ScheduledThreadPoolExecutor execToStop;
        ScheduledFuture<?> futureToCancel;
        synchronized (TRANSITION_LOCK) {
            futureToCancel = activeWatchdogFuture;
            activeWatchdogFuture = null;
            activeTransition = null;
            activeTransitionStartedMs = 0L;
            activeTransitionStartedNanos = 0L;
            activeTransitionDeadlineNanos = 0L;
            activeTransitionToken = 0L;
            TRANSITION_IN_PROGRESS.set(false);
            execToStop = watchdogExecutor;
            watchdogExecutor = null;
        }
        if (futureToCancel != null) {
            futureToCancel.cancel(false);
        }
        if (execToStop != null) {
            execToStop.shutdownNow();
        }
    }

    private static long tryBeginTransition(String kind, long timeoutMs) {
        long safeTimeoutMs = Math.max(1_000L, timeoutMs);
        long nowNanos = System.nanoTime();
        synchronized (TRANSITION_LOCK) {
            if (TRANSITION_IN_PROGRESS.get()) {
                if (nowNanos - activeTransitionDeadlineNanos < 0L) {
                    return -1L;
                }
                LOG.warn("[oalgomind] Reclaiming expired world transition '{}' after timeout", activeTransition);
                cancelActiveWatchdogLocked();
            }
            long token = TRANSITION_GENERATION.incrementAndGet();
            activeTransition = kind;
            activeTransitionStartedMs = System.currentTimeMillis();
            activeTransitionStartedNanos = nowNanos;
            activeTransitionDeadlineNanos = nowNanos + TimeUnit.MILLISECONDS.toNanos(safeTimeoutMs);
            activeTransitionToken = token;
            TRANSITION_IN_PROGRESS.set(true);
            return token;
        }
    }

    private static void armTransitionWatchdog(long token, String kind, long timeoutMs) {
        long safeTimeoutMs = Math.max(10L, timeoutMs);
        synchronized (TRANSITION_LOCK) {
            if (!TRANSITION_IN_PROGRESS.get() || activeTransitionToken != token) {
                return;
            }
            cancelActiveWatchdogLocked();
            ScheduledThreadPoolExecutor exec = getOrCreateWatchdogLocked();
            activeWatchdogFuture = exec.schedule(() -> {
                boolean cleared = clearTransition(token);
                if (cleared) {
                    LOG.warn("[oalgomind] World transition '{}' timed out after {} ms; cleared transition guard",
                            kind, safeTimeoutMs);
                }
            }, safeTimeoutMs, TimeUnit.MILLISECONDS);
        }
    }

    private static boolean clearTransition(long token) {
        ScheduledFuture<?> futureToCancel;
        synchronized (TRANSITION_LOCK) {
            if (!TRANSITION_IN_PROGRESS.get() || (token > 0L && activeTransitionToken != token)) {
                return false;
            }
            futureToCancel = activeWatchdogFuture;
            activeWatchdogFuture = null;
            activeTransition = null;
            activeTransitionStartedMs = 0L;
            activeTransitionStartedNanos = 0L;
            activeTransitionDeadlineNanos = 0L;
            activeTransitionToken = 0L;
            TRANSITION_IN_PROGRESS.set(false);
        }
        if (futureToCancel != null) {
            futureToCancel.cancel(false);
        }
        return true;
    }

    private static void reclaimExpiredTransitionIfNeeded() {
        if (!TRANSITION_IN_PROGRESS.get()) {
            return;
        }
        long nowNanos = System.nanoTime();
        if (nowNanos - activeTransitionDeadlineNanos < 0L) {
            return;
        }
        ScheduledFuture<?> futureToCancel = null;
        synchronized (TRANSITION_LOCK) {
            if (TRANSITION_IN_PROGRESS.get() && nowNanos - activeTransitionDeadlineNanos >= 0L) {
                LOG.warn("[oalgomind] Clearing expired world transition '{}'", activeTransition);
                futureToCancel = activeWatchdogFuture;
                activeWatchdogFuture = null;
                activeTransition = null;
                activeTransitionStartedMs = 0L;
                activeTransitionStartedNanos = 0L;
                activeTransitionDeadlineNanos = 0L;
                activeTransitionToken = 0L;
                TRANSITION_IN_PROGRESS.set(false);
            }
        }
        if (futureToCancel != null) {
            futureToCancel.cancel(false);
        }
    }

    private static ScheduledThreadPoolExecutor getOrCreateWatchdogLocked() {
        ScheduledThreadPoolExecutor exec = watchdogExecutor;
        if (exec != null && !exec.isShutdown()) {
            return exec;
        }
        ScheduledThreadPoolExecutor created = new ScheduledThreadPoolExecutor(1, r -> {
            Thread t = new Thread(r, "oalgomind-world-session-watchdog");
            t.setDaemon(true);
            return t;
        });
        created.setRemoveOnCancelPolicy(true);
        created.setExecuteExistingDelayedTasksAfterShutdownPolicy(false);
        created.setKeepAliveTime(WATCHDOG_KEEPALIVE_SECONDS, TimeUnit.SECONDS);
        created.allowCoreThreadTimeOut(true);
        watchdogExecutor = created;
        return created;
    }

    private static void cancelActiveWatchdogLocked() {
        ScheduledFuture<?> prev = activeWatchdogFuture;
        activeWatchdogFuture = null;
        if (prev != null) {
            prev.cancel(false);
        }
    }

    private static long currentTransitionElapsedMs() {
        long startedNanos = activeTransitionStartedNanos;
        if (startedNanos != 0L) {
            return Math.max(0L, TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startedNanos));
        }
        long startedMs = activeTransitionStartedMs;
        return startedMs > 0L ? Math.max(0L, System.currentTimeMillis() - startedMs) : 0L;
    }

    static long beginTransitionWithWatchdogForTest(String kind, long timeoutMs) {
        long nowNanos = System.nanoTime();
        long safeTimeoutMs = Math.max(10L, timeoutMs);
        long token;
        synchronized (TRANSITION_LOCK) {
            if (TRANSITION_IN_PROGRESS.get()) {
                if (nowNanos - activeTransitionDeadlineNanos < 0L) {
                    return -1L;
                }
                cancelActiveWatchdogLocked();
            }
            token = TRANSITION_GENERATION.incrementAndGet();
            activeTransition = kind;
            activeTransitionStartedMs = System.currentTimeMillis();
            activeTransitionStartedNanos = nowNanos;
            activeTransitionDeadlineNanos = nowNanos + TimeUnit.MILLISECONDS.toNanos(safeTimeoutMs);
            activeTransitionToken = token;
            TRANSITION_IN_PROGRESS.set(true);
        }
        armTransitionWatchdog(token, kind, safeTimeoutMs);
        return token;
    }

    static boolean clearTransitionForTest(long token) {
        return clearTransition(token);
    }

    int waitForTicksForTest(int waitTicks) {
        return waitForTicks(false, -1, waitTicks);
    }

    private static JsonObject transitionBusyError(String requested) {
        String current = activeTransition;
        long elapsedMs = currentTransitionElapsedMs();
        JsonObject err = JsonUtil.err(
                "TRANSITION_IN_PROGRESS",
                "World transition '" + (current != null ? current : "unknown")
                        + "' already in progress (elapsed " + elapsedMs + " ms); rejected '" + requested + "'"
        );
        err.addProperty("activeTransition", current != null ? current : "unknown");
        err.addProperty("elapsedMs", elapsedMs);
        return err;
    }

    private static JsonObject loadingStatusFallback() {
        String current = activeTransition;
        long elapsedMs = currentTransitionElapsedMs();
        JsonObject out = JsonUtil.ok();
        out.addProperty("state", "join_server".equals(current) ? "connecting" : "loading");
        out.addProperty("inWorld", false);
        out.addProperty("singleplayer", false);
        out.addProperty("multiplayer", false);
        out.addProperty("transitionInProgress", true);
        out.addProperty("activeTransition", current != null ? current : "unknown");
        out.addProperty("transitionElapsedMs", elapsedMs);
        return out;
    }

    // -------------------------------------------------------------------------
    // Pure static helpers (testable without booting Minecraft)
    // -------------------------------------------------------------------------

    /**
     * Metadata entry for a single save directory under {@code <gameDir>/saves}.
     */
    public record SaveEntry(String name, boolean hasLevelDat, long lastModifiedMs, boolean locked) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("name", name);
            o.addProperty("hasLevelDat", hasLevelDat);
            o.addProperty("lastModified", lastModifiedMs);
            o.addProperty("lastModifiedMs", lastModifiedMs);
            o.addProperty("locked", locked);
            return o;
        }
    }

    /**
     * Lists all immediate subdirectories inside {@code savesDir}, ordered newest-first by
     * {@code level.dat} modification time (falling back to folder modification time).
     */
    public static List<SaveEntry> listSavesInDirectory(Path savesDir) throws IOException {
        if (savesDir == null || !Files.isDirectory(savesDir)) {
            return List.of();
        }
        List<SaveEntry> entries = new ArrayList<>();
        try (DirectoryStream<Path> stream = Files.newDirectoryStream(savesDir)) {
            for (Path dir : stream) {
                if (!Files.isDirectory(dir)) {
                    continue;
                }
                Path namePath = dir.getFileName();
                if (namePath == null) {
                    continue;
                }
                String name = namePath.toString();
                Path levelDat = dir.resolve("level.dat");
                boolean hasLevelDat = Files.isRegularFile(levelDat);
                boolean locked = Files.exists(dir.resolve("session.lock"));
                long lastModifiedMs = readLastModifiedMs(hasLevelDat ? levelDat : dir);
                entries.add(new SaveEntry(name, hasLevelDat, lastModifiedMs, locked));
            }
        }
        entries.sort(Comparator.comparingLong(SaveEntry::lastModifiedMs).reversed()
                .thenComparing(SaveEntry::name));
        return entries;
    }

    /**
     * Validates a singleplayer save folder name, rejecting blank strings, path separators,
     * traversal segments, NUL bytes, colons, trailing dots/spaces, and Windows reserved names.
     */
    public static String validateWorldName(String raw) {
        if (raw == null) {
            return null;
        }
        String name = raw.trim();
        int len = name.length();
        if (len == 0 || len > 128) {
            return null;
        }
        char lastChar = name.charAt(len - 1);
        if (lastChar == '.' || lastChar == ' ') {
            return null;
        }
        int firstDot = -1;
        boolean prevDot = false;
        for (int i = 0; i < len; i++) {
            char c = name.charAt(i);
            if (c == '/' || c == '\\' || c == '\0' || c == ':' || c == '*'
                    || c == '?' || c == '"' || c == '<' || c == '>' || c == '|') {
                return null;
            }
            if (c == '.') {
                if (prevDot) {
                    return null;
                }
                if (firstDot < 0) {
                    firstDot = i;
                }
                prevDot = true;
            } else {
                prevDot = false;
            }
        }
        int baseLen = firstDot > 0 ? firstDot : len;
        if (baseLen == 3 || baseLen == 4) {
            String upperBase = (baseLen == len ? name : name.substring(0, baseLen)).toUpperCase(Locale.ROOT);
            if (RESERVED_WINDOWS_NAMES.contains(upperBase)) {
                return null;
            }
        }
        return name;
    }

    /**
     * Strips leading {@code /} characters and whitespace, rejecting empty or multi-line commands.
     */
    public static String sanitizeCommand(String raw) {
        if (raw == null) {
            return null;
        }
        int len = raw.length();
        int start = 0;
        while (start < len) {
            char c = raw.charAt(start);
            if (c <= ' ' || c == '/') {
                start++;
            } else {
                break;
            }
        }
        int end = len;
        while (end > start && raw.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start >= end) {
            return null;
        }
        for (int i = start; i < end; i++) {
            char c = raw.charAt(i);
            if (c == '\n' || c == '\r' || c == '\0') {
                return null;
            }
        }
        return (start == 0 && end == len) ? raw : raw.substring(start, end);
    }

    /**
     * Normalizes a preset name to one of the supported MC 26.4 {@link WorldPresets} keys.
     */
    public static String normalizePresetName(String raw) {
        if (raw == null || raw.isBlank()) {
            return "flat";
        }
        String cleaned = raw.trim().toLowerCase(Locale.ROOT);
        if (cleaned.startsWith("minecraft:")) {
            cleaned = cleaned.substring("minecraft:".length());
        }
        return switch (cleaned) {
            case "flat", "superflat" -> "flat";
            case "flat_all_dimensions", "test", "flat_all" -> "flat_all_dimensions";
            case "normal", "default" -> "normal";
            case "large_biomes", "largebiomes" -> "large_biomes";
            case "amplified" -> "amplified";
            case "single_biome_surface", "single_biome" -> "single_biome_surface";
            case "debug", "debug_all_block_states" -> "debug";
            default -> "flat";
        };
    }

    /**
     * Splits an axis-aligned block box into sub-boxes each containing at most {@code maxVolume}
     * blocks and emits {@code fill} commands (without leading {@code /}) for each chunk.
     */
    public static List<String> planChunkedFillCommands(
            int x0, int y0, int z0,
            int x1, int y1, int z1,
            String block,
            int maxVolume
    ) {
        String safeBlock = block != null && !block.isBlank() ? block.trim() : "minecraft:air";
        int minX = Math.min(x0, x1);
        int maxX = Math.max(x0, x1);
        int minY = Math.min(y0, y1);
        int maxY = Math.max(y0, y1);
        int minZ = Math.min(z0, z1);
        int maxZ = Math.max(z0, z1);
        int limit = Math.max(1, Math.min(maxVolume, VANILLA_FILL_LIMIT));

        int spanX = maxX - minX + 1;
        int spanY = maxY - minY + 1;
        int spanZ = maxZ - minZ + 1;

        int stepX = Math.min(spanX, limit);
        int stepZ = Math.min(spanZ, Math.max(1, limit / stepX));
        int stepY = Math.min(spanY, Math.max(1, limit / (stepX * stepZ)));

        // Rebalance for large vertical spans if stepY collapsed to 1 while X*Z still fits.
        if (stepX == spanX && stepZ == spanZ) {
            stepY = Math.min(spanY, Math.max(1, limit / (spanX * spanZ)));
        }

        int chunksX = (spanX + stepX - 1) / stepX;
        int chunksY = (spanY + stepY - 1) / stepY;
        int chunksZ = (spanZ + stepZ - 1) / stepZ;
        int initialCapacity = Math.max(1, Math.min(4096, chunksX * chunksY * chunksZ));
        List<String> commands = new ArrayList<>(initialCapacity);
        StringBuilder sb = new StringBuilder(64 + safeBlock.length());
        for (int y = minY; y <= maxY; y += stepY) {
            int yEnd = Math.min(maxY, y + stepY - 1);
            for (int z = minZ; z <= maxZ; z += stepZ) {
                int zEnd = Math.min(maxZ, z + stepZ - 1);
                for (int x = minX; x <= maxX; x += stepX) {
                    int xEnd = Math.min(maxX, x + stepX - 1);
                    sb.setLength(0);
                    sb.append("fill ").append(x).append(' ').append(y).append(' ').append(z).append(' ')
                            .append(xEnd).append(' ').append(yEnd).append(' ').append(zEnd).append(' ')
                            .append(safeBlock);
                    commands.add(sb.toString());
                }
            }
        }
        return commands;
    }

    /**
     * Builds the ordered list of chunked {@code fill} commands (without leading {@code /}) that
     * regenerates a flat arena pad at {@code y0} spanning {@code [x0..x1, z0..z1]}, clears
     * {@code clearHeight} blocks above it, and optionally populates sub-floor and perimeter wall.
     */
    public static List<String> planArenaFillCommands(
            int x0, int y0, int z0,
            int x1, int z1,
            int clearHeight,
            String floorBlock,
            String subFloorBlock,
            int subFloorDepth,
            String clearBlock,
            String borderBlock,
            int maxVolume
    ) {
        int minX = Math.min(x0, x1);
        int maxX = Math.max(x0, x1);
        int minZ = Math.min(z0, z1);
        int maxZ = Math.max(z0, z1);
        int effectiveClear = Math.max(0, clearHeight);
        int effectiveSubDepth = Math.max(0, subFloorDepth);

        List<String> commands = new ArrayList<>();
        if (subFloorBlock != null && !subFloorBlock.isBlank() && effectiveSubDepth > 0) {
            commands.addAll(planChunkedFillCommands(
                    minX, y0 - effectiveSubDepth, minZ,
                    maxX, y0 - 1, maxZ,
                    subFloorBlock, maxVolume
            ));
        }
        commands.addAll(planChunkedFillCommands(
                minX, y0, minZ,
                maxX, y0, maxZ,
                floorBlock != null && !floorBlock.isBlank() ? floorBlock : "minecraft:smooth_stone",
                maxVolume
        ));
        if (effectiveClear > 0) {
            commands.addAll(planChunkedFillCommands(
                    minX, y0 + 1, minZ,
                    maxX, y0 + effectiveClear, maxZ,
                    clearBlock != null && !clearBlock.isBlank() ? clearBlock : "minecraft:air",
                    maxVolume
            ));
        }
        if (borderBlock != null && !borderBlock.isBlank() && minX < maxX && minZ < maxZ) {
            commands.addAll(planChunkedFillCommands(minX, y0 + 1, minZ, maxX, y0 + 1, minZ, borderBlock, maxVolume));
            commands.addAll(planChunkedFillCommands(minX, y0 + 1, maxZ, maxX, y0 + 1, maxZ, borderBlock, maxVolume));
            if (minZ + 1 <= maxZ - 1) {
                commands.addAll(planChunkedFillCommands(
                        minX, y0 + 1, minZ + 1, minX, y0 + 1, maxZ - 1, borderBlock, maxVolume));
                commands.addAll(planChunkedFillCommands(
                        maxX, y0 + 1, minZ + 1, maxX, y0 + 1, maxZ - 1, borderBlock, maxVolume));
            }
        }
        return commands;
    }

    /**
     * Validates and builds the command list for {@code world.set_state} without touching Minecraft.
     * Throws {@link IllegalArgumentException} on invalid field values.
     */
    public static List<String> buildSetStateCommands(JsonObject params) {
        List<String> commands = new ArrayList<>();
        if (params == null) {
            return commands;
        }

        String gameMode = JsonUtil.getString(params, "gameMode", null);
        if (gameMode == null) {
            gameMode = JsonUtil.getString(params, "gamemode", null);
        }
        if (gameMode != null && !gameMode.isBlank()) {
            String normalized = gameMode.trim().toLowerCase(Locale.ROOT);
            if (!VALID_GAME_MODES.contains(normalized)) {
                throw new IllegalArgumentException("Invalid gameMode: " + gameMode);
            }
            commands.add("gamemode " + normalized + " @s");
        }

        if (params.has("time") && !params.get("time").isJsonNull()) {
            String timeToken = params.get("time").getAsString().trim().toLowerCase(Locale.ROOT);
            if (!SAFE_TIME_TOKEN_PATTERN.matcher(timeToken).matches()) {
                throw new IllegalArgumentException("Invalid time value: " + timeToken);
            }
            commands.add("time set " + timeToken);
        }

        String weather = JsonUtil.getString(params, "weather", null);
        if (weather != null && !weather.isBlank()) {
            String normalized = weather.trim().toLowerCase(Locale.ROOT);
            if (!VALID_WEATHERS.contains(normalized)) {
                throw new IllegalArgumentException("Invalid weather: " + weather);
            }
            int duration = JsonUtil.getInt(params, "weatherDuration", -1);
            if (duration > 0) {
                commands.add("weather " + normalized + " " + duration);
            } else {
                commands.add("weather " + normalized);
            }
        }

        String difficulty = JsonUtil.getString(params, "difficulty", null);
        if (difficulty != null && !difficulty.isBlank()) {
            String normalized = difficulty.trim().toLowerCase(Locale.ROOT);
            if (!VALID_DIFFICULTIES.contains(normalized)) {
                throw new IllegalArgumentException("Invalid difficulty: " + difficulty);
            }
            commands.add("difficulty " + normalized);
        }

        if (params.has("gamerules") && params.get("gamerules").isJsonObject()) {
            JsonObject rules = params.getAsJsonObject("gamerules");
            for (Map.Entry<String, JsonElement> entry : rules.entrySet()) {
                String rule = entry.getKey().trim();
                if (!SAFE_IDENTIFIER_PATTERN.matcher(rule).matches()) {
                    throw new IllegalArgumentException("Invalid gamerule name: " + rule);
                }
                if (entry.getValue() == null || entry.getValue().isJsonNull()) {
                    throw new IllegalArgumentException("Null value for gamerule: " + rule);
                }
                String value = entry.getValue().getAsString().trim();
                if (!SAFE_RULE_VALUE_PATTERN.matcher(value).matches()) {
                    throw new IllegalArgumentException("Invalid value for gamerule " + rule + ": " + value);
                }
                commands.add("gamerule " + rule + " " + value);
            }
        }

        String tpKey = params.has("teleport") ? "teleport" : (params.has("tp") ? "tp" : null);
        if (tpKey != null && !params.get(tpKey).isJsonNull()) {
            JsonElement tpEl = params.get(tpKey);
            if (tpEl.isJsonObject()) {
                JsonObject tp = tpEl.getAsJsonObject();
                double x = requireDouble(tp, "x");
                double y = requireDouble(tp, "y");
                double z = requireDouble(tp, "z");
                if (tp.has("yaw") && !tp.get("yaw").isJsonNull()
                        && tp.has("pitch") && !tp.get("pitch").isJsonNull()) {
                    double yaw = tp.get("yaw").getAsDouble();
                    double pitch = tp.get("pitch").getAsDouble();
                    ensureFinite(yaw, "yaw");
                    ensureFinite(pitch, "pitch");
                    commands.add(String.format(Locale.ROOT, "tp @s %.4f %.4f %.4f %.2f %.2f",
                            x, y, z, yaw, pitch));
                } else {
                    commands.add(String.format(Locale.ROOT, "tp @s %.4f %.4f %.4f", x, y, z));
                }
            } else if (tpEl.isJsonArray()) {
                JsonArray arr = tpEl.getAsJsonArray();
                if (arr.size() < 3) {
                    throw new IllegalArgumentException("teleport array must have 3 or 5 numbers");
                }
                double x = ensureFinite(arr.get(0).getAsDouble(), "x");
                double y = ensureFinite(arr.get(1).getAsDouble(), "y");
                double z = ensureFinite(arr.get(2).getAsDouble(), "z");
                if (arr.size() >= 5) {
                    double yaw = ensureFinite(arr.get(3).getAsDouble(), "yaw");
                    double pitch = ensureFinite(arr.get(4).getAsDouble(), "pitch");
                    commands.add(String.format(Locale.ROOT, "tp @s %.4f %.4f %.4f %.2f %.2f",
                            x, y, z, yaw, pitch));
                } else {
                    commands.add(String.format(Locale.ROOT, "tp @s %.4f %.4f %.4f", x, y, z));
                }
            } else {
                throw new IllegalArgumentException("teleport must be an object or array");
            }
        }

        if (params.has("forceload") && params.get("forceload").isJsonObject()) {
            JsonObject fl = params.getAsJsonObject("forceload");
            String action = JsonUtil.getString(fl, "action", "add").trim().toLowerCase(Locale.ROOT);
            switch (action) {
                case "remove_all" -> commands.add("forceload remove all");
                case "add", "remove" -> {
                    int fx0 = requireInt(fl, "x0");
                    int fz0 = requireInt(fl, "z0");
                    if (fl.has("x1") && !fl.get("x1").isJsonNull()
                            && fl.has("z1") && !fl.get("z1").isJsonNull()) {
                        int fx1 = fl.get("x1").getAsInt();
                        int fz1 = fl.get("z1").getAsInt();
                        commands.add("forceload " + action + " " + fx0 + " " + fz0 + " " + fx1 + " " + fz1);
                    } else {
                        commands.add("forceload " + action + " " + fx0 + " " + fz0);
                    }
                }
                default -> throw new IllegalArgumentException("Invalid forceload action: " + action);
            }
        }

        if (params.has("clearArea") && params.get("clearArea").isJsonObject()) {
            JsonObject area = params.getAsJsonObject("clearArea");
            int x0 = requireInt(area, "x0");
            int y0 = requireInt(area, "y0");
            int z0 = requireInt(area, "z0");
            int x1 = requireInt(area, "x1");
            int y1 = requireInt(area, "y1");
            int z1 = requireInt(area, "z1");
            String block = JsonUtil.getString(area, "block", "minecraft:air");
            if (!SAFE_IDENTIFIER_PATTERN.matcher(block.trim()).matches()) {
                throw new IllegalArgumentException("Invalid block id for clearArea: " + block);
            }
            int maxCommands = Math.max(1, JsonUtil.getInt(area, "maxCommands", DEFAULT_MAX_ARENA_COMMANDS));
            List<String> fills = planChunkedFillCommands(
                    x0, y0, z0, x1, y1, z1, block.trim(), DEFAULT_FILL_BOX_VOLUME);
            if (fills.size() > maxCommands) {
                throw new IllegalArgumentException("clearArea requires " + fills.size()
                        + " fill commands, exceeding maxCommands=" + maxCommands);
            }
            commands.addAll(fills);
        }

        return commands;
    }

    /**
     * Resolves a server address string from {@code address} or {@code host} (+ optional {@code port}).
     */
    public static String extractServerAddress(JsonObject params) {
        String address = JsonUtil.getString(params, "address", null);
        if (address != null && !address.isBlank()) {
            return address.trim();
        }
        String host = JsonUtil.getString(params, "host", null);
        if (host == null || host.isBlank()) {
            return null;
        }
        host = host.trim();
        int port = JsonUtil.getInt(params, "port", -1);
        if (port > 0 && port <= 65535 && host.indexOf(':') < 0) {
            return host + ":" + port;
        }
        return host;
    }

    // -------------------------------------------------------------------------
    // RPC Handlers
    // -------------------------------------------------------------------------

    private JsonObject rpcStatus(JsonObject params) throws Exception {
        try {
            return executor.call(ClientBridge::buildStatusJson, PRECHECK_TIMEOUT_MS);
        } catch (TimeoutException e) {
            if (isTransitionInProgress()) {
                return loadingStatusFallback();
            }
            throw e;
        }
    }

    private JsonObject rpcListSaves(JsonObject params) throws Exception {
        Path savesDir = executor.call(ClientBridge::resolveSavesDir);
        List<SaveEntry> saves = listSavesInDirectory(savesDir);
        JsonArray arr = new JsonArray();
        for (SaveEntry entry : saves) {
            arr.add(entry.toJson());
        }
        JsonObject out = JsonUtil.ok();
        out.addProperty("savesDir", savesDir.toAbsolutePath().normalize().toString());
        out.addProperty("count", saves.size());
        out.add("saves", arr);
        return out;
    }

    private JsonObject rpcOpen(JsonObject params) throws Exception {
        if (closed.get()) {
            return JsonUtil.err("CONTROLLER_SHUTDOWN", "WorldSessionController has been shut down");
        }
        String rawName = firstNonBlank(params, "name", "world", "save", "folder");
        String worldName = validateWorldName(rawName);
        if (worldName == null) {
            return JsonUtil.err("INVALID_WORLD_NAME",
                    "Missing or unsafe world folder name: " + String.valueOf(rawName));
        }
        boolean disconnectFirst = JsonUtil.getBool(params, "disconnectFirst", true);

        long transitionToken = tryBeginTransition("open", TRANSITION_TIMEOUT_MS);
        if (transitionToken < 0L) {
            return transitionBusyError("open");
        }
        boolean scheduled = false;
        try {
            JsonObject precheck = executor.call(
                    () -> ClientBridge.precheckOpenWorld(worldName),
                    PRECHECK_TIMEOUT_MS
            );
            if (!JsonUtil.getBool(precheck, "ok", false)) {
                return precheck;
            }
            armTransitionWatchdog(transitionToken, "open", TRANSITION_TIMEOUT_MS);
            ClientBridge.scheduleOpenWorld(
                    transitionToken,
                    worldName,
                    disconnectFirst,
                    this::onTransitionComplete,
                    this::onTransitionFailed
            );
            scheduled = true;

            JsonObject out = JsonUtil.ok();
            out.addProperty("action", "open");
            out.addProperty("world", worldName);
            out.addProperty("state", "loading");
            out.addProperty("scheduled", true);
            out.addProperty("transitionInProgress", true);
            publishSessionEvent("INFO", "world_opening", out);
            return out;
        } catch (Throwable t) {
            if (!scheduled) {
                clearTransition(transitionToken);
            }
            if (t instanceof Exception ex) {
                throw ex;
            }
            throw t;
        } finally {
            if (!scheduled) {
                clearTransition(transitionToken);
            }
        }
    }

    private JsonObject rpcCreateFlat(JsonObject params) throws Exception {
        if (closed.get()) {
            return JsonUtil.err("CONTROLLER_SHUTDOWN", "WorldSessionController has been shut down");
        }
        String rawName = firstNonBlank(params, "name", "folder", "levelName");
        if (rawName == null) {
            rawName = DEFAULT_FLAT_WORLD_NAME;
        }
        String folderName = validateWorldName(rawName);
        if (folderName == null) {
            return JsonUtil.err("INVALID_WORLD_NAME",
                    "Unsafe world folder name: " + rawName);
        }
        String displayName = JsonUtil.getString(params, "displayName", folderName);
        if (displayName == null || displayName.isBlank()) {
            displayName = folderName;
        }
        boolean overwrite = JsonUtil.getBool(params, "overwrite", false);
        boolean disconnectFirst = JsonUtil.getBool(params, "disconnectFirst", true);
        boolean allowCommands = JsonUtil.getBool(params, "allowCommands", true);
        boolean hardcore = JsonUtil.getBool(params, "hardcore", false);
        boolean difficultyLocked = JsonUtil.getBool(params, "locked", false);
        boolean generateStructures = JsonUtil.getBool(params, "generateStructures", false);
        boolean bonusChest = JsonUtil.getBool(params, "bonusChest", false);
        String gameModeStr = JsonUtil.getString(params, "gameMode",
                JsonUtil.getString(params, "gamemode", "creative")).trim().toLowerCase(Locale.ROOT);
        String difficultyStr = JsonUtil.getString(params, "difficulty", "peaceful").trim().toLowerCase(Locale.ROOT);
        String presetStr = normalizePresetName(JsonUtil.getString(params, "preset", "flat"));

        if (!VALID_GAME_MODES.contains(gameModeStr)) {
            return JsonUtil.err("INVALID_GAMEMODE", "Invalid gameMode: " + gameModeStr);
        }
        if (!VALID_DIFFICULTIES.contains(difficultyStr)) {
            return JsonUtil.err("INVALID_DIFFICULTY", "Invalid difficulty: " + difficultyStr);
        }

        String seedRaw = null;
        if (params != null && params.has("seed") && !params.get("seed").isJsonNull()) {
            seedRaw = params.get("seed").getAsString().trim();
        }
        final String finalDisplayName = displayName;
        final String finalSeedRaw = seedRaw;

        long transitionToken = tryBeginTransition("create_flat", TRANSITION_TIMEOUT_MS);
        if (transitionToken < 0L) {
            return transitionBusyError("create_flat");
        }
        boolean scheduled = false;
        try {
            JsonObject precheck = executor.call(
                    () -> ClientBridge.precheckCreateFlatWorld(folderName, overwrite, finalSeedRaw),
                    PRECHECK_TIMEOUT_MS
            );
            if (!JsonUtil.getBool(precheck, "ok", false)) {
                return precheck;
            }
            final long resolvedSeed = precheck.get("seed").getAsLong();

            armTransitionWatchdog(transitionToken, "create_flat", TRANSITION_TIMEOUT_MS);
            ClientBridge.scheduleCreateFlatWorld(
                    transitionToken,
                    folderName,
                    finalDisplayName,
                    gameModeStr,
                    difficultyStr,
                    hardcore,
                    difficultyLocked,
                    allowCommands,
                    resolvedSeed,
                    generateStructures,
                    bonusChest,
                    presetStr,
                    overwrite,
                    disconnectFirst,
                    this::onTransitionComplete,
                    this::onTransitionFailed
            );
            scheduled = true;

            JsonObject out = JsonUtil.ok();
            out.addProperty("action", "create_flat");
            out.addProperty("world", folderName);
            out.addProperty("displayName", finalDisplayName);
            out.addProperty("preset", presetStr);
            out.addProperty("gameMode", gameModeStr);
            out.addProperty("difficulty", difficultyStr);
            out.addProperty("seed", resolvedSeed);
            out.addProperty("allowCommands", allowCommands);
            out.addProperty("state", "loading");
            out.addProperty("scheduled", true);
            out.addProperty("transitionInProgress", true);
            publishSessionEvent("INFO", "world_creating", out);
            return out;
        } catch (Throwable t) {
            if (!scheduled) {
                clearTransition(transitionToken);
            }
            if (t instanceof Exception ex) {
                throw ex;
            }
            throw t;
        } finally {
            if (!scheduled) {
                clearTransition(transitionToken);
            }
        }
    }

    private JsonObject rpcJoinServer(JsonObject params) throws Exception {
        if (closed.get()) {
            return JsonUtil.err("CONTROLLER_SHUTDOWN", "WorldSessionController has been shut down");
        }
        String address = extractServerAddress(params);
        if (address == null || address.isBlank()) {
            return JsonUtil.err("INVALID_ADDRESS", "Missing server address (address or host[:port])");
        }
        String serverName = JsonUtil.getString(params, "name", "OalgoMind Server");
        boolean lan = JsonUtil.getBool(params, "lan", false);
        boolean disconnectFirst = JsonUtil.getBool(params, "disconnectFirst", true);

        long transitionToken = tryBeginTransition("join_server", TRANSITION_TIMEOUT_MS);
        if (transitionToken < 0L) {
            return transitionBusyError("join_server");
        }
        boolean scheduled = false;
        try {
            JsonObject precheck = executor.call(
                    () -> ClientBridge.precheckJoinServer(address),
                    PRECHECK_TIMEOUT_MS
            );
            if (!JsonUtil.getBool(precheck, "ok", false)) {
                return precheck;
            }
            String normalizedAddress = precheck.get("address").getAsString();
            String host = precheck.get("host").getAsString();
            int port = precheck.get("port").getAsInt();

            armTransitionWatchdog(transitionToken, "join_server", TRANSITION_TIMEOUT_MS);
            ClientBridge.scheduleJoinServer(
                    transitionToken,
                    address,
                    serverName,
                    lan,
                    disconnectFirst,
                    this::onTransitionComplete,
                    this::onTransitionFailed
            );
            scheduled = true;

            JsonObject out = JsonUtil.ok();
            out.addProperty("action", "join_server");
            out.addProperty("address", normalizedAddress);
            out.addProperty("host", host);
            out.addProperty("port", port);
            out.addProperty("lan", lan);
            out.addProperty("state", "connecting");
            out.addProperty("scheduled", true);
            out.addProperty("transitionInProgress", true);
            publishSessionEvent("INFO", "server_connecting", out);
            return out;
        } catch (Throwable t) {
            if (!scheduled) {
                clearTransition(transitionToken);
            }
            if (t instanceof Exception ex) {
                throw ex;
            }
            throw t;
        } finally {
            if (!scheduled) {
                clearTransition(transitionToken);
            }
        }
    }

    private JsonObject rpcDisconnect(JsonObject params) throws Exception {
        if (closed.get()) {
            return JsonUtil.err("CONTROLLER_SHUTDOWN", "WorldSessionController has been shut down");
        }
        long transitionToken = tryBeginTransition("disconnect", DISCONNECT_TIMEOUT_MS);
        if (transitionToken < 0L) {
            return transitionBusyError("disconnect");
        }
        boolean scheduled = false;
        try {
            JsonObject precheck = executor.call(ClientBridge::precheckDisconnect, PRECHECK_TIMEOUT_MS);
            if (!JsonUtil.getBool(precheck, "ok", false)) {
                return precheck;
            }
            boolean wasConnected = JsonUtil.getBool(precheck, "wasConnected", false);
            armTransitionWatchdog(transitionToken, "disconnect", DISCONNECT_TIMEOUT_MS);
            ClientBridge.scheduleDisconnect(
                    transitionToken,
                    this::onTransitionComplete,
                    this::onTransitionFailed
            );
            scheduled = true;

            JsonObject out = JsonUtil.ok();
            out.addProperty("action", "disconnect");
            out.addProperty("wasConnected", wasConnected);
            out.addProperty("state", wasConnected ? "disconnecting" : "title_screen");
            out.addProperty("scheduled", true);
            out.addProperty("transitionInProgress", true);
            publishSessionEvent("INFO", "world_disconnecting", out);
            return out;
        } catch (Throwable t) {
            if (!scheduled) {
                clearTransition(transitionToken);
            }
            if (t instanceof Exception ex) {
                throw ex;
            }
            throw t;
        } finally {
            if (!scheduled) {
                clearTransition(transitionToken);
            }
        }
    }

    private JsonObject rpcCommand(JsonObject params) throws Exception {
        String rawCmd = firstNonBlank(params, "command", "cmd");
        String cmd = sanitizeCommand(rawCmd);
        if (cmd == null) {
            return JsonUtil.err("INVALID_COMMAND", "Missing or invalid command");
        }
        if (isTransitionInProgress()) {
            return transitionBusyError("command");
        }
        int waitTicks = Math.max(0, Math.min(MAX_WAIT_TICKS, JsonUtil.getInt(params, "waitTicks", 0)));
        boolean captureLogs = JsonUtil.getBool(params, "captureLogs", waitTicks > 0);
        int logLimit = Math.max(1, Math.min(200, JsonUtil.getInt(params, "logLimit", 50)));

        long beforeLogSeq = captureLogs ? queryCurrentLogSeq() : -1L;
        JsonObject sendRes = executor.call(() -> ClientBridge.sendCommand(cmd));
        if (!JsonUtil.getBool(sendRes, "ok", false)) {
            return sendRes;
        }

        boolean hasServer = JsonUtil.getBool(sendRes, "singleplayer", false);
        int startTick = JsonUtil.getInt(sendRes, "serverTickBefore", -1);
        int waitedTicks = 0;
        if (waitTicks > 0) {
            waitedTicks = waitForTicks(hasServer, startTick, waitTicks);
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("command", cmd);
        out.addProperty("waitTicksRequested", waitTicks);
        out.addProperty("waitedTicks", waitedTicks);
        if (captureLogs && beforeLogSeq >= 0L) {
            JsonArray delta = queryLogsSince(beforeLogSeq, logLimit);
            if (delta != null) {
                out.add("logsDelta", delta);
                out.addProperty("logsDeltaCount", delta.size());
            }
        }
        return out;
    }

    private JsonObject rpcSetState(JsonObject params) throws Exception {
        List<String> commands;
        try {
            commands = buildSetStateCommands(params);
        } catch (IllegalArgumentException e) {
            return JsonUtil.err("INVALID_PARAMS", e.getMessage());
        }
        if (commands.isEmpty()) {
            return JsonUtil.err("INVALID_PARAMS",
                    "No state parameters supplied (gameMode, time, weather, difficulty, gamerules, teleport, forceload, clearArea)");
        }
        if (isTransitionInProgress()) {
            return transitionBusyError("set_state");
        }
        int waitTicks = Math.max(0, Math.min(MAX_WAIT_TICKS, JsonUtil.getInt(params, "waitTicks", 0)));
        JsonObject sendRes = executor.call(() -> ClientBridge.sendCommands(commands));
        if (!JsonUtil.getBool(sendRes, "ok", false)) {
            return sendRes;
        }
        if (waitTicks > 0) {
            waitForTicks(
                    JsonUtil.getBool(sendRes, "singleplayer", false),
                    JsonUtil.getInt(sendRes, "serverTickBefore", -1),
                    waitTicks
            );
        }
        JsonArray executed = new JsonArray();
        for (String c : commands) {
            executed.add(c);
        }
        JsonObject out = JsonUtil.ok();
        out.addProperty("commandCount", commands.size());
        out.add("commands", executed);
        return out;
    }

    private JsonObject rpcResetArena(JsonObject params) throws Exception {
        if (params == null || !hasAllInts(params, "x0", "y0", "z0", "x1", "z1")) {
            return JsonUtil.err("INVALID_PARAMS", "x0, y0, z0, x1, and z1 integer coordinates are required");
        }
        int x0 = params.get("x0").getAsInt();
        int y0 = params.get("y0").getAsInt();
        int z0 = params.get("z0").getAsInt();
        int x1 = params.get("x1").getAsInt();
        int z1 = params.get("z1").getAsInt();
        int clearHeight = Math.max(0, Math.min(128, JsonUtil.getInt(params, "clearHeight", DEFAULT_ARENA_CLEAR_HEIGHT)));
        int subFloorDepth = Math.max(0, Math.min(16, JsonUtil.getInt(params, "subFloorDepth", 0)));
        String floorBlock = JsonUtil.getString(params, "floorBlock", "minecraft:smooth_stone").trim();
        String subFloorBlock = JsonUtil.getString(params, "subFloorBlock", null);
        String clearBlock = JsonUtil.getString(params, "clearBlock", "minecraft:air").trim();
        String borderBlock = JsonUtil.getString(params, "borderBlock", null);
        boolean teleportPlayer = JsonUtil.getBool(params, "teleportPlayer", false);
        int maxCommands = Math.max(1, JsonUtil.getInt(params, "maxCommands", DEFAULT_MAX_ARENA_COMMANDS));

        if (!SAFE_IDENTIFIER_PATTERN.matcher(floorBlock).matches()) {
            return JsonUtil.err("INVALID_PARAMS", "Invalid floorBlock: " + floorBlock);
        }
        if (!SAFE_IDENTIFIER_PATTERN.matcher(clearBlock).matches()) {
            return JsonUtil.err("INVALID_PARAMS", "Invalid clearBlock: " + clearBlock);
        }
        if (subFloorBlock != null && !subFloorBlock.isBlank()
                && !SAFE_IDENTIFIER_PATTERN.matcher(subFloorBlock.trim()).matches()) {
            return JsonUtil.err("INVALID_PARAMS", "Invalid subFloorBlock: " + subFloorBlock);
        }
        if (borderBlock != null && !borderBlock.isBlank()
                && !SAFE_IDENTIFIER_PATTERN.matcher(borderBlock.trim()).matches()) {
            return JsonUtil.err("INVALID_PARAMS", "Invalid borderBlock: " + borderBlock);
        }

        List<String> commands = planArenaFillCommands(
                x0, y0, z0, x1, z1,
                clearHeight,
                floorBlock,
                subFloorBlock != null ? subFloorBlock.trim() : null,
                subFloorDepth,
                clearBlock,
                borderBlock != null ? borderBlock.trim() : null,
                DEFAULT_FILL_BOX_VOLUME
        );
        if (teleportPlayer) {
            double cx = (Math.min(x0, x1) + Math.max(x0, x1)) * 0.5 + 0.5;
            double cz = (Math.min(z0, z1) + Math.max(z0, z1)) * 0.5 + 0.5;
            commands.add(String.format(Locale.ROOT, "tp @s %.2f %.2f %.2f", cx, (double) (y0 + 1), cz));
        }
        if (commands.size() > maxCommands) {
            return JsonUtil.err("ARENA_TOO_LARGE",
                    "Arena reset requires " + commands.size() + " commands (maxCommands=" + maxCommands + ")");
        }
        if (isTransitionInProgress()) {
            return transitionBusyError("reset_arena");
        }

        JsonObject sendRes = executor.call(() -> ClientBridge.sendCommands(commands));
        if (!JsonUtil.getBool(sendRes, "ok", false)) {
            return sendRes;
        }
        int waitTicks = Math.max(0, Math.min(MAX_WAIT_TICKS, JsonUtil.getInt(params, "waitTicks", 0)));
        if (waitTicks > 0) {
            waitForTicks(
                    JsonUtil.getBool(sendRes, "singleplayer", false),
                    JsonUtil.getInt(sendRes, "serverTickBefore", -1),
                    waitTicks
            );
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("commandCount", commands.size());
        out.addProperty("x0", Math.min(x0, x1));
        out.addProperty("x1", Math.max(x0, x1));
        out.addProperty("y0", y0);
        out.addProperty("z0", Math.min(z0, z1));
        out.addProperty("z1", Math.max(z0, z1));
        out.addProperty("clearHeight", clearHeight);
        out.addProperty("floorBlock", floorBlock);
        out.addProperty("teleported", teleportPlayer);
        return out;
    }

    private JsonObject rpcRespawn(JsonObject params) throws Exception {
        if (isTransitionInProgress()) {
            return transitionBusyError("respawn");
        }
        boolean force = JsonUtil.getBool(params, "force", false);
        JsonObject res = executor.call(() -> ClientBridge.respawnPlayer(force));
        if (JsonUtil.getBool(res, "respawned", false)) {
            publishSessionEvent("INFO", "player_respawned", res);
        }
        return res;
    }

    private JsonObject rpcDismissPause(JsonObject params) throws Exception {
        if (isTransitionInProgress()) {
            return transitionBusyError("dismiss_pause");
        }
        boolean dismissModals = JsonUtil.getBool(params, "dismissModals", true);
        boolean force = JsonUtil.getBool(params, "force", false);
        JsonObject res = executor.call(() -> ClientBridge.dismissPause(dismissModals, force));
        if (JsonUtil.getBool(res, "dismissed", false)) {
            publishSessionEvent("INFO", "pause_dismissed", res);
        }
        return res;
    }

    private void onTransitionComplete(String action, JsonObject details) {
        publishSessionEvent("INFO", action, details);
    }

    private void onTransitionFailed(String action, String errorMessage) {
        JsonObject details = new JsonObject();
        details.addProperty("failedAction", action);
        details.addProperty("error", errorMessage != null ? errorMessage : "unknown error");
        publishSessionEvent("ERROR", "transition_failed", details);
    }

    // -------------------------------------------------------------------------
    // Internal helpers (pure Java / MindContext only)
    // -------------------------------------------------------------------------

    private void publishSessionEvent(String severity, String action, JsonObject payload) {
        JsonObject evt = new JsonObject();
        evt.addProperty("action", action);
        if (payload != null) {
            for (Map.Entry<String, JsonElement> e : payload.entrySet()) {
                if (!e.getKey().equals("ok")) {
                    evt.add(e.getKey(), e.getValue().deepCopy());
                }
            }
        }
        context.publish("session", severity, evt);
    }

    private int waitForTicks(boolean hasIntegratedServer, int startTick, int waitTicks) {
        if (waitTicks <= 0 || closed.get() || executor.isShutdown()) {
            return 0;
        }
        long budgetMs = Math.min(15_000L, waitTicks * 150L + 500L);
        long deadlineNanos = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(budgetMs);
        if (hasIntegratedServer && startTick >= 0) {
            int lastTick = startTick;
            while (!closed.get() && !executor.isShutdown() && System.nanoTime() - deadlineNanos < 0L) {
                try {
                    int current = executor.call(ClientBridge::readIntegratedServerTick, 2_000L);
                    if (current >= 0) {
                        lastTick = current;
                        if (current - startTick >= waitTicks) {
                            return current - startTick;
                        }
                    } else {
                        break;
                    }
                } catch (Exception ignored) {
                    break;
                }
                if (!awaitInterruptibly(20L)) {
                    break;
                }
            }
            return Math.max(0, lastTick - startTick);
        }
        long sleepMs = Math.min(10_000L, waitTicks * 50L);
        long startedNanos = System.nanoTime();
        if (!awaitInterruptibly(sleepMs)) {
            long elapsedMs = Math.max(0L, TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startedNanos));
            return (int) Math.min(waitTicks, elapsedMs / 50L);
        }
        return waitTicks;
    }

    /**
     * Waits up to {@code ms} milliseconds, returning {@code false} immediately on controller
     * shutdown or thread interruption so shutdown never stalls on pending tick waits.
     */
    private boolean awaitInterruptibly(long ms) {
        if (ms <= 0L) {
            return !closed.get() && !executor.isShutdown();
        }
        try {
            boolean shutDownSignaled = shutdownLatch.await(ms, TimeUnit.MILLISECONDS);
            return !shutDownSignaled && !closed.get() && !executor.isShutdown();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return false;
        }
    }

    private long queryCurrentLogSeq() {
        try {
            var statsOpt = context.getRpc("logs.stats");
            if (statsOpt.isPresent()) {
                JsonObject res = statsOpt.get().handle(new JsonObject());
                if (res != null && res.has("lastSeq")) {
                    return res.get("lastSeq").getAsLong();
                }
            }
        } catch (Exception ignored) {
            // Log appender is optional.
        }
        return -1L;
    }

    private JsonArray queryLogsSince(long sinceSeq, int limit) {
        try {
            var recentOpt = context.getRpc("logs.recent");
            if (recentOpt.isPresent()) {
                JsonObject req = new JsonObject();
                req.addProperty("since", sinceSeq);
                req.addProperty("limit", limit);
                JsonObject res = recentOpt.get().handle(req);
                if (res != null) {
                    if (res.has("entries") && res.get("entries").isJsonArray()) {
                        return res.getAsJsonArray("entries");
                    }
                    if (res.has("logs") && res.get("logs").isJsonArray()) {
                        return res.getAsJsonArray("logs");
                    }
                }
            }
        } catch (Exception ignored) {
            // Log appender is optional.
        }
        return null;
    }

    private static MindMainThreadExecutor resolveExecutor(MindContext ctx) {
        return ctx.findService(MindMainThreadExecutor.class).orElseGet(MindMainThreadExecutor::new);
    }

    private static long readLastModifiedMs(Path path) {
        try {
            FileTime time = Files.getLastModifiedTime(path);
            return time != null ? time.toMillis() : 0L;
        } catch (IOException e) {
            return 0L;
        }
    }

    private static void deleteDirectoryRecursively(Path dir) throws IOException {
        if (!Files.exists(dir)) {
            return;
        }
        Files.walkFileTree(dir, new SimpleFileVisitor<>() {
            @Override
            public FileVisitResult visitFile(Path file, BasicFileAttributes attrs) throws IOException {
                Files.deleteIfExists(file);
                return FileVisitResult.CONTINUE;
            }

            @Override
            public FileVisitResult postVisitDirectory(Path d, IOException exc) throws IOException {
                if (exc != null) {
                    throw exc;
                }
                Files.deleteIfExists(d);
                return FileVisitResult.CONTINUE;
            }
        });
    }

    private static String firstNonBlank(JsonObject params, String... keys) {
        for (String key : keys) {
            String value = JsonUtil.getString(params, key, null);
            if (value != null && !value.isBlank()) {
                return value;
            }
        }
        return null;
    }

    private static boolean hasAllInts(JsonObject params, String... keys) {
        for (String key : keys) {
            if (!params.has(key) || params.get(key).isJsonNull()) {
                return false;
            }
            try {
                params.get(key).getAsInt();
            } catch (Exception e) {
                return false;
            }
        }
        return true;
    }

    private static int requireInt(JsonObject obj, String key) {
        if (!obj.has(key) || obj.get(key).isJsonNull()) {
            throw new IllegalArgumentException("Missing integer field: " + key);
        }
        return obj.get(key).getAsInt();
    }

    private static double requireDouble(JsonObject obj, String key) {
        if (!obj.has(key) || obj.get(key).isJsonNull()) {
            throw new IllegalArgumentException("Missing numeric field: " + key);
        }
        return ensureFinite(obj.get(key).getAsDouble(), key);
    }

    private static double ensureFinite(double val, String label) {
        if (!Double.isFinite(val)) {
            throw new IllegalArgumentException("Non-finite numeric value for " + label);
        }
        return val;
    }

    // -------------------------------------------------------------------------
    // Client-only bridge (MC 26.4 / NeoForge 26.4.0.32-beta javap-verified)
    // -------------------------------------------------------------------------

    private static final class ClientBridge {
        private ClientBridge() {
        }

        private static Minecraft mc() {
            Minecraft instance = Minecraft.getInstance();
            if (instance == null) {
                throw new IllegalStateException("Minecraft client instance is not available");
            }
            return instance;
        }

        static Path resolveSavesDir() {
            Minecraft mc = mc();
            LevelStorageSource source = mc.getLevelSource();
            if (source != null && source.getBaseDir() != null) {
                return source.getBaseDir();
            }
            File gameDir = mc.gameDirectory != null ? mc.gameDirectory : new File(".");
            return gameDir.toPath().resolve("saves");
        }

        static int readIntegratedServerTick() {
            IntegratedServer server = mc().getSingleplayerServer();
            return server != null ? server.getTickCount() : -1;
        }

        static JsonObject buildStatusJson() {
            Minecraft mc = mc();
            Screen screen = mc.gui != null ? mc.gui.screen() : null;
            Overlay overlay = mc.gui != null ? mc.gui.overlay() : null;
            ClientLevel level = mc.level;
            LocalPlayer player = mc.player;
            IntegratedServer singleServer = mc.getSingleplayerServer();
            ClientPacketListener connection = mc.getConnection();
            ServerData serverData = mc.getCurrentServer();
            if (serverData == null && connection != null) {
                serverData = connection.getServerData();
            }

            boolean inWorld = level != null && player != null;
            boolean hasSingleplayer = mc.hasSingleplayerServer() || singleServer != null || mc.isLocalServer();
            String state = classifyState(inWorld, hasSingleplayer, screen, connection != null);

            JsonObject out = JsonUtil.ok();
            out.addProperty("state", state);
            out.addProperty("inWorld", inWorld);
            out.addProperty("singleplayer", inWorld && hasSingleplayer);
            out.addProperty("multiplayer", inWorld && !hasSingleplayer);
            out.addProperty("overlayLoading", overlay != null);
            out.addProperty("overlayClass", overlay != null ? overlay.getClass().getSimpleName() : "");
            boolean transitioning = isTransitionInProgress();
            out.addProperty("transitionInProgress", transitioning);
            if (transitioning) {
                String current = activeTransition;
                out.addProperty("activeTransition", current != null ? current : "unknown");
                out.addProperty("transitionElapsedMs", currentTransitionElapsedMs());
            }

            if (screen != null) {
                out.addProperty("screenClass", screen.getClass().getName());
                out.addProperty("screenSimpleName", screen.getClass().getSimpleName());
                Component title = screen.getTitle();
                out.addProperty("screenTitle", title != null ? title.getString() : "");
            } else {
                out.addProperty("screenClass", "");
                out.addProperty("screenSimpleName", "");
                out.addProperty("screenTitle", "");
            }

            if (hasSingleplayer && singleServer != null && singleServer.getWorldData() != null) {
                out.addProperty("worldName", singleServer.getWorldData().getLevelName());
            } else if (serverData != null) {
                out.addProperty("serverName", serverData.name != null ? serverData.name : "");
                out.addProperty("serverAddress", serverData.ip != null ? serverData.ip : "");
            } else if (connection != null) {
                String addr = extractRemoteAddress(connection);
                if (addr != null) {
                    out.addProperty("serverAddress", addr);
                }
            }

            boolean paused = mc.isPaused() || (singleServer != null && singleServer.isPaused());
            out.addProperty("isPaused", paused);

            if (level != null) {
                out.addProperty("dimension", level.dimension().identifier().toString());
                LevelData data = level.getLevelData();
                if (data != null) {
                    out.addProperty("ticks", data.getGameTime());
                    Difficulty diff = data.getDifficulty();
                    if (diff != null) {
                        out.addProperty("difficulty", diff.getSerializedName());
                    }
                    out.addProperty("hardcore", data.isHardcore());
                    out.addProperty("difficultyLocked", data.isDifficultyLocked());
                }
                long clockTime = level.getDefaultClockTime();
                out.addProperty("dayTime", clockTime);
                out.addProperty("dayTimeOfDay", Math.floorMod(clockTime, 24_000L));

                boolean raining = level.isRaining();
                boolean thundering = level.isThundering();
                out.addProperty("weather", thundering ? "thunder" : (raining ? "rain" : "clear"));
                out.addProperty("raining", raining);
                out.addProperty("thundering", thundering);
                out.addProperty("rainLevel", level.getRainLevel(1.0f));
                out.addProperty("thunderLevel", level.getThunderLevel(1.0f));
            }

            if (singleServer != null) {
                out.addProperty("serverTicks", singleServer.getTickCount());
            }

            if (player != null) {
                BlockPos bp = player.blockPosition();
                JsonObject pos = new JsonObject();
                pos.addProperty("x", player.getX());
                pos.addProperty("y", player.getY());
                pos.addProperty("z", player.getZ());
                pos.addProperty("yaw", player.getYRot());
                pos.addProperty("pitch", player.getXRot());
                pos.addProperty("blockX", bp.getX());
                pos.addProperty("blockY", bp.getY());
                pos.addProperty("blockZ", bp.getZ());
                out.add("playerPos", pos);
                out.addProperty("playerTicks", player.tickCount);
                out.addProperty("alive", player.isAlive());
                out.addProperty("dead", player.isDeadOrDying());
                out.addProperty("health", player.getHealth());
                out.addProperty("maxHealth", player.getMaxHealth());
            }

            MultiPlayerGameMode gm = mc.gameMode;
            if (gm != null && gm.getPlayerMode() != null) {
                out.addProperty("gameMode", gm.getPlayerMode().getName());
            } else if (player != null) {
                out.addProperty("gameMode",
                        player.isSpectator() ? "spectator" : (player.isCreative() ? "creative" : "survival"));
            }

            if (connection != null) {
                out.addProperty("onlinePlayers", connection.getOnlinePlayers().size());
            }

            return out;
        }

        private static String classifyState(
                boolean inWorld,
                boolean hasSingleplayer,
                Screen screen,
                boolean hasConnection
        ) {
            if (inWorld) {
                return hasSingleplayer ? "in_world_singleplayer" : "in_world_multiplayer";
            }
            if (isTransitionInProgress()) {
                return "join_server".equals(activeTransition) ? "connecting" : "loading";
            }
            if (screen instanceof ConnectScreen) {
                return "connecting";
            }
            if (screen instanceof LevelLoadingScreen
                    || screen instanceof GenericMessageScreen
                    || screen instanceof ProgressScreen) {
                return "loading";
            }
            if (screen instanceof TitleScreen) {
                return "title_screen";
            }
            if (hasConnection) {
                return "connecting";
            }
            return "title_screen";
        }

        private static String extractRemoteAddress(ClientPacketListener listener) {
            Connection net = listener.getConnection();
            if (net == null) {
                return null;
            }
            SocketAddress remote = net.getRemoteAddress();
            return remote != null ? remote.toString() : null;
        }

        private static boolean isConnectedOrInWorld(Minecraft mc) {
            return mc.level != null
                    || mc.player != null
                    || mc.getConnection() != null
                    || mc.hasSingleplayerServer()
                    || mc.getSingleplayerServer() != null;
        }

        private static boolean performDisconnect(Minecraft mc) {
            boolean wasConnected = isConnectedOrInWorld(mc);
            if (wasConnected) {
                mc.disconnectWithProgressScreen();
            }
            if (mc.gui != null) {
                mc.gui.setScreen(new TitleScreen());
            }
            return wasConnected;
        }

        private static JsonObject checkOverlayError(Minecraft mc) {
            Overlay overlay = mc.gui != null ? mc.gui.overlay() : null;
            if (overlay == null) {
                return null;
            }
            String overlayName = overlay.getClass().getSimpleName();
            JsonObject err = JsonUtil.err(
                    "LOADING_RESOURCES",
                    "Resource reload overlay is active (" + overlayName + "); wait for reload to finish before world transition"
            );
            err.addProperty("overlay", overlayName);
            return err;
        }

        private static void restoreTitleOnFailure(Minecraft mc) {
            if (mc.gui != null && mc.level == null) {
                mc.gui.setScreen(new TitleScreen());
            }
        }

        static JsonObject precheckDisconnect() {
            Minecraft mc = mc();
            JsonObject overlayErr = checkOverlayError(mc);
            if (overlayErr != null) {
                return overlayErr;
            }
            JsonObject out = JsonUtil.ok();
            out.addProperty("wasConnected", isConnectedOrInWorld(mc));
            return out;
        }

        static void scheduleDisconnect(
                long transitionToken,
                BiConsumer<String, JsonObject> onComplete,
                BiConsumer<String, String> onFailure
        ) {
            Minecraft mc = mc();
            mc.execute(() -> {
                try {
                    boolean wasConnected = performDisconnect(mc);
                    JsonObject details = new JsonObject();
                    details.addProperty("wasConnected", wasConnected);
                    details.addProperty("state", "title_screen");
                    onComplete.accept("world_disconnected", details);
                } catch (Throwable t) {
                    restoreTitleOnFailure(mc);
                    onFailure.accept("disconnect", t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName());
                } finally {
                    clearTransition(transitionToken);
                }
            });
        }

        static JsonObject precheckOpenWorld(String worldName) {
            Minecraft mc = mc();
            JsonObject overlayErr = checkOverlayError(mc);
            if (overlayErr != null) {
                return overlayErr;
            }
            LevelStorageSource source = mc.getLevelSource();
            if (source == null) {
                return JsonUtil.err("NO_LEVEL_SOURCE", "LevelStorageSource is unavailable");
            }
            Path savesDir = source.getBaseDir().toAbsolutePath().normalize();
            Path target = savesDir.resolve(worldName).normalize();
            if (!target.startsWith(savesDir) || target.equals(savesDir)) {
                return JsonUtil.err("INVALID_WORLD_NAME", "Resolved path escapes saves directory");
            }
            if (!Files.isDirectory(target) || !Files.isRegularFile(target.resolve("level.dat"))) {
                if (!source.levelExists(worldName)) {
                    return JsonUtil.err("WORLD_NOT_FOUND", "Save not found: " + worldName);
                }
            }
            return JsonUtil.ok();
        }

        static void scheduleOpenWorld(
                long transitionToken,
                String worldName,
                boolean disconnectFirst,
                BiConsumer<String, JsonObject> onComplete,
                BiConsumer<String, String> onFailure
        ) {
            Minecraft mc = mc();
            mc.execute(() -> {
                try {
                    JsonObject overlayErr = checkOverlayError(mc);
                    if (overlayErr != null) {
                        onFailure.accept("open", overlayErr.get("error").getAsString());
                        return;
                    }
                    boolean disconnected = false;
                    if (disconnectFirst && isConnectedOrInWorld(mc)) {
                        disconnected = performDisconnect(mc);
                    }
                    WorldOpenFlows flows = mc.createWorldOpenFlows();
                    flows.openWorld(worldName, () -> {
                        if (mc.gui != null) {
                            mc.gui.setScreen(new TitleScreen());
                        }
                    });
                    JsonObject details = new JsonObject();
                    details.addProperty("world", worldName);
                    details.addProperty("disconnectedPrevious", disconnected);
                    onComplete.accept("world_open_dispatched", details);
                } catch (Throwable t) {
                    restoreTitleOnFailure(mc);
                    onFailure.accept("open", t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName());
                } finally {
                    clearTransition(transitionToken);
                }
            });
        }

        static JsonObject precheckCreateFlatWorld(String folderName, boolean overwrite, String seedRaw) {
            Minecraft mc = mc();
            JsonObject overlayErr = checkOverlayError(mc);
            if (overlayErr != null) {
                return overlayErr;
            }
            LevelStorageSource source = mc.getLevelSource();
            if (source == null) {
                return JsonUtil.err("NO_LEVEL_SOURCE", "LevelStorageSource is unavailable");
            }
            Path savesDir = source.getBaseDir().toAbsolutePath().normalize();
            Path target = savesDir.resolve(folderName).normalize();
            if (!target.startsWith(savesDir) || target.equals(savesDir)) {
                return JsonUtil.err("INVALID_WORLD_NAME", "Resolved path escapes saves directory");
            }
            if (Files.exists(target) && !overwrite) {
                return JsonUtil.err("WORLD_EXISTS",
                        "Save already exists: " + folderName + " (pass overwrite=true to replace)");
            }
            long seed;
            if (seedRaw == null || seedRaw.isBlank()) {
                seed = WorldOptions.randomSeed();
            } else {
                OptionalLong parsed = WorldOptions.parseSeed(seedRaw);
                seed = parsed.isPresent() ? parsed.getAsLong() : seedRaw.hashCode();
            }
            JsonObject out = JsonUtil.ok();
            out.addProperty("seed", seed);
            return out;
        }

        static void scheduleCreateFlatWorld(
                long transitionToken,
                String folderName,
                String displayName,
                String gameModeStr,
                String difficultyStr,
                boolean hardcore,
                boolean difficultyLocked,
                boolean allowCommands,
                long seed,
                boolean generateStructures,
                boolean bonusChest,
                String presetStr,
                boolean overwrite,
                boolean disconnectFirst,
                BiConsumer<String, JsonObject> onComplete,
                BiConsumer<String, String> onFailure
        ) {
            Minecraft mc = mc();
            mc.execute(() -> {
                try {
                    JsonObject overlayErr = checkOverlayError(mc);
                    if (overlayErr != null) {
                        onFailure.accept("create_flat", overlayErr.get("error").getAsString());
                        return;
                    }
                    LevelStorageSource source = mc.getLevelSource();
                    if (source == null) {
                        onFailure.accept("create_flat", "LevelStorageSource is unavailable");
                        return;
                    }
                    Path savesDir = source.getBaseDir().toAbsolutePath().normalize();
                    Path target = savesDir.resolve(folderName).normalize();
                    if (!target.startsWith(savesDir) || target.equals(savesDir)) {
                        onFailure.accept("create_flat", "Resolved path escapes saves directory");
                        return;
                    }

                    boolean disconnected = false;
                    if (disconnectFirst && isConnectedOrInWorld(mc)) {
                        disconnected = performDisconnect(mc);
                    }

                    if (Files.exists(target) && overwrite) {
                        deleteDirectoryRecursively(target);
                    }

                    GameType gameType = GameType.byName(gameModeStr, GameType.CREATIVE);
                    Difficulty difficulty = Difficulty.byName(difficultyStr);
                    if (difficulty == null) {
                        difficulty = Difficulty.PEACEFUL;
                    }
                    LevelSettings.DifficultySettings diffSettings =
                            new LevelSettings.DifficultySettings(difficulty, hardcore, difficultyLocked);
                    LevelSettings settings = new LevelSettings(
                            displayName,
                            gameType,
                            diffSettings,
                            allowCommands,
                            WorldDataConfiguration.DEFAULT
                    );
                    WorldOptions worldOptions = new WorldOptions(seed, generateStructures, bonusChest);
                    ResourceKey<WorldPreset> presetKey = resolvePresetKey(presetStr);
                    Function<HolderLookup.Provider, WorldDimensions> dimsProvider = provider ->
                            provider.lookupOrThrow(Registries.WORLD_PRESET)
                                    .getOrThrow(presetKey)
                                    .value()
                                    .createWorldDimensions();

                    WorldOpenFlows flows = mc.createWorldOpenFlows();
                    flows.createFreshLevel(
                            folderName,
                            settings,
                            worldOptions,
                            dimsProvider,
                            new TitleScreen()
                    );

                    JsonObject details = new JsonObject();
                    details.addProperty("world", folderName);
                    details.addProperty("displayName", displayName);
                    details.addProperty("preset", presetStr);
                    details.addProperty("disconnectedPrevious", disconnected);
                    onComplete.accept("world_create_dispatched", details);
                } catch (Throwable t) {
                    restoreTitleOnFailure(mc);
                    onFailure.accept("create_flat",
                            t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName());
                } finally {
                    clearTransition(transitionToken);
                }
            });
        }

        private static ResourceKey<WorldPreset> resolvePresetKey(String presetStr) {
            return switch (presetStr) {
                case "flat_all_dimensions" -> WorldPresets.FLAT_ALL_DIMENSIONS;
                case "normal" -> WorldPresets.NORMAL;
                case "large_biomes" -> WorldPresets.LARGE_BIOMES;
                case "amplified" -> WorldPresets.AMPLIFIED;
                case "single_biome_surface" -> WorldPresets.SINGLE_BIOME_SURFACE;
                case "debug" -> WorldPresets.DEBUG;
                default -> WorldPresets.FLAT;
            };
        }

        static JsonObject precheckJoinServer(String address) {
            Minecraft mc = mc();
            JsonObject overlayErr = checkOverlayError(mc);
            if (overlayErr != null) {
                return overlayErr;
            }
            if (!ServerAddress.isValidAddress(address)) {
                return JsonUtil.err("INVALID_ADDRESS", "Invalid server address: " + address);
            }
            ServerAddress parsed = ServerAddress.parseString(address);
            JsonObject out = JsonUtil.ok();
            out.addProperty("address", parsed.getHost() + ":" + parsed.getPort());
            out.addProperty("host", parsed.getHost());
            out.addProperty("port", parsed.getPort());
            return out;
        }

        static void scheduleJoinServer(
                long transitionToken,
                String address,
                String serverName,
                boolean lan,
                boolean disconnectFirst,
                BiConsumer<String, JsonObject> onComplete,
                BiConsumer<String, String> onFailure
        ) {
            Minecraft mc = mc();
            mc.execute(() -> {
                try {
                    JsonObject overlayErr = checkOverlayError(mc);
                    if (overlayErr != null) {
                        onFailure.accept("join_server", overlayErr.get("error").getAsString());
                        return;
                    }
                    if (!ServerAddress.isValidAddress(address)) {
                        onFailure.accept("join_server", "Invalid server address: " + address);
                        return;
                    }
                    ServerAddress parsed = ServerAddress.parseString(address);
                    boolean disconnected = false;
                    if (disconnectFirst && isConnectedOrInWorld(mc)) {
                        disconnected = performDisconnect(mc);
                    }
                    String normalizedAddress = parsed.getHost() + ":" + parsed.getPort();
                    ServerData serverData = new ServerData(
                            serverName != null && !serverName.isBlank() ? serverName : normalizedAddress,
                            normalizedAddress,
                            lan ? ServerData.Type.LAN : ServerData.Type.OTHER
                    );
                    Screen parent = new TitleScreen();
                    ConnectScreen.startConnecting(parent, mc, parsed, serverData, false, null);

                    JsonObject details = new JsonObject();
                    details.addProperty("address", normalizedAddress);
                    details.addProperty("disconnectedPrevious", disconnected);
                    onComplete.accept("server_connect_dispatched", details);
                } catch (Throwable t) {
                    restoreTitleOnFailure(mc);
                    onFailure.accept("join_server",
                            t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName());
                } finally {
                    clearTransition(transitionToken);
                }
            });
        }

        static JsonObject sendCommand(String cmd) {
            Minecraft mc = mc();
            LocalPlayer player = mc.player;
            if (player == null || player.connection == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not connected to a world");
            }
            IntegratedServer server = mc.getSingleplayerServer();
            int tickBefore = server != null ? server.getTickCount() : -1;
            player.connection.sendCommand(cmd);

            JsonObject out = JsonUtil.ok();
            out.addProperty("singleplayer", server != null);
            out.addProperty("serverTickBefore", tickBefore);
            return out;
        }

        static JsonObject sendCommands(List<String> commands) {
            Minecraft mc = mc();
            LocalPlayer player = mc.player;
            if (player == null || player.connection == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not connected to a world");
            }
            IntegratedServer server = mc.getSingleplayerServer();
            int tickBefore = server != null ? server.getTickCount() : -1;
            for (String cmd : commands) {
                player.connection.sendCommand(cmd);
            }

            JsonObject out = JsonUtil.ok();
            out.addProperty("singleplayer", server != null);
            out.addProperty("serverTickBefore", tickBefore);
            out.addProperty("sent", commands.size());
            return out;
        }

        static JsonObject respawnPlayer(boolean force) {
            Minecraft mc = mc();
            LocalPlayer player = mc.player;
            if (player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
            }
            Screen screen = mc.gui != null ? mc.gui.screen() : null;
            boolean wasDead = player.isDeadOrDying() || player.getHealth() <= 0.0f || screen instanceof DeathScreen;
            if (!wasDead && !force) {
                JsonObject out = JsonUtil.ok();
                out.addProperty("respawned", false);
                out.addProperty("wasDead", false);
                out.addProperty("health", player.getHealth());
                return out;
            }
            player.respawn();
            JsonObject out = JsonUtil.ok();
            out.addProperty("respawned", true);
            out.addProperty("wasDead", wasDead);
            out.addProperty("health", player.getHealth());
            return out;
        }

        static JsonObject dismissPause(boolean dismissModals, boolean force) {
            Minecraft mc = mc();
            if (mc.gui == null) {
                return JsonUtil.err("NO_GUI", "Minecraft GUI is unavailable");
            }
            Screen screen = mc.gui.screen();
            if (screen == null) {
                JsonObject out = JsonUtil.ok();
                out.addProperty("dismissed", false);
                out.addProperty("reason", "no_screen");
                out.addProperty("isPaused", mc.isPaused());
                return out;
            }

            String screenName = screen.getClass().getSimpleName();
            if (screen instanceof DeathScreen && !force) {
                JsonObject out = JsonUtil.ok();
                out.addProperty("dismissed", false);
                out.addProperty("screen", screenName);
                out.addProperty("reason", "death_screen_use_respawn");
                return out;
            }
            if ((screen instanceof TitleScreen
                    || screen instanceof ConnectScreen
                    || screen instanceof LevelLoadingScreen
                    || screen instanceof ProgressScreen
                    || screen instanceof GenericMessageScreen
                    || screen instanceof DisconnectedScreen) && !force) {
                JsonObject out = JsonUtil.ok();
                out.addProperty("dismissed", false);
                out.addProperty("screen", screenName);
                out.addProperty("reason", "protected_screen");
                return out;
            }

            boolean isPause = screen instanceof PauseScreen || screen.isPauseScreen();
            if (isPause) {
                mc.gui.setScreen(null);
                JsonObject out = JsonUtil.ok();
                out.addProperty("dismissed", true);
                out.addProperty("screen", screenName);
                out.addProperty("kind", "pause");
                out.addProperty("isPaused", mc.isPaused());
                return out;
            }

            if (dismissModals && (screen.shouldCloseOnEsc() || force)) {
                if (screen instanceof AbstractContainerScreen<?>) {
                    screen.onClose();
                } else {
                    mc.gui.setScreen(null);
                }
                JsonObject out = JsonUtil.ok();
                out.addProperty("dismissed", true);
                out.addProperty("screen", screenName);
                out.addProperty("kind", "modal");
                out.addProperty("isPaused", mc.isPaused());
                return out;
            }

            JsonObject out = JsonUtil.ok();
            out.addProperty("dismissed", false);
            out.addProperty("screen", screenName);
            out.addProperty("reason", "not_dismissable");
            out.addProperty("isPaused", mc.isPaused());
            return out;
        }
    }
}
