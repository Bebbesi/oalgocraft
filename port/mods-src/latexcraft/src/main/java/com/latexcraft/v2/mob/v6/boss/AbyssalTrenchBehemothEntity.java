package com.latexcraft.v2.mob.v6.boss;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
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
import net.minecraft.tags.FluidTags;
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
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.RandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import org.jetbrains.annotations.Nullable;

/**
 * Dimensional Mega-Boss 7: {@code latexcraft:abyssal_trench_behemoth} ("Abyssal Trench Behemoth").
 *
 * <p>Colossal amphibious benthic leviathan ({@code 480 HP}, hitbox {@code 2.8x2.4}) armed with
 * bioluminescent snapping jaws, an angler-lantern antenna, sweeping dorsal/pectoral fins, a
 * 3-segment sea-serpent tail, and 6 articulated 3-segment abyssal tentacles.
 * <ul>
 *   <li><b>Phase 1 (100%–50% HP):</b> Abyssal Whirlpool Pull (sustained benthic undertow + inner
 *       crush), telegraphed Ink-Pulse Wave (radial black-latex detonation), and bioluminescent
 *       jaw snaps.</li>
 *   <li><b>Phase 2 (&lt;50% HP — Hadal Awakening):</b> Hadal Sonar Shockwave (360-deg pressure
 *       core + wide forward hydro-sonic cone), intensified Whirlpool undertow, and accelerated
 *       Ink-Pulse combos.</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe and zero-GC hot path: zero {@code Vec3} allocations, scalar
 * vector math, cached {@link Predicate}, reusable {@link BlockPos.MutableBlockPos}, reusable
 * boss-bar pruning scratch list, static {@link DustParticleOptions}, and change-guarded
 * {@link SynchedEntityData}.
 */
public final class AbyssalTrenchBehemothEntity extends Monster {

    public static final String ENTITY_ID = AbyssalTrenchBehemothMath.ENTITY_ID;

    private static final byte EVENT_JAW_SNAP = 4;
    private static final byte EVENT_INK_PULSE = 60;
    private static final byte EVENT_SONAR_WAVE = 61;
    private static final byte EVENT_PHASE_ROAR = 62;

    private static final String TAG_PHASE_2 = "BehemothPhase2";
    private static final String TAG_WHIRLPOOL_CD = "BehemothWhirlpoolCd";
    private static final String TAG_INK_CD = "BehemothInkCd";
    private static final String TAG_SONAR_CD = "BehemothSonarCd";

