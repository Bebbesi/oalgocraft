package com.latexcraft.v2.mob.v9.pack;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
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
import net.minecraft.world.level.ServerLevelAccessor;

/**
 * Glowing volcanic-resin cave salamander ({@code latexcraft:abyssal_magma_salamander},
 * {@code 36 HP}, fire-immune) prowling {@code obsidian_magma_abyss} and deep crimson grottos.
 *
 * <p>Scorching bites ignite targets for 3 seconds and flare its volcanic dorsal ridge. Strictly
 * dedicated-server safe &amp; zero-GC hot path.
 */
public final class AbyssalMagmaSalamanderEntity extends Monster {

    public static final String ENTITY_ID = "abyssal_magma_salamander";

    public static final double MAX_HEALTH = 36.0;
    public static final double ARMOR = 5.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double ATTACK_DAMAGE = 7.5;
    public static final double KNOCKBACK_RESISTANCE = 0.30;
    public static final double FOLLOW_RANGE = 24.0;

    public static final int MIN_SPAWN_Y = 6;
    public static final int MAX_SPAWN_Y = 52;

    private static final DustParticleOptions MAGMA_AMBER_DUST = new DustParticleOptions(0xE6882E, 0.78F);
    private static final DustParticleOptions CRIMSON_RESIN_DUST = new DustParticleOptions(0xD8445A, 0.70F);

    private static final EntityDataAccessor<Boolean> DATA_GLOW_SURGE =
            SynchedEntityData.defineId(AbyssalMagmaSalamanderEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    public AbyssalMagmaSalamanderEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 9;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkMagmaSalamanderSpawnRules(
            EntityType<AbyssalMagmaSalamanderEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL
                || pos.getY() < MIN_SPAWN_Y || pos.getY() > MAX_SPAWN_Y) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (level.canSeeSky(pos) || !level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos below = SPAWN_CHECK_POS.get().set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(below)) {
            return false;
        }
        return !level.getBlockState(below).getCollisionShape(level, below).isEmpty();
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_GLOW_SURGE, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.22, false));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.90));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));
        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    public boolean isGlowSurging() {
        return this.entityData.get(DATA_GLOW_SURGE);
    }

    private void setGlowSurging(boolean surging) {
        if (this.entityData.get(DATA_GLOW_SURGE) != surging) {
            this.entityData.set(DATA_GLOW_SURGE, surging);
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel level, Entity target) {
        boolean hit = super.doHurtTarget(level, target);
        if (hit && target instanceof LivingEntity living) {
            living.igniteForSeconds(3.0F);
            if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                level.sendParticles(
                        MAGMA_AMBER_DUST,
                        living.getX(),
                        living.getY() + 0.6,
                        living.getZ(),
                        6, 0.25, 0.22, 0.25, 0.04
                );
            }
        }
        return hit;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            int stride = this.isGlowSurging() ? 5 : 10;
            if ((this.tickCount % stride) == 0) {
                this.level().addParticle(
                        ((this.tickCount / stride) & 1) == 0 ? MAGMA_AMBER_DUST : CRIMSON_RESIN_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.55,
                        this.getY() + 0.35 + this.random.nextDouble() * 0.22,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.55,
                        0.0, 0.022, 0.0
                );
            }
            return;
        }
        if ((this.tickCount % 8) == 0) {
            this.setGlowSurging(this.getTarget() != null && this.getTarget().isAlive());
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V9_MAGMA_SALAMANDER_HISS.get();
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
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.V5_COLOSSUS_SLAM.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V5_COLOSSUS_ROAR.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.62F;
    }
}
