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
 * Crystal Mantis Stalker ({@code latexcraft:crystal_mantis_stalker}): razor-sleek amethyst
 * savanna and obsidian highlands predator ({@code 44 HP}) armed with twin 2-segment crystalline
 * scythe forelimbs and a telegraphed prismatic leap-cleave strike.
 */
public final class CrystalMantisStalkerEntity extends Monster {
    public static final String ENTITY_ID = "crystal_mantis_stalker";

    public static final double MAX_HEALTH = 44.0;
    public static final double ARMOR = 7.0;
    public static final double ARMOR_TOUGHNESS = 1.5;
    public static final double MOVEMENT_SPEED = 0.34;
    public static final double ATTACK_DAMAGE = 8.5;
    public static final double FOLLOW_RANGE = 28.0;
    public static final double KNOCKBACK_RESISTANCE = 0.40;

    public static final int LEAP_CHARGE_TICKS = 12;
    public static final int LEAP_COOLDOWN_TICKS = 75;
    public static final int SLASH_ANIM_TICKS = 12;

    private static final byte EVENT_SCYTHE_SLASH = 4;
    private static final String TAG_LEAP_COOLDOWN = "LeapCooldown";

    private static final DustParticleOptions AMETHYST_BLADE_DUST =
            new DustParticleOptions(0xCC62FF, 0.85F);
    private static final DustParticleOptions MANTIS_CYAN_DUST =
            new DustParticleOptions(0x48F0FF, 0.78F);

    private static final EntityDataAccessor<Float> DATA_LEAP_CHARGE =
            SynchedEntityData.defineId(CrystalMantisStalkerEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private int leapCooldownTicks;
    private int slashAnimTicks;
    private int lastBurstTick = -10;

    public CrystalMantisStalkerEntity(EntityType<? extends Monster> entityType, Level level) {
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

    public static boolean checkMantisSpawnRules(
            EntityType<CrystalMantisStalkerEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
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
        builder.define(DATA_LEAP_CHARGE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new MantisScytheLeapGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.18, true));
        this.goalSelector.addGoal(5, new RandomStrollGoal(this, 0.90));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 16.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public float getLeapCharge() {
        return Math.clamp(this.entityData.get(DATA_LEAP_CHARGE), 0.0F, 1.0F);
    }

    private void setLeapCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 5.0F) * 0.2F;
        if (Math.abs(this.entityData.get(DATA_LEAP_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_LEAP_CHARGE, quantized);
        }
    }

    public float getSlashProgress(float partialTick) {
        if (this.slashAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.slashAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SLASH_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_SCYTHE_SLASH) {
            this.slashAnimTicks = SLASH_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.slashAnimTicks > 0) {
            this.slashAnimTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.leapCooldownTicks > 0) {
                this.leapCooldownTicks--;
            }
        } else if ((this.tickCount % 10) == 0) {
            this.level().addParticle(
                    (this.tickCount & 1) == 0 ? AMETHYST_BLADE_DUST : MANTIS_CYAN_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.60,
                    this.getY() + 1.25,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.60,
                    0.0,
                    0.018,
                    0.0
            );
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.slashAnimTicks = SLASH_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_SCYTHE_SLASH);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            living.addEffect(new MobEffectInstance(MobEffects.WEAKNESS, 60, 0), this);
            this.playSound(ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), 0.78F, 1.25F + this.random.nextFloat() * 0.14F);
        }
        return hurt;
    }

    private void executeScytheLeap(ServerLevel serverLevel, LivingEntity target) {
        this.slashAnimTicks = SLASH_ANIM_TICKS;
        this.leapCooldownTicks = LEAP_COOLDOWN_TICKS;
        setLeapCharge(0.0F);
        serverLevel.broadcastEntityEvent(this, EVENT_SCYTHE_SLASH);
        this.playSound(ModSoundsV2.PROWLER_POUNCE.get(), 0.85F, 1.18F);
        this.playSound(ModSoundsV2.DIM_CRYSTAL_CHIME.get(), 0.72F, 1.28F);

        double dx = target.getX() - this.getX();
        double dz = target.getZ() - this.getZ();
        double horiz = Math.max(0.001, Math.hypot(dx, dz));
        this.setDeltaMovement((dx / horiz) * 0.78, 0.34, (dz / horiz) * 0.78);
        this.needsSync = true;

        if (this.distanceToSqr(target) <= 16.0) {
            target.hurtServer(serverLevel, this.damageSources().mobAttack(this), (float) (ATTACK_DAMAGE * 1.30));
            target.addEffect(new MobEffectInstance(MobEffects.WEAKNESS, 80, 0), this);
            ModEffectsV2.applyBlackGooCoating(target, 80, 0);
            target.push((dx / horiz) * 0.50, 0.24, (dz / horiz) * 0.50);
        }
        if (this.tickCount - this.lastBurstTick >= 4
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            this.lastBurstTick = this.tickCount;
            serverLevel.sendParticles(AMETHYST_BLADE_DUST, this.getX(), this.getY() + 1.15, this.getZ(), 6, 0.40, 0.30, 0.40, 0.07);
            serverLevel.sendParticles(MANTIS_CYAN_DUST, this.getX(), this.getY() + 1.05, this.getZ(), 4, 0.36, 0.24, 0.36, 0.05);
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_LEAP_COOLDOWN, this.leapCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.leapCooldownTicks = Math.clamp(input.getIntOr(TAG_LEAP_COOLDOWN, 0), 0, LEAP_COOLDOWN_TICKS * 2);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get();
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
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.20F, 1.50F + this.random.nextFloat() * 0.16F);
    }

    private static final class MantisScytheLeapGoal extends Goal {
        private static final double MIN_DIST_SQ = 9.0;
        private static final double MAX_DIST_SQ = 49.0;

        private final CrystalMantisStalkerEntity mantis;
        private int chargeRemaining;

        private MantisScytheLeapGoal(CrystalMantisStalkerEntity mantis) {
            this.mantis = mantis;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.mantis.tickCount & 3) != 0 || this.mantis.leapCooldownTicks > 0 || !this.mantis.onGround()) {
                return false;
            }
            LivingEntity target = this.mantis.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double dSq = this.mantis.distanceToSqr(target);
            return dSq >= MIN_DIST_SQ && dSq <= MAX_DIST_SQ && this.mantis.hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.mantis.getTarget();
            return this.chargeRemaining > 0 && target != null && target.isAlive()
                    && this.mantis.distanceToSqr(target) <= MAX_DIST_SQ * 1.4;
        }

        @Override
        public void start() {
            this.chargeRemaining = LEAP_CHARGE_TICKS;
            this.mantis.getNavigation().stop();
            this.mantis.setLeapCharge(0.2F);
        }

        @Override
        public void stop() {
            this.chargeRemaining = 0;
            this.mantis.setLeapCharge(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.mantis.getTarget();
            if (target != null) {
                this.mantis.getLookControl().setLookAt(target, 32.0F, 30.0F);
            }
            this.chargeRemaining--;
            this.mantis.setLeapCharge(1.0F - (float) this.chargeRemaining / (float) LEAP_CHARGE_TICKS);
            if (this.chargeRemaining <= 0 && target != null && this.mantis.level() instanceof ServerLevel sl) {
                this.mantis.executeScytheLeap(sl, target);
            }
        }
    }
}
