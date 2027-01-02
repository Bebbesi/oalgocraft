package com.latexcraft.v2.mob.v5.hunter;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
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
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.damagesource.DamageSource;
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
import net.minecraft.world.level.border.WorldBorder;
import net.minecraft.world.phys.Vec3;

/**
 * Sleek soaring obsidian-and-rose-crystal sky wyvern ({@code latexcraft:obsidian_sky_wyvern}).
 *
 * <p>Hunts over {@code obsidian_spire_highlands} and {@code amethyst_crystal_savanna}, circling
 * high above prey before flaring its wings into a telegraphed peregrine swoop-dive that coats
 * targets in black goo and scatters them with rose-crystal gusts.
 *
 * <p>Strictly zero-GC hot path: primitive waypoints, scalar vector math, {@code distanceToSqr},
 * reusable {@link BlockPos.MutableBlockPos}, static {@link DustParticleOptions}, and guarded
 * {@link SynchedEntityData} writes.
 */
public class ObsidianSkyWyvernEntity extends Monster {

    public static final String ENTITY_ID = "obsidian_sky_wyvern";

    public static final double MAX_HEALTH = 48.0;
    public static final double ARMOR = 5.0;
    public static final double KNOCKBACK_RESISTANCE = 0.40;
    public static final double MOVEMENT_SPEED = 0.32;
    public static final double FLYING_SPEED = 0.46;
    public static final double ATTACK_DAMAGE = 8.5;
    public static final double FOLLOW_RANGE = 36.0;

    public static final int DIVE_CHARGE_TICKS = 14;
    public static final int DIVE_DURATION_TICKS = 22;
    public static final int DIVE_COOLDOWN_TICKS = 70;
    public static final double CRUISE_MIN_CLEARANCE = 6.0;
    public static final double CRUISE_MAX_CLEARANCE = 14.0;
    public static final int HIT_COATING_TICKS = 140;

