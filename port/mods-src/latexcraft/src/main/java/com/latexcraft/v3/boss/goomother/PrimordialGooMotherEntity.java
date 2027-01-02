package com.latexcraft.v3.boss.goomother;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.blocks.structure.ArenaSealedTrimBlock;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Optional;
import java.util.function.Predicate;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.Style;
import net.minecraft.network.chat.TextColor;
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
import net.minecraft.world.entity.EntityTypes;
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
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import org.jetbrains.annotations.Nullable;

/**
 * Giant Boss #6 — <b>The Primordial Goo-Mother Hive</b>
 * ({@code latexcraft:v3_primordial_goomother}).
 *
 * <p>Colossal 6-block subterranean brood-horror reigning over the Deep Cavern Brood Nexus
 * ({@code 1,080 HP}, {@code 16} armor, custom magenta-black {@link ServerBossEvent} bar) with 3
 * escalating combat phases:
 * <ol>
 *   <li><b>Phase 1 (&gt;65% HP):</b> Seismic 10-Tendril Floor Eruption + Viscous Goo Coating
 *       Floodwave (applies high-intensity visible V3 goo coating + lingering floor pools).</li>
 *   <li><b>Phase 2 (&lt;=65% HP):</b> Hive Brood-Spawn Pods (capped subterranean broodling bursts)
 *       + Acidic Spore Rain (bioluminescent goo-coating synergy + poison canopy).</li>
 *   <li><b>Phase 3 (&lt;=30% HP):</b> Abyssal Maw Gravity Pull + Primordial Hive Rampage, and
 *       automatic {@link ArenaSealedTrimBlock#unsealArenaBox} arena unsealing upon defeat.</li>
 * </ol>
 *
 * <p>Strictly dedicated-server safe (zero client imports) and never added to natural biome spawns.
 */
public class PrimordialGooMotherEntity extends Monster {

    public static final String ENTITY_ID = GooMotherIds.BOSS_ENTITY_ID;
    public static final String BROODLING_TAG = "latexcraft_v3_goomother_broodling";

    // Animation durations (ticks)
    public static final int ERUPTION_WINDUP_TICKS = 16;
    public static final int ERUPTION_ANIM_TICKS = 24;
    public static final int FLOODWAVE_WINDUP_TICKS = 14;
    public static final int FLOODWAVE_ANIM_TICKS = 26;
    public static final int BROOD_POD_ANIM_TICKS = 24;
    public static final int SPORE_RAIN_DURATION_TICKS = 70;
    public static final int GRAVITY_PULL_DURATION_TICKS = 56;
    public static final int RAMPAGE_DURATION_TICKS = 90;
    public static final int ROAR_ANIM_TICKS = 34;

    // One-byte entity event IDs for smooth client animation triggers
    private static final byte EVENT_TENDRIL_ERUPTION = 60;
    private static final byte EVENT_FLOODWAVE = 61;
    private static final byte EVENT_BROOD_POD = 62;
    private static final byte EVENT_SPORE_RAIN = 63;
    private static final byte EVENT_PHASE_ROAR = 64;

    // Persistence keys (MC 26.4 ValueInput / ValueOutput)
    private static final String TAG_PHASE = "GooMotherPhase";
    private static final String TAG_ERUPTION_CD = "GooMotherEruptionCd";
    private static final String TAG_FLOODWAVE_CD = "GooMotherFloodwaveCd";
    private static final String TAG_BROOD_POD_CD = "GooMotherBroodPodCd";
    private static final String TAG_SPORE_RAIN_CD = "GooMotherSporeRainCd";
    private static final String TAG_GRAVITY_CD = "GooMotherGravityCd";
    private static final String TAG_RAMPAGE_CD = "GooMotherRampageCd";
    private static final String TAG_HAS_ARENA = "GooMotherHasArena";
    private static final String TAG_ARENA_X = "GooMotherArenaX";
    private static final String TAG_ARENA_Y = "GooMotherArenaY";
    private static final String TAG_ARENA_Z = "GooMotherArenaZ";

    // Boss bar magenta-black custom hex styles
    private static final Style BOSSBAR_FRAME_STYLE = Style.EMPTY.withColor(TextColor.fromRgb(0x2B0C38)).withBold(true);
    private static final Style BOSSBAR_PHASE1_STYLE = Style.EMPTY.withColor(TextColor.fromRgb(0xE03CC2)).withBold(true);
    private static final Style BOSSBAR_PHASE2_STYLE = Style.EMPTY.withColor(TextColor.fromRgb(0xF04098)).withBold(true);
    private static final Style BOSSBAR_PHASE3_STYLE = Style.EMPTY.withColor(TextColor.fromRgb(0x46E0EA)).withBold(true);

