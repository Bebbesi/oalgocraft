package com.oalgocraft.core.progression;

import com.oalgocraft.core.network.AgeStatePayload;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.scores.Objective;
import net.minecraft.world.scores.ScoreAccess;
import net.minecraft.world.scores.Scoreboard;
import net.minecraft.world.scores.criteria.ObjectiveCriteria;
import net.minecraft.world.scores.criteria.ObjectiveCriteria.RenderType;
import net.neoforged.neoforge.common.util.FakePlayer;
import net.neoforged.neoforge.network.PacketDistributor;

import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.IntSupplier;

/** Server-authoritative player Age stored in the shared scoreboard objective. */
public final class AgeState {
    public static final String OBJECTIVE_NAME = "oalgo_age";
    public static final int MIN_AGE = 1;
    public static final int MAX_AGE = 16;

    private static final ConcurrentHashMap<UUID, Integer> CACHE = new ConcurrentHashMap<>();
    private static volatile MinecraftServer activeServer;

    private AgeState() {
    }

    private static void ensureServer(MinecraftServer server) {
        if (server != activeServer) {
            synchronized (AgeState.class) {
                if (server != activeServer) {
                    CACHE.clear();
                    activeServer = server;
                }
            }
        }
    }

    public static void invalidate(UUID playerId) {
        if (playerId != null) {
            CACHE.remove(playerId);
        }
    }

    public static synchronized void clearCache() {
        CACHE.clear();
        activeServer = null;
    }

    static int getOrLoad(UUID playerId, IntSupplier loader) {
        Integer cached = CACHE.get(playerId);
        if (cached != null) return cached;
        int loaded = loader.getAsInt();
        int age = (loaded < MIN_AGE || loaded > MAX_AGE) ? MIN_AGE : loaded;
        CACHE.put(playerId, age);
        return age;
    }

    public static Objective ensureObjective(MinecraftServer server) {
        Scoreboard scoreboard = server.getScoreboard();
        Objective objective = scoreboard.getObjective(OBJECTIVE_NAME);
        if (objective == null) {
            objective = scoreboard.addObjective(OBJECTIVE_NAME, ObjectiveCriteria.DUMMY,
                    Component.literal("OalgoCraft Age"), RenderType.INTEGER, false, null);
        }
        return objective;
    }

    public static int getAge(ServerPlayer player) {
        if (player == null || player instanceof FakePlayer) return MIN_AGE;
        MinecraftServer server = player.level().getServer();
        if (server == null) return MIN_AGE;
        ensureServer(server);
        UUID playerId = player.getUUID();
        Integer cached = CACHE.get(playerId);
        if (cached != null) return cached;
        ScoreAccess score = server.getScoreboard()
                .getOrCreatePlayerScore(player, ensureObjective(server));
        int age = score.get();
        if (age < MIN_AGE || age > MAX_AGE) {
            score.set(MIN_AGE);
            age = MIN_AGE;
        }
        CACHE.put(playerId, age);
        return age;
    }

    /**
     * Writes the Age back if the score is gone. Crimson Curse resets all scores of a player who dies. The Age then lives
     * only in the cache, and would be lost when the player leaves. A score that an admin has set stays as it is.
     */
    public static void restoreLostScore(ServerPlayer player) {
        if (player == null || player instanceof FakePlayer) return;
        MinecraftServer server = player.level().getServer();
        if (server == null) return;
        Integer cached = CACHE.get(player.getUUID());
        if (cached == null || server != activeServer) return;
        ScoreAccess score = server.getScoreboard().getOrCreatePlayerScore(player, ensureObjective(server));
        if (score.get() < MIN_AGE) score.set(cached);
    }

    public static int setAge(ServerPlayer player, int requestedAge, boolean announce) {
        if (player == null || player instanceof FakePlayer) return MIN_AGE;
        MinecraftServer server = player.level().getServer();
        if (server == null) return MIN_AGE;
        ensureServer(server);
        int age = Math.max(MIN_AGE, Math.min(MAX_AGE, requestedAge));
        server.getScoreboard().getOrCreatePlayerScore(player, ensureObjective(server)).set(age);
        CACHE.put(player.getUUID(), age);
        PacketDistributor.sendToPlayer(player, new AgeStatePayload(age));
        if (announce) {
            player.sendSystemMessage(Component.literal("You have entered the " +
                    com.oalgocraft.core.rules.RulesManager.server().rules().ageName(age) + "."));
        }
        StarterBookGrants.grantUnlockedBooks(player, age);
        return age;
    }

    /** Quest rewards use this method so replaying an older reward cannot lower Age. */
    public static int unlock(ServerPlayer player, int requestedAge) {
        if (player == null || player instanceof FakePlayer) return MIN_AGE;
        int current = getAge(player);
        int target = Math.max(current, Math.max(MIN_AGE, Math.min(MAX_AGE, requestedAge)));
        if (target <= current) return current;
        return setAge(player, target, true);
    }

    public static void sync(ServerPlayer player) {
        if (player == null || player instanceof FakePlayer) return;
        PacketDistributor.sendToPlayer(player, new AgeStatePayload(getAge(player)));
    }
}
