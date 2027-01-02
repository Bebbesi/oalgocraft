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
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.control.FlyingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.ai.navigation.FlyingPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Winged obsidian gargoyle sentinel ({@code latexcraft:obsidian_gargoyle_stalker}, {@code 48 HP})
 * patrolling {@code obsidian_spire_highlands}, {@code containment_citadel_grounds}, and deep
 * obsidian caverns with predatory swoop-dive attacks.
 *
 * <p>Strictly dedicated-server safe &amp; zero-GC: primitive waypoints clamped safely inside
 * shrunken {@code WorldBorder} &amp; build-height limits, reusable {@link BlockPos.MutableBlockPos},
 * and change-guarded {@link SynchedEntityData}.
 */
public final class ObsidianGargoyleStalkerEntity extends Monster {

    public static final String ENTITY_ID = "obsidian_gargoyle_stalker";

    public static final double MAX_HEALTH = 48.0;
    public static final double ARMOR = 10.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FLYING_SPEED = 0.48;
    public static final double ATTACK_DAMAGE = 9.5;
    public static final double KNOCKBACK_RESISTANCE = 0.55;
    public static final double FOLLOW_RANGE = 36.0;

    public static final int MIN_SPAWN_Y = 12;
    public static final int MAX_SPAWN_Y = 190;

    private static final DustParticleOptions GARGOYLE_VIOLET_DUST = new DustParticleOptions(0xA44CE6, 0.80F);
    private static final DustParticleOptions GARGOYLE_GOLD_DUST = new DustParticleOptions(0xE0B046, 0.72F);

