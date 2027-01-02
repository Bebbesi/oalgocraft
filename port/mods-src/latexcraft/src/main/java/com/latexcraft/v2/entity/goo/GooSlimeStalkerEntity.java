package com.latexcraft.v2.entity.goo;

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
 * Fast, hunched, glossy-black goo predator native to the Latex Dimension ({@code latex_basin} and
 * surrounding wastes).
 *
 * <p>Coils briefly in a bubbling slam-claw telegraph before pouncing onto prey with a leaping melee
 * strike that coats victims in {@code goo_coated_black}, inflicts brief Slowness, and bursts
 * oozing black/cyan droplets. Drops are controlled by
 * {@code data/latexcraft/loot_table/entities/goo_slime_stalker.json} (never drops
 * {@code latex_tree_seeds}, which remain exclusive to {@code latex_leviathan}).
 */
public class GooSlimeStalkerEntity extends Monster {
    public static final double MAX_HEALTH = 28.0;
    public static final double MOVEMENT_SPEED = 0.31;
    public static final double ATTACK_DAMAGE = 5.0;
    public static final double FOLLOW_RANGE = 28.0;
    public static final int HIT_COATING_TICKS = 160;
    public static final int HIT_SLOWNESS_TICKS = 50;
    public static final int MAX_PARTICLE_BURST = 12;

    private static final byte EVENT_ATTACK_LUNGE = 4;
    private static final int ATTACK_LUNGE_DURATION_TICKS = 10;
    private static final int POUNCE_WINDUP_TICKS = 8;
    private static final int LEAP_COOLDOWN_TICKS = 56;
    private static final String TAG_LEAP_COOLDOWN = "LeapCooldown";

