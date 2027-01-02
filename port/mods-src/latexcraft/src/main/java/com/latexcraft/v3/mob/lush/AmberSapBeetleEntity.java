package com.latexcraft.v3.mob.lush;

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
import net.minecraft.tags.BlockTags;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.PanicGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;

/**
 * Amber-Sap Beetle ({@code latexcraft:v3_amber_sap_beetle}): peaceful iridescent amber-shelled
 * giant beetle ({@code 20 HP}) that seeks rubber-tree trunks to harvest tree sap into its glowing
 * dorsal amber sac and drops raw amber &amp; latex sap.
 *
 * <p>Strictly zero-GC hot path (reusable {@link BlockPos.MutableBlockPos}, chunk-load guarded log
 * scans, guarded {@link SynchedEntityData} writes) and dedicated-server safe.
 */
public final class AmberSapBeetleEntity extends PathfinderMob {

    public static final String ENTITY_ID = "v3_amber_sap_beetle";

    public static final double MAX_HEALTH = 20.0;
    public static final double ARMOR = 8.0;
    public static final double MOVEMENT_SPEED = 0.25;
    public static final double FOLLOW_RANGE = 16.0;
    public static final double KNOCKBACK_RESISTANCE = 0.40;
    public static final int MAX_SAP_LEVEL = 3;

    private static final String TAG_SAP_LEVEL = "SapChargeLevel";

    private static final DustParticleOptions GOLDEN_AMBER_DUST =
            new DustParticleOptions(0xE8A62E, 0.78F);
    private static final DustParticleOptions HONEY_SAP_DUST =
            new DustParticleOptions(0xD8C652, 0.65F);

    private static final EntityDataAccessor<Boolean> DATA_HARVESTING =
            SynchedEntityData.defineId(AmberSapBeetleEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_STARTLED =
            SynchedEntityData.defineId(AmberSapBeetleEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Integer> DATA_SAP_LEVEL =
            SynchedEntityData.defineId(AmberSapBeetleEntity.class, EntityDataSerializers.INT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos scanPos = new BlockPos.MutableBlockPos();
    private int startledTicks;

    public AmberSapBeetleEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 4;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.STEP_HEIGHT, 1.0);
    }

    /** Peaceful lush surface spawn predicate reusing ThreadLocal MutableBlockPos. */
    public static boolean checkBeetleSpawnRules(
            EntityType<AmberSapBeetleEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null) {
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
        BlockPos.MutableBlockPos below = SPAWN_CHECK_POS.get();
        below.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(below)) {
            return false;
        }
        BlockState floor = level.getBlockState(below);
        if (floor.isAir() || !floor.getFluidState().isEmpty()) {
            return false;
        }
        return level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()
                && level.getFluidState(pos).isEmpty();
    }

