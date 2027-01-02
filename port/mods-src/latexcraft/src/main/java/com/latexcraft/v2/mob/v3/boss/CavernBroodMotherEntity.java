package com.latexcraft.v2.mob.v3.boss;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.function.Predicate;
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
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;

/**
 * Subterranean Dedicated Boss 2: {@code latexcraft:cavern_brood_mother}.
 *
 * <p>Colossal crystal-armored arachnid-latex matriarch with 8 articulated legs, a pulsing
 * bioluminescent egg-sac abdomen, and 4 dorsal goo-whip tentacles. Persists in subterranean hive
 * chambers ({@code removeWhenFarAway = false}) with a {@link BossEvent.BossBarColor#PINK}
 * {@link BossEvent.BossBarOverlay#NOTCHED_10} {@link ServerBossEvent} boss bar and 2-phase combat:
 * <ul>
 *   <li><b>Phase 1 ({@code 100%..50% HP}):</b> predatory arachnid leap-bites + persistent sticky
 *       goo slowness zones on the cavern floor.</li>
 *   <li><b>Phase 2 ({@code < 50% HP}):</b> enraged telegraphed crystal-shard AoE slams +
 *       crystalline regeneration roar.</li>
 * </ul>
 */
public class CavernBroodMotherEntity extends Monster {

    public static final String ENTITY_ID = "cavern_brood_mother";

    public static final double MAX_HEALTH = 360.0;
    public static final double ARMOR = 10.0;
    public static final double ARMOR_TOUGHNESS = 4.0;
    public static final double ATTACK_DAMAGE = 12.0;
    public static final double MOVEMENT_SPEED = 0.29;
    public static final double FOLLOW_RANGE = 40.0;
    public static final double KNOCKBACK_RESISTANCE = 0.85;
    public static final int EXPERIENCE_REWARD = 140;

    public static final float PHASE_2_HP_THRESHOLD = 0.50F;
    public static final int LEAP_BITE_ANIM_TICKS = 16;
    public static final int SLAM_TELEGRAPH_TICKS = 14;
    public static final int SLAM_ANIM_TICKS = 24;
    public static final int ROAR_ANIM_TICKS = 32;
    public static final int MAX_ACTIVE_GOO_ZONES = 3;
    public static final int GOO_ZONE_DURATION_TICKS = 80;
    public static final double GOO_ZONE_RADIUS = 4.5;
    public static final double CRYSTAL_SLAM_RADIUS = 7.5;
    public static final float CRYSTAL_SLAM_DAMAGE = 15.0F;
    public static final float REGEN_ROAR_HEAL_AMOUNT = 18.0F;

