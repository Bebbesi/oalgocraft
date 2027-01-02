package com.latexcraft.v2.mob.v8.pack;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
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

/**
 * Sinister 8-segment crimson deep-cavern viper ({@code latexcraft:crimson_cavern_serpent},
 * {@code 44 HP}) spawning strictly underground ({@code Y < 52}, {@code !canSeeSky}).
 *
 * <p>Coils its crimson cobra hood before striking in a venomous crimson-goo lunge that inflicts
 * Poison, Weakness, and black goo coating. Strictly zero-GC hot path.
 */
public final class CrimsonCavernSerpentEntity extends Monster {

    public static final String ENTITY_ID = "crimson_cavern_serpent";

    public static final double MAX_HEALTH = 44.0;
    public static final double ARMOR = 6.0;
    public static final double KNOCKBACK_RESISTANCE = 0.45;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double ATTACK_DAMAGE = 8.5;
    public static final double FOLLOW_RANGE = 28.0;

    public static final int MIN_SPAWN_Y = 6;
    public static final int MAX_SPAWN_Y = 51; // strictly Y < 52
    public static final int COIL_WINDUP_TICKS = 14;
    public static final int STRIKE_ANIM_TICKS = 16;

    private static final byte EVENT_FANG_STRIKE = 4;

    private static final DustParticleOptions CRIMSON_VENOM_DUST = new DustParticleOptions(0xE43456, 0.92F);
    private static final DustParticleOptions AMBER_EYE_DUST = new DustParticleOptions(0xE4AC36, 0.72F);

    private static final EntityDataAccessor<Float> DATA_COIL_CHARGE =
            SynchedEntityData.defineId(CrimsonCavernSerpentEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private int strikeAnimTicks;
    private int lastBurstTick = -10;

    public CrimsonCavernSerpentEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 12;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.0);
    }

    /** Strictly underground Y < 52 cavern spawn predicate reusing ThreadLocal MutableBlockPos. */
    public static boolean checkCavernSerpentSpawnRules(
            EntityType<CrimsonCavernSerpentEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        int y = pos.getY();
        if (y < MIN_SPAWN_Y || y > MAX_SPAWN_Y) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (level.canSeeSky(pos) || !level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos below = SPAWN_CHECK_POS.get();
        below.set(pos.getX(), y - 1, pos.getZ());
        if (level.isOutsideBuildHeight(below)) {
            return false;
        }
        BlockState floor = level.getBlockState(below);
        return !floor.isAir() && floor.getFluidState().isEmpty();
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_COIL_CHARGE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new SerpentCobraStrikeGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.15, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 16.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    public float getCoilCharge() {
        return Math.clamp(this.entityData.get(DATA_COIL_CHARGE), 0.0F, 1.0F);
    }

    private void setCoilCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 4.0F) * 0.25F);
        if (Math.abs(this.entityData.get(DATA_COIL_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_COIL_CHARGE, quantized);
        }
    }

    public float getStrikeProgress(float partialTick) {
        if (this.strikeAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.strikeAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) STRIKE_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_FANG_STRIKE) {
            this.strikeAnimTicks = STRIKE_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.strikeAnimTicks > 0) {
            this.strikeAnimTicks--;
        }
        if (this.level().isClientSide() && (this.tickCount % 9) == 0) {
            this.level().addParticle(
                    getCoilCharge() > 0.25F ? CRIMSON_VENOM_DUST : AMBER_EYE_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.45,
                    this.getY() + 0.45,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.45,
                    0.0, 0.025, 0.0);
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.strikeAnimTicks = STRIKE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_FANG_STRIKE);
        boolean hit = super.doHurtTarget(serverLevel, target);
        if (hit && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 120, 0);
            living.addEffect(new MobEffectInstance(MobEffects.POISON, 80, 0), this);
            living.addEffect(new MobEffectInstance(MobEffects.WEAKNESS, 60, 0), this);
            serverLevel.playSound(null, this.blockPosition(), ModSoundsV2.V5_ANGLER_SNAP.get(),
                    SoundSource.HOSTILE, 0.78F, 1.18F);
        }
        return hit;
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 6) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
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
        return ModSoundsV2.V3_CAVE_LURKER_SCREECH.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V3_CAVE_LURKER_SCREECH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(), 0.25F, 1.22F);
    }

    /** Telegraphed cobra-coil into venomous lunge strike (zero-GC scalar math). */
    private static final class SerpentCobraStrikeGoal extends Goal {
        private final CrimsonCavernSerpentEntity serpent;
        private int cooldown = 45;
        private int windupTicks;

        SerpentCobraStrikeGoal(CrimsonCavernSerpentEntity serpent) {
            this.serpent = serpent;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.cooldown > 0) {
                this.cooldown--;
                return false;
            }
            LivingEntity target = this.serpent.getTarget();
            if (target == null || !target.isAlive() || !this.serpent.onGround()) {
                return false;
            }
            double distSq = this.serpent.distanceToSqr(target);
            return distSq >= 9.0 && distSq <= 64.0 && this.serpent.getSensing().hasLineOfSight(target);
        }

        @Override
        public void start() {
            this.windupTicks = COIL_WINDUP_TICKS;
            this.serpent.getNavigation().stop();
            this.serpent.setCoilCharge(0.25F);
            if (this.serpent.level() instanceof ServerLevel sl) {
                sl.playSound(null, this.serpent.blockPosition(), ModSoundsV2.V3_CAVE_LURKER_SCREECH.get(),
                        SoundSource.HOSTILE, 0.95F, 1.32F);
            }
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.serpent.getTarget();
            return this.windupTicks > 0 && target != null && target.isAlive();
        }

        @Override
        public void tick() {
            LivingEntity target = this.serpent.getTarget();
            if (target == null) {
                this.windupTicks = 0;
                return;
            }
            this.serpent.getLookControl().setLookAt(target, 35.0F, 30.0F);
            this.windupTicks--;
            this.serpent.setCoilCharge(1.0F - (this.windupTicks / (float) COIL_WINDUP_TICKS));

            if (this.windupTicks == 0) {
                double dx = target.getX() - this.serpent.getX();
                double dz = target.getZ() - this.serpent.getZ();
                double dist = Math.max(0.4, Math.hypot(dx, dz));
                this.serpent.push((dx / dist) * 0.92, 0.34, (dz / dist) * 0.92);
                this.serpent.strikeAnimTicks = STRIKE_ANIM_TICKS;
                if (this.serpent.level() instanceof ServerLevel sl) {
                    sl.broadcastEntityEvent(this.serpent, EVENT_FANG_STRIKE);
                    if (this.serpent.canEmitServerBurst()
                            && sl.hasNearbyAlivePlayer(this.serpent.getX(), this.serpent.getY(), this.serpent.getZ(), 48.0)) {
                        sl.sendParticles(CRIMSON_VENOM_DUST, this.serpent.getX(), this.serpent.getY() + 0.55,
                                this.serpent.getZ(), 6, 0.35, 0.25, 0.35, 0.05);
                    }
                }
            }
        }

        @Override
        public void stop() {
            this.serpent.setCoilCharge(0.0F);
            this.cooldown = 75 + this.serpent.random.nextInt(45);
        }
    }
}
