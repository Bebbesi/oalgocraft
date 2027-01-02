package com.latexcraft.v3.mob.crystal;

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
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Majestic tall glowing-antler crystal stag ({@code latexcraft:v3_prismatic_crystal_stag},
 * {@code 36 HP}) roaming Prismatic Quartz Spirelands, Mirror-Gloss Salt Flats, and crystalline
 * biomes.
 *
 * <p>Neutral unless provoked: serenely chimes its prismatic antlers while grazing, and retaliates
 * with a glowing antler charge if attacked. Strictly dedicated-server safe &amp; zero-GC hot path.
 */
public final class PrismaticCrystalStagEntity extends PathfinderMob {

    public static final String ENTITY_ID = CrystalMobsV3Ids.PRISMATIC_CRYSTAL_STAG;

    public static final double MAX_HEALTH = 36.0;
    public static final double ARMOR = 5.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double ATTACK_DAMAGE = 6.5;
    public static final double KNOCKBACK_RESISTANCE = 0.35;
    public static final double FOLLOW_RANGE = 22.0;

    public static final int MIN_SPAWN_Y = 46;
    public static final int MAX_SPAWN_Y = 224;

    private static final DustParticleOptions PRISMATIC_AMBER_DUST = new DustParticleOptions(0xE0A242, 0.78F);
    private static final DustParticleOptions SILICONE_CYAN_DUST = new DustParticleOptions(0x52D6C8, 0.74F);
    private static final DustParticleOptions RUBY_PRISM_DUST = new DustParticleOptions(0xD65896, 0.70F);

