package com.oalgocraft.core.commands;

import com.oalgocraft.core.commands.DeathBackData.DeathRecord;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.GlobalPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;

/**
 * Tracks each player's latest death location for the {@code /back} command (single-use per death,
 * persisted via {@link DeathBackData} across restarts, refined to placed Gravestone coordinates,
 * cleared when the owner recovers their gravestone, rate-limited by a 5s cooldown) and computes a
 * safe standing spot with solid-floor verification near the death/grave position.
 */
public final class DeathBackTracker {
    public static final long COOLDOWN_MS = 5_000L;

    public record DeathPoint(ResourceKey<Level> dimension, BlockPos pos, float yRot, float xRot, boolean gravePlaced) {
        public DeathPoint(ResourceKey<Level> dimension, BlockPos pos, float yRot, float xRot) {
            this(dimension, pos, yRot, xRot, false);
        }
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

    private static final DeathBackData FALLBACK_DATA = new DeathBackData();
    private static final ConcurrentHashMap<UUID, Long> LAST_USE_MS = new ConcurrentHashMap<>();

    private DeathBackTracker() {}

    private static DeathBackData target(DeathBackData data) {
        return data != null ? data : FALLBACK_DATA;
    }

    public static void recordDeath(UUID playerId, ResourceKey<Level> dimension, BlockPos pos, float yRot, float xRot) {
        recordDeath(null, playerId, dimension, pos, yRot, xRot, System.currentTimeMillis());
    }

    public static void recordDeath(
            DeathBackData data,
            UUID playerId,
            ResourceKey<Level> dimension,
            BlockPos pos,
            float yRot,
            float xRot,
            long epochMs) {
        if (playerId == null || dimension == null || pos == null) {
            return;
        }
        String dimId = dimension.identifier().toString();
        DeathRecord record = new DeathRecord(
                dimId, pos.getX(), pos.getY(), pos.getZ(),
                yRot, xRot, epochMs, false, false,
                dimId, pos.getX(), pos.getY(), pos.getZ(), "");
        target(data).put(playerId, record);
    }

    /**
     * Refines a player's pending {@code /back} target to the exact placed Gravestone block position
     * while preserving raw death coordinates so consuming/breaking the grave also suppresses the
     * vanilla {@code getLastDeathLocation()} fallback across restarts.
     */
    public static void refineWithGravestone(
            DeathBackData data,
            UUID playerId,
            UUID deathId,
            ResourceKey<Level> dimension,
            BlockPos gravePos,
            long epochMs) {
        if (playerId == null || dimension == null || gravePos == null) {
            return;
        }
        DeathBackData store = target(data);
        String dimId = dimension.identifier().toString();
        String deathIdStr = deathId != null ? deathId.toString() : "";
        Optional<DeathRecord> existing = store.get(playerId);
        if (existing.isPresent() && !existing.get().used()) {
            DeathRecord prev = existing.get();
            store.put(playerId, new DeathRecord(
                    dimId, gravePos.getX(), gravePos.getY(), gravePos.getZ(),
                    prev.yRot(), prev.xRot(), prev.epochMs() > 0L ? prev.epochMs() : epochMs,
                    true, false,
                    prev.rawDimension().isEmpty() ? dimId : prev.rawDimension(),
                    prev.rawDimension().isEmpty() ? gravePos.getX() : prev.rawX(),
                    prev.rawDimension().isEmpty() ? gravePos.getY() : prev.rawY(),
                    prev.rawDimension().isEmpty() ? gravePos.getZ() : prev.rawZ(),
                    deathIdStr));
            return;
        }
        store.put(playerId, new DeathRecord(
                dimId, gravePos.getX(), gravePos.getY(), gravePos.getZ(),
                0.0f, 0.0f, epochMs, true, false,
                dimId, gravePos.getX(), gravePos.getY(), gravePos.getZ(), deathIdStr));
    }

    /**
     * Marks the owner's pending {@code /back} entry consumed when they break/recover their matching
     * gravestone. Non-owners or stale older gravestones do not affect the current {@code /back} entry.
     */
    public static boolean markGravestoneBroken(DeathBackData data, UUID breakerId, UUID ownerId, UUID deathId) {
        if (breakerId == null || ownerId == null || !breakerId.equals(ownerId)) {
            return false;
        }
        DeathBackData store = target(data);
        Optional<DeathRecord> opt = store.get(ownerId);
        if (opt.isEmpty() || opt.get().used()) {
            return false;
        }
        DeathRecord record = opt.get();
        if (!record.deathId().isEmpty() && deathId != null && !record.deathId().equals(deathId.toString())) {
            return false;
        }
        store.put(ownerId, record.markUsed());
        return true;
    }

