package com.latexcraft.v3.boss.leviathan;

import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.blocks.structure.ArenaSealedTrimBlock;
import com.latexcraft.v3.fluid.ModMoltenFluidV3;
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
import net.minecraft.tags.FluidTags;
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
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;

/**
 * Giant Boss #1: <b>The Obsidian Latex Leviathan</b> ({@code latexcraft:v3_obsidian_leviathan}).
 *
 * <p>Colossal volcanic molten-black-latex serpentine boss ({@code 920 HP}, {@code 16} armor,
 * {@code 8} armor toughness, {@code 3.2x} scale, fire &amp; molten-black-latex immune, custom
 * crimson-obsidian {@link ServerBossEvent} bar) inhabiting the Caldera Mega-Crucible arena:
 * <ul>
 *   <li><b>Phase 1 (&gt; 65% HP):</b> Telegraphed Molten Geyser Slam + Magma Coil Sweep.</li>
 *   <li><b>Phase 2 (&lt;= 65% HP):</b> Telegraphed Pressurized Molten-Latex Breath Wave +
 *       dual-wave Obsidian Shard Ring.</li>
 *   <li><b>Phase 3 (&lt;= 30% HP):</b> Caldera Eruption Fury (5 staggered volcanic plume waves +
 *       accelerated cadence) &amp; automatic {@link ArenaSealedTrimBlock#unsealArenaBox} on defeat.</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe (zero client imports), zero-GC hot path, and throttled audio
 * via {@link LatexSoundThrottle}. Never registered in wild biome spawns.
 */
public class ObsidianLatexLeviathanEntity extends Monster {

    public static final String ENTITY_ID = ObsidianLeviathanIds.ENTITY_ID;

    private static final byte EVENT_GEYSER_SLAM = 4;
    private static final byte EVENT_COIL_SWEEP = 60;
    private static final byte EVENT_BREATH_WAVE = 61;
    private static final byte EVENT_SHARD_RING = 62;
    private static final byte EVENT_CALDERA_ERUPTION = 63;
    private static final byte EVENT_PHASE_ROAR = 64;

    private static final String TAG_PHASE = "LeviathanPhase";
    private static final String TAG_GEYSER_CD = "LeviathanGeyserCd";
    private static final String TAG_COIL_CD = "LeviathanCoilCd";
    private static final String TAG_BREATH_CD = "LeviathanBreathCd";
    private static final String TAG_SHARD_CD = "LeviathanShardCd";
    private static final String TAG_ERUPTION_CD = "LeviathanEruptionCd";
    private static final String TAG_HAS_ARENA_ANCHOR = "LeviathanHasArena";
    private static final String TAG_ARENA_X = "LeviathanArenaX";
    private static final String TAG_ARENA_Y = "LeviathanArenaY";
    private static final String TAG_ARENA_Z = "LeviathanArenaZ";

    // Preallocated Bliss-safe static particle options (zero per-tick heap allocations)
    private static final DustParticleOptions OBSIDIAN_LATEX_DUST =
            new DustParticleOptions(ObsidianLeviathanMath.OBSIDIAN_LATEX_RGB, 1.40F);
    private static final DustParticleOptions CRIMSON_MAGMA_DUST =
            new DustParticleOptions(ObsidianLeviathanMath.CRIMSON_MAGMA_RGB, 1.35F);
    private static final DustParticleOptions MOLTEN_EMBER_DUST =
            new DustParticleOptions(ObsidianLeviathanMath.MOLTEN_EMBER_RGB, 1.18F);
    private static final DustParticleOptions VOLCANIC_ASH_DUST =
            new DustParticleOptions(ObsidianLeviathanMath.VOLCANIC_ASH_RGB, 1.25F);

