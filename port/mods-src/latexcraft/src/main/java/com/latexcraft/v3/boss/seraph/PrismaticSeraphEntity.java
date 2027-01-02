package com.latexcraft.v3.boss.seraph;

import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.blocks.structure.ArenaSealedTrimBlock;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.List;
import java.util.function.Predicate;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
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
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.ai.navigation.FlyingPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import org.jetbrains.annotations.Nullable;

/**
 * Giant Boss #5: {@code latexcraft:v3_prismatic_seraph} — <b>Prismatic Resin Seraph</b>.
 *
 * <p>Towering multi-winged crystalline flying boss ({@code 880 HP}, {@code 15} armor, true 3D
 * hovering/swooping flight AI, custom violet-prismatic {@link ServerBossEvent} bar) with 3 phases:
 * <ul>
 *   <li><b>Phase 1 (&gt; 65% HP):</b> Prismatic Shard Fan Barrage + Radiant Lance Dash.</li>
 *   <li><b>Phase 2 (&lt;= 65% HP):</b> Orbital Crystal Ring Laser Sweep + Refractive Clone Decoy
 *       particles (plus escalated Phase 1 attacks).</li>
 *   <li><b>Phase 3 (&lt;= 30% HP):</b> Supernova Dive-Slam + Sanctum Arena Unseal
 *       ({@link ArenaSealedTrimBlock#unsealArenaBox} on defeat).</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe (zero client imports), zero natural biome spawns, zero-GC hot
 * path, calibrated custom {@code v3_seraph_*} audio with {@link LatexSoundThrottle} gating.
 */
public final class PrismaticSeraphEntity extends Monster {

    public static final String ENTITY_ID = PrismaticSeraphIds.ENTITY_ID;

    private static final byte EVENT_PHASE_SHIFT = 60;
    private static final byte EVENT_SUPERNOVA_IMPACT = 61;
    private static final byte EVENT_LANCE_STRIKE = 62;

    private static final String TAG_PHASE = "SeraphPhase";
    private static final String TAG_SHARD_CD = "SeraphShardCd";
    private static final String TAG_LANCE_CD = "SeraphLanceCd";
    private static final String TAG_LASER_CD = "SeraphLaserCd";
    private static final String TAG_DECOY_CD = "SeraphDecoyCd";
    private static final String TAG_SUPERNOVA_CD = "SeraphSupernovaCd";
    private static final String TAG_HAS_ANCHOR = "SeraphHasArenaAnchor";
    private static final String TAG_ANCHOR_X = "SeraphArenaX";
    private static final String TAG_ANCHOR_Y = "SeraphArenaY";
    private static final String TAG_ANCHOR_Z = "SeraphArenaZ";

    // Pre-allocated Bliss-safe iridescent particle options (zero per-tick heap allocations)
    private static final DustParticleOptions PRISM_VIOLET_DUST =
            new DustParticleOptions(PrismaticSeraphMath.PRISM_VIOLET_RGB, 1.35F);
    private static final DustParticleOptions PRISM_CYAN_DUST =
            new DustParticleOptions(PrismaticSeraphMath.PRISM_CYAN_RGB, 1.25F);
    private static final DustParticleOptions PRISM_ROSE_DUST =
            new DustParticleOptions(PrismaticSeraphMath.PRISM_ROSE_RGB, 1.25F);
    private static final DustParticleOptions PRISM_GOLD_DUST =
            new DustParticleOptions(PrismaticSeraphMath.PRISM_GOLD_RGB, 1.20F);
    private static final DustParticleOptions RESIN_OBSIDIAN_DUST =
            new DustParticleOptions(PrismaticSeraphMath.RESIN_OBSIDIAN_RGB, 1.30F);

    private static final EntityDataAccessor<Integer> DATA_PHASE =
            SynchedEntityData.defineId(PrismaticSeraphEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ACTION_STATE =
            SynchedEntityData.defineId(PrismaticSeraphEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ACTION_TIMER =
            SynchedEntityData.defineId(PrismaticSeraphEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Float> DATA_BANK_ROLL =
            SynchedEntityData.defineId(PrismaticSeraphEntity.class, EntityDataSerializers.FLOAT);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> validTargetPredicate = this::isValidHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(4);
    private final BlockPos.MutableBlockPos scratchProbePos = new BlockPos.MutableBlockPos();

    private int currentPhase = PrismaticSeraphMath.PHASE_1;
    private int shardBarrageCooldown = 48;
    private int lanceDashCooldown = 72;
    private int laserSweepCooldown = 92;
    private int decoyCooldown = 110;
    private int supernovaCooldown = 100;
    private int recoveryTicks = 0;

    private int activeActionState = PrismaticSeraphMath.ACTION_IDLE;
    private int activeActionElapsed = 0;

    // Scalar combat anchors (zero Vec3 allocations in hot paths)
    private double aimX;
    private double aimY;
    private double aimZ;
    private double dashDirX;
    private double dashDirY;
    private double dashDirZ;
    private double laserSweepAngle;
    private double decoyRingAngle;
    private double decoyOriginX;
    private double decoyOriginY;
    private double decoyOriginZ;
    private double cachedGroundY = Double.NaN;

    // Recorded Prismatic Spire Sanctum arena center for ArenaSealedTrimBlock.unsealArenaBox on defeat
    private boolean hasArenaAnchor = false;
    private int arenaAnchorX;
    private int arenaAnchorY;
    private int arenaAnchorZ;
    private boolean arenaUnsealedOnDeath = false;

    // Client + server animation timers synced via 1-byte broadcastEntityEvent
    private int phaseShiftAnimTicks = 0;
    private int supernovaImpactAnimTicks = 0;
    private int lanceStrikeAnimTicks = 0;

    private float lastSyncedBossProgress = -1.0F;
    private int lastBurstTick = -10;

    public PrismaticSeraphEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = PrismaticSeraphMath.EXPERIENCE_REWARD;
        this.moveControl = new FlyingMoveControl<>(this, 28, true);
        this.setNoGravity(true);
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                this.getDisplayName(),
                BossEvent.BossBarColor.PURPLE,
                BossEvent.BossBarOverlay.NOTCHED_12
        );
        this.bossEvent.setDarkenScreen(false);
        this.bossEvent.setCreateWorldFog(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, PrismaticSeraphMath.MAX_HEALTH)
                .add(Attributes.ARMOR, PrismaticSeraphMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, PrismaticSeraphMath.ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, PrismaticSeraphMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, PrismaticSeraphMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, PrismaticSeraphMath.MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, PrismaticSeraphMath.FLYING_SPEED)
                .add(Attributes.FOLLOW_RANGE, PrismaticSeraphMath.FOLLOW_RANGE);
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
        builder.define(DATA_PHASE, PrismaticSeraphMath.PHASE_1);
        builder.define(DATA_ACTION_STATE, PrismaticSeraphMath.ACTION_IDLE);
        builder.define(DATA_ACTION_TIMER, 0);
        builder.define(DATA_BANK_ROLL, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new SeraphAerialFlightGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 36.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 8, true, false, null));
    }

    /** Records the Prismatic Spire Sanctum altar coordinates for arena unsealing on defeat. */
    public void bindArenaAnchor(BlockPos altarPos) {
        if (altarPos == null) {
            return;
        }
        this.hasArenaAnchor = true;
        this.arenaAnchorX = altarPos.getX();
        this.arenaAnchorY = altarPos.getY();
        this.arenaAnchorZ = altarPos.getZ();
    }

    public boolean hasArenaAnchor() {
        return this.hasArenaAnchor;
    }

    // -------------------------------------------------------------------------
    // Change-Guarded SynchedEntityData & Client Animation Accessors
    // -------------------------------------------------------------------------

