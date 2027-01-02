package com.latexcraft.v2.mob.v3.cave;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import java.util.function.Predicate;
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
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;

/**
 * Crystal Golem Crawler ({@code latexcraft:crystal_golem_crawler}): heavy subterranean
 * ({@code Y < 56}) amethyst-basalt quadruped brute with a radiant crystal cluster back,
 * alternating pile-driver forelimbs, and a telegraphed seismic crystal slam shockwave.
 */
public class CrystalGolemCrawlerEntity extends Monster {

    public static final String ENTITY_ID = "crystal_golem_crawler";
    public static final int MAX_SPAWN_Y = 56;

    public static final double MAX_HEALTH = 64.0;
    public static final double ARMOR = 10.0;
    public static final double ARMOR_TOUGHNESS = 2.0;
    public static final double MOVEMENT_SPEED = 0.21;
    public static final double ATTACK_DAMAGE = 9.5;
    public static final double ATTACK_KNOCKBACK = 1.2;
    public static final double FOLLOW_RANGE = 24.0;
    public static final double KNOCKBACK_RESISTANCE = 0.78;

    public static final int SLAM_TOTAL_TICKS = 26;
    public static final int SLAM_IMPACT_TICK = 10;
    public static final int POST_SLAM_RECOVERY_TICKS = 16;
    public static final int POUND_ANIM_TICKS = 14;
    public static final double SLAM_RADIUS = 4.2;
    public static final float SLAM_BASE_DAMAGE = 9.5F;

    private static final String TAG_POST_SLAM_RECOVERY = "CrawlerPostSlamRecovery";

    private static final DustParticleOptions AMETHYST_GLOW_DUST =
            new DustParticleOptions(0xC964FF, 1.15F);
    private static final DustParticleOptions BASALT_SHARD_DUST =
            new DustParticleOptions(0x3B3448, 1.25F);
    private static final DustParticleOptions CYAN_RESONANCE_DUST =
            new DustParticleOptions(0x70F0FF, 0.85F);

