package com.latexcraft.v2.entity.boss;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.LatexV2Contracts.BossPhase;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.entity.cultist.ModMobCultistV2;
import com.latexcraft.v2.entity.goo.ModMobGooV2;
import com.latexcraft.v2.tree.ModLatexTreeV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.List;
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
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;

/**
 * Dimensional Boss: {@code latexcraft:latex_leviathan}.
 *
 * <p>Colossal tentacular horror of glossy black latex, liquid goo, and riveted containment steel
 * featuring a custom purple/obsidian {@link ServerBossEvent} boss bar, 3 escalating combat phases
 * ({@link BossPhase}), sweeping tentacle slams, rubber-bound snare bursts with add summons,
 * Phase-3 dark goo rain + steel shockwaves, and guaranteed drops of {@code 2–4x latex_tree_seeds}
 * and {@code 4–8x processed_latex_orb}.
 */
public class LatexLeviathanEntity extends Monster {

    private static final EntityDataAccessor<Integer> DATA_PHASE =
            SynchedEntityData.defineId(LatexLeviathanEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ATTACK_TIMER =
            SynchedEntityData.defineId(LatexLeviathanEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_ROAR_TIMER =
            SynchedEntityData.defineId(LatexLeviathanEntity.class, EntityDataSerializers.INT);

    public static final int SLAM_ANIM_DURATION_TICKS = 20;
    public static final int ROAR_ANIM_DURATION_TICKS = 30;

    private static final DustParticleOptions OBSIDIAN_GOO_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.55F);
    private static final DustParticleOptions VIOLET_GOO_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_LIQUID_GOO_RGB, 1.45F);
    private static final DustParticleOptions CYAN_CORE_DUST =
            new DustParticleOptions(0x28E2F0, 1.15F);

    private static final int SLAM_RING_POINTS = 20;
    private static final int SHOCKWAVE_RING_POINTS = 24;
    private static final double[] RING_COS_20 = new double[SLAM_RING_POINTS];
    private static final double[] RING_SIN_20 = new double[SLAM_RING_POINTS];
    private static final double[] RING_COS_24 = new double[SHOCKWAVE_RING_POINTS];
    private static final double[] RING_SIN_24 = new double[SHOCKWAVE_RING_POINTS];

    static {
        for (int i = 0; i < SLAM_RING_POINTS; i++) {
            double a = (Math.PI * 2.0 * i) / SLAM_RING_POINTS;
            RING_COS_20[i] = Math.cos(a);
            RING_SIN_20[i] = Math.sin(a);
        }
        for (int i = 0; i < SHOCKWAVE_RING_POINTS; i++) {
            double a = (Math.PI * 2.0 * i) / SHOCKWAVE_RING_POINTS;
            RING_COS_24[i] = Math.cos(a);
            RING_SIN_24[i] = Math.sin(a);
        }
    }

    private final ServerBossEvent bossEvent;
    private final BlockPos.MutableBlockPos addSpawnProbe = new BlockPos.MutableBlockPos();

    private BossPhase currentPhase = BossPhase.PHASE_1_AWAKENED;
    private int slamCooldown = 45;
    private int snareCooldown = 80;
    private int shockwaveCooldown = 90;
    private int gooRainCooldown = 40;
    private int pendingSlamTelegraphTicks = 0;
    private int specialRecoveryTicks = 0;
    private boolean guaranteedLootDropped = false;
    private float lastSyncedBossProgress = -1.0F;
    private BossEvent.BossBarOverlay lastSyncedOverlay = BossEvent.BossBarOverlay.NOTCHED_6;

