package com.latexcraft.v3.mob.aqua.ambient;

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
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.control.FlyingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.navigation.FlyingPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Opalescent Koi Shoal ({@code latexcraft:v3_opalescent_koi_shoal}, {@code 8 HP}): graceful
 * pearlescent bioluminescent koi swimming in cohesive boids-style shoals across lagoons, estuaries,
 * phosphor tidepools, and coastal liquid-latex waters.
 *
 * <p>Zero-GC hot paths, guarded {@link SynchedEntityData} sync writes, {@link LatexSoundThrottle}
 * anti-chorus ambient gating, and strict dedicated-server side safety.
 */
public final class OpalescentKoiShoalEntity extends PathfinderMob {

    public static final String ENTITY_ID = "v3_opalescent_koi_shoal";

    public static final double MAX_HEALTH = 8.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FLYING_SPEED = 0.36;
    public static final double FOLLOW_RANGE = 16.0;

    public static final int AMBIENT_SOUND_INTERVAL = 320;
    public static final float SOUND_VOLUME = 0.42F;

    public static final double SHOAL_SCAN_RADIUS = 8.5;
    public static final double SHOAL_SEPARATION_DIST = 1.35;
    public static final int SHOAL_MAX_NEIGHBORS = 8;

    private static final DustParticleOptions OPAL_PEARL_SHIMMER =
            new DustParticleOptions(0xF0DCF6, 0.58F);
    private static final DustParticleOptions AQUA_CORAL_SHIMMER =
            new DustParticleOptions(0x52E2DC, 0.54F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(OpalescentKoiShoalEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_BANK_ROLL =
            SynchedEntityData.defineId(OpalescentKoiShoalEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_SHOAL_SURGE =
            SynchedEntityData.defineId(OpalescentKoiShoalEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int panicTicks;
    private double panicDirX;
    private double panicDirZ;
    private int dryFlopTicks;
    private int lastBurstTick = -10;

    public OpalescentKoiShoalEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 2;
        this.moveControl = new FlyingMoveControl<>(this, 20, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    /** Spawn placement rule welcoming cool water, liquid latex, and liquid goo in coastal basins. */
    public static boolean checkKoiShoalSpawnRules(
            EntityType<OpalescentKoiShoalEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (!AquaAmbientFluidHelper.isSafeSpawnChunkPosition(level, pos)) {
            return false;
        }
        if (AquaAmbientFluidHelper.isHabitableFluid(level.getFluidState(pos))) {
            return true;
        }
        BlockPos.MutableBlockPos below = SPAWN_CHECK_POS.get();
        below.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(below)) {
            return false;
        }
        return AquaAmbientFluidHelper.isHabitableFluid(level.getFluidState(below));
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        FlyingPathNavigation nav = new FlyingPathNavigation(this, level);
        nav.setCanOpenDoors(false);
        nav.setCanFloat(false);
        return nav;
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_IN_LIQUID, Boolean.TRUE);
        builder.define(DATA_BANK_ROLL, 0.0F);
        builder.define(DATA_SHOAL_SURGE, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new KoiShoalPanicDartGoal(this));
        this.goalSelector.addGoal(2, new KoiShoalFlockGoal(this));
        this.goalSelector.addGoal(3, new KoiShoalCruiseGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 8.0F));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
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
        // Aquatic koi fish: immune to fall impact
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        return AquaAmbientFluidHelper.isHabitableFluidAt(
                this.level(), this.probePos, this.getX(), this.getY() + 0.18, this.getZ());
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getBankRoll() {
        return Math.clamp(this.entityData.get(DATA_BANK_ROLL), -0.55F, 0.55F);
    }

    public boolean isShoalSurging() {
        return this.entityData.get(DATA_SHOAL_SURGE);
    }

    private void setSyncedInLiquid(boolean inLiquid) {
        if (this.entityData.get(DATA_IN_LIQUID) != inLiquid) {
            this.entityData.set(DATA_IN_LIQUID, inLiquid);
        }
    }

    private void setBankRoll(float roll) {
        float clamped = Math.clamp(roll, -0.55F, 0.55F);
        float quantized = Math.round(clamped * 10.0F) * 0.1F;
        if (Math.abs(this.entityData.get(DATA_BANK_ROLL) - quantized) >= 0.05F) {
            this.entityData.set(DATA_BANK_ROLL, quantized);
        }
    }

    private void setShoalSurging(boolean surging) {
        if (this.entityData.get(DATA_SHOAL_SURGE) != surging) {
            this.entityData.set(DATA_SHOAL_SURGE, surging);
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 6) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt) {
            this.panicTicks = 50;
            if (source.getEntity() != null) {
                double dx = this.getX() - source.getEntity().getX();
                double dz = this.getZ() - source.getEntity().getZ();
                double len = Math.hypot(dx, dz);
                if (len > 0.05) {
                    this.panicDirX = dx / len;
                    this.panicDirZ = dz / len;
                } else {
                    double ang = this.random.nextDouble() * Mth.TWO_PI;
                    this.panicDirX = Math.cos(ang);
                    this.panicDirZ = Math.sin(ang);
                }
            } else {
                double ang = this.random.nextDouble() * Mth.TWO_PI;
                this.panicDirX = Math.cos(ang);
                this.panicDirZ = Math.sin(ang);
            }
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 40.0)) {
                serverLevel.sendParticles(
                        OPAL_PEARL_SHIMMER,
                        this.getX(),
                        this.getY() + 0.22,
                        this.getZ(),
                        6,
                        0.22,
                        0.16,
                        0.22,
                        0.03
                );
            }
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientOpalescence();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);

        boolean inLiquid = isInAnyLiquid();
        setSyncedInLiquid(inLiquid);

        if (inLiquid) {
            this.setAirSupply(this.getMaxAirSupply());
            this.dryFlopTicks = 0;
            this.setNoGravity(true);

            // Keep shoal gracefully below the fluid surface so fish never skim out into air
            this.probePos.set(Mth.floor(this.getX()), Mth.floor(this.getY() + 0.80), Mth.floor(this.getZ()));
            if (serverLevel.isLoaded(this.probePos) && serverLevel.getFluidState(this.probePos).isEmpty()) {
                Vec3 vel = this.getDeltaMovement();
                if (vel.y > 0.01) {
                    this.setDeltaMovement(vel.x, -0.045, vel.z);
                }
            }
        } else {
            this.setNoGravity(false);
            this.dryFlopTicks++;
            if (this.onGround() && (this.dryFlopTicks % 16) == 0) {
                double ang = this.random.nextDouble() * Mth.TWO_PI;
                this.setDeltaMovement(Math.cos(ang) * 0.15, 0.22, Math.sin(ang) * 0.15);
                this.playSound(ModSoundsV2.TANK_SPLASH_WHITE.get(), 0.30F, 1.38F);
            }
        }

        if (this.panicTicks > 0) {
            this.panicTicks--;
        }

        setShoalSurging(this.panicTicks > 0);
        float yawDelta = Mth.wrapDegrees(this.yHeadRot - this.yBodyRot);
        setBankRoll(yawDelta * 0.015F);
    }

