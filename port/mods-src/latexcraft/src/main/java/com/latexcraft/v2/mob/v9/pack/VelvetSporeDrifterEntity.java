package com.latexcraft.v2.mob.v9.pack;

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
 * Peaceful floating bioluminescent cavern spore-jelly ({@code latexcraft:velvet_spore_drifter},
 * {@code 24 HP}) drifting gently through {@code bioluminescent_geode_caverns} and subterranean
 * chambers while illuminating nearby explorers.
 *
 * <p>Strictly dedicated-server safe &amp; zero-GC: primitive waypoints clamped safely inside
 * shrunken {@link WorldBorder} and build-height envelopes, reusable {@link BlockPos.MutableBlockPos},
 * and change-guarded {@link SynchedEntityData}.
 */
public final class VelvetSporeDrifterEntity extends PathfinderMob {

    public static final String ENTITY_ID = "velvet_spore_drifter";

    public static final double MAX_HEALTH = 24.0;
    public static final double ARMOR = 2.0;
    public static final double MOVEMENT_SPEED = 0.24;
    public static final double FLYING_SPEED = 0.30;
    public static final double FOLLOW_RANGE = 16.0;

    public static final int MIN_SPAWN_Y = 8;
    public static final int MAX_SPAWN_Y = 54;

    private static final DustParticleOptions SPORE_ROSE_DUST = new DustParticleOptions(0xDC5CC8, 0.72F);
    private static final DustParticleOptions SPORE_CYAN_DUST = new DustParticleOptions(0x52E0E6, 0.68F);

    private static final EntityDataAccessor<Boolean> DATA_BLOOM_GLOW =
            SynchedEntityData.defineId(VelvetSporeDrifterEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos groundProbePos = new BlockPos.MutableBlockPos();
    private double cachedGroundY = Double.NaN;

    public VelvetSporeDrifterEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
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
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkSporeDrifterSpawnRules(
            EntityType<VelvetSporeDrifterEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || pos.getY() < MIN_SPAWN_Y || pos.getY() > MAX_SPAWN_Y) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (level.canSeeSky(pos) || !level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos above = SPAWN_CHECK_POS.get().set(pos.getX(), pos.getY() + 1, pos.getZ());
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
        builder.define(DATA_BLOOM_GLOW, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new SporeCavernDriftGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(6, new RandomLookAroundGoal(this));
    }

    public boolean isBloomGlowing() {
        return this.entityData.get(DATA_BLOOM_GLOW);
    }

    private void setBloomGlowing(boolean glowing) {
        if (this.entityData.get(DATA_BLOOM_GLOW) != glowing) {
            this.entityData.set(DATA_BLOOM_GLOW, glowing);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            int stride = this.isBloomGlowing() ? 5 : 9;
            if ((this.tickCount % stride) == 0) {
                this.level().addParticle(
                        ((this.tickCount / stride) & 1) == 0 ? SPORE_ROSE_DUST : SPORE_CYAN_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.55,
                        this.getY() + 0.35 + this.random.nextDouble() * 0.5,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.55,
                        0.0, -0.012, 0.0
                );
            }
            return;
        }
        this.setNoGravity(true);
        if (Double.isNaN(this.cachedGroundY) || (this.tickCount % 16) == 0) {
            this.cachedGroundY = sampleGroundY(this.getX(), this.getZ());
        }
        if ((this.tickCount % 10) == 0) {
            this.setBloomGlowing(this.level().hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 7.0));
        }
    }

    private double sampleGroundY(double x, double z) {
        Level lvl = this.level();
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        if (!lvl.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return this.getY() - 3.5;
        }
        int minAllowed = lvl.getMinY() + 2;
        int maxAllowed = lvl.getMaxY() - 2;
        if (minAllowed > maxAllowed) {
            return this.getY() - 3.5;
        }
        int startY = Math.clamp(Mth.floor(this.getY()), minAllowed, maxAllowed);
        int minScan = Math.max(lvl.getMinY() + 1, startY - 14);
        for (int y = startY; y >= minScan; y--) {
            this.groundProbePos.set(bx, y, bz);
            if (lvl.isOutsideBuildHeight(this.groundProbePos)) {
                continue;
            }
            if (!lvl.getBlockState(this.groundProbePos).isAir()) {
                return y + 1.0;
            }
        }
        return startY - 5.0;
    }

    static double clampToBorderX(Level lvl, double rawX) {
        WorldBorder border = lvl.getWorldBorder();
        double min = border.getMinX() + 4.0;
        double max = border.getMaxX() - 4.0;
        return min <= max ? Math.clamp(rawX, min, max) : border.getCenterX();
    }

    static double clampToBorderZ(Level lvl, double rawZ) {
        WorldBorder border = lvl.getWorldBorder();
        double min = border.getMinZ() + 4.0;
        double max = border.getMaxZ() - 4.0;
        return min <= max ? Math.clamp(rawZ, min, max) : border.getCenterZ();
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource damageSource) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Floating spore drifter: immune to fall impact
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V9_SPORE_DRIFTER_HUM.get();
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
        return ModSoundsV2.V6_SEAHORSE_CHIME.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.DIM_CRYSTAL_CHIME.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    /** Zero-GC tranquil cavern drift goal with safe world-border and build-height clamping. */
    private static final class SporeCavernDriftGoal extends Goal {
        private final VelvetSporeDrifterEntity drifter;
        private double wpX;
        private double wpY;
        private double wpZ;
        private int retargetTicks;

        SporeCavernDriftGoal(VelvetSporeDrifterEntity drifter) {
            this.drifter = drifter;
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
            double dx = this.wpX - this.drifter.getX();
            double dy = this.wpY - this.drifter.getY();
            double dz = this.wpZ - this.drifter.getZ();
            if ((dx * dx + dy * dy + dz * dz) < 2.8 || this.retargetTicks <= 0) {
                pickNewWaypoint();
            }
            this.drifter.getMoveControl().setWantedPosition(this.wpX, this.wpY, this.wpZ, 0.85);
        }

        private void pickNewWaypoint() {
            Level lvl = this.drifter.level();
            double ang = this.drifter.random.nextDouble() * Mth.TWO_PI;
            double radius = 3.5 + this.drifter.random.nextDouble() * 6.5;
            double ground = Double.isNaN(this.drifter.cachedGroundY)
                    ? this.drifter.getY() - 3.0
                    : this.drifter.cachedGroundY;
            double desiredY = ground + 2.5 + this.drifter.random.nextDouble() * 4.5;
            double minY = lvl.getMinY() + 6.0;
            double maxY = lvl.getMaxY() - 8.0;
            this.wpX = clampToBorderX(lvl, this.drifter.getX() + Math.cos(ang) * radius);
            this.wpY = minY <= maxY ? Math.clamp(desiredY, minY, maxY) : this.drifter.getY();
            this.wpZ = clampToBorderZ(lvl, this.drifter.getZ() + Math.sin(ang) * radius);
            this.retargetTicks = 60 + this.drifter.random.nextInt(60);
        }
    }
}
