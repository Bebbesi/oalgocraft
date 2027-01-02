package com.latexcraft.v2.mob.v5.abyss;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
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
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;

/**
 * Abyssal Angler Leviathan ({@code latexcraft:abyssal_angler_leviathan}): deep aquatic predator
 * ({@code 42 HP}) with a glowing articulated lantern-lure stalk and snapping fanged jaws.
 *
 * <p>Swims effortlessly through vanilla water as well as LatexCraft's custom black/white liquid
 * latex and liquid goo pools with zero per-tick allocations.
 */
public final class AbyssalAnglerLeviathanEntity extends Monster {
    public static final String ENTITY_ID = "abyssal_angler_leviathan";

    public static final double MAX_HEALTH = 42.0;
    public static final double ARMOR = 5.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FLYING_SPEED = 0.36;
    public static final double ATTACK_DAMAGE = 7.5;
    public static final double FOLLOW_RANGE = 30.0;
    public static final double KNOCKBACK_RESISTANCE = 0.45;

    public static final int JAW_SNAP_ANIM_TICKS = 14;
    public static final int HIT_COATING_TICKS = 140;
    public static final int HIT_DARKNESS_TICKS = 60;
    public static final int HIT_SLOWNESS_TICKS = 50;

    private static final byte EVENT_JAW_SNAP = 4;

