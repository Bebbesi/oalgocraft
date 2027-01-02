package com.latexcraft.v2.mob.v7.depth;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.resources.Identifier;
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
 * Abyssal Ribbon Leviathan ({@code latexcraft:abyssal_ribbon_leviathan}): graceful 7-segment
 * bioluminescent oarfish-serpent ({@code 42 HP}) gliding effortlessly through vanilla water,
 * black/white liquid latex, and liquid goo basins.
 */
public final class AbyssalRibbonLeviathanEntity extends Monster {
    public static final String ENTITY_ID = "abyssal_ribbon_leviathan";
    public static final int SEGMENT_COUNT = 7;

    public static final double MAX_HEALTH = 42.0;
    public static final double ARMOR = 5.0;
    public static final double MOVEMENT_SPEED = 0.31;
    public static final double FLYING_SPEED = 0.40;
    public static final double ATTACK_DAMAGE = 7.5;
    public static final double FOLLOW_RANGE = 26.0;
    public static final double KNOCKBACK_RESISTANCE = 0.40;

    public static final int SURGE_ANIM_TICKS = 16;
    public static final int SURGE_COOLDOWN_TICKS = 75;
    private static final byte EVENT_RIBBON_SURGE = 4;

    private static final Identifier V7_RIBBON_CALL_ID = ModIdsV2.id("v7_ribbon_call");

    private static final DustParticleOptions RIBBON_CYAN_DUST =
            new DustParticleOptions(0x36F2FF, 0.88F);
    private static final DustParticleOptions RIBBON_ROSE_DUST =
            new DustParticleOptions(0xF056B8, 0.80F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(AbyssalRibbonLeviathanEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_FIN_FLARE =
            SynchedEntityData.defineId(AbyssalRibbonLeviathanEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private double cachedSurfaceY = Double.NaN;
    private int surgeAnimTicks;
    private int lastBurstTick = -10;

    public AbyssalRibbonLeviathanEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 11;
        this.moveControl = new FlyingMoveControl<>(this, 24, true);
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

    /** Zero-GC aquatic spawn check supporting water, black/white liquid latex, and liquid goo (never lava). */
    public static boolean checkRibbonSpawnRules(
            EntityType<AbyssalRibbonLeviathanEntity> entityType,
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
        if (isSwimmableFluid(fs)) {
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
        return isSwimmableFluid(level.getFluidState(checkPos));
    }

    public static boolean isSwimmableFluid(FluidState fs) {
        if (fs == null || fs.isEmpty() || fs.is(Tags.Fluids.LAVA)) {
            return false;
        }
        return ModFluidsV2.isAnyV2Fluid(fs.getType()) || !fs.isEmpty();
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
        builder.define(DATA_FIN_FLARE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new RibbonSurgePursuitGoal(this));
        this.goalSelector.addGoal(3, new RibbonLagoonPatrolGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 16.0F));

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
        int by = Mth.floor(this.getY() + 0.35);
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return false;
        }
        return isSwimmableFluid(lvl.getFluidState(this.probePos));
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getFinFlare() {
        return Math.clamp(this.entityData.get(DATA_FIN_FLARE), 0.0F, 1.0F);
    }

    private void setFinFlare(float flare) {
        float clamped = Math.clamp(flare, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 5.0F) * 0.2F;
        if (Math.abs(this.entityData.get(DATA_FIN_FLARE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_FIN_FLARE, quantized);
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
        if (id == EVENT_RIBBON_SURGE) {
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
        // Buoyant aquatic ribbon serpent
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
                setFinFlare(0.0F);
                Vec3 v = this.getDeltaMovement();
                this.setDeltaMovement(v.x * 0.94, v.y * 0.90, v.z * 0.94);
            }
        } else if ((this.tickCount % 6) == 0) {
            this.level().addParticle(
                    ((this.tickCount / 6) & 1) == 0 ? RIBBON_CYAN_DUST : RIBBON_ROSE_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.85,
                    this.getY() + 0.55,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.85,
                    0.0, 0.016, 0.0
            );
        }
    }

    private double sampleSurfaceY(double x, double z) {
        Level lvl = this.level();
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        int minY = lvl.getMinY() + 1;
        int maxY = lvl.getMaxY() - 2;
        int py = minY <= maxY ? Math.clamp(Mth.floor(this.getY()), minY, maxY) : lvl.getMinY();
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
            this.setDeltaMovement(v.x * 0.9, Math.max(v.y, 0.22), v.z * 0.9);
            return;
        }
        if (this.getY() > maxY) {
            this.setDeltaMovement(v.x * 0.9, Math.min(v.y, -0.18), v.z * 0.9);
            return;
        }
        if (!inLiquid && this.getTarget() == null && !Double.isNaN(this.cachedSurfaceY)) {
            double maxSkimY = this.cachedSurfaceY + 1.8;
            if (this.getY() > maxSkimY) {
                this.setDeltaMovement(v.x, Mth.lerp(0.25, v.y, -0.16), v.z);
            }
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.surgeAnimTicks = SURGE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_RIBBON_SURGE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 90, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 0), this);
            if (this.tickCount - this.lastBurstTick >= 4
                    && serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 48.0)) {
                this.lastBurstTick = this.tickCount;
                serverLevel.sendParticles(RIBBON_CYAN_DUST, living.getX(), living.getY() + 0.85, living.getZ(), 6, 0.34, 0.24, 0.34, 0.05);
                serverLevel.sendParticles(RIBBON_ROSE_DUST, living.getX(), living.getY() + 0.80, living.getZ(), 5, 0.30, 0.22, 0.30, 0.04);
            }
            this.playSound(resolveRibbonCallSound(), 0.78F, 1.06F + this.random.nextFloat() * 0.14F);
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
            float steppedYaw = this.getYRot() + Math.clamp(deltaYaw, -13.0F, 13.0F);
            this.setYRot(steppedYaw);
            this.yBodyRot = steppedYaw;
            this.yHeadRot = steppedYaw;
        }
    }

