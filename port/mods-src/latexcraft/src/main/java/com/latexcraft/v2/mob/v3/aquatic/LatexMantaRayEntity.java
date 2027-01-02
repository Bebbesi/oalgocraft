package com.latexcraft.v2.mob.v3.aquatic;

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
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;

/**
 * Latex Manta Ray ({@code latexcraft:latex_manta_ray}): graceful gliding aquatic/amphibious ray
 * native to {@code latex_basin}, {@code pearlescent_latex_marsh}, and
 * {@code bioluminescent_abyss_canyon}.
 *
 * <p>Swims effortlessly through water, liquid latex, and liquid goo with articulated 3-segment
 * sweeping wings and a barbed whip tail, and can skim amphibiouly over glossy pools while emitting
 * cyan and magenta bioluminescent trails.
 */
public final class LatexMantaRayEntity extends Monster {
    public static final String ENTITY_ID = "latex_manta_ray";

    public static final double MAX_HEALTH = 24.0;
    public static final double ARMOR = 2.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FLYING_SPEED = 0.38;
    public static final double ATTACK_DAMAGE = 5.0;
    public static final double FOLLOW_RANGE = 28.0;
    public static final double KNOCKBACK_RESISTANCE = 0.20;

    public static final int HIT_COATING_TICKS = 140;
    public static final int HIT_SLOWNESS_TICKS = 45;
    public static final int TAIL_WHIP_ANIM_TICKS = 12;
    public static final int MAX_PARTICLE_BURST = 10;

    private static final byte EVENT_TAIL_WHIP = 4;

