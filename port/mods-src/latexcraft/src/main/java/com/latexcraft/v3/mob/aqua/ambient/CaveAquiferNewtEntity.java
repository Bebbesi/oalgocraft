package com.latexcraft.v3.mob.aqua.ambient;

import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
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
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.phys.Vec3;

/**
 * Cave Aquifer Newt ({@code latexcraft:v3_cave_aquifer_newt}, {@code 16 HP},
 * {@code MobCategory.UNDERGROUND_WATER_CREATURE}): glowing subterranean amphibian inhabiting
 * {@code v3_cave_flooded_biolum_grotto} and {@code v3_cave_liquid_white_aquifers}.
 *
 * <p>Swims smoothly through subterranean water, liquid white latex, and liquid goo aquifers while
 * also crawling gracefully onto damp cavern ledges. Feeding it a {@code latex_goo_ball},
 * {@code luminous_goo_bell}, or {@code minecraft:glow_ink_sac} heals the newt and grants the
 * explorer a subterranean Night Vision &amp; Water Breathing blessing.
 */
public final class CaveAquiferNewtEntity extends PathfinderMob {

    public static final String ENTITY_ID = "v3_cave_aquifer_newt";

    public static final double MAX_HEALTH = 16.0;
    public static final double ARMOR = 2.0;
    public static final double MOVEMENT_SPEED = 0.25;
    public static final double FLYING_SPEED = 0.32;
    public static final double FOLLOW_RANGE = 16.0;

    public static final int MAX_SPAWN_Y = 54;
    public static final int AMBIENT_SOUND_INTERVAL = 300;
    public static final float SOUND_VOLUME = 0.48F;

    private static final Identifier GOO_BALL_ID = ModIds.id(ModIds.LATEX_GOO_BALL);
    private static final Identifier GOO_BELL_ID = ModIdsV2.id("luminous_goo_bell");
    private static final Identifier GLOW_INK_SAC_ID = Identifier.withDefaultNamespace("glow_ink_sac");

