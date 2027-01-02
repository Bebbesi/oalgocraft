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
 * Radiant Sea Serpent ({@code latexcraft:v3_radiant_sea_serpent}): long 9-segment bioluminescent
 * deep-trench apex serpent ({@code 64 HP}) swimming cleanly through water, liquid latex, and
 * liquid goo pools.
 *
 * <p>Charges bio-electric energy along its luminous spine segments before unleashing a telegraphed
 * shock-coil discharge that damages and electrifies nearby prey. Strictly zero-GC in hot paths.
 */
public final class RadiantSeaSerpentEntity extends Monster {

    public static final String ENTITY_ID = "v3_radiant_sea_serpent";

    public static final double MAX_HEALTH = 64.0;
    public static final double ARMOR = 9.0;
    public static final double MOVEMENT_SPEED = 0.34;
    public static final double FLYING_SPEED = 0.40;
    public static final double ATTACK_DAMAGE = 10.5;
    public static final double FOLLOW_RANGE = 36.0;
    public static final double KNOCKBACK_RESISTANCE = 0.70;

    public static final double SHOCK_COIL_RADIUS = 4.8;
    public static final float SHOCK_COIL_MAX_DAMAGE = 8.5F;
    public static final int SHOCK_ANIM_TICKS = 18;
    public static final int BITE_ANIM_TICKS = 14;
    public static final int HIT_COATING_TICKS = 160;
    public static final int SHOCK_SLOWNESS_TICKS = 70;
    public static final int SHOCK_GLOWING_TICKS = 80;

    private static final byte EVENT_SHOCK_COIL = 6;
    private static final byte EVENT_SERPENT_BITE = 7;