    private static final DustParticleOptions CYAN_BIOLUM =
            new DustParticleOptions(0x3CF4FF, 0.78F);
    private static final DustParticleOptions MAGENTA_BIOLUM =
            new DustParticleOptions(0xF250C6, 0.72F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(LatexMantaRayEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_BANK_ROLL =
            SynchedEntityData.defineId(LatexMantaRayEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private double cachedSurfaceY = Double.NaN;
    private int tailWhipTicks;
    private int lastBurstTick = -10;

    public LatexMantaRayEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 7;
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

    public static boolean checkMantaRaySpawnRules(
            EntityType<LatexMantaRayEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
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
        if (!level.getFluidState(checkPos).isEmpty()) {
            return true;
        }
        checkPos.set(pos.getX(), pos.getY() - 2, pos.getZ());
        return !level.getFluidState(checkPos).isEmpty();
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
        builder.define(DATA_BANK_ROLL, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new MantaGlideAttackGoal(this));
        this.goalSelector.addGoal(3, new MantaAmbientGlideGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 16.0F));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 14, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    /** Returns true when immersed in water, liquid latex, or liquid goo (never lava). */
    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int by = Math.clamp(Mth.floor(this.getY() + 0.25), lvl.getMinY() + 1, lvl.getMaxY() - 2);
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (!lvl.isLoaded(this.probePos)) {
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

    public float getTailWhipProgress(float partialTick) {
        if (this.tailWhipTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.tailWhipTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) TAIL_WHIP_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_TAIL_WHIP) {
            this.tailWhipTicks = TAIL_WHIP_ANIM_TICKS;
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
        // Amphibious gliding ray: immune to fall impact damage
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        // Amphibious respiration: never drowns in water, liquid latex, or air
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
        if (this.tailWhipTicks > 0) {
            this.tailWhipTicks--;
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
                enforceGlideEnvelope(liquid);
            }
            if (this.getTarget() == null) {
                Vec3 v = this.getDeltaMovement();
                this.setDeltaMovement(v.x * 0.96, v.y * 0.92, v.z * 0.96);
            }
        } else {
            spawnBiolumTrail();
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

    private void enforceGlideEnvelope(boolean inLiquid) {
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
            double maxSkimY = this.cachedSurfaceY + 5.5;
            if (this.getY() > maxSkimY) {
                this.setDeltaMovement(v.x, Mth.lerp(0.25, v.y, -0.14), v.z);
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
        this.tailWhipTicks = TAIL_WHIP_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_TAIL_WHIP);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 48.0)) {
                for (int i = 0; i < 8; i++) {
                    double ang = (Mth.TWO_PI * i) / 8.0;
                    serverLevel.sendParticles(
                            (i & 1) == 0 ? CYAN_BIOLUM : MAGENTA_BIOLUM,
                            living.getX() + Math.cos(ang) * 0.50,
                            living.getY() + living.getBbHeight() * 0.5,
                            living.getZ() + Math.sin(ang) * 0.50,
                            1,
                            0.08,
                            0.10,
                            0.08,
                            0.05
                    );
                }
            }
            this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.72F, 1.24F + this.random.nextFloat() * 0.16F);
        }
        return hurt;
    }

    private void spawnBiolumTrail() {
        if ((this.tickCount % 5) != 0) {
            return;
        }
        float yawRad = this.yBodyRot * Mth.DEG_TO_RAD;
        double rightX = Mth.cos(yawRad) * 0.95;
        double rightZ = Mth.sin(yawRad) * 0.95;
        this.level().addParticle(
                CYAN_BIOLUM,
                this.getX() + rightX,
                this.getY() + 0.25,
                this.getZ() + rightZ,
                0.0,
                0.01,
                0.0
        );
        if ((this.tickCount % 10) == 0) {
            this.level().addParticle(
                    MAGENTA_BIOLUM,
                    this.getX() - rightX,
                    this.getY() + 0.25,
                    this.getZ() - rightZ,
                    0.0,
                    0.01,
                    0.0
            );
        }
    }

    private void steerAlongVelocity(double desiredX, double desiredY, double desiredZ) {
        Vec3 current = this.getDeltaMovement();
        double nx = Mth.lerp(0.18, current.x, desiredX);
        double ny = Mth.lerp(0.18, current.y, desiredY);
        double nz = Mth.lerp(0.18, current.z, desiredZ);
        this.setDeltaMovement(nx, ny, nz);
        double horizSq = nx * nx + nz * nz;
        if (horizSq > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(nz, nx) * (180.0 / Math.PI)) - 90.0F;
            float deltaYaw = Mth.wrapDegrees(targetYaw - this.getYRot());
            float steppedYaw = this.getYRot() + Math.clamp(deltaYaw, -12.0F, 12.0F);
            this.setYRot(steppedYaw);
            this.yBodyRot = steppedYaw;
            this.yHeadRot = steppedYaw;
            this.setBankRoll(Math.clamp(-deltaYaw * 0.035F, -0.45F, 0.45F));
        } else {
            this.setBankRoll(0.0F);
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.DIM_AMBIENT_DRIP.get();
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
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSounds.LATEX_SQUEAK.get(), 0.18F, 1.30F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    /** Smooth circling glide & whip-tail pass attack goal. */
    private static final class MantaGlideAttackGoal extends Goal {
        private final LatexMantaRayEntity ray;
        private int attackCooldown;
        private float orbitAngle;

        private MantaGlideAttackGoal(LatexMantaRayEntity ray) {
            this.ray = ray;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.ray.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.ray.getTarget();
            return target != null && target.isAlive() && this.ray.distanceToSqr(target) <= 32.0 * 32.0;
        }

        @Override
        public void start() {
            this.orbitAngle = this.ray.random.nextFloat() * Mth.TWO_PI;
            this.attackCooldown = 10;
        }

        @Override
        public void tick() {
            LivingEntity target = this.ray.getTarget();
            if (target == null) {
                return;
            }
            if (this.attackCooldown > 0) {
                this.attackCooldown--;
            }
            double distSq = this.ray.distanceToSqr(target);
            this.ray.getLookControl().setLookAt(target, 25.0F, 25.0F);

            double speed = this.ray.isInAnyLiquid() ? 0.36 : 0.30;
            double goalX;
            double goalY;
            double goalZ;
            if (this.attackCooldown <= 0) {
                goalX = target.getX();
                goalY = target.getY() + target.getBbHeight() * 0.55;
                goalZ = target.getZ();
            } else {
                this.orbitAngle += 0.085F;
                goalX = target.getX() + Math.cos(this.orbitAngle) * 5.2;
                goalY = target.getY() + 1.6 + Math.sin(this.orbitAngle * 1.4F) * 0.8;
                goalZ = target.getZ() + Math.sin(this.orbitAngle) * 5.2;
            }
            double dx = goalX - this.ray.getX();
            double dy = goalY - this.ray.getY();
            double dz = goalZ - this.ray.getZ();
            double lenSq = dx * dx + dy * dy + dz * dz;
            if (lenSq > 0.0025) {
                double scale = speed / Math.sqrt(lenSq);
                this.ray.steerAlongVelocity(dx * scale, dy * scale, dz * scale);
            }
            if (this.attackCooldown <= 0 && distSq <= 4.4 && this.ray.level() instanceof ServerLevel sl) {
                this.ray.doHurtTarget(sl, target);
                this.attackCooldown = 34;
            }
        }
    }

    /** Graceful figure-eight ambient glide through liquid pools and low amphibious skimming. */
    private static final class MantaAmbientGlideGoal extends Goal {
        private final LatexMantaRayEntity ray;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;

        private MantaAmbientGlideGoal(LatexMantaRayEntity ray) {
            this.ray = ray;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.ray.getTarget() == null;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.waypointX - this.ray.getX();
            double dy = this.waypointY - this.ray.getY();
            double dz = this.waypointZ - this.ray.getZ();
            double lenSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasWaypoint || this.retargetTicks <= 0 || lenSq < 2.25) {
                pickWaypoint();
                dx = this.waypointX - this.ray.getX();
                dy = this.waypointY - this.ray.getY();
                dz = this.waypointZ - this.ray.getZ();
                lenSq = dx * dx + dy * dy + dz * dz;
            }
            if (lenSq > 0.0025) {
                double speed = this.ray.isInAnyLiquid() ? 0.24 : 0.19;
                double scale = speed / Math.sqrt(lenSq);
                this.ray.steerAlongVelocity(dx * scale, dy * scale, dz * scale);
            }
        }

        private void pickWaypoint() {
            this.retargetTicks = 45 + this.ray.random.nextInt(45);
            double ang = this.ray.random.nextDouble() * Mth.TWO_PI;
            double radius = 5.0 + this.ray.random.nextDouble() * 7.0;
            double baseY = Double.isNaN(this.ray.cachedSurfaceY) ? this.ray.getY() : this.ray.cachedSurfaceY;
            double dy = this.ray.isInAnyLiquid()
                    ? (this.ray.random.nextDouble() - 0.5) * 2.2
                    : (baseY + 1.5 + this.ray.random.nextDouble() * 2.5) - this.ray.getY();
            this.waypointX = this.ray.getX() + Math.cos(ang) * radius;
            this.waypointY = Math.clamp(
                    this.ray.getY() + dy,
                    this.ray.level().getMinY() + 5.0,
                    this.ray.level().getMaxY() - 12.0
            );
            this.waypointZ = this.ray.getZ() + Math.sin(ang) * radius;
            this.hasWaypoint = true;
        }
    }
}
