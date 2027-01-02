package com.latexcraft.v3.mob.crystal;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import java.util.List;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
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
import net.minecraft.world.phys.AABB;

/**
 * Armored rubber-steel patrol construct ({@code latexcraft:v3_ferro_polymer_sentinel}, {@code 54 HP})
 * guarding crystalline monolith plains, shattered containment grounds, and chrome-industrial biomes
 * with a telegraphed radial Energy Shield Pulse.
 *
 * <p>Strictly dedicated-server safe &amp; zero-GC hot path: primitive cooldowns, reusable
 * {@link ThreadLocal} spawn check position, change-guarded {@link SynchedEntityData}, and
 * {@link LatexSoundThrottle} audio anti-spam protection.
 */
public final class FerroPolymerSentinelEntity extends Monster {

    public static final String ENTITY_ID = CrystalMobsV3Ids.FERRO_POLYMER_SENTINEL;

    public static final double MAX_HEALTH = 54.0;
    public static final double ARMOR = 12.0;
    public static final double ARMOR_TOUGHNESS = 4.0;
    public static final double MOVEMENT_SPEED = 0.25;
    public static final double ATTACK_DAMAGE = 8.0;
    public static final double KNOCKBACK_RESISTANCE = 0.70;
    public static final double FOLLOW_RANGE = 28.0;

    public static final int MIN_SPAWN_Y = 44;
    public static final int MAX_SPAWN_Y = 224;

    public static final int SHIELD_CHARGE_TICKS = 14;
    public static final int SHIELD_COOLDOWN_TICKS = 130;
    public static final double SHIELD_TRIGGER_RANGE = 6.5;
    public static final double SHIELD_PULSE_RADIUS = 5.0;
    public static final float SHIELD_PULSE_DAMAGE = 5.5F;

    private static final DustParticleOptions AMBER_SHIELD_DUST = new DustParticleOptions(0xE09224, 0.85F);
    private static final DustParticleOptions CYAN_ARC_DUST = new DustParticleOptions(0x4AD4E0, 0.72F);

