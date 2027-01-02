package com.latexcraft.v2.mob.v8.boss;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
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
import net.minecraft.server.level.ServerBossEvent;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.neoforged.neoforge.common.Tags;
import net.minecraft.world.BossEvent;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.RandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import org.jetbrains.annotations.Nullable;

/**
 * Dimensional Mega-Boss 10: {@code latexcraft:velvet_abyss_hydra_queen} ("Velvet Abyss Hydra Queen").
 *
 * <p>Apex amphibious tri-headed hydra matriarch ({@code 540 HP}, hitbox {@code 3.2x3.0}) commanding
 * water and LatexCraft V2 liquid latex/goo basins with 3 independent elemental heads, 6 barbed
 * abyssal tendrils, and a glowing sovereign dorsal crest:
 * <ul>
 *   <li><b>Phase 1 (100%–50% HP):</b> <i>Tri-Elemental Goo Breath</i> (simultaneous diverging
 *       Frost-White, Alpha Obsidian-Black, and Crimson-Venom breath cones), <i>Constricting
 *       Tendril Nova</i> (360-deg 6-tendril lash + rubber-bind + inward pull), and alternating
 *       tri-head elemental bites.</li>
 *   <li><b>Phase 2 (&lt;50% HP — Velvet Abyssal Awakening):</b> <i>Primordial Tidal Surge</i>
 *       (colossal twin-ring abyssal tidal shockwave launching hostiles with dual black/white goo
 *       coating), accelerated Tri-Elemental Breath, and ferocious Tendril Nova combos.</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe (zero client-only references) and zero-GC hot path: scalar
 * vector math, cached {@link Predicate}, reusable {@link BlockPos.MutableBlockPos}, reusable
 * boss-bar pruning scratch list, static {@link DustParticleOptions}, custom {@link ModSoundsV2}
 * SFX only, and change-guarded {@link SynchedEntityData}.
 */
public final class VelvetAbyssHydraQueenEntity extends Monster {

    public static final String ENTITY_ID = VelvetAbyssHydraQueenMath.ENTITY_ID;

    private static final byte EVENT_BITE_LEFT = 4;
    private static final byte EVENT_BITE_CENTER = 60;
    private static final byte EVENT_BITE_RIGHT = 61;
    private static final byte EVENT_TENDRIL_NOVA = 62;
    private static final byte EVENT_TIDAL_SURGE = 63;
    private static final byte EVENT_PHASE_ROAR = 64;

    private static final String TAG_PHASE_2 = "HydraQueenPhase2";
    private static final String TAG_BREATH_CD = "HydraQueenBreathCd";
    private static final String TAG_NOVA_CD = "HydraQueenNovaCd";
    private static final String TAG_TIDAL_CD = "HydraQueenTidalCd";

