package com.latexcraft.v2.mob.v3.aquatic;

import com.latexcraft.v2.ModSoundsV2;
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
import net.minecraft.world.entity.ai.control.SmoothSwimmingLookControl;
import net.minecraft.world.entity.ai.control.SmoothSwimmingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.ai.navigation.WaterBoundPathNavigation;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.phys.Vec3;

/**
 * Pearlescent Nautilus ({@code latexcraft:pearlescent_nautilus}): luminous spiral-chambered
 * cephalopod swimmer with an iridescent armored shell, glowing eyes, and 6 articulated waving
 * tentacles.
 *
 * <p>Drifts serenely with rhythmic siphon jet-propulsion pulses through water, liquid latex, and
 * liquid goo basins, darting away in a pearlescent mist burst when startled.
 */
public final class PearlescentNautilusEntity extends PathfinderMob {
    public static final String ENTITY_ID = "pearlescent_nautilus";

    public static final double MAX_HEALTH = 20.0;
    public static final double ARMOR = 6.0;
    public static final double MOVEMENT_SPEED = 0.24;
    public static final double FOLLOW_RANGE = 18.0;
    public static final double KNOCKBACK_RESISTANCE = 0.45;

    private static final DustParticleOptions PEARL_MIST_PARTICLE =
            new DustParticleOptions(0xC8F4FF, 0.72F);
    private static final DustParticleOptions LILAC_PEARL_PARTICLE =
            new DustParticleOptions(0xDFB4F4, 0.68F);

