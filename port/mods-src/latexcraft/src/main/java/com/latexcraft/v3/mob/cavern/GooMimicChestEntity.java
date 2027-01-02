package com.latexcraft.v3.mob.cavern;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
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
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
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
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;

/**
 * Goo Mimic Chest ({@code latexcraft:v3_goo_mimic_chest}): disguised glossy black-steel subterranean
 * vault chest ({@code 46 HP}) that sits flush and motionless in deep caverns &amp; underground
 * dungeons until an explorer approaches, interacts, or strikes — springing open into a snapping,
 * toothy obsidian-goo maw supported by 4 articulated latex legs and guarding generous mineral/relic
 * loot.
 *
 * <p>100% dedicated-server safe, zero-GC hot path, and {@link LatexSoundThrottle}-guarded audio.
 */
public final class GooMimicChestEntity extends Monster {

    public static final String ENTITY_ID = CavernMobsIdsV3.GOO_MIMIC_CHEST;

    public static final double MAX_HEALTH = 46.0;
    public static final double ARMOR = 10.0;
    public static final double ARMOR_TOUGHNESS = 2.0;
    public static final double MOVEMENT_SPEED = 0.27;
    public static final double ATTACK_DAMAGE = 9.0;
    public static final double FOLLOW_RANGE = 20.0;
    public static final double KNOCKBACK_RESISTANCE = 0.75;

    public static final double AMBUSH_TRIGGER_RANGE = 4.2;
    public static final double AMBUSH_SNEAK_TRIGGER_RANGE = 3.0;
    public static final int UNFOLD_DURATION_TICKS = 12;
    public static final int CHOMP_ANIM_TICKS = 12;
    public static final int HOP_COOLDOWN_TICKS = 55;
    public static final int REDISGUISE_IDLE_TICKS = 160;
    public static final int HIT_COATING_TICKS = 160;
    public static final int HIT_SLOWNESS_TICKS = 60;

    private static final byte EVENT_CHOMP = 4;
    private static final byte EVENT_UNFOLD = 61;
    private static final byte EVENT_HOP = 62;

    private static final String TAG_DISGUISED = "Disguised";
    private static final String TAG_HOP_COOLDOWN = "HopCooldown";
    private static final String TAG_IDLE_TICKS = "IdleSinceTarget";

    private static final DustParticleOptions MAW_ROSE_DUST = new DustParticleOptions(0xE84498, 0.86F);
    private static final DustParticleOptions VAULT_OBSIDIAN_DUST = new DustParticleOptions(0x1E1828, 0.92F);

