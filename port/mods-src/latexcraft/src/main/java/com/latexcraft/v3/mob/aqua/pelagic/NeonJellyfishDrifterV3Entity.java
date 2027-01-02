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
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.animal.fish.WaterAnimal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;

/**
 * Neon Jellyfish Drifter ({@code latexcraft:v3_neon_jellyfish_drifter}): pulsing translucent
 * neon cyan-magenta medusa with 6 trailing articulated tendrils swimming smoothly through BOTH
 * water and liquid latex/goo.
 *
 * <p><strong>Temperament:</strong> Peaceful unless provoked ({@value #MAX_HEALTH} HP). When
 * attacked (outside Peaceful), discharges a gentle stinging defense pulse ({@value #STING_DAMAGE}
 * damage + brief Slowness/Glowing + mild bioluminescent goo coating) and pulses defensively away
 * while stinging any aggressor that presses too close.
 */
public final class NeonJellyfishDrifterV3Entity extends PelagicAquaSwimmerBase {

    public static final String ENTITY_ID = PelagicAquaIdsV3.NEON_JELLYFISH_DRIFTER;

    public static final double MAX_HEALTH = 14.0;
    public static final double MOVEMENT_SPEED = 0.20;
    public static final double FLYING_SPEED = 0.24;
    public static final double FOLLOW_RANGE = 16.0;
    public static final double KNOCKBACK_RESISTANCE = 0.20;

    public static final float STING_DAMAGE = 2.5F;
    public static final double STING_DEFENSE_RANGE = 3.2;
    public static final int STING_COOLDOWN_TICKS = 36;
    public static final int DEFENSIVE_DURATION_TICKS = 120;
    public static final int STING_SLOWNESS_TICKS = 50;
    public static final int STING_GLOWING_TICKS = 80;
    public static final int STING_COATING_TICKS = 70;
    public static final int STING_ANIM_TICKS = 14;
    public static final int PULSE_PERIOD_TICKS = 34;

    public static final int AMBIENT_INTERVAL_TICKS = 300;
    public static final float SOUND_VOLUME = 0.45F;

    private static final byte EVENT_STING_DEFENSE = 4;

    private static final DustParticleOptions NEON_CYAN_SPORE =
            new DustParticleOptions(0x36DCE6, 0.70F);
    private static final DustParticleOptions NEON_MAGENTA_SPORE =
            new DustParticleOptions(0xE04AB8, 0.68F);

    private static final EntityDataAccessor<Float> DATA_PULSE_INTENSITY =
            SynchedEntityData.defineId(NeonJellyfishDrifterV3Entity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_DEFENSIVE_GLOW =
            SynchedEntityData.defineId(NeonJellyfishDrifterV3Entity.class, EntityDataSerializers.BOOLEAN);

    private int stingAnimTicks;
    private int stingCooldownTicks;
    private int defensiveTicks;
    private double evadeDirX;
    private double evadeDirZ;

    public NeonJellyfishDrifterV3Entity(
            EntityType<? extends NeonJellyfishDrifterV3Entity> entityType,
            Level level
    ) {
        super(entityType, level, 14);
        this.xpReward = 3;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return WaterAnimal.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PULSE_INTENSITY, 0.75F);
        builder.define(DATA_DEFENSIVE_GLOW, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new JellyfishDefensivePulseGoal(this));
        this.goalSelector.addGoal(3, new JellyfishPelagicPulseDriftGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
    }

    public float getPulseIntensity() {
        return Math.clamp(this.entityData.get(DATA_PULSE_INTENSITY), 0.25F, 1.45F);
    }

    private void setPulseIntensity(float intensity) {
        float clamped = Math.clamp(intensity, 0.25F, 1.45F);
        float quantized = Math.round(clamped * 4.0F) * 0.25F;
        if (Math.abs(this.entityData.get(DATA_PULSE_INTENSITY) - quantized) >= 0.05F) {
            this.entityData.set(DATA_PULSE_INTENSITY, quantized);
        }
    }

    public boolean isDefensiveGlow() {
        return this.entityData.get(DATA_DEFENSIVE_GLOW);
    }

    private void setDefensiveGlow(boolean glow) {
        if (this.entityData.get(DATA_DEFENSIVE_GLOW) != glow) {
            this.entityData.set(DATA_DEFENSIVE_GLOW, glow);
        }
    }

    public float getStingProgress(float partialTick) {
        if (this.stingAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.stingAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) STING_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_STING_DEFENSE) {
            this.stingAnimTicks = STING_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt && source.getEntity() instanceof LivingEntity attacker && attacker.isAlive()) {
            this.defensiveTicks = DEFENSIVE_DURATION_TICKS;
            this.setDefensiveGlow(true);
            this.setPulseIntensity(1.25F);

            double dx = this.getX() - attacker.getX();
            double dz = this.getZ() - attacker.getZ();
            double len = Math.hypot(dx, dz);
            if (len > 0.05) {
                this.evadeDirX = dx / len;
                this.evadeDirZ = dz / len;
            } else {
                double ang = this.random.nextDouble() * Mth.TWO_PI;
                this.evadeDirX = Math.cos(ang);
                this.evadeDirZ = Math.sin(ang);
            }

            boolean canStingTarget = serverLevel.getDifficulty() != Difficulty.PEACEFUL
                    && !(attacker instanceof Player p && (p.isCreative() || p.isSpectator()));
            if (canStingTarget) {
                this.setLastHurtByMob(attacker);
                if (this.stingCooldownTicks <= 0
                        && this.distanceToSqr(attacker) <= STING_DEFENSE_RANGE * STING_DEFENSE_RANGE) {
                    deliverGentleDefensiveSting(serverLevel, attacker);
                }
            }
        }
        return hurt;
    }