    private static final EntityDataAccessor<Integer> DATA_SLAM_TIMER =
            SynchedEntityData.defineId(CrystalGolemCrawlerEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_POUND_TIMER =
            SynchedEntityData.defineId(CrystalGolemCrawlerEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Boolean> DATA_POUND_LEFT =
            SynchedEntityData.defineId(CrystalGolemCrawlerEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_CRYSTAL_CHARGED =
            SynchedEntityData.defineId(CrystalGolemCrawlerEntity.class, EntityDataSerializers.BOOLEAN);

    private final Predicate<LivingEntity> slamVictimPredicate = this::isSlamVictim;

    private int postSlamRecoveryTicks;
    private boolean nextPoundLeft = true;

    public CrystalGolemCrawlerEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 16;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ARMOR_TOUGHNESS)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.ATTACK_KNOCKBACK, ATTACK_KNOCKBACK)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.STEP_HEIGHT, 1.1);
    }

    public static boolean checkCaveSpawnRules(
            EntityType<CrystalGolemCrawlerEntity> entityType,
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
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_SLAM_TIMER, 0);
        builder.define(DATA_POUND_TIMER, 0);
        builder.define(DATA_POUND_LEFT, Boolean.TRUE);
        builder.define(DATA_CRYSTAL_CHARGED, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new CrystalSlamGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.05, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.72));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 10.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientCrystalParticles();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);

        int slam = getSlamTimerTicks();
        if (slam > 0) {
            slam--;
            setSlamTimer(slam);
            if (slam > SLAM_IMPACT_TICK && (slam % 3) == 0) {
                spawnSlamTelegraphParticles(serverLevel, slam);
            } else if (slam == SLAM_IMPACT_TICK) {
                executeCrystalSlamImpact(serverLevel);
                this.postSlamRecoveryTicks = POST_SLAM_RECOVERY_TICKS;
            }
        }
        if (this.postSlamRecoveryTicks > 0) {
            this.postSlamRecoveryTicks--;
        }

        int pound = Math.max(0, this.entityData.get(DATA_POUND_TIMER));
        if (pound > 0) {
            setPoundTimer(pound - 1);
        }

        boolean charged = (this.getHealth() <= this.getMaxHealth() * 0.5F) || slam > SLAM_IMPACT_TICK;
        setCrystalCharged(charged);
    }

    public int getSlamTimerTicks() {
        return Math.max(0, this.entityData.get(DATA_SLAM_TIMER));
    }

    private void setSlamTimer(int ticks) {
        int clamped = Math.max(0, ticks);
        if (this.entityData.get(DATA_SLAM_TIMER) != clamped) {
            this.entityData.set(DATA_SLAM_TIMER, clamped);
        }
    }

    private void setPoundTimer(int ticks) {
        int clamped = Math.max(0, ticks);
        if (this.entityData.get(DATA_POUND_TIMER) != clamped) {
            this.entityData.set(DATA_POUND_TIMER, clamped);
        }
    }

    private void setCrystalCharged(boolean charged) {
        if (this.entityData.get(DATA_CRYSTAL_CHARGED) != charged) {
            this.entityData.set(DATA_CRYSTAL_CHARGED, charged);
        }
    }

    public boolean isCrystalCharged() {
        return this.entityData.get(DATA_CRYSTAL_CHARGED);
    }

    public boolean isPoundLeft() {
        return this.entityData.get(DATA_POUND_LEFT);
    }

    /** Normalized seismic slam cycle progress in {@code [0, 1]} ({@code 0} when idle). */
    public float getSlamProgress(float partialTick) {
        int ticks = getSlamTimerTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SLAM_TOTAL_TICKS), 0.0F, 1.0F);
    }

    /** Normalized alternating forelimb pound progress in {@code [0, 1]} ({@code 0} when idle). */
    public float getPoundProgress(float partialTick) {
        int ticks = Math.max(0, this.entityData.get(DATA_POUND_TIMER));
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) POUND_ANIM_TICKS), 0.0F, 1.0F);
    }

    /** Pure slam damage falloff helper clamped cleanly in {@code [0, SLAM_BASE_DAMAGE]}. */
    public static float computeSlamDamage(double distance) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > SLAM_RADIUS + 0.5) {
            return 0.0F;
        }
        float falloff = Math.clamp(1.0F - (float) (distance / (SLAM_RADIUS + 0.5)) * 0.55F, 0.45F, 1.0F);
        return SLAM_BASE_DAMAGE * falloff;
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (getSlamTimerTicks() > 0 || this.postSlamRecoveryTicks > 6) {
            return false;
        }
        this.entityData.set(DATA_POUND_LEFT, this.nextPoundLeft);
        this.nextPoundLeft = !this.nextPoundLeft;
        setPoundTimer(POUND_ANIM_TICKS);

        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 45, 0), this);
            double dx = living.getX() - this.getX();
            double dz = living.getZ() - this.getZ();
            double hDist = Math.max(0.35, Math.hypot(dx, dz));
            living.push((dx / hDist) * 0.72, 0.30, (dz / hDist) * 0.72);

            serverLevel.playSound(
                    null,
                    this.getX(),
                    this.getY() + 0.9,
                    this.getZ(),
                    ModSoundsV2.GRATE_CLANK.get(),
                    SoundSource.HOSTILE,
                    0.95F,
                    0.68F + this.random.nextFloat() * 0.14F);
            if (serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 56.0)) {
                serverLevel.sendParticles(
                        AMETHYST_GLOW_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.5,
                        living.getZ(),
                        10,
                        0.32,
                        0.26,
                        0.32,
                        0.06);
            }
        }
        return hurt;
    }

    private void beginCrystalSlam(ServerLevel serverLevel) {
        setSlamTimer(SLAM_TOTAL_TICKS);
        setCrystalCharged(true);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY() + 1.1,
                this.getZ(),
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                SoundSource.HOSTILE,
                0.80F,
                0.72F);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY() + 1.0,
                this.getZ(),
                ModSoundsV2.JUGGERNAUT_IDLE.get(),
                SoundSource.HOSTILE,
                0.95F,
                0.74F);
    }

    private void spawnSlamTelegraphParticles(ServerLevel serverLevel, int remainingTicks) {
        if (!serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 56.0)) {
            return;
        }
        float frac = Math.clamp(
                (float) (SLAM_TOTAL_TICKS - remainingTicks) / (float) (SLAM_TOTAL_TICKS - SLAM_IMPACT_TICK),
                0.0F, 1.0F);
        double ringRadius = 1.2 + (SLAM_RADIUS - 1.2) * frac;
        int pts = 12;
        for (int i = 0; i < pts; i++) {
            double ang = (Math.PI * 2.0 * i) / pts + frac * 0.7;
            double rx = this.getX() + Math.cos(ang) * ringRadius;
            double rz = this.getZ() + Math.sin(ang) * ringRadius;
            serverLevel.sendParticles(AMETHYST_GLOW_DUST, rx, this.getY() + 0.14, rz, 1, 0.06, 0.04, 0.06, 0.02);
        }
    }

    private void executeCrystalSlamImpact(ServerLevel serverLevel) {
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY(),
                this.getZ(),
                ModSoundsV2.JUGGERNAUT_SLAM.get(),
                SoundSource.HOSTILE,
                0.86F,
                0.86F + this.random.nextFloat() * 0.12F);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY() + 0.8,
                this.getZ(),
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                SoundSource.HOSTILE,
                0.78F,
                1.18F);

        if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 56.0)) {
            int ringCount = 24;
            for (int i = 0; i < ringCount; i++) {
                double ang = (Math.PI * 2.0 * i) / ringCount;
                double rxInner = this.getX() + Math.cos(ang) * (SLAM_RADIUS * 0.48);
                double rzInner = this.getZ() + Math.sin(ang) * (SLAM_RADIUS * 0.48);
                double rxOuter = this.getX() + Math.cos(ang) * (SLAM_RADIUS * 0.88);
                double rzOuter = this.getZ() + Math.sin(ang) * (SLAM_RADIUS * 0.88);
                serverLevel.sendParticles(BASALT_SHARD_DUST, rxOuter, this.getY() + 0.28, rzOuter, 2, 0.20, 0.18, 0.20, 0.08);
                serverLevel.sendParticles(AMETHYST_GLOW_DUST, rxInner, this.getY() + 0.48, rzInner, 2, 0.18, 0.22, 0.18, 0.07);
                if ((i & 1) == 0) {
                    serverLevel.sendParticles(ParticleTypes.CRIT, rxInner, this.getY() + 0.35, rzInner, 1, 0.12, 0.2, 0.12, 0.14);
                }
            }
        }

        AABB impactBox = this.getBoundingBox().inflate(SLAM_RADIUS, 2.0, SLAM_RADIUS);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, impactBox, this.slamVictimPredicate)) {
            double dist = Math.sqrt(this.distanceToSqr(victim));
            float damage = computeSlamDamage(dist);
            if (damage <= 0.0F) {
                continue;
            }
            if (victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), damage)) {
                ModEffectsV2.applyBlackGooCoating(victim, 140, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 1), this);
                double dx = victim.getX() - this.getX();
                double dz = victim.getZ() - this.getZ();
                double hDist = Math.max(0.4, Math.hypot(dx, dz));
                float pushScale = Math.clamp(damage / SLAM_BASE_DAMAGE, 0.45F, 1.0F);
                victim.push((dx / hDist) * 1.15 * pushScale, 0.42, (dz / hDist) * 1.15 * pushScale);
            }
        }
    }

    private boolean isSlamVictim(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        if (candidate instanceof CrystalGolemCrawlerEntity) {
            return false;
        }
        return !(candidate instanceof Player player && player.isCreative());
    }

    private void spawnClientCrystalParticles() {
        boolean charged = isCrystalCharged();
        if (charged && (this.tickCount % 3) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.9;
            double py = this.getY() + 1.05 + this.random.nextDouble() * 0.45;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.9;
            this.level().addParticle(AMETHYST_GLOW_DUST, px, py, pz, 0.0, 0.035, 0.0);
        } else if ((this.tickCount % 14) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.85;
            double py = this.getY() + 0.95 + this.random.nextDouble() * 0.4;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.85;
            this.level().addParticle(CYAN_RESONANCE_DUST, px, py, pz, 0.0, 0.02, 0.0);
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_POST_SLAM_RECOVERY, Math.max(0, this.postSlamRecoveryTicks));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.postSlamRecoveryTicks = Math.clamp(
                input.getIntOr(TAG_POST_SLAM_RECOVERY, 0), 0, POST_SLAM_RECOVERY_TICKS);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.JUGGERNAUT_IDLE.get();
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
        return ModSoundsV2.JUGGERNAUT_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.JUGGERNAUT_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.65F, 0.62F + this.random.nextFloat() * 0.12F);
    }

    private static final class CrystalSlamGoal extends Goal {
        private static final double TRIGGER_DIST_SQ = 23.04; // 4.8 blocks
        private static final int NORMAL_COOLDOWN = 100;
        private static final int CHARGED_COOLDOWN = 70;

        private final CrystalGolemCrawlerEntity mob;
        private int cooldownTicks = 40;

        private CrystalSlamGoal(CrystalGolemCrawlerEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.cooldownTicks > 0) {
                this.cooldownTicks--;
                return false;
            }
            if (!this.mob.onGround() || this.mob.getSlamTimerTicks() > 0) {
                return false;
            }
            LivingEntity target = this.mob.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            return this.mob.distanceToSqr(target) <= TRIGGER_DIST_SQ
                    && this.mob.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            return this.mob.getSlamTimerTicks() > 0;
        }

        @Override
        public void start() {
            this.mob.getNavigation().stop();
            if (this.mob.level() instanceof ServerLevel serverLevel) {
                this.mob.beginCrystalSlam(serverLevel);
            }
        }

        @Override
        public void tick() {
            LivingEntity target = this.mob.getTarget();
            if (target != null && target.isAlive()) {
                this.mob.getLookControl().setLookAt(target, 30.0F, 30.0F);
            }
        }

        @Override
        public void stop() {
            boolean enraged = this.mob.getHealth() <= this.mob.getMaxHealth() * 0.5F;
            this.cooldownTicks = (enraged ? CHARGED_COOLDOWN : NORMAL_COOLDOWN)
                    + this.mob.getRandom().nextInt(25);
        }
    }
}
