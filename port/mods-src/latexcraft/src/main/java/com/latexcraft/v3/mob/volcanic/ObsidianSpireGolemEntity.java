package com.latexcraft.v3.mob.volcanic;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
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
 * Obsidian Spire Golem ({@code latexcraft:v3_obsidian_spire_golem}, {@code 68 HP}, fire &amp;
 * Molten Black Latex immune, {@code spawn_costs}-throttled).
 *
 * <p>Towering jagged obsidian-rubber sentinel cracked with glowing magma fissures. Delivers heavy
 * telegraphed obsidian seismic slams that launch targets backward with molten-ember shockwaves,
 * entering an overheated incandescent fissure state below 45% HP.
 *
 * <p>Strictly dedicated-server safe and zero-GC in hot paths.
 */
public class ObsidianSpireGolemEntity extends Monster {

    public static final String ENTITY_ID = VolcanicMobsIds.V3_OBSIDIAN_SPIRE_GOLEM;

    public static final double MAX_HEALTH = 68.0;
    public static final double ARMOR = 10.0;
    public static final double ARMOR_TOUGHNESS = 3.0;
    public static final double KNOCKBACK_RESISTANCE = 0.85;
    public static final double MOVEMENT_SPEED = 0.21;
    public static final double ATTACK_DAMAGE = 9.5;
    public static final double ATTACK_KNOCKBACK = 1.4;
    public static final double FOLLOW_RANGE = 26.0;

    public static final int SLAM_TOTAL_TICKS = 26;
    public static final int SLAM_IMPACT_TICK = 10;
    public static final int POST_SLAM_RECOVERY_TICKS = 18;
    public static final int MELEE_SWING_TICKS = 14;
    public static final double SLAM_RADIUS = 4.6;
    public static final float SLAM_BASE_DAMAGE = 10.5F;

    private static final String TAG_POST_SLAM_RECOVERY = "SpirePostSlamRecovery";

