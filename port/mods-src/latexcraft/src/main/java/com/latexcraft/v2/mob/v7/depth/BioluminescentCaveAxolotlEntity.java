package com.latexcraft.v2.mob.v7.depth;

import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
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
import net.minecraft.world.level.border.WorldBorder;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.common.Tags;

/**
 * Bioluminescent Cave Axolotl ({@code latexcraft:bioluminescent_cave_axolotl}): friendly glowing
 * rose-cyan aquatic salamander ({@code 20 HP}) inhabiting subterranean water, liquid latex, and
 * liquid goo pools. Feeding it {@code latex_goo_ball} or {@code luminous_goo_bell} heals it and
 * grants the player a brief cavern Regeneration + Night Vision blessing!
 */
public final class BioluminescentCaveAxolotlEntity extends PathfinderMob {
    public static final String ENTITY_ID = "bioluminescent_cave_axolotl";

    public static final double MAX_HEALTH = 20.0;
    public static final double ARMOR = 2.0;
    public static final double MOVEMENT_SPEED = 0.26;
    public static final double FLYING_SPEED = 0.34;
    public static final double FOLLOW_RANGE = 16.0;
    public static final int MAX_SPAWN_Y = 53;

    private static final Identifier V7_AXOLOTL_CHIRP_ID = ModIdsV2.id("v7_axolotl_chirp");
    private static final Identifier GOO_BALL_ID = ModIds.id(ModIds.LATEX_GOO_BALL);
    private static final Identifier GOO_BELL_ID = ModIdsV2.id("luminous_goo_bell");

