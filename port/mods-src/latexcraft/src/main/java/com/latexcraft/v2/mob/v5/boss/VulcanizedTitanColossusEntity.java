package com.latexcraft.v2.mob.v5.boss;

import com.latexcraft.v2.ModIdsV2;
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
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import org.jetbrains.annotations.Nullable;

/**
 * Boss 6: {@code latexcraft:vulcanized_titan_colossus}.
 *
 * <p>Colossal 4.2-block volcanic basalt-and-chrome siege titan ({@code 460 HP}, {@code 14} armor,
 * {@code 6} toughness, {@code 0.95} knockback resistance, {@code 15} melee damage, persistent,
 * {@link BossEvent.BossBarColor#RED} {@link BossEvent.BossBarOverlay#NOTCHED_12}).
 *
 * <ul>
 *   <li><b>Phase 1 (Siege, {@code >= 50% HP}):</b> Tectonic Ground-Fissure Slam (forward 10.5m
 *       seismic fissure + inner shockwave) and Molten Resin Shockwave (radial coating + burn +
 *       slowness).</li>
 *   <li><b>Phase 2 (Reactor Meltdown Overdrive, {@code < 50% HP}):</b> Permanent speed boost,
 *       blazing furnace/smokestack storm, faster cadence, and Triple Expanding Radial Seismic
 *       Rings ({@code 3.4m -> 6.0m -> 8.6m}).</li>
 * </ul>
 *
 * <p>Strictly zero-GC in all tick/combat hot paths (scalar coordinate math, cached
 * {@link Predicate}, reusable {@code stalePlayersScratch}, static {@link DustParticleOptions}) and
 * ghost-free boss-bar teardown on both {@link #die(DamageSource)} and
 * {@link #remove(Entity.RemovalReason)}.
 */
public class VulcanizedTitanColossusEntity extends Monster {

    public static final String ENTITY_ID = VulcanizedTitanColossusMath.ENTITY_ID;

    private static final Identifier MELTDOWN_SPEED_MODIFIER_ID =
            ModIdsV2.id("colossus_meltdown_speed");