    private static final EntityDataAccessor<Integer> DATA_PHASE =
            SynchedEntityData.defineId(CavernBroodMotherEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_LEAP_BITE_TICKS =
            SynchedEntityData.defineId(CavernBroodMotherEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_SLAM_TICKS =
            SynchedEntityData.defineId(CavernBroodMotherEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ROAR_TICKS =
            SynchedEntityData.defineId(CavernBroodMotherEntity.class, EntityDataSerializers.INT);

    private static final DustParticleOptions ROSE_CRYSTAL_DUST =
            new DustParticleOptions(0xF056B0, 1.35F);
    private static final DustParticleOptions AMETHYST_SHARD_DUST =
            new DustParticleOptions(0xA84CE0, 1.25F);
    private static final DustParticleOptions OBSIDIAN_GOO_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.40F);
    private static final DustParticleOptions CYAN_VENOM_DUST =
            new DustParticleOptions(0x64E8F8, 1.05F);

    private final ServerBossEvent bossEvent;
    private final List<StickyGooZone> activeGooZones = new ArrayList<>(MAX_ACTIVE_GOO_ZONES);
    private final Predicate<LivingEntity> hostileTargetPredicate = this::isHostileTarget;
    private final List<ServerPlayer> stalePlayersScratch = new ArrayList<>(2);

    private int currentPhase = 0; // 0 = Phase 1, 1 = Phase 2 (<50% HP)
    private int leapCooldown = 50;
    private int gooZoneCooldown = 70;
    private int crystalSlamCooldown = 60;
    private int regenRoarCooldown = 260;
    private int pendingSlamTelegraphTicks = 0;
    private int specialRecoveryTicks = 0;
    private float lastSyncedBossProgress = -1.0F;

    public CavernBroodMotherEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = EXPERIENCE_REWARD;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                this.getDisplayName(),
                BossEvent.BossBarColor.PINK,
                BossEvent.BossBarOverlay.NOTCHED_10
        );
        this.bossEvent.setDarkenScreen(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ARMOR_TOUGHNESS)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.STEP_HEIGHT, 1.5);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE, 0);
        builder.define(DATA_LEAP_BITE_TICKS, 0);
        builder.define(DATA_SLAM_TICKS, 0);
        builder.define(DATA_ROAR_TICKS, 0);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.08, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.72));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 24.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, false));
    }

    // -------------------------------------------------------------------------
    // Pure Deterministic Boss Math Helpers (unit-testable)
    // -------------------------------------------------------------------------

    /** Computes normalized health fraction strictly clamped to {@code [0, 1]}. */
    public static float computeHealthFraction(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(health / maxHealth, 0.0F, 1.0F);
    }

    /** Returns {@code 0} for Phase 1 ({@code >= 50% HP}) and {@code 1} for enraged Phase 2 ({@code < 50% HP}). */
    public static int computePhaseForHealth(float health, float maxHealth) {
        return computeHealthFraction(health, maxHealth) < PHASE_2_HP_THRESHOLD ? 1 : 0;
    }

    /** Smooth radial falloff damage for crystal-shard AoE slam. */
    public static float computeFalloffDamage(float baseDamage, double dist, double radius) {
        if (radius <= 0.0 || dist >= radius || baseDamage <= 0.0F) {
            return 0.0F;
        }
        double norm = Math.clamp(dist / radius, 0.0, 1.0);
        return (float) (baseDamage * (1.0 - 0.55 * norm));
    }

    // -------------------------------------------------------------------------
    // Synced State Accessors for Client Renderer / Model
    // -------------------------------------------------------------------------

    private void setSyncedInt(EntityDataAccessor<Integer> key, int value) {
        if (this.entityData.get(key) != value) {
            this.entityData.set(key, value);
        }
    }

    /** Zero-based combat phase ({@code 0} = Phase 1, {@code 1} = Phase 2 Enraged). */
    public int getPhaseIndex() {
        return Math.clamp(this.entityData.get(DATA_PHASE), 0, 1);
    }

    /** Normalized leap-bite lunge progress in {@code [0, 1]}. */
    public float getLeapBiteProgress(float partialTick) {
        int ticks = this.entityData.get(DATA_LEAP_BITE_TICKS);
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - remaining / (float) LEAP_BITE_ANIM_TICKS, 0.0F, 1.0F);
    }

    /** Normalized enraged crystal-shard slam progress in {@code [0, 1]}. */
    public float getSlamProgress(float partialTick) {
        int ticks = this.entityData.get(DATA_SLAM_TICKS);
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - remaining / (float) SLAM_ANIM_TICKS, 0.0F, 1.0F);
    }

    /** Normalized regeneration roar curve in {@code [0, 1]}. */
    public float getRoarProgress(float partialTick) {
        int ticks = this.entityData.get(DATA_ROAR_TICKS);
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        float norm = Math.clamp(remaining / (float) ROAR_ANIM_TICKS, 0.0F, 1.0F);
        return Mth.sin(norm * Mth.PI);
    }

    // -------------------------------------------------------------------------
    // Tick & 2-Phase Subterranean Boss AI
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnAmbientClientParticles();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel level) {
        super.customServerAiStep(level);

        decrementSyncedTimer(DATA_LEAP_BITE_TICKS);
        decrementSyncedTimer(DATA_SLAM_TICKS);
        decrementSyncedTimer(DATA_ROAR_TICKS);

        tickActiveGooZones(level);

        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(level);
        }

        float hpFrac = computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);

        int desiredPhase = computePhaseForHealth(this.getHealth(), this.getMaxHealth());
        if (desiredPhase > this.currentPhase) {
            enterPhase2Enraged(level);
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive()) {
            this.pendingSlamTelegraphTicks = 0;
            return;
        }

        if (this.specialRecoveryTicks > 0) {
            this.specialRecoveryTicks--;
        }

        // Active crystal-shard AoE slam telegraph countdown
        if (this.pendingSlamTelegraphTicks > 0) {
            this.pendingSlamTelegraphTicks--;
            if ((this.pendingSlamTelegraphTicks % 3) == 0) {
                spawnCrystalSlamWarningRing(level, this.pendingSlamTelegraphTicks);
            }
            if (this.pendingSlamTelegraphTicks == 0) {
                performCrystalShardSlam(level);
                this.crystalSlamCooldown = 110;
                this.specialRecoveryTicks = 26;
            }
            return;
        }

        double distSq = this.distanceToSqr(target);

        // Phase 2 (<50% HP): Enraged Crystal-Shard AoE Slam + Periodic Regeneration Roar
        if (this.currentPhase >= 1) {
            if (this.regenRoarCooldown > 0) {
                this.regenRoarCooldown--;
            } else if (this.specialRecoveryTicks <= 0 && hpFrac < 0.45F) {
                performRegenerationRoar(level);
                this.regenRoarCooldown = 280;
                this.specialRecoveryTicks = 32;
                return;
            }

            if (this.crystalSlamCooldown > 0) {
                this.crystalSlamCooldown--;
            } else if (this.specialRecoveryTicks <= 0 && distSq <= (CRYSTAL_SLAM_RADIUS + 2.0) * (CRYSTAL_SLAM_RADIUS + 2.0)) {
                beginCrystalSlamTelegraph(level);
                return;
            }
        }

        // Phase 1 & 2: Sticky Goo Slowness Zones
        if (this.gooZoneCooldown > 0) {
            this.gooZoneCooldown--;
        } else if (this.specialRecoveryTicks <= 0 && distSq <= 14.0 * 14.0) {
            spawnStickyGooZone(level, target.position());
            this.gooZoneCooldown = this.currentPhase >= 1 ? 105 : 130;
            this.specialRecoveryTicks = 20;
            return;
        }

        // Phase 1 & 2: Predatory Arachnid Leap + Mandible Bite
        if (this.leapCooldown > 0) {
            this.leapCooldown--;
        } else if (this.specialRecoveryTicks <= 0 && this.onGround() && distSq >= 12.25 && distSq <= 144.0) {
            performLeapBite(level, target);
            this.leapCooldown = this.currentPhase >= 1 ? 75 : 95;
            this.specialRecoveryTicks = 18;
        }
    }

    private void decrementSyncedTimer(EntityDataAccessor<Integer> key) {
        int val = this.entityData.get(key);
        if (val > 0) {
            setSyncedInt(key, val - 1);
        }
    }

    /** Phase 1+: fast arachnid lunge + venomous mandible bite. */
    private void performLeapBite(ServerLevel level, LivingEntity target) {
        setSyncedInt(DATA_LEAP_BITE_TICKS, LEAP_BITE_ANIM_TICKS);
        double dx = target.getX() - this.getX();
        double dz = target.getZ() - this.getZ();
        double horiz = Math.max(0.5, Math.hypot(dx, dz));
        double leapSpeed = this.currentPhase >= 1 ? 1.15 : 0.95;
        this.setDeltaMovement(
                dx / horiz * leapSpeed,
                0.44,
                dz / horiz * leapSpeed
        );

        level.playSound(
                null,
                this.blockPosition(),
                ModSoundsV2.PROWLER_POUNCE.get(),
                SoundSource.HOSTILE,
                0.93F,
                0.78F
        );
        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            level.sendParticles(OBSIDIAN_GOO_DUST, this.getX(), this.getY() + 0.6, this.getZ(), 14, 0.7, 0.35, 0.7, 0.08);
            level.sendParticles(ROSE_CRYSTAL_DUST, this.getX(), this.getY() + 0.9, this.getZ(), 10, 0.6, 0.3, 0.6, 0.06);
        }
    }

    /** Phase 1+: hurls a glossy sticky goo puddle that slows and coats trespassers. */
    private void spawnStickyGooZone(ServerLevel level, Vec3 center) {
        setSyncedInt(DATA_LEAP_BITE_TICKS, 12);
        if (this.activeGooZones.size() >= MAX_ACTIVE_GOO_ZONES) {
            this.activeGooZones.remove(0);
        }
        this.activeGooZones.add(new StickyGooZone(center.x, center.y, center.z, GOO_ZONE_DURATION_TICKS));

        level.playSound(
                null,
                this.blockPosition(),
                ModSoundsV2.WEAVER_SPIT.get(),
                SoundSource.HOSTILE,
                0.91F,
                0.74F
        );
        level.playSound(
                null,
                center.x,
                center.y,
                center.z,
                ModSoundsV2.TANK_SPLASH_BLACK.get(),
                SoundSource.HOSTILE,
                0.88F,
                0.92F
        );
        if (level.hasNearbyAlivePlayer(center.x, center.y, center.z, 64.0)) {
            level.sendParticles(OBSIDIAN_GOO_DUST, center.x, center.y + 0.25, center.z, 22, 1.4, 0.2, 1.4, 0.06);
            level.sendParticles(ROSE_CRYSTAL_DUST, center.x, center.y + 0.35, center.z, 16, 1.3, 0.25, 1.3, 0.05);
        }
    }

    private void tickActiveGooZones(ServerLevel level) {
        if (this.activeGooZones.isEmpty()) {
            return;
        }
        Iterator<StickyGooZone> it = this.activeGooZones.iterator();
        while (it.hasNext()) {
            StickyGooZone zone = it.next();
            zone.ticksLeft--;
            if (zone.ticksLeft <= 0) {
                it.remove();
                continue;
            }
            if ((zone.ticksLeft % 5) == 0 && level.hasNearbyAlivePlayer(zone.x, zone.y, zone.z, 48.0)) {
                for (int i = 0; i < 6; i++) {
                    double ang = this.random.nextDouble() * Math.PI * 2.0;
                    double rad = this.random.nextDouble() * GOO_ZONE_RADIUS;
                    double px = zone.x + Math.cos(ang) * rad;
                    double pz = zone.z + Math.sin(ang) * rad;
                    level.sendParticles(
                            (i & 1) == 0 ? OBSIDIAN_GOO_DUST : ROSE_CRYSTAL_DUST,
                            px, zone.y + 0.14, pz, 1, 0.08, 0.04, 0.08, 0.01
                    );
                }
            }
            if ((zone.ticksLeft % 10) == 0) {
                for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, zone.area, this.hostileTargetPredicate)) {
                    double dx = victim.getX() - zone.x;
                    double dz = victim.getZ() - zone.z;
                    if (dx * dx + dz * dz <= GOO_ZONE_RADIUS * GOO_ZONE_RADIUS) {
                        victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 35, 1), this);
                        ModEffectsV2.applyBlackGooCoating(victim, 100, 0);
                    }
                }
            }
        }
    }

    /** Phase 2 escalation triggered once health drops below 50%. */
    private void enterPhase2Enraged(ServerLevel level) {
        this.currentPhase = 1;
        setSyncedInt(DATA_PHASE, 1);
        this.pendingSlamTelegraphTicks = 0;
        performRegenerationRoar(level);
        this.crystalSlamCooldown = 36;
        this.regenRoarCooldown = 260;
        this.specialRecoveryTicks = 34;
    }

    /** Phase 2: crystalline regeneration roar emitting pink/amethyst aura waves and restoring a burst of HP. */
    private void performRegenerationRoar(ServerLevel level) {
        setSyncedInt(DATA_ROAR_TICKS, ROAR_ANIM_TICKS);
        this.getNavigation().stop();

        float maxHealCap = (float) (this.getMaxHealth() * 0.58);
        if (this.getHealth() < maxHealCap) {
            this.heal(Math.min(REGEN_ROAR_HEAL_AMOUNT, maxHealCap - this.getHealth()));
        }
        this.addEffect(new MobEffectInstance(MobEffects.REGENERATION, 50, 1));

        level.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.06F, 1.24F);
        level.playSound(null, this.blockPosition(), ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.HOSTILE, 0.98F, 0.82F);
        level.playSound(null, this.blockPosition(), ModSoundsV2.GOO_HEAL_PULSE.get(), SoundSource.HOSTILE, 0.91F, 0.90F);

        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            for (int i = 0; i < 28; i++) {
                double ang = (Math.PI * 2.0 * i) / 28.0;
                double rx = this.getX() + Math.cos(ang) * 2.4;
                double rz = this.getZ() + Math.sin(ang) * 2.4;
                level.sendParticles(ROSE_CRYSTAL_DUST, rx, this.getY() + 1.4, rz, 2, 0.2, 0.4, 0.2, 0.08);
                level.sendParticles(AMETHYST_SHARD_DUST, rx, this.getY() + 2.0, rz, 1, 0.15, 0.3, 0.15, 0.06);
            }
        }
    }

    private void beginCrystalSlamTelegraph(ServerLevel level) {
        this.pendingSlamTelegraphTicks = SLAM_TELEGRAPH_TICKS;
        setSyncedInt(DATA_SLAM_TICKS, SLAM_ANIM_TICKS);
        this.getNavigation().stop();
        level.playSound(null, this.blockPosition(), ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.HOSTILE, 0.98F, 1.15F);
        spawnCrystalSlamWarningRing(level, this.pendingSlamTelegraphTicks);
    }

    private void spawnCrystalSlamWarningRing(ServerLevel level, int remainingTicks) {
        if (!level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            return;
        }
        float prog = 1.0F - Math.clamp((float) remainingTicks / (float) SLAM_TELEGRAPH_TICKS, 0.0F, 1.0F);
        double ringR = CRYSTAL_SLAM_RADIUS * (0.42 + 0.58 * prog);
        for (int i = 0; i < 24; i++) {
            double ang = (Math.PI * 2.0 * i) / 24.0 + prog * 1.4;
            double rx = this.getX() + Math.cos(ang) * ringR;
            double rz = this.getZ() + Math.sin(ang) * ringR;
            level.sendParticles(
                    (i & 1) == 0 ? ROSE_CRYSTAL_DUST : CYAN_VENOM_DUST,
                    rx, this.getY() + 0.25, rz, 1, 0.08, 0.06, 0.08, 0.02
            );
        }
    }

    /** Phase 2: devastating crystal-shard AoE slam with shockwave knockback & close-range snare. */
    private void performCrystalShardSlam(ServerLevel level) {
        level.playSound(null, this.blockPosition(), ModSoundsV2.JUGGERNAUT_SLAM.get(), SoundSource.HOSTILE, 1.04F, 0.84F);
        level.playSound(null, this.blockPosition(), ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.HOSTILE, 1.00F, 0.68F);

        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 64.0)) {
            for (int i = 0; i < 36; i++) {
                double ang = (Math.PI * 2.0 * i) / 36.0;
                double rx = this.getX() + Math.cos(ang) * (CRYSTAL_SLAM_RADIUS * 0.72);
                double rz = this.getZ() + Math.sin(ang) * (CRYSTAL_SLAM_RADIUS * 0.72);
                level.sendParticles(ROSE_CRYSTAL_DUST, rx, this.getY() + 0.55, rz, 3, 0.25, 0.35, 0.25, 0.10);
                level.sendParticles(AMETHYST_SHARD_DUST, rx, this.getY() + 0.90, rz, 2, 0.2, 0.3, 0.2, 0.08);
                level.sendParticles(ParticleTypes.CRIT, rx, this.getY() + 0.85, rz, 2, 0.2, 0.2, 0.2, 0.16);
            }
        }

        AABB area = this.getBoundingBox().inflate(CRYSTAL_SLAM_RADIUS, 3.0, CRYSTAL_SLAM_RADIUS);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, area, this.hostileTargetPredicate)) {
            double dist = Math.sqrt(this.distanceToSqr(victim));
            float dmg = computeFalloffDamage(CRYSTAL_SLAM_DAMAGE, dist, CRYSTAL_SLAM_RADIUS);
            if (dmg <= 0.0F) {
                continue;
            }
            victim.hurtServer(level, this.damageSources().mobAttack(this), dmg);
            ModEffectsV2.applyBlackGooCoating(victim, 140, 0);
            if (dist <= 4.0) {
                ModEffectsV2.applyRubberBound(victim, 55, 0, victim.position());
            }
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double hDist = Math.max(0.4, Math.hypot(dx, dz));
            victim.push(dx / hDist * 1.45, 0.48, dz / hDist * 1.45);
        }
    }

    private boolean isHostileTarget(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        return !(candidate instanceof Player player && player.isCreative());
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        setSyncedInt(DATA_LEAP_BITE_TICKS, LEAP_BITE_ANIM_TICKS);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 120, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 45, 0), this);
            serverLevel.playSound(
                    null,
                    this.blockPosition(),
                    ModSoundsV2.WEAVER_SPIT.get(),
                    SoundSource.HOSTILE,
                    0.86F,
                    0.82F
            );
        }
        return hurt;
    }

    // -------------------------------------------------------------------------
    // Ghost-Free Boss Bar & MC 26.4 ValueInput / ValueOutput Persistence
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
        this.pendingSlamTelegraphTicks = 0;
        this.activeGooZones.clear();
        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            serverLevel.playSound(null, this.blockPosition(), ModSoundsV2.WEAVER_DEATH.get(), SoundSource.HOSTILE, 1.06F, 0.62F);
            serverLevel.playSound(null, this.blockPosition(), ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.HOSTILE, 1.02F, 0.60F);
            serverLevel.sendParticles(ROSE_CRYSTAL_DUST, this.getX(), this.getY() + 1.4, this.getZ(), 64, 1.8, 1.2, 1.8, 0.20);
            serverLevel.sendParticles(AMETHYST_SHARD_DUST, this.getX(), this.getY() + 1.6, this.getZ(), 48, 1.6, 1.2, 1.6, 0.16);
            serverLevel.sendParticles(OBSIDIAN_GOO_DUST, this.getX(), this.getY() + 1.0, this.getZ(), 56, 1.8, 1.0, 1.8, 0.18);
        }
    }

    @Override
    public void remove(Entity.RemovalReason reason) {
        clearBossBar();
        this.activeGooZones.clear();
        super.remove(reason);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt("BroodPhase", this.currentPhase);
        output.putInt("BroodLeapCooldown", Math.max(0, this.leapCooldown));
        output.putInt("BroodGooZoneCooldown", Math.max(0, this.gooZoneCooldown));
        output.putInt("BroodCrystalSlamCooldown", Math.max(0, this.crystalSlamCooldown));
        output.putInt("BroodRegenRoarCooldown", Math.max(0, this.regenRoarCooldown));
        output.putInt("BroodSpecialRecovery", Math.max(0, this.specialRecoveryTicks));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.currentPhase = Math.clamp(input.getIntOr("BroodPhase", 0), 0, 1);
        this.leapCooldown = Math.clamp(input.getIntOr("BroodLeapCooldown", 50), 0, 200);
        this.gooZoneCooldown = Math.clamp(input.getIntOr("BroodGooZoneCooldown", 70), 0, 240);
        this.crystalSlamCooldown = Math.clamp(input.getIntOr("BroodCrystalSlamCooldown", 60), 0, 240);
        this.regenRoarCooldown = Math.clamp(input.getIntOr("BroodRegenRoarCooldown", 260), 0, 400);
        this.specialRecoveryTicks = Math.clamp(input.getIntOr("BroodSpecialRecovery", 0), 0, 120);
        this.pendingSlamTelegraphTicks = 0;

        setSyncedInt(DATA_PHASE, this.currentPhase);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(computeHealthFraction(this.getHealth(), this.getMaxHealth()));
        if (this.hasCustomName()) {
            this.bossEvent.setName(this.getDisplayName());
        }
    }

    // -------------------------------------------------------------------------
    // Persistence, Ambient Particles & ModSoundsV2 Audio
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

    private void spawnAmbientClientParticles() {
        int phase = getPhaseIndex();
        if (this.random.nextInt(phase >= 1 ? 3 : 7) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 2.4;
            double py = this.getY() + 0.8 + this.random.nextDouble() * 1.4;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 2.4;
            this.level().addParticle(
                    phase >= 1 ? ROSE_CRYSTAL_DUST : OBSIDIAN_GOO_DUST,
                    px, py, pz, 0.0, phase >= 1 ? 0.03 : -0.02, 0.0
            );
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.WEAVER_IDLE.get();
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
    protected float getSoundVolume() {
        return 0.85F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.WEAVER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.WEAVER_DEATH.get();
    }

    @Override
    public float getVoicePitch() {
        return 0.68F + (this.random.nextFloat() - 0.5F) * 0.12F;
    }

    private static final class StickyGooZone {
        final double x;
        final double y;
        final double z;
        final AABB area;
        int ticksLeft;

        StickyGooZone(double x, double y, double z, int ticksLeft) {
            this.x = x;
            this.y = y;
            this.z = z;
            this.area = new AABB(
                    x - GOO_ZONE_RADIUS, y - 1.0, z - GOO_ZONE_RADIUS,
                    x + GOO_ZONE_RADIUS, y + 2.2, z + GOO_ZONE_RADIUS
            );
            this.ticksLeft = ticksLeft;
        }
    }
}
