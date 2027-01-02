package com.latexcraft.v2.entity.swooper;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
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
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.phys.Vec3;

/**
 * Iridescent Goo Swooper ({@code latexcraft:goo_swooper}): nocturnal/twilight winged obsidian-latex
 * aerial predator that circles above targets, flares its wings in a shrieking wind-up telegraph,
 * and dive-bombs in a folded-wing swoop strike leaving dual iridescent wingtip ribbon trails.
 */
public final class GooSwooperEntity extends Monster {
    public static final double MAX_HEALTH = 26.0;
    public static final double ARMOR = 2.0;
    public static final double FLYING_SPEED = 0.42;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double ATTACK_DAMAGE = 6.0;
    public static final double FOLLOW_RANGE = 36.0;
    public static final double KNOCKBACK_RESISTANCE = 0.15;

    public static final int HIT_COATING_TICKS = 160;
    public static final int HIT_SLOWNESS_TICKS = 55;
    public static final int SWOOP_STRIKE_ANIM_TICKS = 12;
    public static final int DIVE_WINDUP_TICKS = 10;
    public static final int MAX_PARTICLE_BURST = 12;

    /** Clean twilight cruising altitude band above terrain (blocks). */
    public static final double MIN_CRUISE_ALTITUDE = 6.0;
    public static final double MAX_CRUISE_ALTITUDE = 16.0;
    public static final double SKYBOX_HEADROOM = 12.0;
    public static final double VOID_FLOOR_MARGIN = 6.0;

    private static final byte EVENT_SWOOP_STRIKE = 4;

    private static final DustParticleOptions CYAN_IRIDESCENT_PARTICLE =
            new DustParticleOptions(0x46F8F4, 0.80F);
    private static final DustParticleOptions ROSE_IRIDESCENT_PARTICLE =
            new DustParticleOptions(0xFF4EB4, 0.72F);

