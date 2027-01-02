package com.latexcraft.v3.mob.crystal;

import com.latexcraft.ModSounds;
import com.latexcraft.entity.LatexGooProjectileEntity;
import com.latexcraft.v2.ModSoundsV2;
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
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.border.WorldBorder;

/**
 * Hovering sleek chrome-latex security orb ({@code latexcraft:v3_chrome_drone_automaton},
 * {@code 26 HP}) patrolling crystalline industrial plains and firing pressurized stun-latex bolts
 * ({@link LatexGooProjectileEntity} tinted electric chrome-cyan).
 *
 * <p>Strictly dedicated-server safe &amp; zero-GC hot path: primitive orbit/patrol waypoints
 * clamped safely inside {@link WorldBorder} and build-height bounds, reusable
 * {@link BlockPos.MutableBlockPos}, change-guarded {@link SynchedEntityData}, and
 * {@link LatexSoundThrottle} anti-spam protection.
 */
public final class ChromeDroneAutomatonEntity extends Monster {

    public static final String ENTITY_ID = CrystalMobsV3Ids.CHROME_DRONE_AUTOMATON;

    public static final double MAX_HEALTH = 26.0;
    public static final double ARMOR = 6.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FLYING_SPEED = 0.42;
    public static final double ATTACK_DAMAGE = 4.5;
    public static final double KNOCKBACK_RESISTANCE = 0.25;
    public static final double FOLLOW_RANGE = 28.0;

    public static final int MIN_SPAWN_Y = 46;
    public static final int MAX_SPAWN_Y = 224;

    public static final int LOCK_ON_TICKS = 14;
    public static final int BOLT_COOLDOWN_TICKS = 48;
    public static final int STUN_BOLT_COLOR_ARGB = 0xFF3CCCE8;

    private static final DustParticleOptions CHROME_CYAN_DUST = new DustParticleOptions(0x3CCCE8, 0.72F);
    private static final DustParticleOptions ALERT_AMBER_DUST = new DustParticleOptions(0xE07E2A, 0.68F);

