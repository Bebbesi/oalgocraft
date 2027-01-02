package com.latexcraft.v2.mob.v8.boss;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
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
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;

/**
 * Dimensional Mega-Boss 9: {@code latexcraft:obsidian_eclipse_archon} ("Obsidian Eclipse Archon").
 *
 * <p>Towering winged obsidian-gold archon ({@code 500 HP}, hitbox {@code 2.0x3.4}) crowned by a
 * rotating floating eclipse halo and armed with twin solar-rose crescent blades:
 * <ul>
 *   <li><b>Phase 1 (100%–50% HP):</b> Twin Solar-Rose Scythe Slash (150-degree sweeping crescent
 *       cleave) + Eclipse Gravity Vortex (14-block inward gravity pull &amp; inner horizon crush).</li>
 *   <li><b>Phase 2 (&lt;50% HP — Total Eclipse Apotheosis):</b> Eclipse boss fog, accelerated
 *       Phase-1 combos, and Twilight Meteor Barrage (5 staggered orbital solar-rose meteors with
 *       chunk-loaded &amp; world-bound guards).</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe and zero-GC hot path: zero {@code Vec3} allocations, scalar
 * vector math, cached {@link Predicate}, reusable {@link BlockPos.MutableBlockPos}, reusable
 * boss-bar pruning scratch list, static {@link DustParticleOptions}, change-guarded
 * {@link SynchedEntityData}, and custom {@link ModSoundsV2} SFX only.
 */
public final class ObsidianEclipseArchonEntity extends Monster {

    public static final String ENTITY_ID = ObsidianEclipseArchonMath.ENTITY_ID;

    private static final byte EVENT_SOLAR_SLASH = 4;
    private static final byte EVENT_METEOR_BARRAGE = 60;
    private static final byte EVENT_PHASE_ROAR = 61;

    private static final String TAG_PHASE_2 = "ArchonPhase2";
    private static final String TAG_SLASH_CD = "ArchonSlashCd";
    private static final String TAG_VORTEX_CD = "ArchonVortexCd";
    private static final String TAG_METEOR_CD = "ArchonMeteorCd";

    // Preallocated Bliss-safe static particle options (zero per-tick heap allocations)
    private static final DustParticleOptions OBSIDIAN_ECLIPSE_DUST =
            new DustParticleOptions(ObsidianEclipseArchonMath.OBSIDIAN_ECLIPSE_RGB, 1.35F);
    private static final DustParticleOptions SOLAR_GOLD_DUST =
            new DustParticleOptions(ObsidianEclipseArchonMath.SOLAR_GOLD_RGB, 1.15F);
    private static final DustParticleOptions SOLAR_ROSE_DUST =
            new DustParticleOptions(ObsidianEclipseArchonMath.SOLAR_ROSE_RGB, 1.20F);
    private static final DustParticleOptions TWILIGHT_AMETHYST_DUST =
            new DustParticleOptions(ObsidianEclipseArchonMath.TWILIGHT_AMETHYST_RGB, 1.05F);

