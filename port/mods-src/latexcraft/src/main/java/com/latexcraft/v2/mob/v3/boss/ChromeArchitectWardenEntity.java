package com.latexcraft.v2.mob.v3.boss;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerBossEvent;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.world.BossEvent;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;

/**
 * Citadel Boss 3: {@code latexcraft:chrome_architect_warden}.
 *
 * <p>Towering chrome-and-obsidian containment mech ({@code 380 HP}, persistent citadel boss,
 * {@link BossEvent.BossBarColor#BLUE} {@link BossEvent.BossBarOverlay#NOTCHED_10} boss bar)
 * equipped with twin energy-arc arm cannons and four articulated mechanical tether-tentacles.
 *
 * <ul>
 *   <li><b>Phase 1 (Containment, {@code >= 50% HP}):</b> Sweeping twin-cannon cyan energy-arc beam
 *       plus telegraphed heavy knockback containment slam.</li>
 *   <li><b>Phase 2 (Overload Overdrive, {@code < 50% HP}):</b> Permanent speed boost, faster
 *       attacks, radiating overload shockwave pulses, and a swirling cyan plasma particle storm.</li>
 * </ul>
 */
public class ChromeArchitectWardenEntity extends Monster {

    public static final String ENTITY_ID = ChromeArchitectWardenMath.ENTITY_ID;

    private static final Identifier OVERDRIVE_SPEED_MODIFIER_ID =
            ModIdsV2.id("warden_overdrive_speed");

