package com.latexcraft.v3.mob.lush;

import com.latexcraft.ModSounds;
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
 * Rubber-Vine Lurker ({@code latexcraft:v3_rubber_vine_lurker}): camouflaged vine-tendril ambush
 * hunter ({@code 30 HP}) dwelling across the lush rubber rainforests and overgrown vine gorges.
 *
 * <p>Crouches low into a still vine-cluster ambush posture until prey enters mid-range, then
 * uncoils a telegraphed elastic pull-lash that drags targets inward and coats them in sticky
 * obsidian-emerald rubber resin. Strictly zero-GC hot path and dedicated-server safe.
 */
public final class RubberVineLurkerEntity extends Monster {

    public static final String ENTITY_ID = "v3_rubber_vine_lurker";

    public static final double MAX_HEALTH = 30.0;
    public static final double ARMOR = 4.0;
    public static final double MOVEMENT_SPEED = 0.27;
    public static final double ATTACK_DAMAGE = 6.5;
    public static final double FOLLOW_RANGE = 24.0;
    public static final double KNOCKBACK_RESISTANCE = 0.45;

    public static final int PULL_LASH_CHARGE_TICKS = 12;
    public static final int PULL_LASH_COOLDOWN_TICKS = 85;
    public static final int LASH_ANIM_TICKS = 15;
    public static final int ATTACK_ANIM_TICKS = 10;
    public static final int HIT_COATING_TICKS = 120;
    public static final int HIT_SLOWNESS_TICKS = 60;
    public static final float PULL_LASH_DAMAGE = 5.5F;

    private static final byte EVENT_MELEE_SWIPE = 4;
    private static final byte EVENT_PULL_LASH = 61;
    private static final String TAG_LASH_COOLDOWN = "PullLashCooldown";

    private static final DustParticleOptions EMERALD_VINE_DUST =
            new DustParticleOptions(0x28A866, 0.85F);
    private static final DustParticleOptions AMBER_SAP_DUST =
            new DustParticleOptions(0xD8A236, 0.65F);

    private static final EntityDataAccessor<Boolean> DATA_CAMOUFLAGED =
            SynchedEntityData.defineId(RubberVineLurkerEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_LASH_CHARGE =
            SynchedEntityData.defineId(RubberVineLurkerEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private int pullLashCooldownTicks;
    private int lashAnimTicks;
    private int attackAnimTicks;
    private int lastBurstTick = -10;

    public RubberVineLurkerEntity(EntityType<? extends Monster> entityType, Level level) {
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
     * Peaceful-safe, world-border and chunk-load guarded ground spawn rules for lush jungles.
     */
    public static boolean checkLurkerSpawnRules(
            EntityType<RubberVineLurkerEntity> entityType,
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

    /**
     * Pure-math impulse vector pulling prey cleanly toward the lurker with safe horizontal and
     * vertical clamps so dragged targets never clip into terrain or launch uncontrollably.
     */
    public static Vec3 computePullVelocity(
            double lurkerX, double lurkerY, double lurkerZ,
            double targetX, double targetY, double targetZ
    ) {
        if (!Double.isFinite(lurkerX) || !Double.isFinite(lurkerY) || !Double.isFinite(lurkerZ)
                || !Double.isFinite(targetX) || !Double.isFinite(targetY) || !Double.isFinite(targetZ)) {
            return Vec3.ZERO;
        }
        double dx = lurkerX - targetX;
        double dz = lurkerZ - targetZ;
        double horiz = Math.sqrt(dx * dx + dz * dz);
        if (horiz < 0.25) {
            return Vec3.ZERO;
        }
        double pullStrength = Math.clamp(0.42 + horiz * 0.025, 0.44, 0.68);
        double inv = pullStrength / horiz;
        double dy = Math.clamp(0.18 + (lurkerY - targetY) * 0.04, 0.14, 0.30);
        return new Vec3(dx * inv, dy, dz * inv);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_CAMOUFLAGED, Boolean.FALSE);
        builder.define(DATA_LASH_CHARGE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new VinePullLashGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.15, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.78));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 14.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isCamouflaged() {
        return Boolean.TRUE.equals(this.entityData.get(DATA_CAMOUFLAGED));
    }

    public void setCamouflaged(boolean camouflaged) {
        if (this.isCamouflaged() != camouflaged) {
            this.entityData.set(DATA_CAMOUFLAGED, camouflaged);
        }
    }

    public float getLashCharge() {
        float val = this.entityData.get(DATA_LASH_CHARGE);
        return Float.isFinite(val) ? Math.clamp(val, 0.0F, 1.0F) : 0.0F;
    }

    public void setLashCharge(float charge) {
        float clamped = Float.isFinite(charge) ? Math.clamp(charge, 0.0F, 1.0F) : 0.0F;
        float quantized = clamped <= 0.01F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 5.0F) * 0.2F);
        if (Math.abs(this.entityData.get(DATA_LASH_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_LASH_CHARGE, quantized);
        }
    }

    public float getLashProgress(float partialTick) {
        if (this.lashAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.lashAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) LASH_ANIM_TICKS), 0.0F, 1.0F);
    }

