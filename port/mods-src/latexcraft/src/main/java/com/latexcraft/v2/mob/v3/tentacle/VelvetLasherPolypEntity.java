package com.latexcraft.v2.mob.v3.tentacle;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;

/**
 * Rooted ambush velvet-magenta polyp horror ({@code latexcraft:velvet_lasher_polyp}).
 *
 * <p>Coils tightly into a pulsing magenta flora bud until prey enters ambush range, then bursts
 * open its 4 fanged petal jaws and lashes targets with 6 long-reach articulated whip-tentacles
 * that coat and reel victims toward its glowing maw.
 */
public class VelvetLasherPolypEntity extends Monster {

    public static final String ENTITY_ID = "velvet_lasher_polyp";

    public static final double MAX_HEALTH = 48.0;
    public static final double ARMOR = 6.0;
    public static final double KNOCKBACK_RESISTANCE = 0.92;
    public static final double MOVEMENT_SPEED = 0.14;
    public static final double ATTACK_DAMAGE = 8.0;
    public static final double FOLLOW_RANGE = 22.0;

    public static final double AMBUSH_TRIGGER_RANGE = 9.5;
    public static final double WHIP_LASH_REACH = 5.5;
    public static final int LASH_CHARGE_TICKS = 14;
    public static final int LASH_STRIKE_TICKS = 12;
    public static final int LASH_COOLDOWN_TICKS = 42;
    public static final int HIT_COATING_TICKS = 120;
    public static final int HIT_SLOWNESS_TICKS = 60;

    private static final EntityDataAccessor<Boolean> DATA_COILED =
            SynchedEntityData.defineId(VelvetLasherPolypEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Integer> DATA_LASH_CHARGE =
            SynchedEntityData.defineId(VelvetLasherPolypEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_LASH_STRIKE =
            SynchedEntityData.defineId(VelvetLasherPolypEntity.class, EntityDataSerializers.INT);

    private static final DustParticleOptions VELVET_SPORE_DUST =
            new DustParticleOptions(0xD8389A, 0.95F);
    private static final DustParticleOptions MAW_AMBER_DUST =
            new DustParticleOptions(0xE8964A, 0.80F);

    private int lastBurstTick = -10;

    public VelvetLasherPolypEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 15;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkPolypSpawnRules(
            EntityType<VelvetLasherPolypEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_COILED, Boolean.TRUE);
        builder.define(DATA_LASH_CHARGE, 0);
        builder.define(DATA_LASH_STRIKE, 0);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new PolypAmbushLashGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientPolypSpores();
        } else {
            int strike = getLashStrikeTicks();
            if (strike > 0) {
                setLashStrikeTicks(strike - 1);
            }
            LivingEntity target = this.getTarget();
            double coilThreshold = AMBUSH_TRIGGER_RANGE + 4.5;
            boolean shouldCoil = (target == null || !target.isAlive()
                    || this.distanceToSqr(target) > coilThreshold * coilThreshold);
            if (shouldCoil != isCoiled()) {
                setCoiled(shouldCoil);
                if (!shouldCoil
                        && this.level() instanceof ServerLevel serverLevel
                        && LatexSoundThrottle.tryAcquireEntityCooldown(
                                this,
                                LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                                LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
                    serverLevel.playSound(
                            null,
                            this.getX(),
                            this.getEyeY(),
                            this.getZ(),
                            ModSoundsV2.ROPE_SNAP.get(),
                            SoundSource.HOSTILE,
                            0.65F,
                            0.78F);
                }
            }
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        setCoiled(false);
        setLashStrikeTicks(LASH_STRIKE_TICKS);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            applyWhipLashEffects(serverLevel, living);
        }
        return hurt;
    }

    private void executeWhipLash(ServerLevel serverLevel, LivingEntity target) {
        setLashStrikeTicks(LASH_STRIKE_TICKS);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                ModSoundsV2.ROPE_SNAP.get(),
                SoundSource.HOSTILE,
                0.95F,
                1.18F + this.random.nextFloat() * 0.16F);

        double strikeReach = WHIP_LASH_REACH + 0.5;
        if (this.distanceToSqr(target) <= strikeReach * strikeReach) {
            float damage = (float) this.getAttributeValue(Attributes.ATTACK_DAMAGE);
            if (target.hurtServer(serverLevel, this.damageSources().mobAttack(this), damage)) {
                applyWhipLashEffects(serverLevel, target);
            }
        }
    }

    private void applyWhipLashEffects(ServerLevel serverLevel, LivingEntity victim) {
        ModEffectsV2.applyBlackGooCoating(victim, HIT_COATING_TICKS, 0);
        victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
        // Elastic whip tug pulling victim slightly toward the glowing polyp maw
        double dx = this.getX() - victim.getX();
        double dz = this.getZ() - victim.getZ();
        double hDist = Math.max(0.4, Math.hypot(dx, dz));
        victim.push(dx / hDist * 0.32, 0.12, dz / hDist * 0.32);

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(victim.getX(), victim.getY(), victim.getZ(), 48.0)) {
            serverLevel.sendParticles(
                    VELVET_SPORE_DUST, victim.getX(), victim.getY() + 0.9, victim.getZ(), 6, 0.34, 0.28, 0.34, 0.06);
            serverLevel.sendParticles(
                    MAW_AMBER_DUST, this.getX(), this.getY() + 1.1, this.getZ(), 4, 0.24, 0.20, 0.24, 0.04);
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 4) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    private void spawnClientPolypSpores() {
        if (!isCoiled()) {
            if (this.random.nextInt(5) == 0) {
                this.level().addParticle(
                        this.random.nextBoolean() ? VELVET_SPORE_DUST : MAW_AMBER_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.65,
                        this.getY() + 0.95 + this.random.nextDouble() * 0.35,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.65,
                        0.0, 0.025, 0.0);
            }
        } else if (this.random.nextInt(18) == 0) {
            this.level().addParticle(
                    VELVET_SPORE_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.5,
                    this.getY() + 0.45,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.5,
                    0.0, 0.012, 0.0);
        }
    }

