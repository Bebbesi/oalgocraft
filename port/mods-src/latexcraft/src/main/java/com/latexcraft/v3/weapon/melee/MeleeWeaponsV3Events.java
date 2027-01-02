package com.latexcraft.v3.weapon.melee;

import com.latexcraft.v2.ModSoundsV2;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.player.Player;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.entity.living.LivingEquipmentChangeEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.PlayerTickEvent;

/**
 * Bounded, zero-leak server-side state manager for V3 melee weapon timed buffs (Pressurized Latex
 * Sawblade Overdrive Rev and Fanatic Censer Scythe melee-siphon throttle).
 *
 * <p>Stores only primitive {@code long} game ticks keyed by entity {@link UUID} (never retaining
 * {@code Entity} or {@code Level} references) and guarantees immediate transient attribute cleanup
 * on timer expiry, hotbar swap, death, level leave, or server stop.
 */
public final class MeleeWeaponsV3Events {

    private static final int MAX_TRACKED_PLAYERS = 256;
    private static final long PRUNE_INTERVAL_TICKS = 200L;

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);
    private static final AtomicLong LAST_PRUNE_TICK = new AtomicLong(Long.MIN_VALUE);

    private static final ConcurrentHashMap<UUID, Long> SAWBLADE_OVERDRIVE_UNTIL = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<UUID, Long> SCYTHE_MELEE_SIPHON_LAST = new ConcurrentHashMap<>();

    private static final DustParticleOptions OVERDRIVE_CYAN_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.SAWBLADE_PRESSURE_CYAN_RGB, 0.85F);
    private static final DustParticleOptions OVERDRIVE_AMBER_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.SAWBLADE_OVERDRIVE_AMBER_RGB, 0.78F);

    private MeleeWeaponsV3Events() {}

    /** Idempotently attaches server game-bus listeners on {@code NeoForge.EVENT_BUS}. */
    public static void register(IEventBus gameEventBus) {
        if (gameEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(MeleeWeaponsV3Events::onPlayerTickPost);
        gameEventBus.addListener(MeleeWeaponsV3Events::onEquipmentChange);
        gameEventBus.addListener(MeleeWeaponsV3Events::onEntityLeaveLevel);
        gameEventBus.addListener(MeleeWeaponsV3Events::onServerStopped);
    }

    /** Activates Pressurized Latex Sawblade Overdrive Rev for 4s (80 ticks) on {@code player}. */
    public static void activateSawbladeOverdrive(ServerLevel level, Player player) {
        if (level == null || player == null) {
            return;
        }
        long now = level.getGameTime();
        long until = now + MeleeWeaponsV3Math.SAWBLADE_OVERDRIVE_DURATION_TICKS;
        SAWBLADE_OVERDRIVE_UNTIL.put(player.getUUID(), until);
        syncOverdriveSpeedModifier(player, true);
        player.addEffect(new MobEffectInstance(
                MobEffects.HASTE,
                MeleeWeaponsV3Math.SAWBLADE_OVERDRIVE_DURATION_TICKS,
                0,
                true,
                false,
                true
        ));
        pruneIfNeeded(now);
    }

    /**
     * Returns {@code true} when {@code entity} currently has an active Overdrive Rev window AND is
     * holding a {@link PressurizedLatexSawbladeItem} in mainhand.
     */
    public static boolean isSawbladeOverdriveActive(LivingEntity entity) {
        if (entity == null || SAWBLADE_OVERDRIVE_UNTIL.isEmpty()) {
            return false;
        }
        if (!(entity.getMainHandItem().getItem() instanceof PressurizedLatexSawbladeItem)) {
            return false;
        }
        Long until = SAWBLADE_OVERDRIVE_UNTIL.get(entity.getUUID());
        if (until == null || entity.level() == null) {
            return false;
        }
        return MeleeWeaponsV3Math.isOverdriveTickActive(entity.level().getGameTime(), until);
    }

    /** Enforces a short per-wielder cooldown on Fanatic Scythe passive melee siphon heals. */
    public static boolean tryAcquireScytheMeleeSiphon(ServerLevel level, LivingEntity attacker) {
        if (level == null || attacker == null) {
            return false;
        }
        long now = level.getGameTime();
        UUID uuid = attacker.getUUID();
        Long prev = SCYTHE_MELEE_SIPHON_LAST.get(uuid);
        if (prev != null && now >= prev && (now - prev) < MeleeWeaponsV3Math.SCYTHE_MELEE_SIPHON_COOLDOWN_TICKS) {
            return false;
        }
        SCYTHE_MELEE_SIPHON_LAST.put(uuid, now);
        pruneIfNeeded(now);
        return true;
    }

    /** Clears all tracking state (used on server stop and in unit tests). */
    public static void clearAll() {
        SAWBLADE_OVERDRIVE_UNTIL.clear();
        SCYTHE_MELEE_SIPHON_LAST.clear();
        LAST_PRUNE_TICK.set(Long.MIN_VALUE);
    }

    private static void onPlayerTickPost(PlayerTickEvent.Post event) {
        if (SAWBLADE_OVERDRIVE_UNTIL.isEmpty()) {
            return;
        }
        Player player = event.getEntity();
        if (!(player.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        UUID uuid = player.getUUID();
        Long until = SAWBLADE_OVERDRIVE_UNTIL.get(uuid);
        if (until == null) {
            return;
        }
        long now = serverLevel.getGameTime();
        boolean holdingSaw = player.getMainHandItem().getItem() instanceof PressurizedLatexSawbladeItem;
        if (!player.isAlive() || player.isSpectator()
                || !MeleeWeaponsV3Math.isOverdriveTickActive(now, until)) {
            SAWBLADE_OVERDRIVE_UNTIL.remove(uuid);
            syncOverdriveSpeedModifier(player, false);
            return;
        }

        // Toggle speed modifier cleanly if player switches slots mid-rev
        syncOverdriveSpeedModifier(player, holdingSaw);
        if (!holdingSaw) {
            return;
        }

        if ((now % MeleeWeaponsV3Math.SAWBLADE_OVERDRIVE_PARTICLE_INTERVAL_TICKS) == 0L) {
            double yawRad = Math.toRadians(player.getYRot());
            double fx = -Math.sin(yawRad);
            double fz = Math.cos(yawRad);
            double px = player.getX() + fx * 0.75;
            double py = player.getY() + 1.05;
            double pz = player.getZ() + fz * 0.75;
            serverLevel.sendParticles(OVERDRIVE_CYAN_DUST, px, py, pz, 2, 0.14, 0.12, 0.14, 0.02);
            serverLevel.sendParticles(OVERDRIVE_AMBER_DUST, px, py + 0.08, pz, 1, 0.12, 0.10, 0.12, 0.02);
            serverLevel.sendParticles(ParticleTypes.SMOKE, px, py, pz, 1, 0.08, 0.06, 0.08, 0.01);

            MeleeWeaponsV3Combat.playThrottledCombatSound(
                    serverLevel,
                    player,
                    px,
                    py,
                    pz,
                    ModSoundsV2.VACBED_HISS.get(),
                    MeleeWeaponsV3Math.SOUND_CHANNEL_SAWBLADE_REV,
                    MeleeWeaponsV3Math.SAWBLADE_REV_SFX_COOLDOWN_TICKS,
                    MeleeWeaponsV3Math.SAWBLADE_REV_SFX_COOLDOWN_TICKS,
                    0.34F,
                    1.38F + serverLevel.getRandom().nextFloat() * 0.10F
            );
        }
    }

    private static void onEquipmentChange(LivingEquipmentChangeEvent event) {
        if (event.getSlot() != EquipmentSlot.MAINHAND) {
            return;
        }
        LivingEntity entity = event.getEntity();
        if (entity.level().isClientSide()) {
            return;
        }
        boolean nowHoldingSaw = event.getTo().getItem() instanceof PressurizedLatexSawbladeItem;
        if (!nowHoldingSaw) {
            syncOverdriveSpeedModifier(entity, false);
        } else if (isSawbladeOverdriveActive(entity)) {
            syncOverdriveSpeedModifier(entity, true);
        }
    }

    private static void onEntityLeaveLevel(EntityLeaveLevelEvent event) {
        if (!event.getLevel().isClientSide()) {
            UUID uuid = event.getEntity().getUUID();
            SAWBLADE_OVERDRIVE_UNTIL.remove(uuid);
            SCYTHE_MELEE_SIPHON_LAST.remove(uuid);
            if (event.getEntity() instanceof LivingEntity living) {
                syncOverdriveSpeedModifier(living, false);
            }
        }
    }

    private static void onServerStopped(ServerStoppedEvent event) {
        clearAll();
    }

    private static void syncOverdriveSpeedModifier(LivingEntity entity, boolean active) {
        AttributeInstance instance = entity.getAttribute(Attributes.ATTACK_SPEED);
        if (instance == null) {
            return;
        }
        if (active) {
            if (!instance.hasModifier(MeleeWeaponsV3Ids.SAWBLADE_OVERDRIVE_SPEED_ID)) {
                instance.addOrUpdateTransientModifier(new AttributeModifier(
                        MeleeWeaponsV3Ids.SAWBLADE_OVERDRIVE_SPEED_ID,
                        MeleeWeaponsV3Math.SAWBLADE_OVERDRIVE_SPEED_BONUS,
                        AttributeModifier.Operation.ADD_VALUE
                ));
            }
        } else if (instance.hasModifier(MeleeWeaponsV3Ids.SAWBLADE_OVERDRIVE_SPEED_ID)) {
            instance.removeModifier(MeleeWeaponsV3Ids.SAWBLADE_OVERDRIVE_SPEED_ID);
        }
    }

    private static void pruneIfNeeded(long now) {
        if (SAWBLADE_OVERDRIVE_UNTIL.size() <= MAX_TRACKED_PLAYERS
                && SCYTHE_MELEE_SIPHON_LAST.size() <= MAX_TRACKED_PLAYERS) {
            return;
        }
        long last = LAST_PRUNE_TICK.get();
        if (last != Long.MIN_VALUE && now >= last && (now - last) < PRUNE_INTERVAL_TICKS) {
            return;
        }
        if (!LAST_PRUNE_TICK.compareAndSet(last, now)) {
            return;
        }
        SAWBLADE_OVERDRIVE_UNTIL.entrySet().removeIf(
                e -> !MeleeWeaponsV3Math.isOverdriveTickActive(now, e.getValue()));
        SCYTHE_MELEE_SIPHON_LAST.entrySet().removeIf(
                e -> now < e.getValue() || (now - e.getValue()) > 600L);
    }
}
