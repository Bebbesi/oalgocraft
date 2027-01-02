package com.latexcraft.v2.mob.v3.boss;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.LatexV2Contracts;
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
import org.jetbrains.annotations.Nullable;

/**
 * Dimensional Mega-Boss 1: {@code latexcraft:abyssal_tentacle_sovereign}.
 *
 * <p>Towering eldritch glossy-obsidian sovereign crowned with glowing rose-crystal horns and eight
 * massive articulated 3-segment tentacles. Commands a persistent purple {@link ServerBossEvent}
 * ({@link BossEvent.BossBarOverlay#NOTCHED_10}) and escalates across two distinct combat phases:
 * <ul>
 *   <li><b>Phase 1 (100%–50% HP):</b> heavy telegraphed tentacle slam + abyssal ink/slowness pulse.</li>
 *   <li><b>Phase 2 (&lt;50% HP, Enraged):</b> phase-transition roar, continuous vortex pull drawing
 *       prey inward, and devastating AoE abyssal shockwave bursts.</li>
 * </ul>
 */
public final class AbyssalTentacleSovereignEntity extends Monster {

    public static final String ENTITY_ID = "abyssal_tentacle_sovereign";

    public static final double MAX_HEALTH = 320.0;
    public static final double ARMOR = 10.0;
    public static final double KNOCKBACK_RESISTANCE = 0.85;
    public static final double ATTACK_DAMAGE = 11.0;
    public static final double MOVEMENT_SPEED = 0.27;
    public static final double FOLLOW_RANGE = 48.0;
    public static final double PHASE_2_THRESHOLD = 0.50;

    public static final int SLAM_ANIM_TICKS = 20;
    public static final int PULSE_ANIM_TICKS = 18;
    public static final int SHOCKWAVE_ANIM_TICKS = 24;
    public static final int ROAR_ANIM_TICKS = 30;
    public static final int VORTEX_DURATION_TICKS = 52;
    public static final int MAX_PARTICLE_BURST = 12;

    private static final byte EVENT_TENTACLE_SLAM = 4;
    private static final byte EVENT_INK_PULSE = 60;
    private static final byte EVENT_SHOCKWAVE = 61;
    private static final byte EVENT_PHASE_ROAR = 62;

    private static final String TAG_ENRAGED = "SovereignPhase2";
    private static final String TAG_SLAM_CD = "SovereignSlamCd";
    private static final String TAG_PULSE_CD = "SovereignPulseCd";
    private static final String TAG_VORTEX_CD = "SovereignVortexCd";
    private static final String TAG_SHOCKWAVE_CD = "SovereignShockwaveCd";

