package com.latexcraft.v2.mob.v8.pack;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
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
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.control.FlyingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.navigation.FlyingPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.border.WorldBorder;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.AABB;
import net.neoforged.neoforge.common.Tags;

/**
 * Giant glowing drifting pearlescent reef medusa ({@code latexcraft:pearlescent_jelly_leviathan},
 * {@code 38 HP}) gliding smoothly in vanilla water AND LatexCraft black/white liquid latex and
 * liquid goo pools.
 *
 * <p>Peaceful unless provoked; when attacked it discharges a 5-block bio-electric stun pulse from
 * its glowing inner nucleus. Strictly dedicated-server safe and zero-GC hot path.
 */
public final class PearlescentJellyLeviathanEntity extends PathfinderMob {

    public static final String ENTITY_ID = "pearlescent_jelly_leviathan";

    public static final double MAX_HEALTH = 38.0;
    public static final double ARMOR = 4.0;
    public static final double KNOCKBACK_RESISTANCE = 0.35;
    public static final double MOVEMENT_SPEED = 0.24;
    public static final double FLYING_SPEED = 0.30;
    public static final double ATTACK_DAMAGE = 6.5;
    public static final double FOLLOW_RANGE = 22.0;

    public static final double PULSE_RADIUS = 5.0;
    public static final float PULSE_DAMAGE = 6.5F;
    public static final int PULSE_ANIM_TICKS = 20;

    private static final byte EVENT_BIO_PULSE = 60;

    private static final DustParticleOptions PEARL_CYAN_DUST = new DustParticleOptions(0x3EE0E6, 1.05F);
    private static final DustParticleOptions PEARL_ROSE_DUST = new DustParticleOptions(0xE26EC6, 0.95F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(PearlescentJellyLeviathanEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_PULSE_CHARGE =
            SynchedEntityData.defineId(PearlescentJellyLeviathanEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private final Predicate<LivingEntity> shockTargetPredicate = this::isValidShockTarget;

    private int pulseAnimTicks;
    private int lastBurstTick = -10;

    public PearlescentJellyLeviathanEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 9;
        this.moveControl = new FlyingMoveControl<>(this, 16, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    /** Spawns in water, black/white liquid latex, or liquid goo pools (never lava). */
    public static boolean checkMedusaSpawnRules(
            EntityType<PearlescentJellyLeviathanEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || pos.getY() < 8 || pos.getY() > 76) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (isSafeLiquid(level.getFluidState(pos))) {
            return true;
        }
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos below = SPAWN_CHECK_POS.get();
        below.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(below)) {
            return false;
        }
        return isSafeLiquid(level.getFluidState(below));
    }

    private static boolean isSafeLiquid(FluidState fs) {
        if (fs.isEmpty() || fs.is(Tags.Fluids.LAVA)) {
            return false;
        }
        return ModFluidsV2.isAnyV2Fluid(fs.getType()) || !fs.isEmpty();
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
        builder.define(DATA_PULSE_CHARGE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new MedusaDriftAndPulseGoal(this));
        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
    }

    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int minY = lvl.getMinY() + 1;
        int maxY = lvl.getMaxY() - 2;
        int rawY = Mth.floor(this.getY() + 0.65);
        int by = minY <= maxY ? Math.clamp(rawY, minY, maxY) : rawY;
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return false;
        }
        return isSafeLiquid(lvl.getFluidState(this.probePos));
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getPulseCharge() {
        return Math.clamp(this.entityData.get(DATA_PULSE_CHARGE), 0.0F, 1.0F);
    }

    private void setPulseCharge(float charge) {
        float clamped = Math.clamp(charge, 0.0F, 1.0F);
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 4.0F) * 0.25F);
        if (Math.abs(this.entityData.get(DATA_PULSE_CHARGE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_PULSE_CHARGE, quantized);
        }
    }

    public float getPulseFlashProgress(float partialTick) {
        if (this.pulseAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.pulseAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) PULSE_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_BIO_PULSE) {
            this.pulseAnimTicks = PULSE_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean isPushedByFluid(Fluid fluid) {
        return false;
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource damageSource) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Aquatic drifting medusa: immune to fall impact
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
        if (this.pulseAnimTicks > 0) {
            this.pulseAnimTicks--;
        }
        if (this.level().isClientSide()) {
            if ((this.tickCount % 7) == 0) {
                double ang = this.tickCount * 0.25;
                this.level().addParticle(
                        (this.tickCount % 14) == 0 ? PEARL_ROSE_DUST : PEARL_CYAN_DUST,
                        this.getX() + Math.cos(ang) * 0.65,
                        this.getY() + 0.95,
                        this.getZ() + Math.sin(ang) * 0.65,
                        0.0, -0.02, 0.0);
            }
            return;
        }
        this.setNoGravity(true);
        if ((this.tickCount % 6) == 0) {
            boolean liq = isInAnyLiquid();
            if (this.entityData.get(DATA_IN_LIQUID) != liq) {
                this.entityData.set(DATA_IN_LIQUID, liq);
            }
        }
    }

