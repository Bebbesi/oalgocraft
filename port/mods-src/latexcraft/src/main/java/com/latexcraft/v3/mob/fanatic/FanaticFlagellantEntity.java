package com.latexcraft.v3.mob.fanatic;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;

/**
 * {@code latexcraft:v3_fanatic_flagellant} — fast dual-whip latex zealot applying brief goo
 * coating on hit (32 HP).
 *
 * <p>Strikes from extended whip reach ({@value #WHIP_REACH} blocks) with alternating left/right
 * lashes, unleashing a twin cross-lash every 3rd hit and accelerating into zealot frenzy below
 * 50% health.
 */
public class FanaticFlagellantEntity extends AbstractFanaticMobEntity {

    public static final double MAX_HEALTH = 32.0;
    public static final double ARMOR = 2.0;
    public static final double MOVEMENT_SPEED = 0.34;
    public static final double ATTACK_DAMAGE = 6.0;
    public static final double FOLLOW_RANGE = 30.0;
    public static final double KNOCKBACK_RESISTANCE = 0.10;

    public static final double WHIP_REACH = 3.4;
    public static final int BRIEF_GOO_COATING_TICKS = 70; // 3.5s brief coating on hit
    public static final float CROSS_LASH_BONUS_DAMAGE = 1.5F;

    private static final byte EVENT_RIGHT_WHIP = 4;
    private static final byte EVENT_LEFT_WHIP = 5;
    private static final byte EVENT_CROSS_LASH = 6;
    private static final int WHIP_ANIM_DURATION_TICKS = 10;

    private static final EntityDataAccessor<Boolean> DATA_FRENZY =
            SynchedEntityData.defineId(FanaticFlagellantEntity.class, EntityDataSerializers.BOOLEAN);

    private int rightWhipAnimTicks;
    private int leftWhipAnimTicks;
    private int comboCounter;

    // Client-side smooth interpolation
    private float frenzyAnim;
    private float prevFrenzyAnim;

