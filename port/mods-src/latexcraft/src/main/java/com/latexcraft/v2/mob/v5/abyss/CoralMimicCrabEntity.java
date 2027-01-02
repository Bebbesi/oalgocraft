package com.latexcraft.v2.mob.v5.abyss;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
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
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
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
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;

/**
 * Coral Mimic Crab ({@code latexcraft:coral_mimic_crab}): armored amethyst-coral giant reef crab
 * ({@code 36 HP}) prowling shorelines, lagoons, and underwater beds.
 *
 * <p>Features 6 animated crustacean legs, snapping twin pincers, a glowing crystal carapace,
 * amphibious respiration across water &amp; liquid latex/goo, and a telegraphed armored twin-pincer
 * clamp strike with zero per-tick allocations.
 */
public final class CoralMimicCrabEntity extends Monster {
    public static final String ENTITY_ID = "coral_mimic_crab";

    public static final double MAX_HEALTH = 36.0;
    public static final double ARMOR = 10.0;
    public static final double ARMOR_TOUGHNESS = 2.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double ATTACK_DAMAGE = 7.0;
    public static final double FOLLOW_RANGE = 24.0;
    public static final double KNOCKBACK_RESISTANCE = 0.65;

    public static final int CLAMP_CHARGE_TICKS = 14;
    public static final int CLAMP_COOLDOWN_TICKS = 85;
    public static final int PINCER_SNAP_ANIM_TICKS = 12;

    private static final byte EVENT_PINCER_SNAP = 4;
    private static final String TAG_CLAMP_COOLDOWN = "ClampCooldown";

    // Preallocated static particle options (zero per-tick GC allocation)
    private static final DustParticleOptions AMETHYST_CORAL_DUST =
            new DustParticleOptions(0xC66BFF, 0.88F);
    private static final DustParticleOptions ROSE_REEF_DUST =
            new DustParticleOptions(0xF058A8, 0.82F);