    /** Pure-math clamp for stored dorsal amber sap charge level in {@code [0..3]}. */
    public static int clampSapLevel(int rawLevel) {
        return Math.clamp(rawLevel, 0, MAX_SAP_LEVEL);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_HARVESTING, Boolean.FALSE);
        builder.define(DATA_STARTLED, Boolean.FALSE);
        builder.define(DATA_SAP_LEVEL, 1);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new PanicGoal(this, 1.45));
        this.goalSelector.addGoal(2, new HarvestTreeSapGoal(this));
        this.goalSelector.addGoal(3, new WaterAvoidingRandomStrollGoal(this, 0.90));
        this.goalSelector.addGoal(4, new LookAtPlayerGoal(this, Player.class, 8.0F));
        this.goalSelector.addGoal(5, new RandomLookAroundGoal(this));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isHarvesting() {
        return Boolean.TRUE.equals(this.entityData.get(DATA_HARVESTING));
    }

    private void setHarvesting(boolean harvesting) {
        if (this.isHarvesting() != harvesting) {
            this.entityData.set(DATA_HARVESTING, harvesting);
        }
    }

    public boolean isStartled() {
        return Boolean.TRUE.equals(this.entityData.get(DATA_STARTLED));
    }

    private void setStartled(boolean startled) {
        if (this.isStartled() != startled) {
            this.entityData.set(DATA_STARTLED, startled);
        }
    }

    public int getSapLevel() {
        return clampSapLevel(this.entityData.get(DATA_SAP_LEVEL));
    }

    public void setSapLevel(int level) {
        int clamped = clampSapLevel(level);
        if (this.entityData.get(DATA_SAP_LEVEL) != clamped) {
            this.entityData.set(DATA_SAP_LEVEL, clamped);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt) {
            this.startledTicks = 50;
            this.setStartled(true);
            this.setHarvesting(false);
            serverLevel.sendParticles(
                    GOLDEN_AMBER_DUST,
                    this.getX(), this.getY() + 0.42, this.getZ(),
                    5, 0.28, 0.18, 0.28, 0.04
            );
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (!this.level().isClientSide()) {
            if (this.startledTicks > 0) {
                this.startledTicks--;
                if (this.startledTicks == 0) {
                    this.setStartled(false);
                }
            }
        } else {
            int interval = isHarvesting() ? 6 : (isStartled() ? 8 : 20);
            if ((this.tickCount % interval) == 0) {
                this.level().addParticle(
                        (this.tickCount & 1) == 0 ? GOLDEN_AMBER_DUST : HONEY_SAP_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.5,
                        this.getY() + 0.48,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.5,
                        0.0, 0.018, 0.0
                );
            }
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_SAP_LEVEL, this.getSapLevel());
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.setSapLevel(input.getIntOr(TAG_SAP_LEVEL, 1));
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V4_BEETLE_CHITTER.get();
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
        return 0.45F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.V9_GEODE_CRAB_CLACK.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V7_BEETLE_RUMBLE.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.14F, 1.62F);
    }

    /**
     * Peaceful sap-foraging AI: locates a nearby loaded tree trunk ({@code #minecraft:logs}),
     * approaches it, and rhythmically harvests amber tree sap with zero per-tick allocations.
     */
    private static final class HarvestTreeSapGoal extends Goal {
        private static final int SCAN_RADIUS = 6;

        private final AmberSapBeetleEntity beetle;
        private int logX;
        private int logY;
        private int logZ;
        private boolean hasTargetLog;
        private int harvestTicks;
        private int cooldownTicks = 60;

        private HarvestTreeSapGoal(AmberSapBeetleEntity beetle) {
            this.beetle = beetle;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.cooldownTicks > 0) {
                this.cooldownTicks--;
                return false;
            }
            if (!this.beetle.onGround() || this.beetle.isStartled() || this.beetle.isInWater()) {
                return false;
            }
            if ((this.beetle.tickCount % 20) != 0) {
                return false;
            }
            return findNearbyLog();
        }

        @Override
        public boolean canContinueToUse() {
            return this.hasTargetLog && !this.beetle.isStartled() && this.harvestTicks < 70;
        }

        @Override
        public void start() {
            this.harvestTicks = 0;
            this.beetle.setHarvesting(false);
        }

        @Override
        public void stop() {
            this.beetle.setHarvesting(false);
            this.hasTargetLog = false;
            this.cooldownTicks = 120 + this.beetle.getRandom().nextInt(80);
        }

        @Override
        public void tick() {
            double cx = this.logX + 0.5;
            double cy = this.logY + 0.5;
            double cz = this.logZ + 0.5;
            this.beetle.getLookControl().setLookAt(cx, cy, cz, 25.0F, 25.0F);
            double distSq = this.beetle.distanceToSqr(cx, this.beetle.getY(), cz);
            if (distSq > 3.24) {
                this.beetle.setHarvesting(false);
                if ((this.beetle.tickCount & 7) == 0) {
                    this.beetle.getNavigation().moveTo(cx, this.logY, cz, 0.95);
                }
                if (++this.harvestTicks >= 65) {
                    this.hasTargetLog = false;
                }
                return;
            }

            this.beetle.getNavigation().stop();
            this.beetle.setHarvesting(true);
            this.harvestTicks++;
            if (this.harvestTicks == 55) {
                int nextSap = this.beetle.getSapLevel() < MAX_SAP_LEVEL ? this.beetle.getSapLevel() + 1 : MAX_SAP_LEVEL;
                this.beetle.setSapLevel(nextSap);
                this.beetle.playSound(ModSoundsV2.LATEX_TREE_FRUIT_POP.get(), 0.38F, 1.15F + this.beetle.getRandom().nextFloat() * 0.14F);
                if (this.beetle.level() instanceof ServerLevel serverLevel) {
                    serverLevel.sendParticles(
                            GOLDEN_AMBER_DUST,
                            cx, cy, cz,
                            4, 0.20, 0.22, 0.20, 0.02
                    );
                }
            }
        }

        private boolean findNearbyLog() {
            Level lvl = this.beetle.level();
            int ox = Mth.floor(this.beetle.getX());
            int oy = Mth.floor(this.beetle.getY());
            int oz = Mth.floor(this.beetle.getZ());
            RandomSource rand = this.beetle.getRandom();
            BlockPos.MutableBlockPos probe = this.beetle.scanPos;

            for (int attempt = 0; attempt < 16; attempt++) {
                int tx = ox + rand.nextInt(SCAN_RADIUS * 2 + 1) - SCAN_RADIUS;
                int ty = oy + rand.nextInt(3);
                int tz = oz + rand.nextInt(SCAN_RADIUS * 2 + 1) - SCAN_RADIUS;
                probe.set(tx, ty, tz);
                if (lvl.isOutsideBuildHeight(probe) || !lvl.isLoaded(probe)) {
                    continue;
                }
                if (lvl.getBlockState(probe).is(BlockTags.LOGS)) {
                    this.logX = tx;
                    this.logY = ty;
                    this.logZ = tz;
                    this.hasTargetLog = true;
                    return true;
                }
            }
            this.hasTargetLog = false;
            return false;
        }
    }
}