    private static final EntityDataAccessor<Float> DATA_JET_PULSE =
            SynchedEntityData.defineId(PearlescentNautilusEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_STARTLED =
            SynchedEntityData.defineId(PearlescentNautilusEntity.class, EntityDataSerializers.BOOLEAN);

    private int startledTicks;

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();

    public PearlescentNautilusEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 4;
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
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    /** Returns {@code true} for any non-empty, non-lava fluid (water or LatexCraft V2 liquids). */
    public static boolean isSwimmableFluid(FluidState fs) {
        return fs != null && !fs.isEmpty() && !fs.is(FluidTags.LAVA);
    }

    public static boolean checkNautilusSpawnRules(
            EntityType<PearlescentNautilusEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (isSwimmableFluid(level.getFluidState(pos))) {
            return true;
        }
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos checkPos = SPAWN_CHECK_POS.get();
        checkPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos)) {
            return false;
        }
        return isSwimmableFluid(level.getFluidState(checkPos));
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        return new WaterBoundPathNavigation(this, level);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_JET_PULSE, 0.0F);
        builder.define(DATA_STARTLED, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new NautilusJetSwimGoal(this));
        this.goalSelector.addGoal(4, new LookAtPlayerGoal(this, Player.class, 12.0F));
    }

    @Override
    public boolean canBreatheUnderFluid(Fluid fluid) {
        return true;
    }

    @Override
    public boolean shouldTakeDrowningDamage() {
        return false;
    }

    @Override
    protected int decreaseAirSupply(int currentAir) {
        return currentAir;
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isInAnyFluid() {
        return this.isInWater() || isSwimmableFluid(this.level().getFluidState(this.blockPosition()));
    }

    public float getJetPulse() {
        return Math.clamp(this.entityData.get(DATA_JET_PULSE), 0.0F, 1.0F);
    }

    public void setJetPulse(float pulse) {
        float clamped = Math.clamp(pulse, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 4.0F) * 0.25F;
        if (Math.abs(this.entityData.get(DATA_JET_PULSE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_JET_PULSE, quantized);
        }
    }

    public boolean isStartled() {
        return this.entityData.get(DATA_STARTLED);
    }

    private void setStartled(boolean startled) {
        if (this.entityData.get(DATA_STARTLED) != startled) {
            this.entityData.set(DATA_STARTLED, startled);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(level, source, amount);
        if (hurt) {
            this.startledTicks = 50;
            setStartled(true);
            setJetPulse(1.0F);
            Vec3 srcPos = source.getSourcePosition();
            double ax = srcPos != null ? this.getX() - srcPos.x : this.random.nextDouble() - 0.5;
            double ay = srcPos != null ? this.getY() - srcPos.y : 0.25;
            double az = srcPos != null ? this.getZ() - srcPos.z : this.random.nextDouble() - 0.5;
            double len = Math.sqrt(ax * ax + ay * ay + az * az);
            if (len > 1.0E-4) {
                double scale = 0.38 / len;
                this.setDeltaMovement(ax * scale, Math.clamp(ay * scale + 0.08, -0.18, 0.24), az * scale);
            }
            if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                for (int i = 0; i < 6; i++) {
                    double ang = (Mth.TWO_PI * i) / 6.0;
                    level.sendParticles(
                            (i & 1) == 0 ? PEARL_MIST_PARTICLE : LILAC_PEARL_PARTICLE,
                            this.getX() + Math.cos(ang) * 0.4,
                            this.getY() + 0.35,
                            this.getZ() + Math.sin(ang) * 0.4,
                            1,
                            0.08,
                            0.08,
                            0.08,
                            0.04
                    );
                }
            }
            this.playSound(ModSoundsV2.TANK_SPLASH_WHITE.get(), 0.72F, 1.24F + this.random.nextFloat() * 0.14F);
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        boolean inFluid = isInAnyFluid();
        if (!this.level().isClientSide()) {
            this.setNoGravity(inFluid);
            if (this.startledTicks > 0) {
                this.startledTicks--;
                if (this.startledTicks == 0) {
                    setStartled(false);
                }
            }
            if (inFluid) {
                Vec3 vel = this.getDeltaMovement();
                this.setDeltaMovement(vel.x * 0.92, vel.y * 0.88, vel.z * 0.92);
            }
        } else if (inFluid && (this.tickCount % (isStartled() ? 3 : 11)) == 0) {
            this.level().addParticle(
                    (this.tickCount & 1) == 0 ? PEARL_MIST_PARTICLE : LILAC_PEARL_PARTICLE,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.55,
                    this.getY() + 0.3,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.55,
                    0.0,
                    0.025,
                    0.0
            );
        }
    }

    private void faceVelocity(double vx, double vz) {
        double horizSq = vx * vx + vz * vz;
        if (horizSq > 1.0E-4) {
            float yaw = (float) (Mth.atan2(vz, vx) * (180.0 / Math.PI)) - 90.0F;
            this.setYRot(yaw);
            this.yBodyRot = yaw;
            this.yHeadRot = yaw;
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.DIM_CRYSTAL_CHIME.get();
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
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.TANK_SPLASH_WHITE.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.TANK_SPLASH_WHITE.get(), 0.20F, 1.35F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    /** Rhythmic siphon jet-propulsion swimming goal across water and liquid-latex basins. */
    private static final class NautilusJetSwimGoal extends Goal {
        private final PearlescentNautilusEntity nautilus;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;
        private int pulseTimer;

        private NautilusJetSwimGoal(PearlescentNautilusEntity nautilus) {
            this.nautilus = nautilus;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return true;
        }

        @Override
        public boolean canContinueToUse() {
            return true;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            this.pulseTimer = (this.pulseTimer + 1) % 32;
            float pulse = this.pulseTimer < 10
                    ? Mth.sin((this.pulseTimer / 10.0F) * Mth.PI)
                    : 0.0F;
            this.nautilus.setJetPulse(this.nautilus.isStartled() ? Math.max(0.75F, pulse) : pulse);

            double dx = this.waypointX - this.nautilus.getX();
            double dy = this.waypointY - this.nautilus.getY();
            double dz = this.waypointZ - this.nautilus.getZ();
            double lenSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasWaypoint
                    || this.retargetTicks <= 0
                    || lenSq < 2.0
                    || this.nautilus.horizontalCollision) {
                pickWaypoint();
                dx = this.waypointX - this.nautilus.getX();
                dy = this.waypointY - this.nautilus.getY();
                dz = this.waypointZ - this.nautilus.getZ();
                lenSq = dx * dx + dy * dy + dz * dz;
            }
            if (!this.hasWaypoint) {
                return;
            }
            boolean inFluid = this.nautilus.isInAnyFluid();
            if (lenSq > 0.01) {
                double len = Math.sqrt(lenSq);
                double baseSpeed = this.nautilus.isStartled() ? 0.24 : 0.09 + pulse * 0.10;
                double speed = inFluid ? baseSpeed : 0.08;
                double scale = speed / len;
                Vec3 cur = this.nautilus.getDeltaMovement();
                double desiredX = dx * scale;
                double desiredY = inFluid ? dy * scale : cur.y;
                double desiredZ = dz * scale;
                double nx = Mth.lerp(0.14, cur.x, desiredX);
                double ny = Mth.lerp(0.14, cur.y, desiredY);
                double nz = Mth.lerp(0.14, cur.z, desiredZ);
                this.nautilus.setDeltaMovement(nx, ny, nz);
                this.nautilus.faceVelocity(nx, nz);
            }
        }

        private void pickWaypoint() {
            RandomSource rand = this.nautilus.getRandom();
            int ox = this.nautilus.getBlockX();
            int oy = this.nautilus.getBlockY();
            int oz = this.nautilus.getBlockZ();
            BlockPos.MutableBlockPos probe = this.nautilus.probePos;
            Level lvl = this.nautilus.level();
            for (int attempt = 0; attempt < 8; attempt++) {
                int dx = rand.nextInt(13) - 6;
                int dy = rand.nextInt(5) - 2;
                int dz = rand.nextInt(13) - 6;
                probe.set(ox + dx, oy + dy, oz + dz);
                if (!lvl.isOutsideBuildHeight(probe)
                        && lvl.isLoaded(probe)
                        && isSwimmableFluid(lvl.getFluidState(probe))) {
                    this.waypointX = probe.getX() + 0.5;
                    this.waypointY = probe.getY() + 0.5;
                    this.waypointZ = probe.getZ() + 0.5;
                    this.hasWaypoint = true;
                    this.retargetTicks = 50 + rand.nextInt(45);
                    return;
                }
            }
            this.waypointX = this.nautilus.getX() + (rand.nextDouble() - 0.5) * 6.0;
            this.waypointY = this.nautilus.getY();
            this.waypointZ = this.nautilus.getZ() + (rand.nextDouble() - 0.5) * 6.0;
            this.hasWaypoint = true;
            this.retargetTicks = 40 + rand.nextInt(30);
        }
    }
}
