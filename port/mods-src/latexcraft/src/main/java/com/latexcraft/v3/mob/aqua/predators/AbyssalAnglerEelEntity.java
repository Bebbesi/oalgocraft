package com.latexcraft.v3.mob.aqua.predators;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.util.Mth;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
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
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.border.WorldBorder;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.phys.Vec3;

/**
 * Abyssal Angler Eel ({@code latexcraft:v3_abyssal_angler_eel}): serpentine glowing-esca ambush
 * predator ({@code 34 HP}) prowling deep water, liquid latex, and liquid goo trenches.
 *
 * <p>Flickers its bioluminescent esca bulb to lure prey closer before executing a sudden darting
 * lunging bite with snapping fanged jaws. Strictly zero-GC in tick/AI/spawn hot paths.
 */
public final class AbyssalAnglerEelEntity extends Monster {

    public static final String ENTITY_ID = "v3_abyssal_angler_eel";

    public static final double MAX_HEALTH = 34.0;
    public static final double ARMOR = 4.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FLYING_SPEED = 0.36;
    public static final double ATTACK_DAMAGE = 6.5;
    public static final double FOLLOW_RANGE = 28.0;
    public static final double KNOCKBACK_RESISTANCE = 0.30;

    public static final int BITE_ANIM_TICKS = 14;
    public static final int HIT_COATING_TICKS = 120;
    public static final int HIT_DARKNESS_TICKS = 50;
    public static final int HIT_SLOWNESS_TICKS = 45;

    private static final byte EVENT_LUNGE_BITE = 4;

