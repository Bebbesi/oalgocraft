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
 * Bioluminescent Latex Shark ({@code latexcraft:v3_biolum_latex_shark}): sleek glossy black-rubber
 * aquatic predator ({@code 48 HP}) striped with neon-cyan dorsal &amp; gill lines.
 *
 * <p>Circles deep-sea prey through water, liquid latex, and liquid goo before surging forward in a
 * razor-fast hydrodynamic darting strike. Strictly zero-GC in tick/AI/spawn hot paths.
 */
public final class BiolumLatexSharkEntity extends Monster {

    public static final String ENTITY_ID = "v3_biolum_latex_shark";

    public static final double MAX_HEALTH = 48.0;
    public static final double ARMOR = 7.0;
    public static final double MOVEMENT_SPEED = 0.36;
    public static final double FLYING_SPEED = 0.44;
    public static final double ATTACK_DAMAGE = 9.0;
    public static final double FOLLOW_RANGE = 34.0;
    public static final double KNOCKBACK_RESISTANCE = 0.55;

    public static final int BITE_ANIM_TICKS = 12;
    public static final int HIT_COATING_TICKS = 160;
    public static final int HIT_SLOWNESS_TICKS = 60;

    private static final byte EVENT_SHARK_BITE = 5;

    // Preallocated static particle options (zero per-tick GC allocations)
    private static final DustParticleOptions NEON_CYAN_WAKE =
            new DustParticleOptions(0x20E0F2, 0.85F);
    private static final DustParticleOptions GLOSSY_BLACK_SPRAY =
            new DustParticleOptions(0x18202B, 0.78F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(BiolumLatexSharkEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_DARTING =
            SynchedEntityData.defineId(BiolumLatexSharkEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_STRIPE_CHARGE =
            SynchedEntityData.defineId(BiolumLatexSharkEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Float> DATA_BANK_ROLL =
            SynchedEntityData.defineId(BiolumLatexSharkEntity.class, EntityDataSerializers.FLOAT);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private double cachedSurfaceY = Double.NaN;
    private int biteAnimTicks;
    private int lastBurstTick = -10;

    public BiolumLatexSharkEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 14;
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
        builder.define(DATA_DARTING, Boolean.FALSE);
        builder.define(DATA_STRIPE_CHARGE, 0.2F);
        builder.define(DATA_BANK_ROLL, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new SharkDartStrikeGoal(this));
        this.goalSelector.addGoal(3, new SharkDeepCruiseGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 18.0F));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 8, true, false, null));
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

    public boolean isDarting() {
        return this.entityData.get(DATA_DARTING);
    }

    public float getStripeCharge() {
        return Math.clamp(this.entityData.get(DATA_STRIPE_CHARGE), 0.0F, 1.0F);
    }

    public float getBankRoll() {
        return Math.clamp(this.entityData.get(DATA_BANK_ROLL), -0.55F, 0.55F);
    }

    public float getBiteProgress(float partialTick) {
        if (this.biteAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.biteAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) BITE_ANIM_TICKS), 0.0F, 1.0F);
    }

    private void setDarting(boolean darting) {
        if (this.entityData.get(DATA_DARTING) != darting) {
            this.entityData.set(DATA_DARTING, darting);
        }
    }

    private void setStripeCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 5.0F) * 0.2F;
        if (Math.abs(this.entityData.get(DATA_STRIPE_CHARGE) - quantized) >= 0.05F) {
            this.entityData.set(DATA_STRIPE_CHARGE, quantized);
        }
    }

    private void setBankRoll(float roll) {
        float clamped = Math.clamp(roll, -0.55F, 0.55F);
        float quantized = Math.round(clamped * 10.0F) * 0.1F;
        if (Math.abs(this.entityData.get(DATA_BANK_ROLL) - quantized) >= 0.05F) {
            this.entityData.set(DATA_BANK_ROLL, quantized);
        }
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_SHARK_BITE) {
            this.biteAnimTicks = BITE_ANIM_TICKS;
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
        // Aquatic predator immune to fall impact
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.biteAnimTicks > 0) {
            this.biteAnimTicks--;
        }

        if (!this.level().isClientSide()) {
            boolean liquid = isInSwimmableLiquid();
            if (this.entityData.get(DATA_IN_LIQUID) != liquid) {
                this.entityData.set(DATA_IN_LIQUID, liquid);
            }
            if (this.getAirSupply() < this.getMaxAirSupply()) {
                this.setAirSupply(this.getMaxAirSupply());
            }
            this.setNoGravity(true);

            if (Double.isNaN(this.cachedSurfaceY) || (this.tickCount % 10) == 0) {
                this.cachedSurfaceY = sampleSurfaceY(this.getX(), this.getZ());
            }
            if ((this.tickCount % 6) == 0) {
                enforceSwimEnvelope(liquid);
            }
            if (this.getTarget() == null) {
                setDarting(false);
                setStripeCharge(0.2F);
                Vec3 v = this.getDeltaMovement();
                this.setDeltaMovement(v.x * 0.96, v.y * 0.92, v.z * 0.96);
            }
        } else {
            spawnSharkWakeParticles();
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
            this.setDeltaMovement(v.x * 0.92, Math.max(v.y, 0.22), v.z * 0.92);
            return;
        }
        if (this.getY() > maxY) {
            this.setDeltaMovement(v.x * 0.92, Math.min(v.y, -0.22), v.z * 0.92);
            return;
        }
        if (!inLiquid && this.getTarget() == null && !Double.isNaN(this.cachedSurfaceY)) {
            double maxSkimY = this.cachedSurfaceY + 1.6;
            if (this.getY() > maxSkimY) {
                this.setDeltaMovement(v.x, Mth.lerp(0.30, v.y, -0.20), v.z);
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
        this.biteAnimTicks = BITE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_SHARK_BITE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 1);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 48.0)) {
                serverLevel.sendParticles(
                        NEON_CYAN_WAKE,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.55,
                        living.getZ(),
                        7,
                        0.38,
                        0.30,
                        0.38,
                        0.08);
                serverLevel.sendParticles(
                        GLOSSY_BLACK_SPRAY,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.45,
                        living.getZ(),
                        5,
                        0.32,
                        0.26,
                        0.32,
                        0.06);
            }
            if (LatexSoundThrottle.tryAcquireEntityCooldown(
                    this,
                    LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                    LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
                this.playSound(
                        ModSoundsV2.V5_ANGLER_SNAP.get(),
                        AquaPredatorSwimSupport.clampPlaySoundVolume(0.95F),
                        0.76F + this.random.nextFloat() * 0.12F);
            }
        }
        return hurt;
    }

    private void spawnSharkWakeParticles() {
        boolean darting = isDarting();
        int interval = darting ? 2 : 7;
        if ((this.tickCount % interval) != 0) {
            return;
        }
        float yawRad = this.yBodyRot * Mth.DEG_TO_RAD;
        double backX = Mth.sin(yawRad) * 0.95;
        double backZ = -Mth.cos(yawRad) * 0.95;
        this.level().addParticle(
                darting ? NEON_CYAN_WAKE : GLOSSY_BLACK_SPRAY,
                this.getX() + backX + (this.random.nextDouble() - 0.5) * 0.35,
                this.getY() + 0.48 + (this.random.nextDouble() - 0.5) * 0.20,
                this.getZ() + backZ + (this.random.nextDouble() - 0.5) * 0.35,
                0.0,
                0.012,
                0.0);
    }

    private void steerHydrodynamic(double desiredX, double desiredY, double desiredZ, double blend) {
        Vec3 current = this.getDeltaMovement();
        double nx = Mth.lerp(blend, current.x, desiredX);
        double ny = Mth.lerp(blend, current.y, desiredY);
        double nz = Mth.lerp(blend, current.z, desiredZ);
        this.setDeltaMovement(nx, ny, nz);
        double horizSq = nx * nx + nz * nz;
        if (horizSq > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(nz, nx) * (180.0 / Math.PI)) - 90.0F;
            float deltaYaw = Mth.wrapDegrees(targetYaw - this.getYRot());
            float clampedTurn = Math.clamp(deltaYaw, -18.0F, 18.0F);
            float steppedYaw = this.getYRot() + clampedTurn;
            this.setYRot(steppedYaw);
            this.yBodyRot = steppedYaw;
            this.yHeadRot = steppedYaw;
            setBankRoll(clampedTurn * 0.024F);
        } else {
            setBankRoll(0.0F);
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 270;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSounds.LATEX_SQUEAK.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.70F;
    }

    /** Predatory circling stalk followed by a razor-fast hydrodynamic darting strike (zero GC). */
    private static final class SharkDartStrikeGoal extends Goal {
        private final BiolumLatexSharkEntity shark;
        private int biteCooldown;
        private int circleTicks;
        private int dartTicks;
        private double orbitAngle;
        private int orbitSign = 1;

        private SharkDartStrikeGoal(BiolumLatexSharkEntity shark) {
            this.shark = shark;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.shark.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.shark.getTarget();
            return target != null && target.isAlive() && this.shark.distanceToSqr(target) <= 38.0 * 38.0;
        }

        @Override
        public void start() {
            this.biteCooldown = 8;
            this.circleTicks = 24;
            this.dartTicks = 0;
            this.orbitSign = this.shark.random.nextBoolean() ? 1 : -1;
            LivingEntity target = this.shark.getTarget();
            if (target != null) {
                this.orbitAngle = Math.atan2(
                        this.shark.getZ() - target.getZ(),
                        this.shark.getX() - target.getX());
            }
        }

        @Override
        public void stop() {
            this.shark.setDarting(false);
            this.shark.setStripeCharge(0.2F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.shark.getTarget();
            if (target == null) {
                return;
            }
            if (this.biteCooldown > 0) {
                this.biteCooldown--;
            }
            this.shark.getLookControl().setLookAt(target, 32.0F, 32.0F);

            double dx = target.getX() - this.shark.getX();
            double dy = (target.getY() + target.getBbHeight() * 0.5) - this.shark.getY();
            double dz = target.getZ() - this.shark.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;
            float hpRatio = target.getMaxHealth() > 0.0F ? (target.getHealth() / target.getMaxHealth()) : 1.0F;

            if (this.dartTicks > 0) {
                this.dartTicks--;
                this.shark.setDarting(true);
                this.shark.setStripeCharge(1.0F);
                double dartSpeed = AquaPredatorSwimSupport.computeSharkSwimSpeed(
                        this.shark.isInSwimmableLiquid(), true, hpRatio);
                if (distSq > 0.0025) {
                    double invLen = dartSpeed / Math.sqrt(distSq);
                    this.shark.steerHydrodynamic(dx * invLen, dy * invLen, dz * invLen, 0.34);
                }
            } else {
                this.shark.setDarting(false);
                if (this.circleTicks > 0 && distSq > 12.0 && distSq < 169.0) {
                    this.circleTicks--;
                    this.orbitAngle += this.orbitSign * 0.14;
                    double orbitRadius = 6.8;
                    double goalX = target.getX() + Math.cos(this.orbitAngle) * orbitRadius;
                    double goalY = target.getY() + 0.6;
                    double goalZ = target.getZ() + Math.sin(this.orbitAngle) * orbitRadius;
                    double odx = goalX - this.shark.getX();
                    double ody = goalY - this.shark.getY();
                    double odz = goalZ - this.shark.getZ();
                    double oLenSq = odx * odx + ody * ody + odz * odz;
                    double cruiseSpeed = AquaPredatorSwimSupport.computeSharkSwimSpeed(
                            this.shark.isInSwimmableLiquid(), false, hpRatio);
                    if (oLenSq > 0.0025) {
                        double invLen = cruiseSpeed / Math.sqrt(oLenSq);
                        this.shark.steerHydrodynamic(odx * invLen, ody * invLen, odz * invLen, 0.22);
                    }
                    this.shark.setStripeCharge(1.0F - (this.circleTicks / 24.0F));
                } else {
                    // Launch fast darting strike!
                    this.dartTicks = 20;
                    this.circleTicks = 26 + this.shark.random.nextInt(14);
                    this.orbitSign = -this.orbitSign;
                    this.shark.setDarting(true);
                    this.shark.setStripeCharge(1.0F);
                    if (LatexSoundThrottle.tryAcquireEntityCooldown(
                            this.shark,
                            LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                            LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
                        this.shark.playSound(
                                ModSoundsV2.TANK_SPLASH_BLACK.get(),
                                AquaPredatorSwimSupport.clampPlaySoundVolume(0.84F),
                                0.90F + this.shark.random.nextFloat() * 0.12F);
                    }
                }
            }

            if (this.biteCooldown <= 0 && distSq <= 5.5 && this.shark.level() instanceof ServerLevel sl) {
                this.shark.doHurtTarget(sl, target);
                this.biteCooldown = 22;
                this.dartTicks = 0;
                this.shark.setDarting(false);
            }
        }
    }

    /** Sleek wide-arc shark cruise patrol across deep water & liquid-latex trenches. */
    private static final class SharkDeepCruiseGoal extends Goal {
        private final BiolumLatexSharkEntity shark;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;

        private SharkDeepCruiseGoal(BiolumLatexSharkEntity shark) {
            this.shark = shark;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.shark.getTarget() == null;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.waypointX - this.shark.getX();
            double dy = this.waypointY - this.shark.getY();
            double dz = this.waypointZ - this.shark.getZ();
            double lenSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasWaypoint || this.retargetTicks <= 0 || lenSq < 3.0) {
                pickWaypoint();
                dx = this.waypointX - this.shark.getX();
                dy = this.waypointY - this.shark.getY();
                dz = this.waypointZ - this.shark.getZ();
                lenSq = dx * dx + dy * dy + dz * dz;
            }
            if (lenSq > 0.0025) {
                double speed = this.shark.isInSwimmableLiquid() ? 0.28 : 0.18;
                double invLen = speed / Math.sqrt(lenSq);
                this.shark.steerHydrodynamic(dx * invLen, dy * invLen, dz * invLen, 0.16);
            }
        }

        private void pickWaypoint() {
            this.retargetTicks = 55 + this.shark.random.nextInt(55);
            Level lvl = this.shark.level();
            WorldBorder border = lvl.getWorldBorder();
            double minBx = border.getMinX() + 3.0;
            double maxBx = border.getMaxX() - 3.0;
            double minBz = border.getMinZ() + 3.0;
            double maxBz = border.getMaxZ() - 3.0;
            double minBy = lvl.getMinY() + 5.0;
            double maxBy = lvl.getMaxY() - 12.0;

            for (int attempt = 0; attempt < 8; attempt++) {
                double ang = this.shark.random.nextDouble() * Mth.TWO_PI;
                double radius = 7.0 + this.shark.random.nextDouble() * 9.0;
                double rawX = this.shark.getX() + Math.cos(ang) * radius;
                double rawZ = this.shark.getZ() + Math.sin(ang) * radius;
                double cx = minBx <= maxBx ? Math.clamp(rawX, minBx, maxBx) : border.getCenterX();
                double cz = minBz <= maxBz ? Math.clamp(rawZ, minBz, maxBz) : border.getCenterZ();
                double dy = (this.shark.random.nextDouble() - 0.5) * 3.5;
                double cy = minBy <= maxBy ? Math.clamp(this.shark.getY() + dy, minBy, maxBy) : this.shark.getY();
                if (AquaPredatorSwimSupport.isSwimmableFluidAt(lvl, cx, cy, cz, this.shark.probePos)) {
                    this.waypointX = cx;
                    this.waypointY = cy;
                    this.waypointZ = cz;
                    this.hasWaypoint = true;
                    return;
                }
            }

            double ang = this.shark.random.nextDouble() * Mth.TWO_PI;
            double radius = 6.0 + this.shark.random.nextDouble() * 6.0;
            double rawX = this.shark.getX() + Math.cos(ang) * radius;
            double rawZ = this.shark.getZ() + Math.sin(ang) * radius;
            this.waypointX = minBx <= maxBx ? Math.clamp(rawX, minBx, maxBx) : border.getCenterX();
            double baseY = Double.isNaN(this.shark.cachedSurfaceY) ? this.shark.getY() : this.shark.cachedSurfaceY;
            double rawY = this.shark.isInSwimmableLiquid()
                    ? this.shark.getY() + (this.shark.random.nextDouble() - 0.5) * 2.5
                    : baseY + 0.6;
            this.waypointY = minBy <= maxBy ? Math.clamp(rawY, minBy, maxBy) : this.shark.getY();
            this.waypointZ = minBz <= maxBz ? Math.clamp(rawZ, minBz, maxBz) : border.getCenterZ();
            this.hasWaypoint = true;
        }
    }
}
