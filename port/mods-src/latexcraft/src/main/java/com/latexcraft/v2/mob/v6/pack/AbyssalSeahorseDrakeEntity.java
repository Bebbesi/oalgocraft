package com.latexcraft.v2.mob.v6.pack;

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
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.common.Tags;

/**
 * Abyssal Seahorse Drake ({@code latexcraft:abyssal_seahorse_drake}): graceful glowing aquatic
 * dragon-seahorse ({@code 38 HP}) gliding effortlessly through vanilla water, black/white liquid
 * latex, and liquid goo lagoons with a prehensile curled tail and bioluminescent dorsal fin crest.
 */
public final class AbyssalSeahorseDrakeEntity extends Monster {
    public static final String ENTITY_ID = "abyssal_seahorse_drake";

    public static final double MAX_HEALTH = 38.0;
    public static final double ARMOR = 4.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FLYING_SPEED = 0.38;
    public static final double ATTACK_DAMAGE = 6.5;
    public static final double FOLLOW_RANGE = 24.0;
    public static final double KNOCKBACK_RESISTANCE = 0.35;

    public static final int SURGE_ANIM_TICKS = 14;
    public static final int SURGE_COOLDOWN_TICKS = 70;
    private static final byte EVENT_TIDAL_SURGE = 4;

    private static final DustParticleOptions DRAKE_CYAN_DUST =
            new DustParticleOptions(0x3CF2FF, 0.85F);
    private static final DustParticleOptions DRAKE_VIOLET_DUST =
            new DustParticleOptions(0xB85CFF, 0.78F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(AbyssalSeahorseDrakeEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_CREST_FLARE =
            SynchedEntityData.defineId(AbyssalSeahorseDrakeEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private double cachedSurfaceY = Double.NaN;
    private int surgeAnimTicks;
    private int lastBurstTick = -10;

    public AbyssalSeahorseDrakeEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 9;
        this.moveControl = new FlyingMoveControl<>(this, 22, true);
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

    /** Spawns cleanly in water, liquid latex, or liquid goo (never lava) with zero allocations. */
    public static boolean checkSeahorseSpawnRules(
            EntityType<AbyssalSeahorseDrakeEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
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
        if (!fs.isEmpty() && !isLava(fs)) {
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
        return !below.isEmpty() && !isLava(below);
    }

    private static boolean isLava(FluidState fs) {
        return fs.is(Tags.Fluids.LAVA);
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
        builder.define(DATA_CREST_FLARE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new DrakeTidalPursuitGoal(this));
        this.goalSelector.addGoal(3, new DrakeGracefulGlideGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 14.0F));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 16, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int by = Math.clamp(Mth.floor(this.getY() + 0.35), lvl.getMinY() + 1, lvl.getMaxY() - 2);
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return false;
        }
        FluidState fs = lvl.getFluidState(this.probePos);
        if (fs.isEmpty() || isLava(fs)) {
            return false;
        }
        return ModFluidsV2.isAnyV2Fluid(fs.getType()) || !fs.isEmpty();
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getCrestFlare() {
        return Math.clamp(this.entityData.get(DATA_CREST_FLARE), 0.0F, 1.0F);
    }

    private void setCrestFlare(float flare) {
        float clamped = Math.clamp(flare, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 5.0F) * 0.2F;
        if (Math.abs(this.entityData.get(DATA_CREST_FLARE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_CREST_FLARE, quantized);
        }
    }

    public float getSurgeProgress(float partialTick) {
        if (this.surgeAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.surgeAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SURGE_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_TIDAL_SURGE) {
            this.surgeAnimTicks = SURGE_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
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
        // Buoyant aquatic drake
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
        if (this.surgeAnimTicks > 0) {
            this.surgeAnimTicks--;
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
                setCrestFlare(0.0F);
                Vec3 v = this.getDeltaMovement();
                this.setDeltaMovement(v.x * 0.94, v.y * 0.90, v.z * 0.94);
            }
        } else if ((this.tickCount % 7) == 0) {
            this.level().addParticle(
                    (this.tickCount & 1) == 0 ? DRAKE_CYAN_DUST : DRAKE_VIOLET_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.5,
                    this.getY() + 0.85,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.5,
                    0.0,
                    0.018,
                    0.0
            );
        }
    }

    private double sampleSurfaceY(double x, double z) {
        Level lvl = this.level();
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        int py = Math.clamp(Mth.floor(this.getY()), lvl.getMinY() + 1, lvl.getMaxY() - 2);
        this.probePos.set(bx, py, bz);
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return Double.isNaN(this.cachedSurfaceY) ? this.getY() : this.cachedSurfaceY;
        }
        return Math.max(lvl.getMinY() + 2, lvl.getHeight(Heightmap.Types.WORLD_SURFACE, bx, bz));
    }

    private void enforceSwimEnvelope(boolean inLiquid) {
        double minY = this.level().getMinY() + 4.0;
        double maxY = this.level().getMaxY() - 10.0;
        Vec3 v = this.getDeltaMovement();
        if (this.getY() < minY) {
            this.setDeltaMovement(v.x * 0.9, Math.max(v.y, 0.20), v.z * 0.9);
            return;
        }
        if (this.getY() > maxY) {
            this.setDeltaMovement(v.x * 0.9, Math.min(v.y, -0.18), v.z * 0.9);
            return;
        }
        if (!inLiquid && this.getTarget() == null && !Double.isNaN(this.cachedSurfaceY)) {
            double maxSkimY = this.cachedSurfaceY + 2.4;
            if (this.getY() > maxSkimY) {
                this.setDeltaMovement(v.x, Mth.lerp(0.25, v.y, -0.15), v.z);
            }
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.surgeAnimTicks = SURGE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_TIDAL_SURGE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 80, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 45, 0), this);
            if (this.tickCount - this.lastBurstTick >= 4
                    && serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 48.0)) {
                this.lastBurstTick = this.tickCount;
                serverLevel.sendParticles(DRAKE_CYAN_DUST, living.getX(), living.getY() + 0.9, living.getZ(), 5, 0.30, 0.25, 0.30, 0.05);
                serverLevel.sendParticles(DRAKE_VIOLET_DUST, living.getX(), living.getY() + 0.8, living.getZ(), 4, 0.28, 0.22, 0.28, 0.04);
            }
            this.playSound(ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get(), 0.78F, 1.12F + this.random.nextFloat() * 0.14F);
        }
        return hurt;
    }