    private static final EntityDataAccessor<Integer> DATA_SLAM_TIMER =
            SynchedEntityData.defineId(ObsidianSpireGolemEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_SWING_TIMER =
            SynchedEntityData.defineId(ObsidianSpireGolemEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Boolean> DATA_OVERHEATED =
            SynchedEntityData.defineId(ObsidianSpireGolemEntity.class, EntityDataSerializers.BOOLEAN);

    private static final DustParticleOptions OBSIDIAN_SHARD_DUST = new DustParticleOptions(0x1E1626, 1.25F);
    private static final DustParticleOptions MAGMA_CRACK_DUST = new DustParticleOptions(0xE67422, 1.12F);
    private static final DustParticleOptions CRIMSON_FLARE_DUST = new DustParticleOptions(0xD82852, 0.96F);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private int postSlamRecoveryTicks;

    public ObsidianSpireGolemEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 18;
        VolcanicImmunityHelper.configureVolcanicPathing(this);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.ATTACK_KNOCKBACK, ATTACK_KNOCKBACK)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.2);
    }

    /** Requires solid volcanic ground with 3 blocks of vertical headroom for its towering frame. */
    public static boolean checkSpireGolemSpawnRules(
            EntityType<ObsidianSpireGolemEntity> entityType,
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
        BlockPos.MutableBlockPos cursor = SPAWN_CHECK_POS.get();
        cursor.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(cursor)) {
            return false;
        }
        BlockState floor = level.getBlockState(cursor);
        if (floor.getCollisionShape(level, cursor).isEmpty() || !floor.getFluidState().isEmpty()) {
            return false;
        }
        for (int dy = 0; dy < 3; dy++) {
            cursor.set(pos.getX(), pos.getY() + dy, pos.getZ());
            if (level.isOutsideBuildHeight(cursor) || !level.getBlockState(cursor).isAir()) {
                return false;
            }
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_SLAM_TIMER, 0);
        builder.define(DATA_SWING_TIMER, 0);
        builder.define(DATA_OVERHEATED, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new ObsidianHeavySlamGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.05, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.72));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public boolean fireImmune() {
        return true;
    }

    @Override
    public boolean isInvulnerableTo(ServerLevel level, DamageSource source) {
        return VolcanicImmunityHelper.isFireOrMoltenDamage(source) || super.isInvulnerableTo(level, source);
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientFissureEmbers();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);

        int slam = this.entityData.get(DATA_SLAM_TIMER);
        if (slam > 0) {
            slam--;
            setSlamTimer(slam);
            if (slam > SLAM_IMPACT_TICK && (slam % 4) == 0) {
                spawnSlamTelegraphRing(serverLevel, slam);
            } else if (slam == SLAM_IMPACT_TICK) {
                executeHeavySlamImpact(serverLevel);
                this.postSlamRecoveryTicks = POST_SLAM_RECOVERY_TICKS;
            }
        }
        if (this.postSlamRecoveryTicks > 0) {
            this.postSlamRecoveryTicks--;
        }

        int swing = this.entityData.get(DATA_SWING_TIMER);
        if (swing > 0) {
            setSwingTimer(swing - 1);
        }

        boolean overheated = this.getHealth() <= this.getMaxHealth() * 0.45F || slam > SLAM_IMPACT_TICK;
        setOverheated(overheated);
    }

    private void setSlamTimer(int ticks) {
        int clamped = Math.max(0, ticks);
        if (this.entityData.get(DATA_SLAM_TIMER) != clamped) {
            this.entityData.set(DATA_SLAM_TIMER, clamped);
        }
    }

    private void setSwingTimer(int ticks) {
        int clamped = Math.max(0, ticks);
        if (this.entityData.get(DATA_SWING_TIMER) != clamped) {
            this.entityData.set(DATA_SWING_TIMER, clamped);
        }
    }

    private void setOverheated(boolean overheated) {
        if (this.entityData.get(DATA_OVERHEATED) != overheated) {
            this.entityData.set(DATA_OVERHEATED, overheated);
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (getSlamTimerTicks() > 0 || this.postSlamRecoveryTicks > 6) {
            return false;
        }
        setSwingTimer(MELEE_SWING_TICKS);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 130, 0);
            living.igniteForSeconds(2.0F);
            double dx = living.getX() - this.getX();
            double dz = living.getZ() - this.getZ();
            double hDist = Math.max(0.35, Math.hypot(dx, dz));
            living.push((dx / hDist) * 0.72, 0.32, (dz / hDist) * 0.72);

            if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                serverLevel.sendParticles(
                        MAGMA_CRACK_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.55,
                        living.getZ(),
                        6, 0.28, 0.24, 0.28, 0.05
                );
            }
        }
        return hurt;
    }

    private void beginHeavySlam(ServerLevel serverLevel) {
        setSlamTimer(SLAM_TOTAL_TICKS);
        setOverheated(true);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY() + 1.8,
                this.getZ(),
                ModSoundsV2.GOO_VENT_HISS.get(),
                SoundSource.HOSTILE,
                0.60F,
                0.74F
        );
        if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            serverLevel.sendParticles(
                    ParticleTypes.SMOKE,
                    this.getX(),
                    this.getY() + 2.35,
                    this.getZ(),
                    6, 0.45, 0.22, 0.45, 0.03
            );
        }
    }

    private void spawnSlamTelegraphRing(ServerLevel serverLevel, int remainingTicks) {
        if (!serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            return;
        }
        float frac = Math.clamp(
                (float) (SLAM_TOTAL_TICKS - remainingTicks) / (float) (SLAM_TOTAL_TICKS - SLAM_IMPACT_TICK),
                0.0F, 1.0F);
        double ringRadius = 1.2 + (SLAM_RADIUS - 1.2) * frac;
        for (int i = 0; i < 8; i++) {
            double ang = (Math.PI * 2.0 * i) / 8.0 + frac * 0.6;
            serverLevel.sendParticles(
                    MAGMA_CRACK_DUST,
                    this.getX() + Math.cos(ang) * ringRadius,
                    this.getY() + 0.14,
                    this.getZ() + Math.sin(ang) * ringRadius,
                    1, 0.05, 0.03, 0.05, 0.01
            );
        }
    }

    private void executeHeavySlamImpact(ServerLevel serverLevel) {
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY(),
                this.getZ(),
                ModSoundsV2.V5_COLOSSUS_SLAM.get(),
                SoundSource.HOSTILE,
                0.72F,
                0.82F + this.random.nextFloat() * 0.12F
        );
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY(),
                this.getZ(),
                ModSoundsV2.GRATE_CLANK.get(),
                SoundSource.HOSTILE,
                0.55F,
                0.60F
        );

        if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 56.0)) {
            for (int i = 0; i < 14; i++) {
                double ang = (Math.PI * 2.0 * i) / 14.0;
                double rx = this.getX() + Math.cos(ang) * (SLAM_RADIUS * 0.78);
                double rz = this.getZ() + Math.sin(ang) * (SLAM_RADIUS * 0.78);
                DustParticleOptions dust = (i & 1) == 0 ? MAGMA_CRACK_DUST : OBSIDIAN_SHARD_DUST;
                serverLevel.sendParticles(dust, rx, this.getY() + 0.30, rz, 1, 0.14, 0.16, 0.14, 0.06);
            }
            serverLevel.sendParticles(
                    ParticleTypes.LAVA,
                    this.getX(),
                    this.getY() + 0.45,
                    this.getZ(),
                    4, 0.85, 0.25, 0.85, 0.04
            );
        }

        AABB box = this.getBoundingBox().inflate(SLAM_RADIUS, 2.1, SLAM_RADIUS);
        for (LivingEntity victim : serverLevel.getEntitiesOfClass(LivingEntity.class, box)) {
            if (!isSlamVictim(victim)) {
                continue;
            }
            double dist = Math.sqrt(this.distanceToSqr(victim));
            float damage = VolcanicImmunityHelper.computeSlamDamage(SLAM_BASE_DAMAGE, dist, SLAM_RADIUS);
            if (damage <= 0.0F) {
                continue;
            }
            if (victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), damage)) {
                ModEffectsV2.applyBlackGooCoating(victim, 150, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 45, 0), this);
                victim.igniteForSeconds(2.5F);
                double dx = victim.getX() - this.getX();
                double dz = victim.getZ() - this.getZ();
                double hDist = Math.max(0.4, Math.hypot(dx, dz));
                float scale = damage / SLAM_BASE_DAMAGE;
                victim.push((dx / hDist) * 1.15 * scale, 0.44, (dz / hDist) * 1.15 * scale);
            }
        }
    }

    private boolean isSlamVictim(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        if (candidate instanceof ObsidianSpireGolemEntity) {
            return false;
        }
        return !(candidate instanceof Player player && player.isCreative());
    }

    private void spawnClientFissureEmbers() {
        int stride = isOverheated() ? 4 : 11;
        if ((this.tickCount % stride) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 1.15;
            double py = this.getY() + 0.65 + this.random.nextDouble() * 1.65;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 1.15;
            DustParticleOptions dust = (this.tickCount & 4) == 0 ? MAGMA_CRACK_DUST : CRIMSON_FLARE_DUST;
            this.level().addParticle(dust, px, py, pz, 0.0, 0.025, 0.0);
        }
    }

    public int getSlamTimerTicks() {
        return Math.max(0, this.entityData.get(DATA_SLAM_TIMER));
    }

    /** Normalized heavy slam progress in {@code [0..1]}. */
    public float getSlamProgress(float partialTick) {
        int ticks = getSlamTimerTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SLAM_TOTAL_TICKS), 0.0F, 1.0F);
    }

    /** Normalized melee punch progress in {@code [0..1]}. */
    public float getMeleeSwingProgress(float partialTick) {
        int ticks = Math.max(0, this.entityData.get(DATA_SWING_TIMER));
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) MELEE_SWING_TICKS), 0.0F, 1.0F);
    }

    public boolean isOverheated() {
        return this.entityData.get(DATA_OVERHEATED);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_POST_SLAM_RECOVERY, Math.max(0, this.postSlamRecoveryTicks));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.postSlamRecoveryTicks = Math.clamp(
                input.getIntOr(TAG_POST_SLAM_RECOVERY, 0), 0, POST_SLAM_RECOVERY_TICKS);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.JUGGERNAUT_IDLE.get();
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
        return 0.62F;
    }

    @Override
    public float getVoicePitch() {
        return 0.68F + this.random.nextFloat() * 0.12F;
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
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.48F, 0.56F + this.random.nextFloat() * 0.10F);
    }

    /** Heavy obsidian spire seismic slam goal with telegraphed wind-up and fair cooldown. */
    private static final class ObsidianHeavySlamGoal extends Goal {
        private static final double TRIGGER_DIST_SQ = 26.0;
        private static final int NORMAL_COOLDOWN = 96;
        private static final int OVERHEATED_COOLDOWN = 68;

        private final ObsidianSpireGolemEntity mob;
        private int cooldownTicks = 36;

        private ObsidianHeavySlamGoal(ObsidianSpireGolemEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.cooldownTicks > 0) {
                this.cooldownTicks--;
                return false;
            }
            if (!this.mob.onGround() || this.mob.getSlamTimerTicks() > 0) {
                return false;
            }
            LivingEntity target = this.mob.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            return this.mob.distanceToSqr(target) <= TRIGGER_DIST_SQ
                    && this.mob.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            return this.mob.getSlamTimerTicks() > 0;
        }

        @Override
        public void start() {
            this.mob.getNavigation().stop();
            if (this.mob.level() instanceof ServerLevel serverLevel) {
                this.mob.beginHeavySlam(serverLevel);
            }
        }

        @Override
        public void tick() {
            LivingEntity target = this.mob.getTarget();
            if (target != null && target.isAlive()) {
                this.mob.getLookControl().setLookAt(target, 30.0F, 30.0F);
            }
        }

        @Override
        public void stop() {
            boolean enraged = this.mob.getHealth() <= this.mob.getMaxHealth() * 0.45F;
            this.cooldownTicks = (enraged ? OVERHEATED_COOLDOWN : NORMAL_COOLDOWN)
                    + this.mob.getRandom().nextInt(24);
        }
    }
}