    public LatexLeviathanEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = LeviathanPhaseMath.EXPERIENCE_REWARD;
        this.bossEvent = new ServerBossEvent(
                Mth.createInsecureUUID(this.random),
                this.getDisplayName(),
                BossEvent.BossBarColor.PURPLE,
                BossEvent.BossBarOverlay.NOTCHED_6
        );
        this.bossEvent.setDarkenScreen(true);
        this.bossEvent.setCreateWorldFog(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, LeviathanPhaseMath.MAX_HEALTH)
                .add(Attributes.ARMOR, LeviathanPhaseMath.ARMOR)
                .add(Attributes.KNOCKBACK_RESISTANCE, LeviathanPhaseMath.KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, LeviathanPhaseMath.ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, LeviathanPhaseMath.MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, LeviathanPhaseMath.FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.5);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PHASE, 0);
        builder.define(DATA_ATTACK_TIMER, 0);
        builder.define(DATA_ROAR_TIMER, 0);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.05, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.75));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 24.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, false));
    }

    /** Called by {@link ModBossLeviathanV2#summonBoss} right after altar awakening. */
    public void onSummonedByAltar(ServerLevel level, @Nullable Player triggerPlayer) {
        setSyncedInt(DATA_ROAR_TIMER, ROAR_ANIM_DURATION_TICKS);
        if (triggerPlayer != null && !triggerPlayer.isCreative() && !triggerPlayer.isSpectator()) {
            this.setTarget(triggerPlayer);
        }
        level.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.06F, 0.88F);
        spawnRoarParticles(level);
    }

    /** Change-guarded {@link SynchedEntityData} write to eliminate redundant network packets. */
    private void setSyncedInt(EntityDataAccessor<Integer> key, int value) {
        if (this.entityData.get(key) != value) {
            this.entityData.set(key, value);
        }
    }

    /** Syncs boss bar progress only when HP fraction changes meaningfully. */
    private void syncBossBarProgress(float hpFrac) {
        if (this.lastSyncedBossProgress < 0.0F || Math.abs(hpFrac - this.lastSyncedBossProgress) > 0.002F) {
            this.lastSyncedBossProgress = hpFrac;
            this.bossEvent.setProgress(hpFrac);
        }
    }

    private void syncBossBarOverlayForPhase(BossPhase phase) {
        BossEvent.BossBarOverlay overlay = switch (phase) {
            case PHASE_1_AWAKENED -> BossEvent.BossBarOverlay.NOTCHED_6;
            case PHASE_2_SURGE -> BossEvent.BossBarOverlay.NOTCHED_10;
            case PHASE_3_ABYSSAL_APEX -> BossEvent.BossBarOverlay.NOTCHED_12;
        };
        if (this.lastSyncedOverlay != overlay) {
            this.lastSyncedOverlay = overlay;
            this.bossEvent.setOverlay(overlay);
        }
    }

    /** Prunes any removed, cross-dimension, or out-of-range players from the boss bar. */
    private void pruneStaleBossBarPlayers(ServerLevel level) {
        if (this.bossEvent.getPlayers().isEmpty()) {
            return;
        }
        List<ServerPlayer> stale = null;
        for (ServerPlayer player : this.bossEvent.getPlayers()) {
            if (player.isRemoved()
                    || player.level() != level
                    || player.distanceToSqr(this) > 192.0 * 192.0) {
                if (stale == null) {
                    stale = new java.util.ArrayList<>(2);
                }
                stale.add(player);
            }
        }
        if (stale != null) {
            for (ServerPlayer player : stale) {
                this.bossEvent.removePlayer(player);
            }
        }
    }

    /** Immediately clears and hides the boss bar so no ghost bar can ever linger. */
    private void clearBossBar() {
        this.lastSyncedBossProgress = 0.0F;
        this.bossEvent.setProgress(0.0F);
        this.bossEvent.setVisible(false);
        this.bossEvent.removeAllPlayers();
    }

    // -------------------------------------------------------------------------
    // Synced state getters for client renderer / model kinematics
    // -------------------------------------------------------------------------

    /** Zero-based boss phase index ({@code 0}, {@code 1}, {@code 2}). */
    public int getPhaseIndex() {
        return Math.clamp(this.entityData.get(DATA_PHASE), 0, 2);
    }

    /** Remaining slam animation ticks ({@code 0..20}). */
    public int getAttackTimerTicks() {
        return Math.max(0, this.entityData.get(DATA_ATTACK_TIMER));
    }

    /** Normalized roar progress in {@code [0..1]} for jaw/head roar animation. */
    public float getRoarProgress(float partialTick) {
        int ticks = this.entityData.get(DATA_ROAR_TIMER);
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        float norm = Math.clamp(remaining / (float) ROAR_ANIM_DURATION_TICKS, 0.0F, 1.0F);
        return Mth.sin(norm * Mth.PI);
    }

    public BossPhase getCurrentPhase() {
        return this.currentPhase;
    }

    // -------------------------------------------------------------------------
    // Tick & 3-Phase Boss AI
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnAmbientBossParticles();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel level) {
        super.customServerAiStep(level);

        // Decrement synced animation timers (change-guarded)
        int atk = this.entityData.get(DATA_ATTACK_TIMER);
        if (atk > 0) {
            setSyncedInt(DATA_ATTACK_TIMER, atk - 1);
        }
        int roar = this.entityData.get(DATA_ROAR_TIMER);
        if (roar > 0) {
            setSyncedInt(DATA_ROAR_TIMER, roar - 1);
            if ((roar % 4) == 0 && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
                spawnRoarTelegraphWave(level, roar);
            }
        }

        // Periodically prune stale/cross-dimension boss bar trackers
        if ((this.tickCount % 20) == 0) {
            pruneStaleBossBarPlayers(level);
        }

        // Update boss bar progress only when HP fraction changes & check phase escalation
        float hpFrac = LeviathanPhaseMath.computeHealthFraction(this.getHealth(), this.getMaxHealth());
        syncBossBarProgress(hpFrac);

        BossPhase targetPhase = LeviathanPhaseMath.phaseForHealth(this.getHealth(), this.getMaxHealth());
        if (LeviathanPhaseMath.didPhaseEscalate(this.currentPhase, targetPhase)) {
            onPhaseEscalate(level, targetPhase);
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive()) {
            this.pendingSlamTelegraphTicks = 0;
            return;
        }

        if (this.specialRecoveryTicks > 0) {
            this.specialRecoveryTicks--;
        }

        // Active roar telegraph counting down into AoE sweeping tentacle slam
        if (this.pendingSlamTelegraphTicks > 0) {
            this.pendingSlamTelegraphTicks--;
            if ((this.pendingSlamTelegraphTicks % 3) == 0) {
                spawnSlamWarningRing(level, this.pendingSlamTelegraphTicks);
            }
            if (this.pendingSlamTelegraphTicks == 0) {
                performTentacleSlam(level);
                this.slamCooldown = LeviathanPhaseMath.slamCooldownTicks(this.currentPhase);
                this.specialRecoveryTicks = LeviathanPhaseMath.GLOBAL_SPECIAL_RECOVERY_TICKS;
            }
            return;
        }

        double distSq = this.distanceToSqr(target);

        // Phase 1+ : Telegraphed Roar -> Sweeping Tentacle Slam
        if (this.slamCooldown > 0) {
            this.slamCooldown--;
        } else if (this.specialRecoveryTicks <= 0
                && distSq <= sq(LeviathanPhaseMath.slamRadius(this.currentPhase) + 2.5)) {
            beginTentacleSlamTelegraph(level);
            return;
        }

        // Phase 2+ : Rubber-Bound Snare Burst + Add Summons (spaced by anti-stunlock recovery)
        int snareCdBase = LeviathanPhaseMath.snareBurstCooldownTicks(this.currentPhase);
        if (snareCdBase > 0) {
            if (this.snareCooldown > 0) {
                this.snareCooldown--;
            } else if (this.specialRecoveryTicks <= 0
                    && distSq <= sq(LeviathanPhaseMath.snareBurstRadius(this.currentPhase) + 4.0)) {
                performSnareBurstAndSummon(level);
                this.snareCooldown = snareCdBase;
                this.specialRecoveryTicks = LeviathanPhaseMath.POST_SNARE_RECOVERY_TICKS;
                return;
            }
        }

        // Phase 3 : Dark Goo Rain + Steel Shockwave Pulses
        if (this.currentPhase == BossPhase.PHASE_3_ABYSSAL_APEX) {
            if (this.gooRainCooldown > 0) {
                this.gooRainCooldown--;
            } else {
                performDarkGooRain(level);
                this.gooRainCooldown = LeviathanPhaseMath.gooRainIntervalTicks(this.currentPhase);
            }

            if (this.shockwaveCooldown > 0) {
                this.shockwaveCooldown--;
            } else if (this.specialRecoveryTicks <= 0
                    && distSq <= sq(LeviathanPhaseMath.shockwaveRadius(this.currentPhase) + 2.0)) {
                performSteelShockwave(level);
                this.shockwaveCooldown = LeviathanPhaseMath.shockwaveCooldownTicks(this.currentPhase);
                this.specialRecoveryTicks = LeviathanPhaseMath.POST_SHOCKWAVE_RECOVERY_TICKS;
            }
        }
    }

    /** Telegraphs an incoming AoE tentacle slam with a cobra roar & ground warning ring. */
    private void beginTentacleSlamTelegraph(ServerLevel level) {
        this.pendingSlamTelegraphTicks = LeviathanPhaseMath.SLAM_TELEGRAPH_TICKS;
        setSyncedInt(DATA_ROAR_TIMER, LeviathanPhaseMath.SLAM_TELEGRAPH_TICKS);
        this.getNavigation().stop();
        level.playSound(
                null,
                this.blockPosition(),
                ModSoundsV2.LEVIATHAN_ROAR.get(),
                SoundSource.HOSTILE,
                0.99F,
                1.12F);
        spawnSlamWarningRing(level, this.pendingSlamTelegraphTicks);
    }

    private void spawnSlamWarningRing(ServerLevel level, int remainingTicks) {
        if (!level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            return;
        }
        double radius = LeviathanPhaseMath.slamRadius(this.currentPhase);
        float progress = 1.0F - Math.clamp(
                (float) remainingTicks / (float) LeviathanPhaseMath.SLAM_TELEGRAPH_TICKS, 0.0F, 1.0F);
        double ringR = radius * (0.45 + 0.55 * progress);
        double rotCos = Math.cos(progress);
        double rotSin = Math.sin(progress);
        for (int i = 0; i < SLAM_RING_POINTS; i++) {
            double baseC = RING_COS_20[i];
            double baseS = RING_SIN_20[i];
            double rx = this.getX() + (baseC * rotCos - baseS * rotSin) * ringR;
            double rz = this.getZ() + (baseS * rotCos + baseC * rotSin) * ringR;
            level.sendParticles(
                    (i & 1) == 0 ? VIOLET_GOO_DUST : CYAN_CORE_DUST,
                    rx, this.getY() + 0.2, rz, 1, 0.1, 0.08, 0.1, 0.02);
        }
    }

    private void onPhaseEscalate(ServerLevel level, BossPhase nextPhase) {
        this.currentPhase = nextPhase;
        this.pendingSlamTelegraphTicks = 0;
        this.specialRecoveryTicks = LeviathanPhaseMath.POST_PHASE_SHIFT_RECOVERY_TICKS;
        setSyncedInt(DATA_PHASE, nextPhase.index() - 1);
        setSyncedInt(DATA_ROAR_TIMER, ROAR_ANIM_DURATION_TICKS);

        // Step up notched overlay on the purple/obsidian boss bar
        syncBossBarOverlayForPhase(nextPhase);

        level.playSound(
                null,
                this.blockPosition(),
                ModSoundsV2.LEVIATHAN_ROAR.get(),
                SoundSource.HOSTILE,
                1.13F,
                nextPhase == BossPhase.PHASE_3_ABYSSAL_APEX ? 0.78F : 0.90F
        );
        spawnRoarParticles(level);

        if (nextPhase == BossPhase.PHASE_2_SURGE) {
            performSnareBurstAndSummon(level);
            this.snareCooldown = LeviathanPhaseMath.snareBurstCooldownTicks(nextPhase);
        } else if (nextPhase == BossPhase.PHASE_3_ABYSSAL_APEX) {
            performSteelShockwave(level);
            summonAdds(level);
            this.shockwaveCooldown = LeviathanPhaseMath.shockwaveCooldownTicks(nextPhase);
            this.slamCooldown = Math.min(this.slamCooldown, 20);
        }
    }

    /** Phase 1/2/3 sweeping tentacle slam with radial goo splash & knockback. */
    private void performTentacleSlam(ServerLevel level) {
        setSyncedInt(DATA_ATTACK_TIMER, SLAM_ANIM_DURATION_TICKS);
        level.playSound(
                null,
                this.blockPosition(),
                ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(),
                SoundSource.HOSTILE,
                1.02F,
                0.85F + this.random.nextFloat() * 0.2F
        );

        double radius = LeviathanPhaseMath.slamRadius(this.currentPhase);
        float baseDamage = LeviathanPhaseMath.slamDamage(this.currentPhase);
        double kb = LeviathanPhaseMath.slamKnockback(this.currentPhase);

        // Radial glossy goo & obsidian splash ring (20 precomputed trig pts, count bumped for equal visual density & -29% packets)
        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            double ringR = radius * 0.72;
            for (int i = 0; i < SLAM_RING_POINTS; i++) {
                double rx = this.getX() + RING_COS_20[i] * ringR;
                double rz = this.getZ() + RING_SIN_20[i] * ringR;
                level.sendParticles(OBSIDIAN_GOO_DUST, rx, this.getY() + 0.45, rz, 4, 0.25, 0.25, 0.25, 0.08);
                level.sendParticles(VIOLET_GOO_DUST, rx, this.getY() + 0.75, rz, 3, 0.2, 0.2, 0.2, 0.06);
            }
        }

        AABB box = this.getBoundingBox().inflate(radius, 2.5, radius);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, box)) {
            if (!isHostileTarget(victim)) {
                continue;
            }
            double dist = Math.sqrt(this.distanceToSqr(victim));
            float dmg = LeviathanPhaseMath.falloffDamage(baseDamage, dist, radius);
            if (dmg <= 0.0F) {
                continue;
            }
            victim.hurtServer(level, this.damageSources().mobAttack(this), dmg);
            ModEffectsV2.applyBlackGooCoating(victim, 140, 0);

            Vec3 away = victim.position().subtract(this.position());
            double hDist = Math.max(0.4, away.horizontalDistance());
            victim.push(away.x / hDist * kb, 0.42, away.z / hDist * kb);
        }
    }

    /** Phase 2/3 rubber-bound snare burst + add reinforcements (stalkers/cultists). */
    private void performSnareBurstAndSummon(ServerLevel level) {
        setSyncedInt(DATA_ROAR_TIMER, 22);
        level.playSound(null, this.blockPosition(), ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.02F, 1.02F);

        double radius = LeviathanPhaseMath.snareBurstRadius(this.currentPhase);
        int boundTicks = LeviathanPhaseMath.snareBoundDurationTicks(this.currentPhase);
        AABB box = this.getBoundingBox().inflate(radius, 3.5, radius);
        boolean emitParticles = level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0);

        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, box)) {
            if (!isHostileTarget(victim)) {
                continue;
            }
            ModEffectsV2.applyRubberBound(victim, boundTicks, 0, victim.position());
            ModEffectsV2.applyBlackGooCoating(victim, 180, 0);
            if (emitParticles) {
                level.sendParticles(
                        VIOLET_GOO_DUST,
                        victim.getX(),
                        victim.getY() + victim.getBbHeight() * 0.5,
                        victim.getZ(),
                        14,
                        0.45,
                        0.45,
                        0.45,
                        0.06
                );
            }
        }

        summonAdds(level);
    }

    /** Summons up to the phase cap of {@code goo_slime_stalker} / {@code latex_cultist} adds. */
    private void summonAdds(ServerLevel level) {
        int aliveAdds = countNearbyAdds(level);
        int toSpawn = LeviathanPhaseMath.addsToSummon(this.currentPhase, aliveAdds);
        if (toSpawn <= 0) {
            return;
        }

        EntityType<?> cultistType = ModMobCultistV2.LATEX_CULTIST.isBound()
                ? ModMobCultistV2.LATEX_CULTIST.get()
                : null;
        EntityType<?> stalkerType = ModMobGooV2.GOO_SLIME_STALKER.get();

        for (int i = 0; i < toSpawn; i++) {
            double baseAngle = this.random.nextDouble() * Math.PI * 2.0;
            double sx = 0.0;
            double sy = this.getY() + 0.5;
            double sz = 0.0;
            boolean foundOpenSpot = false;
            int probeY = Mth.floor(sy);

            for (int attempt = 0; attempt < 6; attempt++) {
                double angle = baseAngle + attempt * (Math.PI / 3.0);
                double candX = this.getX() + Math.cos(angle) * LeviathanPhaseMath.ADD_SPAWN_RING_RADIUS;
                double candZ = this.getZ() + Math.sin(angle) * LeviathanPhaseMath.ADD_SPAWN_RING_RADIUS;
                int bx = Mth.floor(candX);
                int bz = Mth.floor(candZ);
                this.addSpawnProbe.set(bx, probeY, bz);
                if (level.isOutsideBuildHeight(this.addSpawnProbe)
                        || !level.getWorldBorder().isWithinBounds(this.addSpawnProbe)
                        || !level.isLoaded(this.addSpawnProbe)) {
                    continue;
                }
                BlockState feetState = level.getBlockState(this.addSpawnProbe);
                if (feetState.isSuffocating(level, this.addSpawnProbe)
                        || !feetState.getCollisionShape(level, this.addSpawnProbe).isEmpty()) {
                    continue;
                }
                this.addSpawnProbe.set(bx, probeY + 1, bz);
                if (level.isOutsideBuildHeight(this.addSpawnProbe) || !level.isLoaded(this.addSpawnProbe)) {
                    continue;
                }
                BlockState headState = level.getBlockState(this.addSpawnProbe);
                if (headState.isSuffocating(level, this.addSpawnProbe)
                        || !headState.getCollisionShape(level, this.addSpawnProbe).isEmpty()) {
                    continue;
                }
                this.addSpawnProbe.set(bx, probeY, bz);
                sx = candX;
                sz = candZ;
                foundOpenSpot = true;
                break;
            }
            if (!foundOpenSpot) {
                continue;
            }

            boolean spawnCultist = (i % 2 == 1) && cultistType != null;
            EntityType<?> chosenType = spawnCultist ? cultistType : stalkerType;
            Entity add = chosenType.create(level, EntitySpawnReason.REINFORCEMENT);
            if (add == null) {
                continue;
            }
            add.setPos(sx, sy, sz);
            if (add instanceof Mob mobAdd) {
                mobAdd.finalizeSpawn(
                        level,
                        level.getCurrentDifficultyAt(this.addSpawnProbe),
                        EntitySpawnReason.REINFORCEMENT,
                        null
                );
                if (this.getTarget() != null) {
                    mobAdd.setTarget(this.getTarget());
                }
            }
            if (level.addFreshEntity(add)
                    && level.hasNearbyAlivePlayer(sx, sy, sz, 72.0)) {
                level.sendParticles(ParticleTypes.PORTAL, sx, sy + 0.8, sz, 20, 0.4, 0.6, 0.4, 0.12);
                level.sendParticles(OBSIDIAN_GOO_DUST, sx, sy + 0.5, sz, 10, 0.35, 0.35, 0.35, 0.05);
            }
        }
    }

    private int countNearbyAdds(ServerLevel level) {
        AABB search = this.getBoundingBox().inflate(LeviathanPhaseMath.ADD_CHECK_RADIUS);
        EntityType<?> stalkerType = ModMobGooV2.GOO_SLIME_STALKER.isBound()
                ? ModMobGooV2.GOO_SLIME_STALKER.get()
                : null;
        EntityType<?> cultistType = ModMobCultistV2.LATEX_CULTIST.isBound()
                ? ModMobCultistV2.LATEX_CULTIST.get()
                : null;
        List<Monster> nearby = level.getEntitiesOfClass(Monster.class, search, m -> {
            if (m == this || !m.isAlive()) {
                return false;
            }
            EntityType<?> type = m.getType();
            return type == stalkerType || type == cultistType;
        });
        return nearby.size();
    }

    /** Phase 3 dark goo rain over the arena. */
    private void performDarkGooRain(ServerLevel level) {
        double radius = LeviathanPhaseMath.gooRainRadius(this.currentPhase);
        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            for (int i = 0; i < 16; i++) {
                double rx = this.getX() + (this.random.nextDouble() - 0.5) * 2.0 * radius;
                double rz = this.getZ() + (this.random.nextDouble() - 0.5) * 2.0 * radius;
                double ry = this.getY() + 4.5 + this.random.nextDouble() * 3.0;
                level.sendParticles(OBSIDIAN_GOO_DUST, rx, ry, rz, 3, 0.20, 0.4, 0.20, 0.02);
                level.sendParticles(ParticleTypes.FALLING_OBSIDIAN_TEAR, rx, ry, rz, 2, 0.15, 0.1, 0.15, 0.0);
            }
        }

        AABB box = this.getBoundingBox().inflate(radius, 5.0, radius);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, box)) {
            if (!isHostileTarget(victim)) {
                continue;
            }
            victim.hurtServer(level, this.damageSources().magic(), 3.0F);
            ModEffectsV2.applyBlackGooCoating(victim, 100, 0);
            victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 40, 0), this);
        }
    }

    /** Phase 3 steel shockwave pulse radiating from the boss's containment hoops. */
    private void performSteelShockwave(ServerLevel level) {
        setSyncedInt(DATA_ATTACK_TIMER, SLAM_ANIM_DURATION_TICKS);
        level.playSound(
                null,
                this.blockPosition(),
                ModSoundsV2.GRATE_CLANK.get(),
                SoundSource.HOSTILE,
                0.94F,
                0.48F
        );
        level.playSound(
                null,
                this.blockPosition(),
                ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(),
                SoundSource.HOSTILE,
                1.02F,
                0.72F
        );

        double radius = LeviathanPhaseMath.shockwaveRadius(this.currentPhase);
        float baseDamage = LeviathanPhaseMath.shockwaveDamage(this.currentPhase);

        if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            double ringR = radius * 0.65;
            for (int i = 0; i < SHOCKWAVE_RING_POINTS; i++) {
                double rx = this.getX() + RING_COS_24[i] * ringR;
                double rz = this.getZ() + RING_SIN_24[i] * ringR;
                level.sendParticles(ParticleTypes.CRIT, rx, this.getY() + 1.0, rz, 3, 0.15, 0.15, 0.15, 0.18);
                level.sendParticles(CYAN_CORE_DUST, rx, this.getY() + 1.2, rz, 3, 0.15, 0.2, 0.15, 0.08);
            }
        }

        AABB box = this.getBoundingBox().inflate(radius, 3.0, radius);
        for (LivingEntity victim : level.getEntitiesOfClass(LivingEntity.class, box)) {
            if (!isHostileTarget(victim)) {
                continue;
            }
            double dist = Math.sqrt(this.distanceToSqr(victim));
            float dmg = LeviathanPhaseMath.falloffDamage(baseDamage, dist, radius);
            if (dmg <= 0.0F) {
                continue;
            }
            victim.hurtServer(level, this.damageSources().mobAttack(this), dmg);
            Vec3 away = victim.position().subtract(this.position());
            double hDist = Math.max(0.4, away.horizontalDistance());
            victim.push(away.x / hDist * 1.85, 0.55, away.z / hDist * 1.85);
        }
    }

    private boolean isHostileTarget(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        if (candidate instanceof Player player && player.isCreative()) {
            return false;
        }
        EntityType<?> type = candidate.getType();
        return !(ModMobGooV2.GOO_SLIME_STALKER.isBound() && type == ModMobGooV2.GOO_SLIME_STALKER.get())
                && !(ModMobCultistV2.LATEX_CULTIST.isBound() && type == ModMobCultistV2.LATEX_CULTIST.get());
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        setSyncedInt(DATA_ATTACK_TIMER, SLAM_ANIM_DURATION_TICKS);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 160, 0);
            serverLevel.playSound(
                    null,
                    this.blockPosition(),
                    ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(),
                    SoundSource.HOSTILE,
                    0.88F,
                    0.95F
            );
        }
        return hurt;
    }

    // -------------------------------------------------------------------------
    // Death Explosion & Guaranteed Boss Drops (latex_tree_seeds + processed_latex_orb)
    // -------------------------------------------------------------------------

    @Override
    public void die(DamageSource damageSource) {
        super.die(damageSource);
        this.pendingSlamTelegraphTicks = 0;
        if (this.level() instanceof ServerLevel serverLevel) {
            clearBossBar();
            serverLevel.playSound(
                    null,
                    this.blockPosition(),
                    ModSoundsV2.LEVIATHAN_ROAR.get(),
                    SoundSource.HOSTILE,
                    1.15F,
                    0.68F
            );
            spawnDeathExplosionParticles(serverLevel);
        }
    }

    @Override
    public void remove(Entity.RemovalReason reason) {
        clearBossBar();
        super.remove(reason);
    }

    @Override
    protected void dropCustomDeathLoot(ServerLevel level, DamageSource damageSource, boolean recentlyHit) {
        super.dropCustomDeathLoot(level, damageSource, recentlyHit);
        if (this.guaranteedLootDropped) {
            return;
        }
        this.guaranteedLootDropped = true;

        int seedCount = LeviathanPhaseMath.computeSeedDropCount(this.random.nextDouble());
        int orbCount = LeviathanPhaseMath.computeOrbDropCount(this.random.nextDouble());

        this.spawnAtLocation(level, new ItemStack(ModLatexTreeV2.LATEX_TREE_SEEDS.get(), seedCount), 1.0F);
        this.spawnAtLocation(level, new ItemStack(ModLatexTreeV2.PROCESSED_LATEX_ORB.get(), orbCount), 1.0F);
    }

    // -------------------------------------------------------------------------
    // Boss Bar & Persistence (MC 26.4 ValueInput / ValueOutput)
    // -------------------------------------------------------------------------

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
        output.putInt("BossPhaseIndex", this.currentPhase.index());
        output.putInt("BossSlamCooldown", Math.max(0, this.slamCooldown));
        output.putInt("BossSnareCooldown", Math.max(0, this.snareCooldown));
        output.putInt("BossShockwaveCooldown", Math.max(0, this.shockwaveCooldown));
        output.putInt("BossSpecialRecovery", Math.max(0, this.specialRecoveryTicks));
        output.putInt("BossGuaranteedLootDropped", this.guaranteedLootDropped ? 1 : 0);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        int savedIdx = input.getIntOr("BossPhaseIndex", 1);
        this.currentPhase = switch (savedIdx) {
            case 2 -> BossPhase.PHASE_2_SURGE;
            case 3 -> BossPhase.PHASE_3_ABYSSAL_APEX;
            default -> BossPhase.PHASE_1_AWAKENED;
        };
        this.slamCooldown = Math.clamp(input.getIntOr("BossSlamCooldown", 45), 0, 200);
        this.snareCooldown = Math.clamp(input.getIntOr("BossSnareCooldown", 80), 0, 240);
        this.shockwaveCooldown = Math.clamp(input.getIntOr("BossShockwaveCooldown", 90), 0, 240);
        this.specialRecoveryTicks = Math.clamp(input.getIntOr("BossSpecialRecovery", 0), 0, 100);
        this.guaranteedLootDropped = input.getIntOr("BossGuaranteedLootDropped", 0) != 0;
        this.pendingSlamTelegraphTicks = 0;

        setSyncedInt(DATA_PHASE, this.currentPhase.index() - 1);
        syncBossBarOverlayForPhase(this.currentPhase);
        this.lastSyncedBossProgress = -1.0F;
        syncBossBarProgress(LeviathanPhaseMath.computeHealthFraction(this.getHealth(), this.getMaxHealth()));
        if (this.hasCustomName()) {
            this.bossEvent.setName(this.getDisplayName());
        }
    }

    // -------------------------------------------------------------------------
    // Boss Immunities, Particles & Sounds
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

    private void spawnAmbientBossParticles() {
        int phaseIdx = getPhaseIndex();
        if (this.random.nextInt(Math.max(1, 4 - phaseIdx)) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 2.6;
            double py = this.getY() + 0.6 + this.random.nextDouble() * 3.0;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 2.6;
            this.level().addParticle(OBSIDIAN_GOO_DUST, px, py, pz, 0.0, -0.04, 0.0);
        }
        if (phaseIdx >= 1 && this.random.nextInt(4) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 1.8;
            double py = this.getY() + 1.8 + this.random.nextDouble() * 1.2;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 1.8;
            this.level().addParticle(phaseIdx == 2 ? CYAN_CORE_DUST : VIOLET_GOO_DUST, px, py, pz, 0.0, 0.03, 0.0);
        }
    }

    private void spawnRoarParticles(ServerLevel level) {
        double cx = this.getX();
        double cy = this.getY() + 2.4;
        double cz = this.getZ();
        level.sendParticles(VIOLET_GOO_DUST, cx, cy, cz, 36, 1.4, 1.2, 1.4, 0.12);
        level.sendParticles(OBSIDIAN_GOO_DUST, cx, cy - 0.6, cz, 28, 1.6, 1.0, 1.6, 0.1);
        level.sendParticles(ParticleTypes.PORTAL, cx, cy, cz, 42, 1.5, 1.5, 1.5, 0.35);
    }

    private void spawnDeathExplosionParticles(ServerLevel level) {
        if (!level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 72.0)) {
            return;
        }
        double cx = this.getX();
        double cy = this.getY() + 2.0;
        double cz = this.getZ();
        level.sendParticles(OBSIDIAN_GOO_DUST, cx, cy, cz, 80, 2.2, 1.8, 2.2, 0.22);
        level.sendParticles(VIOLET_GOO_DUST, cx, cy, cz, 64, 2.0, 1.6, 2.0, 0.18);
        level.sendParticles(CYAN_CORE_DUST, cx, cy + 0.5, cz, 40, 1.6, 1.4, 1.6, 0.16);
        level.sendParticles(ParticleTypes.EXPLOSION_EMITTER, cx, cy, cz, 3, 1.0, 1.0, 1.0, 0.0);
        level.sendParticles(ParticleTypes.PORTAL, cx, cy, cz, 72, 2.4, 2.0, 2.4, 0.45);
    }

    private void spawnRoarTelegraphWave(ServerLevel level, int remainingTicks) {
        float frac = Math.clamp(1.0F - ((float) remainingTicks / (float) ROAR_ANIM_DURATION_TICKS), 0.0F, 1.0F);
        double radius = 1.6 + frac * 4.5;
        for (int i = 0; i < 16; i++) {
            double angle = (Math.PI * 2.0 * i) / 16.0;
            double rx = this.getX() + Math.cos(angle) * radius;
            double rz = this.getZ() + Math.sin(angle) * radius;
            level.sendParticles(
                    (i & 1) == 0 ? VIOLET_GOO_DUST : CYAN_CORE_DUST,
                    rx, this.getY() + 2.4, rz, 1, 0.12, 0.12, 0.12, 0.04);
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.LEVIATHAN_ROAR.get();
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
        return ModSoundsV2.JUGGERNAUT_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.LEVIATHAN_ROAR.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(), 0.45F, 0.65F);
    }

    private static double sq(double v) {
        return v * v;
    }
}