    private static final EntityDataAccessor<Integer> DATA_PHASE =
            SynchedEntityData.defineId(VulcanizedTitanColossusEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ATTACK_STATE =
            SynchedEntityData.defineId(VulcanizedTitanColossusEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ATTACK_TICK =
            SynchedEntityData.defineId(VulcanizedTitanColossusEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_PUNCH_TICK =
            SynchedEntityData.defineId(VulcanizedTitanColossusEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Boolean> DATA_PUNCH_LEFT =
            SynchedEntityData.defineId(VulcanizedTitanColossusEntity.class, EntityDataSerializers.BOOLEAN);

    private static final DustParticleOptions MOLTEN_AMBER_DUST = new DustParticleOptions(0xF68824, 1.45F);
    private static final DustParticleOptions MAGMA_CRIMSON_DUST = new DustParticleOptions(0xE03E2C, 1.35F);
    private static final DustParticleOptions BASALT_ASH_DUST = new DustParticleOptions(0x322D3A, 1.30F);
    private static final DustParticleOptions WHITE_HOT_SPARK = new DustParticleOptions(0xF8DF7A, 1.05F);

    private final ServerBossEvent bossEvent;
    private final Predicate<LivingEntity> hostileTargetPredicate = this::isHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(4);

    private int currentPhase = VulcanizedTitanColossusMath.PHASE_1_SIEGE;
    private int activeAttackState = VulcanizedTitanColossusMath.ATTACK_IDLE;
    private int activeAttackTick = 0;
    private double fissureDirX = 0.0;
    private double fissureDirZ = 1.0;

    private int fissureCooldown = 45;
    private int shockwaveCooldown = 65;
    private int meltdownRingsCooldown = 50;
    private int recoveryTicks = 0;
    private boolean nextPunchLeft = true;
    private float lastSyncedBossProgress = -1.0F;

    public VulcanizedTitanColossusEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = VulcanizedTitanColossusMath.EXPERIENCE_REWARD;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                this.getDisplayName(),
                BossEvent.BossBarColor.RED,
                BossEvent.BossBarOverlay.NOTCHED_12
        );
        this.bossEvent.setDarkenScreen(false);
        this.bossEvent.setCreateWorldFog(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, VulcanizedTitanColossusMath.MAX_HEALTH)
                .add(Attributes.ARMOR, VulcanizedTitanColossusMath.ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, VulcanizedTitanColossusMath.ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, VulcanizedTitanColossusMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, VulcanizedTitanColossusMath.ATTACK_DAMAGE)
                .add(Attributes.ATTACK_KNOCKBACK, 2.0)
                .add(Attributes.MOVEMENT_SPEED, VulcanizedTitanColossusMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, VulcanizedTitanColossusMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, VulcanizedTitanColossusMath.STEP_HEIGHT);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE, VulcanizedTitanColossusMath.PHASE_1_SIEGE);
        builder.define(DATA_ATTACK_STATE, VulcanizedTitanColossusMath.ATTACK_IDLE);
        builder.define(DATA_ATTACK_TICK, 0);
        builder.define(DATA_PUNCH_TICK, 0);
        builder.define(DATA_PUNCH_LEFT, Boolean.TRUE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.0, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.68));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 28.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, false));
    }

    // -------------------------------------------------------------------------
    // Synced Client State Accessors
    // -------------------------------------------------------------------------

    public int getBossPhase() {
        return Math.clamp(
                this.entityData.get(DATA_PHASE),
                VulcanizedTitanColossusMath.PHASE_1_SIEGE,
                VulcanizedTitanColossusMath.PHASE_2_MELTDOWN);
    }

    public boolean isMeltdownActive() {
        return getBossPhase() >= VulcanizedTitanColossusMath.PHASE_2_MELTDOWN;
    }

    public int getAttackState() {
        return Math.clamp(
                this.entityData.get(DATA_ATTACK_STATE),
                VulcanizedTitanColossusMath.ATTACK_IDLE,
                VulcanizedTitanColossusMath.ATTACK_MELTDOWN_RINGS);
    }

    public int getAttackTick() {
        return Math.max(0, this.entityData.get(DATA_ATTACK_TICK));
    }

    public float getAttackProgress(float partialTick) {
        int state = getAttackState();
        int tick = getAttackTick();
        if (state == VulcanizedTitanColossusMath.ATTACK_IDLE || tick <= 0) {
            return 0.0F;
        }
        int total = switch (state) {
            case VulcanizedTitanColossusMath.ATTACK_FISSURE_SLAM -> VulcanizedTitanColossusMath.FISSURE_TOTAL_TICKS;
            case VulcanizedTitanColossusMath.ATTACK_MOLTEN_SHOCKWAVE -> VulcanizedTitanColossusMath.SHOCKWAVE_TOTAL_TICKS;
            case VulcanizedTitanColossusMath.ATTACK_MELTDOWN_RINGS -> VulcanizedTitanColossusMath.RINGS_TOTAL_TICKS;
            default -> 1;
        };
        return Math.clamp(((float) tick + partialTick) / (float) total, 0.0F, 1.0F);
    }

    public float getPunchProgress(float partialTick) {
        int ticks = Math.max(0, this.entityData.get(DATA_PUNCH_TICK));
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / 14.0F), 0.0F, 1.0F);
    }

    public boolean isPunchLeft() {
        return this.entityData.get(DATA_PUNCH_LEFT);
    }

    // -------------------------------------------------------------------------
    // Tick, Ambient Smokestack Particles & 2-Phase Siege Combat AI
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientFurnaceAndStackParticles();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel level) {
        super.customServerAiStep(level);

        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(level);
        }

        float hpFrac = VulcanizedTitanColossusMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);

        int desiredPhase = VulcanizedTitanColossusMath.phaseForHealth(this.getHealth(), this.getMaxHealth());
        if (desiredPhase > this.currentPhase) {
            enterMeltdownPhase(level);
        }

        int punch = Math.max(0, this.entityData.get(DATA_PUNCH_TICK));
        if (punch > 0) {
            setSyncedInt(DATA_PUNCH_TICK, punch - 1);
        }

        if (this.fissureCooldown > 0) {
            this.fissureCooldown--;
        }
        if (this.shockwaveCooldown > 0) {
            this.shockwaveCooldown--;
        }
        if (this.meltdownRingsCooldown > 0) {
            this.meltdownRingsCooldown--;
        }
        if (this.recoveryTicks > 0) {
            this.recoveryTicks--;
        }

        // Phase 2 continuous meltdown ember flare while active
        if (this.currentPhase >= VulcanizedTitanColossusMath.PHASE_2_MELTDOWN
                && (this.tickCount % 5) == 0
                && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 56.0)) {
            double ang = (this.tickCount * 0.45);
            level.sendParticles(
                    MOLTEN_AMBER_DUST,
                    this.getX() + Math.cos(ang) * 1.45,
                    this.getY() + 2.6,
                    this.getZ() + Math.sin(ang) * 1.45,
                    2,
                    0.18,
                    0.25,
                    0.18,
                    0.04);
        }

        if (this.activeAttackState != VulcanizedTitanColossusMath.ATTACK_IDLE) {
            tickActiveAttack(level);
            return;
        }

        if (this.recoveryTicks > 0 || !this.onGround()) {
            return;
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive()) {
            return;
        }
        double distSq = this.distanceToSqr(target);

        if (this.currentPhase >= VulcanizedTitanColossusMath.PHASE_2_MELTDOWN
                && this.meltdownRingsCooldown <= 0
                && distSq <= 9.5 * 9.5) {
            beginAttack(level, VulcanizedTitanColossusMath.ATTACK_MELTDOWN_RINGS, target);
        } else if (this.shockwaveCooldown <= 0 && distSq <= 6.8 * 6.8) {
            beginAttack(level, VulcanizedTitanColossusMath.ATTACK_MOLTEN_SHOCKWAVE, target);
        } else if (this.fissureCooldown <= 0 && distSq <= 11.5 * 11.5) {
            beginAttack(level, VulcanizedTitanColossusMath.ATTACK_FISSURE_SLAM, target);
        }
    }

    private void enterMeltdownPhase(ServerLevel level) {
        this.currentPhase = VulcanizedTitanColossusMath.PHASE_2_MELTDOWN;
        setSyncedInt(DATA_PHASE, this.currentPhase);
        applyMeltdownSpeedModifier();
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(true);

        level.playSound(
                null,
                this.getX(),
                this.getY() + 2.5,
                this.getZ(),
                ModSoundsV2.LEVIATHAN_ROAR.get(),
                SoundSource.HOSTILE,
                1.11F,
                0.62F);
        level.playSound(
                null,
                this.getX(),
                this.getY() + 1.5,
                this.getZ(),
                ModSoundsV2.JUGGERNAUT_SLAM.get(),
                SoundSource.HOSTILE,
                1.02F,
                0.68F);

        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            level.sendParticles(MOLTEN_AMBER_DUST, this.getX(), this.getY() + 2.3, this.getZ(), 48, 1.8, 1.5, 1.8, 0.20);
            level.sendParticles(MAGMA_CRIMSON_DUST, this.getX(), this.getY() + 1.8, this.getZ(), 36, 1.6, 1.2, 1.6, 0.16);
            level.sendParticles(ParticleTypes.LAVA, this.getX(), this.getY() + 2.4, this.getZ(), 20, 1.2, 1.0, 1.2, 0.12);
        }
        this.meltdownRingsCooldown = 18;
    }

    private void applyMeltdownSpeedModifier() {
        AttributeInstance inst = this.getAttribute(Attributes.MOVEMENT_SPEED);
        if (inst != null && !inst.hasModifier(MELTDOWN_SPEED_MODIFIER_ID)) {
            inst.addPermanentModifier(new AttributeModifier(
                    MELTDOWN_SPEED_MODIFIER_ID,
                    VulcanizedTitanColossusMath.MELTDOWN_SPEED_BONUS,
                    AttributeModifier.Operation.ADD_VALUE));
        }
    }

    private void beginAttack(ServerLevel level, int state, LivingEntity target) {
        this.activeAttackState = state;
        this.activeAttackTick = 0;
        this.getNavigation().stop();
        setSyncedInt(DATA_ATTACK_STATE, state);
        setSyncedInt(DATA_ATTACK_TICK, 0);

        double dx = target.getX() - this.getX();
        double dz = target.getZ() - this.getZ();
        double hLen = Math.hypot(dx, dz);
        if (hLen > 0.05) {
            this.fissureDirX = dx / hLen;
            this.fissureDirZ = dz / hLen;
        } else {
            float yawRad = this.getYRot() * Mth.DEG_TO_RAD;
            this.fissureDirX = -Mth.sin(yawRad);
            this.fissureDirZ = Mth.cos(yawRad);
        }

        level.playSound(
                null,
                this.getX(),
                this.getY() + 2.4,
                this.getZ(),
                ModSoundsV2.VACBED_HISS.get(),
                SoundSource.HOSTILE,
                0.91F,
                0.65F);
    }

    private void tickActiveAttack(ServerLevel level) {
        this.activeAttackTick++;
        setSyncedInt(DATA_ATTACK_TICK, this.activeAttackTick);

        LivingEntity target = this.getTarget();
        if (target != null && target.isAlive()) {
            this.getLookControl().setLookAt(target, 30.0F, 30.0F);
        }

        boolean meltdown = this.currentPhase >= VulcanizedTitanColossusMath.PHASE_2_MELTDOWN;

        switch (this.activeAttackState) {
            case VulcanizedTitanColossusMath.ATTACK_FISSURE_SLAM -> {
                if (this.activeAttackTick < VulcanizedTitanColossusMath.FISSURE_IMPACT_TICK
                        && (this.activeAttackTick % 3) == 0) {
                    spawnFissureTelegraph(level);
                } else if (this.activeAttackTick == VulcanizedTitanColossusMath.FISSURE_IMPACT_TICK) {
                    executeFissureSlamImpact(level);
                }
                if (this.activeAttackTick >= VulcanizedTitanColossusMath.FISSURE_TOTAL_TICKS) {
                    finishAttack(meltdown ? 62 : 90, 0, 0);
                }
            }
            case VulcanizedTitanColossusMath.ATTACK_MOLTEN_SHOCKWAVE -> {
                if (this.activeAttackTick < VulcanizedTitanColossusMath.SHOCKWAVE_IMPACT_TICK
                        && (this.activeAttackTick % 3) == 0) {
                    spawnRingParticles(level, 2.8, MOLTEN_AMBER_DUST, 14);
                } else if (this.activeAttackTick == VulcanizedTitanColossusMath.SHOCKWAVE_IMPACT_TICK) {
                    executeMoltenShockwave(level);
                }
                if (this.activeAttackTick >= VulcanizedTitanColossusMath.SHOCKWAVE_TOTAL_TICKS) {
                    finishAttack(0, meltdown ? 75 : 105, 0);
                }
            }
            case VulcanizedTitanColossusMath.ATTACK_MELTDOWN_RINGS -> {
                if (this.activeAttackTick == VulcanizedTitanColossusMath.RING_1_TICK) {
                    executeSeismicRing(level, VulcanizedTitanColossusMath.RING_1_RADIUS, 1.05F);
                } else if (this.activeAttackTick == VulcanizedTitanColossusMath.RING_2_TICK) {
                    executeSeismicRing(level, VulcanizedTitanColossusMath.RING_2_RADIUS, 0.90F);
                } else if (this.activeAttackTick == VulcanizedTitanColossusMath.RING_3_TICK) {
                    executeSeismicRing(level, VulcanizedTitanColossusMath.RING_3_RADIUS, 0.78F);
                }
                if (this.activeAttackTick >= VulcanizedTitanColossusMath.RINGS_TOTAL_TICKS) {
                    finishAttack(0, 0, 115);
                }
            }
            default -> finishAttack(40, 40, 40);
        }
    }

    private void finishAttack(int fissureCd, int shockCd, int ringsCd) {
        this.activeAttackState = VulcanizedTitanColossusMath.ATTACK_IDLE;
        this.activeAttackTick = 0;
        setSyncedInt(DATA_ATTACK_STATE, VulcanizedTitanColossusMath.ATTACK_IDLE);
        setSyncedInt(DATA_ATTACK_TICK, 0);
        if (fissureCd > 0) {
            this.fissureCooldown = fissureCd + this.random.nextInt(20);
        }
        if (shockCd > 0) {
            this.shockwaveCooldown = shockCd + this.random.nextInt(20);
        }
        if (ringsCd > 0) {
            this.meltdownRingsCooldown = ringsCd + this.random.nextInt(25);
        }
        this.recoveryTicks = this.currentPhase >= VulcanizedTitanColossusMath.PHASE_2_MELTDOWN ? 14 : 20;
    }

    private void spawnFissureTelegraph(ServerLevel level) {
        if (!level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            return;
        }
        double cx = this.getX();
        double cy = this.getY() + 0.2;
        double cz = this.getZ();
        for (int s = 1; s <= 10; s++) {
            double px = cx + this.fissureDirX * s;
            double pz = cz + this.fissureDirZ * s;
            level.sendParticles(MOLTEN_AMBER_DUST, px, cy, pz, 1, 0.25, 0.08, 0.25, 0.02);
        }
    }

    private void executeFissureSlamImpact(ServerLevel level) {
        double cx = this.getX();
        double cy = this.getY();
        double cz = this.getZ();
        level.playSound(null, cx, cy, cz, ModSoundsV2.JUGGERNAUT_SLAM.get(), SoundSource.HOSTILE, 1.06F, 0.66F);
        level.playSound(null, cx, cy, cz, ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(), SoundSource.HOSTILE, 0.98F, 0.72F);

        if (level.hasNearbyAlivePlayer(cx, cy, cz, 64.0)) {
            for (int s = 1; s <= 10; s++) {
                double px = cx + this.fissureDirX * s;
                double pz = cz + this.fissureDirZ * s;
                level.sendParticles(MOLTEN_AMBER_DUST, px, cy + 0.45, pz, 4, 0.45, 0.35, 0.45, 0.08);
                level.sendParticles(BASALT_ASH_DUST, px, cy + 0.35, pz, 3, 0.50, 0.30, 0.50, 0.07);
                if ((s & 1) == 0) {
                    level.sendParticles(ParticleTypes.EXPLOSION, px, cy + 0.5, pz, 1, 0.1, 0.1, 0.1, 0.0);
                }
            }
        }

        AABB box = this.getBoundingBox().inflate(VulcanizedTitanColossusMath.FISSURE_LENGTH + 1.0, 2.5,
                VulcanizedTitanColossusMath.FISSURE_LENGTH + 1.0);
        List<LivingEntity> victims = level.getEntitiesOfClass(LivingEntity.class, box, this.hostileTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity v = victims.get(i);
            double dx = v.getX() - cx;
            double dz = v.getZ() - cz;
            if (!VulcanizedTitanColossusMath.isInsideFissureCorridor(dx, dz, this.fissureDirX, this.fissureDirZ)) {
                continue;
            }
            double dist = Math.hypot(dx, dz);
            float dmg = VulcanizedTitanColossusMath.computeRadialDamage(
                    dist, VulcanizedTitanColossusMath.FISSURE_LENGTH + 1.0, VulcanizedTitanColossusMath.FISSURE_BASE_DAMAGE);
            if (dmg > 0.0F && v.hurtServer(level, this.damageSources().mobAttack(this), dmg)) {
                double inv = 1.0 / Math.max(0.4, dist);
                v.push(dx * inv * 1.35, 0.55, dz * inv * 1.35);
                v.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 0), this);
            }
        }
    }

    private void executeMoltenShockwave(ServerLevel level) {
        double cx = this.getX();
        double cy = this.getY();
        double cz = this.getZ();
        level.playSound(null, cx, cy, cz, ModSoundsV2.TANK_SPLASH_BLACK.get(), SoundSource.HOSTILE, 1.00F, 0.68F);
        level.playSound(null, cx, cy, cz, ModSoundsV2.JUGGERNAUT_SLAM.get(), SoundSource.HOSTILE, 0.95F, 0.78F);

        spawnRingParticles(level, VulcanizedTitanColossusMath.SHOCKWAVE_RADIUS * 0.55, MAGMA_CRIMSON_DUST, 22);
        spawnRingParticles(level, VulcanizedTitanColossusMath.SHOCKWAVE_RADIUS * 0.92, MOLTEN_AMBER_DUST, 28);

        AABB box = this.getBoundingBox().inflate(VulcanizedTitanColossusMath.SHOCKWAVE_RADIUS, 2.5,
                VulcanizedTitanColossusMath.SHOCKWAVE_RADIUS);
        List<LivingEntity> victims = level.getEntitiesOfClass(LivingEntity.class, box, this.hostileTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity v = victims.get(i);
            double dx = v.getX() - cx;
            double dz = v.getZ() - cz;
            double dist = Math.hypot(dx, dz);
            float dmg = VulcanizedTitanColossusMath.computeRadialDamage(
                    dist, VulcanizedTitanColossusMath.SHOCKWAVE_RADIUS, VulcanizedTitanColossusMath.SHOCKWAVE_BASE_DAMAGE);
            if (dmg > 0.0F && v.hurtServer(level, this.damageSources().mobAttack(this), dmg)) {
                ModEffectsV2.applyBlackGooCoating(v, 160, 1);
                v.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 1), this);
                v.igniteForSeconds(3.0F);
                double inv = 1.0 / Math.max(0.4, dist);
                v.push(dx * inv * 1.15, 0.42, dz * inv * 1.15);
            }
        }
    }

    private void executeSeismicRing(ServerLevel level, double ringRadius, float pitch) {
        double cx = this.getX();
        double cy = this.getY();
        double cz = this.getZ();
        level.playSound(null, cx, cy, cz, ModSoundsV2.JUGGERNAUT_SLAM.get(), SoundSource.HOSTILE, 1.02F, pitch);

        spawnRingParticles(level, ringRadius, MOLTEN_AMBER_DUST, 28);
        spawnRingParticles(level, ringRadius, WHITE_HOT_SPARK, 14);

        double maxR = ringRadius + VulcanizedTitanColossusMath.RING_BAND_HALF_WIDTH;
        AABB box = this.getBoundingBox().inflate(maxR, 2.2, maxR);
        List<LivingEntity> victims = level.getEntitiesOfClass(LivingEntity.class, box, this.hostileTargetPredicate);
        for (int i = 0, n = victims.size(); i < n; i++) {
            LivingEntity v = victims.get(i);
            double dx = v.getX() - cx;
            double dz = v.getZ() - cz;
            double dist = Math.hypot(dx, dz);
            if (!VulcanizedTitanColossusMath.isInsideSeismicRingBand(dist, ringRadius)) {
                continue;
            }
            if (v.hurtServer(level, this.damageSources().mobAttack(this), VulcanizedTitanColossusMath.RING_DAMAGE)) {
                double inv = 1.0 / Math.max(0.4, dist);
                v.push(dx * inv * 1.25, 0.50, dz * inv * 1.25);
                v.igniteForSeconds(2.5F);
            }
        }
    }

    private void spawnRingParticles(ServerLevel level, double radius, DustParticleOptions dust, int count) {
        if (!level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            return;
        }
        double cx = this.getX();
        double cy = this.getY() + 0.35;
        double cz = this.getZ();
        for (int i = 0; i < count; i++) {
            double ang = (Math.PI * 2.0 * i) / count;
            level.sendParticles(dust, cx + Math.cos(ang) * radius, cy, cz + Math.sin(ang) * radius, 2, 0.16, 0.18, 0.16, 0.05);
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (this.activeAttackState != VulcanizedTitanColossusMath.ATTACK_IDLE || this.recoveryTicks > 8) {
            return false;
        }
        if (this.entityData.get(DATA_PUNCH_LEFT) != this.nextPunchLeft) {
            this.entityData.set(DATA_PUNCH_LEFT, this.nextPunchLeft);
        }
        this.nextPunchLeft = !this.nextPunchLeft;
        setSyncedInt(DATA_PUNCH_TICK, 14);

        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            double dx = living.getX() - this.getX();
            double dz = living.getZ() - this.getZ();
            double inv = 1.0 / Math.max(0.4, Math.hypot(dx, dz));
            living.push(dx * inv * 1.15, 0.42, dz * inv * 1.15);
            ModEffectsV2.applyBlackGooCoating(living, 120, 0);
            serverLevel.playSound(
                    null,
                    this.getX(),
                    this.getY() + 1.8,
                    this.getZ(),
                    ModSoundsV2.GRATE_CLANK.get(),
                    SoundSource.HOSTILE,
                    0.86F,
                    0.56F + this.random.nextFloat() * 0.12F);
            if (serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 64.0)) {
                serverLevel.sendParticles(
                        MOLTEN_AMBER_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.55,
                        living.getZ(),
                        10,
                        0.32,
                        0.30,
                        0.32,
                        0.07);
            }
        }
        return hurt;
    }

    private boolean isHostileTarget(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        if (candidate instanceof VulcanizedTitanColossusEntity) {
            return false;
        }
        return !(candidate instanceof Player player && player.isCreative());
    }

    private void spawnClientFurnaceAndStackParticles() {
        boolean meltdown = isMeltdownActive();
        int step = meltdown ? 2 : 5;
        if ((this.tickCount % step) == 0) {
            float yawRad = this.yBodyRot * Mth.DEG_TO_RAD;
            double backX = Math.sin(yawRad) * 0.45;
            double backZ = -Math.cos(yawRad) * 0.45;
            double side = (this.tickCount & 4) == 0 ? 0.48 : -0.48;
            double px = this.getX() + backX + Math.cos(yawRad) * side;
            double py = this.getY() + 4.05;
            double pz = this.getZ() + backZ + Math.sin(yawRad) * side;
            this.level().addParticle(meltdown ? MOLTEN_AMBER_DUST : BASALT_ASH_DUST, px, py, pz, 0.0, 0.07, 0.0);
            if (meltdown) {
                this.level().addParticle(ParticleTypes.FLAME, px, py + 0.05, pz, 0.0, 0.05, 0.0);
            }
        }
    }

    private void setSyncedInt(EntityDataAccessor<Integer> key, int value) {
        if (this.entityData.get(key) != value) {
            this.entityData.set(key, value);
        }
    }

    private void syncBossBarProgress(float frac) {
        if (Math.abs(this.lastSyncedBossProgress - frac) >= 0.002F) {
            this.lastSyncedBossProgress = frac;
            this.bossEvent.setProgress(frac);
        }
    }

    // -------------------------------------------------------------------------
    // Ghost-Free Boss Bar Lifecycle & Persistence
    // -------------------------------------------------------------------------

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
    public void die(DamageSource damageSource) {
        super.die(damageSource);
        this.activeAttackState = VulcanizedTitanColossusMath.ATTACK_IDLE;
        this.activeAttackTick = 0;
        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            serverLevel.playSound(
                    null, this.blockPosition(), ModSoundsV2.JUGGERNAUT_DEATH.get(), SoundSource.HOSTILE, 1.13F, 0.56F);
            double cx = this.getX();
            double cy = this.getY() + 2.2;
            double cz = this.getZ();
            if (serverLevel.hasNearbyAlivePlayer(cx, cy, cz, 64.0)) {
                serverLevel.sendParticles(MOLTEN_AMBER_DUST, cx, cy, cz, 72, 2.0, 1.8, 2.0, 0.24);
                serverLevel.sendParticles(MAGMA_CRIMSON_DUST, cx, cy, cz, 48, 1.8, 1.6, 1.8, 0.20);
                serverLevel.sendParticles(BASALT_ASH_DUST, cx, cy, cz, 48, 1.9, 1.6, 1.9, 0.18);
                serverLevel.sendParticles(ParticleTypes.EXPLOSION_EMITTER, cx, cy, cz, 2, 0.9, 0.9, 0.9, 0.0);
            }
        }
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

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt("ColossusPhase", this.currentPhase);
        output.putInt("ColossusFissureCd", Math.max(0, this.fissureCooldown));
        output.putInt("ColossusShockCd", Math.max(0, this.shockwaveCooldown));
        output.putInt("ColossusRingsCd", Math.max(0, this.meltdownRingsCooldown));
        output.putInt("ColossusRecovery", Math.max(0, this.recoveryTicks));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        int savedPhase = Math.clamp(
                input.getIntOr("ColossusPhase", VulcanizedTitanColossusMath.PHASE_1_SIEGE),
                VulcanizedTitanColossusMath.PHASE_1_SIEGE,
                VulcanizedTitanColossusMath.PHASE_2_MELTDOWN);
        this.currentPhase = savedPhase;
        this.fissureCooldown = Math.clamp(input.getIntOr("ColossusFissureCd", 45), 0, 200);
        this.shockwaveCooldown = Math.clamp(input.getIntOr("ColossusShockCd", 65), 0, 200);
        this.meltdownRingsCooldown = Math.clamp(input.getIntOr("ColossusRingsCd", 50), 0, 200);
        this.recoveryTicks = Math.clamp(input.getIntOr("ColossusRecovery", 0), 0, 80);
        this.activeAttackState = VulcanizedTitanColossusMath.ATTACK_IDLE;
        this.activeAttackTick = 0;

        setSyncedInt(DATA_PHASE, this.currentPhase);
        setSyncedInt(DATA_ATTACK_STATE, VulcanizedTitanColossusMath.ATTACK_IDLE);
        setSyncedInt(DATA_ATTACK_TICK, 0);
        if (this.currentPhase >= VulcanizedTitanColossusMath.PHASE_2_MELTDOWN) {
            applyMeltdownSpeedModifier();
            this.bossEvent.setDarkenScreen(true);
            this.bossEvent.setCreateWorldFog(true);
        }
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(VulcanizedTitanColossusMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
        if (this.hasCustomName()) {
            this.bossEvent.setName(this.getDisplayName());
        }
    }

    // -------------------------------------------------------------------------
    // Boss Immunities & Sounds
    // -------------------------------------------------------------------------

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
    public boolean causeFallDamage(double fallDistance, float multiplier, DamageSource source) {
        return false;
    }

    @Override
    public boolean fireImmune() {
        return true;
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.JUGGERNAUT_IDLE.get();
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.85F;
    }

    @Override
    public int getAmbientSoundInterval() {
        return 360;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.JUGGERNAUT_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.JUGGERNAUT_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.95F, 0.50F + this.random.nextFloat() * 0.08F);
    }
}