    public static Optional<DeathPoint> resolveAvailable(
            UUID playerId, Optional<GlobalPos> vanillaLastDeath, float fallbackYRot, float fallbackXRot) {
        return resolveAvailable(null, playerId, vanillaLastDeath, fallbackYRot, fallbackXRot);
    }

    public static Optional<DeathPoint> resolveAvailable(
            DeathBackData data,
            UUID playerId,
            Optional<GlobalPos> vanillaLastDeath,
            float fallbackYRot,
            float fallbackXRot) {
        if (playerId == null) {
            return Optional.empty();
        }
        Optional<DeathRecord> opt = target(data).get(playerId);
        if (opt.isPresent()) {
            DeathRecord record = opt.get();
            if (!record.used()) {
                ResourceKey<Level> key = parseDimension(record.dimension());
                if (key != null) {
                    return Optional.of(new DeathPoint(
                            key,
                            new BlockPos(record.x(), record.y(), record.z()),
                            record.yRot(),
                            record.xRot(),
                            record.gravePlaced()));
                }
                return Optional.empty();
            }
            if (vanillaLastDeath != null && vanillaLastDeath.isPresent()) {
                GlobalPos gp = vanillaLastDeath.get();
                if (!record.matchesPos(
                        gp.dimension().identifier().toString(),
                        gp.pos().getX(), gp.pos().getY(), gp.pos().getZ())) {
                    return Optional.of(new DeathPoint(
                            gp.dimension(), gp.pos().immutable(), fallbackYRot, fallbackXRot, false));
                }
            }
            return Optional.empty();
        }
        if (vanillaLastDeath != null && vanillaLastDeath.isPresent()) {
            GlobalPos gp = vanillaLastDeath.get();
            return Optional.of(new DeathPoint(
                    gp.dimension(), gp.pos().immutable(), fallbackYRot, fallbackXRot, false));
        }
        return Optional.empty();
    }

    public static void markUsed(UUID playerId, DeathPoint point) {
        markUsed(null, playerId, point);
    }

    public static void markUsed(DeathBackData data, UUID playerId, DeathPoint point) {
        if (playerId == null || point == null) {
            return;
        }
        DeathBackData store = target(data);
        String dimId = point.dimension().identifier().toString();
        BlockPos p = point.pos();
        Optional<DeathRecord> existing = store.get(playerId);
        if (existing.isPresent()) {
            DeathRecord prev = existing.get();
            if (prev.matchesPos(dimId, p.getX(), p.getY(), p.getZ())) {
                store.put(playerId, prev.markUsed());
                return;
            }
        }
        store.put(playerId, new DeathRecord(
                dimId, p.getX(), p.getY(), p.getZ(),
                point.yRot(), point.xRot(), System.currentTimeMillis(),
                point.gravePlaced(), true,
                dimId, p.getX(), p.getY(), p.getZ(), ""));
    }

    /**
     * Returns remaining cooldown seconds (rounded up, {@code >= 1}) if the player is still on
     * cooldown, or {@code 0} when {@code /back} may execute.
     */
    public static int remainingCooldownSeconds(UUID playerId, long nowMs) {
        if (playerId == null) {
            return 0;
        }
        Long last = LAST_USE_MS.get(playerId);
        if (last == null) {
            return 0;
        }
        long elapsed = nowMs - last;
        if (elapsed >= COOLDOWN_MS || elapsed < 0L) {
            return 0;
        }
        long remainingMs = COOLDOWN_MS - elapsed;
        return (int) ((remainingMs + 999L) / 1000L);
    }

    public static void recordUseTime(UUID playerId, long nowMs) {
        if (playerId != null) {
            LAST_USE_MS.put(playerId, nowMs);
        }
    }

    public static void clearCooldown(UUID playerId) {
        if (playerId != null) {
            LAST_USE_MS.remove(playerId);
        }
    }

    /** Removes a player's cooldown entry only once the cooldown window has elapsed (or clock went backwards). */
    public static void pruneExpiredCooldown(UUID playerId, long nowMs) {
        if (playerId == null) {
            return;
        }
        Long last = LAST_USE_MS.get(playerId);
        if (last != null) {
            long elapsed = nowMs - last;
            if (elapsed >= COOLDOWN_MS || elapsed < 0L) {
                LAST_USE_MS.remove(playerId, last);
            }
        }
    }

    public static void clearPlayer(UUID playerId) {
        if (playerId != null) {
            FALLBACK_DATA.remove(playerId);
            LAST_USE_MS.remove(playerId);
        }
    }

    public static void clearAll() {
        FALLBACK_DATA.clearAll();
        LAST_USE_MS.clear();
    }

    public static ResourceKey<Level> parseDimension(String dimId) {
        if (dimId == null || dimId.isBlank()) {
            return null;
        }
        Identifier id = Identifier.tryParse(dimId);
        return id != null ? ResourceKey.create(Registries.DIMENSION, id) : null;
    }

