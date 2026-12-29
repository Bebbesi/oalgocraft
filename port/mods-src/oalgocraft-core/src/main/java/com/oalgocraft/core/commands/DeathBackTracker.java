package com.oalgocraft.core.commands;

import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.GlobalPos;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;

/**
 * Tracks each player's latest death location for the {@code /back} command (single-use per death,
 * re-armed on the next death) and computes a safe standing spot near the death/grave position.
 */
public final class DeathBackTracker {
    public record DeathPoint(ResourceKey<Level> dimension, BlockPos pos, float yRot, float xRot) {}

    private static final class Entry {
        DeathPoint point;
        boolean used;
        GlobalPos consumedVanillaPos;
    }

    private static final int[][] SEARCH_OFFSETS = {
            {0, 0, 0},
            {0, 1, 0},
            {0, 2, 0},
            {1, 0, 0}, {-1, 0, 0}, {0, 0, 1}, {0, 0, -1},
            {1, 1, 0}, {-1, 1, 0}, {0, 1, 1}, {0, 1, -1},
            {1, 0, 1}, {1, 0, -1}, {-1, 0, 1}, {-1, 0, -1},
            {1, -1, 0}, {-1, -1, 0}, {0, -1, 1}, {0, -1, -1},
            {0, -1, 0}
    };

    private static final ConcurrentHashMap<UUID, Entry> ENTRIES = new ConcurrentHashMap<>();

    private DeathBackTracker() {}

    public static void recordDeath(UUID playerId, ResourceKey<Level> dimension, BlockPos pos, float yRot, float xRot) {
        if (playerId == null || dimension == null || pos == null) {
            return;
        }
        Entry entry = new Entry();
        entry.point = new DeathPoint(dimension, pos.immutable(), yRot, xRot);
        entry.used = false;
        entry.consumedVanillaPos = null;
        ENTRIES.put(playerId, entry);
    }

    public static Optional<DeathPoint> resolveAvailable(
            UUID playerId, Optional<GlobalPos> vanillaLastDeath, float fallbackYRot, float fallbackXRot) {
        if (playerId == null) {
            return Optional.empty();
        }
        Entry entry = ENTRIES.get(playerId);
        if (entry != null) {
            synchronized (entry) {
                if (entry.point != null && !entry.used) {
                    return Optional.of(entry.point);
                }
                if (vanillaLastDeath != null && vanillaLastDeath.isPresent()) {
                    GlobalPos gp = vanillaLastDeath.get();
                    if (!gp.equals(entry.consumedVanillaPos)) {
                        return Optional.of(new DeathPoint(gp.dimension(), gp.pos().immutable(), fallbackYRot, fallbackXRot));
                    }
                }
                return Optional.empty();
            }
        }
        if (vanillaLastDeath != null && vanillaLastDeath.isPresent()) {
            GlobalPos gp = vanillaLastDeath.get();
            return Optional.of(new DeathPoint(gp.dimension(), gp.pos().immutable(), fallbackYRot, fallbackXRot));
        }
        return Optional.empty();
    }

    public static void markUsed(UUID playerId, DeathPoint point) {
        if (playerId == null || point == null) {
            return;
        }
        Entry entry = ENTRIES.computeIfAbsent(playerId, k -> new Entry());
        synchronized (entry) {
            entry.point = point;
            entry.used = true;
            entry.consumedVanillaPos = GlobalPos.of(point.dimension(), point.pos().immutable());
        }
    }

    public static void clearPlayer(UUID playerId) {
        if (playerId != null) {
            ENTRIES.remove(playerId);
        }
    }

    public static void clearAll() {
        ENTRIES.clear();
    }

    public static BlockPos findSafeDestination(
            BlockPos origin,
            int minY,
            int maxY,
            Predicate<BlockPos> isPassable,
            Predicate<BlockPos> isHazard) {
        int safeMinY = minY + 1;
        int safeMaxY = Math.max(safeMinY, maxY - 2);
        int clampedY = Math.max(safeMinY, Math.min(safeMaxY, origin.getY()));
        BlockPos base = new BlockPos(origin.getX(), clampedY, origin.getZ());

        for (int[] off : SEARCH_OFFSETS) {
            int y = base.getY() + off[1];
            if (y < safeMinY || y > safeMaxY) {
                continue;
            }
            BlockPos feet = new BlockPos(base.getX() + off[0], y, base.getZ() + off[2]);
            BlockPos head = feet.above();
            if (isPassable.test(feet) && isPassable.test(head) && !isHazard.test(feet) && !isHazard.test(head)) {
                return feet;
            }
        }
        return base;
    }
}
