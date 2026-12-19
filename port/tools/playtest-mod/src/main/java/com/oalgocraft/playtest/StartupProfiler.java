package com.oalgocraft.playtest;

import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.server.packs.resources.ProfiledReloadInstance;

/**
 * Records slow startup, tag-load, registry-load, resource-reload, and login timings when
 * {@code -Doalgocraft.profileStartup=true} is enabled.
 */
public final class StartupProfiler {
    private static final AtomicInteger RELOAD_SEQ = new AtomicInteger();
    private static final AtomicInteger TAG_LOAD_COUNT = new AtomicInteger();
    private static final AtomicLong TAG_LOAD_MS = new AtomicLong();
    private static final AtomicInteger REGISTRY_LOAD_COUNT = new AtomicInteger();
    private static final AtomicLong REGISTRY_LOAD_MS = new AtomicLong();
    private static final Map<UUID, Long> LOGIN_START_NANOS = new ConcurrentHashMap<>();

    private StartupProfiler() {
    }

    public static long minMs() {
        return PlaytestConfig.PROFILE_MIN_MS;
    }

    public static int nextReloadId(int listenerCount) {
        int id = RELOAD_SEQ.incrementAndGet();
        PlaytestLogger.get().profileLine("reload_start id=" + id + " listeners=" + listenerCount);
        return id;
    }

    public static void recordReloadDone(int id, long elapsedNanos) {
        long ms = TimeUnit.NANOSECONDS.toMillis(Math.max(0L, elapsedNanos));
        PlaytestLogger.get().profileLine("reload_done id=" + id + " wall_ms=" + ms);
        if (id == 1 || id == 2) {
            PlaytestLogger.get().profileLine(formatReloadSummary(id));
        }
    }

    static String formatReloadSummary(int id) {
        return "SUMMARY reload_id=" + id
                + " tag_load_count=" + TAG_LOAD_COUNT.get()
                + " tag_load_ms=" + TAG_LOAD_MS.get()
                + " registry_load_count=" + REGISTRY_LOAD_COUNT.get()
                + " registry_load_ms=" + REGISTRY_LOAD_MS.get();
    }

    public static void recordSlow(String stage, String name, long elapsedNanos) {
        long ms = TimeUnit.NANOSECONDS.toMillis(Math.max(0L, elapsedNanos));
        if ("tag_load".equals(stage)) {
            TAG_LOAD_COUNT.incrementAndGet();
            TAG_LOAD_MS.addAndGet(ms);
        } else if ("registry_load".equals(stage)) {
            REGISTRY_LOAD_COUNT.incrementAndGet();
            REGISTRY_LOAD_MS.addAndGet(ms);
        }
        if (ms >= minMs()) {
            PlaytestLogger.get().profileLine(stage + " name=" + name + " ms=" + ms);
        }
    }

    public static void recordAlways(String stage, String name, long elapsedNanos) {
        long ms = TimeUnit.NANOSECONDS.toMillis(Math.max(0L, elapsedNanos));
        PlaytestLogger.get().profileLine(stage + " name=" + name + " ms=" + ms);
    }

    public static void recordProfiledStates(List<ProfiledReloadInstance.State> states) {
        if (states == null || states.isEmpty()) {
            return;
        }
        long threshold = minMs();
        List<ProfiledReloadInstance.State> sorted = states.stream()
                .sorted(Comparator.comparingLong(StartupProfiler::totalNanos).reversed())
                .toList();
        int logged = 0;
        for (ProfiledReloadInstance.State s : sorted) {
            long prepMs = TimeUnit.NANOSECONDS.toMillis(s.preparationNanos().get());
            long applyMs = TimeUnit.NANOSECONDS.toMillis(s.reloadNanos().get());
            long totalMs = prepMs + applyMs;
            if (totalMs >= threshold) {
                PlaytestLogger.get().profileLine(
                        "reload_listener name=" + s.name()
                                + " total_ms=" + totalMs
                                + " prepare_ms=" + prepMs
                                + " prepare_tasks=" + s.preparationCount().get()
                                + " apply_ms=" + applyMs
                                + " apply_tasks=" + s.reloadCount().get()
                );
                logged++;
            }
        }
        PlaytestLogger.get().profileLine(
                "reload_summary total_listeners=" + states.size() + " over_threshold=" + logged + " min_ms=" + threshold
        );
    }

    private static long totalNanos(ProfiledReloadInstance.State s) {
        return s.preparationNanos().get() + s.reloadNanos().get();
    }

    public static void onLoginEventHighest(UUID playerId) {
        if (playerId != null) {
            LOGIN_START_NANOS.put(playerId, System.nanoTime());
        }
    }

    public static void onLoginEventLowest(UUID playerId, String playerName) {
        if (playerId == null) {
            return;
        }
        Long start = LOGIN_START_NANOS.remove(playerId);
        if (start != null) {
            recordSlow("player_logged_in_event", playerName != null ? playerName : playerId.toString(), System.nanoTime() - start);
        }
    }
}
