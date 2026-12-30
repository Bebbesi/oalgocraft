package com.latexcraft.v2.entity.prowler;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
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
import net.minecraft.world.phys.Vec3;

/**
 * Glossy Latex Prowler ({@code latexcraft:latex_prowler}): sleek, panther-like quadrupedal
 * obsidian-latex predator that stalks low to the ground before launching explosive pounce lunges
 * that coat prey in {@code goo_coated_black}.
 */
public class LatexProwlerEntity extends Monster {
    public static final double MAX_HEALTH = 32.0;
    public static final double ARMOR = 3.0;
    public static final double MOVEMENT_SPEED = 0.34;
    public static final double ATTACK_DAMAGE = 6.5;
    public static final double FOLLOW_RANGE = 32.0;
    public static final double KNOCKBACK_RESISTANCE = 0.25;

    public static final int HIT_COATING_TICKS = 180;
    public static final int HIT_SLOWNESS_TICKS = 60;
    public static final int POUNCE_DURATION_TICKS = 16;
    public static final int ATTACK_DURATION_TICKS = 10;

    public static final String SOUND_IDLE = "prowler_idle";
    public static final String SOUND_POUNCE = "prowler_pounce";
    public static final String SOUND_HURT = "prowler_hurt";
    public static final String SOUND_DEATH = "prowler_death";

