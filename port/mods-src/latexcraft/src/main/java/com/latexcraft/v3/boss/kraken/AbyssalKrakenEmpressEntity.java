package com.latexcraft.v3.boss.kraken;

import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.blocks.structure.ArenaSealedTrimBlock;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.List;
import java.util.function.Predicate;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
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
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.common.Tags;
import org.jetbrains.annotations.Nullable;

/**
 * Giant Boss #3: {@code latexcraft:v3_abyssal_kraken_empress} ("Abyssal Bioluminescent
 * Kraken-Empress").
 *
 * <p>Gigantic 8-tentacled glowing deep-sea aquatic titan ({@code 960 HP}, {@code 14} armor,
 * {@code 4.2x4.4} hitbox) with full 3D aquatic + amphibious boss AI, water/latex-breathing
 * immunity, a custom neon-cyan {@link ServerBossEvent} bar, and 3 dramatic combat phases:
 * <ul>
 *   <li><b>Phase 1 (100%–65% HP):</b> <i>Sweeping 8-Tentacle Lash</i> + <i>Bioluminescent
 *       Ink-Latex Blindness Wave</i> (applies visible pulsing cyan-violet bioluminescent goo
 *       coating via {@link ModEffectsV2} + {@link MobEffects#GLOWING} + {@link MobEffects#BLINDNESS}).</li>
 *   <li><b>Phase 2 (&le;65% HP):</b> <i>Abyssal Whirlpool Pull</i> (sustained cyclonic vortex
 *       drawing targets spirally inward) + <i>Phosphor Orb Barrage</i> (homing bioluminescent
 *       {@link KrakenPhosphorOrbEntity} salvo).</li>
 *   <li><b>Phase 3 (&le;30% HP — Radiant Deep-Trench Awakening):</b> <i>Radiant Deep-Trench
 *       Tempest</i> (twin-wave abyssal storm + radial phosphor ring) + automatic
 *       {@link ArenaSealedTrimBlock#unsealArenaBox(Level, BlockPos, BlockPos)} on defeat!</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe (zero client-only imports), zero-GC hot path, and
 * {@link LatexSoundThrottle}-guarded audio. Never added to natural biome spawns.
 */
public final class AbyssalKrakenEmpressEntity extends Monster {

    public static final String ENTITY_ID = KrakenEmpressMath.ENTITY_ID;

    private static final int BOSS_BAR_CYAN_RGB = 0x26F6FF;
    private static final int BOSS_BAR_PHASE3_RGB = 0x86FAFF;

    private static final byte EVENT_TENTACLE_LASH = 60;
    private static final byte EVENT_INK_WAVE = 61;
    private static final byte EVENT_ORB_BARRAGE = 62;
    private static final byte EVENT_PHASE_ROAR = 63;

    private static final String TAG_PHASE = "KrakenPhase";
    private static final String TAG_LASH_CD = "KrakenLashCd";
    private static final String TAG_INK_CD = "KrakenInkCd";
    private static final String TAG_WHIRL_CD = "KrakenWhirlCd";
    private static final String TAG_ORB_CD = "KrakenOrbCd";
    private static final String TAG_TEMPEST_CD = "KrakenTempestCd";
    private static final String TAG_HAS_ANCHOR = "KrakenHasArenaAnchor";
    private static final String TAG_ANCHOR_X = "KrakenAnchorX";
    private static final String TAG_ANCHOR_Y = "KrakenAnchorY";
    private static final String TAG_ANCHOR_Z = "KrakenAnchorZ";

    // Pre-allocated immutable particles (zero per-tick GC allocations)
    private static final DustParticleOptions NEON_CYAN_DUST = new DustParticleOptions(0x26F6FF, 1.45F);
    private static final DustParticleOptions ABYSSAL_VIOLET_DUST = new DustParticleOptions(0xC258FF, 1.38F);
    private static final DustParticleOptions DEEP_INDIGO_INK_DUST = new DustParticleOptions(0x162448, 1.50F);
    private static final DustParticleOptions RADIANT_AQUA_DUST = new DustParticleOptions(0x74FCFF, 1.55F);

