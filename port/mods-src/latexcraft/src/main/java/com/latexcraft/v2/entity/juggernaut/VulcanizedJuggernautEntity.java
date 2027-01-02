package com.latexcraft.v2.entity.juggernaut;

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
import net.minecraft.world.phys.Vec3;

/**
 * Heavy rubber-steel biomechanical predator ({@code latexcraft:vulcanized_juggernaut}).
 *
 * <p>Towering industrial brute fitted with twin pressurized latex back-tanks and pile-driver
 * vulcanized gauntlets. Delivers punishing knockback haymakers and telegraphed seismic ground-slam
 * AoE shockwaves that splatter targets in thick black goo and slowness, entering an overpressurized
 * steam-venting state below 50% health. All SFX route directly through {@link ModSoundsV2}.
 */
public class VulcanizedJuggernautEntity extends Monster {

    public static final double MAX_HEALTH = 95.0;
    public static final double ARMOR = 12.0;
    public static final double ARMOR_TOUGHNESS = 4.0;
    public static final double KNOCKBACK_RESISTANCE = 0.85;
    public static final double MOVEMENT_SPEED = 0.22;
    public static final double ATTACK_DAMAGE = 12.0;
    public static final double ATTACK_KNOCKBACK = 1.6;
    public static final double FOLLOW_RANGE = 28.0;

    public static final int SLAM_TOTAL_TICKS = 24;
    public static final int SLAM_IMPACT_TICK = 10;
    public static final int POST_SLAM_RECOVERY_TICKS = 16;
    public static final int MELEE_SWING_TICKS = 14;
    public static final double SLAM_RADIUS = 4.8;
    public static final float SLAM_BASE_DAMAGE = 11.0F;

    private static final EntityDataAccessor<Integer> DATA_SLAM_TIMER =
            SynchedEntityData.defineId(VulcanizedJuggernautEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_SWING_TIMER =
            SynchedEntityData.defineId(VulcanizedJuggernautEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Boolean> DATA_PRESSURE_VENTING =
            SynchedEntityData.defineId(VulcanizedJuggernautEntity.class, EntityDataSerializers.BOOLEAN);

    private static final DustParticleOptions BLACK_LATEX_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.35F);
    private static final DustParticleOptions VIOLET_PRESSURE_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_LIQUID_GOO_RGB, 1.15F);
    private static final DustParticleOptions EMBER_VENT_DUST =
            new DustParticleOptions(0xF0489A, 0.95F);

    private int postSlamRecoveryTicks;