    private void steerAlongVelocity(double desiredX, double desiredY, double desiredZ) {
        Vec3 current = this.getDeltaMovement();
        double nx = Mth.lerp(0.20, current.x, desiredX);
        double ny = Mth.lerp(0.20, current.y, desiredY);
        double nz = Mth.lerp(0.20, current.z, desiredZ);
        this.setDeltaMovement(nx, ny, nz);
        if (nx * nx + nz * nz > 1.0E-4) {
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
        return ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get();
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
        return ModSounds.GOO_SQUELCH.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    /** Zero-allocation pursuit and bioluminescent tidal surge goal. */
    private static final class DrakeTidalPursuitGoal extends Goal {
        private final AbyssalSeahorseDrakeEntity drake;
        private int attackCooldown;
        private int surgeCooldown;

        private DrakeTidalPursuitGoal(AbyssalSeahorseDrakeEntity drake) {
            this.drake = drake;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.drake.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.drake.getTarget();
            return target != null && target.isAlive() && this.drake.distanceToSqr(target) <= 28.0 * 28.0;
        }

        @Override
        public void start() {
            this.attackCooldown = 6;
            this.surgeCooldown = 25;
        }

        @Override
        public void stop() {
            this.drake.setCrestFlare(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.drake.getTarget();
            if (target == null) {
                return;
            }
            if (this.attackCooldown > 0) this.attackCooldown--;
            if (this.surgeCooldown > 0) this.surgeCooldown--;

            this.drake.getLookControl().setLookAt(target, 28.0F, 28.0F);
            double dx = target.getX() - this.drake.getX();
            double dy = (target.getY() + target.getBbHeight() * 0.55) - this.drake.getY();
            double dz = target.getZ() - this.drake.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;

            boolean surging = this.surgeCooldown <= 12 && distSq > 6.0 && distSq < 100.0;
            this.drake.setCrestFlare(surging ? 1.0F : 0.4F);

            double speed = surging ? 0.44 : (this.drake.isInAnyLiquid() ? 0.30 : 0.22);
            if (distSq > 0.0025) {
                double invLen = speed / Math.sqrt(distSq);
                this.drake.steerAlongVelocity(dx * invLen, dy * invLen, dz * invLen);
            }
            if (surging && this.surgeCooldown <= 0) {
                this.surgeCooldown = SURGE_COOLDOWN_TICKS;
                this.drake.playSound(ModSoundsV2.DIM_CRYSTAL_CHIME.get(), 0.65F, 1.32F);
            }
            if (this.attackCooldown <= 0 && distSq <= 4.5 && this.drake.level() instanceof ServerLevel sl) {
                this.drake.doHurtTarget(sl, target);
                this.attackCooldown = 26;
            }
        }
    }

    /** Zero-allocation graceful lagoon patrol storing primitive waypoint coordinates. */
    private static final class DrakeGracefulGlideGoal extends Goal {
        private final AbyssalSeahorseDrakeEntity drake;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;

        private DrakeGracefulGlideGoal(AbyssalSeahorseDrakeEntity drake) {
            this.drake = drake;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.drake.getTarget() == null;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.waypointX - this.drake.getX();
            double dy = this.waypointY - this.drake.getY();
            double dz = this.waypointZ - this.drake.getZ();
            double lenSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasWaypoint || this.retargetTicks <= 0 || lenSq < 2.25) {
                pickWaypoint();
                dx = this.waypointX - this.drake.getX();
                dy = this.waypointY - this.drake.getY();
                dz = this.waypointZ - this.drake.getZ();
                lenSq = dx * dx + dy * dy + dz * dz;
            }
            if (lenSq > 0.0025) {
                double speed = this.drake.isInAnyLiquid() ? 0.22 : 0.16;
                double invLen = speed / Math.sqrt(lenSq);
                this.drake.steerAlongVelocity(dx * invLen, dy * invLen, dz * invLen);
            }
        }

        private void pickWaypoint() {
            this.retargetTicks = 45 + this.drake.random.nextInt(45);
            double ang = this.drake.random.nextDouble() * Mth.TWO_PI;
            double radius = 4.5 + this.drake.random.nextDouble() * 6.0;
            double baseY = Double.isNaN(this.drake.cachedSurfaceY) ? this.drake.getY() : this.drake.cachedSurfaceY;
            double dy = this.drake.isInAnyLiquid()
                    ? (this.drake.random.nextDouble() - 0.5) * 1.8
                    : (baseY + 0.9 + this.drake.random.nextDouble() * 1.2) - this.drake.getY();
            WorldBorder border = this.drake.level().getWorldBorder();
            double minBx = border.getMinX() + 2.0;
            double maxBx = border.getMaxX() - 2.0;
            double minBz = border.getMinZ() + 2.0;
            double maxBz = border.getMaxZ() - 2.0;
            double rawX = this.drake.getX() + Math.cos(ang) * radius;
            double rawZ = this.drake.getZ() + Math.sin(ang) * radius;
            this.waypointX = minBx <= maxBx ? Math.clamp(rawX, minBx, maxBx) : border.getCenterX();
            double minBy = this.drake.level().getMinY() + 5.0;
            double maxBy = this.drake.level().getMaxY() - 12.0;
            this.waypointY = minBy <= maxBy ? Math.clamp(this.drake.getY() + dy, minBy, maxBy) : this.drake.getY();
            this.waypointZ = minBz <= maxBz ? Math.clamp(rawZ, minBz, maxBz) : border.getCenterZ();
            this.hasWaypoint = true;
        }
    }
}
