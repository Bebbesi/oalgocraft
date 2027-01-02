package com.latexcraft.v3.mob.aqua.reef;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.control.SmoothSwimmingLookControl;
import net.minecraft.world.entity.ai.control.SmoothSwimmingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.ai.navigation.WaterBoundPathNavigation;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Glowing Sea Dragon ({@code latexcraft:v3_glowing_sea_dragon}): ornate leafy-finned miniature
 * aquatic dragon ({@code 28 HP}, neutral) that glides gracefully through water, liquid latex, and
 * liquid goo reefs while leaving a soft bioluminescent bubble and prismatic-amber trail.
 *
 * <p>Strictly dedicated-server safe and zero-GC in tick/AI/spawn hot paths.
 */
public final class GlowingSeaDragonEntity extends PathfinderMob {

    public static final String ENTITY_ID = "v3_glowing_sea_dragon";

    public static final double MAX_HEALTH = 28.0;
    public static final double ARMOR = 4.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double ATTACK_DAMAGE = 6.0;
    public static final double FOLLOW_RANGE = 22.0;
    public static final double KNOCKBACK_RESISTANCE = 0.30;

    public static final int AMBIENT_SOUND_INTERVAL_TICKS = 280;
    public static final float SOUND_VOLUME = 0.56F;
    public static final int LASH_ANIM_TICKS = 14;
    private static final byte EVENT_TAIL_LASH = 4;

