package com.latexcraft.v2.mob.v3.cave;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import java.util.List;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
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
import net.minecraft.world.phys.AABB;

/**
 * Cavern Spore Stalker ({@code latexcraft:cavern_spore_stalker}): lanky bioluminescent
 * fungal-latex subterranean predator spawning below {@code Y < 56}. Stalks deep caverns with
 * elongated claw arms and unleashes a glowing radial spore-cloud burst that coats & disorients prey.
 */
public class CavernSporeStalkerEntity extends Monster {
    public static final String ENTITY_ID = "cavern_spore_stalker";
    public static final int MAX_CAVE_SPAWN_Y = 56;

    public static final double MAX_HEALTH = 34.0;
    public static final double ARMOR = 2.0;
    public static final double MOVEMENT_SPEED = 0.29;
    public static final double ATTACK_DAMAGE = 6.0;
    public static final double FOLLOW_RANGE = 28.0;
    public static final double KNOCKBACK_RESISTANCE = 0.20;

    public static final float SPORE_BURST_RADIUS = 4.2F;
    public static final float SPORE_BURST_DAMAGE = 3.5F;
    public static final int SPORE_BURST_COOLDOWN_TICKS = 110;
    public static final int SPORE_BURST_CHARGE_TICKS = 18;
    public static final int SPORE_BURST_ANIM_TICKS = 14;
    public static final int SLASH_ANIM_TICKS = 10;
    public static final int MAX_PARTICLE_BURST = 12;

    private static final byte EVENT_CLAW_SLASH = 4;
    private static final byte EVENT_SPORE_BURST = 61;
    private static final String TAG_SPORE_COOLDOWN = "SporeCooldown";

    private static final DustParticleOptions MAGENTA_SPORE_PARTICLE =
            new DustParticleOptions(0xF05CC2, 1.05F);
    private static final DustParticleOptions CYAN_GILL_PARTICLE =
            new DustParticleOptions(0x5CF2FF, 0.78F);

    private static final EntityDataAccessor<Float> DATA_BURST_CHARGE =
            SynchedEntityData.defineId(CavernSporeStalkerEntity.class, EntityDataSerializers.FLOAT);

    private final Predicate<LivingEntity> sporeVictimPredicate =
            e -> e != this && e.isAlive() && !(e instanceof CavernSporeStalkerEntity);

    private int sporeCooldownTicks;
    private int burstAnimTicks;
    private int slashAnimTicks;
    private int lastBurstTick = -10;

    public CavernSporeStalkerEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 9;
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