    private void setSyncedInt(EntityDataAccessor<Integer> key, int value) {
        if (this.entityData.get(key) != value) {
            this.entityData.set(key, value);
        }
    }

    private void setSyncedBankRoll(float roll) {
        float clamped = Float.isFinite(roll) ? Math.clamp(roll, -0.65F, 0.65F) : 0.0F;
        float quantized = Math.round(clamped * 16.0F) / 16.0F;
        if (Math.abs(this.entityData.get(DATA_BANK_ROLL) - quantized) >= 0.04F) {
            this.entityData.set(DATA_BANK_ROLL, quantized);
        }
    }

    public int getPhase() {
        return Math.clamp(this.entityData.get(DATA_PHASE), PrismaticSeraphMath.PHASE_1, PrismaticSeraphMath.PHASE_3);
    }

    public int getActionState() {
        return Math.clamp(
                this.entityData.get(DATA_ACTION_STATE),
                PrismaticSeraphMath.ACTION_IDLE,
                PrismaticSeraphMath.ACTION_SUPERNOVA_DIVE
        );
    }

    public int getActionTimerTicks() {
        return Math.max(0, this.entityData.get(DATA_ACTION_TIMER));
    }

    public float getBankRoll() {
        float raw = this.entityData.get(DATA_BANK_ROLL);
        return Float.isFinite(raw) ? Math.clamp(raw, -0.65F, 0.65F) : 0.0F;
    }

    public float getActionProgress(float partialTick) {
        int state = getActionState();
        int rem = getActionTimerTicks();
        if (state == PrismaticSeraphMath.ACTION_IDLE || rem <= 0) {
            return 0.0F;
        }
        float maxTicks = switch (state) {
            case PrismaticSeraphMath.ACTION_SHARD_BARRAGE -> PrismaticSeraphMath.SHARD_BARRAGE_TOTAL_TICKS;
            case PrismaticSeraphMath.ACTION_LANCE_DASH -> PrismaticSeraphMath.LANCE_DASH_TOTAL_TICKS;
            case PrismaticSeraphMath.ACTION_LASER_SWEEP -> PrismaticSeraphMath.LASER_SWEEP_TOTAL_TICKS;
            case PrismaticSeraphMath.ACTION_REFRACTIVE_DECOYS -> PrismaticSeraphMath.DECOY_DURATION_TICKS;
            case PrismaticSeraphMath.ACTION_SUPERNOVA_ASCENT -> PrismaticSeraphMath.SUPERNOVA_ASCENT_TICKS;
            case PrismaticSeraphMath.ACTION_SUPERNOVA_DIVE -> PrismaticSeraphMath.SUPERNOVA_DIVE_MAX_TICKS;
            default -> 20.0F;
        };
        float remaining = Math.max(0.0F, (float) rem - partialTick);
        return Math.clamp(1.0F - (remaining / maxTicks), 0.0F, 1.0F);
    }

    public float getPhaseShiftProgress(float partialTick) {
        return animProgress(this.phaseShiftAnimTicks, PrismaticSeraphMath.PHASE_SHIFT_ANIM_TICKS, partialTick);
    }

    public float getSupernovaImpactProgress(float partialTick) {
        return animProgress(this.supernovaImpactAnimTicks, 24, partialTick);
    }

    public float getLanceStrikeProgress(float partialTick) {
        return animProgress(this.lanceStrikeAnimTicks, 18, partialTick);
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
        if (id == EVENT_PHASE_SHIFT) {
            this.phaseShiftAnimTicks = PrismaticSeraphMath.PHASE_SHIFT_ANIM_TICKS;
        } else if (id == EVENT_SUPERNOVA_IMPACT) {
            this.supernovaImpactAnimTicks = 24;
        } else if (id == EVENT_LANCE_STRIKE) {
            this.lanceStrikeAnimTicks = 18;
        } else {
            super.handleEntityEvent(id);
        }
    }