    private static final EntityDataAccessor<Integer> DATA_PHASE =
            SynchedEntityData.defineId(ChromeArchitectWardenEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ATTACK_STATE =
            SynchedEntityData.defineId(ChromeArchitectWardenEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ATTACK_TICK =
            SynchedEntityData.defineId(ChromeArchitectWardenEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Float> DATA_BEAM_BASE_YAW =
            SynchedEntityData.defineId(ChromeArchitectWardenEntity.class, EntityDataSerializers.FLOAT);

    private static final DustParticleOptions CYAN_ARC_DUST = new DustParticleOptions(0x3AF2FF, 1.35F);
    private static final DustParticleOptions CYAN_STORM_DUST = new DustParticleOptions(0x7CF8FF, 1.10F);
    private static final DustParticleOptions VIOLET_OVERLOAD_DUST = new DustParticleOptions(0xA64AF4, 1.45F);
    private static final DustParticleOptions OBSIDIAN_SPARK_DUST = new DustParticleOptions(0x283244, 1.25F);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> hostileTargetPredicate = this::isHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(2);

    private int currentPhase = ChromeArchitectWardenMath.PHASE_1_CONTAINMENT;
    private int activeAttackState = ChromeArchitectWardenMath.ATTACK_IDLE;
    private int activeAttackTick = 0;
    private float beamAnchorYawRad = 0.0F;

    private int arcBeamCooldown = 50;
    private int slamCooldown = 40;
    private int overloadPulseCooldown = 55;
    private int recoveryTicks = 0;
    private float lastSyncedBossProgress = -1.0F;

    public ChromeArchitectWardenEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = ChromeArchitectWardenMath.EXPERIENCE_REWARD;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                this.getDisplayName(),
                BossEvent.BossBarColor.BLUE,
                BossEvent.BossBarOverlay.NOTCHED_10
        );
        this.bossEvent.setDarkenScreen(false);
        this.bossEvent.setCreateWorldFog(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, ChromeArchitectWardenMath.MAX_HEALTH)
                .add(Attributes.ARMOR, ChromeArchitectWardenMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ChromeArchitectWardenMath.ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, ChromeArchitectWardenMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, ChromeArchitectWardenMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, ChromeArchitectWardenMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, ChromeArchitectWardenMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, ChromeArchitectWardenMath.STEP_HEIGHT);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE, ChromeArchitectWardenMath.PHASE_1_CONTAINMENT);
        builder.define(DATA_ATTACK_STATE, ChromeArchitectWardenMath.ATTACK_IDLE);
        builder.define(DATA_ATTACK_TICK, 0);
        builder.define(DATA_BEAM_BASE_YAW, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.0, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.72));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 28.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, false));
    }

    // -------------------------------------------------------------------------
    // Synced Client Getters
    // -------------------------------------------------------------------------

    public int getBossPhase() {
        return Math.clamp(
                this.entityData.get(DATA_PHASE),
                ChromeArchitectWardenMath.PHASE_1_CONTAINMENT,
                ChromeArchitectWardenMath.PHASE_2_OVERDRIVE);
    }

    public boolean isOverdriveActive() {
        return getBossPhase() >= ChromeArchitectWardenMath.PHASE_2_OVERDRIVE;
    }

    public int getAttackState() {
        return Math.clamp(
                this.entityData.get(DATA_ATTACK_STATE),
                ChromeArchitectWardenMath.ATTACK_IDLE,
                ChromeArchitectWardenMath.ATTACK_OVERLOAD_PULSE);
    }

    public int getAttackTick() {
        return Math.max(0, this.entityData.get(DATA_ATTACK_TICK));
    }

    public float getAttackProgress(float partialTick) {
        int state = getAttackState();
        int tick = getAttackTick();
        if (state == ChromeArchitectWardenMath.ATTACK_IDLE || tick <= 0) {
            return 0.0F;
        }
        int total = switch (state) {
            case ChromeArchitectWardenMath.ATTACK_ARC_BEAM -> ChromeArchitectWardenMath.ARC_BEAM_TOTAL_TICKS;
            case ChromeArchitectWardenMath.ATTACK_KNOCKBACK_SLAM -> ChromeArchitectWardenMath.SLAM_TOTAL_TICKS;
            case ChromeArchitectWardenMath.ATTACK_OVERLOAD_PULSE -> ChromeArchitectWardenMath.OVERLOAD_PULSE_TOTAL_TICKS;
            default -> 1;
        };
        return Math.clamp(((float) tick + partialTick) / (float) total, 0.0F, 1.0F);
    }

    public float getBeamSweepOffsetRad() {
        if (getAttackState() != ChromeArchitectWardenMath.ATTACK_ARC_BEAM) {
            return 0.0F;
        }
        return (float) ChromeArchitectWardenMath.computeBeamSweepOffsetRad(getAttackTick());
    }

    // -------------------------------------------------------------------------
    // Tick, Ambient Overdrive Particle Storm & 2-Phase Boss Combat AI
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientAmbientParticles();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel level) {
        super.customServerAiStep(level);

        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(level);
        }

        float hpFrac = ChromeArchitectWardenMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);

        int desiredPhase = ChromeArchitectWardenMath.phaseForHealth(this.getHealth(), this.getMaxHealth());
        if (desiredPhase > this.currentPhase) {
            enterOverdrivePhase(level);
        }

        // Phase 2 continuous cyan particle storm while alive in combat
        if (this.currentPhase >= ChromeArchitectWardenMath.PHASE_2_OVERDRIVE
                && (this.tickCount % 4) == 0
                && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 56.0)) {
            spawnServerCyanStormSwirl(level);
        }

        // Tick active telegraphed attack sequence
        if (this.activeAttackState != ChromeArchitectWardenMath.ATTACK_IDLE) {
            tickActiveAttack(level);
            return;
        }

        if (this.recoveryTicks > 0) {
            this.recoveryTicks--;
        }
        if (this.arcBeamCooldown > 0) {
            this.arcBeamCooldown--;
        }
        if (this.slamCooldown > 0) {
            this.slamCooldown--;
        }
        if (this.currentPhase >= ChromeArchitectWardenMath.PHASE_2_OVERDRIVE && this.overloadPulseCooldown > 0) {
            this.overloadPulseCooldown--;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive() || this.recoveryTicks > 0) {
            return;
        }

        double distSq = this.distanceToSqr(target);

        // Phase 2 Priority: Overload Shockwave Pulse
        if (this.currentPhase >= ChromeArchitectWardenMath.PHASE_2_OVERDRIVE
                && this.overloadPulseCooldown <= 0
                && distSq <= sq(ChromeArchitectWardenMath.overloadPulseRadius() + 2.5)) {
            startAttack(ChromeArchitectWardenMath.ATTACK_OVERLOAD_PULSE);
            level.playSound(
                    null, this.blockPosition(), ModSoundsV2.SENTINEL_BEAM.get(), SoundSource.HOSTILE, 1.02F, 0.58F);
            return;
        }

        // Close Range: Heavy Knockback Containment Slam
        double slamRange = ChromeArchitectWardenMath.slamRadius(this.currentPhase);
        if (this.slamCooldown <= 0 && distSq <= sq(slamRange + 1.2)) {
            startAttack(ChromeArchitectWardenMath.ATTACK_KNOCKBACK_SLAM);
            level.playSound(
                    null, this.blockPosition(), ModSoundsV2.GRATE_CLANK.get(), SoundSource.HOSTILE, 0.98F, 0.62F);
            return;
        }

        // Mid/Long Range: Twin-Cannon Energy-Arc Beam Sweep
        if (this.arcBeamCooldown <= 0
                && distSq >= sq(3.5)
                && distSq <= sq(ChromeArchitectWardenMath.ARC_BEAM_RANGE)
                && this.hasLineOfSight(target)) {
            double dx = target.getX() - this.getX();
            double dz = target.getZ() - this.getZ();
            this.beamAnchorYawRad = (float) Math.atan2(dz, dx);
            this.entityData.set(DATA_BEAM_BASE_YAW, this.beamAnchorYawRad);
            startAttack(ChromeArchitectWardenMath.ATTACK_ARC_BEAM);
            level.playSound(
                    null, this.blockPosition(), ModSoundsV2.SENTINEL_BEAM.get(), SoundSource.HOSTILE, 1.00F, 1.25F);
        }
    }

    private void enterOverdrivePhase(ServerLevel level) {
        this.currentPhase = ChromeArchitectWardenMath.PHASE_2_OVERDRIVE;
        setSyncedInt(DATA_PHASE, this.currentPhase);
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(true);
        applyOverdriveSpeedModifier();

        this.overloadPulseCooldown = 25;
        this.arcBeamCooldown = Math.min(this.arcBeamCooldown, 20);
        this.slamCooldown = Math.min(this.slamCooldown, 20);

        level.playSound(
                null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.09F, 1.18F);
        level.playSound(
                null, this.blockPosition(), ModSoundsV2.SENTINEL_BEAM.get(), SoundSource.HOSTILE, 1.06F, 0.72F);

        // Phase-2 Overload eruption shockwave + storm burst
        double cx = this.getX();
        double cy = this.getY() + 1.8;
        double cz = this.getZ();
        level.sendParticles(CYAN_ARC_DUST, cx, cy, cz, 56, 1.8, 1.5, 1.8, 0.16);
        level.sendParticles(VIOLET_OVERLOAD_DUST, cx, cy, cz, 40, 1.6, 1.4, 1.6, 0.14);
        level.sendParticles(ParticleTypes.ELECTRIC_SPARK, cx, cy, cz, 48, 2.0, 1.6, 2.0, 0.35);

        executeRadialShockwave(level, 7.5, 10.0F, 1.65, true);
    }

    private void applyOverdriveSpeedModifier() {
        AttributeInstance speedAttr = this.getAttribute(Attributes.MOVEMENT_SPEED);
        if (speedAttr != null && !speedAttr.hasModifier(OVERDRIVE_SPEED_MODIFIER_ID)) {
            speedAttr.addPermanentModifier(new AttributeModifier(
                    OVERDRIVE_SPEED_MODIFIER_ID,
                    ChromeArchitectWardenMath.PHASE2_OVERDRIVE_SPEED_BONUS,
                    AttributeModifier.Operation.ADD_VALUE));
        }
    }

    private void startAttack(int attackState) {
        this.activeAttackState = attackState;
        this.activeAttackTick = 1;
        setSyncedInt(DATA_ATTACK_STATE, attackState);
        setSyncedInt(DATA_ATTACK_TICK, 1);
    }

    private void finishAttack(int recovery) {
        this.activeAttackState = ChromeArchitectWardenMath.ATTACK_IDLE;
        this.activeAttackTick = 0;
        this.recoveryTicks = recovery;
        setSyncedInt(DATA_ATTACK_STATE, ChromeArchitectWardenMath.ATTACK_IDLE);
        setSyncedInt(DATA_ATTACK_TICK, 0);
    }

    private void tickActiveAttack(ServerLevel level) {
        this.activeAttackTick++;
        setSyncedInt(DATA_ATTACK_TICK, this.activeAttackTick);

        LivingEntity target = this.getTarget();
        if (target != null && target.isAlive()) {
            this.getLookControl().setLookAt(target, 30.0F, 30.0F);
        }

        switch (this.activeAttackState) {
            case ChromeArchitectWardenMath.ATTACK_ARC_BEAM -> tickArcBeamSweep(level);
            case ChromeArchitectWardenMath.ATTACK_KNOCKBACK_SLAM -> tickKnockbackSlam(level);
            case ChromeArchitectWardenMath.ATTACK_OVERLOAD_PULSE -> tickOverloadPulse(level);
            default -> finishAttack(10);
        }
    }

    private void tickArcBeamSweep(ServerLevel level) {
        int tick = this.activeAttackTick;
        // Slow down movement cleanly while aiming/sweeping twin arm cannons
        Vec3 vel = this.getDeltaMovement();
        this.setDeltaMovement(vel.x * 0.65, vel.y, vel.z * 0.65);

        if (tick < ChromeArchitectWardenMath.ARC_BEAM_CHARGE_TICKS) {
            // Charging twin cannon telegraph sparks
            if ((tick % 2) == 0 && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
                double muzzleY = this.getY() + 2.05;
                double dirX = Math.cos(this.beamAnchorYawRad);
                double dirZ = Math.sin(this.beamAnchorYawRad);
                level.sendParticles(
                        CYAN_ARC_DUST,
                        this.getX() + dirX * 1.15, muzzleY, this.getZ() + dirZ * 1.15,
                        6, 0.35, 0.25, 0.35, 0.04);
                level.sendParticles(
                        ParticleTypes.ELECTRIC_SPARK,
                        this.getX() + dirX * 1.15, muzzleY, this.getZ() + dirZ * 1.15,
                        4, 0.25, 0.2, 0.25, 0.08);
            }
            return;
        }

        // Active sweeping cyan energy-arc beam ray
        double sweepAngle = this.beamAnchorYawRad
                + ChromeArchitectWardenMath.computeBeamSweepOffsetRad(tick);
        double dirX = Math.cos(sweepAngle);
        double dirZ = Math.sin(sweepAngle);
        double originX = this.getX();
        double originY = this.getY() + 1.95;
        double originZ = this.getZ();

        if (tick == ChromeArchitectWardenMath.ARC_BEAM_CHARGE_TICKS) {
            level.playSound(
                    null, this.blockPosition(), ModSoundsV2.SENTINEL_BEAM.get(), SoundSource.HOSTILE, 1.06F, 0.92F);
        }

        // Emit crisp visible cyan plasma beam particles along ray
        if (level.hasNearbyAlivePlayer(originX, originY, originZ, 72.0)) {
            for (int step = 2; step <= 20; step += 2) {
                double bx = originX + dirX * step;
                double bz = originZ + dirZ * step;
                level.sendParticles(CYAN_ARC_DUST, bx, originY, bz, 2, 0.12, 0.12, 0.12, 0.02);
                if ((step % 4) == 0) {
                    level.sendParticles(ParticleTypes.ELECTRIC_SPARK, bx, originY, bz, 1, 0.15, 0.15, 0.15, 0.05);
                }
            }
        }

        // Apply sweeping arc-beam hits every 3 ticks so victims aren't insta-melted every single tick
        if ((tick % 3) == 0) {
            float dmg = ChromeArchitectWardenMath.arcBeamDamage(this.currentPhase);
            AABB searchBox = this.getBoundingBox().inflate(ChromeArchitectWardenMath.ARC_BEAM_RANGE, 3.5, ChromeArchitectWardenMath.ARC_BEAM_RANGE);
            for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, searchBox, this.hostileTargetPredicate)) {
                double dx = victim.getX() - originX;
                double dy = (victim.getY() + victim.getBbHeight() * 0.5) - originY;
                double dz = victim.getZ() - originZ;
                if (ChromeArchitectWardenMath.isTargetHitByBeamRay(
                        dx, dy, dz, dirX, dirZ,
                        ChromeArchitectWardenMath.ARC_BEAM_RANGE,
                        ChromeArchitectWardenMath.ARC_BEAM_HIT_CORRIDOR_RADIUS)) {
                    victim.hurtServer(level, this.damageSources().indirectMagic(this, this), dmg);
                    victim.push(dirX * 0.55, 0.22, dirZ * 0.55);
                }
            }
        }

        if (tick >= ChromeArchitectWardenMath.ARC_BEAM_TOTAL_TICKS) {
            this.arcBeamCooldown = ChromeArchitectWardenMath.arcBeamCooldownTicks(this.currentPhase);
            finishAttack(this.currentPhase >= ChromeArchitectWardenMath.PHASE_2_OVERDRIVE ? 12 : 18);
        }
    }

    private void tickKnockbackSlam(ServerLevel level) {
        int tick = this.activeAttackTick;
        if (tick < ChromeArchitectWardenMath.SLAM_WINDUP_TICKS && (tick % 3) == 0) {
            double warnRadius = 2.0 + ((double) tick / ChromeArchitectWardenMath.SLAM_WINDUP_TICKS)
                    * ChromeArchitectWardenMath.slamRadius(this.currentPhase);
            emitParticleRing(level, warnRadius, CYAN_ARC_DUST, 14);
            return;
        }

        if (tick == ChromeArchitectWardenMath.SLAM_WINDUP_TICKS) {
            level.playSound(
                    null, this.blockPosition(), ModSoundsV2.JUGGERNAUT_SLAM.get(), SoundSource.HOSTILE, 1.06F, 0.78F);
            level.playSound(
                    null, this.blockPosition(), ModSoundsV2.GRATE_CLANK.get(), SoundSource.HOSTILE, 0.98F, 0.55F);
            double radius = ChromeArchitectWardenMath.slamRadius(this.currentPhase);
            float dmg = ChromeArchitectWardenMath.slamDamage(this.currentPhase);
            executeRadialShockwave(level, radius, dmg, 1.95, false);
        }

        if (tick >= ChromeArchitectWardenMath.SLAM_TOTAL_TICKS) {
            this.slamCooldown = ChromeArchitectWardenMath.knockbackSlamCooldownTicks(this.currentPhase);
            finishAttack(this.currentPhase >= ChromeArchitectWardenMath.PHASE_2_OVERDRIVE ? 10 : 16);
        }
    }

    private void tickOverloadPulse(ServerLevel level) {
        int tick = this.activeAttackTick;
        if (tick == 8 || tick == 16) {
            double radius = tick == 8 ? 5.8 : ChromeArchitectWardenMath.overloadPulseRadius();
            float dmg = tick == 8 ? 9.0F : ChromeArchitectWardenMath.overloadPulseDamage();
            level.playSound(
                    null, this.blockPosition(), ModSoundsV2.SENTINEL_BEAM.get(), SoundSource.HOSTILE, 1.04F, tick == 8 ? 1.15F : 0.75F);
            executeRadialShockwave(level, radius, dmg, 1.45, true);
        } else if ((tick % 2) == 0) {
            emitParticleRing(level, 2.2 + tick * 0.35, (tick % 4) == 0 ? VIOLET_OVERLOAD_DUST : CYAN_STORM_DUST, 16);
        }

        if (tick >= ChromeArchitectWardenMath.OVERLOAD_PULSE_TOTAL_TICKS) {
            this.overloadPulseCooldown = ChromeArchitectWardenMath.overloadPulseCooldownTicks(this.currentPhase);
            finishAttack(12);
        }
    }

    private void executeRadialShockwave(
            ServerLevel level,
            double radius,
            float baseDamage,
            double knockbackStrength,
            boolean overloadStorm) {
        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            emitParticleRing(level, radius * 0.55, CYAN_ARC_DUST, 24);
            emitParticleRing(level, radius * 0.88, overloadStorm ? VIOLET_OVERLOAD_DUST : CYAN_STORM_DUST, 32);
            level.sendParticles(ParticleTypes.ELECTRIC_SPARK, this.getX(), this.getY() + 1.0, this.getZ(), 28, radius * 0.45, 0.5, radius * 0.45, 0.25);
        }

        AABB box = this.getBoundingBox().inflate(radius, 3.2, radius);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, box, this.hostileTargetPredicate)) {
            double dist = Math.sqrt(this.distanceToSqr(victim));
            float dmg = ChromeArchitectWardenMath.falloffDamage(baseDamage, dist, radius);
            if (dmg <= 0.0F) {
                continue;
            }
            DamageSource src = overloadStorm
                    ? this.damageSources().indirectMagic(this, this)
                    : this.damageSources().mobAttack(this);
            victim.hurtServer(level, src, dmg);
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double hDist = Math.max(0.35, Math.hypot(dx, dz));
            victim.push(dx / hDist * knockbackStrength, 0.52, dz / hDist * knockbackStrength);
            if (overloadStorm) {
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 0), this);
            }
        }
    }

    private void emitParticleRing(ServerLevel level, double radius, DustParticleOptions dust, int points) {
        double cx = this.getX();
        double cy = this.getY() + 0.65;
        double cz = this.getZ();
        if (!level.hasNearbyAlivePlayer(cx, cy, cz, 72.0)) {
            return;
        }
        for (int i = 0; i < points; i++) {
            double angle = (Math.PI * 2.0 * i) / points;
            level.sendParticles(
                    dust,
                    cx + Math.cos(angle) * radius,
                    cy,
                    cz + Math.sin(angle) * radius,
                    1, 0.08, 0.12, 0.08, 0.04);
        }
    }

    private void spawnServerCyanStormSwirl(ServerLevel level) {
        if (!level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            return;
        }
        double phaseAngle = this.tickCount * 0.32;
        for (int i = 0; i < 4; i++) {
            double a = phaseAngle + i * (Math.PI * 0.5);
            double r = 2.1 + (i % 2) * 0.85;
            double py = this.getY() + 0.8 + ((this.tickCount + i * 7) % 24) * 0.11;
            level.sendParticles(
                    (i & 1) == 0 ? CYAN_STORM_DUST : ParticleTypes.ELECTRIC_SPARK,
                    this.getX() + Math.cos(a) * r,
                    py,
                    this.getZ() + Math.sin(a) * r,
                    1, 0.06, 0.06, 0.06, 0.02);
        }
    }

    private void spawnClientAmbientParticles() {
        boolean overdrive = isOverdriveActive();
        if (this.random.nextInt(overdrive ? 1 : 3) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * (overdrive ? 3.2 : 2.1);
            double py = this.getY() + 0.6 + this.random.nextDouble() * 2.8;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * (overdrive ? 3.2 : 2.1);
            this.level().addParticle(
                    overdrive && this.random.nextInt(4) == 0 ? VIOLET_OVERLOAD_DUST : CYAN_STORM_DUST,
                    px, py, pz, 0.0, overdrive ? 0.06 : 0.025, 0.0);
        }
        if (overdrive && this.random.nextInt(3) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 2.6;
            double py = this.getY() + 1.0 + this.random.nextDouble() * 2.2;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 2.6;
            this.level().addParticle(ParticleTypes.ELECTRIC_SPARK, px, py, pz, 0.0, 0.05, 0.0);
        }
    }

    private boolean isHostileTarget(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        return !(candidate instanceof Player player && player.isCreative());
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            double dx = living.getX() - this.getX();
            double dz = living.getZ() - this.getZ();
            double hDist = Math.max(0.35, Math.hypot(dx, dz));
            living.push(dx / hDist * 0.95, 0.32, dz / hDist * 0.95);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.GRATE_CLANK.get(), SoundSource.HOSTILE, 0.87F, 0.85F);
        }
        return hurt;
    }

    // -------------------------------------------------------------------------
    // Boss Bar Lifecycle, Death & Persistence (MC 26.4 ValueInput / ValueOutput)
    // -------------------------------------------------------------------------

    private void setSyncedInt(EntityDataAccessor<Integer> key, int value) {
        if (this.entityData.get(key) != value) {
            this.entityData.set(key, value);
        }
    }

    private void syncBossBarProgress(float hpFrac) {
        if (this.lastSyncedBossProgress < 0.0F || Math.abs(hpFrac - this.lastSyncedBossProgress) > 0.002F) {
            this.lastSyncedBossProgress = hpFrac;
            this.bossEvent.setProgress(hpFrac);
        }
    }

    private void pruneStaleBossBarPlayers(ServerLevel level) {
        if (this.bossEvent.getPlayers().isEmpty()) {
            return;
        }
        this.stalePlayersScratch.clear();
        for (ServerPlayer player : this.bossEvent.getPlayers()) {
            if (player.isRemoved() || player.level() != level || player.distanceToSqr(this) > 192.0 * 192.0) {
                this.stalePlayersScratch.add(player);
            }
        }
        if (!this.stalePlayersScratch.isEmpty()) {
            for (int i = 0, n = this.stalePlayersScratch.size(); i < n; i++) {
                this.bossEvent.removePlayer(this.stalePlayersScratch.get(i));
            }
            this.stalePlayersScratch.clear();
        }
    }

    private void clearBossBar() {
        this.stalePlayersScratch.clear();
        this.lastSyncedBossProgress = 0.0F;
        this.bossEvent.setProgress(0.0F);
        this.bossEvent.setVisible(false);
        this.bossEvent.removeAllPlayers();
    }

    @Override
    public void die(DamageSource damageSource) {
        super.die(damageSource);
        this.activeAttackState = ChromeArchitectWardenMath.ATTACK_IDLE;
        this.activeAttackTick = 0;
        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.SENTINEL_DEATH.get(), SoundSource.HOSTILE, 1.11F, 0.62F);
            double cx = this.getX();
            double cy = this.getY() + 1.8;
            double cz = this.getZ();
            serverLevel.sendParticles(CYAN_ARC_DUST, cx, cy, cz, 72, 1.9, 1.6, 1.9, 0.24);
            serverLevel.sendParticles(VIOLET_OVERLOAD_DUST, cx, cy, cz, 48, 1.6, 1.4, 1.6, 0.20);
            serverLevel.sendParticles(OBSIDIAN_SPARK_DUST, cx, cy, cz, 48, 1.8, 1.5, 1.8, 0.18);
            serverLevel.sendParticles(ParticleTypes.EXPLOSION_EMITTER, cx, cy, cz, 2, 0.8, 0.8, 0.8, 0.0);
        }
    }

    @Override
    public void remove(Entity.RemovalReason reason) {
        clearBossBar();
        super.remove(reason);
    }

    @Override
    public void startSeenByPlayer(ServerPlayer player) {
        super.startSeenByPlayer(player);
        if (this.isAlive() && !this.isRemoved()) {
            this.bossEvent.setVisible(true);
            this.bossEvent.addPlayer(player);
        }
    }

    @Override
    public void stopSeenByPlayer(ServerPlayer player) {
        super.stopSeenByPlayer(player);
        this.bossEvent.removePlayer(player);
    }

    @Override
    public void setCustomName(@Nullable Component name) {
        super.setCustomName(name);
        this.bossEvent.setName(this.getDisplayName());
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt("WardenPhase", this.currentPhase);
        output.putInt("WardenArcBeamCd", Math.max(0, this.arcBeamCooldown));
        output.putInt("WardenSlamCd", Math.max(0, this.slamCooldown));
        output.putInt("WardenPulseCd", Math.max(0, this.overloadPulseCooldown));
        output.putInt("WardenRecovery", Math.max(0, this.recoveryTicks));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        int savedPhase = Math.clamp(
                input.getIntOr("WardenPhase", ChromeArchitectWardenMath.PHASE_1_CONTAINMENT),
                ChromeArchitectWardenMath.PHASE_1_CONTAINMENT,
                ChromeArchitectWardenMath.PHASE_2_OVERDRIVE);
        this.currentPhase = savedPhase;
        this.arcBeamCooldown = Math.clamp(input.getIntOr("WardenArcBeamCd", 50), 0, 200);
        this.slamCooldown = Math.clamp(input.getIntOr("WardenSlamCd", 40), 0, 200);
        this.overloadPulseCooldown = Math.clamp(input.getIntOr("WardenPulseCd", 55), 0, 200);
        this.recoveryTicks = Math.clamp(input.getIntOr("WardenRecovery", 0), 0, 80);
        this.activeAttackState = ChromeArchitectWardenMath.ATTACK_IDLE;
        this.activeAttackTick = 0;

        setSyncedInt(DATA_PHASE, this.currentPhase);
        setSyncedInt(DATA_ATTACK_STATE, ChromeArchitectWardenMath.ATTACK_IDLE);
        setSyncedInt(DATA_ATTACK_TICK, 0);
        if (this.currentPhase >= ChromeArchitectWardenMath.PHASE_2_OVERDRIVE) {
            applyOverdriveSpeedModifier();
            this.bossEvent.setDarkenScreen(true);
            this.bossEvent.setCreateWorldFog(true);
        }
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(ChromeArchitectWardenMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
        if (this.hasCustomName()) {
            this.bossEvent.setName(this.getDisplayName());
        }
    }

    // -------------------------------------------------------------------------
    // Boss Immunities & Sounds
    // -------------------------------------------------------------------------

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return false;
    }

    @Override
    public boolean isPushable() {
        return false;
    }

    @Override
    public boolean canUsePortal(boolean allowPassengers) {
        return false;
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float multiplier, DamageSource source) {
        return false;
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.SENTINEL_IDLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 360;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.85F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.JUGGERNAUT_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.SENTINEL_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.55F, 0.58F);
    }

    private static double sq(double v) {
        return v * v;
    }
}
