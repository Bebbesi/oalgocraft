package com.latexcraft.v2.mob.v8.pack;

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
 * Adorable glowing amethyst-tailed twilight fox ({@code latexcraft:amethyst_crystal_fox},
 * {@code 22 HP}) darting through {@code velvet_rubber_forest}, {@code amethyst_crystal_savanna},
 * and {@code metallic_canopy_glades}.
 *
 * <p>Strictly dedicated-server safe and zero-GC hot path: primitive state, scalar math,
 * {@code distanceToSqr}, {@code ThreadLocal} spawn check position, static
 * {@link DustParticleOptions}, and change-guarded {@link SynchedEntityData}.
 */
public final class AmethystCrystalFoxEntity extends PathfinderMob {

    public static final String ENTITY_ID = "amethyst_crystal_fox";

    public static final double MAX_HEALTH = 22.0;
    public static final double ARMOR = 2.0;
    public static final double KNOCKBACK_RESISTANCE = 0.15;
    public static final double MOVEMENT_SPEED = 0.34;
    public static final double FOLLOW_RANGE = 18.0;

    public static final int POUNCE_ANIM_TICKS = 16;
    private static final byte EVENT_PLAYFUL_HOP = 60;

    private static final DustParticleOptions AMETHYST_SPARKLE = new DustParticleOptions(0xC670E8, 0.72F);
    private static final DustParticleOptions CYAN_MOTE = new DustParticleOptions(0x60E4E8, 0.58F);

    private static final EntityDataAccessor<Boolean> DATA_CURIOUS =
            SynchedEntityData.defineId(AmethystCrystalFoxEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private int pounceAnimTicks;
    private int lastBurstTick = -10;

    public AmethystCrystalFoxEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 4;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkFoxSpawnRules(
            EntityType<AmethystCrystalFoxEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || pos.getY() < 48 || pos.getY() > 176) {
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
        BlockPos.MutableBlockPos below = SPAWN_CHECK_POS.get();
        below.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(below)) {
            return false;
        }
        BlockState floor = level.getBlockState(below);
        return !floor.isAir() && floor.getFluidState().isEmpty();
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_CURIOUS, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new PanicGoal(this, 1.38));
        this.goalSelector.addGoal(2, new FoxPlayfulPounceGoal(this));
        this.goalSelector.addGoal(4, new WaterAvoidingRandomStrollGoal(this, 0.92));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));
    }

    public boolean isCurious() {
        return this.entityData.get(DATA_CURIOUS);
    }

    private void setCurious(boolean curious) {
        if (this.entityData.get(DATA_CURIOUS) != curious) {
            this.entityData.set(DATA_CURIOUS, curious);
        }
    }

    public float getPounceProgress(float partialTick) {
        if (this.pounceAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.pounceAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) POUNCE_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_PLAYFUL_HOP) {
            this.pounceAnimTicks = POUNCE_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.pounceAnimTicks > 0) {
            this.pounceAnimTicks--;
        }
        if (this.level().isClientSide()) {
            if ((this.tickCount % 10) == 0) {
                double yawRad = this.yBodyRot * Mth.DEG_TO_RAD;
                double tailX = this.getX() + Math.sin(yawRad) * 0.65;
                double tailZ = this.getZ() - Math.cos(yawRad) * 0.65;
                this.level().addParticle(
                        (this.tickCount % 20) == 0 ? CYAN_MOTE : AMETHYST_SPARKLE,
                        tailX, this.getY() + 0.38, tailZ,
                        0.0, 0.02, 0.0);
            }
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 8) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource damageSource) {
        return fallDistance > 6.0 && super.causeFallDamage(fallDistance - 4.0, damageMultiplier * 0.5F, damageSource);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V8_FOX_CHIRP.get();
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
        return ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V4_PUP_SQUEAK.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    /** Playful twilight pounce-hop when spotting nearby players (zero-GC). */
    private static final class FoxPlayfulPounceGoal extends Goal {
        private final AmethystCrystalFoxEntity fox;
        private int cooldown = 55;
        private int curiousTicks;

        FoxPlayfulPounceGoal(AmethystCrystalFoxEntity fox) {
            this.fox = fox;
            this.setFlags(EnumSet.of(Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.cooldown > 0) {
                this.cooldown--;
                return false;
            }
            if (!this.fox.onGround() || this.fox.getLastHurtByMob() != null) {
                return false;
            }
            Player nearest = this.fox.level().getNearestPlayer(this.fox, 10.0);
            return nearest != null && !nearest.isSpectator() && this.fox.distanceToSqr(nearest) <= 100.0;
        }

        @Override
        public void start() {
            this.curiousTicks = 28;
            this.fox.setCurious(true);
            this.fox.pounceAnimTicks = POUNCE_ANIM_TICKS;
            if (this.fox.level() instanceof ServerLevel sl) {
                sl.broadcastEntityEvent(this.fox, EVENT_PLAYFUL_HOP);
                sl.playSound(null, this.fox.blockPosition(), ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(),
                        SoundSource.NEUTRAL, 0.55F, 1.38F);
                if (this.fox.canEmitServerBurst()
                        && sl.hasNearbyAlivePlayer(this.fox.getX(), this.fox.getY(), this.fox.getZ(), 48.0)) {
                    sl.sendParticles(AMETHYST_SPARKLE, this.fox.getX(), this.fox.getY() + 0.45, this.fox.getZ(),
                            4, 0.25, 0.20, 0.25, 0.03);
                }
            }
            double yawRad = this.fox.getYRot() * Mth.DEG_TO_RAD;
            this.fox.push(-Math.sin(yawRad) * 0.22, 0.34, Math.cos(yawRad) * 0.22);
        }

        @Override
        public boolean canContinueToUse() {
            return this.curiousTicks > 0;
        }

        @Override
        public void tick() {
            this.curiousTicks--;
            Player nearest = this.fox.level().getNearestPlayer(this.fox, 10.0);
            if (nearest != null) {
                this.fox.getLookControl().setLookAt(nearest, 30.0F, 25.0F);
            }
        }

        @Override
        public void stop() {
            this.fox.setCurious(false);
            this.cooldown = 95 + this.fox.random.nextInt(80);
        }
    }
}
