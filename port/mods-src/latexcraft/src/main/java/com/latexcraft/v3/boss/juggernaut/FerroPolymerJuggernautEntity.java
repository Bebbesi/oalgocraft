package com.latexcraft.v3.boss.juggernaut;

import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.blocks.structure.ArenaSealedTrimBlock;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Predicate;
import net.minecraft.ChatFormatting;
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
import net.minecraft.tags.DamageTypeTags;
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
 * Giant Boss #4: {@code latexcraft:v3_ferro_juggernaut} ("Ferro-Polymer Juggernaut").
 *
 * <p>Colossal 5.5-block steel-rubber industrial mech-behemoth ({@code 1,020 HP}, {@code 22} armor,
 * {@code 0.95} knockback resistance, custom amber-steel {@link ServerBossEvent} bar) inhabiting
 * the Titan Foundry Citadel Arena:
 * <ul>
 *   <li><b>Phase 1 (&gt;65% HP):</b> Hydraulic Seismic Stomp (4-wave expanding shockwave ring) +
 *       Pilebunker Charge (high-momentum hydraulic ram surge).</li>
 *   <li><b>Phase 2 (&lt;=65% HP):</b> Twin Pressurized Latex Cannon Volley (3 staggered dual-barrel
 *       molten-latex ordnance salvos) + Industrial Shielding Stance (65% damage mitigation +
 *       close-range shockback counter).</li>
 *   <li><b>Phase 3 (&lt;=30% HP):</b> Reactor Overdrive Steam-Vent Fury (6-jet rotating
 *       superheated steam-vent barrage + reactor shockwave) and guaranteed
 *       {@link ArenaSealedTrimBlock#unsealArenaBox(Level, BlockPos, BlockPos)} on defeat.</li>
 * </ul>
 *
 * <p>100% dedicated-server safe, zero {@code new Vec3} hot-path allocations, chunk-loaded guarded,
 * ghost-free boss bar lifecycle, and {@link LatexSoundThrottle} compliant.
 */
public final class FerroPolymerJuggernautEntity extends Monster {

    public static final String ENTITY_ID = JuggernautBossIds.ENTITY_ID;

    private static final byte EVENT_STOMP = 4;
    private static final byte EVENT_CHARGE = 60;
    private static final byte EVENT_CANNON = 61;
    private static final byte EVENT_OVERDRIVE = 62;
    private static final byte EVENT_PHASE_ROAR = 63;

    private static final String TAG_PHASE = "JuggernautPhase";
    private static final String TAG_STOMP_CD = "JuggernautStompCd";
    private static final String TAG_CHARGE_CD = "JuggernautChargeCd";
    private static final String TAG_CANNON_CD = "JuggernautCannonCd";
    private static final String TAG_SHIELD_CD = "JuggernautShieldCd";
    private static final String TAG_OVERDRIVE_CD = "JuggernautOverdriveCd";
    private static final String TAG_HAS_ARENA_ORIGIN = "JuggernautHasArenaOrigin";
    private static final String TAG_ARENA_X = "JuggernautArenaX";
    private static final String TAG_ARENA_Y = "JuggernautArenaY";
    private static final String TAG_ARENA_Z = "JuggernautArenaZ";

    // Pre-allocated Bliss-safe static particle options (zero per-tick heap allocations)
    private static final DustParticleOptions AMBER_REACTOR_DUST =
            new DustParticleOptions(FerroJuggernautMath.AMBER_REACTOR_RGB, 1.35F);
    private static final DustParticleOptions MOLTEN_FORGE_DUST =
            new DustParticleOptions(FerroJuggernautMath.MOLTEN_FORGE_RGB, 1.25F);
    private static final DustParticleOptions FERRO_STEEL_DUST =
            new DustParticleOptions(FerroJuggernautMath.FERRO_STEEL_RGB, 1.15F);
    private static final DustParticleOptions PRESSURIZED_LATEX_DUST =
            new DustParticleOptions(FerroJuggernautMath.PRESSURIZED_LATEX_RGB, 1.30F);
    private static final DustParticleOptions STEAM_VENT_DUST =
            new DustParticleOptions(FerroJuggernautMath.STEAM_VENT_RGB, 1.40F);

    private static final EntityDataAccessor<Integer> DATA_PHASE =
            SynchedEntityData.defineId(FerroPolymerJuggernautEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Boolean> DATA_SHIELDING =
            SynchedEntityData.defineId(FerroPolymerJuggernautEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_CHARGING =
            SynchedEntityData.defineId(FerroPolymerJuggernautEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_OVERDRIVE_ACTIVE =
            SynchedEntityData.defineId(FerroPolymerJuggernautEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_WINDUP_PROGRESS =
            SynchedEntityData.defineId(FerroPolymerJuggernautEntity.class, EntityDataSerializers.FLOAT);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> validTargetPredicate = this::isValidHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(2);
    private final BlockPos.MutableBlockPos scratchPos = new BlockPos.MutableBlockPos();

    // Ability cooldowns
    private int stompCooldown = 48;
    private int chargeCooldown = 88;
    private int cannonCooldown = 72;
    private int shieldCooldown = 140;
    private int overdriveCooldown = 100;
    private int recoveryTicks;

    // Active choreography timers
    private int pendingStompTicks;
    private int stompWavesRemaining;
    private int stompWaveTimer;
    private double stompOriginX;
    private double stompOriginY;
    private double stompOriginZ;

    private int pendingChargeTicks;
    private int chargeTicksRemaining;
    private double chargeDirX;
    private double chargeDirZ;

    private int pendingCannonTicks;
    private int cannonVolleysRemaining;
    private int cannonVolleyTimer;
    private double cannonAnchorX;
    private double cannonAnchorY;
    private double cannonAnchorZ;

    private int shieldTicksRemaining;

    private int pendingOverdriveTicks;
    private int overdriveTicksRemaining;
    private double overdriveBaseAngle;

    // Recorded Titan Foundry Citadel Arena origin for ArenaSealedTrimBlock.unsealArenaBox on defeat
    private boolean hasArenaOrigin;
    private int arenaOriginX;
    private int arenaOriginY;
    private int arenaOriginZ;

    // Local client + server animation clip timers synced via 1-byte broadcastEntityEvent
    private int stompAnimTicks;
    private int chargeAnimTicks;
    private int cannonAnimTicks;
    private int overdriveAnimTicks;
    private int phaseRoarAnimTicks;

    private float lastSyncedBossProgress = -1.0F;
    private int lastBurstTick = -10;

    public FerroPolymerJuggernautEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 340;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                formatBossBarName(this.getDisplayName()),
                BossEvent.BossBarColor.YELLOW,
                BossEvent.BossBarOverlay.NOTCHED_10
        );
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(false);
    }

    private static Component formatBossBarName(Component baseName) {
        return Component.empty()
                .append(Component.literal("[⚙] ").withStyle(ChatFormatting.GRAY))
                .append(baseName.copy().withStyle(ChatFormatting.GOLD, ChatFormatting.BOLD));
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, FerroJuggernautMath.MAX_HEALTH)
                .add(Attributes.ARMOR, FerroJuggernautMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, FerroJuggernautMath.ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, FerroJuggernautMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, FerroJuggernautMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, FerroJuggernautMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, FerroJuggernautMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, FerroJuggernautMath.STEP_HEIGHT);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE, FerroJuggernautMath.PHASE_1);
        builder.define(DATA_SHIELDING, Boolean.FALSE);
        builder.define(DATA_CHARGING, Boolean.FALSE);
        builder.define(DATA_OVERDRIVE_ACTIVE, Boolean.FALSE);
        builder.define(DATA_WINDUP_PROGRESS, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.05, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.72));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 32.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    public void setArenaOrigin(BlockPos origin) {
        if (origin != null) {
            this.hasArenaOrigin = true;
            this.arenaOriginX = origin.getX();
            this.arenaOriginY = origin.getY();
            this.arenaOriginZ = origin.getZ();
        }
    }

    public boolean hasArenaOrigin() {
        return this.hasArenaOrigin;
    }

    // -------------------------------------------------------------------------
    // Change-Guarded Synced State & Client Animation Accessors
    // -------------------------------------------------------------------------

    public int getBossPhase() {
        return Math.clamp(this.entityData.get(DATA_PHASE), FerroJuggernautMath.PHASE_1, FerroJuggernautMath.PHASE_3);
    }

    private void setBossPhase(int phase) {
        int clamped = Math.clamp(phase, FerroJuggernautMath.PHASE_1, FerroJuggernautMath.PHASE_3);
        if (this.entityData.get(DATA_PHASE) != clamped) {
            this.entityData.set(DATA_PHASE, clamped);
        }
    }

    public boolean isShieldingStance() {
        return this.entityData.get(DATA_SHIELDING);
    }

    private void setShieldingStance(boolean shielding) {
        if (this.entityData.get(DATA_SHIELDING) != shielding) {
            this.entityData.set(DATA_SHIELDING, shielding);
        }
    }

    public boolean isPilebunkerCharging() {
        return this.entityData.get(DATA_CHARGING);
    }

    private void setPilebunkerCharging(boolean charging) {
        if (this.entityData.get(DATA_CHARGING) != charging) {
            this.entityData.set(DATA_CHARGING, charging);
        }
    }

    public boolean isOverdriveVenting() {
        return this.entityData.get(DATA_OVERDRIVE_ACTIVE);
    }

    private void setOverdriveVenting(boolean active) {
        if (this.entityData.get(DATA_OVERDRIVE_ACTIVE) != active) {
            this.entityData.set(DATA_OVERDRIVE_ACTIVE, active);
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

    public float getStompProgress(float partialTick) {
        return animProgress(this.stompAnimTicks, FerroJuggernautMath.STOMP_ANIM_TICKS, partialTick);
    }

    public float getChargeProgress(float partialTick) {
        return animProgress(this.chargeAnimTicks, FerroJuggernautMath.CHARGE_ANIM_TICKS, partialTick);
    }

    public float getCannonProgress(float partialTick) {
        return animProgress(this.cannonAnimTicks, FerroJuggernautMath.CANNON_ANIM_TICKS, partialTick);
    }

    public float getOverdriveProgress(float partialTick) {
        return animProgress(this.overdriveAnimTicks, FerroJuggernautMath.OVERDRIVE_ANIM_TICKS, partialTick);
    }

    public float getPhaseRoarProgress(float partialTick) {
        return animProgress(this.phaseRoarAnimTicks, FerroJuggernautMath.PHASE_ROAR_ANIM_TICKS, partialTick);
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
        if (id == EVENT_STOMP) {
            this.stompAnimTicks = FerroJuggernautMath.STOMP_ANIM_TICKS;
        } else if (id == EVENT_CHARGE) {
            this.chargeAnimTicks = FerroJuggernautMath.CHARGE_ANIM_TICKS;
        } else if (id == EVENT_CANNON) {
            this.cannonAnimTicks = FerroJuggernautMath.CANNON_ANIM_TICKS;
        } else if (id == EVENT_OVERDRIVE) {
            this.overdriveAnimTicks = FerroJuggernautMath.OVERDRIVE_ANIM_TICKS;
        } else if (id == EVENT_PHASE_ROAR) {
            this.phaseRoarAnimTicks = FerroJuggernautMath.PHASE_ROAR_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    // -------------------------------------------------------------------------
    // Damage Handling — Industrial Shielding Stance (65% Mitigation + Shockback)
    // -------------------------------------------------------------------------

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean bypasses = source.is(DamageTypeTags.BYPASSES_INVULNERABILITY);
        boolean shielding = isShieldingStance();
        float effectiveDamage = FerroJuggernautMath.computeShieldedDamage(amount, shielding, bypasses);
        boolean hurt = super.hurtServer(serverLevel, source, effectiveDamage);
        if (shielding && !bypasses && amount > 0.0F) {
            if (LatexSoundThrottle.tryAcquireEntityCooldown(
                    this, LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH, 14L)) {
                playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_SHIELD.get(), 0.90F, 1.08F);
            }
            Entity attacker = source.getEntity();
            if (attacker instanceof LivingEntity living && isValidHostileTarget(living)) {
                double dx = living.getX() - this.getX();
                double dz = living.getZ() - this.getZ();
                double dist = Math.hypot(dx, dz);
                if (dist <= FerroJuggernautMath.SHIELD_REFLECT_RADIUS && dist > 0.05) {
                    living.hurtServer(
                            serverLevel,
                            this.damageSources().mobAttack(this),
                            FerroJuggernautMath.SHIELD_REFLECT_DAMAGE
                    );
                    double inv = 1.0 / dist;
                    Vec3 cur = living.getDeltaMovement();
                    living.setDeltaMovement(
                            cur.x * 0.25 + dx * inv * 0.95,
                            Math.max(cur.y, 0.32),
                            cur.z * 0.25 + dz * inv * 0.95
                    );
                    living.needsSync = true;
                    if (living instanceof ServerPlayer sp) {
                        sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                    }
                }
            }
        }
        return hurt;
    }

    // -------------------------------------------------------------------------
    // Main Tick & 3-Phase Industrial Combat Choreography (Zero-GC Hot Path)
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.stompAnimTicks > 0) this.stompAnimTicks--;
        if (this.chargeAnimTicks > 0) this.chargeAnimTicks--;
        if (this.cannonAnimTicks > 0) this.cannonAnimTicks--;
        if (this.overdriveAnimTicks > 0) this.overdriveAnimTicks--;
        if (this.phaseRoarAnimTicks > 0) this.phaseRoarAnimTicks--;

        if (this.level().isClientSide()) {
            spawnClientAmbientParticles();
            return;
        }
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        float hpFrac = FerroJuggernautMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);
        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(serverLevel);
        }

        // Handle 3-Phase transitions cleanly (supports sudden burst damage skipping P2 -> P3)
        int targetPhase = FerroJuggernautMath.computePhase(hpFrac);
        int currentPhase = getBossPhase();
        if (targetPhase > currentPhase) {
            transitionToPhase(serverLevel, targetPhase);
            currentPhase = targetPhase;
        }

        if (this.stompCooldown > 0) this.stompCooldown--;
        if (this.chargeCooldown > 0) this.chargeCooldown--;
        if (this.cannonCooldown > 0) this.cannonCooldown--;
        if (this.shieldCooldown > 0) this.shieldCooldown--;
        if (this.overdriveCooldown > 0) this.overdriveCooldown--;
        if (this.recoveryTicks > 0) this.recoveryTicks--;

        // Continue expanding Hydraulic Seismic Stomp rings independently
        if (this.stompWavesRemaining > 0) {
            if (this.stompWaveTimer <= 0) {
                int waveIdx = FerroJuggernautMath.STOMP_RING_WAVES - this.stompWavesRemaining;
                resolveStompRingWave(serverLevel, waveIdx, currentPhase);
                this.stompWavesRemaining--;
                this.stompWaveTimer = FerroJuggernautMath.STOMP_WAVE_INTERVAL_TICKS;
            } else {
                this.stompWaveTimer--;
            }
        }

        // Continue staggered Twin Pressurized Latex Cannon Volley bursts
        if (this.cannonVolleysRemaining > 0) {
            if (this.cannonVolleyTimer <= 0) {
                int volleyIdx = FerroJuggernautMath.CANNON_VOLLEY_COUNT - this.cannonVolleysRemaining;
                fireTwinCannonBurst(serverLevel, volleyIdx, currentPhase);
                this.cannonVolleysRemaining--;
                this.cannonVolleyTimer = FerroJuggernautMath.CANNON_VOLLEY_INTERVAL_TICKS;
                if (this.cannonVolleysRemaining == 0) {
                    this.recoveryTicks = 14;
                }
            } else {
                this.cannonVolleyTimer--;
            }
        }

        // Resolve telegraphed windups
        if (this.pendingStompTicks > 0) {
            this.pendingStompTicks--;
            setWindupProgress(1.0F - (this.pendingStompTicks / (float) FerroJuggernautMath.STOMP_WINDUP_TICKS));
            if (this.pendingStompTicks == 0) {
                setWindupProgress(0.0F);
                beginHydraulicSeismicStomp(serverLevel);
            }
            return;
        }

        if (this.pendingChargeTicks > 0) {
            this.pendingChargeTicks--;
            setWindupProgress(1.0F - (this.pendingChargeTicks / (float) FerroJuggernautMath.CHARGE_WINDUP_TICKS));
            if (this.pendingChargeTicks == 0) {
                setWindupProgress(0.0F);
                beginPilebunkerCharge(serverLevel);
            }
            return;
        }

        if (this.pendingCannonTicks > 0) {
            this.pendingCannonTicks--;
            setWindupProgress(1.0F - (this.pendingCannonTicks / (float) FerroJuggernautMath.CANNON_WINDUP_TICKS));
            if (this.pendingCannonTicks == 0) {
                setWindupProgress(0.0F);
                beginTwinLatexCannonVolley(serverLevel);
            }
            return;
        }

        if (this.pendingOverdriveTicks > 0) {
            this.pendingOverdriveTicks--;
            setWindupProgress(1.0F - (this.pendingOverdriveTicks / (float) FerroJuggernautMath.OVERDRIVE_WINDUP_TICKS));
            if (this.pendingOverdriveTicks == 0) {
                setWindupProgress(0.0F);
                beginReactorOverdriveFury(serverLevel);
            }
            return;
        }

        // Sustain active Pilebunker Charge surge
        if (this.chargeTicksRemaining > 0) {
            this.chargeTicksRemaining--;
            tickPilebunkerCharge(serverLevel, currentPhase);
            if (this.chargeTicksRemaining == 0) {
                setPilebunkerCharging(false);
                this.recoveryTicks = 18;
            }
            return;
        }

        // Sustain active Industrial Shielding Stance
        if (this.shieldTicksRemaining > 0) {
            this.shieldTicksRemaining--;
            tickIndustrialShieldingStance(serverLevel);
            if (this.shieldTicksRemaining == 0) {
                setShieldingStance(false);
                this.recoveryTicks = 14;
            }
            return;
        }

        // Sustain active Phase 3 Reactor Overdrive Steam-Vent Fury
        if (this.overdriveTicksRemaining > 0) {
            this.overdriveTicksRemaining--;
            tickReactorOverdriveFury(serverLevel);
            if (this.overdriveTicksRemaining == 0) {
                setOverdriveVenting(false);
                this.recoveryTicks = 20;
            }
            return;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive() || this.recoveryTicks > 0) {
            setWindupProgress(0.0F);
            return;
        }

        double distSq = this.distanceToSqr(target);

        // Phase 3 Signature: Reactor Overdrive Steam-Vent Fury
        if (currentPhase >= FerroJuggernautMath.PHASE_3
                && this.overdriveCooldown <= 0
                && distSq <= 225.0) {
            this.pendingOverdriveTicks = FerroJuggernautMath.OVERDRIVE_WINDUP_TICKS;
            this.overdriveCooldown = 190;
            this.getNavigation().stop();
            playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_OVERDRIVE.get(), 1.02F, 0.96F);
            return;
        }

        // Phase 2+ Signature: Industrial Shielding Stance
        if (currentPhase >= FerroJuggernautMath.PHASE_2
                && this.shieldCooldown <= 0
                && distSq <= 169.0) {
            this.shieldTicksRemaining = FerroJuggernautMath.SHIELD_DURATION_TICKS;
            this.shieldCooldown = currentPhase >= FerroJuggernautMath.PHASE_3 ? 195 : 230;
            this.getNavigation().stop();
            setShieldingStance(true);
            playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_SHIELD.get(), 0.98F, 0.92F);
            return;
        }

        // Phase 2+ Signature: Twin Pressurized Latex Cannon Volley (mid-to-long range)
        if (currentPhase >= FerroJuggernautMath.PHASE_2
                && this.cannonCooldown <= 0
                && this.cannonVolleysRemaining == 0
                && distSq >= 20.0
                && distSq <= 900.0) {
            this.cannonAnchorX = target.getX();
            this.cannonAnchorY = target.getY();
            this.cannonAnchorZ = target.getZ();
            this.pendingCannonTicks = FerroJuggernautMath.CANNON_WINDUP_TICKS;
            this.cannonCooldown = currentPhase >= FerroJuggernautMath.PHASE_3 ? 105 : 135;
            this.getLookControl().setLookAt(target, 30.0F, 30.0F);
            playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_CANNON.get(), 0.92F, 0.88F);
            return;
        }

        // Phase 1+ Signature: Hydraulic Seismic Stomp (close-to-mid shockwave ring)
        if (this.stompCooldown <= 0 && distSq <= 196.0) {
            this.pendingStompTicks = FerroJuggernautMath.STOMP_WINDUP_TICKS;
            this.stompCooldown = currentPhase >= FerroJuggernautMath.PHASE_3 ? 95 : 125;
            this.getNavigation().stop();
            this.getLookControl().setLookAt(target, 30.0F, 30.0F);
            playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_SHIELD.get(), 0.86F, 0.78F);
            return;
        }

        // Phase 1+ Signature: Pilebunker Charge (mid-range hydraulic ram lunge)
        if (this.chargeCooldown <= 0 && distSq >= 25.0 && distSq <= 484.0) {
            double dx = target.getX() - this.getX();
            double dz = target.getZ() - this.getZ();
            double len = Math.max(0.01, Math.hypot(dx, dz));
            this.chargeDirX = dx / len;
            this.chargeDirZ = dz / len;
            this.pendingChargeTicks = FerroJuggernautMath.CHARGE_WINDUP_TICKS;
            this.chargeCooldown = currentPhase >= FerroJuggernautMath.PHASE_3 ? 110 : 145;
            this.getNavigation().stop();
            this.getLookControl().setLookAt(target, 35.0F, 35.0F);
            playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_CHARGE.get(), 0.98F, 0.95F);
        }
    }

    private void transitionToPhase(ServerLevel serverLevel, int newPhase) {
        setBossPhase(newPhase);
        this.phaseRoarAnimTicks = FerroJuggernautMath.PHASE_ROAR_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_PHASE_ROAR);
        playCalibratedSound(
                serverLevel,
                ModBossJuggernautV3.SOUND_JUGGERNAUT_OVERDRIVE.get(),
                1.05F,
                newPhase >= FerroJuggernautMath.PHASE_3 ? 1.08F : 0.90F
        );

        if (newPhase == FerroJuggernautMath.PHASE_2) {
            this.cannonCooldown = Math.min(this.cannonCooldown, 24);
            this.shieldCooldown = Math.min(this.shieldCooldown, 55);
            broadcastArenaOverlay(
                    serverLevel,
                    Component.translatable("message.latexcraft.v3_ferro_juggernaut.phase2")
                            .withStyle(ChatFormatting.GOLD, ChatFormatting.BOLD)
            );
        } else if (newPhase >= FerroJuggernautMath.PHASE_3) {
            this.bossEvent.setCreateWorldFog(true);
            this.overdriveCooldown = Math.min(this.overdriveCooldown, 26);
            this.stompCooldown = Math.min(this.stompCooldown, 36);
            broadcastArenaOverlay(
                    serverLevel,
                    Component.translatable("message.latexcraft.v3_ferro_juggernaut.phase3")
                            .withStyle(ChatFormatting.RED, ChatFormatting.BOLD)
            );
        }

        if (canEmitServerBurst() && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            for (int i = 0; i < 6; i++) {
                double ang = (Mth.TWO_PI * i) / 6.0;
                double px = this.getX() + Math.cos(ang) * 3.0;
                double pz = this.getZ() + Math.sin(ang) * 3.0;
                serverLevel.sendParticles(AMBER_REACTOR_DUST, px, this.getY() + 2.8, pz, 1, 0.20, 0.25, 0.20, 0.06);
                serverLevel.sendParticles(STEAM_VENT_DUST, px, this.getY() + 4.2, pz, 1, 0.22, 0.30, 0.22, 0.08);
            }
        }
    }

    // -------------------------------------------------------------------------
    // Phase 1 Ability A: Hydraulic Seismic Stomp (Expanding Shockwave Ring)
    // -------------------------------------------------------------------------

    private void beginHydraulicSeismicStomp(ServerLevel serverLevel) {
        this.stompOriginX = this.getX();
        this.stompOriginY = this.getY();
        this.stompOriginZ = this.getZ();
        this.stompWavesRemaining = FerroJuggernautMath.STOMP_RING_WAVES;
        this.stompWaveTimer = 0;
        this.stompAnimTicks = FerroJuggernautMath.STOMP_ANIM_TICKS;
        this.recoveryTicks = 16;
        serverLevel.broadcastEntityEvent(this, EVENT_STOMP);
        playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_STOMP.get(), 1.05F, 0.94F);
    }

    private void resolveStompRingWave(ServerLevel serverLevel, int waveIndex, int phase) {
        double ringRadius = FerroJuggernautMath.computeStompRingRadius(waveIndex);
        double halfThick = FerroJuggernautMath.STOMP_RING_HALF_THICKNESS;
        double outer = ringRadius + halfThick;

        AABB box = new AABB(
                this.stompOriginX - outer, this.stompOriginY - 1.5, this.stompOriginZ - outer,
                this.stompOriginX + outer, this.stompOriginY + 4.5, this.stompOriginZ + outer
        );
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - this.stompOriginX;
            double dz = victim.getZ() - this.stompOriginZ;
            double hDist = Math.hypot(dx, dz);
            if (!FerroJuggernautMath.isInShockwaveRing(hDist, ringRadius, halfThick)) {
                continue;
            }
            double dyAbove = victim.getY() - this.stompOriginY;
            float dmg = FerroJuggernautMath.computeStompDamage(phase, waveIndex, dyAbove);
            if (victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg)) {
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 1), this);
                double safeDist = Math.max(0.4, hDist);
                double kb = 0.85 - waveIndex * 0.12;
                Vec3 cur = victim.getDeltaMovement();
                victim.setDeltaMovement(
                        cur.x * 0.30 + (dx / safeDist) * kb,
                        Math.max(cur.y, 0.42),
                        cur.z * 0.30 + (dz / safeDist) * kb
                );
                victim.needsSync = true;
                if (victim instanceof ServerPlayer sp) {
                    sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                }
            }
        }

        if (serverLevel.hasNearbyAlivePlayer(this.stompOriginX, this.stompOriginY, this.stompOriginZ, 64.0)) {
            int points = 10;
            for (int i = 0; i < points; i++) {
                double ang = (Mth.TWO_PI * i) / points + waveIndex * 0.25;
                double px = this.stompOriginX + Math.cos(ang) * ringRadius;
                double pz = this.stompOriginZ + Math.sin(ang) * ringRadius;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? AMBER_REACTOR_DUST : FERRO_STEEL_DUST,
                        px, this.stompOriginY + 0.35, pz, 1, 0.18, 0.12, 0.18, 0.05
                );
            }
        }
    }

    // -------------------------------------------------------------------------
    // Phase 1 Ability B: Pilebunker Charge (Hydraulic Ram Surge)
    // -------------------------------------------------------------------------

    private void beginPilebunkerCharge(ServerLevel serverLevel) {
        this.chargeTicksRemaining = FerroJuggernautMath.CHARGE_DURATION_TICKS;
        this.chargeAnimTicks = FerroJuggernautMath.CHARGE_ANIM_TICKS;
        setPilebunkerCharging(true);
        serverLevel.broadcastEntityEvent(this, EVENT_CHARGE);
        playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_CHARGE.get(), 1.02F, 1.04F);
    }

    private void tickPilebunkerCharge(ServerLevel serverLevel, int phase) {
        double speed = FerroJuggernautMath.computeChargeSpeed(phase);
        Vec3 cur = this.getDeltaMovement();
        this.setDeltaMovement(this.chargeDirX * speed, cur.y, this.chargeDirZ * speed);
        float yaw = (float) (Mth.atan2(this.chargeDirZ, this.chargeDirX) * Mth.RAD_TO_DEG) - 90.0F;
        this.setYRot(yaw);
        this.yBodyRot = yaw;

        if ((this.chargeTicksRemaining % 3) == 0) {
            AABB box = this.getBoundingBox().inflate(3.4, 1.5, 3.4);
            List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);
            float dmg = FerroJuggernautMath.computeChargeDamage(phase);
            for (int i = 0, n = victims.size(); i < n; i++) {
                LivingEntity victim = victims.get(i);
                double dx = victim.getX() - this.getX();
                double dy = victim.getY() - this.getY();
                double dz = victim.getZ() - this.getZ();
                if (!FerroJuggernautMath.isInPilebunkerHitbox(dx, dy, dz, this.chargeDirX, this.chargeDirZ)) {
                    continue;
                }
                if (victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg)) {
                    ModEffectsV2.applyBlackGooCoating(victim, 120, 0);
                    Vec3 vCur = victim.getDeltaMovement();
                    victim.setDeltaMovement(
                            vCur.x * 0.2 + this.chargeDirX * 1.45,
                            Math.max(vCur.y, 0.48),
                            vCur.z * 0.2 + this.chargeDirZ * 1.45
                    );
                    victim.needsSync = true;
                    if (victim instanceof ServerPlayer sp) {
                        sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                    }
                    playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_STOMP.get(), 0.96F, 1.15F);
                }
            }
        }

        if ((this.chargeTicksRemaining % 4) == 0
                && canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            serverLevel.sendParticles(
                    MOLTEN_FORGE_DUST,
                    this.getX() + this.chargeDirX * 2.1,
                    this.getY() + 2.2,
                    this.getZ() + this.chargeDirZ * 2.1,
                    4, 0.45, 0.45, 0.45, 0.08
            );
            serverLevel.sendParticles(
                    STEAM_VENT_DUST,
                    this.getX() - this.chargeDirX * 1.4,
                    this.getY() + 4.4,
                    this.getZ() - this.chargeDirZ * 1.4,
                    3, 0.55, 0.35, 0.55, 0.06
            );
        }
    }

    // -------------------------------------------------------------------------
    // Phase 2 Ability A: Twin Pressurized Latex Cannon Volley
    // -------------------------------------------------------------------------

    private void beginTwinLatexCannonVolley(ServerLevel serverLevel) {
        this.cannonVolleysRemaining = FerroJuggernautMath.CANNON_VOLLEY_COUNT;
        this.cannonVolleyTimer = 0;
        this.cannonAnimTicks = FerroJuggernautMath.CANNON_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_CANNON);
    }

    private void fireTwinCannonBurst(ServerLevel serverLevel, int volleyIdx, int phase) {
        int idx = Math.floorMod(volleyIdx, FerroJuggernautMath.CANNON_VOLLEY_COUNT);
        LivingEntity target = this.getTarget();
        if (target != null && target.isAlive()) {
            this.cannonAnchorX = target.getX();
            this.cannonAnchorY = target.getY();
            this.cannonAnchorZ = target.getZ();
        }

        playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_CANNON.get(), 0.98F, 0.94F + idx * 0.08F);

        // Twin shoulder cannons detonate pressurized molten-latex shells at staggered left/right offsets
        resolveCannonImpact(
                serverLevel,
                this.cannonAnchorX + FerroJuggernautMath.CANNON_LEFT_OFFSET_X[idx],
                this.cannonAnchorY,
                this.cannonAnchorZ + FerroJuggernautMath.CANNON_LEFT_OFFSET_Z[idx],
                phase
        );
        resolveCannonImpact(
                serverLevel,
                this.cannonAnchorX + FerroJuggernautMath.CANNON_RIGHT_OFFSET_X[idx],
                this.cannonAnchorY,
                this.cannonAnchorZ + FerroJuggernautMath.CANNON_RIGHT_OFFSET_Z[idx],
                phase
        );
    }

    private void resolveCannonImpact(ServerLevel serverLevel, double ix, double iy, double iz, int phase) {
        int bx = Mth.floor(ix);
        int by = Mth.floor(iy);
        int bz = Mth.floor(iz);
        // Chunk-load & world-bounds guard (zero unloaded-chunk stalls)
        if (!serverLevel.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return;
        }
        this.scratchPos.set(bx, by, bz);
        if (!serverLevel.isInWorldBounds(this.scratchPos)
                || !serverLevel.getWorldBorder().isWithinBounds(this.scratchPos)
                || !serverLevel.isLoaded(this.scratchPos)) {
            return;
        }

        double splashR = FerroJuggernautMath.CANNON_SPLASH_RADIUS;
        AABB impactBox = new AABB(
                ix - splashR, iy - 1.8, iz - splashR,
                ix + splashR, iy + 3.2, iz + splashR
        );
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, impactBox, this.validTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - ix;
            double dz = victim.getZ() - iz;
            double dist = Math.hypot(dx, dz);
            float dmg = FerroJuggernautMath.computeCannonSplashDamage(dist, phase);
            if (dmg > 0.0F && victim.hurtServer(serverLevel, this.damageSources().indirectMagic(this, this), dmg)) {
                ModEffectsV2.applyBlackGooCoating(victim, 160, 1);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 70, 1), this);
                double safeDist = Math.max(0.4, dist);
                Vec3 cur = victim.getDeltaMovement();
                victim.setDeltaMovement(
                        cur.x * 0.35 + (dx / safeDist) * 0.72,
                        Math.max(cur.y, 0.30),
                        cur.z * 0.35 + (dz / safeDist) * 0.72
                );
                victim.needsSync = true;
                if (victim instanceof ServerPlayer sp) {
                    sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                }
            }
        }

        if (serverLevel.hasNearbyAlivePlayer(ix, iy, iz, 64.0)) {
            serverLevel.sendParticles(PRESSURIZED_LATEX_DUST, ix, iy + 0.5, iz, 4, 0.85, 0.35, 0.85, 0.08);
            serverLevel.sendParticles(AMBER_REACTOR_DUST, ix, iy + 0.7, iz, 2, 0.55, 0.25, 0.55, 0.06);
        }
    }

    // -------------------------------------------------------------------------
    // Phase 2 Ability B: Industrial Shielding Stance
    // -------------------------------------------------------------------------

    private void tickIndustrialShieldingStance(ServerLevel serverLevel) {
        Vec3 cur = this.getDeltaMovement();
        this.setDeltaMovement(cur.x * 0.35, cur.y, cur.z * 0.35);

        if ((this.shieldTicksRemaining % 8) == 0
                && canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            double ang = this.shieldTicksRemaining * 0.45;
            double r = 2.6;
            serverLevel.sendParticles(
                    FERRO_STEEL_DUST,
                    this.getX() + Math.cos(ang) * r, this.getY() + 2.4, this.getZ() + Math.sin(ang) * r,
                    3, 0.25, 0.40, 0.25, 0.03
            );
            serverLevel.sendParticles(
                    AMBER_REACTOR_DUST,
                    this.getX() - Math.cos(ang) * r, this.getY() + 2.8, this.getZ() - Math.sin(ang) * r,
                    2, 0.20, 0.30, 0.20, 0.04
            );
        }
    }

    // -------------------------------------------------------------------------
    // Phase 3 Ability: Reactor Overdrive Steam-Vent Fury
    // -------------------------------------------------------------------------

    private void beginReactorOverdriveFury(ServerLevel serverLevel) {
        this.overdriveTicksRemaining = FerroJuggernautMath.OVERDRIVE_DURATION_TICKS;
        this.overdriveBaseAngle = Math.toRadians(this.getYRot());
        this.overdriveAnimTicks = FerroJuggernautMath.OVERDRIVE_ANIM_TICKS;
        setOverdriveVenting(true);
        serverLevel.broadcastEntityEvent(this, EVENT_OVERDRIVE);
        playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_OVERDRIVE.get(), 1.05F, 1.05F);
    }

    private void tickReactorOverdriveFury(ServerLevel serverLevel) {
        Vec3 cur = this.getDeltaMovement();
        this.setDeltaMovement(cur.x * 0.40, cur.y, cur.z * 0.40);

        if ((this.overdriveTicksRemaining % FerroJuggernautMath.OVERDRIVE_VENT_INTERVAL_TICKS) == 0) {
            this.overdriveBaseAngle += 0.34;
            double radius = FerroJuggernautMath.OVERDRIVE_VENT_RADIUS;
            AABB box = this.getBoundingBox().inflate(radius, 4.0, radius);
            List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);

            for (int i = 0, n = victims.size(); i < n; i++) {
                LivingEntity victim = victims.get(i);
                double dx = victim.getX() - this.getX();
                double dz = victim.getZ() - this.getZ();
                if (!FerroJuggernautMath.isInSteamVentJet(
                        dx, dz, this.overdriveBaseAngle, FerroJuggernautMath.OVERDRIVE_JET_COUNT, radius)) {
                    continue;
                }
                double dist = Math.hypot(dx, dz);
                float dmg = FerroJuggernautMath.computeOverdriveVentDamage(dist);
                if (dmg > 0.0F && victim.hurtServer(serverLevel, this.damageSources().inFire(), dmg)) {
                    victim.igniteForSeconds(3.0F);
                    ModEffectsV2.applyBlackGooCoating(victim, 120, 1);
                    double safeDist = Math.max(0.4, dist);
                    Vec3 vCur = victim.getDeltaMovement();
                    victim.setDeltaMovement(
                            vCur.x * 0.30 + (dx / safeDist) * 0.92,
                            Math.max(vCur.y, 0.34),
                            vCur.z * 0.30 + (dz / safeDist) * 0.92
                    );
                    victim.needsSync = true;
                    if (victim instanceof ServerPlayer sp) {
                        sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                    }
                }
            }

            if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
                int jets = FerroJuggernautMath.OVERDRIVE_JET_COUNT;
                for (int j = 0; j < jets; j++) {
                    double ang = this.overdriveBaseAngle + (Mth.TWO_PI * j) / jets;
                    double midR = 5.4;
                    double farR = 9.4;
                    serverLevel.sendParticles(
                            STEAM_VENT_DUST,
                            this.getX() + Math.cos(ang) * midR, this.getY() + 2.4, this.getZ() + Math.sin(ang) * midR,
                            1, 0.32, 0.28, 0.32, 0.08
                    );
                    serverLevel.sendParticles(
                            MOLTEN_FORGE_DUST,
                            this.getX() + Math.cos(ang) * farR, this.getY() + 1.8, this.getZ() + Math.sin(ang) * farR,
                            1, 0.25, 0.22, 0.25, 0.06
                    );
                }
            }
        }
    }

    private void spawnClientAmbientParticles() {
        int phase = getBossPhase();
        int interval = isOverdriveVenting() ? 2 : (phase >= FerroJuggernautMath.PHASE_3 ? 3 : 6);
        if ((this.tickCount % interval) != 0) {
            return;
        }
        // Shoulder steam-turbine exhaust plumes
        double yawRad = Math.toRadians(this.yBodyRot);
        double sideX = Math.cos(yawRad) * 1.15;
        double sideZ = Math.sin(yawRad) * 1.15;
        int side = ((this.tickCount / interval) & 1) == 0 ? 1 : -1;
        this.level().addParticle(
                phase >= FerroJuggernautMath.PHASE_3 ? ParticleTypes.FLAME : ParticleTypes.CAMPFIRE_COSY_SMOKE,
                this.getX() + sideX * side,
                this.getY() + 5.35,
                this.getZ() + sideZ * side,
                0.0, 0.06, 0.0
        );
        if (phase >= FerroJuggernautMath.PHASE_2) {
            this.level().addParticle(
                    AMBER_REACTOR_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 1.8,
                    this.getY() + 2.8 + this.random.nextDouble() * 1.2,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 1.8,
                    0.0, 0.03, 0.0
            );
        }
    }

    private void playCalibratedSound(ServerLevel level, SoundEvent sound, float volume, float pitch) {
        float safeVol = LatexSoundThrottle.clampBossVolume(volume);
        level.playSound(null, this.blockPosition(), sound, SoundSource.HOSTILE, safeVol, pitch);
    }

    private void broadcastArenaOverlay(ServerLevel serverLevel, Component message) {
        double maxDistSq = 72.0 * 72.0;
        List<ServerPlayer> players = serverLevel.players();
        for (int i = 0, n = players.size(); i < n; i++) {
            ServerPlayer p = players.get(i);
            if (p.distanceToSqr(this) <= maxDistSq) {
                p.sendOverlayMessage(message);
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
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 120, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 40, 0), this);
            if (getBossPhase() >= FerroJuggernautMath.PHASE_3) {
                living.igniteForSeconds(2.5F);
            }
            playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_STOMP.get(), 0.88F, 1.12F);
        }
        return hurt;
    }

    // -------------------------------------------------------------------------
    // Boss Bar Lifecycle, Arena Unseal on Defeat, Persistence & Immunities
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
        this.bossEvent.setName(formatBossBarName(this.getDisplayName()));
    }

    @Override
    public void die(DamageSource damageSource) {
        super.die(damageSource);
        this.pendingStompTicks = 0;
        this.stompWavesRemaining = 0;
        this.pendingChargeTicks = 0;
        this.chargeTicksRemaining = 0;
        this.pendingCannonTicks = 0;
        this.cannonVolleysRemaining = 0;
        this.shieldTicksRemaining = 0;
        this.pendingOverdriveTicks = 0;
        this.overdriveTicksRemaining = 0;
        setShieldingStance(false);
        setPilebunkerCharging(false);
        setOverdriveVenting(false);
        setWindupProgress(0.0F);

        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            unsealTitanFoundryArena(serverLevel);
            playCalibratedSound(serverLevel, ModBossJuggernautV3.SOUND_JUGGERNAUT_DEATH.get(), 1.05F, 0.96F);
            if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
                serverLevel.sendParticles(AMBER_REACTOR_DUST, this.getX(), this.getY() + 2.8, this.getZ(), 8, 1.6, 1.5, 1.6, 0.10);
                serverLevel.sendParticles(STEAM_VENT_DUST, this.getX(), this.getY() + 3.6, this.getZ(), 8, 1.8, 1.6, 1.8, 0.10);
            }
        }
    }

    /**
     * Unseals every {@link ArenaSealedTrimBlock} around the Titan Foundry Citadel Arena upon defeat
     * (centered on recorded summon console origin or boss defeat position fallback).
     */
    private void unsealTitanFoundryArena(ServerLevel serverLevel) {
        int cx = this.hasArenaOrigin ? this.arenaOriginX : this.getBlockX();
        int cy = this.hasArenaOrigin ? this.arenaOriginY : this.getBlockY();
        int cz = this.hasArenaOrigin ? this.arenaOriginZ : this.getBlockZ();
        if (!serverLevel.hasChunk(SectionPos.blockToSectionCoord(cx), SectionPos.blockToSectionCoord(cz))) {
            return;
        }
        int r = FerroJuggernautMath.ARENA_UNSEAL_HORIZONTAL_RADIUS;
        int minY = FerroJuggernautMath.clampArenaBoxY(
                cy - FerroJuggernautMath.ARENA_UNSEAL_DOWN, serverLevel.getMinY(), serverLevel.getMaxY());
        int maxY = FerroJuggernautMath.clampArenaBoxY(
                cy + FerroJuggernautMath.ARENA_UNSEAL_UP, serverLevel.getMinY(), serverLevel.getMaxY());
        BlockPos cornerA = new BlockPos(cx - r, minY, cz - r);
        BlockPos cornerB = new BlockPos(cx + r, maxY, cz + r);
        int unsealed = ArenaSealedTrimBlock.unsealArenaBox(serverLevel, cornerA, cornerB);
        if (unsealed > 0) {
            broadcastArenaOverlay(
                    serverLevel,
                    Component.translatable("message.latexcraft.v3_ferro_juggernaut.arena_unsealed")
                            .withStyle(ChatFormatting.GREEN, ChatFormatting.BOLD)
            );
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
        output.putInt(TAG_PHASE, getBossPhase());
        output.putInt(TAG_STOMP_CD, Math.max(0, this.stompCooldown));
        output.putInt(TAG_CHARGE_CD, Math.max(0, this.chargeCooldown));
        output.putInt(TAG_CANNON_CD, Math.max(0, this.cannonCooldown));
        output.putInt(TAG_SHIELD_CD, Math.max(0, this.shieldCooldown));
        output.putInt(TAG_OVERDRIVE_CD, Math.max(0, this.overdriveCooldown));
        output.putInt(TAG_HAS_ARENA_ORIGIN, this.hasArenaOrigin ? 1 : 0);
        if (this.hasArenaOrigin) {
            output.putInt(TAG_ARENA_X, this.arenaOriginX);
            output.putInt(TAG_ARENA_Y, this.arenaOriginY);
            output.putInt(TAG_ARENA_Z, this.arenaOriginZ);
        }
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        int savedPhase = Math.clamp(
                input.getIntOr(TAG_PHASE, FerroJuggernautMath.PHASE_1),
                FerroJuggernautMath.PHASE_1,
                FerroJuggernautMath.PHASE_3
        );
        setBossPhase(savedPhase);
        this.bossEvent.setCreateWorldFog(savedPhase >= FerroJuggernautMath.PHASE_3);
        this.stompCooldown = Math.clamp(input.getIntOr(TAG_STOMP_CD, 48), 0, 300);
        this.chargeCooldown = Math.clamp(input.getIntOr(TAG_CHARGE_CD, 88), 0, 300);
        this.cannonCooldown = Math.clamp(input.getIntOr(TAG_CANNON_CD, 72), 0, 300);
        this.shieldCooldown = Math.clamp(input.getIntOr(TAG_SHIELD_CD, 140), 0, 360);
        this.overdriveCooldown = Math.clamp(input.getIntOr(TAG_OVERDRIVE_CD, 100), 0, 360);
        this.hasArenaOrigin = input.getIntOr(TAG_HAS_ARENA_ORIGIN, 0) != 0;
        if (this.hasArenaOrigin) {
            this.arenaOriginX = input.getIntOr(TAG_ARENA_X, 0);
            this.arenaOriginY = input.getIntOr(TAG_ARENA_Y, 64);
            this.arenaOriginZ = input.getIntOr(TAG_ARENA_Z, 0);
        }

        this.pendingStompTicks = 0;
        this.stompWavesRemaining = 0;
        this.pendingChargeTicks = 0;
        this.chargeTicksRemaining = 0;
        this.pendingCannonTicks = 0;
        this.cannonVolleysRemaining = 0;
        this.shieldTicksRemaining = 0;
        this.pendingOverdriveTicks = 0;
        this.overdriveTicksRemaining = 0;
        setShieldingStance(false);
        setPilebunkerCharging(false);
        setOverdriveVenting(false);
        setWindupProgress(0.0F);

        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(FerroJuggernautMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
        if (this.hasCustomName()) {
            this.bossEvent.setName(formatBossBarName(this.getDisplayName()));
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

    // -------------------------------------------------------------------------
    // Calibrated Non-Spammy Boss Audio (LatexSoundThrottle + <= 0.85F Volume)
    // -------------------------------------------------------------------------

    @Override
    protected SoundEvent getAmbientSound() {
        return ModBossJuggernautV3.SOUND_JUGGERNAUT_IDLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 320;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModBossJuggernautV3.SOUND_JUGGERNAUT_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModBossJuggernautV3.SOUND_JUGGERNAUT_DEATH.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.85F;
    }
}
