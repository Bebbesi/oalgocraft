package com.latexcraft.v2.entity.goo;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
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
import net.minecraft.world.entity.ai.goal.RandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;

/**
 * Fast, hunched, glossy-black goo predator native to the Latex Dimension ({@code latex_basin} and
 * surrounding wastes).
 *
 * <p>Pounces onto prey with a leaping melee strike that coats victims in {@code goo_coated_black},
 * inflicts brief Slowness, and bursts oozing black/cyan droplets. Thrives in the Latex Dimension
 * without sunlight weakness. Drops are controlled by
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

    private static final byte EVENT_ATTACK_LUNGE = 4;
    private static final int ATTACK_LUNGE_DURATION_TICKS = 10;

    private static final DustParticleOptions BLACK_GOO_DROPLET =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.15F);
    private static final DustParticleOptions CYAN_OOZE_GLINT =
            new DustParticleOptions(0x20D8E8, 0.70F);

    private int attackLungeTicks;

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
        if (level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new GooLeapPounceGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.15, true));
        this.goalSelector.addGoal(5, new RandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public void aiStep() {
        super.aiStep();

        if (this.attackLungeTicks > 0) {
            this.attackLungeTicks--;
        }

        if (this.level().isClientSide()) {
            spawnAmbientOozeDrips();
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        this.attackLungeTicks = ATTACK_LUNGE_DURATION_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_ATTACK_LUNGE);

        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(
                    new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
            spawnHitSplashParticles(serverLevel, living);
            this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.75F, 1.15F + this.random.nextFloat() * 0.2F);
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
        if (!this.level().isClientSide()) {
            this.level().broadcastEntityEvent(this, EVENT_ATTACK_LUNGE);
        }
    }

    private void spawnAmbientOozeDrips() {
        boolean active = this.attackLungeTicks > 0 || this.getDeltaMovement().horizontalDistanceSqr() > 0.008;
        int chance = active ? 3 : 8;
        if (this.random.nextInt(chance) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.75;
            double py = this.getY() + 0.35 + this.random.nextDouble() * 0.85;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.75;
            this.level().addParticle(BLACK_GOO_DROPLET, px, py, pz, 0.0, -0.04, 0.0);
        }
        if (active && this.random.nextInt(7) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.55;
            double py = this.getY() + 0.8 + this.random.nextDouble() * 0.35;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.55;
            this.level().addParticle(CYAN_OOZE_GLINT, px, py, pz, 0.0, 0.01, 0.0);
        }
    }

    private void spawnHitSplashParticles(ServerLevel serverLevel, LivingEntity target) {
        double cx = target.getX();
        double cy = target.getY() + target.getBbHeight() * 0.55;
        double cz = target.getZ();
        serverLevel.sendParticles(BLACK_GOO_DROPLET, cx, cy, cz, 14, 0.38, 0.32, 0.38, 0.08);
        serverLevel.sendParticles(CYAN_OOZE_GLINT, cx, cy, cz, 5, 0.28, 0.24, 0.28, 0.05);
        serverLevel.sendParticles(ParticleTypes.SQUID_INK, cx, cy, cz, 4, 0.25, 0.20, 0.25, 0.06);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return SoundEvents.SLIME_SQUISH_SMALL;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return SoundEvents.SLIME_HURT;
    }

    @Override
    protected SoundEvent getDeathSound() {
        return SoundEvents.SLIME_DEATH;
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(SoundEvents.SLIME_SQUISH_SMALL, 0.35F, 0.72F + this.random.nextFloat() * 0.18F);
    }

    /**
     * Predatory leap-pounce goal: launches the stalker toward mid-range prey with a wet goo burst
     * and lunge animation.
     */
    private static final class GooLeapPounceGoal extends Goal {
        private static final double MIN_DIST_SQ = 4.5;
        private static final double MAX_DIST_SQ = 42.0;
        private static final int COOLDOWN_TICKS = 48;

        private final GooSlimeStalkerEntity mob;
        private LivingEntity target;
        private int cooldown;

        private GooLeapPounceGoal(GooSlimeStalkerEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.JUMP, Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            if (this.cooldown > 0) {
                this.cooldown--;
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
            return !this.mob.onGround();
        }

        @Override
        public void start() {
            if (this.target == null) {
                return;
            }
            Vec3 current = this.mob.getDeltaMovement();
            Vec3 toTarget = new Vec3(
                    this.target.getX() - this.mob.getX(),
                    0.0,
                    this.target.getZ() - this.mob.getZ());
            if (toTarget.lengthSqr() > 1.0E-5) {
                toTarget = toTarget.normalize().scale(0.62).add(current.scale(0.25));
            }
            this.mob.setDeltaMovement(toTarget.x, 0.46, toTarget.z);
            this.mob.triggerPounceVisual();
            this.mob.playSound(SoundEvents.SLIME_JUMP, 0.9F, 0.78F + this.mob.getRandom().nextFloat() * 0.2F);
            this.cooldown = COOLDOWN_TICKS;
        }
    }
}
