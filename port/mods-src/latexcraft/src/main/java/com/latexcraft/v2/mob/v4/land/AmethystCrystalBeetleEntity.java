package com.latexcraft.v2.mob.v4.land;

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

/**
 * Amethyst Crystal Beetle ({@code latexcraft:amethyst_crystal_beetle}): peaceful iridescent
 * faceted amethyst-crystal carapace beetle with 6 animated tripod-gait legs and clicking mandibles
 * skittering across highlands and crystal savannas.
 */
public final class AmethystCrystalBeetleEntity extends PathfinderMob {
    public static final String ENTITY_ID = "amethyst_crystal_beetle";

    public static final double MAX_HEALTH = 16.0;
    public static final double ARMOR = 8.0;
    public static final double MOVEMENT_SPEED = 0.26;
    public static final double FOLLOW_RANGE = 14.0;
    public static final double KNOCKBACK_RESISTANCE = 0.35;

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private static final DustParticleOptions AMETHYST_GLINT_DUST =
            new DustParticleOptions(0xC26CFF, 0.72F);
    private static final DustParticleOptions LILAC_SHARD_DUST =
            new DustParticleOptions(0xF0A6FF, 0.65F);

    private static final EntityDataAccessor<Boolean> DATA_STARTLED =
            SynchedEntityData.defineId(AmethystCrystalBeetleEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_SKITTERING =
            SynchedEntityData.defineId(AmethystCrystalBeetleEntity.class, EntityDataSerializers.BOOLEAN);

    private int startledTicks;

    public AmethystCrystalBeetleEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 3;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    /** Peaceful highlands/savanna surface spawn rules reusing ThreadLocal MutableBlockPos. */
    public static boolean checkBeetleSpawnRules(
            EntityType<AmethystCrystalBeetleEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        BlockPos.MutableBlockPos belowPos = SPAWN_CHECK_POS.get();
        belowPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        BlockState floor = level.getBlockState(belowPos);
        if (floor.isAir() || !floor.getFluidState().isEmpty()) {
            return false;
        }
        return level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()
                && level.getFluidState(pos).isEmpty();
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_STARTLED, Boolean.FALSE);
        builder.define(DATA_SKITTERING, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new PanicGoal(this, 1.45));
        this.goalSelector.addGoal(2, new BeetleSkitterDashGoal(this));
        this.goalSelector.addGoal(3, new WaterAvoidingRandomStrollGoal(this, 0.96));
        this.goalSelector.addGoal(4, new LookAtPlayerGoal(this, Player.class, 8.0F));
        this.goalSelector.addGoal(5, new RandomLookAroundGoal(this));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isStartled() {
        return this.entityData.get(DATA_STARTLED);
    }

    private void setStartledSynced(boolean startled) {
        if (this.entityData.get(DATA_STARTLED) != startled) {
            this.entityData.set(DATA_STARTLED, startled);
        }
    }

    public boolean isSkittering() {
        return this.entityData.get(DATA_SKITTERING);
    }

    private void setSkitteringSynced(boolean skittering) {
        if (this.entityData.get(DATA_SKITTERING) != skittering) {
            this.entityData.set(DATA_SKITTERING, skittering);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(level, source, amount);
        if (hurt) {
            this.startledTicks = 45;
            setStartledSynced(true);
            level.sendParticles(
                    AMETHYST_GLINT_DUST,
                    this.getX(),
                    this.getY() + 0.35,
                    this.getZ(),
                    5,
                    0.26,
                    0.18,
                    0.26,
                    0.04
            );
            this.playSound(ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), 0.72F, 1.32F + this.random.nextFloat() * 0.14F);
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
                    setStartledSynced(false);
                }
            }
        } else if ((this.tickCount % (isStartled() ? 5 : 18)) == 0) {
            this.level().addParticle(
                    (this.tickCount & 1) == 0 ? AMETHYST_GLINT_DUST : LILAC_SHARD_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.45,
                    this.getY() + 0.40,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.45,
                    0.0,
                    0.025,
                    0.0
            );
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V4_BEETLE_CHITTER.get();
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
        return ModSoundsV2.DIM_CRYSTAL_CHIME.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.GRATE_CLANK.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.14F, 1.65F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.48F;
    }

    /** Short rhythmic insect skitter bursts with brief alert pauses between scurries. */
    private static final class BeetleSkitterDashGoal extends Goal {
        private final AmethystCrystalBeetleEntity beetle;
        private int burstTicks;
        private int cooldownTicks = 40;
        private double targetX;
        private double targetY;
        private double targetZ;

        private BeetleSkitterDashGoal(AmethystCrystalBeetleEntity beetle) {
            this.beetle = beetle;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            if (this.cooldownTicks > 0) {
                this.cooldownTicks--;
                return false;
            }
            if (!this.beetle.onGround() || this.beetle.isInWater()) {
                return false;
            }
            RandomSource rand = this.beetle.getRandom();
            double angle = rand.nextDouble() * Math.PI * 2.0;
            double dist = 3.0 + rand.nextDouble() * 4.5;
            this.targetX = this.beetle.getX() + Math.cos(angle) * dist;
            this.targetY = this.beetle.getY();
            this.targetZ = this.beetle.getZ() + Math.sin(angle) * dist;
            return true;
        }

        @Override
        public boolean canContinueToUse() {
            return this.burstTicks > 0 && !this.beetle.getNavigation().isDone();
        }

        @Override
        public void start() {
            this.burstTicks = 28 + this.beetle.getRandom().nextInt(20);
            this.beetle.setSkitteringSynced(true);
            this.beetle.getNavigation().moveTo(this.targetX, this.targetY, this.targetZ, 1.24);
        }

        @Override
        public void tick() {
            if (this.burstTicks > 0) {
                this.burstTicks--;
            }
        }

        @Override
        public void stop() {
            this.beetle.setSkitteringSynced(false);
            this.cooldownTicks = 45 + this.beetle.getRandom().nextInt(55);
        }
    }
}
