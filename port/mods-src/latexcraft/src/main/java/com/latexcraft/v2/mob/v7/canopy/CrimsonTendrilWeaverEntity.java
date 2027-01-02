package com.latexcraft.v2.mob.v7.canopy;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.SectionPos;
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
import net.minecraft.world.entity.ai.goal.RandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;

/**
 * Crimson Tendril Weaver ({@code latexcraft:crimson_tendril_weaver}): 8-tendril crimson resin
 * horror ({@code 44 HP}) lurking in {@code crimson_resin_grottos} and vaulted caverns.
 *
 * <p>Hunts with a telegraphed 8-tendril crimson lash snare that tugs prey inward and coats them
 * in sticky crimson-black resin. Strictly zero-GC hot path (scalar math, static particles,
 * reusable {@link BlockPos.MutableBlockPos}, guarded {@link SynchedEntityData}).
 */
public final class CrimsonTendrilWeaverEntity extends Monster {
    public static final String ENTITY_ID = "crimson_tendril_weaver";

    public static final double MAX_HEALTH = 44.0;
    public static final double ARMOR = 6.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double ATTACK_DAMAGE = 8.0;
    public static final double FOLLOW_RANGE = 24.0;
    public static final double KNOCKBACK_RESISTANCE = 0.65;

    public static final int SNARE_CHARGE_TICKS = 14;
    public static final int SNARE_COOLDOWN_TICKS = 85;
    public static final int LASH_ANIM_TICKS = 16;

    private static final byte EVENT_SNARE_LASH = 4;
    private static final String TAG_SNARE_COOLDOWN = "WeaverSnareCooldown";

    private static final DustParticleOptions CRIMSON_RESIN_DUST =
            new DustParticleOptions(0xE82E62, 0.92F);
    private static final DustParticleOptions AMBER_SPORE_DUST =
            new DustParticleOptions(0xF59842, 0.72F);

