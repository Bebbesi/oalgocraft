package com.latexcraft.v3.mob.fanatic;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.Goal;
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
import net.minecraft.world.phys.AABB;

/**
 * {@code latexcraft:v3_fanatic_acolyte} — head-to-toe glossy obsidian latex hooded cultist with
 * sculpted gas-mask and strapped latex ritual blade (28 HP, pack ambush AI).
 *
 * <p>Crouches into a low stealth-ambush stance when approaching prey alongside fanatic packmates,
 * then erupts into an angled flanking rush delivering a bonus ambush blade slash.
 */
public class FanaticAcolyteEntity extends AbstractFanaticMobEntity {

    public static final double MAX_HEALTH = 28.0;
    public static final double ARMOR = 3.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double ATTACK_DAMAGE = 5.5;
    public static final double FOLLOW_RANGE = 28.0;
    public static final double KNOCKBACK_RESISTANCE = 0.15;

    public static final float AMBUSH_BONUS_DAMAGE = 2.0F;
    public static final double PACK_SYNERGY_RADIUS = 14.0;
    public static final double AMBUSH_DASH_SPEED = 0.44;
    public static final double AMBUSH_FLANK_ANGLE_RAD = 0.42; // ~24 deg flank arc

    private static final byte EVENT_BLADE_SLASH = 4;
    private static final int ATTACK_ANIM_DURATION_TICKS = 11;