    private static final DustParticleOptions BLACK_GOO_DROPLET =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.15F);
    private static final DustParticleOptions CYAN_OOZE_GLINT =
            new DustParticleOptions(0x20D8E8, 0.72F);

    private static final EntityDataAccessor<Float> DATA_POUNCE_WINDUP =
            SynchedEntityData.defineId(GooSlimeStalkerEntity.class, EntityDataSerializers.FLOAT);

    private int attackLungeTicks;
    private int leapCooldownTicks;
    private int lastBurstTick = -10;

    public GooSlimeStalkerEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 7;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.ARMOR, 2.0)
                .add(Attributes.KNOCKBACK_RESISTANCE, 0.15)
                .add(Attributes.STEP_HEIGHT, 1.0);
    }

    /**
     * Spawn rule allowing natural spawns across the Latex Dimension's perpetual twilight as well as
     * dark overworld pockets.
     */
    public static boolean checkGooStalkerSpawnRules(
            EntityType<GooSlimeStalkerEntity> entityType,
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
        builder.define(DATA_POUNCE_WINDUP, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new GooLeapPounceGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.15, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 12, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public float getPounceWindupProgress() {
        return Math.clamp(this.entityData.get(DATA_POUNCE_WINDUP), 0.0F, 1.0F);
    }

    public void setPounceWindupProgress(float progress) {
        float clamped = Math.clamp(progress, 0.0F, 1.0F);
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 4.0F) * 0.25F);
        if (Math.abs(this.entityData.get(DATA_POUNCE_WINDUP) - quantized) >= 0.01F) {
            this.entityData.set(DATA_POUNCE_WINDUP, quantized);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();

        if (this.attackLungeTicks > 0) {
            this.attackLungeTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.leapCooldownTicks > 0) {
                this.leapCooldownTicks--;
            }
        } else {
            spawnAmbientOozeDrips();
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 4) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.attackLungeTicks = ATTACK_LUNGE_DURATION_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_ATTACK_LUNGE);

        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(
                    new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
            spawnHitSplashParticles(serverLevel, living);
            this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.78F, 1.15F + this.random.nextFloat() * 0.2F);
        }
        return hurt;
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_ATTACK_LUNGE) {
            this.attackLungeTicks = ATTACK_LUNGE_DURATION_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    /** Normalized lunge progress in {@code [0..1]} for client model animation. */
    public float getAttackLungeProgress(float partialTick) {
        if (this.attackLungeTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.attackLungeTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) ATTACK_LUNGE_DURATION_TICKS), 0.0F, 1.0F);
    }

    private void triggerPounceVisual() {
        this.attackLungeTicks = ATTACK_LUNGE_DURATION_TICKS;
        if (this.level() instanceof ServerLevel serverLevel) {
            serverLevel.broadcastEntityEvent(this, EVENT_ATTACK_LUNGE);
            if (!canEmitServerBurst()) {
                return;
            }
            // 6-point radial leap burst (6 <= 12 cap)
            for (int i = 0; i < 6; i++) {
                double ang = (Mth.TWO_PI * i) / 6.0;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? BLACK_GOO_DROPLET : CYAN_OOZE_GLINT,
                        this.getX() + Math.cos(ang) * 0.55,
                        this.getY() + 0.25,
                        this.getZ() + Math.sin(ang) * 0.55,
                        1,
                        0.08,
                        0.12,
                        0.08,
                        0.05
                );
            }
        }
    }

    private void spawnAmbientOozeDrips() {
        float windup = getPounceWindupProgress();
        if (windup > 0.05F) {
            if ((this.tickCount & 1) == 0) {
                double ang = this.tickCount * 0.8;
                this.level().addParticle(
                        CYAN_OOZE_GLINT,
                        this.getX() + Math.cos(ang) * 0.55,
                        this.getY() + 0.35 + windup * 0.5,
                        this.getZ() + Math.sin(ang) * 0.55,
                        0.0,
                        0.03,
                        0.0
                );
                this.level().addParticle(
                        BLACK_GOO_DROPLET,
                        this.getX() - Math.cos(ang) * 0.55,
                        this.getY() + 0.25 + windup * 0.4,
                        this.getZ() - Math.sin(ang) * 0.55,
                        0.0,
                        0.02,
                        0.0
                );
            }
            return;
        }
        boolean active = this.attackLungeTicks > 0 || this.getDeltaMovement().horizontalDistanceSqr() > 0.008;
        int chance = active ? 4 : 12;
        if (this.random.nextInt(chance) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.75;
            double py = this.getY() + 0.35 + this.random.nextDouble() * 0.85;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.75;
            this.level().addParticle(BLACK_GOO_DROPLET, px, py, pz, 0.0, -0.04, 0.0);
        }
        if (active && this.random.nextInt(9) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.55;
            double py = this.getY() + 0.8 + this.random.nextDouble() * 0.35;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.55;
            this.level().addParticle(CYAN_OOZE_GLINT, px, py, pz, 0.0, 0.01, 0.0);
        }
    }

    private void spawnHitSplashParticles(ServerLevel serverLevel, LivingEntity target) {
        if (!canEmitServerBurst()) {
            return;
        }
        double cx = target.getX();
        double cy = target.getY() + target.getBbHeight() * 0.55;
        double cz = target.getZ();
        // Capped <= 12 particles per burst
        serverLevel.sendParticles(BLACK_GOO_DROPLET, cx, cy, cz, 6, 0.36, 0.30, 0.36, 0.08);
        serverLevel.sendParticles(CYAN_OOZE_GLINT, cx, cy, cz, 4, 0.26, 0.22, 0.26, 0.05);
        serverLevel.sendParticles(ParticleTypes.SQUID_INK, cx, cy, cz, 2, 0.22, 0.18, 0.22, 0.06);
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
        return ModSoundsV2.DIM_AMBIENT_DRIP.get();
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
        return ModSoundsV2.GOO_RAIN_SPLASH.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSounds.GOO_SQUELCH.get(), 0.36F, 0.72F + this.random.nextFloat() * 0.18F);
    }

    @Override
    public float getVoicePitch() {
        return 0.74F + (this.random.nextFloat() - this.random.nextFloat()) * 0.12F;
    }

    /**
     * Predatory leap-pounce goal: coils briefly in a bubbling slam-claw telegraph before launching
     * toward mid-range prey with a wet goo burst and lunge animation.
     */
    private static final class GooLeapPounceGoal extends Goal {
        private static final double MIN_DIST_SQ = 4.5;
        private static final double MAX_DIST_SQ = 42.0;

        private final GooSlimeStalkerEntity mob;
        private LivingEntity target;
        private int windupTicks;
        private boolean launched;

        private GooLeapPounceGoal(GooSlimeStalkerEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.JUMP, Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.mob.leapCooldownTicks > 0 || (this.mob.tickCount & 3) != 0) {
                return false;
            }
            if (!this.mob.onGround() || this.mob.isVehicle()) {
                return false;
            }
            LivingEntity currentTarget = this.mob.getTarget();
            if (currentTarget == null || !currentTarget.isAlive()) {
                return false;
            }
            double distSq = this.mob.distanceToSqr(currentTarget);
            if (distSq < MIN_DIST_SQ || distSq > MAX_DIST_SQ) {
                return false;
            }
            if (!this.mob.getSensing().hasLineOfSight(currentTarget)) {
                return false;
            }
            this.target = currentTarget;
            return this.mob.getRandom().nextInt(3) == 0;
        }

        @Override
        public boolean canContinueToUse() {
            if (!this.launched) {
                return this.target != null && this.target.isAlive() && this.windupTicks > 0;
            }
            return !this.mob.onGround();
        }

        @Override
        public void start() {
            this.launched = false;
            this.windupTicks = POUNCE_WINDUP_TICKS;
            this.mob.setPounceWindupProgress(0.25F);
            this.mob.getNavigation().stop();
            this.mob.playSound(ModSoundsV2.VACBED_HISS.get(), 0.45F, 0.85F);
        }

        @Override
        public void stop() {
            this.mob.setPounceWindupProgress(0.0F);
            this.windupTicks = 0;
            this.launched = false;
            this.target = null;
        }

        @Override
        public void tick() {
            if (this.target == null || !this.target.isAlive()) {
                this.windupTicks = 0;
                return;
            }
            this.mob.getLookControl().setLookAt(this.target, 35.0F, 35.0F);
            if (this.launched) {
                return;
            }
            this.windupTicks--;
            float prog = 1.0F - ((float) Math.max(0, this.windupTicks) / (float) POUNCE_WINDUP_TICKS);
            this.mob.setPounceWindupProgress(prog);
            if (this.windupTicks <= 0) {
                this.launched = true;
                this.mob.setPounceWindupProgress(0.0F);
                Vec3 current = this.mob.getDeltaMovement();
                Vec3 toTarget = new Vec3(
                        this.target.getX() - this.mob.getX(),
                        0.0,
                        this.target.getZ() - this.mob.getZ());
                if (toTarget.lengthSqr() > 1.0E-5) {
                    toTarget = toTarget.normalize().scale(0.64).add(current.scale(0.25));
                }
                this.mob.setDeltaMovement(toTarget.x, 0.46, toTarget.z);
                this.mob.triggerPounceVisual();
                this.mob.playSound(
                        ModSoundsV2.TANK_SPLASH_BLACK.get(),
                        0.90F,
                        0.82F + this.mob.getRandom().nextFloat() * 0.2F
                );
                this.mob.leapCooldownTicks = LEAP_COOLDOWN_TICKS;
            }
        }
    }
}
