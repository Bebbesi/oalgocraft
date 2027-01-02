package com.latexcraft.v3.mob.cavern;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Cavern Echo Stalker ({@code latexcraft:v3_cavern_echo_stalker}): lanky, eyeless obsidian-latex
 * subterranean predator with glowing bioluminescent ribs ({@code 42 HP}) that hunts deep
 * {@code v3_cave_*} caverns by acoustic vibration and movement detection.
 *
 * <p>Signature mechanics:
 * <ul>
 *   <li><b>Blind Motion Hunting:</b> Stationary crouching players can slip past at {@code > 3.5}
 *       blocks, while walking ({@code <= 14} blocks) and sprinting ({@code <= 22} blocks) spike
 *       its ribcage sonar resonance and trigger an immediate lock-on.</li>
 *   <li><b>Lunging Sickle Slash:</b> Telegraphed mid-range coil followed by a high-velocity lunge
 *       slash applying brief {@link MobEffects#DARKNESS} and black-goo coating.</li>
 * </ul>
 *
 * <p>100% dedicated-server safe, zero-GC hot path, and {@link LatexSoundThrottle}-guarded audio.
 */
public final class CavernEchoStalkerEntity extends Monster {

    public static final String ENTITY_ID = CavernMobsIdsV3.CAVERN_ECHO_STALKER;

    public static final double MAX_HEALTH = 42.0;
    public static final double ARMOR = 4.0;
    public static final double MOVEMENT_SPEED = 0.34;
    public static final double ATTACK_DAMAGE = 8.0;
    public static final double FOLLOW_RANGE = 28.0;
    public static final double KNOCKBACK_RESISTANCE = 0.25;

    public static final double SPRINT_DETECT_RANGE = 22.0;
    public static final double WALK_DETECT_RANGE = 14.0;
    public static final double STEALTH_TOUCH_RANGE = 3.5;
    public static final double MOVEMENT_SPEED_THRESHOLD_SQ = 0.000625; // ~0.025 blocks/tick

    public static final int LUNGE_WINDUP_TICKS = 12;
    public static final int LUNGE_DURATION_TICKS = 14;
    public static final int LUNGE_COOLDOWN_TICKS = 75;
    public static final int SLASH_ANIM_TICKS = 11;
    public static final int HIT_COATING_TICKS = 120;
    public static final int HIT_DARKNESS_TICKS = 50;

    private static final byte EVENT_SLASH = 4;
    private static final byte EVENT_LUNGE = 60;
    private static final String TAG_LUNGE_COOLDOWN = "LungeCooldown";
    private static final String TAG_ALERT_DECAY = "AlertDecay";

    private static final DustParticleOptions SONAR_CYAN_DUST = new DustParticleOptions(0x4EE8DC, 0.85F);
    private static final DustParticleOptions RIB_VIOLET_DUST = new DustParticleOptions(0x9A58E8, 0.72F);

    private static final EntityDataAccessor<Float> DATA_ALERT_LEVEL =
            SynchedEntityData.defineId(CavernEchoStalkerEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_ECHO_PULSING =
            SynchedEntityData.defineId(CavernEchoStalkerEntity.class, EntityDataSerializers.BOOLEAN);

    private int lungeCooldownTicks;
    private int lungeAnimTicks;
    private int slashAnimTicks;
    private int alertHoldTicks;
    private int lastBurstTick = -10;

    public CavernEchoStalkerEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 11;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.STEP_HEIGHT, 1.0);
    }

    /** Deep cavern spawn rule enforcing non-Peaceful, altitude {@code -58..48}, and 3-block headroom. */
    public static boolean checkEchoStalkerSpawnRules(
            EntityType<CavernEchoStalkerEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        return ModCavernMobsV3.checkDeepCavernSpawnRules(entityType, level, spawnReason, pos, random, 3);
    }

    /**
     * Pure-Java movement detection radius helper (unit-testable without a world):
     * returns the effective acoustic detection radius in blocks for a player's current motion state.
     */
    public static double computeAcousticDetectRange(boolean sprinting, boolean crouching, double horizontalSpeedSq) {
        if (sprinting) {
            return SPRINT_DETECT_RANGE;
        }
        boolean moving = horizontalSpeedSq >= MOVEMENT_SPEED_THRESHOLD_SQ;
        if (crouching && !moving) {
            return STEALTH_TOUCH_RANGE;
        }
        if (crouching) {
            return 6.0;
        }
        return moving ? WALK_DETECT_RANGE : 5.5;
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_ALERT_LEVEL, 0.0F);
        builder.define(DATA_ECHO_PULSING, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new EchoLungingSlashGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.24, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new EchoMotionTargetGoal(this));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public float getAlertLevel() {
        return Math.clamp(this.entityData.get(DATA_ALERT_LEVEL), 0.0F, 1.0F);
    }

    private void setAlertLevel(float value) {
        float clamped = Math.clamp(value, 0.0F, 1.0F);
        float quantized = clamped <= 0.01F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 5.0F) * 0.2F);
        if (Math.abs(this.entityData.get(DATA_ALERT_LEVEL) - quantized) >= 0.01F) {
            this.entityData.set(DATA_ALERT_LEVEL, quantized);
        }
    }

    public boolean isEchoPulsing() {
        return this.entityData.get(DATA_ECHO_PULSING);
    }

    private void setEchoPulsing(boolean pulsing) {
        if (this.entityData.get(DATA_ECHO_PULSING) != pulsing) {
            this.entityData.set(DATA_ECHO_PULSING, pulsing);
        }
    }

    public float getLungeProgress(float partialTick) {
        if (this.lungeAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.lungeAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) LUNGE_DURATION_TICKS), 0.0F, 1.0F);
    }

    public float getSlashProgress(float partialTick) {
        if (this.slashAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.slashAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SLASH_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_SLASH) {
            this.slashAnimTicks = SLASH_ANIM_TICKS;
        } else if (id == EVENT_LUNGE) {
            this.lungeAnimTicks = LUNGE_DURATION_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt) {
            this.alertHoldTicks = 120;
            this.setAlertLevel(1.0F);
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.lungeAnimTicks > 0) {
            this.lungeAnimTicks--;
        }
        if (this.slashAnimTicks > 0) {
            this.slashAnimTicks--;
        }
        if (this.level().isClientSide()) {
            spawnClientAmbientParticles();
            return;
        }
        if (this.lungeCooldownTicks > 0) {
            this.lungeCooldownTicks--;
        }
        if (this.alertHoldTicks > 0) {
            this.alertHoldTicks--;
        }
        if ((this.tickCount % 6) == 0) {
            LivingEntity target = this.getTarget();
            if (target != null && target.isAlive()) {
                this.setAlertLevel(1.0F);
                this.setEchoPulsing((this.tickCount % 24) < 8);
            } else if (this.alertHoldTicks > 0) {
                this.setAlertLevel(Math.min(1.0F, this.alertHoldTicks / 100.0F));
                this.setEchoPulsing((this.tickCount % 30) < 6);
            } else {
                this.setAlertLevel(0.0F);
                this.setEchoPulsing(false);
            }
        }
    }

    private void spawnClientAmbientParticles() {
        int interval = isEchoPulsing() ? 4 : 14;
        if ((this.tickCount % interval) != 0) {
            return;
        }
        double ang = this.tickCount * 0.42;
        double r = isEchoPulsing() ? 0.58 : 0.34;
        this.level().addParticle(
                ((this.tickCount / interval) & 1) == 0 ? SONAR_CYAN_DUST : RIB_VIOLET_DUST,
                this.getX() + Math.cos(ang) * r,
                this.getY() + 1.15 + this.random.nextDouble() * 0.45,
                this.getZ() + Math.sin(ang) * r,
                0.0, 0.015, 0.0
        );
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return super.causeFallDamage(Math.max(0.0, fallDistance - 4.0), damageMultiplier * 0.5F, source);
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.slashAnimTicks = SLASH_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_SLASH);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.DARKNESS, HIT_DARKNESS_TICKS, 0), this);
            emitCappedSonarBurst(serverLevel, living.getX(), living.getY() + living.getBbHeight() * 0.5, living.getZ(), 8);
        }
        return hurt;
    }

    private void executeLungingSlash(ServerLevel serverLevel, LivingEntity target) {
        this.lungeAnimTicks = LUNGE_DURATION_TICKS;
        this.slashAnimTicks = SLASH_ANIM_TICKS;
        this.lungeCooldownTicks = LUNGE_COOLDOWN_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_LUNGE);
        serverLevel.broadcastEntityEvent(this, EVENT_SLASH);
        this.playSound(ModCavernMobsV3.SOUND_ECHO_STALKER_LUNGE.get(), 0.72F, 0.94F + this.random.nextFloat() * 0.14F);

        double dx = target.getX() - this.getX();
        double dz = target.getZ() - this.getZ();
        double horiz = Math.max(0.001, Math.hypot(dx, dz));
        double speed = Math.clamp(0.76 + horiz * 0.025, 0.76, 0.98);
        double dy = Math.clamp(0.32 + (target.getY() - this.getY()) * 0.07, 0.28, 0.52);
        this.setDeltaMovement((dx / horiz) * speed, dy, (dz / horiz) * speed);
        this.needsSync = true;

        if (this.distanceToSqr(target) <= 22.0) {
            float dmg = (float) (ATTACK_DAMAGE * 1.25);
            if (target.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg)) {
                ModEffectsV2.applyBlackGooCoating(target, HIT_COATING_TICKS, 0);
                target.addEffect(new MobEffectInstance(MobEffects.DARKNESS, HIT_DARKNESS_TICKS, 0), this);
                target.push((dx / horiz) * 0.45, 0.18, (dz / horiz) * 0.45);
            }
        }
        emitCappedSonarBurst(serverLevel, this.getX(), this.getY() + 1.25, this.getZ(), 10);
    }

    private void emitCappedSonarBurst(ServerLevel serverLevel, double cx, double cy, double cz, int total) {
        if (this.tickCount - this.lastBurstTick < 4
                || !serverLevel.hasNearbyAlivePlayer(cx, cy, cz, 48.0)) {
            return;
        }
        this.lastBurstTick = this.tickCount;
        int capped = Math.clamp(total, 2, 12);
        int cyanCount = (capped + 1) / 2;
        int violetCount = capped - cyanCount;
        serverLevel.sendParticles(SONAR_CYAN_DUST, cx, cy, cz, cyanCount, 0.42, 0.28, 0.42, 0.06);
        serverLevel.sendParticles(RIB_VIOLET_DUST, cx, cy, cz, violetCount, 0.36, 0.24, 0.36, 0.05);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_LUNGE_COOLDOWN, this.lungeCooldownTicks);
        output.putInt(TAG_ALERT_DECAY, this.alertHoldTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.lungeCooldownTicks = Math.clamp(input.getIntOr(TAG_LUNGE_COOLDOWN, 0), 0, LUNGE_COOLDOWN_TICKS * 2);
        this.alertHoldTicks = Math.clamp(input.getIntOr(TAG_ALERT_DECAY, 0), 0, 200);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModCavernMobsV3.SOUND_ECHO_STALKER_IDLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 300;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.62F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModCavernMobsV3.SOUND_ECHO_STALKER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModCavernMobsV3.SOUND_ECHO_STALKER_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSounds.LATEX_SQUEAK.get(), 0.24F, 1.24F + this.random.nextFloat() * 0.18F);
    }

    /**
     * Blind acoustic target acquisition: detects moving/sprinting/jumping players by vibration
     * while allowing motionless crouching players beyond 3.5 blocks to evade lock-on.
     */
    private static final class EchoMotionTargetGoal extends Goal {
        private final CavernEchoStalkerEntity stalker;
        private Player pendingTarget;

        private EchoMotionTargetGoal(CavernEchoStalkerEntity stalker) {
            this.stalker = stalker;
            this.setFlags(EnumSet.of(Flag.TARGET));
        }

        @Override
        public boolean canUse() {
            if ((this.stalker.tickCount % 8) != 0) {
                return false;
            }
            LivingEntity existing = this.stalker.getTarget();
            if (existing != null && existing.isAlive()) {
                return false;
            }
            AABB box = this.stalker.getBoundingBox().inflate(SPRINT_DETECT_RANGE, 10.0, SPRINT_DETECT_RANGE);
            List<Player> players = this.stalker.level().getEntitiesOfClass(
                    Player.class,
                    box,
                    p -> p.isAlive() && !p.isCreative() && !p.isSpectator()
            );
            Player best = null;
            double bestDistSq = Double.MAX_VALUE;
            for (Player player : players) {
                Vec3 vel = player.getDeltaMovement();
                double horizSq = vel.x * vel.x + vel.z * vel.z;
                boolean noisyAction = player.isSprinting() || player.isSwinging() || !player.onGround();
                double range = computeAcousticDetectRange(noisyAction, player.isCrouching(), horizSq);
                double distSq = this.stalker.distanceToSqr(player);
                if (distSq <= range * range && distSq < bestDistSq) {
                    bestDistSq = distSq;
                    best = player;
                }
            }
            if (best != null) {
                this.pendingTarget = best;
                return true;
            }
            return false;
        }

        @Override
        public void start() {
            if (this.pendingTarget != null && this.pendingTarget.isAlive()) {
                this.stalker.setTarget(this.pendingTarget);
                this.stalker.alertHoldTicks = 120;
                this.stalker.setAlertLevel(1.0F);
                this.stalker.setEchoPulsing(true);
                if (LatexSoundThrottle.tryAcquireEntityCooldown(
                        this.stalker,
                        LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                        LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
                    this.stalker.playSound(ModCavernMobsV3.SOUND_ECHO_STALKER_IDLE.get(), 0.64F, 1.18F);
                }
            }
            this.pendingTarget = null;
        }
    }

    /**
     * Telegraphed sickle coil followed by an explosive lunging slash across mid-range cavern gaps.
     */
    private static final class EchoLungingSlashGoal extends Goal {
        private static final double MIN_DIST_SQ = 12.25;  // 3.5 blocks
        private static final double MAX_DIST_SQ = 132.25; // 11.5 blocks

        private final CavernEchoStalkerEntity stalker;
        private int windupTicks;

        private EchoLungingSlashGoal(CavernEchoStalkerEntity stalker) {
            this.stalker = stalker;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.JUMP, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.stalker.tickCount & 3) != 0
                    || this.stalker.lungeCooldownTicks > 0
                    || !this.stalker.onGround()) {
                return false;
            }
            LivingEntity target = this.stalker.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.stalker.distanceToSqr(target);
            return distSq >= MIN_DIST_SQ && distSq <= MAX_DIST_SQ && this.stalker.hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.stalker.getTarget();
            return this.windupTicks > 0
                    && target != null
                    && target.isAlive()
                    && this.stalker.distanceToSqr(target) <= MAX_DIST_SQ * 1.4;
        }

        @Override
        public void start() {
            this.windupTicks = LUNGE_WINDUP_TICKS;
            this.stalker.getNavigation().stop();
            this.stalker.setEchoPulsing(true);
            this.stalker.setAlertLevel(1.0F);
        }

        @Override
        public void stop() {
            this.windupTicks = 0;
        }

        @Override
        public void tick() {
            LivingEntity target = this.stalker.getTarget();
            if (target == null || !target.isAlive()) {
                return;
            }
            this.stalker.getLookControl().setLookAt(target, 36.0F, 36.0F);
            this.windupTicks--;
            if (this.windupTicks <= 0 && this.stalker.level() instanceof ServerLevel sl) {
                this.stalker.executeLungingSlash(sl, target);
            }
        }
    }
}
