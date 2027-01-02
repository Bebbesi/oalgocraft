package com.latexcraft.v3.mob.aqua.pelagic;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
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
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.animal.fish.WaterAnimal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;

/**
 * Luminous Manta Ray ({@code latexcraft:v3_luminous_manta_ray}): graceful gliding wide-winged
 * cyan-violet pelagic manta ray swimming cleanly through BOTH water and liquid latex/goo.
 *
 * <p><strong>Temperament:</strong> Neutral ({@value #MAX_HEALTH} HP). Glides peacefully across
 * bioluminescent reefs and pelagic trenches; if attacked (outside Peaceful), retaliates with
 * banked swoop passes and a bioluminescent tail lash before returning to serene flight.
 */
public final class LuminousMantaRayV3Entity extends PelagicAquaSwimmerBase {

    public static final String ENTITY_ID = PelagicAquaIdsV3.LUMINOUS_MANTA_RAY;

    public static final double MAX_HEALTH = 24.0;
    public static final double ARMOR = 2.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FLYING_SPEED = 0.34;
    public static final double ATTACK_DAMAGE = 4.5;
    public static final double FOLLOW_RANGE = 22.0;
    public static final double KNOCKBACK_RESISTANCE = 0.25;

    public static final int AMBIENT_INTERVAL_TICKS = 280;
    public static final float SOUND_VOLUME = 0.48F;
    public static final int TAIL_LASH_ANIM_TICKS = 14;
    public static final int ANGER_DURATION_TICKS = 180;
    public static final int GLOWING_TICKS = 80;
    public static final int COATING_TICKS = 80;

    private static final byte EVENT_TAIL_LASH = 4;

    private static final DustParticleOptions CYAN_PHOSPHOR =
            new DustParticleOptions(0x32DCE4, 0.72F);
    private static final DustParticleOptions VIOLET_PHOSPHOR =
            new DustParticleOptions(0xA65EE0, 0.68F);

    private static final EntityDataAccessor<Float> DATA_BANK_ROLL =
            SynchedEntityData.defineId(LuminousMantaRayV3Entity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_PROVOKED =
            SynchedEntityData.defineId(LuminousMantaRayV3Entity.class, EntityDataSerializers.BOOLEAN);

    private int tailLashTicks;
    private int angerTicks;

    public LuminousMantaRayV3Entity(
            EntityType<? extends LuminousMantaRayV3Entity> entityType,
            Level level
    ) {
        super(entityType, level, 16);
        this.xpReward = 5;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return WaterAnimal.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_BANK_ROLL, 0.0F);
        builder.define(DATA_PROVOKED, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new MantaDefensiveSwoopGoal(this));
        this.goalSelector.addGoal(3, new MantaPelagicGlideGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 14.0F));

