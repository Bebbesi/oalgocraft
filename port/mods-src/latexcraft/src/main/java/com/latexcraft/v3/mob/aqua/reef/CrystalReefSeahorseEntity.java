package com.latexcraft.v3.mob.aqua.reef;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import java.util.List;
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
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.control.SmoothSwimmingLookControl;
import net.minecraft.world.entity.ai.control.SmoothSwimmingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.ai.navigation.WaterBoundPathNavigation;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Crystal Reef Seahorse ({@code latexcraft:v3_crystal_reef_seahorse}): delicate crystalline
 * leafy seahorse ({@code 12 HP}, peaceful) with a glowing dorsal crest that schools gently through
 * water, liquid latex, and liquid goo across bioluminescent reefs, sunken atolls, and opalescent
 * lagoons.
 *
 * <p>Strictly dedicated-server safe and zero-GC in tick/AI/spawn hot paths.
 */
public final class CrystalReefSeahorseEntity extends PathfinderMob {

    public static final String ENTITY_ID = "v3_crystal_reef_seahorse";

    public static final double MAX_HEALTH = 12.0;
    public static final double ARMOR = 2.0;
    public static final double MOVEMENT_SPEED = 0.24;
    public static final double FOLLOW_RANGE = 16.0;

    public static final int AMBIENT_SOUND_INTERVAL_TICKS = 280;
    public static final float SOUND_VOLUME = 0.48F;

    private static final DustParticleOptions SILICONE_CYAN_MOTE =
            new DustParticleOptions(0x64F0FA, 0.58F);
    private static final DustParticleOptions CRYSTAL_PEARL_MOTE =
            new DustParticleOptions(0xC8F4FF, 0.48F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(CrystalReefSeahorseEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_CREST_GLOW =
            SynchedEntityData.defineId(CrystalReefSeahorseEntity.class, EntityDataSerializers.FLOAT);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int panicTicks;
    private double panicDirX;
    private double panicDirY;
    private double panicDirZ;
    private int dryHopTicks;

    public CrystalReefSeahorseEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 3;
        this.moveControl = new SmoothSwimmingMoveControl<>(this, 70, 12, 0.03F, 0.12F, true);
        this.lookControl = new SmoothSwimmingLookControl(this, 12);
        this.setPathfindingMalus(PathType.WATER, 0.0F);
        this.setPathfindingMalus(PathType.WATER_BORDER, 0.0F);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        return new WaterBoundPathNavigation(this, level);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_IN_LIQUID, Boolean.TRUE);
        builder.define(DATA_CREST_GLOW, 0.25F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new SeahorsePanicDartGoal(this));
        this.goalSelector.addGoal(2, new SeahorseReefSchoolingGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 10.0F));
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
        // Buoyant aquatic seahorse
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

    public float getCrestGlow() {
        return Math.clamp(this.entityData.get(DATA_CREST_GLOW), 0.0F, 1.0F);
    }

    private void setSyncedInLiquid(boolean inLiquid) {
        if (this.entityData.get(DATA_IN_LIQUID) != inLiquid) {
            this.entityData.set(DATA_IN_LIQUID, inLiquid);
        }
    }