    public VulcanizedJuggernautEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 22;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.ATTACK_KNOCKBACK, ATTACK_KNOCKBACK)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.1);
    }

    public static boolean checkJuggernautSpawnRules(
            EntityType<VulcanizedJuggernautEntity> entityType,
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
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_SLAM_TIMER, 0);
        builder.define(DATA_SWING_TIMER, 0);
        builder.define(DATA_PRESSURE_VENTING, false);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new JuggernautGroundSlamGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.05, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.72));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientTankParticles();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);

        int slam = this.entityData.get(DATA_SLAM_TIMER);
        if (slam > 0) {
            slam--;
            setSlamTimer(slam);
            if (slam > SLAM_IMPACT_TICK && (slam % 3 == 0)) {
                spawnSlamTelegraphParticles(serverLevel, slam);
            } else if (slam == SLAM_IMPACT_TICK) {
                executeGroundSlamImpact(serverLevel);
                this.postSlamRecoveryTicks = POST_SLAM_RECOVERY_TICKS;
            }
        }
        if (this.postSlamRecoveryTicks > 0) {
            this.postSlamRecoveryTicks--;
        }

        int swing = this.entityData.get(DATA_SWING_TIMER);
        if (swing > 0) {
            setSwingTimer(swing - 1);
        }

        boolean overpressurized = this.getHealth() <= this.getMaxHealth() * 0.5F;
        boolean venting = overpressurized || slam > SLAM_IMPACT_TICK;
        setPressureVenting(venting);
    }

    private void setSlamTimer(int ticks) {
        int clamped = Math.max(0, ticks);
        if (this.entityData.get(DATA_SLAM_TIMER) != clamped) {
            this.entityData.set(DATA_SLAM_TIMER, clamped);
        }
    }

    private void setSwingTimer(int ticks) {
        int clamped = Math.max(0, ticks);
        if (this.entityData.get(DATA_SWING_TIMER) != clamped) {
            this.entityData.set(DATA_SWING_TIMER, clamped);
        }
    }

    private void setPressureVenting(boolean venting) {
        if (this.entityData.get(DATA_PRESSURE_VENTING) != venting) {
            this.entityData.set(DATA_PRESSURE_VENTING, venting);
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt("PostSlamRecoveryTicks", Math.max(0, this.postSlamRecoveryTicks));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.postSlamRecoveryTicks = Math.clamp(
                input.getIntOr("PostSlamRecoveryTicks", 0), 0, POST_SLAM_RECOVERY_TICKS);
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        // Fair recovery window: never combo an instant melee punch during or right after a slam
        if (this.getSlamTimerTicks() > 0 || this.postSlamRecoveryTicks > 6) {
            return false;
        }
        setSwingTimer(MELEE_SWING_TICKS);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 150, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 40, 0), this);

            Vec3 pushDir = living.position().subtract(this.position());
            double hDist = Math.max(0.35, pushDir.horizontalDistance());
            living.push(pushDir.x / hDist * 0.85, 0.36, pushDir.z / hDist * 0.85);

            serverLevel.playSound(
                    null,
                    this.getX(),
                    this.getY() + 1.2,
                    this.getZ(),
                    ModSoundsV2.TANK_SPLASH_BLACK.get(),
                    SoundSource.HOSTILE,
                    0.85F,
                    0.78F + this.random.nextFloat() * 0.14F);
            serverLevel.sendParticles(
                    BLACK_LATEX_DUST,
                    living.getX(),
                    living.getY() + living.getBbHeight() * 0.55,
                    living.getZ(),
                    12,
                    0.35,
                    0.3,
                    0.35,
                    0.07);
        }
        return hurt;
    }

    private void beginGroundSlam(ServerLevel serverLevel) {
        setSlamTimer(SLAM_TOTAL_TICKS);
        setPressureVenting(true);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY() + 1.9,
                this.getZ(),
                ModSoundsV2.VACBED_HISS.get(),
                SoundSource.HOSTILE,
                0.79F,
                0.72F);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY() + 1.8,
                this.getZ(),
                ModSoundsV2.JUGGERNAUT_IDLE.get(),
                SoundSource.HOSTILE,
                0.78F,
                0.78F);
        serverLevel.sendParticles(
                ParticleTypes.CAMPFIRE_COSY_SMOKE,
                this.getX(),
                this.getY() + 2.35,
                this.getZ(),
                12,
                0.55,
                0.28,
                0.55,
                0.04);
    }

    /** Emits rising pressure steam and a contracting ground warning ring during slam wind-up. */
    private void spawnSlamTelegraphParticles(ServerLevel serverLevel, int remainingTicks) {
        if (!serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            return;
        }
        float windupFrac = Math.clamp(
                (float) (SLAM_TOTAL_TICKS - remainingTicks) / (float) (SLAM_TOTAL_TICKS - SLAM_IMPACT_TICK),
                0.0F, 1.0F);
        double ringRadius = 1.4 + (SLAM_RADIUS - 1.4) * windupFrac;
        int pts = 12;
        for (int i = 0; i < pts; i++) {
            double angle = (Math.PI * 2.0 * i) / pts + windupFrac * 0.8;
            double rx = this.getX() + Math.cos(angle) * ringRadius;
            double rz = this.getZ() + Math.sin(angle) * ringRadius;
            serverLevel.sendParticles(EMBER_VENT_DUST, rx, this.getY() + 0.12, rz, 1, 0.08, 0.04, 0.08, 0.02);
        }
        serverLevel.sendParticles(
                ParticleTypes.SMOKE,
                this.getX(),
                this.getY() + 2.45,
                this.getZ(),
                4,
                0.45,
                0.15,
                0.45,
                0.05);
    }

    private void executeGroundSlamImpact(ServerLevel serverLevel) {
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY(),
                this.getZ(),
                ModSoundsV2.JUGGERNAUT_SLAM.get(),
                SoundSource.HOSTILE,
                0.91F,
                0.80F + this.random.nextFloat() * 0.14F);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY(),
                this.getZ(),
                ModSoundsV2.GRATE_CLANK.get(),
                SoundSource.HOSTILE,
                0.82F,
                0.56F);

        // Inner seismic blast + dual expanding radial shockwave rings
        if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            serverLevel.sendParticles(ParticleTypes.EXPLOSION, this.getX(), this.getY() + 0.3, this.getZ(), 2, 0.6, 0.2, 0.6, 0.0);
            int ringCount = 28;
            for (int i = 0; i < ringCount; i++) {
                double angle = (Math.PI * 2.0 * i) / ringCount;
                double rxInner = this.getX() + Math.cos(angle) * (SLAM_RADIUS * 0.45);
                double rzInner = this.getZ() + Math.sin(angle) * (SLAM_RADIUS * 0.45);
                double rxOuter = this.getX() + Math.cos(angle) * (SLAM_RADIUS * 0.85);
                double rzOuter = this.getZ() + Math.sin(angle) * (SLAM_RADIUS * 0.85);
                serverLevel.sendParticles(BLACK_LATEX_DUST, rxOuter, this.getY() + 0.35, rzOuter, 3, 0.24, 0.2, 0.24, 0.09);
                serverLevel.sendParticles(VIOLET_PRESSURE_DUST, rxInner, this.getY() + 0.6, rzInner, 2, 0.2, 0.22, 0.2, 0.07);
                if ((i & 1) == 0) {
                    serverLevel.sendParticles(EMBER_VENT_DUST, rxOuter, this.getY() + 0.25, rzOuter, 1, 0.12, 0.15, 0.12, 0.05);
                    serverLevel.sendParticles(ParticleTypes.CRIT, rxInner, this.getY() + 0.45, rzInner, 2, 0.15, 0.25, 0.15, 0.16);
                }
            }
        }

        AABB impactBox = this.getBoundingBox().inflate(SLAM_RADIUS, 2.2, SLAM_RADIUS);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, impactBox)) {
            if (!isSlamVictim(victim)) {
                continue;
            }
            double dist = Math.sqrt(this.distanceToSqr(victim));
            if (dist > SLAM_RADIUS + 0.6) {
                continue;
            }
            float falloff = Math.clamp(1.0F - (float) (dist / (SLAM_RADIUS + 0.6)) * 0.55F, 0.45F, 1.0F);
            float damage = SLAM_BASE_DAMAGE * falloff;
            if (victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), damage)) {
                ModEffectsV2.applyBlackGooCoating(victim, 180, 1);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 1), this);
                Vec3 away = victim.position().subtract(this.position());
                double hDist = Math.max(0.4, away.horizontalDistance());
                victim.push(away.x / hDist * 1.35 * falloff, 0.48, away.z / hDist * 1.35 * falloff);
            }
        }
    }

    private boolean isSlamVictim(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        if (candidate instanceof VulcanizedJuggernautEntity) {
            return false;
        }
        return !(candidate instanceof Player player && player.isCreative());
    }

    private void spawnClientTankParticles() {
        boolean venting = isPressureVenting();
        if (venting && this.random.nextInt(2) == 0) {
            double yawRad = Math.toRadians(this.yBodyRot);
            double backX = Math.sin(yawRad) * 0.55;
            double backZ = -Math.cos(yawRad) * 0.55;
            double side = this.random.nextBoolean() ? 0.32 : -0.32;
            double px = this.getX() + backX + Math.cos(yawRad) * side;
            double py = this.getY() + 2.32;
            double pz = this.getZ() + backZ + Math.sin(yawRad) * side;
            this.level().addParticle(EMBER_VENT_DUST, px, py, pz, 0.0, 0.055, 0.0);
            if (this.random.nextInt(3) == 0) {
                this.level().addParticle(ParticleTypes.SMOKE, px, py + 0.08, pz, 0.0, 0.04, 0.0);
            }
        } else if (this.random.nextInt(10) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 1.1;
            double py = this.getY() + 0.5 + this.random.nextDouble() * 1.6;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 1.1;
            this.level().addParticle(BLACK_LATEX_DUST, px, py, pz, 0.0, -0.025, 0.0);
        }
    }

    public int getSlamTimerTicks() {
        return Math.max(0, this.entityData.get(DATA_SLAM_TIMER));
    }

    /** Normalized slam cycle progress in {@code [0, 1]} ({@code 0} when idle). */
    public float getSlamProgress(float partialTick) {
        int ticks = getSlamTimerTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SLAM_TOTAL_TICKS), 0.0F, 1.0F);
    }

    /** Normalized haymaker punch swing progress in {@code [0, 1]}. */
    public float getMeleeSwingProgress(float partialTick) {
        int ticks = Math.max(0, this.entityData.get(DATA_SWING_TIMER));
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) MELEE_SWING_TICKS), 0.0F, 1.0F);
    }

    public boolean isPressureVenting() {
        return this.entityData.get(DATA_PRESSURE_VENTING);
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
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.72F, 0.58F + this.random.nextFloat() * 0.1F);
    }

    /**
     * Seismic ground-slam attack goal: winds up overhead, vents tank pressure, and smashes both
     * gauntlets down for radial black-goo AoE shockwave damage.
     */
    private static final class JuggernautGroundSlamGoal extends Goal {
        private static final double TRIGGER_DIST_SQ = 30.25; // 5.5 blocks
        private static final int NORMAL_COOLDOWN = 95;
        private static final int ENRAGED_COOLDOWN = 65;

        private final VulcanizedJuggernautEntity mob;
        private int cooldownTicks = 35;

        private JuggernautGroundSlamGoal(VulcanizedJuggernautEntity mob) {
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
                this.mob.beginGroundSlam(serverLevel);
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
            this.cooldownTicks = (enraged ? ENRAGED_COOLDOWN : NORMAL_COOLDOWN)
                    + this.mob.getRandom().nextInt(25);
        }
    }
}