    private void spawnClientOpalescence() {
        int stride = isShoalSurging() ? 8 : 16;
        if ((this.tickCount % stride) != 0) {
            return;
        }
        boolean inLiquid = isSyncedInLiquid();
        DustParticleOptions dust = ((this.tickCount / stride) & 1) == 0 ? OPAL_PEARL_SHIMMER : AQUA_CORAL_SHIMMER;
        this.level().addParticle(
                dust,
                this.getX() + (this.random.nextDouble() - 0.5) * 0.40,
                this.getY() + 0.16 + this.random.nextDouble() * 0.18,
                this.getZ() + (this.random.nextDouble() - 0.5) * 0.40,
                0.0,
                inLiquid ? 0.022 : 0.008,
                0.0
        );
    }

    private boolean isFluidTargetValid(Level lvl, double tx, double ty, double tz) {
        return AquaAmbientFluidHelper.isHabitableFluidAt(lvl, this.probePos, tx, ty, tz);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V4_KOI_SPLASH.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return AMBIENT_SOUND_INTERVAL;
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
        return ModSoundsV2.V3_CORAL_CHIME.get();
    }

    @Override
    protected float getSoundVolume() {
        return SOUND_VOLUME;
    }

    /** Swift fluid escape dart when startled or injured. */
    private static final class KoiShoalPanicDartGoal extends Goal {
        private final OpalescentKoiShoalEntity koi;

