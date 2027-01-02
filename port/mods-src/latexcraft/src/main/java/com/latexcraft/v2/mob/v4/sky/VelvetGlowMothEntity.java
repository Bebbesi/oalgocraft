package com.latexcraft.v2.mob.v4.sky;

import com.latexcraft.ModSounds;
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
import net.minecraft.world.entity.Mob;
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
import net.minecraft.world.level.levelgen.Heightmap;

/**
 * Velvet Glow Moth ({@code latexcraft:velvet_glow_moth}): peaceful bioluminescent rose-violet
 * latex moth that flutters with articulated 2-pair wings, seeks out glowing blocks and neon tubes,
 * and sheds soft bioluminescent dust motes.
 */
public final class VelvetGlowMothEntity extends PathfinderMob {
    public static final String ENTITY_ID = "velvet_glow_moth";

    public static final double MAX_HEALTH = 8.0;
    public static final double MOVEMENT_SPEED = 0.24;
    public static final double FLYING_SPEED = 0.34;
    public static final double FOLLOW_RANGE = 16.0;

    private static final int LIGHT_EMISSION_THRESHOLD = 10;

    private static final DustParticleOptions ROSE_DUST = new DustParticleOptions(0xF264C8, 0.62F);
    private static final DustParticleOptions VIOLET_DUST = new DustParticleOptions(0xAC56F4, 0.56F);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private static final EntityDataAccessor<Boolean> DATA_ORBITING_LIGHT =
            SynchedEntityData.defineId(VelvetGlowMothEntity.class, EntityDataSerializers.BOOLEAN);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private double cachedGroundY = Double.NaN;
    private double targetLightX;
    private double targetLightY;
    private double targetLightZ;
    private boolean hasLightTarget;

    public VelvetGlowMothEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 2;
        this.moveControl = new FlyingMoveControl<>(this, 24, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Mob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkGlowMothSpawnRules(
            EntityType<VelvetGlowMothEntity> entityType,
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
        BlockPos.MutableBlockPos scratch = SPAWN_CHECK_POS.get();
        scratch.set(pos.getX(), pos.getY() + 1, pos.getZ());
        return level.getBlockState(pos).isAir() && level.getBlockState(scratch).isAir();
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
        builder.define(DATA_ORBITING_LIGHT, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new MothSeekLightGoal(this));
        this.goalSelector.addGoal(2, new MothAmbientFlutterGoal(this));
    }

    public boolean isOrbitingLight() {
        return this.entityData.get(DATA_ORBITING_LIGHT);
    }

    private void setOrbitingLight(boolean orbiting) {
        if (this.entityData.get(DATA_ORBITING_LIGHT) != orbiting) {
            this.entityData.set(DATA_ORBITING_LIGHT, orbiting);
        }
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Aerial ambient moth: immune to fall damage
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (!this.level().isClientSide()) {
            this.setNoGravity(true);
            if (Double.isNaN(this.cachedGroundY) || (this.tickCount % 10) == 0) {
                this.cachedGroundY = sampleGroundY(this.getX(), this.getZ());
            }
            if ((this.tickCount % 8) == 0) {
                enforceAltitudeBand();
            }
        } else {
            spawnMothDust();
        }
    }

    private double sampleGroundY(double x, double z) {
        Level lvl = this.level();
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        int py = Math.clamp(Mth.floor(this.getY()), lvl.getMinY() + 1, lvl.getMaxY() - 2);
        this.probePos.set(bx, py, bz);
        if (!lvl.isLoaded(this.probePos)) {
            return Double.isNaN(this.cachedGroundY) ? this.getY() - 2.0 : this.cachedGroundY;
        }
        return Math.max(lvl.getMinY() + 2, lvl.getHeight(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES, bx, bz));
    }

    private void enforceAltitudeBand() {
        double minY = Math.max(this.level().getMinY() + 4.0, this.cachedGroundY + 1.2);
        double maxY = Math.min(this.level().getMaxY() - 10.0, this.cachedGroundY + 7.5);
        double vx = this.getDeltaMovement().x;
        double vy = this.getDeltaMovement().y;
        double vz = this.getDeltaMovement().z;
        if (this.getY() < minY || this.isInWater()) {
            this.setDeltaMovement(vx * 0.9, Math.max(vy, 0.16), vz * 0.9);
        } else if (this.getY() > maxY) {
            this.setDeltaMovement(vx * 0.9, Math.min(vy, -0.14), vz * 0.9);
        }
    }

    private void steerTowards(double tx, double ty, double tz, double speed) {
        double dx = tx - this.getX();
        double dy = ty - this.getY();
        double dz = tz - this.getZ();
        double distSq = dx * dx + dy * dy + dz * dz;
        if (distSq < 1.0E-4) {
            return;
        }
        double invLen = speed / Math.sqrt(distSq);
        double vx = Mth.lerp(0.20, this.getDeltaMovement().x, dx * invLen);
        double vy = Mth.lerp(0.20, this.getDeltaMovement().y, dy * invLen);
        double vz = Mth.lerp(0.20, this.getDeltaMovement().z, dz * invLen);
        this.setDeltaMovement(vx, vy, vz);

        double horizSq = vx * vx + vz * vz;
        if (horizSq > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(vz, vx) * (180.0 / Math.PI)) - 90.0F;
            float deltaYaw = Mth.wrapDegrees(targetYaw - this.getYRot());
            float nextYaw = this.getYRot() + Math.clamp(deltaYaw, -14.0F, 14.0F);
            this.setYRot(nextYaw);
            this.yBodyRot = nextYaw;
            this.yHeadRot = nextYaw;
        }
    }

