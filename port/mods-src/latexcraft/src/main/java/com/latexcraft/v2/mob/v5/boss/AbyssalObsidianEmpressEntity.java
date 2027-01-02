package com.latexcraft.v2.mob.v5.boss;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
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
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import org.jetbrains.annotations.Nullable;

/**
 * Dimensional Mega-Boss 5: {@code latexcraft:abyssal_obsidian_empress}.
 *
 * <p>Towering 4-armed gothic latex empress clad in a sweeping obsidian mantle, crowned by a
 * floating crystal halo, wielding twin crescent scythe-blades and commanding 6 articulated
 * 3-segment tentacle-ribbons (18 bones).
 * <ul>
 *   <li><b>Phase 1 (100%–50% HP):</b> Sweeping Scythe Crescent Wave + Blink-Step Ambush.</li>
 *   <li><b>Phase 2 (&lt;50% HP, Empress Ascendant):</b> Empress Domain Slowness Vortex + Twin
 *       Orbital Crystal Nova alongside accelerated Phase-1 combos.</li>
 * </ul>
 */
public final class AbyssalObsidianEmpressEntity extends Monster {

    public static final String ENTITY_ID = AbyssalObsidianEmpressMath.ENTITY_ID;

    private static final byte EVENT_SCYTHE_WAVE = 4;
    private static final byte EVENT_BLINK_AMBUSH = 60;
    private static final byte EVENT_ORBITAL_NOVA = 61;
    private static final byte EVENT_PHASE_ROAR = 62;

    private static final String TAG_PHASE_2 = "EmpressPhase2";
    private static final String TAG_SCYTHE_CD = "EmpressScytheCd";
    private static final String TAG_BLINK_CD = "EmpressBlinkCd";
    private static final String TAG_DOMAIN_CD = "EmpressDomainCd";
    private static final String TAG_NOVA_CD = "EmpressNovaCd";