    private static SoundEvent resolveRibbonCallSound() {
        return BuiltInRegistries.SOUND_EVENT.getOptional(V7_RIBBON_CALL_ID)
                .orElseGet(ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return resolveRibbonCallSound();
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

    private static double clampToBorderX(Level level, double x) {
        WorldBorder b = level.getWorldBorder();
        double lo = b.getMinX() + 4.0;
        double hi = b.getMaxX() - 4.0;
        return lo <= hi ? Math.clamp(x, lo, hi) : (b.getMinX() + b.getMaxX()) * 0.5;
    }

    private static double clampToBorderZ(Level level, double z) {
        WorldBorder b = level.getWorldBorder();
        double lo = b.getMinZ() + 4.0;
        double hi = b.getMaxZ() - 4.0;
        return lo <= hi ? Math.clamp(z, lo, hi) : (b.getMinZ() + b.getMaxZ()) * 0.5;
    }

    private static final class RibbonSurgePursuitGoal extends Goal {
        private final AbyssalRibbonLeviathanEntity ribbon;
        private int attackCooldown;
        private int surgeCooldown;

        private RibbonSurgePursuitGoal(AbyssalRibbonLeviathanEntity ribbon) {
            this.ribbon = ribbon;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.ribbon.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.ribbon.getTarget();
            return target != null && target.isAlive() && this.ribbon.distanceToSqr(target) <= 30.0 * 30.0;
        }

        @Override
        public void start() {
            this.attackCooldown = 6;
            this.surgeCooldown = 28;
        }

        @Override
        public void stop() {
            this.ribbon.setFinFlare(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.ribbon.getTarget();
            if (target == null) {
                return;
            }
            if (this.attackCooldown > 0) this.attackCooldown--;
            if (this.surgeCooldown > 0) this.surgeCooldown--;

            this.ribbon.getLookControl().setLookAt(target, 28.0F, 28.0F);
            double dx = target.getX() - this.ribbon.getX();
            double dy = (target.getY() + target.getBbHeight() * 0.50) - this.ribbon.getY();
            double dz = target.getZ() - this.ribbon.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;

            boolean surging = this.surgeCooldown <= 14 && distSq > 6.0 && distSq < 110.0;
            this.ribbon.setFinFlare(surging ? 1.0F : 0.4F);

            double speed = surging ? 0.46 : (this.ribbon.isInAnyLiquid() ? 0.32 : 0.22);
            if (distSq > 0.0025) {
                double invLen = speed / Math.sqrt(distSq);
                this.ribbon.steerAlongVelocity(dx * invLen, dy * invLen, dz * invLen);
            }
            if (surging && this.surgeCooldown <= 0) {
                this.surgeCooldown = SURGE_COOLDOWN_TICKS;
                this.ribbon.playSound(resolveRibbonCallSound(), 0.70F, 1.24F);
            }
            if (this.attackCooldown <= 0 && distSq <= 4.84 && this.ribbon.level() instanceof ServerLevel sl) {
                this.ribbon.doHurtTarget(sl, target);
                this.attackCooldown = 26;
            }
        }
    }

    private static final class RibbonLagoonPatrolGoal extends Goal {
        private final AbyssalRibbonLeviathanEntity ribbon;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;

        private RibbonLagoonPatrolGoal(AbyssalRibbonLeviathanEntity ribbon) {
            this.ribbon = ribbon;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.ribbon.getTarget() == null;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.waypointX - this.ribbon.getX();
            double dy = this.waypointY - this.ribbon.getY();
            double dz = this.waypointZ - this.ribbon.getZ();
            double lenSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasWaypoint || this.retargetTicks <= 0 || lenSq < 2.25) {
                pickWaypoint();
                dx = this.waypointX - this.ribbon.getX();
                dy = this.waypointY - this.ribbon.getY();
                dz = this.waypointZ - this.ribbon.getZ();
                lenSq = dx * dx + dy * dy + dz * dz;
            }
            if (lenSq > 0.0025) {
                double speed = this.ribbon.isInAnyLiquid() ? 0.24 : 0.16;
                double invLen = speed / Math.sqrt(lenSq);
                this.ribbon.steerAlongVelocity(dx * invLen, dy * invLen, dz * invLen);
            }
        }

        private void pickWaypoint() {
            this.retargetTicks = 48 + this.ribbon.random.nextInt(48);
            double ang = this.ribbon.random.nextDouble() * Mth.TWO_PI;
            double radius = 5.0 + this.ribbon.random.nextDouble() * 7.5;
            double baseY = Double.isNaN(this.ribbon.cachedSurfaceY) ? this.ribbon.getY() : this.ribbon.cachedSurfaceY;
            double dy = this.ribbon.isInAnyLiquid()
                    ? (this.ribbon.random.nextDouble() - 0.5) * 2.0
                    : (baseY + 0.6 + this.ribbon.random.nextDouble() * 1.0) - this.ribbon.getY();
            Level lvl = this.ribbon.level();
            this.waypointX = clampToBorderX(lvl, this.ribbon.getX() + Math.cos(ang) * radius);
            double minY = lvl.getMinY() + 5.0;
            double maxY = lvl.getMaxY() - 12.0;
            this.waypointY = minY <= maxY
                    ? Math.clamp(this.ribbon.getY() + dy, minY, maxY)
                    : (lvl.getMinY() + lvl.getMaxY()) * 0.5;
            this.waypointZ = clampToBorderZ(lvl, this.ribbon.getZ() + Math.sin(ang) * radius);
            this.hasWaypoint = true;
        }
    }
}