        private KoiShoalPanicDartGoal(OpalescentKoiShoalEntity koi) {
            this.koi = koi;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.koi.panicTicks > 0 && this.koi.isInAnyLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return this.koi.panicTicks > 0 && this.koi.isInAnyLiquid();
        }

        @Override
        public void tick() {
            Level lvl = this.koi.level();
            double tx = AquaAmbientFluidHelper.clampBorderX(lvl, this.koi.getX() + this.koi.panicDirX * 4.5);
            double ty = this.koi.getY() - 0.20;
            double tz = AquaAmbientFluidHelper.clampBorderZ(lvl, this.koi.getZ() + this.koi.panicDirZ * 4.5);
            if (this.koi.isFluidTargetValid(lvl, tx, ty, tz)) {
                this.koi.getMoveControl().setWantedPosition(tx, ty, tz, 1.38);
            }
        }
    }

    /**
     * Smooth boids-style shoaling goal combining cohesion, velocity alignment, and gentle separation
     * across nearby {@link OpalescentKoiShoalEntity} peers.
     */
    private static final class KoiShoalFlockGoal extends Goal {
        private final OpalescentKoiShoalEntity koi;
        private int rescanCooldown;
        private double steerX;
        private double steerY;
        private double steerZ;
        private boolean hasShoalTarget;

        private KoiShoalFlockGoal(OpalescentKoiShoalEntity koi) {
            this.koi = koi;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            if (this.koi.panicTicks > 0 || !this.koi.isInAnyLiquid()) {
                return false;
            }
            if (this.rescanCooldown > 0) {
                this.rescanCooldown--;
                return false;
            }
            this.rescanCooldown = 12 + this.koi.random.nextInt(8);
            return computeShoalWaypoint();
        }

        @Override
        public boolean canContinueToUse() {
            return this.hasShoalTarget && this.koi.panicTicks <= 0 && this.koi.isInAnyLiquid() && this.rescanCooldown > 0;
        }

        @Override
        public void start() {
            this.rescanCooldown = 26 + this.koi.random.nextInt(16);
        }

        @Override
        public void stop() {
            this.hasShoalTarget = false;
        }

        @Override
        public void tick() {
            this.rescanCooldown--;
            if ((this.rescanCooldown % 10) == 0) {
                computeShoalWaypoint();
            }
            if (this.hasShoalTarget) {
                this.koi.getMoveControl().setWantedPosition(this.steerX, this.steerY, this.steerZ, 1.02);
            }
        }