    // Pre-allocated static particle options (zero per-tick GC allocations)
    private static final DustParticleOptions OBSIDIAN_GOO_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.55F);
    private static final DustParticleOptions MAGENTA_BROOD_DUST =
            new DustParticleOptions(0xDC34C0, 1.45F);
    private static final DustParticleOptions CYAN_SPORE_DUST =
            new DustParticleOptions(0x34D6E0, 1.30F);
    private static final DustParticleOptions ABYSS_MAW_DUST =
            new DustParticleOptions(0x741C98, 1.60F);

    // Synced entity data (change-guarded to avoid unnecessary network traffic)
    private static final EntityDataAccessor<Integer> DATA_PHASE =
            SynchedEntityData.defineId(PrimordialGooMotherEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Float> DATA_WINDUP_PROGRESS =
            SynchedEntityData.defineId(PrimordialGooMotherEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_GRAVITY_PULL =
            SynchedEntityData.defineId(PrimordialGooMotherEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_RAMPAGE =
            SynchedEntityData.defineId(PrimordialGooMotherEntity.class, EntityDataSerializers.BOOLEAN);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> validTargetPredicate = this::isValidHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(4);
    private final List<ViscousGooPool> activeGooPools = new ArrayList<>(GooMotherPhaseMath.MAX_ACTIVE_GOO_POOLS);
    private final List<PendingBroodPod> pendingBroodPods = new ArrayList<>(GooMotherPhaseMath.MAX_PENDING_BROOD_PODS);

    private int currentPhase = GooMotherPhaseMath.PHASE_1;
    private @Nullable BlockPos arenaOrigin;

    // Ability cooldowns & active channels (server-side)
    private int eruptionCooldown = 48;
    private int floodwaveCooldown = 86;
    private int broodPodCooldown = 110;
    private int sporeRainCooldown = 135;
    private int gravityPullCooldown = 120;
    private int rampageCooldown = 180;

    private int pendingEruptionTicks = 0;
    private float pendingEruptionAngleOffset = 0.0F;
    private int pendingFloodwaveTicks = 0;
    private int sporeRainTicksRemaining = 0;
    private int gravityPullTicksRemaining = 0;
    private int rampageTicksRemaining = 0;
    private int recoveryTicks = 0;

    // Client + server local animation countdowns driven by 1-byte broadcastEntityEvent
    private int eruptionAnimTicks = 0;
    private int floodwaveAnimTicks = 0;
    private int broodPodAnimTicks = 0;
    private int sporeRainAnimTicks = 0;
    private int roarAnimTicks = 0;

    private float lastSyncedBossProgress = -1.0F;
    private int lastParticleBurstTick = -10;
    private boolean arenaUnsealedOnDeath = false;

    public PrimordialGooMotherEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = GooMotherPhaseMath.EXPERIENCE_REWARD;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                formatBossBarName(GooMotherPhaseMath.PHASE_1),
                BossEvent.BossBarColor.PINK,
                BossEvent.BossBarOverlay.NOTCHED_12
        );
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, GooMotherPhaseMath.MAX_HEALTH)
                .add(Attributes.ARMOR, GooMotherPhaseMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, GooMotherPhaseMath.ARMOR_TOUGHNESS)
                .add(Attributes.ATTACK_DAMAGE, GooMotherPhaseMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, GooMotherPhaseMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, GooMotherPhaseMath.FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, GooMotherPhaseMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.STEP_HEIGHT, GooMotherPhaseMath.STEP_HEIGHT);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE, GooMotherPhaseMath.PHASE_1);
        builder.define(DATA_WINDUP_PROGRESS, 0.0F);
        builder.define(DATA_GRAVITY_PULL, Boolean.FALSE);
        builder.define(DATA_RAMPAGE, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.05, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.65));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 32.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    // -------------------------------------------------------------------------
    // Arena Summon Hook & Origin Tracking
    // -------------------------------------------------------------------------

    /**
     * Called by {@link GooMotherSummonAltarBlock} immediately after adding this boss to the world:
     * locks in the arena anchor for defeat unsealing, faces the summoner, and triggers the awakening roar.
     */
    public void onSummonedAtArena(ServerLevel level, BlockPos altarPos, @Nullable Player summoner) {
        this.arenaOrigin = altarPos.immutable();
        this.setPersistenceRequired();
        this.roarAnimTicks = ROAR_ANIM_TICKS;
        level.broadcastEntityEvent(this, EVENT_PHASE_ROAR);

        if (summoner != null) {
            double dx = summoner.getX() - this.getX();
            double dz = summoner.getZ() - this.getZ();
            float yaw = (float) (Math.toDegrees(Math.atan2(dz, dx)) - 90.0);
            this.setYRot(yaw);
            this.setYHeadRot(yaw);
            this.yBodyRot = yaw;
            if (!summoner.isCreative() && !summoner.isSpectator()) {
                this.setTarget(summoner);
            }
        }
        playBossSfx(level, ModGooMotherBossV3.SOUND_ROAR.get(), 1.12F, 0.86F);
    }

    public @Nullable BlockPos getArenaOrigin() {
        return this.arenaOrigin;
    }

    // -------------------------------------------------------------------------
    // Synced State & Client Animation Accessors
    // -------------------------------------------------------------------------

    public int getPhaseIndex() {
        return Math.clamp(this.entityData.get(DATA_PHASE), GooMotherPhaseMath.PHASE_1, GooMotherPhaseMath.PHASE_3);
    }

    private void setSyncedPhase(int phase) {
        int clamped = Math.clamp(phase, GooMotherPhaseMath.PHASE_1, GooMotherPhaseMath.PHASE_3);
        if (this.entityData.get(DATA_PHASE) != clamped) {
            this.entityData.set(DATA_PHASE, clamped);
        }
    }

    public float getWindupProgress() {
        return Math.clamp(this.entityData.get(DATA_WINDUP_PROGRESS), 0.0F, 1.0F);
    }

    private void setWindupProgress(float progress) {
        float clamped = Math.clamp(progress, 0.0F, 1.0F);
        float quantized = clamped <= 0.01F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 4.0F) * 0.25F);
        if (Math.abs(this.entityData.get(DATA_WINDUP_PROGRESS) - quantized) >= 0.01F) {
            this.entityData.set(DATA_WINDUP_PROGRESS, quantized);
        }
    }

    public boolean isGravityPullActive() {
        return this.entityData.get(DATA_GRAVITY_PULL);
    }

    private void setGravityPullActive(boolean active) {
        if (this.entityData.get(DATA_GRAVITY_PULL) != active) {
            this.entityData.set(DATA_GRAVITY_PULL, active);
        }
    }

    public boolean isRampageActive() {
        return this.entityData.get(DATA_RAMPAGE);
    }

    private void setRampageActive(boolean active) {
        if (this.entityData.get(DATA_RAMPAGE) != active) {
            this.entityData.set(DATA_RAMPAGE, active);
        }
    }

    public float getEruptionProgress(float partialTick) {
        return animProgress(this.eruptionAnimTicks, ERUPTION_ANIM_TICKS, partialTick);
    }

    public float getFloodwaveProgress(float partialTick) {
        return animProgress(this.floodwaveAnimTicks, FLOODWAVE_ANIM_TICKS, partialTick);
    }

    public float getBroodPodProgress(float partialTick) {
        return animProgress(this.broodPodAnimTicks, BROOD_POD_ANIM_TICKS, partialTick);
    }

    public float getSporeRainProgress(float partialTick) {
        return animProgress(this.sporeRainAnimTicks, SPORE_RAIN_DURATION_TICKS, partialTick);
    }

    public float getRoarProgress(float partialTick) {
        return animProgress(this.roarAnimTicks, ROAR_ANIM_TICKS, partialTick);
    }

    private static float animProgress(int ticks, int duration, float partialTick) {
        if (ticks <= 0 || duration <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) duration), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_TENDRIL_ERUPTION) {
            this.eruptionAnimTicks = ERUPTION_ANIM_TICKS;
        } else if (id == EVENT_FLOODWAVE) {
            this.floodwaveAnimTicks = FLOODWAVE_ANIM_TICKS;
        } else if (id == EVENT_BROOD_POD) {
            this.broodPodAnimTicks = BROOD_POD_ANIM_TICKS;
        } else if (id == EVENT_SPORE_RAIN) {
            this.sporeRainAnimTicks = SPORE_RAIN_DURATION_TICKS;
        } else if (id == EVENT_PHASE_ROAR) {
            this.roarAnimTicks = ROAR_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    // -------------------------------------------------------------------------
    // Main Tick & 3-Phase Subterranean Hive Combat Loop
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.eruptionAnimTicks > 0) {
            this.eruptionAnimTicks--;
        }
        if (this.floodwaveAnimTicks > 0) {
            this.floodwaveAnimTicks--;
        }
        if (this.broodPodAnimTicks > 0) {
            this.broodPodAnimTicks--;
        }
        if (this.sporeRainAnimTicks > 0) {
            this.sporeRainAnimTicks--;
        }
        if (this.roarAnimTicks > 0) {
            this.roarAnimTicks--;
        }

        if (this.level().isClientSide()) {
            spawnClientAmbientParticles();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel level) {
        super.customServerAiStep(level);

        if (this.arenaOrigin == null) {
            this.arenaOrigin = this.blockPosition().immutable();
        }

        float hpFrac = GooMotherPhaseMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);
        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(level);
        }

        // Advance combat phases monotonically at <= 65% HP (Phase 2) and <= 30% HP (Phase 3)
        int targetPhase = GooMotherPhaseMath.computePhaseForHealth(this.getHealth(), this.getMaxHealth());
        if (targetPhase > this.currentPhase) {
            transitionToPhase(level, targetPhase);
        }

        // Always tick lingering cavern floor pools, incubating brood pods, acidic spore rain, and rampage timer
        tickActiveGooPools(level);
        tickPendingBroodPods(level);
        if (this.sporeRainTicksRemaining > 0) {
            this.sporeRainTicksRemaining--;
            tickAcidicSporeRain(level);
        }
        if (this.rampageTicksRemaining > 0) {
            this.rampageTicksRemaining--;
            if (this.rampageTicksRemaining == 0) {
                setRampageActive(false);
            }
        }

        // Tick down ability cooldowns (faster during Phase 3 Rampage)
        int cdStep = this.rampageTicksRemaining > 0 ? 2 : 1;
        this.eruptionCooldown = Math.max(0, this.eruptionCooldown - cdStep);
        this.floodwaveCooldown = Math.max(0, this.floodwaveCooldown - cdStep);
        this.broodPodCooldown = Math.max(0, this.broodPodCooldown - 1);
        this.sporeRainCooldown = Math.max(0, this.sporeRainCooldown - 1);
        this.gravityPullCooldown = Math.max(0, this.gravityPullCooldown - cdStep);
        this.rampageCooldown = Math.max(0, this.rampageCooldown - 1);
        if (this.recoveryTicks > 0) {
            this.recoveryTicks--;
        }

        // 1. Resolve telegraphed Seismic 10-Tendril Floor Eruption
        if (this.pendingEruptionTicks > 0) {
            this.pendingEruptionTicks--;
            setWindupProgress(1.0F - ((float) this.pendingEruptionTicks / (float) ERUPTION_WINDUP_TICKS));
            if ((this.pendingEruptionTicks % 4) == 0) {
                spawnEruptionTelegraphParticles(level);
            }
            if (this.pendingEruptionTicks == 0) {
                setWindupProgress(0.0F);
                executeSeismicTenTendrilEruption(level);
            }
            return;
        }

        // 2. Resolve telegraphed Viscous Goo Coating Floodwave
        if (this.pendingFloodwaveTicks > 0) {
            this.pendingFloodwaveTicks--;
            setWindupProgress(1.0F - ((float) this.pendingFloodwaveTicks / (float) FLOODWAVE_WINDUP_TICKS));
            if ((this.pendingFloodwaveTicks % 4) == 0 && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
                level.sendParticles(OBSIDIAN_GOO_DUST, this.getX(), this.getY() + 1.1, this.getZ(), 10, 2.4, 0.5, 2.4, 0.08);
                level.sendParticles(MAGENTA_BROOD_DUST, this.getX(), this.getY() + 1.4, this.getZ(), 8, 2.2, 0.6, 2.2, 0.08);
            }
            if (this.pendingFloodwaveTicks == 0) {
                setWindupProgress(0.0F);
                executeViscousGooFloodwave(level);
            }
            return;
        }

        // 3. Active Phase 3 Abyssal Maw Gravity Pull channel
        if (this.gravityPullTicksRemaining > 0) {
            this.gravityPullTicksRemaining--;
            tickAbyssalMawGravityPull(level);
            if (this.gravityPullTicksRemaining == 0) {
                setGravityPullActive(false);
                executeMawSnapFinish(level);
                this.recoveryTicks = this.rampageTicksRemaining > 0 ? 12 : 20;
            }
            return;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive() || this.recoveryTicks > 0) {
            setWindupProgress(0.0F);
            return;
        }

        double distSq = this.distanceToSqr(target);
        boolean rampaging = this.rampageTicksRemaining > 0;

        // Phase 3 (<= 30% HP): Abyssal Maw Gravity Pull & Primordial Hive Rampage
        if (this.currentPhase >= GooMotherPhaseMath.PHASE_3) {
            if (!rampaging && this.rampageCooldown <= 0 && distSq <= 22.0 * 22.0) {
                beginPrimordialRampage(level);
                return;
            }
            if (this.gravityPullCooldown <= 0 && distSq >= 16.0 && distSq <= GooMotherPhaseMath.GRAVITY_PULL_RADIUS * GooMotherPhaseMath.GRAVITY_PULL_RADIUS) {
                beginAbyssalMawGravityPull(level);
                return;
            }
        }

        // Phase 2+ (<= 65% HP): Hive Brood-Spawn Pods & Acidic Spore Rain
        if (this.currentPhase >= GooMotherPhaseMath.PHASE_2) {
            if (this.broodPodCooldown <= 0 && this.pendingBroodPods.isEmpty() && distSq <= 26.0 * 26.0) {
                launchHiveBroodSpawnPods(level);
                this.broodPodCooldown = this.currentPhase >= GooMotherPhaseMath.PHASE_3 ? 190 : 230;
                this.recoveryTicks = 18;
                return;
            }
            if (this.sporeRainCooldown <= 0 && this.sporeRainTicksRemaining <= 0 && distSq <= 20.0 * 20.0) {
                beginAcidicSporeRain(level);
                this.sporeRainCooldown = this.currentPhase >= GooMotherPhaseMath.PHASE_3 ? 175 : 210;
                this.recoveryTicks = 16;
                return;
            }
        }

        // Phase 1+ Core Signatures: Seismic 10-Tendril Floor Eruption & Viscous Goo Coating Floodwave
        if (this.eruptionCooldown <= 0 && distSq <= (GooMotherPhaseMath.ERUPTION_RADIUS + 2.5) * (GooMotherPhaseMath.ERUPTION_RADIUS + 2.5)) {
            this.pendingEruptionTicks = ERUPTION_WINDUP_TICKS;
            this.pendingEruptionAngleOffset = this.random.nextFloat() * Mth.TWO_PI;
            this.eruptionCooldown = switch (this.currentPhase) {
                case GooMotherPhaseMath.PHASE_3 -> 72;
                case GooMotherPhaseMath.PHASE_2 -> 90;
                default -> 108;
            };
            setWindupProgress(0.25F);
            this.getNavigation().stop();
            playBossSfx(level, ModGooMotherBossV3.SOUND_ROAR.get(), 0.94F, 0.78F);
            spawnEruptionTelegraphParticles(level);
            return;
        }

        if (this.floodwaveCooldown <= 0 && distSq <= (GooMotherPhaseMath.FLOODWAVE_RADIUS + 2.0) * (GooMotherPhaseMath.FLOODWAVE_RADIUS + 2.0)) {
            this.pendingFloodwaveTicks = FLOODWAVE_WINDUP_TICKS;
            this.floodwaveCooldown = switch (this.currentPhase) {
                case GooMotherPhaseMath.PHASE_3 -> 96;
                case GooMotherPhaseMath.PHASE_2 -> 118;
                default -> 136;
            };
            setWindupProgress(0.25F);
            this.getNavigation().stop();
            playBossSfx(level, ModGooMotherBossV3.SOUND_FLOODWAVE.get(), 0.92F, 0.84F);
        }
    }

    // -------------------------------------------------------------------------
    // Phase Transitions
    // -------------------------------------------------------------------------

    private void transitionToPhase(ServerLevel level, int newPhase) {
        this.currentPhase = Math.clamp(newPhase, GooMotherPhaseMath.PHASE_1, GooMotherPhaseMath.PHASE_3);
        setSyncedPhase(this.currentPhase);
        this.bossEvent.setName(formatBossBarName(this.currentPhase));
        this.roarAnimTicks = ROAR_ANIM_TICKS;
        level.broadcastEntityEvent(this, EVENT_PHASE_ROAR);
        playBossSfx(level, ModGooMotherBossV3.SOUND_ROAR.get(), 1.14F, this.currentPhase == 3 ? 0.72F : 0.84F);

        if (this.currentPhase == GooMotherPhaseMath.PHASE_2) {
            this.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, 120, 0, false, false));
            this.broodPodCooldown = 28;
            this.sporeRainCooldown = 76;
            broadcastNearbyOverlay(level, "message.latexcraft.v3_primordial_goomother.phase2", ChatFormatting.LIGHT_PURPLE);
        } else if (this.currentPhase == GooMotherPhaseMath.PHASE_3) {
            this.bossEvent.setCreateWorldFog(true);
            this.addEffect(new MobEffectInstance(MobEffects.SPEED, 260, 1, false, false));
            this.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, 180, 0, false, false));
            this.gravityPullCooldown = 26;
            this.rampageCooldown = 64;
            broadcastNearbyOverlay(level, "message.latexcraft.v3_primordial_goomother.phase3", ChatFormatting.AQUA);
            executeViscousGooFloodwave(level);
        }

        if (canEmitServerBurst() && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            for (int i = 0; i < 16; i++) {
                double ang = (Mth.TWO_PI * i) / 16.0;
                level.sendParticles(
                        (i & 1) == 0 ? MAGENTA_BROOD_DUST : CYAN_SPORE_DUST,
                        this.getX() + Math.cos(ang) * 3.4,
                        this.getY() + 2.4,
                        this.getZ() + Math.sin(ang) * 3.4,
                        2, 0.25, 0.55, 0.25, 0.08
                );
            }
        }
    }

    // -------------------------------------------------------------------------
    // Phase 1 Abilities: Seismic 10-Tendril Floor Eruption & Viscous Goo Floodwave
    // -------------------------------------------------------------------------

    private void spawnEruptionTelegraphParticles(ServerLevel level) {
        if (!level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            return;
        }
        double ringRadius = 4.6 + (1.0 - (this.pendingEruptionTicks / (double) ERUPTION_WINDUP_TICKS)) * 5.4;
        for (int i = 0; i < GooMotherPhaseMath.TENDRIL_COUNT; i++) {
            double[] pt = GooMotherPhaseMath.computeTendrilEruptionPoint(
                    this.getX(), this.getZ(), i, ringRadius, this.pendingEruptionAngleOffset);
            level.sendParticles(
                    (i & 1) == 0 ? MAGENTA_BROOD_DUST : OBSIDIAN_GOO_DUST,
                    pt[0], this.getY() + 0.25, pt[1],
                    2, 0.25, 0.12, 0.25, 0.02
            );
        }
    }

    private void executeSeismicTenTendrilEruption(ServerLevel level) {
        this.eruptionAnimTicks = ERUPTION_ANIM_TICKS;
        this.recoveryTicks = this.rampageTicksRemaining > 0 ? 10 : 18;
        level.broadcastEntityEvent(this, EVENT_TENDRIL_ERUPTION);
        playBossSfx(level, ModGooMotherBossV3.SOUND_ERUPTION.get(), 1.12F, 0.88F);

        double radius = GooMotherPhaseMath.ERUPTION_RADIUS + (this.currentPhase >= 3 ? 1.5 : 0.0);
        float baseDamage = switch (this.currentPhase) {
            case GooMotherPhaseMath.PHASE_3 -> 22.0F;
            case GooMotherPhaseMath.PHASE_2 -> 19.5F;
            default -> 17.0F;
        };

        AABB box = this.getBoundingBox().inflate(radius, 4.5, radius);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dist = this.distanceTo(victim);
            if (dist >= radius) {
                continue;
            }
            float dmg = GooMotherPhaseMath.computeRadialFalloffDamage(baseDamage, dist, radius, 0.42);
            if (dmg > 0.0F) {
                victim.hurtServer(level, this.damageSources().mobAttack(this), dmg);
                ModEffectsV2.applyBlackGooCoating(victim, 220, 1);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 70, 1), this);
                double dx = victim.getX() - this.getX();
                double dz = victim.getZ() - this.getZ();
                double hDist = Math.max(0.5, Math.hypot(dx, dz));
                victim.push((dx / hDist) * 1.15, 0.58, (dz / hDist) * 1.15);
            }
        }

        // Visual 10-tendril floor-spike eruption pillars along all 10 radial spokes
        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            for (int i = 0; i < GooMotherPhaseMath.TENDRIL_COUNT; i++) {
                double spokeR = 4.2 + ((i % 2) * 3.8);
                double[] pt = GooMotherPhaseMath.computeTendrilEruptionPoint(
                        this.getX(), this.getZ(), i, spokeR, this.pendingEruptionAngleOffset);
                level.sendParticles(OBSIDIAN_GOO_DUST, pt[0], this.getY() + 0.9, pt[1], 3, 0.30, 0.85, 0.30, 0.06);
                level.sendParticles(
                        (i & 1) == 0 ? MAGENTA_BROOD_DUST : CYAN_SPORE_DUST,
                        pt[0], this.getY() + 1.4, pt[1], 2, 0.25, 0.70, 0.25, 0.06
                );
            }
        }
    }

    private void executeViscousGooFloodwave(ServerLevel level) {
        this.floodwaveAnimTicks = FLOODWAVE_ANIM_TICKS;
        this.recoveryTicks = this.rampageTicksRemaining > 0 ? 12 : 20;
        level.broadcastEntityEvent(this, EVENT_FLOODWAVE);
        playBossSfx(level, ModGooMotherBossV3.SOUND_FLOODWAVE.get(), 1.08F, 0.86F);

        double radius = GooMotherPhaseMath.FLOODWAVE_RADIUS;
        float baseDamage = switch (this.currentPhase) {
            case GooMotherPhaseMath.PHASE_3 -> 14.5F;
            case GooMotherPhaseMath.PHASE_2 -> 12.5F;
            default -> 11.0F;
        };

        AABB box = this.getBoundingBox().inflate(radius, 4.0, radius);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dist = this.distanceTo(victim);
            if (dist >= radius) {
                continue;
            }
            float dmg = GooMotherPhaseMath.computeRadialFalloffDamage(baseDamage, dist, radius, 0.50);
            if (dmg > 0.0F) {
                victim.hurtServer(level, this.damageSources().mobAttack(this), dmg);
            }
            // Strong visible V3 goo coating (amplifier 2 = dense glossy obsidian shell + 10 dripping ribbons!)
            ModEffectsV2.applyBlackGooCoating(victim, 300, 2);
            ModEffectsV2.applyRubberscreen(victim, 120, 0);
            victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 90, 1), this);

            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double hDist = Math.max(0.5, Math.hypot(dx, dz));
            victim.push((dx / hDist) * 0.90, 0.24, (dz / hDist) * 0.90);
        }

        // Leave 3 bubbling viscous goo pools around the arena floor
        for (int p = 0; p < 3; p++) {
            double ang = (Mth.TWO_PI * p) / 3.0 + this.random.nextDouble() * 0.7;
            double rad = 5.5 + this.random.nextDouble() * 5.0;
            double px = this.getX() + Math.cos(ang) * rad;
            double pz = this.getZ() + Math.sin(ang) * rad;
            if (this.activeGooPools.size() >= GooMotherPhaseMath.MAX_ACTIVE_GOO_POOLS) {
                this.activeGooPools.remove(0);
            }
            this.activeGooPools.add(new ViscousGooPool(px, this.getY(), pz, 100));
        }

        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            for (int i = 0; i < 20; i++) {
                double ang = (Mth.TWO_PI * i) / 20.0;
                double r = 5.5 + (i % 3) * 2.5;
                level.sendParticles(
                        (i % 3) == 0 ? MAGENTA_BROOD_DUST : OBSIDIAN_GOO_DUST,
                        this.getX() + Math.cos(ang) * r,
                        this.getY() + 0.35,
                        this.getZ() + Math.sin(ang) * r,
                        2, 0.35, 0.18, 0.35, 0.04
                );
            }
        }
    }

    private void tickActiveGooPools(ServerLevel level) {
        if (this.activeGooPools.isEmpty()) {
            return;
        }
        Iterator<ViscousGooPool> it = this.activeGooPools.iterator();
        while (it.hasNext()) {
            ViscousGooPool pool = it.next();
            pool.ticksLeft--;
            if (pool.ticksLeft <= 0) {
                it.remove();
                continue;
            }
            if ((pool.ticksLeft % 8) == 0 && level.hasNearbyAlivePlayer(pool.x, pool.y, pool.z, 48.0)) {
                level.sendParticles(OBSIDIAN_GOO_DUST, pool.x, pool.y + 0.15, pool.z, 4, 1.5, 0.08, 1.5, 0.01);
                level.sendParticles(MAGENTA_BROOD_DUST, pool.x, pool.y + 0.22, pool.z, 2, 1.2, 0.10, 1.2, 0.01);
            }
            if ((pool.ticksLeft % 10) == 0) {
                for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, pool.area, this.validTargetPredicate)) {
                    double dx = victim.getX() - pool.x;
                    double dz = victim.getZ() - pool.z;
                    if (dx * dx + dz * dz <= ViscousGooPool.POOL_RADIUS * ViscousGooPool.POOL_RADIUS) {
                        ModEffectsV2.applyBlackGooCoating(victim, 160, 1);
                        victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 35, 1), this);
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Phase 2 Abilities: Hive Brood-Spawn Pods & Acidic Spore Rain
    // -------------------------------------------------------------------------

    private void launchHiveBroodSpawnPods(ServerLevel level) {
        int activeMinions = countNearbyBroodlings(level);
        int podCount = GooMotherPhaseMath.computeBroodPodCount(this.currentPhase, activeMinions);
        if (podCount <= 0) {
            return;
        }
        this.broodPodAnimTicks = BROOD_POD_ANIM_TICKS;
        level.broadcastEntityEvent(this, EVENT_BROOD_POD);
        playBossSfx(level, ModGooMotherBossV3.SOUND_FLOODWAVE.get(), 0.96F, 1.12F);

        for (int i = 0; i < podCount; i++) {
            double ang = (Mth.TWO_PI * i) / podCount + this.random.nextDouble() * 0.6;
            double dist = 5.5 + this.random.nextDouble() * 6.5;
            double px = this.getX() + Math.cos(ang) * dist;
            double pz = this.getZ() + Math.sin(ang) * dist;
            this.pendingBroodPods.add(new PendingBroodPod(px, this.getY() + 0.2, pz, 30, i));
        }
    }

    private void tickPendingBroodPods(ServerLevel level) {
        if (this.pendingBroodPods.isEmpty()) {
            return;
        }
        Iterator<PendingBroodPod> it = this.pendingBroodPods.iterator();
        while (it.hasNext()) {
            PendingBroodPod pod = it.next();
            pod.ticksLeft--;
            if ((pod.ticksLeft % 5) == 0 && level.hasNearbyAlivePlayer(pod.x, pod.y, pod.z, 64.0)) {
                level.sendParticles(MAGENTA_BROOD_DUST, pod.x, pod.y + 0.35, pod.z, 4, 0.45, 0.35, 0.45, 0.02);
                level.sendParticles(CYAN_SPORE_DUST, pod.x, pod.y + 0.50, pod.z, 2, 0.35, 0.30, 0.35, 0.02);
            }
            if (pod.ticksLeft <= 0) {
                hatchBroodPod(level, pod);
                it.remove();
            }
        }
    }

    private void hatchBroodPod(ServerLevel level, PendingBroodPod pod) {
        // Coat any players standing right on top of a hatching brood pod
        AABB burstBox = new AABB(pod.x - 3.0, pod.y - 1.0, pod.z - 3.0, pod.x + 3.0, pod.y + 3.0, pod.z + 3.0);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, burstBox, this.validTargetPredicate)) {
            ModEffectsV2.applyBlackGooCoating(victim, 180, 1);
            victim.hurtServer(level, this.damageSources().mobAttack(this), 6.0F);
        }

        if (level.hasNearbyAlivePlayer(pod.x, pod.y, pod.z, 64.0)) {
            level.sendParticles(MAGENTA_BROOD_DUST, pod.x, pod.y + 0.6, pod.z, 8, 0.6, 0.5, 0.6, 0.08);
            level.sendParticles(OBSIDIAN_GOO_DUST, pod.x, pod.y + 0.4, pod.z, 6, 0.5, 0.3, 0.5, 0.06);
        }

        if (countNearbyBroodlings(level) >= GooMotherPhaseMath.MAX_ACTIVE_BROOD_MINIONS) {
            return;
        }

        EntityType<?> broodType = resolveBroodlingEntityType(pod.variantIndex);
        Entity spawned = broodType.create(level, EntitySpawnReason.REINFORCEMENT);
        if (spawned == null) {
            return;
        }
        spawned.setPos(pod.x, pod.y + 0.25, pod.z);
        spawned.addTag(BROODLING_TAG);
        if (spawned instanceof Mob mob) {
            LivingEntity target = this.getTarget();
            if (target != null && target.isAlive()) {
                mob.setTarget(target);
            }
        }
        level.addFreshEntity(spawned);
    }

    private EntityType<?> resolveBroodlingEntityType(int variantIndex) {
        List<String> candidates = GooMotherIds.BROODLING_ENTITY_IDS;
        int start = Math.floorMod(variantIndex, candidates.size());
        for (int i = 0; i < candidates.size(); i++) {
            String rawId = candidates.get((start + i) % candidates.size());
            Identifier parsed = Identifier.tryParse(rawId);
            if (parsed != null) {
                Optional<EntityType<?>> opt = BuiltInRegistries.ENTITY_TYPE.getOptional(parsed);
                if (opt.isPresent()) {
                    return opt.get();
                }
            }
        }
        return EntityTypes.SILVERFISH;
    }

    private int countNearbyBroodlings(ServerLevel level) {
        AABB box = this.getBoundingBox().inflate(48.0, 24.0, 48.0);
        List<Entity> matches = level.getEntities(
                this,
                box,
                e -> e.isAlive() && e.entityTags().contains(BROODLING_TAG)
        );
        return matches.size();
    }

    private void beginAcidicSporeRain(ServerLevel level) {
        this.sporeRainTicksRemaining = SPORE_RAIN_DURATION_TICKS;
        this.sporeRainAnimTicks = SPORE_RAIN_DURATION_TICKS;
        level.broadcastEntityEvent(this, EVENT_SPORE_RAIN);
        playBossSfx(level, ModGooMotherBossV3.SOUND_FLOODWAVE.get(), 0.94F, 1.24F);
    }

    private void tickAcidicSporeRain(ServerLevel level) {
        double radius = GooMotherPhaseMath.SPORE_RAIN_RADIUS;
        if ((this.sporeRainTicksRemaining % 4) == 0 && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            for (int i = 0; i < 10; i++) {
                double ang = this.random.nextDouble() * Mth.TWO_PI;
                double rad = 2.0 + this.random.nextDouble() * (radius - 2.0);
                double sx = this.getX() + Math.cos(ang) * rad;
                double sz = this.getZ() + Math.sin(ang) * rad;
                double sy = this.getY() + 4.8 + this.random.nextDouble() * 2.4;
                level.sendParticles(
                        (i & 1) == 0 ? CYAN_SPORE_DUST : MAGENTA_BROOD_DUST,
                        sx, sy, sz, 1, 0.35, 0.65, 0.35, 0.02
                );
            }
        }

        if ((this.sporeRainTicksRemaining % 10) != 0) {
            return;
        }
        AABB canopy = this.getBoundingBox().inflate(radius, 8.0, radius);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, canopy, this.validTargetPredicate)) {
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            if ((dx * dx + dz * dz) <= radius * radius) {
                victim.hurtServer(level, this.damageSources().magic(), 4.5F);
                // Bioluminescent synergy: black goo coating + glowing triggers glowing cyan-violet V3 goo coating!
                ModEffectsV2.applyBlackGooCoating(victim, 220, 1);
                victim.addEffect(new MobEffectInstance(MobEffects.GLOWING, 140, 0), this);
                victim.addEffect(new MobEffectInstance(MobEffects.POISON, 70, 0), this);
            }
        }
    }

    // -------------------------------------------------------------------------
    // Phase 3 Abilities: Abyssal Maw Gravity Pull & Primordial Hive Rampage
    // -------------------------------------------------------------------------

    private void beginAbyssalMawGravityPull(ServerLevel level) {
        this.gravityPullTicksRemaining = GRAVITY_PULL_DURATION_TICKS;
        this.gravityPullCooldown = this.rampageTicksRemaining > 0 ? 155 : 200;
        setGravityPullActive(true);
        this.getNavigation().stop();
        playBossSfx(level, ModGooMotherBossV3.SOUND_VORTEX.get(), 1.10F, 0.88F);
    }

    private void tickAbyssalMawGravityPull(ServerLevel level) {
        double radius = GooMotherPhaseMath.GRAVITY_PULL_RADIUS;
        boolean rampaging = this.rampageTicksRemaining > 0;
        AABB box = this.getBoundingBox().inflate(radius, 6.5, radius);

        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = this.getX() - victim.getX();
            double dz = this.getZ() - victim.getZ();
            double dist = Math.hypot(dx, dz);
            double pull = GooMotherPhaseMath.computeGravityPullStrength(dist, 2.8, radius, rampaging);
            if (pull > 0.0) {
                victim.push((dx / dist) * pull, 0.025, (dz / dist) * pull);
            }
            if (dist <= GooMotherPhaseMath.MAW_CRUSH_RADIUS && (this.tickCount % 14) == 0) {
                victim.hurtServer(level, this.damageSources().mobAttack(this), rampaging ? 9.5F : 8.0F);
                ModEffectsV2.applyBlackGooCoating(victim, 320, 2);
                ModEffectsV2.applyRubberBound(victim, 35, 0, victim.position());
            }
        }

        if ((this.tickCount % 3) == 0 && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            double ang = this.tickCount * 0.58;
            double r = 4.4;
            level.sendParticles(
                    ABYSS_MAW_DUST,
                    this.getX() + Math.cos(ang) * r,
                    this.getY() + 2.4,
                    this.getZ() + Math.sin(ang) * r,
                    3, 0.30, 0.40, 0.30, 0.05
            );
            level.sendParticles(
                    CYAN_SPORE_DUST,
                    this.getX() - Math.cos(ang) * r,
                    this.getY() + 2.1,
                    this.getZ() - Math.sin(ang) * r,
                    3, 0.30, 0.35, 0.30, 0.05
            );
        }
    }

    private void executeMawSnapFinish(ServerLevel level) {
        playBossSfx(level, ModGooMotherBossV3.SOUND_ERUPTION.get(), 1.08F, 0.74F);
        double snapRadius = 7.5;
        AABB box = this.getBoundingBox().inflate(snapRadius, 4.0, snapRadius);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dist = this.distanceTo(victim);
            float dmg = GooMotherPhaseMath.computeRadialFalloffDamage(16.0F, dist, snapRadius, 0.45);
            if (dmg > 0.0F) {
                victim.hurtServer(level, this.damageSources().mobAttack(this), dmg);
                ModEffectsV2.applyBlackGooCoating(victim, 260, 2);
                double dx = victim.getX() - this.getX();
                double dz = victim.getZ() - this.getZ();
                double hDist = Math.max(0.5, Math.hypot(dx, dz));
                victim.push((dx / hDist) * 1.45, 0.45, (dz / hDist) * 1.45);
            }
        }
    }

    private void beginPrimordialRampage(ServerLevel level) {
        this.rampageTicksRemaining = RAMPAGE_DURATION_TICKS;
        this.rampageCooldown = 280;
        setRampageActive(true);
        this.roarAnimTicks = ROAR_ANIM_TICKS;
        level.broadcastEntityEvent(this, EVENT_PHASE_ROAR);
        this.addEffect(new MobEffectInstance(MobEffects.SPEED, RAMPAGE_DURATION_TICKS, 1, false, false));
        this.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, RAMPAGE_DURATION_TICKS, 0, false, false));
        playBossSfx(level, ModGooMotherBossV3.SOUND_ROAR.get(), 1.15F, 0.70F);
        broadcastNearbyOverlay(level, "message.latexcraft.v3_primordial_goomother.rampage", ChatFormatting.DARK_PURPLE);
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 200, this.currentPhase >= 2 ? 2 : 1);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 0), this);
            playBossSfx(serverLevel, ModGooMotherBossV3.SOUND_FLOODWAVE.get(), 0.88F, 0.94F);
        }
        return hurt;
    }

    // -------------------------------------------------------------------------
    // Arena Unseal, Ghost-Free Boss Bar, Persistence & Immunities
    // -------------------------------------------------------------------------

    private void unsealArenaOnDefeat(ServerLevel serverLevel) {
        if (this.arenaUnsealedOnDeath) {
            return;
        }
        this.arenaUnsealedOnDeath = true;

        BlockPos primaryCenter = this.arenaOrigin != null ? this.arenaOrigin : this.blockPosition();
        int unsealed = ArenaSealedTrimBlock.unsealArenaBox(
                serverLevel,
                GooMotherPhaseMath.computeArenaUnsealMin(primaryCenter),
                GooMotherPhaseMath.computeArenaUnsealMax(primaryCenter)
        );

        BlockPos defeatPos = this.blockPosition();
        if (defeatPos.distSqr(primaryCenter) > 144.0) {
            unsealed += ArenaSealedTrimBlock.unsealArenaBox(
                    serverLevel,
                    GooMotherPhaseMath.computeArenaUnsealMin(defeatPos),
                    GooMotherPhaseMath.computeArenaUnsealMax(defeatPos)
            );
        }

        if (unsealed > 0) {
            broadcastNearbyOverlay(serverLevel, "message.latexcraft.v3_primordial_goomother.arena_unsealed", ChatFormatting.AQUA);
        }
    }

    private Component formatBossBarName(int phase) {
        if (this.hasCustomName()) {
            return this.getDisplayName();
        }
        Style titleStyle = switch (phase) {
            case GooMotherPhaseMath.PHASE_3 -> BOSSBAR_PHASE3_STYLE;
            case GooMotherPhaseMath.PHASE_2 -> BOSSBAR_PHASE2_STYLE;
            default -> BOSSBAR_PHASE1_STYLE;
        };
        String numeral = switch (phase) {
            case GooMotherPhaseMath.PHASE_3 -> " III";
            case GooMotherPhaseMath.PHASE_2 -> " II";
            default -> " I";
        };
        return Component.literal("\u2726 ").setStyle(BOSSBAR_FRAME_STYLE)
                .append(Component.translatable("entity.latexcraft." + ENTITY_ID).setStyle(titleStyle))
                .append(Component.literal(numeral + " \u2726").setStyle(BOSSBAR_FRAME_STYLE));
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

    private void broadcastNearbyOverlay(ServerLevel level, String translationKey, ChatFormatting color) {
        Component msg = Component.translatable(translationKey).withStyle(color, ChatFormatting.BOLD);
        double maxSq = GooMotherPhaseMath.ANNOUNCEMENT_RADIUS * GooMotherPhaseMath.ANNOUNCEMENT_RADIUS;
        for (ServerPlayer player : level.players()) {
            if (player.distanceToSqr(this) <= maxSq) {
                player.sendOverlayMessage(msg);
            }
        }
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
        this.bossEvent.setName(formatBossBarName(this.currentPhase));
    }

    @Override
    public void die(DamageSource damageSource) {
        super.die(damageSource);
        this.pendingEruptionTicks = 0;
        this.pendingFloodwaveTicks = 0;
        this.sporeRainTicksRemaining = 0;
        this.gravityPullTicksRemaining = 0;
        this.rampageTicksRemaining = 0;
        this.activeGooPools.clear();
        this.pendingBroodPods.clear();
        setGravityPullActive(false);
        setRampageActive(false);
        setWindupProgress(0.0F);

        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            unsealArenaOnDefeat(serverLevel);
            playBossSfx(serverLevel, ModGooMotherBossV3.SOUND_DEATH.get(), 1.15F, 0.90F);
            serverLevel.sendParticles(MAGENTA_BROOD_DUST, this.getX(), this.getY() + 2.4, this.getZ(), 24, 2.2, 1.8, 2.2, 0.14);
            serverLevel.sendParticles(CYAN_SPORE_DUST, this.getX(), this.getY() + 2.8, this.getZ(), 20, 2.0, 1.6, 2.0, 0.14);
            serverLevel.sendParticles(OBSIDIAN_GOO_DUST, this.getX(), this.getY() + 1.6, this.getZ(), 20, 2.2, 1.4, 2.2, 0.12);
        }
    }

    @Override
    public void remove(Entity.RemovalReason reason) {
        clearBossBar();
        this.activeGooPools.clear();
        this.pendingBroodPods.clear();
        super.remove(reason);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_PHASE, this.currentPhase);
        output.putInt(TAG_ERUPTION_CD, Math.max(0, this.eruptionCooldown));
        output.putInt(TAG_FLOODWAVE_CD, Math.max(0, this.floodwaveCooldown));
        output.putInt(TAG_BROOD_POD_CD, Math.max(0, this.broodPodCooldown));
        output.putInt(TAG_SPORE_RAIN_CD, Math.max(0, this.sporeRainCooldown));
        output.putInt(TAG_GRAVITY_CD, Math.max(0, this.gravityPullCooldown));
        output.putInt(TAG_RAMPAGE_CD, Math.max(0, this.rampageCooldown));
        if (this.arenaOrigin != null) {
            output.putInt(TAG_HAS_ARENA, 1);
            output.putInt(TAG_ARENA_X, this.arenaOrigin.getX());
            output.putInt(TAG_ARENA_Y, this.arenaOrigin.getY());
            output.putInt(TAG_ARENA_Z, this.arenaOrigin.getZ());
        } else {
            output.putInt(TAG_HAS_ARENA, 0);
        }
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.currentPhase = Math.clamp(input.getIntOr(TAG_PHASE, GooMotherPhaseMath.PHASE_1),
                GooMotherPhaseMath.PHASE_1, GooMotherPhaseMath.PHASE_3);
        this.eruptionCooldown = Math.clamp(input.getIntOr(TAG_ERUPTION_CD, 48), 0, 300);
        this.floodwaveCooldown = Math.clamp(input.getIntOr(TAG_FLOODWAVE_CD, 86), 0, 300);
        this.broodPodCooldown = Math.clamp(input.getIntOr(TAG_BROOD_POD_CD, 110), 0, 360);
        this.sporeRainCooldown = Math.clamp(input.getIntOr(TAG_SPORE_RAIN_CD, 135), 0, 360);
        this.gravityPullCooldown = Math.clamp(input.getIntOr(TAG_GRAVITY_CD, 120), 0, 360);
        this.rampageCooldown = Math.clamp(input.getIntOr(TAG_RAMPAGE_CD, 180), 0, 400);

        if (input.getIntOr(TAG_HAS_ARENA, 0) != 0) {
            this.arenaOrigin = new BlockPos(
                    input.getIntOr(TAG_ARENA_X, this.getBlockX()),
                    input.getIntOr(TAG_ARENA_Y, this.getBlockY()),
                    input.getIntOr(TAG_ARENA_Z, this.getBlockZ())
            );
        }

        this.pendingEruptionTicks = 0;
        this.pendingFloodwaveTicks = 0;
        this.sporeRainTicksRemaining = 0;
        this.gravityPullTicksRemaining = 0;
        this.rampageTicksRemaining = 0;
        setSyncedPhase(this.currentPhase);
        setGravityPullActive(false);
        setRampageActive(false);
        setWindupProgress(0.0F);
        this.bossEvent.setCreateWorldFog(this.currentPhase >= GooMotherPhaseMath.PHASE_3);
        this.bossEvent.setName(formatBossBarName(this.currentPhase));
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(GooMotherPhaseMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
    }

    @Override
    public boolean canBeAffected(MobEffectInstance effectInstance) {
        if (effectInstance != null && (effectInstance.is(MobEffects.POISON)
                || effectInstance.is(ModEffectsV2.GOO_COATED_BLACK)
                || effectInstance.is(ModEffectsV2.RUBBER_BOUND))) {
            return false;
        }
        return super.canBeAffected(effectInstance);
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
    // Client Ambient Particles & Throttled Studio Audio
    // -------------------------------------------------------------------------

    private void spawnClientAmbientParticles() {
        int phase = getPhaseIndex();
        int interval = isGravityPullActive() || isRampageActive() ? 2 : (phase >= 2 ? 4 : 7);
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ang = this.tickCount * 0.28;
        double rad = isGravityPullActive() ? 3.2 : 2.1;
        DustParticleOptions dust = (this.tickCount & 1) == 0 ? MAGENTA_BROOD_DUST : CYAN_SPORE_DUST;
        this.level().addParticle(
                dust,
                this.getX() + Math.cos(ang) * rad,
                this.getY() + 1.6 + this.random.nextDouble() * 2.6,
                this.getZ() + Math.sin(ang) * rad,
                0.0, 0.025, 0.0
        );
    }

    private boolean canEmitServerBurst() {
        if ((this.tickCount - this.lastParticleBurstTick) < 4) {
            return false;
        }
        this.lastParticleBurstTick = this.tickCount;
        return true;
    }

    private boolean isValidHostileTarget(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        if (candidate.entityTags().contains(BROODLING_TAG)) {
            return false;
        }
        return !(candidate instanceof Player player && player.isCreative());
    }

    private void playBossSfx(ServerLevel level, SoundEvent sound, float volume, float pitch) {
        float safeVolume = LatexSoundThrottle.clampBossVolume(Math.min(volume, GooMotherPhaseMath.MAX_PLAYSOUND_VOLUME));
        level.playSound(null, this.blockPosition(), sound, SoundSource.HOSTILE, safeVolume, pitch);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModGooMotherBossV3.SOUND_IDLE.get();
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
        return ModGooMotherBossV3.SOUND_FLOODWAVE.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModGooMotherBossV3.SOUND_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        if (LatexSoundThrottle.tryAcquireEntityCooldown(
                this, LatexSoundThrottle.CHANNEL_SOLID_GOO_SQUELCH, LatexSoundThrottle.SOLID_GOO_SQUELCH_COOLDOWN_TICKS)) {
            this.playSound(ModSounds.GOO_SQUELCH.get(), 0.72F, 0.54F + this.random.nextFloat() * 0.12F);
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.85F;
    }

    @Override
    public float getVoicePitch() {
        return 0.82F + (this.random.nextFloat() - 0.5F) * 0.12F;
    }

    // -------------------------------------------------------------------------
    // Lightweight Server-Side Sub-Timers (Zero Extra Entity Bloat)
    // -------------------------------------------------------------------------

    private static final class ViscousGooPool {
        static final double POOL_RADIUS = 3.8;
        final double x;
        final double y;
        final double z;
        final AABB area;
        int ticksLeft;

        ViscousGooPool(double x, double y, double z, int ticksLeft) {
            this.x = x;
            this.y = y;
            this.z = z;
            this.ticksLeft = ticksLeft;
            this.area = new AABB(
                    x - POOL_RADIUS, y - 1.5, z - POOL_RADIUS,
                    x + POOL_RADIUS, y + 2.5, z + POOL_RADIUS
            );
        }
    }

    private static final class PendingBroodPod {
        final double x;
        final double y;
        final double z;
        final int variantIndex;
        int ticksLeft;

        PendingBroodPod(double x, double y, double z, int ticksLeft, int variantIndex) {
            this.x = x;
            this.y = y;
            this.z = z;
            this.ticksLeft = ticksLeft;
            this.variantIndex = variantIndex;
        }
    }
}
