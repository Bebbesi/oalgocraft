package com.latexcraft.v3.audio;

import java.util.Arrays;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;

/**
 * Zero-allocation, memory-leak-free, thread-safe sound cooldown and spatial de-stacking gate for
 * LatexCraft v3.
 *
 * <p>Prevents audio spam and simultaneous voice stacking across blocks, fluids, portals, tanks,
 * showers, vacbeds, ambient FX, mobs, and bosses without storing any {@code Entity}, {@code Level},
 * or {@code BlockPos} object references. All backing tables are fixed-size primitive {@code long[]}
 * ring/hash caches ({@value #TABLE_SIZE} slots each, zero per-tick GC).
 *
 * <p>Strictly dedicated-server safe (zero {@code net.minecraft.client.*} imports).
 */
public final class LatexSoundThrottle {

    /** Power-of-two fixed primitive slot table size (zero GC, bounded memory forever). */
    public static final int TABLE_SIZE = 256;
    private static final int TABLE_MASK = TABLE_SIZE - 1;

    // Canonical channel identifiers
    public static final int CHANNEL_GOO_TRAP_SQUELCH = 1;
    public static final int CHANNEL_SOLID_GOO_SQUELCH = 2;
    public static final int CHANNEL_DECOR_LATEX_SQUEAK = 3;
    public static final int CHANNEL_GRATE_STEP_CLANK = 4;
    public static final int CHANNEL_PORTAL_HUM = 5;
    public static final int CHANNEL_TANK_HUM = 6;
    public static final int CHANNEL_SHOWER_SPRAY = 7;
    public static final int CHANNEL_SHOWER_HEAL = 8;
    public static final int CHANNEL_VACBED_PUMP = 9;
    public static final int CHANNEL_MOB_AMBIENT = 10;
    public static final int CHANNEL_CAVERN_AMBIENT = 11;
    public static final int CHANNEL_DECOR_INTERACT = 12;
    public static final int CHANNEL_MOB_ABILITY_TELEGRAPH = 13;
    public static final int CHANNEL_FLUID_SPLASH = 14;
    public static final int CHANNEL_MACHINE_AMBIENT = 15;

    // Calibrated default cooldown windows (ticks, 20 ticks = 1.0s)
    public static final long GOO_TRAP_SQUELCH_COOLDOWN_TICKS = 24L;
    public static final long SOLID_GOO_SQUELCH_COOLDOWN_TICKS = 28L;
    public static final long DECOR_SQUEAK_COOLDOWN_TICKS = 22L;
    public static final long GRATE_STEP_COOLDOWN_TICKS = 18L;
    public static final long PORTAL_HUM_COOLDOWN_TICKS = 100L;
    public static final long TANK_HUM_COOLDOWN_TICKS = 96L;
    public static final long SHOWER_SPRAY_COOLDOWN_TICKS = 52L;
    public static final long SHOWER_HEAL_COOLDOWN_TICKS = 50L;
    public static final long VACBED_PUMP_COOLDOWN_TICKS = 80L;
    public static final long MOB_AMBIENT_SPATIAL_COOLDOWN_TICKS = 50L;
    public static final long CAVERN_AMBIENT_COOLDOWN_TICKS = 110L;
    public static final long DECOR_INTERACT_COOLDOWN_TICKS = 12L;
    public static final long MOB_TELEGRAPH_COOLDOWN_TICKS = 24L;
    public static final long FLUID_SPLASH_ENTITY_COOLDOWN_TICKS = 36L;
    public static final long FLUID_SPLASH_SPATIAL_COOLDOWN_TICKS = 20L;
    public static final long MACHINE_AMBIENT_COOLDOWN_TICKS = 60L;

    /** Maximum allowed boss/ability playSound volume multiplier to prevent ear-blasting range bloat. */
    public static final float MAX_BOSS_CALL_VOLUME = 1.15F;

    /** Minimum recommended ambient sound interval (ticks) for Latex Dimension mobs (12s). */
    public static final int MIN_RECOMMENDED_MOB_AMBIENT_INTERVAL = 220;