    private static final EntityDataAccessor<Integer> DATA_PHASE =
            SynchedEntityData.defineId(AbyssalKrakenEmpressEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(AbyssalKrakenEmpressEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_WHIRLPOOL_ACTIVE =
            SynchedEntityData.defineId(AbyssalKrakenEmpressEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_TEMPEST_ACTIVE =
            SynchedEntityData.defineId(AbyssalKrakenEmpressEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_WINDUP_PROGRESS =
            SynchedEntityData.defineId(AbyssalKrakenEmpressEntity.class, EntityDataSerializers.FLOAT);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> validTargetPredicate = this::isValidHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(4);
    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();

    private @Nullable BlockPos arenaAnchorPos;

    // Ability cooldowns (ticks)
    private int lashCooldown = 44;
    private int inkWaveCooldown = 78;
    private int whirlpoolCooldown = 95;
    private int orbBarrageCooldown = 68;
    private int tempestCooldown = 120;

    // Active windup / sustained state timers
    private int pendingLashTicks;
    private int pendingInkWaveTicks;
    private int pendingWhirlpoolTicks;
    private int whirlpoolTicksRemaining;
    private int pendingOrbBarrageTicks;
    private int pendingTempestTicks;
    private int tempestTicksRemaining;
    private int recoveryTicks;

    // Client + server animation timers (synced via 1-byte broadcastEntityEvent)
    private int lashAnimTicks;
    private int inkWaveAnimTicks;
    private int orbBarrageAnimTicks;
    private int roarAnimTicks;

    private float lastSyncedBossProgress = -1.0F;
    private int lastBurstTick = -10;

    public AbyssalKrakenEmpressEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = KrakenEmpressMath.XP_REWARD;
        this.moveControl = new FlyingMoveControl<>(this, 24, true);
        this.setNoGravity(true);
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                buildBossBarTitle(KrakenEmpressMath.PHASE_1),
                BossEvent.BossBarColor.BLUE,
                BossEvent.BossBarOverlay.NOTCHED_12
        );
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, KrakenEmpressMath.MAX_HEALTH)
                .add(Attributes.ARMOR, KrakenEmpressMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, KrakenEmpressMath.ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, KrakenEmpressMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, KrakenEmpressMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, KrakenEmpressMath.MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, KrakenEmpressMath.FLYING_SWIM_SPEED)
                .add(Attributes.FOLLOW_RANGE, KrakenEmpressMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.5);
    }

    private Component buildBossBarTitle(int phase) {
        if (this.hasCustomName()) {
            return this.getDisplayName().copy().withStyle(s -> s.withColor(BOSS_BAR_CYAN_RGB));
        }
        String key = switch (phase) {
            case KrakenEmpressMath.PHASE_3 -> "bossbar.latexcraft.v3_abyssal_kraken_empress.phase3";
            case KrakenEmpressMath.PHASE_2 -> "bossbar.latexcraft.v3_abyssal_kraken_empress.phase2";
            default -> "entity.latexcraft.v3_abyssal_kraken_empress";
        };
        int rgb = phase >= KrakenEmpressMath.PHASE_3 ? BOSS_BAR_PHASE3_RGB : BOSS_BAR_CYAN_RGB;
        return Component.translatable(key).withStyle(s -> s.withColor(rgb).withBold(phase >= KrakenEmpressMath.PHASE_3));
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
        builder.define(DATA_PHASE, KrakenEmpressMath.PHASE_1);
        builder.define(DATA_IN_LIQUID, Boolean.FALSE);
        builder.define(DATA_WHIRLPOOL_ACTIVE, Boolean.FALSE);
        builder.define(DATA_TEMPEST_ACTIVE, Boolean.FALSE);
        builder.define(DATA_WINDUP_PROGRESS, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new Kraken3DAquaticCombatGoal(this));
        this.goalSelector.addGoal(4, new Kraken3DPatrolSwimGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 28.0F));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    // -------------------------------------------------------------------------
    // Arena Anchor & Change-Guarded Synced State Accessors
    // -------------------------------------------------------------------------

    /** Records the summon altar center so arena perimeter trim always unseals accurately on defeat. */
    public void setArenaAnchor(@Nullable BlockPos pos) {
        this.arenaAnchorPos = pos != null ? pos.immutable() : null;
    }

    public @Nullable BlockPos getArenaAnchor() {
        return this.arenaAnchorPos;
    }

    public int getBossPhase() {
        return Math.clamp(this.entityData.get(DATA_PHASE), KrakenEmpressMath.PHASE_1, KrakenEmpressMath.PHASE_3);
    }

    private void setBossPhase(int phase) {
        int clamped = Math.clamp(phase, KrakenEmpressMath.PHASE_1, KrakenEmpressMath.PHASE_3);
        if (this.entityData.get(DATA_PHASE) != clamped) {
            this.entityData.set(DATA_PHASE, clamped);
        }
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    private void setSyncedInLiquid(boolean inLiquid) {
        if (this.entityData.get(DATA_IN_LIQUID) != inLiquid) {
            this.entityData.set(DATA_IN_LIQUID, inLiquid);
        }
    }

    public boolean isWhirlpoolActive() {
        return this.entityData.get(DATA_WHIRLPOOL_ACTIVE);
    }

    private void setWhirlpoolActive(boolean active) {
        if (this.entityData.get(DATA_WHIRLPOOL_ACTIVE) != active) {
            this.entityData.set(DATA_WHIRLPOOL_ACTIVE, active);
        }
    }

    public boolean isTempestActive() {
        return this.entityData.get(DATA_TEMPEST_ACTIVE);
    }

    private void setTempestActive(boolean active) {
        if (this.entityData.get(DATA_TEMPEST_ACTIVE) != active) {
            this.entityData.set(DATA_TEMPEST_ACTIVE, active);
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

    public float getLashProgress(float partialTick) {
        return animProgress(this.lashAnimTicks, KrakenEmpressMath.LASH_ANIM_TICKS, partialTick);
    }

    public float getInkWaveProgress(float partialTick) {
        return animProgress(this.inkWaveAnimTicks, KrakenEmpressMath.INK_WAVE_ANIM_TICKS, partialTick);
    }

    public float getOrbBarrageProgress(float partialTick) {
        return animProgress(this.orbBarrageAnimTicks, KrakenEmpressMath.ORB_BARRAGE_ANIM_TICKS, partialTick);
    }

    public float getRoarProgress(float partialTick) {
        return animProgress(this.roarAnimTicks, KrakenEmpressMath.ROAR_ANIM_TICKS, partialTick);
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
        if (id == EVENT_TENTACLE_LASH) {
            this.lashAnimTicks = KrakenEmpressMath.LASH_ANIM_TICKS;
        } else if (id == EVENT_INK_WAVE) {
            this.inkWaveAnimTicks = KrakenEmpressMath.INK_WAVE_ANIM_TICKS;
        } else if (id == EVENT_ORB_BARRAGE) {
            this.orbBarrageAnimTicks = KrakenEmpressMath.ORB_BARRAGE_ANIM_TICKS;
        } else if (id == EVENT_PHASE_ROAR) {
            this.roarAnimTicks = KrakenEmpressMath.ROAR_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    // -------------------------------------------------------------------------
    // Full Water & LatexCraft V2 Liquid Latex/Goo Breathing + Buoyancy
    // -------------------------------------------------------------------------

    @Override
    public boolean canBreatheUnderFluid(Fluid fluid) {
        return true;
    }

    @Override
    public boolean shouldTakeDrowningDamage() {
        return false;
    }

    @Override
    protected int decreaseAirSupply(int currentAir) {
        return currentAir;
    }

    /** Returns true when immersed in vanilla water or LatexCraft V2 liquid latex / liquid goo (never lava). */
    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int minY = lvl.getMinY() + 1;
        int maxY = lvl.getMaxY() - 2;
        int rawY = Mth.floor(this.getY() + 1.2);
        int by = minY <= maxY ? Math.clamp(rawY, minY, maxY) : rawY;
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return false;
        }
        FluidState fs = lvl.getFluidState(this.probePos);
        if (fs.isEmpty() || fs.is(Tags.Fluids.LAVA)) {
            return false;
        }
        return ModFluidsV2.isAnyV2Fluid(fs.getType()) || fs.is(Tags.Fluids.WATER);
    }

    // -------------------------------------------------------------------------
    // Main Tick & 3-Phase Boss Combat Choreography
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
        if (this.lashAnimTicks > 0) {
            this.lashAnimTicks--;
        }
        if (this.inkWaveAnimTicks > 0) {
            this.inkWaveAnimTicks--;
        }
        if (this.orbBarrageAnimTicks > 0) {
            this.orbBarrageAnimTicks--;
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

        this.setNoGravity(true);
        if ((this.tickCount % 5) == 0) {
            setSyncedInLiquid(isInAnyLiquid());
        }

        // Smooth viscous fluid damping so 3D swimming feels weighty & graceful
        Vec3 vel = this.getDeltaMovement();
        this.setDeltaMovement(vel.x * 0.92, vel.y * 0.91, vel.z * 0.92);

        float hpFrac = KrakenEmpressMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);
        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(serverLevel);
        }

        // Evaluate 3-phase progression (Phase 1 -> Phase 2 <= 65% -> Phase 3 <= 30%)
        int targetPhase = KrakenEmpressMath.resolvePhase(hpFrac);
        int currentPhase = getBossPhase();
        if (targetPhase > currentPhase) {
            transitionToPhase(serverLevel, targetPhase);
            currentPhase = targetPhase;
        }

        if (this.lashCooldown > 0) {
            this.lashCooldown--;
        }
        if (this.inkWaveCooldown > 0) {
            this.inkWaveCooldown--;
        }
        if (this.whirlpoolCooldown > 0) {
            this.whirlpoolCooldown--;
        }
        if (this.orbBarrageCooldown > 0) {
            this.orbBarrageCooldown--;
        }
        if (this.tempestCooldown > 0) {
            this.tempestCooldown--;
        }
        if (this.recoveryTicks > 0) {
            this.recoveryTicks--;
        }

        // 1. Resolve Phase 3 Radiant Deep-Trench Tempest windup & sustained storm
        if (this.pendingTempestTicks > 0) {
            this.pendingTempestTicks--;
            faceCurrentTarget();
            setWindupProgress(1.0F - (this.pendingTempestTicks / (float) KrakenEmpressMath.TEMPEST_WINDUP_TICKS));
            if (this.pendingTempestTicks == 0) {
                setWindupProgress(0.0F);
                this.tempestTicksRemaining = KrakenEmpressMath.TEMPEST_DURATION_TICKS;
                setTempestActive(true);
                executeTempestInitialBurst(serverLevel);
            }
            return;
        }
        if (this.tempestTicksRemaining > 0) {
            this.tempestTicksRemaining--;
            tickRadiantTempest(serverLevel);
            if (this.tempestTicksRemaining == 0) {
                setTempestActive(false);
                this.recoveryTicks = 20;
            }
            return;
        }

        // 2. Resolve Phase 2/3 Abyssal Whirlpool Pull windup & sustained vortex
        if (this.pendingWhirlpoolTicks > 0) {
            this.pendingWhirlpoolTicks--;
            faceCurrentTarget();
            setWindupProgress(1.0F - (this.pendingWhirlpoolTicks / (float) KrakenEmpressMath.WHIRLPOOL_WINDUP_TICKS));
            if (this.pendingWhirlpoolTicks == 0) {
                setWindupProgress(0.0F);
                this.whirlpoolTicksRemaining = KrakenEmpressMath.WHIRLPOOL_DURATION_TICKS;
                setWhirlpoolActive(true);
                serverLevel.playSound(
                        null, this.blockPosition(), ModKrakenBossV3.SOUND_WHIRLPOOL.get(),
                        SoundSource.HOSTILE, 1.02F, 0.88F
                );
            }
            return;
        }
        if (this.whirlpoolTicksRemaining > 0) {
            this.whirlpoolTicksRemaining--;
            tickAbyssalWhirlpool(serverLevel, currentPhase);
            if (this.whirlpoolTicksRemaining == 0) {
                setWhirlpoolActive(false);
                this.recoveryTicks = 16;
            }
            return;
        }

        // 3. Resolve Phosphor Orb Barrage windup
        if (this.pendingOrbBarrageTicks > 0) {
            this.pendingOrbBarrageTicks--;
            faceCurrentTarget();
            setWindupProgress(1.0F - (this.pendingOrbBarrageTicks / (float) KrakenEmpressMath.ORB_BARRAGE_WINDUP_TICKS));
            if (this.pendingOrbBarrageTicks == 0) {
                setWindupProgress(0.0F);
                executePhosphorOrbBarrage(serverLevel, currentPhase);
            }
            return;
        }

        // 4. Resolve Bioluminescent Ink-Latex Blindness Wave windup
        if (this.pendingInkWaveTicks > 0) {
            this.pendingInkWaveTicks--;
            faceCurrentTarget();
            setWindupProgress(1.0F - (this.pendingInkWaveTicks / (float) KrakenEmpressMath.INK_WAVE_WINDUP_TICKS));
            if (this.pendingInkWaveTicks == 0) {
                setWindupProgress(0.0F);
                executeInkBlindnessWave(serverLevel, currentPhase);
            }
            return;
        }

        // 5. Resolve Sweeping 8-Tentacle Lash windup
        if (this.pendingLashTicks > 0) {
            this.pendingLashTicks--;
            faceCurrentTarget();
            setWindupProgress(1.0F - (this.pendingLashTicks / (float) KrakenEmpressMath.TENTACLE_LASH_WINDUP_TICKS));
            if (this.pendingLashTicks == 0) {
                setWindupProgress(0.0F);
                executeSweepingTentacleLash(serverLevel, currentPhase);
            }
            return;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive() || this.recoveryTicks > 0) {
            setWindupProgress(0.0F);
            return;
        }

        double distSq = this.distanceToSqr(target);

        // Phase 3 Signature: Radiant Deep-Trench Tempest
        if (currentPhase >= KrakenEmpressMath.PHASE_3 && this.tempestCooldown <= 0 && distSq <= 24.0 * 24.0) {
            this.pendingTempestTicks = KrakenEmpressMath.TEMPEST_WINDUP_TICKS;
            this.tempestCooldown = 190;
            setWindupProgress(0.25F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModKrakenBossV3.SOUND_TEMPEST.get(),
                    SoundSource.HOSTILE, 1.06F, 0.86F
            );
            return;
        }

        // Phase 2/3 Signature A: Abyssal Whirlpool Pull
        if (currentPhase >= KrakenEmpressMath.PHASE_2 && this.whirlpoolCooldown <= 0
                && distSq >= 5.0 * 5.0 && distSq <= 20.0 * 20.0) {
            this.pendingWhirlpoolTicks = KrakenEmpressMath.WHIRLPOOL_WINDUP_TICKS;
            this.whirlpoolCooldown = currentPhase >= KrakenEmpressMath.PHASE_3 ? 135 : 170;
            setWindupProgress(0.25F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModKrakenBossV3.SOUND_WHIRLPOOL.get(),
                    SoundSource.HOSTILE, 0.96F, 0.78F
            );
            return;
        }

        // Phase 2/3 Signature B: Phosphor Orb Barrage
        if (currentPhase >= KrakenEmpressMath.PHASE_2 && this.orbBarrageCooldown <= 0
                && distSq >= 6.0 * 6.0 && distSq <= 34.0 * 34.0) {
            this.pendingOrbBarrageTicks = KrakenEmpressMath.ORB_BARRAGE_WINDUP_TICKS;
            this.orbBarrageCooldown = currentPhase >= KrakenEmpressMath.PHASE_3 ? 88 : 118;
            setWindupProgress(0.25F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModKrakenBossV3.SOUND_ORB.get(),
                    SoundSource.HOSTILE, 0.90F, 1.15F
            );
            return;
        }

        // Phase 1+ Signature A: Sweeping 8-Tentacle Lash
        if (this.lashCooldown <= 0 && distSq <= 12.0 * 12.0) {
            this.pendingLashTicks = KrakenEmpressMath.TENTACLE_LASH_WINDUP_TICKS;
            this.lashCooldown = currentPhase >= KrakenEmpressMath.PHASE_3 ? 62 : (currentPhase == KrakenEmpressMath.PHASE_2 ? 78 : 96);
            setWindupProgress(0.25F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModKrakenBossV3.SOUND_LASH.get(),
                    SoundSource.HOSTILE, 0.96F, 0.80F
            );
            return;
        }

        // Phase 1+ Signature B: Bioluminescent Ink-Latex Blindness Wave
        if (this.inkWaveCooldown <= 0 && distSq <= 16.0 * 16.0) {
            this.pendingInkWaveTicks = KrakenEmpressMath.INK_WAVE_WINDUP_TICKS;
            this.inkWaveCooldown = currentPhase >= KrakenEmpressMath.PHASE_3 ? 98 : (currentPhase == KrakenEmpressMath.PHASE_2 ? 120 : 145);
            setWindupProgress(0.25F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModKrakenBossV3.SOUND_ROAR.get(),
                    SoundSource.HOSTILE, 0.96F, 1.04F
            );
        }
    }

    private void transitionToPhase(ServerLevel serverLevel, int nextPhase) {
        setBossPhase(nextPhase);
        this.bossEvent.setName(buildBossBarTitle(nextPhase));
        if (nextPhase >= KrakenEmpressMath.PHASE_3) {
            this.bossEvent.setCreateWorldFog(true);
            this.addEffect(new MobEffectInstance(MobEffects.SPEED, 320, 0, false, false));
            this.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, 140, 0, false, false));
            this.tempestCooldown = 25;
        } else {
            this.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, 100, 0, false, false));
            this.whirlpoolCooldown = 24;
            this.orbBarrageCooldown = 50;
        }
        this.roarAnimTicks = KrakenEmpressMath.ROAR_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_PHASE_ROAR);
        serverLevel.playSound(
                null, this.blockPosition(), ModKrakenBossV3.SOUND_ROAR.get(),
                SoundSource.HOSTILE, 1.08F, nextPhase >= KrakenEmpressMath.PHASE_3 ? 0.78F : 0.90F
        );
        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            for (int i = 0; i < 12; i++) {
                double ang = (Mth.TWO_PI * i) / 12.0;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? NEON_CYAN_DUST : ABYSSAL_VIOLET_DUST,
                        this.getX() + Math.cos(ang) * 4.5,
                        this.getY() + 2.2,
                        this.getZ() + Math.sin(ang) * 4.5,
                        1, 0.22, 0.28, 0.22, 0.08
                );
            }
        }
    }

    /** Phase 1+: 360-degree Sweeping 8-Tentacle Lash with knock-sweep and bioluminescent goo coating. */
    private void executeSweepingTentacleLash(ServerLevel serverLevel, int phase) {
        this.lashAnimTicks = KrakenEmpressMath.LASH_ANIM_TICKS;
        this.recoveryTicks = 14;
        serverLevel.broadcastEntityEvent(this, EVENT_TENTACLE_LASH);
        serverLevel.playSound(
                null, this.blockPosition(), ModKrakenBossV3.SOUND_LASH.get(),
                SoundSource.HOSTILE, 1.04F, 0.88F + this.random.nextFloat() * 0.12F
        );

        double radius = KrakenEmpressMath.TENTACLE_LASH_RADIUS;
        AABB box = this.getBoundingBox().inflate(radius, 5.0, radius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double dist = Math.hypot(dx, dz);
            float dmg = KrakenEmpressMath.computeTentacleLashDamage(dist, phase);
            if (dmg > 0.0F) {
                victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg);
                applyVisibleBiolumGooCoating(victim, 160, false);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 80, 1), this);

                double kbRes = victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
                double kb = KrakenEmpressMath.computeTentacleLashKnockback(dist, kbRes, phase);
                double hDist = Math.max(0.5, dist);
                victim.push((dx / hDist) * kb, 0.34, (dz / hDist) * kb);
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            // 8 radial tentacle-sweep arcs
            for (int i = 0; i < KrakenEmpressMath.TENTACLE_COUNT; i++) {
                double ang = (Mth.TWO_PI * i) / KrakenEmpressMath.TENTACLE_COUNT;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? NEON_CYAN_DUST : ABYSSAL_VIOLET_DUST,
                        this.getX() + Math.cos(ang) * 5.8,
                        this.getY() + 1.8,
                        this.getZ() + Math.sin(ang) * 5.8,
                        1, 0.30, 0.25, 0.30, 0.08
                );
            }
        }
    }

    /** Phase 1+: Bioluminescent Ink-Latex Blindness Wave applying visible cyan-violet goo coating! */
    private void executeInkBlindnessWave(ServerLevel serverLevel, int phase) {
        this.inkWaveAnimTicks = KrakenEmpressMath.INK_WAVE_ANIM_TICKS;
        this.recoveryTicks = 15;
        serverLevel.broadcastEntityEvent(this, EVENT_INK_WAVE);
        serverLevel.playSound(
                null, this.blockPosition(), ModKrakenBossV3.SOUND_ROAR.get(),
                SoundSource.HOSTILE, 1.02F, 1.08F
        );

        double radius = KrakenEmpressMath.INK_WAVE_RADIUS;
        AABB box = this.getBoundingBox().inflate(radius, 6.0, radius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dist = Math.hypot(victim.getX() - this.getX(), victim.getZ() - this.getZ());
            float dmg = KrakenEmpressMath.computeInkWaveDamage(dist, phase);
            if (dmg > 0.0F) {
                victim.hurtServer(serverLevel, this.damageSources().indirectMagic(this, this), dmg);
                applyVisibleBiolumGooCoating(victim, KrakenEmpressMath.INK_BIOLUM_GOO_TICKS, true);
                victim.addEffect(new MobEffectInstance(MobEffects.BLINDNESS, KrakenEmpressMath.INK_BLINDNESS_TICKS, 0), this);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 90, 0), this);
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            for (int i = 0; i < 8; i++) {
                double ang = (Mth.TWO_PI * i) / 8.0;
                double r = 5.2 + (i & 1) * 3.4;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? DEEP_INDIGO_INK_DUST : NEON_CYAN_DUST,
                        this.getX() + Math.cos(ang) * r,
                        this.getY() + 2.0,
                        this.getZ() + Math.sin(ang) * r,
                        1, 0.35, 0.25, 0.35, 0.07
                );
            }
            serverLevel.sendParticles(
                    ParticleTypes.GLOW_SQUID_INK,
                    this.getX(), this.getY() + 2.1, this.getZ(),
                    4, 2.6, 1.2, 2.6, 0.08
            );
        }
    }

    /** Phase 2+: Sustained Abyssal Whirlpool Pull dragging targets spirally into the tentacles. */
    private void tickAbyssalWhirlpool(ServerLevel serverLevel, int phase) {
        if ((this.whirlpoolTicksRemaining % 4) == 0) {
            double radius = KrakenEmpressMath.WHIRLPOOL_RADIUS;
            AABB box = this.getBoundingBox().inflate(radius, 8.0, radius);
            for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
                double dx = this.getX() - victim.getX();
                double dy = (this.getY() + 1.6) - victim.getY();
                double dz = this.getZ() - victim.getZ();
                double dist = Math.hypot(dx, dz);
                if (dist > radius) {
                    continue;
                }
                double kbRes = victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
                double pull = KrakenEmpressMath.computeWhirlpoolPullSpeed(dist, kbRes, phase);
                double swirl = KrakenEmpressMath.computeWhirlpoolSwirlSpeed(dist, phase);
                if (dist > 0.5) {
                    double inv = 1.0 / dist;
                    double ux = dx * inv;
                    double uz = dz * inv;
                    // Perpendicular tangent vector for cyclonic vortex spin
                    double tx = -uz;
                    double tz = ux;
                    double vy = Math.clamp(dy * 0.045, -0.14, 0.16);
                    victim.push(ux * pull + tx * swirl, vy, uz * pull + tz * swirl);
                }
                if (dist <= KrakenEmpressMath.WHIRLPOOL_CRUSH_RADIUS && (this.whirlpoolTicksRemaining % 12) == 0) {
                    victim.hurtServer(
                            serverLevel,
                            this.damageSources().mobAttack(this),
                            KrakenEmpressMath.WHIRLPOOL_TICK_DAMAGE + (phase >= KrakenEmpressMath.PHASE_3 ? 2.0F : 0.0F)
                    );
                    applyVisibleBiolumGooCoating(victim, 140, false);
                }
            }
        }

        if ((this.whirlpoolTicksRemaining % 6) == 0
                && canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            double spin = this.tickCount * 0.45;
            for (int i = 0; i < 8; i++) {
                double ang = spin + (Mth.TWO_PI * i) / 8.0;
                double r = 3.2 + (i % 4) * 2.6;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? NEON_CYAN_DUST : ABYSSAL_VIOLET_DUST,
                        this.getX() + Math.cos(ang) * r,
                        this.getY() + 1.1 + (i % 3) * 0.7,
                        this.getZ() + Math.sin(ang) * r,
                        1, 0.18, 0.18, 0.18, 0.06
                );
            }
        }
    }

    /** Phase 2+: Fires a fanned salvo of bioluminescent {@link KrakenPhosphorOrbEntity} projectiles. */
    private void executePhosphorOrbBarrage(ServerLevel serverLevel, int phase) {
        this.orbBarrageAnimTicks = KrakenEmpressMath.ORB_BARRAGE_ANIM_TICKS;
        this.recoveryTicks = 14;
        serverLevel.broadcastEntityEvent(this, EVENT_ORB_BARRAGE);
        serverLevel.playSound(
                null, this.blockPosition(), ModKrakenBossV3.SOUND_ORB.get(),
                SoundSource.HOSTILE, 1.00F, 0.94F
        );

        LivingEntity target = this.getTarget();
        double baseYaw;
        double aimDy = -0.06;
        double tx = this.getX();
        double ty = this.getY() + 1.8;
        double tz = this.getZ();
        if (target != null && target.isAlive()) {
            tx = target.getX();
            ty = target.getY() + target.getBbHeight() * 0.5;
            tz = target.getZ();
            double dx = tx - this.getX();
            double dz = tz - this.getZ();
            double horiz = Math.max(1.0, Math.hypot(dx, dz));
            baseYaw = Math.atan2(dz, dx);
            aimDy = Math.clamp((ty - (this.getY() + 2.6)) / horiz, -0.55, 0.55);
        } else {
            baseYaw = (this.getYRot() + 90.0F) * Mth.DEG_TO_RAD;
        }

        int count = KrakenEmpressMath.computeOrbBarrageCount(phase);
        float power = phase >= KrakenEmpressMath.PHASE_3 ? 1.18F : 1.0F;
        for (int i = 0; i < count; i++) {
            double spreadYaw = baseYaw + KrakenEmpressMath.computeOrbSpreadYawRad(i, count);
            double dirX = Math.cos(spreadYaw);
            double dirZ = Math.sin(spreadYaw);
            double dirY = aimDy + ((i & 1) == 0 ? 0.04 : -0.03);
            double len = Math.sqrt(dirX * dirX + dirY * dirY + dirZ * dirZ);
            if (len < 1.0E-4) {
                continue;
            }
            KrakenPhosphorOrbEntity orb = new KrakenPhosphorOrbEntity(serverLevel, this, power);
            orb.setPos(
                    this.getX() + dirX * 2.4,
                    this.getY() + 2.6,
                    this.getZ() + dirZ * 2.4
            );
            orb.setDeltaMovement(
                    (dirX / len) * KrakenEmpressMath.ORB_LAUNCH_SPEED,
                    (dirY / len) * KrakenEmpressMath.ORB_LAUNCH_SPEED,
                    (dirZ / len) * KrakenEmpressMath.ORB_LAUNCH_SPEED
            );
            if (target != null && target.isAlive()) {
                orb.setSoftHomingTarget(tx, ty, tz);
            }
            serverLevel.addFreshEntity(orb);
        }
    }

    /** Phase 3 Apex: Initial shockwave burst of Radiant Deep-Trench Tempest. */
    private void executeTempestInitialBurst(ServerLevel serverLevel) {
        this.roarAnimTicks = KrakenEmpressMath.ROAR_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_PHASE_ROAR);
        serverLevel.playSound(
                null, this.blockPosition(), ModKrakenBossV3.SOUND_TEMPEST.get(),
                SoundSource.HOSTILE, 1.09F, 0.94F
        );

        double outerRadius = KrakenEmpressMath.TEMPEST_OUTER_RADIUS;
        AABB box = this.getBoundingBox().inflate(outerRadius, 8.0, outerRadius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double dist = Math.hypot(dx, dz);
            float dmg = KrakenEmpressMath.computeTempestDamage(dist);
            if (dmg > 0.0F) {
                victim.hurtServer(serverLevel, this.damageSources().indirectMagic(this, this), dmg);
                applyVisibleBiolumGooCoating(victim, KrakenEmpressMath.INK_BIOLUM_GOO_TICKS, true);
                victim.addEffect(new MobEffectInstance(MobEffects.BLINDNESS, 80, 0), this);

                double kbRes = victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
                double launch = KrakenEmpressMath.computeTempestLaunchSpeed(dist, kbRes);
                double hDist = Math.max(0.5, dist);
                victim.push((dx / hDist) * launch, 0.52, (dz / hDist) * launch);
            }
        }

        // Launch an 8-orb radiant ring outward across the arena
        for (int i = 0; i < KrakenEmpressMath.TENTACLE_COUNT; i++) {
            double ang = (Mth.TWO_PI * i) / KrakenEmpressMath.TENTACLE_COUNT;
            double cx = Math.cos(ang);
            double cz = Math.sin(ang);
            KrakenPhosphorOrbEntity orb = new KrakenPhosphorOrbEntity(serverLevel, this, 1.15F);
            orb.setPos(this.getX() + cx * 2.8, this.getY() + 2.8, this.getZ() + cz * 2.8);
            orb.setDeltaMovement(cx * 0.95, 0.06, cz * 0.95);
            serverLevel.addFreshEntity(orb);
        }
    }

    /** Phase 3 Apex: Sustained tempest current & bioluminescent storm rings. */
    private void tickRadiantTempest(ServerLevel serverLevel) {
        if ((this.tempestTicksRemaining % 14) == 0 && this.tempestTicksRemaining > 0) {
            double r = KrakenEmpressMath.TEMPEST_INNER_RADIUS + 4.0;
            AABB box = this.getBoundingBox().inflate(r, 7.0, r);
            for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
                double dist = Math.hypot(victim.getX() - this.getX(), victim.getZ() - this.getZ());
                if (dist <= r) {
                    victim.hurtServer(serverLevel, this.damageSources().indirectMagic(this, this), 7.5F);
                    applyVisibleBiolumGooCoating(victim, 180, false);
                }
            }
        }

        if ((this.tempestTicksRemaining % 5) == 0
                && canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            double angleBase = this.tickCount * 0.35;
            for (int i = 0; i < 6; i++) {
                double angInner = angleBase + (Mth.TWO_PI * i) / 6.0;
                double angOuter = -angleBase + (Mth.TWO_PI * i) / 6.0;
                serverLevel.sendParticles(
                        RADIANT_AQUA_DUST,
                        this.getX() + Math.cos(angInner) * 5.5,
                        this.getY() + 2.2,
                        this.getZ() + Math.sin(angInner) * 5.5,
                        1, 0.25, 0.30, 0.25, 0.09
                );
                serverLevel.sendParticles(
                        ABYSSAL_VIOLET_DUST,
                        this.getX() + Math.cos(angOuter) * 12.0,
                        this.getY() + 1.8,
                        this.getZ() + Math.sin(angOuter) * 12.0,
                        1, 0.28, 0.28, 0.28, 0.09
                );
            }
        }
    }

    /**
     * Applies visible pulsing neon cyan-violet bioluminescent goo coating on both vanilla models
     * and FBX avatars via the V3 {@code GooCoatingSyncNetwork} / {@code GooCoatingProfile}
     * bioluminescent synergy ({@code GOO_COATED_BLACK + GLOWING + RUBBERSCREEN}).
     */
    private void applyVisibleBiolumGooCoating(LivingEntity victim, int durationTicks, boolean includeScreen) {
        ModEffectsV2.applyBlackGooCoating(victim, durationTicks, 1);
        victim.addEffect(new MobEffectInstance(MobEffects.GLOWING, durationTicks, 0, false, true, true), this);
        if (includeScreen) {
            ModEffectsV2.applyRubberscreen(victim, Math.min(durationTicks, 140), 0);
        }
    }

    private void faceCurrentTarget() {
        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive()) {
            return;
        }
        double dx = target.getX() - this.getX();
        double dz = target.getZ() - this.getZ();
        if ((dx * dx + dz * dz) > 1.0E-4) {
            float yaw = (float) (Mth.atan2(dz, dx) * (180.0 / Math.PI)) - 90.0F;
            this.setYRot(yaw);
            this.yBodyRot = yaw;
            this.yHeadRot = yaw;
        }
    }

    private void spawnClientAmbientParticles() {
        int phase = getBossPhase();
        int interval = isTempestActive() || isWhirlpoolActive() ? 2 : (phase >= KrakenEmpressMath.PHASE_3 ? 3 : 6);
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ang = this.tickCount * 0.28;
        double rad = isTempestActive() ? 3.8 : 2.2;
        DustParticleOptions dust = switch ((this.tickCount / interval) % 3) {
            case 0 -> NEON_CYAN_DUST;
            case 1 -> ABYSSAL_VIOLET_DUST;
            default -> RADIANT_AQUA_DUST;
        };
        this.level().addParticle(
                dust,
                this.getX() + Math.cos(ang) * rad,
                this.getY() + 1.0 + this.random.nextDouble() * 2.8,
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
        this.lashAnimTicks = KrakenEmpressMath.LASH_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_TENTACLE_LASH);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            applyVisibleBiolumGooCoating(living, 150, false);
            serverLevel.playSound(
                    null, this.blockPosition(), ModKrakenBossV3.SOUND_LASH.get(),
                    SoundSource.HOSTILE, 0.96F, 0.95F
            );
        }
        return hurt;
    }

    // -------------------------------------------------------------------------
    // Ghost-Free Boss Bar, Arena Unseal on Defeat & Persistence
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
        this.bossEvent.setName(buildBossBarTitle(getBossPhase()));
    }

    @Override
    public void die(DamageSource damageSource) {
        super.die(damageSource);
        this.pendingLashTicks = 0;
        this.pendingInkWaveTicks = 0;
        this.pendingWhirlpoolTicks = 0;
        this.whirlpoolTicksRemaining = 0;
        this.pendingOrbBarrageTicks = 0;
        this.pendingTempestTicks = 0;
        this.tempestTicksRemaining = 0;
        setWhirlpoolActive(false);
        setTempestActive(false);
        setWindupProgress(0.0F);

        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            unsealBossArenaOnDefeat(serverLevel);
            serverLevel.playSound(
                    null, this.blockPosition(), ModKrakenBossV3.SOUND_DEATH.get(),
                    SoundSource.HOSTILE, 1.08F, 0.94F
            );
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
                serverLevel.sendParticles(NEON_CYAN_DUST, this.getX(), this.getY() + 2.2, this.getZ(), 6, 1.8, 1.5, 1.8, 0.10);
                serverLevel.sendParticles(ABYSSAL_VIOLET_DUST, this.getX(), this.getY() + 2.2, this.getZ(), 6, 1.8, 1.5, 1.8, 0.10);
            }
        }
    }

    private void unsealBossArenaOnDefeat(ServerLevel serverLevel) {
        BlockPos center = this.arenaAnchorPos != null ? this.arenaAnchorPos : this.blockPosition();
        BlockPos cornerA = center.offset(
                -KrakenEmpressMath.ARENA_UNSEAL_HALF_XZ,
                -KrakenEmpressMath.ARENA_UNSEAL_BELOW_Y,
                -KrakenEmpressMath.ARENA_UNSEAL_HALF_XZ
        );
        BlockPos cornerB = center.offset(
                KrakenEmpressMath.ARENA_UNSEAL_HALF_XZ,
                KrakenEmpressMath.ARENA_UNSEAL_ABOVE_Y,
                KrakenEmpressMath.ARENA_UNSEAL_HALF_XZ
        );
        int unsealed = ArenaSealedTrimBlock.unsealArenaBox(serverLevel, cornerA, cornerB);
        if (this.arenaAnchorPos != null && !this.arenaAnchorPos.closerThan(this.blockPosition(), 16.0)) {
            BlockPos fb = this.blockPosition();
            unsealed += ArenaSealedTrimBlock.unsealArenaBox(
                    serverLevel,
                    fb.offset(-KrakenEmpressMath.ARENA_UNSEAL_HALF_XZ, -KrakenEmpressMath.ARENA_UNSEAL_BELOW_Y, -KrakenEmpressMath.ARENA_UNSEAL_HALF_XZ),
                    fb.offset(KrakenEmpressMath.ARENA_UNSEAL_HALF_XZ, KrakenEmpressMath.ARENA_UNSEAL_ABOVE_Y, KrakenEmpressMath.ARENA_UNSEAL_HALF_XZ)
            );
        }

        if (unsealed > 0) {
            Component msg = Component.translatable("message.latexcraft.v3_abyssal_kraken_empress.arena_unsealed")
                    .withStyle(ChatFormatting.AQUA, ChatFormatting.BOLD);
            double maxDistSq = KrakenEmpressMath.ANNOUNCEMENT_RADIUS * KrakenEmpressMath.ANNOUNCEMENT_RADIUS;
            for (ServerPlayer player : serverLevel.players()) {
                if (player.distanceToSqr(center.getX() + 0.5, center.getY() + 0.5, center.getZ() + 0.5) <= maxDistSq) {
                    player.sendOverlayMessage(msg);
                }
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
        output.putInt(TAG_PHASE, getBossPhase());
        output.putInt(TAG_LASH_CD, Math.max(0, this.lashCooldown));
        output.putInt(TAG_INK_CD, Math.max(0, this.inkWaveCooldown));
        output.putInt(TAG_WHIRL_CD, Math.max(0, this.whirlpoolCooldown));
        output.putInt(TAG_ORB_CD, Math.max(0, this.orbBarrageCooldown));
        output.putInt(TAG_TEMPEST_CD, Math.max(0, this.tempestCooldown));
        if (this.arenaAnchorPos != null) {
            output.putInt(TAG_HAS_ANCHOR, 1);
            output.putInt(TAG_ANCHOR_X, this.arenaAnchorPos.getX());
            output.putInt(TAG_ANCHOR_Y, this.arenaAnchorPos.getY());
            output.putInt(TAG_ANCHOR_Z, this.arenaAnchorPos.getZ());
        } else {
            output.putInt(TAG_HAS_ANCHOR, 0);
        }
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        int phase = Math.clamp(input.getIntOr(TAG_PHASE, KrakenEmpressMath.PHASE_1), KrakenEmpressMath.PHASE_1, KrakenEmpressMath.PHASE_3);
        setBossPhase(phase);
        this.bossEvent.setName(buildBossBarTitle(phase));
        this.bossEvent.setCreateWorldFog(phase >= KrakenEmpressMath.PHASE_3);
        this.lashCooldown = Math.clamp(input.getIntOr(TAG_LASH_CD, 44), 0, 240);
        this.inkWaveCooldown = Math.clamp(input.getIntOr(TAG_INK_CD, 78), 0, 260);
        this.whirlpoolCooldown = Math.clamp(input.getIntOr(TAG_WHIRL_CD, 95), 0, 280);
        this.orbBarrageCooldown = Math.clamp(input.getIntOr(TAG_ORB_CD, 68), 0, 240);
        this.tempestCooldown = Math.clamp(input.getIntOr(TAG_TEMPEST_CD, 120), 0, 300);
        if (input.getIntOr(TAG_HAS_ANCHOR, 0) != 0) {
            this.arenaAnchorPos = new BlockPos(
                    input.getIntOr(TAG_ANCHOR_X, this.blockPosition().getX()),
                    input.getIntOr(TAG_ANCHOR_Y, this.blockPosition().getY()),
                    input.getIntOr(TAG_ANCHOR_Z, this.blockPosition().getZ())
            );
        } else {
            this.arenaAnchorPos = null;
        }
        this.pendingLashTicks = 0;
        this.pendingInkWaveTicks = 0;
        this.pendingWhirlpoolTicks = 0;
        this.whirlpoolTicksRemaining = 0;
        this.pendingOrbBarrageTicks = 0;
        this.pendingTempestTicks = 0;
        this.tempestTicksRemaining = 0;
        setWhirlpoolActive(false);
        setTempestActive(false);
        setWindupProgress(0.0F);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(KrakenEmpressMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
    }

    // -------------------------------------------------------------------------
    // Boss Immunities & LatexSoundThrottle-Calibrated Audio
    // -------------------------------------------------------------------------

    @Override
    public boolean isPushedByFluid(Fluid fluid) {
        return false;
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource damageSource) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // 3D aquatic/amphibious boss: immune to fall impact damage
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
        return ModKrakenBossV3.SOUND_AMBIENT.get();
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
        return ModKrakenBossV3.SOUND_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModKrakenBossV3.SOUND_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModKrakenBossV3.SOUND_LASH.get(), 0.35F, 0.72F + this.random.nextFloat() * 0.14F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.82F;
    }

    // -------------------------------------------------------------------------
    // 3D Aquatic + Amphibious Combat & Patrol AI Goals
    // -------------------------------------------------------------------------

    private static final class Kraken3DAquaticCombatGoal extends Goal {
        private final AbyssalKrakenEmpressEntity kraken;
        private int meleeCooldown;
        private int strafeFlipTimer;
        private float strafeSign = 1.0F;

        private Kraken3DAquaticCombatGoal(AbyssalKrakenEmpressEntity kraken) {
            this.kraken = kraken;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.kraken.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.kraken.getTarget();
            return target != null && target.isAlive() && this.kraken.distanceToSqr(target) <= 64.0 * 64.0;
        }

        @Override
        public void start() {
            this.meleeCooldown = 14;
            this.strafeFlipTimer = 60;
        }

        @Override
        public void tick() {
            LivingEntity target = this.kraken.getTarget();
            if (target == null) {
                return;
            }
            if (this.meleeCooldown > 0) {
                this.meleeCooldown--;
            }
            if (--this.strafeFlipTimer <= 0) {
                this.strafeFlipTimer = 60 + this.kraken.random.nextInt(50);
                this.strafeSign = -this.strafeSign;
            }

            this.kraken.getLookControl().setLookAt(target, 22.0F, 22.0F);
            this.kraken.faceCurrentTarget();

            double dx = target.getX() - this.kraken.getX();
            double dy = (target.getY() + 1.8) - this.kraken.getY();
            double dz = target.getZ() - this.kraken.getZ();
            double horizSq = dx * dx + dz * dz;
            double horiz = Math.sqrt(Math.max(1.0E-4, horizSq));

            int phase = this.kraken.getBossPhase();
            double speedBoost = this.kraken.isSyncedInLiquid() ? 1.18 : 0.94;
            double phaseMult = 1.0 + (phase - 1) * 0.14;
            double desiredRange = phase >= KrakenEmpressMath.PHASE_2 ? 7.5 : 5.2;

            // 3D aquatic orbital gliding around target with smooth altitude tracking
            double radialFactor = horiz > desiredRange + 1.5 ? 1.0 : (horiz < desiredRange - 1.8 ? -0.35 : 0.18);
            double ux = dx / horiz;
            double uz = dz / horiz;
            double tx = -uz * this.strafeSign;
            double tz = ux * this.strafeSign;

            double accel = 0.045 * speedBoost * phaseMult;
            Vec3 vel = this.kraken.getDeltaMovement();
            double nx = Math.clamp(vel.x + (ux * radialFactor + tx * 0.55) * accel, -0.44, 0.44);
            double ny = Math.clamp(vel.y + Math.clamp(dy * 0.035, -0.06, 0.08), -0.22, 0.24);
            double nz = Math.clamp(vel.z + (uz * radialFactor + tz * 0.55) * accel, -0.44, 0.44);
            this.kraken.setDeltaMovement(nx, ny, nz);

            // Direct tentacle crush attack when in melee reach
            if (this.meleeCooldown <= 0
                    && this.kraken.distanceToSqr(target) <= 6.2 * 6.2
                    && this.kraken.level() instanceof ServerLevel sl) {
                this.kraken.doHurtTarget(sl, target);
                this.meleeCooldown = phase >= KrakenEmpressMath.PHASE_3 ? 22 : 28;
            }
        }
    }

    private static final class Kraken3DPatrolSwimGoal extends Goal {
        private final AbyssalKrakenEmpressEntity kraken;
        private int driftTimer;
        private double dirX;
        private double dirY;
        private double dirZ;

        private Kraken3DPatrolSwimGoal(AbyssalKrakenEmpressEntity kraken) {
            this.kraken = kraken;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.kraken.getTarget() == null;
        }

        @Override
        public void start() {
            this.driftTimer = 10;
            chooseDriftVector();
        }

        @Override
        public void tick() {
            if (--this.driftTimer <= 0) {
                this.driftTimer = 46;
                chooseDriftVector();
                double thrust = this.kraken.isSyncedInLiquid() ? 0.22 : 0.14;
                this.kraken.setDeltaMovement(this.dirX * thrust, this.dirY * thrust, this.dirZ * thrust);
            }
        }

        private void chooseDriftVector() {
            BlockPos anchor = this.kraken.getArenaAnchor();
            if (anchor != null && this.kraken.distanceToSqr(anchor.getX() + 0.5, anchor.getY() + 3.0, anchor.getZ() + 0.5) > 22.0 * 22.0) {
                double dx = (anchor.getX() + 0.5) - this.kraken.getX();
                double dy = (anchor.getY() + 3.5) - this.kraken.getY();
                double dz = (anchor.getZ() + 0.5) - this.kraken.getZ();
                double len = Math.max(1.0E-4, Math.sqrt(dx * dx + dy * dy + dz * dz));
                this.dirX = dx / len;
                this.dirY = dy / len;
                this.dirZ = dz / len;
                return;
            }
            double ang = this.kraken.random.nextDouble() * Mth.TWO_PI;
            this.dirX = Math.cos(ang) * 0.85;
            this.dirZ = Math.sin(ang) * 0.85;
            this.dirY = (this.kraken.random.nextDouble() - 0.48) * 0.35;
        }
    }
}
