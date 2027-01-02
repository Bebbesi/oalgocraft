package com.latexcraft.v2.mob.v4.aquatic;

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
 * Cavern Crystal Wisp ({@code latexcraft:cavern_crystal_wisp}): peaceful floating translucent
 * violet-cyan crystal lantern wisp with orbiting shards drifting serenely through dry vaulted
 * caves ({@code Y = 14..52}).
 *
 * <p>Strictly zero-GC in tick/drift/spawn hot paths (reusable {@link BlockPos.MutableBlockPos},
 * scalar coordinate math, static {@link DustParticleOptions}).
 */
public class CavernCrystalWispEntity extends PathfinderMob {

    public static final String ENTITY_ID = "cavern_crystal_wisp";
    public static final int MIN_CAVE_Y = 14;
    public static final int MAX_CAVE_Y = 52;

    public static final double MAX_HEALTH = 12.0;
    public static final double MOVEMENT_SPEED = 0.24;
    public static final double FLYING_SPEED = 0.32;
    public static final double FOLLOW_RANGE = 20.0;

    private static final DustParticleOptions VIOLET_LANTERN_MOTE =
            new DustParticleOptions(0xC266FF, 0.72F);
    private static final DustParticleOptions CYAN_SHARD_SPARK =
            new DustParticleOptions(0x66EEFF, 0.62F);

    private static final EntityDataAccessor<Boolean> DATA_EXCITED =
            SynchedEntityData.defineId(CavernCrystalWispEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int fleeTicks;
    private double fleeDirX;
    private double fleeDirZ;

    public CavernCrystalWispEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 3;
        this.moveControl = new FlyingMoveControl<>(this, 24, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    /** Pure altitude band helper confirming {@code Y in [14..52]} dry cavern band. */
    public static boolean isWithinCavernAltitude(int y) {
        return y >= MIN_CAVE_Y && y <= MAX_CAVE_Y;
    }

    public static boolean checkCavernWispSpawnRules(
            EntityType<CavernCrystalWispEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || !isWithinCavernAltitude(pos.getY())) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (!level.getBlockState(pos).isAir() || !level.getFluidState(pos).isEmpty()) {
            return false;
        }
        BlockPos.MutableBlockPos check = SPAWN_CHECK_POS.get();
        check.set(pos.getX(), pos.getY() + 1, pos.getZ());
        return level.getBlockState(check).isAir() && level.getFluidState(check).isEmpty();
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
        builder.define(DATA_EXCITED, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new WispFleeGoal(this));
        this.goalSelector.addGoal(2, new WispCavernDriftGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 12.0F));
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
        // Floating wisp: no fall damage
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    public boolean isExcited() {
        return this.entityData.get(DATA_EXCITED);
    }

    private void setExcited(boolean excited) {
        if (this.entityData.get(DATA_EXCITED) != excited) {
            this.entityData.set(DATA_EXCITED, excited);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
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
            serverLevel.sendParticles(
                    CYAN_SHARD_SPARK,
                    this.getX(),
                    this.getY() + 0.45,
                    this.getZ(),
                    8,
                    0.28,
                    0.28,
                    0.28,
                    0.05);
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientWispMotes();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);
        if (this.fleeTicks > 0) {
            this.fleeTicks--;
        }
        boolean excited = this.fleeTicks > 0
                || ((this.tickCount % 20) == 0 && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 6.0))
                || (isExcited() && (this.tickCount % 20) != 0);
        setExcited(excited);
    }

    private void spawnClientWispMotes() {
        int interval = isExcited() ? 5 : 10;
        if ((this.tickCount % interval) == 0) {
            DustParticleOptions dust = (this.tickCount & 8) == 0 ? VIOLET_LANTERN_MOTE : CYAN_SHARD_SPARK;
            this.level().addParticle(
                    dust,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.55,
                    this.getY() + 0.28 + this.random.nextDouble() * 0.45,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.55,
                    0.0,
                    0.015,
                    0.0);
        }
    }

    private boolean isDryAirTargetValid(Level lvl, double tx, double ty, double tz) {
        int bx = Mth.floor(tx);
        int by = Mth.floor(ty);
        int bz = Mth.floor(tz);
        if (!isWithinCavernAltitude(by)) {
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
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    @Override
    public int getAmbientSoundInterval() {
        return 320;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.DIM_CRYSTAL_CHIME.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.GOO_HEAL_PULSE.get();
    }

    private static final class WispFleeGoal extends Goal {
        private final CavernCrystalWispEntity mob;

        private WispFleeGoal(CavernCrystalWispEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.mob.fleeTicks > 0;
        }

        @Override
        public boolean canContinueToUse() {
            return this.mob.fleeTicks > 0;
        }

        @Override
        public void tick() {
            double tx = this.mob.getX() + this.mob.fleeDirX * 5.0;
            double ty = Math.clamp(this.mob.getY() + 0.6, MIN_CAVE_Y + 1, MAX_CAVE_Y - 1);
            double tz = this.mob.getZ() + this.mob.fleeDirZ * 5.0;
            if (this.mob.isDryAirTargetValid(this.mob.level(), tx, ty, tz)) {
                this.mob.getMoveControl().setWantedPosition(tx, ty, tz, 1.35);
            }
        }
    }

    private static final class WispCavernDriftGoal extends Goal {
        private final CavernCrystalWispEntity mob;
        private double targetX;
        private double targetY;
        private double targetZ;
        private int retargetTicks;

        private WispCavernDriftGoal(CavernCrystalWispEntity mob) {
            this.mob = mob;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.mob.fleeTicks <= 0;
        }

        @Override
        public boolean canContinueToUse() {
            return this.mob.fleeTicks <= 0;
        }

        @Override
        public void start() {
            pickNewDriftTarget();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.targetX - this.mob.getX();
            double dy = this.targetY - this.mob.getY();
            double dz = this.targetZ - this.mob.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;
            if (this.retargetTicks <= 0 || distSq < 0.9) {
                pickNewDriftTarget();
            }
            this.mob.getMoveControl().setWantedPosition(this.targetX, this.targetY, this.targetZ, 0.72);
        }

        private void pickNewDriftTarget() {
            Level lvl = this.mob.level();
            RandomSource rnd = this.mob.getRandom();
            for (int attempt = 0; attempt < 10; attempt++) {
                double ang = rnd.nextDouble() * (Math.PI * 2.0);
                double rad = 2.0 + rnd.nextDouble() * 5.0;
                double cx = this.mob.getX() + Math.cos(ang) * rad;
                double cy = Math.clamp(this.mob.getY() + (rnd.nextDouble() - 0.5) * 3.5, MIN_CAVE_Y + 1, MAX_CAVE_Y - 1);
                double cz = this.mob.getZ() + Math.sin(ang) * rad;
                if (this.mob.isDryAirTargetValid(lvl, cx, cy, cz)) {
                    this.targetX = cx;
                    this.targetY = cy;
                    this.targetZ = cz;
                    this.retargetTicks = 45 + rnd.nextInt(55);
                    return;
                }
            }
            this.targetX = this.mob.getX();
            this.targetY = Math.clamp(this.mob.getY(), MIN_CAVE_Y + 1, MAX_CAVE_Y - 1);
            this.targetZ = this.mob.getZ();
            this.retargetTicks = 30;
        }
    }
}