    private static final EntityDataAccessor<Boolean> DATA_AMBUSHING =
            SynchedEntityData.defineId(FanaticAcolyteEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_LUNGING =
            SynchedEntityData.defineId(FanaticAcolyteEntity.class, EntityDataSerializers.BOOLEAN);

    private int attackAnimTicks;
    private int ambushEmpoweredTicks;

    // Client-side smooth interpolation
    private float ambushAnim;
    private float prevAmbushAnim;
    private float lungeAnim;
    private float prevLungeAnim;

    public FanaticAcolyteEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 7;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_AMBUSHING, false);
        builder.define(DATA_LUNGING, false);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new AcolytePackAmbushGoal(this));
        this.goalSelector.addGoal(3, new MeleeAttackGoal(this, 1.12, true));
        this.goalSelector.addGoal(6, new WaterAvoidingRandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(7, new LookAtPlayerGoal(this, Player.class, 10.0F));
        this.goalSelector.addGoal(8, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this, AbstractFanaticMobEntity.class).setAlertOthers());
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public void aiStep() {
        super.aiStep();

        if (this.attackAnimTicks > 0) {
            this.attackAnimTicks--;
        }

        if (!this.level().isClientSide()) {
            if (this.ambushEmpoweredTicks > 0) {
                this.ambushEmpoweredTicks--;
                if (this.ambushEmpoweredTicks == 0) {
                    setLunging(false);
                }
            }
        } else {
            this.prevAmbushAnim = this.ambushAnim;
            this.prevLungeAnim = this.lungeAnim;
            this.ambushAnim = Mth.lerp(0.28F, this.ambushAnim, isAmbushing() ? 1.0F : 0.0F);
            this.lungeAnim = Mth.lerp(0.32F, this.lungeAnim, isLunging() ? 1.0F : 0.0F);

            if ((isAmbushing() || isLunging()) && this.random.nextInt(4) == 0) {
                this.level().addParticle(
                        BLACK_LATEX_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.55,
                        this.getY() + 0.35 + this.random.nextDouble() * 0.9,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.55,
                        0.0,
                        0.02,
                        0.0);
            }
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        this.attackAnimTicks = ATTACK_ANIM_DURATION_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_BLADE_SLASH);

        boolean ambushStrike = this.ambushEmpoweredTicks > 0;
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            if (ambushStrike) {
                this.ambushEmpoweredTicks = 0;
                setLunging(false);
                living.hurtServer(serverLevel, this.damageSources().mobAttack(this), AMBUSH_BONUS_DAMAGE);
                living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 35, 0), this);
                serverLevel.sendParticles(
                        CRIMSON_RITE_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.55,
                        living.getZ(),
                        10,
                        0.32,
                        0.28,
                        0.32,
                        0.05);
            }
            if (LatexSoundThrottle.tryAcquireEntityCooldown(
                    this, LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH, 10L)) {
                serverLevel.playSound(
                        null,
                        this.getX(),
                        this.getEyeY(),
                        this.getZ(),
                        ModSoundsV2.V6_MANTIS_SLASH.get(),
                        SoundSource.HOSTILE,
                        0.72F,
                        1.06F + this.random.nextFloat() * 0.14F);
            }
        }
        return hurt;
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_BLADE_SLASH) {
            this.attackAnimTicks = ATTACK_ANIM_DURATION_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    public boolean isAmbushing() {
        return this.entityData.get(DATA_AMBUSHING);
    }

    public void setAmbushing(boolean ambushing) {
        setBoolData(DATA_AMBUSHING, ambushing);
    }

    public boolean isLunging() {
        return this.entityData.get(DATA_LUNGING);
    }

    public void setLunging(boolean lunging) {
        setBoolData(DATA_LUNGING, lunging);
    }

    public float getAttackProgress(float partialTick) {
        if (this.attackAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.attackAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) ATTACK_ANIM_DURATION_TICKS), 0.0F, 1.0F);
    }

    public float getAmbushProgress(float partialTick) {
        return Mth.lerp(partialTick, this.prevAmbushAnim, this.ambushAnim);
    }

    public float getLungeProgress(float partialTick) {
        return Mth.lerp(partialTick, this.prevLungeAnim, this.lungeAnim);
    }

    private int countNearbyPackAllies(ServerLevel serverLevel) {
        AABB box = this.getBoundingBox().inflate(PACK_SYNERGY_RADIUS, 6.0, PACK_SYNERGY_RADIUS);
        List<Mob> allies = serverLevel.getEntitiesOfClass(
                Mob.class, box, mob -> mob != this && mob.isAlive() && isFanaticAlly(mob));
        return allies.size();
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSounds.GAS_MASK_BREATH.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 290;
    }

    @Override
    protected float getSoundVolume() {
        return 0.58F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.VACBED_HISS.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.CULTIST_CHANT.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSounds.HEEL_CLICK.get(), 0.24F, 0.92F + this.random.nextFloat() * 0.14F);
    }

    /**
     * Pack ambush tactical goal: crouches briefly when closing on a target (especially when nearby
     * fanatic packmates are engaged) then launches an angled flanking dash for an ambush strike.
     */
    private static final class AcolytePackAmbushGoal extends Goal {
        private static final double MIN_DIST_SQ = 16.0; // 4 blocks
        private static final double MAX_DIST_SQ = 196.0; // 14 blocks
        private static final int CROUCH_TICKS = 14;
        private static final int MIN_COOLDOWN = 80;
        private static final int MAX_COOLDOWN = 125;

        private final FanaticAcolyteEntity acolyte;
        private int cooldownTicks = 30;
        private int crouchTicksRemaining;
        private double flankSign = 1.0;

        private AcolytePackAmbushGoal(FanaticAcolyteEntity acolyte) {
            this.acolyte = acolyte;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.cooldownTicks > 0) {
                this.cooldownTicks--;
                return false;
            }
            if (!this.acolyte.onGround()) {
                return false;
            }
            LivingEntity target = this.acolyte.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.acolyte.distanceToSqr(target);
            if (distSq < MIN_DIST_SQ || distSq > MAX_DIST_SQ) {
                return false;
            }
            return this.acolyte.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.acolyte.getTarget();
            return this.crouchTicksRemaining > 0
                    && target != null
                    && target.isAlive()
                    && this.acolyte.distanceToSqr(target) <= MAX_DIST_SQ + 36.0;
        }

        @Override
        public void start() {
            this.crouchTicksRemaining = CROUCH_TICKS;
            this.flankSign = this.acolyte.getRandom().nextBoolean() ? 1.0 : -1.0;
            this.acolyte.setAmbushing(true);
            this.acolyte.getNavigation().stop();
        }

        @Override
        public void tick() {
            LivingEntity target = this.acolyte.getTarget();
            if (target == null) {
                this.crouchTicksRemaining = 0;
                return;
            }
            this.acolyte.getLookControl().setLookAt(target, 35.0F, 35.0F);
            this.crouchTicksRemaining--;

            if (this.crouchTicksRemaining == 0 && this.acolyte.level() instanceof ServerLevel serverLevel) {
                int packCount = this.acolyte.countNearbyPackAllies(serverLevel);
                double dashSpeed = AMBUSH_DASH_SPEED + Math.min(3, packCount) * 0.04;
                double angle = packCount > 0 ? this.flankSign * AMBUSH_FLANK_ANGLE_RAD : 0.0;
                double[] vel = computeFlankDashVelocity(
                        target.getX() - this.acolyte.getX(),
                        target.getZ() - this.acolyte.getZ(),
                        angle,
                        dashSpeed);
                this.acolyte.setDeltaMovement(vel[0], 0.24, vel[1]);
                this.acolyte.ambushEmpoweredTicks = 22;
                this.acolyte.setLunging(true);
                this.acolyte.alertNearbyFanatics(serverLevel, target, PACK_SYNERGY_RADIUS, 4);

                serverLevel.playSound(
                        null,
                        this.acolyte.getX(),
                        this.acolyte.getEyeY(),
                        this.acolyte.getZ(),
                        ModSounds.LATEX_SQUEAK.get(),
                        SoundSource.HOSTILE,
                        0.68F,
                        1.14F + this.acolyte.getRandom().nextFloat() * 0.14F);
                serverLevel.sendParticles(
                        BLACK_LATEX_DUST,
                        this.acolyte.getX(),
                        this.acolyte.getY() + 0.5,
                        this.acolyte.getZ(),
                        8,
                        0.3,
                        0.2,
                        0.3,
                        0.05);
            }
        }

        @Override
        public void stop() {
            this.acolyte.setAmbushing(false);
            this.cooldownTicks = MIN_COOLDOWN
                    + this.acolyte.getRandom().nextInt(MAX_COOLDOWN - MIN_COOLDOWN + 1);
        }
    }
}
