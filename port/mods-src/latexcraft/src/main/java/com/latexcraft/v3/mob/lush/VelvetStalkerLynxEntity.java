package com.latexcraft.v3.mob.lush;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.LatexV2Contracts;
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
 * Velvet Stalker Lynx ({@code latexcraft:v3_velvet_stalker_lynx}): agile quadrupedal velvet-black
 * feline predator ({@code 34 HP}) with glowing emerald-amber eyes and tufted lynx ears that
 * stalks silently through lush undergrowth before launching explosive high-arc pounce strikes.
 */
public final class VelvetStalkerLynxEntity extends Monster {

    public static final String ENTITY_ID = "v3_velvet_stalker_lynx";

    public static final double MAX_HEALTH = 34.0;
    public static final double ARMOR = 3.5;
    public static final double MOVEMENT_SPEED = 0.35;
    public static final double ATTACK_DAMAGE = 7.0;
    public static final double FOLLOW_RANGE = 30.0;
    public static final double KNOCKBACK_RESISTANCE = 0.25;

    public static final int HIT_COATING_TICKS = 140;
    public static final int HIT_SLOWNESS_TICKS = 45;
    public static final int POUNCE_DURATION_TICKS = 16;
    public static final int POUNCE_RECOVERY_TICKS = 10;
    public static final int ATTACK_DURATION_TICKS = 10;

    private static final byte EVENT_ATTACK_SWIPE = 4;
    private static final byte EVENT_LYNX_POUNCE = 60;
    private static final String TAG_POUNCE_COOLDOWN = "LynxPounceCooldown";
    private static final String TAG_POUNCE_RECOVERY = "LynxPounceRecovery";