    private static final EntityDataAccessor<Integer> DATA_DIVE_CHARGE =
            SynchedEntityData.defineId(ObsidianSkyWyvernEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Boolean> DATA_DIVING =
            SynchedEntityData.defineId(ObsidianSkyWyvernEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_BANK_ROLL =
            SynchedEntityData.defineId(ObsidianSkyWyvernEntity.class, EntityDataSerializers.FLOAT);

    private static final DustParticleOptions OBSIDIAN_TRAIL_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.05F);
    private static final DustParticleOptions ROSE_CRYSTAL_DUST =
            new DustParticleOptions(0xE43E98, 0.90F);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos groundProbePos = new BlockPos.MutableBlockPos();
    private double cachedGroundY = Double.NaN;
    private int lastBurstTick = -10;

    public ObsidianSkyWyvernEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 16;
        this.moveControl = new FlyingMoveControl<>(this, 22, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkWyvernSpawnRules(
            EntityType<ObsidianSkyWyvernEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos) || !level.getWorldBorder().isWithinBounds(pos)) {
            return false;
        }
        int cx = SectionPos.blockToSectionCoord(pos.getX());
        int cz = SectionPos.blockToSectionCoord(pos.getZ());
        if (!level.hasChunk(cx, cz)) {
            return false;
        }
        BlockPos.MutableBlockPos cursor = SPAWN_CHECK_POS.get();
        cursor.set(pos.getX(), pos.getY() + 2, pos.getZ());
        if (level.isOutsideBuildHeight(cursor)) {
            return false;
        }
        return level.getBlockState(cursor).isAir()
                && checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    /** Pure-Java altitude clamp ensuring wyverns stay in the scenic highland cruise band. */
    public static double clampCruiseAltitude(double desiredY, double groundY, double minBuildY, double maxBuildY) {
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
        builder.define(DATA_DIVE_CHARGE, 0);
        builder.define(DATA_DIVING, Boolean.FALSE);
        builder.define(DATA_BANK_ROLL, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new WyvernSoarAndDiveGoal(this));
        this.goalSelector.addGoal(5, new WyvernHighlandCircleGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 22.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Winged sky wyvern takes no fall damage.
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float multiplier, DamageSource source) {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientWingTrails();
        } else {
            this.setNoGravity(true);
            if (Double.isNaN(this.cachedGroundY) || (this.tickCount & 7) == 0) {
                this.cachedGroundY = sampleGroundHeightBelow();
            }
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            applySwoopImpact(serverLevel, living);
        }
        return hurt;
    }

    private void applySwoopImpact(ServerLevel serverLevel, LivingEntity victim) {
        ModEffectsV2.applyBlackGooCoating(victim, HIT_COATING_TICKS, 0);
        double dx = victim.getX() - this.getX();
        double dz = victim.getZ() - this.getZ();
        double hDist = Math.max(0.35, Math.hypot(dx, dz));
        victim.push((dx / hDist) * 0.72, 0.28, (dz / hDist) * 0.72);

        serverLevel.playSound(
                null,
                victim.getX(),
                victim.getY() + 0.8,
                victim.getZ(),
                ModSoundsV2.SWOOPER_SWOOP.get(),
                SoundSource.HOSTILE,
                0.95F,
                0.88F + this.random.nextFloat() * 0.16F);
        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(victim.getX(), victim.getY(), victim.getZ(), 56.0)) {
            serverLevel.sendParticles(
                    ROSE_CRYSTAL_DUST, victim.getX(), victim.getY() + 0.9, victim.getZ(), 6, 0.38, 0.30, 0.38, 0.06);
            serverLevel.sendParticles(
                    OBSIDIAN_TRAIL_DUST, victim.getX(), victim.getY() + 0.7, victim.getZ(), 4, 0.32, 0.22, 0.32, 0.05);
            serverLevel.sendParticles(
                    ParticleTypes.SWEEP_ATTACK, victim.getX(), victim.getY() + 0.9, victim.getZ(), 1, 0.0, 0.0, 0.0, 0.0);
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 4) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    private double sampleGroundHeightBelow() {
        Level lvl = this.level();
        int clampedY = Math.clamp(this.getBlockY(), lvl.getMinY(), lvl.getMaxY() - 1);
        this.groundProbePos.set(this.getBlockX(), clampedY, this.getBlockZ());
        if (lvl.isOutsideBuildHeight(this.groundProbePos) || !lvl.isLoaded(this.groundProbePos)) {
            return this.getY() - 8.0;
        }
        int minY = Math.max(lvl.getMinY(), this.groundProbePos.getY() - 24);
        while (this.groundProbePos.getY() > minY
                && lvl.isLoaded(this.groundProbePos)
                && lvl.getBlockState(this.groundProbePos).isAir()) {
            this.groundProbePos.move(0, -1, 0);
        }
        return this.groundProbePos.getY() + 1.0;
    }

    private void spawnClientWingTrails() {
        if (isDiving()) {
            if ((this.tickCount & 1) == 0) {
                this.level().addParticle(
                        ROSE_CRYSTAL_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.9,
                        this.getY() + 0.45,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.9,
                        0.0, 0.02, 0.0);
            }
        } else if (getDiveChargeTicks() > 0 && (this.tickCount % 3) == 0) {
            this.level().addParticle(
                    ROSE_CRYSTAL_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 1.1,
                    this.getY() + 0.6,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 1.1,
                    0.0, 0.04, 0.0);
        } else if (this.random.nextInt(14) == 0) {
            this.level().addParticle(
                    OBSIDIAN_TRAIL_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.8,
                    this.getY() + 0.3,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.8,
                    0.0, -0.02, 0.0);
        }
    }

    public int getDiveChargeTicks() {
        return Math.max(0, this.entityData.get(DATA_DIVE_CHARGE));
    }

    public void setDiveChargeTicks(int ticks) {
        int clamped = Math.clamp(ticks, 0, DIVE_CHARGE_TICKS);
        if (this.entityData.get(DATA_DIVE_CHARGE) != clamped) {
            this.entityData.set(DATA_DIVE_CHARGE, clamped);
        }
    }

    public float getDiveChargeProgress(float partialTick) {
        int ticks = getDiveChargeTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        return Math.clamp((ticks + partialTick * 0.5F) / (float) DIVE_CHARGE_TICKS, 0.0F, 1.0F);
    }

    public boolean isDiving() {
        return this.entityData.get(DATA_DIVING);
    }

    public void setDiving(boolean diving) {
        if (this.entityData.get(DATA_DIVING) != diving) {
            this.entityData.set(DATA_DIVING, diving);
        }
    }

    public float getBankRoll() {
        return this.entityData.get(DATA_BANK_ROLL);
    }

    public void setBankRoll(float roll) {
        float clamped = Math.clamp(Float.isFinite(roll) ? roll : 0.0F, -0.65F, 0.65F);
        if (Math.abs(this.entityData.get(DATA_BANK_ROLL) - clamped) > 0.02F) {
            this.entityData.set(DATA_BANK_ROLL, clamped);
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.SWOOPER_IDLE.get();
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.62F;
    }

    @Override
    public int getAmbientSoundInterval() {
        return 260;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.SWOOPER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.SWOOPER_DEATH.get();
    }

    /** Zero-GC circling aerial stalk and telegraphed peregrine swoop-dive attack goal. */
    private static final class WyvernSoarAndDiveGoal extends Goal {
        private static final double MAX_ENGAGE_DIST_SQ = 1296.0; // 36 blocks
        private static final double DIVE_STRIKE_DIST_SQ = 7.84;  // 2.8 blocks

        private final ObsidianSkyWyvernEntity wyvern;
        private int orbitDir = 1;
        private int diveCooldown = 30;
        private int chargeTimer = 0;
        private int diveTimer = 0;
        private boolean hitThisDive = false;
        private double diveAimX;
        private double diveAimY;
        private double diveAimZ;

        private WyvernSoarAndDiveGoal(ObsidianSkyWyvernEntity wyvern) {
            this.wyvern = wyvern;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.wyvern.getTarget();
            return target != null && target.isAlive() && this.wyvern.distanceToSqr(target) <= MAX_ENGAGE_DIST_SQ;
        }

        @Override
        public boolean canContinueToUse() {
            return canUse();
        }

        @Override
        public void start() {
            this.orbitDir = this.wyvern.getRandom().nextBoolean() ? 1 : -1;
            this.chargeTimer = 0;
            this.diveTimer = 0;
            this.hitThisDive = false;
        }

        @Override
        public void stop() {
            this.chargeTimer = 0;
            this.diveTimer = 0;
            this.wyvern.setDiveChargeTicks(0);
            this.wyvern.setDiving(false);
            this.wyvern.setBankRoll(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.wyvern.getTarget();
            if (target == null || !target.isAlive()) {
                return;
            }
            this.wyvern.getLookControl().setLookAt(target, 38.0F, 38.0F);
            Vec3 cur = this.wyvern.getDeltaMovement();

            // Active swoop-dive lunge toward locked target coordinates
            if (this.diveTimer > 0) {
                this.diveTimer--;
                this.wyvern.setDiving(true);
                this.wyvern.setBankRoll(0.0F);

                double dx = this.diveAimX - this.wyvern.getX();
                double dy = this.diveAimY - this.wyvern.getY();
                double dz = this.diveAimZ - this.wyvern.getZ();
                double distSq = dx * dx + dy * dy + dz * dz;
                double invLen = 1.0 / Math.max(0.2, Math.sqrt(distSq));
                double speed = 0.72;
                this.wyvern.setDeltaMovement(
                        Mth.lerp(0.32, cur.x, dx * invLen * speed),
                        Mth.lerp(0.32, cur.y, dy * invLen * speed),
                        Mth.lerp(0.32, cur.z, dz * invLen * speed));

                if (!this.hitThisDive
                        && this.wyvern.distanceToSqr(target) <= DIVE_STRIKE_DIST_SQ
                        && this.wyvern.level() instanceof ServerLevel serverLevel) {
                    this.hitThisDive = true;
                    float dmg = (float) this.wyvern.getAttributeValue(Attributes.ATTACK_DAMAGE);
                    if (target.hurtServer(serverLevel, this.wyvern.damageSources().mobAttack(this.wyvern), dmg)) {
                        this.wyvern.applySwoopImpact(serverLevel, target);
                    }
                    // Pull sharply upward out of the dive!
                    this.diveTimer = 0;
                    this.wyvern.setDiving(false);
                    this.wyvern.setDeltaMovement(cur.x * 0.65, 0.42, cur.z * 0.65);
                    this.diveCooldown = DIVE_COOLDOWN_TICKS + this.wyvern.getRandom().nextInt(25);
                    this.orbitDir = -this.orbitDir;
                    return;
                }

                if (this.diveTimer <= 0 || distSq < 2.25) {
                    this.diveTimer = 0;
                    this.wyvern.setDiving(false);
                    this.wyvern.setDeltaMovement(cur.x * 0.6, 0.36, cur.z * 0.6);
                    this.diveCooldown = DIVE_COOLDOWN_TICKS + this.wyvern.getRandom().nextInt(20);
                }
                return;
            }

            // Pre-dive wind-up telegraph: flare high and lock aim
            if (this.chargeTimer > 0) {
                this.chargeTimer++;
                this.wyvern.setDiveChargeTicks(this.chargeTimer);
                this.wyvern.setDeltaMovement(cur.x * 0.84, Math.clamp(cur.y * 0.7 + 0.08, -0.05, 0.16), cur.z * 0.84);
                this.diveAimX = target.getX();
                this.diveAimY = target.getY() + target.getBbHeight() * 0.55;
                this.diveAimZ = target.getZ();

                if (this.chargeTimer >= DIVE_CHARGE_TICKS) {
                    this.chargeTimer = 0;
                    this.wyvern.setDiveChargeTicks(0);
                    this.diveTimer = DIVE_DURATION_TICKS;
                    this.hitThisDive = false;
                    this.wyvern.setDiving(true);
                    if (this.wyvern.level() instanceof ServerLevel serverLevel) {
                        serverLevel.playSound(
                                null,
                                this.wyvern.getX(),
                                this.wyvern.getEyeY(),
                                this.wyvern.getZ(),
                                ModSoundsV2.SWOOPER_SWOOP.get(),
                                SoundSource.HOSTILE,
                                0.76F,
                                1.12F);
                    }
                }
                return;
            }

            // High-altitude banked circling orbit above prey
            double dx = target.getX() - this.wyvern.getX();
            double dz = target.getZ() - this.wyvern.getZ();
            double hDist = Math.max(0.1, Math.hypot(dx, dz));
            double radX = dx / hDist;
            double radZ = dz / hDist;
            double tanX = -radZ * this.orbitDir;
            double tanZ = radX * this.orbitDir;

            double radialSpeed = (hDist > 11.5) ? 0.24 : ((hDist < 7.0) ? -0.14 : 0.04);
            double desiredY = target.getY() + 7.5 + Mth.sin(this.wyvern.tickCount * 0.09F) * 1.1;
            double vy = Math.clamp((desiredY - this.wyvern.getY()) * 0.09, -0.18, 0.20);

            double vx = radX * radialSpeed + tanX * 0.28;
            double vz = radZ * radialSpeed + tanZ * 0.28;
            this.wyvern.setDeltaMovement(
                    Mth.lerp(0.18, cur.x, vx),
                    Mth.lerp(0.18, cur.y, vy),
                    Mth.lerp(0.18, cur.z, vz));
            this.wyvern.setBankRoll(this.orbitDir * 0.34F);

            if (this.diveCooldown > 0) {
                this.diveCooldown--;
            } else if (this.wyvern.getSensing().hasLineOfSight(target)
                    && this.wyvern.distanceToSqr(target) <= 400.0
                    && this.wyvern.getY() >= target.getY() + 3.5) {
                this.chargeTimer = 1;
                this.wyvern.setDiveChargeTicks(1);
                if (this.wyvern.level() instanceof ServerLevel serverLevel) {
                    serverLevel.playSound(
                            null,
                            this.wyvern.getX(),
                            this.wyvern.getEyeY(),
                            this.wyvern.getZ(),
                            ModSoundsV2.SWOOPER_IDLE.get(),
                            SoundSource.HOSTILE,
                            0.95F,
                            1.28F);
                }
            }
        }
    }

    /** Zero-GC highland soaring patrol using primitive waypoint coordinates. */
    private static final class WyvernHighlandCircleGoal extends Goal {
        private final ObsidianSkyWyvernEntity wyvern;
        private double wpX;
        private double wpY;
        private double wpZ;
        private boolean hasWaypoint = false;
        private int retargetTicks = 0;

        private WyvernHighlandCircleGoal(ObsidianSkyWyvernEntity wyvern) {
            this.wyvern = wyvern;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.wyvern.getTarget() == null;
        }

        @Override
        public void tick() {
            double dx = this.wpX - this.wyvern.getX();
            double dy = this.wpY - this.wyvern.getY();
            double dz = this.wpZ - this.wyvern.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;

            if (--this.retargetTicks <= 0 || !this.hasWaypoint || distSq < 9.0) {
                RandomSource rnd = this.wyvern.getRandom();
                double groundY = Double.isNaN(this.wyvern.cachedGroundY)
                        ? this.wyvern.sampleGroundHeightBelow()
                        : this.wyvern.cachedGroundY;
                WorldBorder border = this.wyvern.level().getWorldBorder();
                double minBx = border.getMinX() + 4.0;
                double maxBx = border.getMaxX() - 4.0;
                double minBz = border.getMinZ() + 4.0;
                double maxBz = border.getMaxZ() - 4.0;
                double rawX = this.wyvern.getX() + (rnd.nextDouble() - 0.5) * 26.0;
                double rawZ = this.wyvern.getZ() + (rnd.nextDouble() - 0.5) * 26.0;
                this.wpX = minBx <= maxBx ? Math.clamp(rawX, minBx, maxBx) : border.getCenterX();
                this.wpZ = minBz <= maxBz ? Math.clamp(rawZ, minBz, maxBz) : border.getCenterZ();
                this.wpY = clampCruiseAltitude(
                        groundY + 7.5 + rnd.nextDouble() * 5.0,
                        groundY,
                        this.wyvern.level().getMinY(),
                        this.wyvern.level().getMaxY());
                this.hasWaypoint = true;
                this.retargetTicks = 80 + rnd.nextInt(60);
                dx = this.wpX - this.wyvern.getX();
                dy = this.wpY - this.wyvern.getY();
                dz = this.wpZ - this.wyvern.getZ();
                distSq = dx * dx + dy * dy + dz * dz;
            }

            double invLen = 1.0 / Math.max(0.2, Math.sqrt(distSq));
            Vec3 cur = this.wyvern.getDeltaMovement();
            this.wyvern.setDeltaMovement(
                    Mth.lerp(0.10, cur.x, dx * invLen * 0.22),
                    Mth.lerp(0.10, cur.y, dy * invLen * 0.16),
                    Mth.lerp(0.10, cur.z, dz * invLen * 0.22));
            this.wyvern.setBankRoll(0.0F);
        }
    }
}
