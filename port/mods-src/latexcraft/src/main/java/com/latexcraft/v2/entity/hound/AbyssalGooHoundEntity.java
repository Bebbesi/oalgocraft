package com.latexcraft.v2.entity.hound;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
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
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Agile pack-hunting glossy quadrupedal predator ({@code latexcraft:abyssal_goo_hound}).
 *
 * <p>Crouches low into a pack-hunt sprint across the Latex Basin and Rubber Wastes, rallies nearby
 * pack mates with a resonant bark/howl, leaps at prey with an arcing glossy goo trail and snapping
 * maw bite, and coats victims in black goo. All SFX route directly through {@link ModSoundsV2}.
 */
public class AbyssalGooHoundEntity extends Monster {

    public static final double MAX_HEALTH = 32.0;
    public static final double ARMOR = 3.0;
    public static final double KNOCKBACK_RESISTANCE = 0.15;
    public static final double MOVEMENT_SPEED = 0.37;
    public static final double ATTACK_DAMAGE = 6.5;
    public static final double FOLLOW_RANGE = 28.0;

    public static final double PACK_ALERT_RADIUS = 16.0;
    public static final int MAX_PACK_ALLIES_PER_RALLY = 8;
    public static final int PACK_RALLY_COOLDOWN_TICKS = 120;
    public static final int BARK_COOLDOWN_TICKS = 50;
    public static final int BITE_ANIM_TICKS = 10;
    public static final int HOWL_ANIM_TICKS = 20;

    private static final EntityDataAccessor<Integer> DATA_BITE_TIMER =
            SynchedEntityData.defineId(AbyssalGooHoundEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_HOWL_TIMER =
            SynchedEntityData.defineId(AbyssalGooHoundEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Boolean> DATA_LEAPING =
            SynchedEntityData.defineId(AbyssalGooHoundEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_HUNTING =
            SynchedEntityData.defineId(AbyssalGooHoundEntity.class, EntityDataSerializers.BOOLEAN);

    private static final DustParticleOptions BLACK_GOO_TRAIL =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.0F);
    private static final DustParticleOptions ROSE_GOO_TRAIL =
            new DustParticleOptions(0xE8329E, 0.85F);

    private int packAlertCooldown;
    private int barkCooldownTicks;

    public AbyssalGooHoundEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 10;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.0);
    }