    /** Zero-alloc local scan for nearby emissive blocks (neon tubes, specimen jars, crystals, lanterns). */
    private boolean scanForGlowingBlock() {
        Level lvl = this.level();
        int cx = Mth.floor(this.getX());
        int cy = Mth.floor(this.getY());
        int cz = Mth.floor(this.getZ());
        int minY = Math.max(lvl.getMinY() + 1, cy - 3);
        int maxY = Math.min(lvl.getMaxY() - 2, cy + 3);
        double bestDistSq = Double.MAX_VALUE;
        boolean found = false;
        for (int dy = minY; dy <= maxY; dy++) {
            for (int dz = -5; dz <= 5; dz += 2) {
                for (int dx = -5; dx <= 5; dx += 2) {
                    int bx = cx + dx;
                    int bz = cz + dz;
                    this.probePos.set(bx, dy, bz);
                    if (!lvl.isLoaded(this.probePos)) {
                        continue;
                    }
                    BlockState state = lvl.getBlockState(this.probePos);
                    if (state.getLightEmission(lvl, this.probePos) >= LIGHT_EMISSION_THRESHOLD) {
                        double dSq = (bx + 0.5 - this.getX()) * (bx + 0.5 - this.getX())
                                + (dy + 0.5 - this.getY()) * (dy + 0.5 - this.getY())
                                + (bz + 0.5 - this.getZ()) * (bz + 0.5 - this.getZ());
                        if (dSq < bestDistSq) {
                            bestDistSq = dSq;
                            this.targetLightX = bx + 0.5;
                            this.targetLightY = dy + 0.9;
                            this.targetLightZ = bz + 0.5;
                            found = true;
                        }
                    }
                }
            }
        }
        this.hasLightTarget = found;
        return found;
    }

    private void spawnMothDust() {
        if ((this.tickCount % 6) != 0) {
            return;
        }
        double ox = (this.random.nextDouble() - 0.5) * 0.45;
        double oy = (this.random.nextDouble() - 0.5) * 0.25 + 0.22;
        double oz = (this.random.nextDouble() - 0.5) * 0.45;
        this.level().addParticle(
                (this.tickCount % 12) == 0 ? ROSE_DUST : VIOLET_DUST,
                this.getX() + ox,
                this.getY() + oy,
                this.getZ() + oz,
                0.0,
                -0.008,
                0.0
        );
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V4_MOTH_FLUTTER.get();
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
        return ModSounds.LATEX_SQUEAK.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.DIM_CRYSTAL_CHIME.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.42F;
    }

    /** Attracted to nearby glowing blocks and neon tubes, orbiting gracefully around them. */
    private static final class MothSeekLightGoal extends Goal {
        private final VelvetGlowMothEntity moth;
        private int scanCooldown;
        private int orbitTicks;
        private float orbitAngle;

        private MothSeekLightGoal(VelvetGlowMothEntity moth) {
            this.moth = moth;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            if (this.scanCooldown > 0) {
                this.scanCooldown--;
                return false;
            }
            this.scanCooldown = 40 + this.moth.random.nextInt(30);
            return this.moth.scanForGlowingBlock();
        }

        @Override
        public boolean canContinueToUse() {
            return this.moth.hasLightTarget && this.orbitTicks > 0;
        }

        @Override
        public void start() {
            this.orbitTicks = 90 + this.moth.random.nextInt(80);
            this.orbitAngle = this.moth.random.nextFloat() * Mth.TWO_PI;
            this.moth.setOrbitingLight(true);
        }

        @Override
        public void stop() {
            this.moth.setOrbitingLight(false);
            this.moth.hasLightTarget = false;
        }

        @Override
        public void tick() {
            this.orbitTicks--;
            this.orbitAngle += 0.11F;
            double ox = this.moth.targetLightX + Math.cos(this.orbitAngle) * 1.45;
            double oy = this.moth.targetLightY + Math.sin(this.orbitAngle * 1.7F) * 0.45;
            double oz = this.moth.targetLightZ + Math.sin(this.orbitAngle) * 1.45;
            this.moth.steerTowards(ox, oy, oz, 0.16);
        }
    }

    /** Serene ambient fluttering wander through the twilight canopy. */
    private static final class MothAmbientFlutterGoal extends Goal {
        private final VelvetGlowMothEntity moth;
        private double wpX;
        private double wpY;
        private double wpZ;
        private int retargetTicks;

        private MothAmbientFlutterGoal(VelvetGlowMothEntity moth) {
            this.moth = moth;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return !this.moth.isOrbitingLight();
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.wpX - this.moth.getX();
            double dy = this.wpY - this.moth.getY();
            double dz = this.wpZ - this.moth.getZ();
            if (this.retargetTicks <= 0 || (dx * dx + dy * dy + dz * dz) < 1.2) {
                pickWaypoint();
            }
            this.moth.steerTowards(this.wpX, this.wpY, this.wpZ, 0.15);
        }

        private void pickWaypoint() {
            this.retargetTicks = 35 + this.moth.random.nextInt(40);
            double ang = this.moth.random.nextDouble() * Mth.TWO_PI;
            double rad = 3.0 + this.moth.random.nextDouble() * 5.0;
            double baseY = Double.isNaN(this.moth.cachedGroundY) ? this.moth.getY() : this.moth.cachedGroundY;
            this.wpX = this.moth.getX() + Math.cos(ang) * rad;
            this.wpY = Math.clamp(
                    baseY + 2.0 + this.moth.random.nextDouble() * 3.8,
                    this.moth.level().getMinY() + 4.0,
                    this.moth.level().getMaxY() - 10.0
            );
            this.wpZ = this.moth.getZ() + Math.sin(ang) * rad;
        }
    }
}