    private void dischargeBioPulse(ServerLevel sl) {
        this.pulseAnimTicks = PULSE_ANIM_TICKS;
        sl.broadcastEntityEvent(this, EVENT_BIO_PULSE);
        sl.playSound(null, this.blockPosition(), ModSoundsV2.V6_SEAHORSE_CHIME.get(),
                SoundSource.NEUTRAL, 0.82F, 0.84F);

        AABB box = this.getBoundingBox().inflate(PULSE_RADIUS, 3.0, PULSE_RADIUS);
        double radSq = PULSE_RADIUS * PULSE_RADIUS;
        for (LivingEntity victim : sl.getEntitiesOfClass(LivingEntity.class, box, this.shockTargetPredicate)) {
            double dx = victim.getX() - this.getX();
            double dz = victim.getZ() - this.getZ();
            double dSq = dx * dx + dz * dz;
            if (dSq <= radSq) {
                victim.hurtServer(sl, this.damageSources().magic(), PULSE_DAMAGE);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 0), this);
                double hDist = Math.max(0.4, Math.sqrt(dSq));
                victim.push((dx / hDist) * 0.85, 0.25, (dz / hDist) * 0.85);
            }
        }

        if (canEmitServerBurst() && sl.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            for (int i = 0; i < 8; i++) {
                double ang = (Mth.TWO_PI * i) / 8.0;
                sl.sendParticles(
                        (i & 1) == 0 ? PEARL_CYAN_DUST : PEARL_ROSE_DUST,
                        this.getX() + Math.cos(ang) * 2.2,
                        this.getY() + 1.0,
                        this.getZ() + Math.sin(ang) * 2.2,
                        1, 0.12, 0.14, 0.12, 0.04);
            }
        }
    }

    private boolean isValidShockTarget(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        return !(candidate instanceof Player player && player.isCreative());
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 8) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V8_JELLY_PULSE.get();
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
        return ModSoundsV2.V6_SEAHORSE_CHIME.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V4_KOI_SPLASH.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    private static double clampToBorderX(Level level, double x) {
        WorldBorder border = level.getWorldBorder();
        double minX = border.getMinX() + 4.0;
        double maxX = border.getMaxX() - 4.0;
        return minX <= maxX ? Math.clamp(x, minX, maxX) : border.getCenterX();
    }

    private static double clampToBorderZ(Level level, double z) {
        WorldBorder border = level.getWorldBorder();
        double minZ = border.getMinZ() + 4.0;
        double maxZ = border.getMaxZ() - 4.0;
        return minZ <= maxZ ? Math.clamp(z, minZ, maxZ) : border.getCenterZ();
    }

    /** Zero-GC gentle benthic reef drifting + defensive bio-electric pulse when provoked. */
    private static final class MedusaDriftAndPulseGoal extends Goal {
        private final PearlescentJellyLeviathanEntity medusa;
        private double wpX;
        private double wpY;
        private double wpZ;
        private int retargetTicks;
        private int pulseCooldown = 30;
        private int chargeTicks;

        MedusaDriftAndPulseGoal(PearlescentJellyLeviathanEntity medusa) {
            this.medusa = medusa;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return true;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            if (this.pulseCooldown > 0) {
                this.pulseCooldown--;
            }

            // Defensive bio-electric pulse if currently provoked
            LivingEntity target = this.medusa.getTarget();
            if (target != null && target.isAlive()) {
                double distSq = this.medusa.distanceToSqr(target);
                if (this.chargeTicks > 0) {
                    this.chargeTicks--;
                    this.medusa.setPulseCharge(1.0F - (this.chargeTicks / 16.0F));
                    if (this.chargeTicks == 0) {
                        this.medusa.setPulseCharge(0.0F);
                        if (this.medusa.level() instanceof ServerLevel sl) {
                            this.medusa.dischargeBioPulse(sl);
                        }
                        this.pulseCooldown = 80;
                    }
                } else if (this.pulseCooldown <= 0 && distSq <= PULSE_RADIUS * PULSE_RADIUS * 1.44) {
                    this.chargeTicks = 16;
                    this.medusa.setPulseCharge(0.25F);
                }
            } else if (this.chargeTicks > 0) {
                this.chargeTicks = 0;
                this.medusa.setPulseCharge(0.0F);
            }

            // Rhythmic reef drifting
            this.retargetTicks--;
            double dx = this.wpX - this.medusa.getX();
            double dy = this.wpY - this.medusa.getY();
            double dz = this.wpZ - this.medusa.getZ();
            if (dx * dx + dy * dy + dz * dz < 3.5 || this.retargetTicks <= 0) {
                pickWaypoint();
            }
            this.medusa.getMoveControl().setWantedPosition(this.wpX, this.wpY, this.wpZ, 0.85);
        }

        private void pickWaypoint() {
            double ang = this.medusa.random.nextDouble() * Mth.TWO_PI;
            double rad = 4.0 + this.medusa.random.nextDouble() * 7.5;
            Level lvl = this.medusa.level();
            this.wpX = clampToBorderX(lvl, this.medusa.getX() + Math.cos(ang) * rad);
            double dyOff = (this.medusa.random.nextDouble() - 0.5) * 3.2;
            double minY = lvl.getMinY() + 8.0;
            double maxY = Math.min(72.0, lvl.getMaxY() - 12.0);
            this.wpY = minY <= maxY ? Math.clamp(this.medusa.getY() + dyOff, minY, maxY) : minY;
            this.wpZ = clampToBorderZ(lvl, this.medusa.getZ() + Math.sin(ang) * rad);
            this.retargetTicks = 60 + this.medusa.random.nextInt(60);
        }
    }
}
