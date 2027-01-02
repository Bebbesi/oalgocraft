package com.latexcraft.v2.mob.v3.cave;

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

/**
 * Basalt Burrower ({@code latexcraft:basalt_burrower}): armored 5-segment subterranean
 * wyrm-beetle spawning below {@code Y < 56}, equipped with articulated rotating drill mandibles
 * and glowing magma-pink dorsal vents. Charges targets with a pressurized drill-lunge strike.
 */
public class BasaltBurrowerEntity extends Monster {
    public static final String ENTITY_ID = "basalt_burrower";
    public static final int MAX_CAVE_SPAWN_Y = 56;

    public static final double MAX_HEALTH = 44.0;
    public static final double ARMOR = 8.0;
    public static final double ARMOR_TOUGHNESS = 2.0;
    public static final double MOVEMENT_SPEED = 0.27;
    public static final double ATTACK_DAMAGE = 7.5;
    public static final double FOLLOW_RANGE = 26.0;
    public static final double KNOCKBACK_RESISTANCE = 0.60;

    public static final int DRILL_COOLDOWN_TICKS = 95;
    public static final int DRILL_CHARGE_TICKS = 16;
    public static final int DRILL_LUNGE_ANIM_TICKS = 14;
    public static final int BITE_ANIM_TICKS = 10;
    public static final int MAX_PARTICLE_BURST = 12;

    private static final byte EVENT_BITE = 4;
    private static final byte EVENT_DRILL_LUNGE = 62;
    private static final String TAG_DRILL_COOLDOWN = "DrillCooldown";

    private static final DustParticleOptions MAGMA_PINK_SPARK =
            new DustParticleOptions(0xFF56AA, 0.95F);
    private static final DustParticleOptions BASALT_DUST_PARTICLE =
            new DustParticleOptions(0x2A2C38, 1.05F);

    private static final EntityDataAccessor<Boolean> DATA_DRILLING =
            SynchedEntityData.defineId(BasaltBurrowerEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_DRILL_CHARGE =
            SynchedEntityData.defineId(BasaltBurrowerEntity.class, EntityDataSerializers.FLOAT);

    private int drillCooldownTicks;
    private int lungeAnimTicks;
    private int biteAnimTicks;
    private int lastBurstTick = -10;

    public BasaltBurrowerEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 11;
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
     * Subterranean cavern spawn rule ({@code Y < 56}).
     */
    public static boolean checkCaveSpawnRules(
            EntityType<BasaltBurrowerEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (spawnReason == EntitySpawnReason.NATURAL && pos.getY() >= MAX_CAVE_SPAWN_Y) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_DRILLING, Boolean.FALSE);
        builder.define(DATA_DRILL_CHARGE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new DrillLungeGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.12, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.80));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isDrilling() {
        return this.entityData.get(DATA_DRILLING);
    }

    public void setDrilling(boolean drilling) {
        if (this.entityData.get(DATA_DRILLING) != drilling) {
            this.entityData.set(DATA_DRILLING, drilling);
        }
        if (!drilling) {
            setDrillCharge(0.0F);
        }
    }

    public float getDrillCharge() {
        return Math.clamp(this.entityData.get(DATA_DRILL_CHARGE), 0.0F, 1.0F);
    }