    // Preallocated static particles (zero per-tick allocations)
    private static final DustParticleOptions ESCA_CYAN_DUST =
            new DustParticleOptions(0x38E2F2, 0.80F);
    private static final DustParticleOptions ESCA_GOLD_DUST =
            new DustParticleOptions(0xF0D264, 0.72F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(AbyssalAnglerEelEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_LUNGING =
            SynchedEntityData.defineId(AbyssalAnglerEelEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_LURE_FLICKER =
            SynchedEntityData.defineId(AbyssalAnglerEelEntity.class, EntityDataSerializers.FLOAT);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private double cachedSurfaceY = Double.NaN;
    private int jawSnapTicks;
    private int lastParticleBurstTick = -10;
    private float ambushFlare;

    public AbyssalAnglerEelEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 10;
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

    @Override
    protected PathNavigation createNavigation(Level level) {
        FlyingPathNavigation nav = new FlyingPathNavigation(this, level);
        nav.setCanOpenDoors(false);
        nav.setCanFloat(false);
        return nav;
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_IN_LIQUID, Boolean.TRUE);
        builder.define(DATA_LUNGING, Boolean.FALSE);
        builder.define(DATA_LURE_FLICKER, 0.35F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new AnglerEelAmbushLungeGoal(this));
        this.goalSelector.addGoal(3, new AnglerEelTrenchPatrolGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 16.0F));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isInSwimmableLiquid() {
        return AquaPredatorSwimSupport.isEntityInSwimmableFluid(this, this.probePos);
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public boolean isLunging() {
        return this.entityData.get(DATA_LUNGING);
    }

    public float getLureFlicker() {
        return Math.clamp(this.entityData.get(DATA_LURE_FLICKER), 0.0F, 1.0F);
    }

    public float getJawSnapProgress(float partialTick) {
        if (this.jawSnapTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.jawSnapTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) BITE_ANIM_TICKS), 0.0F, 1.0F);
    }

    private void setLunging(boolean lunging) {
        if (this.entityData.get(DATA_LUNGING) != lunging) {
            this.entityData.set(DATA_LUNGING, lunging);
        }
    }

    private void updateSyncedLureFlicker(float flare) {
        this.ambushFlare = Math.clamp(flare, 0.0F, 1.0F);
        float computed = AquaPredatorSwimSupport.computeLureFlicker(this.tickCount, this.ambushFlare);
        float quantized = Math.round(computed * 10.0F) * 0.1F;
        if (Math.abs(this.entityData.get(DATA_LURE_FLICKER) - quantized) >= 0.08F) {
            this.entityData.set(DATA_LURE_FLICKER, quantized);
        }
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_LUNGE_BITE) {
            this.jawSnapTicks = BITE_ANIM_TICKS;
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
        // Deep-sea predator immune to fall impact
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.jawSnapTicks > 0) {
            this.jawSnapTicks--;
        }

        if (!this.level().isClientSide()) {
            boolean liquid = isInSwimmableLiquid();
            if (this.entityData.get(DATA_IN_LIQUID) != liquid) {
                this.entityData.set(DATA_IN_LIQUID, liquid);
            }
            if (liquid) {
                this.setAirSupply(this.getMaxAirSupply());
            } else if (this.getAirSupply() < this.getMaxAirSupply()) {
                this.setAirSupply(this.getMaxAirSupply());
            }
            this.setNoGravity(true);

            if (Double.isNaN(this.cachedSurfaceY) || (this.tickCount % 10) == 0) {
                this.cachedSurfaceY = sampleSurfaceY(this.getX(), this.getZ());
            }
            if ((this.tickCount % 6) == 0) {
                enforceSwimEnvelope(liquid);
            }
            if ((this.tickCount % 4) == 0) {
                updateSyncedLureFlicker(this.getTarget() == null ? 0.0F : this.ambushFlare);
            }
            if (this.getTarget() == null) {
                setLunging(false);
                Vec3 vel = this.getDeltaMovement();
                this.setDeltaMovement(vel.x * 0.94, vel.y * 0.90, vel.z * 0.94);
            }
        } else {
            spawnEscaFlickerParticles();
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
            this.setDeltaMovement(v.x * 0.9, Math.max(v.y, 0.20), v.z * 0.9);
            return;
        }
        if (this.getY() > maxY) {
            this.setDeltaMovement(v.x * 0.9, Math.min(v.y, -0.20), v.z * 0.9);
            return;
        }
        if (!inLiquid && this.getTarget() == null && !Double.isNaN(this.cachedSurfaceY)) {
            double maxSkimY = this.cachedSurfaceY + 1.8;
            if (this.getY() > maxSkimY) {
                this.setDeltaMovement(v.x, Mth.lerp(0.28, v.y, -0.18), v.z);
            }
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastParticleBurstTick < 4) {
            return false;
        }
        this.lastParticleBurstTick = this.tickCount;
        return true;
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.jawSnapTicks = BITE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_LUNGE_BITE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.DARKNESS, HIT_DARKNESS_TICKS, 0), this);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 48.0)) {
                serverLevel.sendParticles(
                        ESCA_CYAN_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.55,
                        living.getZ(),
                        5,
                        0.28,
                        0.25,
                        0.28,
                        0.05);
                serverLevel.sendParticles(
                        ESCA_GOLD_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.60,
                        living.getZ(),
                        4,
                        0.25,
                        0.20,
                        0.25,
                        0.04);
            }
            if (LatexSoundThrottle.tryAcquireEntityCooldown(
                    this,
                    LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                    LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
                this.playSound(
                        ModSoundsV2.V5_ANGLER_SNAP.get(),
                        AquaPredatorSwimSupport.clampPlaySoundVolume(0.88F),
                        0.96F + this.random.nextFloat() * 0.14F);
            }
        }
        return hurt;
    }

    private void spawnEscaFlickerParticles() {
        float flicker = getLureFlicker();
        int interval = isLunging() ? 2 : (flicker > 0.65F ? 4 : 9);
        if ((this.tickCount % interval) != 0) {
            return;
        }
        float yawRad = this.yBodyRot * Mth.DEG_TO_RAD;
        double lureX = this.getX() - Mth.sin(yawRad) * 1.05;
        double lureZ = this.getZ() + Mth.cos(yawRad) * 1.05;
        this.level().addParticle(
                (this.tickCount & 1) == 0 ? ESCA_CYAN_DUST : ESCA_GOLD_DUST,
                lureX,
                this.getY() + 0.72,
                lureZ,
                0.0,
                0.014,
                0.0);
    }

    private void steerAlongVelocity(double desiredX, double desiredY, double desiredZ, double blend) {
        Vec3 current = this.getDeltaMovement();
        double nx = Mth.lerp(blend, current.x, desiredX);
        double ny = Mth.lerp(blend, current.y, desiredY);
        double nz = Mth.lerp(blend, current.z, desiredZ);
        this.setDeltaMovement(nx, ny, nz);
        double horizSq = nx * nx + nz * nz;
        if (horizSq > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(nz, nx) * (180.0 / Math.PI)) - 90.0F;
            float deltaYaw = Mth.wrapDegrees(targetYaw - this.getYRot());
            float steppedYaw = this.getYRot() + Math.clamp(deltaYaw, -16.0F, 16.0F);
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
        return 280;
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

    /** Stalking lure-flicker charge followed by an explosive lunging bite (zero allocations). */
    private static final class AnglerEelAmbushLungeGoal extends Goal {
        private final AbyssalAnglerEelEntity eel;
        private int biteCooldown;
        private int lungeChargeTicks;
        private int activeLungeTicks;

        private AnglerEelAmbushLungeGoal(AbyssalAnglerEelEntity eel) {
            this.eel = eel;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.eel.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.eel.getTarget();
            return target != null && target.isAlive() && this.eel.distanceToSqr(target) <= 32.0 * 32.0;
        }

        @Override
        public void start() {
            this.biteCooldown = 10;
            this.lungeChargeTicks = 0;
            this.activeLungeTicks = 0;
        }

        @Override
        public void stop() {
            this.eel.setLunging(false);
            this.eel.updateSyncedLureFlicker(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.eel.getTarget();
            if (target == null) {
                return;
            }
            if (this.biteCooldown > 0) {
                this.biteCooldown--;
            }
            this.eel.getLookControl().setLookAt(target, 30.0F, 30.0F);

            double dx = target.getX() - this.eel.getX();
            double dy = (target.getY() + target.getBbHeight() * 0.45) - this.eel.getY();
            double dz = target.getZ() - this.eel.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;

            if (this.activeLungeTicks > 0) {
                this.activeLungeTicks--;
                this.eel.setLunging(true);
                this.eel.updateSyncedLureFlicker(1.0F);
                double speed = this.eel.isInSwimmableLiquid() ? 0.54 : 0.34;
                if (distSq > 0.0025) {
                    double invLen = speed / Math.sqrt(distSq);
                    this.eel.steerAlongVelocity(dx * invLen, dy * invLen, dz * invLen, 0.32);
                }
            } else {
                this.eel.setLunging(false);
                if (distSq <= 81.0 && this.biteCooldown <= 6) {
                    this.lungeChargeTicks = Math.min(14, this.lungeChargeTicks + 1);
                    this.eel.updateSyncedLureFlicker(this.lungeChargeTicks / 14.0F);
                    if (this.lungeChargeTicks >= 14 && distSq <= 64.0) {
                        this.activeLungeTicks = 12;
                        this.lungeChargeTicks = 0;
                        if (LatexSoundThrottle.tryAcquireEntityCooldown(
                                this.eel,
                                LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                                LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
                            this.eel.playSound(
                                    ModSoundsV2.TANK_SPLASH_BLACK.get(),
                                    AquaPredatorSwimSupport.clampPlaySoundVolume(0.76F),
                                    1.12F);
                        }
                    }
                } else {
                    this.lungeChargeTicks = Math.max(0, this.lungeChargeTicks - 1);
                    this.eel.updateSyncedLureFlicker(distSq <= 100.0 ? 0.45F : 0.20F);
                }

                double speed = this.eel.isInSwimmableLiquid() ? 0.28 : 0.20;
                if (distSq > 0.0025) {
                    double invLen = speed / Math.sqrt(distSq);
                    this.eel.steerAlongVelocity(dx * invLen, dy * invLen, dz * invLen, 0.18);
                }
            }

            if (this.biteCooldown <= 0 && distSq <= 4.6 && this.eel.level() instanceof ServerLevel sl) {
                this.eel.doHurtTarget(sl, target);
                this.biteCooldown = 26;
                this.activeLungeTicks = 0;
                this.lungeChargeTicks = 0;
                this.eel.setLunging(false);
            }
        }
    }

    /** Deep-trench serpentine patrol staying within swimmable water/latex/goo pools. */
    private static final class AnglerEelTrenchPatrolGoal extends Goal {
        private final AbyssalAnglerEelEntity eel;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;

        private AnglerEelTrenchPatrolGoal(AbyssalAnglerEelEntity eel) {
            this.eel = eel;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.eel.getTarget() == null;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.waypointX - this.eel.getX();
            double dy = this.waypointY - this.eel.getY();
            double dz = this.waypointZ - this.eel.getZ();
            double lenSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasWaypoint || this.retargetTicks <= 0 || lenSq < 2.25) {
                pickWaypoint();
                dx = this.waypointX - this.eel.getX();
                dy = this.waypointY - this.eel.getY();
                dz = this.waypointZ - this.eel.getZ();
                lenSq = dx * dx + dy * dy + dz * dz;
            }
            if (lenSq > 0.0025) {
                double speed = this.eel.isInSwimmableLiquid() ? 0.22 : 0.15;
                double invLen = speed / Math.sqrt(lenSq);
                this.eel.steerAlongVelocity(dx * invLen, dy * invLen, dz * invLen, 0.16);
            }
        }

        private void pickWaypoint() {
            this.retargetTicks = 45 + this.eel.random.nextInt(55);
            Level lvl = this.eel.level();
            WorldBorder border = lvl.getWorldBorder();
            double minBx = border.getMinX() + 2.0;
            double maxBx = border.getMaxX() - 2.0;
            double minBz = border.getMinZ() + 2.0;
            double maxBz = border.getMaxZ() - 2.0;
            double minBy = lvl.getMinY() + 5.0;
            double maxBy = lvl.getMaxY() - 12.0;

            for (int attempt = 0; attempt < 8; attempt++) {
                double ang = this.eel.random.nextDouble() * Mth.TWO_PI;
                double radius = 4.0 + this.eel.random.nextDouble() * 7.0;
                double rawX = this.eel.getX() + Math.cos(ang) * radius;
                double rawZ = this.eel.getZ() + Math.sin(ang) * radius;
                double cx = minBx <= maxBx ? Math.clamp(rawX, minBx, maxBx) : border.getCenterX();
                double cz = minBz <= maxBz ? Math.clamp(rawZ, minBz, maxBz) : border.getCenterZ();
                double dy = (this.eel.random.nextDouble() - 0.5) * 3.0;
                double cy = minBy <= maxBy ? Math.clamp(this.eel.getY() + dy, minBy, maxBy) : this.eel.getY();
                if (AquaPredatorSwimSupport.isSwimmableFluidAt(lvl, cx, cy, cz, this.eel.probePos)) {
                    this.waypointX = cx;
                    this.waypointY = cy;
                    this.waypointZ = cz;
                    this.hasWaypoint = true;
                    return;
                }
            }

            double ang = this.eel.random.nextDouble() * Mth.TWO_PI;
            double radius = 4.0 + this.eel.random.nextDouble() * 4.5;
            double rawX = this.eel.getX() + Math.cos(ang) * radius;
            double rawZ = this.eel.getZ() + Math.sin(ang) * radius;
            this.waypointX = minBx <= maxBx ? Math.clamp(rawX, minBx, maxBx) : border.getCenterX();
            double baseY = Double.isNaN(this.eel.cachedSurfaceY) ? this.eel.getY() : this.eel.cachedSurfaceY;
            double rawY = this.eel.isInSwimmableLiquid()
                    ? this.eel.getY() + (this.eel.random.nextDouble() - 0.5) * 2.0
                    : baseY + 0.6;
            this.waypointY = minBy <= maxBy ? Math.clamp(rawY, minBy, maxBy) : this.eel.getY();
            this.waypointZ = minBz <= maxBz ? Math.clamp(rawZ, minBz, maxBz) : border.getCenterZ();
            this.hasWaypoint = true;
        }
    }
}
