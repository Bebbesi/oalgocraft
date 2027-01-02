package com.latexcraft.v2.mob.v3.aquatic;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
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
import net.minecraft.tags.FluidTags;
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
import net.minecraft.world.entity.ai.control.FlyingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.ai.navigation.FlyingPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;

/**
 * Goo Jellyfish ({@code latexcraft:goo_jellyfish}): luminous pulsing medusa with a translucent-look
 * dome bell and 6 articulated 3-segment undulating tentacles.
 *
 * <p>Propels itself in rhythmic contraction surges through water, liquid latex, and liquid goo (and
 * drifts eerily above glowing basins), unleashing a sticky bioluminescent sting when provoked.
 */
public final class GooJellyfishEntity extends Monster {
    public static final String ENTITY_ID = "goo_jellyfish";

    public static final double MAX_HEALTH = 20.0;
    public static final double ARMOR = 1.0;
    public static final double MOVEMENT_SPEED = 0.22;
    public static final double FLYING_SPEED = 0.26;
    public static final double ATTACK_DAMAGE = 4.0;
    public static final double FOLLOW_RANGE = 22.0;
    public static final double KNOCKBACK_RESISTANCE = 0.30;

    public static final int STING_COATING_TICKS = 140;
    public static final int STING_SLOWNESS_TICKS = 60;
    public static final int STING_ANIM_TICKS = 14;
    public static final int PULSE_PERIOD_TICKS = 36;

    private static final byte EVENT_STING_PULSE = 4;

