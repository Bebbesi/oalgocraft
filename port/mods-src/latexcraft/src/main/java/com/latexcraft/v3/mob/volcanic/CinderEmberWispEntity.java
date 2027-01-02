package com.latexcraft.v3.mob.volcanic;

import com.latexcraft.v2.ModSoundsV2;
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
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.control.FlyingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.navigation.FlyingPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Cinder Ember Wisp ({@code latexcraft:v3_cinder_ember_wisp}, {@code 16 HP}, fire &amp; Molten
 * Black Latex immune).
 *
 * <p>Floating volcanic spark-latex sprite darting gracefully around glowing obsidian pinnacles and
 * thermal vents; flees in a sparkling ember ribbon when startled and drops
 * {@code latexcraft:v3_cinder_ember_wisp_dust} (Molten Cinder Dust).
 *
 * <p>Strictly dedicated-server safe and zero-GC in tick/drift/spawn hot paths.
 */
public class CinderEmberWispEntity extends PathfinderMob {

    public static final String ENTITY_ID = VolcanicMobsIds.V3_CINDER_EMBER_WISP;

    public static final double MAX_HEALTH = 16.0;
    public static final double ARMOR = 1.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FLYING_SPEED = 0.44;
    public static final double FOLLOW_RANGE = 20.0;

    public static final int MIN_FLIGHT_Y = 36;
    public static final int MAX_FLIGHT_Y = 216;

    private static final DustParticleOptions EMBER_CORE_MOTE = new DustParticleOptions(0xE69228, 0.72F);
    private static final DustParticleOptions CRIMSON_SPARK_MOTE = new DustParticleOptions(0xDA2E56, 0.64F);

    private static final EntityDataAccessor<Boolean> DATA_DARTING =
            SynchedEntityData.defineId(CinderEmberWispEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int fleeTicks;
    private double fleeDirX;
    private double fleeDirZ;

    public CinderEmberWispEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 5;
        this.moveControl = new FlyingMoveControl<>(this, 28, true);
        this.setNoGravity(true);
        VolcanicImmunityHelper.configureVolcanicPathing(this);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean isWithinVolcanicFlightBand(int y) {
        return y >= MIN_FLIGHT_Y && y <= MAX_FLIGHT_Y;
    }

    public static boolean checkCinderWispSpawnRules(
            EntityType<CinderEmberWispEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || !isWithinVolcanicFlightBand(pos.getY())) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (!level.getBlockState(pos).isAir() || !level.getFluidState(pos).isEmpty()) {
            return false;
        }
        BlockPos.MutableBlockPos above = SPAWN_CHECK_POS.get().set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (level.isOutsideBuildHeight(above)) {
            return false;
        }
        return level.getBlockState(above).isAir() && level.getFluidState(above).isEmpty();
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
        builder.define(DATA_DARTING, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new WispEvadeGoal(this));
        this.goalSelector.addGoal(2, new PinnacleDartOrbitGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 12.0F));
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
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Floating volcanic sprite takes no fall damage
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    public boolean isDarting() {
        return this.entityData.get(DATA_DARTING);
    }