    private static final EntityDataAccessor<Integer> DATA_PHASE =
            SynchedEntityData.defineId(ObsidianLatexLeviathanEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ATTACK_STATE =
            SynchedEntityData.defineId(ObsidianLatexLeviathanEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Float> DATA_WINDUP_PROGRESS =
            SynchedEntityData.defineId(ObsidianLatexLeviathanEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_BREATH_ACTIVE =
            SynchedEntityData.defineId(ObsidianLatexLeviathanEntity.class, EntityDataSerializers.BOOLEAN);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> validTargetPredicate = this::isValidHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(4);
    private final BlockPos.MutableBlockPos scratchPlumePos = new BlockPos.MutableBlockPos();

    private int geyserCooldown = 55;
    private int coilCooldown = 42;
    private int breathCooldown = 85;
    private int shardCooldown = 95;
    private int eruptionCooldown = 70;
    private int recoveryTicks = 0;

    private int pendingAttackState = ObsidianLeviathanMath.ATTACK_IDLE;
    private int pendingWindupTicks = 0;
    private int pendingWindupDuration = 1;

    private int breathTicksRemaining = 0;
    private int shardWaveTwoDelay = 0;
    private int eruptionWavesRemaining = 0;
    private int eruptionWaveTimer = 0;

    // Scalar anchor for Caldera Eruption Fury (zero Vec3 allocations)
    private double eruptionAnchorX;
    private double eruptionAnchorY;
    private double eruptionAnchorZ;

    // Arena anchor recorded by LeviathanSummonAltarBlock for deterministic ArenaSealedTrimBlock unseal
    private boolean hasArenaAnchor;
    private int arenaAnchorX;
    private int arenaAnchorY;
    private int arenaAnchorZ;

    // Client + server animation timers driven by 1-byte entity events
    private int geyserAnimTicks;
    private int coilAnimTicks;
    private int breathAnimTicks;
    private int shardAnimTicks;
    private int eruptionAnimTicks;
    private int roarAnimTicks;

    private float lastSyncedBossProgress = -1.0F;
    private int lastBurstTick = -10;

    public ObsidianLatexLeviathanEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = ObsidianLeviathanMath.XP_REWARD;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                buildBossBarTitle(ObsidianLeviathanMath.PHASE_1_MOLTEN_COIL),
                BossEvent.BossBarColor.RED,
                BossEvent.BossBarOverlay.NOTCHED_12
        );
        this.bossEvent.setDarkenScreen(false);
        this.bossEvent.setCreateWorldFog(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, ObsidianLeviathanMath.MAX_HEALTH)
                .add(Attributes.ARMOR, ObsidianLeviathanMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ObsidianLeviathanMath.ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, ObsidianLeviathanMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, ObsidianLeviathanMath.ATTACK_DAMAGE)
                .add(Attributes.ATTACK_KNOCKBACK, 2.2)
                .add(Attributes.MOVEMENT_SPEED, ObsidianLeviathanMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, ObsidianLeviathanMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, ObsidianLeviathanMath.STEP_HEIGHT)
                .add(Attributes.SCALE, ObsidianLeviathanMath.ENTITY_SCALE);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE, ObsidianLeviathanMath.PHASE_1_MOLTEN_COIL);
        builder.define(DATA_ATTACK_STATE, ObsidianLeviathanMath.ATTACK_IDLE);
        builder.define(DATA_WINDUP_PROGRESS, 0.0F);
        builder.define(DATA_BREATH_ACTIVE, Boolean.FALSE);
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

    // -------------------------------------------------------------------------
    // Arena Anchor Wiring (Caldera Mega-Crucible Unsealing)
    // -------------------------------------------------------------------------

    /** Records the summoning altar's block position so defeat unseals the exact Caldera Arena perimeter. */
    public void setArenaAnchor(BlockPos pos) {
        if (pos == null) {
            return;
        }
        this.hasArenaAnchor = true;
        this.arenaAnchorX = pos.getX();
        this.arenaAnchorY = pos.getY();
        this.arenaAnchorZ = pos.getZ();
    }

    public boolean hasArenaAnchor() {
        return this.hasArenaAnchor;
    }

    public BlockPos getArenaAnchorOrCurrentPos() {
        if (this.hasArenaAnchor) {
            return new BlockPos(this.arenaAnchorX, this.arenaAnchorY, this.arenaAnchorZ);
        }
        return this.blockPosition();
    }

    // -------------------------------------------------------------------------
    // Change-Guarded Synced State & Client Animation Accessors
    // -------------------------------------------------------------------------

    public int getBossPhase() {
        return Math.clamp(
                this.entityData.get(DATA_PHASE),
                ObsidianLeviathanMath.PHASE_1_MOLTEN_COIL,
                ObsidianLeviathanMath.PHASE_3_CALDERA_FURY
        );
    }

    private void setBossPhase(int phase) {
        int clamped = Math.clamp(
                phase,
                ObsidianLeviathanMath.PHASE_1_MOLTEN_COIL,
                ObsidianLeviathanMath.PHASE_3_CALDERA_FURY
        );
        if (this.entityData.get(DATA_PHASE) != clamped) {
            this.entityData.set(DATA_PHASE, clamped);
        }
    }

    public int getAttackState() {
        return this.entityData.get(DATA_ATTACK_STATE);
    }

    private void setAttackState(int state) {
        if (this.entityData.get(DATA_ATTACK_STATE) != state) {
            this.entityData.set(DATA_ATTACK_STATE, state);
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

    public boolean isBreathActive() {
        return this.entityData.get(DATA_BREATH_ACTIVE);
    }

    private void setBreathActive(boolean active) {
        if (this.entityData.get(DATA_BREATH_ACTIVE) != active) {
            this.entityData.set(DATA_BREATH_ACTIVE, active);
        }
    }

    public float getGeyserSlamProgress(float partialTick) {
        return animProgress(this.geyserAnimTicks, ObsidianLeviathanMath.GEYSER_ANIM_TICKS, partialTick);
    }

    public float getCoilSweepProgress(float partialTick) {
        return animProgress(this.coilAnimTicks, ObsidianLeviathanMath.COIL_ANIM_TICKS, partialTick);
    }

    public float getBreathWaveProgress(float partialTick) {
        return animProgress(this.breathAnimTicks, ObsidianLeviathanMath.BREATH_ANIM_TICKS, partialTick);
    }

    public float getShardRingProgress(float partialTick) {
        return animProgress(this.shardAnimTicks, ObsidianLeviathanMath.SHARD_ANIM_TICKS, partialTick);
    }

    public float getEruptionProgress(float partialTick) {
        return animProgress(this.eruptionAnimTicks, ObsidianLeviathanMath.ERUPTION_ANIM_TICKS, partialTick);
    }

    public float getRoarProgress(float partialTick) {
        return animProgress(this.roarAnimTicks, ObsidianLeviathanMath.ROAR_ANIM_TICKS, partialTick);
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
        switch (id) {
            case EVENT_GEYSER_SLAM -> this.geyserAnimTicks = ObsidianLeviathanMath.GEYSER_ANIM_TICKS;
            case EVENT_COIL_SWEEP -> this.coilAnimTicks = ObsidianLeviathanMath.COIL_ANIM_TICKS;
            case EVENT_BREATH_WAVE -> this.breathAnimTicks = ObsidianLeviathanMath.BREATH_ANIM_TICKS;
            case EVENT_SHARD_RING -> this.shardAnimTicks = ObsidianLeviathanMath.SHARD_ANIM_TICKS;
            case EVENT_CALDERA_ERUPTION -> this.eruptionAnimTicks = ObsidianLeviathanMath.ERUPTION_ANIM_TICKS;
            case EVENT_PHASE_ROAR -> this.roarAnimTicks = ObsidianLeviathanMath.ROAR_ANIM_TICKS;
            default -> super.handleEntityEvent(id);
        }
    }

    // -------------------------------------------------------------------------
    // Main Tick & 3-Phase Volcanic Combat Choreography (Zero-GC Hot Path)
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.geyserAnimTicks > 0) {
            this.geyserAnimTicks--;
        }
        if (this.coilAnimTicks > 0) {
            this.coilAnimTicks--;
        }
        if (this.breathAnimTicks > 0) {
            this.breathAnimTicks--;
        }
        if (this.shardAnimTicks > 0) {
            this.shardAnimTicks--;
        }
        if (this.eruptionAnimTicks > 0) {
            this.eruptionAnimTicks--;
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

        float hpFrac = ObsidianLeviathanMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);
        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(serverLevel);
        }

        // Check monotonic phase progression (Phase 1 -> Phase 2 <= 65% -> Phase 3 <= 30%)
        int targetPhase = ObsidianLeviathanMath.resolvePhase(hpFrac);
        int currentPhase = getBossPhase();
        if (targetPhase > currentPhase) {
            transitionToPhase(serverLevel, targetPhase);
            currentPhase = targetPhase;
        }

        if (this.geyserCooldown > 0) {
            this.geyserCooldown--;
        }
        if (this.coilCooldown > 0) {
            this.coilCooldown--;
        }
        if (this.breathCooldown > 0) {
            this.breathCooldown--;
        }
        if (this.shardCooldown > 0) {
            this.shardCooldown--;
        }
        if (this.eruptionCooldown > 0) {
            this.eruptionCooldown--;
        }
        if (this.recoveryTicks > 0) {
            this.recoveryTicks--;
        }

        // Delayed outer wave of Obsidian Shard Ring
        if (this.shardWaveTwoDelay > 0) {
            this.shardWaveTwoDelay--;
            if (this.shardWaveTwoDelay == 0) {
                executeObsidianShardWave(serverLevel, ObsidianLeviathanMath.SHARD_OUTER_RING_RADIUS, currentPhase);
            }
        }

        // Staggered Phase-3 Caldera Eruption Fury waves
        if (this.eruptionWavesRemaining > 0) {
            if (this.eruptionWaveTimer <= 0) {
                int waveIdx = ObsidianLeviathanMath.ERUPTION_WAVE_COUNT - this.eruptionWavesRemaining;
                executeCalderaEruptionWave(serverLevel, waveIdx);
                this.eruptionWavesRemaining--;
                this.eruptionWaveTimer = ObsidianLeviathanMath.ERUPTION_WAVE_INTERVAL_TICKS;
                if (this.eruptionWavesRemaining == 0) {
                    setAttackState(ObsidianLeviathanMath.ATTACK_IDLE);
                    this.recoveryTicks = 18;
                }
            } else {
                this.eruptionWaveTimer--;
            }
        }

        // Active Pressurized Molten-Latex Breath Wave channel
        if (this.breathTicksRemaining > 0) {
            this.breathTicksRemaining--;
            tickPressurizedBreathWave(serverLevel, currentPhase);
            if (this.breathTicksRemaining == 0) {
                setBreathActive(false);
                setAttackState(ObsidianLeviathanMath.ATTACK_IDLE);
                this.recoveryTicks = 18;
            }
            return;
        }

        // Resolve telegraphed windup for pending attack
        if (this.pendingWindupTicks > 0) {
            this.pendingWindupTicks--;
            float progress = 1.0F - (this.pendingWindupTicks / (float) Math.max(1, this.pendingWindupDuration));
            setWindupProgress(progress);
            emitTelegraphParticles(serverLevel, this.pendingAttackState);
            LivingEntity lookTarget = this.getTarget();
            if (lookTarget != null && lookTarget.isAlive()) {
                this.getLookControl().setLookAt(lookTarget, 30.0F, 30.0F);
            }
            if (this.pendingWindupTicks == 0) {
                int attackToFire = this.pendingAttackState;
                this.pendingAttackState = ObsidianLeviathanMath.ATTACK_IDLE;
                setWindupProgress(0.0F);
                fireTelegraphedAttack(serverLevel, attackToFire, currentPhase);
            }
            return;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive() || this.recoveryTicks > 0) {
            setWindupProgress(0.0F);
            if (this.eruptionWavesRemaining == 0) {
                setAttackState(ObsidianLeviathanMath.ATTACK_IDLE);
            }
            return;
        }

        double distSq = this.distanceToSqr(target);

        // Phase 3 Signature: Caldera Eruption Fury (mid-to-long range volcanic barrage)
        if (currentPhase >= ObsidianLeviathanMath.PHASE_3_CALDERA_FURY
                && this.eruptionCooldown <= 0
                && this.eruptionWavesRemaining == 0
                && distSq <= 784.0) {
            this.eruptionAnchorX = target.getX();
            this.eruptionAnchorY = target.getY();
            this.eruptionAnchorZ = target.getZ();
            this.eruptionCooldown = 165;
            beginTelegraph(serverLevel, ObsidianLeviathanMath.ATTACK_CALDERA_ERUPTION,
                    ObsidianLeviathanMath.ERUPTION_WINDUP_TICKS,
                    ModObsidianLeviathanV3.SOUND_ROAR.get(), 0.96F, 0.78F);
            return;
        }

        // Phase 2+ Signature A: Pressurized Molten-Latex Breath Wave (mid-to-long cone)
        if (currentPhase >= ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH
                && this.breathCooldown <= 0
                && distSq >= 16.0
                && distSq <= ObsidianLeviathanMath.BREATH_RANGE * ObsidianLeviathanMath.BREATH_RANGE) {
            this.breathCooldown = currentPhase >= ObsidianLeviathanMath.PHASE_3_CALDERA_FURY ? 120 : 155;
            beginTelegraph(serverLevel, ObsidianLeviathanMath.ATTACK_BREATH_WAVE,
                    ObsidianLeviathanMath.BREATH_WINDUP_TICKS,
                    ModObsidianLeviathanV3.SOUND_ROAR.get(), 0.92F, 1.08F);
            return;
        }

        // Phase 2+ Signature B: Obsidian Shard Ring (area denial double shockwave ring)
        if (currentPhase >= ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH
                && this.shardCooldown <= 0
                && distSq <= 225.0) {
            this.shardCooldown = currentPhase >= ObsidianLeviathanMath.PHASE_3_CALDERA_FURY ? 115 : 145;
            beginTelegraph(serverLevel, ObsidianLeviathanMath.ATTACK_SHARD_RING,
                    ObsidianLeviathanMath.SHARD_WINDUP_TICKS,
                    ModObsidianLeviathanV3.SOUND_ROAR.get(), 0.90F, 1.16F);
            return;
        }

        // Phase 1+ Signature A: Molten Geyser Slam (seismic slam + radiating magma geysers)
        if (this.geyserCooldown <= 0 && distSq <= 169.0) {
            this.geyserCooldown = currentPhase >= ObsidianLeviathanMath.PHASE_3_CALDERA_FURY ? 72
                    : (currentPhase >= ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH ? 88 : 108);
            beginTelegraph(serverLevel, ObsidianLeviathanMath.ATTACK_GEYSER_SLAM,
                    ObsidianLeviathanMath.GEYSER_WINDUP_TICKS,
                    ModObsidianLeviathanV3.SOUND_ROAR.get(), 0.88F, 0.90F);
            return;
        }

        // Phase 1+ Signature B: Magma Coil Sweep (wide 210-degree volcanic body/tail sweep)
        if (this.coilCooldown <= 0
                && distSq <= ObsidianLeviathanMath.COIL_SWEEP_RANGE * ObsidianLeviathanMath.COIL_SWEEP_RANGE) {
            this.coilCooldown = currentPhase >= ObsidianLeviathanMath.PHASE_3_CALDERA_FURY ? 56
                    : (currentPhase >= ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH ? 68 : 82);
            beginTelegraph(serverLevel, ObsidianLeviathanMath.ATTACK_COIL_SWEEP,
                    ObsidianLeviathanMath.COIL_WINDUP_TICKS,
                    ModObsidianLeviathanV3.SOUND_ROAR.get(), 0.85F, 1.02F);
        }
    }