    private static final DustParticleOptions AXOLOTL_ROSE_DUST =
            new DustParticleOptions(0xF676D8, 0.72F);
    private static final DustParticleOptions AXOLOTL_CYAN_DUST =
            new DustParticleOptions(0x52F6FF, 0.66F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(BioluminescentCaveAxolotlEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Integer> DATA_HAPPY_TICKS =
            SynchedEntityData.defineId(BioluminescentCaveAxolotlEntity.class, EntityDataSerializers.INT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int happyTicks;
    private int panicTicks;
    private double panicDirX;
    private double panicDirZ;

    public BioluminescentCaveAxolotlEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 3;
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

    /** Subterranean pool spawn rule supporting water, liquid latex, and liquid goo below {@code Y < 54}. */
    public static boolean checkCaveAxolotlSpawnRules(
            EntityType<BioluminescentCaveAxolotlEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null) {
            return false;
        }
        if (pos.getY() > MAX_SPAWN_Y || level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (level.canSeeSky(pos)) {
            return false;
        }
        FluidState here = level.getFluidState(pos);
        if (isSwimmableFluid(here)) {
            return true;
        }
        BlockPos.MutableBlockPos checkPos = SPAWN_CHECK_POS.get();
        checkPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos)) {
            return false;
        }
        return isSwimmableFluid(level.getFluidState(checkPos));
    }

    public static boolean isSwimmableFluid(FluidState fs) {
        if (fs == null || fs.isEmpty() || fs.is(Tags.Fluids.LAVA)) {
            return false;
        }
        return ModFluidsV2.isAnyV2Fluid(fs.getType()) || !fs.isEmpty();
    }

    public static boolean isTreatItem(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return GOO_BALL_ID.equals(key) || GOO_BELL_ID.equals(key);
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
        builder.define(DATA_HAPPY_TICKS, 0);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new AxolotlPanicDartGoal(this));
        this.goalSelector.addGoal(2, new AxolotlFollowTreatGoal(this));
        this.goalSelector.addGoal(3, new AxolotlPoolSwimGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 12.0F));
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
        this.probePos.set(Mth.floor(this.getX()), Mth.floor(this.getY() + 0.20), Mth.floor(this.getZ()));
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return false;
        }
        return isSwimmableFluid(lvl.getFluidState(this.probePos));
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public boolean isHappyGlowing() {
        return this.entityData.get(DATA_HAPPY_TICKS) > 0;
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
        // Amphibious glowing cave salamander
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(level, source, amount);
        if (hurt && source.getEntity() != null) {
            double dx = this.getX() - source.getEntity().getX();
            double dz = this.getZ() - source.getEntity().getZ();
            double len = Math.max(0.001, Math.hypot(dx, dz));
            this.panicDirX = dx / len;
            this.panicDirZ = dz / len;
            this.panicTicks = 50;
        }
        return hurt;
    }

    @Override
    protected InteractionResult mobInteract(Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (!isTreatItem(stack)) {
            return super.mobInteract(player, hand);
        }
        if (this.level().isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!player.getAbilities().instabuild) {
            stack.shrink(1);
        }
        this.heal(6.0F);
        this.happyTicks = 80;
        if (this.entityData.get(DATA_HAPPY_TICKS) <= 0) {
            this.entityData.set(DATA_HAPPY_TICKS, 1);
        }
        player.addEffect(new MobEffectInstance(MobEffects.REGENERATION, 120, 0, false, true, true));
        player.addEffect(new MobEffectInstance(MobEffects.NIGHT_VISION, 400, 0, false, true, true));
        this.playSound(resolveAxolotlChirpSound(), 0.80F, 1.20F);
        if (this.level() instanceof ServerLevel sl) {
            sl.sendParticles(ParticleTypes.HEART, this.getX(), this.getY() + 0.55, this.getZ(), 5, 0.28, 0.20, 0.28, 0.02);
            sl.sendParticles(AXOLOTL_ROSE_DUST, this.getX(), this.getY() + 0.40, this.getZ(), 6, 0.30, 0.20, 0.30, 0.02);
            sl.sendParticles(AXOLOTL_CYAN_DUST, this.getX(), this.getY() + 0.40, this.getZ(), 6, 0.30, 0.20, 0.30, 0.02);
        }
        return InteractionResult.CONSUME;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
        if (!this.level().isClientSide()) {
            if (this.panicTicks > 0) {
                this.panicTicks--;
            }
            if (this.happyTicks > 0) {
                this.happyTicks--;
                if (this.happyTicks == 0 && this.entityData.get(DATA_HAPPY_TICKS) != 0) {
                    this.entityData.set(DATA_HAPPY_TICKS, 0);
                }
            }
            boolean liquid = isInAnyLiquid();
            this.setNoGravity(liquid);
            if (this.entityData.get(DATA_IN_LIQUID) != liquid) {
                this.entityData.set(DATA_IN_LIQUID, liquid);
            }
            if (liquid && this.panicTicks <= 0) {
                Vec3 v = this.getDeltaMovement();
                this.setDeltaMovement(v.x * 0.93, v.y * 0.88, v.z * 0.93);
            }
        } else if ((this.tickCount % 8) == 0) {
            this.level().addParticle(
                    ((this.tickCount / 8) & 1) == 0 ? AXOLOTL_ROSE_DUST : AXOLOTL_CYAN_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.45,
                    this.getY() + 0.32,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.45,
                    0.0, 0.012, 0.0
            );
        }
    }

    private void steerSmoothly(double desiredX, double desiredY, double desiredZ) {
        Vec3 cur = this.getDeltaMovement();
        double nx = Mth.lerp(0.22, cur.x, desiredX);
        double ny = this.isSyncedInLiquid() ? Mth.lerp(0.22, cur.y, desiredY) : cur.y;
        double nz = Mth.lerp(0.22, cur.z, desiredZ);
        this.setDeltaMovement(nx, ny, nz);
        if (nx * nx + nz * nz > 1.0E-4) {
            float targetYaw = (float) (Mth.atan2(nz, nx) * (180.0 / Math.PI)) - 90.0F;
            float deltaYaw = Mth.wrapDegrees(targetYaw - this.getYRot());
            float steppedYaw = this.getYRot() + Math.clamp(deltaYaw, -16.0F, 16.0F);
            this.setYRot(steppedYaw);
            this.yBodyRot = steppedYaw;
            this.yHeadRot = steppedYaw;
        }
    }

    private static SoundEvent resolveAxolotlChirpSound() {
        return BuiltInRegistries.SOUND_EVENT.getOptional(V7_AXOLOTL_CHIRP_ID)
                .orElseGet(ModSoundsV2.DIM_CRYSTAL_CHIME);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return resolveAxolotlChirpSound();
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
        return ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    private static double clampBorderX(Level lvl, double x) {
        WorldBorder b = lvl.getWorldBorder();
        double lo = b.getMinX() + 3.0;
        double hi = b.getMaxX() - 3.0;
        return lo <= hi ? Math.clamp(x, lo, hi) : (b.getMinX() + b.getMaxX()) * 0.5;
    }

    private static double clampBorderZ(Level lvl, double z) {
        WorldBorder b = lvl.getWorldBorder();
        double lo = b.getMinZ() + 3.0;
        double hi = b.getMaxZ() - 3.0;
        return lo <= hi ? Math.clamp(z, lo, hi) : (b.getMinZ() + b.getMaxZ()) * 0.5;
    }

    private static final class AxolotlPanicDartGoal extends Goal {
        private final BioluminescentCaveAxolotlEntity axolotl;

        private AxolotlPanicDartGoal(BioluminescentCaveAxolotlEntity axolotl) {
            this.axolotl = axolotl;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.axolotl.panicTicks > 0;
        }

        @Override
        public void tick() {
            double spd = this.axolotl.isSyncedInLiquid() ? 0.34 : 0.20;
            this.axolotl.steerSmoothly(this.axolotl.panicDirX * spd, 0.02, this.axolotl.panicDirZ * spd);
        }
    }

    private static final class AxolotlFollowTreatGoal extends Goal {
        private final BioluminescentCaveAxolotlEntity axolotl;
        private Player temptingPlayer;

        private AxolotlFollowTreatGoal(BioluminescentCaveAxolotlEntity axolotl) {
            this.axolotl = axolotl;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.axolotl.panicTicks > 0 || (this.axolotl.tickCount & 7) != 0) {
                return false;
            }
            Player nearest = this.axolotl.level().getNearestPlayer(this.axolotl, 10.0);
            if (nearest != null && nearest.isAlive() && !nearest.isSpectator()
                    && (isTreatItem(nearest.getMainHandItem()) || isTreatItem(nearest.getOffhandItem()))) {
                this.temptingPlayer = nearest;
                return true;
            }
            return false;
        }

        @Override
        public boolean canContinueToUse() {
            return this.axolotl.panicTicks <= 0
                    && this.temptingPlayer != null
                    && this.temptingPlayer.isAlive()
                    && !this.temptingPlayer.isSpectator()
                    && this.axolotl.distanceToSqr(this.temptingPlayer) <= 144.0
                    && (isTreatItem(this.temptingPlayer.getMainHandItem())
                            || isTreatItem(this.temptingPlayer.getOffhandItem()));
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
            this.axolotl.getLookControl().setLookAt(this.temptingPlayer, 28.0F, 24.0F);
            double dx = this.temptingPlayer.getX() - this.axolotl.getX();
            double dy = (this.temptingPlayer.getY() + 0.5) - this.axolotl.getY();
            double dz = this.temptingPlayer.getZ() - this.axolotl.getZ();
            double dSq = dx * dx + dy * dy + dz * dz;
            if (dSq > 3.2) {
                double spd = this.axolotl.isSyncedInLiquid() ? 0.22 : 0.14;
                double inv = spd / Math.sqrt(dSq);
                this.axolotl.steerSmoothly(dx * inv, dy * inv, dz * inv);
            }
        }
    }

    private static final class AxolotlPoolSwimGoal extends Goal {
        private final BioluminescentCaveAxolotlEntity axolotl;
        private boolean hasWaypoint;
        private double wx, wy, wz;
        private int retargetTicks;

        private AxolotlPoolSwimGoal(BioluminescentCaveAxolotlEntity axolotl) {
            this.axolotl = axolotl;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.axolotl.panicTicks <= 0;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.wx - this.axolotl.getX();
            double dy = this.wy - this.axolotl.getY();
            double dz = this.wz - this.axolotl.getZ();
            double dSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasWaypoint || this.retargetTicks <= 0 || dSq < 1.5) {
                pickWaypoint();
                dx = this.wx - this.axolotl.getX();
                dy = this.wy - this.axolotl.getY();
                dz = this.wz - this.axolotl.getZ();
                dSq = dx * dx + dy * dy + dz * dz;
            }
            if (dSq > 0.0025) {
                double spd = this.axolotl.isSyncedInLiquid() ? 0.18 : 0.10;
                double inv = spd / Math.sqrt(dSq);
                this.axolotl.steerSmoothly(dx * inv, dy * inv, dz * inv);
            }
        }

        private void pickWaypoint() {
            this.retargetTicks = 40 + this.axolotl.random.nextInt(40);
            double ang = this.axolotl.random.nextDouble() * Mth.TWO_PI;
            double rad = 2.5 + this.axolotl.random.nextDouble() * 4.5;
            Level lvl = this.axolotl.level();
            this.wx = clampBorderX(lvl, this.axolotl.getX() + Math.cos(ang) * rad);
            double minY = lvl.getMinY() + 4.0;
            double maxY = Math.min(MAX_SPAWN_Y, lvl.getMaxY() - 8.0);
            double desiredY = this.axolotl.getY() + (this.axolotl.random.nextDouble() - 0.5) * 1.4;
            this.wy = minY <= maxY ? Math.clamp(desiredY, minY, maxY) : minY;
            this.wz = clampBorderZ(lvl, this.axolotl.getZ() + Math.sin(ang) * rad);
            this.hasWaypoint = true;
        }
    }
}
