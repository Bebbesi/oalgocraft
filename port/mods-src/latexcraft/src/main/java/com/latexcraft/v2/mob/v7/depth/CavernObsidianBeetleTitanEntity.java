package com.latexcraft.v2.mob.v7.depth;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.resources.Identifier;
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
import net.minecraft.world.entity.ai.goal.RandomStrollGoal;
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
 * Cavern Obsidian Beetle Titan ({@code latexcraft:cavern_obsidian_beetle_titan}): heavy armored
 * rose-quartz rhinoceros beetle ({@code 52 HP}) stalking deep vaulted caverns strictly below
 * {@code Y < 50} with a telegraphed crystal-horn ram charge.
 */
public final class CavernObsidianBeetleTitanEntity extends Monster {
    public static final String ENTITY_ID = "cavern_obsidian_beetle_titan";

    public static final double MAX_HEALTH = 52.0;
    public static final double ARMOR = 12.0;
    public static final double ARMOR_TOUGHNESS = 3.0;
    public static final double MOVEMENT_SPEED = 0.26;
    public static final double ATTACK_DAMAGE = 9.5;
    public static final double FOLLOW_RANGE = 24.0;
    public static final double KNOCKBACK_RESISTANCE = 0.80;

    public static final int MAX_SPAWN_Y = 49;
    public static final int MIN_SPAWN_Y = 6;
    public static final int RAM_WINDUP_TICKS = 14;
    public static final int RAM_COOLDOWN_TICKS = 90;
    public static final int HORN_GORE_TICKS = 14;

    private static final byte EVENT_HORN_GORE = 4;
    private static final String TAG_RAM_COOLDOWN = "RamCooldown";
    private static final Identifier V7_BEETLE_RUMBLE_ID = ModIdsV2.id("v7_beetle_rumble");

    private static final DustParticleOptions ROSE_QUARTZ_DUST =
            new DustParticleOptions(0xF26AC8, 0.90F);
    private static final DustParticleOptions OBSIDIAN_SHARD_DUST =
            new DustParticleOptions(0x7436C8, 0.78F);

    private static final EntityDataAccessor<Float> DATA_RAM_CHARGE =
            SynchedEntityData.defineId(CavernObsidianBeetleTitanEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private int ramCooldownTicks;
    private int hornGoreTicks;
    private int lastBurstTick = -10;

    public CavernObsidianBeetleTitanEntity(EntityType<? extends Monster> entityType, Level level) {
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
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.STEP_HEIGHT, 1.0);
    }