        // Strictly neutral: only targets an attacker that harms this manta ray
        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
    }

    public float getBankRoll() {
        return Math.clamp(this.entityData.get(DATA_BANK_ROLL), -0.55F, 0.55F);
    }

    private void setBankRoll(float roll) {
        float clamped = Math.clamp(roll, -0.55F, 0.55F);
        float quantized = Math.round(clamped * 10.0F) * 0.1F;
        if (Math.abs(this.entityData.get(DATA_BANK_ROLL) - quantized) >= 0.05F) {
            this.entityData.set(DATA_BANK_ROLL, quantized);
        }
    }

    public boolean isProvoked() {
        return this.entityData.get(DATA_PROVOKED);
    }

    private void setProvoked(boolean provoked) {
        if (this.entityData.get(DATA_PROVOKED) != provoked) {
            this.entityData.set(DATA_PROVOKED, provoked);
        }
    }

    public float getTailLashProgress(float partialTick) {
        if (this.tailLashTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.tailLashTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) TAIL_LASH_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_TAIL_LASH) {
            this.tailLashTicks = TAIL_LASH_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt && source.getEntity() instanceof LivingEntity attacker && attacker.isAlive()) {
            boolean allowRetaliation = !(attacker instanceof Player p && (p.isCreative() || p.isSpectator()))
                    && serverLevel.getDifficulty() != Difficulty.PEACEFUL;
            if (allowRetaliation) {
                this.setTarget(attacker);
                this.angerTicks = ANGER_DURATION_TICKS;
                this.setProvoked(true);
            }
        }
        return hurt;
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.tailLashTicks = TAIL_LASH_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_TAIL_LASH);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            living.addEffect(new MobEffectInstance(MobEffects.GLOWING, GLOWING_TICKS, 0), this);
            ModEffectsV2.applyWhiteGooCoating(living, COATING_TICKS, 0);
            if (canEmitServerParticleBurst()
                    && serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 48.0)) {
                for (int i = 0; i < 6; i++) {
                    double ang = (Mth.TWO_PI * i) / 6.0;
                    serverLevel.sendParticles(
                            (i & 1) == 0 ? CYAN_PHOSPHOR : VIOLET_PHOSPHOR,
                            living.getX() + Math.cos(ang) * 0.45,
                            living.getY() + living.getBbHeight() * 0.5,
                            living.getZ() + Math.sin(ang) * 0.45,
                            1,
                            0.06,
                            0.08,
                            0.06,
                            0.03
                    );
                }
            }
            if (LatexSoundThrottle.tryAcquireEntityCooldown(
                    this,
                    LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                    LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
                this.playSound(
                        ModSoundsV2.TANK_SPLASH_WHITE.get(),
                        0.52F,
                        1.18F + this.random.nextFloat() * 0.14F
                );
            }
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.tailLashTicks > 0) {
            this.tailLashTicks--;
        }
        if (this.level().isClientSide()) {
            spawnWingtipPhosphorWake();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);
        tickDualFluidPhysics(serverLevel, 0.90, 0.95, 0.92, ModSoundsV2.TANK_SPLASH_WHITE.get());

        if (this.angerTicks > 0) {
            this.angerTicks--;
            LivingEntity target = this.getTarget();
            if (this.angerTicks <= 0
                    || target == null
                    || !target.isAlive()
                    || serverLevel.getDifficulty() == Difficulty.PEACEFUL
                    || this.distanceToSqr(target) > FOLLOW_RANGE * FOLLOW_RANGE) {
                this.setTarget(null);
                this.angerTicks = 0;
                this.setProvoked(false);
            }
        } else if (this.getTarget() != null) {
            this.setTarget(null);
            this.setProvoked(false);
        }
    }

    private void spawnWingtipPhosphorWake() {
        if (!isSyncedInLiquid() || (this.tickCount % 7) != 0) {
            return;
        }
        float yawRad = this.yBodyRot * Mth.DEG_TO_RAD;
        double rightX = Mth.cos(yawRad) * 1.15;
        double rightZ = Mth.sin(yawRad) * 1.15;
        this.level().addParticle(
                CYAN_PHOSPHOR,
                this.getX() + rightX,
                this.getY() + 0.28,
                this.getZ() + rightZ,
                0.0,
                0.012,
                0.0
        );
        if ((this.tickCount % 14) == 0 || isProvoked()) {
            this.level().addParticle(
                    VIOLET_PHOSPHOR,
                    this.getX() - rightX,
                    this.getY() + 0.28,
                    this.getZ() - rightZ,
                    0.0,
                    0.012,
                    0.0
            );
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return AMBIENT_INTERVAL_TICKS;
    }

    @Override
    protected float getSoundVolume() {
        return SOUND_VOLUME;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSounds.GOO_SQUELCH.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    /** Neutral retaliation glide: circles target inside liquid and performs tail-lash passes. */
    private static final class MantaDefensiveSwoopGoal extends Goal {
        private final LuminousMantaRayV3Entity manta;
        private int attackCooldown;
        private float orbitAngle;

        private MantaDefensiveSwoopGoal(LuminousMantaRayV3Entity manta) {
            this.manta = manta;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.manta.getTarget();
            return target != null
                    && target.isAlive()
                    && this.manta.angerTicks > 0
                    && this.manta.isInSwimmableLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.manta.getTarget();
            return target != null
                    && target.isAlive()
                    && this.manta.angerTicks > 0
                    && this.manta.isInSwimmableLiquid()
                    && this.manta.distanceToSqr(target) <= FOLLOW_RANGE * FOLLOW_RANGE;
        }

        @Override
        public void start() {
            this.orbitAngle = this.manta.random.nextFloat() * Mth.TWO_PI;
            this.attackCooldown = 12;
        }

        @Override
        public void tick() {
            LivingEntity target = this.manta.getTarget();
            if (target == null) {
                return;
            }
            if (this.attackCooldown > 0) {
                this.attackCooldown--;
            }
            this.manta.getLookControl().setLookAt(target, 22.0F, 22.0F);

            double gx;
            double gy;
            double gz;
            if (this.attackCooldown <= 0) {
                gx = target.getX();
                gy = target.getY() + target.getBbHeight() * 0.45;
                gz = target.getZ();
            } else {
                this.orbitAngle += 0.085F;
                gx = target.getX() + Math.cos(this.orbitAngle) * 4.8;
                gy = target.getY() + 0.8 + Math.sin(this.orbitAngle * 1.3F) * 0.7;
                gz = target.getZ() + Math.sin(this.orbitAngle) * 4.8;
            }
            // Clamp target Y to fluid so manta never launches above surface
            if (!this.manta.isFluidWaypointValid(this.manta.level(), gx, gy, gz)) {
                gy = this.manta.getY() - 0.15;
            }

            double dx = gx - this.manta.getX();
            double dy = gy - this.manta.getY();
            double dz = gz - this.manta.getZ();
            double lenSq = dx * dx + dy * dy + dz * dz;
            if (lenSq > 0.0025) {
                double scale = 0.28 / Math.sqrt(lenSq);
                float deltaYaw = this.manta.steerVelocitySmooth(dx * scale, dy * scale, dz * scale, 0.18, 10.0F);
                this.manta.setBankRoll(-deltaYaw * 0.032F);
            }

            if (this.attackCooldown <= 0
                    && this.manta.distanceToSqr(target) <= 4.8
                    && this.manta.level() instanceof ServerLevel sl) {
                this.manta.doHurtTarget(sl, target);
                this.attackCooldown = 36;
            }
        }
    }

    /** Graceful sweeping pelagic figure-eight glide through water and liquid latex/goo. */
    private static final class MantaPelagicGlideGoal extends Goal {
        private final LuminousMantaRayV3Entity manta;
        private double targetX;
        private double targetY;
        private double targetZ;
        private int retargetTicks;
        private boolean hasTarget;

        private MantaPelagicGlideGoal(LuminousMantaRayV3Entity manta) {
            this.manta = manta;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.manta.getTarget() == null && this.manta.isInSwimmableLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return this.manta.getTarget() == null && this.manta.isInSwimmableLiquid();
        }

        @Override
        public void start() {
            pickFluidWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.targetX - this.manta.getX();
            double dy = this.targetY - this.manta.getY();
            double dz = this.targetZ - this.manta.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasTarget || this.retargetTicks <= 0 || distSq < 2.25) {
                pickFluidWaypoint();
                dx = this.targetX - this.manta.getX();
                dy = this.targetY - this.manta.getY();
                dz = this.targetZ - this.manta.getZ();
                distSq = dx * dx + dy * dy + dz * dz;
            }
            if (distSq > 0.0025) {
                double scale = 0.20 / Math.sqrt(distSq);
                float deltaYaw = this.manta.steerVelocitySmooth(dx * scale, dy * scale, dz * scale, 0.14, 8.0F);
                this.manta.setBankRoll(-deltaYaw * 0.035F);
            } else {
                Vec3 vel = this.manta.getDeltaMovement();
                this.manta.setDeltaMovement(vel.x * 0.92, vel.y * 0.92, vel.z * 0.92);
                this.manta.setBankRoll(0.0F);
            }
        }

        private void pickFluidWaypoint() {
            Level lvl = this.manta.level();
            RandomSource rnd = this.manta.getRandom();
            for (int attempt = 0; attempt < 12; attempt++) {
                double ang = rnd.nextDouble() * Mth.TWO_PI;
                double rad = 5.0 + rnd.nextDouble() * 8.0;
                double cx = this.manta.getX() + Math.cos(ang) * rad;
                double cy = this.manta.getY() + (rnd.nextDouble() - 0.5) * 3.0;
                double cz = this.manta.getZ() + Math.sin(ang) * rad;
                if (this.manta.isFluidWaypointValid(lvl, cx, cy, cz)) {
                    this.targetX = cx;
                    this.targetY = cy;
                    this.targetZ = cz;
                    this.retargetTicks = 55 + rnd.nextInt(50);
                    this.hasTarget = true;
                    return;
                }
            }
            this.targetX = this.manta.getX();
            this.targetY = this.manta.getY() - 0.25;
            this.targetZ = this.manta.getZ();
            this.retargetTicks = 30;
            this.hasTarget = true;
        }
    }
}
