package com.latexcraft.v3.mob.aqua.benthic;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.fluid.ModMoltenFluidV3;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.RandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.Vec3;

/**
 * Rubber-Shell Crab ({@code latexcraft:v3_rubber_shell_crab}): amphibious glossy-shelled seabed
 * &amp; shore crab ({@code 24 HP}, neutral) with bioluminescent cyan-teal pincer tips.
 *
 * <p>Scuttles seamlessly along submerged ocean floors (water, liquid latex, liquid goo) and up
 * onto coastal tidepools and shores. Peaceful unless provoked, whereupon it hunkers behind its
 * vulcanized carapace and retaliates with glowing pincer snaps. Strictly dedicated-server safe
 * &amp; zero-GC hot path.
 */
public final class RubberShellCrabEntity extends PathfinderMob {

    public static final String ENTITY_ID = "v3_rubber_shell_crab";

    public static final double MAX_HEALTH = 24.0;
    public static final double ARMOR = 8.0;
    public static final double ARMOR_TOUGHNESS = 1.0;
    public static final double MOVEMENT_SPEED = 0.27;
    public static final double ATTACK_DAMAGE = 5.5;
    public static final double FOLLOW_RANGE = 18.0;
    public static final double KNOCKBACK_RESISTANCE = 0.50;

    public static final int GUARD_CHARGE_TICKS = 12;
    public static final int GUARD_COOLDOWN_TICKS = 90;
    public static final int PINCER_SNAP_ANIM_TICKS = 12;

    private static final byte EVENT_PINCER_SNAP = 4;
    private static final String TAG_GUARD_COOLDOWN = "GuardCooldown";

