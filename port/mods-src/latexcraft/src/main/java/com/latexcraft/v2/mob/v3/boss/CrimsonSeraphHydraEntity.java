package com.latexcraft.v2.mob.v3.boss;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerBossEvent;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.world.BossEvent;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;

/**
 * Boss 4: {@code latexcraft:crimson_seraph_hydra} — persistent crimson sanctuary multi-phase boss.
 *
 * <p>Majestic 3-headed articulated serpent-seraph with twin feathered-crimson wings and 6 trailing
 * whip-tentacles. Features a {@link BossEvent.BossBarColor#RED} {@link BossEvent.BossBarOverlay#NOTCHED_10}
 * {@link ServerBossEvent}, {@code 350 HP}, boss persistence ({@link #removeWhenFarAway} {@code false}),
 * and 2 distinct combat phases:
 * <ul>
 *   <li><b>Phase 1 ({@code >= 50% HP}):</b> Telegraphed sweeping wing gusts + 3-head sequential
 *       triple-bite lunges.</li>
 *   <li><b>Phase 2 ({@code < 50% HP}):</b> Escalated wing gusts &amp; triple-bites plus crimson
 *       nova radial bursts and levitating hovering dive strikes.</li>
 * </ul>
 */
public class CrimsonSeraphHydraEntity extends Monster {