    private static final DustParticleOptions ROSE_SPORE =
            new DustParticleOptions(0xFA68CC, 0.80F);
    private static final DustParticleOptions CYAN_SPORE =
            new DustParticleOptions(0x52F6FF, 0.72F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(GooJellyfishEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_PULSE_INTENSITY =
            SynchedEntityData.defineId(GooJellyfishEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private double cachedSurfaceY = Double.NaN;
    private int stingAnimTicks;
    private int lastBurstTick = -10;

    public GooJellyfishEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 6;
        this.moveControl = new FlyingMoveControl<>(this, 16, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    public static boolean checkGooJellyfishSpawnRules(
            EntityType<GooJellyfishEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        FluidState fs = level.getFluidState(pos);
        if (!fs.isEmpty() && !fs.is(FluidTags.LAVA)) {
            return true;
        }
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos checkPos = SPAWN_CHECK_POS.get();
        checkPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (!level.getFluidState(checkPos).isEmpty()) {
            return true;
        }
        checkPos.set(pos.getX(), pos.getY() - 2, pos.getZ());
        return !level.getFluidState(checkPos).isEmpty();
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        FlyingPathNavigation nav = new FlyingPathNavigation(this, level);
        nav.setCanOpenDoors(false);
        nav.setCanFloat(true);
        return nav;
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_IN_LIQUID, Boolean.FALSE);
        builder.define(DATA_PULSE_INTENSITY, 0.5F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new JellyfishStingDriftGoal(this));
        this.goalSelector.addGoal(3, new JellyfishPulseDriftGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 14.0F));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 16, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    /** Returns true when suspended in water, liquid latex, or liquid goo (never lava). */
    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int by = Math.clamp(Mth.floor(this.getY() + 0.3), lvl.getMinY() + 1, lvl.getMaxY() - 2);
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (!lvl.isLoaded(this.probePos)) {
            return false;
        }
        FluidState fs = lvl.getFluidState(this.probePos);
        if (fs.isEmpty() || fs.is(FluidTags.LAVA)) {
            return false;
        }
        return ModFluidsV2.isAnyV2Fluid(fs.getType()) || !fs.isEmpty();
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getPulseIntensity() {
        return Math.clamp(this.entityData.get(DATA_PULSE_INTENSITY), 0.2F, 1.5F);
    }

    private void setPulseIntensity(float intensity) {
        float clamped = Math.clamp(intensity, 0.2F, 1.5F);
        float quantized = Math.round(clamped * 4.0F) * 0.25F;
        if (Math.abs(this.entityData.get(DATA_PULSE_INTENSITY) - quantized) >= 0.05F) {
            this.entityData.set(DATA_PULSE_INTENSITY, quantized);
        }
    }

    public float getStingProgress(float partialTick) {
        if (this.stingAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.stingAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) STING_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_STING_PULSE) {
            this.stingAnimTicks = STING_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean isPushedByFluid() {
        return false;
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Floating medusa: immune to fall impact damage
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
        if (this.stingAnimTicks > 0) {
            this.stingAnimTicks--;
        }

        if (!this.level().isClientSide()) {
            this.setNoGravity(true);
            boolean liquid = isInAnyLiquid();
            if (this.entityData.get(DATA_IN_LIQUID) != liquid) {
                this.entityData.set(DATA_IN_LIQUID, liquid);
            }
            if (Double.isNaN(this.cachedSurfaceY) || (this.tickCount % 8) == 0) {
                this.cachedSurfaceY = sampleSurfaceY(this.getX(), this.getZ());
            }
            if ((this.tickCount % 6) == 0) {
                enforceDriftEnvelope(liquid);
            }
            // Gentle liquid drag between propulsion pulses
            Vec3 v = this.getDeltaMovement();
            this.setDeltaMovement(v.x * 0.94, v.y * 0.93, v.z * 0.94);
        } else {
            spawnMedusaParticles();
        }
    }

    private double sampleSurfaceY(double x, double z) {
        Level lvl = this.level();
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        int py = Math.clamp(Mth.floor(this.getY()), lvl.getMinY() + 1, lvl.getMaxY() - 2);
        this.probePos.set(bx, py, bz);
        if (!lvl.isLoaded(this.probePos)) {
            return Double.isNaN(this.cachedSurfaceY) ? this.getY() : this.cachedSurfaceY;
        }
        return Math.max(lvl.getMinY() + 2, lvl.getHeight(Heightmap.Types.WORLD_SURFACE, bx, bz));
    }

    private void enforceDriftEnvelope(boolean inLiquid) {
        double minY = this.level().getMinY() + 4.0;
        double maxY = this.level().getMaxY() - 10.0;
        Vec3 v = this.getDeltaMovement();
        if (this.getY() < minY) {
            this.setDeltaMovement(v.x * 0.9, Math.max(v.y, 0.18), v.z * 0.9);
            return;
        }
        if (this.getY() > maxY) {
            this.setDeltaMovement(v.x * 0.9, Math.min(v.y, -0.16), v.z * 0.9);
            return;
        }
        if (!inLiquid && this.getTarget() == null && !Double.isNaN(this.cachedSurfaceY)) {
            double maxHoverY = this.cachedSurfaceY + 4.5;
            if (this.getY() > maxHoverY) {
                this.setDeltaMovement(v.x, Mth.lerp(0.22, v.y, -0.10), v.z);
            }
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 4) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.stingAnimTicks = STING_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_STING_PULSE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyWhiteGooCoating(living, STING_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, STING_SLOWNESS_TICKS, 0), this);
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 48.0)) {
                for (int i = 0; i < 6; i++) {
                    double ang = (Mth.TWO_PI * i) / 6.0;
                    serverLevel.sendParticles(
                            (i & 1) == 0 ? ROSE_SPORE : CYAN_SPORE,
                            living.getX() + Math.cos(ang) * 0.45,
                            living.getY() + living.getBbHeight() * 0.55,
                            living.getZ() + Math.sin(ang) * 0.45,
                            1,
                            0.06,
                            0.08,
                            0.06,
                            0.04
                    );
                }
            }
            this.playSound(ModSoundsV2.TANK_SPLASH_WHITE.get(), 0.65F, 1.38F + this.random.nextFloat() * 0.16F);
        }
        return hurt;
    }