    private static final DustParticleOptions VELVET_LATEX_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 0.95F);
    private static final DustParticleOptions EMERALD_EYE_GLINT =
            new DustParticleOptions(0x4EE888, 0.62F);

    private static final EntityDataAccessor<Boolean> DATA_STALKING =
            SynchedEntityData.defineId(VelvetStalkerLynxEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_POUNCE_CHARGE =
            SynchedEntityData.defineId(VelvetStalkerLynxEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private int pounceCooldownTicks;
    private int pounceRecoveryTicks;
    private int pounceAnimTicks;
    private int attackAnimTicks;
    private int lastBurstTick = -10;
    private boolean wasAirborneFromPounce;

    public VelvetStalkerLynxEntity(EntityType<? extends Monster> entityType, Level level) {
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

    /** Peaceful-safe, world-border and chunk-load guarded rainforest predator spawn check. */
    public static boolean checkLynxSpawnRules(
            EntityType<VelvetStalkerLynxEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos) || !level.getWorldBorder().isWithinBounds(pos)) {
            return false;
        }
        if (!level.hasChunk(
                SectionPos.blockToSectionCoord(pos.getX()),
                SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        BlockPos.MutableBlockPos below = SPAWN_CHECK_POS.get();
        below.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(below)
                || !level.getBlockState(below).isFaceSturdy(level, below, Direction.UP)) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    /** Pure-math agile lynx pounce arc velocity with safe speed and vertical bounds. */
    public static Vec3 computePounceVelocity(
            double lynxX, double lynxY, double lynxZ,
            double targetX, double targetY, double targetZ
    ) {
        if (!Double.isFinite(lynxX) || !Double.isFinite(lynxY) || !Double.isFinite(lynxZ)
                || !Double.isFinite(targetX) || !Double.isFinite(targetY) || !Double.isFinite(targetZ)) {
            return Vec3.ZERO;
        }
        double dx = targetX - lynxX;
        double dz = targetZ - lynxZ;
        double horiz = Math.sqrt(dx * dx + dz * dz);
        if (horiz < 1.0E-4) {
            return new Vec3(0.0, 0.44, 0.0);
        }
        double speed = Math.clamp(0.78 + horiz * 0.026, 0.80, 1.08);
        double inv = speed / horiz;
        double dy = Math.clamp(0.46 + (targetY - lynxY) * 0.08, 0.40, 0.64);
        return new Vec3(dx * inv, dy, dz * inv);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_STALKING, Boolean.FALSE);
        builder.define(DATA_POUNCE_CHARGE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new LynxStalkAndPounceGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.22, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.88));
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
        return Boolean.TRUE.equals(this.entityData.get(DATA_STALKING));
    }

    public void setStalking(boolean stalking) {
        if (this.isStalking() != stalking) {
            this.entityData.set(DATA_STALKING, stalking);
        }
        if (!stalking) {
            setPounceCharge(0.0F);
        }
    }

    public float getPounceCharge() {
        float val = this.entityData.get(DATA_POUNCE_CHARGE);
        return Float.isFinite(val) ? Math.clamp(val, 0.0F, 1.0F) : 0.0F;
    }

    public void setPounceCharge(float charge) {
        float clamped = Float.isFinite(charge) ? Math.clamp(charge, 0.0F, 1.0F) : 0.0F;
        float quantized = clamped <= 0.01F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 5.0F) * 0.2F);
        if (Math.abs(this.entityData.get(DATA_POUNCE_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_POUNCE_CHARGE, quantized);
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
        } else if (id == EVENT_LYNX_POUNCE) {
            this.pounceAnimTicks = POUNCE_DURATION_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return super.causeFallDamage(Math.max(0.0, fallDistance - 5.0), damageMultiplier * 0.45F, source);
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
                Vec3 v = this.getDeltaMovement();
                this.setDeltaMovement(v.x * 0.45, v.y, v.z * 0.45);
                if (this.level() instanceof ServerLevel serverLevel) {
                    spawnLandingRing(serverLevel);
                }
            }
        } else {
            spawnAmbientParticles();
        }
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
            this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.52F, 1.28F + this.random.nextFloat() * 0.16F);
        }
        return hurt;
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 5) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    private void triggerPounceEffects(ServerLevel serverLevel) {
        this.pounceAnimTicks = POUNCE_DURATION_TICKS;
        this.wasAirborneFromPounce = true;
        serverLevel.broadcastEntityEvent(this, EVENT_LYNX_POUNCE);
        this.playSound(ModSoundsV2.PROWLER_POUNCE.get(), 0.64F, 1.06F + this.random.nextFloat() * 0.14F);
        if (!canEmitServerBurst()) {
            return;
        }
        serverLevel.sendParticles(VELVET_LATEX_DUST, this.getX(), this.getY() + 0.35, this.getZ(), 5, 0.34, 0.16, 0.34, 0.06);
        serverLevel.sendParticles(EMERALD_EYE_GLINT, this.getX(), this.getY() + 0.52, this.getZ(), 3, 0.28, 0.18, 0.28, 0.04);
    }

    private void spawnLandingRing(ServerLevel serverLevel) {
        this.playSound(ModSoundsV2.GOO_RAIN_SPLASH.get(), 0.42F, 1.12F + this.random.nextFloat() * 0.14F);
        if (!canEmitServerBurst()) {
            return;
        }
        for (int i = 0; i < 6; i++) {
            double ang = (Mth.TWO_PI * i) / 6.0;
            serverLevel.sendParticles(
                    (i & 1) == 0 ? VELVET_LATEX_DUST : EMERALD_EYE_GLINT,
                    this.getX() + Math.cos(ang) * 0.58,
                    this.getY() + 0.12,
                    this.getZ() + Math.sin(ang) * 0.58,
                    1, 0.04, 0.03, 0.04, 0.02
            );
        }
    }

    private void spawnAmbientParticles() {
        if (this.pounceAnimTicks > 0 && (this.tickCount & 1) == 0) {
            this.level().addParticle(
                    EMERALD_EYE_GLINT,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.5,
                    this.getY() + 0.4,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.5,
                    0.0, 0.014, 0.0
            );
        } else if (isStalking() && (this.tickCount % 5) == 0) {
            this.level().addParticle(
                    VELVET_LATEX_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.55,
                    this.getY() + 0.22,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.55,
                    0.0, 0.012, 0.0
            );
        } else if ((this.tickCount % 20) == 0) {
            this.level().addParticle(
                    VELVET_LATEX_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.5,
                    this.getY() + 0.35,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.5,
                    0.0, -0.02, 0.0
            );
        }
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
        return 280;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.58F;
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
        float vol = isStalking() ? 0.12F : 0.22F;
        this.playSound(ModSounds.LATEX_SQUEAK.get(), vol, 1.18F + this.random.nextFloat() * 0.18F);
    }

    /**
     * Low-slung stalking crouch followed by an agile lynx pounce lunge at {@code 4.0..15.0} blocks.
     */
    private static final class LynxStalkAndPounceGoal extends Goal {
        private static final double MIN_STALK_DIST_SQ = 16.0;
        private static final double MAX_STALK_DIST_SQ = 225.0;
        private static final int COOLDOWN_TICKS = 74;

        private final VelvetStalkerLynxEntity lynx;
        private int stalkTotalTicks;
        private int stalkTicksRemaining;
        private boolean pounced;

        private LynxStalkAndPounceGoal(VelvetStalkerLynxEntity lynx) {
            this.lynx = lynx;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.JUMP, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.lynx.tickCount & 3) != 0) {
                return false;
            }
            if (this.lynx.pounceCooldownTicks > 0
                    || this.lynx.pounceRecoveryTicks > 0
                    || !this.lynx.onGround()
                    || this.lynx.isVehicle()) {
                return false;
            }
            LivingEntity target = this.lynx.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.lynx.distanceToSqr(target);
            if (distSq < MIN_STALK_DIST_SQ || distSq > MAX_STALK_DIST_SQ) {
                return false;
            }
            return this.lynx.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.lynx.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            if (this.pounced) {
                return !this.lynx.onGround() && this.lynx.getPounceTicks() > 0;
            }
            double distSq = this.lynx.distanceToSqr(target);
            return distSq >= 9.0 && distSq <= MAX_STALK_DIST_SQ + 25.0
                    && this.lynx.getSensing().hasLineOfSight(target);
        }

        @Override
        public void start() {
            this.pounced = false;
            this.stalkTotalTicks = 14 + this.lynx.getRandom().nextInt(8);
            this.stalkTicksRemaining = this.stalkTotalTicks;
            this.lynx.setStalking(true);
            this.lynx.setPounceCharge(0.20F);
            this.lynx.getNavigation().stop();
            this.lynx.playSound(ModSoundsV2.V8_FOX_CHIRP.get(), 0.42F, 0.72F);
        }

        @Override
        public void stop() {
            this.lynx.setStalking(false);
            this.pounced = false;
        }

        @Override
        public void tick() {
            LivingEntity target = this.lynx.getTarget();
            if (target == null || !target.isAlive()) {
                return;
            }
            this.lynx.getLookControl().setLookAt(target, 35.0F, 35.0F);
            if (this.pounced) {
                return;
            }
            if ((this.lynx.tickCount & 3) == 0) {
                this.lynx.getNavigation().moveTo(target, 0.56);
            }
            this.stalkTicksRemaining--;
            float charge = 1.0F - ((float) Math.max(0, this.stalkTicksRemaining) / (float) Math.max(1, this.stalkTotalTicks));
            this.lynx.setPounceCharge(charge);

            if (this.stalkTicksRemaining <= 0 || this.lynx.distanceToSqr(target) <= 25.0) {
                launchPounce(target);
            }
        }

        private void launchPounce(LivingEntity target) {
            this.pounced = true;
            this.lynx.setStalking(false);
            this.lynx.getNavigation().stop();
            Vec3 vel = computePounceVelocity(
                    this.lynx.getX(), this.lynx.getY(), this.lynx.getZ(),
                    target.getX(), target.getY(), target.getZ()
            );
            this.lynx.setDeltaMovement(vel);
            this.lynx.pounceCooldownTicks = COOLDOWN_TICKS;
            if (this.lynx.level() instanceof ServerLevel serverLevel) {
                this.lynx.triggerPounceEffects(serverLevel);
            }
        }
    }
}