    // -------------------------------------------------------------------------
    // Main Tick & 3-Phase Crystalline Flying Boss Choreography (Zero-GC)
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.phaseShiftAnimTicks > 0) {
            this.phaseShiftAnimTicks--;
        }
        if (this.supernovaImpactAnimTicks > 0) {
            this.supernovaImpactAnimTicks--;
        }
        if (this.lanceStrikeAnimTicks > 0) {
            this.lanceStrikeAnimTicks--;
        }
        if (this.level().isClientSide()) {
            spawnClientAmbientParticles();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel level) {
        super.customServerAiStep(level);

        this.setNoGravity(true);
        this.fallDistance = 0.0F;

        if (!this.hasArenaAnchor) {
            bindArenaAnchor(this.blockPosition());
        }
        if (Double.isNaN(this.cachedGroundY) || (this.tickCount % 10) == 0) {
            this.cachedGroundY = sampleGroundY(level, this.getX(), this.getZ());
        }
        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(level);
        }

        // Boss bar sync + 3-Phase transitions (<= 65% HP -> Phase 2, <= 30% HP -> Phase 3)
        float hpFrac = PrismaticSeraphMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);

        int desiredPhase = PrismaticSeraphMath.phaseForHealth(this.getHealth(), this.getMaxHealth());
        if (desiredPhase > this.currentPhase) {
            transitionToPhase(level, desiredPhase);
        }

        // Subtle refractive decoy shimmer wisps during Phase 2 & 3 aerial flight
        if (this.currentPhase >= PrismaticSeraphMath.PHASE_2
                && this.activeActionState == PrismaticSeraphMath.ACTION_IDLE
                && (this.tickCount % 18) == 0
                && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            spawnPassiveDecoyShimmer(level);
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive()) {
            if (this.activeActionState != PrismaticSeraphMath.ACTION_IDLE) {
                resetActiveAction();
            }
            return;
        }

        if (this.recoveryTicks > 0) {
            this.recoveryTicks--;
        }

        if (this.activeActionState != PrismaticSeraphMath.ACTION_IDLE) {
            tickActiveAction(level, target);
            return;
        }

        // Tick ability cooldowns
        if (this.shardBarrageCooldown > 0) {
            this.shardBarrageCooldown--;
        }
        if (this.lanceDashCooldown > 0) {
            this.lanceDashCooldown--;
        }
        if (this.currentPhase >= PrismaticSeraphMath.PHASE_2) {
            if (this.laserSweepCooldown > 0) {
                this.laserSweepCooldown--;
            }
            if (this.decoyCooldown > 0) {
                this.decoyCooldown--;
            }
        }
        if (this.currentPhase >= PrismaticSeraphMath.PHASE_3 && this.supernovaCooldown > 0) {
            this.supernovaCooldown--;
        }

        if (this.recoveryTicks > 0) {
            return;
        }

        double distSq = this.distanceToSqr(target);

        // Phase 3 Signature: Supernova Dive-Slam
        if (this.currentPhase >= PrismaticSeraphMath.PHASE_3
                && this.supernovaCooldown <= 0
                && distSq <= sq(32.0)) {
            startSupernovaAscent(level, target);
            return;
        }

        // Phase 2+ Signature: Orbital Crystal Ring Laser Sweep
        if (this.currentPhase >= PrismaticSeraphMath.PHASE_2
                && this.laserSweepCooldown <= 0
                && distSq <= sq(22.0)) {
            startOrbitalLaserSweep(level, target);
            return;
        }

        // Phase 2+ Signature: Refractive Clone Decoy Formation + Sidestep Barrage
        if (this.currentPhase >= PrismaticSeraphMath.PHASE_2
                && this.decoyCooldown <= 0
                && distSq <= sq(28.0)) {
            startRefractiveDecoys(level, target);
            return;
        }

        // Phase 1+ Signature: Radiant Lance Dash
        if (this.lanceDashCooldown <= 0
                && distSq >= sq(5.0)
                && distSq <= sq(26.0)) {
            startLanceDash(level, target);
            return;
        }

        // Phase 1+ Signature: Prismatic Shard Fan Barrage
        if (this.shardBarrageCooldown <= 0 && distSq <= sq(36.0)) {
            startShardBarrage(level, target);
        }
    }

    private void transitionToPhase(ServerLevel level, int newPhase) {
        this.currentPhase = Math.clamp(newPhase, PrismaticSeraphMath.PHASE_1, PrismaticSeraphMath.PHASE_3);
        resetActiveAction();
        this.recoveryTicks = 18;
        setSyncedInt(DATA_PHASE, this.currentPhase);
        this.phaseShiftAnimTicks = PrismaticSeraphMath.PHASE_SHIFT_ANIM_TICKS;
        level.broadcastEntityEvent(this, EVENT_PHASE_SHIFT);

        if (this.currentPhase >= PrismaticSeraphMath.PHASE_2) {
            this.bossEvent.setDarkenScreen(true);
            this.laserSweepCooldown = Math.min(this.laserSweepCooldown, 28);
            this.decoyCooldown = Math.min(this.decoyCooldown, 55);
        }
        if (this.currentPhase >= PrismaticSeraphMath.PHASE_3) {
            this.bossEvent.setCreateWorldFog(true);
            this.supernovaCooldown = 26;
        }

        this.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, 120, 0, false, false));
        float pitch = this.currentPhase >= PrismaticSeraphMath.PHASE_3 ? 1.14F : 0.96F;
        level.playSound(
                null,
                this.blockPosition(),
                ModPrismaticSeraphBossV3.SOUND_PHASE_SHIFT.get(),
                SoundSource.HOSTILE,
                LatexSoundThrottle.clampBossVolume(1.10F),
                pitch
        );

        // Radial crystal shockwave on phase shift
        applyRadialPulse(level, 8.5, this.currentPhase >= PrismaticSeraphMath.PHASE_3 ? 14.0F : 10.0F, 1.55);
        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            spawnPrismaticRing(level, this.getX(), this.getY() + 1.8, this.getZ(), 5.5, 16);
            level.sendParticles(ParticleTypes.END_ROD, this.getX(), this.getY() + 2.4, this.getZ(), 20, 1.4, 1.4, 1.4, 0.14);
        }
    }

    private void startAction(int state, int durationTicks) {
        this.activeActionState = state;
        this.activeActionElapsed = 0;
        setSyncedInt(DATA_ACTION_STATE, state);
        setSyncedInt(DATA_ACTION_TIMER, durationTicks);
    }

    private void resetActiveAction() {
        this.activeActionState = PrismaticSeraphMath.ACTION_IDLE;
        this.activeActionElapsed = 0;
        setSyncedInt(DATA_ACTION_STATE, PrismaticSeraphMath.ACTION_IDLE);
        setSyncedInt(DATA_ACTION_TIMER, 0);
        setSyncedBankRoll(0.0F);
    }

    private void tickActiveAction(ServerLevel level, LivingEntity target) {
        this.activeActionElapsed++;
        int rem = Math.max(0, this.entityData.get(DATA_ACTION_TIMER) - 1);
        setSyncedInt(DATA_ACTION_TIMER, rem);

        switch (this.activeActionState) {
            case PrismaticSeraphMath.ACTION_SHARD_BARRAGE -> tickShardBarrage(level, target, rem);
            case PrismaticSeraphMath.ACTION_LANCE_DASH -> tickLanceDash(level, target, rem);
            case PrismaticSeraphMath.ACTION_LASER_SWEEP -> tickOrbitalLaserSweep(level, target, rem);
            case PrismaticSeraphMath.ACTION_REFRACTIVE_DECOYS -> tickRefractiveDecoys(level, target, rem);
            case PrismaticSeraphMath.ACTION_SUPERNOVA_ASCENT -> tickSupernovaAscent(level, target, rem);
            case PrismaticSeraphMath.ACTION_SUPERNOVA_DIVE -> tickSupernovaDive(level, target, rem);
            default -> resetActiveAction();
        }
    }

    // -------------------------------------------------------------------------
    // Phase 1+ Ability 1: Prismatic Shard Fan Barrage
    // -------------------------------------------------------------------------

    private void startShardBarrage(ServerLevel level, LivingEntity target) {
        startAction(PrismaticSeraphMath.ACTION_SHARD_BARRAGE, PrismaticSeraphMath.SHARD_BARRAGE_TOTAL_TICKS);
        this.aimX = target.getX();
        this.aimY = target.getEyeY();
        this.aimZ = target.getZ();
        facePoint(this.aimX, this.aimZ);
        level.playSound(
                null,
                this.blockPosition(),
                ModPrismaticSeraphBossV3.SOUND_SHARD_BARRAGE.get(),
                SoundSource.HOSTILE,
                LatexSoundThrottle.clampBossVolume(0.96F),
                0.96F + (this.currentPhase - 1) * 0.08F
        );
    }

    private void tickShardBarrage(ServerLevel level, LivingEntity target, int remaining) {
        this.aimX = target.getX();
        this.aimY = target.getEyeY();
        this.aimZ = target.getZ();
        facePoint(this.aimX, this.aimZ);
        dampenVelocity(0.84);

        if (this.activeActionElapsed < PrismaticSeraphMath.SHARD_BARRAGE_TELEGRAPH_TICKS) {
            if ((this.activeActionElapsed % 4) == 0 && canEmitServerBurst()
                    && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
                spawnPrismaticRing(level, this.getX(), this.getY() + 2.4, this.getZ(), 2.6, 8);
            }
            return;
        }
        if (this.activeActionElapsed == PrismaticSeraphMath.SHARD_BARRAGE_TELEGRAPH_TICKS) {
            launchPrismaticShardFan(level, this.aimX, this.aimY, this.aimZ);
        }
        if (remaining <= 0) {
            this.shardBarrageCooldown = PrismaticSeraphMath.shardBarrageCooldown(this.currentPhase);
            this.recoveryTicks = PrismaticSeraphMath.GLOBAL_RECOVERY_TICKS;
            resetActiveAction();
        }
    }

    private void launchPrismaticShardFan(ServerLevel level, double tx, double ty, double tz) {
        double ox = this.getX();
        double oy = this.getY() + 2.65;
        double oz = this.getZ();
        double dx = tx - ox;
        double dy = ty - oy;
        double dz = tz - oz;
        double horiz = Math.max(0.5, Math.hypot(dx, dz));
        double baseYaw = Math.atan2(dz, dx);
        double pitchSin = Math.clamp(dy / Math.max(0.5, Math.sqrt(dx * dx + dy * dy + dz * dz)), -0.78, 0.78);
        double pitchCos = Math.sqrt(Math.max(0.05, 1.0 - pitchSin * pitchSin));

        int count = PrismaticSeraphMath.shardFanCount(this.currentPhase);
        double speed = PrismaticSeraphMath.shardSpeed(this.currentPhase);
        float dmg = PrismaticSeraphMath.shardDamage(this.currentPhase);

        for (int i = 0; i < count; i++) {
            double ang = baseYaw + PrismaticSeraphMath.shardFanAngleOffsetRad(this.currentPhase, i);
            double vx = Math.cos(ang) * pitchCos * speed;
            double vy = pitchSin * speed;
            double vz = Math.sin(ang) * pitchCos * speed;

            PrismaticShardProjectile shard = new PrismaticShardProjectile(
                    level,
                    this,
                    ox + Math.cos(ang) * 1.4,
                    oy,
                    oz + Math.sin(ang) * 1.4,
                    i,
                    dmg
            );
            shard.setDeltaMovement(vx, vy, vz);
            level.addFreshEntity(shard);
        }
        if (level.hasNearbyAlivePlayer(ox, oy, oz, 64.0)) {
            level.sendParticles(ParticleTypes.END_ROD, ox, oy, oz, 10, 0.8, 0.5, 0.8, 0.12);
        }
    }

    // -------------------------------------------------------------------------
    // Phase 1+ Ability 2: Radiant Lance Dash
    // -------------------------------------------------------------------------

    private void startLanceDash(ServerLevel level, LivingEntity target) {
        startAction(PrismaticSeraphMath.ACTION_LANCE_DASH, PrismaticSeraphMath.LANCE_DASH_TOTAL_TICKS);
        this.aimX = target.getX();
        this.aimY = target.getY() + 0.8;
        this.aimZ = target.getZ();
        facePoint(this.aimX, this.aimZ);
        level.playSound(
                null,
                this.blockPosition(),
                ModPrismaticSeraphBossV3.SOUND_WING_SURGE.get(),
                SoundSource.HOSTILE,
                LatexSoundThrottle.clampBossVolume(0.98F),
                1.05F
        );
    }

    private void tickLanceDash(ServerLevel level, LivingEntity target, int remaining) {
        if (this.activeActionElapsed < PrismaticSeraphMath.LANCE_DASH_TELEGRAPH_TICKS) {
            // Track target during lance windup and emit crisp lance aim telegraph
            this.aimX = target.getX();
            this.aimY = target.getY() + 0.7;
            this.aimZ = target.getZ();
            facePoint(this.aimX, this.aimZ);
            dampenVelocity(0.75);
            if ((this.activeActionElapsed % 4) == 0 && canEmitServerBurst()
                    && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
                emitRayParticles(level, this.getX(), this.getY() + 2.0, this.getZ(),
                        this.aimX, this.aimY + 0.6, this.aimZ, PRISM_CYAN_DUST, 6);
            }
            return;
        }

        if (this.activeActionElapsed == PrismaticSeraphMath.LANCE_DASH_TELEGRAPH_TICKS) {
            double dx = this.aimX - this.getX();
            double dy = this.aimY - this.getY();
            double dz = this.aimZ - this.getZ();
            double len = Math.max(0.5, Math.sqrt(dx * dx + dy * dy + dz * dz));
            double spd = PrismaticSeraphMath.lanceDashSpeed(this.currentPhase);
            this.dashDirX = (dx / len) * spd;
            this.dashDirY = Math.clamp((dy / len) * spd, -0.75, 0.75);
            this.dashDirZ = (dz / len) * spd;
            this.lanceStrikeAnimTicks = 18;
            level.broadcastEntityEvent(this, EVENT_LANCE_STRIKE);
            level.playSound(
                    null,
                    this.blockPosition(),
                    ModPrismaticSeraphBossV3.SOUND_WING_SURGE.get(),
                    SoundSource.HOSTILE,
                    LatexSoundThrottle.clampBossVolume(1.06F),
                    0.82F
            );
        }

        this.setDeltaMovement(this.dashDirX, this.dashDirY, this.dashDirZ);
        setSyncedBankRoll(0.32F);

        if ((this.activeActionElapsed % 2) == 0
                && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            level.sendParticles(PRISM_CYAN_DUST, this.getX(), this.getY() + 2.0, this.getZ(), 3, 0.4, 0.4, 0.4, 0.04);
            level.sendParticles(PRISM_VIOLET_DUST, this.getX(), this.getY() + 2.0, this.getZ(), 2, 0.5, 0.5, 0.5, 0.05);
        }

        // Piercing lance collision check along dash trajectory
        double r = PrismaticSeraphMath.LANCE_DASH_HIT_RADIUS;
        float dmg = PrismaticSeraphMath.lanceDashDamage(this.currentPhase);
        AABB hitBox = this.getBoundingBox().inflate(r, 1.5, r);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, hitBox, this.validTargetPredicate)) {
            if (victim.hurtServer(level, this.damageSources().mobAttack(this), dmg)) {
                victim.addEffect(new MobEffectInstance(MobEffects.GLOWING, 80, 0), this);
                ModEffectsV2.applyWhiteGooCoating(victim, 120, 0);
                double hLen = Math.max(0.2, Math.hypot(this.dashDirX, this.dashDirZ));
                victim.push((this.dashDirX / hLen) * 1.15, 0.42, (this.dashDirZ / hLen) * 1.15);
            }
        }

        if (remaining <= 0 || this.horizontalCollision) {
            dampenVelocity(0.35);
            this.lanceDashCooldown = PrismaticSeraphMath.lanceDashCooldown(this.currentPhase);
            this.recoveryTicks = PrismaticSeraphMath.GLOBAL_RECOVERY_TICKS;
            resetActiveAction();
        }
    }

    // -------------------------------------------------------------------------
    // Phase 2+ Ability 3: Orbital Crystal Ring Laser Sweep
    // -------------------------------------------------------------------------

    private void startOrbitalLaserSweep(ServerLevel level, LivingEntity target) {
        startAction(PrismaticSeraphMath.ACTION_LASER_SWEEP, PrismaticSeraphMath.LASER_SWEEP_TOTAL_TICKS);
        this.laserSweepAngle = Math.atan2(target.getZ() - this.getZ(), target.getX() - this.getX()) + (Math.PI * 0.25);
        facePoint(target.getX(), target.getZ());
        level.playSound(
                null,
                this.blockPosition(),
                ModPrismaticSeraphBossV3.SOUND_LASER_SWEEP.get(),
                SoundSource.HOSTILE,
                LatexSoundThrottle.clampBossVolume(1.06F),
                0.95F + (this.currentPhase >= PrismaticSeraphMath.PHASE_3 ? 0.12F : 0.0F)
        );
    }

    private void tickOrbitalLaserSweep(ServerLevel level, LivingEntity target, int remaining) {
        // Hover smoothly at tactical beam height above ground/target
        double desiredY = PrismaticSeraphMath.clampFlightAltitude(
                target.getY() + 2.2,
                this.cachedGroundY,
                level.getMinY(),
                level.getMaxY(),
                2.0,
                8.0
        );
        double vy = Math.clamp((desiredY - this.getY()) * 0.15, -0.22, 0.22);
        this.setDeltaMovement(this.getDeltaMovement().x * 0.80, vy, this.getDeltaMovement().z * 0.80);

        if (this.activeActionElapsed < PrismaticSeraphMath.LASER_SWEEP_TELEGRAPH_TICKS) {
            if ((this.activeActionElapsed % 4) == 0 && canEmitServerBurst()
                    && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
                spawnPrismaticRing(level, this.getX(), this.getY() + 2.0, this.getZ(), 6.5, 12);
            }
            return;
        }

        // Advance rotating 4-spoke crystalline ring beam (~360 degrees over active duration)
        double angularStep = (Math.PI * 2.0) / PrismaticSeraphMath.LASER_SWEEP_ACTIVE_TICKS;
        this.laserSweepAngle += angularStep;
        float spinYaw = (float) Math.toDegrees(this.laserSweepAngle);
        this.setYRot(spinYaw);
        this.yBodyRot = spinYaw;
        this.yHeadRot = spinYaw;

        int activeTick = this.activeActionElapsed - PrismaticSeraphMath.LASER_SWEEP_TELEGRAPH_TICKS;
        if ((activeTick % 4) == 0) {
            double range = PrismaticSeraphMath.LASER_SWEEP_RANGE;
            float dmg = PrismaticSeraphMath.orbitalLaserDamage(this.currentPhase);
            AABB sweepBox = this.getBoundingBox().inflate(range, PrismaticSeraphMath.LASER_SWEEP_VERTICAL_BAND + 1.0, range);
            for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, sweepBox, this.validTargetPredicate)) {
                double dx = victim.getX() - this.getX();
                double dy = (victim.getY() + 1.0) - (this.getY() + 1.6);
                double dz = victim.getZ() - this.getZ();
                if (PrismaticSeraphMath.isHitByOrbitalLaserSweep(
                        dx, dy, dz,
                        this.laserSweepAngle,
                        PrismaticSeraphMath.LASER_SWEEP_SPOKE_COUNT,
                        range,
                        PrismaticSeraphMath.LASER_SWEEP_HALF_WIDTH,
                        PrismaticSeraphMath.LASER_SWEEP_VERTICAL_BAND)) {
                    if (victim.hurtServer(level, this.damageSources().magic(), dmg)) {
                        victim.addEffect(new MobEffectInstance(MobEffects.GLOWING, 80, 0), this);
                        victim.addEffect(new MobEffectInstance(MobEffects.WEAKNESS, 60, 0), this);
                    }
                }
            }

            // Render visible glowing 4-spoke crystalline beam lines (4 spokes x 3 pts = 12 particles/burst)
            if (canEmitServerBurst() && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
                double beamY = this.getY() + 1.6;
                for (int spoke = 0; spoke < PrismaticSeraphMath.LASER_SWEEP_SPOKE_COUNT; spoke++) {
                    double ang = this.laserSweepAngle + spoke * (Math.PI * 0.5);
                    double cos = Math.cos(ang);
                    double sin = Math.sin(ang);
                    DustParticleOptions dust = (spoke & 1) == 0 ? PRISM_ROSE_DUST : PRISM_CYAN_DUST;
                    for (int step = 1; step <= 3; step++) {
                        double dist = step * 4.8;
                        level.sendParticles(
                                dust,
                                this.getX() + cos * dist,
                                beamY,
                                this.getZ() + sin * dist,
                                1, 0.16, 0.18, 0.16, 0.02
                        );
                    }
                }
            }
        }

        if (remaining <= 0) {
            this.laserSweepCooldown = PrismaticSeraphMath.laserSweepCooldown(this.currentPhase);
            this.recoveryTicks = PrismaticSeraphMath.GLOBAL_RECOVERY_TICKS;
            resetActiveAction();
        }
    }

    // -------------------------------------------------------------------------
    // Phase 2+ Ability 4: Refractive Clone Decoy Particles + Prismatic Sidestep
    // -------------------------------------------------------------------------

    private void startRefractiveDecoys(ServerLevel level, LivingEntity target) {
        startAction(PrismaticSeraphMath.ACTION_REFRACTIVE_DECOYS, PrismaticSeraphMath.DECOY_DURATION_TICKS);
        this.decoyOriginX = target.getX();
        this.decoyOriginY = PrismaticSeraphMath.clampFlightAltitude(
                target.getY() + 5.2,
                this.cachedGroundY,
                level.getMinY(),
                level.getMaxY(),
                PrismaticSeraphMath.PREFERRED_HOVER_MIN_ABOVE_GROUND,
                PrismaticSeraphMath.PREFERRED_HOVER_MAX_ABOVE_GROUND
        );
        this.decoyOriginZ = target.getZ();
        this.decoyRingAngle = this.random.nextDouble() * (Math.PI * 2.0);

        // Refractive sidestep to one ring slot (chunk-loaded & non-solid air guarded)
        int count = PrismaticSeraphMath.decoyCount(this.currentPhase);
        int realSlot = this.random.nextInt(count);
        double candX = this.decoyOriginX + PrismaticSeraphMath.decoyOffsetX(realSlot, count, PrismaticSeraphMath.DECOY_RING_RADIUS, this.decoyRingAngle);
        double candZ = this.decoyOriginZ + PrismaticSeraphMath.decoyOffsetZ(realSlot, count, PrismaticSeraphMath.DECOY_RING_RADIUS, this.decoyRingAngle);
        int cx = Mth.floor(candX);
        int cy = Mth.floor(this.decoyOriginY);
        int cz = Mth.floor(candZ);
        if (level.hasChunk(SectionPos.blockToSectionCoord(cx), SectionPos.blockToSectionCoord(cz))) {
            this.scratchProbePos.set(cx, cy, cz);
            boolean lowerAir = !level.isOutsideBuildHeight(this.scratchProbePos)
                    && level.getBlockState(this.scratchProbePos).isAir();
            this.scratchProbePos.set(cx, cy + 2, cz);
            boolean upperAir = lowerAir
                    && !level.isOutsideBuildHeight(this.scratchProbePos)
                    && level.getBlockState(this.scratchProbePos).isAir();
            if (upperAir) {
                this.setPos(candX, this.decoyOriginY, candZ);
            }
        }
        facePoint(target.getX(), target.getZ());
        level.playSound(
                null,
                this.blockPosition(),
                ModPrismaticSeraphBossV3.SOUND_PHASE_SHIFT.get(),
                SoundSource.HOSTILE,
                LatexSoundThrottle.clampBossVolume(0.94F),
                1.28F
        );
    }

    private void tickRefractiveDecoys(ServerLevel level, LivingEntity target, int remaining) {
        facePoint(target.getX(), target.getZ());
        dampenVelocity(0.82);
        this.decoyRingAngle += 0.045;

        // Project luminous holographic seraph decoy wing/halo silhouettes around the arena ring
        if ((this.activeActionElapsed % 4) == 0 && canEmitServerBurst()
                && level.hasNearbyAlivePlayer(this.decoyOriginX, this.decoyOriginY, this.decoyOriginZ, 72.0)) {
            int count = PrismaticSeraphMath.decoyCount(this.currentPhase);
            for (int i = 0; i < count; i++) {
                double dx = this.decoyOriginX + PrismaticSeraphMath.decoyOffsetX(
                        i, count, PrismaticSeraphMath.DECOY_RING_RADIUS, this.decoyRingAngle);
                double dz = this.decoyOriginZ + PrismaticSeraphMath.decoyOffsetZ(
                        i, count, PrismaticSeraphMath.DECOY_RING_RADIUS, this.decoyRingAngle);
                DustParticleOptions wingDust = switch (i & 3) {
                    case 0 -> PRISM_VIOLET_DUST;
                    case 1 -> PRISM_CYAN_DUST;
                    case 2 -> PRISM_ROSE_DUST;
                    default -> PRISM_GOLD_DUST;
                };
                // Torso pillar + wing flare + crown halo point per refractive clone decoy
                level.sendParticles(wingDust, dx, this.decoyOriginY + 1.8, dz, 2, 0.95, 0.85, 0.95, 0.02);
                level.sendParticles(ParticleTypes.END_ROD, dx, this.decoyOriginY + 3.4, dz, 1, 0.25, 0.15, 0.25, 0.01);
            }
        }

        // Synchronized mid-decoy shard fan shot from the true Seraph
        if (this.activeActionElapsed == 20) {
            level.playSound(
                    null,
                    this.blockPosition(),
                    ModPrismaticSeraphBossV3.SOUND_SHARD_BARRAGE.get(),
                    SoundSource.HOSTILE,
                    LatexSoundThrottle.clampBossVolume(0.95F),
                    1.12F
            );
            launchPrismaticShardFan(level, target.getX(), target.getEyeY(), target.getZ());
        }

        if (remaining <= 0) {
            this.decoyCooldown = PrismaticSeraphMath.decoyCooldown(this.currentPhase);
            this.recoveryTicks = PrismaticSeraphMath.GLOBAL_RECOVERY_TICKS;
            resetActiveAction();
        }
    }

    private void spawnPassiveDecoyShimmer(ServerLevel level) {
        double ang = this.tickCount * 0.21;
        double sx = this.getX() + Math.cos(ang) * 4.2;
        double sz = this.getZ() + Math.sin(ang) * 4.2;
        level.sendParticles(PRISM_CYAN_DUST, sx, this.getY() + 2.0, sz, 2, 0.65, 0.9, 0.65, 0.02);
        level.sendParticles(PRISM_VIOLET_DUST, sx, this.getY() + 3.2, sz, 1, 0.35, 0.2, 0.35, 0.01);
    }

    // -------------------------------------------------------------------------
    // Phase 3 Signature Ability 5: Supernova Dive-Slam
    // -------------------------------------------------------------------------

    private void startSupernovaAscent(ServerLevel level, LivingEntity target) {
        startAction(PrismaticSeraphMath.ACTION_SUPERNOVA_ASCENT, PrismaticSeraphMath.SUPERNOVA_ASCENT_TICKS);
        this.aimX = target.getX();
        this.aimY = target.getY();
        this.aimZ = target.getZ();
        facePoint(this.aimX, this.aimZ);
        level.playSound(
                null,
                this.blockPosition(),
                ModPrismaticSeraphBossV3.SOUND_SUPERNOVA.get(),
                SoundSource.HOSTILE,
                LatexSoundThrottle.clampBossVolume(1.12F),
                1.04F
        );
    }

    private void tickSupernovaAscent(ServerLevel level, LivingEntity target, int remaining) {
        this.aimX = target.getX();
        this.aimY = target.getY();
        this.aimZ = target.getZ();
        facePoint(this.aimX, this.aimZ);

        double desiredY = PrismaticSeraphMath.clampFlightAltitude(
                this.aimY + PrismaticSeraphMath.SUPERNOVA_ASCENT_HEIGHT,
                this.cachedGroundY,
                level.getMinY(),
                level.getMaxY(),
                6.0,
                16.0
        );
        this.scratchProbePos.set(this.getBlockX(), Math.min(level.getMaxY() - 2, this.getBlockY() + 4), this.getBlockZ());
        boolean clearAbove = level.isLoaded(this.scratchProbePos) && level.getBlockState(this.scratchProbePos).isAir();
        double vy = (clearAbove && this.getY() < desiredY) ? 0.52 : 0.05;
        double dx = this.aimX - this.getX();
        double dz = this.aimZ - this.getZ();
        double hDist = Math.max(1.0, Math.hypot(dx, dz));
        this.setDeltaMovement((dx / hDist) * 0.28, vy, (dz / hDist) * 0.28);

        if ((this.activeActionElapsed % 4) == 0 && canEmitServerBurst()
                && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            spawnPrismaticRing(level, this.getX(), this.getY() + 1.5, this.getZ(), 3.8, 10);
            spawnPrismaticRing(level, this.aimX, this.aimY + 0.35, this.aimZ, 4.5, 10);
        }

        if (remaining <= 0) {
            // Transition immediately into Supernova Dive-Slam plunge!
            startAction(PrismaticSeraphMath.ACTION_SUPERNOVA_DIVE, PrismaticSeraphMath.SUPERNOVA_DIVE_MAX_TICKS);
            double dvx = this.aimX - this.getX();
            double dvy = this.aimY - this.getY();
            double dvz = this.aimZ - this.getZ();
            double len = Math.max(0.5, Math.sqrt(dvx * dvx + dvy * dvy + dvz * dvz));
            double scale = PrismaticSeraphMath.SUPERNOVA_DIVE_SPEED / len;
            this.dashDirX = dvx * scale;
            this.dashDirY = dvy * scale;
            this.dashDirZ = dvz * scale;
            this.setDeltaMovement(this.dashDirX, this.dashDirY, this.dashDirZ);
            level.playSound(
                    null,
                    this.blockPosition(),
                    ModPrismaticSeraphBossV3.SOUND_WING_SURGE.get(),
                    SoundSource.HOSTILE,
                    LatexSoundThrottle.clampBossVolume(1.10F),
                    0.74F
            );
        }
    }

    private void tickSupernovaDive(ServerLevel level, LivingEntity target, int remaining) {
        this.setDeltaMovement(this.dashDirX, this.dashDirY, this.dashDirZ);
        if ((this.activeActionElapsed % 2) == 0
                && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            level.sendParticles(PRISM_GOLD_DUST, this.getX(), this.getY() + 1.5, this.getZ(), 4, 0.55, 0.55, 0.55, 0.06);
            level.sendParticles(PRISM_ROSE_DUST, this.getX(), this.getY() + 1.5, this.getZ(), 3, 0.45, 0.45, 0.45, 0.05);
        }

        boolean impacted = this.onGround()
                || this.verticalCollision
                || this.horizontalCollision
                || this.distanceToSqr(this.aimX, this.aimY, this.aimZ) <= sq(2.8)
                || remaining <= 0;

        if (impacted) {
            detonateSupernovaImpact(level);
            // Rebound gracefully upward into aerial hover
            this.setDeltaMovement(0.0, 0.52, 0.0);
            this.supernovaCooldown = PrismaticSeraphMath.supernovaCooldown();
            this.recoveryTicks = PrismaticSeraphMath.POST_SUPERNOVA_RECOVERY_TICKS;
            resetActiveAction();
        }
    }

    private void detonateSupernovaImpact(ServerLevel level) {
        this.supernovaImpactAnimTicks = 24;
        level.broadcastEntityEvent(this, EVENT_SUPERNOVA_IMPACT);
        level.playSound(
                null,
                this.blockPosition(),
                ModPrismaticSeraphBossV3.SOUND_SUPERNOVA.get(),
                SoundSource.HOSTILE,
                LatexSoundThrottle.clampBossVolume(1.14F),
                0.76F
        );

        double outer = PrismaticSeraphMath.SUPERNOVA_OUTER_RADIUS;
        AABB box = this.getBoundingBox().inflate(outer, 6.5, outer);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = victim.getX() - this.getX();
            double dy = victim.getY() - this.getY();
            double dz = victim.getZ() - this.getZ();
            double hDist = Math.hypot(dx, dz);
            float dmg = PrismaticSeraphMath.computeSupernovaDamage(hDist, dy);
            if (dmg <= 0.0F) {
                continue;
            }
            victim.hurtServer(level, this.damageSources().magic(), dmg);
            victim.addEffect(new MobEffectInstance(MobEffects.GLOWING, 120, 0), this);
            if (hDist <= PrismaticSeraphMath.SUPERNOVA_INNER_RADIUS) {
                victim.addEffect(new MobEffectInstance(MobEffects.BLINDNESS, 40, 0), this);
                ModEffectsV2.applyBlackGooCoating(victim, 160, 0);
            } else {
                ModEffectsV2.applyWhiteGooCoating(victim, 120, 0);
            }
            double kbRes = victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            double launch = PrismaticSeraphMath.computeSupernovaLaunchSpeed(hDist, kbRes);
            double safeDist = Math.max(0.4, hDist);
            victim.push((dx / safeDist) * launch, hDist <= PrismaticSeraphMath.SUPERNOVA_INNER_RADIUS ? 0.65 : 0.38, (dz / safeDist) * launch);
        }

        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 80.0)) {
            spawnPrismaticRing(level, this.getX(), this.getY() + 0.6, this.getZ(), 6.5, 16);
            spawnPrismaticRing(level, this.getX(), this.getY() + 0.9, this.getZ(), 13.0, 20);
            level.sendParticles(ParticleTypes.END_ROD, this.getX(), this.getY() + 2.0, this.getZ(), 28, 2.2, 2.8, 2.2, 0.24);
            level.sendParticles(ParticleTypes.EXPLOSION, this.getX(), this.getY() + 0.8, this.getZ(), 3, 1.2, 0.5, 1.2, 0.0);
        }
    }

    // -------------------------------------------------------------------------
    // Combat & Flight Helpers (Zero-GC Scalar Math)
    // -------------------------------------------------------------------------

    private void applyRadialPulse(ServerLevel level, double radius, float baseDamage, double knockback) {
        AABB box = this.getBoundingBox().inflate(radius, 4.0, radius);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double dist = Math.hypot(dx, dz);
            if (dist > radius) {
                continue;
            }
            float dmg = (float) (baseDamage * (1.0 - (dist / radius) * 0.55));
            victim.hurtServer(level, this.damageSources().magic(), dmg);
            double safeDist = Math.max(0.4, dist);
            victim.push((dx / safeDist) * knockback, 0.45, (dz / safeDist) * knockback);
        }
    }

    private void spawnPrismaticRing(ServerLevel level, double cx, double cy, double cz, double radius, int count) {
        for (int i = 0; i < count; i++) {
            double ang = (Math.PI * 2.0 * i) / count;
            DustParticleOptions dust = switch (i & 3) {
                case 0 -> PRISM_VIOLET_DUST;
                case 1 -> PRISM_CYAN_DUST;
                case 2 -> PRISM_ROSE_DUST;
                default -> PRISM_GOLD_DUST;
            };
            level.sendParticles(
                    dust,
                    cx + Math.cos(ang) * radius,
                    cy,
                    cz + Math.sin(ang) * radius,
                    1, 0.14, 0.14, 0.14, 0.03
            );
        }
    }

    private void emitRayParticles(
            ServerLevel level,
            double x0, double y0, double z0,
            double x1, double y1, double z1,
            DustParticleOptions dust,
            int steps
    ) {
        for (int i = 1; i <= steps; i++) {
            double t = (double) i / (steps + 1);
            level.sendParticles(
                    dust,
                    x0 + (x1 - x0) * t,
                    y0 + (y1 - y0) * t,
                    z0 + (z1 - z0) * t,
                    1, 0.08, 0.08, 0.08, 0.01
            );
        }
    }

    private double sampleGroundY(ServerLevel level, double x, double z) {
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        if (!level.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return Double.isNaN(this.cachedGroundY) ? this.getY() - 5.0 : this.cachedGroundY;
        }
        return Math.max(level.getMinY() + 2, level.getHeight(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES, bx, bz));
    }

    private void steerFlightToward(double tx, double ty, double tz, double speed) {
        double dx = tx - this.getX();
        double dy = ty - this.getY();
        double dz = tz - this.getZ();
        double distSq = dx * dx + dy * dy + dz * dz;
        if (distSq < 1.0E-4) {
            return;
        }
        double invLen = speed / Math.sqrt(distSq);
        double vx = Mth.lerp(0.18, this.getDeltaMovement().x, dx * invLen);
        double vy = Mth.lerp(0.18, this.getDeltaMovement().y, dy * invLen);
        double vz = Mth.lerp(0.18, this.getDeltaMovement().z, dz * invLen);
        this.setDeltaMovement(vx, vy, vz);

        double horizSq = vx * vx + vz * vz;
        if (horizSq > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(vz, vx) * (180.0 / Math.PI)) - 90.0F;
            float deltaYaw = Mth.wrapDegrees(targetYaw - this.getYRot());
            float nextYaw = this.getYRot() + Math.clamp(deltaYaw, -12.0F, 12.0F);
            this.setYRot(nextYaw);
            this.yBodyRot = nextYaw;
            this.yHeadRot = nextYaw;
            setSyncedBankRoll(Math.clamp(deltaYaw * 0.025F, -0.50F, 0.50F));
        }
    }

    private void facePoint(double tx, double tz) {
        double dx = tx - this.getX();
        double dz = tz - this.getZ();
        if ((dx * dx + dz * dz) > 1.0E-4) {
            float yaw = (float) (Mth.atan2(dz, dx) * (180.0 / Math.PI)) - 90.0F;
            this.setYRot(yaw);
            this.yBodyRot = yaw;
            this.yHeadRot = yaw;
        }
    }

    private void dampenVelocity(double factor) {
        this.setDeltaMovement(
                this.getDeltaMovement().x * factor,
                this.getDeltaMovement().y * factor,
                this.getDeltaMovement().z * factor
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

    // -------------------------------------------------------------------------
    // Defeat: Arena Unseal (ArenaSealedTrimBlock.unsealArenaBox) & Boss Bar Cleanup
    // -------------------------------------------------------------------------

    @Override
    public void die(DamageSource damageSource) {
        super.die(damageSource);
        resetActiveAction();
        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            unsealSanctumArena(serverLevel);
            serverLevel.playSound(
                    null,
                    this.blockPosition(),
                    ModPrismaticSeraphBossV3.SOUND_DEATH.get(),
                    SoundSource.HOSTILE,
                    LatexSoundThrottle.clampBossVolume(1.12F),
                    0.96F
            );
            if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 80.0)) {
                spawnPrismaticRing(serverLevel, this.getX(), this.getY() + 2.2, this.getZ(), 5.0, 20);
                serverLevel.sendParticles(ParticleTypes.END_ROD, this.getX(), this.getY() + 2.5, this.getZ(), 48, 2.2, 2.2, 2.2, 0.24);
                serverLevel.sendParticles(ParticleTypes.EXPLOSION_EMITTER, this.getX(), this.getY() + 2.0, this.getZ(), 1, 0.4, 0.4, 0.4, 0.0);
            }
        }
    }

    /** Unseals every {@link ArenaSealedTrimBlock} around the Sanctum anchor (or death pos fallback). */
    private void unsealSanctumArena(ServerLevel serverLevel) {
        if (this.arenaUnsealedOnDeath) {
            return;
        }
        this.arenaUnsealedOnDeath = true;
        BlockPos anchor = this.hasArenaAnchor
                ? new BlockPos(this.arenaAnchorX, this.arenaAnchorY, this.arenaAnchorZ)
                : this.blockPosition();
        PrismaticSeraphMath.ArenaBounds bounds = PrismaticSeraphMath.computeArenaUnsealBounds(
                anchor, serverLevel.getMinY(), serverLevel.getMaxY());
        int unsealed = ArenaSealedTrimBlock.unsealArenaBox(serverLevel, bounds.minCorner(), bounds.maxCorner());

        // Fallback check around death position if boss wandered far from its initial anchor
        if (unsealed == 0 && this.hasArenaAnchor && this.blockPosition().distSqr(anchor) > 400.0) {
            PrismaticSeraphMath.ArenaBounds deathBounds = PrismaticSeraphMath.computeArenaUnsealBounds(
                    this.blockPosition(), serverLevel.getMinY(), serverLevel.getMaxY());
            unsealed += ArenaSealedTrimBlock.unsealArenaBox(
                    serverLevel, deathBounds.minCorner(), deathBounds.maxCorner());
        }

        if (unsealed > 0) {
            Component msg = Component.translatableWithFallback(
                    "message.latexcraft.v3_prismatic_seraph.arena_unsealed",
                    "The Prismatic Spire Sanctum's ward seals shatter in cascading crystal light!"
            ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.BOLD);
            double maxDistSq = PrismaticSeraphMath.ANNOUNCEMENT_RADIUS * PrismaticSeraphMath.ANNOUNCEMENT_RADIUS;
            List<ServerPlayer> players = serverLevel.players();
            for (int i = 0; i < players.size(); i++) {
                ServerPlayer player = players.get(i);
                if (player.distanceToSqr(this) <= maxDistSq) {
                    player.sendOverlayMessage(msg);
                }
            }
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

    // -------------------------------------------------------------------------
    // NBT Persistence (MC 26.4 ValueOutput / ValueInput)
    // -------------------------------------------------------------------------

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_PHASE, this.currentPhase);
        output.putInt(TAG_SHARD_CD, Math.max(0, this.shardBarrageCooldown));
        output.putInt(TAG_LANCE_CD, Math.max(0, this.lanceDashCooldown));
        output.putInt(TAG_LASER_CD, Math.max(0, this.laserSweepCooldown));
        output.putInt(TAG_DECOY_CD, Math.max(0, this.decoyCooldown));
        output.putInt(TAG_SUPERNOVA_CD, Math.max(0, this.supernovaCooldown));
        output.putBoolean(TAG_HAS_ANCHOR, this.hasArenaAnchor);
        if (this.hasArenaAnchor) {
            output.putInt(TAG_ANCHOR_X, this.arenaAnchorX);
            output.putInt(TAG_ANCHOR_Y, this.arenaAnchorY);
            output.putInt(TAG_ANCHOR_Z, this.arenaAnchorZ);
        }
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.currentPhase = Math.clamp(
                input.getIntOr(TAG_PHASE, PrismaticSeraphMath.PHASE_1),
                PrismaticSeraphMath.PHASE_1,
                PrismaticSeraphMath.PHASE_3
        );
        this.shardBarrageCooldown = Math.clamp(input.getIntOr(TAG_SHARD_CD, 48), 0, 240);
        this.lanceDashCooldown = Math.clamp(input.getIntOr(TAG_LANCE_CD, 72), 0, 240);
        this.laserSweepCooldown = Math.clamp(input.getIntOr(TAG_LASER_CD, 92), 0, 260);
        this.decoyCooldown = Math.clamp(input.getIntOr(TAG_DECOY_CD, 110), 0, 260);
        this.supernovaCooldown = Math.clamp(input.getIntOr(TAG_SUPERNOVA_CD, 100), 0, 260);
        this.hasArenaAnchor = input.getBooleanOr(TAG_HAS_ANCHOR, false);
        if (this.hasArenaAnchor) {
            this.arenaAnchorX = input.getIntOr(TAG_ANCHOR_X, this.getBlockX());
            this.arenaAnchorY = input.getIntOr(TAG_ANCHOR_Y, this.getBlockY());
            this.arenaAnchorZ = input.getIntOr(TAG_ANCHOR_Z, this.getBlockZ());
        }
        resetActiveAction();
        setSyncedInt(DATA_PHASE, this.currentPhase);
        this.bossEvent.setDarkenScreen(this.currentPhase >= PrismaticSeraphMath.PHASE_2);
        this.bossEvent.setCreateWorldFog(this.currentPhase >= PrismaticSeraphMath.PHASE_3);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(PrismaticSeraphMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
        if (this.hasCustomName()) {
            this.bossEvent.setName(this.getDisplayName());
        }
    }

    // -------------------------------------------------------------------------
    // Boss Flight Immunities, Ambient Shimmer & Calibrated Audio
    // -------------------------------------------------------------------------

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource damageSource) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // True flying crystalline seraph boss: immune to fall damage
    }

    @Override
    public boolean onClimbable() {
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

    private void spawnClientAmbientParticles() {
        int phase = getPhase();
        int interval = phase >= PrismaticSeraphMath.PHASE_3 ? 2 : (phase == PrismaticSeraphMath.PHASE_2 ? 3 : 5);
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ang = this.tickCount * 0.24;
        double rad = 1.6 + (phase - 1) * 0.35;
        DustParticleOptions dust = switch ((this.tickCount / interval) & 3) {
            case 0 -> PRISM_VIOLET_DUST;
            case 1 -> PRISM_CYAN_DUST;
            case 2 -> PRISM_ROSE_DUST;
            default -> phase >= PrismaticSeraphMath.PHASE_2 ? PRISM_GOLD_DUST : RESIN_OBSIDIAN_DUST;
        };
        this.level().addParticle(
                dust,
                this.getX() + Math.cos(ang) * rad,
                this.getY() + 1.4 + this.random.nextDouble() * 2.4,
                this.getZ() + Math.sin(ang) * rad,
                0.0, 0.035, 0.0
        );
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModPrismaticSeraphBossV3.SOUND_IDLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 280;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModPrismaticSeraphBossV3.SOUND_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModPrismaticSeraphBossV3.SOUND_DEATH.get();
    }

    @Override
    protected float getSoundVolume() {
        return PrismaticSeraphMath.ENTITY_SOUND_VOLUME;
    }

    private static double sq(double v) {
        return v * v;
    }

    // -------------------------------------------------------------------------
    // True 3D Hovering / Swooping Aerial Flight Goal
    // -------------------------------------------------------------------------

    private static final class SeraphAerialFlightGoal extends Goal {
        private final PrismaticSeraphEntity seraph;
        private double orbitAngle;
        private double orbitDirection = 1.0;
        private int swoopFlipTicks = 120;

        private SeraphAerialFlightGoal(PrismaticSeraphEntity seraph) {
            this.seraph = seraph;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.seraph.activeActionState == PrismaticSeraphMath.ACTION_IDLE;
        }

        @Override
        public boolean canContinueToUse() {
            return this.seraph.activeActionState == PrismaticSeraphMath.ACTION_IDLE;
        }

        @Override
        public void start() {
            this.orbitAngle = this.seraph.random.nextDouble() * (Math.PI * 2.0);
        }

        @Override
        public void tick() {
            if (!(this.seraph.level() instanceof ServerLevel serverLevel)) {
                return;
            }
            this.swoopFlipTicks--;
            if (this.swoopFlipTicks <= 0) {
                this.swoopFlipTicks = 100 + this.seraph.random.nextInt(80);
                this.orbitDirection = -this.orbitDirection;
            }

            int phase = this.seraph.currentPhase;
            double speed = phase >= PrismaticSeraphMath.PHASE_3 ? 0.44 : (phase == PrismaticSeraphMath.PHASE_2 ? 0.37 : 0.31);
            this.orbitAngle += (0.048 + (phase - 1) * 0.012) * this.orbitDirection;

            LivingEntity target = this.seraph.getTarget();
            double cx;
            double cz;
            double baseY;
            double orbitRadius;

            if (target != null && target.isAlive()) {
                cx = target.getX();
                cz = target.getZ();
                baseY = target.getY() + 6.2 + Math.sin(this.orbitAngle * 1.7) * 2.4;
                orbitRadius = 9.5 + Math.cos(this.orbitAngle * 0.85) * 3.0;
            } else if (this.seraph.hasArenaAnchor) {
                cx = this.seraph.arenaAnchorX + 0.5;
                cz = this.seraph.arenaAnchorZ + 0.5;
                baseY = this.seraph.arenaAnchorY + 7.5 + Math.sin(this.orbitAngle * 1.3) * 2.0;
                orbitRadius = 8.0;
            } else {
                cx = this.seraph.getX();
                cz = this.seraph.getZ();
                baseY = this.seraph.getY();
                orbitRadius = 6.0;
            }

            double desiredX = cx + Math.cos(this.orbitAngle) * orbitRadius;
            double desiredZ = cz + Math.sin(this.orbitAngle) * orbitRadius;
            double desiredY = PrismaticSeraphMath.clampFlightAltitude(
                    baseY,
                    this.seraph.cachedGroundY,
                    serverLevel.getMinY(),
                    serverLevel.getMaxY(),
                    PrismaticSeraphMath.PREFERRED_HOVER_MIN_ABOVE_GROUND,
                    PrismaticSeraphMath.PREFERRED_HOVER_MAX_ABOVE_GROUND
            );

            this.seraph.steerFlightToward(desiredX, desiredY, desiredZ, speed);
            if (target != null && target.isAlive()) {
                this.seraph.facePoint(target.getX(), target.getZ());
            }
        }
    }
}
