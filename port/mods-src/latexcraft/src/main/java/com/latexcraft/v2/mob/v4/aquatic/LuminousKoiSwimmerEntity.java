package com.latexcraft.v2.mob.v4.aquatic;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.tags.FluidTags;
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
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;

/**
 * Luminous Koi Swimmer ({@code latexcraft:luminous_koi_swimmer}): peaceful, graceful 3-segment
 * glowing rose-gold and pearl fish that swims smoothly through water as well as all LatexCraft
 * liquid latex and liquid goo basins.
 *
 * <p>Strictly zero-GC in tick/navigation/spawn hot paths (reusable {@link BlockPos.MutableBlockPos},
 * scalar coordinate math, static {@link DustParticleOptions}).
 */
public class LuminousKoiSwimmerEntity extends PathfinderMob {

    public static final String ENTITY_ID = "luminous_koi_swimmer";

    public static final double MAX_HEALTH = 10.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FLYING_SPEED = 0.34;
    public static final double FOLLOW_RANGE = 16.0;

    private static final DustParticleOptions ROSE_GOLD_BUBBLE =
            new DustParticleOptions(0xF68E9C, 0.65F);
    private static final DustParticleOptions PEARL_SHIMMER =
            new DustParticleOptions(0xF2E8F8, 0.55F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(LuminousKoiSwimmerEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_BANK_ROLL =
            SynchedEntityData.defineId(LuminousKoiSwimmerEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int panicTicks;
    private double panicDirX;
    private double panicDirZ;
    private int dryFlopTicks;

    public LuminousKoiSwimmerEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 2;
        this.moveControl = new FlyingMoveControl<>(this, 18, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkKoiSpawnRules(
            EntityType<LuminousKoiSwimmerEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        FluidState here = level.getFluidState(pos);
        if (isSwimmableFluid(here)) {
            return true;
        }
        BlockPos.MutableBlockPos check = SPAWN_CHECK_POS.get();
        check.set(pos.getX(), pos.getY() - 1, pos.getZ());
        return isSwimmableFluid(level.getFluidState(check));
    }

    public static boolean isSwimmableFluid(FluidState fs) {
        if (fs == null || fs.isEmpty() || fs.is(FluidTags.LAVA)) {
            return false;
        }
        return fs.is(FluidTags.WATER) || ModFluidsV2.isAnyV2Fluid(fs.getType()) || !fs.isEmpty();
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
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new KoiPanicDartGoal(this));
        this.goalSelector.addGoal(2, new KoiFluidSwimGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 10.0F));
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
        // Aquatic fish: no fall damage
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int by = Math.clamp(Mth.floor(this.getY() + 0.2), lvl.getMinY() + 1, lvl.getMaxY() - 2);
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (!lvl.isLoaded(this.probePos)) {
            return false;
        }
        return isSwimmableFluid(lvl.getFluidState(this.probePos));
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getBankRoll() {
        return Math.clamp(this.entityData.get(DATA_BANK_ROLL), -0.55F, 0.55F);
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

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt) {
            this.panicTicks = 55;
            if (source.getEntity() != null) {
                double dx = this.getX() - source.getEntity().getX();
                double dz = this.getZ() - source.getEntity().getZ();
                double len = Math.hypot(dx, dz);
                if (len > 0.05) {
                    this.panicDirX = dx / len;
                    this.panicDirZ = dz / len;
                } else {
                    double ang = this.random.nextDouble() * (Math.PI * 2.0);
                    this.panicDirX = Math.cos(ang);
                    this.panicDirZ = Math.sin(ang);
                }
            }
            serverLevel.sendParticles(
                    ROSE_GOLD_BUBBLE,
                    this.getX(),
                    this.getY() + 0.25,
                    this.getZ(),
                    6,
                    0.22,
                    0.18,
                    0.22,
                    0.04);
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientShimmer();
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

            // Keep koi gracefully below the fluid surface if buoyant velocity pushes it up
            this.probePos.set(Mth.floor(this.getX()), Mth.floor(this.getY() + 0.85), Mth.floor(this.getZ()));
            if (serverLevel.isLoaded(this.probePos) && serverLevel.getFluidState(this.probePos).isEmpty()) {
                Vec3 vel = this.getDeltaMovement();
                if (vel.y > 0.01) {
                    this.setDeltaMovement(vel.x, -0.04, vel.z);
                }
            }
        } else {
            this.setNoGravity(false);
            this.dryFlopTicks++;
            if (this.onGround() && (this.dryFlopTicks % 14) == 0) {
                double ang = this.random.nextDouble() * (Math.PI * 2.0);
                this.setDeltaMovement(Math.cos(ang) * 0.16, 0.24, Math.sin(ang) * 0.16);
                this.playSound(ModSoundsV2.TANK_SPLASH_WHITE.get(), 0.35F, 1.35F);
            }
        }

        if (this.panicTicks > 0) {
            this.panicTicks--;
        }

        float yawDelta = Mth.wrapDegrees(this.yHeadRot - this.yBodyRot);
        setBankRoll(yawDelta * 0.014F);
    }

    private void spawnClientShimmer() {
        if ((this.tickCount % 16) == 0) {
            boolean inLiquid = isSyncedInLiquid();
            DustParticleOptions dust = (this.tickCount & 16) == 0 ? ROSE_GOLD_BUBBLE : PEARL_SHIMMER;
            this.level().addParticle(
                    dust,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.45,
                    this.getY() + 0.18 + this.random.nextDouble() * 0.2,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.45,
                    0.0,
                    inLiquid ? 0.025 : 0.01,
                    0.0);
        }
    }

    private boolean isFluidTargetValid(Level lvl, double tx, double ty, double tz) {
        int bx = Mth.floor(tx);
        int by = Math.clamp(Mth.floor(ty), lvl.getMinY() + 2, lvl.getMaxY() - 2);
        int bz = Mth.floor(tz);
        this.probePos.set(bx, by, bz);
        return lvl.isLoaded(this.probePos) && isSwimmableFluid(lvl.getFluidState(this.probePos));
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V4_KOI_SPLASH.get();
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    @Override
    public int getAmbientSoundInterval() {
        return 320;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.TANK_SPLASH_WHITE.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.DIM_CRYSTAL_CHIME.get();
    }

    private static final class KoiPanicDartGoal extends Goal {
        private final LuminousKoiSwimmerEntity mob;

        private KoiPanicDartGoal(LuminousKoiSwimmerEntity mob) {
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
            double tx = this.mob.getX() + this.mob.panicDirX * 4.5;
            double ty = this.mob.getY() - 0.25;
            double tz = this.mob.getZ() + this.mob.panicDirZ * 4.5;
            if (this.mob.isFluidTargetValid(this.mob.level(), tx, ty, tz)) {
                this.mob.getMoveControl().setWantedPosition(tx, ty, tz, 1.35);
            }
        }
    }

    private static final class KoiFluidSwimGoal extends Goal {
        private final LuminousKoiSwimmerEntity mob;
        private double targetX;
        private double targetY;
        private double targetZ;
        private int retargetTicks;

        private KoiFluidSwimGoal(LuminousKoiSwimmerEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.mob.isInAnyLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return this.mob.isInAnyLiquid() && this.mob.panicTicks <= 0;
        }

        @Override
        public void start() {
            pickNewSwimTarget();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.targetX - this.mob.getX();
            double dy = this.targetY - this.mob.getY();
            double dz = this.targetZ - this.mob.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;
            if (this.retargetTicks <= 0 || distSq < 1.2) {
                pickNewSwimTarget();
            }
            this.mob.getMoveControl().setWantedPosition(this.targetX, this.targetY, this.targetZ, 0.92);
        }

        private void pickNewSwimTarget() {
            Level lvl = this.mob.level();
            RandomSource rnd = this.mob.getRandom();
            for (int attempt = 0; attempt < 10; attempt++) {
                double ang = rnd.nextDouble() * (Math.PI * 2.0);
                double rad = 2.5 + rnd.nextDouble() * 5.5;
                double cx = this.mob.getX() + Math.cos(ang) * rad;
                double cy = this.mob.getY() + (rnd.nextDouble() - 0.5) * 2.2;
                double cz = this.mob.getZ() + Math.sin(ang) * rad;
                if (this.mob.isFluidTargetValid(lvl, cx, cy, cz)) {
                    this.targetX = cx;
                    this.targetY = cy;
                    this.targetZ = cz;
                    this.retargetTicks = 35 + rnd.nextInt(45);
                    return;
                }
            }
            this.targetX = this.mob.getX();
            this.targetY = this.mob.getY() - 0.25;
            this.targetZ = this.mob.getZ();
            this.retargetTicks = 25;
        }
    }
}