    private static final EntityDataAccessor<Boolean> DATA_LOCKING_ON =
            SynchedEntityData.defineId(ChromeDroneAutomatonEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Integer> DATA_RECOIL_TICKS =
            SynchedEntityData.defineId(ChromeDroneAutomatonEntity.class, EntityDataSerializers.INT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos groundProbePos = new BlockPos.MutableBlockPos();
    private double cachedGroundY = Double.NaN;
    private int lastBurstTick = -10;

    public ChromeDroneAutomatonEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 10;
        this.moveControl = new FlyingMoveControl<>(this, 22, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkDroneSpawnRules(
            EntityType<ChromeDroneAutomatonEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL
                || pos.getY() < MIN_SPAWN_Y || pos.getY() > MAX_SPAWN_Y) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos above = SPAWN_CHECK_POS.get().set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (level.isOutsideBuildHeight(above)) {
            return false;
        }
        return level.getBlockState(above).isAir();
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
        builder.define(DATA_LOCKING_ON, Boolean.FALSE);
        builder.define(DATA_RECOIL_TICKS, 0);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new DroneStunBoltCombatGoal(this));
        this.goalSelector.addGoal(3, new DronePerimeterHoverGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 20.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    public boolean isLockingOn() {
        return this.entityData.get(DATA_LOCKING_ON);
    }

    private void setLockingOn(boolean locking) {
        if (this.entityData.get(DATA_LOCKING_ON) != locking) {
            this.entityData.set(DATA_LOCKING_ON, locking);
        }
    }

    public int getRecoilTicks() {
        return this.entityData.get(DATA_RECOIL_TICKS);
    }

    private void setRecoilTicks(int ticks) {
        int clamped = Math.max(0, ticks);
        if (this.entityData.get(DATA_RECOIL_TICKS) != clamped) {
            this.entityData.set(DATA_RECOIL_TICKS, clamped);
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 8) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    private void fireStunLatexBolt(ServerLevel serverLevel, LivingEntity target) {
        this.setRecoilTicks(8);
        this.setLockingOn(false);

        double startX = this.getX();
        double startY = this.getEyeY() - 0.08;
        double startZ = this.getZ();

        double dx = target.getX() - startX;
        double dy = (target.getY() + target.getBbHeight() * 0.45) - startY;
        double dz = target.getZ() - startZ;
        double horizDist = Math.hypot(dx, dz);

        LatexGooProjectileEntity bolt = new LatexGooProjectileEntity(
                serverLevel, this, new ItemStack(Items.SLIME_BALL));
        bolt.setGooColorArgb(STUN_BOLT_COLOR_ARGB);
        bolt.setPos(startX, startY, startZ);
        bolt.shoot(dx, dy + horizDist * 0.14, dz, 1.48F, 2.0F);
        serverLevel.addFreshEntity(bolt);

        serverLevel.playSound(
                null,
                startX,
                startY,
                startZ,
                ModSounds.BATON_SHOCK.get(),
                SoundSource.HOSTILE,
                0.58F,
                1.18F + this.random.nextFloat() * 0.14F
        );

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(startX, startY, startZ, 48.0)) {
            serverLevel.sendParticles(
                    CHROME_CYAN_DUST,
                    startX, startY, startZ,
                    6, 0.18, 0.14, 0.18, 0.04
            );
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            int stride = this.isLockingOn() ? 4 : 10;
            if ((this.tickCount % stride) == 0) {
                this.level().addParticle(
                        this.isLockingOn() ? ALERT_AMBER_DUST : CHROME_CYAN_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.42,
                        this.getY() + 0.12,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.42,
                        0.0, -0.024, 0.0
                );
            }
            return;
        }
        this.setNoGravity(true);
        int recoil = this.getRecoilTicks();
        if (recoil > 0) {
            this.setRecoilTicks(recoil - 1);
        }
        if (Double.isNaN(this.cachedGroundY) || (this.tickCount % 14) == 0) {
            this.cachedGroundY = sampleGroundY(this.getX(), this.getZ());
        }
    }

    private double sampleGroundY(double x, double z) {
        Level lvl = this.level();
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        if (!lvl.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return this.getY() - 3.5;
        }
        int minAllowed = lvl.getMinY() + 2;
        int maxAllowed = lvl.getMaxY() - 2;
        if (minAllowed > maxAllowed) {
            return this.getY() - 3.5;
        }
        int startY = Math.clamp(Mth.floor(this.getY()), minAllowed, maxAllowed);
        int minScan = Math.max(lvl.getMinY() + 1, startY - 16);
        for (int y = startY; y >= minScan; y--) {
            this.groundProbePos.set(bx, y, bz);
            if (lvl.isOutsideBuildHeight(this.groundProbePos)) {
                continue;
            }
            if (!lvl.getBlockState(this.groundProbePos).isAir()) {
                return y + 1.0;
            }
        }
        return startY - 6.0;
    }

    static double clampToBorderX(Level lvl, double rawX) {
        WorldBorder border = lvl.getWorldBorder();
        double min = border.getMinX() + 4.0;
        double max = border.getMaxX() - 4.0;
        return min <= max ? Math.clamp(rawX, min, max) : border.getCenterX();
    }

    static double clampToBorderZ(Level lvl, double rawZ) {
        WorldBorder border = lvl.getWorldBorder();
        double min = border.getMinZ() + 4.0;
        double max = border.getMaxZ() - 4.0;
        return min <= max ? Math.clamp(rawZ, min, max) : border.getCenterZ();
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource damageSource) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Hovering security orb: immune to fall impact
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModCrystalMobsV3.SOUND_CHROME_DRONE_SCAN.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 280;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.SENTINEL_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.SENTINEL_DEATH.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.56F;
    }

    /** Zero-GC hovering strafe-orbit &amp; stun-latex bolt firing combat goal. */
    private static final class DroneStunBoltCombatGoal extends Goal {
        private final ChromeDroneAutomatonEntity drone;
        private int fireCooldown = 20;
        private int lockTicks;
        private double orbitAngle;
        private double orbitDir = 1.0;

        DroneStunBoltCombatGoal(ChromeDroneAutomatonEntity drone) {
            this.drone = drone;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.drone.getTarget();
            return target != null && target.isAlive() && this.drone.distanceToSqr(target) <= 26.0 * 26.0;
        }

        @Override
        public void start() {
            this.orbitAngle = Math.atan2(
                    this.drone.getZ() - (this.drone.getTarget() != null ? this.drone.getTarget().getZ() : 0.0),
                    this.drone.getX() - (this.drone.getTarget() != null ? this.drone.getTarget().getX() : 0.0));
            this.orbitDir = this.drone.random.nextBoolean() ? 1.0 : -1.0;
            this.lockTicks = 0;
        }

        @Override
        public void stop() {
            this.lockTicks = 0;
            this.drone.setLockingOn(false);
        }

        @Override
        public void tick() {
            LivingEntity target = this.drone.getTarget();
            if (target == null || !target.isAlive()) {
                this.drone.setLockingOn(false);
                return;
            }
            this.drone.getLookControl().setLookAt(target, 32.0F, 32.0F);

            if ((this.drone.tickCount % 70) == 0) {
                this.orbitDir = -this.orbitDir;
            }
            this.orbitAngle += 0.048 * this.orbitDir;

            Level lvl = this.drone.level();
            double desiredRadius = 9.5;
            double ox = clampToBorderX(lvl, target.getX() + Math.cos(this.orbitAngle) * desiredRadius);
            double oz = clampToBorderZ(lvl, target.getZ() + Math.sin(this.orbitAngle) * desiredRadius);
            double minY = lvl.getMinY() + 4.0;
            double maxY = lvl.getMaxY() - 6.0;
            double oy = minY <= maxY ? Math.clamp(target.getY() + 3.2, minY, maxY) : target.getY() + 3.0;
            this.drone.getMoveControl().setWantedPosition(ox, oy, oz, 1.12);

            if (this.fireCooldown > 0) {
                this.fireCooldown--;
                this.drone.setLockingOn(false);
                return;
            }

            double distSq = this.drone.distanceToSqr(target);
            if (distSq <= 22.0 * 22.0 && this.drone.hasLineOfSight(target)) {
                if (this.lockTicks == 0) {
                    this.drone.setLockingOn(true);
                    if (lvl instanceof ServerLevel sl
                            && LatexSoundThrottle.tryAcquireEntityCooldown(
                                    this.drone,
                                    LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                                    LatexSoundThrottle.MOB_TELEGRAPH_COOLDOWN_TICKS)) {
                        sl.playSound(
                                null,
                                this.drone.getX(),
                                this.drone.getEyeY(),
                                this.drone.getZ(),
                                ModCrystalMobsV3.SOUND_CHROME_DRONE_SCAN.get(),
                                SoundSource.HOSTILE,
                                0.54F,
                                1.24F
                        );
                    }
                }
                this.lockTicks++;
                if (this.lockTicks >= LOCK_ON_TICKS && lvl instanceof ServerLevel sl) {
                    this.drone.fireStunLatexBolt(sl, target);
                    this.lockTicks = 0;
                    this.fireCooldown = BOLT_COOLDOWN_TICKS + this.drone.random.nextInt(16);
                }
            } else {
                this.lockTicks = 0;
                this.drone.setLockingOn(false);
            }
        }
    }

    /** Zero-GC smooth hovering perimeter patrol goal with safe world-border &amp; height clamping. */
    private static final class DronePerimeterHoverGoal extends Goal {
        private final ChromeDroneAutomatonEntity drone;
        private double wpX;
        private double wpY;
        private double wpZ;
        private int retargetTicks;

        DronePerimeterHoverGoal(ChromeDroneAutomatonEntity drone) {
            this.drone = drone;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.drone.getTarget() == null;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.wpX - this.drone.getX();
            double dy = this.wpY - this.drone.getY();
            double dz = this.wpZ - this.drone.getZ();
            if ((dx * dx + dy * dy + dz * dz) < 3.5 || this.retargetTicks <= 0) {
                pickWaypoint();
            }
            this.drone.getMoveControl().setWantedPosition(this.wpX, this.wpY, this.wpZ, 0.96);
        }

        private void pickWaypoint() {
            Level lvl = this.drone.level();
            double ang = this.drone.random.nextDouble() * Mth.TWO_PI;
            double radius = 5.0 + this.drone.random.nextDouble() * 9.0;
            double ground = Double.isNaN(this.drone.cachedGroundY)
                    ? this.drone.getY() - 3.5
                    : this.drone.cachedGroundY;
            double desiredY = ground + 2.8 + this.drone.random.nextDouble() * 3.4;
            double minY = lvl.getMinY() + 6.0;
            double maxY = lvl.getMaxY() - 10.0;
            this.wpX = clampToBorderX(lvl, this.drone.getX() + Math.cos(ang) * radius);
            this.wpY = minY <= maxY ? Math.clamp(desiredY, minY, maxY) : this.drone.getY();
            this.wpZ = clampToBorderZ(lvl, this.drone.getZ() + Math.sin(ang) * radius);
            this.retargetTicks = 55 + this.drone.random.nextInt(55);
        }
    }
}
