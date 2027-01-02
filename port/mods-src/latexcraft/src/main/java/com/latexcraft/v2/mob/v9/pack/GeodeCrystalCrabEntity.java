package com.latexcraft.v2.mob.v9.pack;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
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
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;

/**
 * Glittering amethyst-shelled cavern crab ({@code latexcraft:geode_crystal_crab}, {@code 32 HP})
 * scuttling through {@code bioluminescent_geode_caverns} and deep subterranean crystal basins.
 *
 * <p>Neutral unless provoked: guards its crystal carapace with high armor ({@code 8.0}) and
 * retaliatory pincer snaps. Strictly dedicated-server safe &amp; zero-GC hot path.
 */
public final class GeodeCrystalCrabEntity extends PathfinderMob {

    public static final String ENTITY_ID = "geode_crystal_crab";

    public static final double MAX_HEALTH = 32.0;
    public static final double ARMOR = 8.0;
    public static final double MOVEMENT_SPEED = 0.26;
    public static final double ATTACK_DAMAGE = 6.0;
    public static final double KNOCKBACK_RESISTANCE = 0.40;
    public static final double FOLLOW_RANGE = 18.0;

    public static final int MIN_SPAWN_Y = 6;
    public static final int MAX_SPAWN_Y = 54;

    private static final DustParticleOptions AMETHYST_GLINT_DUST = new DustParticleOptions(0xC25EE6, 0.72F);
    private static final DustParticleOptions CYAN_CRYSTAL_DUST = new DustParticleOptions(0x4EE0E6, 0.65F);

    private static final EntityDataAccessor<Boolean> DATA_PINCER_SNAP =
            SynchedEntityData.defineId(GeodeCrystalCrabEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private int snapAnimTicks;

    public GeodeCrystalCrabEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 7;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    public static boolean checkGeodeCrabSpawnRules(
            EntityType<GeodeCrystalCrabEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || pos.getY() < MIN_SPAWN_Y || pos.getY() > MAX_SPAWN_Y) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (level.canSeeSky(pos) || !level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos below = SPAWN_CHECK_POS.get().set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(below)) {
            return false;
        }
        return !level.getBlockState(below).getCollisionShape(level, below).isEmpty();
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_PINCER_SNAP, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.18, false));
        this.goalSelector.addGoal(4, new WaterAvoidingRandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 10.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));
        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
    }

    public boolean isPincerSnapping() {
        return this.entityData.get(DATA_PINCER_SNAP);
    }

    private void setPincerSnapping(boolean snapping) {
        if (this.entityData.get(DATA_PINCER_SNAP) != snapping) {
            this.entityData.set(DATA_PINCER_SNAP, snapping);
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel level, Entity target) {
        boolean hit = super.doHurtTarget(level, target);
        if (hit) {
            this.snapAnimTicks = 10;
            this.setPincerSnapping(true);
            if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                level.sendParticles(
                        AMETHYST_GLINT_DUST,
                        target.getX(),
                        target.getY() + 0.5,
                        target.getZ(),
                        5, 0.22, 0.18, 0.22, 0.03
                );
            }
        }
        return hit;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            if ((this.tickCount % 12) == 0) {
                this.level().addParticle(
                        ((this.tickCount / 12) & 1) == 0 ? AMETHYST_GLINT_DUST : CYAN_CRYSTAL_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.55,
                        this.getY() + 0.48 + this.random.nextDouble() * 0.25,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.55,
                        0.0, 0.014, 0.0
                );
            }
            return;
        }
        if (this.snapAnimTicks > 0) {
            this.snapAnimTicks--;
            if (this.snapAnimTicks == 0) {
                this.setPincerSnapping(false);
            }
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V9_GEODE_CRAB_CLACK.get();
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
        return ModSoundsV2.V4_BEETLE_CHITTER.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V6_CENTIPEDE_SKITTER.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }
}
