package com.latexcraft.v2.mob.v7.canopy;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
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
import net.minecraft.world.entity.ai.navigation.FlyingPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.border.WorldBorder;

/**
 * Velvet Manta Glider ({@code latexcraft:velvet_manta_glider}): ethereal wide-winged twilight
 * sky manta ({@code 28 HP}) soaring gracefully above {@code velvet_rubber_forest},
 * {@code metallic_canopy_glades}, and {@code obsidian_spire_highlands}.
 *
 * <p>Strictly zero-GC soaring flight: scalar coordinates, clamped scenic cruise band, world-border
 * and chunk-load guards, static dust particles, and guarded {@link SynchedEntityData} writes.
 */
public final class VelvetMantaGliderEntity extends PathfinderMob {
    public static final String ENTITY_ID = "velvet_manta_glider";

    public static final double MAX_HEALTH = 28.0;
    public static final double ARMOR = 2.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FLYING_SPEED = 0.42;
    public static final double KNOCKBACK_RESISTANCE = 0.30;
    public static final double FOLLOW_RANGE = 24.0;

    public static final double CRUISE_MIN_CLEARANCE = 7.0;
    public static final double CRUISE_MAX_CLEARANCE = 17.0;

    private static final DustParticleOptions VELVET_TWILIGHT_DUST =
            new DustParticleOptions(0xD868E8, 0.78F);
    private static final DustParticleOptions PEARL_CYAN_DUST =
            new DustParticleOptions(0x78E4F5, 0.65F);

