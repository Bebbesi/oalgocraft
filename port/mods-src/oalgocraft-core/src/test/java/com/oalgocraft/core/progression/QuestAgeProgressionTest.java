package com.oalgocraft.core.progression;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class QuestAgeProgressionTest {
    @AfterEach
    void resetCache() {
        QuestAgeProgression.resetCacheForTest();
    }

    @Test
    void parseUnlockMapParsesValidHexIdsAndSkipsInvalidEntries() {
        String raw = """
                {
                  "1": "0000000000000001",
                  "2": "4A3B2C1D0E0F1234",
                  "16": "ffffffffffffffff",
                  "17": "0000000000000099",
                  "bad_age": "1234",
                  "3": "not-hex"
                }
                """;
        Map<Long, Integer> parsed = QuestAgeProgression.parseUnlockMap(raw);
        assertEquals(2, parsed.size());
        assertEquals(2, parsed.get(Long.parseUnsignedLong("4A3B2C1D0E0F1234", 16)));
        assertEquals(16, parsed.get(-1L));
        assertFalse(parsed.containsValue(1));
        assertFalse(parsed.containsValue(17));
        assertFalse(parsed.containsValue(3));
    }

    @Test
    void readUnlockMapThrottlesMissingAndSkipsUnchangedMtime(@TempDir Path tempDir) throws Exception {
        QuestAgeProgression.resetCacheForTest();
        Path file = tempDir.resolve("age_unlock_quests.json");
        long t0 = 1_000_000L;

        // Missing file does not reload; creating it inside the reload window is throttled.
        assertFalse(QuestAgeProgression.readUnlockMap(file, false, t0));
        assertTrue(QuestAgeProgression.cachedUnlockMap().isEmpty());

        Files.writeString(file, "{\"2\": \"000000000000000a\"}");
        Files.setLastModifiedTime(file, FileTime.fromMillis(t0 + 100L));
        assertFalse(QuestAgeProgression.readUnlockMap(file, false, t0 + 1_000L),
                "Recheck inside reload interval should be throttled even when map is empty");

        // After interval elapses, new file is loaded.
        long t1 = t0 + QuestAgeProgression.RELOAD_INTERVAL_MILLIS + 1L;
        assertTrue(QuestAgeProgression.readUnlockMap(file, false, t1));
        assertEquals(Map.of(0xAL, 2), QuestAgeProgression.cachedUnlockMap());

        // After another interval with unchanged mtime and size, file is not re-read.
        long t2 = t1 + QuestAgeProgression.RELOAD_INTERVAL_MILLIS + 1L;
        assertFalse(QuestAgeProgression.readUnlockMap(file, false, t2),
                "Unchanged mtime and size should skip re-reading disk");

        // Updating mtime triggers reload after interval.
        Files.writeString(file, "{\"3\": \"000000000000000b\"}");
        Files.setLastModifiedTime(file, FileTime.fromMillis(t2 + 5_000L));
        long t3 = t2 + QuestAgeProgression.RELOAD_INTERVAL_MILLIS + 1L;
        assertTrue(QuestAgeProgression.readUnlockMap(file, false, t3));
        assertEquals(Map.of(0xBL, 3), QuestAgeProgression.cachedUnlockMap());

        // Transient corrupt/truncated JSON preserves the last valid unlock map and skips re-read until modified.
        Files.writeString(file, "{ truncated");
        FileTime corruptTime = FileTime.fromMillis(t3 + 5_000L);
        Files.setLastModifiedTime(file, corruptTime);
        long t4 = t3 + QuestAgeProgression.RELOAD_INTERVAL_MILLIS + 1L;
        assertFalse(QuestAgeProgression.readUnlockMap(file, false, t4));
        assertEquals(Map.of(0xBL, 3), QuestAgeProgression.cachedUnlockMap(),
                "Transient reload failure must preserve previous valid unlock map");

        // Same corrupt mtime+size is backed off on the next interval (no repeated parse/ERROR spam).
        long t4b = t4 + QuestAgeProgression.RELOAD_INTERVAL_MILLIS + 1L;
        assertFalse(QuestAgeProgression.readUnlockMap(file, false, t4b));
        assertEquals(Map.of(0xBL, 3), QuestAgeProgression.cachedUnlockMap());

        // Once repaired, the next interval reloads the new map cleanly.
        Files.writeString(file, "{\"4\": \"000000000000000c\"}");
        Files.setLastModifiedTime(file, FileTime.fromMillis(t4b + 5_000L));
        long t5 = t4b + QuestAgeProgression.RELOAD_INTERVAL_MILLIS + 1L;
        assertTrue(QuestAgeProgression.readUnlockMap(file, false, t5));
        assertEquals(Map.of(0xCL, 4), QuestAgeProgression.cachedUnlockMap());
    }

    @Test
    void handleQuestProgressSkipsClientSideAndUnloadedTeamsManager(@TempDir Path tempDir) throws Exception {
        Path file = tempDir.resolve("age_unlock_quests.json");
        Files.writeString(file, "{\"2\": \"000000000000000a\"}");
        assertTrue(QuestAgeProgression.readUnlockMap(file, true, System.currentTimeMillis()));

        AtomicInteger teamOnlineCalls = new AtomicInteger();
        AtomicInteger progressOnlineCalls = new AtomicInteger();

        // 1. Client-side multiplayer: ServerQuestFile.exists() == false -> never queries teamData.
        QuestAgeProgression.FtbHandles clientHandles =
                buildStubHandles(false, false, false, teamOnlineCalls, progressOnlineCalls);
        QuestAgeProgression.handleQuestProgress(clientHandles, new Object());
        assertEquals(0, teamOnlineCalls.get());
        assertEquals(0, progressOnlineCalls.get());

        // 2. Client-side event in integrated SP: ServerQuestFile.exists() == true,
        //    but teamData.getFile().isServerSide() == false -> never queries teamData or progressData.
        QuestAgeProgression.FtbHandles spClientEventHandles =
                buildStubHandles(true, false, true, teamOnlineCalls, progressOnlineCalls);
        QuestAgeProgression.handleQuestProgress(spClientEventHandles, new Object());
        assertEquals(0, teamOnlineCalls.get());
        assertEquals(0, progressOnlineCalls.get());

        // 3. Server-side quest file, but FTBTeamsAPI.isManagerLoaded() == false -> skips
        //    teamData.getOnlineMembers() (preventing NPE in FTBTeamsAPIImpl.getManager()),
        //    falling back safely to progressData.onlineMembers().
        QuestAgeProgression.FtbHandles unloadedTeamsHandles =
                buildStubHandles(true, true, false, teamOnlineCalls, progressOnlineCalls);
        QuestAgeProgression.handleQuestProgress(unloadedTeamsHandles, new Object());
        assertEquals(0, teamOnlineCalls.get());
        assertEquals(1, progressOnlineCalls.get());

        // 4. Logical server with FTB Teams manager loaded -> queries teamData.getOnlineMembers().
        QuestAgeProgression.FtbHandles serverHandles =
                buildStubHandles(true, true, true, teamOnlineCalls, progressOnlineCalls);
        QuestAgeProgression.handleQuestProgress(serverHandles, new Object());
        assertEquals(1, teamOnlineCalls.get());
        assertEquals(1, progressOnlineCalls.get());
    }

    private static QuestAgeProgression.FtbHandles buildStubHandles(
            boolean serverQuestFileExists,
            boolean questFileIsServerSide,
            boolean teamsManagerLoaded,
            AtomicInteger teamOnlineCalls,
            AtomicInteger progressOnlineCalls
    ) throws Exception {
        MethodHandles.Lookup lookup = MethodHandles.lookup();
        Object token = new Object();

        MethodHandle identity1 = MethodHandles.identity(Object.class);
        MethodHandle constCompleted = MethodHandles.dropArguments(
                MethodHandles.constant(Object.class, "COMPLETED"), 0, Object.class);
        MethodHandle constQuestId = MethodHandles.dropArguments(
                MethodHandles.constant(long.class, 0xAL), 0, Object.class);
        MethodHandle constServerExists = MethodHandles.constant(boolean.class, serverQuestFileExists);
        MethodHandle constIsServerSide = MethodHandles.dropArguments(
                MethodHandles.constant(boolean.class, questFileIsServerSide), 0, Object.class);
        MethodHandle constTeamsApi = MethodHandles.constant(Object.class, token);
        MethodHandle constTeamsLoaded = MethodHandles.dropArguments(
                MethodHandles.constant(boolean.class, teamsManagerLoaded), 0, Object.class);

        MethodHandle teamOnline = lookup.findStatic(
                QuestAgeProgressionTest.class,
                "recordOnlineMembers",
                MethodType.methodType(Object.class, AtomicInteger.class, Object.class)
        ).bindTo(teamOnlineCalls);
        MethodHandle progressOnline = lookup.findStatic(
                QuestAgeProgressionTest.class,
                "recordOnlineMembers",
                MethodType.methodType(Object.class, AtomicInteger.class, Object.class)
        ).bindTo(progressOnlineCalls);

        return new QuestAgeProgression.FtbHandles(
                null,
                identity1,
                constCompleted,
                identity1,
                identity1,
                identity1,
                progressOnline,
                constQuestId,
                constServerExists,
                null,
                null,
                null,
                constIsServerSide,
                identity1,
                null,
                teamOnline,
                constTeamsApi,
                constTeamsLoaded,
                null,
                null,
                null
        );
    }

    private static Object recordOnlineMembers(AtomicInteger counter, Object ignored) {
        counter.incrementAndGet();
        // Return a non-ServerPlayer entry so the loop executes without requiring a live ServerPlayer.
        return List.of("not-a-server-player");
    }
}