    private static final EntityDataAccessor<Boolean> DATA_SWOOPING =
            SynchedEntityData.defineId(ObsidianGargoyleStalkerEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos groundProbePos = new BlockPos.MutableBlockPos();
    private double cachedGroundY = Double.NaN;

    public ObsidianGargoyleStalkerEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 14;
        this.moveControl = new FlyingMoveControl<>(this, 26, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkGargoyleSpawnRules(
            EntityType<ObsidianGargoyleStalkerEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL
                || pos.getY() < MIN_SPAWN_Y || pos.getY() > MAX_SPAWN_Y) {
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
        builder.define(DATA_SWOOPING, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new GargoyleSwoopAttackGoal(this));
        this.goalSelector.addGoal(3, new GargoyleCitadelPatrolGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 20.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));
        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    public boolean isSwooping() {
        return this.entityData.get(DATA_SWOOPING);
    }

    private void setSwooping(boolean swooping) {
        if (this.entityData.get(DATA_SWOOPING) != swooping) {
            this.entityData.set(DATA_SWOOPING, swooping);
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel level, Entity target) {
        boolean hit = super.doHurtTarget(level, target);
        if (hit && target instanceof LivingEntity living) {
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 0), this);
            living.addEffect(new MobEffectInstance(MobEffects.WEAKNESS, 60, 0), this);
            if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                level.sendParticles(
                        GARGOYLE_VIOLET_DUST,
                        living.getX(),
                        living.getY() + 0.9,
                        living.getZ(),
                        6, 0.28, 0.24, 0.28, 0.04
                );
            }
        }
        return hit;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            int stride = this.isSwooping() ? 4 : 10;
            if ((this.tickCount % stride) == 0) {
                this.level().addParticle(
                        ((this.tickCount / stride) & 1) == 0 ? GARGOYLE_VIOLET_DUST : GARGOYLE_GOLD_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.65,
                        this.getY() + 0.95,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.65,
                        0.0, -0.02, 0.0
                );
            }
            return;
        }
        this.setNoGravity(true);
        if (Double.isNaN(this.cachedGroundY) || (this.tickCount % 14) == 0) {
            this.cachedGroundY = sampleGroundY(this.getX(), this.getZ());
        }
    }

    private double sampleGroundY(double x, double z) {
        Level lvl = this.level();
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        if (!lvl.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return this.getY() - 6.0;
        }
        int minAllowed = lvl.getMinY() + 2;
        int maxAllowed = lvl.getMaxY() - 2;
        if (minAllowed > maxAllowed) {
            return this.getY() - 6.0;
        }
        int startY = Math.clamp(Mth.floor(this.getY()), minAllowed, maxAllowed);
        int minScan = Math.max(lvl.getMinY() + 1, startY - 18);
        for (int y = startY; y >= minScan; y--) {
            this.groundProbePos.set(bx, y, bz);
            if (lvl.isOutsideBuildHeight(this.groundProbePos)) {
                continue;
            }
            if (!lvl.getBlockState(this.groundProbePos).isAir()) {
                return y + 1.0;
            }
        }
        return startY - 10.0;
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource damageSource) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Winged gargoyle sentinel: immune to fall impact
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V9_GARGOYLE_SCREECH.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 260;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.V6_MANTIS_SLASH.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V5_WYVERN_SCREECH.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.62F;
    }

    /** Zero-GC swoop-dive attack goal with safe world-border and build-height clamping. */
    private static final class GargoyleSwoopAttackGoal extends Goal {
        private final ObsidianGargoyleStalkerEntity gargoyle;
        private int attackCooldown;
        private int hoverTicks;
        private double orbitAngle;

        GargoyleSwoopAttackGoal(ObsidianGargoyleStalkerEntity gargoyle) {
            this.gargoyle = gargoyle;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.gargoyle.getTarget();
            return target != null && target.isAlive() && this.gargoyle.distanceToSqr(target) <= 34.0 * 34.0;
        }

        @Override
        public void start() {
            this.orbitAngle = this.gargoyle.random.nextDouble() * Mth.TWO_PI;
            this.hoverTicks = 0;
        }

        @Override
        public void stop() {
            this.gargoyle.setSwooping(false);
        }

        @Override
        public void tick() {
            LivingEntity target = this.gargoyle.getTarget();
            if (target == null || !target.isAlive()) {
                this.gargoyle.setSwooping(false);
                return;
            }
            if (this.attackCooldown > 0) {
                this.attackCooldown--;
            }
            this.gargoyle.getLookControl().setLookAt(target, 30.0F, 30.0F);
            Level lvl = this.gargoyle.level();
            double minY = lvl.getMinY() + 4.0;
            double maxY = lvl.getMaxY() - 6.0;

            if (this.hoverTicks > 0) {
                this.hoverTicks--;
                this.gargoyle.setSwooping(false);
                this.orbitAngle += 0.08;
                double ox = VelvetSporeDrifterEntity.clampToBorderX(lvl, target.getX() + Math.cos(this.orbitAngle) * 6.5);
                double oz = VelvetSporeDrifterEntity.clampToBorderZ(lvl, target.getZ() + Math.sin(this.orbitAngle) * 6.5);
                double oy = minY <= maxY ? Math.clamp(target.getY() + 5.2, minY, maxY) : target.getY() + 4.0;
                this.gargoyle.getMoveControl().setWantedPosition(ox, oy, oz, 1.15);
                return;
            }

            this.gargoyle.setSwooping(true);
            double tx = VelvetSporeDrifterEntity.clampToBorderX(lvl, target.getX());
            double tz = VelvetSporeDrifterEntity.clampToBorderZ(lvl, target.getZ());
            double ty = minY <= maxY ? Math.clamp(target.getY() + 0.6, minY, maxY) : target.getY() + 0.6;
            this.gargoyle.getMoveControl().setWantedPosition(tx, ty, tz, 1.32);

            double distSq = this.gargoyle.distanceToSqr(target);
            if (distSq <= 6.2 && this.attackCooldown <= 0 && lvl instanceof ServerLevel serverLevel) {
                this.gargoyle.doHurtTarget(serverLevel, target);
                this.attackCooldown = 26;
                this.hoverTicks = 32;
                this.gargoyle.setSwooping(false);
            }
        }
    }

    /** Zero-GC citadel &amp; cavern soaring patrol goal with safe world-border &amp; height clamping. */
    private static final class GargoyleCitadelPatrolGoal extends Goal {
        private final ObsidianGargoyleStalkerEntity gargoyle;
        private double wpX;
        private double wpY;
        private double wpZ;
        private int retargetTicks;

        GargoyleCitadelPatrolGoal(ObsidianGargoyleStalkerEntity gargoyle) {
            this.gargoyle = gargoyle;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.gargoyle.getTarget() == null;
        }

        @Override
        public void start() {
            pickNewWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.wpX - this.gargoyle.getX();
            double dy = this.wpY - this.gargoyle.getY();
            double dz = this.wpZ - this.gargoyle.getZ();
            if ((dx * dx + dy * dy + dz * dz) < 5.0 || this.retargetTicks <= 0) {
                pickNewWaypoint();
            }
            this.gargoyle.setSwooping(false);
            this.gargoyle.getMoveControl().setWantedPosition(this.wpX, this.wpY, this.wpZ, 1.05);
        }

        private void pickNewWaypoint() {
            Level lvl = this.gargoyle.level();
            double ang = this.gargoyle.random.nextDouble() * Mth.TWO_PI;
            double radius = 7.0 + this.gargoyle.random.nextDouble() * 11.0;
            double ground = Double.isNaN(this.gargoyle.cachedGroundY)
                    ? this.gargoyle.getY() - 6.0
                    : this.gargoyle.cachedGroundY;
            double desiredY = ground + 5.5 + this.gargoyle.random.nextDouble() * 7.5;
            double minY = lvl.getMinY() + 8.0;
            double maxY = lvl.getMaxY() - 12.0;
            this.wpX = VelvetSporeDrifterEntity.clampToBorderX(lvl, this.gargoyle.getX() + Math.cos(ang) * radius);
            this.wpY = minY <= maxY ? Math.clamp(desiredY, minY, maxY) : this.gargoyle.getY();
            this.wpZ = VelvetSporeDrifterEntity.clampToBorderZ(lvl, this.gargoyle.getZ() + Math.sin(ang) * radius);
            this.retargetTicks = 60 + this.gargoyle.random.nextInt(55);
        }
    }
}
