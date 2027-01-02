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
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Abyssal Star Jelly ({@code latexcraft:v3_abyssal_star_jelly}, {@code 10 HP}): peaceful,
 * floating 5-pointed star-shaped bioluminescent medusa drifting in serene cyan/violet pulse
 * constellations across abyssal seas, coral reefs, and bioluminescent lagoons.
 *
 * <p>Zero-GC tick/drift loops, guarded {@link SynchedEntityData} writes, {@link LatexSoundThrottle}
 * ambient anti-chorus gating, and strict dedicated-server side safety.
 */
public final class AbyssalStarJellyEntity extends PathfinderMob {

    public static final String ENTITY_ID = "v3_abyssal_star_jelly";

    public static final double MAX_HEALTH = 10.0;
    public static final double MOVEMENT_SPEED = 0.20;
    public static final double FLYING_SPEED = 0.24;
    public static final double FOLLOW_RANGE = 16.0;
    public static final double KNOCKBACK_RESISTANCE = 0.20;

    public static final int AMBIENT_SOUND_INTERVAL = 340;
    public static final float SOUND_VOLUME = 0.45F;
    public static final int PULSE_PERIOD_TICKS = 40;
    public static final int EVADE_FLASH_TICKS = 50;

    private static final DustParticleOptions CYAN_ASTRAL_PULSE =
            new DustParticleOptions(0x46E2EC, 0.68F);
    private static final DustParticleOptions VIOLET_ASTRAL_PULSE =
            new DustParticleOptions(0xA468EE, 0.66F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(AbyssalStarJellyEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_PULSE_STRENGTH =
            SynchedEntityData.defineId(AbyssalStarJellyEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private double cachedSurfaceY = Double.NaN;
    private int evadeTicks;
    private double evadeDirX;
    private double evadeDirZ;
    private int lastBurstTick = -10;

    public AbyssalStarJellyEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 3;
        this.moveControl = new FlyingMoveControl<>(this, 14, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    /** Spawn rule allowing submerged or low-hovering medusa placement over habitable cool liquids. */
    public static boolean checkStarJellySpawnRules(
            EntityType<AbyssalStarJellyEntity> entityType,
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
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos check = SPAWN_CHECK_POS.get();
        check.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (!level.isOutsideBuildHeight(check)
                && AquaAmbientFluidHelper.isHabitableFluid(level.getFluidState(check))) {
            return true;
        }
        check.set(pos.getX(), pos.getY() - 2, pos.getZ());
        return !level.isOutsideBuildHeight(check)
                && AquaAmbientFluidHelper.isHabitableFluid(level.getFluidState(check));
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
        builder.define(DATA_IN_LIQUID, Boolean.TRUE);
        builder.define(DATA_PULSE_STRENGTH, 0.75F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new StarJellyEvadePulseGoal(this));
        this.goalSelector.addGoal(2, new StarJellyConstellationGoal(this));
        this.goalSelector.addGoal(3, new StarJellyPulseDriftGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 10.0F));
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
        // Buoyant floating star medusa: immune to fall impact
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
                this.level(), this.probePos, this.getX(), this.getY() + 0.28, this.getZ());
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getPulseStrength() {
        return Math.clamp(this.entityData.get(DATA_PULSE_STRENGTH), 0.40F, 1.40F);
    }

    private void setSyncedInLiquid(boolean inLiquid) {
        if (this.entityData.get(DATA_IN_LIQUID) != inLiquid) {
            this.entityData.set(DATA_IN_LIQUID, inLiquid);
        }
    }

    private void setPulseStrength(float strength) {
        float clamped = Math.clamp(strength, 0.40F, 1.40F);
        float quantized = Math.round(clamped * 4.0F) * 0.25F;
        if (Math.abs(this.entityData.get(DATA_PULSE_STRENGTH) - quantized) >= 0.05F) {
            this.entityData.set(DATA_PULSE_STRENGTH, quantized);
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
            this.evadeTicks = EVADE_FLASH_TICKS;
            setPulseStrength(1.25F);
            if (source.getEntity() != null) {
                double dx = this.getX() - source.getEntity().getX();
                double dz = this.getZ() - source.getEntity().getZ();
                double len = Math.hypot(dx, dz);
                if (len > 0.05) {
                    this.evadeDirX = dx / len;
                    this.evadeDirZ = dz / len;
                } else {
                    double ang = this.random.nextDouble() * Mth.TWO_PI;
                    this.evadeDirX = Math.cos(ang);
                    this.evadeDirZ = Math.sin(ang);
                }
            } else {
                double ang = this.random.nextDouble() * Mth.TWO_PI;
                this.evadeDirX = Math.cos(ang);
                this.evadeDirZ = Math.sin(ang);
            }
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 42.0)) {
                serverLevel.sendParticles(
                        CYAN_ASTRAL_PULSE,
                        this.getX(),
                        this.getY() + 0.45,
                        this.getZ(),
                        4,
                        0.28,
                        0.20,
                        0.28,
                        0.02
                );
                serverLevel.sendParticles(
                        VIOLET_ASTRAL_PULSE,
                        this.getX(),
                        this.getY() + 0.45,
                        this.getZ(),
                        4,
                        0.28,
                        0.20,
                        0.28,
                        0.02
                );
            }
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
        if (this.level().isClientSide()) {
            spawnAstralPulseParticles();
            return;
        }

        this.setNoGravity(true);
        if (this.evadeTicks > 0) {
            this.evadeTicks--;
            if (this.evadeTicks == 0) {
                setPulseStrength(0.75F);
            }
        }

        boolean liquid = isInAnyLiquid();
        setSyncedInLiquid(liquid);

        if (Double.isNaN(this.cachedSurfaceY) || (this.tickCount % 10) == 0) {
            this.cachedSurfaceY = sampleSurfaceY(this.getX(), this.getZ());
        }
        if ((this.tickCount % 6) == 0) {
            enforceBuoyancyEnvelope(liquid);
        }

        Vec3 v = this.getDeltaMovement();
        this.setDeltaMovement(v.x * 0.94, v.y * 0.93, v.z * 0.94);
    }

    private double sampleSurfaceY(double x, double z) {
        Level lvl = this.level();
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        int py = Math.clamp(Mth.floor(this.getY()), lvl.getMinY() + 1, lvl.getMaxY() - 2);
        this.probePos.set(bx, py, bz);
        if (!lvl.isLoaded(this.probePos)) {
            return Double.isNaN(this.cachedSurfaceY) ? this.getY() : this.cachedSurfaceY;
        }
        return Math.max(lvl.getMinY() + 2, lvl.getHeight(Heightmap.Types.WORLD_SURFACE, bx, bz));
    }

    private void enforceBuoyancyEnvelope(boolean inLiquid) {
        Level lvl = this.level();
        double minY = lvl.getMinY() + 4.0;
        double maxY = lvl.getMaxY() - 10.0;
        Vec3 v = this.getDeltaMovement();
        if (this.getY() < minY) {
            this.setDeltaMovement(v.x * 0.9, Math.max(v.y, 0.14), v.z * 0.9);
            return;
        }
        if (this.getY() > maxY) {
            this.setDeltaMovement(v.x * 0.9, Math.min(v.y, -0.14), v.z * 0.9);
            return;
        }
        // Keep away from lava / molten latex below
        this.probePos.set(Mth.floor(this.getX()), Mth.floor(this.getY() - 1.2), Mth.floor(this.getZ()));
        if (lvl.isLoaded(this.probePos) && AquaAmbientFluidHelper.isHazardousFluid(lvl.getFluidState(this.probePos))) {
            this.setDeltaMovement(v.x, Math.max(v.y, 0.16), v.z);
            return;
        }
        if (!inLiquid && !Double.isNaN(this.cachedSurfaceY)) {
            double maxHoverY = this.cachedSurfaceY + 3.2;
            if (this.getY() > maxHoverY) {
                this.setDeltaMovement(v.x, Mth.lerp(0.22, v.y, -0.09), v.z);
            }
        }
    }

    private void spawnAstralPulseParticles() {
        int stride = this.getPulseStrength() > 1.0F ? 6 : 10;
        if ((this.tickCount % stride) != 0) {
            return;
        }
        double ang = this.tickCount * 0.28;
        DustParticleOptions dust = ((this.tickCount / stride) & 1) == 0 ? CYAN_ASTRAL_PULSE : VIOLET_ASTRAL_PULSE;
        this.level().addParticle(
                dust,
                this.getX() + Math.cos(ang) * 0.34,
                this.getY() + 0.42,
                this.getZ() + Math.sin(ang) * 0.34,
                0.0,
                -0.012,
                0.0
        );
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V8_JELLY_PULSE.get();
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
        return ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.DIM_CRYSTAL_CHIME.get();
    }

    @Override
    protected float getSoundVolume() {
        return SOUND_VOLUME;
    }

    /** Gentle bioluminescent flare-and-glide away from harm. */
    private static final class StarJellyEvadePulseGoal extends Goal {
        private final AbyssalStarJellyEntity jelly;
        private int pulseCooldown;

        private StarJellyEvadePulseGoal(AbyssalStarJellyEntity jelly) {
            this.jelly = jelly;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.jelly.evadeTicks > 0;
        }

        @Override
        public boolean canContinueToUse() {
            return this.jelly.evadeTicks > 0;
        }

        @Override
        public void start() {
            this.pulseCooldown = 0;
        }

        @Override
        public void tick() {
            if (this.pulseCooldown > 0) {
                this.pulseCooldown--;
                return;
            }
            this.pulseCooldown = 14;
            double thrust = this.jelly.isInAnyLiquid() ? 0.24 : 0.16;
            this.jelly.setDeltaMovement(
                    this.jelly.evadeDirX * thrust,
                    0.09,
                    this.jelly.evadeDirZ * thrust
            );
        }
    }

    /** Keeps star jellies drifting in loose, dreamy bioluminescent constellations without crowding. */
    private static final class StarJellyConstellationGoal extends Goal {
        private final AbyssalStarJellyEntity jelly;
        private int cooldown;
        private double dirX;
        private double dirY;
        private double dirZ;

        private StarJellyConstellationGoal(AbyssalStarJellyEntity jelly) {
            this.jelly = jelly;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            if (this.jelly.evadeTicks > 0) {
                return false;
            }
            if (this.cooldown > 0) {
                this.cooldown--;
                return false;
            }
            this.cooldown = 36 + this.jelly.random.nextInt(24);
            return computeConstellationVector();
        }

        @Override
        public boolean canContinueToUse() {
            return false;
        }

        @Override
        public void start() {
            double thrust = this.jelly.isInAnyLiquid() ? 0.16 : 0.11;
            this.jelly.setDeltaMovement(this.dirX * thrust, this.dirY * thrust, this.dirZ * thrust);
        }

        private boolean computeConstellationVector() {
            Level lvl = this.jelly.level();
            AABB box = this.jelly.getBoundingBox().inflate(10.0, 5.0, 10.0);
            List<AbyssalStarJellyEntity> peers = lvl.getEntitiesOfClass(
                    AbyssalStarJellyEntity.class,
                    box,
                    other -> other != this.jelly && other.isAlive()
            );
            if (peers.isEmpty()) {
                return false;
            }
            double sumX = 0.0;
            double sumY = 0.0;
            double sumZ = 0.0;
            double sepX = 0.0;
            double sepY = 0.0;
            double sepZ = 0.0;
            int count = Math.min(peers.size(), 6);
            for (int i = 0; i < count; i++) {
                AbyssalStarJellyEntity p = peers.get(i);
                sumX += p.getX();
                sumY += p.getY();
                sumZ += p.getZ();
                double dx = this.jelly.getX() - p.getX();
                double dy = this.jelly.getY() - p.getY();
                double dz = this.jelly.getZ() - p.getZ();
                double dSq = dx * dx + dy * dy + dz * dz;
                double w = AquaAmbientFluidHelper.computeSeparationWeight(dSq, 2.6);
                if (w > 0.0 && dSq > 1.0E-5) {
                    double inv = w / Math.sqrt(dSq);
                    sepX += dx * inv;
                    sepY += dy * inv;
                    sepZ += dz * inv;
                }
            }
            double invC = 1.0 / (double) count;
            double vx = (sumX * invC - this.jelly.getX()) * 0.28 + sepX * 1.65;
            double vy = (sumY * invC - this.jelly.getY()) * 0.22 + sepY * 0.90;
            double vz = (sumZ * invC - this.jelly.getZ()) * 0.28 + sepZ * 1.65;
            double len = Math.sqrt(vx * vx + vy * vy + vz * vz);
            if (len < 0.15) {
                return false;
            }
            this.dirX = vx / len;
            this.dirY = vy / len;
            this.dirZ = vz / len;
            return true;
        }
    }

    /** Rhythmic bell-contraction ambient drift goal. */
    private static final class StarJellyPulseDriftGoal extends Goal {
        private final AbyssalStarJellyEntity jelly;
        private int pulseTimer;
        private double dirX;
        private double dirY;
        private double dirZ;

        private StarJellyPulseDriftGoal(AbyssalStarJellyEntity jelly) {
            this.jelly = jelly;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.jelly.evadeTicks <= 0;
        }

        @Override
        public void start() {
            this.pulseTimer = 10;
            pickPulseDirection();
            this.jelly.setPulseStrength(0.75F);
        }

        @Override
        public void tick() {
            this.pulseTimer--;
            if (this.pulseTimer <= 0) {
                this.pulseTimer = PULSE_PERIOD_TICKS;
                pickPulseDirection();
                double thrust = this.jelly.isInAnyLiquid() ? 0.17 : 0.11;
                this.jelly.setDeltaMovement(this.dirX * thrust, this.dirY * thrust, this.dirZ * thrust);
            }
        }

        private void pickPulseDirection() {
            double ang = this.jelly.random.nextDouble() * Mth.TWO_PI;
            this.dirX = Math.cos(ang) * 0.85;
            this.dirZ = Math.sin(ang) * 0.85;
            double vertBias = this.jelly.isInAnyLiquid() ? 0.18 : -0.05;
            this.dirY = (this.jelly.random.nextDouble() - 0.5) * 0.55 + vertBias;
            double len = Math.sqrt(this.dirX * this.dirX + this.dirY * this.dirY + this.dirZ * this.dirZ);
            if (len > 1.0E-4) {
                this.dirX /= len;
                this.dirY /= len;
                this.dirZ /= len;
            }
        }
    }
}