    // Preallocated static particle options (zero per-tick GC allocation)
    private static final DustParticleOptions LURE_GOLD_DUST =
            new DustParticleOptions(0xF5D86E, 0.85F);
    private static final DustParticleOptions ABYSS_CYAN_DUST =
            new DustParticleOptions(0x46E8F2, 0.80F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(AbyssalAnglerLeviathanEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_LURE_FLARE =
            SynchedEntityData.defineId(AbyssalAnglerLeviathanEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private double cachedSurfaceY = Double.NaN;
    private int jawSnapTicks;
    private int lastBurstTick = -10;

    public AbyssalAnglerLeviathanEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 11;
        this.moveControl = new FlyingMoveControl<>(this, 20, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    /**
     * Spawns in water, liquid latex, or liquid goo pools (never lava), reusing a thread-local
     * {@link BlockPos.MutableBlockPos} to avoid spawn-check allocations.
     */
    public static boolean checkAnglerSpawnRules(
            EntityType<AbyssalAnglerLeviathanEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        FluidState fs = level.getFluidState(pos);
        if (!fs.isEmpty() && !fs.is(FluidTags.LAVA)) {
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
        FluidState below = level.getFluidState(checkPos);
        if (!below.isEmpty() && !below.is(FluidTags.LAVA)) {
            return true;
        }
        checkPos.set(pos.getX(), pos.getY() - 2, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos)) {
            return false;
        }
        FluidState below2 = level.getFluidState(checkPos);
        return !below2.isEmpty() && !below2.is(FluidTags.LAVA);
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
        builder.define(DATA_IN_LIQUID, Boolean.FALSE);
        builder.define(DATA_LURE_FLARE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new AnglerLureAmbushGoal(this));
        this.goalSelector.addGoal(3, new AnglerAbyssPatrolGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 16.0F));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 12, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    /** Returns true when swimming in water, black/white liquid latex, or liquid goo (never lava). */
    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int by = Math.clamp(Mth.floor(this.getY() + 0.30), lvl.getMinY() + 1, lvl.getMaxY() - 2);
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return false;
        }
        FluidState fs = lvl.getFluidState(this.probePos);
        if (fs.isEmpty() || fs.is(FluidTags.LAVA)) {
            return false;
        }
        return ModFluidsV2.isAnyV2Fluid(fs.getType()) || !fs.isEmpty();
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getLureFlare() {
        return Math.clamp(this.entityData.get(DATA_LURE_FLARE), 0.0F, 1.0F);
    }

    private void setLureFlare(float flare) {
        float clamped = Math.clamp(flare, 0.0F, 1.0F);
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 5.0F) * 0.2F);
        if (Math.abs(this.entityData.get(DATA_LURE_FLARE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_LURE_FLARE, quantized);
        }
    }

    public float getJawSnapProgress(float partialTick) {
        if (this.jawSnapTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.jawSnapTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) JAW_SNAP_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_JAW_SNAP) {
            this.jawSnapTicks = JAW_SNAP_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean isPushedByFluid() {
        return false;
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Aquatic/amphibious abyss predator: immune to fall impact
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
        if (this.jawSnapTicks > 0) {
            this.jawSnapTicks--;
        }

        if (!this.level().isClientSide()) {
            this.setNoGravity(true);
            boolean liquid = isInAnyLiquid();
            if (this.entityData.get(DATA_IN_LIQUID) != liquid) {
                this.entityData.set(DATA_IN_LIQUID, liquid);
            }
            if (Double.isNaN(this.cachedSurfaceY) || (this.tickCount % 8) == 0) {
                this.cachedSurfaceY = sampleSurfaceY(this.getX(), this.getZ());
            }
            if ((this.tickCount % 6) == 0) {
                enforceSwimEnvelope(liquid);
            }
            if (this.getTarget() == null) {
                setLureFlare(0.0F);
                Vec3 v = this.getDeltaMovement();
                this.setDeltaMovement(v.x * 0.95, v.y * 0.90, v.z * 0.95);
            }
        } else {
            spawnLureLanternGlow();
        }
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

    private void enforceSwimEnvelope(boolean inLiquid) {
        double minY = this.level().getMinY() + 4.0;
        double maxY = this.level().getMaxY() - 10.0;
        Vec3 v = this.getDeltaMovement();
        if (this.getY() < minY) {
            this.setDeltaMovement(v.x * 0.9, Math.max(v.y, 0.22), v.z * 0.9);
            return;
        }
        if (this.getY() > maxY) {
            this.setDeltaMovement(v.x * 0.9, Math.min(v.y, -0.20), v.z * 0.9);
            return;
        }
        if (!inLiquid && this.getTarget() == null && !Double.isNaN(this.cachedSurfaceY)) {
            double maxSkimY = this.cachedSurfaceY + 2.6;
            if (this.getY() > maxSkimY) {
                this.setDeltaMovement(v.x, Mth.lerp(0.28, v.y, -0.16), v.z);
            }
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 4) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.jawSnapTicks = JAW_SNAP_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_JAW_SNAP);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
            living.addEffect(new MobEffectInstance(MobEffects.DARKNESS, HIT_DARKNESS_TICKS, 0), this);
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 48.0)) {
                serverLevel.sendParticles(
                        LURE_GOLD_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.55,
                        living.getZ(),
                        5,
                        0.32,
                        0.28,
                        0.32,
                        0.06
                );
                serverLevel.sendParticles(
                        ABYSS_CYAN_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.50,
                        living.getZ(),
                        4,
                        0.36,
                        0.24,
                        0.36,
                        0.05
                );
            }
            this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.86F, 0.82F + this.random.nextFloat() * 0.14F);
        }
        return hurt;
    }

    private void spawnLureLanternGlow() {
        float flare = getLureFlare();
        int interval = flare > 0.25F ? 3 : 8;
        if ((this.tickCount % interval) != 0) {
            return;
        }
        float yawRad = this.yBodyRot * Mth.DEG_TO_RAD;
        double fwdX = -Mth.sin(yawRad) * 0.92;
        double fwdZ = Mth.cos(yawRad) * 0.92;
        this.level().addParticle(
                (this.tickCount & 1) == 0 ? LURE_GOLD_DUST : ABYSS_CYAN_DUST,
                this.getX() + fwdX,
                this.getY() + 0.82,
                this.getZ() + fwdZ,
                0.0,
                0.015,
                0.0
        );
    }

    private void steerAlongVelocity(double desiredX, double desiredY, double desiredZ) {
        Vec3 current = this.getDeltaMovement();
        double nx = Mth.lerp(0.20, current.x, desiredX);
        double ny = Mth.lerp(0.20, current.y, desiredY);
        double nz = Mth.lerp(0.20, current.z, desiredZ);
        this.setDeltaMovement(nx, ny, nz);
        double horizSq = nx * nx + nz * nz;
        if (horizSq > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(nz, nx) * (180.0 / Math.PI)) - 90.0F;
            float deltaYaw = Mth.wrapDegrees(targetYaw - this.getYRot());
            float steppedYaw = this.getYRot() + Math.clamp(deltaYaw, -14.0F, 14.0F);
            this.setYRot(steppedYaw);
            this.yBodyRot = steppedYaw;
            this.yHeadRot = steppedYaw;
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.TANK_HUM.get();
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
        return ModSounds.GOO_SQUELCH.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.62F;
    }

    /** Stalking lure-flare & snapping jaw-lunge ambush goal (zero Vec3 allocations). */
    private static final class AnglerLureAmbushGoal extends Goal {
        private final AbyssalAnglerLeviathanEntity angler;
        private int biteCooldown;
        private int flareTicks;

        private AnglerLureAmbushGoal(AbyssalAnglerLeviathanEntity angler) {
            this.angler = angler;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.angler.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.angler.getTarget();
            return target != null && target.isAlive() && this.angler.distanceToSqr(target) <= 34.0 * 34.0;
        }

        @Override
        public void start() {
            this.biteCooldown = 8;
            this.flareTicks = 0;
        }

        @Override
        public void stop() {
            this.angler.setLureFlare(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.angler.getTarget();
            if (target == null) {
                return;
            }
            if (this.biteCooldown > 0) {
                this.biteCooldown--;
            }
            this.angler.getLookControl().setLookAt(target, 28.0F, 28.0F);
            double dx = target.getX() - this.angler.getX();
            double dy = (target.getY() + target.getBbHeight() * 0.5) - this.angler.getY();
            double dz = target.getZ() - this.angler.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;

            // Flare glowing lantern lure brightly when closing in for a snapping bite
            if (distSq <= 49.0) {
                this.flareTicks = Math.min(20, this.flareTicks + 2);
            } else {
                this.flareTicks = Math.max(0, this.flareTicks - 1);
            }
            this.angler.setLureFlare(this.flareTicks / 20.0F);

            double speed = this.angler.isInAnyLiquid()
                    ? (this.biteCooldown <= 0 ? 0.38 : 0.28)
                    : (this.biteCooldown <= 0 ? 0.26 : 0.20);
            if (distSq > 0.0025) {
                double invLen = speed / Math.sqrt(distSq);
                this.angler.steerAlongVelocity(dx * invLen, dy * invLen, dz * invLen);
            }

            if (this.biteCooldown <= 0 && distSq <= 4.8 && this.angler.level() instanceof ServerLevel sl) {
                this.angler.doHurtTarget(sl, target);
                this.biteCooldown = 28;
                this.flareTicks = 4;
            }
        }
    }

    /** Serene deep-pool patrol goal storing pure primitive waypoint coordinates. */
    private static final class AnglerAbyssPatrolGoal extends Goal {
        private final AbyssalAnglerLeviathanEntity angler;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;

        private AnglerAbyssPatrolGoal(AbyssalAnglerLeviathanEntity angler) {
            this.angler = angler;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.angler.getTarget() == null;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.waypointX - this.angler.getX();
            double dy = this.waypointY - this.angler.getY();
            double dz = this.waypointZ - this.angler.getZ();
            double lenSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasWaypoint || this.retargetTicks <= 0 || lenSq < 2.25) {
                pickWaypoint();
                dx = this.waypointX - this.angler.getX();
                dy = this.waypointY - this.angler.getY();
                dz = this.waypointZ - this.angler.getZ();
                lenSq = dx * dx + dy * dy + dz * dz;
            }
            if (lenSq > 0.0025) {
                double speed = this.angler.isInAnyLiquid() ? 0.22 : 0.16;
                double invLen = speed / Math.sqrt(lenSq);
                this.angler.steerAlongVelocity(dx * invLen, dy * invLen, dz * invLen);
            }
        }

        private void pickWaypoint() {
            this.retargetTicks = 50 + this.angler.random.nextInt(50);
            double ang = this.angler.random.nextDouble() * Mth.TWO_PI;
            double radius = 4.5 + this.angler.random.nextDouble() * 6.5;
            double baseY = Double.isNaN(this.angler.cachedSurfaceY) ? this.angler.getY() : this.angler.cachedSurfaceY;
            double dy = this.angler.isInAnyLiquid()
                    ? (this.angler.random.nextDouble() - 0.5) * 2.0
                    : (baseY + 0.8 + this.angler.random.nextDouble() * 1.4) - this.angler.getY();
            WorldBorder border = this.angler.level().getWorldBorder();
            double minBx = border.getMinX() + 2.0;
            double maxBx = border.getMaxX() - 2.0;
            double minBz = border.getMinZ() + 2.0;
            double maxBz = border.getMaxZ() - 2.0;
            double rawX = this.angler.getX() + Math.cos(ang) * radius;
            double rawZ = this.angler.getZ() + Math.sin(ang) * radius;
            this.waypointX = minBx <= maxBx ? Math.clamp(rawX, minBx, maxBx) : border.getCenterX();
            double minBy = this.angler.level().getMinY() + 5.0;
            double maxBy = this.angler.level().getMaxY() - 12.0;
            this.waypointY = minBy <= maxBy ? Math.clamp(this.angler.getY() + dy, minBy, maxBy) : this.angler.getY();
            this.waypointZ = minBz <= maxBz ? Math.clamp(rawZ, minBz, maxBz) : border.getCenterZ();
            this.hasWaypoint = true;
        }
    }
}
