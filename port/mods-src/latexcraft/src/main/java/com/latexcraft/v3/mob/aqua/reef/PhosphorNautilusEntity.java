package com.latexcraft.v3.mob.aqua.reef;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.control.SmoothSwimmingLookControl;
import net.minecraft.world.entity.ai.control.SmoothSwimmingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.ai.navigation.WaterBoundPathNavigation;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.phys.Vec3;

/**
 * Phosphor Nautilus ({@code latexcraft:v3_phosphor_nautilus}): armored spiral-shell cephalopod
 * ({@code 20 HP}, {@code 8} armor, neutral) with bioluminescent phosphor tentacle tips.
 *
 * <p>Drifts calmly along coral reefs, sunken resin atolls, and opalescent latex lagoons via
 * rhythmic siphon jet pulses; when provoked, charges a luminescent phosphor jet-ram and lashes
 * attackers with its glowing tentacles.
 */
public final class PhosphorNautilusEntity extends PathfinderMob {

    public static final String ENTITY_ID = "v3_phosphor_nautilus";

    public static final double MAX_HEALTH = 20.0;
    public static final double ARMOR = 8.0;
    public static final double MOVEMENT_SPEED = 0.25;
    public static final double ATTACK_DAMAGE = 4.5;
    public static final double FOLLOW_RANGE = 18.0;
    public static final double KNOCKBACK_RESISTANCE = 0.45;

    public static final int AMBIENT_SOUND_INTERVAL_TICKS = 300;
    public static final float SOUND_VOLUME = 0.52F;
    public static final int STRIKE_ANIM_TICKS = 12;
    private static final byte EVENT_TENTACLE_STRIKE = 4;

    private static final DustParticleOptions PHOSPHOR_MINT_MOTE =
            new DustParticleOptions(0x42F0BE, 0.68F);
    private static final DustParticleOptions PHOSPHOR_CYAN_MOTE =
            new DustParticleOptions(0x6EE0FA, 0.62F);