    public static BlockPos findSafeDestination(
            BlockPos origin,
            int minY,
            int maxY,
            Predicate<BlockPos> isPassable,
            Predicate<BlockPos> isHazard) {
        return findSafeDestination(origin, minY, maxY, false, isPassable, isHazard, p -> true);
    }

    public static BlockPos findSafeDestination(
            BlockPos origin,
            int minY,
            int maxY,
            boolean gravePlaced,
            Predicate<BlockPos> isPassable,
            Predicate<BlockPos> isHazard,
            Predicate<BlockPos> isSolidFloor) {
        int safeMinY = minY + 1;
        int safeMaxY = Math.max(safeMinY, maxY - 2);
        int clampedY = Math.max(safeMinY, Math.min(safeMaxY, origin.getY()));
        BlockPos base = new BlockPos(origin.getX(), clampedY, origin.getZ());

        // Pass 1: 2 passable non-hazard blocks directly above a solid, non-hazard floor.
        // Cache passable+non-hazard offsets in a 20-bit mask so Pass 3 skips redundant probes.
        int passableMask = 0;
        for (int i = 0; i < SEARCH_OFFSETS.length; i++) {
            int[] off = SEARCH_OFFSETS[i];
            int y = base.getY() + off[1];
            if (y < safeMinY || y > safeMaxY) {
                continue;
            }
            BlockPos feet = new BlockPos(base.getX() + off[0], y, base.getZ() + off[2]);
            BlockPos head = feet.above();
            if (isPassable.test(feet)
                    && isPassable.test(head)
                    && !isHazard.test(feet)
                    && !isHazard.test(head)) {
                if (isSolidFloor.test(feet.below())) {
                    return feet;
                }
                if (i < Integer.SIZE) {
                    passableMask |= 1 << i;
                }
            }
        }

        // Pass 2: if a gravestone was placed, prefer standing on top of it when clear.
        if (gravePlaced) {
            BlockPos onGrave = new BlockPos(base.getX(), Math.min(safeMaxY, base.getY() + 1), base.getZ());
            BlockPos head = onGrave.above();
            if (isPassable.test(onGrave)
                    && isPassable.test(head)
                    && !isHazard.test(onGrave)
                    && !isHazard.test(head)) {
                return onGrave;
            }
        }

        // Pass 3: any passable non-hazard 2-tall column (e.g. open sky / void recovery).
        if (passableMask != 0) {
            for (int i = 0; i < SEARCH_OFFSETS.length && i < Integer.SIZE; i++) {
                if ((passableMask & (1 << i)) != 0) {
                    int[] off = SEARCH_OFFSETS[i];
                    return new BlockPos(base.getX() + off[0], base.getY() + off[1], base.getZ() + off[2]);
                }
            }
        }
        for (int i = Integer.SIZE; i < SEARCH_OFFSETS.length; i++) {
            int[] off = SEARCH_OFFSETS[i];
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

        if (gravePlaced) {
            return new BlockPos(base.getX(), Math.min(safeMaxY, base.getY() + 1), base.getZ());
        }
        return base;
    }

    /**
     * Locates the exact placed Gravestone block matching {@code isMatchingGrave}.
     *
     * <p>Follows Gravestone's {@code GraveUtils.getGraveStoneLocation} placement strategy first by
     * scanning straight up the world-border-clamped column from {@code max(minY + 1, origin.y)} to
     * {@code maxY} (catching void deaths below {@code minY} and deep-suffocation deaths where the
     * grave lands more than 4 blocks above {@code origin.y}), then falls back to a small local
     * neighborhood in case another mod shifted placement.
     */
    public static BlockPos findPlacedGravestonePos(
            BlockPos clampedOrigin,
            int minY,
            int maxY,
            Predicate<BlockPos> isMatchingGrave) {
        if (clampedOrigin == null || isMatchingGrave == null) {
            return null;
        }
        int ox = clampedOrigin.getX();
        int oy = clampedOrigin.getY();
        int oz = clampedOrigin.getZ();
        int startY = Math.max(minY + 1, Math.min(maxY, oy));
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int y = startY; y <= maxY; y++) {
            cursor.set(ox, y, oz);
            if (isMatchingGrave.test(cursor)) {
                return cursor.immutable();
            }
        }
        int localMinY = Math.max(minY, oy - 2);
        int localMaxY = Math.min(maxY, oy + 4);
        for (int dy = localMinY; dy <= localMaxY; dy++) {
            for (int dx = -2; dx <= 2; dx++) {
                for (int dz = -2; dz <= 2; dz++) {
                    if (dx == 0 && dz == 0 && dy >= startY) {
                        continue;
                    }
                    cursor.set(ox + dx, dy, oz + dz);
                    if (isMatchingGrave.test(cursor)) {
                        return cursor.immutable();
                    }
                }
            }
        }
        return null;
    }
}