    private static final EntityDataAccessor<Boolean> DATA_DIVING =
            SynchedEntityData.defineId(GooSwooperEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_DIVE_WINDUP =
            SynchedEntityData.defineId(GooSwooperEntity.class, EntityDataSerializers.FLOAT);

    private final BlockPos.MutableBlockPos groundProbePos = new BlockPos.MutableBlockPos();
    private double cachedGroundY = Double.NaN;
    private int strikeAnimTicks;
    private int lastBurstTick = -10;

    public GooSwooperEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 9;
        this.moveControl = new FlyingMoveControl<>(this, 24, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    public static boolean checkSwooperSpawnRules(
            EntityType<GooSwooperEntity> entityType,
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
        return level.getBlockState(pos).isAir() && level.getBlockState(pos.above()).isAir();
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
        builder.define(DATA_DIVING, Boolean.FALSE);
        builder.define(DATA_DIVE_WINDUP, 0.0F);
    }

    /**
     * Pure-math altitude clamp keeping the swooper cleanly inside the {@code [6..16]} blocks above
     * terrain cruise envelope while staying well clear of both the void floor and world skybox.
     */
    public static double clampCruiseAltitude(
            double desiredY, double groundY, double minBuildY, double maxBuildY) {
        double safeMin = Math.max(minBuildY + VOID_FLOOR_MARGIN, groundY + MIN_CRUISE_ALTITUDE);
        double safeMax = Math.min(maxBuildY - SKYBOX_HEADROOM, groundY + MAX_CRUISE_ALTITUDE);
        if (safeMax < safeMin) {
            return Math.min(maxBuildY - 4.0, Math.max(minBuildY + VOID_FLOOR_MARGIN, safeMin));
        }
        return Math.clamp(desiredY, safeMin, safeMax);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new SwooperCircleAndDiveGoal(this));
        this.goalSelector.addGoal(3, new SwooperAmbientCruiseGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 18.0F));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 12, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isDiving() {
        return this.entityData.get(DATA_DIVING);
    }

    public void setDiving(boolean diving) {
        if (this.entityData.get(DATA_DIVING) != diving) {
            this.entityData.set(DATA_DIVING, diving);
        }
    }

    public float getDiveWindupProgress() {
        return Math.clamp(this.entityData.get(DATA_DIVE_WINDUP), 0.0F, 1.0F);
    }

    public void setDiveWindupProgress(float progress) {
        float clamped = Math.clamp(progress, 0.0F, 1.0F);
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 4.0F) * 0.25F);
        if (Math.abs(this.entityData.get(DATA_DIVE_WINDUP) - quantized) >= 0.01F) {
            this.entityData.set(DATA_DIVE_WINDUP, quantized);
        }
    }

    public float getStrikeProgress(float partialTick) {
        if (this.strikeAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.strikeAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SWOOP_STRIKE_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_SWOOP_STRIKE) {
            this.strikeAnimTicks = SWOOP_STRIKE_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Aerial mob: immune to ground impact fall damage
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.strikeAnimTicks > 0) {
            this.strikeAnimTicks--;
        }
        if (!this.level().isClientSide()) {
            this.setNoGravity(true);
            // Throttled local terrain height query (never force-loads unloaded chunks!)
            if (Double.isNaN(this.cachedGroundY) || (this.tickCount % 6) == 0) {
                this.cachedGroundY = sampleGroundY(this.getX(), this.getZ());
            }
            if ((this.tickCount % 5) == 0) {
                enforceAltitudeEnvelope();
            }
            if (this.getTarget() == null) {
                Vec3 v = this.getDeltaMovement();
                this.setDeltaMovement(v.x * 0.96, v.y * 0.92, v.z * 0.96);
            }
        } else {
            spawnSwooperTrailParticles();
        }
    }

    /**
     * Chunk-safe heightmap sampler using a reusable {@link BlockPos.MutableBlockPos} and
     * {@link Level#isLoaded(BlockPos)} guard so cruising swoopers never force-load neighbor chunks.
     */
    private double sampleGroundY(double x, double z) {
        Level lvl = this.level();
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        int probeY = Math.clamp(Mth.floor(this.getY()), lvl.getMinY() + 1, lvl.getMaxY() - 2);
        this.groundProbePos.set(bx, probeY, bz);
        if (!lvl.isLoaded(this.groundProbePos)) {
            return Double.isNaN(this.cachedGroundY) ? this.getY() - MIN_CRUISE_ALTITUDE : this.cachedGroundY;
        }
        int h = lvl.getHeight(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES, bx, bz);
        return Math.max(lvl.getMinY() + 1, h);
    }

    private void enforceAltitudeEnvelope() {
        double minY = this.level().getMinY();
        double maxY = this.level().getMaxY();
        double groundY = Double.isNaN(this.cachedGroundY) ? sampleGroundY(this.getX(), this.getZ()) : this.cachedGroundY;
        Vec3 vel = this.getDeltaMovement();

        if (this.getY() < minY + VOID_FLOOR_MARGIN || this.isInWater()) {
            this.setDeltaMovement(vel.x * 0.85, Math.max(vel.y, 0.34), vel.z * 0.85);
            return;
        }
        if (this.getY() > maxY - SKYBOX_HEADROOM) {
            this.setDeltaMovement(vel.x * 0.85, Math.min(vel.y, -0.26), vel.z * 0.85);
            return;
        }
        if (!isDiving()) {
            double minBand = groundY + MIN_CRUISE_ALTITUDE;
            double maxBand = groundY + MAX_CRUISE_ALTITUDE;
            if (this.getY() < minBand - 1.0) {
                this.setDeltaMovement(vel.x, Mth.lerp(0.28, vel.y, 0.22), vel.z);
            } else if (this.getY() > maxBand + 1.5) {
                this.setDeltaMovement(vel.x, Mth.lerp(0.28, vel.y, -0.20), vel.z);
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
        this.strikeAnimTicks = SWOOP_STRIKE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_SWOOP_STRIKE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
            if (canEmitServerBurst()) {
                // 8-point radial splash ring (8 particles total <= 12 cap)
                for (int i = 0; i < 8; i++) {
                    double ang = (Mth.TWO_PI * i) / 8.0;
                    double ox = Math.cos(ang) * 0.55;
                    double oz = Math.sin(ang) * 0.55;
                    serverLevel.sendParticles(
                            (i & 1) == 0 ? CYAN_IRIDESCENT_PARTICLE : ROSE_IRIDESCENT_PARTICLE,
                            living.getX() + ox,
                            living.getY() + living.getBbHeight() * 0.55,
                            living.getZ() + oz,
                            1,
                            0.10,
                            0.12,
                            0.10,
                            0.06
                    );
                }
            }
            this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.72F, 1.32F + this.random.nextFloat() * 0.2F);
        }
        return hurt;
    }

    private void spawnSwooperTrailParticles() {
        float windup = getDiveWindupProgress();
        if (windup > 0.05F) {
            if ((this.tickCount & 1) == 0) {
                double ang = this.tickCount * 0.75;
                double radius = 0.85 * (1.0 - windup * 0.35);
                this.level().addParticle(
                        ROSE_IRIDESCENT_PARTICLE,
                        this.getX() + Math.cos(ang) * radius,
                        this.getY() + 0.35,
                        this.getZ() + Math.sin(ang) * radius,
                        0.0,
                        0.03,
                        0.0
                );
                this.level().addParticle(
                        CYAN_IRIDESCENT_PARTICLE,
                        this.getX() - Math.cos(ang) * radius,
                        this.getY() + 0.35,
                        this.getZ() - Math.sin(ang) * radius,
                        0.0,
                        0.03,
                        0.0
                );
            }
            return;
        }
        if (isDiving()) {
            if ((this.tickCount & 1) == 0) {
                float yawRad = this.yBodyRot * Mth.DEG_TO_RAD;
                double rightX = Mth.cos(yawRad) * 0.90;
                double rightZ = Mth.sin(yawRad) * 0.90;
                this.level().addParticle(CYAN_IRIDESCENT_PARTICLE, this.getX() + rightX, this.getY() + 0.35, this.getZ() + rightZ, 0.0, 0.02, 0.0);
                this.level().addParticle(ROSE_IRIDESCENT_PARTICLE, this.getX() - rightX, this.getY() + 0.35, this.getZ() - rightZ, 0.0, 0.02, 0.0);
            }
        } else if ((this.tickCount % 12) == 0) {
            this.level().addParticle(
                    CYAN_IRIDESCENT_PARTICLE,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.9,
                    this.getY() + 0.25,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.9,
                    0.0,
                    -0.01,
                    0.0
            );
        }
    }

    private void faceVelocity(Vec3 vel) {
        double horizSq = vel.x * vel.x + vel.z * vel.z;
        if (horizSq > 1.0E-4) {
            float yaw = (float) (Mth.atan2(vel.z, vel.x) * (180.0 / Math.PI)) - 90.0F;
            this.setYRot(yaw);
            this.yBodyRot = yaw;
            this.yHeadRot = yaw;
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.SWOOPER_IDLE.get();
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
        return ModSoundsV2.SWOOPER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.SWOOPER_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSounds.LATEX_SQUEAK.get(), 0.22F, 1.35F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.62F;
    }

    /**
     * Predatory aerial hunting goal: orbits above the target, flares wings in a shrieking wind-up
     * telegraph, then performs a fast folded-wing dive-bomb strike before climbing back into orbit.
     */
    private static final class SwooperCircleAndDiveGoal extends Goal {
        private enum Phase {
            CIRCLE,
            WINDUP,
            DIVE,
            PULL_UP
        }

        private final GooSwooperEntity swooper;
        private Phase phase = Phase.CIRCLE;
        private float orbitAngle;
        private float orbitDir = 1.0F;
        private float orbitRadius = 7.5F;
        private float orbitHeight = 7.5F;
        private int phaseTimer;

        private SwooperCircleAndDiveGoal(GooSwooperEntity swooper) {
            this.swooper = swooper;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.swooper.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.swooper.getTarget();
            return target != null && target.isAlive() && this.swooper.distanceToSqr(target) <= 44.0 * 44.0;
        }

        @Override
        public void start() {
            this.phase = Phase.CIRCLE;
            this.orbitAngle = this.swooper.getRandom().nextFloat() * Mth.TWO_PI;
            this.orbitDir = this.swooper.getRandom().nextBoolean() ? 1.0F : -1.0F;
            this.orbitRadius = 6.5F + this.swooper.getRandom().nextFloat() * 3.5F;
            this.orbitHeight = (float) (MIN_CRUISE_ALTITUDE + 1.0 + this.swooper.getRandom().nextFloat() * 4.5F);
            this.phaseTimer = 42 + this.swooper.getRandom().nextInt(38);
            this.swooper.setDiving(false);
            this.swooper.setDiveWindupProgress(0.0F);
        }

        @Override
        public void stop() {
            this.swooper.setDiving(false);
            this.swooper.setDiveWindupProgress(0.0F);
            this.phase = Phase.CIRCLE;
        }

        @Override
        public void tick() {
            LivingEntity target = this.swooper.getTarget();
            if (target == null || !target.isAlive()) {
                return;
            }
            this.swooper.getLookControl().setLookAt(target, 35.0F, 35.0F);
            this.phaseTimer--;

            switch (this.phase) {
                case CIRCLE -> {
                    this.swooper.setDiving(false);
                    this.swooper.setDiveWindupProgress(0.0F);
                    this.orbitAngle += this.orbitDir * 0.085F;
                    double destX = target.getX() + Mth.cos(this.orbitAngle) * this.orbitRadius;
                    double destZ = target.getZ() + Mth.sin(this.orbitAngle) * this.orbitRadius;
                    double groundY = Double.isNaN(this.swooper.cachedGroundY)
                            ? this.swooper.sampleGroundY(destX, destZ)
                            : this.swooper.cachedGroundY;
                    double destY = clampCruiseAltitude(
                            target.getY() + this.orbitHeight,
                            groundY,
                            this.swooper.level().getMinY(),
                            this.swooper.level().getMaxY()
                    );
                    steerToward(destX, destY, destZ, 0.36);

                    if (this.phaseTimer <= 0 && this.swooper.getSensing().hasLineOfSight(target)) {
                        this.phase = Phase.WINDUP;
                        this.phaseTimer = DIVE_WINDUP_TICKS;
                        this.swooper.setDiveWindupProgress(0.25F);
                        this.swooper.playSound(
                                ModSoundsV2.SWOOPER_SWOOP.get(),
                                1.0F,
                                0.94F + this.swooper.getRandom().nextFloat() * 0.16F
                        );
                    }
                }
                case WINDUP -> {
                    float prog = 1.0F - ((float) Math.max(0, this.phaseTimer) / (float) DIVE_WINDUP_TICKS);
                    this.swooper.setDiveWindupProgress(prog);
                    Vec3 v = this.swooper.getDeltaMovement();
                    this.swooper.setDeltaMovement(v.x * 0.78, 0.10, v.z * 0.78);
                    Vec3 aimVec = target.getBoundingBox().getCenter().subtract(this.swooper.position());
                    this.swooper.faceVelocity(aimVec);

                    if (this.phaseTimer <= 0) {
                        this.phase = Phase.DIVE;
                        this.phaseTimer = 46;
                        this.swooper.setDiveWindupProgress(0.0F);
                        this.swooper.setDiving(true);
                        this.swooper.playSound(ModSoundsV2.GOO_RAIN_WHISTLE.get(), 0.70F, 1.25F);
                    }
                }
                case DIVE -> {
                    this.swooper.setDiving(true);
                    this.swooper.setDiveWindupProgress(0.0F);
                    Vec3 aim = target.getBoundingBox().getCenter();
                    steerToward(aim.x, aim.y + 0.25, aim.z, 0.56);

                    double groundFloor = Double.isNaN(this.swooper.cachedGroundY)
                            ? target.getY() - 0.5
                            : this.swooper.cachedGroundY + 1.5;
                    double distSq = this.swooper.distanceToSqr(target);
                    if (distSq <= 4.6) {
                        if (this.swooper.level() instanceof ServerLevel serverLevel) {
                            this.swooper.doHurtTarget(serverLevel, target);
                        }
                        enterPullUp();
                    } else if (this.phaseTimer <= 0
                            || this.swooper.horizontalCollision
                            || this.swooper.verticalCollision
                            || this.swooper.getY() <= Math.max(groundFloor, target.getY() - 0.4)) {
                        enterPullUp();
                    }
                }
                case PULL_UP -> {
                    this.swooper.setDiving(false);
                    this.swooper.setDiveWindupProgress(0.0F);
                    this.orbitAngle += this.orbitDir * 0.065F;
                    double destX = target.getX() + Mth.cos(this.orbitAngle) * (this.orbitRadius + 2.0F);
                    double destZ = target.getZ() + Mth.sin(this.orbitAngle) * (this.orbitRadius + 2.0F);
                    double groundY = Double.isNaN(this.swooper.cachedGroundY)
                            ? this.swooper.sampleGroundY(destX, destZ)
                            : this.swooper.cachedGroundY;
                    double destY = clampCruiseAltitude(
                            target.getY() + this.orbitHeight + 1.5,
                            groundY,
                            this.swooper.level().getMinY(),
                            this.swooper.level().getMaxY()
                    );
                    steerToward(destX, destY, destZ, 0.42);

                    if (this.phaseTimer <= 0 || this.swooper.getY() >= destY - 0.8) {
                        this.phase = Phase.CIRCLE;
                        this.orbitDir = this.swooper.getRandom().nextBoolean() ? 1.0F : -1.0F;
                        this.phaseTimer = 46 + this.swooper.getRandom().nextInt(38);
                    }
                }
            }
        }

        private void enterPullUp() {
            this.phase = Phase.PULL_UP;
            this.phaseTimer = 32;
            this.swooper.setDiving(false);
            this.swooper.setDiveWindupProgress(0.0F);
            Vec3 v = this.swooper.getDeltaMovement();
            this.swooper.setDeltaMovement(v.x * 0.72, Mth.lerp(0.55, Math.max(0.0, v.y), 0.34), v.z * 0.72);
        }

        private void steerToward(double tx, double ty, double tz, double speed) {
            Vec3 diff = new Vec3(tx - this.swooper.getX(), ty - this.swooper.getY(), tz - this.swooper.getZ());
            double len = diff.length();
            if (len > 1.0E-4) {
                Vec3 desired = diff.scale(speed / len);
                Vec3 blended = this.swooper.getDeltaMovement().lerp(desired, 0.24);
                this.swooper.setDeltaMovement(blended);
                this.swooper.faceVelocity(blended);
            }
        }
    }

    /**
     * Smooth canopy-level nocturnal cruising goal when the swooper has no active prey.
     */
    private static final class SwooperAmbientCruiseGoal extends Goal {
        private final GooSwooperEntity swooper;
        private Vec3 waypoint;
        private int retargetTicks;

        private SwooperAmbientCruiseGoal(GooSwooperEntity swooper) {
            this.swooper = swooper;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.swooper.getTarget() == null;
        }

        @Override
        public boolean canContinueToUse() {
            return this.swooper.getTarget() == null;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            if (this.waypoint == null
                    || this.retargetTicks <= 0
                    || this.swooper.position().distanceToSqr(this.waypoint) < 4.5
                    || this.swooper.horizontalCollision) {
                pickWaypoint();
            }
            Vec3 diff = this.waypoint.subtract(this.swooper.position());
            double len = diff.length();
            if (len > 1.0E-4) {
                Vec3 desired = diff.scale(0.24 / len);
                Vec3 blended = this.swooper.getDeltaMovement().lerp(desired, 0.14);
                this.swooper.setDeltaMovement(blended);
                this.swooper.faceVelocity(blended);
            }
        }

        private void pickWaypoint() {
            RandomSource rand = this.swooper.getRandom();
            double wx = this.swooper.getX() + (rand.nextDouble() - 0.5) * 18.0;
            double wz = this.swooper.getZ() + (rand.nextDouble() - 0.5) * 18.0;
            double groundY = this.swooper.sampleGroundY(wx, wz);
            double desiredY = groundY + MIN_CRUISE_ALTITUDE + rand.nextDouble() * (MAX_CRUISE_ALTITUDE - MIN_CRUISE_ALTITUDE);
            double wy = clampCruiseAltitude(
                    desiredY,
                    groundY,
                    this.swooper.level().getMinY(),
                    this.swooper.level().getMaxY()
            );
            this.waypoint = new Vec3(wx, wy, wz);
            this.retargetTicks = 45 + rand.nextInt(45);
        }
    }
}
