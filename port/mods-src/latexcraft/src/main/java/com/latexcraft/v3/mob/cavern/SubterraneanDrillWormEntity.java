package com.latexcraft.v3.mob.cavern;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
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
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;

/**
 * Subterranean Drill Worm ({@code latexcraft:v3_subterranean_drill_worm}): massive segmented,
 * vulcanized-rock armored burrower ({@code 58 HP}, fire-immune) equipped with a continuously
 * spinning chrome drill-head. Drops raw abyssal latexite and vulcanite!
 *
 * <p>Signature mechanics:
 * <ul>
 *   <li><b>Spinning Chrome Drill-Head:</b> Accelerates to overdrive RPM when diving or grinding
 *       prey in melee.</li>
 *   <li><b>Zero-Grief Subterranean Burrow Ambush:</b> Dives partially beneath cavern rock without
 *       destroying player/dungeon blocks, rushing along a rumbling mineral dust trail with
 *       armored subterranean mitigation before breaching with an upward seismic drill strike.</li>
 *   <li><b>Spawn-Cost Balanced:</b> Configured with NeoForge {@code neoforge:add_spawn_costs} so
 *       deep caverns never over-spawn giant burrowers.</li>
 * </ul>
 *
 * <p>100% dedicated-server safe, zero-GC hot path, and {@link LatexSoundThrottle}-guarded audio.
 */
public final class SubterraneanDrillWormEntity extends Monster {

    public static final String ENTITY_ID = CavernMobsIdsV3.SUBTERRANEAN_DRILL_WORM;

    public static final double MAX_HEALTH = 58.0;
    public static final double ARMOR = 12.0;
    public static final double ARMOR_TOUGHNESS = 4.0;
    public static final double MOVEMENT_SPEED = 0.25;
    public static final double ATTACK_DAMAGE = 10.5;
    public static final double FOLLOW_RANGE = 26.0;
    public static final double KNOCKBACK_RESISTANCE = 0.88;

    public static final int BURROW_SURFACE = 0;
    public static final int BURROW_DIVING = 1;
    public static final int BURROW_SUBTERRANEAN = 2;
    public static final int BURROW_EMERGING = 3;

    public static final int BURROW_COOLDOWN_TICKS = 110;
    public static final int DIVE_TICKS = 14;
    public static final int SUBTERRANEAN_MAX_TICKS = 38;
    public static final int EMERGE_TICKS = 14;
    public static final int BITE_ANIM_TICKS = 12;

    private static final byte EVENT_BITE = 4;
    private static final byte EVENT_BREACH = 63;

    private static final String TAG_BURROW_COOLDOWN = "BurrowCooldown";

    private static final DustParticleOptions VULCANITE_EMBER_DUST = new DustParticleOptions(0xF0782C, 0.92F);
    private static final DustParticleOptions ABYSSAL_ROCK_DUST = new DustParticleOptions(0x4C2E78, 0.98F);
    private static final DustParticleOptions CHROME_SPARK_DUST = new DustParticleOptions(0xDCE6F2, 0.65F);