    private void setDarting(boolean darting) {
        if (this.entityData.get(DATA_DARTING) != darting) {
            this.entityData.set(DATA_DARTING, darting);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        if (VolcanicImmunityHelper.isFireOrMoltenDamage(source)) {
            return false;
        }
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt) {
            this.fleeTicks = 60;
            if (source.getEntity() != null) {
                double dx = this.getX() - source.getEntity().getX();
                double dz = this.getZ() - source.getEntity().getZ();
                double len = Math.hypot(dx, dz);
                if (len > 0.05) {
                    this.fleeDirX = dx / len;
                    this.fleeDirZ = dz / len;
                } else {
                    double ang = this.random.nextDouble() * (Math.PI * 2.0);
                    this.fleeDirX = Math.cos(ang);
                    this.fleeDirZ = Math.sin(ang);
                }
            }
            if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                serverLevel.sendParticles(
                        EMBER_CORE_MOTE,
                        this.getX(),
                        this.getY() + 0.35,
                        this.getZ(),
                        6, 0.28, 0.26, 0.28, 0.05
                );
            }
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientSparkTrail();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);
        if (this.fleeTicks > 0) {
            this.fleeTicks--;
        }
        if (this.fleeTicks > 0) {
            setDarting(true);
        }
    }

    private void spawnClientSparkTrail() {
        int stride = isDarting() ? 3 : 8;
        if ((this.tickCount % stride) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.48;
            double py = this.getY() + 0.22 + this.random.nextDouble() * 0.36;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.48;
            if ((this.tickCount % (stride * 3)) == 0) {
                this.level().addParticle(ParticleTypes.FLAME, px, py, pz, 0.0, 0.015, 0.0);
            } else {
                DustParticleOptions dust = (this.tickCount & 4) == 0 ? EMBER_CORE_MOTE : CRIMSON_SPARK_MOTE;
                this.level().addParticle(dust, px, py, pz, 0.0, 0.018, 0.0);
            }
        }
    }

    private boolean isOpenAirTargetValid(Level lvl, double tx, double ty, double tz) {
        int bx = Mth.floor(tx);
        int by = Mth.floor(ty);
        int bz = Mth.floor(tz);
        if (!isWithinVolcanicFlightBand(by)) {
            return false;
        }
        this.probePos.set(bx, by, bz);
        if (!lvl.isLoaded(this.probePos)) {
            return false;
        }
        return lvl.getBlockState(this.probePos).isAir() && lvl.getFluidState(this.probePos).isEmpty();
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V4_WISP_CHIME.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 340;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.46F;
    }

    @Override
    public float getVoicePitch() {
        return 1.12F + this.random.nextFloat() * 0.16F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.GOO_VENT_HISS.get();
    }

    private static final class WispEvadeGoal extends Goal {
        private final CinderEmberWispEntity wisp;

        private WispEvadeGoal(CinderEmberWispEntity wisp) {
            this.wisp = wisp;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.wisp.fleeTicks > 0;
        }

        @Override
        public boolean canContinueToUse() {
            return this.wisp.fleeTicks > 0;
        }

        @Override
        public void tick() {
            double tx = this.wisp.getX() + this.wisp.fleeDirX * 5.5;
            double ty = Math.clamp(this.wisp.getY() + 0.9, MIN_FLIGHT_Y + 2, MAX_FLIGHT_Y - 2);
            double tz = this.wisp.getZ() + this.wisp.fleeDirZ * 5.5;
            if (this.wisp.isOpenAirTargetValid(this.wisp.level(), tx, ty, tz)) {
                this.wisp.getMoveControl().setWantedPosition(tx, ty, tz, 1.45);
            }
        }
    }

    /**
     * Orbits and zips playfully around nearby glowing volcanic rock pinnacles, alternating gentle
     * circular glides with brisk sparkling darts.
     */
    private static final class PinnacleDartOrbitGoal extends Goal {
        private final CinderEmberWispEntity wisp;
        private double targetX;
        private double targetY;
        private double targetZ;
        private int retargetTicks;
        private boolean burstDart;

        private PinnacleDartOrbitGoal(CinderEmberWispEntity wisp) {
            this.wisp = wisp;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.wisp.fleeTicks <= 0;
        }

        @Override
        public boolean canContinueToUse() {
            return this.wisp.fleeTicks <= 0;
        }

        @Override
        public void start() {
            pickNextOrbitPoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.targetX - this.wisp.getX();
            double dy = this.targetY - this.wisp.getY();
            double dz = this.targetZ - this.wisp.getZ();
            if (this.retargetTicks <= 0 || (dx * dx + dy * dy + dz * dz) < 1.1) {
                pickNextOrbitPoint();
            }
            this.wisp.setDarting(this.burstDart);
            this.wisp.getMoveControl().setWantedPosition(
                    this.targetX, this.targetY, this.targetZ, this.burstDart ? 1.28 : 0.78);
        }

        private void pickNextOrbitPoint() {
            Level lvl = this.wisp.level();
            RandomSource rnd = this.wisp.getRandom();
            this.burstDart = rnd.nextInt(3) == 0;
            double minRad = this.burstDart ? 4.5 : 2.2;
            double maxRad = this.burstDart ? 9.5 : 5.5;

            for (int attempt = 0; attempt < 10; attempt++) {
                double ang = rnd.nextDouble() * (Math.PI * 2.0);
                double rad = minRad + rnd.nextDouble() * (maxRad - minRad);
                double cx = this.wisp.getX() + Math.cos(ang) * rad;
                double cy = Math.clamp(
                        this.wisp.getY() + (rnd.nextDouble() - 0.42) * 5.0,
                        MIN_FLIGHT_Y + 2,
                        MAX_FLIGHT_Y - 2
                );
                double cz = this.wisp.getZ() + Math.sin(ang) * rad;
                if (this.wisp.isOpenAirTargetValid(lvl, cx, cy, cz)) {
                    this.targetX = cx;
                    this.targetY = cy;
                    this.targetZ = cz;
                    this.retargetTicks = this.burstDart ? (24 + rnd.nextInt(20)) : (48 + rnd.nextInt(44));
                    if (this.burstDart && LatexSoundThrottle.tryAcquireEntityCooldown(
                            this.wisp, LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH, 48L)) {
                        this.wisp.playSound(
                                ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                                0.36F,
                                1.26F + rnd.nextFloat() * 0.14F
                        );
                    }
                    return;
                }
            }
            this.burstDart = false;
            this.targetX = this.wisp.getX();
            this.targetY = Math.clamp(this.wisp.getY() + 1.0, MIN_FLIGHT_Y + 2, MAX_FLIGHT_Y - 2);
            this.targetZ = this.wisp.getZ();
            this.retargetTicks = 30;
        }
    }
}
