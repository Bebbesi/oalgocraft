package com.latexcraft.v2.mob.v6.boss;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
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
import net.minecraft.world.entity.MobCategory;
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
import org.jspecify.annotations.Nullable;

/**
 * Dimensional Mega-Boss 8: {@code latexcraft:prismatic_geode_matriarch} ("Prismatic Geode Matriarch").
 *
 * <p>Hovering crystal-arachnid and seraphic cave queen enshrined inside Mega-Dungeon #10
 * ({@code latexcraft:mega_prismatic_geode_nexus}), ringed by 6 orbiting amethyst prism shards:
 * <ul>
 *   <li><b>Stats:</b> {@code 450 HP}, {@code 2.2 × 3.2} hitbox, {@code 13} armor, {@code 5}
 *       toughness, {@code 0.92} knockback resistance, {@code 14} melee attack damage, persistent.</li>
 *   <li><b>Phase 1 (100%–50% HP):</b> Crystal-Spike Ground Eruption (telegraphed amethyst spire
 *       eruption ring) + Prismatic Beam Telegraph &amp; Piercing Discharge.</li>
 *   <li><b>Phase 2 (&lt;50% HP, Prismatic Ascendant):</b> Accelerated beam/spike combos + Concentric
 *       Geode Shatter Nova with refracted inner &amp; outer prism rings.</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe and zero-GC in hot paths (scalar math, reusable scratch
 * collections &amp; mutable {@link BlockPos}, cached target predicate, ghost-free boss-bar cleanup).
 */
public final class PrismaticGeodeMatriarchEntity extends Monster {

    public static final String ENTITY_ID = PrismaticGeodeMatriarchMath.ENTITY_ID;

    private static final byte EVENT_SPIKE_ERUPTION = 60;
    private static final byte EVENT_PRISM_BEAM = 61;
    private static final byte EVENT_PHASE_ASCEND = 62;
    private static final byte EVENT_PRISM_NOVA = 63;

    private static final String TAG_PHASE_2 = "MatriarchPhase2";
    private static final String TAG_SPIKE_CD = "MatriarchSpikeCd";
    private static final String TAG_BEAM_CD = "MatriarchBeamCd";
    private static final String TAG_NOVA_CD = "MatriarchNovaCd";

    /** Pre-allocated static particle options (zero per-tick allocations). */
    private static final DustParticleOptions AMETHYST_PRISM_DUST = new DustParticleOptions(0xB84CFF, 1.25F);
    private static final DustParticleOptions ROSE_CRYSTAL_DUST = new DustParticleOptions(0xF058B8, 1.15F);
    private static final DustParticleOptions CYAN_REFRACT_DUST = new DustParticleOptions(0x4CEEFF, 1.10F);
    private static final DustParticleOptions TELEGRAPH_BEAM_DUST = new DustParticleOptions(0xFF7CE8, 0.85F);

    private static final EntityDataAccessor<Boolean> DATA_PHASE_2 =
            SynchedEntityData.defineId(PrismaticGeodeMatriarchEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_BEAM_TELEGRAPH =
            SynchedEntityData.defineId(PrismaticGeodeMatriarchEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_WINDUP_PROGRESS =
            SynchedEntityData.defineId(PrismaticGeodeMatriarchEntity.class, EntityDataSerializers.FLOAT);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> validTargetPredicate = this::isValidHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(2);
    private final BlockPos.MutableBlockPos scratchProbePos = new BlockPos.MutableBlockPos();

    // Combat timers & primitive locked telegraph targets (0 Vec3 allocations!)
    private int spikeCooldown = 52;
    private int beamCooldown = 92;
    private int novaCooldown = 104;
    private int recoveryTicks;

    private int pendingSpikeTicks;
    private double spikeLockX;
    private double spikeLockY;
    private double spikeLockZ;

    private int pendingBeamTicks;
    private double beamDirX;
    private double beamDirY;
    private double beamDirZ = 1.0;

    private int pendingNovaTicks;

    // Client + server animation timers synced via 1-byte broadcastEntityEvent
    private int spikeAnimTicks;
    private int beamAnimTicks;
    private int novaAnimTicks;
    private int roarAnimTicks;

    private float lastSyncedBossProgress = -1.0F;
    private int lastBurstTick = -10;

    public PrismaticGeodeMatriarchEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 240;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                this.getDisplayName(),
                BossEvent.BossBarColor.PINK,
                BossEvent.BossBarOverlay.NOTCHED_12
        );
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(false);
    }