    private void setCrestGlow(float glow) {
        float quantized = AquaReefFluidHelper.quantizeUnit(glow, 4);
        if (Math.abs(this.entityData.get(DATA_CREST_GLOW) - quantized) >= 0.01F) {
            this.entityData.set(DATA_CREST_GLOW, quantized);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt) {
            this.panicTicks = 56;
            setCrestGlow(1.0F);
            Entity attacker = source.getEntity();
            double dx = attacker != null ? this.getX() - attacker.getX() : (this.random.nextDouble() - 0.5);
            double dy = attacker != null ? (this.getY() - attacker.getY()) * 0.4 + 0.15 : 0.15;
            double dz = attacker != null ? this.getZ() - attacker.getZ() : (this.random.nextDouble() - 0.5);
            double len = Math.sqrt(dx * dx + dy * dy + dz * dz);
            if (len > 1.0E-4) {
                this.panicDirX = dx / len;
                this.panicDirY = Math.clamp(dy / len, -0.35, 0.35);
                this.panicDirZ = dz / len;
            } else {
                double ang = this.random.nextDouble() * Mth.TWO_PI;
                this.panicDirX = Math.cos(ang);
                this.panicDirY = 0.10;
                this.panicDirZ = Math.sin(ang);
            }
            if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 40.0)) {
                serverLevel.sendParticles(
                        SILICONE_CYAN_MOTE,
                        this.getX(),
                        this.getY() + 0.5,
                        this.getZ(),
                        6,
                        0.22,
                        0.24,
                        0.22,
                        0.04);
            }
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            if (isSyncedInLiquid() && (this.tickCount % 12) == 0) {
                this.level().addParticle(
                        (this.tickCount & 12) == 0 ? SILICONE_CYAN_MOTE : CRYSTAL_PEARL_MOTE,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.32,
                        this.getY() + 0.55 + this.random.nextDouble() * 0.22,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.32,
                        0.0,
                        0.022,
                        0.0);
            }
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);
        boolean inLiquid = isInAnyLiquid();
        setSyncedInLiquid(inLiquid);

        if (inLiquid) {
            this.setAirSupply(this.getMaxAirSupply());
            this.setNoGravity(true);
            this.dryHopTicks = 0;

            Vec3 vel = this.getDeltaMovement();
            double vx = vel.x * 0.91;
            double vy = vel.y * 0.88;
            double vz = vel.z * 0.91;

            // Keep delicately submerged beneath surface air boundary
            this.probePos.set(Mth.floor(this.getX()), Mth.floor(this.getY() + 0.95), Mth.floor(this.getZ()));
            if (serverLevel.isLoaded(this.probePos)
                    && !AquaReefFluidHelper.isSwimmableFluid(serverLevel.getFluidState(this.probePos))
                    && vy > 0.01) {
                vy = -0.04;
            }
            this.setDeltaMovement(vx, vy, vz);
        } else {
            this.setNoGravity(false);
            this.dryHopTicks++;
            if (this.onGround() && (this.dryHopTicks % 18) == 0) {
                double ang = this.random.nextDouble() * Mth.TWO_PI;
                this.setDeltaMovement(Math.cos(ang) * 0.14, 0.22, Math.sin(ang) * 0.14);
            }
        }

        if (this.panicTicks > 0) {
            this.panicTicks--;
            setCrestGlow(this.panicTicks > 0 ? 1.0F : 0.25F);
        } else {
            setCrestGlow(0.25F);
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
            float stepped = AquaReefFluidHelper.stepYawTowards(this.getYRot(), targetYaw, 14.0F);
            this.setYRot(stepped);
            this.yBodyRot = stepped;
            this.yHeadRot = stepped;
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V6_SEAHORSE_CHIME.get();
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
        return ModSoundsV2.DIM_CRYSTAL_CHIME.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V3_CORAL_CHIME.get();
    }

    @Override
    protected float getSoundVolume() {
        return SOUND_VOLUME;
    }

    /** Rapid crystalline dart away from danger through water or liquid latex. */
    private static final class SeahorsePanicDartGoal extends Goal {
        private final CrystalReefSeahorseEntity mob;

        private SeahorsePanicDartGoal(CrystalReefSeahorseEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.mob.panicTicks > 0 && this.mob.isInAnyLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return this.mob.panicTicks > 0 && this.mob.isInAnyLiquid();
        }

        @Override
        public void tick() {
            double speed = 0.28;
            this.mob.steerFluidVelocity(
                    this.mob.panicDirX * speed,
                    this.mob.panicDirY * speed,
                    this.mob.panicDirZ * speed,
                    0.26);
        }
    }

    /** Gentle schooling and reef-hugging swimming goal across water and liquid-latex reefs. */
    private static final class SeahorseReefSchoolingGoal extends Goal {
        private final CrystalReefSeahorseEntity mob;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;
        private int schoolScanCooldown;
        private boolean hasCompanionPos;
        private double companionX;
        private double companionY;
        private double companionZ;

        private SeahorseReefSchoolingGoal(CrystalReefSeahorseEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.mob.panicTicks <= 0 && this.mob.isInAnyLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return this.mob.panicTicks <= 0 && this.mob.isInAnyLiquid();
        }

        @Override
        public void start() {
            pickReefWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            if (this.schoolScanCooldown <= 0) {
                scanNearestSchoolmate();
                this.schoolScanCooldown = 20 + this.mob.getRandom().nextInt(15);
            } else {
                this.schoolScanCooldown--;
            }

            double dx = this.waypointX - this.mob.getX();
            double dy = this.waypointY - this.mob.getY();
            double dz = this.waypointZ - this.mob.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;

            if (!this.hasWaypoint || this.retargetTicks <= 0 || distSq < 1.5 || this.mob.horizontalCollision) {
                pickReefWaypoint();
                dx = this.waypointX - this.mob.getX();
                dy = this.waypointY - this.mob.getY();
                dz = this.waypointZ - this.mob.getZ();
                distSq = dx * dx + dy * dy + dz * dz;
            }

            if (this.hasCompanionPos) {
                double cdx = this.companionX - this.mob.getX();
                double cdy = this.companionY - this.mob.getY();
                double cdz = this.companionZ - this.mob.getZ();
                double cDist = Math.sqrt(cdx * cdx + cdy * cdy + cdz * cdz);
                double pull = AquaReefFluidHelper.computeSchoolingPullWeight(cDist, 2.2, 9.5);
                if (pull > 0.0) {
                    dx = Mth.lerp(pull * 0.55, dx, cdx);
                    dy = Mth.lerp(pull * 0.55, dy, cdy);
                    dz = Mth.lerp(pull * 0.55, dz, cdz);
                    distSq = dx * dx + dy * dy + dz * dz;
                }
            }

            if (distSq > 0.01) {
                double speed = 0.125;
                double invLen = speed / Math.sqrt(distSq);
                this.mob.steerFluidVelocity(dx * invLen, dy * invLen, dz * invLen, 0.14);
            }
        }

        private void scanNearestSchoolmate() {
            Level lvl = this.mob.level();
            AABB box = this.mob.getBoundingBox().inflate(9.5, 4.5, 9.5);
            List<CrystalReefSeahorseEntity> mates = lvl.getEntitiesOfClass(CrystalReefSeahorseEntity.class, box);
            double bestDistSq = Double.MAX_VALUE;
            CrystalReefSeahorseEntity best = null;
            for (int i = 0; i < mates.size(); i++) {
                CrystalReefSeahorseEntity other = mates.get(i);
                if (other == this.mob || !other.isAlive()) {
                    continue;
                }
                double dSq = this.mob.distanceToSqr(other);
                if (dSq > 3.0 && dSq < bestDistSq) {
                    bestDistSq = dSq;
                    best = other;
                }
            }
            if (best != null) {
                this.companionX = best.getX();
                this.companionY = best.getY();
                this.companionZ = best.getZ();
                this.hasCompanionPos = true;
            } else {
                this.hasCompanionPos = false;
            }
        }

        private void pickReefWaypoint() {
            Level lvl = this.mob.level();
            RandomSource rnd = this.mob.getRandom();
            double anchorX = this.hasCompanionPos ? Mth.lerp(0.45, this.mob.getX(), this.companionX) : this.mob.getX();
            double anchorY = this.hasCompanionPos ? Mth.lerp(0.45, this.mob.getY(), this.companionY) : this.mob.getY();
            double anchorZ = this.hasCompanionPos ? Mth.lerp(0.45, this.mob.getZ(), this.companionZ) : this.mob.getZ();

            for (int attempt = 0; attempt < 10; attempt++) {
                double ang = rnd.nextDouble() * Mth.TWO_PI;
                double rad = 2.0 + rnd.nextDouble() * 5.0;
                double cx = anchorX + Math.cos(ang) * rad;
                double cy = anchorY + (rnd.nextDouble() - 0.5) * 2.4;
                double cz = anchorZ + Math.sin(ang) * rad;
                if (AquaReefFluidHelper.isLoadedSwimmableCoordinate(lvl, cx, cy, cz, this.mob.probePos)) {
                    this.waypointX = cx;
                    this.waypointY = cy;
                    this.waypointZ = cz;
                    this.hasWaypoint = true;
                    this.retargetTicks = 45 + rnd.nextInt(45);
                    return;
                }
            }
            this.waypointX = this.mob.getX();
            this.waypointY = this.mob.getY() - 0.25;
            this.waypointZ = this.mob.getZ();
            this.hasWaypoint = true;
            this.retargetTicks = 30;
        }
    }
}
