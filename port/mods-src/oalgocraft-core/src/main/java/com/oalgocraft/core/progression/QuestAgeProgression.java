package com.oalgocraft.core.progression;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.core.OalgoCraft;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.neoforged.bus.api.Event;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.fml.ModList;
import net.neoforged.fml.loading.FMLPaths;
import net.neoforged.neoforge.common.NeoForge;

import java.io.IOException;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.Collection;
import java.util.HashMap;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Bridges FTB Quests 26.4 team completion into the server-authoritative player Age.
 *
 * <p>Uses cached reflection handles guarded by {@link ModList} so standalone Gradle builds succeed
 * without requiring FTB Quests / FTB Teams jars on the compile classpath, while executing at
 * full native speed with zero per-call class lookups when the mods are loaded at runtime.
 */
public final class QuestAgeProgression {
    static final long RELOAD_INTERVAL_MILLIS = 30_000L;
    private static final AtomicBoolean LISTENER_REGISTERED = new AtomicBoolean(false);
    private static volatile Map<Long, Integer> ageByQuestId = Map.of();
    private static volatile boolean initialized;
    private static volatile long lastLoadMillis;
    private static volatile long lastFileMillis = Long.MIN_VALUE;
    private static volatile long lastFileSize = -1L;
    private static volatile long lastFailedMillis = Long.MIN_VALUE;
    private static volatile long lastFailedSize = -1L;
    private static volatile boolean lastMissing;
    private static volatile Object completedTypeToken;
    private static volatile FtbHandles ftbHandles;

    private static Path unlocksFile() {
        return FMLPaths.CONFIGDIR.get().resolve("oalgocraft").resolve("age_unlock_quests.json");
    }

    record FtbHandles(
            Class<? extends Event> questProgressEventClass,
            MethodHandle getEventData,
            MethodHandle dataType,
            MethodHandle dataProgressData,
            MethodHandle progressObject,
            MethodHandle progressTeamData,
            MethodHandle progressOnlineMembers,
            MethodHandle questObjectId,
            MethodHandle serverQuestFileExists,
            MethodHandle serverQuestFileInstance,
            MethodHandle questFileGetQuest,
            MethodHandle questFileGetTeamData,
            MethodHandle questFileIsServerSide,
            MethodHandle teamDataGetFile,
            MethodHandle teamDataIsCompleted,
            MethodHandle teamDataOnlineMembers,
            MethodHandle teamsApi,
            MethodHandle teamsIsManagerLoaded,
            MethodHandle teamsGetManager,
            MethodHandle teamManagerGetTeamForPlayer,
            MethodHandle teamOnlineMembers
    ) {
        static FtbHandles resolve() throws ReflectiveOperationException {
            MethodHandles.Lookup lookup = MethodHandles.publicLookup();
            MethodType obj0 = MethodType.methodType(Object.class);
            MethodType bool0 = MethodType.methodType(boolean.class);
            MethodType obj1 = MethodType.methodType(Object.class, Object.class);
            MethodType bool1 = MethodType.methodType(boolean.class, Object.class);
            MethodType obj2 = MethodType.methodType(Object.class, Object.class, Object.class);
            MethodType bool2 = MethodType.methodType(boolean.class, Object.class, Object.class);

            @SuppressWarnings("unchecked")
            Class<? extends Event> qpClass = (Class<? extends Event>)
                    Class.forName("dev.ftb.mods.ftbquests.api.neoforge.FTBQuestsEvent$QuestProgress");
            Class<?> baseEventClass = Class.forName("dev.ftb.mods.ftblibrary.api.neoforge.BaseEventWithData");
            Class<?> dataClass = Class.forName("dev.ftb.mods.ftbquests.api.event.progress.QuestProgressEvent$Data");
            Class<?> progressDataClass = Class.forName("dev.ftb.mods.ftbquests.api.event.progress.ProgressEventData");
            Class<?> questObjectBaseClass = Class.forName("dev.ftb.mods.ftbquests.quest.QuestObjectBase");
            Class<?> questObjectClass = Class.forName("dev.ftb.mods.ftbquests.quest.QuestObject");
            Class<?> serverQuestFileClass = Class.forName("dev.ftb.mods.ftbquests.quest.ServerQuestFile");
            Class<?> baseQuestFileClass = Class.forName("dev.ftb.mods.ftbquests.quest.BaseQuestFile");
            Class<?> teamDataClass = Class.forName("dev.ftb.mods.ftbquests.quest.TeamData");

            MethodHandle teamsApi = null;
            MethodHandle teamsIsManagerLoaded = null;
            MethodHandle teamsGetManager = null;
            MethodHandle teamManagerGetTeamForPlayer = null;
            MethodHandle teamOnlineMembers = null;
            ModList modList = ModList.get();
            if (modList != null && modList.isLoaded("ftbteams")) {
                Class<?> ftbTeamsApiClass = Class.forName("dev.ftb.mods.ftbteams.api.FTBTeamsAPI");
                Class<?> ftbTeamsApiIface = Class.forName("dev.ftb.mods.ftbteams.api.FTBTeamsAPI$API");
                Class<?> teamManagerClass = Class.forName("dev.ftb.mods.ftbteams.api.TeamManager");
                Class<?> teamClass = Class.forName("dev.ftb.mods.ftbteams.api.Team");
                teamsApi = lookup.unreflect(ftbTeamsApiClass.getMethod("api")).asType(obj0);
                teamsIsManagerLoaded = lookup.unreflect(ftbTeamsApiIface.getMethod("isManagerLoaded")).asType(bool1);
                teamsGetManager = lookup.unreflect(ftbTeamsApiIface.getMethod("getManager")).asType(obj1);
                teamManagerGetTeamForPlayer = lookup.unreflect(teamManagerClass.getMethod("getTeamForPlayer", ServerPlayer.class))
                        .asType(MethodType.methodType(Object.class, Object.class, ServerPlayer.class));
                teamOnlineMembers = lookup.unreflect(teamClass.getMethod("getOnlineMembers")).asType(obj1);
            }

            return new FtbHandles(
                    qpClass,
                    lookup.unreflect(baseEventClass.getMethod("getEventData")).asType(obj1),
                    lookup.unreflect(dataClass.getMethod("type")).asType(obj1),
                    lookup.unreflect(dataClass.getMethod("progressData")).asType(obj1),
                    lookup.unreflect(progressDataClass.getMethod("object")).asType(obj1),
                    lookup.unreflect(progressDataClass.getMethod("teamData")).asType(obj1),
                    lookup.unreflect(progressDataClass.getMethod("onlineMembers")).asType(obj1),
                    lookup.unreflect(questObjectBaseClass.getMethod("getId"))
                            .asType(MethodType.methodType(long.class, Object.class)),
                    lookup.unreflect(serverQuestFileClass.getMethod("exists")).asType(bool0),
                    lookup.unreflect(serverQuestFileClass.getMethod("getInstance")).asType(obj0),
                    lookup.unreflect(baseQuestFileClass.getMethod("getQuest", long.class))
                            .asType(MethodType.methodType(Object.class, Object.class, long.class)),
                    lookup.unreflect(baseQuestFileClass.getMethod("getTeamData", Player.class))
                            .asType(MethodType.methodType(Object.class, Object.class, Player.class)),
                    lookup.unreflect(baseQuestFileClass.getMethod("isServerSide")).asType(bool1),
                    lookup.unreflect(teamDataClass.getMethod("getFile")).asType(obj1),
                    lookup.unreflect(teamDataClass.getMethod("isCompleted", questObjectClass)).asType(bool2),
                    lookup.unreflect(teamDataClass.getMethod("getOnlineMembers")).asType(obj1),
                    teamsApi,
                    teamsIsManagerLoaded,
                    teamsGetManager,
                    teamManagerGetTeamForPlayer,
                    teamOnlineMembers
            );
        }
    }