    public boolean isCoiled() {
        return this.entityData.get(DATA_COILED);
    }

    public void setCoiled(boolean coiled) {
        if (this.entityData.get(DATA_COILED) != coiled) {
            this.entityData.set(DATA_COILED, coiled);
        }
    }

    public int getLashChargeTicks() {
        return Math.max(0, this.entityData.get(DATA_LASH_CHARGE));
    }

    public void setLashChargeTicks(int ticks) {
        int clamped = Math.clamp(ticks, 0, LASH_CHARGE_TICKS);
        if (this.entityData.get(DATA_LASH_CHARGE) != clamped) {
            this.entityData.set(DATA_LASH_CHARGE, clamped);
        }
    }

    public float getLashChargeProgress(float partialTick) {
        int ticks = getLashChargeTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        return Math.clamp((ticks + partialTick * 0.5F) / (float) LASH_CHARGE_TICKS, 0.0F, 1.0F);
    }

    public int getLashStrikeTicks() {
        return Math.max(0, this.entityData.get(DATA_LASH_STRIKE));
    }

    public void setLashStrikeTicks(int ticks) {
        int clamped = Math.clamp(ticks, 0, LASH_STRIKE_TICKS);
        if (this.entityData.get(DATA_LASH_STRIKE) != clamped) {
            this.entityData.set(DATA_LASH_STRIKE, clamped);
        }
    }

    public float getLashStrikeProgress(float partialTick) {
        int ticks = getLashStrikeTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        return Math.clamp((ticks - partialTick * 0.5F) / (float) LASH_STRIKE_TICKS, 0.0F, 1.0F);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.DIM_AMBIENT_DRIP.get();
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.62F;
    }

    @Override
    public int getAmbientSoundInterval() {
        return 260;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.WEAVER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.WEAVER_DEATH.get();
    }

    /** Rooted ambush uncoil and long-reach whip-tentacle strike goal. */
    private static final class PolypAmbushLashGoal extends Goal {
        private final VelvetLasherPolypEntity polyp;
        private int lashCooldown = 16;
        private int chargeTimer = 0;

        private PolypAmbushLashGoal(VelvetLasherPolypEntity polyp) {
            this.polyp = polyp;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.polyp.getTarget();
            double engageRange = AMBUSH_TRIGGER_RANGE + 4.0;
            return target != null
                    && target.isAlive()
                    && this.polyp.distanceToSqr(target) <= engageRange * engageRange;
        }

        @Override
        public boolean canContinueToUse() {
            return canUse();
        }

        @Override
        public void start() {
            this.polyp.setCoiled(false);
            this.chargeTimer = 0;
        }

        @Override
        public void stop() {
            this.chargeTimer = 0;
            this.polyp.setLashChargeTicks(0);
            this.polyp.getNavigation().stop();
        }

        @Override
        public void tick() {
            LivingEntity target = this.polyp.getTarget();
            if (target == null || !target.isAlive()) {
                return;
            }
            this.polyp.getLookControl().setLookAt(target, 35.0F, 35.0F);
            double distSq = this.polyp.distanceToSqr(target);
            boolean hasLos = this.polyp.getSensing().hasLineOfSight(target);

            // Rooted turret feel: stay planted within whip reach, only creep slowly if prey kites
            double creepThreshold = WHIP_LASH_REACH - 0.8;
            if (distSq > creepThreshold * creepThreshold) {
                this.polyp.getNavigation().moveTo(target, 1.0);
            } else {
                this.polyp.getNavigation().stop();
            }

            if (this.chargeTimer > 0) {
                double abortReach = WHIP_LASH_REACH + 2.0;
                if (!hasLos || distSq > abortReach * abortReach) {
                    this.chargeTimer = 0;
                    this.polyp.setLashChargeTicks(0);
                    return;
                }
                this.chargeTimer++;
                this.polyp.setLashChargeTicks(this.chargeTimer);
                if (this.chargeTimer >= LASH_CHARGE_TICKS) {
                    this.chargeTimer = 0;
                    this.polyp.setLashChargeTicks(0);
                    this.lashCooldown = LASH_COOLDOWN_TICKS + this.polyp.getRandom().nextInt(18);
                    if (this.polyp.level() instanceof ServerLevel serverLevel) {
                        this.polyp.executeWhipLash(serverLevel, target);
                    }
                }
                return;
            }

            if (this.lashCooldown > 0) {
                this.lashCooldown--;
            } else if (hasLos && distSq <= WHIP_LASH_REACH * WHIP_LASH_REACH) {
                this.chargeTimer = 1;
                this.polyp.setLashChargeTicks(1);
                if (this.polyp.level() instanceof ServerLevel serverLevel) {
                    serverLevel.playSound(
                            null,
                            this.polyp.getX(),
                            this.polyp.getEyeY(),
                            this.polyp.getZ(),
                            ModSoundsV2.WEAVER_IDLE.get(),
                            SoundSource.HOSTILE,
                            0.75F,
                            1.30F);
                }
            }
        }
    }
}
