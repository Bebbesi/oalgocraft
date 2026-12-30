package com.latexcraft.v2.mob.v3.boss.client;

import com.latexcraft.v2.mob.v3.boss.ChromeArchitectWardenMath;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 {@link LivingEntityRenderState} carrying synced combat phase, attack sequence progress,
 * twin-cannon arc-beam sweep angle, and Phase-2 Overload Overdrive intensity into
 * {@link ChromeArchitectWardenModel}.
 */
public class ChromeArchitectWardenRenderState extends LivingEntityRenderState {

    /** Current combat phase ({@code 1} = Containment, {@code 2} = Overload Overdrive). */
    public int bossPhase = ChromeArchitectWardenMath.PHASE_1_CONTAINMENT;

    /** Synced active attack ID ({@code 0}=idle, {@code 1}=arc beam, {@code 2}=slam, {@code 3}=overload pulse). */
    public int attackState = ChromeArchitectWardenMath.ATTACK_IDLE;

    /** Normalized attack progress in {@code [0.0, 1.0]}. */
    public float attackProgress = 0.0F;

    /** Sweeping horizontal angle offset in radians during the twin-cannon energy-arc beam attack. */
    public float beamSweepOffsetRad = 0.0F;

    /** Overdrive intensity in {@code [0.0, 1.0]} ({@code 1.0F} in Phase 2 Overload Overdrive). */
    public float overdriveIntensity = 0.0F;
}