    private void spawnMedusaParticles() {
        if ((this.tickCount % 7) != 0) {
            return;
        }
        double ang = this.tickCount * 0.35;
        this.level().addParticle(
                (this.tickCount & 1) == 0 ? ROSE_SPORE : CYAN_SPORE,
                this.getX() + Math.cos(ang) * 0.38,
                this.getY() + 0.55,
                this.getZ() + Math.sin(ang) * 0.38,
                0.0,
                -0.015,
                0.0
        );
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.DIM_CRYSTAL_CHIME.get();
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
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSounds.GOO_SQUELCH.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_SPLASH_WHITE.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSounds.GOO_SQUELCH.get(), 0.15F, 1.45F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    /** Pulsing pursuit & stinging tentacle sweep when aggravated. */
    private static final class JellyfishStingDriftGoal extends Goal {
        private final GooJellyfishEntity jelly;
        private int pulseCooldown;
        private int attackCooldown;

        private JellyfishStingDriftGoal(GooJellyfishEntity jelly) {
            this.jelly = jelly;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.jelly.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.jelly.getTarget();
            return target != null && target.isAlive() && this.jelly.distanceToSqr(target) <= 24.0 * 24.0;
        }

        @Override
        public void start() {
            this.pulseCooldown = 6;
            this.attackCooldown = 12;
            this.jelly.setPulseIntensity(1.25F);
        }

        @Override
        public void stop() {
            this.jelly.setPulseIntensity(0.75F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.jelly.getTarget();
            if (target == null) {
                return;
            }
            if (this.pulseCooldown > 0) {
                this.pulseCooldown--;
            }
            if (this.attackCooldown > 0) {
                this.attackCooldown--;
            }
            this.jelly.getLookControl().setLookAt(target, 18.0F, 18.0F);
            if (this.pulseCooldown <= 0) {
                this.pulseCooldown = 18;
                double dx = target.getX() - this.jelly.getX();
                double dy = (target.getY() + target.getBbHeight() * 0.65) - this.jelly.getY();
                double dz = target.getZ() - this.jelly.getZ();
                double lenSq = dx * dx + dy * dy + dz * dz;
                if (lenSq > 0.0025) {
                    double impulse = this.jelly.isInAnyLiquid() ? 0.30 : 0.24;
                    double scale = impulse / Math.sqrt(lenSq);
                    this.jelly.setDeltaMovement(dx * scale, dy * scale, dz * scale);
                }
            }
            if (this.attackCooldown <= 0
                    && this.jelly.distanceToSqr(target) <= 3.6
                    && this.jelly.level() instanceof ServerLevel sl) {
                this.jelly.doHurtTarget(sl, target);
                this.attackCooldown = 36;
            }
        }
    }

    /** Rhythmic bell-contraction ambient drift goal. */
    private static final class JellyfishPulseDriftGoal extends Goal {
        private final GooJellyfishEntity jelly;
        private int pulseTimer;
        private double dirX;
        private double dirY;
        private double dirZ;

        private JellyfishPulseDriftGoal(GooJellyfishEntity jelly) {
            this.jelly = jelly;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.jelly.getTarget() == null;
        }

        @Override
        public void start() {
            this.pulseTimer = 8;
            pickPulseDirection();
            this.jelly.setPulseIntensity(0.75F);
        }

        @Override
        public void tick() {
            this.pulseTimer--;
            if (this.pulseTimer <= 0) {
                this.pulseTimer = PULSE_PERIOD_TICKS;
                pickPulseDirection();
                double thrust = this.jelly.isInAnyLiquid() ? 0.20 : 0.14;
                this.jelly.setDeltaMovement(this.dirX * thrust, this.dirY * thrust, this.dirZ * thrust);
            }
        }

        private void pickPulseDirection() {
            double ang = this.jelly.random.nextDouble() * Mth.TWO_PI;
            this.dirX = Math.cos(ang) * 0.85;
            this.dirZ = Math.sin(ang) * 0.85;
            double vertBias = this.jelly.isInAnyLiquid() ? 0.25 : 0.05;
            this.dirY = (this.jelly.random.nextDouble() - 0.5) * 0.65 + vertBias;
            double len = Math.sqrt(this.dirX * this.dirX + this.dirY * this.dirY + this.dirZ * this.dirZ);
            if (len > 1.0E-4) {
                this.dirX /= len;
                this.dirY /= len;
                this.dirZ /= len;
            }
        }
    }
}
