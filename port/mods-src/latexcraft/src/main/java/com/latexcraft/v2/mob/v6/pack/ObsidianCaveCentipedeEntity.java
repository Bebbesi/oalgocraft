package com.latexcraft.v2.mob.v6.pack;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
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
import net.minecraft.world.entity.ai.goal.RandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;

/**
 * Obsidian Cave Centipede ({@code latexcraft:obsidian_cave_centipede}): 10-segment deep-cave
 * armored horror ({@code 46 HP}) hunting strictly below {@code Y < 52} across all 10 Latex
 * Dimension cavern biomes.
 */
public final class ObsidianCaveCentipedeEntity extends Monster {
    public static final String ENTITY_ID = "obsidian_cave_centipede";

    public static final double MAX_HEALTH = 46.0;
    public static final double ARMOR = 8.0;
    public static final double ARMOR_TOUGHNESS = 2.0;
    public static final double MOVEMENT_SPEED = 0.31;
    public static final double ATTACK_DAMAGE = 8.0;
    public static final double FOLLOW_RANGE = 26.0;
    public static final double KNOCKBACK_RESISTANCE = 0.55;

    public static final int MAX_SPAWN_Y = 51;
    public static final int MIN_SPAWN_Y = 6;
    public static final int SEGMENT_COUNT = 10;

    public static final int LUNGE_CHARGE_TICKS = 12;
    public static final int LUNGE_COOLDOWN_TICKS = 80;
    public static final int BITE_ANIM_TICKS = 12;

    private static final byte EVENT_BITE_SNAP = 4;
    private static final String TAG_LUNGE_COOLDOWN = "LungeCooldown";

    private static final DustParticleOptions AMBER_VENOM_DUST =
            new DustParticleOptions(0xF29838, 0.85F);
    private static final DustParticleOptions OBSIDIAN_SPARK_DUST =
            new DustParticleOptions(0xA442F5, 0.75F);