    public float getAttackProgress(float partialTick) {
        if (this.attackAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.attackAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) ATTACK_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_MELEE_SWIPE) {
            this.attackAnimTicks = ATTACK_ANIM_TICKS;
        } else if (id == EVENT_PULL_LASH) {
            this.lashAnimTicks = LASH_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.lashAnimTicks > 0) {
            this.lashAnimTicks--;
        }
        if (this.attackAnimTicks > 0) {
            this.attackAnimTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.pullLashCooldownTicks > 0) {
                this.pullLashCooldownTicks--;
            }
            if ((this.tickCount % 6) == 0) {
                LivingEntity target = this.getTarget();
                boolean lowSpeed = this.getDeltaMovement().horizontalDistanceSqr() < 0.0025;
                boolean ambushReady = this.onGround()
                        && lowSpeed
                        && this.lashAnimTicks == 0
                        && this.attackAnimTicks == 0
                        && getLashCharge() <= 0.01F
                        && (target == null || this.distanceToSqr(target) > 20.25);
                this.setCamouflaged(ambushReady);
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
        this.setCamouflaged(false);
        this.attackAnimTicks = ATTACK_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_MELEE_SWIPE);
        boolean hit = super.doHurtTarget(serverLevel, target);
        if (hit && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
        }
        return hit;
    }

    private void executePullLash(ServerLevel serverLevel, LivingEntity target) {
        this.setCamouflaged(false);
        this.setLashCharge(0.0F);
        this.lashAnimTicks = LASH_ANIM_TICKS;
        this.pullLashCooldownTicks = PULL_LASH_COOLDOWN_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_PULL_LASH);
        this.playSound(ModSoundsV2.V3_WHIP_LASH.get(), 0.62F, 0.88F + this.random.nextFloat() * 0.16F);

        Vec3 pull = computePullVelocity(
                this.getX(), this.getY(), this.getZ(),
                target.getX(), target.getY(), target.getZ()
        );
        if (pull.lengthSqr() > 1.0E-5) {
            target.push(pull.x, pull.y, pull.z);
        }
        target.hurtServer(serverLevel, this.damageSources().mobAttack(this), PULL_LASH_DAMAGE);
        ModEffectsV2.applyBlackGooCoating(target, HIT_COATING_TICKS, 0);
        target.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 1), this);

        if ((this.tickCount - this.lastBurstTick) >= 8
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 44.0)) {
            this.lastBurstTick = this.tickCount;
            double sx = this.getX();
            double sy = this.getY() + 1.1;
            double sz = this.getZ();
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * 0.5;
            double tz = target.getZ();
            // Capped 6 particles along the vine lash arc for TPS safety
            for (int step = 1; step <= 6; step++) {
                double frac = step / 6.0;
                double px = sx + (tx - sx) * frac;
                double py = sy + (ty - sy) * frac + Mth.sin((float) (frac * Math.PI)) * 0.30;
                double pz = sz + (tz - sz) * frac;
                serverLevel.sendParticles(
                        (step & 1) == 0 ? EMERALD_VINE_DUST : AMBER_SAP_DUST,
                        px, py, pz, 1, 0.04, 0.04, 0.04, 0.01
                );
            }
        }
    }

    private void spawnAmbientParticles() {
        float charge = getLashCharge();
        if (charge > 0.05F && (this.tickCount % 4) == 0) {
            this.level().addParticle(
                    EMERALD_VINE_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.7,
                    this.getY() + 0.65 + this.random.nextDouble() * 0.6,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.7,
                    0.0, 0.015, 0.0
            );
        } else if ((this.tickCount % 18) == 0 && this.random.nextInt(2) == 0) {
            this.level().addParticle(
                    this.random.nextBoolean() ? EMERALD_VINE_DUST : AMBER_SAP_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.6,
                    this.getY() + 0.9,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.6,
                    0.0, -0.02, 0.0
            );
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_LASH_COOLDOWN, this.pullLashCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.pullLashCooldownTicks = Math.clamp(input.getIntOr(TAG_LASH_COOLDOWN, 0), 0, 240);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 300;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.54F;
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
        float vol = isCamouflaged() ? 0.10F : 0.20F;
        this.playSound(ModSounds.LATEX_SQUEAK.get(), vol, 0.88F + this.random.nextFloat() * 0.16F);
    }

    /**
     * Telegraphed vine-tendril ambush pull-lash goal engaging targets at {@code 4.0..11.5} blocks.
     */
    private static final class VinePullLashGoal extends Goal {
        private static final double MIN_LASH_DIST_SQ = 16.0;
        private static final double MAX_LASH_DIST_SQ = 132.25;

        private final RubberVineLurkerEntity lurker;
        private int chargeTicksRemaining;

        private VinePullLashGoal(RubberVineLurkerEntity lurker) {
            this.lurker = lurker;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.lurker.tickCount & 3) != 0) {
                return false;
            }
            if (this.lurker.pullLashCooldownTicks > 0 || !this.lurker.onGround()) {
                return false;
            }
            LivingEntity target = this.lurker.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.lurker.distanceToSqr(target);
            if (distSq < MIN_LASH_DIST_SQ || distSq > MAX_LASH_DIST_SQ) {
                return false;
            }
            return this.lurker.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.lurker.getTarget();
            if (target == null || !target.isAlive() || this.chargeTicksRemaining <= 0) {
                return false;
            }
            double distSq = this.lurker.distanceToSqr(target);
            return distSq <= MAX_LASH_DIST_SQ + 24.0 && this.lurker.getSensing().hasLineOfSight(target);
        }

        @Override
        public void start() {
            this.chargeTicksRemaining = PULL_LASH_CHARGE_TICKS;
            this.lurker.setCamouflaged(false);
            this.lurker.setLashCharge(0.20F);
            this.lurker.getNavigation().stop();
            this.lurker.playSound(ModSoundsV2.V7_WEAVER_SNARE.get(), 0.50F, 0.96F);
        }

        @Override
        public void stop() {
            this.lurker.setLashCharge(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.lurker.getTarget();
            if (target == null || !target.isAlive()) {
                return;
            }
            this.lurker.getLookControl().setLookAt(target, 35.0F, 35.0F);
            this.chargeTicksRemaining--;
            float charge = 1.0F - ((float) Math.max(0, this.chargeTicksRemaining) / (float) PULL_LASH_CHARGE_TICKS);
            this.lurker.setLashCharge(charge);

            if (this.chargeTicksRemaining <= 0 && this.lurker.level() instanceof ServerLevel serverLevel) {
                this.lurker.executePullLash(serverLevel, target);
            }
        }
    }
}
