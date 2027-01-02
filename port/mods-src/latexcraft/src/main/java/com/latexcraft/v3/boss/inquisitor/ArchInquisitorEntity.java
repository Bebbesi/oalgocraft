package com.latexcraft.v3.boss.inquisitor;

import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.blocks.structure.ArenaSealedTrimBlock;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.function.Predicate;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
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
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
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
 * Giant Boss #2: {@code latexcraft:v3_arch_inquisitor} ("Arch-Zealot High Inquisitor of Latex").
 *
 * <p>Towering 4.5-block armored fanatic cathedral boss ({@code 860 HP}, {@code 18} armor,
 * custom crimson-gold {@link ServerBossEvent} bar) inhabiting the Grand Fanatic Basilica Sanctum:
 * <ul>
 *   <li><b>Phase 1 (&gt;65% HP):</b> Censer-Scythe Wide Cleave (165-degree sweeping arc) +
 *       Rubber-Chain Binding Stakes (roots and slows target with visual rubber chains).</li>
 *   <li><b>Phase 2 (&lt;=65% HP):</b> Fanatic Choir Summon (spawns capped latex cultists) +
 *       Crimson Ritual Nova (telegraphed radial shockwave).</li>
 *   <li><b>Phase 3 (&lt;=30% HP):</b> Judgment Halo Beam (cathedral halo radiant laser sweep) +
 *       automatic arena unseal via {@link ArenaSealedTrimBlock#unsealArenaBox} on defeat.</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe (zero client references) and zero-GC hot path: scalar vector
 * math, zero Vec3 allocations, cached target {@link Predicate}, reusable
 * {@link BlockPos.MutableBlockPos}, reusable boss-bar pruning scratch list, static
 * {@link DustParticleOptions}, change-guarded {@link SynchedEntityData}, and
 * {@link LatexSoundThrottle}-guarded custom {@code v3_inquisitor_*} SFX only.
 */
public final class ArchInquisitorEntity extends Monster {

    public static final String ENTITY_ID = ArchInquisitorBossMath.ENTITY_ID;

    private static final Identifier CULTIST_ENTITY_ID =
            Identifier.fromNamespaceAndPath(ArchInquisitorBossMath.MOD_ID, "latex_cultist");

    private static final byte EVENT_CLEAVE = 4;
    private static final byte EVENT_CHAINS = 60;
    private static final byte EVENT_CHOIR = 61;
    private static final byte EVENT_NOVA = 62;
    private static final byte EVENT_PHASE_ROAR = 63;

    private static final String TAG_PHASE = "InqPhase";
    private static final String TAG_CLEAVE_CD = "InqCleaveCd";
    private static final String TAG_CHAINS_CD = "InqChainsCd";
    private static final String TAG_CHOIR_CD = "InqChoirCd";
    private static final String TAG_NOVA_CD = "InqNovaCd";
    private static final String TAG_BEAM_CD = "InqBeamCd";
    private static final String TAG_HAS_ARENA = "InqHasArena";
    private static final String TAG_ARENA_X = "InqArenaX";
    private static final String TAG_ARENA_Y = "InqArenaY";
    private static final String TAG_ARENA_Z = "InqArenaZ";

    // Pre-allocated Bliss-safe static cathedral particles (zero per-tick allocations)
    private static final DustParticleOptions CRIMSON_SEAL_DUST =
            new DustParticleOptions(ArchInquisitorBossMath.CRIMSON_SEAL_RGB, 1.30F);
    private static final DustParticleOptions LITURGICAL_GOLD_DUST =
            new DustParticleOptions(ArchInquisitorBossMath.LITURGICAL_GOLD_RGB, 1.15F);
    private static final DustParticleOptions OBSIDIAN_RUBBER_DUST =
            new DustParticleOptions(ArchInquisitorBossMath.OBSIDIAN_RUBBER_RGB, 1.25F);
    private static final DustParticleOptions JUDGMENT_CORONA_DUST =
            new DustParticleOptions(ArchInquisitorBossMath.JUDGMENT_CORONA_RGB, 1.40F);

    private static final EntityDataAccessor<Integer> DATA_PHASE =
            SynchedEntityData.defineId(ArchInquisitorEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ACTIVE_ATTACK =
            SynchedEntityData.defineId(ArchInquisitorEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Float> DATA_WINDUP_PROGRESS =
            SynchedEntityData.defineId(ArchInquisitorEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_BEAM_ACTIVE =
            SynchedEntityData.defineId(ArchInquisitorEntity.class, EntityDataSerializers.BOOLEAN);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> validTargetPredicate = this::isValidHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(2);
    private final BlockPos.MutableBlockPos scratchPos = new BlockPos.MutableBlockPos();

    // Attack cooldowns
    private int cleaveCooldown = 44;
    private int chainsCooldown = 96;
    private int choirCooldown = 120;
    private int novaCooldown = 104;
    private int beamCooldown = 90;

    // Pending telegraphed windups
    private int pendingCleaveTicks;
    private int pendingChainsTicks;
    private int pendingChoirTicks;
    private int pendingNovaTicks;
    private int pendingBeamTicks;
    private int recoveryTicks;

    // Active sustained Rubber-Chain Binding Stake state (scalar coords, zero Vec3)
    private int stakeTicksRemaining;
    private double stakeAnchorX;
    private double stakeAnchorY;
    private double stakeAnchorZ;

    // Active Phase 3 Judgment Halo Beam state (scalar coords, zero Vec3)
    private int beamTicksRemaining;
    private double beamTargetX;
    private double beamTargetY;
    private double beamTargetZ;

    // Arena anchor for ArenaSealedTrimBlock.unsealArenaBox on defeat
    private boolean hasArenaAnchor;
    private int arenaAnchorX;
    private int arenaAnchorY;
    private int arenaAnchorZ;

    // Client + server animation timers synced via 1-byte broadcastEntityEvent
    private int cleaveAnimTicks;
    private int chainsAnimTicks;
    private int choirAnimTicks;
    private int novaAnimTicks;
    private int roarAnimTicks;

    private float lastSyncedBossProgress = -1.0F;
    private int lastBurstTick = -10;

    public ArchInquisitorEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 420;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                buildCrimsonGoldBossTitle(this.getDisplayName(), ArchInquisitorBossMath.PHASE_1),
                BossEvent.BossBarColor.RED,
                BossEvent.BossBarOverlay.NOTCHED_12
        );
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, ArchInquisitorBossMath.MAX_HEALTH)
                .add(Attributes.ARMOR, ArchInquisitorBossMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ArchInquisitorBossMath.ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, ArchInquisitorBossMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, ArchInquisitorBossMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, ArchInquisitorBossMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, ArchInquisitorBossMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.5);
    }

    /** Formats the custom crimson-gold cathedral boss bar title. */
    private static Component buildCrimsonGoldBossTitle(Component baseName, int phase) {
        String crown = switch (phase) {
            case ArchInquisitorBossMath.PHASE_3 -> "\u2726 ";
            case ArchInquisitorBossMath.PHASE_2 -> "\u2720 ";
            default -> "\u271D ";
        };
        return Component.literal(crown)
                .withStyle(ChatFormatting.GOLD, ChatFormatting.BOLD)
                .append(baseName.copy().withStyle(ChatFormatting.DARK_RED, ChatFormatting.BOLD))
                .append(Component.literal(" " + crown.trim()).withStyle(ChatFormatting.GOLD, ChatFormatting.BOLD));
    }

    /** Binds the Grand Fanatic Basilica Sanctum altar position so defeat unseals the arena. */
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

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE, ArchInquisitorBossMath.PHASE_1);
        builder.define(DATA_ACTIVE_ATTACK, ArchInquisitorBossMath.ATTACK_NONE);
        builder.define(DATA_WINDUP_PROGRESS, 0.0F);
        builder.define(DATA_BEAM_ACTIVE, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.08, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.72));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 32.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    // -------------------------------------------------------------------------
    // Change-Guarded Synced State & Client Animation Accessors
    // -------------------------------------------------------------------------

    public int getBossPhase() {
        return Math.clamp(this.entityData.get(DATA_PHASE), ArchInquisitorBossMath.PHASE_1, ArchInquisitorBossMath.PHASE_3);
    }

    private void setBossPhase(int phase) {
        int clamped = Math.clamp(phase, ArchInquisitorBossMath.PHASE_1, ArchInquisitorBossMath.PHASE_3);
        if (this.entityData.get(DATA_PHASE) != clamped) {
            this.entityData.set(DATA_PHASE, clamped);
        }
    }

    public int getActiveAttackId() {
        return this.entityData.get(DATA_ACTIVE_ATTACK);
    }

    private void setActiveAttackId(int attackId) {
        if (this.entityData.get(DATA_ACTIVE_ATTACK) != attackId) {
            this.entityData.set(DATA_ACTIVE_ATTACK, attackId);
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

    public boolean isJudgmentBeamActive() {
        return this.entityData.get(DATA_BEAM_ACTIVE);
    }

    private void setJudgmentBeamActive(boolean active) {
        if (this.entityData.get(DATA_BEAM_ACTIVE) != active) {
            this.entityData.set(DATA_BEAM_ACTIVE, active);
        }
    }

    public float getCleaveProgress(float partialTick) {
        return animProgress(this.cleaveAnimTicks, ArchInquisitorBossMath.CLEAVE_ANIM_TICKS, partialTick);
    }

    public float getChainsProgress(float partialTick) {
        return animProgress(this.chainsAnimTicks, ArchInquisitorBossMath.STAKE_ANIM_TICKS, partialTick);
    }

    public float getChoirProgress(float partialTick) {
        return animProgress(this.choirAnimTicks, ArchInquisitorBossMath.CHOIR_ANIM_TICKS, partialTick);
    }

    public float getNovaProgress(float partialTick) {
        return animProgress(this.novaAnimTicks, ArchInquisitorBossMath.NOVA_ANIM_TICKS, partialTick);
    }

    public float getRoarProgress(float partialTick) {
        return animProgress(this.roarAnimTicks, ArchInquisitorBossMath.ROAR_ANIM_TICKS, partialTick);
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
        if (id == EVENT_CLEAVE) {
            this.cleaveAnimTicks = ArchInquisitorBossMath.CLEAVE_ANIM_TICKS;
        } else if (id == EVENT_CHAINS) {
            this.chainsAnimTicks = ArchInquisitorBossMath.STAKE_ANIM_TICKS;
        } else if (id == EVENT_CHOIR) {
            this.choirAnimTicks = ArchInquisitorBossMath.CHOIR_ANIM_TICKS;
        } else if (id == EVENT_NOVA) {
            this.novaAnimTicks = ArchInquisitorBossMath.NOVA_ANIM_TICKS;
        } else if (id == EVENT_PHASE_ROAR) {
            this.roarAnimTicks = ArchInquisitorBossMath.ROAR_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    // -------------------------------------------------------------------------
    // Main Tick & 3-Phase Cathedral Inquisitor Combat Choreography (Zero-GC)
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.cleaveAnimTicks > 0) this.cleaveAnimTicks--;
        if (this.chainsAnimTicks > 0) this.chainsAnimTicks--;
        if (this.choirAnimTicks > 0) this.choirAnimTicks--;
        if (this.novaAnimTicks > 0) this.novaAnimTicks--;
        if (this.roarAnimTicks > 0) this.roarAnimTicks--;

        if (this.level().isClientSide()) {
            spawnClientAmbientParticles();
            return;
        }
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        if (!this.hasArenaAnchor) {
            setArenaAnchor(this.blockPosition());
        }

        float hpFrac = ArchInquisitorBossMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);
        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(serverLevel);
        }

        int targetPhase = ArchInquisitorBossMath.computePhaseForHealthFraction(hpFrac);
        int currentPhase = getBossPhase();
        if (targetPhase > currentPhase) {
            advanceToPhase(serverLevel, targetPhase);
            currentPhase = targetPhase;
        }

        if (this.cleaveCooldown > 0) this.cleaveCooldown--;
        if (this.chainsCooldown > 0) this.chainsCooldown--;
        if (this.choirCooldown > 0) this.choirCooldown--;
        if (this.novaCooldown > 0) this.novaCooldown--;
        if (this.beamCooldown > 0) this.beamCooldown--;
        if (this.recoveryTicks > 0) this.recoveryTicks--;

        // Tick active Rubber-Chain Binding Stakes concurrently while combat continues
        if (this.stakeTicksRemaining > 0) {
            this.stakeTicksRemaining--;
            tickRubberChainBindingStakes(serverLevel);
        }

        // 1. Resolve telegraphed Phase 3 Judgment Halo Beam windup
        if (this.pendingBeamTicks > 0) {
            this.pendingBeamTicks--;
            setActiveAttackId(ArchInquisitorBossMath.ATTACK_BEAM);
            setWindupProgress(1.0F - (this.pendingBeamTicks / (float) ArchInquisitorBossMath.BEAM_WINDUP_TICKS));
            if ((this.pendingBeamTicks % 4) == 0) {
                emitBeamTelegraphLine(serverLevel);
            }
            if (this.pendingBeamTicks == 0) {
                setWindupProgress(0.0F);
                beginJudgmentHaloBeam(serverLevel);
            }
            return;
        }

        // 2. Sustain active Phase 3 Judgment Halo Beam channel
        if (this.beamTicksRemaining > 0) {
            this.beamTicksRemaining--;
            tickJudgmentHaloBeam(serverLevel);
            if (this.beamTicksRemaining == 0) {
                setJudgmentBeamActive(false);
                setActiveAttackId(ArchInquisitorBossMath.ATTACK_NONE);
                this.recoveryTicks = 18;
            }
            return;
        }

        // 3. Resolve telegraphed Phase 2 Crimson Ritual Nova
        if (this.pendingNovaTicks > 0) {
            this.pendingNovaTicks--;
            setActiveAttackId(ArchInquisitorBossMath.ATTACK_NOVA);
            setWindupProgress(1.0F - (this.pendingNovaTicks / (float) ArchInquisitorBossMath.NOVA_WINDUP_TICKS));
            if ((this.pendingNovaTicks % 4) == 0) {
                emitNovaTelegraphRing(serverLevel);
            }
            if (this.pendingNovaTicks == 0) {
                setWindupProgress(0.0F);
                setActiveAttackId(ArchInquisitorBossMath.ATTACK_NONE);
                executeCrimsonRitualNova(serverLevel);
            }
            return;
        }

        // 4. Resolve telegraphed Phase 2 Fanatic Choir Summon
        if (this.pendingChoirTicks > 0) {
            this.pendingChoirTicks--;
            setActiveAttackId(ArchInquisitorBossMath.ATTACK_CHOIR);
            setWindupProgress(1.0F - (this.pendingChoirTicks / (float) ArchInquisitorBossMath.CHOIR_WINDUP_TICKS));
            if (this.pendingChoirTicks == 0) {
                setWindupProgress(0.0F);
                setActiveAttackId(ArchInquisitorBossMath.ATTACK_NONE);
                executeFanaticChoirSummon(serverLevel, currentPhase);
            }
            return;
        }

        // 5. Resolve telegraphed Phase 1 Rubber-Chain Binding Stakes
        if (this.pendingChainsTicks > 0) {
            this.pendingChainsTicks--;
            setActiveAttackId(ArchInquisitorBossMath.ATTACK_CHAINS);
            setWindupProgress(1.0F - (this.pendingChainsTicks / (float) ArchInquisitorBossMath.STAKE_WINDUP_TICKS));
            if (this.pendingChainsTicks == 0) {
                setWindupProgress(0.0F);
                setActiveAttackId(ArchInquisitorBossMath.ATTACK_NONE);
                deployRubberChainBindingStakes(serverLevel);
            }
            return;
        }

        // 6. Resolve telegraphed Phase 1 Censer-Scythe Wide Cleave
        if (this.pendingCleaveTicks > 0) {
            this.pendingCleaveTicks--;
            setActiveAttackId(ArchInquisitorBossMath.ATTACK_CLEAVE);
            setWindupProgress(1.0F - (this.pendingCleaveTicks / (float) ArchInquisitorBossMath.CLEAVE_WINDUP_TICKS));
            if (this.pendingCleaveTicks == 0) {
                setWindupProgress(0.0F);
                setActiveAttackId(ArchInquisitorBossMath.ATTACK_NONE);
                executeCenserScytheWideCleave(serverLevel, currentPhase);
            }
            return;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive() || this.recoveryTicks > 0) {
            setWindupProgress(0.0F);
            setActiveAttackId(ArchInquisitorBossMath.ATTACK_NONE);
            return;
        }

        double distSq = this.distanceToSqr(target);

        // Phase 3 Signature (<=30% HP): Judgment Halo Beam
        if (currentPhase >= ArchInquisitorBossMath.PHASE_3
                && this.beamCooldown <= 0
                && distSq >= 12.0 && distSq <= ArchInquisitorBossMath.BEAM_RANGE * ArchInquisitorBossMath.BEAM_RANGE) {
            this.beamTargetX = target.getX();
            this.beamTargetY = target.getY() + target.getBbHeight() * 0.5;
            this.beamTargetZ = target.getZ();
            this.pendingBeamTicks = ArchInquisitorBossMath.BEAM_WINDUP_TICKS;
            this.beamCooldown = 145;
            this.getLookControl().setLookAt(target, 30.0F, 30.0F);
            playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_JUDGMENT_BEAM.get(), 0.92F, 0.90F);
            return;
        }

        // Phase 2+ Signature: Crimson Ritual Nova when surrounded or medium-close
        if (currentPhase >= ArchInquisitorBossMath.PHASE_2
                && this.novaCooldown <= 0
                && distSq <= ArchInquisitorBossMath.NOVA_RADIUS * ArchInquisitorBossMath.NOVA_RADIUS) {
            this.pendingNovaTicks = ArchInquisitorBossMath.NOVA_WINDUP_TICKS;
            this.novaCooldown = currentPhase >= ArchInquisitorBossMath.PHASE_3 ? 135 : 170;
            this.getLookControl().setLookAt(target, 30.0F, 30.0F);
            playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_RITUAL_NOVA.get(), 0.95F, 0.88F);
            return;
        }

        // Phase 2+ Signature: Fanatic Choir Summon (spawns cultists if under arena cap)
        if (currentPhase >= ArchInquisitorBossMath.PHASE_2
                && this.choirCooldown <= 0
                && countNearbyCultists(serverLevel) < ArchInquisitorBossMath.MAX_ACTIVE_CHOIR_CULTISTS) {
            this.pendingChoirTicks = ArchInquisitorBossMath.CHOIR_WINDUP_TICKS;
            this.choirCooldown = currentPhase >= ArchInquisitorBossMath.PHASE_3 ? 210 : 250;
            this.getLookControl().setLookAt(target, 30.0F, 30.0F);
            playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_CHANT.get(), 0.85F, 0.82F);
            return;
        }

        // Phase 1+ Signature: Rubber-Chain Binding Stakes
        if (this.chainsCooldown <= 0
                && this.stakeTicksRemaining == 0
                && distSq >= 9.0
                && distSq <= ArchInquisitorBossMath.STAKE_CAST_RANGE * ArchInquisitorBossMath.STAKE_CAST_RANGE) {
            this.stakeAnchorX = target.getX();
            this.stakeAnchorY = target.getY();
            this.stakeAnchorZ = target.getZ();
            this.pendingChainsTicks = ArchInquisitorBossMath.STAKE_WINDUP_TICKS;
            this.chainsCooldown = currentPhase >= ArchInquisitorBossMath.PHASE_2 ? 125 : 155;
            this.getLookControl().setLookAt(target, 30.0F, 30.0F);
            playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_CHAINS.get(), 0.90F, 0.94F);
            return;
        }

        // Phase 1+ Signature: Censer-Scythe Wide Cleave
        if (this.cleaveCooldown <= 0
                && distSq <= ArchInquisitorBossMath.CLEAVE_RANGE * ArchInquisitorBossMath.CLEAVE_RANGE) {
            this.pendingCleaveTicks = ArchInquisitorBossMath.CLEAVE_WINDUP_TICKS;
            this.cleaveCooldown = switch (currentPhase) {
                case ArchInquisitorBossMath.PHASE_3 -> 52;
                case ArchInquisitorBossMath.PHASE_2 -> 64;
                default -> 78;
            };
            this.getLookControl().setLookAt(target, 30.0F, 30.0F);
            playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_CLEAVE.get(), 0.88F, 0.86F);
        }
    }

    private void advanceToPhase(ServerLevel serverLevel, int newPhase) {
        setBossPhase(newPhase);
        this.bossEvent.setName(buildCrimsonGoldBossTitle(this.getDisplayName(), newPhase));
        this.bossEvent.setCreateWorldFog(newPhase >= ArchInquisitorBossMath.PHASE_3);
        this.roarAnimTicks = ArchInquisitorBossMath.ROAR_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_PHASE_ROAR);

        if (newPhase == ArchInquisitorBossMath.PHASE_2) {
            this.choirCooldown = 28;
            this.novaCooldown = 48;
            playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_RITUAL_NOVA.get(), 1.05F, 0.92F);
        } else if (newPhase >= ArchInquisitorBossMath.PHASE_3) {
            this.beamCooldown = 26;
            this.novaCooldown = Math.min(this.novaCooldown, 44);
            playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_JUDGMENT_BEAM.get(), 1.08F, 0.84F);
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            for (int i = 0; i < 8; i++) {
                double ang = (Mth.TWO_PI * i) / 8.0;
                double px = this.getX() + Math.cos(ang) * 3.0;
                double pz = this.getZ() + Math.sin(ang) * 3.0;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? CRIMSON_SEAL_DUST : LITURGICAL_GOLD_DUST,
                        px, this.getY() + 2.4, pz, 1, 0.18, 0.25, 0.18, 0.05
                );
            }
        }
    }

    // -------------------------------------------------------------------------
    // Phase 1 Attack A: Censer-Scythe Wide Cleave
    // -------------------------------------------------------------------------

    private void executeCenserScytheWideCleave(ServerLevel serverLevel, int phase) {
        this.cleaveAnimTicks = ArchInquisitorBossMath.CLEAVE_ANIM_TICKS;
        this.recoveryTicks = 14;
        serverLevel.broadcastEntityEvent(this, EVENT_CLEAVE);
        playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_CLEAVE.get(), 0.98F, 1.04F);

        double yawRad = Math.toRadians(this.getYRot());
        double fwdX = -Math.sin(yawRad);
        double fwdZ = Math.cos(yawRad);
        double range = ArchInquisitorBossMath.CLEAVE_RANGE;
        float dmg = ArchInquisitorBossMath.computeCleaveDamage(phase);

        AABB box = this.getBoundingBox().inflate(range, 3.0, range);
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            if (!ArchInquisitorBossMath.isInCenserCleaveArc(dx, dz, fwdX, fwdZ, range)) {
                continue;
            }
            if (victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg)) {
                ModEffectsV2.applyBlackGooCoating(victim, 180, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 1), this);
                double hDist = Math.max(0.4, Math.hypot(dx, dz));
                Vec3 cur = victim.getDeltaMovement();
                victim.setDeltaMovement(
                        cur.x * 0.25 + (dx / hDist) * 1.18,
                        Math.max(cur.y, 0.34),
                        cur.z * 0.25 + (dz / hDist) * 1.18
                );
                victim.needsSync = true;
                if (victim instanceof ServerPlayer sp) {
                    sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                }
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            double baseAng = Math.atan2(fwdZ, fwdX);
            for (int i = 0; i < 10; i++) {
                double t = -1.35 + (2.70 * i) / 9.0;
                double ang = baseAng + t;
                double r = 3.2 + (i & 1) * 1.8;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? CRIMSON_SEAL_DUST : LITURGICAL_GOLD_DUST,
                        this.getX() + Math.cos(ang) * r,
                        this.getY() + 1.85 + Math.sin(i * 0.5) * 0.35,
                        this.getZ() + Math.sin(ang) * r,
                        1, 0.14, 0.12, 0.14, 0.04
                );
            }
        }
    }

    // -------------------------------------------------------------------------
    // Phase 1 Attack B: Rubber-Chain Binding Stakes (Roots/Slows + Visual Chains)
    // -------------------------------------------------------------------------

    private void deployRubberChainBindingStakes(ServerLevel serverLevel) {
        this.chainsAnimTicks = ArchInquisitorBossMath.STAKE_ANIM_TICKS;
        this.stakeTicksRemaining = ArchInquisitorBossMath.STAKE_DURATION_TICKS;
        this.recoveryTicks = 14;
        serverLevel.broadcastEntityEvent(this, EVENT_CHAINS);

        int bx = Mth.floor(this.stakeAnchorX);
        int by = Mth.floor(this.stakeAnchorY);
        int bz = Mth.floor(this.stakeAnchorZ);
        if (!isLoadedAndInBounds(serverLevel, bx, by, bz)) {
            this.stakeTicksRemaining = 0;
            return;
        }

        playClampedBossSound(serverLevel, this.scratchPos, ModArchInquisitorBossV3.SOUND_CHAINS.get(), 0.96F, 1.02F);

        double r = ArchInquisitorBossMath.STAKE_BIND_RADIUS;
        AABB impactBox = new AABB(
                this.stakeAnchorX - r, this.stakeAnchorY - 2.0, this.stakeAnchorZ - r,
                this.stakeAnchorX + r, this.stakeAnchorY + 3.5, this.stakeAnchorZ + r
        );
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, impactBox, this.validTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            if (victim.hurtServer(serverLevel, this.damageSources().indirectMagic(this, this),
                    ArchInquisitorBossMath.STAKE_IMPACT_DAMAGE)) {
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, ArchInquisitorBossMath.STAKE_SLOWNESS_TICKS, 4), this);
                ModEffectsV2.applyBlackGooCoating(victim, 200, 1);
            }
        }

        emitRubberChainStakeVisuals(serverLevel, victims);
    }

    private void tickRubberChainBindingStakes(ServerLevel serverLevel) {
        double r = ArchInquisitorBossMath.STAKE_BIND_RADIUS * 1.65;
        AABB bindBox = new AABB(
                this.stakeAnchorX - r, this.stakeAnchorY - 2.0, this.stakeAnchorZ - r,
                this.stakeAnchorX + r, this.stakeAnchorY + 4.0, this.stakeAnchorZ + r
        );
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, bindBox, this.validTargetPredicate);
        boolean constrictTick = (this.stakeTicksRemaining % 15) == 0;

        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = this.stakeAnchorX - victim.getX();
            double dz = this.stakeAnchorZ - victim.getZ();
            double dist = Math.hypot(dx, dz);
            double pull = ArchInquisitorBossMath.computeChainStakeBindingPull(
                    dist,
                    victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE)
            );
            if (pull > 0.0 && dist > 0.45) {
                double inv = 1.0 / dist;
                Vec3 cur = victim.getDeltaMovement();
                victim.setDeltaMovement(
                        cur.x * 0.45 + dx * inv * pull,
                        Math.min(cur.y, 0.02),
                        cur.z * 0.45 + dz * inv * pull
                );
                victim.needsSync = true;
                if (victim instanceof ServerPlayer sp && (this.stakeTicksRemaining % 4) == 0) {
                    sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                }
            }
            if (constrictTick && dist <= ArchInquisitorBossMath.STAKE_BIND_RADIUS) {
                victim.hurtServer(serverLevel, this.damageSources().indirectMagic(this, this),
                        ArchInquisitorBossMath.STAKE_TICK_DAMAGE);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 35, 3), this);
            }
        }

        if ((this.stakeTicksRemaining % 6) == 0) {
            emitRubberChainStakeVisuals(serverLevel, victims);
        }
    }

    private void emitRubberChainStakeVisuals(ServerLevel serverLevel, List<LivingEntity> victims) {
        if (!serverLevel.hasNearbyAlivePlayer(this.stakeAnchorX, this.stakeAnchorY, this.stakeAnchorZ, 64.0)) {
            return;
        }
        // 4 perimeter crimson-obsidian rubber binding stakes around the anchor
        for (int s = 0; s < 4; s++) {
            double ang = (Math.PI * 0.5) * s + 0.4;
            double sx = this.stakeAnchorX + Math.cos(ang) * 2.4;
            double sz = this.stakeAnchorZ + Math.sin(ang) * 2.4;
            serverLevel.sendParticles(OBSIDIAN_RUBBER_DUST, sx, this.stakeAnchorY + 0.8, sz, 1, 0.06, 0.45, 0.06, 0.01);
            serverLevel.sendParticles(CRIMSON_SEAL_DUST, sx, this.stakeAnchorY + 1.5, sz, 1, 0.05, 0.10, 0.05, 0.02);
        }
        // Visual rubber-chain links from stake anchor to bound victims (capped <= 2 victims)
        int linkTargets = Math.min(2, victims.size());
        for (int v = 0; v < linkTargets; v++) {
            LivingEntity victim = victims.get(v);
            for (int step = 1; step <= 4; step++) {
                double t = step / 5.0;
                double cx = this.stakeAnchorX + (victim.getX() - this.stakeAnchorX) * t;
                double cy = this.stakeAnchorY + 0.7 + (victim.getY() + 0.9 - (this.stakeAnchorY + 0.7)) * t;
                double cz = this.stakeAnchorZ + (victim.getZ() - this.stakeAnchorZ) * t;
                serverLevel.sendParticles(
                        (step & 1) == 0 ? OBSIDIAN_RUBBER_DUST : CRIMSON_SEAL_DUST,
                        cx, cy, cz, 1, 0.04, 0.04, 0.04, 0.0
                );
            }
        }
    }

    // -------------------------------------------------------------------------
    // Phase 2 Attack A (<=65% HP): Fanatic Choir Summon (Spawns Cultists)
    // -------------------------------------------------------------------------

    private void executeFanaticChoirSummon(ServerLevel serverLevel, int phase) {
        this.choirAnimTicks = ArchInquisitorBossMath.CHOIR_ANIM_TICKS;
        this.recoveryTicks = 16;
        serverLevel.broadcastEntityEvent(this, EVENT_CHOIR);
        playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_RITUAL_NOVA.get(), 0.92F, 1.12F);

        int nearby = countNearbyCultists(serverLevel);
        int toSpawn = ArchInquisitorBossMath.computeChoirSpawnCount(phase, nearby);
        if (toSpawn <= 0) {
            return;
        }

        Optional<EntityType<?>> cultistTypeOpt = BuiltInRegistries.ENTITY_TYPE.getOptional(CULTIST_ENTITY_ID);
        if (cultistTypeOpt.isEmpty()) {
            return;
        }
        EntityType<?> cultistType = cultistTypeOpt.get();
        LivingEntity currentTarget = this.getTarget();

        for (int i = 0; i < toSpawn; i++) {
            int idx = i % ArchInquisitorBossMath.CHOIR_OFFSET_COS.length;
            double sx = this.getX() + ArchInquisitorBossMath.CHOIR_OFFSET_COS[idx] * ArchInquisitorBossMath.CHOIR_RING_RADIUS;
            double sy = this.getY() + 0.25;
            double sz = this.getZ() + ArchInquisitorBossMath.CHOIR_OFFSET_SIN[idx] * ArchInquisitorBossMath.CHOIR_RING_RADIUS;
            if (!isLoadedAndInBounds(serverLevel, Mth.floor(sx), Mth.floor(sy), Mth.floor(sz))) {
                continue;
            }
            Entity spawned = cultistType.create(serverLevel, EntitySpawnReason.REINFORCEMENT);
            if (spawned == null) {
                continue;
            }
            spawned.setPos(sx, sy, sz);
            if (spawned instanceof Mob mob && currentTarget != null && currentTarget.isAlive()) {
                mob.setTarget(currentTarget);
            }
            if (serverLevel.addFreshEntity(spawned)
                    && serverLevel.hasNearbyAlivePlayer(sx, sy, sz, 64.0)) {
                serverLevel.sendParticles(CRIMSON_SEAL_DUST, sx, sy + 1.0, sz, 4, 0.45, 0.65, 0.45, 0.04);
                serverLevel.sendParticles(LITURGICAL_GOLD_DUST, sx, sy + 1.4, sz, 2, 0.35, 0.40, 0.35, 0.04);
            }
        }
    }

    private int countNearbyCultists(ServerLevel serverLevel) {
        Optional<EntityType<?>> cultistTypeOpt = BuiltInRegistries.ENTITY_TYPE.getOptional(CULTIST_ENTITY_ID);
        if (cultistTypeOpt.isEmpty()) {
            return 0;
        }
        EntityType<?> cultistType = cultistTypeOpt.get();
        double r = ArchInquisitorBossMath.CHOIR_COUNT_RADIUS;
        AABB box = this.getBoundingBox().inflate(r, 16.0, r);
        List<Entity> matches = serverLevel.getEntities(
                (Entity) null,
                box,
                e -> e.isAlive() && e.getType() == cultistType
        );
        return matches.size();
    }

    // -------------------------------------------------------------------------
    // Phase 2 Attack B (<=65% HP): Crimson Ritual Nova
    // -------------------------------------------------------------------------

    private void emitNovaTelegraphRing(ServerLevel serverLevel) {
        if (!serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            return;
        }
        float progress = getWindupProgress();
        double radius = 2.5 + progress * (ArchInquisitorBossMath.NOVA_RADIUS - 2.5);
        for (int i = 0; i < 8; i++) {
            double ang = (Mth.TWO_PI * i) / 8.0 + progress * 0.8;
            serverLevel.sendParticles(
                    (i & 1) == 0 ? CRIMSON_SEAL_DUST : LITURGICAL_GOLD_DUST,
                    this.getX() + Math.cos(ang) * radius,
                    this.getY() + 0.65,
                    this.getZ() + Math.sin(ang) * radius,
                    1, 0.12, 0.08, 0.12, 0.02
            );
        }
    }

    private void executeCrimsonRitualNova(ServerLevel serverLevel) {
        this.novaAnimTicks = ArchInquisitorBossMath.NOVA_ANIM_TICKS;
        this.recoveryTicks = 18;
        serverLevel.broadcastEntityEvent(this, EVENT_NOVA);
        playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_RITUAL_NOVA.get(), 1.05F, 0.98F);

        double radius = ArchInquisitorBossMath.NOVA_RADIUS;
        AABB box = this.getBoundingBox().inflate(radius, 4.5, radius);
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double dist = Math.hypot(dx, dz);
            float dmg = ArchInquisitorBossMath.computeCrimsonNovaDamage(dist);
            if (dmg <= 0.0F) {
                continue;
            }
            if (victim.hurtServer(serverLevel, this.damageSources().indirectMagic(this, this), dmg)) {
                victim.addEffect(new MobEffectInstance(MobEffects.WEAKNESS, 80, 1), this);
                ModEffectsV2.applyBlackGooCoating(victim, 200, 1);
                double hDist = Math.max(0.4, dist);
                Vec3 cur = victim.getDeltaMovement();
                victim.setDeltaMovement(
                        cur.x * 0.25 + (dx / hDist) * 1.25,
                        Math.max(cur.y, 0.42),
                        cur.z * 0.25 + (dz / hDist) * 1.25
                );
                victim.needsSync = true;
                if (victim instanceof ServerPlayer sp) {
                    sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
                }
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            for (int i = 0; i < 12; i++) {
                double ang = (Mth.TWO_PI * i) / 12.0;
                double r = 4.5 + (i & 1) * 3.8;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? CRIMSON_SEAL_DUST : JUDGMENT_CORONA_DUST,
                        this.getX() + Math.cos(ang) * r,
                        this.getY() + 1.2,
                        this.getZ() + Math.sin(ang) * r,
                        1, 0.22, 0.25, 0.22, 0.06
                );
            }
        }
    }

    // -------------------------------------------------------------------------
    // Phase 3 Attack (<=30% HP): Judgment Halo Beam
    // -------------------------------------------------------------------------

    private void emitBeamTelegraphLine(ServerLevel serverLevel) {
        if (!serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            return;
        }
        double ox = this.getX();
        double oy = this.getY() + 4.15;
        double oz = this.getZ();
        for (int step = 1; step <= 6; step++) {
            double t = step / 6.0;
            serverLevel.sendParticles(
                    LITURGICAL_GOLD_DUST,
                    ox + (this.beamTargetX - ox) * t,
                    oy + (this.beamTargetY - oy) * t,
                    oz + (this.beamTargetZ - oz) * t,
                    1, 0.06, 0.06, 0.06, 0.01
            );
        }
    }

    private void beginJudgmentHaloBeam(ServerLevel serverLevel) {
        this.beamTicksRemaining = ArchInquisitorBossMath.BEAM_CHANNEL_TICKS;
        setJudgmentBeamActive(true);
        setActiveAttackId(ArchInquisitorBossMath.ATTACK_BEAM);
        playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_JUDGMENT_BEAM.get(), 1.08F, 1.06F);
    }

    private void tickJudgmentHaloBeam(ServerLevel serverLevel) {
        // Slowly track active target so player can dodge laterally across the Basilica nave
        LivingEntity target = this.getTarget();
        if (target != null && target.isAlive()) {
            this.beamTargetX += (target.getX() - this.beamTargetX) * 0.08;
            this.beamTargetY += ((target.getY() + target.getBbHeight() * 0.5) - this.beamTargetY) * 0.08;
            this.beamTargetZ += (target.getZ() - this.beamTargetZ) * 0.08;
            this.getLookControl().setLookAt(this.beamTargetX, this.beamTargetY, this.beamTargetZ, 20.0F, 20.0F);
        }

        double ox = this.getX();
        double oy = this.getY() + 4.15;
        double oz = this.getZ();
        double dx = this.beamTargetX - ox;
        double dy = this.beamTargetY - oy;
        double dz = this.beamTargetZ - oz;
        double len = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (len < 0.25) {
            return;
        }
        double scale = ArchInquisitorBossMath.BEAM_RANGE / len;
        double ex = ox + dx * scale;
        double ey = oy + dy * scale;
        double ez = oz + dz * scale;

        if ((this.beamTicksRemaining % 6) == 0) {
            AABB beamBox = new AABB(
                    Math.min(ox, ex) - 2.0, Math.min(oy, ey) - 3.0, Math.min(oz, ez) - 2.0,
                    Math.max(ox, ex) + 2.0, Math.max(oy, ey) + 3.0, Math.max(oz, ez) + 2.0
            );
            List<LivingEntity> victims = serverLevel.getEntitiesOfClass(LivingEntity.class, beamBox, this.validTargetPredicate);
            for (int i = 0, n = victims.size(); i < n; i++) {
                LivingEntity victim = victims.get(i);
                if (!ArchInquisitorBossMath.isInsideJudgmentBeam(
                        victim.getX(),
                        victim.getY() + victim.getBbHeight() * 0.5,
                        victim.getZ(),
                        ox, oy, oz, ex, ey, ez,
                        ArchInquisitorBossMath.BEAM_HALF_WIDTH)) {
                    continue;
                }
                if (victim.hurtServer(serverLevel, this.damageSources().indirectMagic(this, this),
                        ArchInquisitorBossMath.BEAM_TICK_DAMAGE)) {
                    victim.igniteForSeconds(ArchInquisitorBossMath.BEAM_IGNITE_SECONDS);
                    victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 35, 1), this);
                }
            }
        }

        if ((this.beamTicksRemaining % 2) == 0
                && serverLevel.hasNearbyAlivePlayer(ox, oy, oz, 64.0)) {
            for (int step = 1; step <= 10; step++) {
                double t = step / 10.0;
                double px = ox + (ex - ox) * t;
                double py = oy + (ey - oy) * t;
                double pz = oz + (ez - oz) * t;
                serverLevel.sendParticles(
                        (step & 1) == 0 ? JUDGMENT_CORONA_DUST : CRIMSON_SEAL_DUST,
                        px, py, pz, 1, 0.12, 0.12, 0.12, 0.02
                );
            }
            serverLevel.sendParticles(ParticleTypes.FLAME, this.beamTargetX, this.beamTargetY, this.beamTargetZ, 2, 0.35, 0.35, 0.35, 0.04);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers, Client Particles & Melee Override
    // -------------------------------------------------------------------------

    private void spawnClientAmbientParticles() {
        int phase = getBossPhase();
        int interval = isJudgmentBeamActive() ? 2 : (phase >= ArchInquisitorBossMath.PHASE_3 ? 3 : (phase == ArchInquisitorBossMath.PHASE_2 ? 5 : 7));
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ang = this.tickCount * 0.24;
        double rad = isJudgmentBeamActive() ? 2.1 : 1.35;
        this.level().addParticle(
                phase >= ArchInquisitorBossMath.PHASE_3 ? JUDGMENT_CORONA_DUST
                        : (phase == ArchInquisitorBossMath.PHASE_2 ? CRIMSON_SEAL_DUST : LITURGICAL_GOLD_DUST),
                this.getX() + Math.cos(ang) * rad,
                this.getY() + 2.8 + this.random.nextDouble() * 1.5,
                this.getZ() + Math.sin(ang) * rad,
                0.0, 0.035, 0.0
        );
    }

    private boolean isLoadedAndInBounds(ServerLevel serverLevel, int bx, int by, int bz) {
        if (!serverLevel.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return false;
        }
        this.scratchPos.set(bx, by, bz);
        return serverLevel.isInWorldBounds(this.scratchPos)
                && serverLevel.getWorldBorder().isWithinBounds(this.scratchPos)
                && serverLevel.isLoaded(this.scratchPos);
    }

    private void playClampedBossSound(
            ServerLevel serverLevel,
            BlockPos pos,
            SoundEvent sound,
            float rawVolume,
            float pitch
    ) {
        float safeVol = LatexSoundThrottle.clampBossVolume(rawVolume);
        serverLevel.playSound(null, pos, sound, SoundSource.HOSTILE, safeVol, pitch);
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
        if (candidate instanceof Player player && player.isCreative()) {
            return false;
        }
        // Do not injure own summoned latex cultist choir
        return !CULTIST_ENTITY_ID.equals(BuiltInRegistries.ENTITY_TYPE.getKey(candidate.getType()));
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.cleaveAnimTicks = ArchInquisitorBossMath.CLEAVE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_CLEAVE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 160, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 1), this);
            playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_CLEAVE.get(), 0.85F, 0.96F);
        }
        return hurt;
    }

    // -------------------------------------------------------------------------
    // Ghost-Free Boss Bar Lifecycle, Arena Unseal on Defeat & Persistence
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
        this.bossEvent.setName(buildCrimsonGoldBossTitle(this.getDisplayName(), getBossPhase()));
    }

    @Override
    public void die(DamageSource damageSource) {
        super.die(damageSource);
        this.pendingCleaveTicks = 0;
        this.pendingChainsTicks = 0;
        this.pendingChoirTicks = 0;
        this.pendingNovaTicks = 0;
        this.pendingBeamTicks = 0;
        this.stakeTicksRemaining = 0;
        this.beamTicksRemaining = 0;
        setJudgmentBeamActive(false);
        setWindupProgress(0.0F);
        setActiveAttackId(ArchInquisitorBossMath.ATTACK_NONE);

        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            unsealBasilicaArena(serverLevel);
            playClampedBossSound(serverLevel, this.blockPosition(), ModArchInquisitorBossV3.SOUND_DEFEAT.get(), 1.05F, 1.0F);

            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
                serverLevel.sendParticles(LITURGICAL_GOLD_DUST, this.getX(), this.getY() + 2.6, this.getZ(), 8, 1.4, 1.4, 1.4, 0.08);
                serverLevel.sendParticles(CRIMSON_SEAL_DUST, this.getX(), this.getY() + 3.0, this.getZ(), 8, 1.3, 1.2, 1.3, 0.08);
            }
        }
    }

    /**
     * Unseals all {@link ArenaSealedTrimBlock} perimeter blocks in the Grand Fanatic Basilica
     * Sanctum bounding box upon boss defeat.
     */
    private void unsealBasilicaArena(ServerLevel serverLevel) {
        int cx = this.hasArenaAnchor ? this.arenaAnchorX : this.getBlockX();
        int cy = this.hasArenaAnchor ? this.arenaAnchorY : this.getBlockY();
        int cz = this.hasArenaAnchor ? this.arenaAnchorZ : this.getBlockZ();
        int minY = Math.max(serverLevel.getMinY(), ArchInquisitorBossMath.arenaMinY(cy));
        int maxY = Math.min(serverLevel.getMaxY() - 1, ArchInquisitorBossMath.arenaMaxY(cy));
        BlockPos minCorner = new BlockPos(ArchInquisitorBossMath.arenaMinX(cx), minY, ArchInquisitorBossMath.arenaMinZ(cz));
        BlockPos maxCorner = new BlockPos(ArchInquisitorBossMath.arenaMaxX(cx), maxY, ArchInquisitorBossMath.arenaMaxZ(cz));
        int unsealed = ArenaSealedTrimBlock.unsealArenaBox(serverLevel, minCorner, maxCorner);
        if (unsealed > 0) {
            Component msg = Component.translatable("message.latexcraft.v3_arch_inquisitor.arena_unsealed")
                    .withStyle(ChatFormatting.GOLD, ChatFormatting.BOLD);
            List<ServerPlayer> players = serverLevel.players();
            double maxDistSq = 72.0 * 72.0;
            for (int i = 0, n = players.size(); i < n; i++) {
                ServerPlayer p = players.get(i);
                if (p.distanceToSqr(this) <= maxDistSq) {
                    p.sendOverlayMessage(msg);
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
        output.putInt(TAG_CLEAVE_CD, Math.max(0, this.cleaveCooldown));
        output.putInt(TAG_CHAINS_CD, Math.max(0, this.chainsCooldown));
        output.putInt(TAG_CHOIR_CD, Math.max(0, this.choirCooldown));
        output.putInt(TAG_NOVA_CD, Math.max(0, this.novaCooldown));
        output.putInt(TAG_BEAM_CD, Math.max(0, this.beamCooldown));
        output.putInt(TAG_HAS_ARENA, this.hasArenaAnchor ? 1 : 0);
        output.putInt(TAG_ARENA_X, this.arenaAnchorX);
        output.putInt(TAG_ARENA_Y, this.arenaAnchorY);
        output.putInt(TAG_ARENA_Z, this.arenaAnchorZ);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        int phase = Math.clamp(input.getIntOr(TAG_PHASE, ArchInquisitorBossMath.PHASE_1),
                ArchInquisitorBossMath.PHASE_1, ArchInquisitorBossMath.PHASE_3);
        setBossPhase(phase);
        this.bossEvent.setCreateWorldFog(phase >= ArchInquisitorBossMath.PHASE_3);
        this.bossEvent.setName(buildCrimsonGoldBossTitle(this.getDisplayName(), phase));
        this.cleaveCooldown = Math.clamp(input.getIntOr(TAG_CLEAVE_CD, 44), 0, 240);
        this.chainsCooldown = Math.clamp(input.getIntOr(TAG_CHAINS_CD, 96), 0, 300);
        this.choirCooldown = Math.clamp(input.getIntOr(TAG_CHOIR_CD, 120), 0, 360);
        this.novaCooldown = Math.clamp(input.getIntOr(TAG_NOVA_CD, 104), 0, 300);
        this.beamCooldown = Math.clamp(input.getIntOr(TAG_BEAM_CD, 90), 0, 300);
        this.hasArenaAnchor = input.getIntOr(TAG_HAS_ARENA, 0) != 0;
        this.arenaAnchorX = input.getIntOr(TAG_ARENA_X, 0);
        this.arenaAnchorY = input.getIntOr(TAG_ARENA_Y, 0);
        this.arenaAnchorZ = input.getIntOr(TAG_ARENA_Z, 0);
        this.pendingCleaveTicks = 0;
        this.pendingChainsTicks = 0;
        this.pendingChoirTicks = 0;
        this.pendingNovaTicks = 0;
        this.pendingBeamTicks = 0;
        this.stakeTicksRemaining = 0;
        this.beamTicksRemaining = 0;
        setJudgmentBeamActive(false);
        setWindupProgress(0.0F);
        setActiveAttackId(ArchInquisitorBossMath.ATTACK_NONE);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(ArchInquisitorBossMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
    }

    // -------------------------------------------------------------------------
    // Boss Immunities & Throttled Audio Contract
    // -------------------------------------------------------------------------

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
        return ModArchInquisitorBossV3.SOUND_CHANT.get();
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
        return ModArchInquisitorBossV3.SOUND_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModArchInquisitorBossV3.SOUND_DEFEAT.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.85F;
    }
}