    private static final DustParticleOptions AQUIFER_TEAL_DUST =
            new DustParticleOptions(0x36E0BA, 0.66F);
    private static final DustParticleOptions WHITE_PEARL_DUST =
            new DustParticleOptions(0xDDEEF2, 0.58F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(CaveAquiferNewtEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_AQUIFER_GLOW =
            SynchedEntityData.defineId(CaveAquiferNewtEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int happyTicks;
    private int fleeTicks;
    private double fleeDirX;
    private double fleeDirZ;
    private int lastBurstTick = -10;

    public CaveAquiferNewtEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 4;
        this.moveControl = new FlyingMoveControl<>(this, 20, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    /**
     * Subterranean aquifer spawn rule: strictly underground ({@code Y <= 54}, no sky view) in
     * habitable water, liquid white latex, or liquid goo aquifers (never lava/molten latex).
     */
    public static boolean checkAquiferNewtSpawnRules(
            EntityType<CaveAquiferNewtEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (!AquaAmbientFluidHelper.isSafeSpawnChunkPosition(level, pos)) {
            return false;
        }
        if (pos.getY() > MAX_SPAWN_Y || level.canSeeSky(pos)) {
            return false;
        }
        if (AquaAmbientFluidHelper.isHabitableFluid(level.getFluidState(pos))) {
            return true;
        }
        BlockPos.MutableBlockPos below = SPAWN_CHECK_POS.get();
        below.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(below)) {
            return false;
        }
        return AquaAmbientFluidHelper.isHabitableFluid(level.getFluidState(below));
    }

    /** Returns {@code true} if {@code stack} is a bioluminescent treat accepted by the newt. */
    public static boolean isAquiferTreat(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return GOO_BALL_ID.equals(key) || GOO_BELL_ID.equals(key) || GLOW_INK_SAC_ID.equals(key);
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        FlyingPathNavigation nav = new FlyingPathNavigation(this, level);
        nav.setCanOpenDoors(false);
        nav.setCanFloat(false);
        return nav;
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_IN_LIQUID, Boolean.TRUE);
        builder.define(DATA_AQUIFER_GLOW, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new NewtAquiferFleeGoal(this));
        this.goalSelector.addGoal(2, new NewtFollowTreatGoal(this));
        this.goalSelector.addGoal(3, new NewtAquiferExploreGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 10.0F));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    @Override
    public boolean isPushedByFluid(Fluid fluid) {
        return false;
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Amphibious subterranean aquifer newt
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        return AquaAmbientFluidHelper.isHabitableFluidAt(
                this.level(), this.probePos, this.getX(), this.getY() + 0.18, this.getZ());
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public boolean isAquiferGlowing() {
        return this.entityData.get(DATA_AQUIFER_GLOW);
    }

    private void setSyncedInLiquid(boolean inLiquid) {
        if (this.entityData.get(DATA_IN_LIQUID) != inLiquid) {
            this.entityData.set(DATA_IN_LIQUID, inLiquid);
        }
    }

    private void setAquiferGlowing(boolean glowing) {
        if (this.entityData.get(DATA_AQUIFER_GLOW) != glowing) {
            this.entityData.set(DATA_AQUIFER_GLOW, glowing);
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 6) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt) {
            this.fleeTicks = 55;
            if (source.getEntity() != null) {
                double dx = this.getX() - source.getEntity().getX();
                double dz = this.getZ() - source.getEntity().getZ();
                double len = Math.max(0.05, Math.hypot(dx, dz));
                this.fleeDirX = dx / len;
                this.fleeDirZ = dz / len;
            } else {
                double ang = this.random.nextDouble() * Mth.TWO_PI;
                this.fleeDirX = Math.cos(ang);
                this.fleeDirZ = Math.sin(ang);
            }
            if (canEmitServerBurst()
                    && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 40.0)) {
                serverLevel.sendParticles(
                        AQUIFER_TEAL_DUST,
                        this.getX(),
                        this.getY() + 0.25,
                        this.getZ(),
                        6,
                        0.25,
                        0.18,
                        0.25,
                        0.03
                );
            }
        }
        return hurt;
    }

    @Override
    protected InteractionResult mobInteract(Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (!isAquiferTreat(stack)) {
            return super.mobInteract(player, hand);
        }
        if (this.level().isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!player.getAbilities().instabuild) {
            stack.shrink(1);
        }
        this.heal(5.0F);
        this.happyTicks = 90;
        setAquiferGlowing(true);
        player.addEffect(new MobEffectInstance(MobEffects.NIGHT_VISION, 360, 0, false, true, true));
        player.addEffect(new MobEffectInstance(MobEffects.WATER_BREATHING, 240, 0, false, true, true));
        this.playSound(ModSoundsV2.V7_AXOLOTL_CHIRP.get(), 0.52F, 1.18F);
        if (this.level() instanceof ServerLevel sl
                && canEmitServerBurst()
                && sl.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 40.0)) {
            sl.sendParticles(ParticleTypes.HEART, this.getX(), this.getY() + 0.48, this.getZ(), 4, 0.24, 0.16, 0.24, 0.02);
            sl.sendParticles(AQUIFER_TEAL_DUST, this.getX(), this.getY() + 0.34, this.getZ(), 6, 0.26, 0.18, 0.26, 0.02);
        }
        return InteractionResult.CONSUME;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
        if (this.level().isClientSide()) {
            int stride = isAquiferGlowing() ? 6 : 11;
            if ((this.tickCount % stride) == 0) {
                DustParticleOptions dust = ((this.tickCount / stride) & 1) == 0 ? AQUIFER_TEAL_DUST : WHITE_PEARL_DUST;
                this.level().addParticle(
                        dust,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.42,
                        this.getY() + 0.26,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.42,
                        0.0,
                        0.012,
                        0.0
                );
            }
            return;
        }

        if (this.fleeTicks > 0) {
            this.fleeTicks--;
        }
        if (this.happyTicks > 0) {
            this.happyTicks--;
            if (this.happyTicks == 0) {
                setAquiferGlowing(false);
            }
        }

        boolean liquid = isInAnyLiquid();
        this.setNoGravity(liquid);
        setSyncedInLiquid(liquid);

        if (liquid && this.fleeTicks <= 0) {
            Vec3 v = this.getDeltaMovement();
            this.setDeltaMovement(v.x * 0.92, v.y * 0.88, v.z * 0.92);
        }
    }

