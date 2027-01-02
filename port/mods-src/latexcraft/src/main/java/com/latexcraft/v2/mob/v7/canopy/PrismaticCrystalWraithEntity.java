package com.latexcraft.v2.mob.v7.canopy;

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
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.ai.navigation.FlyingPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.border.WorldBorder;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;

/**
 * Prismatic Crystal Wraith ({@code latexcraft:prismatic_crystal_wraith}): hovering crystalline
 * specter ({@code 46 HP}) guarding {@code amethyst_crystal_savanna} and
 * {@code containment_citadel_grounds}.
 *
 * <p>Orbits targets while charging 4 floating prism shards into a piercing prismatic resonance
 * pulse. Strictly zero-GC hot path (scalar math, reusable {@link BlockPos.MutableBlockPos},
 * chunk/border/height guards, static dust particles, guarded {@link SynchedEntityData}).
 */
public final class PrismaticCrystalWraithEntity extends Monster {
    public static final String ENTITY_ID = "prismatic_crystal_wraith";

    public static final double MAX_HEALTH = 46.0;
    public static final double ARMOR = 8.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FLYING_SPEED = 0.40;
    public static final double ATTACK_DAMAGE = 8.5;
    public static final double FOLLOW_RANGE = 28.0;
    public static final double KNOCKBACK_RESISTANCE = 0.70;

    public static final int PULSE_CHARGE_TICKS = 18;
    public static final int PULSE_COOLDOWN_TICKS = 75;
    public static final double HOVER_MIN_CLEARANCE = 1.8;
    public static final double HOVER_MAX_CLEARANCE = 5.2;

    private static final String TAG_PULSE_COOLDOWN = "WraithPulseCooldown";

    private static final DustParticleOptions AMETHYST_PRISM_DUST =
            new DustParticleOptions(0xC26BFF, 0.90F);
    private static final DustParticleOptions CYAN_PRISM_DUST =
            new DustParticleOptions(0x5AE8FF, 0.82F);