    private static final EntityDataAccessor<Integer> DATA_BURROW_STATE =
            SynchedEntityData.defineId(SubterraneanDrillWormEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Float> DATA_DRILL_RPM =
            SynchedEntityData.defineId(SubterraneanDrillWormEntity.class, EntityDataSerializers.FLOAT);

    private int burrowCooldownTicks;
    private int breachAnimTicks;
    private int biteAnimTicks;
    private int lastBurstTick = -10;

    public SubterraneanDrillWormEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 18;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ARMOR_TOUGHNESS)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.STEP_HEIGHT, 1.25);
    }

    /** Deep cavern spawn rule enforcing non-Peaceful, altitude {@code -58..48}, and sturdy rock floor. */
    public static boolean checkDrillWormSpawnRules(
            EntityType<SubterraneanDrillWormEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        return ModCavernMobsV3.checkDeepCavernSpawnRules(entityType, level, spawnReason, pos, random, 2);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_BURROW_STATE, BURROW_SURFACE);
        builder.define(DATA_DRILL_RPM, 0.35F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new DrillWormBurrowGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.15, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.80));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 14.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public int getBurrowState() {
        return Math.clamp(this.entityData.get(DATA_BURROW_STATE), BURROW_SURFACE, BURROW_EMERGING);
    }

    private void setBurrowState(int state) {
        int clamped = Math.clamp(state, BURROW_SURFACE, BURROW_EMERGING);
        if (this.entityData.get(DATA_BURROW_STATE) != clamped) {
            this.entityData.set(DATA_BURROW_STATE, clamped);
        }
    }

    public float getDrillRpm() {
        return Math.clamp(this.entityData.get(DATA_DRILL_RPM), 0.20F, 1.0F);
    }

    private void setDrillRpm(float rpm) {
        float clamped = Math.clamp(rpm, 0.20F, 1.0F);
        float quantized = Math.round(clamped * 5.0F) * 0.2F;
        if (Math.abs(this.entityData.get(DATA_DRILL_RPM) - quantized) >= 0.01F) {
            this.entityData.set(DATA_DRILL_RPM, quantized);
        }
    }

    public float getBreachProgress(float partialTick) {
        if (this.breachAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.breachAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) EMERGE_TICKS), 0.0F, 1.0F);
    }

    public float getBiteProgress(float partialTick) {
        if (this.biteAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.biteAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) BITE_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_BITE) {
            this.biteAnimTicks = BITE_ANIM_TICKS;
        } else if (id == EVENT_BREACH) {
            this.breachAnimTicks = EMERGE_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        // Armored vulcanized-rock plating partially absorbs hits while tunneling underground
        float effective = getBurrowState() == BURROW_SUBTERRANEAN ? amount * 0.55F : amount;
        return super.hurtServer(serverLevel, source, effective);
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.breachAnimTicks > 0) {
            this.breachAnimTicks--;
        }
        if (this.biteAnimTicks > 0) {
            this.biteAnimTicks--;
        }
        if (this.level().isClientSide()) {
            spawnClientDrillParticles();
            return;
        }
        if (this.burrowCooldownTicks > 0) {
            this.burrowCooldownTicks--;
        }
        if ((this.tickCount % 6) == 0 && getBurrowState() == BURROW_SURFACE) {
            boolean aggressive = this.getTarget() != null && this.getTarget().isAlive();
            this.setDrillRpm(aggressive ? 0.80F : 0.40F);
        }
    }

    private void spawnClientDrillParticles() {
        int state = getBurrowState();
        int interval = state == BURROW_SURFACE ? 10 : 3;
        if ((this.tickCount % interval) != 0) {
            return;
        }
        DustParticleOptions dust = state == BURROW_SUBTERRANEAN
                ? ABYSSAL_ROCK_DUST
                : (((this.tickCount / interval) & 1) == 0 ? VULCANITE_EMBER_DUST : CHROME_SPARK_DUST);
        double spread = state == BURROW_SUBTERRANEAN ? 0.75 : 0.45;
        this.level().addParticle(
                dust,
                this.getX() + (this.random.nextDouble() - 0.5) * spread,
                this.getY() + (state == BURROW_SUBTERRANEAN ? 0.12 : 0.48),
                this.getZ() + (this.random.nextDouble() - 0.5) * spread,
                0.0, 0.04, 0.0
        );
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.biteAnimTicks = BITE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_BITE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            double dx = living.getX() - this.getX();
            double dz = living.getZ() - this.getZ();
            double horiz = Math.max(0.001, Math.hypot(dx, dz));
            living.push((dx / horiz) * 0.42, 0.22, (dz / horiz) * 0.42);
            emitCappedDrillBurst(serverLevel, living.getX(), living.getY() + 0.6, living.getZ(), 8);
            this.playSound(ModCavernMobsV3.SOUND_DRILL_WORM_DRILL.get(), 0.66F, 1.08F + this.random.nextFloat() * 0.12F);
        }
        return hurt;
    }

    private void executeBreachStrike(ServerLevel serverLevel, LivingEntity target) {
        this.breachAnimTicks = EMERGE_TICKS;
        this.burrowCooldownTicks = BURROW_COOLDOWN_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_BREACH);
        this.playSound(ModCavernMobsV3.SOUND_DRILL_WORM_DRILL.get(), 0.74F, 0.86F + this.random.nextFloat() * 0.12F);

        if (target != null && target.isAlive() && this.distanceToSqr(target) <= 18.0) {
            float dmg = (float) (ATTACK_DAMAGE * 1.25);
            if (target.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg)) {
                double dx = target.getX() - this.getX();
                double dz = target.getZ() - this.getZ();
                double horiz = Math.max(0.001, Math.hypot(dx, dz));
                target.push((dx / horiz) * 0.55, 0.42, (dz / horiz) * 0.55);
                target.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 0), this);
            }
        }
        emitCappedDrillBurst(serverLevel, this.getX(), this.getY() + 0.55, this.getZ(), 12);
    }

    private void emitCappedDrillBurst(ServerLevel serverLevel, double cx, double cy, double cz, int total) {
        if (this.tickCount - this.lastBurstTick < 4
                || !serverLevel.hasNearbyAlivePlayer(cx, cy, cz, 48.0)) {
            return;
        }
        this.lastBurstTick = this.tickCount;
        int capped = Math.clamp(total, 3, 12);
        int rock = capped / 2;
        int ember = (capped - rock + 1) / 2;
        int spark = Math.max(1, capped - rock - ember);
        serverLevel.sendParticles(ABYSSAL_ROCK_DUST, cx, cy, cz, rock, 0.55, 0.28, 0.55, 0.08);
        serverLevel.sendParticles(VULCANITE_EMBER_DUST, cx, cy + 0.15, cz, ember, 0.42, 0.24, 0.42, 0.07);
        serverLevel.sendParticles(CHROME_SPARK_DUST, cx, cy + 0.22, cz, spark, 0.34, 0.22, 0.34, 0.06);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_BURROW_COOLDOWN, this.burrowCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.burrowCooldownTicks = Math.clamp(input.getIntOr(TAG_BURROW_COOLDOWN, 0), 0, BURROW_COOLDOWN_TICKS * 2);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModCavernMobsV3.SOUND_DRILL_WORM_IDLE.get();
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
    protected float getSoundVolume() {
        return 0.65F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModCavernMobsV3.SOUND_DRILL_WORM_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModCavernMobsV3.SOUND_DRILL_WORM_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.30F, 0.68F + this.random.nextFloat() * 0.14F);
    }

    /**
     * Zero-grief subterranean burrow charge: dives beneath the rock surface, tunnels rapidly
     * toward prey along a vibrating dust trail, and erupts with a spinning chrome-drill breach.
     */
    private static final class DrillWormBurrowGoal extends Goal {
        private static final double MIN_DIST_SQ = 36.0;  // 6 blocks
        private static final double MAX_DIST_SQ = 324.0; // 18 blocks

        private final SubterraneanDrillWormEntity worm;
        private int phase;
        private int phaseTicks;

        private DrillWormBurrowGoal(SubterraneanDrillWormEntity worm) {
            this.worm = worm;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.worm.tickCount & 3) != 0
                    || this.worm.burrowCooldownTicks > 0
                    || !this.worm.onGround()) {
                return false;
            }
            LivingEntity target = this.worm.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.worm.distanceToSqr(target);
            return distSq >= MIN_DIST_SQ && distSq <= MAX_DIST_SQ;
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.worm.getTarget();
            return this.phase != BURROW_SURFACE && target != null && target.isAlive();
        }

        @Override
        public void start() {
            this.phase = BURROW_DIVING;
            this.phaseTicks = DIVE_TICKS;
            this.worm.setBurrowState(BURROW_DIVING);
            this.worm.setDrillRpm(1.0F);
            this.worm.getNavigation().stop();
            if (this.worm.level() instanceof ServerLevel sl) {
                this.worm.playSound(ModCavernMobsV3.SOUND_DRILL_WORM_DRILL.get(), 0.70F, 0.78F);
                this.worm.emitCappedDrillBurst(sl, this.worm.getX(), this.worm.getY() + 0.3, this.worm.getZ(), 10);
            }
        }

        @Override
        public void stop() {
            this.phase = BURROW_SURFACE;
            this.phaseTicks = 0;
            this.worm.setBurrowState(BURROW_SURFACE);
            this.worm.setDrillRpm(0.40F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.worm.getTarget();
            if (target == null || !target.isAlive()) {
                this.phase = BURROW_SURFACE;
                return;
            }
            this.worm.getLookControl().setLookAt(target, 30.0F, 24.0F);
            this.phaseTicks--;

            if (this.phase == BURROW_DIVING) {
                if (this.phaseTicks <= 0) {
                    this.phase = BURROW_SUBTERRANEAN;
                    this.phaseTicks = SUBTERRANEAN_MAX_TICKS;
                    this.worm.setBurrowState(BURROW_SUBTERRANEAN);
                }
            } else if (this.phase == BURROW_SUBTERRANEAN) {
                if ((this.worm.tickCount & 3) == 0) {
                    this.worm.getNavigation().moveTo(target, 1.55);
                }
                double distSq = this.worm.distanceToSqr(target);
                if (this.phaseTicks <= 0 || distSq <= 9.0) {
                    this.phase = BURROW_EMERGING;
                    this.phaseTicks = EMERGE_TICKS;
                    this.worm.setBurrowState(BURROW_EMERGING);
                    this.worm.getNavigation().stop();
                    if (this.worm.level() instanceof ServerLevel sl) {
                        this.worm.executeBreachStrike(sl, target);
                    }
                }
            } else if (this.phase == BURROW_EMERGING) {
                if (this.phaseTicks <= 0) {
                    this.phase = BURROW_SURFACE;
                    this.worm.setBurrowState(BURROW_SURFACE);
                }
            }
        }
    }
}