    private static final DustParticleOptions OBSIDIAN_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.35F);
    private static final DustParticleOptions VIOLET_ABYSS_DUST =
            new DustParticleOptions(0xB438F0, 1.15F);
    private static final DustParticleOptions ROSE_CROWN_DUST =
            new DustParticleOptions(0xF04CA8, 1.05F);

    private static final EntityDataAccessor<Boolean> DATA_PHASE_2 =
            SynchedEntityData.defineId(AbyssalTentacleSovereignEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_VORTEX_ACTIVE =
            SynchedEntityData.defineId(AbyssalTentacleSovereignEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_WINDUP_PROGRESS =
            SynchedEntityData.defineId(AbyssalTentacleSovereignEntity.class, EntityDataSerializers.FLOAT);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> validTargetPredicate = this::isValidHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(2);

    private int slamCooldown = 50;
    private int inkPulseCooldown = 95;
    private int vortexCooldown = 110;
    private int shockwaveCooldown = 120;

    private int pendingSlamTicks;
    private int pendingShockwaveTicks;
    private int vortexTicksRemaining;
    private int recoveryTicks;

    // Client + server local animation countdowns driven by 1-byte broadcastEntityEvent
    private int slamAnimTicks;
    private int pulseAnimTicks;
    private int shockwaveAnimTicks;
    private int roarAnimTicks;

    private float lastSyncedBossProgress = -1.0F;
    private int lastBurstTick = -10;

    public AbyssalTentacleSovereignEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 150;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                this.getDisplayName(),
                BossEvent.BossBarColor.PURPLE,
                BossEvent.BossBarOverlay.NOTCHED_10
        );
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.5);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE_2, Boolean.FALSE);
        builder.define(DATA_VORTEX_ACTIVE, Boolean.FALSE);
        builder.define(DATA_WINDUP_PROGRESS, 0.0F);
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
    // Change-Guarded Synced State & Client Animation Accessors
    // -------------------------------------------------------------------------

    public boolean isPhase2Enraged() {
        return this.entityData.get(DATA_PHASE_2);
    }

    private void setPhase2Enraged(boolean enraged) {
        if (this.entityData.get(DATA_PHASE_2) != enraged) {
            this.entityData.set(DATA_PHASE_2, enraged);
        }
    }

    public boolean isVortexActive() {
        return this.entityData.get(DATA_VORTEX_ACTIVE);
    }

    private void setVortexActive(boolean active) {
        if (this.entityData.get(DATA_VORTEX_ACTIVE) != active) {
            this.entityData.set(DATA_VORTEX_ACTIVE, active);
        }
    }

    public float getWindupProgress() {
        return Math.clamp(this.entityData.get(DATA_WINDUP_PROGRESS), 0.0F, 1.0F);
    }

    private void setWindupProgress(float progress) {
        float clamped = Math.clamp(progress, 0.0F, 1.0F);
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 4.0F) * 0.25F);
        if (Math.abs(this.entityData.get(DATA_WINDUP_PROGRESS) - quantized) >= 0.01F) {
            this.entityData.set(DATA_WINDUP_PROGRESS, quantized);
        }
    }

    public float getSlamProgress(float partialTick) {
        return animProgress(this.slamAnimTicks, SLAM_ANIM_TICKS, partialTick);
    }

    public float getPulseProgress(float partialTick) {
        return animProgress(this.pulseAnimTicks, PULSE_ANIM_TICKS, partialTick);
    }

    public float getShockwaveProgress(float partialTick) {
        return animProgress(this.shockwaveAnimTicks, SHOCKWAVE_ANIM_TICKS, partialTick);
    }

    public float getRoarProgress(float partialTick) {
        return animProgress(this.roarAnimTicks, ROAR_ANIM_TICKS, partialTick);
    }

    private static float animProgress(int ticks, int duration, float partialTick) {
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) duration), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_TENTACLE_SLAM) {
            this.slamAnimTicks = SLAM_ANIM_TICKS;
        } else if (id == EVENT_INK_PULSE) {
            this.pulseAnimTicks = PULSE_ANIM_TICKS;
        } else if (id == EVENT_SHOCKWAVE) {
            this.shockwaveAnimTicks = SHOCKWAVE_ANIM_TICKS;
        } else if (id == EVENT_PHASE_ROAR) {
            this.roarAnimTicks = ROAR_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    // -------------------------------------------------------------------------
    // Main Tick & 2-Phase Boss Combat Loop
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.slamAnimTicks > 0) {
            this.slamAnimTicks--;
        }
        if (this.pulseAnimTicks > 0) {
            this.pulseAnimTicks--;
        }
        if (this.shockwaveAnimTicks > 0) {
            this.shockwaveAnimTicks--;
        }
        if (this.roarAnimTicks > 0) {
            this.roarAnimTicks--;
        }

        if (this.level().isClientSide()) {
            spawnClientAmbientParticles();
            return;
        }

        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        float hpFrac = computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);
        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(serverLevel);
        }

        // Trigger Phase 2 Enraged transition at < 50% HP
        if (!isPhase2Enraged() && isBelowPhase2Threshold(hpFrac)) {
            enterPhase2Enraged(serverLevel);
        }

        if (this.slamCooldown > 0) {
            this.slamCooldown--;
        }
        if (this.inkPulseCooldown > 0) {
            this.inkPulseCooldown--;
        }
        if (this.vortexCooldown > 0) {
            this.vortexCooldown--;
        }
        if (this.shockwaveCooldown > 0) {
            this.shockwaveCooldown--;
        }
        if (this.recoveryTicks > 0) {
            this.recoveryTicks--;
        }

        // Active telegraphed Tentacle Slam resolution
        if (this.pendingSlamTicks > 0) {
            this.pendingSlamTicks--;
            setWindupProgress(1.0F - (this.pendingSlamTicks / 14.0F));
            if (this.pendingSlamTicks == 0) {
                setWindupProgress(0.0F);
                executeTentacleSlam(serverLevel);
            }
            return;
        }

        // Active telegraphed Phase-2 AoE Shockwave resolution
        if (this.pendingShockwaveTicks > 0) {
            this.pendingShockwaveTicks--;
            setWindupProgress(1.0F - (this.pendingShockwaveTicks / 18.0F));
            if (this.pendingShockwaveTicks == 0) {
                setWindupProgress(0.0F);
                executeAbyssalShockwave(serverLevel);
            }
            return;
        }

        // Active Phase-2 Enraged Vortex Pull
        if (this.vortexTicksRemaining > 0) {
            this.vortexTicksRemaining--;
            tickEnragedVortex(serverLevel);
            if (this.vortexTicksRemaining == 0) {
                setVortexActive(false);
                this.recoveryTicks = 18;
            }
            return;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive() || this.recoveryTicks > 0) {
            setWindupProgress(0.0F);
            return;
        }

        double distSq = this.distanceToSqr(target);
        boolean enraged = isPhase2Enraged();

        // Phase 2 signature abilities: Vortex Pull & AoE Abyssal Shockwave
        if (enraged && this.vortexCooldown <= 0 && distSq >= 16.0 && distSq <= 324.0) {
            this.vortexTicksRemaining = VORTEX_DURATION_TICKS;
            this.vortexCooldown = 190;
            setVortexActive(true);
            serverLevel.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 0.98F, 1.08F);
            return;
        }

        if (enraged && this.shockwaveCooldown <= 0 && distSq <= 100.0) {
            this.pendingShockwaveTicks = 18;
            this.shockwaveCooldown = 150;
            setWindupProgress(0.25F);
            serverLevel.playSound(null, this.blockPosition(), ModSoundsV2.VACBED_HISS.get(), SoundSource.HOSTILE, 0.89F, 0.72F);
            return;
        }

        // Phase 1 & 2 core abilities: Heavy Tentacle Slam + Abyssal Ink/Slowness Pulse
        if (this.slamCooldown <= 0 && distSq <= 49.0) {
            this.pendingSlamTicks = 14;
            this.slamCooldown = enraged ? 65 : 90;
            setWindupProgress(0.25F);
            serverLevel.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(), SoundSource.HOSTILE, 1.1F, 0.78F);
            return;
        }

        if (this.inkPulseCooldown <= 0 && distSq <= 144.0) {
            this.inkPulseCooldown = enraged ? 115 : 145;
            executeInkSlownessPulse(serverLevel);
        }
    }

    private void enterPhase2Enraged(ServerLevel serverLevel) {
        setPhase2Enraged(true);
        this.bossEvent.setCreateWorldFog(true);
        this.roarAnimTicks = ROAR_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_PHASE_ROAR);
        this.addEffect(new MobEffectInstance(MobEffects.SPEED, 200, 0, false, false));
        this.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, 120, 0, false, false));
        serverLevel.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.11F, 0.82F);
        executeAbyssalShockwave(serverLevel);
    }

    private void executeTentacleSlam(ServerLevel serverLevel) {
        this.slamAnimTicks = SLAM_ANIM_TICKS;
        this.recoveryTicks = 14;
        serverLevel.broadcastEntityEvent(this, EVENT_TENTACLE_SLAM);
        serverLevel.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(), SoundSource.HOSTILE, 0.98F, 0.86F);

        double radius = isPhase2Enraged() ? 6.5 : 5.5;
        float baseDamage = isPhase2Enraged() ? 14.0F : 11.0F;
        AABB box = this.getBoundingBox().inflate(radius, 3.0, radius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dist = this.distanceTo(victim);
            if (dist > radius) {
                continue;
            }
            float dmg = computeRadialFalloffDamage(baseDamage, dist, radius);
            if (dmg > 0.0F) {
                victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg);
                ModEffectsV2.applyBlackGooCoating(victim, 180, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 70, 0), this);
                double dx = victim.getX() - this.getX();
                double dz = victim.getZ() - this.getZ();
                double hDist = Math.max(0.4, Math.hypot(dx, dz));
                victim.push(dx / hDist * 1.15, 0.42, dz / hDist * 1.15);
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            serverLevel.sendParticles(OBSIDIAN_DUST, this.getX(), this.getY() + 0.5, this.getZ(), 6, 1.8, 0.3, 1.8, 0.08);
            serverLevel.sendParticles(ROSE_CROWN_DUST, this.getX(), this.getY() + 0.7, this.getZ(), 6, 1.6, 0.4, 1.6, 0.08);
        }
    }

    private void executeInkSlownessPulse(ServerLevel serverLevel) {
        this.pulseAnimTicks = PULSE_ANIM_TICKS;
        this.recoveryTicks = 12;
        serverLevel.broadcastEntityEvent(this, EVENT_INK_PULSE);
        serverLevel.playSound(null, this.blockPosition(), ModSoundsV2.TANK_SPLASH_BLACK.get(), SoundSource.HOSTILE, 0.91F, 0.76F);

        double radius = 9.0;
        double radiusSq = radius * radius;
        AABB box = this.getBoundingBox().inflate(radius, 3.5, radius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            if (this.distanceToSqr(victim) <= radiusSq) {
                ModEffectsV2.applyBlackGooCoating(victim, 200, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 100, 1), this);
                victim.addEffect(new MobEffectInstance(MobEffects.DARKNESS, 60, 0), this);
                victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), 5.0F);
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            serverLevel.sendParticles(ParticleTypes.SQUID_INK, this.getX(), this.getY() + 1.4, this.getZ(), 6, 2.2, 0.8, 2.2, 0.12);
            serverLevel.sendParticles(VIOLET_ABYSS_DUST, this.getX(), this.getY() + 1.2, this.getZ(), 6, 2.0, 0.6, 2.0, 0.10);
        }
    }

    private void tickEnragedVortex(ServerLevel serverLevel) {
        double radius = 14.0;
        AABB box = this.getBoundingBox().inflate(radius, 4.5, radius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = this.getX() - victim.getX();
            double dz = this.getZ() - victim.getZ();
            double dist = Math.hypot(dx, dz);
            if (dist > 2.2 && dist <= radius) {
                double pull = 0.085 * (1.0 - (dist / (radius + 2.0)));
                victim.push(dx / dist * pull, 0.02, dz / dist * pull);
            }
            if (dist <= 3.6 && (this.tickCount % 12) == 0) {
                victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), 4.5F);
                ModEffectsV2.applyBlackGooCoating(victim, 120, 0);
            }
        }

        if ((this.tickCount % 4) == 0
                && canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            double ang = this.tickCount * 0.65;
            double r = 3.2;
            serverLevel.sendParticles(
                    VIOLET_ABYSS_DUST,
                    this.getX() + Math.cos(ang) * r,
                    this.getY() + 1.2,
                    this.getZ() + Math.sin(ang) * r,
                    4, 0.35, 0.35, 0.35, 0.05
            );
            serverLevel.sendParticles(
                    ROSE_CROWN_DUST,
                    this.getX() - Math.cos(ang) * r,
                    this.getY() + 1.5,
                    this.getZ() - Math.sin(ang) * r,
                    4, 0.35, 0.35, 0.35, 0.05
            );
        }
    }

    private void executeAbyssalShockwave(ServerLevel serverLevel) {
        this.shockwaveAnimTicks = SHOCKWAVE_ANIM_TICKS;
        this.recoveryTicks = 18;
        serverLevel.broadcastEntityEvent(this, EVENT_SHOCKWAVE);
        serverLevel.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(), SoundSource.HOSTILE, 1.06F, 0.66F);

        double radius = 10.5;
        AABB box = this.getBoundingBox().inflate(radius, 4.0, radius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dist = this.distanceTo(victim);
            if (dist > radius) {
                continue;
            }
            float dmg = computeRadialFalloffDamage(15.0F, dist, radius);
            if (dmg > 0.0F) {
                victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg);
                ModEffectsV2.applyBlackGooCoating(victim, 200, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 80, 1), this);
                double dx = victim.getX() - this.getX();
                double dz = victim.getZ() - this.getZ();
                double hDist = Math.max(0.4, Math.hypot(dx, dz));
                victim.push(dx / hDist * 1.65, 0.52, dz / hDist * 1.65);
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            // 10-point radial shockwave ring (10 <= 12 cap)
            for (int i = 0; i < 10; i++) {
                double ang = (Mth.TWO_PI * i) / 10.0;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? VIOLET_ABYSS_DUST : ROSE_CROWN_DUST,
                        this.getX() + Math.cos(ang) * 2.8,
                        this.getY() + 0.45,
                        this.getZ() + Math.sin(ang) * 2.8,
                        1, 0.15, 0.18, 0.15, 0.08
                );
            }
        }
    }

    private void spawnClientAmbientParticles() {
        boolean enraged = isPhase2Enraged();
        int interval = isVortexActive() ? 2 : (enraged ? 4 : 9);
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ang = this.tickCount * 0.35;
        double rad = isVortexActive() ? 2.2 : 1.1;
        this.level().addParticle(
                enraged ? ROSE_CROWN_DUST : VIOLET_ABYSS_DUST,
                this.getX() + Math.cos(ang) * rad,
                this.getY() + 1.1 + this.random.nextDouble() * 1.4,
                this.getZ() + Math.sin(ang) * rad,
                0.0, 0.03, 0.0
        );
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 4) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    private boolean isValidHostileTarget(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        return !(candidate instanceof Player player && player.isCreative());
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.slamAnimTicks = SLAM_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_TENTACLE_SLAM);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 160, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 0), this);
            serverLevel.playSound(
                    null,
                    this.blockPosition(),
                    ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(),
                    SoundSource.HOSTILE,
                    0.88F,
                    0.92F
            );
        }
        return hurt;
    }

    // -------------------------------------------------------------------------
    // Pure Math Helpers (Unit-Tested Directly)
    // -------------------------------------------------------------------------

    public static float computeHealthFraction(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(health / maxHealth, 0.0F, 1.0F);
    }

    public static boolean isBelowPhase2Threshold(float healthFraction) {
        return Float.isFinite(healthFraction) && healthFraction < PHASE_2_THRESHOLD;
    }

    public static float computeRadialFalloffDamage(float baseDamage, double dist, double radius) {
        if (radius <= 0.0 || dist >= radius || dist < 0.0) {
            return 0.0F;
        }
        double factor = 1.0 - (dist / radius) * 0.55;
        return (float) Math.max(0.0, baseDamage * factor);
    }

    // -------------------------------------------------------------------------
    // Ghost-Free Boss Bar Lifecycle, Persistence & Boss Immunities
    // -------------------------------------------------------------------------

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
            if (player.isRemoved() || player.level() != level || player.distanceToSqr(this) > 192.0 * 192.0) {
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
    public void die(DamageSource damageSource) {
        super.die(damageSource);
        this.pendingSlamTicks = 0;
        this.pendingShockwaveTicks = 0;
        this.vortexTicksRemaining = 0;
        setVortexActive(false);
        setWindupProgress(0.0F);
        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            serverLevel.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.13F, 0.65F);
            if (canEmitServerBurst()) {
                serverLevel.sendParticles(VIOLET_ABYSS_DUST, this.getX(), this.getY() + 1.5, this.getZ(), 6, 1.4, 1.2, 1.4, 0.10);
                serverLevel.sendParticles(ROSE_CROWN_DUST, this.getX(), this.getY() + 1.8, this.getZ(), 6, 1.2, 1.0, 1.2, 0.10);
            }
        }
    }

    @Override
    public void remove(Entity.RemovalReason reason) {
        clearBossBar();
        super.remove(reason);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_ENRAGED, isPhase2Enraged() ? 1 : 0);
        output.putInt(TAG_SLAM_CD, Math.max(0, this.slamCooldown));
        output.putInt(TAG_PULSE_CD, Math.max(0, this.inkPulseCooldown));
        output.putInt(TAG_VORTEX_CD, Math.max(0, this.vortexCooldown));
        output.putInt(TAG_SHOCKWAVE_CD, Math.max(0, this.shockwaveCooldown));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        boolean enraged = input.getIntOr(TAG_ENRAGED, 0) != 0;
        setPhase2Enraged(enraged);
        this.bossEvent.setCreateWorldFog(enraged);
        this.slamCooldown = Math.clamp(input.getIntOr(TAG_SLAM_CD, 50), 0, 240);
        this.inkPulseCooldown = Math.clamp(input.getIntOr(TAG_PULSE_CD, 95), 0, 240);
        this.vortexCooldown = Math.clamp(input.getIntOr(TAG_VORTEX_CD, 110), 0, 300);
        this.shockwaveCooldown = Math.clamp(input.getIntOr(TAG_SHOCKWAVE_CD, 120), 0, 300);
        this.pendingSlamTicks = 0;
        this.pendingShockwaveTicks = 0;
        this.vortexTicksRemaining = 0;
        setVortexActive(false);
        setWindupProgress(0.0F);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(computeHealthFraction(this.getHealth(), this.getMaxHealth()));
        if (this.hasCustomName()) {
            this.bossEvent.setName(this.getDisplayName());
        }
    }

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
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.LEVIATHAN_ROAR.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSounds.GOO_SQUELCH.get(), 0.72F, 0.56F + this.random.nextFloat() * 0.14F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.85F;
    }
}