    public static boolean checkHoundSpawnRules(
            EntityType<AbyssalGooHoundEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_BITE_TIMER, 0);
        builder.define(DATA_HOWL_TIMER, 0);
        builder.define(DATA_LEAPING, false);
        builder.define(DATA_HUNTING, false);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new HoundPounceGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.22, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.90));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 10.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this).setAlertOthers(AbyssalGooHoundEntity.class));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientGooTrail();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);

        int bite = this.entityData.get(DATA_BITE_TIMER);
        if (bite > 0) {
            setBiteTimer(bite - 1);
        }
        int howl = this.entityData.get(DATA_HOWL_TIMER);
        if (howl > 0) {
            setHowlTimer(howl - 1);
        }
        if (this.packAlertCooldown > 0) {
            this.packAlertCooldown--;
        }
        if (this.barkCooldownTicks > 0) {
            this.barkCooldownTicks--;
        }

        LivingEntity target = this.getTarget();
        boolean hunting = target != null && target.isAlive();
        setHunting(hunting);

        boolean airborneLeap = !this.onGround() && this.getDeltaMovement().horizontalDistanceSqr() > 0.04;
        setLeaping(airborneLeap);

        // Throttled glossy obsidian & rose leap trails (only when a player is within tracking range)
        if (airborneLeap && (this.tickCount % 2 == 0)
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            serverLevel.sendParticles(
                    BLACK_GOO_TRAIL, this.getX(), this.getY() + 0.35, this.getZ(), 2, 0.24, 0.14, 0.24, 0.04);
            serverLevel.sendParticles(
                    ROSE_GOO_TRAIL, this.getX(), this.getY() + 0.42, this.getZ(), 1, 0.18, 0.12, 0.18, 0.03);
            if ((this.tickCount % 4) == 0) {
                serverLevel.sendParticles(
                        ParticleTypes.FALLING_OBSIDIAN_TEAR,
                        this.getX(), this.getY() + 0.3, this.getZ(), 1, 0.18, 0.1, 0.18, 0.0);
            }
        } else if (hunting
                && this.getDeltaMovement().horizontalDistanceSqr() > 0.032
                && (this.tickCount % 4 == 0)
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            serverLevel.sendParticles(
                    BLACK_GOO_TRAIL, this.getX(), this.getY() + 0.14, this.getZ(), 2, 0.22, 0.06, 0.22, 0.02);
        }
    }

    private void setBiteTimer(int ticks) {
        int clamped = Math.max(0, ticks);
        if (this.entityData.get(DATA_BITE_TIMER) != clamped) {
            this.entityData.set(DATA_BITE_TIMER, clamped);
        }
    }

    private void setHowlTimer(int ticks) {
        int clamped = Math.max(0, ticks);
        if (this.entityData.get(DATA_HOWL_TIMER) != clamped) {
            this.entityData.set(DATA_HOWL_TIMER, clamped);
        }
    }

    private void setLeaping(boolean leaping) {
        if (this.entityData.get(DATA_LEAPING) != leaping) {
            this.entityData.set(DATA_LEAPING, leaping);
        }
    }

    private void setHunting(boolean hunting) {
        if (this.entityData.get(DATA_HUNTING) != hunting) {
            this.entityData.set(DATA_HUNTING, hunting);
        }
    }

    @Override
    public void setTarget(LivingEntity target) {
        LivingEntity previous = this.getTarget();
        super.setTarget(target);
        if (target != null && previous == null
                && this.level() instanceof ServerLevel serverLevel
                && this.packAlertCooldown <= 0) {
            alertNearbyPack(serverLevel, target);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt && this.isAlive() && source.getEntity() instanceof LivingEntity attacker) {
            if (!(attacker instanceof AbyssalGooHoundEntity) && this.packAlertCooldown <= 0) {
                alertNearbyPack(serverLevel, attacker);
            }
        }
        return hurt;
    }

    /**
     * Rallies nearby {@link AbyssalGooHoundEntity} pack mates within {@value #PACK_ALERT_RADIUS}
     * blocks and triggers a brief pack-hunt speed burst.
     */
    public void alertNearbyPack(ServerLevel serverLevel, LivingEntity prey) {
        if (this.packAlertCooldown > 0 || prey == null || !prey.isAlive()) {
            return;
        }
        if (prey instanceof Player player && (player.isCreative() || player.isSpectator())) {
            return;
        }

        this.packAlertCooldown = PACK_RALLY_COOLDOWN_TICKS;
        AABB packBox = this.getBoundingBox().inflate(PACK_ALERT_RADIUS, 6.0, PACK_ALERT_RADIUS);
        List<AbyssalGooHoundEntity> pack = serverLevel.getEntitiesOfClass(
                AbyssalGooHoundEntity.class,
                packBox,
                ally -> ally != this && ally.isAlive() && !ally.isAlliedTo(prey));

        boolean packAlreadyRoared = this.barkCooldownTicks > 0;
        int rallied = 0;
        for (AbyssalGooHoundEntity ally : pack) {
            if (rallied >= MAX_PACK_ALLIES_PER_RALLY) {
                break;
            }
            if (ally.distanceToSqr(this) <= PACK_ALERT_RADIUS * PACK_ALERT_RADIUS) {
                if (ally.entityData.get(DATA_HOWL_TIMER) > 0 || ally.packAlertCooldown > PACK_RALLY_COOLDOWN_TICKS / 2) {
                    packAlreadyRoared = true;
                }
                if (ally.getTarget() == null || !ally.getTarget().isAlive()) {
                    ally.packAlertCooldown = PACK_RALLY_COOLDOWN_TICKS;
                    ally.barkCooldownTicks = Math.max(ally.barkCooldownTicks, BARK_COOLDOWN_TICKS);
                    ally.setTarget(prey);
                } else {
                    ally.packAlertCooldown = Math.max(ally.packAlertCooldown, PACK_RALLY_COOLDOWN_TICKS);
                }
                ally.addEffect(new MobEffectInstance(MobEffects.SPEED, 50, 0), this);
                ally.setHowlTimer(14);
                rallied++;
            }
        }

        if (!packAlreadyRoared && (rallied > 0 || this.random.nextFloat() < 0.55F)) {
            this.barkCooldownTicks = BARK_COOLDOWN_TICKS;
            setHowlTimer(HOWL_ANIM_TICKS);
            this.addEffect(new MobEffectInstance(MobEffects.SPEED, 50, 0), this);
            serverLevel.playSound(
                    null,
                    this.getX(),
                    this.getEyeY(),
                    this.getZ(),
                    ModSoundsV2.HOUND_BARK.get(),
                    SoundSource.HOSTILE,
                    0.78F,
                    0.84F + this.random.nextFloat() * 0.22F);
            serverLevel.sendParticles(
                    ROSE_GOO_TRAIL,
                    this.getX(),
                    this.getEyeY() + 0.15,
                    this.getZ(),
                    10,
                    0.35,
                    0.22,
                    0.35,
                    0.05);
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        setBiteTimer(BITE_ANIM_TICKS);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 120, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 35, 0), this);
            serverLevel.playSound(
                    null,
                    living.getX(),
                    living.getY() + 0.5,
                    living.getZ(),
                    ModSoundsV2.TANK_SPLASH_BLACK.get(),
                    SoundSource.HOSTILE,
                    0.65F,
                    1.28F);
            serverLevel.sendParticles(
                    BLACK_GOO_TRAIL,
                    living.getX(),
                    living.getY() + living.getBbHeight() * 0.45,
                    living.getZ(),
                    9,
                    0.28,
                    0.22,
                    0.28,
                    0.06);
            serverLevel.sendParticles(
                    ROSE_GOO_TRAIL,
                    living.getX(),
                    living.getY() + living.getBbHeight() * 0.45,
                    living.getZ(),
                    6,
                    0.24,
                    0.2,
                    0.24,
                    0.04);
        }
        return hurt;
    }

    private void spawnClientGooTrail() {
        boolean leap = isLeaping();
        boolean fast = this.getDeltaMovement().horizontalDistanceSqr() > 0.024 || leap || isHunting();
        if (leap) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.55;
            double py = this.getY() + 0.25 + this.random.nextDouble() * 0.35;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.55;
            this.level().addParticle(ROSE_GOO_TRAIL, px, py, pz, 0.0, -0.02, 0.0);
            this.level().addParticle(BLACK_GOO_TRAIL, px, py - 0.08, pz, 0.0, -0.03, 0.0);
        } else if (fast && this.random.nextInt(2) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.6;
            double py = this.getY() + 0.12 + this.random.nextDouble() * 0.3;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.6;
            this.level().addParticle(
                    this.random.nextInt(3) == 0 ? ROSE_GOO_TRAIL : BLACK_GOO_TRAIL,
                    px, py, pz, 0.0, 0.015, 0.0);
        } else if (this.random.nextInt(14) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.55;
            double py = this.getY() + 0.25 + this.random.nextDouble() * 0.45;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.55;
            this.level().addParticle(BLACK_GOO_TRAIL, px, py, pz, 0.0, -0.02, 0.0);
        }
    }

    public float getBiteProgress(float partialTick) {
        int ticks = Math.max(0, this.entityData.get(DATA_BITE_TIMER));
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) BITE_ANIM_TICKS), 0.0F, 1.0F);
    }

    public float getHowlProgress(float partialTick) {
        int ticks = Math.max(0, this.entityData.get(DATA_HOWL_TIMER));
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) HOWL_ANIM_TICKS), 0.0F, 1.0F);
    }

    public boolean isLeaping() {
        return this.entityData.get(DATA_LEAPING);
    }

    public boolean isHunting() {
        return this.entityData.get(DATA_HUNTING);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.HOUND_IDLE.get();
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
        return ModSoundsV2.HOUND_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.HOUND_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GOO_RAIN_SPLASH.get(), 0.24F, 1.12F + this.random.nextFloat() * 0.2F);
    }

    /**
     * Predatory mid-range leap goal: lunges low and fast at prey with an explosive glossy goo burst.
     */
    private static final class HoundPounceGoal extends Goal {
        private static final double MIN_LEAP_DIST_SQ = 10.24; // 3.2 blocks
        private static final double MAX_LEAP_DIST_SQ = 56.25; // 7.5 blocks

        private final AbyssalGooHoundEntity hound;
        private int cooldownTicks = 20;

        private HoundPounceGoal(AbyssalGooHoundEntity hound) {
            this.hound = hound;
            this.setFlags(EnumSet.of(Flag.JUMP, Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            if (this.cooldownTicks > 0) {
                this.cooldownTicks--;
                return false;
            }
            if (!this.hound.onGround()) {
                return false;
            }
            LivingEntity target = this.hound.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.hound.distanceToSqr(target);
            return distSq >= MIN_LEAP_DIST_SQ
                    && distSq <= MAX_LEAP_DIST_SQ
                    && this.hound.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            return !this.hound.onGround();
        }

        @Override
        public void start() {
            LivingEntity target = this.hound.getTarget();
            if (target == null) {
                return;
            }
            Vec3 delta = new Vec3(
                    target.getX() - this.hound.getX(),
                    0.0,
                    target.getZ() - this.hound.getZ());
            double hDist = Math.max(0.2, delta.horizontalDistance());
            Vec3 leapVel = new Vec3(delta.x / hDist * 0.82, 0.42, delta.z / hDist * 0.82);
            this.hound.setDeltaMovement(leapVel);
            this.hound.setLeaping(true);
            this.hound.setBiteTimer(BITE_ANIM_TICKS);

            if (this.hound.level() instanceof ServerLevel serverLevel) {
                if (this.hound.barkCooldownTicks <= 0) {
                    this.hound.barkCooldownTicks = BARK_COOLDOWN_TICKS;
                    serverLevel.playSound(
                            null,
                            this.hound.getX(),
                            this.hound.getEyeY(),
                            this.hound.getZ(),
                            ModSoundsV2.HOUND_BARK.get(),
                            SoundSource.HOSTILE,
                            0.95F,
                            1.10F + this.hound.getRandom().nextFloat() * 0.16F);
                }
                serverLevel.sendParticles(
                        BLACK_GOO_TRAIL,
                        this.hound.getX(),
                        this.hound.getY() + 0.25,
                        this.hound.getZ(),
                        12,
                        0.34,
                        0.16,
                        0.34,
                        0.08);
                serverLevel.sendParticles(
                        ROSE_GOO_TRAIL,
                        this.hound.getX(),
                        this.hound.getY() + 0.28,
                        this.hound.getZ(),
                        6,
                        0.28,
                        0.14,
                        0.28,
                        0.06);
            }
            this.cooldownTicks = 50 + this.hound.getRandom().nextInt(25);
        }
    }
}
