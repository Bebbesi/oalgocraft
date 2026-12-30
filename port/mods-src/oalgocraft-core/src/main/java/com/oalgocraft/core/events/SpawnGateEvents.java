package com.oalgocraft.core.events;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.progression.AgeState;
import com.oalgocraft.core.rules.AgeRules;
import com.oalgocraft.core.rules.RulesManager;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.monster.Enemy;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.entity.living.MobSpawnEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;

import java.util.Arrays;

/**
 * Age-gated natural monster spawns. Ages lock items and dimensions, but a mod's monsters spawned everywhere from the
 * first day: Born in Chaos (Age 10), Goety, Weeping Angels and Cataclysm (Age 15) met Age 1 players. A natural spawn
 * of a monster is now refused when its mod's Age is above the highest Age of the players within 128 blocks (vanilla's
 * despawn distance, so no player who could meet the mob is left out).
 *
 * <p>Only {@link EntitySpawnReason#NATURAL} spawns of hostile mobs are touched: the {@link MobCategory#MONSTER} category, or
 * any mob that is an {@link Enemy} (Weeping Angels register as creatures). Structures, spawners, raids, patrols,
 * summons, eggs and commands are not; neither are animals and neutral mobs. A mod with no Age in ages.json counts as
 * Age 1. ages.json {@code "gate_natural_monster_spawns": false} turns it off.
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class SpawnGateEvents {
    private static final double RADIUS_SQ = 128.0 * 128.0;
    private static final byte UNKNOWN = 0;

    private record TypeAgeTable(AgeRules rules, byte[] ages) {}

    private static final TypeAgeTable EMPTY_TABLE = new TypeAgeTable(null, new byte[0]);

    /** Age a natural spawn needs, by entity type registry id (1 = never gated, 0 = not computed). Reset with the rules or on server stop. */
    private static volatile TypeAgeTable ageTable = EMPTY_TABLE;

    private SpawnGateEvents() {
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        clearCache();
    }

    static synchronized void clearCache() {
        ageTable = EMPTY_TABLE;
    }

    static int cachedTableLength() {
        return ageTable.ages().length;
    }

    @SubscribeEvent(priority = EventPriority.LOWEST)
    public static void onPositionCheck(MobSpawnEvent.PositionCheck event) {
        if (event.getSpawnType() != EntitySpawnReason.NATURAL
                || event.getResult() == MobSpawnEvent.PositionCheck.Result.FAIL) {
            return;
        }
        AgeRules rules = RulesManager.server().rules();
        if (!rules.gateNaturalMonsterSpawns()) return;
        int typeAge = gateAge(event.getEntity(), rules);
        if (typeAge <= 1) return;
        if (highestNearbyAge(event.getLevel().getLevel(), event.getX(), event.getZ()) < typeAge) {
            event.setResult(MobSpawnEvent.PositionCheck.Result.FAIL);
        }
    }

    /** Whether natural spawns of this mob are Age-gated at all: monsters and other hostile mobs. */
    public static boolean isHostile(Mob mob) {
        return mob.getType().getCategory() == MobCategory.MONSTER || mob instanceof Enemy;
    }

    /** Its mod's Age (namespace rule; 1 for vanilla and unmapped mods), whether or not the mob is gated. */
    public static int typeAge(EntityType<?> type, AgeRules rules) {
        return Math.max(1, rules.namespaceAge(BuiltInRegistries.ENTITY_TYPE.getKey(type).getNamespace()));
    }

    /** The Age a natural spawn of this mob needs nearby: {@link #typeAge} for hostile mobs, 1 for the rest. */
    public static int gateAge(Mob mob, AgeRules rules) {
        EntityType<?> type = mob.getType();
        int id = BuiltInRegistries.ENTITY_TYPE.getId(type);
        if (id < 0) return isHostile(mob) ? typeAge(type, rules) : 1;
        TypeAgeTable current = ageTable;
        if (current.rules != rules || id >= current.ages.length) {
            synchronized (SpawnGateEvents.class) {
                current = ageTable;
                if (current.rules != rules || id >= current.ages.length) {
                    byte[] grown = new byte[Math.max(BuiltInRegistries.ENTITY_TYPE.size(), id + 1)];
                    if (current.rules == rules) System.arraycopy(current.ages, 0, grown, 0, current.ages.length);
                    else Arrays.fill(grown, UNKNOWN);
                    current = new TypeAgeTable(rules, grown);
                    ageTable = current;
                }
            }
        }
        byte[] table = current.ages;
        byte cached = table[id];
        if (cached != UNKNOWN) return cached;
        int age = isHostile(mob) ? typeAge(type, rules) : 1;   // hostility is a property of the class: stable per type
        table[id] = (byte) Math.min(Byte.MAX_VALUE, age);
        return age;
    }

    /** Highest Age among players (not spectators) within 128 blocks horizontally; 0 if there are none. */
    public static int highestNearbyAge(ServerLevel level, double x, double z) {
        var players = level.players();
        int best = 0;
        for (int i = 0, n = players.size(); i < n; i++) {
            ServerPlayer player = players.get(i);
            if (player.isSpectator()) continue;
            double dx = player.getX() - x, dz = player.getZ() - z;
            if (dx * dx + dz * dz > RADIUS_SQ) continue;
            best = Math.max(best, AgeState.getAge(player));
            if (best >= AgeState.MAX_AGE) break;
        }
        return best;
    }
}
