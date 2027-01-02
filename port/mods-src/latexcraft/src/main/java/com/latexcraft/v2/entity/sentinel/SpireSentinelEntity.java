package com.latexcraft.v2.entity.sentinel;

import com.latexcraft.ModIds;
import com.latexcraft.entity.LatexGooProjectileEntity;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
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
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Hovering chrome-and-obsidian octahedral construct ({@code latexcraft:spire_sentinel}).
 *
 * <p>Surrounded by three counter-rotating armored shield rings, it strafes at aerial standoff
 * range, converges its rotating energy halos with a laser-beam lock-on sightline, and fires rapid
 * 3-round volleys of glowing rose-violet goo bolts while repulsing melee rushers. All SFX route
 * directly through {@link ModSoundsV2}.
 */
public class SpireSentinelEntity extends Monster {

    public static final double MAX_HEALTH = 55.0;
    public static final double ARMOR = 8.0;
    public static final double ARMOR_TOUGHNESS = 2.0;
    public static final double KNOCKBACK_RESISTANCE = 0.60;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FLYING_SPEED = 0.44;
    public static final double ATTACK_DAMAGE = 6.0;
    public static final double FOLLOW_RANGE = 34.0;

    public static final int CHARGE_DURATION_TICKS = 24;
    public static final int LOS_BREAK_CANCEL_TICKS = 6;
    public static final int ROSE_BEAM_GOO_ARGB = 0xFFE838A8;