    private static final DustParticleOptions PINCER_CYAN_DUST =
            new DustParticleOptions(0x2FE6D8, 0.72F);
    private static final DustParticleOptions SHELL_GLINT_DUST =
            new DustParticleOptions(0x469CE8, 0.66F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(RubberShellCrabEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_GUARD_CHARGE =
            SynchedEntityData.defineId(RubberShellCrabEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_ALERT =
            SynchedEntityData.defineId(RubberShellCrabEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int guardCooldownTicks;
    private int pincerSnapTicks;

    public RubberShellCrabEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 6;
        this.setPathfindingMalus(PathType.WATER, 0.0F);
        this.setPathfindingMalus(PathType.WATER_BORDER, 0.0F);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ARMOR_TOUGHNESS)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.STEP_HEIGHT, 1.0);
    }

    /** Returns {@code true} for water, liquid latex, and liquid goo (excluding lava &amp; molten latex). */
    public static boolean isSafeAquaticFluid(FluidState fs) {
        if (fs == null || fs.isEmpty() || fs.is(FluidTags.LAVA)) {
            return false;
        }
        return !ModMoltenFluidV3.isMoltenLatexFluid(fs.getType());
    }

    /** Amphibious benthic seabed &amp; shoreline spawn predicate (works across water, latex, and shore). */
    public static boolean checkRubberCrabSpawnRules(
            EntityType<RubberShellCrabEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        FluidState atPos = level.getFluidState(pos);
        if (atPos.is(FluidTags.LAVA) || ModMoltenFluidV3.isMoltenLatexFluid(atPos.getType())) {
            return false;
        }
        BlockPos.MutableBlockPos below = SPAWN_CHECK_POS.get().set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(below)) {
            return false;
        }
        if (level.getBlockState(below).getCollisionShape(level, below).isEmpty()) {
            return false;
        }
        return isSafeAquaticFluid(atPos) || level.getBlockState(pos).isAir();
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_IN_LIQUID, Boolean.FALSE);
        builder.define(DATA_GUARD_CHARGE, 0.0F);
        builder.define(DATA_ALERT, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new PincerGuardSnapGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.15, true));
        this.goalSelector.addGoal(4, new SeabedAndShoreScuttleGoal(this));
        this.goalSelector.addGoal(5, new RandomStrollGoal(this, 0.88));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 10.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        // Strictly neutral: only retaliates when provoked
        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
    }

    @Override
    public boolean canBreatheUnderFluid(Fluid fluid) {
        return true;
    }

    @Override
    public boolean shouldTakeDrowningDamage() {
        return false;
    }

    @Override
    protected int decreaseAirSupply(int currentAir) {
        return currentAir;
    }

    @Override
    public boolean isPushedByFluid() {
        return false;
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        this.probePos.set(Mth.floor(this.getX()), Mth.floor(this.getY() + 0.22), Mth.floor(this.getZ()));
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return false;
        }
        return isSafeAquaticFluid(lvl.getFluidState(this.probePos));
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getGuardCharge() {
        return Math.clamp(this.entityData.get(DATA_GUARD_CHARGE), 0.0F, 1.0F);
    }

    private void setGuardCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 5.0F) * 0.2F;
        if (Math.abs(this.entityData.get(DATA_GUARD_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_GUARD_CHARGE, quantized);
        }
    }

    public boolean isAlert() {
        return this.entityData.get(DATA_ALERT);
    }

    private void setAlert(boolean alert) {
        if (this.entityData.get(DATA_ALERT) != alert) {
            this.entityData.set(DATA_ALERT, alert);
        }
    }

    public float getPincerSnapProgress(float partialTick) {
        if (this.pincerSnapTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.pincerSnapTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) PINCER_SNAP_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_PINCER_SNAP) {
            this.pincerSnapTicks = PINCER_SNAP_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
        if (this.pincerSnapTicks > 0) {
            this.pincerSnapTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.guardCooldownTicks > 0) {
                this.guardCooldownTicks--;
            }
            if ((this.tickCount % 4) == 0) {
                boolean liquid = isInAnyLiquid();
                if (this.entityData.get(DATA_IN_LIQUID) != liquid) {
                    this.entityData.set(DATA_IN_LIQUID, liquid);
                }
                setAlert(this.getTarget() != null && this.getTarget().isAlive());
            }
            // Weighted seabed grip while submerged so the crab walks firmly across ocean floors
            if (isSyncedInLiquid() && !this.onGround()) {
                Vec3 v = this.getDeltaMovement();
                this.setDeltaMovement(v.x, Math.min(v.y, -0.045), v.z);
            }
        } else if ((this.tickCount % (isAlert() ? 5 : 14)) == 0) {
            this.level().addParticle(
                    ((this.tickCount / 5) & 1) == 0 ? PINCER_CYAN_DUST : SHELL_GLINT_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.65,
                    this.getY() + 0.42,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.65,
                    0.0,
                    0.015,
                    0.0
            );
        }
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        // Glossy vulcanized shell absorbs 30% damage while hunkered in guard stance
        float effective = getGuardCharge() > 0.1F ? amount * 0.70F : amount;
        return super.hurtServer(level, source, effective);
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.pincerSnapTicks = PINCER_SNAP_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_PINCER_SNAP);
        boolean hit = super.doHurtTarget(serverLevel, target);
        if (hit && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 80, 0);
            this.playSound(ModSoundsV2.V9_GEODE_CRAB_CLACK.get(), 0.62F, 1.18F + this.random.nextFloat() * 0.14F);
        }
        return hit;
    }

    private void executePincerSnap(ServerLevel serverLevel, LivingEntity target) {
        this.pincerSnapTicks = PINCER_SNAP_ANIM_TICKS;
        this.guardCooldownTicks = GUARD_COOLDOWN_TICKS;
        setGuardCharge(0.0F);
        serverLevel.broadcastEntityEvent(this, EVENT_PINCER_SNAP);
        this.playSound(ModSoundsV2.V9_GEODE_CRAB_CLACK.get(), 0.66F, 1.05F + this.random.nextFloat() * 0.15F);

        double dx = target.getX() - this.getX();
        double dz = target.getZ() - this.getZ();
        double horiz = Math.max(0.001, Math.hypot(dx, dz));
        this.setDeltaMovement((dx / horiz) * 0.45, 0.14, (dz / horiz) * 0.45);
        this.needsSync = true;

        if (this.distanceToSqr(target) <= 9.0) {
            target.hurtServer(serverLevel, this.damageSources().mobAttack(this), (float) (ATTACK_DAMAGE * 1.2));
            ModEffectsV2.applyBlackGooCoating(target, 100, 0);
            target.push((dx / horiz) * 0.35, 0.18, (dz / horiz) * 0.35);
        }
        if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            serverLevel.sendParticles(
                    PINCER_CYAN_DUST,
                    this.getX(),
                    this.getY() + 0.48,
                    this.getZ(),
                    5,
                    0.35,
                    0.18,
                    0.35,
                    0.04
            );
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_GUARD_COOLDOWN, this.guardCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.guardCooldownTicks = Math.clamp(input.getIntOr(TAG_GUARD_COOLDOWN, 0), 0, GUARD_COOLDOWN_TICKS * 2);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V9_GEODE_CRAB_CLACK.get();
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
        return ModSoundsV2.V4_BEETLE_CHITTER.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V6_CENTIPEDE_SKITTER.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.20F, 1.46F + this.random.nextFloat() * 0.16F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.58F;
    }

    /** Neutral retaliatory guard-and-snap goal active only when provoked. */
    private static final class PincerGuardSnapGoal extends Goal {
        private static final double MIN_DIST_SQ = 2.5;
        private static final double MAX_DIST_SQ = 25.0;

        private final RubberShellCrabEntity crab;
        private int chargeRemaining;

        private PincerGuardSnapGoal(RubberShellCrabEntity crab) {
            this.crab = crab;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.crab.tickCount & 3) != 0 || this.crab.guardCooldownTicks > 0) {
                return false;
            }
            LivingEntity target = this.crab.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double dSq = this.crab.distanceToSqr(target);
            return dSq >= MIN_DIST_SQ && dSq <= MAX_DIST_SQ && this.crab.hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.crab.getTarget();
            return this.chargeRemaining > 0 && target != null && target.isAlive()
                    && this.crab.distanceToSqr(target) <= MAX_DIST_SQ * 1.3;
        }

        @Override
        public void start() {
            this.chargeRemaining = GUARD_CHARGE_TICKS;
            this.crab.getNavigation().stop();
            this.crab.setGuardCharge(0.2F);
        }

        @Override
        public void stop() {
            this.chargeRemaining = 0;
            this.crab.setGuardCharge(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.crab.getTarget();
            if (target != null) {
                this.crab.getLookControl().setLookAt(target, 30.0F, 28.0F);
            }
            this.chargeRemaining--;
            float progress = 1.0F - (float) this.chargeRemaining / (float) GUARD_CHARGE_TICKS;
            this.crab.setGuardCharge(progress);
            if (this.chargeRemaining <= 0 && target != null && this.crab.level() instanceof ServerLevel sl) {
                this.crab.executePincerSnap(sl, target);
            }
        }
    }

    /** Amphibious seabed scuttling goal keeping the crab active along submerged ocean floors. */
    private static final class SeabedAndShoreScuttleGoal extends Goal {
        private final RubberShellCrabEntity crab;
        private double targetX;
        private double targetZ;
        private int retargetTicks;

        private SeabedAndShoreScuttleGoal(RubberShellCrabEntity crab) {
            this.crab = crab;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.crab.getTarget() == null && this.crab.isSyncedInLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return this.crab.getTarget() == null && this.crab.isSyncedInLiquid() && this.retargetTicks > 0;
        }

        @Override
        public void start() {
            pickSeabedTarget();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.targetX - this.crab.getX();
            double dz = this.targetZ - this.crab.getZ();
            double dSq = dx * dx + dz * dz;
            if (dSq < 1.2 || this.crab.horizontalCollision) {
                pickSeabedTarget();
                return;
            }
            double len = Math.sqrt(dSq);
            double spd = 0.13;
            Vec3 cur = this.crab.getDeltaMovement();
            double nx = Mth.lerp(0.18, cur.x, (dx / len) * spd);
            double nz = Mth.lerp(0.18, cur.z, (dz / len) * spd);
            this.crab.setDeltaMovement(nx, cur.y, nz);
            float yaw = (float) (Mth.atan2(nz, nx) * (180.0 / Math.PI)) - 90.0F;
            this.crab.setYRot(yaw);
            this.crab.yBodyRot = yaw;
            this.crab.yHeadRot = yaw;
        }

        private void pickSeabedTarget() {
            RandomSource rand = this.crab.getRandom();
            double ang = rand.nextDouble() * Mth.TWO_PI;
            double dist = 3.0 + rand.nextDouble() * 5.0;
            this.targetX = this.crab.getX() + Math.cos(ang) * dist;
            this.targetZ = this.crab.getZ() + Math.sin(ang) * dist;
            this.retargetTicks = 45 + rand.nextInt(45);
        }
    }
}
