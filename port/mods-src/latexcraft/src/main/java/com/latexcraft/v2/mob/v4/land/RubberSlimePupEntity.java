package com.latexcraft.v2.mob.v4.land;

import com.latexcraft.ModIds;
import com.latexcraft.v2.ModSoundsV2;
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
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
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
import net.minecraft.world.entity.ai.goal.TemptGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;

/**
 * Rubber Slime Pup ({@code latexcraft:rubber_slime_pup}): peaceful, bouncy glossy-obsidian and
 * pink dimension companion critter with floppy ears, a shiny snout, and a wagging tail.
 *
 * <p>Eagerly follows players holding {@code latexcraft:latex_goo_ball}; right-click feeding
 * restores health, emits heart particles, plays custom {@link ModSoundsV2} audio, and triggers an
 * ecstatic bouncy happy hop.
 */
public final class RubberSlimePupEntity extends PathfinderMob {
    public static final String ENTITY_ID = "rubber_slime_pup";

    public static final double MAX_HEALTH = 14.0;
    public static final double ARMOR = 2.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FOLLOW_RANGE = 16.0;
    public static final double KNOCKBACK_RESISTANCE = 0.15;

    public static final float FEED_HEAL_AMOUNT = 4.0F;
    public static final int HAPPY_HOP_DURATION_TICKS = 40;
    public static final double HAPPY_HOP_VERTICAL_VELOCITY = 0.44;
    public static final double PLAYFUL_HOP_VERTICAL_VELOCITY = 0.32;

    private static final byte EVENT_HAPPY_HOP = 18;
    private static final Identifier LATEX_GOO_BALL_ID = ModIds.id(ModIds.LATEX_GOO_BALL);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private static final DustParticleOptions PINK_SHINE_DUST =
            new DustParticleOptions(0xF672B8, 0.78F);
    private static final DustParticleOptions OBSIDIAN_BOUNCE_DUST =
            new DustParticleOptions(0x241A30, 0.72F);

    private static final EntityDataAccessor<Boolean> DATA_HAPPY =
            SynchedEntityData.defineId(RubberSlimePupEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_TEMPTED =
            SynchedEntityData.defineId(RubberSlimePupEntity.class, EntityDataSerializers.BOOLEAN);

    private int happyServerTicks;
    private int happyClientTicks;

    public RubberSlimePupEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 2;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    /** Returns {@code true} if {@code stack} is {@code latexcraft:latex_goo_ball}. */
    public static boolean isLatexGooBall(ItemStack stack) {
        return stack != null
                && !stack.isEmpty()
                && LATEX_GOO_BALL_ID.equals(BuiltInRegistries.ITEM.getKey(stack.getItem()));
    }

    /** Peaceful surface spawn rules across Latex Dimension biomes with zero BlockPos allocations. */
    public static boolean checkPupSpawnRules(
            EntityType<RubberSlimePupEntity> entityType,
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
        builder.define(DATA_HAPPY, Boolean.FALSE);
        builder.define(DATA_TEMPTED, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new PanicGoal(this, 1.35));
        this.goalSelector.addGoal(2, new TemptGoal(this, 1.18, RubberSlimePupEntity::isLatexGooBall, false));
        this.goalSelector.addGoal(3, new PupPlayfulBounceGoal(this));
        this.goalSelector.addGoal(4, new WaterAvoidingRandomStrollGoal(this, 0.92));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 10.0F));
        this.goalSelector.addGoal(6, new RandomLookAroundGoal(this));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isHappy() {
        return this.entityData.get(DATA_HAPPY) || this.happyClientTicks > 0;
    }

    private void setHappySynced(boolean happy) {
        if (this.entityData.get(DATA_HAPPY) != happy) {
            this.entityData.set(DATA_HAPPY, happy);
        }
    }

    public boolean isTempted() {
        return this.entityData.get(DATA_TEMPTED);
    }

    private void setTemptedSynced(boolean tempted) {
        if (this.entityData.get(DATA_TEMPTED) != tempted) {
            this.entityData.set(DATA_TEMPTED, tempted);
        }
    }

    public float getHappyProgress(float partialTick) {
        int ticks = this.level().isClientSide() ? this.happyClientTicks : this.happyServerTicks;
        if (ticks <= 0) {
            return 0.0F;
        }
        float rem = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(rem / (float) HAPPY_HOP_DURATION_TICKS, 0.0F, 1.0F);
    }

