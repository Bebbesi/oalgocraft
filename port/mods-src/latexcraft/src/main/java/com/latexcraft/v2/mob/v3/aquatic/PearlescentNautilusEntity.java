package com.latexcraft.v2.mob.v3.aquatic;

import com.latexcraft.v2.ModSoundsV2;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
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
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        return !level.getFluidState(pos).isEmpty()
                || (!level.getFluidState(pos.below()).isEmpty() && level.getBlockState(pos).isAir());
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
        return this.isInWater() || !this.level().getFluidState(this.blockPosition()).isEmpty();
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
            Vec3 away = source.getSourcePosition() != null
                    ? this.position().subtract(source.getSourcePosition())
                    : new Vec3(this.random.nextDouble() - 0.5, 0.25, this.random.nextDouble() - 0.5);
            double len = away.length();
            if (len > 1.0E-4) {
                Vec3 jet = away.scale(0.38 / len);
                this.setDeltaMovement(jet.x, Math.clamp(jet.y + 0.08, -0.18, 0.24), jet.z);
            }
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

    private void faceVelocity(Vec3 vel) {
        double horizSq = vel.x * vel.x + vel.z * vel.z;
        if (horizSq > 1.0E-4) {
            float yaw = (float) (Mth.atan2(vel.z, vel.x) * (180.0 / Math.PI)) - 90.0F;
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
        return 0.55F;
    }

    /** Rhythmic siphon jet-propulsion swimming goal across water and liquid-latex basins. */
    private static final class NautilusJetSwimGoal extends Goal {
        private final PearlescentNautilusEntity nautilus;
        private Vec3 waypoint;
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

            if (this.waypoint == null
                    || this.retargetTicks <= 0
                    || this.nautilus.position().distanceToSqr(this.waypoint) < 2.0
                    || this.nautilus.horizontalCollision) {
                pickWaypoint();
            }
            if (this.waypoint == null) {
                return;
            }
            Vec3 diff = this.waypoint.subtract(this.nautilus.position());
            double len = diff.length();
            boolean inFluid = this.nautilus.isInAnyFluid();
            if (len > 0.1) {
                double baseSpeed = this.nautilus.isStartled() ? 0.24 : 0.09 + pulse * 0.10;
                double speed = inFluid ? baseSpeed : 0.08;
                Vec3 desired = inFluid
                        ? diff.scale(speed / len)
                        : new Vec3(diff.x * speed / len, this.nautilus.getDeltaMovement().y, diff.z * speed / len);
                Vec3 blended = this.nautilus.getDeltaMovement().lerp(desired, 0.14);
                this.nautilus.setDeltaMovement(blended);
                this.nautilus.faceVelocity(blended);
            }
        }

        private void pickWaypoint() {
            RandomSource rand = this.nautilus.getRandom();
            BlockPos origin = this.nautilus.blockPosition();
            BlockPos.MutableBlockPos probe = new BlockPos.MutableBlockPos();
            Level lvl = this.nautilus.level();
            for (int attempt = 0; attempt < 8; attempt++) {
                int dx = rand.nextInt(13) - 6;
                int dy = rand.nextInt(5) - 2;
                int dz = rand.nextInt(13) - 6;
                probe.set(origin.getX() + dx, origin.getY() + dy, origin.getZ() + dz);
                if (lvl.isLoaded(probe) && !lvl.getFluidState(probe).isEmpty()) {
                    this.waypoint = Vec3.atCenterOf(probe);
                    this.retargetTicks = 50 + rand.nextInt(45);
                    return;
                }
            }
            this.waypoint = new Vec3(
                    this.nautilus.getX() + (rand.nextDouble() - 0.5) * 6.0,
                    this.nautilus.getY(),
                    this.nautilus.getZ() + (rand.nextDouble() - 0.5) * 6.0
            );
            this.retargetTicks = 40 + rand.nextInt(30);
        }
    }
}
