package com.latexcraft.v3.mob.aqua.benthic;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.fluid.ModMoltenFluidV3;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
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
 * Trench Lantern Squid ({@code latexcraft:v3_trench_lantern_squid}): jet-propulsion glowing
 * deep-trench squid ({@code 22 HP}) adorned with lantern photophores along 8 articulated tentacles.
 *
 * <p>Glides and pulses through deep water, liquid latex, and liquid goo trenches via rhythmic
 * mantle jet-propulsion bursts, releasing a dazzling bioluminescent ink-latex evasion cloud when
 * startled. Strictly dedicated-server safe &amp; zero-GC hot path.
 */
public final class TrenchLanternSquidEntity extends PathfinderMob {

    public static final String ENTITY_ID = "v3_trench_lantern_squid";

    public static final double MAX_HEALTH = 22.0;
    public static final double ARMOR = 2.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FOLLOW_RANGE = 20.0;
    public static final double KNOCKBACK_RESISTANCE = 0.15;

    private static final DustParticleOptions PHOTOPHORE_CYAN_DUST =
            new DustParticleOptions(0x36E8F0, 0.76F);
    private static final DustParticleOptions INK_VIOLET_DUST =
            new DustParticleOptions(0x8E56F2, 0.84F);

    private static final EntityDataAccessor<Float> DATA_JET_PULSE =
            SynchedEntityData.defineId(TrenchLanternSquidEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_STARTLED =
            SynchedEntityData.defineId(TrenchLanternSquidEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int startledTicks;

    public TrenchLanternSquidEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 5;
        this.moveControl = new SmoothSwimmingMoveControl<>(this, 75, 12, 0.03F, 0.12F, true);
        this.lookControl = new SmoothSwimmingLookControl(this, 12);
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

    /** Returns {@code true} for water, liquid latex, and liquid goo (excluding lava &amp; molten latex). */
    public static boolean isSwimmableFluid(FluidState fs) {
        if (fs == null || fs.isEmpty() || fs.is(FluidTags.LAVA)) {
            return false;
        }
        return !ModMoltenFluidV3.isMoltenLatexFluid(fs.getType());
    }

    /** Deep-trench submerged spawn rule supporting water, liquid latex, and liquid goo columns. */
    public static boolean checkTrenchSquidSpawnRules(
            EntityType<TrenchLanternSquidEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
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
        BlockPos.MutableBlockPos below = SPAWN_CHECK_POS.get().set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(below)) {
            return false;
        }
        return isSwimmableFluid(level.getFluidState(below));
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
        this.goalSelector.addGoal(1, new TrenchJetPropulsionGoal(this));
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
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        this.probePos.set(Mth.floor(this.getX()), Mth.floor(this.getY() + 0.25), Mth.floor(this.getZ()));
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return false;
        }
        return isSwimmableFluid(lvl.getFluidState(this.probePos));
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
            this.startledTicks = 56;
            setStartled(true);
            setJetPulse(1.0F);

            // Jet propulsion dash away from threat
            Vec3 srcPos = source.getSourcePosition();
            double ax = srcPos != null ? this.getX() - srcPos.x : this.random.nextDouble() - 0.5;
            double ay = srcPos != null ? this.getY() - srcPos.y : 0.22;
            double az = srcPos != null ? this.getZ() - srcPos.z : this.random.nextDouble() - 0.5;
            double len = Math.sqrt(ax * ax + ay * ay + az * az);
            if (len > 1.0E-4) {
                double scale = 0.46 / len;
                this.setDeltaMovement(ax * scale, Math.clamp(ay * scale + 0.08, -0.20, 0.28), az * scale);
            }

            // Dazzling bioluminescent ink-latex evasion cloud
            if (source.getEntity() instanceof LivingEntity attacker && this.distanceToSqr(attacker) <= 20.25) {
                attacker.addEffect(new MobEffectInstance(MobEffects.BLINDNESS, 45, 0, false, true, true), this);
                attacker.addEffect(new MobEffectInstance(MobEffects.GLOWING, 70, 0, false, true, true), this);
            }

            if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                level.sendParticles(
                        ParticleTypes.GLOW_SQUID_INK,
                        this.getX(),
                        this.getY() + 0.35,
                        this.getZ(),
                        8,
                        0.32,
                        0.26,
                        0.32,
                        0.05
                );
                for (int i = 0; i < 6; i++) {
                    double ang = (Mth.TWO_PI * i) / 6.0;
                    level.sendParticles(
                            (i & 1) == 0 ? PHOTOPHORE_CYAN_DUST : INK_VIOLET_DUST,
                            this.getX() + Math.cos(ang) * 0.42,
                            this.getY() + 0.38,
                            this.getZ() + Math.sin(ang) * 0.42,
                            1,
                            0.08,
                            0.08,
                            0.08,
                            0.04
                    );
                }
            }
            this.playSound(ModSoundsV2.TANK_SPLASH_WHITE.get(), 0.64F, 1.18F + this.random.nextFloat() * 0.16F);
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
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
                this.setDeltaMovement(vel.x * 0.92, vel.y * 0.89, vel.z * 0.92);
            }
        } else if (inFluid && (this.tickCount % (isStartled() ? 3 : 10)) == 0) {
            this.level().addParticle(
                    ((this.tickCount / 2) & 1) == 0 ? PHOTOPHORE_CYAN_DUST : INK_VIOLET_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.62,
                    this.getY() + 0.32 + (this.random.nextDouble() - 0.5) * 0.25,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.62,
                    0.0,
                    0.022,
                    0.0
            );
        }
    }

    private void faceVelocity(double vx, double vz) {
        double horizSq = vx * vx + vz * vz;
        if (horizSq > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(vz, vx) * (180.0 / Math.PI)) - 90.0F;
            float deltaYaw = Mth.wrapDegrees(targetYaw - this.getYRot());
            float steppedYaw = this.getYRot() + Math.clamp(deltaYaw, -14.0F, 14.0F);
            this.setYRot(steppedYaw);
            this.yBodyRot = steppedYaw;
            this.yHeadRot = steppedYaw;
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V8_JELLY_PULSE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 280;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.TANK_SPLASH_WHITE.get(), 0.18F, 1.32F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.56F;
    }

    /** Rhythmic mantle jet-propulsion deep-trench swimming goal across water and liquid latex. */
    private static final class TrenchJetPropulsionGoal extends Goal {
        private final TrenchLanternSquidEntity squid;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;
        private int pulseTimer;

        private TrenchJetPropulsionGoal(TrenchLanternSquidEntity squid) {
            this.squid = squid;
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
            this.pulseTimer = (this.pulseTimer + 1) % 30;
            float pulse = this.pulseTimer < 10
                    ? Mth.sin((this.pulseTimer / 10.0F) * Mth.PI)
                    : 0.0F;
            this.squid.setJetPulse(this.squid.isStartled() ? Math.max(0.75F, pulse) : pulse);

            double dx = this.waypointX - this.squid.getX();
            double dy = this.waypointY - this.squid.getY();
            double dz = this.waypointZ - this.squid.getZ();
            double lenSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasWaypoint
                    || this.retargetTicks <= 0
                    || lenSq < 2.25
                    || this.squid.horizontalCollision) {
                pickWaypoint();
                dx = this.waypointX - this.squid.getX();
                dy = this.waypointY - this.squid.getY();
                dz = this.waypointZ - this.squid.getZ();
                lenSq = dx * dx + dy * dy + dz * dz;
            }
            if (!this.hasWaypoint) {
                return;
            }
            boolean inFluid = this.squid.isInAnyFluid();
            if (lenSq > 0.01) {
                double len = Math.sqrt(lenSq);
                double baseSpeed = this.squid.isStartled() ? 0.28 : 0.08 + pulse * 0.14;
                double speed = inFluid ? baseSpeed : 0.07;
                double scale = speed / len;
                Vec3 cur = this.squid.getDeltaMovement();
                double desiredX = dx * scale;
                double desiredY = inFluid ? dy * scale : cur.y;
                double desiredZ = dz * scale;
                double nx = Mth.lerp(0.16, cur.x, desiredX);
                double ny = Mth.lerp(0.16, cur.y, desiredY);
                double nz = Mth.lerp(0.16, cur.z, desiredZ);
                this.squid.setDeltaMovement(nx, ny, nz);
                this.squid.faceVelocity(nx, nz);
            }
        }

        private void pickWaypoint() {
            RandomSource rand = this.squid.getRandom();
            int ox = this.squid.getBlockX();
            int oy = this.squid.getBlockY();
            int oz = this.squid.getBlockZ();
            BlockPos.MutableBlockPos probe = this.squid.probePos;
            Level lvl = this.squid.level();
            for (int attempt = 0; attempt < 8; attempt++) {
                int dx = rand.nextInt(15) - 7;
                // Slightly bias downward/benthic cruising near deep trench floors
                int dy = rand.nextInt(7) - 3;
                int dz = rand.nextInt(15) - 7;
                probe.set(ox + dx, oy + dy, oz + dz);
                if (!lvl.isOutsideBuildHeight(probe)
                        && lvl.isLoaded(probe)
                        && isSwimmableFluid(lvl.getFluidState(probe))) {
                    this.waypointX = probe.getX() + 0.5;
                    this.waypointY = probe.getY() + 0.5;
                    this.waypointZ = probe.getZ() + 0.5;
                    this.hasWaypoint = true;
                    this.retargetTicks = 48 + rand.nextInt(44);
                    return;
                }
            }
            this.waypointX = this.squid.getX() + (rand.nextDouble() - 0.5) * 6.0;
            this.waypointY = this.squid.getY();
            this.waypointZ = this.squid.getZ() + (rand.nextDouble() - 0.5) * 6.0;
            this.hasWaypoint = true;
            this.retargetTicks = 40 + rand.nextInt(30);
        }
    }
}