    @Override
    protected InteractionResult mobInteract(Player player, InteractionHand hand) {
        ItemStack held = player.getItemInHand(hand);
        if (!isLatexGooBall(held)) {
            return super.mobInteract(player, hand);
        }
        if (this.level() instanceof ServerLevel serverLevel) {
            this.heal(FEED_HEAL_AMOUNT);
            this.happyServerTicks = HAPPY_HOP_DURATION_TICKS;
            setHappySynced(true);
            serverLevel.broadcastEntityEvent(this, EVENT_HAPPY_HOP);

            // Joyful rubbery upward bounce without allocating a Vec3
            Vec3 vel = this.getDeltaMovement();
            this.setDeltaMovement(vel.x * 0.5, HAPPY_HOP_VERTICAL_VELOCITY, vel.z * 0.5);
            this.needsSync = true;

            // Emit hearts + glossy pink/obsidian bounce sparkles
            serverLevel.sendParticles(
                    ParticleTypes.HEART,
                    this.getX(),
                    this.getY() + 0.55,
                    this.getZ(),
                    6,
                    0.32,
                    0.28,
                    0.32,
                    0.04
            );
            serverLevel.sendParticles(
                    PINK_SHINE_DUST,
                    this.getX(),
                    this.getY() + 0.35,
                    this.getZ(),
                    5,
                    0.28,
                    0.20,
                    0.28,
                    0.03
            );
            serverLevel.sendParticles(
                    OBSIDIAN_BOUNCE_DUST,
                    this.getX(),
                    this.getY() + 0.15,
                    this.getZ(),
                    3,
                    0.22,
                    0.10,
                    0.22,
                    0.02
            );

            this.playSound(ModSoundsV2.PET_BOWL_LAP.get(), 0.78F, 1.24F + this.random.nextFloat() * 0.16F);
            this.playSound(ModSoundsV2.LATEX_TREE_FRUIT_POP.get(), 0.65F, 1.32F);
            held.consume(1, player);
        }
        return InteractionResult.SUCCESS;
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_HAPPY_HOP) {
            this.happyClientTicks = HAPPY_HOP_DURATION_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (!this.level().isClientSide()) {
            if (this.happyServerTicks > 0) {
                this.happyServerTicks--;
                if (this.happyServerTicks == 0) {
                    setHappySynced(false);
                }
            }
            if ((this.tickCount & 7) == 0) {
                Player nearest = this.level().getNearestPlayer(this, 8.5);
                boolean holdingGoo = nearest != null
                        && (isLatexGooBall(nearest.getMainHandItem())
                        || isLatexGooBall(nearest.getOffhandItem()));
                setTemptedSynced(holdingGoo);
            }
        } else {
            if (this.happyClientTicks > 0) {
                this.happyClientTicks--;
            }
            if (isHappy() && (this.tickCount % 6) == 0) {
                this.level().addParticle(
                        PINK_SHINE_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.45,
                        this.getY() + 0.30,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.45,
                        0.0,
                        0.04,
                        0.0
                );
            }
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V4_PUP_SQUEAK.get();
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
        return ModSoundsV2.LATEX_TREE_FRUIT_POP.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_SPLASH_BLACK.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.16F, 1.48F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    /** Periodic playful rubbery bounce when moving excitedly or tempted by a goo ball. */
    private static final class PupPlayfulBounceGoal extends Goal {
        private final RubberSlimePupEntity pup;
        private int hopCooldown = 30;

        private PupPlayfulBounceGoal(RubberSlimePupEntity pup) {
            this.pup = pup;
            this.setFlags(EnumSet.noneOf(Flag.class));
        }

        @Override
        public boolean canUse() {
            if (this.hopCooldown > 0) {
                this.hopCooldown--;
                return false;
            }
            if (!this.pup.onGround() || this.pup.isInWater()) {
                return false;
            }
            return this.pup.isHappy() || this.pup.isTempted() || this.pup.getRandom().nextInt(6) == 0;
        }

        @Override
        public boolean canContinueToUse() {
            return false;
        }

        @Override
        public void start() {
            Vec3 vel = this.pup.getDeltaMovement();
            double hopY = this.pup.isHappy() ? HAPPY_HOP_VERTICAL_VELOCITY * 0.85 : PLAYFUL_HOP_VERTICAL_VELOCITY;
            this.pup.setDeltaMovement(vel.x * 1.12, hopY, vel.z * 1.12);
            this.pup.playSound(ModSoundsV2.LATEX_TREE_FRUIT_POP.get(), 0.28F, 1.42F);
            this.hopCooldown = this.pup.isHappy() ? 14 : (this.pup.isTempted() ? 24 : 52 + this.pup.getRandom().nextInt(45));
        }
    }
}