    private static final EntityDataAccessor<Float> DATA_AGGRO_FLARE =
            SynchedEntityData.defineId(CrimsonTendrilWeaverEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private int snareCooldownTicks;
    private int lashAnimTicks;
    private int lastParticleTick = -10;

    public CrimsonTendrilWeaverEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 13;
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

    public static boolean checkCrimsonWeaverSpawnRules(
            EntityType<CrimsonTendrilWeaverEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos) || !level.getWorldBorder().isWithinBounds(pos)) {
            return false;
        }
        if (!level.hasChunk(
                SectionPos.blockToSectionCoord(pos.getX()),
                SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        BlockPos.MutableBlockPos checkPos = SPAWN_CHECK_POS.get();
        checkPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos)
                || !level.getBlockState(checkPos).isFaceSturdy(level, checkPos, Direction.UP)) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_AGGRO_FLARE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new CrimsonTendrilSnareGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.14, true));
        this.goalSelector.addGoal(5, new RandomStrollGoal(this, 0.78));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 14.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    /** Returns {@code 0.0} when prowling calmly, {@code 1.0} when tendrils are flared in combat. */
    public float getAggroFlare() {
        return Math.clamp(this.entityData.get(DATA_AGGRO_FLARE), 0.0F, 1.0F);
    }

    private void setAggroFlare(float value) {
        float clamped = Math.clamp(value, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 5.0F) * 0.2F;
        if (Math.abs(this.entityData.get(DATA_AGGRO_FLARE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_AGGRO_FLARE, quantized);
        }
    }

    public float getLashProgress(float partialTick) {
        if (this.lashAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.lashAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) LASH_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_SNARE_LASH) {
            this.lashAnimTicks = LASH_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.lashAnimTicks > 0) {
            this.lashAnimTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.snareCooldownTicks > 0) {
                this.snareCooldownTicks--;
            }
            if ((this.tickCount % 5) == 0) {
                float desired = (this.getTarget() != null && this.getTarget().isAlive()) ? 1.0F : 0.0F;
                float current = this.getAggroFlare();
                float next = current + Math.clamp(desired - current, -0.2F, 0.4F);
                this.setAggroFlare(next);
            }
        } else if ((this.tickCount % 8) == 0 && this.random.nextInt(3) == 0) {
            double rx = (this.random.nextDouble() - 0.5) * 1.1;
            double ry = 0.45 + this.random.nextDouble() * 1.05;
            double rz = (this.random.nextDouble() - 0.5) * 1.1;
            this.level().addParticle(
                    this.random.nextBoolean() ? CRIMSON_RESIN_DUST : AMBER_SPORE_DUST,
                    this.getX() + rx, this.getY() + ry, this.getZ() + rz,
                    0.0, 0.015, 0.0
            );
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel level, Entity target) {
        boolean hit = super.doHurtTarget(level, target);
        if (hit && target instanceof LivingEntity living) {
            living.addEffect(new MobEffectInstance(ModEffectsV2.GOO_COATED_BLACK, 100, 0));
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 0));
        }
        return hit;
    }

    private void executeTendrilSnare(ServerLevel level, LivingEntity target) {
        this.lashAnimTicks = LASH_ANIM_TICKS;
        this.snareCooldownTicks = SNARE_COOLDOWN_TICKS;
        level.broadcastEntityEvent(this, EVENT_SNARE_LASH);
        this.playSound(ModSoundsV2.WEAVER_SPIT.get(), 0.75F, 0.78F + this.random.nextFloat() * 0.22F);

        double dx = this.getX() - target.getX();
        double dz = this.getZ() - target.getZ();
        double horizLen = Math.sqrt(dx * dx + dz * dz);
        if (horizLen > 0.05) {
            double inv = 1.0 / horizLen;
            target.push(dx * inv * 0.46, 0.16, dz * inv * 0.46);
        }
        target.hurtServer(level, this.damageSources().mobAttack(this), 6.5F);
        target.addEffect(new MobEffectInstance(ModEffectsV2.GOO_COATED_BLACK, 120, 0));
        target.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 70, 1));

        if ((this.tickCount - this.lastParticleTick) >= 10
                && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            this.lastParticleTick = this.tickCount;
            double sx = this.getX();
            double sy = this.getY() + 1.0;
            double sz = this.getZ();
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * 0.5;
            double tz = target.getZ();
            for (int step = 1; step <= 6; step++) {
                double frac = step / 6.0;
                double px = sx + (tx - sx) * frac;
                double py = sy + (ty - sy) * frac + Mth.sin((float) (frac * Math.PI)) * 0.35;
                double pz = sz + (tz - sz) * frac;
                level.sendParticles(
                        (step & 1) == 0 ? CRIMSON_RESIN_DUST : AMBER_SPORE_DUST,
                        px, py, pz, 2, 0.08, 0.08, 0.08, 0.01
                );
            }
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_SNARE_COOLDOWN, this.snareCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.snareCooldownTicks = Math.max(0, input.getIntOr(TAG_SNARE_COOLDOWN, 0));
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.WEAVER_IDLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 260;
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
    protected SoundEvent getHurtSound(DamageSource source) {
        return ModSoundsV2.WEAVER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.WEAVER_DEATH.get();
    }

    private static final class CrimsonTendrilSnareGoal extends Goal {
        private final CrimsonTendrilWeaverEntity weaver;
        private int chargeTicks;

        private CrimsonTendrilSnareGoal(CrimsonTendrilWeaverEntity weaver) {
            this.weaver = weaver;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.weaver.snareCooldownTicks > 0) {
                return false;
            }
            LivingEntity target = this.weaver.getTarget();
            if (target == null || !target.isAlive() || !this.weaver.hasLineOfSight(target)) {
                return false;
            }
            double distSq = this.weaver.distanceToSqr(target);
            return distSq >= 6.76 && distSq <= 90.25;
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.weaver.getTarget();
            return target != null
                    && target.isAlive()
                    && this.chargeTicks > 0
                    && this.weaver.distanceToSqr(target) <= 110.0;
        }

        @Override
        public void start() {
            this.chargeTicks = SNARE_CHARGE_TICKS;
            this.weaver.getNavigation().stop();
            this.weaver.setAggroFlare(1.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.weaver.getTarget();
            if (target == null) {
                this.chargeTicks = 0;
                return;
            }
            this.weaver.getLookControl().setLookAt(target, 30.0F, 30.0F);
            this.chargeTicks--;
            if (this.chargeTicks <= 0 && this.weaver.level() instanceof ServerLevel serverLevel) {
                this.weaver.executeTendrilSnare(serverLevel, target);
            }
        }
    }
}