    private static final EntityDataAccessor<Boolean> DATA_DISGUISED =
            SynchedEntityData.defineId(GooMimicChestEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_UNFOLD_PROGRESS =
            SynchedEntityData.defineId(GooMimicChestEntity.class, EntityDataSerializers.FLOAT);

    private int hopCooldownTicks;
    private int chompAnimTicks;
    private int hopAnimTicks;
    private int unfoldTicks;
    private int idleWithoutTargetTicks;
    private int lastBurstTick = -10;

    public GooMimicChestEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 15;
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

    /** Deep cavern spawn rule enforcing non-Peaceful, altitude {@code -58..48}, and 2-block clearance. */
    public static boolean checkMimicChestSpawnRules(
            EntityType<GooMimicChestEntity> entityType,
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

    /** Snaps any yaw angle to the nearest 90-degree cardinal alignment for flush vault disguise. */
    public static float snapToCardinalYaw(float yaw) {
        return Math.round(yaw / 90.0F) * 90.0F;
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_DISGUISED, Boolean.TRUE);
        builder.define(DATA_UNFOLD_PROGRESS, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new MimicSnapHopGoal(this));
        this.goalSelector.addGoal(2, new MimicMeleeGoal(this));
        this.goalSelector.addGoal(5, new MimicStrollGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isDisguised() {
        return this.entityData.get(DATA_DISGUISED);
    }

    public float getUnfoldProgress() {
        return Math.clamp(this.entityData.get(DATA_UNFOLD_PROGRESS), 0.0F, 1.0F);
    }

    private void setUnfoldProgress(float value) {
        float clamped = Math.clamp(value, 0.0F, 1.0F);
        float quantized = clamped <= 0.01F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 6.0F) / 6.0F);
        if (Math.abs(this.entityData.get(DATA_UNFOLD_PROGRESS) - quantized) >= 0.01F) {
            this.entityData.set(DATA_UNFOLD_PROGRESS, quantized);
        }
    }

    public float getChompProgress(float partialTick) {
        if (this.chompAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.chompAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) CHOMP_ANIM_TICKS), 0.0F, 1.0F);
    }

    public float getHopProgress(float partialTick) {
        if (this.hopAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.hopAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / 12.0F), 0.0F, 1.0F);
    }

    /** Springs the disguised black-steel vault open into full ambush maw mode against {@code prey}. */
    public void wakeFromDisguise(LivingEntity prey) {
        boolean wasDisguised = isDisguised();
        if (wasDisguised) {
            this.entityData.set(DATA_DISGUISED, Boolean.FALSE);
            this.unfoldTicks = 1;
            this.setUnfoldProgress(0.2F);
        }
        this.idleWithoutTargetTicks = 0;
        if (prey != null && prey.isAlive()) {
            this.setTarget(prey);
        }
        if (wasDisguised && this.level() instanceof ServerLevel sl) {
            this.chompAnimTicks = CHOMP_ANIM_TICKS;
            sl.broadcastEntityEvent(this, EVENT_UNFOLD);
            sl.broadcastEntityEvent(this, EVENT_CHOMP);
            this.playSound(ModCavernMobsV3.SOUND_MIMIC_CHEST_UNFOLD.get(), 0.72F, 0.96F + this.random.nextFloat() * 0.10F);
            emitCappedMawBurst(sl, this.getX(), this.getY() + 0.65, this.getZ(), 10);
        }
    }

    private void enterDisguise() {
        this.entityData.set(DATA_DISGUISED, Boolean.TRUE);
        this.unfoldTicks = 0;
        this.setUnfoldProgress(0.0F);
        this.setTarget(null);
        this.getNavigation().stop();
        float snapped = snapToCardinalYaw(this.getYRot());
        this.setYRot(snapped);
        this.yBodyRot = snapped;
        this.yHeadRot = snapped;
        this.setXRot(0.0F);
    }

    @Override
    protected InteractionResult mobInteract(Player player, InteractionHand hand) {
        if (player != null && isDisguised() && !player.isCreative() && !player.isSpectator()) {
            if (!this.level().isClientSide()) {
                this.wakeFromDisguise(player);
            }
            return InteractionResult.SUCCESS;
        }
        return super.mobInteract(player, hand);
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean wasDisguised = isDisguised();
        // Armored black-steel lid mitigates the initial ambush strike before springing open
        float effectiveDamage = wasDisguised ? amount * 0.65F : amount;
        boolean hurt = super.hurtServer(serverLevel, source, effectiveDamage);
        if (hurt && wasDisguised) {
            LivingEntity attacker = source.getEntity() instanceof LivingEntity living ? living : null;
            this.wakeFromDisguise(attacker);
        }
        return hurt;
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_CHOMP) {
            this.chompAnimTicks = CHOMP_ANIM_TICKS;
        } else if (id == EVENT_UNFOLD) {
            this.chompAnimTicks = CHOMP_ANIM_TICKS;
        } else if (id == EVENT_HOP) {
            this.hopAnimTicks = 12;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.chompAnimTicks > 0) {
            this.chompAnimTicks--;
        }
        if (this.hopAnimTicks > 0) {
            this.hopAnimTicks--;
        }

        if (this.level().isClientSide()) {
            spawnClientParticles();
            return;
        }

        if (this.hopCooldownTicks > 0) {
            this.hopCooldownTicks--;
        }

        if (isDisguised()) {
            this.getNavigation().stop();
            float snapped = snapToCardinalYaw(this.getYRot());
            this.setYRot(snapped);
            this.yBodyRot = snapped;
            this.yHeadRot = snapped;
            this.setXRot(0.0F);
            this.setDeltaMovement(0.0, this.getDeltaMovement().y, 0.0);

            if ((this.tickCount % 5) == 0) {
                Player nearest = this.level().getNearestPlayer(this, AMBUSH_TRIGGER_RANGE);
                if (nearest != null && nearest.isAlive() && !nearest.isCreative() && !nearest.isSpectator()) {
                    double limit = nearest.isCrouching() ? AMBUSH_SNEAK_TRIGGER_RANGE : AMBUSH_TRIGGER_RANGE;
                    if (this.distanceToSqr(nearest) <= limit * limit && this.hasLineOfSight(nearest)) {
                        this.wakeFromDisguise(nearest);
                    }
                }
            }
            return;
        }

        // Ramp unfold progress 0 -> 1 smoothly after springing open
        if (this.unfoldTicks < UNFOLD_DURATION_TICKS) {
            this.unfoldTicks++;
            this.setUnfoldProgress((float) this.unfoldTicks / (float) UNFOLD_DURATION_TICKS);
        } else {
            this.setUnfoldProgress(1.0F);
        }

        LivingEntity target = this.getTarget();
        if (target == null || !target.isAlive() || this.distanceToSqr(target) > 576.0) {
            this.idleWithoutTargetTicks++;
            if (this.idleWithoutTargetTicks >= REDISGUISE_IDLE_TICKS && this.onGround()) {
                this.enterDisguise();
            }
        } else {
            this.idleWithoutTargetTicks = 0;
        }
    }

    private void spawnClientParticles() {
        if (isDisguised()) {
            // Subtle rare glint telltale so observant players can spot a mimic vault
            if ((this.tickCount % 48) == 0) {
                this.level().addParticle(
                        MAW_ROSE_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.45,
                        this.getY() + 0.62,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.45,
                        0.0, 0.01, 0.0
                );
            }
            return;
        }
        if ((this.tickCount % 8) == 0) {
            this.level().addParticle(
                    ((this.tickCount / 8) & 1) == 0 ? MAW_ROSE_DUST : VAULT_OBSIDIAN_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.70,
                    this.getY() + 0.55 + this.random.nextDouble() * 0.30,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.70,
                    0.0, 0.018, 0.0
            );
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.chompAnimTicks = CHOMP_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_CHOMP);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
            emitCappedMawBurst(serverLevel, living.getX(), living.getY() + living.getBbHeight() * 0.5, living.getZ(), 8);
        }
        return hurt;
    }

    private void emitCappedMawBurst(ServerLevel serverLevel, double cx, double cy, double cz, int total) {
        if (this.tickCount - this.lastBurstTick < 4
                || !serverLevel.hasNearbyAlivePlayer(cx, cy, cz, 48.0)) {
            return;
        }
        this.lastBurstTick = this.tickCount;
        int capped = Math.clamp(total, 2, 12);
        int roseCount = (capped + 1) / 2;
        int obsCount = capped - roseCount;
        serverLevel.sendParticles(MAW_ROSE_DUST, cx, cy, cz, roseCount, 0.38, 0.25, 0.38, 0.06);
        serverLevel.sendParticles(VAULT_OBSIDIAN_DUST, cx, cy, cz, obsCount, 0.36, 0.22, 0.36, 0.05);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putBoolean(TAG_DISGUISED, isDisguised());
        output.putInt(TAG_HOP_COOLDOWN, this.hopCooldownTicks);
        output.putInt(TAG_IDLE_TICKS, this.idleWithoutTargetTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        boolean disguised = input.getBooleanOr(TAG_DISGUISED, true);
        this.entityData.set(DATA_DISGUISED, disguised);
        this.unfoldTicks = disguised ? 0 : UNFOLD_DURATION_TICKS;
        this.setUnfoldProgress(disguised ? 0.0F : 1.0F);
        this.hopCooldownTicks = Math.clamp(input.getIntOr(TAG_HOP_COOLDOWN, 0), 0, HOP_COOLDOWN_TICKS * 2);
        this.idleWithoutTargetTicks = Math.clamp(input.getIntOr(TAG_IDLE_TICKS, 0), 0, REDISGUISE_IDLE_TICKS);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModCavernMobsV3.SOUND_MIMIC_CHEST_IDLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 340;
    }

    @Override
    public void playAmbientSound() {
        if (!isDisguised() && LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.60F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModCavernMobsV3.SOUND_MIMIC_CHEST_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModCavernMobsV3.SOUND_MIMIC_CHEST_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        if (!isDisguised()) {
            this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.28F, 0.88F + this.random.nextFloat() * 0.16F);
        }
    }

    private static final class MimicMeleeGoal extends MeleeAttackGoal {
        private final GooMimicChestEntity mimic;

        private MimicMeleeGoal(GooMimicChestEntity mimic) {
            super(mimic, 1.18, true);
            this.mimic = mimic;
        }

        @Override
        public boolean canUse() {
            return !this.mimic.isDisguised() && super.canUse();
        }

        @Override
        public boolean canContinueToUse() {
            return !this.mimic.isDisguised() && super.canContinueToUse();
        }
    }

    private static final class MimicStrollGoal extends WaterAvoidingRandomStrollGoal {
        private final GooMimicChestEntity mimic;

        private MimicStrollGoal(GooMimicChestEntity mimic) {
            super(mimic, 0.78);
            this.mimic = mimic;
        }

        @Override
        public boolean canUse() {
            return !this.mimic.isDisguised() && super.canUse();
        }

        @Override
        public boolean canContinueToUse() {
            return !this.mimic.isDisguised() && super.canContinueToUse();
        }
    }

    /** Short snapping ambush leap that closes mid-range gaps once unfolded. */
    private static final class MimicSnapHopGoal extends Goal {
        private static final double MIN_DIST_SQ = 6.25;
        private static final double MAX_DIST_SQ = 49.0;

        private final GooMimicChestEntity mimic;

        private MimicSnapHopGoal(GooMimicChestEntity mimic) {
            this.mimic = mimic;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.JUMP, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.mimic.isDisguised()
                    || (this.mimic.tickCount & 3) != 0
                    || this.mimic.hopCooldownTicks > 0
                    || !this.mimic.onGround()) {
                return false;
            }
            LivingEntity target = this.mimic.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.mimic.distanceToSqr(target);
            return distSq >= MIN_DIST_SQ && distSq <= MAX_DIST_SQ && this.mimic.hasLineOfSight(target);
        }

        @Override
        public void start() {
            LivingEntity target = this.mimic.getTarget();
            if (target == null) {
                return;
            }
            double dx = target.getX() - this.mimic.getX();
            double dz = target.getZ() - this.mimic.getZ();
            double horiz = Math.max(0.001, Math.hypot(dx, dz));
            this.mimic.getLookControl().setLookAt(target, 40.0F, 30.0F);
            this.mimic.setDeltaMovement((dx / horiz) * 0.62, 0.38, (dz / horiz) * 0.62);
            this.mimic.hopCooldownTicks = HOP_COOLDOWN_TICKS;
            this.mimic.hopAnimTicks = 12;
            this.mimic.chompAnimTicks = CHOMP_ANIM_TICKS;
            if (this.mimic.level() instanceof ServerLevel sl) {
                sl.broadcastEntityEvent(this.mimic, EVENT_HOP);
                sl.broadcastEntityEvent(this.mimic, EVENT_CHOMP);
                this.mimic.playSound(ModCavernMobsV3.SOUND_MIMIC_CHEST_UNFOLD.get(), 0.62F, 1.12F);
            }
        }
    }
}