    private static final EntityDataAccessor<Float> DATA_JET_PULSE =
            SynchedEntityData.defineId(PhosphorNautilusEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_PROVOKED =
            SynchedEntityData.defineId(PhosphorNautilusEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(PhosphorNautilusEntity.class, EntityDataSerializers.BOOLEAN);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int provokedTicks;
    private int strikeAnimTicks;

    public PhosphorNautilusEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 5;
        this.moveControl = new SmoothSwimmingMoveControl<>(this, 65, 10, 0.03F, 0.10F, true);
        this.lookControl = new SmoothSwimmingLookControl(this, 10);
        this.setPathfindingMalus(PathType.WATER, 0.0F);
        this.setPathfindingMalus(PathType.WATER_BORDER, 0.0F);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        return new WaterBoundPathNavigation(this, level);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_JET_PULSE, 0.0F);
        builder.define(DATA_PROVOKED, Boolean.FALSE);
        builder.define(DATA_IN_LIQUID, Boolean.TRUE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new NautilusRetaliateJetGoal(this));
        this.goalSelector.addGoal(2, new NautilusReefDriftGoal(this));
        this.goalSelector.addGoal(4, new LookAtPlayerGoal(this, Player.class, 12.0F));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this).setAlertOthers());
    }

    @Override
    public boolean canBreatheUnderFluid(Fluid fluid) {
        return AquaReefFluidHelper.isSwimmableFluid(fluid);
    }

    @Override
    public boolean shouldTakeDrowningDamage() {
        return false;
    }

    @Override
    protected int decreaseAirSupply(int currentSupply) {
        return currentSupply;
    }

    @Override
    public boolean isPushedByFluid(Fluid fluid) {
        return false;
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Armored pelagic cephalopod
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isInAnyLiquid() {
        return AquaReefFluidHelper.isEntityInSwimmableLiquid(this, this.probePos);
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getJetPulse() {
        return Math.clamp(this.entityData.get(DATA_JET_PULSE), 0.0F, 1.0F);
    }

    public void setJetPulse(float pulse) {
        float quantized = AquaReefFluidHelper.quantizeUnit(pulse, 4);
        if (Math.abs(this.entityData.get(DATA_JET_PULSE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_JET_PULSE, quantized);
        }
    }

    public boolean isProvoked() {
        return this.entityData.get(DATA_PROVOKED);
    }

    private void setProvoked(boolean provoked) {
        if (this.entityData.get(DATA_PROVOKED) != provoked) {
            this.entityData.set(DATA_PROVOKED, provoked);
        }
    }

    private void setSyncedInLiquid(boolean inLiquid) {
        if (this.entityData.get(DATA_IN_LIQUID) != inLiquid) {
            this.entityData.set(DATA_IN_LIQUID, inLiquid);
        }
    }

    public float getStrikeProgress(float partialTick) {
        if (this.strikeAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.strikeAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) STRIKE_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_TENTACLE_STRIKE) {
            this.strikeAnimTicks = STRIKE_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt) {
            if (source.getEntity() instanceof LivingEntity attacker) {
                if (!(attacker instanceof Player p && (p.isCreative() || p.isSpectator()))) {
                    this.provokedTicks = 240;
                    setProvoked(true);
                    this.setTarget(attacker);
                }
            }
            setJetPulse(1.0F);
            if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 42.0)) {
                serverLevel.sendParticles(
                        PHOSPHOR_MINT_MOTE,
                        this.getX(),
                        this.getY() + 0.35,
                        this.getZ(),
                        6,
                        0.28,
                        0.22,
                        0.28,
                        0.04);
            }
        }
        return hurt;
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.strikeAnimTicks = STRIKE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_TENTACLE_STRIKE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            living.addEffect(new MobEffectInstance(MobEffects.GLOWING, 60, 0), this);
            if (serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 40.0)) {
                serverLevel.sendParticles(
                        PHOSPHOR_CYAN_MOTE,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.5,
                        living.getZ(),
                        5,
                        0.24,
                        0.24,
                        0.24,
                        0.04);
            }
            if (LatexSoundThrottle.tryAcquireEntityCooldown(
                    this,
                    LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                    LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
                this.playSound(ModSoundsV2.TANK_SPLASH_WHITE.get(), 0.55F, 1.18F + this.random.nextFloat() * 0.12F);
            }
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.strikeAnimTicks > 0) {
            this.strikeAnimTicks--;
        }
        if (this.level().isClientSide()) {
            boolean inLiquid = isSyncedInLiquid();
            int interval = isProvoked() ? 4 : 11;
            if (inLiquid && (this.tickCount % interval) == 0) {
                this.level().addParticle(
                        (this.tickCount & 1) == 0 ? PHOSPHOR_MINT_MOTE : PHOSPHOR_CYAN_MOTE,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.45,
                        this.getY() + 0.30,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.45,
                        0.0,
                        0.024,
                        0.0);
            }
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);
        boolean inLiquid = isInAnyLiquid();
        setSyncedInLiquid(inLiquid);

        if (this.provokedTicks > 0) {
            this.provokedTicks--;
            LivingEntity target = this.getTarget();
            if (this.provokedTicks == 0 || target == null || !target.isAlive()
                    || this.distanceToSqr(target) > 20.0 * 20.0) {
                this.provokedTicks = 0;
                this.setTarget(null);
                setProvoked(false);
            }
        } else if (this.getTarget() != null) {
            setProvoked(true);
            this.provokedTicks = 200;
        }

        if (inLiquid) {
            this.setAirSupply(this.getMaxAirSupply());
            this.setNoGravity(true);
            Vec3 vel = this.getDeltaMovement();
            double vx = vel.x * 0.91;
            double vy = vel.y * 0.88;
            double vz = vel.z * 0.91;
            this.probePos.set(Mth.floor(this.getX()), Mth.floor(this.getY() + 0.95), Mth.floor(this.getZ()));
            if (serverLevel.isLoaded(this.probePos)
                    && !AquaReefFluidHelper.isSwimmableFluid(serverLevel.getFluidState(this.probePos))
                    && vy > 0.01) {
                vy = -0.04;
            }
            this.setDeltaMovement(vx, vy, vz);
        } else {
            this.setNoGravity(false);
        }
    }

    private void steerFluidVelocity(double desiredX, double desiredY, double desiredZ, double blend) {
        Vec3 cur = this.getDeltaMovement();
        double nx = Mth.lerp(blend, cur.x, desiredX);
        double ny = Mth.lerp(blend, cur.y, desiredY);
        double nz = Mth.lerp(blend, cur.z, desiredZ);
        this.setDeltaMovement(nx, ny, nz);
        if (nx * nx + nz * nz > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(nz, nx) * (180.0 / Math.PI)) - 90.0F;
            float stepped = AquaReefFluidHelper.stepYawTowards(this.getYRot(), targetYaw, 12.0F);
            this.setYRot(stepped);
            this.yBodyRot = stepped;
            this.yHeadRot = stepped;
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V3_CORAL_CHIME.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return AMBIENT_SOUND_INTERVAL_TICKS;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.TANK_SPLASH_WHITE.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    @Override
    protected float getSoundVolume() {
        return SOUND_VOLUME;
    }

    /** Defensive retaliatory siphon-jet lunge when provoked. */
    private static final class NautilusRetaliateJetGoal extends Goal {
        private final PhosphorNautilusEntity mob;
        private int attackCooldown;
        private int pulseTimer;

        private NautilusRetaliateJetGoal(PhosphorNautilusEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.mob.getTarget();
            return target != null && target.isAlive() && this.mob.isProvoked();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.mob.getTarget();
            return target != null
                    && target.isAlive()
                    && this.mob.isProvoked()
                    && this.mob.distanceToSqr(target) <= 20.0 * 20.0;
        }

        @Override
        public void start() {
            this.attackCooldown = 8;
            this.pulseTimer = 0;
        }

        @Override
        public void stop() {
            this.mob.setJetPulse(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.mob.getTarget();
            if (target == null) {
                return;
            }
            if (this.attackCooldown > 0) {
                this.attackCooldown--;
            }
            this.pulseTimer = (this.pulseTimer + 1) % 24;
            float pulse = this.pulseTimer < 10 ? Mth.sin((this.pulseTimer / 10.0F) * Mth.PI) : 0.25F;
            this.mob.setJetPulse(pulse);

            this.mob.getLookControl().setLookAt(target, 24.0F, 24.0F);
            double dx = target.getX() - this.mob.getX();
            double dy = (target.getY() + target.getBbHeight() * 0.45) - this.mob.getY();
            double dz = target.getZ() - this.mob.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;

            if (distSq > 0.01) {
                double speed = this.mob.isInAnyLiquid() ? (0.17 + pulse * 0.12) : 0.09;
                double invLen = speed / Math.sqrt(distSq);
                double desiredY = this.mob.isInAnyLiquid() ? dy * invLen : this.mob.getDeltaMovement().y;
                this.mob.steerFluidVelocity(dx * invLen, desiredY, dz * invLen, 0.20);
            }

            if (this.attackCooldown <= 0 && distSq <= 3.6 && this.mob.level() instanceof ServerLevel sl) {
                this.mob.doHurtTarget(sl, target);
                this.attackCooldown = 28;
            }
        }
    }

    /** Calm siphon-jet reef drift across water and liquid-latex lagoons. */
    private static final class NautilusReefDriftGoal extends Goal {
        private final PhosphorNautilusEntity mob;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;
        private int pulseTimer;

        private NautilusReefDriftGoal(PhosphorNautilusEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return !this.mob.isProvoked() && this.mob.isInAnyLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return !this.mob.isProvoked() && this.mob.isInAnyLiquid();
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            this.pulseTimer = (this.pulseTimer + 1) % 34;
            float pulse = this.pulseTimer < 11 ? Mth.sin((this.pulseTimer / 11.0F) * Mth.PI) : 0.0F;
            this.mob.setJetPulse(pulse);

            double dx = this.waypointX - this.mob.getX();
            double dy = this.waypointY - this.mob.getY();
            double dz = this.waypointZ - this.mob.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;

            if (!this.hasWaypoint || this.retargetTicks <= 0 || distSq < 1.8 || this.mob.horizontalCollision) {
                pickWaypoint();
                dx = this.waypointX - this.mob.getX();
                dy = this.waypointY - this.mob.getY();
                dz = this.waypointZ - this.mob.getZ();
                distSq = dx * dx + dy * dy + dz * dz;
            }
            if (distSq > 0.01) {
                double speed = 0.085 + pulse * 0.095;
                double invLen = speed / Math.sqrt(distSq);
                this.mob.steerFluidVelocity(dx * invLen, dy * invLen, dz * invLen, 0.14);
            }
        }

        private void pickWaypoint() {
            Level lvl = this.mob.level();
            RandomSource rnd = this.mob.getRandom();
            for (int attempt = 0; attempt < 10; attempt++) {
                double ang = rnd.nextDouble() * Mth.TWO_PI;
                double rad = 2.5 + rnd.nextDouble() * 5.5;
                double cx = this.mob.getX() + Math.cos(ang) * rad;
                double cy = this.mob.getY() + (rnd.nextDouble() - 0.5) * 2.6;
                double cz = this.mob.getZ() + Math.sin(ang) * rad;
                if (AquaReefFluidHelper.isLoadedSwimmableCoordinate(lvl, cx, cy, cz, this.mob.probePos)) {
                    this.waypointX = cx;
                    this.waypointY = cy;
                    this.waypointZ = cz;
                    this.hasWaypoint = true;
                    this.retargetTicks = 50 + rnd.nextInt(45);
                    return;
                }
            }
            this.waypointX = this.mob.getX();
            this.waypointY = this.mob.getY() - 0.25;
            this.waypointZ = this.mob.getZ();
            this.hasWaypoint = true;
            this.retargetTicks = 35;
        }
    }
}
