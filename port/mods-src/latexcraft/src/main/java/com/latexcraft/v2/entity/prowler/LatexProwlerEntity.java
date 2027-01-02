package com.latexcraft.v2.entity.prowler;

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
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.Vec3;

/**
 * Glossy Latex Prowler ({@code latexcraft:latex_prowler}): sleek, panther-like quadrupedal
 * obsidian-latex predator that stalks low to the ground with a coiled telegraph wind-up before
 * launching explosive pounce lunges that coat prey in {@code goo_coated_black}.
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
    public static final int POUNCE_RECOVERY_TICKS = 12;
    public static final int ATTACK_DURATION_TICKS = 10;
    public static final int MAX_PARTICLE_BURST = 12;

    private static final byte EVENT_ATTACK_SWIPE = 4;
    private static final byte EVENT_POUNCE_LAUNCH = 60;
    private static final String TAG_POUNCE_COOLDOWN = "PounceCooldown";
    private static final String TAG_POUNCE_RECOVERY = "PounceRecovery";

    private static final DustParticleOptions OBSIDIAN_GOO_PARTICLE =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.05F);
    private static final DustParticleOptions ROSE_STRIPE_PARTICLE =
            new DustParticleOptions(0xFF42A2, 0.76F);
    private static final DustParticleOptions CYAN_GLINT_PARTICLE =
            new DustParticleOptions(0x5CF6FF, 0.58F);

    private static final EntityDataAccessor<Boolean> DATA_STALKING =
            SynchedEntityData.defineId(LatexProwlerEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_STALK_CHARGE =
            SynchedEntityData.defineId(LatexProwlerEntity.class, EntityDataSerializers.FLOAT);

    private int pounceCooldownTicks;
    private int pounceRecoveryTicks;
    private int pounceAnimTicks;
    private int attackAnimTicks;
    private int lastBurstTick = -10;
    private boolean wasAirborneFromPounce;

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
        if (level == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_STALKING, Boolean.FALSE);
        builder.define(DATA_STALK_CHARGE, 0.0F);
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
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isStalking() {
        return this.entityData.get(DATA_STALKING);
    }

    public void setStalking(boolean stalking) {
        if (this.entityData.get(DATA_STALKING) != stalking) {
            this.entityData.set(DATA_STALKING, stalking);
        }
        if (!stalking) {
            setStalkCharge(0.0F);
        }
    }

    public float getStalkCharge() {
        return Math.clamp(this.entityData.get(DATA_STALK_CHARGE), 0.0F, 1.0F);
    }

    public void setStalkCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        // Quantize to 0.20 steps so a full wind-up sends at most 5 sync updates (0 when unchanged)
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 5.0F) * 0.2F);
        if (Math.abs(this.entityData.get(DATA_STALK_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_STALK_CHARGE, quantized);
        }
    }

    public int getPounceTicks() {
        return this.pounceAnimTicks;
    }

    public float getPounceProgress(float partialTick) {
        if (this.pounceAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.pounceAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) POUNCE_DURATION_TICKS), 0.0F, 1.0F);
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
        if (id == EVENT_ATTACK_SWIPE) {
            this.attackAnimTicks = ATTACK_DURATION_TICKS;
        } else if (id == EVENT_POUNCE_LAUNCH) {
            this.pounceAnimTicks = POUNCE_DURATION_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.pounceAnimTicks > 0) {
            this.pounceAnimTicks--;
        }
        if (this.attackAnimTicks > 0) {
            this.attackAnimTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.pounceCooldownTicks > 0) {
                this.pounceCooldownTicks--;
            }
            if (this.pounceRecoveryTicks > 0) {
                this.pounceRecoveryTicks--;
            }
            if (this.pounceAnimTicks > 0 && !this.onGround()) {
                this.wasAirborneFromPounce = true;
            }
            if (this.wasAirborneFromPounce && this.onGround()) {
                this.wasAirborneFromPounce = false;
                this.pounceRecoveryTicks = POUNCE_RECOVERY_TICKS;
                Vec3 landVel = this.getDeltaMovement();
                this.setDeltaMovement(landVel.x * 0.45, landVel.y, landVel.z * 0.45);
                if (this.level() instanceof ServerLevel serverLevel) {
                    spawnPounceLandingRing(serverLevel);
                }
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
        if (serverLevel == null || target == null) {
            return false;
        }
        this.attackAnimTicks = ATTACK_DURATION_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_ATTACK_SWIPE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
            spawnHitSplashParticles(serverLevel, living);
            this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.72F, 1.25F + this.random.nextFloat() * 0.2F);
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

    private void triggerPounceEffects(ServerLevel serverLevel) {
        this.pounceAnimTicks = POUNCE_DURATION_TICKS;
        this.wasAirborneFromPounce = true;
        serverLevel.broadcastEntityEvent(this, EVENT_POUNCE_LAUNCH);
        this.playSound(ModSoundsV2.PROWLER_POUNCE.get(), 0.75F, 0.92F + this.random.nextFloat() * 0.16F);
        if (!canEmitServerBurst()) {
            return;
        }
        // Capped <= 12 particles per server burst for 50+ mob TPS safety
        serverLevel.sendParticles(OBSIDIAN_GOO_PARTICLE, this.getX(), this.getY() + 0.35, this.getZ(), 6, 0.38, 0.18, 0.38, 0.08);
        serverLevel.sendParticles(ROSE_STRIPE_PARTICLE, this.getX(), this.getY() + 0.48, this.getZ(), 4, 0.34, 0.20, 0.34, 0.07);
        serverLevel.sendParticles(CYAN_GLINT_PARTICLE, this.getX(), this.getY() + 0.55, this.getZ(), 2, 0.26, 0.18, 0.26, 0.05);
    }

    private void spawnPounceLandingRing(ServerLevel serverLevel) {
        this.playSound(ModSoundsV2.GOO_RAIN_SPLASH.get(), 0.48F, 1.08F + this.random.nextFloat() * 0.16F);
        if (!canEmitServerBurst()) {
            return;
        }
        // 6-point radial ring (6 <= 12 cap)
        for (int i = 0; i < 6; i++) {
            double ang = (Mth.TWO_PI * i) / 6.0;
            double ox = Math.cos(ang) * 0.65;
            double oz = Math.sin(ang) * 0.65;
            serverLevel.sendParticles(
                    (i & 1) == 0 ? OBSIDIAN_GOO_PARTICLE : ROSE_STRIPE_PARTICLE,
                    this.getX() + ox,
                    this.getY() + 0.12,
                    this.getZ() + oz,
                    1,
                    0.05,
                    0.04,
                    0.05,
                    0.03
            );
        }
    }

    private void spawnProwlerAmbientParticles() {
        boolean pouncing = this.pounceAnimTicks > 0;
        boolean stalking = isStalking();
        if (pouncing) {
            if ((this.tickCount & 1) == 0) {
                this.level().addParticle(
                        ROSE_STRIPE_PARTICLE,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.55,
                        this.getY() + 0.35 + this.random.nextDouble() * 0.35,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.55,
                        0.0,
                        0.015,
                        0.0
                );
            }
            return;
        }
        if (stalking) {
            float charge = getStalkCharge();
            int interval = charge > 0.6F ? 3 : 5;
            if ((this.tickCount % interval) == 0) {
                double ang = this.tickCount * 0.55;
                double radius = 0.55 * (1.0 - charge * 0.35);
                this.level().addParticle(
                        charge > 0.65F ? ROSE_STRIPE_PARTICLE : OBSIDIAN_GOO_PARTICLE,
                        this.getX() + Math.cos(ang) * radius,
                        this.getY() + 0.22 + charge * 0.25,
                        this.getZ() + Math.sin(ang) * radius,
                        0.0,
                        0.02,
                        0.0
                );
            }
        } else if (this.random.nextInt(16) == 0) {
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
        if (!canEmitServerBurst()) {
            return;
        }
        double cx = target.getX();
        double cy = target.getY() + target.getBbHeight() * 0.5;
        double cz = target.getZ();
        // Capped <= 12 particles per burst
        serverLevel.sendParticles(OBSIDIAN_GOO_PARTICLE, cx, cy, cz, 6, 0.36, 0.28, 0.36, 0.08);
        serverLevel.sendParticles(ROSE_STRIPE_PARTICLE, cx, cy, cz, 4, 0.28, 0.22, 0.28, 0.06);
        serverLevel.sendParticles(ParticleTypes.SQUID_INK, cx, cy, cz, 2, 0.22, 0.18, 0.22, 0.05);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_POUNCE_COOLDOWN, this.pounceCooldownTicks);
        output.putInt(TAG_POUNCE_RECOVERY, this.pounceRecoveryTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.pounceCooldownTicks = Math.clamp(input.getIntOr(TAG_POUNCE_COOLDOWN, 0), 0, 200);
        this.pounceRecoveryTicks = Math.clamp(input.getIntOr(TAG_POUNCE_RECOVERY, 0), 0, POUNCE_RECOVERY_TICKS * 2);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.PROWLER_IDLE.get();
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
        return ModSoundsV2.PROWLER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.PROWLER_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        float vol = isStalking() ? 0.12F : 0.26F;
        this.playSound(ModSounds.LATEX_SQUEAK.get(), vol, 1.12F + this.random.nextFloat() * 0.22F);
    }

    /**
     * Predatory stealth-stalk telegraph wind-up followed by an explosive panther pounce lunge
     * toward prey at mid-range ({@code 4.5..16.0} blocks).
     */
    private static final class ProwlerStalkAndPounceGoal extends Goal {
        private static final double MIN_STALK_DIST_SQ = 20.25;
        private static final double MAX_STALK_DIST_SQ = 256.0;
        private static final int COOLDOWN_TICKS = 80;

        private final LatexProwlerEntity prowler;
        private int stalkTotalTicks;
        private int stalkTicksRemaining;
        private boolean pounced;

        private ProwlerStalkAndPounceGoal(LatexProwlerEntity prowler) {
            this.prowler = prowler;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.JUMP, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.prowler.tickCount & 3) != 0) {
                return false;
            }
            if (this.prowler.pounceCooldownTicks > 0
                    || this.prowler.pounceRecoveryTicks > 0
                    || !this.prowler.onGround()
                    || this.prowler.isVehicle()) {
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
            this.stalkTotalTicks = 16 + this.prowler.getRandom().nextInt(10);
            this.stalkTicksRemaining = this.stalkTotalTicks;
            this.prowler.setStalking(true);
            this.prowler.setStalkCharge(0.20F);
            this.prowler.getNavigation().stop();
            this.prowler.playSound(ModSoundsV2.PROWLER_IDLE.get(), 0.55F, 0.85F);
        }

        @Override
        public void stop() {
            this.prowler.setStalking(false);
            this.pounced = false;
        }

        @Override
        public void tick() {
            LivingEntity target = this.prowler.getTarget();
            if (target == null || !target.isAlive()) {
                return;
            }
            this.prowler.getLookControl().setLookAt(target, 35.0F, 35.0F);
            if (this.pounced) {
                return;
            }

            if ((this.prowler.tickCount & 3) == 0) {
                this.prowler.getNavigation().moveTo(target, 0.52);
            }
            this.stalkTicksRemaining--;
            float charge = 1.0F - ((float) Math.max(0, this.stalkTicksRemaining) / (float) Math.max(1, this.stalkTotalTicks));
            this.prowler.setStalkCharge(charge);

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