    private static final EntityDataAccessor<Boolean> DATA_ANTLER_RESONANCE =
            SynchedEntityData.defineId(PrismaticCrystalStagEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_CHARGING =
            SynchedEntityData.defineId(PrismaticCrystalStagEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private int goreAnimTicks;
    private int lastBurstTick = -12;

    public PrismaticCrystalStagEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 9;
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

    public static boolean checkStagSpawnRules(
            EntityType<PrismaticCrystalStagEntity> entityType,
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
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        // Require 3-block vertical headroom for tall branching antlers
        BlockPos.MutableBlockPos probe = SPAWN_CHECK_POS.get();
        for (int dy = 1; dy <= 2; dy++) {
            probe.set(pos.getX(), pos.getY() + dy, pos.getZ());
            if (level.isOutsideBuildHeight(probe) || !level.getBlockState(probe).isAir()) {
                return false;
            }
        }
        probe.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(probe)) {
            return false;
        }
        BlockState floor = level.getBlockState(probe);
        return !floor.isAir()
                && floor.getFluidState().isEmpty()
                && !floor.getCollisionShape(level, probe).isEmpty();
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_ANTLER_RESONANCE, Boolean.FALSE);
        builder.define(DATA_CHARGING, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.24, false));
        this.goalSelector.addGoal(3, new StagAntlerResonanceGoal(this));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.88));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 14.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        // Strictly neutral: only retaliates when attacked
        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
    }

    public boolean isAntlerResonating() {
        return this.entityData.get(DATA_ANTLER_RESONANCE);
    }

    private void setAntlerResonating(boolean resonating) {
        if (this.entityData.get(DATA_ANTLER_RESONANCE) != resonating) {
            this.entityData.set(DATA_ANTLER_RESONANCE, resonating);
        }
    }

    public boolean isCharging() {
        return this.entityData.get(DATA_CHARGING);
    }

    private void setCharging(boolean charging) {
        if (this.entityData.get(DATA_CHARGING) != charging) {
            this.entityData.set(DATA_CHARGING, charging);
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 10) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    @Override
    public boolean doHurtTarget(ServerLevel level, Entity target) {
        boolean hit = super.doHurtTarget(level, target);
        if (hit && target instanceof LivingEntity living) {
            this.goreAnimTicks = 14;
            this.setCharging(true);
            living.addEffect(new MobEffectInstance(MobEffects.GLOWING, 80, 0), this);
            double dx = living.getX() - this.getX();
            double dz = living.getZ() - this.getZ();
            double hDist = Math.max(0.35, Math.hypot(dx, dz));
            living.push((dx / hDist) * 0.52, 0.22, (dz / hDist) * 0.52);

            if (canEmitServerBurst()
                    && level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                level.sendParticles(
                        PRISMATIC_AMBER_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.65,
                        living.getZ(),
                        5, 0.25, 0.22, 0.25, 0.04
                );
            }
        }
        return hit;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            int stride = this.isAntlerResonating() ? 4 : 11;
            if ((this.tickCount % stride) == 0) {
                double yawRad = this.yHeadRot * Mth.DEG_TO_RAD;
                double crownX = this.getX() - Math.sin(yawRad) * 0.42 + (this.random.nextDouble() - 0.5) * 0.72;
                double crownZ = this.getZ() + Math.cos(yawRad) * 0.42 + (this.random.nextDouble() - 0.5) * 0.72;
                int phase = (this.tickCount / stride) % 3;
                DustParticleOptions mote = phase == 0
                        ? PRISMATIC_AMBER_DUST
                        : (phase == 1 ? SILICONE_CYAN_DUST : RUBY_PRISM_DUST);
                this.level().addParticle(
                        mote,
                        crownX,
                        this.getY() + 2.05 + this.random.nextDouble() * 0.42,
                        crownZ,
                        0.0, 0.018, 0.0
                );
            }
            return;
        }
        if (this.goreAnimTicks > 0) {
            this.goreAnimTicks--;
        }
        LivingEntity target = this.getTarget();
        boolean shouldCharge = this.goreAnimTicks > 0 || (target != null && target.isAlive());
        this.setCharging(shouldCharge);
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource damageSource) {
        return fallDistance > 5.0 && super.causeFallDamage(fallDistance - 3.5, damageMultiplier * 0.65F, damageSource);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModCrystalMobsV3.SOUND_PRISMATIC_STAG_CHIME.get();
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
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.V3_CRYSTAL_SHATTER.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V8_STEED_NEIGH.get();
    }

    @Override
    protected float getSoundVolume() {
        return 0.54F;
    }

    /** Serene harmonic antler-resonance display when calm and unprovoked (zero-GC). */
    private static final class StagAntlerResonanceGoal extends Goal {
        private final PrismaticCrystalStagEntity stag;
        private int cooldown = 120;
        private int displayTicks;

        StagAntlerResonanceGoal(PrismaticCrystalStagEntity stag) {
            this.stag = stag;
            this.setFlags(EnumSet.of(Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.cooldown > 0) {
                this.cooldown--;
                return false;
            }
            if (!this.stag.onGround() || this.stag.getTarget() != null) {
                return false;
            }
            return this.stag.level().hasNearbyAlivePlayer(this.stag.getX(), this.stag.getY(), this.stag.getZ(), 18.0);
        }

        @Override
        public void start() {
            this.displayTicks = 26;
            this.stag.setAntlerResonating(true);
            if (this.stag.level() instanceof ServerLevel sl) {
                if (LatexSoundThrottle.tryAcquireEntityCooldown(
                        this.stag, LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH, 120L)) {
                    sl.playSound(
                            null,
                            this.stag.getX(),
                            this.stag.getEyeY(),
                            this.stag.getZ(),
                            ModCrystalMobsV3.SOUND_PRISMATIC_STAG_CHIME.get(),
                            SoundSource.NEUTRAL,
                            0.52F,
                            1.02F + this.stag.random.nextFloat() * 0.14F
                    );
                }
                if (this.stag.canEmitServerBurst()
                        && sl.hasNearbyAlivePlayer(this.stag.getX(), this.stag.getY(), this.stag.getZ(), 48.0)) {
                    sl.sendParticles(
                            SILICONE_CYAN_DUST,
                            this.stag.getX(),
                            this.stag.getY() + 2.25,
                            this.stag.getZ(),
                            6, 0.45, 0.25, 0.45, 0.02
                    );
                }
            }
        }

        @Override
        public boolean canContinueToUse() {
            return this.displayTicks > 0 && this.stag.getTarget() == null;
        }

        @Override
        public void tick() {
            this.displayTicks--;
            Player nearest = this.stag.level().getNearestPlayer(this.stag, 16.0);
            if (nearest != null) {
                this.stag.getLookControl().setLookAt(nearest, 20.0F, 18.0F);
            }
        }

        @Override
        public void stop() {
            this.stag.setAntlerResonating(false);
            this.cooldown = 180 + this.stag.random.nextInt(140);
        }
    }
}
