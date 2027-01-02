package com.latexcraft.v3.mob.aqua.pelagic;

import com.latexcraft.v3.audio.LatexSoundThrottle;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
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
import net.minecraft.world.entity.ai.control.FlyingMoveControl;
import net.minecraft.world.entity.ai.navigation.FlyingPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.animal.fish.WaterAnimal;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;

/**
 * Shared MC 26.4 {@link WaterAnimal} base class for V3 Bioluminescent Pelagic Aquatic species that
 * breathe, navigate, and swim smoothly through BOTH vanilla water AND all non-molten LatexCraft
 * liquid latex and liquid goo fluids.
 *
 * <p>Overrides {@link #handleAirSupply(ServerLevel, int)} so pelagic fauna never suffocate inside
 * custom liquid latex/goo basins, applies {@link LatexSoundThrottle} spatial anti-chorus gating on
 * ambient audio, and keeps all tick/probe hot paths strictly zero-GC using reusable
 * {@link BlockPos.MutableBlockPos} instances and scalar math.
 */
public abstract class PelagicAquaSwimmerBase extends WaterAnimal {

    protected static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(PelagicAquaSwimmerBase.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    protected final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    protected int dryFlopTicks;
    private int lastParticleBurstTick = -10;

    protected PelagicAquaSwimmerBase(
            EntityType<? extends PelagicAquaSwimmerBase> entityType,
            Level level,
            int maxTurnDeg
    ) {
        super(entityType, level);
        this.moveControl = new FlyingMoveControl<>(this, maxTurnDeg, true);
        this.setNoGravity(true);
    }

    /**
     * Dual-medium natural spawn predicate validating that {@code pos} lies inside a loaded chunk
     * within build height and sits in water or non-molten liquid latex/goo with safe headroom.
     */
    public static boolean checkPelagicFluidSpawnRules(
            EntityType<? extends PelagicAquaSwimmerBase> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        FluidState atPos = level.getFluidState(pos);
        if (!PelagicAquaIdsV3.isSwimmableFluid(atPos)) {
            return false;
        }
        BlockPos.MutableBlockPos check = SPAWN_CHECK_POS.get();
        check.set(pos.getX(), pos.getY() - 1, pos.getZ());
        boolean fluidBelow = !level.isOutsideBuildHeight(check)
                && PelagicAquaIdsV3.isSwimmableFluid(level.getFluidState(check));
        check.set(pos.getX(), pos.getY() + 1, pos.getZ());
        boolean fluidAbove = !level.isOutsideBuildHeight(check)
                && PelagicAquaIdsV3.isSwimmableFluid(level.getFluidState(check));
        return fluidBelow || fluidAbove || atPos.isSource();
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
    }

    /** Returns {@code true} when immersed in water, liquid latex, or liquid goo (never lava/molten). */
    public boolean isInSwimmableLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int by = Math.clamp(Mth.floor(this.getY() + this.getBbHeight() * 0.4), lvl.getMinY() + 1, lvl.getMaxY() - 2);
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (!lvl.isLoaded(this.probePos)) {
            return false;
        }
        return PelagicAquaIdsV3.isSwimmableFluid(lvl.getFluidState(this.probePos));
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    protected void setSyncedInLiquid(boolean inLiquid) {
        if (this.entityData.get(DATA_IN_LIQUID) != inLiquid) {
            this.entityData.set(DATA_IN_LIQUID, inLiquid);
        }
    }

    /** Zero-GC probe verifying a candidate 3D swim waypoint lies inside loaded swimmable liquid. */
    protected boolean isFluidWaypointValid(Level lvl, double tx, double ty, double tz) {
        int bx = Mth.floor(tx);
        int by = Math.clamp(Mth.floor(ty), lvl.getMinY() + 2, lvl.getMaxY() - 2);
        int bz = Mth.floor(tz);
        this.probePos.set(bx, by, bz);
        return lvl.isLoaded(this.probePos)
                && PelagicAquaIdsV3.isSwimmableFluid(lvl.getFluidState(this.probePos));
    }

    /**
     * Dual-medium respiration: restores full air inside BOTH water AND liquid latex/goo, and only
     * depletes air if stranded dry on land.
     */
    @Override
    protected void handleAirSupply(ServerLevel serverLevel, int prevAir) {
        if (this.isAlive() && !this.isInSwimmableLiquid()) {
            this.setAirSupply(prevAir - 1);
            if (this.shouldTakeDrowningDamage()) {
                this.setAirSupply(0);
                this.hurtServer(serverLevel, this.damageSources().drown(), 1.5F);
            }
        } else {
            this.setAirSupply(300);
        }
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    @Override
    public boolean isPushedByFluid() {
        return false;
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Aquatic swimmer: immune to fall impact damage
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    protected boolean canEmitServerParticleBurst() {
        if (this.tickCount - this.lastParticleBurstTick < 6) {
            return false;
        }
        this.lastParticleBurstTick = this.tickCount;
        return true;
    }

    /**
     * Maintains smooth submerged fluid physics inside water/latex/goo and applies gentle flopping
     * back toward liquid if stranded dry.
     */
    protected void tickDualFluidPhysics(
            ServerLevel serverLevel,
            double surfaceClearanceY,
            double horizontalDrag,
            double verticalDrag,
            SoundEvent dryFlopSound
    ) {
        boolean inLiquid = isInSwimmableLiquid();
        setSyncedInLiquid(inLiquid);

        if (inLiquid) {
            this.dryFlopTicks = 0;
            this.setNoGravity(true);

            // Prevent breaching awkwardly out of the liquid surface
            int bx = Mth.floor(this.getX());
            int aboveY = Math.clamp(
                    Mth.floor(this.getY() + surfaceClearanceY),
                    serverLevel.getMinY() + 1,
                    serverLevel.getMaxY() - 2
            );
            int bz = Mth.floor(this.getZ());
            this.probePos.set(bx, aboveY, bz);
            Vec3 vel = this.getDeltaMovement();
            double vx = vel.x * horizontalDrag;
            double vy = vel.y * verticalDrag;
            double vz = vel.z * horizontalDrag;
            if (serverLevel.isLoaded(this.probePos)
                    && !PelagicAquaIdsV3.isSwimmableFluid(serverLevel.getFluidState(this.probePos))
                    && vy > -0.01) {
                vy = -0.045;
            }
            if (this.getY() < serverLevel.getMinY() + 3.0 && vy < 0.08) {
                vy = 0.08;
            }
            this.setDeltaMovement(vx, vy, vz);
        } else {
            this.setNoGravity(false);
            this.dryFlopTicks++;
            if (this.onGround() && (this.dryFlopTicks % 18) == 0) {
                double ang = this.random.nextDouble() * Mth.TWO_PI;
                this.setDeltaMovement(Math.cos(ang) * 0.14, 0.22, Math.sin(ang) * 0.14);
                if (dryFlopSound != null
                        && LatexSoundThrottle.tryAcquireEntityCooldown(
                                this,
                                LatexSoundThrottle.CHANNEL_FLUID_SPLASH,
                                LatexSoundThrottle.FLUID_SPLASH_ENTITY_COOLDOWN_TICKS)) {
                    this.playSound(dryFlopSound, 0.30F, 1.25F + this.random.nextFloat() * 0.15F);
                }
            }
        }
    }

    /** Smoothly interpolates velocity and aligns yaw to travel direction without allocating Vec3. */
    protected float steerVelocitySmooth(
            double desiredX,
            double desiredY,
            double desiredZ,
            double blend,
            float maxYawStepDeg
    ) {
        Vec3 cur = this.getDeltaMovement();
        double nx = Mth.lerp(blend, cur.x, desiredX);
        double ny = Mth.lerp(blend, cur.y, desiredY);
        double nz = Mth.lerp(blend, cur.z, desiredZ);
        this.setDeltaMovement(nx, ny, nz);

        double horizSq = nx * nx + nz * nz;
        if (horizSq > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(nz, nx) * (180.0 / Math.PI)) - 90.0F;
            float deltaYaw = Mth.wrapDegrees(targetYaw - this.getYRot());
            float steppedYaw = this.getYRot() + Math.clamp(deltaYaw, -maxYawStepDeg, maxYawStepDeg);
            this.setYRot(steppedYaw);
            this.yBodyRot = steppedYaw;
            this.yHeadRot = steppedYaw;
            return deltaYaw;
        }
        return 0.0F;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        // Silent in fluid; dry flopping handles its own throttled splash SFX
    }
}