    /**
     * Subterranean cavern spawn rule ({@code Y < 56}).
     */
    public static boolean checkCaveSpawnRules(
            EntityType<CavernSporeStalkerEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (spawnReason == EntitySpawnReason.NATURAL && pos.getY() >= MAX_CAVE_SPAWN_Y) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_BURST_CHARGE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new SporeCloudBurstGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.15, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.82));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public float getBurstCharge() {
        return Math.clamp(this.entityData.get(DATA_BURST_CHARGE), 0.0F, 1.0F);
    }

    public void setBurstCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 5.0F) * 0.2F);
        if (Math.abs(this.entityData.get(DATA_BURST_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_BURST_CHARGE, quantized);
        }
    }

    public float getBurstProgress(float partialTick) {
        if (this.burstAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.burstAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SPORE_BURST_ANIM_TICKS), 0.0F, 1.0F);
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
        if (id == EVENT_CLAW_SLASH) {
            this.slashAnimTicks = SLASH_ANIM_TICKS;
        } else if (id == EVENT_SPORE_BURST) {
            this.burstAnimTicks = SPORE_BURST_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.burstAnimTicks > 0) {
            this.burstAnimTicks--;
        }
        if (this.slashAnimTicks > 0) {
            this.slashAnimTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.sporeCooldownTicks > 0) {
                this.sporeCooldownTicks--;
            }
        } else {
            spawnAmbientSpores();
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.slashAnimTicks = SLASH_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_CLAW_SLASH);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 120, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 0), this);
            this.playSound(ModSoundsV2.GOO_RAIN_SPLASH.get(), 0.65F, 1.15F + this.random.nextFloat() * 0.2F);
        }
        return hurt;
    }

    private void executeSporeCloudBurst(ServerLevel serverLevel) {
        this.burstAnimTicks = SPORE_BURST_ANIM_TICKS;
        this.sporeCooldownTicks = SPORE_BURST_COOLDOWN_TICKS;
        setBurstCharge(0.0F);
        serverLevel.broadcastEntityEvent(this, EVENT_SPORE_BURST);
        this.playSound(ModSoundsV2.WEAVER_SPIT.get(), 0.75F, 0.72F + this.random.nextFloat() * 0.16F);

        AABB area = this.getBoundingBox().inflate(SPORE_BURST_RADIUS, 2.2, SPORE_BURST_RADIUS);
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(
                LivingEntity.class,
                area,
                this.sporeVictimPredicate
        );
        for (LivingEntity victim : victims) {
            if (victim.distanceToSqr(this) <= SPORE_BURST_RADIUS * SPORE_BURST_RADIUS) {
                victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), SPORE_BURST_DAMAGE);
                ModEffectsV2.applyBlackGooCoating(victim, 140, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 80, 0), this);
                victim.addEffect(new MobEffectInstance(MobEffects.NAUSEA, 70, 0), this);
            }
        }

        if (this.tickCount - this.lastBurstTick >= 4
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            this.lastBurstTick = this.tickCount;
            // Capped <= 12 server particles per burst for multiplayer TPS safety
            serverLevel.sendParticles(MAGENTA_SPORE_PARTICLE, this.getX(), this.getY() + 1.55, this.getZ(), 7, 1.1, 0.45, 1.1, 0.08);
            serverLevel.sendParticles(CYAN_GILL_PARTICLE, this.getX(), this.getY() + 1.45, this.getZ(), 3, 0.9, 0.35, 0.9, 0.06);
            serverLevel.sendParticles(ParticleTypes.CRIMSON_SPORE, this.getX(), this.getY() + 1.6, this.getZ(), 2, 1.0, 0.4, 1.0, 0.04);
        }
    }

    private void spawnAmbientSpores() {
        float charge = getBurstCharge();
        int interval = charge > 0.1F ? 3 : 14;
        if ((this.tickCount % interval) == 0) {
            double ox = (this.random.nextDouble() - 0.5) * (0.75 + charge * 0.45);
            double oz = (this.random.nextDouble() - 0.5) * (0.75 + charge * 0.45);
            this.level().addParticle(
                    (this.tickCount & 1) == 0 ? MAGENTA_SPORE_PARTICLE : CYAN_GILL_PARTICLE,
                    this.getX() + ox,
                    this.getY() + 1.55 + this.random.nextDouble() * 0.25,
                    this.getZ() + oz,
                    0.0,
                    charge > 0.1F ? 0.03 : -0.02,
                    0.0
            );
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_SPORE_COOLDOWN, this.sporeCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.sporeCooldownTicks = Math.clamp(input.getIntOr(TAG_SPORE_COOLDOWN, 0), 0, SPORE_BURST_COOLDOWN_TICKS * 2);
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
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.WEAVER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.WEAVER_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSounds.LATEX_SQUEAK.get(), 0.24F, 0.85F + this.random.nextFloat() * 0.2F);
    }

    private static final class SporeCloudBurstGoal extends Goal {
        private static final double MIN_DIST_SQ = 2.25;
        private static final double MAX_DIST_SQ = 42.25;

        private final CavernSporeStalkerEntity stalker;
        private int chargeRemaining;

        private SporeCloudBurstGoal(CavernSporeStalkerEntity stalker) {
            this.stalker = stalker;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.stalker.tickCount & 3) != 0 || this.stalker.sporeCooldownTicks > 0) {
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
            return this.chargeRemaining > 0 && target != null && target.isAlive()
                    && this.stalker.distanceToSqr(target) <= MAX_DIST_SQ * 1.4;
        }

        @Override
        public void start() {
            this.chargeRemaining = SPORE_BURST_CHARGE_TICKS;
            this.stalker.getNavigation().stop();
            this.stalker.setBurstCharge(0.1F);
        }

        @Override
        public void stop() {
            this.chargeRemaining = 0;
            this.stalker.setBurstCharge(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.stalker.getTarget();
            if (target != null) {
                this.stalker.getLookControl().setLookAt(target, 30.0F, 30.0F);
            }
            this.chargeRemaining--;
            float progress = 1.0F - (float) this.chargeRemaining / (float) SPORE_BURST_CHARGE_TICKS;
            this.stalker.setBurstCharge(progress);
            if (this.chargeRemaining <= 0 && this.stalker.level() instanceof ServerLevel serverLevel) {
                this.stalker.executeSporeCloudBurst(serverLevel);
            }
        }
    }
}