    private static final EntityDataAccessor<Float> DATA_GUARD_CHARGE =
            SynchedEntityData.defineId(CoralMimicCrabEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(CoralMimicCrabEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int clampCooldownTicks;
    private int pincerSnapTicks;
    private int lastBurstTick = -10;

    public CoralMimicCrabEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 10;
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

    /**
     * Shoreline &amp; shallow-reef spawn rule reusing a thread-local {@link BlockPos.MutableBlockPos}.
     */
    public static boolean checkCoralCrabSpawnRules(
            EntityType<CoralMimicCrabEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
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
        FluidState atPos = level.getFluidState(pos);
        if (atPos.is(FluidTags.LAVA)) {
            return false;
        }
        BlockPos.MutableBlockPos checkPos = SPAWN_CHECK_POS.get();
        checkPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos) || !level.getBlockState(checkPos).isSolid()) {
            return false;
        }
        return atPos.isEmpty() ? checkMobSpawnRules(entityType, level, spawnReason, pos, random) : true;
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_GUARD_CHARGE, 0.0F);
        builder.define(DATA_IN_LIQUID, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new CoralPincerClampGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.12, true));
        this.goalSelector.addGoal(5, new RandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    /** Returns true when wading or submerged in water, liquid latex, or liquid goo (never lava). */
    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int by = Math.clamp(Mth.floor(this.getY() + 0.25), lvl.getMinY() + 1, lvl.getMaxY() - 2);
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return false;
        }
        FluidState fs = lvl.getFluidState(this.probePos);
        if (fs.isEmpty() || fs.is(FluidTags.LAVA)) {
            return false;
        }
        return ModFluidsV2.isAnyV2Fluid(fs.getType()) || !fs.isEmpty();
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getGuardCharge() {
        return Math.clamp(this.entityData.get(DATA_GUARD_CHARGE), 0.0F, 1.0F);
    }

    private void setGuardCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 5.0F) * 0.2F);
        if (Math.abs(this.entityData.get(DATA_GUARD_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_GUARD_CHARGE, quantized);
        }
    }

    public float getPincerSnapProgress(float partialTick) {
        if (this.pincerSnapTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.pincerSnapTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) PINCER_SNAP_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_PINCER_SNAP) {
            this.pincerSnapTicks = PINCER_SNAP_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean isPushedByFluid() {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        // Amphibious crustacean gills: never drowns in water, liquid latex, or air
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
        if (this.pincerSnapTicks > 0) {
            this.pincerSnapTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.clampCooldownTicks > 0) {
                this.clampCooldownTicks--;
            }
            if ((this.tickCount % 4) == 0) {
                boolean liquid = isInAnyLiquid();
                if (this.entityData.get(DATA_IN_LIQUID) != liquid) {
                    this.entityData.set(DATA_IN_LIQUID, liquid);
                }
            }
        } else {
            spawnCarapaceShimmer();
        }
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        // Armored amethyst shell shrugs off 35% of incoming damage while hunkering for a pincer strike
        float effective = getGuardCharge() > 0.1F ? amount * 0.65F : amount;
        return super.hurtServer(level, source, effective);
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.pincerSnapTicks = PINCER_SNAP_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_PINCER_SNAP);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 100, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 0), this);
            this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.72F, 1.32F + this.random.nextFloat() * 0.15F);
        }
        return hurt;
    }

    private void executeTwinPincerClamp(ServerLevel serverLevel, LivingEntity target) {
        this.pincerSnapTicks = PINCER_SNAP_ANIM_TICKS;
        this.clampCooldownTicks = CLAMP_COOLDOWN_TICKS;
        setGuardCharge(0.0F);
        serverLevel.broadcastEntityEvent(this, EVENT_PINCER_SNAP);
        this.playSound(ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), 0.90F, 0.85F + this.random.nextFloat() * 0.15F);
        this.playSound(ModSoundsV2.JUGGERNAUT_SLAM.get(), 0.75F, 1.35F);

        double dx = target.getX() - this.getX();
        double dz = target.getZ() - this.getZ();
        double horiz = Math.max(0.001, Math.hypot(dx, dz));
        // Short predatory forward lunge toward target (pure scalar math, zero Vec3 allocations)
        this.setDeltaMovement((dx / horiz) * 0.62, 0.18, (dz / horiz) * 0.62);
        this.needsSync = true;

        if (this.distanceToSqr(target) <= 12.25) {
            target.hurtServer(serverLevel, this.damageSources().mobAttack(this), (float) (ATTACK_DAMAGE * 1.25));
            ModEffectsV2.applyBlackGooCoating(target, 120, 0);
            target.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 70, 1), this);
            target.push((dx / horiz) * 0.55, 0.28, (dz / horiz) * 0.55);
        }

        if (this.tickCount - this.lastBurstTick >= 4
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            this.lastBurstTick = this.tickCount;
            serverLevel.sendParticles(
                    AMETHYST_CORAL_DUST,
                    this.getX(),
                    this.getY() + 0.65,
                    this.getZ(),
                    5,
                    0.45,
                    0.25,
                    0.45,
                    0.07
            );
            serverLevel.sendParticles(
                    ROSE_REEF_DUST,
                    this.getX(),
                    this.getY() + 0.60,
                    this.getZ(),
                    4,
                    0.40,
                    0.22,
                    0.40,
                    0.06
            );
        }
    }

    private void spawnCarapaceShimmer() {
        float charge = getGuardCharge();
        int interval = charge > 0.1F ? 3 : 14;
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ox = (this.random.nextDouble() - 0.5) * 0.72;
        double oz = (this.random.nextDouble() - 0.5) * 0.72;
        this.level().addParticle(
                (this.tickCount & 1) == 0 ? AMETHYST_CORAL_DUST : ROSE_REEF_DUST,
                this.getX() + ox,
                this.getY() + 0.68,
                this.getZ() + oz,
                0.0,
                0.02,
                0.0
        );
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_CLAMP_COOLDOWN, this.clampCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.clampCooldownTicks = Math.clamp(input.getIntOr(TAG_CLAMP_COOLDOWN, 0), 0, CLAMP_COOLDOWN_TICKS * 2);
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
        return ModSoundsV2.JUGGERNAUT_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.JUGGERNAUT_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.22F, 1.42F + this.random.nextFloat() * 0.18F);
    }

    /** Armored shell hunker -> snapping twin-pincer lunge goal. */
    private static final class CoralPincerClampGoal extends Goal {
        private static final double MIN_DIST_SQ = 4.0;
        private static final double MAX_DIST_SQ = 36.0;

        private final CoralMimicCrabEntity crab;
        private int chargeRemaining;

        private CoralPincerClampGoal(CoralMimicCrabEntity crab) {
            this.crab = crab;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.crab.tickCount & 3) != 0 || this.crab.clampCooldownTicks > 0) {
                return false;
            }
            LivingEntity target = this.crab.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.crab.distanceToSqr(target);
            return distSq >= MIN_DIST_SQ && distSq <= MAX_DIST_SQ && this.crab.hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.crab.getTarget();
            return this.chargeRemaining > 0 && target != null && target.isAlive()
                    && this.crab.distanceToSqr(target) <= MAX_DIST_SQ * 1.4;
        }

        @Override
        public void start() {
            this.chargeRemaining = CLAMP_CHARGE_TICKS;
            this.crab.getNavigation().stop();
            this.crab.setGuardCharge(0.2F);
        }

        @Override
        public void stop() {
            this.chargeRemaining = 0;
            this.crab.setGuardCharge(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.crab.getTarget();
            if (target != null) {
                this.crab.getLookControl().setLookAt(target, 32.0F, 30.0F);
            }
            this.chargeRemaining--;
            float progress = 1.0F - (float) this.chargeRemaining / (float) CLAMP_CHARGE_TICKS;
            this.crab.setGuardCharge(progress);
            if (this.chargeRemaining <= 0 && target != null && this.crab.level() instanceof ServerLevel sl) {
                this.crab.executeTwinPincerClamp(sl, target);
            }
        }
    }
}