    private static final SlotTable SERVER_ENTITY_TABLE = new SlotTable();
    private static final SlotTable SERVER_SPATIAL_TABLE = new SlotTable();
    private static final SlotTable SERVER_MOB_AMBIENT_TABLE = new SlotTable();
    private static final SlotTable CLIENT_SPATIAL_TABLE = new SlotTable();
    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);

    private LatexSoundThrottle() {}

    /** Idempotently attaches server-lifecycle cleanup listener on {@code NeoForge.EVENT_BUS}. */
    public static void registerGameEvents(IEventBus gameEventBus) {
        if (gameEventBus == null || !EVENTS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(LatexSoundThrottle::onServerStopped);
    }

    private static void onServerStopped(ServerStoppedEvent event) {
        clearAll();
    }

    /** Resets all primitive cooldown tables (for server stop, world unload, or deterministic tests). */
    public static void clearAll() {
        SERVER_ENTITY_TABLE.clear();
        SERVER_SPATIAL_TABLE.clear();
        SERVER_MOB_AMBIENT_TABLE.clear();
        CLIENT_SPATIAL_TABLE.clear();
    }

    /** Clamps boss/elite call-site playSound volume into a comfortable epic range ({@code <= 1.15F}). */
    public static float clampBossVolume(float rawVolume) {
        if (!Float.isFinite(rawVolume)) {
            return 0.85F;
        }
        return Math.clamp(rawVolume, 0.10F, MAX_BOSS_CALL_VOLUME);
    }

    // -------------------------------------------------------------------------
    // Pure-Java Primitive Cooldown Gates (Zero Allocations, Unit-Testable)
    // -------------------------------------------------------------------------

    /**
     * Enforces a per-entity cooldown for a given sound channel on the server side.
     * Prevents entities straddling 2–4 adjacent blocks from stacking duplicate sounds on one tick.
     */
    public static boolean tryAcquireEntityCooldown(
            long entityKey,
            int channelId,
            long gameTime,
            long cooldownTicks
    ) {
        long key = mixKey(entityKey, channelId);
        return SERVER_ENTITY_TABLE.tryAcquire(key, gameTime, cooldownTicks);
    }

    /**
     * Enforces a spatial region cooldown on the server side. Coordinates are quantized by
     * {@code cellShift} (e.g., {@code 3} = 8x8x8 blocks, {@code 4} = 16x16x16 chunk section)
     * so clusters of showers, vacbeds, or pools never stack simultaneous identical sounds.
     */
    public static boolean tryAcquireServerSpatialCooldown(
            int dimensionHash,
            int bx,
            int by,
            int bz,
            int cellShift,
            int channelId,
            long gameTime,
            long cooldownTicks
    ) {
        long key = packSpatialKey(dimensionHash, bx, by, bz, cellShift, channelId);
        return SERVER_SPATIAL_TABLE.tryAcquire(key, gameTime, cooldownTicks);
    }

    /**
     * Enforces a spatial region cooldown specifically for mob ambient voice calls so crowds of
     * mobs in a Latex Dimension forest or cavern never chorus-spam overlapping ambient sounds.
     */
    public static boolean tryAcquireMobAmbientSpatialSlot(
            int dimensionHash,
            int bx,
            int by,
            int bz,
            long gameTime,
            long cooldownTicks
    ) {
        long key = packSpatialKey(dimensionHash, bx, by, bz, 4, CHANNEL_MOB_AMBIENT);
        return SERVER_MOB_AMBIENT_TABLE.tryAcquire(key, gameTime, cooldownTicks);
    }

    /**
     * Enforces a client-side spatial cooldown (e.g. portals, tanks, cavern ambient FX) without
     * referencing any server classes or allocating objects.
     */
    public static boolean tryAcquireClientSpatialCooldown(
            int dimensionHash,
            int bx,
            int by,
            int bz,
            int cellShift,
            int channelId,
            long gameTime,
            long cooldownTicks
    ) {
        long key = packSpatialKey(dimensionHash, bx, by, bz, cellShift, channelId);
        return CLIENT_SPATIAL_TABLE.tryAcquire(key, gameTime, cooldownTicks);
    }

    // -------------------------------------------------------------------------
    // Ergonomic Minecraft Entity / Level / BlockPos Wrappers
    // -------------------------------------------------------------------------

    public static boolean tryAcquireEntityCooldown(
            Entity entity,
            int channelId,
            long cooldownTicks
    ) {
        if (entity == null) {
            return false;
        }
        Level level = entity.level();
        if (level == null) {
            return false;
        }
        UUID uuid = entity.getUUID();
        long entityKey = uuid.getMostSignificantBits() ^ Long.rotateLeft(uuid.getLeastSignificantBits(), 17);
        return tryAcquireEntityCooldown(entityKey, channelId, level.getGameTime(), cooldownTicks);
    }

    public static boolean tryAcquireBlockSpatialCooldown(
            Level level,
            BlockPos pos,
            int cellShift,
            int channelId,
            long cooldownTicks
    ) {
        if (level == null || pos == null) {
            return false;
        }
        int dimHash = level.dimension().identifier().hashCode();
        long gameTime = level.getGameTime();
        if (level.isClientSide()) {
            return tryAcquireClientSpatialCooldown(
                    dimHash, pos.getX(), pos.getY(), pos.getZ(), cellShift, channelId, gameTime, cooldownTicks);
        }
        return tryAcquireServerSpatialCooldown(
                dimHash, pos.getX(), pos.getY(), pos.getZ(), cellShift, channelId, gameTime, cooldownTicks);
    }

    /**
     * Spatial anti-chorus gate for {@code Mob#playAmbientSound()} overrides.
     * Allows at most one ambient voice per 16x16x16 section every
     * {@value #MOB_AMBIENT_SPATIAL_COOLDOWN_TICKS} ticks.
     */
    public static boolean tryAcquireMobAmbientSlot(Entity mob) {
        if (mob == null) {
            return false;
        }
        Level level = mob.level();
        if (level == null || level.isClientSide()) {
            return false;
        }
        int dimHash = level.dimension().identifier().hashCode();
        return tryAcquireMobAmbientSpatialSlot(
                dimHash,
                mob.getBlockX(),
                mob.getBlockY(),
                mob.getBlockZ(),
                level.getGameTime(),
                MOB_AMBIENT_SPATIAL_COOLDOWN_TICKS
        );
    }

    // -------------------------------------------------------------------------
    // Hashing & Fixed Primitive Slot Table
    // -------------------------------------------------------------------------

    static long packSpatialKey(int dimHash, int bx, int by, int bz, int cellShift, int channelId) {
        int shift = Math.clamp(cellShift, 0, 8);
        long cx = (bx >> shift) & 0x3FFFFFL;
        long cy = ((by >> shift) + 1024) & 0x7FFL;
        long cz = (bz >> shift) & 0x3FFFFFL;
        long packed = (cx << 33) | (cy << 22) | cz;
        long mixed = packed ^ ((long) dimHash * 0x9E3779B97F4A7C15L) ^ ((long) channelId * 0xBF58476D1CE4E5B9L);
        return mix64(mixed);
    }

    private static long mixKey(long raw, int channelId) {
        return mix64(raw ^ ((long) channelId * 0x9E3779B97F4A7C15L));
    }

    private static long mix64(long z) {
        z = (z ^ (z >>> 30)) * 0xBF58476D1CE4E5B9L;
        z = (z ^ (z >>> 27)) * 0x94D049BB133111EBL;
        long out = z ^ (z >>> 31);
        return out == 0L ? 1L : out;
    }

    private static final class SlotTable {
        private final long[] keys = new long[TABLE_SIZE];
        private final long[] lastTicks = new long[TABLE_SIZE];

        SlotTable() {
            Arrays.fill(lastTicks, Long.MIN_VALUE);
        }

        synchronized boolean tryAcquire(long key, long gameTime, long cooldownTicks) {
            long safeCooldown = Math.max(1L, cooldownTicks);
            int slot = (int) (key & TABLE_MASK);
            long prevKey = keys[slot];
            long prevTick = lastTicks[slot];
            if (prevKey == key && prevTick != Long.MIN_VALUE
                    && gameTime >= prevTick && (gameTime - prevTick) < safeCooldown) {
                return false;
            }
            keys[slot] = key;
            lastTicks[slot] = gameTime;
            return true;
        }

        synchronized void clear() {
            Arrays.fill(keys, 0L);
            Arrays.fill(lastTicks, Long.MIN_VALUE);
        }
    }
}