    private static final DustParticleOptions ABYSSAL_INK_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.45F);
    private static final DustParticleOptions BIOLUM_CYAN_DUST =
            new DustParticleOptions(0x2AD8E4, 1.20F);
    private static final DustParticleOptions HADAL_VIOLET_DUST =
            new DustParticleOptions(0x9F46E2, 1.15F);
    private static final DustParticleOptions SONAR_CREST_DUST =
            new DustParticleOptions(0x5CE2F0, 1.10F);

    private static final EntityDataAccessor<Boolean> DATA_PHASE_2 =
            SynchedEntityData.defineId(AbyssalTrenchBehemothEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_WHIRLPOOL_ACTIVE =
            SynchedEntityData.defineId(AbyssalTrenchBehemothEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(AbyssalTrenchBehemothEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_WINDUP_PROGRESS =
            SynchedEntityData.defineId(AbyssalTrenchBehemothEntity.class, EntityDataSerializers.FLOAT);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> validTargetPredicate = this::isValidHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(2);
    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();

    private int whirlpoolCooldown = 85;
    private int inkPulseCooldown = 52;
    private int sonarCooldown = 110;

    private int pendingInkTicks;
    private int pendingSonarTicks;
    private int whirlpoolTicksRemaining;
    private int recoveryTicks;

    // Client + server animation timers synced via 1-byte broadcastEntityEvent
    private int jawSnapAnimTicks;
    private int inkPulseAnimTicks;
    private int sonarAnimTicks;
    private int roarAnimTicks;

    private float lastSyncedBossProgress = -1.0F;
    private int lastBurstTick = -10;

    public AbyssalTrenchBehemothEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 240;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                this.getDisplayName(),
                BossEvent.BossBarColor.BLUE,
                BossEvent.BossBarOverlay.NOTCHED_12
        );
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, AbyssalTrenchBehemothMath.MAX_HEALTH)
                .add(Attributes.ARMOR, AbyssalTrenchBehemothMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, AbyssalTrenchBehemothMath.ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, AbyssalTrenchBehemothMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, AbyssalTrenchBehemothMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, AbyssalTrenchBehemothMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, AbyssalTrenchBehemothMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.5);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE_2, Boolean.FALSE);
        builder.define(DATA_WHIRLPOOL_ACTIVE, Boolean.FALSE);
        builder.define(DATA_IN_LIQUID, Boolean.FALSE);
        builder.define(DATA_WINDUP_PROGRESS, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.14, true));
        this.goalSelector.addGoal(5, new RandomStrollGoal(this, 0.72));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 24.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    // -------------------------------------------------------------------------
    // Change-Guarded Synced State & Client Animation Accessors
    // -------------------------------------------------------------------------

    public boolean isPhase2Hadal() {
        return this.entityData.get(DATA_PHASE_2);
    }

    private void setPhase2Hadal(boolean phase2) {
        if (this.entityData.get(DATA_PHASE_2) != phase2) {
            this.entityData.set(DATA_PHASE_2, phase2);
        }
    }

    public boolean isWhirlpoolActive() {
        return this.entityData.get(DATA_WHIRLPOOL_ACTIVE);
    }

    private void setWhirlpoolActive(boolean active) {
        if (this.entityData.get(DATA_WHIRLPOOL_ACTIVE) != active) {
            this.entityData.set(DATA_WHIRLPOOL_ACTIVE, active);
        }
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    private void setSyncedInLiquid(boolean liquid) {
        if (this.entityData.get(DATA_IN_LIQUID) != liquid) {
            this.entityData.set(DATA_IN_LIQUID, liquid);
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

    public float getJawSnapProgress(float partialTick) {
        return animProgress(this.jawSnapAnimTicks, AbyssalTrenchBehemothMath.JAW_SNAP_ANIM_TICKS, partialTick);
    }

    public float getInkPulseProgress(float partialTick) {
        return animProgress(this.inkPulseAnimTicks, AbyssalTrenchBehemothMath.INK_PULSE_ANIM_TICKS, partialTick);
    }

    public float getSonarProgress(float partialTick) {
        return animProgress(this.sonarAnimTicks, AbyssalTrenchBehemothMath.SONAR_ANIM_TICKS, partialTick);
    }

    public float getRoarProgress(float partialTick) {
        return animProgress(this.roarAnimTicks, AbyssalTrenchBehemothMath.ROAR_ANIM_TICKS, partialTick);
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
        if (id == EVENT_JAW_SNAP) {
            this.jawSnapAnimTicks = AbyssalTrenchBehemothMath.JAW_SNAP_ANIM_TICKS;
        } else if (id == EVENT_INK_PULSE) {
            this.inkPulseAnimTicks = AbyssalTrenchBehemothMath.INK_PULSE_ANIM_TICKS;
        } else if (id == EVENT_SONAR_WAVE) {
            this.sonarAnimTicks = AbyssalTrenchBehemothMath.SONAR_ANIM_TICKS;
        } else if (id == EVENT_PHASE_ROAR) {
            this.roarAnimTicks = AbyssalTrenchBehemothMath.ROAR_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    // -------------------------------------------------------------------------
    // Amphibious Trench Fluid Sensing (Zero-GC, Chunk-Guarded)
    // -------------------------------------------------------------------------

    /**
     * Returns true when immersed in vanilla water or LatexCraft black/white liquid latex or liquid
     * goo (never lava), reusing {@link #probePos} to avoid allocations.
     */
    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int minY = lvl.getMinY() + 1;
        int maxY = lvl.getMaxY() - 2;
        int rawY = Mth.floor(this.getY() + 0.50);
        int by = minY <= maxY ? Math.clamp(rawY, minY, maxY) : rawY;
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return false;
        }
        FluidState fs = lvl.getFluidState(this.probePos);
        if (fs.isEmpty() || fs.is(FluidTags.LAVA)) {
            return false;
        }
        return ModFluidsV2.isAnyV2Fluid(fs.getType()) || !fs.isEmpty();
    }

    // -------------------------------------------------------------------------
    // Main Tick & 2-Phase Trench Behemoth Combat Choreography (Zero-GC Hot Path)
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        // True amphibious benthic leviathan: never suffocates in water, liquid latex, or air
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
        if (this.jawSnapAnimTicks > 0) {
            this.jawSnapAnimTicks--;
        }
        if (this.inkPulseAnimTicks > 0) {
            this.inkPulseAnimTicks--;
        }
        if (this.sonarAnimTicks > 0) {
            this.sonarAnimTicks--;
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

        if ((this.tickCount % 5) == 0) {
            setSyncedInLiquid(isInAnyLiquid());
        }

        float hpFrac = AbyssalTrenchBehemothMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);
        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(serverLevel);
        }

        if (!isPhase2Hadal() && AbyssalTrenchBehemothMath.isPhase2ThresholdReached(hpFrac)) {
            enterPhase2Hadal(serverLevel);
        }

        if (this.whirlpoolCooldown > 0) {
            this.whirlpoolCooldown--;
        }
        if (this.inkPulseCooldown > 0) {
            this.inkPulseCooldown--;
        }
        if (this.sonarCooldown > 0) {
            this.sonarCooldown--;
        }
        if (this.recoveryTicks > 0) {
            this.recoveryTicks--;
        }

        // Resolve telegraphed Ink-Pulse Wave
        if (this.pendingInkTicks > 0) {
            this.pendingInkTicks--;
            setWindupProgress(1.0F - (this.pendingInkTicks / (float) AbyssalTrenchBehemothMath.INK_PULSE_WINDUP_TICKS));
            if (this.pendingInkTicks == 0) {
                setWindupProgress(0.0F);
                executeInkPulseWave(serverLevel);
            }
            return;
        }

        // Resolve telegraphed Hadal Sonar Shockwave
        if (this.pendingSonarTicks > 0) {
            this.pendingSonarTicks--;
            setWindupProgress(1.0F - (this.pendingSonarTicks / (float) AbyssalTrenchBehemothMath.SONAR_WINDUP_TICKS));
            if (this.pendingSonarTicks == 0) {
                setWindupProgress(0.0F);
                executeSonarShockwave(serverLevel);
            }
            return;
        }

        // Sustain Abyssal Whirlpool Pull
        if (this.whirlpoolTicksRemaining > 0) {
            this.whirlpoolTicksRemaining--;
            tickWhirlpoolPull(serverLevel);
            if (this.whirlpoolTicksRemaining == 0) {
                setWhirlpoolActive(false);
                this.recoveryTicks = 16;
            }
            return;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive() || this.recoveryTicks > 0) {
            setWindupProgress(0.0F);
            return;
        }

        double distSq = this.distanceToSqr(target);
        boolean phase2 = isPhase2Hadal();

        // Phase 2 Signature (and high-priority counter): Hadal Sonar Shockwave
        if (phase2 && this.sonarCooldown <= 0 && distSq <= 225.0) {
            this.pendingSonarTicks = AbyssalTrenchBehemothMath.SONAR_WINDUP_TICKS;
            this.sonarCooldown = 140;
            setWindupProgress(0.25F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.CAVE_DEEP_RESONANCE.get(), SoundSource.HOSTILE, 1.02F, 0.62F);
            return;
        }

        // Phase 1 & 2 Signature 1: Abyssal Whirlpool Pull (draws escaping prey inward)
        if (this.whirlpoolCooldown <= 0 && distSq >= 16.0 && distSq <= 256.0) {
            this.whirlpoolTicksRemaining = AbyssalTrenchBehemothMath.WHIRLPOOL_DURATION_TICKS;
            this.whirlpoolCooldown = phase2 ? 155 : 195;
            setWhirlpoolActive(true);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.TANK_DIVE_SPLASH.get(), SoundSource.HOSTILE, 0.98F, 0.68F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 0.93F, 0.78F);
            return;
        }

        // Phase 1 & 2 Signature 2: Ink-Pulse Wave (close/mid-range radial black-latex burst)
        if (this.inkPulseCooldown <= 0 && distSq <= 90.25) {
            this.pendingInkTicks = AbyssalTrenchBehemothMath.INK_PULSE_WINDUP_TICKS;
            this.inkPulseCooldown = phase2 ? 68 : 92;
            setWindupProgress(0.25F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get(), SoundSource.HOSTILE, 0.95F, 0.65F);
        }
    }

    private void enterPhase2Hadal(ServerLevel serverLevel) {
        setPhase2Hadal(true);
        this.bossEvent.setCreateWorldFog(true);
        this.roarAnimTicks = AbyssalTrenchBehemothMath.ROAR_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_PHASE_ROAR);
        this.addEffect(new MobEffectInstance(MobEffects.SPEED, 240, 0, false, false));
        this.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, 140, 0, false, false));
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.V3_SOVEREIGN_PHASE_TRANSITION.get(), SoundSource.HOSTILE, 1.09F, 0.82F);
        executeSonarShockwave(serverLevel);
    }

    private void tickWhirlpoolPull(ServerLevel serverLevel) {
        boolean phase2 = isPhase2Hadal();
        double radius = AbyssalTrenchBehemothMath.WHIRLPOOL_RADIUS;
        double innerSq = AbyssalTrenchBehemothMath.WHIRLPOOL_INNER_CRUSH_RADIUS
                * AbyssalTrenchBehemothMath.WHIRLPOOL_INNER_CRUSH_RADIUS;
        AABB box = this.getBoundingBox().inflate(radius, 4.5, radius);

        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = this.getX() - victim.getX();
            double dz = this.getZ() - victim.getZ();
            double dist = Math.hypot(dx, dz);
            if (dist <= radius) {
                double kbRes = victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
                double pull = AbyssalTrenchBehemothMath.computeWhirlpoolPullSpeed(dist, kbRes, phase2);
                if (pull > 0.0 && dist > 1.0E-4) {
                    // Combine inward pull with subtle tangential swirl around the Behemoth's maw
                    double inv = 1.0 / dist;
                    double swirlX = -dz * inv * (pull * 0.32);
                    double swirlZ = dx * inv * (pull * 0.32);
                    victim.push(dx * inv * pull + swirlX, 0.015, dz * inv * pull + swirlZ);
                }
                if ((this.tickCount % 14) == 0) {
                    victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 45, phase2 ? 1 : 0), this);
                    if (this.distanceToSqr(victim) <= innerSq) {
                        victim.hurtServer(
                                serverLevel,
                                this.damageSources().mobAttack(this),
                                AbyssalTrenchBehemothMath.WHIRLPOOL_CRUSH_DAMAGE);
                        ModEffectsV2.applyBlackGooCoating(victim, 130, 0);
                    }
                }
            }
        }

        if ((this.tickCount % 4) == 0
                && canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            double ang = this.tickCount * 0.58;
            double r = 4.2;
            serverLevel.sendParticles(
                    BIOLUM_CYAN_DUST,
                    this.getX() + Math.cos(ang) * r,
                    this.getY() + 1.1,
                    this.getZ() + Math.sin(ang) * r,
                    4, 0.35, 0.30, 0.35, 0.05
            );
            serverLevel.sendParticles(
                    ABYSSAL_INK_DUST,
                    this.getX() - Math.cos(ang) * r,
                    this.getY() + 1.5,
                    this.getZ() - Math.sin(ang) * r,
                    4, 0.35, 0.35, 0.35, 0.05
            );
        }
    }

    private void executeInkPulseWave(ServerLevel serverLevel) {
        boolean phase2 = isPhase2Hadal();
        this.inkPulseAnimTicks = AbyssalTrenchBehemothMath.INK_PULSE_ANIM_TICKS;
        this.recoveryTicks = 15;
        serverLevel.broadcastEntityEvent(this, EVENT_INK_PULSE);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.TANK_SPLASH_BLACK.get(), SoundSource.HOSTILE, 1.02F, 0.65F);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(), SoundSource.HOSTILE, 0.95F, 0.85F);

        double radius = AbyssalTrenchBehemothMath.INK_PULSE_RADIUS;
        AABB box = this.getBoundingBox().inflate(radius, 3.8, radius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double dist = Math.hypot(dx, dz);
            float dmg = AbyssalTrenchBehemothMath.computeInkPulseDamage(dist, phase2);
            if (dmg > 0.0F) {
                victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg);
                ModEffectsV2.applyBlackGooCoating(victim, phase2 ? 200 : 160, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.DARKNESS, 65, 0), this);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 80, 1), this);
                double hDist = Math.max(0.4, dist);
                victim.push((dx / hDist) * 1.25, 0.38, (dz / hDist) * 1.25);
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            // 10-point expanding abyssal ink-pulse ring (10 <= 12 cap)
            for (int i = 0; i < 10; i++) {
                double ang = (Mth.TWO_PI * i) / 10.0;
                double r = 3.8;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? ABYSSAL_INK_DUST : HADAL_VIOLET_DUST,
                        this.getX() + Math.cos(ang) * r,
                        this.getY() + 1.2,
                        this.getZ() + Math.sin(ang) * r,
                        1, 0.16, 0.18, 0.16, 0.06
                );
            }
        }
    }

    private void executeSonarShockwave(ServerLevel serverLevel) {
        boolean phase2 = isPhase2Hadal();
        this.sonarAnimTicks = AbyssalTrenchBehemothMath.SONAR_ANIM_TICKS;
        this.recoveryTicks = 18;
        serverLevel.broadcastEntityEvent(this, EVENT_SONAR_WAVE);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.CAVE_DEEP_RESONANCE.get(), SoundSource.HOSTILE, 1.06F, 0.88F);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.02F, 0.94F);

        double yawRad = this.getYRot() * Mth.DEG_TO_RAD;
        double fwdX = -Math.sin(yawRad);
        double fwdZ = Math.cos(yawRad);
        double outerRadius = AbyssalTrenchBehemothMath.SONAR_OUTER_RADIUS;

        AABB box = this.getBoundingBox().inflate(outerRadius, 4.5, outerRadius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            if (!AbyssalTrenchBehemothMath.isInSonarShockwave(dx, dz, fwdX, fwdZ)) {
                continue;
            }
            double dist = Math.hypot(dx, dz);
            float dmg = AbyssalTrenchBehemothMath.computeSonarShockwaveDamage(dist, phase2);
            if (dmg > 0.0F) {
                victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg);
                ModEffectsV2.applyBlackGooCoating(victim, 180, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.WEAKNESS, 90, 0), this);
                victim.addEffect(new MobEffectInstance(MobEffects.DARKNESS, 70, 0), this);
                double hDist = Math.max(0.4, dist);
                victim.push((dx / hDist) * 1.65, 0.46, (dz / hDist) * 1.65);
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            // Concentric hydro-sonic pressure arcs: 6 inner + 6 forward outer = 12 <= cap
            double baseAngle = Math.atan2(fwdZ, fwdX);
            for (int i = 0; i < 6; i++) {
                double ringAng = (Mth.TWO_PI * i) / 6.0;
                serverLevel.sendParticles(
                        SONAR_CREST_DUST,
                        this.getX() + Math.cos(ringAng) * 3.4,
                        this.getY() + 1.35,
                        this.getZ() + Math.sin(ringAng) * 3.4,
                        1, 0.14, 0.16, 0.14, 0.06
                );
                double coneOff = ((i / 5.0) * 2.0 - 1.0) * 1.15;
                double coneAng = baseAngle + coneOff;
                serverLevel.sendParticles(
                        BIOLUM_CYAN_DUST,
                        this.getX() + Math.cos(coneAng) * 7.5,
                        this.getY() + 1.50,
                        this.getZ() + Math.sin(coneAng) * 7.5,
                        1, 0.18, 0.22, 0.18, 0.08
                );
            }
        }
    }

    private void spawnClientAmbientParticles() {
        boolean phase2 = isPhase2Hadal();
        int interval = isWhirlpoolActive() ? 2 : (phase2 ? 4 : 7);
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ang = this.tickCount * 0.29;
        double rad = isWhirlpoolActive() ? 2.6 : 1.35;
        this.level().addParticle(
                phase2 ? BIOLUM_CYAN_DUST : HADAL_VIOLET_DUST,
                this.getX() + Math.cos(ang) * rad,
                this.getY() + 0.9 + this.random.nextDouble() * 1.3,
                this.getZ() + Math.sin(ang) * rad,
                0.0, 0.035, 0.0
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
        this.jawSnapAnimTicks = AbyssalTrenchBehemothMath.JAW_SNAP_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_JAW_SNAP);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 160, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 0), this);
            serverLevel.playSound(
                    null,
                    this.blockPosition(),
                    ModSoundsV2.V5_ANGLER_SNAP.get(),
                    SoundSource.HOSTILE,
                    0.92F,
                    0.72F
            );
        }
        return hurt;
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
            if (player.isRemoved()
                    || player.hasDisconnected()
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
        this.pendingInkTicks = 0;
        this.pendingSonarTicks = 0;
        this.whirlpoolTicksRemaining = 0;
        setWhirlpoolActive(false);
        setWindupProgress(0.0F);
        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V3_BOSS_DEFEAT_FANFARE.get(), SoundSource.HOSTILE, 1.06F, 0.92F);
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
                serverLevel.sendParticles(BIOLUM_CYAN_DUST, this.getX(), this.getY() + 1.4, this.getZ(), 6, 1.4, 1.0, 1.4, 0.09);
                serverLevel.sendParticles(ParticleTypes.SQUID_INK, this.getX(), this.getY() + 1.5, this.getZ(), 6, 1.3, 0.9, 1.3, 0.08);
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
        output.putInt(TAG_PHASE_2, isPhase2Hadal() ? 1 : 0);
        output.putInt(TAG_WHIRLPOOL_CD, Math.max(0, this.whirlpoolCooldown));
        output.putInt(TAG_INK_CD, Math.max(0, this.inkPulseCooldown));
        output.putInt(TAG_SONAR_CD, Math.max(0, this.sonarCooldown));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        boolean phase2 = input.getIntOr(TAG_PHASE_2, 0) != 0;
        setPhase2Hadal(phase2);
        this.bossEvent.setCreateWorldFog(phase2);
        this.whirlpoolCooldown = Math.clamp(input.getIntOr(TAG_WHIRLPOOL_CD, 85), 0, 260);
        this.inkPulseCooldown = Math.clamp(input.getIntOr(TAG_INK_CD, 52), 0, 240);
        this.sonarCooldown = Math.clamp(input.getIntOr(TAG_SONAR_CD, 110), 0, 280);
        this.pendingInkTicks = 0;
        this.pendingSonarTicks = 0;
        this.whirlpoolTicksRemaining = 0;
        setWhirlpoolActive(false);
        setWindupProgress(0.0F);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(AbyssalTrenchBehemothMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
        if (this.hasCustomName()) {
            this.bossEvent.setName(this.getDisplayName());
        }
    }

    @Override
    public boolean isPushedByFluid() {
        return false;
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource damageSource) {
        return false;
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
        return ModSoundsV2.CAVE_DEEP_RESONANCE.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V3_BOSS_DEFEAT_FANFARE.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.TANK_DIVE_SPLASH.get(), 0.55F, 0.65F + this.random.nextFloat() * 0.12F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.85F;
    }
}