    private static final EntityDataAccessor<Boolean> DATA_PHASE_2 =
            SynchedEntityData.defineId(ObsidianEclipseArchonEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_VORTEX_ACTIVE =
            SynchedEntityData.defineId(ObsidianEclipseArchonEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_WINDUP_PROGRESS =
            SynchedEntityData.defineId(ObsidianEclipseArchonEntity.class, EntityDataSerializers.FLOAT);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> validTargetPredicate = this::isValidHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(2);
    private final BlockPos.MutableBlockPos scratchMeteorPos = new BlockPos.MutableBlockPos();

    private int slashCooldown = 46;
    private int vortexCooldown = 110;
    private int meteorCooldown = 95;

    private int pendingSlashTicks;
    private int pendingMeteorTicks;
    private int vortexTicksRemaining;
    private int meteorWavesRemaining;
    private int meteorWaveTimer;
    private int recoveryTicks;

    // Scalar anchor for active Twilight Meteor Barrage (zero Vec3 allocations)
    private double meteorAnchorX;
    private double meteorAnchorY;
    private double meteorAnchorZ;

    // Local client + server animation timers synced via 1-byte broadcastEntityEvent
    private int slashAnimTicks;
    private int meteorAnimTicks;
    private int roarAnimTicks;

    private float lastSyncedBossProgress = -1.0F;
    private int lastBurstTick = -10;

    public ObsidianEclipseArchonEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 260;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                this.getDisplayName(),
                BossEvent.BossBarColor.PINK,
                BossEvent.BossBarOverlay.NOTCHED_12
        );
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, ObsidianEclipseArchonMath.MAX_HEALTH)
                .add(Attributes.ARMOR, ObsidianEclipseArchonMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ObsidianEclipseArchonMath.ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, ObsidianEclipseArchonMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, ObsidianEclipseArchonMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, ObsidianEclipseArchonMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, ObsidianEclipseArchonMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.5);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE_2, Boolean.FALSE);
        builder.define(DATA_VORTEX_ACTIVE, Boolean.FALSE);
        builder.define(DATA_WINDUP_PROGRESS, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.15, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.78));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 28.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    // -------------------------------------------------------------------------
    // Change-Guarded Synced State & Client Animation Accessors
    // -------------------------------------------------------------------------

    public boolean isPhase2Eclipse() {
        return this.entityData.get(DATA_PHASE_2);
    }

    private void setPhase2Eclipse(boolean phase2) {
        if (this.entityData.get(DATA_PHASE_2) != phase2) {
            this.entityData.set(DATA_PHASE_2, phase2);
        }
    }

    public boolean isVortexActive() {
        return this.entityData.get(DATA_VORTEX_ACTIVE);
    }

    private void setVortexActive(boolean active) {
        if (this.entityData.get(DATA_VORTEX_ACTIVE) != active) {
            this.entityData.set(DATA_VORTEX_ACTIVE, active);
        }
    }

    public float getWindupProgress() {
        return Math.clamp(this.entityData.get(DATA_WINDUP_PROGRESS), 0.0F, 1.0F);
    }

    private void setWindupProgress(float progress) {
        float clamped = Math.clamp(progress, 0.0F, 1.0F);
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 4.0F) * 0.25F);
        if (Math.abs(this.entityData.get(DATA_WINDUP_PROGRESS) - quantized) >= 0.01F) {
            this.entityData.set(DATA_WINDUP_PROGRESS, quantized);
        }
    }

    public float getSlashProgress(float partialTick) {
        return animProgress(this.slashAnimTicks, ObsidianEclipseArchonMath.SLASH_ANIM_TICKS, partialTick);
    }

    public float getMeteorProgress(float partialTick) {
        return animProgress(this.meteorAnimTicks, ObsidianEclipseArchonMath.METEOR_ANIM_TICKS, partialTick);
    }

    public float getRoarProgress(float partialTick) {
        return animProgress(this.roarAnimTicks, ObsidianEclipseArchonMath.ROAR_ANIM_TICKS, partialTick);
    }

    private static float animProgress(int ticks, int duration, float partialTick) {
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) duration), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_SOLAR_SLASH) {
            this.slashAnimTicks = ObsidianEclipseArchonMath.SLASH_ANIM_TICKS;
        } else if (id == EVENT_METEOR_BARRAGE) {
            this.meteorAnimTicks = ObsidianEclipseArchonMath.METEOR_ANIM_TICKS;
        } else if (id == EVENT_PHASE_ROAR) {
            this.roarAnimTicks = ObsidianEclipseArchonMath.ROAR_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    // -------------------------------------------------------------------------
    // Main Tick & 2-Phase Eclipse Archon Combat Choreography (Zero-GC Hot Path)
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.slashAnimTicks > 0) {
            this.slashAnimTicks--;
        }
        if (this.meteorAnimTicks > 0) {
            this.meteorAnimTicks--;
        }
        if (this.roarAnimTicks > 0) {
            this.roarAnimTicks--;
        }

        if (this.level().isClientSide()) {
            spawnClientAmbientParticles();
            return;
        }
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        float hpFrac = ObsidianEclipseArchonMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);
        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(serverLevel);
        }

        if (!isPhase2Eclipse() && ObsidianEclipseArchonMath.isPhase2ThresholdReached(hpFrac)) {
            enterPhase2Eclipse(serverLevel);
        }

        if (this.slashCooldown > 0) {
            this.slashCooldown--;
        }
        if (this.vortexCooldown > 0) {
            this.vortexCooldown--;
        }
        if (this.meteorCooldown > 0) {
            this.meteorCooldown--;
        }
        if (this.recoveryTicks > 0) {
            this.recoveryTicks--;
        }

        // Resolve telegraphed Twin Solar-Rose Scythe Slash
        if (this.pendingSlashTicks > 0) {
            this.pendingSlashTicks--;
            setWindupProgress(1.0F - (this.pendingSlashTicks / (float) ObsidianEclipseArchonMath.SLASH_WINDUP_TICKS));
            if (this.pendingSlashTicks == 0) {
                setWindupProgress(0.0F);
                executeTwinSolarRoseSlash(serverLevel);
            }
            return;
        }

        // Resolve telegraphed Phase-2 Twilight Meteor Barrage windup
        if (this.pendingMeteorTicks > 0) {
            this.pendingMeteorTicks--;
            setWindupProgress(1.0F - (this.pendingMeteorTicks / (float) ObsidianEclipseArchonMath.METEOR_WINDUP_TICKS));
            if (this.pendingMeteorTicks == 0) {
                setWindupProgress(0.0F);
                beginTwilightMeteorBarrage(serverLevel);
            }
            return;
        }

        // Advance active staggered Twilight Meteor Barrage waves
        if (this.meteorWavesRemaining > 0) {
            if (this.meteorWaveTimer <= 0) {
                int waveIdx = ObsidianEclipseArchonMath.METEOR_WAVE_COUNT - this.meteorWavesRemaining;
                dropTwilightMeteorStrike(serverLevel, waveIdx);
                this.meteorWavesRemaining--;
                this.meteorWaveTimer = ObsidianEclipseArchonMath.METEOR_WAVE_INTERVAL_TICKS;
                if (this.meteorWavesRemaining == 0) {
                    this.recoveryTicks = 16;
                }
            } else {
                this.meteorWaveTimer--;
            }
        }

        // Sustain Eclipse Gravity Vortex channel
        if (this.vortexTicksRemaining > 0) {
            this.vortexTicksRemaining--;
            tickEclipseGravityVortex(serverLevel);
            if (this.vortexTicksRemaining == 0) {
                setVortexActive(false);
                this.recoveryTicks = 16;
            }
            return;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive() || this.recoveryTicks > 0) {
            setWindupProgress(0.0F);
            return;
        }

        double distSq = this.distanceToSqr(target);
        boolean phase2 = isPhase2Eclipse();

        // Phase 2 Signature: Twilight Meteor Barrage (mid-to-long range)
        if (phase2 && this.meteorCooldown <= 0 && this.meteorWavesRemaining == 0
                && distSq >= 16.0 && distSq <= 676.0) {
            this.meteorAnchorX = target.getX();
            this.meteorAnchorY = target.getY();
            this.meteorAnchorZ = target.getZ();
            this.pendingMeteorTicks = ObsidianEclipseArchonMath.METEOR_WINDUP_TICKS;
            this.meteorCooldown = 140;
            this.getLookControl().setLookAt(target, 30.0F, 30.0F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V5_EMPRESS_PHASE.get(), SoundSource.HOSTILE, 0.95F, 1.18F);
            return;
        }

        // Signature 2: Eclipse Gravity Vortex (sustained inward gravity pull + inner crush)
        if (this.vortexCooldown <= 0 && distSq >= 12.0 && distSq <= 324.0) {
            this.vortexTicksRemaining = ObsidianEclipseArchonMath.VORTEX_DURATION_TICKS;
            this.vortexCooldown = phase2 ? 150 : 190;
            setVortexActive(true);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V3_HYDRA_ROAR.get(), SoundSource.HOSTILE, 0.95F, 0.92F);
            return;
        }

        // Signature 1: Twin Solar-Rose Scythe Slash (close-to-mid sweeping cleave)
        if (this.slashCooldown <= 0 && distSq <= ObsidianEclipseArchonMath.SLASH_RANGE * ObsidianEclipseArchonMath.SLASH_RANGE) {
            this.pendingSlashTicks = ObsidianEclipseArchonMath.SLASH_WINDUP_TICKS;
            this.slashCooldown = phase2 ? 54 : 74;
            this.getLookControl().setLookAt(target, 30.0F, 30.0F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V3_SERAPH_DASH.get(), SoundSource.HOSTILE, 0.90F, 0.88F);
        }
    }

    private void enterPhase2Eclipse(ServerLevel serverLevel) {
        setPhase2Eclipse(true);
        this.bossEvent.setCreateWorldFog(true);
        this.roarAnimTicks = ObsidianEclipseArchonMath.ROAR_ANIM_TICKS;
        this.meteorCooldown = 36;
        this.slashCooldown = Math.min(this.slashCooldown, 24);
        serverLevel.broadcastEntityEvent(this, EVENT_PHASE_ROAR);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.V5_EMPRESS_PHASE.get(), SoundSource.HOSTILE, 1.0F, 0.82F);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.V3_HYDRA_PHASE_TRANSITION.get(), SoundSource.HOSTILE, 0.92F, 1.12F);

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            for (int i = 0; i < 6; i++) {
                double ang = (Mth.TWO_PI * i) / 6.0;
                double px = this.getX() + Math.cos(ang) * 2.8;
                double pz = this.getZ() + Math.sin(ang) * 2.8;
                serverLevel.sendParticles(SOLAR_GOLD_DUST, px, this.getY() + 1.9, pz, 1, 0.16, 0.20, 0.16, 0.05);
                serverLevel.sendParticles(SOLAR_ROSE_DUST, px, this.getY() + 1.1, pz, 1, 0.16, 0.18, 0.16, 0.06);
            }
        }
    }

    private void executeTwinSolarRoseSlash(ServerLevel serverLevel) {
        this.slashAnimTicks = ObsidianEclipseArchonMath.SLASH_ANIM_TICKS;
        this.recoveryTicks = 14;
        serverLevel.broadcastEntityEvent(this, EVENT_SOLAR_SLASH);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(), SoundSource.HOSTILE, 0.95F, 0.96F);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.V3_CRYSTAL_SHATTER.get(), SoundSource.HOSTILE, 0.82F, 1.16F);

        double yawRad = Math.toRadians(this.getYRot());
        double fwdX = -Math.sin(yawRad);
        double fwdZ = Math.cos(yawRad);
        double range = ObsidianEclipseArchonMath.SLASH_RANGE;
        float dmg = ObsidianEclipseArchonMath.computeSolarRoseSlashDamage(isPhase2Eclipse());

        AABB box = this.getBoundingBox().inflate(range, 3.2, range);
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            if (!ObsidianEclipseArchonMath.isInSolarRoseSlashArc(dx, dz, fwdX, fwdZ, range)) {
                continue;
            }
            if (victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg)) {
                victim.igniteForSeconds(ObsidianEclipseArchonMath.SLASH_IGNITE_SECONDS);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 1), this);
                ModEffectsV2.applyBlackGooCoating(victim, 160, 0);
                double hDist = Math.max(0.4, Math.hypot(dx, dz));
                Vec3 cur = victim.getDeltaMovement();
                victim.setDeltaMovement(cur.x * 0.3 + (dx / hDist) * 1.15, Math.max(cur.y, 0.34), cur.z * 0.3 + (dz / hDist) * 1.15);
                victim.needsSync = true;
                if (victim instanceof ServerPlayer sp) {
                    sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                }
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            double baseAng = Math.atan2(fwdZ, fwdX);
            // 10-point sweeping solar-rose & gold crescent arc (<= 12 particle cap)
            for (int i = 0; i < 10; i++) {
                double t = -1.20 + (2.40 * i) / 9.0;
                double ang = baseAng + t;
                double r = 2.8 + (i % 2) * 1.4;
                double px = this.getX() + Math.cos(ang) * r;
                double pz = this.getZ() + Math.sin(ang) * r;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? SOLAR_ROSE_DUST : SOLAR_GOLD_DUST,
                        px,
                        this.getY() + 1.55 + Math.sin(i * 0.6) * 0.35,
                        pz,
                        1,
                        0.12,
                        0.10,
                        0.12,
                        0.04
                );
            }
        }
    }

    private void tickEclipseGravityVortex(ServerLevel serverLevel) {
        double radius = ObsidianEclipseArchonMath.VORTEX_RADIUS;
        AABB box = this.getBoundingBox().inflate(radius, 4.5, radius);
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);
        boolean crushTick = (this.vortexTicksRemaining % 10) == 0;

        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = this.getX() - victim.getX();
            double dz = this.getZ() - victim.getZ();
            double dist = Math.hypot(dx, dz);
            double pull = ObsidianEclipseArchonMath.computeEclipseVortexPullSpeed(
                    dist,
                    victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE)
            );
            if (pull > 0.0 && dist > 1.2) {
                double inv = 1.0 / dist;
                double inX = dx * inv;
                double inZ = dz * inv;
                double swirlX = -inZ * ObsidianEclipseArchonMath.VORTEX_SWIRL_RATIO;
                double swirlZ = inX * ObsidianEclipseArchonMath.VORTEX_SWIRL_RATIO;
                Vec3 cur = victim.getDeltaMovement();
                victim.setDeltaMovement(
                        cur.x * 0.72 + (inX + swirlX) * pull,
                        cur.y,
                        cur.z * 0.72 + (inZ + swirlZ) * pull
                );
                victim.needsSync = true;
                if (victim instanceof ServerPlayer sp && (this.vortexTicksRemaining % 4) == 0) {
                    sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                }
            }

            if (crushTick && dist <= ObsidianEclipseArchonMath.VORTEX_CRUSH_RADIUS) {
                victim.hurtServer(
                        serverLevel,
                        this.damageSources().indirectMagic(this, this),
                        ObsidianEclipseArchonMath.VORTEX_CRUSH_DAMAGE
                );
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 40, 1), this);
                victim.addEffect(new MobEffectInstance(MobEffects.WEAKNESS, 40, 0), this);
            }
        }

        if ((this.vortexTicksRemaining % 5) == 0
                && canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            double ang = this.vortexTicksRemaining * 0.42;
            double r = 3.2 + (this.vortexTicksRemaining % 15) * 0.35;
            serverLevel.sendParticles(
                    OBSIDIAN_ECLIPSE_DUST,
                    this.getX() + Math.cos(ang) * r,
                    this.getY() + 1.4,
                    this.getZ() + Math.sin(ang) * r,
                    3, 0.28, 0.28, 0.28, 0.04
            );
            serverLevel.sendParticles(
                    SOLAR_GOLD_DUST,
                    this.getX() - Math.cos(ang) * r,
                    this.getY() + 2.0,
                    this.getZ() - Math.sin(ang) * r,
                    3, 0.28, 0.28, 0.28, 0.04
            );
        }
    }

    private void beginTwilightMeteorBarrage(ServerLevel serverLevel) {
        this.meteorAnimTicks = ObsidianEclipseArchonMath.METEOR_ANIM_TICKS;
        this.meteorWavesRemaining = ObsidianEclipseArchonMath.METEOR_WAVE_COUNT;
        this.meteorWaveTimer = 0;
        serverLevel.broadcastEntityEvent(this, EVENT_METEOR_BARRAGE);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.V5_EMPRESS_ROAR.get(), SoundSource.HOSTILE, 0.96F, 1.15F);
    }

    private void dropTwilightMeteorStrike(ServerLevel serverLevel, int waveIndex) {
        int idx = Math.floorMod(waveIndex, ObsidianEclipseArchonMath.METEOR_WAVE_COUNT);
        double ix = this.meteorAnchorX + ObsidianEclipseArchonMath.METEOR_OFFSET_X[idx];
        double iy = this.meteorAnchorY;
        double iz = this.meteorAnchorZ + ObsidianEclipseArchonMath.METEOR_OFFSET_Z[idx];

        int bx = Mth.floor(ix);
        int by = Mth.floor(iy);
        int bz = Mth.floor(iz);
        // Chunk-load & world-bounds guard (zero unloaded-chunk stalls)
        if (!serverLevel.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return;
        }
        this.scratchMeteorPos.set(bx, by, bz);
        if (!serverLevel.isInWorldBounds(this.scratchMeteorPos)
                || !serverLevel.getWorldBorder().isWithinBounds(this.scratchMeteorPos)
                || !serverLevel.isLoaded(this.scratchMeteorPos)) {
            return;
        }

        double splashR = ObsidianEclipseArchonMath.METEOR_SPLASH_RADIUS;
        AABB impactBox = new AABB(
                ix - splashR, iy - 2.0, iz - splashR,
                ix + splashR, iy + 3.5, iz + splashR
        );
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, impactBox, this.validTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - ix;
            double dz = victim.getZ() - iz;
            double dist = Math.hypot(dx, dz);
            float dmg = ObsidianEclipseArchonMath.computeMeteorSplashDamage(dist);
            if (dmg > 0.0F) {
                if (victim.hurtServer(serverLevel, this.damageSources().indirectMagic(this, this), dmg)) {
                    victim.igniteForSeconds(ObsidianEclipseArchonMath.METEOR_IGNITE_SECONDS);
                    ModEffectsV2.applyBlackGooCoating(victim, 140, 0);
                    double hDist = Math.max(0.4, dist);
                    Vec3 cur = victim.getDeltaMovement();
                    victim.setDeltaMovement(cur.x * 0.35 + (dx / hDist) * 0.95, Math.max(cur.y, 0.36), cur.z * 0.35 + (dz / hDist) * 0.95);
                    victim.needsSync = true;
                    if (victim instanceof ServerPlayer sp) {
                        sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                    }
                }
            }
        }

        serverLevel.playSound(
                null, this.scratchMeteorPos, ModSoundsV2.V5_COLOSSUS_SLAM.get(), SoundSource.HOSTILE, 0.90F, 1.18F);

        if (serverLevel.hasNearbyAlivePlayer(ix, iy, iz, 64.0)) {
            // Descending twilight meteor trail + impact burst (capped <= 10 particles per strike)
            for (int step = 0; step < 4; step++) {
                double py = iy + 0.6 + step * 1.4;
                serverLevel.sendParticles(
                        (step & 1) == 0 ? SOLAR_ROSE_DUST : SOLAR_GOLD_DUST,
                        ix + (step * 0.22), py, iz - (step * 0.18),
                        1, 0.12, 0.12, 0.12, 0.04
                );
            }
            serverLevel.sendParticles(TWILIGHT_AMETHYST_DUST, ix, iy + 0.5, iz, 4, 1.1, 0.35, 1.1, 0.06);
            serverLevel.sendParticles(ParticleTypes.FLAME, ix, iy + 0.4, iz, 2, 0.85, 0.25, 0.85, 0.05);
        }
    }

    private void spawnClientAmbientParticles() {
        boolean phase2 = isPhase2Eclipse();
        int interval = isVortexActive() ? 2 : (phase2 ? 4 : 7);
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ang = this.tickCount * 0.30;
        double rad = isVortexActive() ? 2.5 : 1.25;
        this.level().addParticle(
                phase2 ? SOLAR_ROSE_DUST : SOLAR_GOLD_DUST,
                this.getX() + Math.cos(ang) * rad,
                this.getY() + 1.5 + this.random.nextDouble() * 1.6,
                this.getZ() + Math.sin(ang) * rad,
                0.0, 0.03, 0.0
        );
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 4) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    private boolean isValidHostileTarget(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        return !(candidate instanceof Player player && player.isCreative());
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.slashAnimTicks = ObsidianEclipseArchonMath.SLASH_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_SOLAR_SLASH);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            living.igniteForSeconds(2.0F);
            ModEffectsV2.applyBlackGooCoating(living, 140, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 0), this);
            serverLevel.playSound(
                    null,
                    this.blockPosition(),
                    ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(),
                    SoundSource.HOSTILE,
                    0.85F,
                    1.08F
            );
        }
        return hurt;
    }

    // -------------------------------------------------------------------------
    // Ghost-Free Boss Bar Lifecycle, Persistence & Boss Immunities
    // -------------------------------------------------------------------------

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
            if (player.isRemoved()
                    || player.hasDisconnected()
                    || player.level() != level
                    || player.distanceToSqr(this) > 192.0 * 192.0) {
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
    public void die(DamageSource damageSource) {
        super.die(damageSource);
        this.pendingSlashTicks = 0;
        this.pendingMeteorTicks = 0;
        this.vortexTicksRemaining = 0;
        this.meteorWavesRemaining = 0;
        setVortexActive(false);
        setWindupProgress(0.0F);
        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V3_BOSS_DEFEAT_FANFARE.get(), SoundSource.HOSTILE, 1.0F, 1.04F);
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
                serverLevel.sendParticles(SOLAR_GOLD_DUST, this.getX(), this.getY() + 1.9, this.getZ(), 6, 1.3, 1.2, 1.3, 0.09);
                serverLevel.sendParticles(SOLAR_ROSE_DUST, this.getX(), this.getY() + 2.2, this.getZ(), 6, 1.2, 1.0, 1.2, 0.08);
            }
        }
    }

    @Override
    public void remove(Entity.RemovalReason reason) {
        clearBossBar();
        super.remove(reason);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_PHASE_2, isPhase2Eclipse() ? 1 : 0);
        output.putInt(TAG_SLASH_CD, Math.max(0, this.slashCooldown));
        output.putInt(TAG_VORTEX_CD, Math.max(0, this.vortexCooldown));
        output.putInt(TAG_METEOR_CD, Math.max(0, this.meteorCooldown));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        boolean phase2 = input.getIntOr(TAG_PHASE_2, 0) != 0;
        setPhase2Eclipse(phase2);
        this.bossEvent.setCreateWorldFog(phase2);
        this.slashCooldown = Math.clamp(input.getIntOr(TAG_SLASH_CD, 46), 0, 240);
        this.vortexCooldown = Math.clamp(input.getIntOr(TAG_VORTEX_CD, 110), 0, 300);
        this.meteorCooldown = Math.clamp(input.getIntOr(TAG_METEOR_CD, 95), 0, 300);
        this.pendingSlashTicks = 0;
        this.pendingMeteorTicks = 0;
        this.vortexTicksRemaining = 0;
        this.meteorWavesRemaining = 0;
        setVortexActive(false);
        setWindupProgress(0.0F);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(ObsidianEclipseArchonMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
        if (this.hasCustomName()) {
            this.bossEvent.setName(this.getDisplayName());
        }
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource damageSource) {
        return false;
    }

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
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V5_EMPRESS_ROAR.get();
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
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V3_BOSS_DEFEAT_FANFARE.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.85F;
    }
}
