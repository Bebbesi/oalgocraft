package com.latexcraft.v2.mob.v3.tentacle;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.tags.FluidTags;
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
import net.minecraft.world.entity.MoverType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.control.SmoothSwimmingLookControl;
import net.minecraft.world.entity.ai.control.SmoothSwimmingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.RandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.ai.navigation.AmphibiousPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.Vec3;

/**
 * Abyssal Kraken Spawn ({@code latexcraft:abyssal_kraken_spawn}): predatory amphibious squid-horror
 * with a ridged glossy-obsidian mantle, twin glowing violet eyes, snapping chitinous beak, and 8
 * articulated 3-segment grasping tentacles that glide effortlessly through water and liquid latex
 * while stalking prey across shorelines and caverns.
 */
public class AbyssalKrakenSpawnEntity extends Monster {
    public static final String ENTITY_ID = "abyssal_kraken_spawn";

    public static final double MAX_HEALTH = 44.0;
    public static final double ARMOR = 4.0;
    public static final double MOVEMENT_SPEED = 0.29;
    public static final double ATTACK_DAMAGE = 7.5;
    public static final double FOLLOW_RANGE = 34.0;
    public static final double KNOCKBACK_RESISTANCE = 0.45;

    public static final int HIT_COATING_TICKS = 160;
    public static final int HIT_SLOWNESS_TICKS = 70;
    public static final int ATTACK_DURATION_TICKS = 14;
    public static final int GRASP_WINDUP_TICKS = 14;
    public static final int GRASP_COOLDOWN_TICKS = 90;
    public static final int MAX_PARTICLE_BURST = 12;

    private static final byte EVENT_ATTACK_LASH = 4;
    private static final String TAG_GRASP_COOLDOWN = "GraspCooldown";

