package com.latexcraft.v2.mob.v3.cave;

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
import net.minecraft.util.Mth;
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
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.ai.navigation.WallClimberNavigation;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;

/**
 * Stalactite Lurker ({@code latexcraft:stalactite_lurker}): subterranean ({@code Y < 56})
 * jagged obsidian-resin ambush predator with 4 articulated climbing legs, crystal-spike carapace,
 * wall-climbing agility, crouching ambush lunges, and snapping venomous mandibles.
 */
public class StalactiteLurkerEntity extends Monster {

    public static final String ENTITY_ID = "stalactite_lurker";
    public static final int MAX_SPAWN_Y = 56;

    public static final double MAX_HEALTH = 36.0;
    public static final double ARMOR = 5.0;
    public static final double MOVEMENT_SPEED = 0.31;
    public static final double ATTACK_DAMAGE = 6.5;
    public static final double FOLLOW_RANGE = 26.0;
    public static final double KNOCKBACK_RESISTANCE = 0.35;

    public static final int AMBUSH_TOTAL_TICKS = 18;
    public static final int AMBUSH_LEAP_TICK = 4;
    public static final int SNAP_ANIM_TICKS = 10;
    public static final int AMBUSH_COOLDOWN_TICKS = 85;

    private static final String TAG_AMBUSH_COOLDOWN = "LurkerAmbushCooldown";

    private static final DustParticleOptions RESIN_DRIP_DUST =
            new DustParticleOptions(0xC83EE6, 0.85F);
    private static final DustParticleOptions OBSIDIAN_SHARD_DUST =
            new DustParticleOptions(0x281D38, 0.95F);
    private static final DustParticleOptions CYAN_SPARK_DUST =
            new DustParticleOptions(0x5CF2FF, 0.65F);

    private static final EntityDataAccessor<Boolean> DATA_CLIMBING =
            SynchedEntityData.defineId(StalactiteLurkerEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Integer> DATA_AMBUSH_TIMER =
            SynchedEntityData.defineId(StalactiteLurkerEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_SNAP_TIMER =
            SynchedEntityData.defineId(StalactiteLurkerEntity.class, EntityDataSerializers.INT);

    private int ambushCooldownTicks = 25;

    public StalactiteLurkerEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 10;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.STEP_HEIGHT, 1.0);
    }

    public static boolean checkCaveSpawnRules(
            EntityType<StalactiteLurkerEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (pos.getY() >= MAX_SPAWN_Y) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        return new WallClimberNavigation(this, level);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_CLIMBING, Boolean.FALSE);
        builder.define(DATA_AMBUSH_TIMER, 0);
        builder.define(DATA_SNAP_TIMER, 0);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new LurkerAmbushLeapGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.18, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public boolean onClimbable() {
        return this.isClimbing();
    }

    public boolean isClimbing() {
        return this.entityData.get(DATA_CLIMBING);
    }

    private void setClimbing(boolean climbing) {
        if (this.entityData.get(DATA_CLIMBING) != climbing) {
            this.entityData.set(DATA_CLIMBING, climbing);
        }
    }

    public int getAmbushTimerTicks() {
        return Math.max(0, this.entityData.get(DATA_AMBUSH_TIMER));
    }

    private void setAmbushTimer(int ticks) {
        int clamped = Math.max(0, ticks);
        if (this.entityData.get(DATA_AMBUSH_TIMER) != clamped) {
            this.entityData.set(DATA_AMBUSH_TIMER, clamped);
        }
    }

    private void setSnapTimer(int ticks) {
        int clamped = Math.max(0, ticks);
        if (this.entityData.get(DATA_SNAP_TIMER) != clamped) {
            this.entityData.set(DATA_SNAP_TIMER, clamped);
        }
    }