    public void setDrillCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 5.0F) * 0.2F);
        if (Math.abs(this.entityData.get(DATA_DRILL_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_DRILL_CHARGE, quantized);
        }
    }

    public float getLungeProgress(float partialTick) {
        if (this.lungeAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.lungeAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) DRILL_LUNGE_ANIM_TICKS), 0.0F, 1.0F);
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
        if (id == EVENT_BITE) {
            this.biteAnimTicks = BITE_ANIM_TICKS;
        } else if (id == EVENT_DRILL_LUNGE) {
            this.lungeAnimTicks = DRILL_LUNGE_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.lungeAnimTicks > 0) {
            this.lungeAnimTicks--;
        }
        if (this.biteAnimTicks > 0) {
            this.biteAnimTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.drillCooldownTicks > 0) {
                this.drillCooldownTicks--;
            }
        } else {
            spawnVentEmbers();
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.biteAnimTicks = BITE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_BITE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 120, 0);
            if (this.lungeAnimTicks > 0) {
                double dx = living.getX() - this.getX();
                double dz = living.getZ() - this.getZ();
                double horiz = Math.max(0.001, Math.hypot(dx, dz));
                living.push((dx / horiz) * 0.55, 0.25, (dz / horiz) * 0.55);
            }
            this.playSound(ModSoundsV2.JUGGERNAUT_SLAM.get(), 0.72F, 1.25F + this.random.nextFloat() * 0.15F);
        }
        return hurt;
    }

    private void launchDrillLunge(ServerLevel serverLevel, LivingEntity target) {
        this.lungeAnimTicks = DRILL_LUNGE_ANIM_TICKS;
        this.drillCooldownTicks = DRILL_COOLDOWN_TICKS;
        setDrilling(false);
        serverLevel.broadcastEntityEvent(this, EVENT_DRILL_LUNGE);
        this.playSound(ModSoundsV2.JUGGERNAUT_SLAM.get(), 0.90F, 0.95F + this.random.nextFloat() * 0.15F);

        double dx = target.getX() - this.getX();
        double dz = target.getZ() - this.getZ();
        double horiz = Math.max(0.001, Math.hypot(dx, dz));
        this.setDeltaMovement((dx / horiz) * 0.88, 0.22, (dz / horiz) * 0.88);
        this.needsSync = true;

        if (this.tickCount - this.lastBurstTick >= 4
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            this.lastBurstTick = this.tickCount;
            // Capped <= 12 particles per burst for multiplayer TPS safety
            serverLevel.sendParticles(MAGMA_PINK_SPARK, this.getX(), this.getY() + 0.55, this.getZ(), 6, 0.45, 0.25, 0.45, 0.08);
            serverLevel.sendParticles(BASALT_DUST_PARTICLE, this.getX(), this.getY() + 0.25, this.getZ(), 4, 0.55, 0.15, 0.55, 0.06);
            serverLevel.sendParticles(ParticleTypes.ASH, this.getX(), this.getY() + 0.45, this.getZ(), 2, 0.4, 0.2, 0.4, 0.04);
        }
    }

    private void spawnVentEmbers() {
        boolean revving = isDrilling() || this.lungeAnimTicks > 0;
        int interval = revving ? 3 : 12;
        if ((this.tickCount % interval) == 0) {
            double ox = (this.random.nextDouble() - 0.5) * 0.7;
            double oz = (this.random.nextDouble() - 0.5) * 0.9;
            this.level().addParticle(
                    revving ? MAGMA_PINK_SPARK : BASALT_DUST_PARTICLE,
                    this.getX() + ox,
                    this.getY() + 0.55,
                    this.getZ() + oz,
                    0.0,
                    revving ? 0.04 : 0.015,
                    0.0
            );
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_DRILL_COOLDOWN, this.drillCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.drillCooldownTicks = Math.clamp(input.getIntOr(TAG_DRILL_COOLDOWN, 0), 0, DRILL_COOLDOWN_TICKS * 2);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.JUGGERNAUT_IDLE.get();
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
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.24F, 0.76F + this.random.nextFloat() * 0.14F);
    }

    private static final class DrillLungeGoal extends Goal {
        private static final double MIN_DIST_SQ = 9.0;
        private static final double MAX_DIST_SQ = 121.0;

        private final BasaltBurrowerEntity burrower;
        private int chargeRemaining;

        private DrillLungeGoal(BasaltBurrowerEntity burrower) {
            this.burrower = burrower;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.JUMP, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.burrower.tickCount & 3) != 0 || this.burrower.drillCooldownTicks > 0 || !this.burrower.onGround()) {
                return false;
            }
            LivingEntity target = this.burrower.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.burrower.distanceToSqr(target);
            return distSq >= MIN_DIST_SQ && distSq <= MAX_DIST_SQ && this.burrower.hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.burrower.getTarget();
            return this.chargeRemaining > 0 && target != null && target.isAlive()
                    && this.burrower.distanceToSqr(target) <= MAX_DIST_SQ * 1.4;
        }

        @Override
        public void start() {
            this.chargeRemaining = DRILL_CHARGE_TICKS;
            this.burrower.getNavigation().stop();
            this.burrower.setDrilling(true);
        }

        @Override
        public void stop() {
            this.chargeRemaining = 0;
            this.burrower.setDrilling(false);
        }

        @Override
        public void tick() {
            LivingEntity target = this.burrower.getTarget();
            if (target != null) {
                this.burrower.getLookControl().setLookAt(target, 35.0F, 30.0F);
            }
            this.chargeRemaining--;
            float progress = 1.0F - (float) this.chargeRemaining / (float) DRILL_CHARGE_TICKS;
            this.burrower.setDrillCharge(progress);
            if (this.chargeRemaining <= 0 && target != null && this.burrower.level() instanceof ServerLevel serverLevel) {
                this.burrower.launchDrillLunge(serverLevel, target);
            }
        }
    }
}