    private static final DustParticleOptions AMBER_TRAIL_MOTE =
            new DustParticleOptions(0xF0B84C, 0.66F);
    private static final DustParticleOptions AQUA_BUBBLE_GLOW =
            new DustParticleOptions(0x46E8DC, 0.60F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(GlowingSeaDragonEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_FIN_FLARE =
            SynchedEntityData.defineId(GlowingSeaDragonEntity.class, EntityDataSerializers.FLOAT);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int provokedTicks;
    private int lashAnimTicks;

    public GlowingSeaDragonEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 7;
        this.moveControl = new SmoothSwimmingMoveControl<>(this, 75, 14, 0.03F, 0.12F, true);
        this.lookControl = new SmoothSwimmingLookControl(this, 14);
        this.setPathfindingMalus(PathType.WATER, 0.0F);
        this.setPathfindingMalus(PathType.WATER_BORDER, 0.0F);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        return new WaterBoundPathNavigation(this, level);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_IN_LIQUID, Boolean.TRUE);
        builder.define(DATA_FIN_FLARE, 0.20F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new SeaDragonRetaliateGoal(this));
        this.goalSelector.addGoal(2, new SeaDragonReefPatrolGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 14.0F));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
    }

    @Override
    public boolean canBreatheUnderFluid(Fluid fluid) {
        return AquaReefFluidHelper.isSwimmableFluid(fluid);
    }

    @Override
    public boolean shouldTakeDrowningDamage() {
        return false;
    }

    @Override
    protected int decreaseAirSupply(int currentSupply) {
        return currentSupply;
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
        // Buoyant aquatic reef dragon
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isInAnyLiquid() {
        return AquaReefFluidHelper.isEntityInSwimmableLiquid(this, this.probePos);
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getFinFlare() {
        return Math.clamp(this.entityData.get(DATA_FIN_FLARE), 0.0F, 1.0F);
    }

    private void setSyncedInLiquid(boolean inLiquid) {
        if (this.entityData.get(DATA_IN_LIQUID) != inLiquid) {
            this.entityData.set(DATA_IN_LIQUID, inLiquid);
        }
    }

    private void setFinFlare(float flare) {
        float quantized = AquaReefFluidHelper.quantizeUnit(flare, 5);
        if (Math.abs(this.entityData.get(DATA_FIN_FLARE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_FIN_FLARE, quantized);
        }
    }

    public float getLashProgress(float partialTick) {
        if (this.lashAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.lashAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) LASH_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_TAIL_LASH) {
            this.lashAnimTicks = LASH_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt) {
            if (source.getEntity() instanceof LivingEntity attacker) {
                if (!(attacker instanceof Player p && (p.isCreative() || p.isSpectator()))) {
                    this.provokedTicks = 260;
                    this.setTarget(attacker);
                    setFinFlare(1.0F);
                }
            }
            if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                serverLevel.sendParticles(
                        AMBER_TRAIL_MOTE,
                        this.getX(),
                        this.getY() + 0.45,
                        this.getZ(),
                        6,
                        0.30,
                        0.22,
                        0.30,
                        0.04);
                serverLevel.sendParticles(
                        AQUA_BUBBLE_GLOW,
                        this.getX(),
                        this.getY() + 0.45,
                        this.getZ(),
                        4,
                        0.28,
                        0.20,
                        0.28,
                        0.04);
            }
        }
        return hurt;
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.lashAnimTicks = LASH_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_TAIL_LASH);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            living.addEffect(new MobEffectInstance(MobEffects.GLOWING, 80, 0), this);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 40, 0), this);
            if (serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 48.0)) {
                serverLevel.sendParticles(
                        AMBER_TRAIL_MOTE,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.5,
                        living.getZ(),
                        5,
                        0.26,
                        0.24,
                        0.26,
                        0.04);
            }
            if (LatexSoundThrottle.tryAcquireEntityCooldown(
                    this,
                    LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                    LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
                this.playSound(
                        ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get(),
                        0.58F,
                        1.15F + this.random.nextFloat() * 0.14F);
            }
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.lashAnimTicks > 0) {
            this.lashAnimTicks--;
        }
        if (this.level().isClientSide()) {
            emitBioluminescentBubbleTrail();
        }
    }

    /** Emits a soft trailing ribbon of rising bubbles and bioluminescent amber-cyan motes. */
    private void emitBioluminescentBubbleTrail() {
        boolean inLiquid = isSyncedInLiquid();
        if (!inLiquid) {
            return;
        }
        float rad = this.yBodyRot * Mth.DEG_TO_RAD;
        double tailBackX = this.getX() + Math.sin(rad) * 0.65;
        double tailBackY = this.getY() + 0.36;
        double tailBackZ = this.getZ() - Math.cos(rad) * 0.65;

        if ((this.tickCount % 5) == 0) {
            this.level().addParticle(
                    ParticleTypes.BUBBLE,
                    tailBackX + (this.random.nextDouble() - 0.5) * 0.28,
                    tailBackY + (this.random.nextDouble() - 0.5) * 0.18,
                    tailBackZ + (this.random.nextDouble() - 0.5) * 0.28,
                    0.0,
                    0.045,
                    0.0);
        }
        if ((this.tickCount % 7) == 0) {
            DustParticleOptions glow = (this.tickCount & 7) == 0 ? AMBER_TRAIL_MOTE : AQUA_BUBBLE_GLOW;
            this.level().addParticle(
                    glow,
                    tailBackX + (this.random.nextDouble() - 0.5) * 0.34,
                    tailBackY + (this.random.nextDouble() - 0.5) * 0.22,
                    tailBackZ + (this.random.nextDouble() - 0.5) * 0.34,
                    0.0,
                    0.025,
                    0.0);
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);
        boolean inLiquid = isInAnyLiquid();
        setSyncedInLiquid(inLiquid);

        if (this.provokedTicks > 0) {
            this.provokedTicks--;
            LivingEntity target = this.getTarget();
            if (this.provokedTicks == 0 || target == null || !target.isAlive()
                    || this.distanceToSqr(target) > 24.0 * 24.0) {
                this.provokedTicks = 0;
                this.setTarget(null);
                setFinFlare(0.20F);
            }
        } else if (this.getTarget() != null) {
            this.provokedTicks = 240;
            setFinFlare(0.80F);
        } else {
            setFinFlare(0.20F);
        }

        if (inLiquid) {
            this.setAirSupply(this.getMaxAirSupply());
            this.setNoGravity(true);
            Vec3 vel = this.getDeltaMovement();
            double vx = vel.x * 0.92;
            double vy = vel.y * 0.89;
            double vz = vel.z * 0.92;
            this.probePos.set(Mth.floor(this.getX()), Mth.floor(this.getY() + 0.95), Mth.floor(this.getZ()));
            if (serverLevel.isLoaded(this.probePos)
                    && !AquaReefFluidHelper.isSwimmableFluid(serverLevel.getFluidState(this.probePos))
                    && vy > 0.01) {
                vy = -0.04;
            }
            this.setDeltaMovement(vx, vy, vz);
        } else {
            this.setNoGravity(false);
        }
    }

    private void steerFluidVelocity(double desiredX, double desiredY, double desiredZ, double blend) {
        Vec3 cur = this.getDeltaMovement();
        double nx = Mth.lerp(blend, cur.x, desiredX);
        double ny = Mth.lerp(blend, cur.y, desiredY);
        double nz = Mth.lerp(blend, cur.z, desiredZ);
        this.setDeltaMovement(nx, ny, nz);
        if (nx * nx + nz * nz > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(nz, nx) * (180.0 / Math.PI)) - 90.0F;
            float stepped = AquaReefFluidHelper.stepYawTowards(this.getYRot(), targetYaw, 15.0F);
            this.setYRot(stepped);
            this.yBodyRot = stepped;
            this.yHeadRot = stepped;
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return AMBIENT_SOUND_INTERVAL_TICKS;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.V4_KOI_SPLASH.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    @Override
    protected float getSoundVolume() {
        return SOUND_VOLUME;
    }

    /** Retaliatory luminous tail-lash pursuit when provoked. */
    private static final class SeaDragonRetaliateGoal extends Goal {
        private final GlowingSeaDragonEntity mob;
        private int attackCooldown;
        private int dashCooldown;

        private SeaDragonRetaliateGoal(GlowingSeaDragonEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.mob.getTarget();
            return target != null && target.isAlive() && this.mob.provokedTicks > 0;
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.mob.getTarget();
            return target != null
                    && target.isAlive()
                    && this.mob.provokedTicks > 0
                    && this.mob.distanceToSqr(target) <= 24.0 * 24.0;
        }

        @Override
        public void start() {
            this.attackCooldown = 6;
            this.dashCooldown = 30;
        }

        @Override
        public void stop() {
            this.mob.setFinFlare(0.20F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.mob.getTarget();
            if (target == null) {
                return;
            }
            if (this.attackCooldown > 0) {
                this.attackCooldown--;
            }
            if (this.dashCooldown > 0) {
                this.dashCooldown--;
            }

            this.mob.getLookControl().setLookAt(target, 28.0F, 28.0F);
            double dx = target.getX() - this.mob.getX();
            double dy = (target.getY() + target.getBbHeight() * 0.5) - this.mob.getY();
            double dz = target.getZ() - this.mob.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;

            boolean dashing = this.dashCooldown <= 10 && distSq > 5.0 && distSq < 90.0;
            this.mob.setFinFlare(dashing ? 1.0F : 0.60F);

            if (distSq > 0.01) {
                double speed = this.mob.isInAnyLiquid() ? (dashing ? 0.34 : 0.24) : 0.12;
                double invLen = speed / Math.sqrt(distSq);
                double desiredY = this.mob.isInAnyLiquid() ? dy * invLen : this.mob.getDeltaMovement().y;
                this.mob.steerFluidVelocity(dx * invLen, desiredY, dz * invLen, 0.22);
            }
            if (dashing && this.dashCooldown <= 0) {
                this.dashCooldown = 65;
                if (LatexSoundThrottle.tryAcquireEntityCooldown(
                        this.mob,
                        LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                        LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
                    this.mob.playSound(ModSoundsV2.DIM_CRYSTAL_CHIME.get(), 0.52F, 1.28F);
                }
            }
            if (this.attackCooldown <= 0 && distSq <= 4.2 && this.mob.level() instanceof ServerLevel sl) {
                this.mob.doHurtTarget(sl, target);
                this.attackCooldown = 24;
            }
        }
    }

    /** Graceful reef-patrol & loose pair-schooling goal across water and liquid-latex lagoons. */
    private static final class SeaDragonReefPatrolGoal extends Goal {
        private final GlowingSeaDragonEntity mob;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;
        private int companionScanCooldown;
        private boolean hasCompanion;
        private double companionX;
        private double companionY;
        private double companionZ;

        private SeaDragonReefPatrolGoal(GlowingSeaDragonEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.mob.provokedTicks <= 0 && this.mob.isInAnyLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return this.mob.provokedTicks <= 0 && this.mob.isInAnyLiquid();
        }

        @Override
        public void start() {
            pickPatrolWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            if (this.companionScanCooldown <= 0) {
                scanNearbyDragon();
                this.companionScanCooldown = 28 + this.mob.getRandom().nextInt(18);
            } else {
                this.companionScanCooldown--;
            }

            double dx = this.waypointX - this.mob.getX();
            double dy = this.waypointY - this.mob.getY();
            double dz = this.waypointZ - this.mob.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;

            if (!this.hasWaypoint || this.retargetTicks <= 0 || distSq < 2.25 || this.mob.horizontalCollision) {
                pickPatrolWaypoint();
                dx = this.waypointX - this.mob.getX();
                dy = this.waypointY - this.mob.getY();
                dz = this.waypointZ - this.mob.getZ();
                distSq = dx * dx + dy * dy + dz * dz;
            }

            if (this.hasCompanion) {
                double cdx = this.companionX - this.mob.getX();
                double cdy = this.companionY - this.mob.getY();
                double cdz = this.companionZ - this.mob.getZ();
                double cDist = Math.sqrt(cdx * cdx + cdy * cdy + cdz * cdz);
                double pull = AquaReefFluidHelper.computeSchoolingPullWeight(cDist, 4.0, 13.0);
                if (pull > 0.0) {
                    dx = Mth.lerp(pull * 0.40, dx, cdx);
                    dy = Mth.lerp(pull * 0.40, dy, cdy);
                    dz = Mth.lerp(pull * 0.40, dz, cdz);
                    distSq = dx * dx + dy * dy + dz * dz;
                }
            }

            if (distSq > 0.01) {
                double speed = 0.165;
                double invLen = speed / Math.sqrt(distSq);
                this.mob.steerFluidVelocity(dx * invLen, dy * invLen, dz * invLen, 0.15);
            }
        }

        private void scanNearbyDragon() {
            Level lvl = this.mob.level();
            AABB box = this.mob.getBoundingBox().inflate(13.0, 5.0, 13.0);
            List<GlowingSeaDragonEntity> others = lvl.getEntitiesOfClass(GlowingSeaDragonEntity.class, box);
            double bestDistSq = Double.MAX_VALUE;
            GlowingSeaDragonEntity best = null;
            for (int i = 0; i < others.size(); i++) {
                GlowingSeaDragonEntity other = others.get(i);
                if (other == this.mob || !other.isAlive()) {
                    continue;
                }
                double dSq = this.mob.distanceToSqr(other);
                if (dSq > 12.0 && dSq < bestDistSq) {
                    bestDistSq = dSq;
                    best = other;
                }
            }
            if (best != null) {
                this.companionX = best.getX();
                this.companionY = best.getY();
                this.companionZ = best.getZ();
                this.hasCompanion = true;
            } else {
                this.hasCompanion = false;
            }
        }

        private void pickPatrolWaypoint() {
            Level lvl = this.mob.level();
            RandomSource rnd = this.mob.getRandom();
            for (int attempt = 0; attempt < 10; attempt++) {
                double ang = rnd.nextDouble() * Mth.TWO_PI;
                double rad = 4.0 + rnd.nextDouble() * 6.5;
                double cx = this.mob.getX() + Math.cos(ang) * rad;
                double cy = this.mob.getY() + (rnd.nextDouble() - 0.5) * 2.8;
                double cz = this.mob.getZ() + Math.sin(ang) * rad;
                if (AquaReefFluidHelper.isLoadedSwimmableCoordinate(lvl, cx, cy, cz, this.mob.probePos)) {
                    this.waypointX = cx;
                    this.waypointY = cy;
                    this.waypointZ = cz;
                    this.hasWaypoint = true;
                    this.retargetTicks = 55 + rnd.nextInt(50);
                    return;
                }
            }
            this.waypointX = this.mob.getX();
            this.waypointY = this.mob.getY() - 0.25;
            this.waypointZ = this.mob.getZ();
            this.hasWaypoint = true;
            this.retargetTicks = 35;
        }
    }
}