    private void steerAmphibiously(double desiredX, double desiredY, double desiredZ) {
        Vec3 cur = this.getDeltaMovement();
        double nx = Mth.lerp(0.22, cur.x, desiredX);
        double ny = this.isSyncedInLiquid() ? Mth.lerp(0.22, cur.y, desiredY) : cur.y;
        double nz = Mth.lerp(0.22, cur.z, desiredZ);
        this.setDeltaMovement(nx, ny, nz);
        if (nx * nx + nz * nz > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(nz, nx) * (180.0 / Math.PI)) - 90.0F;
            float deltaYaw = Mth.wrapDegrees(targetYaw - this.getYRot());
            float steppedYaw = this.getYRot() + Math.clamp(deltaYaw, -15.0F, 15.0F);
            this.setYRot(steppedYaw);
            this.yBodyRot = steppedYaw;
            this.yHeadRot = steppedYaw;
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V7_AXOLOTL_CHIRP.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return AMBIENT_SOUND_INTERVAL;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    @Override
    protected float getSoundVolume() {
        return SOUND_VOLUME;
    }

    /** Swift submerged or damp-ledge retreat when startled. */
    private static final class NewtAquiferFleeGoal extends Goal {
        private final CaveAquiferNewtEntity newt;

        private NewtAquiferFleeGoal(CaveAquiferNewtEntity newt) {
            this.newt = newt;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.newt.fleeTicks > 0;
        }

        @Override
        public void tick() {
            double spd = this.newt.isSyncedInLiquid() ? 0.32 : 0.18;
            this.newt.steerAmphibiously(this.newt.fleeDirX * spd, -0.02, this.newt.fleeDirZ * spd);
        }
    }

    /** Curious approach toward players holding bioluminescent aquifer treats. */
    private static final class NewtFollowTreatGoal extends Goal {
        private final CaveAquiferNewtEntity newt;
        private Player temptingPlayer;

        private NewtFollowTreatGoal(CaveAquiferNewtEntity newt) {
            this.newt = newt;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.newt.fleeTicks > 0 || (this.newt.tickCount & 7) != 0) {
                return false;
            }
            Player nearest = this.newt.level().getNearestPlayer(this.newt, 10.0);
            if (nearest != null && nearest.isAlive() && !nearest.isSpectator()
                    && (isAquiferTreat(nearest.getMainHandItem()) || isAquiferTreat(nearest.getOffhandItem()))) {
                this.temptingPlayer = nearest;
                return true;
            }
            return false;
        }

        @Override
        public boolean canContinueToUse() {
            return this.newt.fleeTicks <= 0
                    && this.temptingPlayer != null
                    && this.temptingPlayer.isAlive()
                    && !this.temptingPlayer.isSpectator()
                    && this.newt.distanceToSqr(this.temptingPlayer) <= 144.0
                    && (isAquiferTreat(this.temptingPlayer.getMainHandItem())
                            || isAquiferTreat(this.temptingPlayer.getOffhandItem()));
        }

        @Override
        public void stop() {
            this.temptingPlayer = null;
        }

        @Override
        public void tick() {
            if (this.temptingPlayer == null) {
                return;
            }
            this.newt.getLookControl().setLookAt(this.temptingPlayer, 26.0F, 22.0F);
            double dx = this.temptingPlayer.getX() - this.newt.getX();
            double dy = (this.temptingPlayer.getY() + 0.45) - this.newt.getY();
            double dz = this.temptingPlayer.getZ() - this.newt.getZ();
            double dSq = dx * dx + dy * dy + dz * dz;
            if (dSq > 3.0) {
                double spd = this.newt.isSyncedInLiquid() ? 0.21 : 0.13;
                double inv = spd / Math.sqrt(dSq);
                this.newt.steerAmphibiously(dx * inv, dy * inv, dz * inv);
            }
        }
    }

