package com.oalgocraft.core.safety;

import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.player.Abilities;

/**
 * Computes server-side {@code ServerGamePacketListenerImpl.handlePlayerPositionChange} movement
 * thresholds so legitimate fast modded travel (Elytra rockets, spell dashes/blinks, riptide,
 * wind charges, modded jetpacks/creative flight, boosted movement-speed gear, and packet bursts
 * after transient server ticks where vanilla resets the packet counter to {@code 1} once
 * {@code packets > 5}) do not trigger {@code moved too quickly!} rubberbanding and log storms.
 *
 * <p>On-foot {@code moved wrongly!} ({@code 0.0625}) anti-clipping remains untouched; only
 * airborne flight ({@code isFallFlying() || abilities.flying}) receives a bounded {@code 1.0}
 * position discrepancy allowance.
 *
 * <p>Kill-switch: {@code -Doalgocraft.player.speedCheckFix=false}.
 */
public final class PlayerMovementThresholdHelper {
    /** 30 blocks/tick squared baseline ceiling for non-elytra players (vanilla is 100.0 = 10 b/t sq). */
    public static final float BASELINE_PLAYER_MOVED_TOO_QUICKLY_SQR = 900.0F;

    /** 50 blocks/tick squared ceiling for elytra, flight, spin-attack, impulse grace, or high-speed buffs. */
    public static final float FAST_MOVEMENT_MOVED_TOO_QUICKLY_SQR = 2_500.0F;

    /** 1.0 block squared discrepancy allowance while actively flying/gliding (vanilla is 0.0625). */
    public static final double FLIGHT_MOVED_WRONGLY_SQR = 1.0D;

    /** Minimum {@link Attributes#MOVEMENT_SPEED} (2x vanilla 0.10 base) to grant fast-movement ceiling. */
    public static final double FAST_ATTRIBUTE_SPEED_THRESHOLD = 0.20D;

    private static final boolean ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.player.speedCheckFix", "true"));

    private PlayerMovementThresholdHelper() {}

    public static float elytraMovedTooQuicklyThreshold(ServerPlayer player, float vanillaThreshold) {
        if (!ENABLED || player == null) {
            return vanillaThreshold;
        }
        return elytraMovedTooQuicklyThreshold(vanillaThreshold, true);
    }

    public static float nonElytraMovedTooQuicklyThreshold(ServerPlayer player, float vanillaThreshold) {
        if (!ENABLED || player == null) {
            return vanillaThreshold;
        }
        return nonElytraMovedTooQuicklyThreshold(isFastPlayerMovement(player), vanillaThreshold, true);
    }

    public static double movedWronglyThreshold(ServerPlayer player, double vanillaThreshold) {
        if (!ENABLED || player == null) {
            return vanillaThreshold;
        }
        return movedWronglyThreshold(isAirborneFlight(player), vanillaThreshold, true);
    }

    static float elytraMovedTooQuicklyThreshold(float vanillaThreshold, boolean enabled) {
        if (!enabled) {
            return vanillaThreshold;
        }
        return Math.max(vanillaThreshold, FAST_MOVEMENT_MOVED_TOO_QUICKLY_SQR);
    }

    static float nonElytraMovedTooQuicklyThreshold(
            boolean fastMovement, float vanillaThreshold, boolean enabled) {
        if (!enabled) {
            return vanillaThreshold;
        }
        float floor = fastMovement
                ? FAST_MOVEMENT_MOVED_TOO_QUICKLY_SQR
                : BASELINE_PLAYER_MOVED_TOO_QUICKLY_SQR;
        return Math.max(vanillaThreshold, floor);
    }

    static double movedWronglyThreshold(
            boolean airborneFlight, double vanillaThreshold, boolean enabled) {
        if (enabled && airborneFlight) {
            return Math.max(vanillaThreshold, FLIGHT_MOVED_WRONGLY_SQR);
        }
        return vanillaThreshold;
    }

    static boolean isAirborneFlight(ServerPlayer player) {
        if (player.isFallFlying()) {
            return true;
        }
        Abilities abilities = player.getAbilities();
        return abilities != null && abilities.flying;
    }

    static boolean isFastPlayerMovement(ServerPlayer player) {
        if (isAirborneFlight(player)
                || player.isAutoSpinAttack()
                || player.isInPostImpulseGraceTime()
                || player.hasEffect(MobEffects.LEVITATION)) {
            return true;
        }
        AttributeInstance speedAttr = player.getAttribute(Attributes.MOVEMENT_SPEED);
        return speedAttr != null && speedAttr.getValue() >= FAST_ATTRIBUTE_SPEED_THRESHOLD;
    }
}
