package com.latexcraft.v2.mob.v8.pack;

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
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.navigation.FlyingPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.border.WorldBorder;

/**
 * Soaring bioluminescent twilight owl ({@code latexcraft:obsidian_lantern_owl}, {@code 20 HP})
 * gliding serenely above twilight forests, savannas, and obsidian spires with a glowing chest
 * lantern heart.
 *
 * <p>Strictly dedicated-server safe and zero-GC hot path: primitive waypoints, scalar math,
 * {@code distanceToSqr}, reusable {@link BlockPos.MutableBlockPos}, static
 * {@link DustParticleOptions}, and guarded {@link SynchedEntityData}.
 */
public final class ObsidianLanternOwlEntity extends PathfinderMob {

    public static final String ENTITY_ID = "obsidian_lantern_owl";

    public static final double MAX_HEALTH = 20.0;
    public static final double ARMOR = 2.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FLYING_SPEED = 0.42;
    public static final double FOLLOW_RANGE = 24.0;

    private static final DustParticleOptions LANTERN_CYAN_DUST = new DustParticleOptions(0x40E0E6, 0.72F);
    private static final DustParticleOptions LANTERN_GOLD_DUST = new DustParticleOptions(0xE4BA4E, 0.65F);

    private static final EntityDataAccessor<Boolean> DATA_GLIDING =
            SynchedEntityData.defineId(ObsidianLanternOwlEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_BANK_ROLL =
            SynchedEntityData.defineId(ObsidianLanternOwlEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos groundProbePos = new BlockPos.MutableBlockPos();
    private double cachedGroundY = Double.NaN;

    public ObsidianLanternOwlEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 4;
        this.moveControl = new FlyingMoveControl<>(this, 24, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkOwlSpawnRules(
            EntityType<ObsidianLanternOwlEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || pos.getY() < 54 || pos.getY() > 210) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos above = SPAWN_CHECK_POS.get();
        above.set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (level.isOutsideBuildHeight(above)) {
            return false;
        }
        return level.getBlockState(above).isAir();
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
        builder.define(DATA_GLIDING, Boolean.FALSE);
        builder.define(DATA_BANK_ROLL, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new OwlTwilightGlideGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 16.0F));
        this.goalSelector.addGoal(6, new RandomLookAroundGoal(this));
    }

    public boolean isGliding() {
        return this.entityData.get(DATA_GLIDING);
    }

    private void setGliding(boolean gliding) {
        if (this.entityData.get(DATA_GLIDING) != gliding) {
            this.entityData.set(DATA_GLIDING, gliding);
        }
    }

    public float getBankRoll() {
        return Math.clamp(this.entityData.get(DATA_BANK_ROLL), -0.6F, 0.6F);
    }

    private void setBankRoll(float roll) {
        float clamped = Math.clamp(roll, -0.6F, 0.6F);
        float quantized = Math.round(clamped * 10.0F) * 0.1F;
        if (Math.abs(this.entityData.get(DATA_BANK_ROLL) - quantized) >= 0.05F) {
            this.entityData.set(DATA_BANK_ROLL, quantized);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            if ((this.tickCount % 8) == 0) {
                this.level().addParticle(
                        (this.tickCount % 16) == 0 ? LANTERN_GOLD_DUST : LANTERN_CYAN_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.35,
                        this.getY() + 0.32,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.35,
                        0.0, -0.015, 0.0);
            }
            return;
        }
        this.setNoGravity(true);
        if (Double.isNaN(this.cachedGroundY) || (this.tickCount % 12) == 0) {
            this.cachedGroundY = sampleGroundY(this.getX(), this.getZ());
        }
    }

    private double sampleGroundY(double x, double z) {
        Level lvl = this.level();
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        int minY = lvl.getMinY() + 2;
        int maxY = lvl.getMaxY() - 2;
        if (minY > maxY || !lvl.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return this.getY() - 6.0;
        }
        int startY = Math.clamp(Mth.floor(this.getY()), minY, maxY);
        int minScan = Math.max(lvl.getMinY() + 1, startY - 18);
        for (int y = startY; y >= minScan; y--) {
            this.groundProbePos.set(bx, y, bz);
            if (lvl.isOutsideBuildHeight(this.groundProbePos) || !lvl.isLoaded(this.groundProbePos)) {
                break;
            }
            BlockState state = lvl.getBlockState(this.groundProbePos);
            if (!state.isAir()) {
                return y + 1.0;
            }
        }
        return startY - 10.0;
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
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource damageSource) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Soaring owl: immune to fall impact
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V8_OWL_HOOT.get();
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
        return ModSoundsV2.V4_HUMMINGBIRD_CHIRP.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V4_HUMMINGBIRD_CHIRP.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    /** Zero-GC twilight soaring & circling goal with primitive waypoint coordinates. */
    private static final class OwlTwilightGlideGoal extends Goal {
        private final ObsidianLanternOwlEntity owl;
        private double wpX;
        private double wpY;
        private double wpZ;
        private int retargetTicks;

        OwlTwilightGlideGoal(ObsidianLanternOwlEntity owl) {
            this.owl = owl;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return true;
        }

        @Override
        public void start() {
            pickNewWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.wpX - this.owl.getX();
            double dy = this.wpY - this.owl.getY();
            double dz = this.wpZ - this.owl.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;
            if (distSq < 4.5 || this.retargetTicks <= 0) {
                pickNewWaypoint();
                dx = this.wpX - this.owl.getX();
                dy = this.wpY - this.owl.getY();
                dz = this.wpZ - this.owl.getZ();
            }

            this.owl.getMoveControl().setWantedPosition(this.wpX, this.wpY, this.wpZ, 1.05);
            double horizSq = dx * dx + dz * dz;
            boolean gliding = horizSq > 9.0 && Math.abs(dy) < 2.2;
            this.owl.setGliding(gliding);

            if (horizSq > 0.25) {
                float targetYaw = (float) (Mth.atan2(dz, dx) * Mth.RAD_TO_DEG) - 90.0F;
                float yawDelta = Mth.wrapDegrees(targetYaw - this.owl.getYRot());
                this.owl.setBankRoll(Math.clamp(yawDelta * 0.014F, -0.45F, 0.45F));
            } else {
                this.owl.setBankRoll(0.0F);
            }
        }

        private void pickNewWaypoint() {
            double ang = this.owl.random.nextDouble() * Mth.TWO_PI;
            double radius = 6.0 + this.owl.random.nextDouble() * 11.0;
            double ground = Double.isNaN(this.owl.cachedGroundY) ? this.owl.getY() - 5.0 : this.owl.cachedGroundY;
            double desiredY = ground + 5.0 + this.owl.random.nextDouble() * 7.5;
            Level lvl = this.owl.level();
            this.wpX = clampToBorderX(lvl, this.owl.getX() + Math.cos(ang) * radius);
            double minY = lvl.getMinY() + 12.0;
            double maxY = lvl.getMaxY() - 16.0;
            this.wpY = minY <= maxY ? Math.clamp(desiredY, minY, maxY) : (lvl.getMinY() + lvl.getMaxY()) * 0.5;
            this.wpZ = clampToBorderZ(lvl, this.owl.getZ() + Math.sin(ang) * radius);
            this.retargetTicks = 55 + this.owl.random.nextInt(55);
        }
    }
}