    /** Convenience MC 26.4 {@link EntityType.Builder} with canonical {@code 2.2 × 3.2} boss hitbox. */
    public static EntityType.Builder<PrismaticGeodeMatriarchEntity> createEntityTypeBuilder() {
        return EntityType.Builder.of(PrismaticGeodeMatriarchEntity::new, MobCategory.MONSTER)
                .sized(PrismaticGeodeMatriarchMath.HITBOX_WIDTH, PrismaticGeodeMatriarchMath.HITBOX_HEIGHT)
                .fireImmune()
                .clientTrackingRange(10);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, PrismaticGeodeMatriarchMath.MAX_HEALTH)
                .add(Attributes.ARMOR, PrismaticGeodeMatriarchMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, PrismaticGeodeMatriarchMath.ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, PrismaticGeodeMatriarchMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, PrismaticGeodeMatriarchMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, PrismaticGeodeMatriarchMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, PrismaticGeodeMatriarchMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.6);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE_2, Boolean.FALSE);
        builder.define(DATA_BEAM_TELEGRAPH, Boolean.FALSE);
        builder.define(DATA_WINDUP_PROGRESS, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.08, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.72));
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

    public boolean isBeamTelegraphing() {
        return this.entityData.get(DATA_BEAM_TELEGRAPH);
    }

    private void setBeamTelegraphing(boolean telegraphing) {
        if (this.entityData.get(DATA_BEAM_TELEGRAPH) != telegraphing) {
            this.entityData.set(DATA_BEAM_TELEGRAPH, telegraphing);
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

    public float getSpikeProgress(float partialTick) {
        return animProgress(this.spikeAnimTicks, PrismaticGeodeMatriarchMath.SPIKE_ANIM_TICKS, partialTick);
    }

    public float getBeamProgress(float partialTick) {
        return animProgress(this.beamAnimTicks, PrismaticGeodeMatriarchMath.BEAM_ANIM_TICKS, partialTick);
    }

    public float getNovaProgress(float partialTick) {
        return animProgress(this.novaAnimTicks, PrismaticGeodeMatriarchMath.NOVA_ANIM_TICKS, partialTick);
    }

    public float getRoarProgress(float partialTick) {
        return animProgress(this.roarAnimTicks, PrismaticGeodeMatriarchMath.ROAR_ANIM_TICKS, partialTick);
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
        if (id == EVENT_SPIKE_ERUPTION) {
            this.spikeAnimTicks = PrismaticGeodeMatriarchMath.SPIKE_ANIM_TICKS;
        } else if (id == EVENT_PRISM_BEAM) {
            this.beamAnimTicks = PrismaticGeodeMatriarchMath.BEAM_ANIM_TICKS;
        } else if (id == EVENT_PHASE_ASCEND) {
            this.roarAnimTicks = PrismaticGeodeMatriarchMath.ROAR_ANIM_TICKS;
        } else if (id == EVENT_PRISM_NOVA) {
            this.novaAnimTicks = PrismaticGeodeMatriarchMath.NOVA_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    // -------------------------------------------------------------------------
    // Main Tick & Multi-Phase Boss AI Choreography (Zero-GC Hot Path)
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.spikeAnimTicks > 0) {
            this.spikeAnimTicks--;
        }
        if (this.beamAnimTicks > 0) {
            this.beamAnimTicks--;
        }
        if (this.novaAnimTicks > 0) {
            this.novaAnimTicks--;
        }
        if (this.roarAnimTicks > 0) {
            this.roarAnimTicks--;
        }

        // Gentle crystalline hover damping when descending
        if (!this.onGround()) {
            Vec3 dm = this.getDeltaMovement();
            if (dm.y < -0.18) {
                this.setDeltaMovement(dm.x, dm.y * 0.68, dm.z);
            }
        }

        // Subtle ambient prismatic prism motes on client (0 heap allocations)
        if (this.level().isClientSide() && this.isAlive()) {
            int interval = isPhase2Ascendant() ? 4 : 7;
            if ((this.tickCount % interval) == 0) {
                double angle = this.tickCount * 0.22;
                double r = 1.55;
                double px = this.getX() + Math.cos(angle) * r;
                double py = this.getY() + 1.45 + Math.sin(angle * 2.0) * 0.35;
                double pz = this.getZ() + Math.sin(angle) * r;
                DustParticleOptions dust = (this.tickCount & 1) == 0 ? AMETHYST_PRISM_DUST : CYAN_REFRACT_DUST;
                this.level().addParticle(dust, px, py, pz, 0.0, 0.025, 0.0);
            }
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel level) {
        super.customServerAiStep(level);

        float hpFrac = PrismaticGeodeMatriarchMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);
        if ((this.tickCount % 40) == 0) {
            pruneStaleBossBarPlayers(level);
        }

        // Trigger Phase 2 Ascendance strictly below 50% HP
        if (!isPhase2Ascendant() && PrismaticGeodeMatriarchMath.isPhase2ThresholdReached(hpFrac)) {
            triggerPhase2Ascendance(level);
        }

        if (this.spikeCooldown > 0) {
            this.spikeCooldown--;
        }
        if (this.beamCooldown > 0) {
            this.beamCooldown--;
        }
        if (this.novaCooldown > 0) {
            this.novaCooldown--;
        }
        if (this.recoveryTicks > 0) {
            this.recoveryTicks--;
        }

        // 1. Step active telegraphs (mutually exclusive)
        if (this.pendingSpikeTicks > 0) {
            stepCrystalSpikeTelegraph(level);
            return;
        }
        if (this.pendingBeamTicks > 0) {
            stepPrismaticBeamTelegraph(level);
            return;
        }
        if (this.pendingNovaTicks > 0) {
            stepGeodeNovaWindup(level);
            return;
        }

        setWindupProgress(0.0F);
        setBeamTelegraphing(false);

        if (this.recoveryTicks > 0) {
            return;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !isValidHostileTarget(target)) {
            return;
        }

        double dx = target.getX() - this.getX();
        double dy = (target.getY() + target.getBbHeight() * 0.5) - (this.getY() + 2.0);
        double dz = target.getZ() - this.getZ();
        double distSq = dx * dx + dz * dz;

        boolean phase2 = isPhase2Ascendant();

        // Priority 1 (Phase 2): Geode Shatter Nova when target is inside outer prism ring
        if (phase2 && this.novaCooldown <= 0 && distSq <= 11.5 * 11.5) {
            startGeodeNova(level);
            return;
        }

        // Priority 2: Prismatic Beam Telegraph & Discharge at mid-to-long range (4..18 blocks)
        if (this.beamCooldown <= 0 && distSq >= 3.5 * 3.5 && distSq <= PrismaticGeodeMatriarchMath.BEAM_MAX_RANGE * PrismaticGeodeMatriarchMath.BEAM_MAX_RANGE) {
            startPrismaticBeam(level, dx, dy, dz);
            return;
        }

        // Priority 3: Crystal-Spike Ground Eruption at target's footing (<= 16 blocks)
        if (this.spikeCooldown <= 0 && distSq <= 16.0 * 16.0) {
            startCrystalSpikeEruption(level, target);
        }
    }

    // -------------------------------------------------------------------------
    // Attack 1: Crystal-Spike Ground Eruption (Telegraphed Amethyst Spires)
    // -------------------------------------------------------------------------

    private void startCrystalSpikeEruption(ServerLevel level, LivingEntity target) {
        this.spikeLockX = target.getX();
        this.spikeLockY = target.getY();
        this.spikeLockZ = target.getZ();
        this.pendingSpikeTicks = PrismaticGeodeMatriarchMath.SPIKE_TELEGRAPH_TICKS;
        this.spikeCooldown = isPhase2Ascendant()
                ? PrismaticGeodeMatriarchMath.SPIKE_COOLDOWN_P2
                : PrismaticGeodeMatriarchMath.SPIKE_COOLDOWN_P1;
        level.broadcastEntityEvent(this, EVENT_SPIKE_ERUPTION);
        level.playSound(null, this.getX(), this.getY() + 1.6, this.getZ(),
                ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.HOSTILE, 0.95F, 0.82F);
    }

    private void stepCrystalSpikeTelegraph(ServerLevel level) {
        this.pendingSpikeTicks--;
        float progress = 1.0F - ((float) this.pendingSpikeTicks / (float) PrismaticGeodeMatriarchMath.SPIKE_TELEGRAPH_TICKS);
        setWindupProgress(progress);

        // Render pulsing amethyst warning ring every 3 ticks around locked spike locus
        if ((this.pendingSpikeTicks % 3) == 0 && hasNearbyAlivePlayer(level)) {
            int points = 12;
            double r = PrismaticGeodeMatriarchMath.SPIKE_ERUPTION_RADIUS;
            for (int i = 0; i < points; i++) {
                double ang = (Math.PI * 2.0 * i) / points + progress * 0.6;
                double px = this.spikeLockX + Math.cos(ang) * r;
                double pz = this.spikeLockZ + Math.sin(ang) * r;
                level.sendParticles(TELEGRAPH_BEAM_DUST, px, this.spikeLockY + 0.15, pz, 1, 0.04, 0.04, 0.04, 0.0);
            }
        }

        if (this.pendingSpikeTicks <= 0) {
            detonateCrystalSpikeEruption(level);
            this.recoveryTicks = isPhase2Ascendant() ? 14 : 20;
            setWindupProgress(0.0F);
        }
    }

    private void detonateCrystalSpikeEruption(ServerLevel level) {
        double r = PrismaticGeodeMatriarchMath.SPIKE_ERUPTION_RADIUS;
        float dmg = isPhase2Ascendant()
                ? PrismaticGeodeMatriarchMath.SPIKE_DAMAGE_P2
                : PrismaticGeodeMatriarchMath.SPIKE_DAMAGE_P1;

        this.scratchProbePos.set(Mth.floor(this.spikeLockX), Mth.floor(this.spikeLockY), Mth.floor(this.spikeLockZ));
        if (level.isOutsideBuildHeight(this.scratchProbePos)
                || !level.getWorldBorder().isWithinBounds(this.scratchProbePos)
                || !level.isLoaded(this.scratchProbePos)) {
            return;
        }

        AABB box = new AABB(
                this.spikeLockX - r, this.spikeLockY - 1.5, this.spikeLockZ - r,
                this.spikeLockX + r, this.spikeLockY + 3.5, this.spikeLockZ + r
        );
        List<LivingEntity> victims = level.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - this.spikeLockX;
            double dz = victim.getZ() - this.spikeLockZ;
            if (!PrismaticGeodeMatriarchMath.isInCrystalSpikeZone(dx, dz, r)) {
                continue;
            }
            if (victim.hurtServer(level, level.damageSources().mobAttack(this), dmg)) {
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 0, false, true, true));
                applyRadialPush(victim, dx, dz, 0.72, 0.52);
            }
        }

        level.playSound(null, this.spikeLockX, this.spikeLockY, this.spikeLockZ,
                ModSoundsV2.V3_CRYSTAL_SHATTER.get(), SoundSource.HOSTILE, 0.98F, 0.94F);

        if (canEmitServerBurst() && hasNearbyAlivePlayer(level)) {
            // 8 erupting crystalline spire columns in a crown around the locus
            for (int i = 0; i < 8; i++) {
                double ang = (Math.PI * 2.0 * i) / 8.0;
                double sx = this.spikeLockX + Math.cos(ang) * (r * 0.62);
                double sz = this.spikeLockZ + Math.sin(ang) * (r * 0.62);
                level.sendParticles(AMETHYST_PRISM_DUST, sx, this.spikeLockY + 0.9, sz, 3, 0.12, 0.65, 0.12, 0.04);
                level.sendParticles(ROSE_CRYSTAL_DUST, sx, this.spikeLockY + 1.4, sz, 2, 0.10, 0.45, 0.10, 0.03);
            }
            level.sendParticles(ParticleTypes.END_ROD, this.spikeLockX, this.spikeLockY + 1.0, this.spikeLockZ,
                    8, 1.2, 0.8, 1.2, 0.06);
        }
    }

    // -------------------------------------------------------------------------
    // Attack 2: Prismatic Beam Telegraph & Piercing Discharge
    // -------------------------------------------------------------------------

    private void startPrismaticBeam(ServerLevel level, double dx, double dy, double dz) {
        double len = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (len < 1.0E-4) {
            this.beamDirX = 0.0;
            this.beamDirY = 0.0;
            this.beamDirZ = 1.0;
        } else {
            double inv = 1.0 / len;
            this.beamDirX = dx * inv;
            this.beamDirY = dy * inv;
            this.beamDirZ = dz * inv;
        }
        this.pendingBeamTicks = PrismaticGeodeMatriarchMath.BEAM_TELEGRAPH_TICKS;
        this.beamCooldown = isPhase2Ascendant()
                ? PrismaticGeodeMatriarchMath.BEAM_COOLDOWN_P2
                : PrismaticGeodeMatriarchMath.BEAM_COOLDOWN_P1;
        setBeamTelegraphing(true);
        level.broadcastEntityEvent(this, EVENT_PRISM_BEAM);
        level.playSound(null, this.getX(), this.getY() + 2.0, this.getZ(),
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.HOSTILE, 0.95F, 1.25F);
    }

    private void stepPrismaticBeamTelegraph(ServerLevel level) {
        this.pendingBeamTicks--;
        float progress = 1.0F - ((float) this.pendingBeamTicks / (float) PrismaticGeodeMatriarchMath.BEAM_TELEGRAPH_TICKS);
        setWindupProgress(progress);

        // Emit crisp cyan-rose sighting laser telegraph every 2 ticks so players can sidestep!
        if ((this.pendingBeamTicks % 2) == 0 && hasNearbyAlivePlayer(level)) {
            double ox = this.getX();
            double oy = this.getY() + 2.05;
            double oz = this.getZ();
            for (int step = 2; step <= 16; step += 2) {
                double px = ox + this.beamDirX * step;
                double py = oy + this.beamDirY * step;
                double pz = oz + this.beamDirZ * step;
                level.sendParticles(TELEGRAPH_BEAM_DUST, px, py, pz, 1, 0.02, 0.02, 0.02, 0.0);
            }
        }

        if (this.pendingBeamTicks <= 0) {
            firePrismaticBeam(level);
            setBeamTelegraphing(false);
            setWindupProgress(0.0F);
            this.recoveryTicks = isPhase2Ascendant() ? 16 : 24;
        }
    }

    private void firePrismaticBeam(ServerLevel level) {
        double ox = this.getX();
        double oy = this.getY() + 2.05;
        double oz = this.getZ();
        double range = PrismaticGeodeMatriarchMath.BEAM_MAX_RANGE;
        double ex = ox + this.beamDirX * range;
        double ey = oy + this.beamDirY * range;
        double ez = oz + this.beamDirZ * range;
        float dmg = isPhase2Ascendant()
                ? PrismaticGeodeMatriarchMath.BEAM_DAMAGE_P2
                : PrismaticGeodeMatriarchMath.BEAM_DAMAGE_P1;

        AABB beamBox = new AABB(
                Math.min(ox, ex) - 2.0, Math.min(oy, ey) - 2.0, Math.min(oz, ez) - 2.0,
                Math.max(ox, ex) + 2.0, Math.max(oy, ey) + 2.0, Math.max(oz, ez) + 2.0
        );
        List<LivingEntity> victims = level.getEntitiesOfClass(LivingEntity.class, beamBox, this.validTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - ox;
            double dy = (victim.getY() + victim.getBbHeight() * 0.5) - oy;
            double dz = victim.getZ() - oz;
            if (!PrismaticGeodeMatriarchMath.isInPrismaticBeamCorridor(
                    dx, dy, dz,
                    this.beamDirX, this.beamDirY, this.beamDirZ,
                    range, PrismaticGeodeMatriarchMath.BEAM_CORRIDOR_RADIUS
            )) {
                continue;
            }
            if (victim.hurtServer(level, level.damageSources().indirectMagic(this, this), dmg)) {
                victim.addEffect(new MobEffectInstance(MobEffects.GLOWING, 80, 0, false, true, true));
                applyRadialPush(victim, this.beamDirX, this.beamDirZ, 0.95, 0.28);
            }
        }

        level.playSound(null, ox, oy, oz, ModSoundsV2.V3_ARC_LANCE_BEAM.get(), SoundSource.HOSTILE, 0.98F, 1.12F);

        if (canEmitServerBurst() && hasNearbyAlivePlayer(level)) {
            for (int step = 1; step <= 18; step++) {
                double px = ox + this.beamDirX * step;
                double py = oy + this.beamDirY * step;
                double pz = oz + this.beamDirZ * step;
                DustParticleOptions band = (step % 3 == 0) ? CYAN_REFRACT_DUST
                        : ((step % 3 == 1) ? AMETHYST_PRISM_DUST : ROSE_CRYSTAL_DUST);
                level.sendParticles(band, px, py, pz, 2, 0.14, 0.14, 0.14, 0.02);
                if ((step & 1) == 0) {
                    level.sendParticles(ParticleTypes.END_ROD, px, py, pz, 1, 0.10, 0.10, 0.10, 0.03);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Attack 3 (Phase 2): Concentric Geode Shatter Nova
    // -------------------------------------------------------------------------

    private void startGeodeNova(ServerLevel level) {
        this.pendingNovaTicks = PrismaticGeodeMatriarchMath.NOVA_WINDUP_TICKS;
        this.novaCooldown = PrismaticGeodeMatriarchMath.NOVA_COOLDOWN_TICKS;
        level.broadcastEntityEvent(this, EVENT_PRISM_NOVA);
        level.playSound(null, this.getX(), this.getY() + 2.0, this.getZ(),
                ModSoundsV2.V5_EMPRESS_PHASE.get(), SoundSource.HOSTILE, 0.96F, 1.16F);
    }

    private void stepGeodeNovaWindup(ServerLevel level) {
        this.pendingNovaTicks--;
        float progress = 1.0F - ((float) this.pendingNovaTicks / (float) PrismaticGeodeMatriarchMath.NOVA_WINDUP_TICKS);
        setWindupProgress(progress);

        if ((this.pendingNovaTicks % 3) == 0 && hasNearbyAlivePlayer(level)) {
            double r = 2.0 + progress * 3.0;
            for (int i = 0; i < 8; i++) {
                double ang = (Math.PI * 2.0 * i) / 8.0 + progress * 1.4;
                level.sendParticles(CYAN_REFRACT_DUST,
                        this.getX() + Math.cos(ang) * r,
                        this.getY() + 1.5,
                        this.getZ() + Math.sin(ang) * r,
                        1, 0.05, 0.05, 0.05, 0.01);
            }
        }

        if (this.pendingNovaTicks <= 0) {
            detonateGeodeNova(level);
            setWindupProgress(0.0F);
            this.recoveryTicks = 22;
        }
    }

    private void detonateGeodeNova(ServerLevel level) {
        double maxR = PrismaticGeodeMatriarchMath.NOVA_OUTER_MAX_RADIUS;
        AABB box = this.getBoundingBox().inflate(maxR, 4.0, maxR);
        List<LivingEntity> victims = level.getEntitiesOfClass(LivingEntity.class, box, this.validTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double dist = Math.hypot(dx, dz);
            float dmg = PrismaticGeodeMatriarchMath.computeGeodeNovaDamage(dist);
            if (dmg <= 0.0F) {
                continue;
            }
            if (victim.hurtServer(level, level.damageSources().indirectMagic(this, this), dmg)) {
                victim.addEffect(new MobEffectInstance(MobEffects.GLOWING, 80, 0, false, true, true));
                applyRadialPush(victim, dx, dz, 1.05, 0.36);
            }
        }

        level.playSound(null, this.getX(), this.getY() + 1.8, this.getZ(),
                ModSoundsV2.V3_CRYSTAL_SHATTER.get(), SoundSource.HOSTILE, 1.0F, 0.85F);

        if (canEmitServerBurst() && hasNearbyAlivePlayer(level)) {
            for (int i = 0; i < 16; i++) {
                double ang = (Math.PI * 2.0 * i) / 16.0;
                double c = Math.cos(ang);
                double s = Math.sin(ang);
                level.sendParticles(AMETHYST_PRISM_DUST,
                        this.getX() + c * 3.8, this.getY() + 1.3, this.getZ() + s * 3.8,
                        2, 0.12, 0.18, 0.12, 0.04);
                level.sendParticles(CYAN_REFRACT_DUST,
                        this.getX() + c * 7.8, this.getY() + 1.3, this.getZ() + s * 7.8,
                        2, 0.14, 0.18, 0.14, 0.05);
            }
        }
    }

    private void triggerPhase2Ascendance(ServerLevel level) {
        setPhase2Ascendant(true);
        this.bossEvent.setCreateWorldFog(true);
        this.spikeCooldown = Math.min(this.spikeCooldown, 24);
        this.beamCooldown = Math.min(this.beamCooldown, 44);
        this.novaCooldown = 28;
        level.broadcastEntityEvent(this, EVENT_PHASE_ASCEND);
        level.playSound(null, this.getX(), this.getY() + 2.0, this.getZ(),
                ModSoundsV2.V5_EMPRESS_PHASE.get(), SoundSource.HOSTILE, 1.0F, 0.96F);
        if (canEmitServerBurst() && hasNearbyAlivePlayer(level)) {
            level.sendParticles(AMETHYST_PRISM_DUST, this.getX(), this.getY() + 1.8, this.getZ(), 10, 1.4, 1.1, 1.4, 0.08);
            level.sendParticles(CYAN_REFRACT_DUST, this.getX(), this.getY() + 2.1, this.getZ(), 10, 1.3, 1.0, 1.3, 0.08);
            level.sendParticles(ParticleTypes.END_ROD, this.getX(), this.getY() + 2.2, this.getZ(), 8, 1.2, 1.0, 1.2, 0.06);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers (Zero-GC Scalar Knockback, Target Predicate & Burst Budget)
    // -------------------------------------------------------------------------

    private void applyRadialPush(LivingEntity victim, double dx, double dz, double baseStrength, double liftY) {
        double kbRes = victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
        double speed = PrismaticGeodeMatriarchMath.computeKnockbackSpeed(baseStrength, kbRes);
        if (speed <= 0.0) {
            return;
        }
        double dist = Math.hypot(dx, dz);
        double nx = dist > 1.0E-4 ? dx / dist : 0.0;
        double nz = dist > 1.0E-4 ? dz / dist : 1.0;
        Vec3 cur = victim.getDeltaMovement();
        victim.setDeltaMovement(cur.x * 0.35 + nx * speed, Math.max(cur.y, liftY), cur.z * 0.35 + nz * speed);
        victim.needsSync = true;
        if (victim instanceof ServerPlayer sp) {
            sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
        }
    }

    private boolean isValidHostileTarget(LivingEntity entity) {
        if (entity == this || !entity.isAlive() || entity.isSpectator() || entity.isAlliedTo(this)) {
            return false;
        }
        if (entity instanceof Player p && (p.isCreative() || p.isSpectator())) {
            return false;
        }
        return true;
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 4) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    private boolean hasNearbyAlivePlayer(ServerLevel level) {
        List<ServerPlayer> players = level.players();
        for (int i = 0, n = players.size(); i < n; i++) {
            ServerPlayer p = players.get(i);
            if (p.isAlive() && !p.isSpectator() && p.distanceToSqr(this) <= 48.0 * 48.0) {
                return true;
            }
        }
        return false;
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
        this.pendingSpikeTicks = 0;
        this.pendingBeamTicks = 0;
        this.pendingNovaTicks = 0;
        setBeamTelegraphing(false);
        setWindupProgress(0.0F);
        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            serverLevel.playSound(null, this.getX(), this.getY() + 1.5, this.getZ(),
                    ModSoundsV2.V3_BOSS_DEFEAT_FANFARE.get(), SoundSource.HOSTILE, 1.0F, 1.08F);
            if (canEmitServerBurst() && hasNearbyAlivePlayer(serverLevel)) {
                serverLevel.sendParticles(AMETHYST_PRISM_DUST, this.getX(), this.getY() + 1.8, this.getZ(), 8, 1.4, 1.2, 1.4, 0.08);
                serverLevel.sendParticles(CYAN_REFRACT_DUST, this.getX(), this.getY() + 2.0, this.getZ(), 8, 1.3, 1.1, 1.3, 0.08);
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
        output.putInt(TAG_SPIKE_CD, Math.max(0, this.spikeCooldown));
        output.putInt(TAG_BEAM_CD, Math.max(0, this.beamCooldown));
        output.putInt(TAG_NOVA_CD, Math.max(0, this.novaCooldown));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        boolean phase2 = input.getIntOr(TAG_PHASE_2, 0) != 0;
        setPhase2Ascendant(phase2);
        this.bossEvent.setCreateWorldFog(phase2);
        this.spikeCooldown = Math.clamp(input.getIntOr(TAG_SPIKE_CD, 52), 0, 240);
        this.beamCooldown = Math.clamp(input.getIntOr(TAG_BEAM_CD, 92), 0, 240);
        this.novaCooldown = Math.clamp(input.getIntOr(TAG_NOVA_CD, 104), 0, 240);
        this.pendingSpikeTicks = 0;
        this.pendingBeamTicks = 0;
        this.pendingNovaTicks = 0;
        setBeamTelegraphing(false);
        setWindupProgress(0.0F);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(PrismaticGeodeMatriarchMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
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
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.V4_WISP_CHIME.get(), 0.42F, 0.92F + this.random.nextFloat() * 0.14F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.85F;
    }
}
