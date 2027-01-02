package com.latexcraft.v2.mob.v3.tentacle;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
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
import net.minecraft.world.phys.Vec3;

/**
 * Eerie floating/stalking glossy-black eldritch latex predator
 * ({@code latexcraft:latex_tendril_horror}).
 *
 * <p>Glides silently above the Latex Dimension canopy and subterranean caverns with 6 articulated
 * 3-segment writhing tentacles, flares wide to telegraph its constriction lunge, and grabs prey
 * with Slowness, black goo coating, and a brief rubber-bound pull.
 */
public class LatexTendrilHorrorEntity extends Monster {

    public static final String ENTITY_ID = "latex_tendril_horror";

    public static final double MAX_HEALTH = 44.0;
    public static final double ARMOR = 4.0;
    public static final double KNOCKBACK_RESISTANCE = 0.45;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FLYING_SPEED = 0.36;
    public static final double ATTACK_DAMAGE = 7.0;
    public static final double FOLLOW_RANGE = 30.0;

    public static final int GRAB_CHARGE_TICKS = 16;
    public static final int STRIKE_ANIM_TICKS = 14;
    public static final int GRAB_COOLDOWN_TICKS = 85;
    public static final double GRAB_REACH = 4.6;
    public static final int HIT_COATING_TICKS = 160;
    public static final int HIT_SLOWNESS_TICKS = 80;
    public static final int GRAB_BIND_TICKS = 45;

    private static final EntityDataAccessor<Integer> DATA_GRAB_CHARGE =
            SynchedEntityData.defineId(LatexTendrilHorrorEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_STRIKE_TICKS =
            SynchedEntityData.defineId(LatexTendrilHorrorEntity.class, EntityDataSerializers.INT);

    private static final DustParticleOptions OBSIDIAN_GOO_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.05F);
    private static final DustParticleOptions ROSE_TENDRIL_DUST =
            new DustParticleOptions(0xE8329E, 0.85F);
    private static final DustParticleOptions CYAN_EYE_DUST =
            new DustParticleOptions(0x3CD8EC, 0.72F);

    private final BlockPos.MutableBlockPos groundProbePos = new BlockPos.MutableBlockPos();
    private double cachedGroundY = Double.NaN;
    private int lastBurstTick = -10;

    public LatexTendrilHorrorEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 14;
        this.moveControl = new FlyingMoveControl<>(this, 18, true);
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

