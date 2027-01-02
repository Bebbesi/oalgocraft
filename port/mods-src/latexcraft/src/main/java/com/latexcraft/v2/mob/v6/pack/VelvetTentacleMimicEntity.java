package com.latexcraft.v2.mob.v6.pack;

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
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.damagesource.DamageSource;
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
 * Velvet Tentacle Mimic ({@code latexcraft:velvet_tentacle_mimic}): forest and ruins ambush
 * tentacle horror ({@code 40 HP}) that disguises itself as a closed velvety botanical bud until
 * prey nears, then unfurls 4 articulated 3-segment whipping tendrils to snare victims.
 */
public final class VelvetTentacleMimicEntity extends Monster {
    public static final String ENTITY_ID = "velvet_tentacle_mimic";

    public static final double MAX_HEALTH = 40.0;
    public static final double ARMOR = 6.0;
    public static final double MOVEMENT_SPEED = 0.27;
    public static final double ATTACK_DAMAGE = 7.5;
    public static final double FOLLOW_RANGE = 22.0;
    public static final double KNOCKBACK_RESISTANCE = 0.60;

    public static final int SNARE_CHARGE_TICKS = 14;
    public static final int SNARE_COOLDOWN_TICKS = 90;
    public static final int LASH_ANIM_TICKS = 14;

    private static final byte EVENT_TENTACLE_LASH = 4;
    private static final String TAG_SNARE_COOLDOWN = "SnareCooldown";

    private static final DustParticleOptions VELVET_ROSE_DUST =
            new DustParticleOptions(0xF048A6, 0.88F);
    private static final DustParticleOptions MIMIC_PLUM_DUST =
            new DustParticleOptions(0x9C32E8, 0.80F);

    private static final EntityDataAccessor<Float> DATA_UNFURL =
            SynchedEntityData.defineId(VelvetTentacleMimicEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private int snareCooldownTicks;
    private int lashAnimTicks;
    private int lastBurstTick = -10;

    public VelvetTentacleMimicEntity(EntityType<? extends Monster> entityType, Level level) {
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

    public static boolean checkMimicSpawnRules(
            EntityType<VelvetTentacleMimicEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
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
        builder.define(DATA_UNFURL, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new MimicTentacleSnareGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.12, true));
        this.goalSelector.addGoal(5, new RandomStrollGoal(this, 0.72));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    /** Returns {@code 0.0} when disguised as a dormant bud, {@code 1.0} when fully unfurled. */
    public float getUnfurlRatio() {
        return Math.clamp(this.entityData.get(DATA_UNFURL), 0.0F, 1.0F);
    }

    private void setUnfurlRatio(float val) {
        float clamped = Math.clamp(val, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 5.0F) * 0.2F;
        if (Math.abs(this.entityData.get(DATA_UNFURL) - quantized) >= 0.01F) {
            this.entityData.set(DATA_UNFURL, quantized);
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
        if (id == EVENT_TENTACLE_LASH) {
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
                LivingEntity target = this.getTarget();
                boolean active = target != null && target.isAlive() && this.distanceToSqr(target) <= 16.0 * 16.0;
                float current = getUnfurlRatio();
                setUnfurlRatio(active ? Math.min(1.0F, current + 0.4F) : Math.max(0.0F, current - 0.2F));
            }
        } else if ((this.tickCount % 9) == 0 && getUnfurlRatio() > 0.2F) {
            this.level().addParticle(
                    (this.tickCount & 1) == 0 ? VELVET_ROSE_DUST : MIMIC_PLUM_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.70,
                    this.getY() + 1.05,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.70,
                    0.0,
                    0.020,
                    0.0
            );
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.lashAnimTicks = LASH_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_TENTACLE_LASH);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 100, 0);
            this.playSound(ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(), 0.78F, 0.92F + this.random.nextFloat() * 0.14F);
        }
        return hurt;
    }

    private void executeTentacleSnare(ServerLevel serverLevel, LivingEntity target) {
        this.lashAnimTicks = LASH_ANIM_TICKS;
        this.snareCooldownTicks = SNARE_COOLDOWN_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_TENTACLE_LASH);
        this.playSound(ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(), 0.90F, 0.85F);

        double dx = this.getX() - target.getX();
        double dz = this.getZ() - target.getZ();
        double horiz = Math.max(0.001, Math.hypot(dx, dz));
        if (horiz <= 7.0) {
            target.hurtServer(serverLevel, this.damageSources().mobAttack(this), (float) (ATTACK_DAMAGE * 0.90));
            ModEffectsV2.applyBlackGooCoating(target, 120, 0);
            ModEffectsV2.applyRubberBound(target, 50, 0, this.position());
            // Gentle inward snare pull (scalar math, zero extra Vec3 allocations)
            target.push((dx / horiz) * 0.42, 0.16, (dz / horiz) * 0.42);
        }
        if (this.tickCount - this.lastBurstTick >= 4
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            this.lastBurstTick = this.tickCount;
            serverLevel.sendParticles(VELVET_ROSE_DUST, this.getX(), this.getY() + 1.1, this.getZ(), 6, 0.45, 0.30, 0.45, 0.06);
            serverLevel.sendParticles(MIMIC_PLUM_DUST, target.getX(), target.getY() + 0.9, target.getZ(), 5, 0.35, 0.25, 0.35, 0.05);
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
        this.snareCooldownTicks = Math.clamp(input.getIntOr(TAG_SNARE_COOLDOWN, 0), 0, SNARE_COOLDOWN_TICKS * 2);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get();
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
        return ModSoundsV2.PROWLER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.PROWLER_DEATH.get();
    }

    private static final class MimicTentacleSnareGoal extends Goal {
        private static final double MIN_DIST_SQ = 6.25;
        private static final double MAX_DIST_SQ = 49.0;

        private final VelvetTentacleMimicEntity mimic;
        private int windupTicks;

        private MimicTentacleSnareGoal(VelvetTentacleMimicEntity mimic) {
            this.mimic = mimic;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.mimic.tickCount & 3) != 0 || this.mimic.snareCooldownTicks > 0) {
                return false;
            }
            LivingEntity target = this.mimic.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double dSq = this.mimic.distanceToSqr(target);
            return dSq >= MIN_DIST_SQ && dSq <= MAX_DIST_SQ && this.mimic.hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.mimic.getTarget();
            return this.windupTicks > 0 && target != null && target.isAlive()
                    && this.mimic.distanceToSqr(target) <= MAX_DIST_SQ * 1.3;
        }

        @Override
        public void start() {
            this.windupTicks = SNARE_CHARGE_TICKS;
            this.mimic.getNavigation().stop();
            this.mimic.setUnfurlRatio(1.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.mimic.getTarget();
            if (target != null) {
                this.mimic.getLookControl().setLookAt(target, 30.0F, 30.0F);
            }
            this.windupTicks--;
            if (this.windupTicks <= 0 && target != null && this.mimic.level() instanceof ServerLevel sl) {
                this.mimic.executeTentacleSnare(sl, target);
            }
        }
    }
}