    private static final EntityDataAccessor<Float> DATA_BANK_ROLL =
            SynchedEntityData.defineId(VelvetMantaGliderEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_PANIC_GLIDE =
            SynchedEntityData.defineId(VelvetMantaGliderEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos groundProbePos = new BlockPos.MutableBlockPos();
    private double cachedGroundY = Double.NaN;
    private int panicGlideTicks;

    public VelvetMantaGliderEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 5;
        this.moveControl = new FlyingMoveControl<>(this, 18, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkMantaGliderSpawnRules(
            EntityType<VelvetMantaGliderEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos) || !level.getWorldBorder().isWithinBounds(pos)) {
            return false;
        }
        if (!level.hasChunk(
                SectionPos.blockToSectionCoord(pos.getX()),
                SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        BlockPos.MutableBlockPos checkPos = SPAWN_CHECK_POS.get();
        checkPos.set(pos.getX(), pos.getY() + 2, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos)) {
            return false;
        }
        return level.getBlockState(pos).isAir() && level.getBlockState(checkPos).isAir();
    }

    /** Pure-Java altitude clamp keeping sky mantas gracefully aloft above forest canopies. */
    public static double clampSkyAltitude(double desiredY, double groundY, double minBuildY, double maxBuildY) {
        double lo = Math.max(minBuildY + 6.0, groundY + CRUISE_MIN_CLEARANCE);
        double hi = Math.min(maxBuildY - 8.0, groundY + CRUISE_MAX_CLEARANCE);
        if (hi < lo) {
            return lo;
        }
        return Math.clamp(desiredY, lo, hi);
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        FlyingPathNavigation nav = new FlyingPathNavigation(this, level);
        nav.setCanOpenDoors(false);
        nav.setCanFloat(true);
        return nav;
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_BANK_ROLL, 0.0F);
        builder.define(DATA_PANIC_GLIDE, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new VelvetSkyGlideGoal(this));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Sky manta glides without fall damage.
    }

    public float getBankRoll() {
        float val = this.entityData.get(DATA_BANK_ROLL);
        return Float.isFinite(val) ? Math.clamp(val, -0.65F, 0.65F) : 0.0F;
    }

    private void setBankRoll(float roll) {
        float clamped = Math.clamp(Float.isFinite(roll) ? roll : 0.0F, -0.65F, 0.65F);
        float quantized = Math.round(clamped * 20.0F) * 0.05F;
        if (Math.abs(this.entityData.get(DATA_BANK_ROLL) - quantized) >= 0.025F) {
            this.entityData.set(DATA_BANK_ROLL, quantized);
        }
    }

    public boolean isPanicGliding() {
        return Boolean.TRUE.equals(this.entityData.get(DATA_PANIC_GLIDE));
    }

    private void setPanicGliding(boolean panic) {
        if (this.isPanicGliding() != panic) {
            this.entityData.set(DATA_PANIC_GLIDE, panic);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (!this.level().isClientSide()) {
            if (this.hurtTime > 0) {
                this.panicGlideTicks = 55;
            }
            if (this.panicGlideTicks > 0) {
                this.panicGlideTicks--;
            }
            this.setPanicGliding(this.panicGlideTicks > 0);
        } else if ((this.tickCount % 12) == 0 && this.random.nextInt(2) == 0) {
            double rx = (this.random.nextDouble() - 0.5) * 1.4;
            double rz = (this.random.nextDouble() - 0.5) * 1.4;
            this.level().addParticle(
                    this.random.nextBoolean() ? VELVET_TWILIGHT_DUST : PEARL_CYAN_DUST,
                    this.getX() + rx, this.getY() + 0.18, this.getZ() + rz,
                    0.0, -0.012, 0.0
            );
        }
    }

    private double probeGroundY(double x, double z) {
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        Level lvl = this.level();
        int minY = lvl.getMinY();
        int maxY = lvl.getMaxY() - 1;
        if (minY + 1 > maxY
                || !lvl.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return Double.isFinite(this.cachedGroundY) ? this.cachedGroundY : Math.max(minY + 10.0, this.getY() - 10.0);
        }
        int startY = Math.clamp(Mth.floor(this.getY()), minY + 1, maxY);
        int stopY = Math.max(minY, startY - 28);
        for (int y = startY; y >= stopY; y--) {
            this.groundProbePos.set(bx, y, bz);
            if (lvl.isOutsideBuildHeight(this.groundProbePos) || !lvl.isLoaded(this.groundProbePos)) {
                break;
            }
            if (!lvl.getBlockState(this.groundProbePos).isAir()) {
                this.cachedGroundY = y + 1.0;
                return this.cachedGroundY;
            }
        }
        this.cachedGroundY = Math.max(minY + 6.0, this.getY() - 12.0);
        return this.cachedGroundY;
    }

    private static double clampToBorderX(Level level, double x) {
        WorldBorder border = level.getWorldBorder();
        double minX = border.getMinX() + 4.0;
        double maxX = border.getMaxX() - 4.0;
        return minX <= maxX ? Math.clamp(x, minX, maxX) : border.getCenterX();
    }

    private static double clampToBorderZ(Level level, double z) {
        WorldBorder border = level.getWorldBorder();
        double minZ = border.getMinZ() + 4.0;
        double maxZ = border.getMaxZ() - 4.0;
        return minZ <= maxZ ? Math.clamp(z, minZ, maxZ) : border.getCenterZ();
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.SWOOPER_IDLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 320;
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
    protected SoundEvent getHurtSound(DamageSource source) {
        return ModSoundsV2.SWOOPER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.SWOOPER_DEATH.get();
    }

    private static final class VelvetSkyGlideGoal extends Goal {
        private final VelvetMantaGliderEntity manta;
        private double anchorX;
        private double anchorZ;
        private float orbitAngle;
        private float orbitDir = 1.0F;
        private double orbitRadius = 11.0;
        private int retargetTicks;

        private VelvetSkyGlideGoal(VelvetMantaGliderEntity manta) {
            this.manta = manta;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return true;
        }

        @Override
        public void start() {
            this.anchorX = this.manta.getX();
            this.anchorZ = this.manta.getZ();
            this.orbitAngle = this.manta.random.nextFloat() * Mth.TWO_PI;
            this.orbitDir = this.manta.random.nextBoolean() ? 1.0F : -1.0F;
            this.orbitRadius = 9.0 + this.manta.random.nextDouble() * 7.0;
            this.retargetTicks = 0;
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            boolean panic = this.manta.isPanicGliding();
            float angularStep = (panic ? 0.10F : 0.045F) * this.orbitDir;
            this.orbitAngle += angularStep;
            if (this.orbitAngle > Mth.TWO_PI) {
                this.orbitAngle -= Mth.TWO_PI;
            } else if (this.orbitAngle < 0.0F) {
                this.orbitAngle += Mth.TWO_PI;
            }

            if (this.retargetTicks <= 0) {
                this.retargetTicks = panic ? 10 : 24;
                if (this.manta.random.nextInt(5) == 0) {
                    this.orbitDir = -this.orbitDir;
                }
                if (this.manta.random.nextInt(6) == 0) {
                    this.anchorX = this.manta.getX() + (this.manta.random.nextDouble() - 0.5) * 14.0;
                    this.anchorZ = this.manta.getZ() + (this.manta.random.nextDouble() - 0.5) * 14.0;
                }

                Level lvl = this.manta.level();
                double targetX = clampToBorderX(lvl, this.anchorX + Mth.cos(this.orbitAngle) * this.orbitRadius);
                double targetZ = clampToBorderZ(lvl, this.anchorZ + Mth.sin(this.orbitAngle) * this.orbitRadius);

                double groundY = this.manta.probeGroundY(targetX, targetZ);
                double desiredY = groundY + (panic ? 15.0 : 10.5) + Mth.sin(this.orbitAngle * 2.0F) * 2.5;
                double clampedY = clampSkyAltitude(desiredY, groundY, lvl.getMinY(), lvl.getMaxY());

                this.manta.getMoveControl().setWantedPosition(
                        targetX, clampedY, targetZ, panic ? 1.45 : 1.0
                );
                this.manta.setBankRoll(this.orbitDir * (panic ? 0.42F : 0.24F));
            }
        }
    }
}