    /** Subterranean aquifer swim &amp; damp grotto shore patrol preferring cool pools below Y=54. */
    private static final class NewtAquiferExploreGoal extends Goal {
        private final CaveAquiferNewtEntity newt;
        private boolean hasWaypoint;
        private double wx;
        private double wy;
        private double wz;
        private int retargetTicks;

        private NewtAquiferExploreGoal(CaveAquiferNewtEntity newt) {
            this.newt = newt;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.newt.fleeTicks <= 0;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.wx - this.newt.getX();
            double dy = this.wy - this.newt.getY();
            double dz = this.wz - this.newt.getZ();
            double dSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasWaypoint || this.retargetTicks <= 0 || dSq < 1.4) {
                pickWaypoint();
                dx = this.wx - this.newt.getX();
                dy = this.wy - this.newt.getY();
                dz = this.wz - this.newt.getZ();
                dSq = dx * dx + dy * dy + dz * dz;
            }
            if (dSq > 0.0025) {
                double spd = this.newt.isSyncedInLiquid() ? 0.18 : 0.11;
                double inv = spd / Math.sqrt(dSq);
                this.newt.steerAmphibiously(dx * inv, dy * inv, dz * inv);
            }
        }

        private void pickWaypoint() {
            Level lvl = this.newt.level();
            RandomSource rnd = this.newt.random;
            double minY = lvl.getMinY() + 4.0;
            double maxY = Math.min(MAX_SPAWN_Y, lvl.getMaxY() - 8.0);

            // Prefer submerged aquifer fluid waypoints first (keeping the newt in flooded caverns)
            for (int attempt = 0; attempt < 8; attempt++) {
                double ang = rnd.nextDouble() * Mth.TWO_PI;
                double rad = 2.4 + rnd.nextDouble() * 4.6;
                double cx = AquaAmbientFluidHelper.clampBorderX(lvl, this.newt.getX() + Math.cos(ang) * rad);
                double desiredY = this.newt.getY() + (rnd.nextDouble() - 0.5) * 1.8;
                double cy = minY <= maxY ? Math.clamp(desiredY, minY, maxY) : minY;
                double cz = AquaAmbientFluidHelper.clampBorderZ(lvl, this.newt.getZ() + Math.sin(ang) * rad);
                if (AquaAmbientFluidHelper.isHabitableFluidAt(lvl, this.newt.probePos, cx, cy, cz)) {
                    this.wx = cx;
                    this.wy = cy;
                    this.wz = cz;
                    this.retargetTicks = 44 + rnd.nextInt(40);
                    this.hasWaypoint = true;
                    return;
                }
            }

            // Fallback: gentle damp-shore crawl waypoint
            double ang = rnd.nextDouble() * Mth.TWO_PI;
            double rad = 2.0 + rnd.nextDouble() * 3.0;
            this.wx = AquaAmbientFluidHelper.clampBorderX(lvl, this.newt.getX() + Math.cos(ang) * rad);
            double desiredY = this.newt.getY() + (rnd.nextDouble() - 0.5) * 1.0;
            this.wy = minY <= maxY ? Math.clamp(desiredY, minY, maxY) : minY;
            this.wz = AquaAmbientFluidHelper.clampBorderZ(lvl, this.newt.getZ() + Math.sin(ang) * rad);
            this.retargetTicks = 34 + rnd.nextInt(30);
            this.hasWaypoint = true;
        }
    }
}