    private static final DustParticleOptions ABYSSAL_BLACK_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.40F);
    private static final DustParticleOptions FROST_WHITE_DUST =
            new DustParticleOptions(0x78E4EE, 1.25F);
    private static final DustParticleOptions CRIMSON_VENOM_DUST =
            new DustParticleOptions(0xE03A68, 1.25F);
    private static final DustParticleOptions VELVET_AMETHYST_DUST =
            new DustParticleOptions(0xB84CE4, 1.30F);
    private static final DustParticleOptions TIDAL_CYAN_DUST =
            new DustParticleOptions(0x4AD4E8, 1.35F);

    private static final EntityDataAccessor<Boolean> DATA_PHASE_2 =
            SynchedEntityData.defineId(VelvetAbyssHydraQueenEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_BREATH_ACTIVE =
            SynchedEntityData.defineId(VelvetAbyssHydraQueenEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(VelvetAbyssHydraQueenEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_WINDUP_PROGRESS =
            SynchedEntityData.defineId(VelvetAbyssHydraQueenEntity.class, EntityDataSerializers.FLOAT);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> validTargetPredicate = this::isValidHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(2);
    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();

    private int breathCooldown = 68;
    private int tendrilNovaCooldown = 54;
    private int tidalSurgeCooldown = 115;

    private int pendingBreathTicks;
    private int breathTicksRemaining;
    private int pendingNovaTicks;
    private int pendingTidalTicks;
    private int recoveryTicks;
    private int nextBiteHead;

    // Client + server animation timers synced via 1-byte broadcastEntityEvent
    private int leftBiteAnimTicks;
    private int centerBiteAnimTicks;
    private int rightBiteAnimTicks;
    private int tendrilNovaAnimTicks;
    private int tidalSurgeAnimTicks;
    private int roarAnimTicks;

    private float lastSyncedBossProgress = -1.0F;
    private int lastBurstTick = -10;

    public VelvetAbyssHydraQueenEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 280;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                this.getDisplayName(),
                BossEvent.BossBarColor.PURPLE,
                BossEvent.BossBarOverlay.NOTCHED_12
        );
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, VelvetAbyssHydraQueenMath.MAX_HEALTH)
                .add(Attributes.ARMOR, VelvetAbyssHydraQueenMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, VelvetAbyssHydraQueenMath.ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, VelvetAbyssHydraQueenMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, VelvetAbyssHydraQueenMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, VelvetAbyssHydraQueenMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, VelvetAbyssHydraQueenMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.5);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE_2, Boolean.FALSE);
        builder.define(DATA_BREATH_ACTIVE, Boolean.FALSE);
        builder.define(DATA_IN_LIQUID, Boolean.FALSE);
        builder.define(DATA_WINDUP_PROGRESS, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.15, true));
        this.goalSelector.addGoal(5, new RandomStrollGoal(this, 0.75));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 26.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    // -------------------------------------------------------------------------
    // Change-Guarded Synced State & Client Animation Accessors
    // -------------------------------------------------------------------------

    public boolean isPhase2Awakened() {
        return this.entityData.get(DATA_PHASE_2);
    }

    private void setPhase2Awakened(boolean phase2) {
        if (this.entityData.get(DATA_PHASE_2) != phase2) {
            this.entityData.set(DATA_PHASE_2, phase2);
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

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    private void setSyncedInLiquid(boolean liquid) {
        if (this.entityData.get(DATA_IN_LIQUID) != liquid) {
            this.entityData.set(DATA_IN_LIQUID, liquid);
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

    public float getLeftBiteProgress(float partialTick) {
        return animProgress(this.leftBiteAnimTicks, VelvetAbyssHydraQueenMath.BITE_ANIM_TICKS, partialTick);
    }

    public float getCenterBiteProgress(float partialTick) {
        return animProgress(this.centerBiteAnimTicks, VelvetAbyssHydraQueenMath.BITE_ANIM_TICKS, partialTick);
    }

    public float getRightBiteProgress(float partialTick) {
        return animProgress(this.rightBiteAnimTicks, VelvetAbyssHydraQueenMath.BITE_ANIM_TICKS, partialTick);
    }

    public float getTendrilNovaProgress(float partialTick) {
        return animProgress(this.tendrilNovaAnimTicks, VelvetAbyssHydraQueenMath.TENDRIL_NOVA_ANIM_TICKS, partialTick);
    }

    public float getTidalSurgeProgress(float partialTick) {
        return animProgress(this.tidalSurgeAnimTicks, VelvetAbyssHydraQueenMath.TIDAL_SURGE_ANIM_TICKS, partialTick);
    }

    public float getRoarProgress(float partialTick) {
        return animProgress(this.roarAnimTicks, VelvetAbyssHydraQueenMath.ROAR_ANIM_TICKS, partialTick);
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
        if (id == EVENT_BITE_LEFT) {
            this.leftBiteAnimTicks = VelvetAbyssHydraQueenMath.BITE_ANIM_TICKS;
        } else if (id == EVENT_BITE_CENTER) {
            this.centerBiteAnimTicks = VelvetAbyssHydraQueenMath.BITE_ANIM_TICKS;
        } else if (id == EVENT_BITE_RIGHT) {
            this.rightBiteAnimTicks = VelvetAbyssHydraQueenMath.BITE_ANIM_TICKS;
        } else if (id == EVENT_TENDRIL_NOVA) {
            this.tendrilNovaAnimTicks = VelvetAbyssHydraQueenMath.TENDRIL_NOVA_ANIM_TICKS;
        } else if (id == EVENT_TIDAL_SURGE) {
            this.tidalSurgeAnimTicks = VelvetAbyssHydraQueenMath.TIDAL_SURGE_ANIM_TICKS;
        } else if (id == EVENT_PHASE_ROAR) {
            this.roarAnimTicks = VelvetAbyssHydraQueenMath.ROAR_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    // -------------------------------------------------------------------------
    // Amphibious Water & LatexCraft V2 Fluid Mastery (Zero-GC, Chunk-Guarded)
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

    /**
     * Returns true when immersed in vanilla water or LatexCraft V2 black/white liquid latex or
     * liquid goo (never lava), reusing {@link #probePos} to avoid allocations.
     */
    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int minY = lvl.getMinY() + 1;
        int maxY = lvl.getMaxY() - 2;
        int rawY = Mth.floor(this.getY() + 0.55);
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
    // Main Tick & 2-Phase Hydra Queen Combat Choreography (Zero-GC Hot Path)
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
        if (this.leftBiteAnimTicks > 0) {
            this.leftBiteAnimTicks--;
        }
        if (this.centerBiteAnimTicks > 0) {
            this.centerBiteAnimTicks--;
        }
        if (this.rightBiteAnimTicks > 0) {
            this.rightBiteAnimTicks--;
        }
        if (this.tendrilNovaAnimTicks > 0) {
            this.tendrilNovaAnimTicks--;
        }
        if (this.tidalSurgeAnimTicks > 0) {
            this.tidalSurgeAnimTicks--;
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

        boolean inLiquid = (this.tickCount % 5) == 0 ? isInAnyLiquid() : isSyncedInLiquid();
        if ((this.tickCount % 5) == 0) {
            setSyncedInLiquid(inLiquid);
        }
        if (inLiquid) {
            applyAmphibiousSwimAssist();
        }

        float hpFrac = VelvetAbyssHydraQueenMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);
        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(serverLevel);
        }

        if (!isPhase2Awakened() && VelvetAbyssHydraQueenMath.isPhase2ThresholdReached(hpFrac)) {
            enterPhase2Awakened(serverLevel);
        }

        if (this.breathCooldown > 0) {
            this.breathCooldown--;
        }
        if (this.tendrilNovaCooldown > 0) {
            this.tendrilNovaCooldown--;
        }
        if (this.tidalSurgeCooldown > 0) {
            this.tidalSurgeCooldown--;
        }
        if (this.recoveryTicks > 0) {
            this.recoveryTicks--;
        }

        // Resolve telegraphed Tri-Elemental Goo Breath windup
        if (this.pendingBreathTicks > 0) {
            this.pendingBreathTicks--;
            faceCurrentTarget();
            setWindupProgress(1.0F - (this.pendingBreathTicks / (float) VelvetAbyssHydraQueenMath.TRI_BREATH_WINDUP_TICKS));
            if (this.pendingBreathTicks == 0) {
                setWindupProgress(0.0F);
                this.breathTicksRemaining = VelvetAbyssHydraQueenMath.TRI_BREATH_DURATION_TICKS;
                setBreathActive(true);
                serverLevel.playSound(
                        null, this.blockPosition(), ModSoundsV2.V3_HYDRA_ROAR.get(), SoundSource.HOSTILE, 1.02F, 0.84F);
            }
            return;
        }

        // Sustain Tri-Elemental Goo Breath (3 diverging elemental streams!)
        if (this.breathTicksRemaining > 0) {
            this.breathTicksRemaining--;
            faceCurrentTarget();
            tickTriElementalBreath(serverLevel);
            if (this.breathTicksRemaining == 0) {
                setBreathActive(false);
                this.recoveryTicks = 16;
            }
            return;
        }

        // Resolve telegraphed Constricting Tendril Nova
        if (this.pendingNovaTicks > 0) {
            this.pendingNovaTicks--;
            setWindupProgress(1.0F - (this.pendingNovaTicks / (float) VelvetAbyssHydraQueenMath.TENDRIL_NOVA_WINDUP_TICKS));
            if (this.pendingNovaTicks == 0) {
                setWindupProgress(0.0F);
                executeTendrilNova(serverLevel);
            }
            return;
        }

        // Resolve telegraphed Primordial Tidal Surge
        if (this.pendingTidalTicks > 0) {
            this.pendingTidalTicks--;
            setWindupProgress(1.0F - (this.pendingTidalTicks / (float) VelvetAbyssHydraQueenMath.TIDAL_SURGE_WINDUP_TICKS));
            if (this.pendingTidalTicks == 0) {
                setWindupProgress(0.0F);
                executePrimordialTidalSurge(serverLevel);
            }
            return;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive() || this.recoveryTicks > 0) {
            setWindupProgress(0.0F);
            return;
        }

        double distSq = this.distanceToSqr(target);
        boolean phase2 = isPhase2Awakened();

        // Phase 2 Apex Signature: Primordial Tidal Surge
        if (phase2 && this.tidalSurgeCooldown <= 0 && distSq <= 240.0) {
            this.pendingTidalTicks = VelvetAbyssHydraQueenMath.TIDAL_SURGE_WINDUP_TICKS;
            this.tidalSurgeCooldown = 148;
            setWindupProgress(0.25F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V6_BEHEMOTH_WHIRLPOOL.get(), SoundSource.HOSTILE, 1.02F, 0.72F);
            return;
        }

        // Signature 1: Tri-Elemental Goo Breath (mid-to-long range diverging 3-cone barrage)
        if (this.breathCooldown <= 0 && distSq >= 12.25 && distSq <= 182.25) {
            this.pendingBreathTicks = VelvetAbyssHydraQueenMath.TRI_BREATH_WINDUP_TICKS;
            this.breathCooldown = phase2 ? 128 : 165;
            setWindupProgress(0.25F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.CAVE_DEEP_RESONANCE.get(), SoundSource.HOSTILE, 0.99F, 0.78F);
            return;
        }

        // Signature 2: Constricting Tendril Nova (close/mid-range 6-tendril lash & bind)
        if (this.tendrilNovaCooldown <= 0 && distSq <= 110.25) {
            this.pendingNovaTicks = VelvetAbyssHydraQueenMath.TENDRIL_NOVA_WINDUP_TICKS;
            this.tendrilNovaCooldown = phase2 ? 78 : 104;
            setWindupProgress(0.25F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(), SoundSource.HOSTILE, 0.98F, 0.80F);
        }
    }

    private void applyAmphibiousSwimAssist() {
        LivingEntity target = this.getTarget();
        double vx = this.getDeltaMovement().x;
        double vy = this.getDeltaMovement().y;
        double vz = this.getDeltaMovement().z;
        if (target != null && target.isAlive()) {
            double dx = target.getX() - this.getX();
            double dy = (target.getY() + 0.5) - this.getY();
            double dz = target.getZ() - this.getZ();
            double horiz = Math.hypot(dx, dz);
            if (horiz > 2.2) {
                double inv = 1.0 / horiz;
                vx = Math.clamp(vx + dx * inv * 0.035, -0.34, 0.34);
                vz = Math.clamp(vz + dz * inv * 0.035, -0.34, 0.34);
            }
            vy = Math.clamp(vy + Math.clamp(dy * 0.04, -0.05, 0.08), -0.14, 0.18);
            this.setDeltaMovement(vx, vy, vz);
        } else if (vy < -0.03) {
            this.setDeltaMovement(vx, -0.03, vz);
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

    private void enterPhase2Awakened(ServerLevel serverLevel) {
        setPhase2Awakened(true);
        this.bossEvent.setCreateWorldFog(true);
        this.roarAnimTicks = VelvetAbyssHydraQueenMath.ROAR_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_PHASE_ROAR);
        this.addEffect(new MobEffectInstance(MobEffects.SPEED, 260, 0, false, false));
        this.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, 150, 0, false, false));
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.V3_HYDRA_PHASE_TRANSITION.get(), SoundSource.HOSTILE, 1.09F, 0.86F);
        executePrimordialTidalSurge(serverLevel);
    }

    private void tickTriElementalBreath(ServerLevel serverLevel) {
        boolean phase2 = isPhase2Awakened();
        double yawRad = this.getYRot() * Mth.DEG_TO_RAD;
        double fwdX = -Math.sin(yawRad);
        double fwdZ = Math.cos(yawRad);

        if ((this.breathTicksRemaining % 6) == 0) {
            double range = VelvetAbyssHydraQueenMath.TRI_BREATH_RANGE;
            AABB box = this.getBoundingBox().inflate(range, 4.0, range);
            for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
                double dx = victim.getX() - this.getX();
                double dz = victim.getZ() - this.getZ();
                int headIdx = VelvetAbyssHydraQueenMath.classifyTriBreathHead(dx, dz, fwdX, fwdZ);
                if (headIdx < 0) {
                    continue;
                }
                double dist = Math.hypot(dx, dz);
                float dmg = VelvetAbyssHydraQueenMath.computeTriBreathDamage(dist, headIdx, phase2);
                if (dmg > 0.0F) {
                    victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg);
                    applyHeadElementalEffect(victim, headIdx, phase2);
                }
            }
            if ((this.breathTicksRemaining % 18) == 0) {
                serverLevel.playSound(
                        null,
                        this.blockPosition(),
                        (this.breathTicksRemaining % 36) == 0
                                ? ModSoundsV2.TANK_SPLASH_BLACK.get()
                                : ModSoundsV2.TANK_SPLASH_WHITE.get(),
                        SoundSource.HOSTILE,
                        0.72F,
                        0.78F
                );
            }
        }

        // Visual tri-elemental breath streams: 3 streams x 3 points = 9 <= 12 burst cap
        if ((this.tickCount % 4) == 0
                && canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            double baseAng = Math.atan2(fwdZ, fwdX);
            double sideOff = VelvetAbyssHydraQueenMath.TRI_BREATH_SIDE_ANGLE_RAD;
            emitBreathStream(serverLevel, baseAng - sideOff, FROST_WHITE_DUST);
            emitBreathStream(serverLevel, baseAng, ABYSSAL_BLACK_DUST);
            emitBreathStream(serverLevel, baseAng + sideOff, CRIMSON_VENOM_DUST);
        }
    }

    private void emitBreathStream(ServerLevel serverLevel, double angle, DustParticleOptions dust) {
        double cos = Math.cos(angle);
        double sin = Math.sin(angle);
        for (int step = 1; step <= 3; step++) {
            double r = 2.6 + step * 3.1;
            serverLevel.sendParticles(
                    dust,
                    this.getX() + cos * r,
                    this.getY() + 2.05 - step * 0.16,
                    this.getZ() + sin * r,
                    1, 0.24, 0.22, 0.24, 0.06
            );
        }
    }

    private void applyHeadElementalEffect(LivingEntity victim, int headIdx, boolean phase2) {
        if (headIdx == VelvetAbyssHydraQueenMath.HEAD_LEFT_FROST) {
            ModEffectsV2.applyWhiteGooCoating(victim, phase2 ? 200 : 160, 0);
            victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 80, 1), this);
            victim.setTicksFrozen(Math.min(200, victim.getTicksFrozen() + 60));
        } else if (headIdx == VelvetAbyssHydraQueenMath.HEAD_CENTER_OBSIDIAN) {
            ModEffectsV2.applyBlackGooCoating(victim, phase2 ? 220 : 180, 1);
            victim.addEffect(new MobEffectInstance(MobEffects.DARKNESS, 65, 0), this);
        } else {
            victim.addEffect(new MobEffectInstance(MobEffects.POISON, phase2 ? 120 : 90, 1), this);
            victim.addEffect(new MobEffectInstance(MobEffects.WEAKNESS, 80, 0), this);
        }
    }

    private void executeTendrilNova(ServerLevel serverLevel) {
        boolean phase2 = isPhase2Awakened();
        this.tendrilNovaAnimTicks = VelvetAbyssHydraQueenMath.TENDRIL_NOVA_ANIM_TICKS;
        this.recoveryTicks = 15;
        serverLevel.broadcastEntityEvent(this, EVENT_TENDRIL_NOVA);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(), SoundSource.HOSTILE, 1.02F, 0.78F);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(), SoundSource.HOSTILE, 0.99F, 0.90F);

        double radius = VelvetAbyssHydraQueenMath.TENDRIL_NOVA_RADIUS;
        AABB box = this.getBoundingBox().inflate(radius, 4.0, radius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = this.getX() - victim.getX();
            double dz = this.getZ() - victim.getZ();
            double dist = Math.hypot(dx, dz);
            float dmg = VelvetAbyssHydraQueenMath.computeTendrilNovaDamage(dist, phase2);
            if (dmg > 0.0F) {
                victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg);
                ModEffectsV2.applyBlackGooCoating(victim, phase2 ? 200 : 160, 0);
                ModEffectsV2.applyRubberBound(victim, phase2 ? 75 : 55, 0, null);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 90, 1), this);

                double kbRes = victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
                double pull = VelvetAbyssHydraQueenMath.computeTendrilPullSpeed(dist, kbRes, phase2);
                if (pull > 0.0 && dist > 1.0E-4) {
                    double inv = 1.0 / dist;
                    victim.push(dx * inv * pull, 0.22, dz * inv * pull);
                }
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            // 12-point radial barbed-tendril whip ring (12 <= cap)
            for (int i = 0; i < 12; i++) {
                double ang = (Mth.TWO_PI * i) / 12.0;
                double r = 4.6;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? VELVET_AMETHYST_DUST : ABYSSAL_BLACK_DUST,
                        this.getX() + Math.cos(ang) * r,
                        this.getY() + 1.35,
                        this.getZ() + Math.sin(ang) * r,
                        1, 0.16, 0.18, 0.16, 0.06
                );
            }
        }
    }

    private void executePrimordialTidalSurge(ServerLevel serverLevel) {
        boolean phase2 = isPhase2Awakened();
        this.tidalSurgeAnimTicks = VelvetAbyssHydraQueenMath.TIDAL_SURGE_ANIM_TICKS;
        this.recoveryTicks = 18;
        serverLevel.broadcastEntityEvent(this, EVENT_TIDAL_SURGE);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.TANK_DIVE_SPLASH.get(), SoundSource.HOSTILE, 1.06F, 0.66F);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.V3_HYDRA_ROAR.get(), SoundSource.HOSTILE, 1.04F, 0.80F);

        double outerRadius = VelvetAbyssHydraQueenMath.TIDAL_OUTER_RADIUS;
        AABB box = this.getBoundingBox().inflate(outerRadius, 5.0, outerRadius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double dist = Math.hypot(dx, dz);
            float dmg = VelvetAbyssHydraQueenMath.computeTidalSurgeDamage(dist, phase2);
            if (dmg > 0.0F) {
                victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg);
                ModEffectsV2.applyBlackGooCoating(victim, 200, 0);
                ModEffectsV2.applyWhiteGooCoating(victim, 160, 0);
                if (dist <= VelvetAbyssHydraQueenMath.TIDAL_INNER_RADIUS) {
                    victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 100, 1), this);
                    victim.addEffect(new MobEffectInstance(MobEffects.DARKNESS, 75, 0), this);
                } else {
                    victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 70, 0), this);
                }
                double kbRes = victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
                double launch = VelvetAbyssHydraQueenMath.computeTidalLaunchSpeed(dist, kbRes, phase2);
                double hDist = Math.max(0.4, dist);
                double lift = dist <= VelvetAbyssHydraQueenMath.TIDAL_INNER_RADIUS ? 0.56 : 0.34;
                victim.push((dx / hDist) * launch, lift, (dz / hDist) * launch);
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            // Twin concentric abyssal tidal surge rings: 6 inner + 6 outer = 12 <= cap
            for (int i = 0; i < 6; i++) {
                double angInner = (Mth.TWO_PI * i) / 6.0;
                double angOuter = angInner + (Mth.PI / 6.0);
                serverLevel.sendParticles(
                        VELVET_AMETHYST_DUST,
                        this.getX() + Math.cos(angInner) * 4.4,
                        this.getY() + 1.5,
                        this.getZ() + Math.sin(angInner) * 4.4,
                        1, 0.20, 0.22, 0.20, 0.08
                );
                serverLevel.sendParticles(
                        TIDAL_CYAN_DUST,
                        this.getX() + Math.cos(angOuter) * 9.5,
                        this.getY() + 1.3,
                        this.getZ() + Math.sin(angOuter) * 9.5,
                        1, 0.22, 0.20, 0.22, 0.09
                );
            }
        }
    }

    private void spawnClientAmbientParticles() {
        boolean phase2 = isPhase2Awakened();
        int interval = isBreathActive() ? 2 : (phase2 ? 4 : 7);
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ang = this.tickCount * 0.31;
        double rad = isBreathActive() ? 2.8 : 1.55;
        DustParticleOptions dust = switch ((this.tickCount / interval) % 3) {
            case 0 -> FROST_WHITE_DUST;
            case 1 -> VELVET_AMETHYST_DUST;
            default -> CRIMSON_VENOM_DUST;
        };
        this.level().addParticle(
                dust,
                this.getX() + Math.cos(ang) * rad,
                this.getY() + 1.2 + this.random.nextDouble() * 1.5,
                this.getZ() + Math.sin(ang) * rad,
                0.0, 0.04, 0.0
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
        int headIdx = this.nextBiteHead;
        this.nextBiteHead = (this.nextBiteHead + 1) % 3;
        if (headIdx == VelvetAbyssHydraQueenMath.HEAD_LEFT_FROST) {
            this.leftBiteAnimTicks = VelvetAbyssHydraQueenMath.BITE_ANIM_TICKS;
            serverLevel.broadcastEntityEvent(this, EVENT_BITE_LEFT);
        } else if (headIdx == VelvetAbyssHydraQueenMath.HEAD_CENTER_OBSIDIAN) {
            this.centerBiteAnimTicks = VelvetAbyssHydraQueenMath.BITE_ANIM_TICKS;
            serverLevel.broadcastEntityEvent(this, EVENT_BITE_CENTER);
        } else {
            this.rightBiteAnimTicks = VelvetAbyssHydraQueenMath.BITE_ANIM_TICKS;
            serverLevel.broadcastEntityEvent(this, EVENT_BITE_RIGHT);
        }
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            applyHeadElementalEffect(living, headIdx, isPhase2Awakened());
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V5_ANGLER_SNAP.get(), SoundSource.HOSTILE, 0.94F, 0.76F);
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
        this.pendingBreathTicks = 0;
        this.breathTicksRemaining = 0;
        this.pendingNovaTicks = 0;
        this.pendingTidalTicks = 0;
        setBreathActive(false);
        setWindupProgress(0.0F);
        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V3_BOSS_DEFEAT_FANFARE.get(), SoundSource.HOSTILE, 1.09F, 0.90F);
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
                serverLevel.sendParticles(VELVET_AMETHYST_DUST, this.getX(), this.getY() + 1.6, this.getZ(), 6, 1.5, 1.1, 1.5, 0.09);
                serverLevel.sendParticles(ParticleTypes.SQUID_INK, this.getX(), this.getY() + 1.6, this.getZ(), 6, 1.4, 1.0, 1.4, 0.08);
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
        output.putInt(TAG_PHASE_2, isPhase2Awakened() ? 1 : 0);
        output.putInt(TAG_BREATH_CD, Math.max(0, this.breathCooldown));
        output.putInt(TAG_NOVA_CD, Math.max(0, this.tendrilNovaCooldown));
        output.putInt(TAG_TIDAL_CD, Math.max(0, this.tidalSurgeCooldown));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        boolean phase2 = input.getIntOr(TAG_PHASE_2, 0) != 0;
        setPhase2Awakened(phase2);
        this.bossEvent.setCreateWorldFog(phase2);
        this.breathCooldown = Math.clamp(input.getIntOr(TAG_BREATH_CD, 68), 0, 240);
        this.tendrilNovaCooldown = Math.clamp(input.getIntOr(TAG_NOVA_CD, 54), 0, 220);
        this.tidalSurgeCooldown = Math.clamp(input.getIntOr(TAG_TIDAL_CD, 115), 0, 280);
        this.pendingBreathTicks = 0;
        this.breathTicksRemaining = 0;
        this.pendingNovaTicks = 0;
        this.pendingTidalTicks = 0;
        setBreathActive(false);
        setWindupProgress(0.0F);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(VelvetAbyssHydraQueenMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
        if (this.hasCustomName()) {
            this.bossEvent.setName(this.getDisplayName());
        }
    }

    @Override
    public boolean isPushedByFluid(Fluid fluid) {
        return false;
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
        return ModSoundsV2.V3_HYDRA_ROAR.get();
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
        return ModSoundsV2.CAVE_DEEP_RESONANCE.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V3_BOSS_DEFEAT_FANFARE.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.TANK_DIVE_SPLASH.get(), 0.58F, 0.68F + this.random.nextFloat() * 0.12F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.85F;
    }
}