    private static final DustParticleOptions OBSIDIAN_GOO_PARTICLE =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.05F);
    private static final DustParticleOptions ROSE_STRIPE_PARTICLE =
            new DustParticleOptions(0xFF42A2, 0.72F);

    private static final EntityDataAccessor<Boolean> DATA_STALKING =
            SynchedEntityData.defineId(LatexProwlerEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Integer> DATA_POUNCE_TICKS =
            SynchedEntityData.defineId(LatexProwlerEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ATTACK_TICKS =
            SynchedEntityData.defineId(LatexProwlerEntity.class, EntityDataSerializers.INT);

    private int pounceCooldownTicks;

    public LatexProwlerEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 9;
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

    /**
     * Spawn rule supporting the Latex Dimension's perpetual twilight as well as dark biomes.
     */
    public static boolean checkProwlerSpawnRules(
            EntityType<LatexProwlerEntity> entityType,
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
        builder.define(DATA_STALKING, Boolean.FALSE);
        builder.define(DATA_POUNCE_TICKS, 0);
        builder.define(DATA_ATTACK_TICKS, 0);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new ProwlerStalkAndPounceGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.18, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 14.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    public boolean isStalking() {
        return this.entityData.get(DATA_STALKING);
    }

    public void setStalking(boolean stalking) {
        this.entityData.set(DATA_STALKING, stalking);
    }

    public int getPounceTicks() {
        return this.entityData.get(DATA_POUNCE_TICKS);
    }

    public float getPounceProgress(float partialTick) {
        int ticks = getPounceTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) POUNCE_DURATION_TICKS), 0.0F, 1.0F);
    }

    public float getAttackProgress(float partialTick) {
        int ticks = this.entityData.get(DATA_ATTACK_TICKS);
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) ATTACK_DURATION_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (!this.level().isClientSide()) {
            if (this.pounceCooldownTicks > 0) {
                this.pounceCooldownTicks--;
            }
            int pounce = this.entityData.get(DATA_POUNCE_TICKS);
            if (pounce > 0) {
                this.entityData.set(DATA_POUNCE_TICKS, pounce - 1);
            }
            int atk = this.entityData.get(DATA_ATTACK_TICKS);
            if (atk > 0) {
                this.entityData.set(DATA_ATTACK_TICKS, atk - 1);
            }
        } else {
            spawnProwlerAmbientParticles();
        }
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return super.causeFallDamage(Math.max(0.0, fallDistance - 4.0), damageMultiplier * 0.5F, source);
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        this.entityData.set(DATA_ATTACK_TICKS, ATTACK_DURATION_TICKS);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
            spawnHitSplashParticles(serverLevel, living);
            this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.72F, 1.25F + this.random.nextFloat() * 0.2F);
        }
        return hurt;
    }

    private void triggerPounceEffects(ServerLevel serverLevel) {
        this.entityData.set(DATA_POUNCE_TICKS, POUNCE_DURATION_TICKS);
        this.playSound(resolveSound(SOUND_POUNCE, SoundEvents.SLIME_JUMP), 0.95F, 1.12F + this.random.nextFloat() * 0.16F);
        serverLevel.sendParticles(
                OBSIDIAN_GOO_PARTICLE,
                this.getX(),
                this.getY() + 0.35,
                this.getZ(),
                10,
                0.35,
                0.15,
                0.35,
                0.06
        );
        serverLevel.sendParticles(
                ROSE_STRIPE_PARTICLE,
                this.getX(),
                this.getY() + 0.45,
                this.getZ(),
                6,
                0.30,
                0.18,
                0.30,
                0.05
        );
    }

    private void spawnProwlerAmbientParticles() {
        boolean pouncing = getPounceTicks() > 0;
        boolean stalking = isStalking();
        if (pouncing) {
            this.level().addParticle(
                    ROSE_STRIPE_PARTICLE,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.5,
                    this.getY() + 0.35 + this.random.nextDouble() * 0.35,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.5,
                    0.0,
                    0.01,
                    0.0
            );
            return;
        }
        if (stalking && (this.tickCount % 5) == 0) {
            this.level().addParticle(
                    OBSIDIAN_GOO_PARTICLE,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.6,
                    this.getY() + 0.25,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.6,
                    0.0,
                    -0.02,
                    0.0
            );
        } else if (this.random.nextInt(14) == 0) {
            this.level().addParticle(
                    OBSIDIAN_GOO_PARTICLE,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.6,
                    this.getY() + 0.4,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.6,
                    0.0,
                    -0.03,
                    0.0
            );
        }
    }

    private void spawnHitSplashParticles(ServerLevel serverLevel, LivingEntity target) {
        double cx = target.getX();
        double cy = target.getY() + target.getBbHeight() * 0.5;
        double cz = target.getZ();
        serverLevel.sendParticles(OBSIDIAN_GOO_PARTICLE, cx, cy, cz, 14, 0.38, 0.30, 0.38, 0.08);
        serverLevel.sendParticles(ROSE_STRIPE_PARTICLE, cx, cy, cz, 7, 0.28, 0.24, 0.28, 0.06);
        serverLevel.sendParticles(ParticleTypes.SQUID_INK, cx, cy, cz, 4, 0.22, 0.18, 0.22, 0.05);
    }

    private static SoundEvent resolveSound(String soundId, SoundEvent fallback) {
        return BuiltInRegistries.SOUND_EVENT
                .getOptional(ModIdsV2.id(soundId))
                .orElse(fallback);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return resolveSound(SOUND_IDLE, SoundEvents.OCELOT_AMBIENT);
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return resolveSound(SOUND_HURT, SoundEvents.OCELOT_HURT);
    }

    @Override
    protected SoundEvent getDeathSound() {
        return resolveSound(SOUND_DEATH, SoundEvents.OCELOT_DEATH);
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        float vol = isStalking() ? 0.12F : 0.28F;
        this.playSound(SoundEvents.SLIME_SQUISH_SMALL, vol, 1.05F + this.random.nextFloat() * 0.2F);
    }

    /**
     * Predatory stealth-stalk followed by an explosive panther pounce lunge toward prey at
     * mid-range ({@code 5.0..14.0} blocks).
     */
    private static final class ProwlerStalkAndPounceGoal extends Goal {
        private static final double MIN_STALK_DIST_SQ = 22.0;
        private static final double MAX_STALK_DIST_SQ = 196.0;
        private static final int COOLDOWN_TICKS = 64;

        private final LatexProwlerEntity prowler;
        private int stalkTicksRemaining;
        private boolean pounced;

        private ProwlerStalkAndPounceGoal(LatexProwlerEntity prowler) {
            this.prowler = prowler;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.JUMP, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.prowler.pounceCooldownTicks > 0 || !this.prowler.onGround() || this.prowler.isVehicle()) {
                return false;
            }
            LivingEntity target = this.prowler.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.prowler.distanceToSqr(target);
            if (distSq < MIN_STALK_DIST_SQ || distSq > MAX_STALK_DIST_SQ) {
                return false;
            }
            return this.prowler.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.prowler.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            if (this.pounced) {
                return !this.prowler.onGround() && this.prowler.getPounceTicks() > 0;
            }
            double distSq = this.prowler.distanceToSqr(target);
            return distSq >= 9.0 && distSq <= MAX_STALK_DIST_SQ + 25.0
                    && this.prowler.getSensing().hasLineOfSight(target);
        }

        @Override
        public void start() {
            this.pounced = false;
            this.stalkTicksRemaining = 14 + this.prowler.getRandom().nextInt(10);
            this.prowler.setStalking(true);
            this.prowler.getNavigation().stop();
        }

        @Override
        public void stop() {
            this.prowler.setStalking(false);
            this.pounced = false;
        }

        @Override
        public void tick() {
            LivingEntity target = this.prowler.getTarget();
            if (target == null) {
                return;
            }
            this.prowler.getLookControl().setLookAt(target, 35.0F, 35.0F);
            if (this.pounced) {
                return;
            }

            // Slow crouched stalk creep forward before springing
            this.prowler.getNavigation().moveTo(target, 0.58);
            this.stalkTicksRemaining--;

            double distSq = this.prowler.distanceToSqr(target);
            if (this.stalkTicksRemaining <= 0 || distSq <= 30.0) {
                launchPounce(target);
            }
        }

        private void launchPounce(LivingEntity target) {
            this.pounced = true;
            this.prowler.setStalking(false);
            this.prowler.getNavigation().stop();

            Vec3 toTarget = new Vec3(
                    target.getX() - this.prowler.getX(),
                    0.0,
                    target.getZ() - this.prowler.getZ()
            );
            double horiz = toTarget.length();
            double speed = Math.clamp(0.76 + horiz * 0.025, 0.78, 1.05);
            Vec3 launch = horiz > 1.0E-4 ? toTarget.scale(speed / horiz) : Vec3.ZERO;
            double dy = Math.clamp(0.44 + (target.getY() - this.prowler.getY()) * 0.08, 0.38, 0.62);
            this.prowler.setDeltaMovement(launch.x, dy, launch.z);

            this.prowler.pounceCooldownTicks = COOLDOWN_TICKS;
            if (this.prowler.level() instanceof ServerLevel serverLevel) {
                this.prowler.triggerPounceEffects(serverLevel);
            }
        }
    }
}