    private static final EntityDataAccessor<Integer> DATA_PHASE =
            SynchedEntityData.defineId(CrimsonSeraphHydraEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ACTION_STATE =
            SynchedEntityData.defineId(CrimsonSeraphHydraEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ACTION_TIMER =
            SynchedEntityData.defineId(CrimsonSeraphHydraEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ACTIVE_HEAD =
            SynchedEntityData.defineId(CrimsonSeraphHydraEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ROAR_TIMER =
            SynchedEntityData.defineId(CrimsonSeraphHydraEntity.class, EntityDataSerializers.INT);

    private static final DustParticleOptions CRIMSON_SERAPH_DUST = new DustParticleOptions(0xE81C4F, 1.45F);
    private static final DustParticleOptions ROSE_HALO_DUST = new DustParticleOptions(0xFF6BA6, 1.25F);
    private static final DustParticleOptions OBSIDIAN_LATEX_DUST = new DustParticleOptions(0x1E1022, 1.35F);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> hostileTargetPredicate = this::isHostileTarget;
    private final BlockPos.MutableBlockPos scratchProbePos = new BlockPos.MutableBlockPos();
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(2);

    private int currentPhaseIndex = 0;
    private int wingGustCooldown = 50;
    private int tripleBiteCooldown = 35;
    private int crimsonNovaCooldown = 65;
    private int hoverDiveCooldown = 80;
    private int specialRecoveryTicks = 0;

    private int activeActionState = CrimsonSeraphHydraMath.ACTION_IDLE;
    private int activeActionElapsed = 0;
    private double hoverTargetY = Double.NaN;
    private double diveAimX;
    private double diveAimY;
    private double diveAimZ;

    private float lastSyncedBossProgress = -1.0F;

    public CrimsonSeraphHydraEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = CrimsonSeraphHydraMath.EXPERIENCE_REWARD;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                this.getDisplayName(),
                BossEvent.BossBarColor.RED,
                BossEvent.BossBarOverlay.NOTCHED_10
        );
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, CrimsonSeraphHydraMath.MAX_HEALTH)
                .add(Attributes.ARMOR, CrimsonSeraphHydraMath.ARMOR)
                .add(Attributes.KNOCKBACK_RESISTANCE, CrimsonSeraphHydraMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, CrimsonSeraphHydraMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, CrimsonSeraphHydraMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, CrimsonSeraphHydraMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, CrimsonSeraphHydraMath.STEP_HEIGHT);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE, 0);
        builder.define(DATA_ACTION_STATE, CrimsonSeraphHydraMath.ACTION_IDLE);
        builder.define(DATA_ACTION_TIMER, 0);
        builder.define(DATA_ACTIVE_HEAD, 0);
        builder.define(DATA_ROAR_TIMER, 0);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.08, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.72));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 24.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    // -------------------------------------------------------------------------
    // Change-Guarded SynchedEntityData & Ghost-Free ServerBossEvent Helpers
    // -------------------------------------------------------------------------

    private void setSyncedInt(EntityDataAccessor<Integer> key, int value) {
        if (this.entityData.get(key) != value) {
            this.entityData.set(key, value);
        }
    }

    private void syncBossBarProgress(float hpFrac) {
        if (this.lastSyncedBossProgress < 0.0F || Math.abs(hpFrac - this.lastSyncedBossProgress) > 0.002F) {
            this.lastSyncedBossProgress = hpFrac;
            this.bossEvent.setProgress(hpFrac);
        }
    }

    private void pruneStaleBossBarPlayers(ServerLevel level) {
        if (this.bossEvent.getPlayers().isEmpty()) {
            return;
        }
        this.stalePlayersScratch.clear();
        for (ServerPlayer player : this.bossEvent.getPlayers()) {
            if (player.isRemoved()
                    || player.level() != level
                    || player.distanceToSqr(this) > 192.0 * 192.0) {
                this.stalePlayersScratch.add(player);
            }
        }
        if (!this.stalePlayersScratch.isEmpty()) {
            for (int i = 0, n = this.stalePlayersScratch.size(); i < n; i++) {
                this.bossEvent.removePlayer(this.stalePlayersScratch.get(i));
            }
            this.stalePlayersScratch.clear();
        }
    }

    private void clearBossBar() {
        this.stalePlayersScratch.clear();
        this.lastSyncedBossProgress = 0.0F;
        this.bossEvent.setProgress(0.0F);
        this.bossEvent.setVisible(false);
        this.bossEvent.removeAllPlayers();
    }

    // -------------------------------------------------------------------------
    // Synced Client Animation Accessors
    // -------------------------------------------------------------------------

    public int getPhaseIndex() {
        return Math.clamp(this.entityData.get(DATA_PHASE), 0, 1);
    }

    public int getActionState() {
        return Math.clamp(this.entityData.get(DATA_ACTION_STATE), 0, CrimsonSeraphHydraMath.ACTION_DIVE_STRIKE);
    }

    public int getActionTimerTicks() {
        return Math.max(0, this.entityData.get(DATA_ACTION_TIMER));
    }

    /** {@code 0} = none, {@code 1} = left head, {@code 2} = center head, {@code 3} = right head. */
    public int getActiveHeadSlot() {
        return Math.clamp(this.entityData.get(DATA_ACTIVE_HEAD), 0, 3);
    }

    public float getRoarProgress(float partialTick) {
        int ticks = this.entityData.get(DATA_ROAR_TIMER);
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        float norm = Math.clamp(remaining / (float) CrimsonSeraphHydraMath.ROAR_DURATION_TICKS, 0.0F, 1.0F);
        return Mth.sin(norm * Mth.PI);
    }

    public float getActionProgress(float partialTick) {
        int state = getActionState();
        int ticks = getActionTimerTicks();
        if (state == CrimsonSeraphHydraMath.ACTION_IDLE || ticks <= 0) {
            return 0.0F;
        }
        float maxTicks = switch (state) {
            case CrimsonSeraphHydraMath.ACTION_WING_GUST -> CrimsonSeraphHydraMath.WING_GUST_DURATION_TICKS;
            case CrimsonSeraphHydraMath.ACTION_TRIPLE_BITE -> CrimsonSeraphHydraMath.TRIPLE_BITE_TOTAL_TICKS;
            case CrimsonSeraphHydraMath.ACTION_CRIMSON_NOVA -> CrimsonSeraphHydraMath.CRIMSON_NOVA_DURATION_TICKS;
            case CrimsonSeraphHydraMath.ACTION_HOVER_ASCENT -> CrimsonSeraphHydraMath.HOVER_ASCENT_TICKS;
            case CrimsonSeraphHydraMath.ACTION_DIVE_STRIKE -> CrimsonSeraphHydraMath.DIVE_MAX_TICKS;
            default -> 20.0F;
        };
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / maxTicks), 0.0F, 1.0F);
    }

    public float getHoverBlend() {
        int state = getActionState();
        if (state == CrimsonSeraphHydraMath.ACTION_HOVER_ASCENT || state == CrimsonSeraphHydraMath.ACTION_DIVE_STRIKE) {
            return 1.0F;
        }
        return this.isNoGravity() ? 1.0F : 0.0F;
    }

    // -------------------------------------------------------------------------
    // Tick & 2-Phase Seraph Hydra Combat AI
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnAmbientClientParticles();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel level) {
        super.customServerAiStep(level);

        int roar = this.entityData.get(DATA_ROAR_TIMER);
        if (roar > 0) {
            setSyncedInt(DATA_ROAR_TIMER, roar - 1);
        }

        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(level);
        }

        // Boss bar sync + Phase 2 escalation (< 50% HP)
        float hpFrac = CrimsonSeraphHydraMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);

        int nextPhase = CrimsonSeraphHydraMath.phaseIndexForHealth(this.getHealth(), this.getMaxHealth());
        if (CrimsonSeraphHydraMath.didEscalateToPhase2(this.currentPhaseIndex, nextPhase)) {
            onEscalateToPhase2(level);
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive()) {
            resetActiveAction();
            return;
        }

        if (this.specialRecoveryTicks > 0) {
            this.specialRecoveryTicks--;
        }

        // Continue any active multi-tick boss action cleanly
        if (this.activeActionState != CrimsonSeraphHydraMath.ACTION_IDLE) {
            tickActiveAction(level, target);
            return;
        }

        // Decrement attack cooldowns
        if (this.wingGustCooldown > 0) {
            this.wingGustCooldown--;
        }
        if (this.tripleBiteCooldown > 0) {
            this.tripleBiteCooldown--;
        }
        if (this.currentPhaseIndex >= 1) {
            if (this.crimsonNovaCooldown > 0) {
                this.crimsonNovaCooldown--;
            }
            if (this.hoverDiveCooldown > 0) {
                this.hoverDiveCooldown--;
            }
        }

        if (this.specialRecoveryTicks > 0) {
            return;
        }

        double distSq = this.distanceToSqr(target);

        // Phase 2 Priority 1: Crimson Nova Burst
        if (this.currentPhaseIndex >= 1
                && this.crimsonNovaCooldown <= 0
                && distSq <= sq(CrimsonSeraphHydraMath.CRIMSON_NOVA_RADIUS + 1.5)) {
            startAction(CrimsonSeraphHydraMath.ACTION_CRIMSON_NOVA, CrimsonSeraphHydraMath.CRIMSON_NOVA_DURATION_TICKS, 0);
            setSyncedInt(DATA_ROAR_TIMER, CrimsonSeraphHydraMath.CRIMSON_NOVA_TELEGRAPH_TICKS);
            this.getNavigation().stop();
            level.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.04F, 1.18F);
            return;
        }

        // Phase 2 Priority 2: Levitating Hover & Dive Strike
        if (this.currentPhaseIndex >= 1
                && this.hoverDiveCooldown <= 0
                && distSq >= sq(4.0)
                && distSq <= sq(22.0)) {
            startHoverAscent(level, target);
            return;
        }

        // Phase 1+ : Triple-Bite Lunges (close-mid range)
        if (this.tripleBiteCooldown <= 0 && distSq <= sq(CrimsonSeraphHydraMath.TRIPLE_BITE_REACH + 1.25)) {
            startAction(CrimsonSeraphHydraMath.ACTION_TRIPLE_BITE, CrimsonSeraphHydraMath.TRIPLE_BITE_TOTAL_TICKS, 1);
            this.getNavigation().stop();
            return;
        }

        // Phase 1+ : Sweeping Wing Gust (mid range crowd control & knockback)
        double gustRange = CrimsonSeraphHydraMath.wingGustRadius(this.currentPhaseIndex);
        if (this.wingGustCooldown <= 0 && distSq <= sq(gustRange + 1.5)) {
            startAction(CrimsonSeraphHydraMath.ACTION_WING_GUST, CrimsonSeraphHydraMath.WING_GUST_DURATION_TICKS, 0);
            this.getNavigation().stop();
            level.playSound(null, this.blockPosition(), ModSoundsV2.SWOOPER_SWOOP.get(), SoundSource.HOSTILE, 0.99F, 0.78F);
        }
    }

    private void startAction(int state, int durationTicks, int activeHead) {
        this.activeActionState = state;
        this.activeActionElapsed = 0;
        setSyncedInt(DATA_ACTION_STATE, state);
        setSyncedInt(DATA_ACTION_TIMER, durationTicks);
        setSyncedInt(DATA_ACTIVE_HEAD, activeHead);
    }

    private void resetActiveAction() {
        this.activeActionState = CrimsonSeraphHydraMath.ACTION_IDLE;
        this.activeActionElapsed = 0;
        this.hoverTargetY = Double.NaN;
        if (this.isNoGravity()) {
            this.setNoGravity(false);
        }
        setSyncedInt(DATA_ACTION_STATE, CrimsonSeraphHydraMath.ACTION_IDLE);
        setSyncedInt(DATA_ACTION_TIMER, 0);
        setSyncedInt(DATA_ACTIVE_HEAD, 0);
    }

    private void tickActiveAction(ServerLevel level, LivingEntity target) {
        this.activeActionElapsed++;
        this.getLookControl().setLookAt(target, 35.0F, 35.0F);
        int rem = Math.max(0, this.entityData.get(DATA_ACTION_TIMER) - 1);
        setSyncedInt(DATA_ACTION_TIMER, rem);

        switch (this.activeActionState) {
            case CrimsonSeraphHydraMath.ACTION_WING_GUST -> tickWingGust(level, target, rem);
            case CrimsonSeraphHydraMath.ACTION_TRIPLE_BITE -> tickTripleBite(level, target, rem);
            case CrimsonSeraphHydraMath.ACTION_CRIMSON_NOVA -> tickCrimsonNova(level, rem);
            case CrimsonSeraphHydraMath.ACTION_HOVER_ASCENT -> tickHoverAscent(level, target, rem);
            case CrimsonSeraphHydraMath.ACTION_DIVE_STRIKE -> tickDiveStrike(level, target, rem);
            default -> resetActiveAction();
        }
    }

    /** Phase 2 escalation roar & immediate halo flare. */
    private void onEscalateToPhase2(ServerLevel level) {
        this.currentPhaseIndex = 1;
        resetActiveAction();
        this.specialRecoveryTicks = CrimsonSeraphHydraMath.POST_PHASE_SHIFT_RECOVERY_TICKS;
        setSyncedInt(DATA_PHASE, 1);
        setSyncedInt(DATA_ROAR_TIMER, CrimsonSeraphHydraMath.ROAR_DURATION_TICKS);

        level.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.11F, 0.85F);
        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            spawnCrimsonRing(level, 4.5, 32, true);
            level.sendParticles(ParticleTypes.FLAME, this.getX(), this.getY() + 2.4, this.getZ(), 42, 1.4, 1.2, 1.4, 0.14);
        }
        // Push back crowding attackers cleanly on phase shift
        applyRadialPulse(level, 6.5, 8.0F, 1.45, false);
    }

    /** Sweeping Wing Gust: 14-tick wing-flare telegraph followed by sweeping crimson knockback gust. */
    private void tickWingGust(ServerLevel level, LivingEntity target, int remaining) {
        if (this.activeActionElapsed < CrimsonSeraphHydraMath.WING_GUST_TELEGRAPH_TICKS) {
            if ((this.activeActionElapsed % 3) == 0
                    && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
                spawnCrimsonRing(level, 2.5 + this.activeActionElapsed * 0.25, 16, false);
            }
            return;
        }
        if (this.activeActionElapsed == CrimsonSeraphHydraMath.WING_GUST_TELEGRAPH_TICKS) {
            double radius = CrimsonSeraphHydraMath.wingGustRadius(this.currentPhaseIndex);
            float dmg = CrimsonSeraphHydraMath.wingGustDamage(this.currentPhaseIndex);
            double kb = CrimsonSeraphHydraMath.wingGustKnockback(this.currentPhaseIndex);

            level.playSound(null, this.blockPosition(), ModSoundsV2.SWOOPER_SWOOP.get(), SoundSource.HOSTILE, 1.06F, 0.62F);
            if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
                spawnCrimsonRing(level, radius * 0.78, 30, true);
                level.sendParticles(ParticleTypes.CRIMSON_SPORE, this.getX(), this.getY() + 1.8, this.getZ(), 40, 2.5, 0.9, 2.5, 0.15);
            }
            applyRadialPulse(level, radius, dmg, kb, false);
        }
        if (remaining <= 0) {
            this.wingGustCooldown = CrimsonSeraphHydraMath.wingGustCooldown(this.currentPhaseIndex);
            this.specialRecoveryTicks = CrimsonSeraphHydraMath.GLOBAL_SPECIAL_RECOVERY_TICKS;
            resetActiveAction();
        }
    }

    /** Triple-Bite Lunges: Left head (t=4) -> Right head (t=11) -> Center alpha head (t=18). */
    private void tickTripleBite(ServerLevel level, LivingEntity target, int remaining) {
        int headSlot = CrimsonSeraphHydraMath.activeHeadForTripleBiteTick(this.activeActionElapsed - 1);
        setSyncedInt(DATA_ACTIVE_HEAD, headSlot);

        int stageOffset = (this.activeActionElapsed - 1) % CrimsonSeraphHydraMath.TRIPLE_BITE_STAGE_TICKS;
        if (stageOffset == 3) {
            // Short forward lunge impulse toward target
            double dx = target.getX() - this.getX();
            double dz = target.getZ() - this.getZ();
            double hDist = Math.max(0.5, Math.hypot(dx, dz));
            Vec3 vel = this.getDeltaMovement();
            this.setDeltaMovement(vel.x + dx / hDist * 0.34, vel.y + 0.06, vel.z + dz / hDist * 0.34);

            float pitch = switch (headSlot) {
                case 1 -> 1.15F;
                case 3 -> 1.05F;
                default -> 0.82F;
            };
            level.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(), SoundSource.HOSTILE, 0.92F, pitch);

            double reach = CrimsonSeraphHydraMath.TRIPLE_BITE_REACH;
            double reachSq = sq(reach);
            float dmg = CrimsonSeraphHydraMath.tripleBiteDamage(this.currentPhaseIndex, headSlot);
            AABB biteBox = this.getBoundingBox().inflate(reach * 0.72, 2.0, reach * 0.72);
            for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, biteBox, this.hostileTargetPredicate)) {
                if (this.distanceToSqr(victim) > reachSq) {
                    continue;
                }
                victim.hurtServer(level, this.damageSources().mobAttack(this), dmg);
                if (headSlot == 2) {
                    ModEffectsV2.applyBlackGooCoating(victim, 140, 0);
                    victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 0), this);
                }
                if (level.hasNearbyAlivePlayer(victim.getX(), victim.getY(), victim.getZ(), 64.0)) {
                    level.sendParticles(CRIMSON_SERAPH_DUST, victim.getX(), victim.getY() + 1.0, victim.getZ(), 10, 0.3, 0.3, 0.3, 0.08);
                }
            }
        }
        if (remaining <= 0) {
            this.tripleBiteCooldown = CrimsonSeraphHydraMath.tripleBiteCooldown(this.currentPhaseIndex);
            this.specialRecoveryTicks = CrimsonSeraphHydraMath.GLOBAL_SPECIAL_RECOVERY_TICKS;
            resetActiveAction();
        }
    }

    /** Phase 2 Crimson Nova Burst: 18-tick radiant halo charge -> expanding crimson shockwave. */
    private void tickCrimsonNova(ServerLevel level, int remaining) {
        if (this.activeActionElapsed < CrimsonSeraphHydraMath.CRIMSON_NOVA_TELEGRAPH_TICKS) {
            if ((this.activeActionElapsed % 3) == 0
                    && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
                double r = CrimsonSeraphHydraMath.CRIMSON_NOVA_RADIUS
                        * (0.30 + 0.70 * ((double) this.activeActionElapsed / CrimsonSeraphHydraMath.CRIMSON_NOVA_TELEGRAPH_TICKS));
                spawnCrimsonRing(level, r, 24, false);
            }
            return;
        }
        if (this.activeActionElapsed == CrimsonSeraphHydraMath.CRIMSON_NOVA_TELEGRAPH_TICKS) {
            level.playSound(null, this.blockPosition(), ModSoundsV2.SENTINEL_BEAM.get(), SoundSource.HOSTILE, 1.06F, 0.72F);
            level.playSound(null, this.blockPosition(), ModSoundsV2.JUGGERNAUT_SLAM.get(), SoundSource.HOSTILE, 1.02F, 0.90F);
            if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
                spawnCrimsonRing(level, CrimsonSeraphHydraMath.CRIMSON_NOVA_RADIUS * 0.5, 28, true);
                spawnCrimsonRing(level, CrimsonSeraphHydraMath.CRIMSON_NOVA_RADIUS * 0.9, 40, true);
                level.sendParticles(ParticleTypes.FLAME, this.getX(), this.getY() + 2.0, this.getZ(), 56, 2.2, 1.4, 2.2, 0.22);
            }
            applyRadialPulse(
                    level,
                    CrimsonSeraphHydraMath.CRIMSON_NOVA_RADIUS,
                    CrimsonSeraphHydraMath.CRIMSON_NOVA_DAMAGE,
                    1.95,
                    true
            );
        }
        if (remaining <= 0) {
            this.crimsonNovaCooldown = CrimsonSeraphHydraMath.CRIMSON_NOVA_COOLDOWN;
            this.specialRecoveryTicks = CrimsonSeraphHydraMath.POST_NOVA_RECOVERY_TICKS;
            resetActiveAction();
        }
    }

    /** Phase 2 Hovering Dive Strike Step 1: Levitate cleanly above target with safe ceiling check. */
    private void startHoverAscent(ServerLevel level, LivingEntity target) {
        this.setNoGravity(true);
        this.getNavigation().stop();
        this.hoverTargetY = CrimsonSeraphHydraMath.clampHoverTargetY(
                target.getY(),
                level.getMinY(),
                level.getMaxY()
        );
        this.diveAimX = target.getX();
        this.diveAimY = target.getY();
        this.diveAimZ = target.getZ();
        startAction(CrimsonSeraphHydraMath.ACTION_HOVER_ASCENT, CrimsonSeraphHydraMath.HOVER_ASCENT_TICKS, 0);
        level.playSound(null, this.blockPosition(), ModSoundsV2.SWOOPER_SWOOP.get(), SoundSource.HOSTILE, 1.02F, 1.15F);
    }

    private void tickHoverAscent(ServerLevel level, LivingEntity target, int remaining) {
        // Track target position smoothly while lifting up into hovering strike posture
        this.diveAimX = target.getX();
        this.diveAimY = target.getY();
        this.diveAimZ = target.getZ();
        double desiredY = Double.isFinite(this.hoverTargetY) ? this.hoverTargetY : (target.getY() + 5.0);
        this.scratchProbePos.set(this.getBlockX(), this.getBlockY() + 3, this.getBlockZ());
        double vy = (level.isLoaded(this.scratchProbePos) && level.getBlockState(this.scratchProbePos).isAir() && this.getY() < desiredY)
                ? 0.36
                : 0.04;
        double dx = this.diveAimX - this.getX();
        double dz = this.diveAimZ - this.getZ();
        double hDist = Math.max(1.0, Math.hypot(dx, dz));
        this.setDeltaMovement(dx / hDist * 0.24, vy, dz / hDist * 0.24);
        this.fallDistance = 0.0F;

        if ((this.activeActionElapsed % 3) == 0
                && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            level.sendParticles(ROSE_HALO_DUST, this.getX(), this.getY() + 1.2, this.getZ(), 8, 1.4, 0.3, 1.4, 0.04);
        }

        if (remaining <= 0) {
            // Transition immediately into high-speed diving plunge!
            startAction(CrimsonSeraphHydraMath.ACTION_DIVE_STRIKE, CrimsonSeraphHydraMath.DIVE_MAX_TICKS, 2);
            double dvx = this.diveAimX - this.getX();
            double dvy = this.diveAimY - this.getY();
            double dvz = this.diveAimZ - this.getZ();
            double len = Math.max(0.5, Math.sqrt(dvx * dvx + dvy * dvy + dvz * dvz));
            double scale = CrimsonSeraphHydraMath.DIVE_SPEED / len;
            this.setDeltaMovement(dvx * scale, dvy * scale, dvz * scale);
            level.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.02F, 1.28F);
        }
    }

    /** Phase 2 Hovering Dive Strike Step 2: Plunge down and detonate crimson shockwave on impact. */
    private void tickDiveStrike(ServerLevel level, LivingEntity target, int remaining) {
        this.fallDistance = 0.0F;
        if ((this.activeActionElapsed % 2) == 0
                && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            level.sendParticles(CRIMSON_SERAPH_DUST, this.getX(), this.getY() + 1.5, this.getZ(), 6, 0.6, 0.6, 0.6, 0.05);
        }

        boolean impacted = this.onGround()
                || this.horizontalCollision
                || this.verticalCollision
                || this.distanceToSqr(this.diveAimX, this.diveAimY, this.diveAimZ) <= sq(2.6)
                || remaining <= 0;

        if (impacted) {
            this.setNoGravity(false);
            level.playSound(null, this.blockPosition(), ModSoundsV2.JUGGERNAUT_SLAM.get(), SoundSource.HOSTILE, 1.09F, 0.80F);
            if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
                spawnCrimsonRing(level, CrimsonSeraphHydraMath.DIVE_IMPACT_RADIUS, 32, true);
                level.sendParticles(ParticleTypes.EXPLOSION, this.getX(), this.getY() + 0.6, this.getZ(), 4, 1.2, 0.4, 1.2, 0.0);
            }
            applyRadialPulse(
                    level,
                    CrimsonSeraphHydraMath.DIVE_IMPACT_RADIUS,
                    CrimsonSeraphHydraMath.DIVE_IMPACT_DAMAGE,
                    1.75,
                    true
            );
            this.hoverDiveCooldown = CrimsonSeraphHydraMath.HOVER_DIVE_COOLDOWN;
            this.specialRecoveryTicks = CrimsonSeraphHydraMath.POST_DIVE_RECOVERY_TICKS;
            resetActiveAction();
        }
    }

    private void applyRadialPulse(
            ServerLevel level,
            double radius,
            float baseDamage,
            double knockback,
            boolean applyWitherAndCoat
    ) {
        AABB box = this.getBoundingBox().inflate(radius, 3.0, radius);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, box, this.hostileTargetPredicate)) {
            double dist = Math.sqrt(this.distanceToSqr(victim));
            float dmg = CrimsonSeraphHydraMath.radialFalloffDamage(baseDamage, dist, radius);
            if (dmg <= 0.0F) {
                continue;
            }
            victim.hurtServer(level, this.damageSources().mobAttack(this), dmg);
            if (applyWitherAndCoat) {
                ModEffectsV2.applyBlackGooCoating(victim, 160, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.WITHER, 80, 0), this);
            }
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double hDist = Math.max(0.4, Math.hypot(dx, dz));
            victim.push(dx / hDist * knockback, 0.48, dz / hDist * knockback);
        }
    }

    private void spawnCrimsonRing(ServerLevel level, double radius, int count, boolean burst) {
        if (!level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            return;
        }
        for (int i = 0; i < count; i++) {
            double angle = (Math.PI * 2.0 * i) / count;
            double rx = this.getX() + Math.cos(angle) * radius;
            double rz = this.getZ() + Math.sin(angle) * radius;
            DustParticleOptions dust = (i & 1) == 0 ? CRIMSON_SERAPH_DUST : ROSE_HALO_DUST;
            level.sendParticles(dust, rx, this.getY() + (burst ? 0.85 : 0.35), rz, burst ? 3 : 1, 0.18, 0.22, 0.18, 0.06);
        }
    }

    private boolean isHostileTarget(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        return !(candidate instanceof Player player && player.isCreative());
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 120, 0);
            serverLevel.playSound(
                    null,
                    this.blockPosition(),
                    ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(),
                    SoundSource.HOSTILE,
                    0.88F,
                    1.08F
            );
        }
        return hurt;
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource damageSource) {
        // Winged seraph boss is immune to fall damage from its own hovering dive strikes
        return false;
    }

    // -------------------------------------------------------------------------
    // Death, Boss Bar Lifecycle & Persistence (MC 26.4 ValueInput / ValueOutput)
    // -------------------------------------------------------------------------

    @Override
    public void die(DamageSource damageSource) {
        super.die(damageSource);
        resetActiveAction();
        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            serverLevel.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.13F, 0.70F);
            if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 80.0)) {
                serverLevel.sendParticles(CRIMSON_SERAPH_DUST, this.getX(), this.getY() + 2.2, this.getZ(), 72, 2.0, 1.8, 2.0, 0.20);
                serverLevel.sendParticles(ROSE_HALO_DUST, this.getX(), this.getY() + 2.5, this.getZ(), 48, 1.8, 1.4, 1.8, 0.16);
                serverLevel.sendParticles(ParticleTypes.EXPLOSION_EMITTER, this.getX(), this.getY() + 1.8, this.getZ(), 2, 0.8, 0.8, 0.8, 0.0);
            }
        }
    }

    @Override
    public void remove(Entity.RemovalReason reason) {
        clearBossBar();
        super.remove(reason);
    }

    @Override
    public void startSeenByPlayer(ServerPlayer player) {
        super.startSeenByPlayer(player);
        if (this.isAlive() && !this.isRemoved()) {
            this.bossEvent.setVisible(true);
            this.bossEvent.addPlayer(player);
        }
    }

    @Override
    public void stopSeenByPlayer(ServerPlayer player) {
        super.stopSeenByPlayer(player);
        this.bossEvent.removePlayer(player);
    }

    @Override
    public void setCustomName(@Nullable Component name) {
        super.setCustomName(name);
        this.bossEvent.setName(this.getDisplayName());
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt("HydraPhase", this.currentPhaseIndex);
        output.putInt("HydraWingGustCd", Math.max(0, this.wingGustCooldown));
        output.putInt("HydraTripleBiteCd", Math.max(0, this.tripleBiteCooldown));
        output.putInt("HydraNovaCd", Math.max(0, this.crimsonNovaCooldown));
        output.putInt("HydraHoverDiveCd", Math.max(0, this.hoverDiveCooldown));
        output.putInt("HydraSpecialRecovery", Math.max(0, this.specialRecoveryTicks));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.currentPhaseIndex = Math.clamp(input.getIntOr("HydraPhase", 0), 0, 1);
        this.wingGustCooldown = Math.clamp(input.getIntOr("HydraWingGustCd", 50), 0, 240);
        this.tripleBiteCooldown = Math.clamp(input.getIntOr("HydraTripleBiteCd", 35), 0, 240);
        this.crimsonNovaCooldown = Math.clamp(input.getIntOr("HydraNovaCd", 65), 0, 260);
        this.hoverDiveCooldown = Math.clamp(input.getIntOr("HydraHoverDiveCd", 80), 0, 260);
        this.specialRecoveryTicks = Math.clamp(input.getIntOr("HydraSpecialRecovery", 0), 0, 100);
        resetActiveAction();

        setSyncedInt(DATA_PHASE, this.currentPhaseIndex);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(CrimsonSeraphHydraMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
        if (this.hasCustomName()) {
            this.bossEvent.setName(this.getDisplayName());
        }
    }

    // -------------------------------------------------------------------------
    // Boss Persistence, Ambient Particles & Audio
    // -------------------------------------------------------------------------

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return false;
    }

    @Override
    public boolean isPushable() {
        return false;
    }

    @Override
    public boolean canUsePortal(boolean allowPassengers) {
        return false;
    }

    private void spawnAmbientClientParticles() {
        int phase = getPhaseIndex();
        if (this.random.nextInt(phase >= 1 ? 2 : 4) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 2.8;
            double py = this.getY() + 1.0 + this.random.nextDouble() * 2.6;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 2.8;
            this.level().addParticle(phase >= 1 ? CRIMSON_SERAPH_DUST : OBSIDIAN_LATEX_DUST, px, py, pz, 0.0, 0.02, 0.0);
        }
        if (phase >= 1 && this.random.nextInt(3) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 2.0;
            double py = this.getY() + 2.0 + this.random.nextDouble() * 1.4;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 2.0;
            this.level().addParticle(ROSE_HALO_DUST, px, py, pz, 0.0, 0.04, 0.0);
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.LEVIATHAN_ROAR.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 360;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.85F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.JUGGERNAUT_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.LEVIATHAN_ROAR.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(), 0.42F, 0.78F);
    }

    private static double sq(double v) {
        return v * v;
    }
}
