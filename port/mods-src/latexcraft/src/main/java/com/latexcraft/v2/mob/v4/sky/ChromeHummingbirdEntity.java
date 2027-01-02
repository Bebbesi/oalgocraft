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
import net.minecraft.tags.BlockTags;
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
 * Chrome Hummingbird ({@code latexcraft:chrome_hummingbird}): tiny peaceful iridescent
 * metallic-chrome hovering bird with rapid-beating wings and a needle beak that darts swiftly
 * between dimension blossoms and hovers to sip bioluminescent nectar.
 */
public final class ChromeHummingbirdEntity extends PathfinderMob {
    public static final String ENTITY_ID = "chrome_hummingbird";

    public static final double MAX_HEALTH = 6.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FLYING_SPEED = 0.44;
    public static final double FOLLOW_RANGE = 16.0;

    private static final DustParticleOptions CHROME_GLINT = new DustParticleOptions(0x6AF4FF, 0.48F);
    private static final DustParticleOptions ROSE_NECTAR = new DustParticleOptions(0xF068BE, 0.46F);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private static final EntityDataAccessor<Boolean> DATA_HOVERING =
            SynchedEntityData.defineId(ChromeHummingbirdEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_SIPPING =
            SynchedEntityData.defineId(ChromeHummingbirdEntity.class, EntityDataSerializers.BOOLEAN);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private double cachedGroundY = Double.NaN;
    private double floraX;
    private double floraY;
    private double floraZ;
    private boolean hasFloraTarget;

    public ChromeHummingbirdEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 2;
        this.moveControl = new FlyingMoveControl<>(this, 30, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Mob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkHummingbirdSpawnRules(
            EntityType<ChromeHummingbirdEntity> entityType,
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
        builder.define(DATA_HOVERING, Boolean.FALSE);
        builder.define(DATA_SIPPING, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new HummingbirdFloraDartGoal(this));
        this.goalSelector.addGoal(2, new HummingbirdAmbientDartGoal(this));
    }

    public boolean isHovering() {
        return this.entityData.get(DATA_HOVERING);
    }

    private void setHovering(boolean hovering) {
        if (this.entityData.get(DATA_HOVERING) != hovering) {
            this.entityData.set(DATA_HOVERING, hovering);
        }
    }

    public boolean isSipping() {
        return this.entityData.get(DATA_SIPPING);
    }

    private void setSipping(boolean sipping) {
        if (this.entityData.get(DATA_SIPPING) != sipping) {
            this.entityData.set(DATA_SIPPING, sipping);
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
        // Aerial hovering bird: immune to fall damage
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
                enforceCanopyBand();
            }
        } else {
            spawnChromeSparkles();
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

    private void enforceCanopyBand() {
        double minY = Math.max(this.level().getMinY() + 4.0, this.cachedGroundY + 1.0);
        double maxY = Math.min(this.level().getMaxY() - 10.0, this.cachedGroundY + 8.5);
        double vx = this.getDeltaMovement().x;
        double vy = this.getDeltaMovement().y;
        double vz = this.getDeltaMovement().z;
        if (this.getY() < minY || this.isInWater()) {
            this.setDeltaMovement(vx * 0.85, Math.max(vy, 0.22), vz * 0.85);
        } else if (this.getY() > maxY) {
            this.setDeltaMovement(vx * 0.85, Math.min(vy, -0.18), vz * 0.85);
        }
    }

    private void facePoint(double tx, double tz) {
        double dx = tx - this.getX();
        double dz = tz - this.getZ();
        if ((dx * dx + dz * dz) > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(dz, dx) * (180.0 / Math.PI)) - 90.0F;
            float deltaYaw = Mth.wrapDegrees(targetYaw - this.getYRot());
            float nextYaw = this.getYRot() + Math.clamp(deltaYaw, -22.0F, 22.0F);
            this.setYRot(nextYaw);
            this.yBodyRot = nextYaw;
            this.yHeadRot = nextYaw;
        }
    }

    private void dartTowards(double tx, double ty, double tz, double speed) {
        double dx = tx - this.getX();
        double dy = ty - this.getY();
        double dz = tz - this.getZ();
        double distSq = dx * dx + dy * dy + dz * dz;
        if (distSq < 1.0E-4) {
            this.setDeltaMovement(0.0, 0.0, 0.0);
            return;
        }
        double invLen = speed / Math.sqrt(distSq);
        double vx = Mth.lerp(0.32, this.getDeltaMovement().x, dx * invLen);
        double vy = Mth.lerp(0.32, this.getDeltaMovement().y, dy * invLen);
        double vz = Mth.lerp(0.32, this.getDeltaMovement().z, dz * invLen);
        this.setDeltaMovement(vx, vy, vz);
        facePoint(this.getX() + vx, this.getZ() + vz);
    }

    /** Zero-alloc local flora scan for flowers and glowing non-solid dimension blossoms/bushes. */
    private boolean scanForNearbyFlora() {
        Level lvl = this.level();
        int cx = Mth.floor(this.getX());
        int cy = Mth.floor(this.getY());
        int cz = Mth.floor(this.getZ());
        int minY = Math.max(lvl.getMinY() + 1, cy - 3);
        int maxY = Math.min(lvl.getMaxY() - 2, cy + 3);
        double bestDistSq = Double.MAX_VALUE;
        boolean found = false;
        for (int dy = minY; dy <= maxY; dy++) {
            for (int dz = -6; dz <= 6; dz += 2) {
                for (int dx = -6; dx <= 6; dx += 2) {
                    int bx = cx + dx;
                    int bz = cz + dz;
                    this.probePos.set(bx, dy, bz);
                    if (!lvl.isLoaded(this.probePos)) {
                        continue;
                    }
                    BlockState state = lvl.getBlockState(this.probePos);
                    if (state.isAir()) {
                        continue;
                    }
                    boolean isFlora = state.is(BlockTags.FLOWERS)
                            || (!state.isCollisionShapeFullBlock(lvl, this.probePos)
                                    && state.getLightEmission(lvl, this.probePos) >= 4);
                    if (isFlora) {
                        double dSq = (bx + 0.5 - this.getX()) * (bx + 0.5 - this.getX())
                                + (dy + 0.5 - this.getY()) * (dy + 0.5 - this.getY())
                                + (bz + 0.5 - this.getZ()) * (bz + 0.5 - this.getZ());
                        if (dSq > 1.5 && dSq < bestDistSq) {
                            bestDistSq = dSq;
                            this.floraX = bx + 0.5;
                            this.floraY = dy + 0.75;
                            this.floraZ = bz + 0.5;
                            found = true;
                        }
                    }
                }
            }
        }
        this.hasFloraTarget = found;
        return found;
    }

    private void spawnChromeSparkles() {
        int interval = isSipping() ? 4 : 9;
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ox = (this.random.nextDouble() - 0.5) * 0.35;
        double oy = (this.random.nextDouble() - 0.5) * 0.20 + 0.20;
        double oz = (this.random.nextDouble() - 0.5) * 0.35;
        this.level().addParticle(
                isSipping() ? ROSE_NECTAR : CHROME_GLINT,
                this.getX() + ox,
                this.getY() + oy,
                this.getZ() + oz,
                0.0,
                0.005,
                0.0
        );
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V4_HUMMINGBIRD_CHIRP.get();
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
        return ModSoundsV2.SWOOPER_HURT.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.38F;
    }

    @Override
    public float getVoicePitch() {
        return 1.55F + (this.random.nextFloat() - 0.5F) * 0.20F;
    }

    /** Darts swiftly to nearby flora, hovers in place sipping nectar, then zips onward. */
    private static final class HummingbirdFloraDartGoal extends Goal {
        private final ChromeHummingbirdEntity bird;
        private int scanCooldown;
        private int hoverTicks;
        private double hoverStandX;
        private double hoverStandZ;

        private HummingbirdFloraDartGoal(ChromeHummingbirdEntity bird) {
            this.bird = bird;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            if (this.scanCooldown > 0) {
                this.scanCooldown--;
                return false;
            }
            this.scanCooldown = 35 + this.bird.random.nextInt(35);
            return this.bird.scanForNearbyFlora();
        }

        @Override
        public boolean canContinueToUse() {
            return this.bird.hasFloraTarget && this.hoverTicks > 0;
        }

        @Override
        public void start() {
            this.hoverTicks = 55 + this.bird.random.nextInt(35);
            double ang = this.bird.random.nextDouble() * Mth.TWO_PI;
            this.hoverStandX = this.bird.floraX + Math.cos(ang) * 0.85;
            this.hoverStandZ = this.bird.floraZ + Math.sin(ang) * 0.85;
            this.bird.setHovering(false);
            this.bird.setSipping(false);
        }

        @Override
        public void stop() {
            this.bird.setHovering(false);
            this.bird.setSipping(false);
            this.bird.hasFloraTarget = false;
        }

        @Override
        public void tick() {
            this.hoverTicks--;
            double dx = this.hoverStandX - this.bird.getX();
            double dy = this.bird.floraY - this.bird.getY();
            double dz = this.hoverStandZ - this.bird.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;
            if (distSq > 0.30) {
                this.bird.setHovering(false);
                this.bird.setSipping(false);
                this.bird.dartTowards(this.hoverStandX, this.bird.floraY, this.hoverStandZ, 0.34);
            } else {
                this.bird.setHovering(true);
                this.bird.setSipping(true);
                double bobY = Math.sin(this.bird.tickCount * 0.35) * 0.025;
                this.bird.setDeltaMovement(dx * 0.25, dy * 0.25 + bobY, dz * 0.25);
                this.bird.facePoint(this.bird.floraX, this.bird.floraZ);
            }
        }
    }

    /** Alternates brisk curved darts with crisp mid-air hovers when no flora is targeted. */
    private static final class HummingbirdAmbientDartGoal extends Goal {
        private final ChromeHummingbirdEntity bird;
        private double wpX;
        private double wpY;
        private double wpZ;
        private int stateTicks;
        private boolean pausing;

        private HummingbirdAmbientDartGoal(ChromeHummingbirdEntity bird) {
            this.bird = bird;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return !this.bird.hasFloraTarget;
        }

        @Override
        public void start() {
            pickDartTarget();
        }

        @Override
        public void tick() {
            this.stateTicks--;
            if (this.pausing) {
                this.bird.setHovering(true);
                this.bird.setSipping(false);
                this.bird.setDeltaMovement(0.0, Math.sin(this.bird.tickCount * 0.4) * 0.02, 0.0);
                if (this.stateTicks <= 0) {
                    pickDartTarget();
                }
                return;
            }
            this.bird.setHovering(false);
            this.bird.setSipping(false);
            double dx = this.wpX - this.bird.getX();
            double dy = this.wpY - this.bird.getY();
            double dz = this.wpZ - this.bird.getZ();
            if (this.stateTicks <= 0 || (dx * dx + dy * dy + dz * dz) < 0.75) {
                this.pausing = true;
                this.stateTicks = 18 + this.bird.random.nextInt(24);
                return;
            }
            this.bird.dartTowards(this.wpX, this.wpY, this.wpZ, 0.30);
        }

        private void pickDartTarget() {
            this.pausing = false;
            this.stateTicks = 28 + this.bird.random.nextInt(26);
            double ang = this.bird.random.nextDouble() * Mth.TWO_PI;
            double rad = 3.5 + this.bird.random.nextDouble() * 5.5;
            double baseY = Double.isNaN(this.bird.cachedGroundY) ? this.bird.getY() : this.bird.cachedGroundY;
            this.wpX = this.bird.getX() + Math.cos(ang) * rad;
            this.wpY = Math.clamp(
                    baseY + 1.8 + this.bird.random.nextDouble() * 4.5,
                    this.bird.level().getMinY() + 4.0,
                    this.bird.level().getMaxY() - 10.0
            );
            this.wpZ = this.bird.getZ() + Math.sin(ang) * rad;
        }
    }
}
