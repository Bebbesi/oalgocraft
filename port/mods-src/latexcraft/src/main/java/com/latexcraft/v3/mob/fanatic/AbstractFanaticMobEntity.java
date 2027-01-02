package com.latexcraft.v3.mob.fanatic;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.entity.cultist.LatexCultistEntity;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.phys.AABB;

/**
 * Shared server-safe base class for the 4 Latex Fanatic Cultist species inhabiting the Fanatic
 * Cathedral Wastes, Monasteries, and Sunken Fanatic Catacombs.
 *
 * <p>Provides unified faction cohesion (rallying fellow fanatics and legacy
 * {@link LatexCultistEntity} brethren without friendly fire), strict {@link LatexSoundThrottle}
 * anti-chorus ambient gating, guarded {@code SynchedEntityData} writes, and pure-Java combat math
 * helpers verified by {@code FanaticMobsV3Test}.
 */
public abstract class AbstractFanaticMobEntity extends Monster {

    public static final int DEFAULT_RALLY_COOLDOWN_TICKS = 70;

    protected static final DustParticleOptions BLACK_LATEX_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 0.95F);
    protected static final DustParticleOptions CRIMSON_RITE_DUST =
            new DustParticleOptions(0xC82048, 0.90F);
    protected static final DustParticleOptions VIOLET_GOO_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_LIQUID_GOO_RGB, 0.90F);

    protected int rallyCooldownTicks;

    protected AbstractFanaticMobEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
    }

    /**
     * Spawn rule permitting Fanatic Cultists to patrol both surface Cathedral Wastes / Monasteries
     * and underground Sunken Catacombs on any non-peaceful difficulty.
     */
    public static boolean checkFanaticSpawnRules(
            EntityType<? extends AbstractFanaticMobEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    /** Returns {@code true} if {@code entity} belongs to the Latex Fanatic Cultist order. */
    public static boolean isFanaticAlly(Entity entity) {
        return entity instanceof AbstractFanaticMobEntity || entity instanceof LatexCultistEntity;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (!this.level().isClientSide() && this.rallyCooldownTicks > 0) {
            this.rallyCooldownTicks--;
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        // Prevent friendly-fire squabbles when a Chorister orb or Warden chain slam clips a comrade
        if (isFanaticAlly(source.getEntity())) {
            return false;
        }
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt && this.isAlive() && source.getEntity() instanceof LivingEntity attacker) {
            if (!isFanaticAlly(attacker)) {
                alertNearbyFanatics(serverLevel, attacker, getRallyRadius(), getMaxRallyAllies());
            }
        }
        return hurt;
    }

    protected double getRallyRadius() {
        return 14.0;
    }

    protected int getMaxRallyAllies() {
        return 6;
    }

    /**
     * Alerts nearby Latex Fanatics and {@link LatexCultistEntity} brethren within {@code radius}
     * blocks to converge on {@code attacker}.
     */
    protected int alertNearbyFanatics(
            ServerLevel serverLevel,
            LivingEntity attacker,
            double radius,
            int maxAllies) {
        if (this.rallyCooldownTicks > 0 || attacker == null || !attacker.isAlive()) {
            return 0;
        }
        if (attacker instanceof Player player && (player.isCreative() || player.isSpectator())) {
            return 0;
        }

        this.rallyCooldownTicks = DEFAULT_RALLY_COOLDOWN_TICKS;
        double radiusSq = radius * radius;
        AABB box = this.getBoundingBox().inflate(radius, 8.0, radius);
        List<Mob> allies = serverLevel.getEntitiesOfClass(
                Mob.class,
                box,
                mob -> mob != this && mob.isAlive() && isFanaticAlly(mob) && !mob.isAlliedTo(attacker));

        int rallied = 0;
        for (Mob ally : allies) {
            if (rallied >= maxAllies) {
                break;
            }
            if (ally.distanceToSqr(this) <= radiusSq) {
                if (ally.getTarget() == null || !ally.getTarget().isAlive()) {
                    ally.setTarget(attacker);
                }
                if (ally instanceof AbstractFanaticMobEntity fanatic) {
                    fanatic.rallyCooldownTicks = Math.max(fanatic.rallyCooldownTicks, DEFAULT_RALLY_COOLDOWN_TICKS);
                }
                rallied++;
            }
        }

        if (rallied > 0 && LatexSoundThrottle.tryAcquireEntityCooldown(
                this, LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH, 40L)) {
            serverLevel.playSound(
                    null,
                    this.getX(),
                    this.getEyeY(),
                    this.getZ(),
                    ModSoundsV2.CULTIST_CHANT.get(),
                    SoundSource.HOSTILE,
                    0.70F,
                    0.96F + this.random.nextFloat() * 0.14F);
            serverLevel.sendParticles(
                    CRIMSON_RITE_DUST,
                    this.getX(),
                    this.getY() + 1.3,
                    this.getZ(),
                    8,
                    0.5,
                    0.35,
                    0.5,
                    0.04);
        }
        return rallied;
    }

    /** Guarded boolean entity-data write preventing redundant sync packets. */
    protected void setBoolData(EntityDataAccessor<Boolean> accessor, boolean value) {
        if (this.entityData.get(accessor) != value) {
            this.entityData.set(accessor, value);
        }
    }

    // -------------------------------------------------------------------------
    // Pure-Java Combat Math Helpers (Unit-Tested in FanaticMobsV3Test)
    // -------------------------------------------------------------------------

    /** Delegates to {@link FanaticCombatMath#computeFlankDashVelocity(double, double, double, double)}. */
    public static double[] computeFlankDashVelocity(
            double dx,
            double dz,
            double flankAngleRad,
            double dashSpeed) {
        return FanaticCombatMath.computeFlankDashVelocity(dx, dz, flankAngleRad, dashSpeed);
    }

    /** Delegates to {@link FanaticCombatMath#computeSlamFalloffDamage(float, double, double)}. */
    public static float computeSlamFalloffDamage(float baseDamage, double distance, double radius) {
        return FanaticCombatMath.computeSlamFalloffDamage(baseDamage, distance, radius);
    }

    /** Delegates to {@link FanaticCombatMath#computeFrenzySpeedMultiplier(float, float)}. */
    public static double computeFrenzySpeedMultiplier(float health, float maxHealth) {
        return FanaticCombatMath.computeFrenzySpeedMultiplier(health, maxHealth);
    }
}