    private void beginTelegraph(
            ServerLevel serverLevel,
            int attackState,
            int windupTicks,
            SoundEvent telegraphSound,
            float volume,
            float pitch
    ) {
        this.pendingAttackState = attackState;
        this.pendingWindupTicks = windupTicks;
        this.pendingWindupDuration = windupTicks;
        setAttackState(attackState);
        setWindupProgress(0.05F);
        playThrottledBossSound(serverLevel, telegraphSound, volume, pitch);
    }

    private void fireTelegraphedAttack(ServerLevel serverLevel, int attackState, int phase) {
        switch (attackState) {
            case ObsidianLeviathanMath.ATTACK_GEYSER_SLAM -> executeMoltenGeyserSlam(serverLevel, phase);
            case ObsidianLeviathanMath.ATTACK_COIL_SWEEP -> executeMagmaCoilSweep(serverLevel, phase);
            case ObsidianLeviathanMath.ATTACK_BREATH_WAVE -> beginPressurizedBreathWave(serverLevel);
            case ObsidianLeviathanMath.ATTACK_SHARD_RING -> executeObsidianShardRing(serverLevel, phase);
            case ObsidianLeviathanMath.ATTACK_CALDERA_ERUPTION -> beginCalderaEruptionFury(serverLevel);
            default -> setAttackState(ObsidianLeviathanMath.ATTACK_IDLE);
        }
    }

