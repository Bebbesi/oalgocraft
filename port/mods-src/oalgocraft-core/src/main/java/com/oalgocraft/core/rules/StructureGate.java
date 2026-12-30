package com.oalgocraft.core.rules;

import com.oalgocraft.core.progression.AgeState;
import it.unimi.dsi.fastutil.longs.LongSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.core.Registry;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.levelgen.structure.StructureStart;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Server-side structure Age gate: {@link StructureRules} bound to the structure registry, plus the per-player checks
 * used by StructureGateEvents (entering, using and breaking blocks), the {@code /locate} family (ChunkGeneratorLocateMixin)
 * and Explorer's Compass (ExplorersCompass*Mixin).
 * <p>
 * Structures are generated for the whole world, so the gate is per player: a structure whose Age is above the
 * player's own Age can't be located, entered or looted by that player, while a teammate who has reached it can.
 */
public final class StructureGate {
    /** How close a player must be to the origin of a structure search (/locate, eye of ender, map loot or trade). */
    private static final double LOCATOR_RADIUS_SQ = 24.0 * 24.0;

    private record CacheState(
            AgeRules rules,
            Registry<Structure> registry,
            ConcurrentHashMap<Structure, AgeRules.Resolution> map) {
        static final CacheState EMPTY = new CacheState(null, null, new ConcurrentHashMap<>());
    }

    /** Age per structure; swapped atomically when rules or registry change (reload, server restart). */
    private static volatile CacheState cache = CacheState.EMPTY;

    public record Locked(StructureStart start, Identifier id, int age) {
    }

    private StructureGate() {
    }

    public static StructureRules rules() {
        return RulesManager.server().rules().structures();
    }

    public static synchronized void clearCache() {
        cache = CacheState.EMPTY;
    }

    // ------------------------------------------------------------------ resolution

    public static AgeRules.Resolution resolve(RegistryAccess access, Structure structure) {
        return resolve(access.lookupOrThrow(Registries.STRUCTURE), structure);
    }

    static AgeRules.Resolution resolve(Registry<Structure> registry, Structure structure) {
        AgeRules rules = RulesManager.server().rules();
        CacheState state = cache;
        if (state.rules() != rules || state.registry() != registry) {
            synchronized (StructureGate.class) {
                state = cache;
                if (state.rules() != rules || state.registry() != registry) {
                    state = new CacheState(rules, registry, new ConcurrentHashMap<>());
                    cache = state;
                }
            }
        }
        ConcurrentHashMap<Structure, AgeRules.Resolution> map = state.map();
        AgeRules.Resolution r = map.get(structure);
        if (r != null) return r;
        Identifier id = registry.getKey(structure);
        if (id == null) {
            r = new AgeRules.Resolution(rules.structures().fallbackAge(), AgeRules.Source.FALLBACK, null);
        } else if (!rules.structures().usesTags()) {
            r = rules.structures().resolve(id.toString(), List.of());
        } else {
            r = rules.structures().resolve(id.toString(), () -> registry.get(registry.getId(structure))
                    .map(h -> h.tags().map(t -> t.location().toString()).toList())
                    .orElse(List.of()));
        }
        AgeRules.Resolution existing = map.putIfAbsent(structure, r);
        return existing != null ? existing : r;
    }

    public static int age(RegistryAccess access, Structure structure) {
        return resolve(access, structure).age();
    }

    static int age(Registry<Structure> registry, Structure structure) {
        return resolve(registry, structure).age();
    }

    public static Identifier id(RegistryAccess access, Structure structure) {
        return access.lookupOrThrow(Registries.STRUCTURE).getKey(structure);
    }

    // ------------------------------------------------------------------ players

    /** Spectators, and creative players while ages.json exempts creative, are never refused. */
    public static boolean exempt(Player player) {
        return player.isSpectator() || (player.isCreative() && RulesManager.server().rules().exemptCreative());
    }

    /** The Age the gate compares with: the player's Age, or "everything" for exempt players. */
    public static int gateAge(ServerPlayer player) {
        return exempt(player) ? Integer.MAX_VALUE : AgeState.getAge(player);
    }

    /** Whether some structure could still be refused to a player of this Age (cheap early-out for the checks). */
    public static boolean anyLockedFor(int age) {
        return age < rules().highestAge();
    }

    /**
     * The first structure with a piece at {@code pos} whose Age is above {@code age}, or null. Only the chunk at
     * {@code pos} is read (its structure references), so this is cheap enough for every interaction.
     */
    public static Locked lockedAt(ServerLevel level, BlockPos pos, int age) {
        if (!anyLockedFor(age)) return null;
        Map<Structure, LongSet> refs = level.structureManager().getAllStructuresAt(pos);
        if (refs.isEmpty()) return null;
        Registry<Structure> registry = level.registryAccess().lookupOrThrow(Registries.STRUCTURE);
        for (Structure structure : refs.keySet()) {
            int structureAge = age(registry, structure);
            if (structureAge <= age) continue;
            StructureStart start = level.structureManager().getStructureWithPieceAt(pos.getX(), pos.getY(), pos.getZ(), structure);
            if (start != null && !start.getPieces().isEmpty()) return new Locked(start, registry.getKey(structure), structureAge);
        }
        return null;
    }

    public static Locked lockedAt(ServerPlayer player, BlockPos pos) {
        return lockedAt(player.level(), pos, gateAge(player));
    }

    // ------------------------------------------------------------------ locating

    /**
     * Age used to filter a structure search that starts at {@code origin}: that of the player nearest to it (within 24
     * blocks), who is the one using /locate, an eye of ender, a map from a chest or a cartographer. -1 when no player is
     * near, e.g. the server console or a dolphin: such searches are not filtered.
     */
    public static int locatorAge(ServerLevel level, BlockPos origin) {
        ServerPlayer nearest = null;
        double best = LOCATOR_RADIUS_SQ;
        for (ServerPlayer player : level.players()) {
            double d = player.distanceToSqr(origin.getX() + 0.5, origin.getY() + 0.5, origin.getZ() + 0.5);
            if (d <= best) {
                best = d;
                nearest = player;
            }
        }
        return nearest == null ? -1 : gateAge(nearest);
    }

    /** The structures of {@code set} a player of this Age may locate; the same set when nothing is removed. */
    public static HolderSet<Structure> filter(RegistryAccess access, HolderSet<Structure> set, int age) {
        if (!rules().blockLocate() || !anyLockedFor(age)) return set;
        Registry<Structure> registry = access.lookupOrThrow(Registries.STRUCTURE);
        List<Holder<Structure>> kept = new ArrayList<>(set.size());
        for (Holder<Structure> holder : set) {
            if (age(registry, holder.value()) <= age) kept.add(holder);
        }
        return kept.size() == set.size() ? set : HolderSet.direct(kept);
    }

    public static <T> List<T> filterStructures(ServerLevel level, Player player, List<T> structures,
                                               java.util.function.Function<T, Structure> toStructure) {
        if (!(player instanceof ServerPlayer serverPlayer) || !rules().blockLocate()) return structures;
        int age = gateAge(serverPlayer);
        if (!anyLockedFor(age)) return structures;
        Registry<Structure> registry = level.registryAccess().lookupOrThrow(Registries.STRUCTURE);
        List<T> kept = new ArrayList<>(structures.size());
        for (T t : structures) {
            Structure s = toStructure.apply(t);
            if (s == null || age(registry, s) <= age) kept.add(t);
        }
        return kept.size() == structures.size() ? structures : kept;
    }
}