    private static final EntityDataAccessor<Integer> DATA_CHARGE_TICKS =
            SynchedEntityData.defineId(SpireSentinelEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Boolean> DATA_FIRING =
            SynchedEntityData.defineId(SpireSentinelEntity.class, EntityDataSerializers.BOOLEAN);

    private static final DustParticleOptions ROSE_OPTIC_DUST =
            new DustParticleOptions(0xF03CB4, 1.05F);
    private static final DustParticleOptions CYAN_RING_DUST =
            new DustParticleOptions(0x30E4F8, 0.85F);
    private static final DustParticleOptions LASER_LOCK_DUST =
            new DustParticleOptions(0xFF7CE8, 0.72F);

    private double cachedGroundY = Double.NaN;

    public SpireSentinelEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 16;
        this.moveControl = new FlyingMoveControl<>(this, 20, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkSentinelSpawnRules(
            EntityType<SpireSentinelEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level.getDifficulty() == Difficulty.PEACEFUL) {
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
        builder.define(DATA_CHARGE_TICKS, 0);
        builder.define(DATA_FIRING, false);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new SentinelHoverStrafeAndVolleyGoal(this));
        this.goalSelector.addGoal(5, new SentinelHoverPatrolGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 18.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Hovering construct takes no fall damage.
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float multiplier, DamageSource source) {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientOpticParticles();
        } else {
            this.setNoGravity(true);
            if (this.getTarget() == null) {
                if (Double.isNaN(this.cachedGroundY) || (this.tickCount % 8) == 0) {
                    this.cachedGroundY = findGroundHeightBelow();
                }
                double desiredY = this.cachedGroundY + 2.4 + Math.sin(this.tickCount * 0.08) * 0.35;
                double dy = Math.clamp((desiredY - this.getY()) * 0.06, -0.08, 0.08);
                Vec3 vel = this.getDeltaMovement();
                this.setDeltaMovement(vel.x * 0.92, vel.y * 0.8 + dy, vel.z * 0.92);
            }
        }
    }

    private double findGroundHeightBelow() {
        BlockPos.MutableBlockPos cursor = this.blockPosition().mutable();
        if (!this.level().isLoaded(cursor)) {
            return this.getY() - 2.0;
        }
        int minY = Math.max(this.level().getMinY(), cursor.getY() - 10);
        while (cursor.getY() > minY
                && this.level().isLoaded(cursor)
                && this.level().getBlockState(cursor).isAir()) {
            cursor.move(0, -1, 0);
        }
        return cursor.getY() + 1.0;
    }

    /** Projects a glowing rose-violet laser-beam sightline and converging halo glow during charge-up. */
    private void spawnBeamChargeTelegraph(ServerLevel serverLevel, LivingEntity target, int chargeTick) {
        if (!serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            return;
        }
        Vec3 start = new Vec3(this.getX(), this.getEyeY() - 0.05, this.getZ());
        Vec3 end = new Vec3(target.getX(), target.getY() + target.getBbHeight() * 0.55, target.getZ());
        Vec3 diff = end.subtract(start);
        double dist = Math.min(18.0, diff.length());
        if (dist < 0.5) {
            return;
        }
        Vec3 dir = diff.normalize();
        float frac = Math.clamp((float) chargeTick / (float) CHARGE_DURATION_TICKS, 0.0F, 1.0F);
        int samples = 7;
        for (int i = 1; i <= samples; i++) {
            double t = ((double) i / (samples + 1)) * dist * (0.4 + 0.6 * frac);
            double px = start.x + dir.x * t;
            double py = start.y + dir.y * t;
            double pz = start.z + dir.z * t;
            serverLevel.sendParticles(
                    (i % 2 == 0) ? LASER_LOCK_DUST : ROSE_OPTIC_DUST,
                    px, py, pz, 1, 0.03, 0.03, 0.03, 0.0);
        }
        if (chargeTick >= CHARGE_DURATION_TICKS - 6) {
            serverLevel.sendParticles(
                    ParticleTypes.END_ROD, start.x, start.y, start.z, 2, 0.16, 0.16, 0.16, 0.04);
        }
    }

    private void fireRoseGooBolt(ServerLevel serverLevel, LivingEntity target) {
        Item gooBallItem = BuiltInRegistries.ITEM
                .getOptional(ModIds.id(ModIds.LATEX_GOO_BALL))
                .orElse(Items.SLIME_BALL);
        LatexGooProjectileEntity bolt =
                new LatexGooProjectileEntity(serverLevel, this, new ItemStack(gooBallItem));
        bolt.setGooColorArgb(ROSE_BEAM_GOO_ARGB);
        bolt.setPos(this.getX(), this.getEyeY() - 0.05, this.getZ());

        double dx = target.getX() - this.getX();
        double dy = (target.getY() + target.getBbHeight() * 0.52) - bolt.getY();
        double dz = target.getZ() - this.getZ();
        double horizDist = Math.sqrt(dx * dx + dz * dz);
        bolt.shoot(dx, dy + horizDist * 0.07, dz, 1.75F, 1.8F);
        serverLevel.addFreshEntity(bolt);

        serverLevel.playSound(
                null,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                ModSoundsV2.SENTINEL_BEAM.get(),
                SoundSource.HOSTILE,
                0.98F,
                1.14F + this.random.nextFloat() * 0.16F);
        serverLevel.sendParticles(
                ROSE_OPTIC_DUST,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                12,
                0.28,
                0.28,
                0.28,
                0.06);
        serverLevel.sendParticles(
                ParticleTypes.END_ROD,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                5,
                0.2,
                0.2,
                0.2,
                0.05);
    }

    private void triggerRepulsorPulse(ServerLevel serverLevel) {
        serverLevel.playSound(
                null,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                ModSoundsV2.SENTINEL_BEAM.get(),
                SoundSource.HOSTILE,
                0.80F,
                0.76F);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                SoundSource.HOSTILE,
                0.78F,
                1.35F);

        if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getEyeY(), this.getZ(), 64.0)) {
            for (int i = 0; i < 22; i++) {
                double angle = (Math.PI * 2.0 * i) / 22.0;
                double px = this.getX() + Math.cos(angle) * 2.3;
                double pz = this.getZ() + Math.sin(angle) * 2.3;
                serverLevel.sendParticles(ROSE_OPTIC_DUST, px, this.getEyeY(), pz, 2, 0.12, 0.12, 0.12, 0.05);
                serverLevel.sendParticles(CYAN_RING_DUST, px, this.getEyeY(), pz, 2, 0.1, 0.1, 0.1, 0.04);
            }
        }

        AABB pulseBox = this.getBoundingBox().inflate(3.8, 2.5, 3.8);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, pulseBox)) {
            if (victim == this || !victim.isAlive() || victim instanceof SpireSentinelEntity) {
                continue;
            }
            if (victim instanceof Player player && (player.isCreative() || player.isSpectator())) {
                continue;
            }
            if (victim.hurtServer(serverLevel, this.damageSources().magic(), 5.5F)) {
                ModEffectsV2.applyBlackGooCoating(victim, 90, 0);
                Vec3 away = victim.position().subtract(this.position());
                double hDist = Math.max(0.35, away.horizontalDistance());
                victim.push(away.x / hDist * 1.15, 0.32, away.z / hDist * 1.15);
            }
        }
    }

    private void spawnClientOpticParticles() {
        int charge = getChargeTicks();
        if (charge > 0 || isFiringVolley()) {
            double angle = (this.tickCount * 0.52) + this.random.nextDouble() * Math.PI * 2.0;
            double radius = Math.max(0.22, 1.25 - getChargeProgress(0.0F) * 0.92);
            double px = this.getX() + Math.cos(angle) * radius;
            double py = this.getEyeY() + (this.random.nextDouble() - 0.5) * 0.55;
            double pz = this.getZ() + Math.sin(angle) * radius;
            this.level().addParticle(
                    this.random.nextBoolean() ? ROSE_OPTIC_DUST : LASER_LOCK_DUST,
                    px, py, pz, (this.getX() - px) * 0.14, 0.0, (this.getZ() - pz) * 0.14);
            if (this.random.nextInt(2) == 0) {
                this.level().addParticle(ParticleTypes.END_ROD, this.getX(), this.getEyeY(), this.getZ(), 0.0, 0.025, 0.0);
            }
        } else if (this.random.nextInt(6) == 0) {
            double angle = (this.tickCount * 0.22) + this.random.nextDouble() * Math.PI * 2.0;
            double px = this.getX() + Math.cos(angle) * 0.92;
            double py = this.getY() + 0.55 + this.random.nextDouble() * 0.9;
            double pz = this.getZ() + Math.sin(angle) * 0.92;
            this.level().addParticle(CYAN_RING_DUST, px, py, pz, 0.0, 0.015, 0.0);
        }
    }

    public int getChargeTicks() {
        return Math.max(0, this.entityData.get(DATA_CHARGE_TICKS));
    }

    public void setChargeTicks(int ticks) {
        int clamped = Math.clamp(ticks, 0, CHARGE_DURATION_TICKS);
        if (this.entityData.get(DATA_CHARGE_TICKS) != clamped) {
            this.entityData.set(DATA_CHARGE_TICKS, clamped);
        }
    }

    public float getChargeProgress(float partialTick) {
        int ticks = getChargeTicks();
        if (ticks <= 0) {
            return isFiringVolley() ? 1.0F : 0.0F;
        }
        return Math.clamp(((float) ticks + partialTick * 0.5F) / (float) CHARGE_DURATION_TICKS, 0.0F, 1.0F);
    }

    public boolean isFiringVolley() {
        return this.entityData.get(DATA_FIRING);
    }

    public void setFiringVolley(boolean firing) {
        if (this.entityData.get(DATA_FIRING) != firing) {
            this.entityData.set(DATA_FIRING, firing);
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.SENTINEL_IDLE.get();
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
        return ModSoundsV2.SENTINEL_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.SENTINEL_DEATH.get();
    }

    /**
     * Aerial hover-strafe, laser-beam sightline charge, and 3-round rose-violet goo bolt burst goal.
     */
    private static final class SentinelHoverStrafeAndVolleyGoal extends Goal {
        private static final double PREFERRED_RANGE = 9.5;
        private static final double MAX_ENGAGE_DIST_SQ = 784.0; // 28 blocks
        private static final double REPULSOR_DIST_SQ = 12.25; // 3.5 blocks

        private final SpireSentinelEntity sentinel;
        private int strafeDir = 1;
        private int strafeFlipCooldown = 45;
        private int attackCooldown = 30;
        private int repulsorCooldown = 0;
        private int chargeTimer = 0;
        private int losLostTicks = 0;
        private int burstRemaining = 0;
        private int burstGapTicks = 0;

        private SentinelHoverStrafeAndVolleyGoal(SpireSentinelEntity sentinel) {
            this.sentinel = sentinel;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.sentinel.getTarget();
            return target != null
                    && target.isAlive()
                    && this.sentinel.distanceToSqr(target) <= MAX_ENGAGE_DIST_SQ;
        }

        @Override
        public boolean canContinueToUse() {
            return canUse();
        }

        @Override
        public void start() {
            this.strafeDir = this.sentinel.getRandom().nextBoolean() ? 1 : -1;
            this.chargeTimer = 0;
            this.losLostTicks = 0;
            this.burstRemaining = 0;
            this.burstGapTicks = 0;
        }

        @Override
        public void stop() {
            this.sentinel.setChargeTicks(0);
            this.sentinel.setFiringVolley(false);
            this.chargeTimer = 0;
            this.losLostTicks = 0;
            this.burstRemaining = 0;
        }

        @Override
        public void tick() {
            LivingEntity target = this.sentinel.getTarget();
            if (target == null || !target.isAlive()) {
                return;
            }

            this.sentinel.getLookControl().setLookAt(target, 35.0F, 35.0F);
            double distSq = this.sentinel.distanceToSqr(target);
            boolean hasLos = this.sentinel.getSensing().hasLineOfSight(target);

            if (--this.strafeFlipCooldown <= 0) {
                this.strafeFlipCooldown = 45 + this.sentinel.getRandom().nextInt(40);
                if (this.sentinel.getRandom().nextFloat() < 0.45F) {
                    this.strafeDir = -this.strafeDir;
                }
            }

            Vec3 toTarget = new Vec3(
                    target.getX() - this.sentinel.getX(),
                    0.0,
                    target.getZ() - this.sentinel.getZ());
            double horizDist = Math.max(0.1, toTarget.horizontalDistance());
            Vec3 radial = toTarget.scale(1.0 / horizDist);
            Vec3 tangent = new Vec3(-radial.z * this.strafeDir, 0.0, radial.x * this.strafeDir);

            double radialSpeed = 0.0;
            if (horizDist > PREFERRED_RANGE + 2.5 || !hasLos) {
                radialSpeed = 0.14;
            } else if (horizDist < PREFERRED_RANGE - 2.5) {
                radialSpeed = -0.14;
            }

            double desiredY = target.getY() + 2.6 + Mth.sin(this.sentinel.tickCount * 0.1F) * 0.45;
            double verticalSpeed = Math.clamp((desiredY - this.sentinel.getY()) * 0.08, -0.14, 0.14);

            Vec3 desiredVel = radial.scale(radialSpeed).add(tangent.scale(0.12)).add(0.0, verticalSpeed, 0.0);
            Vec3 currentVel = this.sentinel.getDeltaMovement();
            this.sentinel.setDeltaMovement(
                    Mth.lerp(0.22, currentVel.x, desiredVel.x),
                    Mth.lerp(0.22, currentVel.y, desiredVel.y),
                    Mth.lerp(0.22, currentVel.z, desiredVel.z));

            if (this.repulsorCooldown > 0) {
                this.repulsorCooldown--;
            }

            if (distSq <= REPULSOR_DIST_SQ && this.repulsorCooldown <= 0
                    && this.sentinel.level() instanceof ServerLevel serverLevel) {
                this.sentinel.triggerRepulsorPulse(serverLevel);
                this.repulsorCooldown = 75;
                this.sentinel.setDeltaMovement(
                        -radial.x * 0.35,
                        0.22,
                        -radial.z * 0.35);
            }

            if (this.burstRemaining > 0) {
                if (!hasLos) {
                    // Target took cover behind a pillar: cleanly abort remaining volley shots
                    this.burstRemaining = 0;
                    this.sentinel.setFiringVolley(false);
                    this.sentinel.setChargeTicks(0);
                    this.attackCooldown = 36 + this.sentinel.getRandom().nextInt(16);
                    return;
                }
                this.sentinel.setFiringVolley(true);
                if (this.burstGapTicks > 0) {
                    this.burstGapTicks--;
                } else if (this.sentinel.level() instanceof ServerLevel serverLevel) {
                    this.sentinel.fireRoseGooBolt(serverLevel, target);
                    this.burstRemaining--;
                    this.burstGapTicks = 5;
                    if (this.burstRemaining <= 0) {
                        this.sentinel.setFiringVolley(false);
                        this.sentinel.setChargeTicks(0);
                        this.attackCooldown = 50 + this.sentinel.getRandom().nextInt(25);
                    }
                }
                return;
            }

            if (this.chargeTimer > 0) {
                if (!hasLos) {
                    this.losLostTicks++;
                    if (this.losLostTicks >= LOS_BREAK_CANCEL_TICKS) {
                        // Pillar cover breaks optical lock-on cleanly!
                        this.chargeTimer = 0;
                        this.losLostTicks = 0;
                        this.sentinel.setChargeTicks(0);
                        this.attackCooldown = 28;
                        if (this.sentinel.level() instanceof ServerLevel serverLevel) {
                            serverLevel.playSound(
                                    null,
                                    this.sentinel.getX(),
                                    this.sentinel.getEyeY(),
                                    this.sentinel.getZ(),
                                    ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                                    SoundSource.HOSTILE,
                                    0.65F,
                                    0.72F);
                        }
                    }
                    return;
                }
                this.losLostTicks = 0;
                this.chargeTimer++;
                this.sentinel.setChargeTicks(this.chargeTimer);
                if ((this.chargeTimer % 2 == 0) && this.sentinel.level() instanceof ServerLevel serverLevel) {
                    this.sentinel.spawnBeamChargeTelegraph(serverLevel, target, this.chargeTimer);
                }
                if (this.chargeTimer >= CHARGE_DURATION_TICKS) {
                    this.chargeTimer = 0;
                    this.burstRemaining = 3;
                    this.burstGapTicks = 0;
                }
                return;
            }

            if (this.attackCooldown > 0) {
                this.attackCooldown--;
            } else if (hasLos && distSq <= 484.0) {
                this.chargeTimer = 1;
                this.sentinel.setChargeTicks(1);
                if (this.sentinel.level() instanceof ServerLevel serverLevel) {
                    serverLevel.playSound(
                            null,
                            this.sentinel.getX(),
                            this.sentinel.getEyeY(),
                            this.sentinel.getZ(),
                            ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                            SoundSource.HOSTILE,
                            0.9F,
                            1.42F);
                }
            }
        }
    }

    /** Gentle 3D aerial patrol drift when no target is present. */
    private static final class SentinelHoverPatrolGoal extends Goal {
        private final SpireSentinelEntity sentinel;
        private Vec3 waypoint;
        private int retargetTicks;

        private SentinelHoverPatrolGoal(SpireSentinelEntity sentinel) {
            this.sentinel = sentinel;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.sentinel.getTarget() == null;
        }

        @Override
        public void tick() {
            if (--this.retargetTicks <= 0 || this.waypoint == null
                    || this.sentinel.position().distanceToSqr(this.waypoint) < 4.0) {
                RandomSource rnd = this.sentinel.getRandom();
                double groundY = this.sentinel.findGroundHeightBelow();
                double tx = this.sentinel.getX() + (rnd.nextDouble() - 0.5) * 14.0;
                double tz = this.sentinel.getZ() + (rnd.nextDouble() - 0.5) * 14.0;
                double ty = groundY + 2.0 + rnd.nextDouble() * 2.5;
                this.waypoint = new Vec3(tx, ty, tz);
                this.retargetTicks = 60 + rnd.nextInt(50);
            }
            Vec3 delta = this.waypoint.subtract(this.sentinel.position());
            double len = Math.max(0.1, delta.length());
            Vec3 step = delta.scale(0.08 / len);
            Vec3 cur = this.sentinel.getDeltaMovement();
            this.sentinel.setDeltaMovement(
                    Mth.lerp(0.12, cur.x, step.x),
                    Mth.lerp(0.12, cur.y, step.y),
                    Mth.lerp(0.12, cur.z, step.z));
        }
    }
}