        private boolean computeShoalWaypoint() {
            Level lvl = this.koi.level();
            AABB box = this.koi.getBoundingBox().inflate(SHOAL_SCAN_RADIUS, 4.0, SHOAL_SCAN_RADIUS);
            List<OpalescentKoiShoalEntity> peers = lvl.getEntitiesOfClass(
                    OpalescentKoiShoalEntity.class,
                    box,
                    other -> other != this.koi && other.isAlive() && other.isSyncedInLiquid()
            );
            if (peers.isEmpty()) {
                this.hasShoalTarget = false;
                return false;
            }

            double sumX = 0.0;
            double sumY = 0.0;
            double sumZ = 0.0;
            double alignX = 0.0;
            double alignY = 0.0;
            double alignZ = 0.0;
            double sepX = 0.0;
            double sepY = 0.0;
            double sepZ = 0.0;

            int count = Math.min(peers.size(), SHOAL_MAX_NEIGHBORS);
            for (int i = 0; i < count; i++) {
                OpalescentKoiShoalEntity peer = peers.get(i);
                sumX += peer.getX();
                sumY += peer.getY();
                sumZ += peer.getZ();

                Vec3 pv = peer.getDeltaMovement();
                alignX += pv.x;
                alignY += pv.y;
                alignZ += pv.z;

                double dx = this.koi.getX() - peer.getX();
                double dy = this.koi.getY() - peer.getY();
                double dz = this.koi.getZ() - peer.getZ();
                double distSq = dx * dx + dy * dy + dz * dz;
                double sepW = AquaAmbientFluidHelper.computeSeparationWeight(distSq, SHOAL_SEPARATION_DIST);
                if (sepW > 0.0 && distSq > 1.0E-5) {
                    double inv = sepW / Math.sqrt(distSq);
                    sepX += dx * inv;
                    sepY += dy * inv;
                    sepZ += dz * inv;
                }
            }

            double invCount = 1.0 / (double) count;
            double centerX = sumX * invCount;
            double centerY = sumY * invCount;
            double centerZ = sumZ * invCount;

            double goalX = (centerX - this.koi.getX()) * 0.55 + (alignX * invCount) * 8.0 + sepX * 1.85;
            double goalY = (centerY - this.koi.getY()) * 0.45 + (alignY * invCount) * 5.0 + sepY * 0.90;
            double goalZ = (centerZ - this.koi.getZ()) * 0.55 + (alignZ * invCount) * 8.0 + sepZ * 1.85;

            double len = Math.sqrt(goalX * goalX + goalY * goalY + goalZ * goalZ);
            if (len < 0.35) {
                this.hasShoalTarget = false;
                return false;
            }
            double step = Math.clamp(len, 2.0, 5.0) / len;
            double tx = AquaAmbientFluidHelper.clampBorderX(lvl, this.koi.getX() + goalX * step);
            double ty = Math.clamp(this.koi.getY() + goalY * step, lvl.getMinY() + 2.0, lvl.getMaxY() - 2.0);
            double tz = AquaAmbientFluidHelper.clampBorderZ(lvl, this.koi.getZ() + goalZ * step);

            if (this.koi.isFluidTargetValid(lvl, tx, ty, tz)) {
                this.steerX = tx;
                this.steerY = ty;
                this.steerZ = tz;
                this.hasShoalTarget = true;
                return true;
            }
            this.hasShoalTarget = false;
            return false;
        }
    }

    /** Sweeping solo or lead-fish lagoon cruise across habitable fluid basins. */
    private static final class KoiShoalCruiseGoal extends Goal {
        private final OpalescentKoiShoalEntity koi;
        private double targetX;
        private double targetY;
        private double targetZ;
        private int retargetTicks;

        private KoiShoalCruiseGoal(OpalescentKoiShoalEntity koi) {
            this.koi = koi;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.koi.isInAnyLiquid() && this.koi.panicTicks <= 0;
        }

        @Override
        public boolean canContinueToUse() {
            return this.koi.isInAnyLiquid() && this.koi.panicTicks <= 0;
        }

        @Override
        public void start() {
            pickNewSwimTarget();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.targetX - this.koi.getX();
            double dy = this.targetY - this.koi.getY();
            double dz = this.targetZ - this.koi.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;
            if (this.retargetTicks <= 0 || distSq < 1.25) {
                pickNewSwimTarget();
            }
            this.koi.getMoveControl().setWantedPosition(this.targetX, this.targetY, this.targetZ, 0.94);
        }

        private void pickNewSwimTarget() {
            Level lvl = this.koi.level();
            RandomSource rnd = this.koi.getRandom();
            for (int attempt = 0; attempt < 10; attempt++) {
                double ang = rnd.nextDouble() * Mth.TWO_PI;
                double rad = 2.8 + rnd.nextDouble() * 5.8;
                double cx = AquaAmbientFluidHelper.clampBorderX(lvl, this.koi.getX() + Math.cos(ang) * rad);
                double cy = this.koi.getY() + (rnd.nextDouble() - 0.5) * 2.0;
                double cz = AquaAmbientFluidHelper.clampBorderZ(lvl, this.koi.getZ() + Math.sin(ang) * rad);
                if (this.koi.isFluidTargetValid(lvl, cx, cy, cz)) {
                    this.targetX = cx;
                    this.targetY = cy;
                    this.targetZ = cz;
                    this.retargetTicks = 38 + rnd.nextInt(44);
                    return;
                }
            }
            this.targetX = this.koi.getX();
            this.targetY = this.koi.getY() - 0.25;
            this.targetZ = this.koi.getZ();
            this.retargetTicks = 24;
        }
    }
}