    /** Normalized ambush crouch/pounce progress in {@code [0, 1]} ({@code 0} when idle). */
    public float getAmbushProgress(float partialTick) {
        int ticks = getAmbushTimerTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) AMBUSH_TOTAL_TICKS), 0.0F, 1.0F);
    }

    /** Normalized snapping mandible progress in {@code [0, 1]} ({@code 0} when idle). */
    public float getSnapProgress(float partialTick) {
        int ticks = Math.max(0, this.entityData.get(DATA_SNAP_TIMER));
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SNAP_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void tick() {
        super.tick();
        if (!this.level().isClientSide()) {
            this.setClimbing(this.horizontalCollision);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientAmbushParticles();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);

        if (this.ambushCooldownTicks > 0) {
            this.ambushCooldownTicks--;
        }

        int ambush = getAmbushTimerTicks();
        if (ambush > 0) {
            ambush--;
            setAmbushTimer(ambush);
            if (ambush == AMBUSH_LEAP_TICK) {
                executeAmbushLeap(serverLevel);
            }
        }

        int snap = Math.max(0, this.entityData.get(DATA_SNAP_TIMER));
        if (snap > 0) {
            setSnapTimer(snap - 1);
        }
    }

    private void beginAmbushCrouch(ServerLevel serverLevel) {
        setAmbushTimer(AMBUSH_TOTAL_TICKS);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY() + 0.5,
                this.getZ(),
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                SoundSource.HOSTILE,
                0.78F,
                1.35F + this.random.nextFloat() * 0.16F);
        if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            serverLevel.sendParticles(
                    RESIN_DRIP_DUST,
                    this.getX(),
                    this.getY() + 0.55,
                    this.getZ(),
                    8,
                    0.35,
                    0.22,
                    0.35,
                    0.03);
        }
    }

    private void executeAmbushLeap(ServerLevel serverLevel) {
        LivingEntity target = this.getTarget();
        setSnapTimer(SNAP_ANIM_TICKS);
        if (target != null && target.isAlive()) {
            double dx = target.getX() - this.getX();
            double dz = target.getZ() - this.getZ();
            double hDist = Math.max(0.4, Math.hypot(dx, dz));
            double launchSpeed = Math.clamp(hDist * 0.16, 0.55, 1.05);
            this.setDeltaMovement(
                    (dx / hDist) * launchSpeed,
                    0.42,
                    (dz / hDist) * launchSpeed);
        }
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY() + 0.6,
                this.getZ(),
                ModSoundsV2.PROWLER_POUNCE.get(),
                SoundSource.HOSTILE,
                0.77F,
                1.18F + this.random.nextFloat() * 0.14F);
        if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            serverLevel.sendParticles(
                    OBSIDIAN_SHARD_DUST,
                    this.getX(),
                    this.getY() + 0.45,
                    this.getZ(),
                    12,
                    0.38,
                    0.25,
                    0.38,
                    0.08);
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        setSnapTimer(SNAP_ANIM_TICKS);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 160, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 0), this);
            serverLevel.playSound(
                    null,
                    this.getX(),
                    this.getY() + 0.6,
                    this.getZ(),
                    ModSoundsV2.CROSS_LATCH.get(),
                    SoundSource.HOSTILE,
                    0.92F,
                    1.32F + this.random.nextFloat() * 0.15F);
            if (serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 48.0)) {
                serverLevel.sendParticles(
                        RESIN_DRIP_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.5,
                        living.getZ(),
                        10,
                        0.28,
                        0.25,
                        0.28,
                        0.06);
            }
        }
        return hurt;
    }

    private void spawnClientAmbushParticles() {
        if (getAmbushTimerTicks() > AMBUSH_LEAP_TICK && (this.tickCount & 1) == 0) {
            float yawRad = this.yHeadRot * Mth.DEG_TO_RAD;
            double fx = -Mth.sin(yawRad) * 0.45;
            double fz = Mth.cos(yawRad) * 0.45;
            this.level().addParticle(
                    CYAN_SPARK_DUST,
                    this.getX() + fx + (this.random.nextDouble() - 0.5) * 0.35,
                    this.getY() + 0.48 + this.random.nextDouble() * 0.25,
                    this.getZ() + fz + (this.random.nextDouble() - 0.5) * 0.35,
                    0.0,
                    0.025,
                    0.0);
        } else if ((this.tickCount % 15) == 0) {
            this.level().addParticle(
                    RESIN_DRIP_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.75,
                    this.getY() + 0.55 + this.random.nextDouble() * 0.3,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.75,
                    0.0,
                    -0.02,
                    0.0);
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_AMBUSH_COOLDOWN, Math.max(0, this.ambushCooldownTicks));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.ambushCooldownTicks = Math.clamp(
                input.getIntOr(TAG_AMBUSH_COOLDOWN, 25), 0, AMBUSH_COOLDOWN_TICKS * 2);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.WEAVER_IDLE.get();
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

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.DIM_AMBIENT_DRIP.get(), 0.42F, 1.35F + this.random.nextFloat() * 0.2F);
    }

    /**
     * Pure helper verifying whether a target distance is inside the lurker's ambush leap band.
     */
    public static boolean isWithinAmbushRange(double distanceSq) {
        return Double.isFinite(distanceSq) && distanceSq >= 16.0 && distanceSq <= 132.25;
    }

    private static final class LurkerAmbushLeapGoal extends Goal {
        private final StalactiteLurkerEntity mob;

        private LurkerAmbushLeapGoal(StalactiteLurkerEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.mob.ambushCooldownTicks > 0 || !this.mob.onGround() || this.mob.getAmbushTimerTicks() > 0) {
                return false;
            }
            LivingEntity target = this.mob.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            return isWithinAmbushRange(this.mob.distanceToSqr(target))
                    && this.mob.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            return this.mob.getAmbushTimerTicks() > 0;
        }

        @Override
        public void start() {
            this.mob.getNavigation().stop();
            if (this.mob.level() instanceof ServerLevel serverLevel) {
                this.mob.beginAmbushCrouch(serverLevel);
            }
        }

        @Override
        public void tick() {
            LivingEntity target = this.mob.getTarget();
            if (target != null && target.isAlive()) {
                this.mob.getLookControl().setLookAt(target, 35.0F, 35.0F);
            }
        }

        @Override
        public void stop() {
            this.mob.ambushCooldownTicks = AMBUSH_COOLDOWN_TICKS + this.mob.getRandom().nextInt(30);
        }
    }
}