    private QuestAgeProgression() {
    }

    public static void registerCompletionListener() {
        ModList modList = ModList.get();
        if (modList == null || !modList.isLoaded("ftbquests")) {
            OalgoCraft.LOG.info("[oalgocraft] FTB Quests not loaded; quest completion listener disabled");
            return;
        }
        if (!LISTENER_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        try {
            FtbHandles handles = FtbHandles.resolve();
            ftbHandles = handles;
            NeoForge.EVENT_BUS.addListener(EventPriority.NORMAL, false, handles.questProgressEventClass(),
                    QuestAgeProgression::onQuestProgress);
            OalgoCraft.LOG.info("[oalgocraft] wired QuestAgeProgression to FTB Quests 26.4");
        } catch (Throwable t) {
            LISTENER_REGISTERED.set(false);
            OalgoCraft.LOG.warn("[oalgocraft] failed to wire FTB Quests 26.4 listener; falling back to direct unlocks", t);
        }
    }

    public static void loadUnlockMap() {
        readUnlockMap(true);
    }

    /** Raises the claimant's FTB team's online members (or claimant directly if teams are unavailable) to {@code requestedAge}. */
    public static void unlockTeam(ServerPlayer claimant, int requestedAge) {
        if (claimant == null) return;
        FtbHandles handles = ftbHandles;
        if (handles != null && handles.teamsApi() != null) {
            try {
                Object api = handles.teamsApi().invokeExact();
                if (api != null && (boolean) handles.teamsIsManagerLoaded().invokeExact(api)) {
                    Object manager = handles.teamsGetManager().invokeExact(api);
                    Object optTeam = handles.teamManagerGetTeamForPlayer().invokeExact(manager, claimant);
                    if (optTeam instanceof Optional<?> opt && opt.isPresent()) {
                        Object membersObj = handles.teamOnlineMembers().invokeExact(opt.get());
                        if (membersObj instanceof Collection<?> members && !members.isEmpty()) {
                            boolean unlockedAny = false;
                            for (Object m : members) {
                                if (m instanceof ServerPlayer sp) {
                                    AgeState.unlock(sp, requestedAge);
                                    unlockedAny = true;
                                }
                            }
                            if (unlockedAny) return;
                        }
                    }
                }
            } catch (Throwable t) {
                OalgoCraft.LOG.warn("[oalgocraft] FTB Teams lookup failed for {}, unlocking claimant only",
                        claimant.getGameProfile().name(), t);
            }
        }
        AgeState.unlock(claimant, requestedAge);
    }

    /** Returns the highest Age whose final quest is completed by this player's FTB team. */
    public static int highestCompletedAge(ServerPlayer player) {
        if (player == null) return AgeState.MIN_AGE;
        FtbHandles handles = ftbHandles;
        if (handles == null) return AgeState.MIN_AGE;
        Map<Long, Integer> map = ageByQuestId();
        if (map.isEmpty()) return AgeState.MIN_AGE;

        int highest = AgeState.MIN_AGE;
        try {
            if (!(boolean) handles.serverQuestFileExists().invokeExact()) {
                return AgeState.MIN_AGE;
            }
            Object file = handles.serverQuestFileInstance().invokeExact();
            if (file == null) return AgeState.MIN_AGE;
            Object optTeamData = handles.questFileGetTeamData().invokeExact(file, (Player) player);
            if (!(optTeamData instanceof Optional<?> opt) || opt.isEmpty()) {
                return AgeState.MIN_AGE;
            }
            Object teamData = opt.get();
            for (Map.Entry<Long, Integer> entry : map.entrySet()) {
                int entryAge = entry.getValue();
                if (entryAge <= highest) continue;
                Object quest = handles.questFileGetQuest().invokeExact(file, entry.getKey().longValue());
                if (quest != null && (boolean) handles.teamDataIsCompleted().invokeExact(teamData, quest)) {
                    highest = entryAge;
                }
            }
        } catch (Throwable t) {
            OalgoCraft.LOG.warn("[oalgocraft] failed querying FTB Quests completion for {}",
                    player.getGameProfile().name(), t);
        }
        return highest;
    }

    private static void onQuestProgress(Event event) {
        handleQuestProgress(ftbHandles, event);
    }

    static void handleQuestProgress(FtbHandles handles, Object event) {
        if (handles == null || event == null) return;
        try {
            // FTB Quests fires QuestProgressEvent on the client Render thread via
            // ObjectCompletedMessage. Only process completions on the logical server.
            if (!(boolean) handles.serverQuestFileExists().invokeExact()) {
                return;
            }
            Object data = handles.getEventData().invokeExact(event);
            if (data == null) return;
            Object type = handles.dataType().invokeExact(data);
            if (!isCompletedType(type)) return;

            Object progressData = handles.dataProgressData().invokeExact(data);
            if (progressData == null) return;
            Object quest = handles.progressObject().invokeExact(progressData);
            if (quest == null) return;

            long questId = (long) handles.questObjectId().invokeExact(quest);
            Integer unlockedAge = ageByQuestId().get(questId);
            if (unlockedAge == null) return;

            Object teamData = handles.progressTeamData().invokeExact(progressData);
            if (teamData != null) {
                Object questFile = handles.teamDataGetFile().invokeExact(teamData);
                if (questFile == null || !(boolean) handles.questFileIsServerSide().invokeExact(questFile)) {
                    return;
                }
            }

            Collection<?> members = null;
            if (teamData != null && isFtbTeamsManagerLoaded(handles)) {
                Object tdMembers = handles.teamDataOnlineMembers().invokeExact(teamData);
                if (tdMembers instanceof Collection<?> c && !c.isEmpty()) {
                    members = c;
                }
            }
            if (members == null) {
                Object pdMembers = handles.progressOnlineMembers().invokeExact(progressData);
                if (pdMembers instanceof Collection<?> c) {
                    members = c;
                }
            }
            if (members == null) return;

            for (Object m : members) {
                if (m instanceof ServerPlayer sp && !sp.level().isClientSide()) {
                    AgeState.unlock(sp, unlockedAge);
                    if (unlockedAge >= AgeState.MAX_AGE) {
                        sp.getPersistentData().putBoolean("oalgocraft_boss_unlocked", true);
                    }
                }
            }
        } catch (Throwable t) {
            OalgoCraft.LOG.warn("[oalgocraft] error handling FTB Quests completion event", t);
        }
    }

    private static boolean isCompletedType(Object type) {
        if (type == null) {
            return false;
        }
        Object token = completedTypeToken;
        if (token != null) {
            return type == token || (type instanceof String s && "COMPLETED".equals(s));
        }
        if ("COMPLETED".equals(type.toString())) {
            if (type.getClass().isEnum()) {
                completedTypeToken = type;
            }
            return true;
        }
        return false;
    }

    private static boolean isFtbTeamsManagerLoaded(FtbHandles handles) throws Throwable {
        if (handles.teamsApi() == null || handles.teamsIsManagerLoaded() == null) {
            return true;
        }
        Object api = handles.teamsApi().invokeExact();
        return api != null && (boolean) handles.teamsIsManagerLoaded().invokeExact(api);
    }

    private static Map<Long, Integer> ageByQuestId() {
        long now = System.currentTimeMillis();
        if (!initialized || now - lastLoadMillis > RELOAD_INTERVAL_MILLIS) {
            readUnlockMap(unlocksFile(), false, now);
        }
        return ageByQuestId;
    }

    private static synchronized void readUnlockMap(boolean force) {
        readUnlockMap(unlocksFile(), force, System.currentTimeMillis());
    }

    static synchronized boolean readUnlockMap(Path file, boolean force, long nowMillis) {
        if (!force && initialized && nowMillis - lastLoadMillis <= RELOAD_INTERVAL_MILLIS) return false;
        lastLoadMillis = nowMillis;
        initialized = true;
        if (!Files.isRegularFile(file)) {
            if (force || !lastMissing) {
                OalgoCraft.LOG.warn("[oalgocraft] no FTB quest unlock map at {}; quest completion will not advance Age until it is generated",
                        file);
            }
            lastMissing = true;
            lastFileMillis = Long.MIN_VALUE;
            lastFileSize = -1L;
            lastFailedMillis = Long.MIN_VALUE;
            lastFailedSize = -1L;
            ageByQuestId = Map.of();
            return false;
        }

        long mtime = Long.MIN_VALUE;
        long size = -1L;
        try {
            BasicFileAttributes attrs = Files.readAttributes(file, BasicFileAttributes.class);
            mtime = attrs.lastModifiedTime().toMillis();
            size = attrs.size();
            if (!force && !lastMissing && mtime == lastFileMillis && size == lastFileSize) {
                return false;
            }
            if (!force && mtime == lastFailedMillis && size == lastFailedSize) {
                return false;
            }
            String raw = Files.readString(file, StandardCharsets.UTF_8);
            ageByQuestId = parseUnlockMap(raw);
            lastMissing = false;
            lastFileMillis = mtime;
            lastFileSize = size;
            lastFailedMillis = Long.MIN_VALUE;
            lastFailedSize = -1L;
            OalgoCraft.LOG.info("[oalgocraft] loaded {} FTB quest Age unlocks", ageByQuestId.size());
            return true;
        } catch (IOException | RuntimeException exception) {
            if (ageByQuestId.isEmpty()) {
                OalgoCraft.LOG.error("[oalgocraft] could not read FTB quest unlock map {}", file, exception);
            } else {
                OalgoCraft.LOG.error("[oalgocraft] could not reload FTB quest unlock map {} - keeping previous {} unlocks",
                        file, ageByQuestId.size(), exception);
            }
            lastMissing = false;
            lastFileMillis = Long.MIN_VALUE;
            lastFileSize = -1L;
            lastFailedMillis = mtime;
            lastFailedSize = size;
            return false;
        }
    }

    static synchronized Map<Long, Integer> cachedUnlockMap() {
        return ageByQuestId;
    }

    static synchronized void resetCacheForTest() {
        ageByQuestId = Map.of();
        initialized = false;
        lastLoadMillis = 0L;
        lastFileMillis = Long.MIN_VALUE;
        lastFileSize = -1L;
        lastFailedMillis = Long.MIN_VALUE;
        lastFailedSize = -1L;
        lastMissing = false;
        completedTypeToken = null;
    }

    static Map<Long, Integer> parseUnlockMap(String rawJson) {
        JsonObject json = JsonParser.parseString(rawJson).getAsJsonObject();
        Map<Long, Integer> parsed = new HashMap<>();
        for (Map.Entry<String, JsonElement> entry : json.entrySet()) {
            try {
                int age = Integer.parseInt(entry.getKey());
                String questHex = entry.getValue().getAsString().trim();
                long questId = Long.parseUnsignedLong(questHex, 16);
                if (age > AgeState.MIN_AGE && age <= AgeState.MAX_AGE) {
                    parsed.put(questId, age);
                }
            } catch (RuntimeException exception) {
                OalgoCraft.LOG.warn("[oalgocraft] ignoring invalid Age unlock entry {}:{}",
                        entry.getKey(), entry.getValue());
            }
        }
        return Map.copyOf(parsed);
    }
}