    private static final EntityDataAccessor<Float> DATA_COIL_CHARGE =
            SynchedEntityData.defineId(ObsidianCaveCentipedeEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private int lungeCooldownTicks;
    private int biteAnimTicks;
    private int lastBurstTick = -10;

    public ObsidianCaveCentipedeEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 12;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ARMOR_TOUGHNESS)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.STEP_HEIGHT, 1.0);
    }

    /** Deep-cave spawn rule enforcing {@code Y < 52} and solid floor with zero allocations. */
    public static boolean checkCaveCentipedeSpawnRules(
            EntityType<ObsidianCaveCentipedeEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (pos.getY() > MAX_SPAWN_Y
                || pos.getY() < MIN_SPAWN_Y
                || level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)) {
            return false;
        }
        if (!level.hasChunk(
                SectionPos.blockToSectionCoord(pos.getX()),
                SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (level.canSeeSky(pos)) {
            return false;
        }
        BlockPos.MutableBlockPos checkPos = SPAWN_CHECK_POS.get();
        checkPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos)
                || !level.getBlockState(checkPos).isFaceSturdy(level, checkPos, Direction.UP)) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_COIL_CHARGE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new CentipedeVenomLungeGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.18, true));
        this.goalSelector.addGoal(5, new RandomStrollGoal(this, 0.90));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 14.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public float getCoilCharge() {
        return Math.clamp(this.entityData.get(DATA_COIL_CHARGE), 0.0F, 1.0F);
    }

    private void setCoilCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 5.0F) * 0.2F;
        if (Math.abs(this.entityData.get(DATA_COIL_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_COIL_CHARGE, quantized);
        }
    }

    public float getBiteProgress(float partialTick) {
        if (this.biteAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.biteAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) BITE_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_BITE_SNAP) {
            this.biteAnimTicks = BITE_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.biteAnimTicks > 0) {
            this.biteAnimTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.lungeCooldownTicks > 0) {
                this.lungeCooldownTicks--;
            }
        } else if ((this.tickCount % 10) == 0) {
            this.level().addParticle(
                    (this.tickCount & 1) == 0 ? AMBER_VENOM_DUST : OBSIDIAN_SPARK_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.65,
                    this.getY() + 0.35,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.65,
                    0.0,
                    0.012,
                    0.0
            );
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.biteAnimTicks = BITE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_BITE_SNAP);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 100, 0);
            living.addEffect(new MobEffectInstance(MobEffects.POISON, 80, 0), this);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 40, 0), this);
            this.playSound(ModSoundsV2.WEAVER_SPIT.get(), 0.72F, 0.78F + this.random.nextFloat() * 0.14F);
        }
        return hurt;
    }

    private void executeVenomLunge(ServerLevel serverLevel, LivingEntity target) {
        this.biteAnimTicks = BITE_ANIM_TICKS;
        this.lungeCooldownTicks = LUNGE_COOLDOWN_TICKS;
        setCoilCharge(0.0F);
        serverLevel.broadcastEntityEvent(this, EVENT_BITE_SNAP);
        this.playSound(ModSoundsV2.V3_CAVE_LURKER_SCREECH.get(), 0.85F, 0.88F);

        double dx = target.getX() - this.getX();
        double dz = target.getZ() - this.getZ();
        double horiz = Math.max(0.001, Math.hypot(dx, dz));
        this.setDeltaMovement((dx / horiz) * 0.68, 0.22, (dz / horiz) * 0.68);
        this.needsSync = true;

        if (this.distanceToSqr(target) <= 12.25) {
            target.hurtServer(serverLevel, this.damageSources().mobAttack(this), (float) (ATTACK_DAMAGE * 1.25));
            ModEffectsV2.applyBlackGooCoating(target, 120, 0);
            target.addEffect(new MobEffectInstance(MobEffects.POISON, 100, 0), this);
            target.push((dx / horiz) * 0.45, 0.20, (dz / horiz) * 0.45);
        }
        if (this.tickCount - this.lastBurstTick >= 4
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            this.lastBurstTick = this.tickCount;
            serverLevel.sendParticles(AMBER_VENOM_DUST, this.getX(), this.getY() + 0.45, this.getZ(), 6, 0.40, 0.20, 0.40, 0.06);
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_LUNGE_COOLDOWN, this.lungeCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.lungeCooldownTicks = Math.clamp(input.getIntOr(TAG_LUNGE_COOLDOWN, 0), 0, LUNGE_COOLDOWN_TICKS * 2);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.WEAVER_IDLE.get();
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
        return ModSoundsV2.WEAVER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.WEAVER_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.20F, 1.55F + this.random.nextFloat() * 0.20F);
    }

    private static final class CentipedeVenomLungeGoal extends Goal {
        private static final double MIN_DIST_SQ = 4.0;
        private static final double MAX_DIST_SQ = 36.0;

        private final ObsidianCaveCentipedeEntity centipede;
        private int chargeRemaining;

        private CentipedeVenomLungeGoal(ObsidianCaveCentipedeEntity centipede) {
            this.centipede = centipede;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.centipede.tickCount & 3) != 0 || this.centipede.lungeCooldownTicks > 0) {
                return false;
            }
            LivingEntity target = this.centipede.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double dSq = this.centipede.distanceToSqr(target);
            return dSq >= MIN_DIST_SQ && dSq <= MAX_DIST_SQ && this.centipede.hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.centipede.getTarget();
            return this.chargeRemaining > 0 && target != null && target.isAlive()
                    && this.centipede.distanceToSqr(target) <= MAX_DIST_SQ * 1.4;
        }

        @Override
        public void start() {
            this.chargeRemaining = LUNGE_CHARGE_TICKS;
            this.centipede.getNavigation().stop();
            this.centipede.setCoilCharge(0.2F);
        }

        @Override
        public void stop() {
            this.chargeRemaining = 0;
            this.centipede.setCoilCharge(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.centipede.getTarget();
            if (target != null) {
                this.centipede.getLookControl().setLookAt(target, 32.0F, 30.0F);
            }
            this.chargeRemaining--;
            this.centipede.setCoilCharge(1.0F - (float) this.chargeRemaining / (float) LUNGE_CHARGE_TICKS);
            if (this.chargeRemaining <= 0 && target != null && this.centipede.level() instanceof ServerLevel sl) {
                this.centipede.executeVenomLunge(sl, target);
            }
        }
    }
}