    private void deliverGentleDefensiveSting(ServerLevel serverLevel, LivingEntity attacker) {
        this.stingCooldownTicks = STING_COOLDOWN_TICKS;
        this.stingAnimTicks = STING_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_STING_DEFENSE);

        attacker.hurtServer(serverLevel, this.damageSources().mobAttack(this), STING_DAMAGE);
        attacker.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, STING_SLOWNESS_TICKS, 0), this);
        attacker.addEffect(new MobEffectInstance(MobEffects.GLOWING, STING_GLOWING_TICKS, 0), this);
        ModEffectsV2.applyWhiteGooCoating(attacker, STING_COATING_TICKS, 0);

        if (canEmitServerParticleBurst()
                && serverLevel.hasNearbyAlivePlayer(attacker.getX(), attacker.getY(), attacker.getZ(), 48.0)) {
            for (int i = 0; i < 6; i++) {
                double ang = (Mth.TWO_PI * i) / 6.0;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? NEON_MAGENTA_SPORE : NEON_CYAN_SPORE,
                        this.getX() + Math.cos(ang) * 0.65,
                        this.getY() + 0.55,
                        this.getZ() + Math.sin(ang) * 0.65,
                        1,
                        0.08,
                        0.06,
                        0.08,
                        0.04
                );
            }
        }
        if (LatexSoundThrottle.tryAcquireEntityCooldown(
                this,
                LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
            this.playSound(
                    ModSoundsV2.V8_JELLY_PULSE.get(),
                    0.50F,
                    1.32F + this.random.nextFloat() * 0.14F
            );
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.stingAnimTicks > 0) {
            this.stingAnimTicks--;
        }
        if (this.level().isClientSide()) {
            spawnNeonTendrilSpores();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);
        tickDualFluidPhysics(serverLevel, 1.05, 0.93, 0.93, ModSoundsV2.TANK_SPLASH_WHITE.get());

        if (this.stingCooldownTicks > 0) {
            this.stingCooldownTicks--;
        }
        if (this.defensiveTicks > 0) {
            this.defensiveTicks--;
            LivingEntity aggressor = this.getLastHurtByMob();
            if (this.stingCooldownTicks <= 0
                    && aggressor != null
                    && aggressor.isAlive()
                    && serverLevel.getDifficulty() != Difficulty.PEACEFUL
                    && !(aggressor instanceof Player p && (p.isCreative() || p.isSpectator()))
                    && this.distanceToSqr(aggressor) <= 2.6 * 2.6) {
                deliverGentleDefensiveSting(serverLevel, aggressor);
            }
            if (this.defensiveTicks <= 0) {
                this.setDefensiveGlow(false);
                this.setPulseIntensity(0.75F);
            }
        }
    }

    private void spawnNeonTendrilSpores() {
        if (!isSyncedInLiquid() || (this.tickCount % 9) != 0) {
            return;
        }
        double ang = this.tickCount * 0.31;
        this.level().addParticle(
                (this.tickCount & 1) == 0 ? NEON_CYAN_SPORE : NEON_MAGENTA_SPORE,
                this.getX() + Math.cos(ang) * 0.36,
                this.getY() + 0.42,
                this.getZ() + Math.sin(ang) * 0.36,
                0.0,
                -0.012,
                0.0
        );
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V8_JELLY_PULSE.get();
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
        return ModSoundsV2.TANK_SPLASH_WHITE.get();
    }

    /** Defensive pulse away from an attacker after discharging a gentle sting. */
    private static final class JellyfishDefensivePulseGoal extends Goal {
        private final NeonJellyfishDrifterV3Entity jelly;
        private int pulseTimer;

        private JellyfishDefensivePulseGoal(NeonJellyfishDrifterV3Entity jelly) {
            this.jelly = jelly;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.jelly.defensiveTicks > 0 && this.jelly.isInSwimmableLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return this.jelly.defensiveTicks > 0 && this.jelly.isInSwimmableLiquid();
        }

        @Override
        public void start() {
            this.pulseTimer = 2;
        }

        @Override
        public void tick() {
            this.pulseTimer--;
            if (this.pulseTimer <= 0) {
                this.pulseTimer = 20;
                double cx = this.jelly.getX() + this.jelly.evadeDirX * 3.2;
                double cy = this.jelly.getY() + 0.45;
                double cz = this.jelly.getZ() + this.jelly.evadeDirZ * 3.2;
                double vy = this.jelly.isFluidWaypointValid(this.jelly.level(), cx, cy, cz) ? 0.08 : -0.04;
                this.jelly.setDeltaMovement(this.jelly.evadeDirX * 0.22, vy, this.jelly.evadeDirZ * 0.22);
            }
        }
    }

    /** Rhythmic bell-contraction pelagic drift inside water and liquid latex/goo. */
    private static final class JellyfishPelagicPulseDriftGoal extends Goal {
        private final NeonJellyfishDrifterV3Entity jelly;
        private int pulseTimer;
        private double dirX;
        private double dirY;
        private double dirZ;

        private JellyfishPelagicPulseDriftGoal(NeonJellyfishDrifterV3Entity jelly) {
            this.jelly = jelly;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.jelly.defensiveTicks <= 0 && this.jelly.isInSwimmableLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return this.jelly.defensiveTicks <= 0 && this.jelly.isInSwimmableLiquid();
        }

        @Override
        public void start() {
            this.pulseTimer = 8;
            pickPulseDirection();
        }

        @Override
        public void tick() {
            this.pulseTimer--;
            if (this.pulseTimer <= 0) {
                this.pulseTimer = PULSE_PERIOD_TICKS;
                pickPulseDirection();
                this.jelly.setDeltaMovement(this.dirX * 0.16, this.dirY * 0.14, this.dirZ * 0.16);
            }
        }

        private void pickPulseDirection() {
            Level lvl = this.jelly.level();
            RandomSource rnd = this.jelly.getRandom();
            for (int attempt = 0; attempt < 8; attempt++) {
                double ang = rnd.nextDouble() * Mth.TWO_PI;
                double dx = Math.cos(ang) * 0.85;
                double dz = Math.sin(ang) * 0.85;
                double dy = (rnd.nextDouble() - 0.45) * 0.65;
                if (this.jelly.isFluidWaypointValid(
                        lvl,
                        this.jelly.getX() + dx * 2.5,
                        this.jelly.getY() + dy * 2.5,
                        this.jelly.getZ() + dz * 2.5)) {
                    double len = Math.sqrt(dx * dx + dy * dy + dz * dz);
                    if (len > 1.0E-4) {
                        this.dirX = dx / len;
                        this.dirY = dy / len;
                        this.dirZ = dz / len;
                        return;
                    }
                }
            }
            this.dirX = 0.0;
            this.dirY = -0.35;
            this.dirZ = 0.0;
        }
    }
}