    public static boolean checkTendrilHorrorSpawnRules(
            EntityType<LatexTendrilHorrorEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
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
        builder.define(DATA_GRAB_CHARGE, 0);
        builder.define(DATA_STRIKE_TICKS, 0);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new TendrilStalkAndGrabGoal(this));
        this.goalSelector.addGoal(5, new TendrilHoverPatrolGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 16.0F));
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
        // Hovering eldritch horror takes no fall damage.
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float multiplier, DamageSource source) {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientTendrilWisps();
        } else {
            this.setNoGravity(true);
            int strike = getStrikeTicks();
            if (strike > 0) {
                setStrikeTicks(strike - 1);
            }
            if (this.getTarget() == null) {
                if (Double.isNaN(this.cachedGroundY) || (this.tickCount % 8) == 0) {
                    this.cachedGroundY = sampleGroundHeightBelow();
                }
                double desiredY = this.cachedGroundY + 1.85 + Math.sin(this.tickCount * 0.085) * 0.35;
                double dy = Math.clamp((desiredY - this.getY()) * 0.06, -0.08, 0.08);
                Vec3 vel = this.getDeltaMovement();
                this.setDeltaMovement(vel.x * 0.90, vel.y * 0.80 + dy, vel.z * 0.90);
            }
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        setStrikeTicks(STRIKE_ANIM_TICKS);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            applyConstrictionEffects(serverLevel, living, false);
        }
        return hurt;
    }

    private void executeTendrilGrabStrike(ServerLevel serverLevel, LivingEntity target) {
        setStrikeTicks(STRIKE_ANIM_TICKS);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(),
                SoundSource.HOSTILE,
                0.85F,
                1.24F + this.random.nextFloat() * 0.14F);

        double strikeReach = GRAB_REACH + 0.6;
        if (this.distanceToSqr(target) <= strikeReach * strikeReach) {
            float damage = (float) this.getAttributeValue(Attributes.ATTACK_DAMAGE);
            if (target.hurtServer(serverLevel, this.damageSources().mobAttack(this), damage)) {
                applyConstrictionEffects(serverLevel, target, true);
            }
        }
    }

    private void applyConstrictionEffects(ServerLevel serverLevel, LivingEntity victim, boolean pullAndBind) {
        ModEffectsV2.applyBlackGooCoating(victim, HIT_COATING_TICKS, 0);
        victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 1), this);
        if (pullAndBind) {
            double dx = this.getX() - victim.getX();
            double dz = this.getZ() - victim.getZ();
            double hDist = Math.max(0.4, Math.hypot(dx, dz));
            victim.push(dx / hDist * 0.36, 0.14, dz / hDist * 0.36);
            ModEffectsV2.applyRubberBound(victim, GRAB_BIND_TICKS, 0, this.position());
        }
        serverLevel.playSound(
                null,
                victim.getX(),
                victim.getY() + 0.8,
                victim.getZ(),
                ModSoundsV2.TANK_SPLASH_BLACK.get(),
                SoundSource.HOSTILE,
                0.75F,
                1.15F + this.random.nextFloat() * 0.18F);
        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(victim.getX(), victim.getY(), victim.getZ(), 48.0)) {
            serverLevel.sendParticles(
                    OBSIDIAN_GOO_DUST, victim.getX(), victim.getY() + 0.9, victim.getZ(), 6, 0.35, 0.35, 0.35, 0.06);
            serverLevel.sendParticles(
                    ROSE_TENDRIL_DUST, victim.getX(), victim.getY() + 0.9, victim.getZ(), 4, 0.30, 0.25, 0.30, 0.05);
            serverLevel.sendParticles(
                    ParticleTypes.SQUID_INK, victim.getX(), victim.getY() + 0.7, victim.getZ(), 2, 0.25, 0.20, 0.25, 0.04);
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
        this.groundProbePos.set(this.getBlockX(), this.getBlockY(), this.getBlockZ());
        if (!this.level().isLoaded(this.groundProbePos)) {
            return this.getY() - 1.8;
        }
        int minY = Math.max(this.level().getMinY(), this.groundProbePos.getY() - 10);
        while (this.groundProbePos.getY() > minY
                && this.level().isLoaded(this.groundProbePos)
                && this.level().getBlockState(this.groundProbePos).isAir()) {
            this.groundProbePos.move(0, -1, 0);
        }
        return this.groundProbePos.getY() + 1.0;
    }

    private void spawnClientTendrilWisps() {
        int charge = getGrabChargeTicks();
        if (charge > 0) {
            double ang = (this.tickCount * 0.45) + this.random.nextDouble() * Mth.TWO_PI;
            double radius = 1.15 - getGrabProgress(0.0F) * 0.55;
            double px = this.getX() + Math.cos(ang) * radius;
            double py = this.getY() + 0.75 + (this.random.nextDouble() - 0.5) * 0.5;
            double pz = this.getZ() + Math.sin(ang) * radius;
            this.level().addParticle(
                    this.random.nextBoolean() ? ROSE_TENDRIL_DUST : CYAN_EYE_DUST,
                    px, py, pz, (this.getX() - px) * 0.12, 0.01, (this.getZ() - pz) * 0.12);
        } else if (this.random.nextInt(10) == 0) {
            this.level().addParticle(
                    OBSIDIAN_GOO_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.85,
                    this.getY() + 0.55 + this.random.nextDouble() * 0.65,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.85,
                    0.0, -0.025, 0.0);
        }
    }

    public int getGrabChargeTicks() {
        return Math.max(0, this.entityData.get(DATA_GRAB_CHARGE));
    }

    public void setGrabChargeTicks(int ticks) {
        int clamped = Math.clamp(ticks, 0, GRAB_CHARGE_TICKS);
        if (this.entityData.get(DATA_GRAB_CHARGE) != clamped) {
            this.entityData.set(DATA_GRAB_CHARGE, clamped);
        }
    }

    public float getGrabProgress(float partialTick) {
        int ticks = getGrabChargeTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        return Math.clamp((ticks + partialTick * 0.5F) / (float) GRAB_CHARGE_TICKS, 0.0F, 1.0F);
    }

    public int getStrikeTicks() {
        return Math.max(0, this.entityData.get(DATA_STRIKE_TICKS));
    }

    public void setStrikeTicks(int ticks) {
        int clamped = Math.clamp(ticks, 0, STRIKE_ANIM_TICKS);
        if (this.entityData.get(DATA_STRIKE_TICKS) != clamped) {
            this.entityData.set(DATA_STRIKE_TICKS, clamped);
        }
    }

    public float getStrikeProgress(float partialTick) {
        int ticks = getStrikeTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        return Math.clamp((ticks - partialTick * 0.5F) / (float) STRIKE_ANIM_TICKS, 0.0F, 1.0F);
    }

    public boolean isGrabbing() {
        return getGrabChargeTicks() > 0 || getStrikeTicks() > 0;
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.TANK_HUM.get();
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
        return ModSoundsV2.PROWLER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.WEAVER_DEATH.get();
    }

    /** Stalking aerial pursuit and telegraphed tentacle constriction grab goal. */
    private static final class TendrilStalkAndGrabGoal extends Goal {
        private final LatexTendrilHorrorEntity horror;
        private int grabCooldown = 25;
        private int chargeTimer = 0;
        private int strafeDir = 1;

        private TendrilStalkAndGrabGoal(LatexTendrilHorrorEntity horror) {
            this.horror = horror;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.horror.getTarget();
            return target != null && target.isAlive() && this.horror.distanceToSqr(target) <= 900.0;
        }

        @Override
        public boolean canContinueToUse() {
            return canUse();
        }

        @Override
        public void start() {
            this.strafeDir = this.horror.getRandom().nextBoolean() ? 1 : -1;
            this.chargeTimer = 0;
        }

        @Override
        public void stop() {
            this.chargeTimer = 0;
            this.horror.setGrabChargeTicks(0);
        }

        @Override
        public void tick() {
            LivingEntity target = this.horror.getTarget();
            if (target == null || !target.isAlive()) {
                return;
            }
            this.horror.getLookControl().setLookAt(target, 32.0F, 32.0F);
            double distSq = this.horror.distanceToSqr(target);
            boolean hasLos = this.horror.getSensing().hasLineOfSight(target);

            double toX = target.getX() - this.horror.getX();
            double toZ = target.getZ() - this.horror.getZ();
            double horizDist = Math.max(0.1, Math.hypot(toX, toZ));
            double radX = toX / horizDist;
            double radZ = toZ / horizDist;
            double tanX = -radZ * this.strafeDir;
            double tanZ = radX * this.strafeDir;

            double approach = (distSq > 3.2 * 3.2) ? 0.16 : ((distSq < 2.0 * 2.0) ? -0.05 : 0.04);
            double desiredY = target.getY() + 1.55 + Mth.sin(this.horror.tickCount * 0.12F) * 0.35;
            double vy = Math.clamp((desiredY - this.horror.getY()) * 0.09, -0.14, 0.14);

            double desiredX = radX * approach + tanX * 0.06;
            double desiredZ = radZ * approach + tanZ * 0.06;
            Vec3 cur = this.horror.getDeltaMovement();
            this.horror.setDeltaMovement(
                    Mth.lerp(0.22, cur.x, desiredX),
                    Mth.lerp(0.22, cur.y, vy),
                    Mth.lerp(0.22, cur.z, desiredZ));

            if (this.chargeTimer > 0) {
                double abortReach = GRAB_REACH + 2.5;
                if (!hasLos || distSq > abortReach * abortReach) {
                    this.chargeTimer = 0;
                    this.horror.setGrabChargeTicks(0);
                    return;
                }
                this.chargeTimer++;
                this.horror.setGrabChargeTicks(this.chargeTimer);
                if (this.chargeTimer >= GRAB_CHARGE_TICKS) {
                    this.chargeTimer = 0;
                    this.horror.setGrabChargeTicks(0);
                    this.grabCooldown = GRAB_COOLDOWN_TICKS + this.horror.getRandom().nextInt(25);
                    if (this.horror.level() instanceof ServerLevel serverLevel) {
                        this.horror.executeTendrilGrabStrike(serverLevel, target);
                    }
                }
                return;
            }

            if (this.grabCooldown > 0) {
                this.grabCooldown--;
            } else if (hasLos && distSq <= GRAB_REACH * GRAB_REACH) {
                this.chargeTimer = 1;
                this.horror.setGrabChargeTicks(1);
                if (this.horror.level() instanceof ServerLevel serverLevel) {
                    serverLevel.playSound(
                            null,
                            this.horror.getX(),
                            this.horror.getEyeY(),
                            this.horror.getZ(),
                            ModSoundsV2.ROPE_LAUNCH.get(),
                            SoundSource.HOSTILE,
                            0.72F,
                            0.85F);
                }
            }
        }
    }

    /** Eerie drifting hover patrol when no target is engaged. */
    private static final class TendrilHoverPatrolGoal extends Goal {
        private final LatexTendrilHorrorEntity horror;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;

        private TendrilHoverPatrolGoal(LatexTendrilHorrorEntity horror) {
            this.horror = horror;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.horror.getTarget() == null;
        }

        @Override
        public void tick() {
            double dx = this.waypointX - this.horror.getX();
            double dy = this.waypointY - this.horror.getY();
            double dz = this.waypointZ - this.horror.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;
            if (--this.retargetTicks <= 0 || !this.hasWaypoint || distSq < 3.5) {
                RandomSource rnd = this.horror.getRandom();
                double groundY = this.horror.sampleGroundHeightBelow();
                this.waypointX = this.horror.getX() + (rnd.nextDouble() - 0.5) * 12.0;
                this.waypointZ = this.horror.getZ() + (rnd.nextDouble() - 0.5) * 12.0;
                this.waypointY = groundY + 1.5 + rnd.nextDouble() * 2.0;
                this.hasWaypoint = true;
                this.retargetTicks = 65 + rnd.nextInt(55);
                dx = this.waypointX - this.horror.getX();
                dy = this.waypointY - this.horror.getY();
                dz = this.waypointZ - this.horror.getZ();
                distSq = dx * dx + dy * dy + dz * dz;
            }
            double len = Math.max(0.1, Math.sqrt(distSq));
            double scale = 0.075 / len;
            Vec3 cur = this.horror.getDeltaMovement();
            this.horror.setDeltaMovement(
                    Mth.lerp(0.12, cur.x, dx * scale),
                    Mth.lerp(0.12, cur.y, dy * scale),
                    Mth.lerp(0.12, cur.z, dz * scale));
        }
    }
}