    private static final EntityDataAccessor<Boolean> DATA_SHIELD_ACTIVE =
            SynchedEntityData.defineId(FerroPolymerSentinelEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_SHIELD_CHARGE =
            SynchedEntityData.defineId(FerroPolymerSentinelEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final Predicate<LivingEntity> pulseVictimPredicate = this::isValidPulseVictim;
    private int shieldCooldownTicks = 40;
    private int shieldBarrierVisualTicks;
    private int lastBurstTick = -16;

    public FerroPolymerSentinelEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 14;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ARMOR_TOUGHNESS)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkSentinelSpawnRules(
            EntityType<FerroPolymerSentinelEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL
                || pos.getY() < MIN_SPAWN_Y || pos.getY() > MAX_SPAWN_Y) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos probe = SPAWN_CHECK_POS.get();
        probe.set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (level.isOutsideBuildHeight(probe) || !level.getBlockState(probe).isAir()) {
            return false;
        }
        probe.set(pos.getX(), pos.getY() + 2, pos.getZ());
        if (level.isOutsideBuildHeight(probe) || !level.getBlockState(probe).isAir()) {
            return false;
        }
        probe.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(probe)) {
            return false;
        }
        BlockState floor = level.getBlockState(probe);
        return !floor.isAir()
                && floor.getFluidState().isEmpty()
                && !floor.getCollisionShape(level, probe).isEmpty();
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_SHIELD_ACTIVE, Boolean.FALSE);
        builder.define(DATA_SHIELD_CHARGE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new SentinelShieldPulseGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.08, false));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.78));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 16.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    public boolean isShieldPulseActive() {
        return this.entityData.get(DATA_SHIELD_ACTIVE);
    }

    private void setShieldPulseActive(boolean active) {
        if (this.entityData.get(DATA_SHIELD_ACTIVE) != active) {
            this.entityData.set(DATA_SHIELD_ACTIVE, active);
        }
    }

    public float getShieldCharge() {
        float val = this.entityData.get(DATA_SHIELD_CHARGE);
        return Float.isFinite(val) ? Math.clamp(val, 0.0F, 1.0F) : 0.0F;
    }

    private void setShieldCharge(float charge) {
        float clamped = Math.clamp(Float.isFinite(charge) ? charge : 0.0F, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 10.0F) * 0.1F;
        if (Math.abs(this.entityData.get(DATA_SHIELD_CHARGE) - quantized) >= 0.05F) {
            this.entityData.set(DATA_SHIELD_CHARGE, quantized);
        }
    }

    private boolean isValidPulseVictim(LivingEntity candidate) {
        if (candidate == null || candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        if (candidate instanceof FerroPolymerSentinelEntity || candidate instanceof ChromeDroneAutomatonEntity) {
            return false;
        }
        if (candidate instanceof Player player && player.isCreative()) {
            return false;
        }
        return candidate == this.getTarget() || candidate instanceof Player;
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 10) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    @Override
    public boolean doHurtTarget(ServerLevel level, Entity target) {
        boolean hit = super.doHurtTarget(level, target);
        if (hit && target instanceof LivingEntity living) {
            double dx = living.getX() - this.getX();
            double dz = living.getZ() - this.getZ();
            double dist = Math.max(0.35, Math.hypot(dx, dz));
            living.push((dx / dist) * 0.38, 0.14, (dz / dist) * 0.38);
            if (canEmitServerBurst()
                    && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                level.sendParticles(
                        AMBER_SHIELD_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.55,
                        living.getZ(),
                        5, 0.22, 0.20, 0.22, 0.03
                );
            }
        }
        return hit;
    }

    private void dischargeEnergyShieldPulse(ServerLevel serverLevel) {
        this.shieldCooldownTicks = SHIELD_COOLDOWN_TICKS;
        this.shieldBarrierVisualTicks = 44;
        this.setShieldCharge(0.0F);
        this.setShieldPulseActive(true);

        // Engage temporary reinforced polymer-energy barrier
        this.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, 60, 1));

        if (LatexSoundThrottle.tryAcquireEntityCooldown(
                this, LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH, LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
            serverLevel.playSound(
                    null,
                    this.getX(),
                    this.getEyeY(),
                    this.getZ(),
                    ModCrystalMobsV3.SOUND_FERRO_SENTINEL_PULSE.get(),
                    SoundSource.HOSTILE,
                    0.68F,
                    0.96F + this.random.nextFloat() * 0.10F
            );
        }

        AABB pulseBox = this.getBoundingBox().inflate(SHIELD_PULSE_RADIUS, 2.2, SHIELD_PULSE_RADIUS);
        double maxDistSq = SHIELD_PULSE_RADIUS * SHIELD_PULSE_RADIUS;
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(
                LivingEntity.class, pulseBox, this.pulseVictimPredicate);
        for (LivingEntity victim : victims) {
            if (this.distanceToSqr(victim) > maxDistSq) {
                continue;
            }
            if (victim.hurtServer(serverLevel, this.damageSources().indirectMagic(this, this), SHIELD_PULSE_DAMAGE)) {
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 40, 0), this);
                double dx = victim.getX() - this.getX();
                double dz = victim.getZ() - this.getZ();
                double hDist = Math.max(0.35, Math.hypot(dx, dz));
                victim.push((dx / hDist) * 0.62, 0.24, (dz / hDist) * 0.62);
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            for (int i = 0; i < 10; i++) {
                double ang = (Mth.TWO_PI * i) / 10.0;
                double px = this.getX() + Math.cos(ang) * 2.2;
                double pz = this.getZ() + Math.sin(ang) * 2.2;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? AMBER_SHIELD_DUST : CYAN_ARC_DUST,
                        px, this.getY() + 1.25, pz,
                        1, 0.10, 0.08, 0.10, 0.04
                );
            }
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            boolean active = this.isShieldPulseActive() || this.getShieldCharge() > 0.1F;
            int stride = active ? 4 : 14;
            if ((this.tickCount % stride) == 0) {
                double ang = this.tickCount * 0.24;
                double radius = active ? 0.85 : 0.45;
                this.level().addParticle(
                        ((this.tickCount / stride) & 1) == 0 ? AMBER_SHIELD_DUST : CYAN_ARC_DUST,
                        this.getX() + Math.cos(ang) * radius,
                        this.getY() + 1.15 + (this.random.nextDouble() - 0.5) * 0.45,
                        this.getZ() + Math.sin(ang) * radius,
                        0.0, 0.016, 0.0
                );
            }
            return;
        }
        if (this.shieldCooldownTicks > 0) {
            this.shieldCooldownTicks--;
        }
        if (this.shieldBarrierVisualTicks > 0) {
            this.shieldBarrierVisualTicks--;
            if (this.shieldBarrierVisualTicks == 0 && this.getShieldCharge() <= 0.01F) {
                this.setShieldPulseActive(false);
            }
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.SENTINEL_IDLE.get();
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
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.SENTINEL_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.SENTINEL_DEATH.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.62F;
    }

    /** Zero-GC telegraphed Energy Shield Pulse discharge goal. */
    private static final class SentinelShieldPulseGoal extends Goal {
        private final FerroPolymerSentinelEntity sentinel;
        private int chargeTicks;

        SentinelShieldPulseGoal(FerroPolymerSentinelEntity sentinel) {
            this.sentinel = sentinel;
            this.setFlags(EnumSet.of(Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.sentinel.shieldCooldownTicks > 0) {
                return false;
            }
            LivingEntity target = this.sentinel.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.sentinel.distanceToSqr(target);
            return distSq <= SHIELD_TRIGGER_RANGE * SHIELD_TRIGGER_RANGE && this.sentinel.hasLineOfSight(target);
        }

        @Override
        public void start() {
            this.chargeTicks = 0;
            this.sentinel.setShieldPulseActive(true);
            this.sentinel.setShieldCharge(0.1F);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.sentinel.getTarget();
            return target != null && target.isAlive() && this.chargeTicks < SHIELD_CHARGE_TICKS;
        }

        @Override
        public void tick() {
            this.chargeTicks++;
            LivingEntity target = this.sentinel.getTarget();
            if (target != null) {
                this.sentinel.getLookControl().setLookAt(target, 30.0F, 30.0F);
            }
            float progress = Math.clamp((float) this.chargeTicks / (float) SHIELD_CHARGE_TICKS, 0.0F, 1.0F);
            this.sentinel.setShieldCharge(progress);

            if (this.chargeTicks >= SHIELD_CHARGE_TICKS && this.sentinel.level() instanceof ServerLevel sl) {
                this.sentinel.dischargeEnergyShieldPulse(sl);
            }
        }

        @Override
        public void stop() {
            this.sentinel.setShieldCharge(0.0F);
            if (this.sentinel.shieldBarrierVisualTicks <= 0) {
                this.sentinel.setShieldPulseActive(false);
            }
        }
    }
}