    private static final EntityDataAccessor<Float> DATA_PULSE_CHARGE =
            SynchedEntityData.defineId(PrismaticCrystalWraithEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos groundProbePos = new BlockPos.MutableBlockPos();
    private double cachedGroundY = Double.NaN;
    private int pulseCooldownTicks;
    private int lastBurstTick = -10;

    public PrismaticCrystalWraithEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 15;
        this.moveControl = new FlyingMoveControl<>(this, 20, true);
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

    public static boolean checkCrystalWraithSpawnRules(
            EntityType<PrismaticCrystalWraithEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos) || !level.getWorldBorder().isWithinBounds(pos)) {
            return false;
        }
        if (!level.hasChunk(
                SectionPos.blockToSectionCoord(pos.getX()),
                SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        BlockPos.MutableBlockPos checkPos = SPAWN_CHECK_POS.get();
        checkPos.set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos)) {
            return false;
        }
        return level.getBlockState(pos).isAir()
                && level.getBlockState(checkPos).isAir()
                && checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    /** Pure-Java hover altitude clamp keeping crystal wraiths gliding above savanna terrain. */
    public static double clampHoverAltitude(double desiredY, double groundY, double minBuildY, double maxBuildY) {
        double lo = Math.max(minBuildY + 2.0, groundY + HOVER_MIN_CLEARANCE);
        double hi = Math.min(maxBuildY - 4.0, groundY + HOVER_MAX_CLEARANCE);
        if (hi < lo) {
            return lo;
        }
        return Math.clamp(desiredY, lo, hi);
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
        builder.define(DATA_PULSE_CHARGE, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new PrismaticPulseCombatGoal(this));
        this.goalSelector.addGoal(4, new WraithPatrolHoverGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 18.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Hovering crystal specter takes no fall damage.
    }

    public float getPulseCharge() {
        float val = this.entityData.get(DATA_PULSE_CHARGE);
        return Float.isFinite(val) ? Math.clamp(val, 0.0F, 1.0F) : 0.0F;
    }

    private void setPulseCharge(float charge) {
        float clamped = Math.clamp(Float.isFinite(charge) ? charge : 0.0F, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 10.0F) * 0.1F;
        if (Math.abs(this.entityData.get(DATA_PULSE_CHARGE) - quantized) >= 0.05F) {
            this.entityData.set(DATA_PULSE_CHARGE, quantized);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (!this.level().isClientSide()) {
            if (this.pulseCooldownTicks > 0) {
                this.pulseCooldownTicks--;
            }
        } else if ((this.tickCount % 6) == 0 && this.random.nextInt(2) == 0) {
            double ang = (this.tickCount * 0.22) + this.random.nextDouble() * 1.2;
            double rx = Math.cos(ang) * 0.72;
            double rz = Math.sin(ang) * 0.72;
            double ry = 0.65 + this.random.nextDouble() * 0.95;
            this.level().addParticle(
                    this.random.nextBoolean() ? AMETHYST_PRISM_DUST : CYAN_PRISM_DUST,
                    this.getX() + rx, this.getY() + ry, this.getZ() + rz,
                    0.0, 0.02, 0.0
            );
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel level, Entity target) {
        boolean hit = super.doHurtTarget(level, target);
        if (hit && target instanceof LivingEntity living) {
            living.addEffect(new MobEffectInstance(MobEffects.GLOWING, 100, 0));
        }
        return hit;
    }

    private void unleashPrismaticPulse(ServerLevel level, LivingEntity target) {
        this.pulseCooldownTicks = PULSE_COOLDOWN_TICKS;
        this.setPulseCharge(0.0F);
        this.playSound(ModSoundsV2.SENTINEL_BEAM.get(), 0.90F, 1.15F + this.random.nextFloat() * 0.20F);
        this.playSound(ModSoundsV2.DIM_CRYSTAL_CHIME.get(), 0.75F, 1.30F);

        target.hurtServer(level, this.damageSources().indirectMagic(this, this), 8.0F);
        target.addEffect(new MobEffectInstance(MobEffects.GLOWING, 120, 0));
        target.addEffect(new MobEffectInstance(ModEffectsV2.RUBBERSCREEN, 60, 0));

        if ((this.tickCount - this.lastBurstTick) >= 10
                && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            this.lastBurstTick = this.tickCount;
            double sx = this.getX();
            double sy = this.getY() + 1.35;
            double sz = this.getZ();
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * 0.55;
            double tz = target.getZ();
            for (int i = 1; i <= 8; i++) {
                double frac = i / 8.0;
                level.sendParticles(
                        (i & 1) == 0 ? AMETHYST_PRISM_DUST : CYAN_PRISM_DUST,
                        sx + (tx - sx) * frac,
                        sy + (ty - sy) * frac,
                        sz + (tz - sz) * frac,
                        2, 0.06, 0.06, 0.06, 0.01
                );
            }
        }
    }

    private double probeGroundY(double x, double z) {
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        Level lvl = this.level();
        int minY = lvl.getMinY();
        int maxY = lvl.getMaxY() - 1;
        if (minY + 1 > maxY
                || !lvl.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return Double.isFinite(this.cachedGroundY) ? this.cachedGroundY : Math.max(minY + 4.0, this.getY() - 3.0);
        }
        int startY = Math.clamp(Mth.floor(this.getY()), minY + 1, maxY);
        int stopY = Math.max(minY, startY - 18);
        for (int y = startY; y >= stopY; y--) {
            this.groundProbePos.set(bx, y, bz);
            if (lvl.isOutsideBuildHeight(this.groundProbePos) || !lvl.isLoaded(this.groundProbePos)) {
                break;
            }
            if (!lvl.getBlockState(this.groundProbePos).isAir()) {
                this.cachedGroundY = y + 1.0;
                return this.cachedGroundY;
            }
        }
        this.cachedGroundY = Math.max(minY + 2.0, this.getY() - 3.5);
        return this.cachedGroundY;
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

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_PULSE_COOLDOWN, this.pulseCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.pulseCooldownTicks = Math.max(0, input.getIntOr(TAG_PULSE_COOLDOWN, 0));
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.SENTINEL_IDLE.get();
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
    protected SoundEvent getHurtSound(DamageSource source) {
        return ModSoundsV2.SENTINEL_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.SENTINEL_DEATH.get();
    }

    private static final class PrismaticPulseCombatGoal extends Goal {
        private final PrismaticCrystalWraithEntity wraith;
        private int chargeTicks;
        private float strafeSign = 1.0F;
        private int moveRefreshTicks;

        private PrismaticPulseCombatGoal(PrismaticCrystalWraithEntity wraith) {
            this.wraith = wraith;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.wraith.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public void start() {
            this.chargeTicks = 0;
            this.moveRefreshTicks = 0;
            this.strafeSign = this.wraith.random.nextBoolean() ? 1.0F : -1.0F;
        }

        @Override
        public void stop() {
            this.chargeTicks = 0;
            this.wraith.setPulseCharge(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.wraith.getTarget();
            if (target == null || !target.isAlive()) {
                this.wraith.setPulseCharge(0.0F);
                return;
            }
            this.wraith.getLookControl().setLookAt(target, 32.0F, 32.0F);
            double distSq = this.wraith.distanceToSqr(target);
            boolean canSee = this.wraith.hasLineOfSight(target);

            this.moveRefreshTicks--;
            if (this.moveRefreshTicks <= 0) {
                this.moveRefreshTicks = 12;
                if (this.wraith.random.nextInt(6) == 0) {
                    this.strafeSign = -this.strafeSign;
                }
                double dx = this.wraith.getX() - target.getX();
                double dz = this.wraith.getZ() - target.getZ();
                double horiz = Math.sqrt(dx * dx + dz * dz);
                double nx = horiz > 0.05 ? dx / horiz : 1.0;
                double nz = horiz > 0.05 ? dz / horiz : 0.0;
                double preferredDist = 7.5;
                double goalX = target.getX() + nx * preferredDist - nz * (2.6 * this.strafeSign);
                double goalZ = target.getZ() + nz * preferredDist + nx * (2.6 * this.strafeSign);

                Level lvl = this.wraith.level();
                goalX = clampToBorderX(lvl, goalX);
                goalZ = clampToBorderZ(lvl, goalZ);
                double groundY = this.wraith.probeGroundY(goalX, goalZ);
                double goalY = clampHoverAltitude(target.getY() + 2.4, groundY, lvl.getMinY(), lvl.getMaxY());
                this.wraith.getMoveControl().setWantedPosition(goalX, goalY, goalZ, 1.15);
            }

            if (canSee && distSq <= 196.0 && this.wraith.pulseCooldownTicks <= 0) {
                this.chargeTicks++;
                this.wraith.setPulseCharge((float) this.chargeTicks / (float) PULSE_CHARGE_TICKS);
                if (this.chargeTicks >= PULSE_CHARGE_TICKS
                        && this.wraith.level() instanceof ServerLevel serverLevel) {
                    this.chargeTicks = 0;
                    this.wraith.unleashPrismaticPulse(serverLevel, target);
                }
            } else if (this.chargeTicks > 0) {
                this.chargeTicks = Math.max(0, this.chargeTicks - 2);
                this.wraith.setPulseCharge((float) this.chargeTicks / (float) PULSE_CHARGE_TICKS);
            }
        }
    }

    private static final class WraithPatrolHoverGoal extends Goal {
        private final PrismaticCrystalWraithEntity wraith;
        private int waitTicks;

        private WraithPatrolHoverGoal(PrismaticCrystalWraithEntity wraith) {
            this.wraith = wraith;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.wraith.getTarget() == null;
        }

        @Override
        public void tick() {
            this.waitTicks--;
            if (this.waitTicks <= 0) {
                this.waitTicks = 30 + this.wraith.random.nextInt(30);
                double goalX = this.wraith.getX() + (this.wraith.random.nextDouble() - 0.5) * 14.0;
                double goalZ = this.wraith.getZ() + (this.wraith.random.nextDouble() - 0.5) * 14.0;
                Level lvl = this.wraith.level();
                goalX = clampToBorderX(lvl, goalX);
                goalZ = clampToBorderZ(lvl, goalZ);
                double groundY = this.wraith.probeGroundY(goalX, goalZ);
                double goalY = clampHoverAltitude(groundY + 2.8, groundY, lvl.getMinY(), lvl.getMaxY());
                this.wraith.getMoveControl().setWantedPosition(goalX, goalY, goalZ, 0.85);
            }
        }
    }
}
