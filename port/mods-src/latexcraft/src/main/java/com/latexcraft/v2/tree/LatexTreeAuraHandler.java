package com.latexcraft.v2.tree;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.levelgen.Heightmap;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.PlayerTickEvent;

/**
 * Server-side canopy aura handler for the unique Latex Tree.
 *
 * <p>When a player stands beneath a Latex Tree canopy ({@code latex_tree_leaves} overhead AND
 * {@code latex_tree_log} nearby) for {@link LatexTreeConstants#CANOPY_AURA_REQUIRED_TICKS}
 * (~4 seconds / 80 ticks), the canopy coats the player in glossy black goo
 * ({@code goo_coated_black}), heals HP, and restores hunger + saturation with soothing
 * {@code goo_heal_pulse} SFX and black droplet shimmer particles.
 */
public final class LatexTreeAuraHandler {
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);
    private static final Map<UUID, AuraProgressState> PLAYER_AURA_STATE = new ConcurrentHashMap<>();

    private static final DustParticleOptions AMBIENT_SHIMMER =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 0.7f);
    private static final DustParticleOptions PULSE_SHIMMER =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.0f);

    private LatexTreeAuraHandler() {}

    /** Registers canopy aura tick and cleanup listeners on {@code NeoForge.EVENT_BUS}. Idempotent. */
    public static void register(IEventBus gameEventBus) {
        if (gameEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(LatexTreeAuraHandler::onPlayerTickPost);
        gameEventBus.addListener(LatexTreeAuraHandler::onEntityLeaveLevel);
        gameEventBus.addListener(LatexTreeAuraHandler::onServerStopped);
    }

    /** Clears tracked per-player canopy state (for tests or server shutdown). */
    public static void clearState() {
        PLAYER_AURA_STATE.clear();
    }

    private static void onServerStopped(ServerStoppedEvent event) {
        clearState();
    }

    private static void onEntityLeaveLevel(EntityLeaveLevelEvent event) {
        if (!event.getLevel().isClientSide() && event.getEntity() instanceof Player player) {
            PLAYER_AURA_STATE.remove(player.getUUID());
        }
    }

    private static void onPlayerTickPost(PlayerTickEvent.Post event) {
        Player player = event.getEntity();
        if (!(player instanceof ServerPlayer serverPlayer)) {
            return;
        }
        if (!serverPlayer.isAlive() || serverPlayer.isSpectator()) {
            PLAYER_AURA_STATE.remove(serverPlayer.getUUID());
            return;
        }

        // Throttled 10-tick (0.5s) cadence for lightweight world scanning.
        if ((serverPlayer.tickCount % LatexTreeConstants.CANOPY_AURA_SCAN_INTERVAL_TICKS) != 0) {
            return;
        }

        ServerLevel level = serverPlayer.level();
        BlockPos feetPos = serverPlayer.blockPosition();
        int overheadLeaves = countOverheadLeaves(level, feetPos);
        int nearbyLogs = overheadLeaves > 0 ? countNearbyLogs(level, feetPos) : 0;
        boolean underCanopy = LatexTreeMath.isUnderLatexCanopy(overheadLeaves, nearbyLogs);

        UUID uuid = serverPlayer.getUUID();
        AuraProgressState state = PLAYER_AURA_STATE.get(uuid);
        if (!underCanopy) {
            if (state == null) {
                return;
            }
            state.auraTicks = LatexTreeMath.advanceAuraProgress(
                    state.auraTicks,
                    false,
                    LatexTreeConstants.CANOPY_AURA_SCAN_INTERVAL_TICKS,
                    LatexTreeConstants.CANOPY_AURA_REQUIRED_TICKS
            );
            if (state.auraTicks <= 0) {
                PLAYER_AURA_STATE.remove(uuid);
            } else {
                state.ticksSinceLastPulse += LatexTreeConstants.CANOPY_AURA_SCAN_INTERVAL_TICKS;
            }
            return;
        }

        if (state == null) {
            state = new AuraProgressState();
            PLAYER_AURA_STATE.put(uuid, state);
        }

        int previousTicks = state.auraTicks;
        state.auraTicks = LatexTreeMath.advanceAuraProgress(
                state.auraTicks,
                true,
                LatexTreeConstants.CANOPY_AURA_SCAN_INTERVAL_TICKS,
                LatexTreeConstants.CANOPY_AURA_REQUIRED_TICKS
        );

        if (state.auraTicks <= 0) {
            PLAYER_AURA_STATE.remove(uuid);
            return;
        }

        // Trigger immediately on the tick we first reach full charge, then every pulse interval.
        boolean justCharged = previousTicks < LatexTreeConstants.CANOPY_AURA_REQUIRED_TICKS
                && state.auraTicks >= LatexTreeConstants.CANOPY_AURA_REQUIRED_TICKS;
        if (justCharged) {
            state.ticksSinceLastPulse = LatexTreeConstants.CANOPY_AURA_PULSE_INTERVAL_TICKS;
        } else {
            state.ticksSinceLastPulse += LatexTreeConstants.CANOPY_AURA_SCAN_INTERVAL_TICKS;
        }

        if (underCanopy && !LatexTreeMath.isAuraCharged(state.auraTicks, LatexTreeConstants.CANOPY_AURA_REQUIRED_TICKS)) {
            // Subtle rising glossy black droplet shimmer while charging under the canopy.
            level.sendParticles(
                    AMBIENT_SHIMMER,
                    serverPlayer.getX(),
                    serverPlayer.getY() + 1.4,
                    serverPlayer.getZ(),
                    3,
                    0.45,
                    0.5,
                    0.45,
                    0.01
            );
            return;
        }

        if (underCanopy && LatexTreeMath.shouldTriggerAuraPulse(
                state.auraTicks,
                LatexTreeConstants.CANOPY_AURA_REQUIRED_TICKS,
                state.ticksSinceLastPulse,
                LatexTreeConstants.CANOPY_AURA_PULSE_INTERVAL_TICKS
        )) {
            state.ticksSinceLastPulse = 0;
            applyCanopyRestorativePulse(level, serverPlayer);
        }
    }

    private static void applyCanopyRestorativePulse(ServerLevel level, ServerPlayer player) {
        // 1. Coat player in glossy black goo (goo_coated_black)
        ModEffectsV2.applyBlackGooCoating(
                player,
                LatexTreeConstants.CANOPY_GOO_COAT_DURATION_TICKS,
                0
        );

        // 2. Heal HP
        if (player.getHealth() < player.getMaxHealth()) {
            player.heal(LatexTreeConstants.CANOPY_HEAL_AMOUNT);
        }

        // 3. Feed hunger + saturation
        if (player.getFoodData().needsFood() || player.getFoodData().getSaturationLevel() < 6.0f) {
            player.getFoodData().eat(
                    LatexTreeConstants.CANOPY_FOOD_RESTORE,
                    LatexTreeConstants.CANOPY_SATURATION_RESTORE
            );
        }

        // 4. Soothing goo_heal_pulse SFX + glossy black droplet shimmer burst
        level.playSound(
                null,
                player.blockPosition(),
                ModSoundsV2.GOO_HEAL_PULSE.get(),
                SoundSource.PLAYERS,
                0.42f,
                0.95f + level.getRandom().nextFloat() * 0.1f
        );
        level.sendParticles(
                PULSE_SHIMMER,
                player.getX(),
                player.getY() + 1.15,
                player.getZ(),
                14,
                0.55,
                0.75,
                0.55,
                0.03
        );
    }

    /**
     * Checks a 3x3 column above {@code feetPos} (Y+2..Y+12) for {@code latex_tree_leaves}.
     * Short-circuits columns under open sky via the O(1) {@code MOTION_BLOCKING} heightmap
     * (which includes leaves) and returns on first leaf match.
     */
    private static int countOverheadLeaves(ServerLevel level, BlockPos feetPos) {
        Block leavesBlock = ModLatexTreeV2.LATEX_TREE_LEAVES.get();
        int baseX = feetPos.getX();
        int baseY = feetPos.getY();
        int baseZ = feetPos.getZ();
        int minY = baseY + LatexTreeConstants.CANOPY_OVERHEAD_MIN_Y;
        int maxY = baseY + LatexTreeConstants.CANOPY_OVERHEAD_MAX_Y;
        BlockPos.MutableBlockPos cursor = null;

        for (int dx = -1; dx <= 1; dx++) {
            int x = baseX + dx;
            for (int dz = -1; dz <= 1; dz++) {
                int z = baseZ + dz;
                int highestBlockY = level.getHeight(Heightmap.Types.MOTION_BLOCKING, x, z) - 1;
                if (highestBlockY < minY) {
                    continue;
                }
                if (cursor == null) {
                    cursor = new BlockPos.MutableBlockPos();
                }
                int scanMaxY = Math.min(maxY, highestBlockY);
                for (int y = minY; y <= scanMaxY; y++) {
                    cursor.set(x, y, z);
                    if (level.getBlockState(cursor).is(leavesBlock)) {
                        return 1;
                    }
                }
            }
        }
        return 0;
    }

    /**
     * Scans a bounded volume around {@code feetPos} for a nearby {@code latex_tree_log} trunk.
     * Short-circuits on first match.
     */
    private static int countNearbyLogs(ServerLevel level, BlockPos feetPos) {
        Block logBlock = ModLatexTreeV2.LATEX_TREE_LOG.get();
        int rXZ = LatexTreeConstants.CANOPY_LOG_SEARCH_RADIUS_XZ;
        int rY = LatexTreeConstants.CANOPY_LOG_SEARCH_RADIUS_Y;
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int dy = -2; dy <= rY; dy++) {
            for (int dx = -rXZ; dx <= rXZ; dx++) {
                for (int dz = -rXZ; dz <= rXZ; dz++) {
                    cursor.set(feetPos.getX() + dx, feetPos.getY() + dy, feetPos.getZ() + dz);
                    if (level.getBlockState(cursor).is(logBlock)) {
                        return 1;
                    }
                }
            }
        }
        return 0;
    }

    private static final class AuraProgressState {
        int auraTicks;
        int ticksSinceLastPulse;
    }
}