    // Preallocated static particle options (zero per-tick GC allocations)
    private static final DustParticleOptions RADIANT_AQUA_DUST =
            new DustParticleOptions(0x46E8D0, 0.90F);
    private static final DustParticleOptions SHOCK_GOLD_DUST =
            new DustParticleOptions(0xF0DA68, 0.85F);
    private static final DustParticleOptions SHOCK_VIOLET_DUST =
            new DustParticleOptions(0x9C68F0, 0.80F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(RadiantSeaSerpentEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_COIL_CHARGE =
            SynchedEntityData.defineId(RadiantSeaSerpentEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_SHOCK_ACTIVE =
            SynchedEntityData.defineId(RadiantSeaSerpentEntity.class, EntityDataSerializers.BOOLEAN);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private double cachedSurfaceY = Double.NaN;
    private int shockAnimTicks;
    private int biteAnimTicks;
    private int lastBurstTick = -10;

    public RadiantSeaSerpentEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 18;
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
        builder.define(DATA_COIL_CHARGE, 0.0F);
        builder.define(DATA_SHOCK_ACTIVE, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new SerpentShockCoilGoal(this));
        this.goalSelector.addGoal(3, new SerpentTrenchGlideGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 20.0F));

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

    public float getCoilCharge() {
        return Math.clamp(this.entityData.get(DATA_COIL_CHARGE), 0.0F, 1.0F);
    }

    public boolean isShockActive() {
        return this.entityData.get(DATA_SHOCK_ACTIVE);
    }

    public float getShockProgress(float partialTick) {
        if (this.shockAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.shockAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SHOCK_ANIM_TICKS), 0.0F, 1.0F);
    }

    public float getBiteProgress(float partialTick) {
        if (this.biteAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.biteAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) BITE_ANIM_TICKS), 0.0F, 1.0F);
    }

    private void setCoilCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 5.0F) * 0.2F;
        if (Math.abs(this.entityData.get(DATA_COIL_CHARGE) - quantized) >= 0.05F) {
            this.entityData.set(DATA_COIL_CHARGE, quantized);
        }
    }

    private void setShockActive(boolean active) {
        if (this.entityData.get(DATA_SHOCK_ACTIVE) != active) {
            this.entityData.set(DATA_SHOCK_ACTIVE, active);
        }
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_SHOCK_COIL) {
            this.shockAnimTicks = SHOCK_ANIM_TICKS;
        } else if (id == EVENT_SERPENT_BITE) {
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
        // Deep-sea apex serpent immune to fall impact
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.shockAnimTicks > 0) {
            this.shockAnimTicks--;
        }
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
                setCoilCharge(0.0F);
                setShockActive(false);
                Vec3 v = this.getDeltaMovement();
                this.setDeltaMovement(v.x * 0.95, v.y * 0.90, v.z * 0.95);
            }
        } else {
            spawnRadiantTrailParticles();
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
            this.setDeltaMovement(v.x * 0.9, Math.min(v.y, -0.22), v.z * 0.9);
            return;
        }
        if (!inLiquid && this.getTarget() == null && !Double.isNaN(this.cachedSurfaceY)) {
            double maxSkimY = this.cachedSurfaceY + 2.2;
            if (this.getY() > maxSkimY) {
                this.setDeltaMovement(v.x, Mth.lerp(0.28, v.y, -0.18), v.z);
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

    /** Executes the Radiant Sea Serpent's signature bio-electric Shock-Coil Discharge. */
    private void unleashShockCoil(ServerLevel serverLevel, LivingEntity primaryTarget) {
        this.shockAnimTicks = SHOCK_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_SHOCK_COIL);

        double dx = primaryTarget.getX() - this.getX();
        double dy = primaryTarget.getY() - this.getY();
        double dz = primaryTarget.getZ() - this.getZ();
        double distSq = dx * dx + dy * dy + dz * dz;
        float shockDmg = AquaPredatorSwimSupport.computeShockCoilDamage(
                distSq, SHOCK_COIL_RADIUS, SHOCK_COIL_MAX_DAMAGE);
        if (shockDmg > 0.0F) {
            primaryTarget.hurtServer(serverLevel, serverLevel.damageSources().mobAttack(this), shockDmg);
            ModEffectsV2.applyBlackGooCoating(primaryTarget, HIT_COATING_TICKS, 1);
            primaryTarget.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, SHOCK_SLOWNESS_TICKS, 1), this);
            primaryTarget.addEffect(new MobEffectInstance(MobEffects.GLOWING, SHOCK_GLOWING_TICKS, 0), this);
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            for (int i = 0; i < 12; i++) {
                double ang = (Mth.TWO_PI * i) / 12.0;
                double rx = this.getX() + Math.cos(ang) * 2.1;
                double rz = this.getZ() + Math.sin(ang) * 2.1;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? SHOCK_GOLD_DUST : RADIANT_AQUA_DUST,
                        rx,
                        this.getY() + 0.55,
                        rz,
                        1,
                        0.15,
                        0.15,
                        0.15,
                        0.04);
            }
            serverLevel.sendParticles(
                    SHOCK_VIOLET_DUST,
                    primaryTarget.getX(),
                    primaryTarget.getY() + primaryTarget.getBbHeight() * 0.5,
                    primaryTarget.getZ(),
                    6,
                    0.35,
                    0.30,
                    0.35,
                    0.06);
        }

        if (LatexSoundThrottle.tryAcquireEntityCooldown(
                this,
                LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
            this.playSound(
                    ModSounds.BATON_SHOCK.get(),
                    AquaPredatorSwimSupport.clampPlaySoundVolume(0.98F),
                    0.82F + this.random.nextFloat() * 0.14F);
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.biteAnimTicks = BITE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_SERPENT_BITE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.GLOWING, 50, 0), this);
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 48.0)) {
                serverLevel.sendParticles(
                        RADIANT_AQUA_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.55,
                        living.getZ(),
                        5,
                        0.30,
                        0.28,
                        0.30,
                        0.05);
            }
            if (LatexSoundThrottle.tryAcquireEntityCooldown(
                    this,
                    LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                    LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
                this.playSound(
                        ModSoundsV2.V8_SERPENT_HISS.get(),
                        AquaPredatorSwimSupport.clampPlaySoundVolume(0.92F),
                        0.90F + this.random.nextFloat() * 0.14F);
            }
        }
        return hurt;
    }

    private void spawnRadiantTrailParticles() {
        float charge = getCoilCharge();
        int interval = (charge > 0.55F || isShockActive()) ? 2 : 7;
        if ((this.tickCount % interval) != 0) {
            return;
        }
        DustParticleOptions dust = charge > 0.60F
                ? ((this.tickCount & 1) == 0 ? SHOCK_GOLD_DUST : SHOCK_VIOLET_DUST)
                : RADIANT_AQUA_DUST;
        this.level().addParticle(
                dust,
                this.getX() + (this.random.nextDouble() - 0.5) * 0.90,
                this.getY() + 0.45 + (this.random.nextDouble() - 0.5) * 0.35,
                this.getZ() + (this.random.nextDouble() - 0.5) * 0.90,
                0.0,
                0.018,
                0.0);
    }

    private void steerSerpentine(double desiredX, double desiredY, double desiredZ, double blend) {
        Vec3 current = this.getDeltaMovement();
        double nx = Mth.lerp(blend, current.x, desiredX);
        double ny = Mth.lerp(blend, current.y, desiredY);
        double nz = Mth.lerp(blend, current.z, desiredZ);
        this.setDeltaMovement(nx, ny, nz);
        double horizSq = nx * nx + nz * nz;
        if (horizSq > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(nz, nx) * (180.0 / Math.PI)) - 90.0F;
            float deltaYaw = Mth.wrapDegrees(targetYaw - this.getYRot());
            float steppedYaw = this.getYRot() + Math.clamp(deltaYaw, -13.0F, 13.0F);
            this.setYRot(steppedYaw);
            this.yBodyRot = steppedYaw;
            this.yHeadRot = steppedYaw;
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V8_SERPENT_HISS.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 300;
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
        return ModSoundsV2.V8_HYDRA_SURGE.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.74F;
    }

    /** Coiling pursuit, bio-electric charge-up, shock-coil discharge, and fang strike (zero GC). */
    private static final class SerpentShockCoilGoal extends Goal {
        private final RadiantSeaSerpentEntity serpent;
        private int biteCooldown;
        private int shockCooldown;
        private int chargeTicks;
        private int shockVisualTicks;
        private double coilAngle;

        private SerpentShockCoilGoal(RadiantSeaSerpentEntity serpent) {
            this.serpent = serpent;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.serpent.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.serpent.getTarget();
            return target != null && target.isAlive() && this.serpent.distanceToSqr(target) <= 40.0 * 40.0;
        }

        @Override
        public void start() {
            this.biteCooldown = 12;
            this.shockCooldown = 45;
            this.chargeTicks = 0;
            this.shockVisualTicks = 0;
            LivingEntity target = this.serpent.getTarget();
            if (target != null) {
                this.coilAngle = Math.atan2(
                        this.serpent.getZ() - target.getZ(),
                        this.serpent.getX() - target.getX());
            }
        }

        @Override
        public void stop() {
            this.serpent.setCoilCharge(0.0F);
            this.serpent.setShockActive(false);
        }

        @Override
        public void tick() {
            LivingEntity target = this.serpent.getTarget();
            if (target == null) {
                return;
            }
            if (this.biteCooldown > 0) {
                this.biteCooldown--;
            }
            if (this.shockCooldown > 0) {
                this.shockCooldown--;
            }
            if (this.shockVisualTicks > 0) {
                this.shockVisualTicks--;
                this.serpent.setShockActive(this.shockVisualTicks > 0);
            }
            this.serpent.getLookControl().setLookAt(target, 28.0F, 28.0F);

            double dx = target.getX() - this.serpent.getX();
            double dy = (target.getY() + target.getBbHeight() * 0.5) - this.serpent.getY();
            double dz = target.getZ() - this.serpent.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;

            // Coil around target while building Shock-Coil bio-electric charge
            if (this.shockCooldown <= 0 && distSq <= 36.0) {
                this.chargeTicks++;
                this.serpent.setCoilCharge(Math.min(1.0F, this.chargeTicks / 22.0F));
                this.coilAngle += 0.22;
                double coilR = 2.6;
                double cx = target.getX() + Math.cos(this.coilAngle) * coilR - this.serpent.getX();
                double cy = (target.getY() + 0.7) - this.serpent.getY();
                double cz = target.getZ() + Math.sin(this.coilAngle) * coilR - this.serpent.getZ();
                double cLenSq = cx * cx + cy * cy + cz * cz;
                if (cLenSq > 0.0025) {
                    double speed = this.serpent.isInSwimmableLiquid() ? 0.36 : 0.24;
                    double invLen = speed / Math.sqrt(cLenSq);
                    this.serpent.steerSerpentine(cx * invLen, cy * invLen, cz * invLen, 0.24);
                }

                if (this.chargeTicks >= 22 && this.serpent.level() instanceof ServerLevel sl) {
                    this.serpent.unleashShockCoil(sl, target);
                    this.chargeTicks = 0;
                    this.shockCooldown = 90;
                    this.shockVisualTicks = SHOCK_ANIM_TICKS;
                    this.serpent.setCoilCharge(0.0F);
                    this.serpent.setShockActive(true);
                }
            } else {
                this.chargeTicks = Math.max(0, this.chargeTicks - 1);
                this.serpent.setCoilCharge(this.chargeTicks / 22.0F);
                double speed = this.serpent.isInSwimmableLiquid() ? 0.34 : 0.23;
                if (distSq > 0.0025) {
                    double invLen = speed / Math.sqrt(distSq);
                    this.serpent.steerSerpentine(dx * invLen, dy * invLen, dz * invLen, 0.20);
                }
                if (this.biteCooldown <= 0 && distSq <= 5.8 && this.serpent.level() instanceof ServerLevel sl) {
                    this.serpent.doHurtTarget(sl, target);
                    this.biteCooldown = 28;
                }
            }
        }
    }

    /** Majestic deep-trench patrol glide staying inside swimmable water & liquid-latex basins. */
    private static final class SerpentTrenchGlideGoal extends Goal {
        private final RadiantSeaSerpentEntity serpent;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;

        private SerpentTrenchGlideGoal(RadiantSeaSerpentEntity serpent) {
            this.serpent = serpent;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.serpent.getTarget() == null;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.waypointX - this.serpent.getX();
            double dy = this.waypointY - this.serpent.getY();
            double dz = this.waypointZ - this.serpent.getZ();
            double lenSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasWaypoint || this.retargetTicks <= 0 || lenSq < 3.5) {
                pickWaypoint();
                dx = this.waypointX - this.serpent.getX();
                dy = this.waypointY - this.serpent.getY();
                dz = this.waypointZ - this.serpent.getZ();
                lenSq = dx * dx + dy * dy + dz * dz;
            }
            if (lenSq > 0.0025) {
                double speed = this.serpent.isInSwimmableLiquid() ? 0.25 : 0.16;
                double invLen = speed / Math.sqrt(lenSq);
                this.serpent.steerSerpentine(dx * invLen, dy * invLen, dz * invLen, 0.14);
            }
        }

        private void pickWaypoint() {
            this.retargetTicks = 60 + this.serpent.random.nextInt(60);
            Level lvl = this.serpent.level();
            WorldBorder border = lvl.getWorldBorder();
            double minBx = border.getMinX() + 3.0;
            double maxBx = border.getMaxX() - 3.0;
            double minBz = border.getMinZ() + 3.0;
            double maxBz = border.getMaxZ() - 3.0;
            double minBy = lvl.getMinY() + 5.0;
            double maxBy = lvl.getMaxY() - 12.0;

            for (int attempt = 0; attempt < 8; attempt++) {
                double ang = this.serpent.random.nextDouble() * Mth.TWO_PI;
                double radius = 8.0 + this.serpent.random.nextDouble() * 10.0;
                double rawX = this.serpent.getX() + Math.cos(ang) * radius;
                double rawZ = this.serpent.getZ() + Math.sin(ang) * radius;
                double cx = minBx <= maxBx ? Math.clamp(rawX, minBx, maxBx) : border.getCenterX();
                double cz = minBz <= maxBz ? Math.clamp(rawZ, minBz, maxBz) : border.getCenterZ();
                double dy = (this.serpent.random.nextDouble() - 0.5) * 4.0;
                double cy = minBy <= maxBy ? Math.clamp(this.serpent.getY() + dy, minBy, maxBy) : this.serpent.getY();
                if (AquaPredatorSwimSupport.isSwimmableFluidAt(lvl, cx, cy, cz, this.serpent.probePos)) {
                    this.waypointX = cx;
                    this.waypointY = cy;
                    this.waypointZ = cz;
                    this.hasWaypoint = true;
                    return;
                }
            }

            double ang = this.serpent.random.nextDouble() * Mth.TWO_PI;
            double radius = 6.0 + this.serpent.random.nextDouble() * 7.0;
            double rawX = this.serpent.getX() + Math.cos(ang) * radius;
            double rawZ = this.serpent.getZ() + Math.sin(ang) * radius;
            this.waypointX = minBx <= maxBx ? Math.clamp(rawX, minBx, maxBx) : border.getCenterX();
            double baseY = Double.isNaN(this.serpent.cachedSurfaceY) ? this.serpent.getY() : this.serpent.cachedSurfaceY;
            double rawY = this.serpent.isInSwimmableLiquid()
                    ? this.serpent.getY() + (this.serpent.random.nextDouble() - 0.5) * 3.0
                    : baseY + 0.8;
            this.waypointY = minBy <= maxBy ? Math.clamp(rawY, minBy, maxBy) : this.serpent.getY();
            this.waypointZ = minBz <= maxBz ? Math.clamp(rawZ, minBz, maxBz) : border.getCenterZ();
            this.hasWaypoint = true;
        }
    }
}
