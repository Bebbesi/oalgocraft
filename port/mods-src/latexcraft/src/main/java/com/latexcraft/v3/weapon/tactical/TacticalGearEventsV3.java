package com.latexcraft.v3.weapon.tactical;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.living.LivingFallEvent;
import net.neoforged.neoforge.event.entity.living.LivingShieldBlockEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import org.jetbrains.annotations.Nullable;

/**
 * Common NeoForge game-bus event listeners and bounded runtime state for Wave 2 Tactical Gear:
 * <ul>
 *   <li>{@link LivingShieldBlockEvent} -> dispatches ballistic knockback + black-goo counter for
 *       {@link FerroPolymerRiotShieldItem} and glowing prismatic Absorption pulse for
 *       {@link PrismaticBarrierAegisItem}.</li>
 *   <li>{@link LivingFallEvent} -> applies elastic fall-damage cushioning after grappling hook
 *       swings (plus light passive cushioning while holding the hook).</li>
 *   <li>{@link ServerStoppedEvent} -> clears all per-player UUID tables (zero memory leaks, zero
 *       retained {@code Entity}/{@code Level} references).</li>
 * </ul>
 */
public final class TacticalGearEventsV3 {

    private static final int MAX_TRACKED_PLAYERS = 2048;

    private static final DustParticleOptions CUSHION_CYAN = new DustParticleOptions(0x38E6F2, 0.95F);
    private static final DustParticleOptions CUSHION_BLACK =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 0.90F);

    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);
    private static final ConcurrentHashMap<UUID, Integer> ACTIVE_HOOK_IDS = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<UUID, Long> GRAPPLE_CUSHION_UNTIL_TICK = new ConcurrentHashMap<>();

    private TacticalGearEventsV3() {}

    /** Idempotently attaches Tactical Gear V3 game-bus listeners onto {@code NeoForge.EVENT_BUS}. */
    public static void registerGameEvents(IEventBus gameEventBus) {
        if (gameEventBus == null || !EVENTS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(TacticalGearEventsV3::onLivingShieldBlock);
        gameEventBus.addListener(TacticalGearEventsV3::onLivingFall);
        gameEventBus.addListener(TacticalGearEventsV3::onServerStopped);
    }

    static void registerActiveHook(UUID playerId, int hookEntityId) {
        if (playerId == null) {
            return;
        }
        if (ACTIVE_HOOK_IDS.size() > MAX_TRACKED_PLAYERS) {
            ACTIVE_HOOK_IDS.clear();
        }
        ACTIVE_HOOK_IDS.put(playerId, hookEntityId);
    }

    static void clearActiveHookIfMatches(UUID playerId, int hookEntityId) {
        if (playerId == null) {
            return;
        }
        ACTIVE_HOOK_IDS.remove(playerId, hookEntityId);
    }

    static @Nullable ElastomerGrappleHookEntity findActiveHook(ServerLevel level, UUID playerId) {
        if (level == null || playerId == null) {
            return null;
        }
        Integer id = ACTIVE_HOOK_IDS.get(playerId);
        if (id == null) {
            return null;
        }
        Entity found = level.getEntity(id);
        if (found instanceof ElastomerGrappleHookEntity hook && !hook.isRemoved()) {
            return hook;
        }
        ACTIVE_HOOK_IDS.remove(playerId, id);
        return null;
    }

    static void grantGrappleCushion(Player player) {
        if (player == null || player.level().isClientSide()) {
            return;
        }
        if (GRAPPLE_CUSHION_UNTIL_TICK.size() > MAX_TRACKED_PLAYERS) {
            GRAPPLE_CUSHION_UNTIL_TICK.clear();
        }
        long expiresAt = player.level().getGameTime() + TacticalGearMath.GRAPPLE_CUSHION_WINDOW_TICKS;
        GRAPPLE_CUSHION_UNTIL_TICK.put(player.getUUID(), expiresAt);
    }

    static boolean hasActiveGrappleCushion(Player player) {
        if (player == null) {
            return false;
        }
        Long expiresAt = GRAPPLE_CUSHION_UNTIL_TICK.get(player.getUUID());
        if (expiresAt == null) {
            return false;
        }
        long now = player.level().getGameTime();
        if (now > expiresAt) {
            GRAPPLE_CUSHION_UNTIL_TICK.remove(player.getUUID(), expiresAt);
            return false;
        }
        return true;
    }

    private static void onLivingShieldBlock(LivingShieldBlockEvent event) {
        if (!event.getBlocked()) {
            return;
        }
        LivingEntity defender = event.getEntity();
        if (defender == null || defender.level().isClientSide()) {
            return;
        }
        ItemStack blockingStack = defender.getItemBlockingWith();
        if (blockingStack == null || blockingStack.isEmpty()) {
            return;
        }
        if (blockingStack.getItem() instanceof FerroPolymerRiotShieldItem) {
            FerroPolymerRiotShieldItem.onBlockedHit(event, defender);
        } else if (blockingStack.getItem() instanceof PrismaticBarrierAegisItem) {
            PrismaticBarrierAegisItem.onBlockedHit(event, defender);
        }
    }

    private static void onLivingFall(LivingFallEvent event) {
        LivingEntity entity = event.getEntity();
        if (!(entity instanceof Player player) || player.level().isClientSide()) {
            return;
        }
        double rawDist = event.getDistance();
        if (rawDist <= 3.0) {
            return;
        }

        boolean activeCushion = hasActiveGrappleCushion(player);
        boolean holdingHook = player.getMainHandItem().getItem() instanceof ElastomerGrapplingHookItem
                || player.getOffhandItem().getItem() instanceof ElastomerGrapplingHookItem;
        if (!activeCushion && !holdingHook) {
            return;
        }

        double cushionedDist = TacticalGearMath.computeCushionedFallDistance(rawDist, activeCushion);
        float cushionedMult = TacticalGearMath.computeCushionedFallMultiplier(
                event.getDamageMultiplier(),
                rawDist,
                activeCushion,
                holdingHook
        );
        event.setDistance(cushionedDist);
        event.setDamageMultiplier(cushionedMult);

        if (activeCushion) {
            // Consume cushion on landing and play elastic cushion feedback
            GRAPPLE_CUSHION_UNTIL_TICK.remove(player.getUUID());
            if (player.level() instanceof ServerLevel serverLevel && rawDist >= 4.5) {
                serverLevel.sendParticles(
                        CUSHION_CYAN,
                        player.getX(),
                        player.getY() + 0.12,
                        player.getZ(),
                        8,
                        0.45,
                        0.08,
                        0.45,
                        0.02
                );
                serverLevel.sendParticles(
                        CUSHION_BLACK,
                        player.getX(),
                        player.getY() + 0.10,
                        player.getZ(),
                        6,
                        0.40,
                        0.06,
                        0.40,
                        0.02
                );
                if (LatexSoundThrottle.tryAcquireEntityCooldown(
                        player,
                        TacticalGearMath.SOUND_CHANNEL_GRAPPLE_CUSHION,
                        16L
                )) {
                    serverLevel.playSound(
                            null,
                            player.getX(),
                            player.getY(),
                            player.getZ(),
                            ModSounds.RUBBER_BOUNCE.get(),
                            SoundSource.PLAYERS,
                            0.60F,
                            1.18F
                    );
                }
            }
        }
    }

    private static void onServerStopped(ServerStoppedEvent event) {
        clearState();
    }

    /** Clears all runtime tracking tables (for server shutdown or deterministic tests). */
    public static void clearState() {
        ACTIVE_HOOK_IDS.clear();
        GRAPPLE_CUSHION_UNTIL_TICK.clear();
    }
}