    public FanaticFlagellantEntity(EntityType<? extends Monster> entityType, Level level) {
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
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_FRENZY, false);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new FlagellantDualWhipGoal(this));
        this.goalSelector.addGoal(6, new WaterAvoidingRandomStrollGoal(this, 0.92));
        this.goalSelector.addGoal(7, new LookAtPlayerGoal(this, Player.class, 10.0F));
        this.goalSelector.addGoal(8, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this, AbstractFanaticMobEntity.class).setAlertOthers());
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public void aiStep() {
        super.aiStep();

        if (this.rightWhipAnimTicks > 0) {
            this.rightWhipAnimTicks--;
        }
        if (this.leftWhipAnimTicks > 0) {
            this.leftWhipAnimTicks--;
        }

        if (!this.level().isClientSide()) {
            boolean frenzy = this.getHealth() <= this.getMaxHealth() * 0.5F;
            setBoolData(DATA_FRENZY, frenzy);
        } else {
            this.prevFrenzyAnim = this.frenzyAnim;
            this.frenzyAnim = Mth.lerp(0.22F, this.frenzyAnim, isFrenzied() ? 1.0F : 0.0F);

            if (isFrenzied() && this.random.nextInt(5) == 0) {
                this.level().addParticle(
                        CRIMSON_RITE_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.7,
                        this.getY() + 0.7 + this.random.nextDouble() * 0.8,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.7,
                        0.0,
                        0.03,
                        0.0);
            }
        }
    }

    /** Executes an alternating or twin cross-lash whip strike with brief black goo coating. */
    void performWhipStrike(ServerLevel serverLevel, LivingEntity target) {
        this.comboCounter++;
        boolean crossLash = (this.comboCounter % 3) == 0;
        if (crossLash) {
            this.rightWhipAnimTicks = WHIP_ANIM_DURATION_TICKS;
            this.leftWhipAnimTicks = WHIP_ANIM_DURATION_TICKS;
            serverLevel.broadcastEntityEvent(this, EVENT_CROSS_LASH);
        } else if ((this.comboCounter & 1) == 1) {
            this.rightWhipAnimTicks = WHIP_ANIM_DURATION_TICKS;
            serverLevel.broadcastEntityEvent(this, EVENT_RIGHT_WHIP);
        } else {
            this.leftWhipAnimTicks = WHIP_ANIM_DURATION_TICKS;
            serverLevel.broadcastEntityEvent(this, EVENT_LEFT_WHIP);
        }

        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt) {
            ModEffectsV2.applyBlackGooCoating(target, BRIEF_GOO_COATING_TICKS, 0);
            if (crossLash) {
                target.hurtServer(serverLevel, this.damageSources().mobAttack(this), CROSS_LASH_BONUS_DAMAGE);
                target.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 30, 0), this);
                // Agile sidestep after twin cross-lash
                double side = this.random.nextBoolean() ? 1.0 : -1.0;
                double[] strafe = computeFlankDashVelocity(
                        target.getX() - this.getX(),
                        target.getZ() - this.getZ(),
                        side * (Math.PI * 0.5),
                        0.28);
                this.setDeltaMovement(strafe[0], 0.14, strafe[1]);
            }

            serverLevel.sendParticles(
                    BLACK_LATEX_DUST,
                    target.getX(),
                    target.getY() + target.getBbHeight() * 0.55,
                    target.getZ(),
                    crossLash ? 12 : 7,
                    0.35,
                    0.28,
                    0.35,
                    0.06);
            serverLevel.sendParticles(
                    CRIMSON_RITE_DUST,
                    target.getX(),
                    target.getY() + target.getBbHeight() * 0.60,
                    target.getZ(),
                    crossLash ? 8 : 4,
                    0.30,
                    0.25,
                    0.30,
                    0.05);
        }

        if (LatexSoundThrottle.tryAcquireEntityCooldown(
                this, LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH, 8L)) {
            SoundEvent whipSfx = crossLash ? ModSoundsV2.V3_WHIP_LASH.get() : ModSounds.WHIP_CRACK.get();
            serverLevel.playSound(
                    null,
                    this.getX(),
                    this.getEyeY(),
                    this.getZ(),
                    whipSfx,
                    SoundSource.HOSTILE,
                    crossLash ? 0.80F : 0.76F,
                    0.96F + this.random.nextFloat() * 0.18F);
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (target instanceof LivingEntity living) {
            performWhipStrike(serverLevel, living);
            return true;
        }
        return super.doHurtTarget(serverLevel, target);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_RIGHT_WHIP) {
            this.rightWhipAnimTicks = WHIP_ANIM_DURATION_TICKS;
        } else if (id == EVENT_LEFT_WHIP) {
            this.leftWhipAnimTicks = WHIP_ANIM_DURATION_TICKS;
        } else if (id == EVENT_CROSS_LASH) {
            this.rightWhipAnimTicks = WHIP_ANIM_DURATION_TICKS;
            this.leftWhipAnimTicks = WHIP_ANIM_DURATION_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    public boolean isFrenzied() {
        return this.entityData.get(DATA_FRENZY);
    }

    public float getFrenzyProgress(float partialTick) {
        return Mth.lerp(partialTick, this.prevFrenzyAnim, this.frenzyAnim);
    }

    public float getRightWhipProgress(float partialTick) {
        if (this.rightWhipAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.rightWhipAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) WHIP_ANIM_DURATION_TICKS), 0.0F, 1.0F);
    }

    public float getLeftWhipProgress(float partialTick) {
        if (this.leftWhipAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.leftWhipAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) WHIP_ANIM_DURATION_TICKS), 0.0F, 1.0F);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSounds.LATEX_SQUEAK.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 280;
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
        return ModSoundsV2.VACBED_HISS.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSounds.HEEL_CLICK.get(), 0.26F, 1.02F + this.random.nextFloat() * 0.14F);
    }

    /**
     * Aggressive fast-pursuit whip combat goal with extended 3.4-block whip reach and rapid
     * alternating lash cadence that tightens when frenzied.
     */
    private static final class FlagellantDualWhipGoal extends Goal {
        private final FanaticFlagellantEntity flagellant;
        private int strikeCooldown;
        private int repathTicks;

        private FlagellantDualWhipGoal(FanaticFlagellantEntity flagellant) {
            this.flagellant = flagellant;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.flagellant.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.flagellant.getTarget();
            return target != null && target.isAlive() && this.flagellant.distanceToSqr(target) <= 900.0;
        }

        @Override
        public void start() {
            this.repathTicks = 0;
        }

        @Override
        public void tick() {
            LivingEntity target = this.flagellant.getTarget();
            if (target == null) {
                return;
            }
            this.flagellant.getLookControl().setLookAt(target, 35.0F, 35.0F);

            double speedMult = 1.08 * computeFrenzySpeedMultiplier(
                    this.flagellant.getHealth(), this.flagellant.getMaxHealth());
            if (--this.repathTicks <= 0) {
                this.repathTicks = 6;
                this.flagellant.getNavigation().moveTo(target, speedMult);
            }

            if (this.strikeCooldown > 0) {
                this.strikeCooldown--;
            }

            double distSq = this.flagellant.distanceToSqr(target);
            double reach = WHIP_REACH + target.getBbWidth() * 0.5;
            if (distSq <= reach * reach
                    && this.strikeCooldown <= 0
                    && this.flagellant.getSensing().hasLineOfSight(target)
                    && this.flagellant.level() instanceof ServerLevel serverLevel) {
                this.flagellant.performWhipStrike(serverLevel, target);
                this.strikeCooldown = this.flagellant.isFrenzied() ? 13 : 16;
            }
        }

        @Override
        public void stop() {
            this.flagellant.getNavigation().stop();
        }
    }
}
