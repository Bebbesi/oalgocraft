package com.latexcraft.v2.mob.v5.hunter;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import java.util.List;
import java.util.function.Predicate;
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
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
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
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Floating crystalline amethyst-obsidian tetrahedral construct
 * ({@code latexcraft:amethyst_mimic_sentinel}) patrolling deep vaulted caves ({@code Y < 56}).
 *
 * <p>Surrounded by 4 orbiting amethyst prism shards that accelerate inward during arcane charge-up
 * before discharging a 6-block radial arcane pulse wave with knockback, Slowness, and black goo
 * coating.
 *
 * <p>Strictly zero-GC hot path: cached {@link Predicate}, primitive waypoints, scalar vector math,
 * {@code distanceToSqr}, reusable {@link BlockPos.MutableBlockPos}, static
 * {@link DustParticleOptions}, and guarded {@link SynchedEntityData} writes.
 */
public class AmethystMimicSentinelEntity extends Monster {

    public static final String ENTITY_ID = "amethyst_mimic_sentinel";

    public static final double MAX_HEALTH = 40.0;
    public static final double ARMOR = 7.0;
    public static final double ARMOR_TOUGHNESS = 2.0;
    public static final double KNOCKBACK_RESISTANCE = 0.75;
    public static final double MOVEMENT_SPEED = 0.25;
    public static final double FLYING_SPEED = 0.34;
    public static final double ATTACK_DAMAGE = 7.5;
    public static final double FOLLOW_RANGE = 26.0;

    public static final int MAX_CAVE_SPAWN_Y = 56;
    public static final int PULSE_CHARGE_TICKS = 20;
    public static final int PULSE_FLASH_TICKS = 10;
    public static final int PULSE_COOLDOWN_TICKS = 75;
    public static final double PULSE_RADIUS = 6.0;
    public static final double PULSE_RADIUS_SQ = PULSE_RADIUS * PULSE_RADIUS;
    public static final float PULSE_MAGIC_DAMAGE = 7.0F;

    private static final EntityDataAccessor<Integer> DATA_PULSE_CHARGE =
            SynchedEntityData.defineId(AmethystMimicSentinelEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_PULSE_FLASH =
            SynchedEntityData.defineId(AmethystMimicSentinelEntity.class, EntityDataSerializers.INT);

    private static final DustParticleOptions AMETHYST_PULSE_DUST =
            new DustParticleOptions(0xC64CE8, 1.05F);
    private static final DustParticleOptions ARCANE_CYAN_DUST =
            new DustParticleOptions(0x3CD8EC, 0.85F);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos groundProbePos = new BlockPos.MutableBlockPos();
    private final Predicate<LivingEntity> pulseVictimPredicate = this::isValidPulseVictim;
    private double cachedGroundY = Double.NaN;
    private int lastBurstTick = -10;

    public AmethystMimicSentinelEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 14;
        this.moveControl = new FlyingMoveControl<>(this, 18, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    /** Strictly subterranean deep-cave spawn check ({@code Y < 56}, no direct sky exposure). */
    public static boolean checkCaveSentinelSpawnRules(
            EntityType<AmethystMimicSentinelEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (pos.getY() >= MAX_CAVE_SPAWN_Y
                || level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)) {
            return false;
        }
        int cx = SectionPos.blockToSectionCoord(pos.getX());
        int cz = SectionPos.blockToSectionCoord(pos.getZ());
        if (!level.hasChunk(cx, cz) || level.canSeeSky(pos)) {
            return false;
        }
        BlockPos.MutableBlockPos cursor = SPAWN_CHECK_POS.get();
        cursor.set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (level.isOutsideBuildHeight(cursor)) {
            return false;
        }
        return level.getBlockState(cursor).isAir()
                && checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    private boolean isValidPulseVictim(LivingEntity candidate) {
        if (candidate == this || !candidate.isAlive() || candidate instanceof AmethystMimicSentinelEntity) {
            return false;
        }
        if (candidate instanceof Player player && (player.isCreative() || player.isSpectator())) {
            return false;
        }
        return this.distanceToSqr(candidate) <= PULSE_RADIUS_SQ;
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
        builder.define(DATA_PULSE_CHARGE, 0);
        builder.define(DATA_PULSE_FLASH, 0);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new SentinelOrbitAndPulseGoal(this));
        this.goalSelector.addGoal(5, new SentinelCavernDriftGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 16.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Floating crystalline construct takes no fall damage.
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float multiplier, DamageSource source) {
        return false;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientCrystalMotes();
        } else {
            this.setNoGravity(true);
            int flash = getPulseFlashTicks();
            if (flash > 0) {
                setPulseFlashTicks(flash - 1);
            }
            if (Double.isNaN(this.cachedGroundY) || (this.tickCount & 7) == 0) {
                this.cachedGroundY = sampleGroundHeightBelow();
            }
        }
    }

    private void executeArcanePulse(ServerLevel serverLevel) {
        setPulseFlashTicks(PULSE_FLASH_TICKS);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                ModSoundsV2.SENTINEL_BEAM.get(),
                SoundSource.HOSTILE,
                0.77F,
                1.18F);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                SoundSource.HOSTILE,
                0.76F,
                0.92F);