    private static final DustParticleOptions ABYSSAL_INK_PARTICLE =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.0F);
    private static final DustParticleOptions VIOLET_GLOW_PARTICLE =
            new DustParticleOptions(0xB85CFF, 0.72F);
    private static final DustParticleOptions ROSE_BIOLUM_PARTICLE =
            new DustParticleOptions(0xE85CB8, 0.62F);

    private static final EntityDataAccessor<Boolean> DATA_SWIMMING =
            SynchedEntityData.defineId(AbyssalKrakenSpawnEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_GRASPING =
            SynchedEntityData.defineId(AbyssalKrakenSpawnEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_GRASP_CHARGE =
            SynchedEntityData.defineId(AbyssalKrakenSpawnEntity.class, EntityDataSerializers.FLOAT);

    private int graspCooldownTicks;
    private int attackAnimTicks;
    private int lastBurstTick = -10;
    private float prevSwimBlend;
    private float swimBlend;

    public AbyssalKrakenSpawnEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 11;
        this.setPathfindingMalus(PathType.WATER, 0.0F);
        this.moveControl = new SmoothSwimmingMoveControl<>(this, 85, 10, 0.08F, 0.65F, false);
        this.lookControl = new SmoothSwimmingLookControl(this, 20);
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

    /** Returns {@code true} for any non-empty, non-lava fluid (water or LatexCraft V2 liquids). */
    public static boolean isSwimmableFluid(FluidState fs) {
        return fs != null && !fs.isEmpty() && !fs.is(FluidTags.LAVA);
    }

    /**
     * Amphibious spawn rule accepting both Latex Dimension liquid basins/shores and caverns
     * (never lava).
     */
    public static boolean checkKrakenSpawnRules(
            EntityType<AbyssalKrakenSpawnEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        FluidState fs = level.getFluidState(pos);
        if (fs.is(FluidTags.LAVA)) {
            return false;
        }
        if (isSwimmableFluid(fs)) {
            return true;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        return new AmphibiousPathNavigation(this, level);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_SWIMMING, Boolean.FALSE);
        builder.define(DATA_GRASPING, Boolean.FALSE);
        builder.define(DATA_GRASP_CHARGE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new TentacleGraspLungeGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.15, true));
        this.goalSelector.addGoal(5, new RandomStrollGoal(this, 0.85, 40));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 14.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean canBreatheUnderwater() {
        return true;
    }

    @Override
    public boolean isPushedByFluid() {
        return false;
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    /** Returns {@code true} when submerged in vanilla water or any non-lava LatexCraft fluid. */
    public boolean isInLiquid() {
        return this.isInWater() || isSwimmableFluid(this.level().getFluidState(this.blockPosition()));
    }

    public boolean isAmphibiousSwimming() {
        return this.entityData.get(DATA_SWIMMING);
    }

    public void setAmphibiousSwimming(boolean swimming) {
        if (this.entityData.get(DATA_SWIMMING) != swimming) {
            this.entityData.set(DATA_SWIMMING, swimming);
        }
    }

    public boolean isGrasping() {
        return this.entityData.get(DATA_GRASPING);
    }

    public void setGrasping(boolean grasping) {
        if (this.entityData.get(DATA_GRASPING) != grasping) {
            this.entityData.set(DATA_GRASPING, grasping);
        }
        if (!grasping) {
            setGraspCharge(0.0F);
        }
    }

    public float getGraspCharge() {
        return Math.clamp(this.entityData.get(DATA_GRASP_CHARGE), 0.0F, 1.0F);
    }

    public void setGraspCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 5.0F) * 0.2F);
        if (Math.abs(this.entityData.get(DATA_GRASP_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_GRASP_CHARGE, quantized);
        }
    }

    public float getSwimBlend(float partialTick) {
        return Math.clamp(Mth.lerp(partialTick, this.prevSwimBlend, this.swimBlend), 0.0F, 1.0F);
    }

    public float getAttackProgress(float partialTick) {
        if (this.attackAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.attackAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) ATTACK_DURATION_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_ATTACK_LASH) {
            this.attackAnimTicks = ATTACK_DURATION_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void travel(Vec3 travelVector) {
        if (this.isEffectiveAi() && this.isInLiquid()) {
            this.moveRelative(0.032F, travelVector);
            this.move(MoverType.SELF, this.getDeltaMovement());
            Vec3 dm = this.getDeltaMovement();
            double vy = dm.y * 0.88 + (this.getTarget() == null ? -0.004 : 0.0);
            this.setDeltaMovement(dm.x * 0.88, vy, dm.z * 0.88);
        } else {
            super.travel(travelVector);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.attackAnimTicks > 0) {
            this.attackAnimTicks--;
        }

        if (!this.level().isClientSide()) {
            if (this.graspCooldownTicks > 0) {
                this.graspCooldownTicks--;
            }
            setAmphibiousSwimming(this.isInLiquid());
        } else {
            spawnAmbientKrakenParticles();
        }

        this.prevSwimBlend = this.swimBlend;
        float targetBlend = isAmphibiousSwimming() ? 1.0F : 0.0F;
        this.swimBlend = Mth.lerp(0.18F, this.swimBlend, targetBlend);
        if (Math.abs(this.swimBlend - targetBlend) < 0.005F) {
            this.swimBlend = targetBlend;
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.attackAnimTicks = ATTACK_DURATION_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_ATTACK_LASH);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);

            // Grasping tentacle inward pull so prey feels snared by the kraken's arms
            double dx = this.getX() - living.getX();
            double dz = this.getZ() - living.getZ();
            double len = Math.hypot(dx, dz);
            if (len > 0.75) {
                double scale = 0.22 / len;
                living.push(dx * scale, 0.08, dz * scale);
            }

            spawnHitInkBurst(serverLevel, living);
            this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.75F, 0.92F + this.random.nextFloat() * 0.18F);
        }
        return hurt;
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 4) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    private void spawnHitInkBurst(ServerLevel serverLevel, LivingEntity target) {
        if (!canEmitServerBurst()
                || !serverLevel.hasNearbyAlivePlayer(target.getX(), target.getY(), target.getZ(), 48.0)) {
            return;
        }
        double cx = target.getX();
        double cy = target.getY() + target.getBbHeight() * 0.5;
        double cz = target.getZ();
        serverLevel.sendParticles(ABYSSAL_INK_PARTICLE, cx, cy, cz, 5, 0.35, 0.25, 0.35, 0.06);
        serverLevel.sendParticles(VIOLET_GLOW_PARTICLE, cx, cy, cz, 4, 0.30, 0.22, 0.30, 0.05);
        serverLevel.sendParticles(ParticleTypes.SQUID_INK, cx, cy, cz, 3, 0.24, 0.20, 0.24, 0.04);
    }

    private void triggerJetLungeBurst(ServerLevel serverLevel) {
        this.attackAnimTicks = ATTACK_DURATION_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_ATTACK_LASH);
        this.playSound(ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(), 0.65F, 1.25F + this.random.nextFloat() * 0.15F);
        if (!canEmitServerBurst()
                || !serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            return;
        }
        serverLevel.sendParticles(ABYSSAL_INK_PARTICLE, this.getX(), this.getY() + 0.55, this.getZ(), 6, 0.42, 0.26, 0.42, 0.08);
        serverLevel.sendParticles(VIOLET_GLOW_PARTICLE, this.getX(), this.getY() + 0.65, this.getZ(), 4, 0.36, 0.24, 0.36, 0.06);
        serverLevel.sendParticles(ROSE_BIOLUM_PARTICLE, this.getX(), this.getY() + 0.50, this.getZ(), 2, 0.30, 0.20, 0.30, 0.04);
    }

    private void spawnAmbientKrakenParticles() {
        if (isGrasping()) {
            if ((this.tickCount % 3) == 0) {
                double ang = this.tickCount * 0.45;
                this.level().addParticle(
                        VIOLET_GLOW_PARTICLE,
                        this.getX() + Math.cos(ang) * 0.65,
                        this.getY() + 0.45,
                        this.getZ() + Math.sin(ang) * 0.65,
                        0.0,
                        0.025,
                        0.0
                );
            }
            return;
        }
        if (isAmphibiousSwimming()) {
            if ((this.tickCount % 6) == 0) {
                this.level().addParticle(
                        ROSE_BIOLUM_PARTICLE,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.7,
                        this.getY() + 0.4 + this.random.nextDouble() * 0.4,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.7,
                        0.0,
                        0.015,
                        0.0
                );
            }
        } else if (this.random.nextInt(14) == 0) {
            this.level().addParticle(
                    ABYSSAL_INK_PARTICLE,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.75,
                    this.getY() + 0.55,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.75,
                    0.0,
                    -0.035,
                    0.0
            );
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_GRASP_COOLDOWN, this.graspCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.graspCooldownTicks = Math.clamp(input.getIntOr(TAG_GRASP_COOLDOWN, 0), 0, GRASP_COOLDOWN_TICKS * 2);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.HOUND_IDLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 260;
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
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.HOUND_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.HOUND_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSounds.LATEX_SQUEAK.get(), 0.28F, 0.82F + this.random.nextFloat() * 0.18F);
    }

    /**
     * Predatory amphibious tentacle-coil wind-up followed by a directional jet-propelled lunge
     * toward prey at mid-range ({@code 3.5..11.0} blocks) both on land and in liquid.
     */
    private static final class TentacleGraspLungeGoal extends Goal {
        private static final double MIN_RANGE_SQ = 12.25;
        private static final double MAX_RANGE_SQ = 121.0;

        private final AbyssalKrakenSpawnEntity kraken;
        private int windupRemaining;

        private TentacleGraspLungeGoal(AbyssalKrakenSpawnEntity kraken) {
            this.kraken = kraken;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.kraken.tickCount & 3) != 0 || this.kraken.graspCooldownTicks > 0 || this.kraken.isVehicle()) {
                return false;
            }
            LivingEntity target = this.kraken.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.kraken.distanceToSqr(target);
            return distSq >= MIN_RANGE_SQ && distSq <= MAX_RANGE_SQ
                    && this.kraken.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.kraken.getTarget();
            return this.windupRemaining > 0 && target != null && target.isAlive()
                    && this.kraken.distanceToSqr(target) <= MAX_RANGE_SQ + 16.0;
        }

        @Override
        public void start() {
            this.windupRemaining = GRASP_WINDUP_TICKS;
            this.kraken.setGrasping(true);
            this.kraken.setGraspCharge(0.20F);
            this.kraken.getNavigation().stop();
        }

        @Override
        public void stop() {
            this.kraken.setGrasping(false);
        }

        @Override
        public void tick() {
            LivingEntity target = this.kraken.getTarget();
            if (target == null || !target.isAlive()) {
                this.windupRemaining = 0;
                return;
            }
            this.kraken.getLookControl().setLookAt(target, 36.0F, 36.0F);
            this.windupRemaining--;
            float charge = 1.0F - ((float) Math.max(0, this.windupRemaining) / (float) GRASP_WINDUP_TICKS);
            this.kraken.setGraspCharge(charge);

            if (this.windupRemaining <= 0) {
                executeJetLunge(target);
            }
        }

        private void executeJetLunge(LivingEntity target) {
            this.kraken.setGrasping(false);
            double dx = target.getX() - this.kraken.getX();
            double dy = (target.getY() + target.getBbHeight() * 0.4) - (this.kraken.getY() + 0.5);
            double dz = target.getZ() - this.kraken.getZ();
            double horiz = Math.hypot(dx, dz);
            double speed = this.kraken.isInLiquid() ? 0.92 : 0.74;
            double vx = horiz > 1.0E-4 ? (dx / horiz) * speed : 0.0;
            double vz = horiz > 1.0E-4 ? (dz / horiz) * speed : 0.0;
            double vy = this.kraken.isInLiquid()
                    ? Math.clamp(dy * 0.14, -0.35, 0.42)
                    : Math.clamp(0.34 + dy * 0.06, 0.28, 0.48);

            this.kraken.setDeltaMovement(vx, vy, vz);
            this.kraken.graspCooldownTicks = GRASP_COOLDOWN_TICKS;
            if (this.kraken.level() instanceof ServerLevel serverLevel) {
                this.kraken.triggerJetLungeBurst(serverLevel);
            }
        }
    }
}