    private void transitionToPhase(ServerLevel serverLevel, int newPhase) {
        setBossPhase(newPhase);
        this.bossEvent.setName(buildBossBarTitle(newPhase));
        this.bossEvent.setCreateWorldFog(newPhase >= ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH);
        this.bossEvent.setDarkenScreen(newPhase >= ObsidianLeviathanMath.PHASE_3_CALDERA_FURY);
        this.roarAnimTicks = ObsidianLeviathanMath.ROAR_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_PHASE_ROAR);

        if (newPhase == ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH) {
            this.breathCooldown = 28;
            this.shardCooldown = 52;
            playThrottledBossSound(serverLevel, ModObsidianLeviathanV3.SOUND_ROAR.get(), 1.00F, 0.88F);
        } else if (newPhase >= ObsidianLeviathanMath.PHASE_3_CALDERA_FURY) {
            this.eruptionCooldown = 24;
            this.geyserCooldown = Math.min(this.geyserCooldown, 36);
            applyCalderaFurySpeedBoost();
            playThrottledBossSound(serverLevel, ModObsidianLeviathanV3.SOUND_ERUPTION.get(), 1.05F, 0.84F);
        }

        if (canEmitServerBurst() && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            for (int i = 0; i < 8; i++) {
                double ang = (Mth.TWO_PI * i) / 8.0;
                double px = this.getX() + Math.cos(ang) * 3.8;
                double pz = this.getZ() + Math.sin(ang) * 3.8;
                serverLevel.sendParticles(CRIMSON_MAGMA_DUST, px, this.getY() + 2.2, pz, 2, 0.25, 0.35, 0.25, 0.06);
                serverLevel.sendParticles(MOLTEN_EMBER_DUST, px, this.getY() + 1.2, pz, 1, 0.20, 0.25, 0.20, 0.05);
            }
        }
    }

    private void applyCalderaFurySpeedBoost() {
        AttributeInstance speed = this.getAttribute(Attributes.MOVEMENT_SPEED);
        if (speed != null && !speed.hasModifier(ObsidianLeviathanIds.FURY_SPEED_MODIFIER_ID)) {
            speed.addPermanentModifier(new AttributeModifier(
                    ObsidianLeviathanIds.FURY_SPEED_MODIFIER_ID,
                    ObsidianLeviathanMath.PHASE_3_SPEED_BONUS,
                    AttributeModifier.Operation.ADD_VALUE
            ));
        }
    }

    // -------------------------------------------------------------------------
    // Phase 1 Attack 1: Molten Geyser Slam
    // -------------------------------------------------------------------------

    private void executeMoltenGeyserSlam(ServerLevel serverLevel, int phase) {
        this.geyserAnimTicks = ObsidianLeviathanMath.GEYSER_ANIM_TICKS;
        this.recoveryTicks = 18;
        setAttackState(ObsidianLeviathanMath.ATTACK_IDLE);
        serverLevel.broadcastEntityEvent(this, EVENT_GEYSER_SLAM);
        playThrottledBossSound(serverLevel, ModObsidianLeviathanV3.SOUND_GEYSER_SLAM.get(), 1.00F, 0.92F);

        double slamRange = ObsidianLeviathanMath.GEYSER_PLUME_OUTER_DIST + ObsidianLeviathanMath.GEYSER_PLUME_HIT_RADIUS;
        AABB box = this.getBoundingBox().inflate(slamRange, 4.5, slamRange);
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);

        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double dist = Math.hypot(dx, dz);

            float dmg = ObsidianLeviathanMath.computeGeyserSlamDamage(dist, phase);
            if (dmg <= 0.0F) {
                // Check 4 cardinal radiating volcanic geyser vents at inner & outer distances
                if (isNearRadialGeyserSpoke(dx, dz)) {
                    dmg = ObsidianLeviathanMath.GEYSER_BASE_DAMAGE * 0.80F;
                }
            }
            if (dmg > 0.0F && victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg)) {
                victim.igniteForSeconds(4.0F);
                ModEffectsV2.applyBlackGooCoating(victim, 160, 0);
                double hDist = Math.max(0.5, dist);
                Vec3 cur = victim.getDeltaMovement();
                victim.setDeltaMovement(
                        cur.x * 0.30 + (dx / hDist) * 0.85,
                        Math.max(cur.y, 0.62),
                        cur.z * 0.30 + (dz / hDist) * 0.85
                );
                victim.needsSync = true;
                if (victim instanceof ServerPlayer sp) {
                    sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                }
            }
        }

        if (canEmitServerBurst() && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            for (int spoke = 0; spoke < 4; spoke++) {
                double ang = (Mth.HALF_PI * spoke) + Math.toRadians(this.getYRot());
                double cos = Math.cos(ang);
                double sin = Math.sin(ang);
                double gx = this.getX() + cos * ObsidianLeviathanMath.GEYSER_PLUME_INNER_DIST;
                double gz = this.getZ() + sin * ObsidianLeviathanMath.GEYSER_PLUME_INNER_DIST;
                serverLevel.sendParticles(CRIMSON_MAGMA_DUST, gx, this.getY() + 1.2, gz, 2, 0.35, 1.10, 0.35, 0.08);
                serverLevel.sendParticles(ParticleTypes.LAVA, gx, this.getY() + 0.6, gz, 2, 0.25, 0.80, 0.25, 0.06);
            }
        }
    }

    private boolean isNearRadialGeyserSpoke(double dx, double dz) {
        double baseYaw = Math.toRadians(this.getYRot());
        double hitR2 = ObsidianLeviathanMath.GEYSER_PLUME_HIT_RADIUS * ObsidianLeviathanMath.GEYSER_PLUME_HIT_RADIUS;
        for (int spoke = 0; spoke < 4; spoke++) {
            double ang = (Mth.HALF_PI * spoke) + baseYaw;
            double cos = Math.cos(ang);
            double sin = Math.sin(ang);
            double ix = cos * ObsidianLeviathanMath.GEYSER_PLUME_INNER_DIST;
            double iz = sin * ObsidianLeviathanMath.GEYSER_PLUME_INNER_DIST;
            if (((dx - ix) * (dx - ix) + (dz - iz) * (dz - iz)) <= hitR2) {
                return true;
            }
            double ox = cos * ObsidianLeviathanMath.GEYSER_PLUME_OUTER_DIST;
            double oz = sin * ObsidianLeviathanMath.GEYSER_PLUME_OUTER_DIST;
            if (((dx - ox) * (dx - ox) + (dz - oz) * (dz - oz)) <= hitR2) {
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // Phase 1 Attack 2: Magma Coil Sweep
    // -------------------------------------------------------------------------

    private void executeMagmaCoilSweep(ServerLevel serverLevel, int phase) {
        this.coilAnimTicks = ObsidianLeviathanMath.COIL_ANIM_TICKS;
        this.recoveryTicks = 15;
        setAttackState(ObsidianLeviathanMath.ATTACK_IDLE);
        serverLevel.broadcastEntityEvent(this, EVENT_COIL_SWEEP);
        playThrottledBossSound(serverLevel, ModObsidianLeviathanV3.SOUND_GEYSER_SLAM.get(), 0.94F, 1.12F);

        double yawRad = Math.toRadians(this.getYRot());
        double fwdX = -Math.sin(yawRad);
        double fwdZ = Math.cos(yawRad);
        double range = ObsidianLeviathanMath.COIL_SWEEP_RANGE;
        float dmg = ObsidianLeviathanMath.computeCoilSweepDamage(phase);

        AABB box = this.getBoundingBox().inflate(range, 3.8, range);
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            if (!ObsidianLeviathanMath.isInCoilSweepArc(dx, dz, fwdX, fwdZ, range)) {
                continue;
            }
            if (victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg)) {
                victim.igniteForSeconds(3.5F);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 1), this);
                ModEffectsV2.applyBlackGooCoating(victim, 180, 0);
                double hDist = Math.max(0.5, Math.hypot(dx, dz));
                Vec3 cur = victim.getDeltaMovement();
                victim.setDeltaMovement(
                        cur.x * 0.25 + (dx / hDist) * 1.45,
                        Math.max(cur.y, 0.42),
                        cur.z * 0.25 + (dz / hDist) * 1.45
                );
                victim.needsSync = true;
                if (victim instanceof ServerPlayer sp) {
                    sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                }
            }
        }

        if (canEmitServerBurst() && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            double baseAng = Math.atan2(fwdZ, fwdX);
            for (int i = 0; i < 10; i++) {
                double ang = baseAng - 1.65 + (3.30 * i) / 9.0;
                double r = 4.2 + (i & 1) * 2.2;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? CRIMSON_MAGMA_DUST : OBSIDIAN_LATEX_DUST,
                        this.getX() + Math.cos(ang) * r,
                        this.getY() + 1.45,
                        this.getZ() + Math.sin(ang) * r,
                        1, 0.20, 0.16, 0.20, 0.05
                );
            }
        }
    }

    // -------------------------------------------------------------------------
    // Phase 2 Attack 1: Pressurized Molten-Latex Breath Wave
    // -------------------------------------------------------------------------

    private void beginPressurizedBreathWave(ServerLevel serverLevel) {
        this.breathAnimTicks = ObsidianLeviathanMath.BREATH_ANIM_TICKS;
        this.breathTicksRemaining = ObsidianLeviathanMath.BREATH_CHANNEL_TICKS;
        setBreathActive(true);
        setAttackState(ObsidianLeviathanMath.ATTACK_BREATH_WAVE);
        serverLevel.broadcastEntityEvent(this, EVENT_BREATH_WAVE);
        playThrottledBossSound(serverLevel, ModObsidianLeviathanV3.SOUND_BREATH_WAVE.get(), 0.98F, 0.96F);
    }

    private void tickPressurizedBreathWave(ServerLevel serverLevel, int phase) {
        LivingEntity target = this.getTarget();
        if (target != null && target.isAlive()) {
            this.getLookControl().setLookAt(target, 16.0F, 24.0F);
        }

        double yawRad = Math.toRadians(this.getYRot());
        double fwdX = -Math.sin(yawRad);
        double fwdZ = Math.cos(yawRad);
        double range = ObsidianLeviathanMath.BREATH_RANGE;

        if ((this.breathTicksRemaining % 6) == 0) {
            float dmg = ObsidianLeviathanMath.computeBreathTickDamage(phase);
            AABB box = this.getBoundingBox().inflate(range, 4.5, range);
            List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);
            for (int i = 0, n = victims.size(); i < n; i++) {
                LivingEntity victim = victims.get(i);
                double dx = victim.getX() - this.getX();
                double dy = victim.getY() - this.getY();
                double dz = victim.getZ() - this.getZ();
                if (!ObsidianLeviathanMath.isInBreathWaveCone(dx, dy, dz, fwdX, fwdZ, range)) {
                    continue;
                }
                if (victim.hurtServer(serverLevel, this.damageSources().inFire(), dmg)) {
                    victim.igniteForSeconds(5.0F);
                    ModEffectsV2.applyBlackGooCoating(victim, 220, 1);
                    victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 1), this);
                }
            }
        }

        if ((this.breathTicksRemaining % 3) == 0
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            double mouthY = this.getY() + this.getEyeHeight() - 0.35;
            for (int step = 1; step <= 4; step++) {
                double dist = step * 3.4;
                double px = this.getX() + fwdX * dist;
                double pz = this.getZ() + fwdZ * dist;
                serverLevel.sendParticles(
                        (step & 1) == 0 ? MOLTEN_EMBER_DUST : CRIMSON_MAGMA_DUST,
                        px, mouthY - step * 0.25, pz,
                        2, 0.35 * step, 0.28, 0.35 * step, 0.08
                );
            }
        }
    }

    // -------------------------------------------------------------------------
    // Phase 2 Attack 2: Obsidian Shard Ring
    // -------------------------------------------------------------------------

    private void executeObsidianShardRing(ServerLevel serverLevel, int phase) {
        this.shardAnimTicks = ObsidianLeviathanMath.SHARD_ANIM_TICKS;
        this.shardWaveTwoDelay = 12;
        this.recoveryTicks = 18;
        setAttackState(ObsidianLeviathanMath.ATTACK_IDLE);
        serverLevel.broadcastEntityEvent(this, EVENT_SHARD_RING);
        executeObsidianShardWave(serverLevel, ObsidianLeviathanMath.SHARD_INNER_RING_RADIUS, phase);
    }

    private void executeObsidianShardWave(ServerLevel serverLevel, double ringRadius, int phase) {
        playThrottledBossSound(serverLevel, ModObsidianLeviathanV3.SOUND_HURT.get(), 0.92F, 0.74F);

        double outerBound = ringRadius + ObsidianLeviathanMath.SHARD_RING_HALF_WIDTH;
        AABB box = this.getBoundingBox().inflate(outerBound, 4.0, outerBound);
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double dist = Math.hypot(dx, dz);
            float dmg = ObsidianLeviathanMath.computeShardRingDamage(
                    dist, ringRadius, ObsidianLeviathanMath.SHARD_RING_HALF_WIDTH, phase);
            if (dmg > 0.0F && victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg)) {
                victim.igniteForSeconds(3.0F);
                ModEffectsV2.applyBlackGooCoating(victim, 160, 0);
                double hDist = Math.max(0.5, dist);
                Vec3 cur = victim.getDeltaMovement();
                victim.setDeltaMovement(
                        cur.x * 0.35 + (dx / hDist) * 0.90,
                        Math.max(cur.y, 0.38),
                        cur.z * 0.35 + (dz / hDist) * 0.90
                );
                victim.needsSync = true;
                if (victim instanceof ServerPlayer sp) {
                    sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                }
            }
        }

        if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            int spokes = ObsidianLeviathanMath.SHARD_RING_SPOKES;
            for (int i = 0; i < spokes; i++) {
                double ang = (Mth.TWO_PI * i) / spokes;
                double px = this.getX() + Math.cos(ang) * ringRadius;
                double pz = this.getZ() + Math.sin(ang) * ringRadius;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? OBSIDIAN_LATEX_DUST : CRIMSON_MAGMA_DUST,
                        px, this.getY() + 1.1, pz, 1, 0.18, 0.45, 0.18, 0.06
                );
            }
        }
    }

    // -------------------------------------------------------------------------
    // Phase 3 Attack: Caldera Eruption Fury
    // -------------------------------------------------------------------------

    private void beginCalderaEruptionFury(ServerLevel serverLevel) {
        this.eruptionAnimTicks = ObsidianLeviathanMath.ERUPTION_ANIM_TICKS;
        this.eruptionWavesRemaining = ObsidianLeviathanMath.ERUPTION_WAVE_COUNT;
        this.eruptionWaveTimer = 0;
        setAttackState(ObsidianLeviathanMath.ATTACK_CALDERA_ERUPTION);
        serverLevel.broadcastEntityEvent(this, EVENT_CALDERA_ERUPTION);
        playThrottledBossSound(serverLevel, ModObsidianLeviathanV3.SOUND_ERUPTION.get(), 1.05F, 0.92F);
    }

    private void executeCalderaEruptionWave(ServerLevel serverLevel, int waveIndex) {
        int idx = Math.floorMod(waveIndex, ObsidianLeviathanMath.ERUPTION_WAVE_COUNT);
        double[] offX = ObsidianLeviathanMath.ERUPTION_PLUME_OFFSET_X[idx];
        double[] offZ = ObsidianLeviathanMath.ERUPTION_PLUME_OFFSET_Z[idx];
        double plumeR = ObsidianLeviathanMath.ERUPTION_PLUME_RADIUS;

        for (int p = 0; p < offX.length; p++) {
            double px = this.eruptionAnchorX + offX[p];
            double py = this.eruptionAnchorY;
            double pz = this.eruptionAnchorZ + offZ[p];
            int bx = Mth.floor(px);
            int by = Mth.floor(py);
            int bz = Mth.floor(pz);

            // Strict chunk-loaded & world-bounds safety guard (zero unloaded-chunk stalls)
            if (!serverLevel.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
                continue;
            }
            this.scratchPlumePos.set(bx, by, bz);
            if (!serverLevel.isInWorldBounds(this.scratchPlumePos)
                    || !serverLevel.getWorldBorder().isWithinBounds(this.scratchPlumePos)
                    || !serverLevel.isLoaded(this.scratchPlumePos)) {
                continue;
            }

            AABB impactBox = new AABB(
                    px - plumeR, py - 2.0, pz - plumeR,
                    px + plumeR, py + 5.0, pz + plumeR
            );
            List<LivingEntity> victims = serverLevel.getEntitiesOfClass(
                    LivingEntity.class, impactBox, this.validTargetPredicate);
            for (int v = 0, vn = victims.size(); v < vn; v++) {
                LivingEntity victim = victims.get(v);
                double dx = victim.getX() - px;
                double dz = victim.getZ() - pz;
                double dist = Math.hypot(dx, dz);
                float dmg = ObsidianLeviathanMath.computeCalderaEruptionDamage(dist);
                if (dmg > 0.0F && victim.hurtServer(serverLevel, this.damageSources().inFire(), dmg)) {
                    victim.igniteForSeconds(5.0F);
                    ModEffectsV2.applyBlackGooCoating(victim, 200, 1);
                    double hDist = Math.max(0.5, dist);
                    Vec3 cur = victim.getDeltaMovement();
                    victim.setDeltaMovement(
                            cur.x * 0.30 + (dx / hDist) * 1.05,
                            Math.max(cur.y, 0.56),
                            cur.z * 0.30 + (dz / hDist) * 1.05
                    );
                    victim.needsSync = true;
                    if (victim instanceof ServerPlayer sp) {
                        sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                    }
                }
            }

            if (serverLevel.hasNearbyAlivePlayer(px, py, pz, 72.0)) {
                serverLevel.sendParticles(CRIMSON_MAGMA_DUST, px, py + 1.4, pz, 3, 0.55, 1.35, 0.55, 0.08);
                serverLevel.sendParticles(ParticleTypes.LAVA, px, py + 0.8, pz, 2, 0.45, 0.90, 0.45, 0.06);
            }
        }

        playThrottledBossSound(serverLevel, ModObsidianLeviathanV3.SOUND_GEYSER_SLAM.get(), 0.92F, 0.84F + idx * 0.04F);
    }

    // -------------------------------------------------------------------------
    // Telegraph & Client Ambient Volcanic Particles
    // -------------------------------------------------------------------------

    private void emitTelegraphParticles(ServerLevel serverLevel, int attackState) {
        if ((this.pendingWindupTicks % 4) != 0
                || !serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            return;
        }
        DustParticleOptions dust = (attackState == ObsidianLeviathanMath.ATTACK_BREATH_WAVE
                || attackState == ObsidianLeviathanMath.ATTACK_CALDERA_ERUPTION)
                ? MOLTEN_EMBER_DUST : CRIMSON_MAGMA_DUST;
        serverLevel.sendParticles(dust, this.getX(), this.getY() + 2.4, this.getZ(), 3, 1.2, 0.8, 1.2, 0.05);
    }

    private void spawnClientAmbientParticles() {
        int phase = getBossPhase();
        int interval = isBreathActive() ? 2 : (phase >= ObsidianLeviathanMath.PHASE_3_CALDERA_FURY ? 3 : 6);
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ang = this.tickCount * 0.24;
        double rad = 1.6 + this.random.nextDouble() * 1.4;
        this.level().addParticle(
                phase >= ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH ? CRIMSON_MAGMA_DUST : VOLCANIC_ASH_DUST,
                this.getX() + Math.cos(ang) * rad,
                this.getY() + 1.0 + this.random.nextDouble() * 2.2,
                this.getZ() + Math.sin(ang) * rad,
                0.0, 0.04, 0.0
        );
    }

    private void playThrottledBossSound(ServerLevel level, SoundEvent sound, float rawVolume, float pitch) {
        if (!LatexSoundThrottle.tryAcquireEntityCooldown(
                this,
                LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                ObsidianLeviathanMath.TELEGRAPH_SFX_COOLDOWN_TICKS)) {
            return;
        }
        float clampedVol = Math.min(LatexSoundThrottle.clampBossVolume(rawVolume),
                ObsidianLeviathanMath.MAX_PLAYSOUND_VOLUME);
        level.playSound(null, this.blockPosition(), sound, SoundSource.HOSTILE, clampedVol, pitch);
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
        this.coilAnimTicks = ObsidianLeviathanMath.COIL_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_COIL_SWEEP);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            living.igniteForSeconds(4.0F);
            ModEffectsV2.applyBlackGooCoating(living, 180, 0);
            playThrottledBossSound(serverLevel, ModObsidianLeviathanV3.SOUND_GEYSER_SLAM.get(), 0.85F, 1.05F);
        }
        return hurt;
    }

    // -------------------------------------------------------------------------
    // Fire, Lava & Molten-Black-Latex Immunity
    // -------------------------------------------------------------------------

    @Override
    public boolean fireImmune() {
        return true;
    }

    @Override
    public boolean canStandOnFluid(FluidState fluidState) {
        if (fluidState == null) {
            return false;
        }
        return fluidState.is(FluidTags.LAVA) || ModMoltenFluidV3.isMoltenLatexFluid(fluidState.getType());
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        if (source.is(DamageTypeTags.IS_FIRE)) {
            return false;
        }
        return super.hurtServer(level, source, amount);
    }

    @Override
    public boolean canBeAffected(MobEffectInstance effect) {
        if (effect != null && (effect.is(MobEffects.SLOWNESS) || effect.is(MobEffects.POISON))) {
            return false;
        }
        return super.canBeAffected(effect);
    }

    // -------------------------------------------------------------------------
    // Arena Unsealing on Defeat + Ghost-Free Boss Bar Lifecycle
    // -------------------------------------------------------------------------

    private Component buildBossBarTitle(int phase) {
        if (this.hasCustomName()) {
            return this.getDisplayName();
        }
        String key = switch (phase) {
            case ObsidianLeviathanMath.PHASE_3_CALDERA_FURY ->
                    "bossbar.latexcraft.v3_obsidian_leviathan.phase3";
            case ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH ->
                    "bossbar.latexcraft.v3_obsidian_leviathan.phase2";
            default -> "entity.latexcraft.v3_obsidian_leviathan";
        };
        ChatFormatting color = phase >= ObsidianLeviathanMath.PHASE_3_CALDERA_FURY
                ? ChatFormatting.DARK_RED
                : (phase >= ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH
                        ? ChatFormatting.RED
                        : ChatFormatting.GOLD);
        return Component.translatable(key).withStyle(color);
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

    /**
     * Unseals all {@link ArenaSealedTrimBlock} perimeter blocks inside the Caldera Mega-Crucible
     * bounding box upon defeat (guarded cleanly against world Y limits &amp; unloaded chunks).
     */
    private int unsealCalderaArena(ServerLevel serverLevel) {
        BlockPos anchor = getArenaAnchorOrCurrentPos();
        int minY = ObsidianLeviathanMath.clampWorldY(
                anchor.getY() - ObsidianLeviathanMath.ARENA_BOX_DOWN_Y,
                serverLevel.getMinY(),
                serverLevel.getMaxY() - 1
        );
        int maxY = ObsidianLeviathanMath.clampWorldY(
                anchor.getY() + ObsidianLeviathanMath.ARENA_BOX_UP_Y,
                serverLevel.getMinY(),
                serverLevel.getMaxY() - 1
        );
        int half = ObsidianLeviathanMath.ARENA_BOX_HALF_XZ;
        int minChunkX = SectionPos.blockToSectionCoord(anchor.getX() - half);
        int maxChunkX = SectionPos.blockToSectionCoord(anchor.getX() + half);
        int minChunkZ = SectionPos.blockToSectionCoord(anchor.getZ() - half);
        int maxChunkZ = SectionPos.blockToSectionCoord(anchor.getZ() + half);

        int totalUnsealed = 0;
        for (int cx = minChunkX; cx <= maxChunkX; cx++) {
            for (int cz = minChunkZ; cz <= maxChunkZ; cz++) {
                if (!serverLevel.hasChunk(cx, cz)) {
                    continue;
                }
                int boxMinX = Math.max(anchor.getX() - half, SectionPos.sectionToBlockCoord(cx));
                int boxMaxX = Math.min(anchor.getX() + half, SectionPos.sectionToBlockCoord(cx) + 15);
                int boxMinZ = Math.max(anchor.getZ() - half, SectionPos.sectionToBlockCoord(cz));
                int boxMaxZ = Math.min(anchor.getZ() + half, SectionPos.sectionToBlockCoord(cz) + 15);
                totalUnsealed += ArenaSealedTrimBlock.unsealArenaBox(
                        serverLevel,
                        new BlockPos(boxMinX, minY, boxMinZ),
                        new BlockPos(boxMaxX, maxY, boxMaxZ)
                );
            }
        }
        return totalUnsealed;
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
        this.pendingWindupTicks = 0;
        this.pendingAttackState = ObsidianLeviathanMath.ATTACK_IDLE;
        this.breathTicksRemaining = 0;
        this.shardWaveTwoDelay = 0;
        this.eruptionWavesRemaining = 0;
        setBreathActive(false);
        setWindupProgress(0.0F);
        setAttackState(ObsidianLeviathanMath.ATTACK_IDLE);

        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            int unsealed = unsealCalderaArena(serverLevel);
            serverLevel.playSound(
                    null,
                    this.blockPosition(),
                    ModObsidianLeviathanV3.SOUND_DEATH.get(),
                    SoundSource.HOSTILE,
                    1.00F,
                    0.96F
            );
            if (unsealed > 0) {
                Component msg = Component.translatable("message.latexcraft.v3_obsidian_leviathan.arena_unsealed")
                        .withStyle(ChatFormatting.GOLD);
                double maxDistSq = 96.0 * 96.0;
                List<ServerPlayer> players = serverLevel.players();
                for (int i = 0, n = players.size(); i < n; i++) {
                    ServerPlayer sp = players.get(i);
                    if (sp.distanceToSqr(this) <= maxDistSq) {
                        sp.sendOverlayMessage(msg);
                    }
                }
            }
            if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
                serverLevel.sendParticles(CRIMSON_MAGMA_DUST, this.getX(), this.getY() + 2.5, this.getZ(), 8, 1.8, 1.4, 1.8, 0.10);
                serverLevel.sendParticles(MOLTEN_EMBER_DUST, this.getX(), this.getY() + 2.0, this.getZ(), 8, 1.6, 1.2, 1.6, 0.09);
            }
        }
    }

    @Override
    public void remove(Entity.RemovalReason reason) {
        clearBossBar();
        super.remove(reason);
    }

    // -------------------------------------------------------------------------
    // NBT Persistence & Boss Immunities
    // -------------------------------------------------------------------------

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_PHASE, getBossPhase());
        output.putInt(TAG_GEYSER_CD, Math.max(0, this.geyserCooldown));
        output.putInt(TAG_COIL_CD, Math.max(0, this.coilCooldown));
        output.putInt(TAG_BREATH_CD, Math.max(0, this.breathCooldown));
        output.putInt(TAG_SHARD_CD, Math.max(0, this.shardCooldown));
        output.putInt(TAG_ERUPTION_CD, Math.max(0, this.eruptionCooldown));
        output.putInt(TAG_HAS_ARENA_ANCHOR, this.hasArenaAnchor ? 1 : 0);
        if (this.hasArenaAnchor) {
            output.putInt(TAG_ARENA_X, this.arenaAnchorX);
            output.putInt(TAG_ARENA_Y, this.arenaAnchorY);
            output.putInt(TAG_ARENA_Z, this.arenaAnchorZ);
        }
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        int savedPhase = Math.clamp(
                input.getIntOr(TAG_PHASE, ObsidianLeviathanMath.PHASE_1_MOLTEN_COIL),
                ObsidianLeviathanMath.PHASE_1_MOLTEN_COIL,
                ObsidianLeviathanMath.PHASE_3_CALDERA_FURY
        );
        setBossPhase(savedPhase);
        this.bossEvent.setName(buildBossBarTitle(savedPhase));
        this.bossEvent.setCreateWorldFog(savedPhase >= ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH);
        this.bossEvent.setDarkenScreen(savedPhase >= ObsidianLeviathanMath.PHASE_3_CALDERA_FURY);
        if (savedPhase >= ObsidianLeviathanMath.PHASE_3_CALDERA_FURY) {
            applyCalderaFurySpeedBoost();
        }
        this.geyserCooldown = Math.clamp(input.getIntOr(TAG_GEYSER_CD, 55), 0, 240);
        this.coilCooldown = Math.clamp(input.getIntOr(TAG_COIL_CD, 42), 0, 240);
        this.breathCooldown = Math.clamp(input.getIntOr(TAG_BREATH_CD, 85), 0, 300);
        this.shardCooldown = Math.clamp(input.getIntOr(TAG_SHARD_CD, 95), 0, 300);
        this.eruptionCooldown = Math.clamp(input.getIntOr(TAG_ERUPTION_CD, 70), 0, 300);
        this.hasArenaAnchor = input.getIntOr(TAG_HAS_ARENA_ANCHOR, 0) != 0;
        if (this.hasArenaAnchor) {
            this.arenaAnchorX = input.getIntOr(TAG_ARENA_X, 0);
            this.arenaAnchorY = input.getIntOr(TAG_ARENA_Y, 64);
            this.arenaAnchorZ = input.getIntOr(TAG_ARENA_Z, 0);
        }
        this.pendingWindupTicks = 0;
        this.pendingAttackState = ObsidianLeviathanMath.ATTACK_IDLE;
        this.breathTicksRemaining = 0;
        this.shardWaveTwoDelay = 0;
        this.eruptionWavesRemaining = 0;
        setBreathActive(false);
        setWindupProgress(0.0F);
        setAttackState(ObsidianLeviathanMath.ATTACK_IDLE);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(ObsidianLeviathanMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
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
    // Calibrated & Throttled Audio Overrides
    // -------------------------------------------------------------------------

    @Override
    protected SoundEvent getAmbientSound() {
        return ModObsidianLeviathanV3.SOUND_AMBIENT.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return ObsidianLeviathanMath.AMBIENT_SOUND_INTERVAL;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModObsidianLeviathanV3.SOUND_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModObsidianLeviathanV3.SOUND_DEATH.get();
    }

    @Override
    protected float getSoundVolume() {
        return ObsidianLeviathanMath.BASE_SOUND_VOLUME;
    }
}