        AABB pulseBox = this.getBoundingBox().inflate(PULSE_RADIUS, 3.0, PULSE_RADIUS);
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(
                LivingEntity.class, pulseBox, this.pulseVictimPredicate);
        for (LivingEntity victim : victims) {
            if (victim.hurtServer(serverLevel, this.damageSources().magic(), PULSE_MAGIC_DAMAGE)) {
                ModEffectsV2.applyBlackGooCoating(victim, 100, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 0), this);
                double dx = victim.getX() - this.getX();
                double dz = victim.getZ() - this.getZ();
                double hDist = Math.max(0.35, Math.hypot(dx, dz));
                victim.push((dx / hDist) * 0.85, 0.25, (dz / hDist) * 0.85);
            }
        }

        if (canEmitServerBurst()
                && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
            // 10-point radial arcane shockwave ring (<= 12 particle cap)
            for (int i = 0; i < 10; i++) {
                double ang = (Mth.TWO_PI * i) / 10.0;
                double px = this.getX() + Math.cos(ang) * 2.4;
                double pz = this.getZ() + Math.sin(ang) * 2.4;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? AMETHYST_PULSE_DUST : ARCANE_CYAN_DUST,
                        px, this.getEyeY(), pz, 1, 0.12, 0.10, 0.12, 0.05);
            }
            serverLevel.sendParticles(
                    ParticleTypes.END_ROD, this.getX(), this.getEyeY(), this.getZ(), 2, 0.20, 0.20, 0.20, 0.06);
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 4) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    private double sampleGroundHeightBelow() {
        Level lvl = this.level();
        int clampedY = Math.clamp(this.getBlockY(), lvl.getMinY(), lvl.getMaxY() - 1);
        this.groundProbePos.set(this.getBlockX(), clampedY, this.getBlockZ());
        if (lvl.isOutsideBuildHeight(this.groundProbePos) || !lvl.isLoaded(this.groundProbePos)) {
            return this.getY() - 2.0;
        }
        int minY = Math.max(lvl.getMinY(), this.groundProbePos.getY() - 12);
        while (this.groundProbePos.getY() > minY
                && lvl.isLoaded(this.groundProbePos)
                && lvl.getBlockState(this.groundProbePos).isAir()) {
            this.groundProbePos.move(0, -1, 0);
        }
        return this.groundProbePos.getY() + 1.0;
    }

    private void spawnClientCrystalMotes() {
        int charge = getPulseChargeTicks();
        if (charge > 0) {
            double ang = (this.tickCount * 0.55) + this.random.nextDouble() * Mth.TWO_PI;
            double rad = 1.25 - getPulseChargeProgress(0.0F) * 0.72;
            double px = this.getX() + Math.cos(ang) * rad;
            double py = this.getEyeY() + (this.random.nextDouble() - 0.5) * 0.5;
            double pz = this.getZ() + Math.sin(ang) * rad;
            this.level().addParticle(
                    this.random.nextBoolean() ? AMETHYST_PULSE_DUST : ARCANE_CYAN_DUST,
                    px, py, pz, (this.getX() - px) * 0.14, 0.0, (this.getZ() - pz) * 0.14);
        } else if (this.random.nextInt(10) == 0) {
            this.level().addParticle(
                    AMETHYST_PULSE_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.9,
                    this.getY() + 0.55 + this.random.nextDouble() * 0.65,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.9,
                    0.0, 0.015, 0.0);
        }
    }

    public int getPulseChargeTicks() {
        return Math.max(0, this.entityData.get(DATA_PULSE_CHARGE));
    }

    public void setPulseChargeTicks(int ticks) {
        int clamped = Math.clamp(ticks, 0, PULSE_CHARGE_TICKS);
        if (this.entityData.get(DATA_PULSE_CHARGE) != clamped) {
            this.entityData.set(DATA_PULSE_CHARGE, clamped);
        }
    }

    public float getPulseChargeProgress(float partialTick) {
        int ticks = getPulseChargeTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        return Math.clamp((ticks + partialTick * 0.5F) / (float) PULSE_CHARGE_TICKS, 0.0F, 1.0F);
    }

    public int getPulseFlashTicks() {
        return Math.max(0, this.entityData.get(DATA_PULSE_FLASH));
    }

    public void setPulseFlashTicks(int ticks) {
        int clamped = Math.clamp(ticks, 0, PULSE_FLASH_TICKS);
        if (this.entityData.get(DATA_PULSE_FLASH) != clamped) {
            this.entityData.set(DATA_PULSE_FLASH, clamped);
        }
    }

    public float getPulseFlashProgress(float partialTick) {
        int ticks = getPulseFlashTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        return Math.clamp((ticks - partialTick * 0.5F) / (float) PULSE_FLASH_TICKS, 0.0F, 1.0F);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.DIM_CRYSTAL_CHIME.get();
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
    public int getAmbientSoundInterval() {
        return 260;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.SENTINEL_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.SENTINEL_DEATH.get();
    }

    /** Zero-GC cavern strafing orbit and telegraphed radial arcane pulse goal. */
    private static final class SentinelOrbitAndPulseGoal extends Goal {
        private static final double MAX_ENGAGE_SQ = 676.0; // 26 blocks

        private final AmethystMimicSentinelEntity sentinel;
        private int strafeDir = 1;
        private int pulseCooldown = 25;
        private int chargeTimer = 0;

        private SentinelOrbitAndPulseGoal(AmethystMimicSentinelEntity sentinel) {
            this.sentinel = sentinel;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.sentinel.getTarget();
            return target != null && target.isAlive() && this.sentinel.distanceToSqr(target) <= MAX_ENGAGE_SQ;
        }

        @Override
        public boolean canContinueToUse() {
            return canUse();
        }

        @Override
        public void start() {
            this.strafeDir = this.sentinel.getRandom().nextBoolean() ? 1 : -1;
            this.chargeTimer = 0;
        }

        @Override
        public void stop() {
            this.chargeTimer = 0;
            this.sentinel.setPulseChargeTicks(0);
        }

        @Override
        public void tick() {
            LivingEntity target = this.sentinel.getTarget();
            if (target == null || !target.isAlive()) {
                return;
            }
            this.sentinel.getLookControl().setLookAt(target, 32.0F, 32.0F);
            double distSq = this.sentinel.distanceToSqr(target);
            boolean hasLos = this.sentinel.getSensing().hasLineOfSight(target);

            double dx = target.getX() - this.sentinel.getX();
            double dz = target.getZ() - this.sentinel.getZ();
            double hDist = Math.max(0.1, Math.hypot(dx, dz));
            double radX = dx / hDist;
            double radZ = dz / hDist;
            double tanX = -radZ * this.strafeDir;
            double tanZ = radX * this.strafeDir;

            double approach = (hDist > 5.0 || !hasLos) ? 0.14 : ((hDist < 3.0) ? -0.10 : 0.02);
            double desiredY = target.getY() + 1.85 + Mth.sin(this.sentinel.tickCount * 0.10F) * 0.35;
            double vy = Math.clamp((desiredY - this.sentinel.getY()) * 0.09, -0.12, 0.12);

            Vec3 cur = this.sentinel.getDeltaMovement();
            this.sentinel.setDeltaMovement(
                    Mth.lerp(0.20, cur.x, radX * approach + tanX * 0.10),
                    Mth.lerp(0.20, cur.y, vy),
                    Mth.lerp(0.20, cur.z, radZ * approach + tanZ * 0.10));

            if (this.chargeTimer > 0) {
                if (!hasLos || distSq > (PULSE_RADIUS + 2.5) * (PULSE_RADIUS + 2.5)) {
                    this.chargeTimer = 0;
                    this.sentinel.setPulseChargeTicks(0);
                    return;
                }
                this.chargeTimer++;
                this.sentinel.setPulseChargeTicks(this.chargeTimer);
                if (this.chargeTimer >= PULSE_CHARGE_TICKS) {
                    this.chargeTimer = 0;
                    this.sentinel.setPulseChargeTicks(0);
                    this.pulseCooldown = PULSE_COOLDOWN_TICKS + this.sentinel.getRandom().nextInt(24);
                    if (this.sentinel.level() instanceof ServerLevel serverLevel) {
                        this.sentinel.executeArcanePulse(serverLevel);
                    }
                }
                return;
            }

            if (this.pulseCooldown > 0) {
                this.pulseCooldown--;
            } else if (hasLos && distSq <= PULSE_RADIUS_SQ) {
                this.chargeTimer = 1;
                this.sentinel.setPulseChargeTicks(1);
                if (this.sentinel.level() instanceof ServerLevel serverLevel) {
                    serverLevel.playSound(
                            null,
                            this.sentinel.getX(),
                            this.sentinel.getEyeY(),
                            this.sentinel.getZ(),
                            ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                            SoundSource.HOSTILE,
                            0.90F,
                            1.42F);
                }
            }
        }
    }

    /** Zero-GC slow subterranean patrol drift using primitive coordinates. */
    private static final class SentinelCavernDriftGoal extends Goal {
        private final AmethystMimicSentinelEntity sentinel;
        private double wpX;
        private double wpY;
        private double wpZ;
        private boolean hasWaypoint = false;
        private int retargetTicks = 0;

        private SentinelCavernDriftGoal(AmethystMimicSentinelEntity sentinel) {
            this.sentinel = sentinel;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.sentinel.getTarget() == null;
        }

        @Override
        public void tick() {
            double dx = this.wpX - this.sentinel.getX();
            double dy = this.wpY - this.sentinel.getY();
            double dz = this.wpZ - this.sentinel.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;

            if (--this.retargetTicks <= 0 || !this.hasWaypoint || distSq < 4.0) {
                RandomSource rnd = this.sentinel.getRandom();
                double groundY = Double.isNaN(this.sentinel.cachedGroundY)
                        ? this.sentinel.sampleGroundHeightBelow()
                        : this.sentinel.cachedGroundY;
                WorldBorder border = this.sentinel.level().getWorldBorder();
                double minBx = border.getMinX() + 3.0;
                double maxBx = border.getMaxX() - 3.0;
                double minBz = border.getMinZ() + 3.0;
                double maxBz = border.getMaxZ() - 3.0;
                double rawX = this.sentinel.getX() + (rnd.nextDouble() - 0.5) * 10.0;
                double rawZ = this.sentinel.getZ() + (rnd.nextDouble() - 0.5) * 10.0;
                this.wpX = minBx <= maxBx ? Math.clamp(rawX, minBx, maxBx) : border.getCenterX();
                this.wpZ = minBz <= maxBz ? Math.clamp(rawZ, minBz, maxBz) : border.getCenterZ();
                double minBy = this.sentinel.level().getMinY() + 4.0;
                double maxBy = MAX_CAVE_SPAWN_Y - 2.0;
                double rawY = groundY + 1.8 + rnd.nextDouble() * 1.6;
                this.wpY = minBy <= maxBy ? Math.clamp(rawY, minBy, maxBy) : maxBy;
                this.hasWaypoint = true;
                this.retargetTicks = 70 + rnd.nextInt(50);
                dx = this.wpX - this.sentinel.getX();
                dy = this.wpY - this.sentinel.getY();
                dz = this.wpZ - this.sentinel.getZ();
                distSq = dx * dx + dy * dy + dz * dz;
            }

            double invLen = 1.0 / Math.max(0.2, Math.sqrt(distSq));
            Vec3 cur = this.sentinel.getDeltaMovement();
            this.sentinel.setDeltaMovement(
                    Mth.lerp(0.12, cur.x, dx * invLen * 0.08),
                    Mth.lerp(0.12, cur.y, dy * invLen * 0.07),
                    Mth.lerp(0.12, cur.z, dz * invLen * 0.08));
        }
    }
}