    /** Deep-cavern spawn rule strictly enforcing {@code Y < 50}, solid floor, and WorldBorder. */
    public static boolean checkBeetleTitanSpawnRules(
            EntityType<CavernObsidianBeetleTitanEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (pos.getY() > MAX_SPAWN_Y || pos.getY() < MIN_SPAWN_Y
                || level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)) {
            return false;
        }
        if (!level.hasChunk(
                SectionPos.blockToSectionCoord(pos.getX()),
                SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (level.canSeeSky(pos)) {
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
        builder.define(DATA_RAM_CHARGE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new BeetleHornRamGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.12, true));
        this.goalSelector.addGoal(5, new RandomStrollGoal(this, 0.82));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 14.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public float getRamCharge() {
        return Math.clamp(this.entityData.get(DATA_RAM_CHARGE), 0.0F, 1.0F);
    }

    private void setRamCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 5.0F) * 0.2F;
        if (Math.abs(this.entityData.get(DATA_RAM_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_RAM_CHARGE, quantized);
        }
    }

    public float getHornGoreProgress(float partialTick) {
        if (this.hornGoreTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.hornGoreTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) HORN_GORE_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_HORN_GORE) {
            this.hornGoreTicks = HORN_GORE_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.hornGoreTicks > 0) {
            this.hornGoreTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.ramCooldownTicks > 0) {
                this.ramCooldownTicks--;
            }
        } else if ((this.tickCount % 9) == 0) {
            this.level().addParticle(
                    (this.tickCount & 1) == 0 ? ROSE_QUARTZ_DUST : OBSIDIAN_SHARD_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.9,
                    this.getY() + 0.72,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.9,
                    0.0, 0.014, 0.0
            );
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.hornGoreTicks = HORN_GORE_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_HORN_GORE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            double dx = living.getX() - this.getX();
            double dz = living.getZ() - this.getZ();
            double horiz = Math.max(0.001, Math.hypot(dx, dz));
            living.push((dx / horiz) * 0.55, 0.28, (dz / horiz) * 0.55);
            this.playSound(ModSoundsV2.JUGGERNAUT_SLAM.get(), 0.72F, 1.05F);
        }
        return hurt;
    }

    private void executeHornRam(ServerLevel serverLevel, LivingEntity target) {
        this.hornGoreTicks = HORN_GORE_TICKS;
        this.ramCooldownTicks = RAM_COOLDOWN_TICKS;
        setRamCharge(0.0F);
        serverLevel.broadcastEntityEvent(this, EVENT_HORN_GORE);
        this.playSound(resolveBeetleRumbleSound(), 0.92F, 0.88F);

        double dx = target.getX() - this.getX();
        double dz = target.getZ() - this.getZ();
        double horiz = Math.max(0.001, Math.hypot(dx, dz));
        this.setDeltaMovement((dx / horiz) * 0.78, 0.18, (dz / horiz) * 0.78);
        this.needsSync = true;

        if (this.distanceToSqr(target) <= 13.5) {
            target.hurtServer(serverLevel, this.damageSources().mobAttack(this), (float) (ATTACK_DAMAGE * 1.30));
            target.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 0), this);
            target.push((dx / horiz) * 0.85, 0.34, (dz / horiz) * 0.85);
        }
        if (this.tickCount - this.lastBurstTick >= 4
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            this.lastBurstTick = this.tickCount;
            serverLevel.sendParticles(ROSE_QUARTZ_DUST, this.getX(), this.getY() + 0.65, this.getZ(), 8, 0.45, 0.26, 0.45, 0.06);
            serverLevel.sendParticles(OBSIDIAN_SHARD_DUST, this.getX(), this.getY() + 0.55, this.getZ(), 6, 0.40, 0.22, 0.40, 0.05);
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_RAM_COOLDOWN, this.ramCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.ramCooldownTicks = Math.clamp(input.getIntOr(TAG_RAM_COOLDOWN, 0), 0, RAM_COOLDOWN_TICKS * 2);
    }

    private static SoundEvent resolveBeetleRumbleSound() {
        return BuiltInRegistries.SOUND_EVENT.getOptional(V7_BEETLE_RUMBLE_ID)
                .orElseGet(ModSoundsV2.JUGGERNAUT_IDLE);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return resolveBeetleRumbleSound();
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
        return ModSoundsV2.JUGGERNAUT_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.JUGGERNAUT_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.30F, 0.72F + this.random.nextFloat() * 0.14F);
    }

    private static final class BeetleHornRamGoal extends Goal {
        private static final double MIN_DIST_SQ = 6.25;
        private static final double MAX_DIST_SQ = 42.25;

        private final CavernObsidianBeetleTitanEntity beetle;
        private int windupRemaining;

        private BeetleHornRamGoal(CavernObsidianBeetleTitanEntity beetle) {
            this.beetle = beetle;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.beetle.tickCount & 3) != 0 || this.beetle.ramCooldownTicks > 0) {
                return false;
            }
            LivingEntity target = this.beetle.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double dSq = this.beetle.distanceToSqr(target);
            return dSq >= MIN_DIST_SQ && dSq <= MAX_DIST_SQ && this.beetle.hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.beetle.getTarget();
            return this.windupRemaining > 0 && target != null && target.isAlive()
                    && this.beetle.distanceToSqr(target) <= MAX_DIST_SQ * 1.4;
        }

        @Override
        public void start() {
            this.windupRemaining = RAM_WINDUP_TICKS;
            this.beetle.getNavigation().stop();
            this.beetle.setRamCharge(0.2F);
        }

        @Override
        public void stop() {
            this.windupRemaining = 0;
            this.beetle.setRamCharge(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.beetle.getTarget();
            if (target != null) {
                this.beetle.getLookControl().setLookAt(target, 30.0F, 24.0F);
            }
            this.windupRemaining--;
            this.beetle.setRamCharge(1.0F - (float) this.windupRemaining / (float) RAM_WINDUP_TICKS);
            if (this.windupRemaining <= 0 && target != null && this.beetle.level() instanceof ServerLevel sl) {
                this.beetle.executeHornRam(sl, target);
            }
        }
    }
}