    private static final DustParticleOptions OBSIDIAN_SILK_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.30F);
    private static final DustParticleOptions EMPRESS_VIOLET_DUST =
            new DustParticleOptions(0xAE34F2, 1.15F);
    private static final DustParticleOptions ROSE_SCYTHE_DUST =
            new DustParticleOptions(0xF052A8, 1.05F);
    private static final DustParticleOptions CRYSTAL_HALO_DUST =
            new DustParticleOptions(0xD898FF, 1.00F);

    private static final EntityDataAccessor<Boolean> DATA_PHASE_2 =
            SynchedEntityData.defineId(AbyssalObsidianEmpressEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_DOMAIN_ACTIVE =
            SynchedEntityData.defineId(AbyssalObsidianEmpressEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_WINDUP_PROGRESS =
            SynchedEntityData.defineId(AbyssalObsidianEmpressEntity.class, EntityDataSerializers.FLOAT);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> validTargetPredicate = this::isValidHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(2);
    private final BlockPos.MutableBlockPos scratchBlinkPos = new BlockPos.MutableBlockPos();

    private int scytheCooldown = 48;
    private int blinkCooldown = 95;
    private int domainCooldown = 115;
    private int novaCooldown = 110;

    private int pendingScytheTicks;
    private int pendingNovaTicks;
    private int domainTicksRemaining;
    private int recoveryTicks;

    // Client + server local animation timers synced via 1-byte broadcastEntityEvent
    private int scytheAnimTicks;
    private int blinkAnimTicks;
    private int novaAnimTicks;
    private int roarAnimTicks;

    private float lastSyncedBossProgress = -1.0F;
    private int lastBurstTick = -10;

    public AbyssalObsidianEmpressEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 200;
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
                .add(Attributes.MAX_HEALTH, AbyssalObsidianEmpressMath.MAX_HEALTH)
                .add(Attributes.ARMOR, AbyssalObsidianEmpressMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, AbyssalObsidianEmpressMath.ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, AbyssalObsidianEmpressMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, AbyssalObsidianEmpressMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, AbyssalObsidianEmpressMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, AbyssalObsidianEmpressMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.5);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE_2, Boolean.FALSE);
        builder.define(DATA_DOMAIN_ACTIVE, Boolean.FALSE);
        builder.define(DATA_WINDUP_PROGRESS, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.12, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.74));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 24.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    // -------------------------------------------------------------------------
    // Change-Guarded Synced State & Client Animation Accessors
    // -------------------------------------------------------------------------

    public boolean isPhase2Ascendant() {
        return this.entityData.get(DATA_PHASE_2);
    }

    private void setPhase2Ascendant(boolean phase2) {
        if (this.entityData.get(DATA_PHASE_2) != phase2) {
            this.entityData.set(DATA_PHASE_2, phase2);
        }
    }

    public boolean isDomainActive() {
        return this.entityData.get(DATA_DOMAIN_ACTIVE);
    }

    private void setDomainActive(boolean active) {
        if (this.entityData.get(DATA_DOMAIN_ACTIVE) != active) {
            this.entityData.set(DATA_DOMAIN_ACTIVE, active);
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

    public float getScytheProgress(float partialTick) {
        return animProgress(this.scytheAnimTicks, AbyssalObsidianEmpressMath.SCYTHE_ANIM_TICKS, partialTick);
    }

    public float getBlinkProgress(float partialTick) {
        return animProgress(this.blinkAnimTicks, AbyssalObsidianEmpressMath.BLINK_ANIM_TICKS, partialTick);
    }

    public float getNovaProgress(float partialTick) {
        return animProgress(this.novaAnimTicks, AbyssalObsidianEmpressMath.NOVA_ANIM_TICKS, partialTick);
    }

    public float getRoarProgress(float partialTick) {
        return animProgress(this.roarAnimTicks, AbyssalObsidianEmpressMath.ROAR_ANIM_TICKS, partialTick);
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
        if (id == EVENT_SCYTHE_WAVE) {
            this.scytheAnimTicks = AbyssalObsidianEmpressMath.SCYTHE_ANIM_TICKS;
        } else if (id == EVENT_BLINK_AMBUSH) {
            this.blinkAnimTicks = AbyssalObsidianEmpressMath.BLINK_ANIM_TICKS;
        } else if (id == EVENT_ORBITAL_NOVA) {
            this.novaAnimTicks = AbyssalObsidianEmpressMath.NOVA_ANIM_TICKS;
        } else if (id == EVENT_PHASE_ROAR) {
            this.roarAnimTicks = AbyssalObsidianEmpressMath.ROAR_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    // -------------------------------------------------------------------------
    // Main Tick & 2-Phase Empress Combat Choreography (Zero-GC Hot Path)
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.scytheAnimTicks > 0) {
            this.scytheAnimTicks--;
        }
        if (this.blinkAnimTicks > 0) {
            this.blinkAnimTicks--;
        }
        if (this.novaAnimTicks > 0) {
            this.novaAnimTicks--;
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

        float hpFrac = AbyssalObsidianEmpressMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);
        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(serverLevel);
        }

        if (!isPhase2Ascendant() && AbyssalObsidianEmpressMath.isPhase2ThresholdReached(hpFrac)) {
            enterPhase2Ascendant(serverLevel);
        }

        if (this.scytheCooldown > 0) {
            this.scytheCooldown--;
        }
        if (this.blinkCooldown > 0) {
            this.blinkCooldown--;
        }
        if (this.domainCooldown > 0) {
            this.domainCooldown--;
        }
        if (this.novaCooldown > 0) {
            this.novaCooldown--;
        }
        if (this.recoveryTicks > 0) {
            this.recoveryTicks--;
        }

        // Resolve telegraphed Sweeping Scythe Crescent Wave
        if (this.pendingScytheTicks > 0) {
            this.pendingScytheTicks--;
            setWindupProgress(1.0F - (this.pendingScytheTicks / 12.0F));
            if (this.pendingScytheTicks == 0) {
                setWindupProgress(0.0F);
                executeScytheCrescentWave(serverLevel);
            }
            return;
        }

        // Resolve telegraphed Phase-2 Twin Orbital Crystal Nova
        if (this.pendingNovaTicks > 0) {
            this.pendingNovaTicks--;
            setWindupProgress(1.0F - (this.pendingNovaTicks / 16.0F));
            if (this.pendingNovaTicks == 0) {
                setWindupProgress(0.0F);
                executeTwinOrbitalNova(serverLevel);
            }
            return;
        }

        // Sustain Phase-2 Empress Domain Slowness Vortex
        if (this.domainTicksRemaining > 0) {
            this.domainTicksRemaining--;
            tickDomainVortex(serverLevel);
            if (this.domainTicksRemaining == 0) {
                setDomainActive(false);
                this.recoveryTicks = 18;
            }
            return;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive() || this.recoveryTicks > 0) {
            setWindupProgress(0.0F);
            return;
        }

        double distSq = this.distanceToSqr(target);
        boolean phase2 = isPhase2Ascendant();

        // Phase 2 Signature 1: Empress Domain Slowness Vortex
        if (phase2 && this.domainCooldown <= 0 && distSq >= 12.0 && distSq <= 324.0) {
            this.domainTicksRemaining = AbyssalObsidianEmpressMath.DOMAIN_DURATION_TICKS;
            this.domainCooldown = 200;
            setDomainActive(true);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V3_SOVEREIGN_ROAR.get(), SoundSource.HOSTILE, 1.00F, 1.18F);
            return;
        }

        // Phase 2 Signature 2: Twin Orbital Crystal Nova
        if (phase2 && this.novaCooldown <= 0 && distSq <= 121.0) {
            this.pendingNovaTicks = 16;
            this.novaCooldown = 145;
            setWindupProgress(0.25F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.HOSTILE, 0.93F, 0.72F);
            return;
        }

        // Phase 1 & 2 Signature 1: Blink-Step Ambush behind/flanking distant prey
        double minBlinkSq = AbyssalObsidianEmpressMath.BLINK_MIN_TRIGGER_DIST
                * AbyssalObsidianEmpressMath.BLINK_MIN_TRIGGER_DIST;
        double maxBlinkSq = AbyssalObsidianEmpressMath.BLINK_MAX_TRIGGER_DIST
                * AbyssalObsidianEmpressMath.BLINK_MAX_TRIGGER_DIST;
        if (this.blinkCooldown <= 0 && distSq >= minBlinkSq && distSq <= maxBlinkSq) {
            this.blinkCooldown = phase2 ? 105 : 140;
            executeBlinkStepAmbush(serverLevel, target);
            return;
        }

        // Phase 1 & 2 Signature 2: Sweeping Scythe Crescent Wave
        if (this.scytheCooldown <= 0 && distSq <= 72.25) {
            this.pendingScytheTicks = 12;
            this.scytheCooldown = phase2 ? 62 : 85;
            setWindupProgress(0.25F);
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(), SoundSource.HOSTILE, 0.87F, 0.78F);
        }
    }

    private void enterPhase2Ascendant(ServerLevel serverLevel) {
        setPhase2Ascendant(true);
        this.bossEvent.setCreateWorldFog(true);
        this.roarAnimTicks = AbyssalObsidianEmpressMath.ROAR_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_PHASE_ROAR);
        this.addEffect(new MobEffectInstance(MobEffects.SPEED, 220, 0, false, false));
        this.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, 120, 0, false, false));
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.V3_SOVEREIGN_PHASE_TRANSITION.get(), SoundSource.HOSTILE, 1.09F, 1.12F);
        executeTwinOrbitalNova(serverLevel);
    }

    private void executeScytheCrescentWave(ServerLevel serverLevel) {
        this.scytheAnimTicks = AbyssalObsidianEmpressMath.SCYTHE_ANIM_TICKS;
        this.recoveryTicks = 14;
        serverLevel.broadcastEntityEvent(this, EVENT_SCYTHE_WAVE);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(), SoundSource.HOSTILE, 0.98F, 0.88F);

        double yawRad = this.getYRot() * Mth.DEG_TO_RAD;
        double fwdX = -Math.sin(yawRad);
        double fwdZ = Math.cos(yawRad);
        double radius = AbyssalObsidianEmpressMath.SCYTHE_WAVE_RADIUS;
        float baseDamage = isPhase2Ascendant()
                ? AbyssalObsidianEmpressMath.SCYTHE_WAVE_BASE_DAMAGE + 2.5F
                : AbyssalObsidianEmpressMath.SCYTHE_WAVE_BASE_DAMAGE;

        AABB box = this.getBoundingBox().inflate(radius, 3.0, radius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            if (!AbyssalObsidianEmpressMath.isInScytheCrescentArc(dx, dz, fwdX, fwdZ, radius)) {
                continue;
            }
            double dist = Math.hypot(dx, dz);
            float dmg = AbyssalObsidianEmpressMath.computeRadialFalloffDamage(baseDamage, dist, radius);
            if (dmg > 0.0F) {
                victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg);
                ModEffectsV2.applyBlackGooCoating(victim, 160, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 70, 0), this);
                double hDist = Math.max(0.4, dist);
                victim.push(dx / hDist * 1.15, 0.36, dz / hDist * 1.15);
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            double baseAngle = Math.atan2(fwdZ, fwdX);
            // 10-point glowing scythe crescent wave arc (10 <= 12 cap)
            for (int i = 0; i < 10; i++) {
                double t = (i / 9.0) * 2.0 - 1.0;
                double ang = baseAngle + t * 1.15;
                double r = 3.2 + (1.0 - Math.abs(t)) * 1.6;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? ROSE_SCYTHE_DUST : EMPRESS_VIOLET_DUST,
                        this.getX() + Math.cos(ang) * r,
                        this.getY() + 1.45,
                        this.getZ() + Math.sin(ang) * r,
                        1, 0.10, 0.12, 0.10, 0.04
                );
            }
        }
    }

    private void executeBlinkStepAmbush(ServerLevel serverLevel, LivingEntity target) {
        double startX = this.getX();
        double startY = this.getY();
        double startZ = this.getZ();

        double targetYawRad = target.getYRot() * Mth.DEG_TO_RAD;
        double behindX = Math.sin(targetYawRad);
        double behindZ = -Math.cos(targetYawRad);

        // Probe safe chunk-loaded landing spots behind or flanking the target using scratchBlinkPos
        double destX = startX;
        double destY = startY;
        double destZ = startZ;
        boolean foundLanding = false;

        for (int attempt = 0; attempt < 5; attempt++) {
            double angleOff = switch (attempt) {
                case 0 -> 0.0;
                case 1 -> 0.75;
                case 2 -> -0.75;
                case 3 -> 1.5;
                default -> -1.5;
            };
            double cos = Math.cos(angleOff);
            double sin = Math.sin(angleOff);
            double dirX = behindX * cos - behindZ * sin;
            double dirZ = behindX * sin + behindZ * cos;
            double candX = target.getX() + dirX * AbyssalObsidianEmpressMath.BLINK_ARRIVAL_OFFSET;
            double candZ = target.getZ() + dirZ * AbyssalObsidianEmpressMath.BLINK_ARRIVAL_OFFSET;
            int bx = Mth.floor(candX);
            int by = Mth.floor(target.getY());
            int bz = Mth.floor(candZ);

            if (isSafeBlinkColumn(serverLevel, bx, by, bz)) {
                destX = bx + 0.5;
                destY = by;
                destZ = bz + 0.5;
                foundLanding = true;
                break;
            }
        }

        if (!foundLanding) {
            return;
        }

        this.blinkAnimTicks = AbyssalObsidianEmpressMath.BLINK_ANIM_TICKS;
        this.recoveryTicks = 14;
        serverLevel.broadcastEntityEvent(this, EVENT_BLINK_AMBUSH);

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(startX, startY, startZ, 64.0)) {
            serverLevel.sendParticles(OBSIDIAN_SILK_DUST, startX, startY + 1.5, startZ, 6, 0.7, 1.1, 0.7, 0.05);
        }

        // Teleport cleanly and pivot toward prey
        double lookDx = target.getX() - destX;
        double lookDz = target.getZ() - destZ;
        float faceYaw = (float) (Mth.atan2(lookDz, lookDx) * Mth.RAD_TO_DEG) - 90.0F;
        this.teleportTo(destX, destY, destZ);
        this.setYRot(faceYaw);
        this.yBodyRot = faceYaw;
        this.yHeadRot = faceYaw;

        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.PORTAL_HUM.get(), SoundSource.HOSTILE, 0.89F, 1.38F);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(), SoundSource.HOSTILE, 0.91F, 1.16F);

        if (serverLevel.hasNearbyAlivePlayer(destX, destY, destZ, 64.0)) {
            serverLevel.sendParticles(EMPRESS_VIOLET_DUST, destX, destY + 1.5, destZ, 6, 0.7, 1.0, 0.7, 0.06);
        }

        // Crisp ambush cleave if target is within immediate strike radius
        if (this.distanceToSqr(target) <= 25.0) {
            target.hurtServer(serverLevel, this.damageSources().mobAttack(this), AbyssalObsidianEmpressMath.BLINK_AMBUSH_DAMAGE);
            ModEffectsV2.applyBlackGooCoating(target, 140, 0);
            target.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 1), this);
            target.addEffect(new MobEffectInstance(MobEffects.DARKNESS, 40, 0), this);
        }
    }

    private boolean isSafeBlinkColumn(ServerLevel level, int bx, int by, int bz) {
        if (level.isOutsideBuildHeight(by - 1)
                || level.isOutsideBuildHeight(by)
                || level.isOutsideBuildHeight(by + 3)) {
            return false;
        }
        this.scratchBlinkPos.set(bx, by - 1, bz);
        if (!level.getWorldBorder().isWithinBounds(this.scratchBlinkPos)
                || !level.isLoaded(this.scratchBlinkPos)) {
            return false;
        }
        BlockState floor = level.getBlockState(this.scratchBlinkPos);
        if (floor.isAir()
                || !floor.getFluidState().isEmpty()
                || floor.getCollisionShape(level, this.scratchBlinkPos).isEmpty()) {
            return false;
        }
        // Empress hitbox is 3.30F tall: verify all 4 vertical blocks [by .. by+3] are collision-free
        for (int dy = 0; dy < 4; dy++) {
            this.scratchBlinkPos.set(bx, by + dy, bz);
            if (!level.getBlockState(this.scratchBlinkPos).getCollisionShape(level, this.scratchBlinkPos).isEmpty()) {
                return false;
            }
        }
        return true;
    }

    private void tickDomainVortex(ServerLevel serverLevel) {
        double radius = AbyssalObsidianEmpressMath.DOMAIN_VORTEX_RADIUS;
        double innerSq = AbyssalObsidianEmpressMath.DOMAIN_INNER_TICK_RADIUS
                * AbyssalObsidianEmpressMath.DOMAIN_INNER_TICK_RADIUS;
        AABB box = this.getBoundingBox().inflate(radius, 4.5, radius);

        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = this.getX() - victim.getX();
            double dz = this.getZ() - victim.getZ();
            double dist = Math.hypot(dx, dz);
            if (dist <= radius) {
                double kbRes = victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
                double pull = AbyssalObsidianEmpressMath.computeDomainVortexPullSpeed(dist, kbRes);
                if (pull > 0.0 && dist > 1.0E-4) {
                    victim.push((dx / dist) * pull, 0.015, (dz / dist) * pull);
                }
                if ((this.tickCount % 15) == 0) {
                    victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 40, 1), this);
                    victim.addEffect(new MobEffectInstance(MobEffects.WEAKNESS, 40, 0), this);
                    if (this.distanceToSqr(victim) <= innerSq) {
                        victim.hurtServer(
                                serverLevel,
                                this.damageSources().mobAttack(this),
                                AbyssalObsidianEmpressMath.DOMAIN_TICK_DAMAGE);
                        ModEffectsV2.applyBlackGooCoating(victim, 120, 0);
                    }
                }
            }
        }

        if ((this.tickCount % 4) == 0
                && canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            double ang = this.tickCount * 0.55;
            double r = 3.8;
            serverLevel.sendParticles(
                    EMPRESS_VIOLET_DUST,
                    this.getX() + Math.cos(ang) * r,
                    this.getY() + 1.3,
                    this.getZ() + Math.sin(ang) * r,
                    4, 0.35, 0.35, 0.35, 0.05
            );
            serverLevel.sendParticles(
                    CRYSTAL_HALO_DUST,
                    this.getX() - Math.cos(ang) * r,
                    this.getY() + 2.1,
                    this.getZ() - Math.sin(ang) * r,
                    4, 0.35, 0.35, 0.35, 0.05
            );
        }
    }

    private void executeTwinOrbitalNova(ServerLevel serverLevel) {
        this.novaAnimTicks = AbyssalObsidianEmpressMath.NOVA_ANIM_TICKS;
        this.recoveryTicks = 18;
        serverLevel.broadcastEntityEvent(this, EVENT_ORBITAL_NOVA);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.HOSTILE, 1.04F, 0.85F);
        serverLevel.playSound(
                null, this.blockPosition(), ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(), SoundSource.HOSTILE, 1.00F, 0.72F);

        double radius = AbyssalObsidianEmpressMath.NOVA_OUTER_RADIUS;
        AABB box = this.getBoundingBox().inflate(radius, 4.0, radius);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate)) {
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double dist = Math.hypot(dx, dz);
            float dmg = AbyssalObsidianEmpressMath.computeTwinOrbitalNovaDamage(dist);
            if (dmg > 0.0F) {
                victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg);
                ModEffectsV2.applyBlackGooCoating(victim, 200, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 90, 1), this);
                double hDist = Math.max(0.4, dist);
                victim.push((dx / hDist) * 1.55, 0.48, (dz / hDist) * 1.55);
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            // Twin concentric orbital crystal nova rings (6 inner + 6 outer = 12 <= cap!)
            for (int i = 0; i < 6; i++) {
                double angIn = (Mth.TWO_PI * i) / 6.0;
                double angOut = angIn + (Mth.PI / 6.0);
                serverLevel.sendParticles(
                        ROSE_SCYTHE_DUST,
                        this.getX() + Math.cos(angIn) * 3.0,
                        this.getY() + 1.15,
                        this.getZ() + Math.sin(angIn) * 3.0,
                        1, 0.14, 0.16, 0.14, 0.06
                );
                serverLevel.sendParticles(
                        CRYSTAL_HALO_DUST,
                        this.getX() + Math.cos(angOut) * 6.5,
                        this.getY() + 1.65,
                        this.getZ() + Math.sin(angOut) * 6.5,
                        1, 0.18, 0.22, 0.18, 0.08
                );
            }
        }
    }

    private void spawnClientAmbientParticles() {
        boolean phase2 = isPhase2Ascendant();
        int interval = isDomainActive() ? 2 : (phase2 ? 4 : 8);
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ang = this.tickCount * 0.32;
        double rad = isDomainActive() ? 2.4 : 1.15;
        this.level().addParticle(
                phase2 ? ROSE_SCYTHE_DUST : CRYSTAL_HALO_DUST,
                this.getX() + Math.cos(ang) * rad,
                this.getY() + 1.4 + this.random.nextDouble() * 1.4,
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
        this.scytheAnimTicks = AbyssalObsidianEmpressMath.SCYTHE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_SCYTHE_WAVE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 160, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 0), this);
            serverLevel.playSound(
                    null,
                    this.blockPosition(),
                    ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(),
                    SoundSource.HOSTILE,
                    0.88F,
                    1.04F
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
        this.pendingScytheTicks = 0;
        this.pendingNovaTicks = 0;
        this.domainTicksRemaining = 0;
        setDomainActive(false);
        setWindupProgress(0.0F);
        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.V3_BOSS_DEFEAT_FANFARE.get(), SoundSource.HOSTILE, 1.06F, 1.05F);
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
                serverLevel.sendParticles(EMPRESS_VIOLET_DUST, this.getX(), this.getY() + 1.8, this.getZ(), 6, 1.3, 1.2, 1.3, 0.09);
                serverLevel.sendParticles(ParticleTypes.WITCH, this.getX(), this.getY() + 2.0, this.getZ(), 6, 1.2, 1.0, 1.2, 0.08);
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
        output.putInt(TAG_PHASE_2, isPhase2Ascendant() ? 1 : 0);
        output.putInt(TAG_SCYTHE_CD, Math.max(0, this.scytheCooldown));
        output.putInt(TAG_BLINK_CD, Math.max(0, this.blinkCooldown));
        output.putInt(TAG_DOMAIN_CD, Math.max(0, this.domainCooldown));
        output.putInt(TAG_NOVA_CD, Math.max(0, this.novaCooldown));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        boolean phase2 = input.getIntOr(TAG_PHASE_2, 0) != 0;
        setPhase2Ascendant(phase2);
        this.bossEvent.setCreateWorldFog(phase2);
        this.scytheCooldown = Math.clamp(input.getIntOr(TAG_SCYTHE_CD, 48), 0, 240);
        this.blinkCooldown = Math.clamp(input.getIntOr(TAG_BLINK_CD, 95), 0, 240);
        this.domainCooldown = Math.clamp(input.getIntOr(TAG_DOMAIN_CD, 115), 0, 300);
        this.novaCooldown = Math.clamp(input.getIntOr(TAG_NOVA_CD, 110), 0, 300);
        this.pendingScytheTicks = 0;
        this.pendingNovaTicks = 0;
        this.domainTicksRemaining = 0;
        setDomainActive(false);
        setWindupProgress(0.0F);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(AbyssalObsidianEmpressMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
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
        return ModSoundsV2.V3_SOVEREIGN_ROAR.get();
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
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.45F, 0.72F + this.random.nextFloat() * 0.12F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.85F;
    }
}
