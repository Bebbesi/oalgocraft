package com.latexcraft.v2.mob.v3.aquatic;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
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
import net.minecraft.tags.FluidTags;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.control.SmoothSwimmingLookControl;
import net.minecraft.world.entity.ai.control.SmoothSwimmingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.ai.navigation.WaterBoundPathNavigation;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.phys.Vec3;

/**
 * Obsidian Eel Serpent ({@code latexcraft:obsidian_eel_serpent}): predatory 7-segment sinuous
 * aquatic/latex-basin serpent with horned obsidian cranium and glowing rose-gold lateral fins.
 *
 * <p>Swims effortlessly through vanilla water, black/white liquid latex, and liquid goo without
 * drowning, lunging at prey with a rose-gold splash bite that applies brief black-goo coating.
 */
public final class ObsidianEelSerpentEntity extends Monster {
    public static final String ENTITY_ID = "obsidian_eel_serpent";

    public static final double MAX_HEALTH = 28.0;
    public static final double ARMOR = 3.0;
    public static final double MOVEMENT_SPEED = 0.34;
    public static final double ATTACK_DAMAGE = 6.5;
    public static final double FOLLOW_RANGE = 28.0;
    public static final double KNOCKBACK_RESISTANCE = 0.25;

    public static final int BITE_ANIM_TICKS = 10;
    public static final int HIT_COATING_TICKS = 120;
    public static final int HIT_SLOWNESS_TICKS = 45;

    private static final byte EVENT_BITE_STRIKE = 4;

    private static final DustParticleOptions ROSE_GOLD_PARTICLE =
            new DustParticleOptions(0xF898A8, 0.78F);
    private static final DustParticleOptions OBSIDIAN_DROPLET_PARTICLE =
            new DustParticleOptions(0x1E202C, 0.85F);

    private static final EntityDataAccessor<Boolean> DATA_LUNGING =
            SynchedEntityData.defineId(ObsidianEelSerpentEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_SUBMERGED =
            SynchedEntityData.defineId(ObsidianEelSerpentEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int biteAnimTicks;
    private int lastBurstTick = -10;

    public ObsidianEelSerpentEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 8;
        this.moveControl = new SmoothSwimmingMoveControl<>(this, 85, 10, 0.04F, 0.14F, true);
        this.lookControl = new SmoothSwimmingLookControl(this, 10);
        this.setPathfindingMalus(PathType.WATER, 0.0F);
        this.setPathfindingMalus(PathType.WATER_BORDER, 0.0F);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    /** Returns {@code true} for any non-empty, non-lava fluid (water or LatexCraft V2 liquids). */
    public static boolean isSwimmableFluid(FluidState fs) {
        return fs != null && !fs.isEmpty() && !fs.is(FluidTags.LAVA);
    }

    public static boolean checkSerpentSpawnRules(
            EntityType<ObsidianEelSerpentEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        FluidState atPos = level.getFluidState(pos);
        if (isSwimmableFluid(atPos)) {
            return true;
        }
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos checkPos = SPAWN_CHECK_POS.get();
        checkPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos)) {
            return false;
        }
        return isSwimmableFluid(level.getFluidState(checkPos));
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        return new WaterBoundPathNavigation(this, level);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_LUNGING, Boolean.FALSE);
        builder.define(DATA_SUBMERGED, Boolean.TRUE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new SerpentHuntSwimGoal(this));
        this.goalSelector.addGoal(3, new SerpentBasinCruiseGoal(this));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 16.0F));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 10, true, false, null));
    }

    @Override
    public boolean canBreatheUnderFluid(Fluid fluid) {
        return true;
    }

    @Override
    public boolean shouldTakeDrowningDamage() {
        return false;
    }

    @Override
    protected int decreaseAirSupply(int currentAir) {
        return currentAir;
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    /** Returns {@code true} when immersed in vanilla water OR any non-lava LatexCraft liquid. */
    public boolean isInAnyFluid() {
        return this.isInWater() || isSwimmableFluid(this.level().getFluidState(this.blockPosition()));
    }

    public boolean isLunging() {
        return this.entityData.get(DATA_LUNGING);
    }

    public void setLunging(boolean lunging) {
        if (this.entityData.get(DATA_LUNGING) != lunging) {
            this.entityData.set(DATA_LUNGING, lunging);
        }
    }

    public boolean isSubmergedInFluid() {
        return this.entityData.get(DATA_SUBMERGED);
    }

    private void setSubmergedInFluid(boolean submerged) {
        if (this.entityData.get(DATA_SUBMERGED) != submerged) {
            this.entityData.set(DATA_SUBMERGED, submerged);
        }
    }

    public float getBiteProgress(float partialTick) {
        if (this.biteAnimTicks <= 0) {
            return 0.0F;
        }
        float rem = Math.max(0.0F, (float) this.biteAnimTicks - partialTick);
        return Math.clamp(1.0F - (rem / (float) BITE_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_BITE_STRIKE) {
            this.biteAnimTicks = BITE_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.biteAnimTicks > 0) {
            this.biteAnimTicks--;
        }
        boolean inFluid = isInAnyFluid();
        if (!this.level().isClientSide()) {
            setSubmergedInFluid(inFluid);
            this.setNoGravity(inFluid);
            if (inFluid) {
                Vec3 vel = this.getDeltaMovement();
                this.setDeltaMovement(vel.x * 0.94, vel.y * 0.90, vel.z * 0.94);
            }
        } else if (inFluid && (this.tickCount % (isLunging() ? 3 : 9)) == 0) {
            this.level().addParticle(
                    ROSE_GOLD_PARTICLE,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.7,
                    this.getY() + 0.25,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.7,
                    0.0,
                    0.02,
                    0.0
            );
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.biteAnimTicks = BITE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_BITE_STRIKE);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, HIT_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, HIT_SLOWNESS_TICKS, 0), this);
            if (this.tickCount - this.lastBurstTick >= 6
                    && serverLevel.hasNearbyAlivePlayer(living.getX(), living.getY(), living.getZ(), 48.0)) {
                this.lastBurstTick = this.tickCount;
                for (int i = 0; i < 6; i++) {
                    double ang = (Mth.TWO_PI * i) / 6.0;
                    serverLevel.sendParticles(
                            (i & 1) == 0 ? ROSE_GOLD_PARTICLE : OBSIDIAN_DROPLET_PARTICLE,
                            living.getX() + Math.cos(ang) * 0.45,
                            living.getY() + living.getBbHeight() * 0.5,
                            living.getZ() + Math.sin(ang) * 0.45,
                            1,
                            0.08,
                            0.10,
                            0.08,
                            0.05
                    );
                }
            }
            this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.78F, 1.18F + this.random.nextFloat() * 0.16F);
        }
        return hurt;
    }

    private void faceDirection(double vx, double vz) {
        double horizSq = vx * vx + vz * vz;
        if (horizSq > 1.0E-4) {
            float yaw = (float) (Mth.atan2(vz, vx) * (180.0 / Math.PI)) - 90.0F;
            this.setYRot(yaw);
            this.yBodyRot = yaw;
            this.yHeadRot = yaw;
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.PROWLER_IDLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 260;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.PROWLER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.PROWLER_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.TANK_SPLASH_BLACK.get(), 0.25F, 1.25F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.62F;
    }

    /** Predatory sinuous chase & lunge goal operating seamlessly in water, liquid latex, and shoreline. */
    private static final class SerpentHuntSwimGoal extends Goal {
        private final ObsidianEelSerpentEntity serpent;
        private int attackCooldown;

        private SerpentHuntSwimGoal(ObsidianEelSerpentEntity serpent) {
            this.serpent = serpent;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.serpent.getTarget();
            return target != null && target.isAlive();
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.serpent.getTarget();
            return target != null && target.isAlive() && this.serpent.distanceToSqr(target) <= 32.0 * 32.0;
        }

        @Override
        public void start() {
            this.serpent.setLunging(true);
            this.attackCooldown = 6;
        }

        @Override
        public void stop() {
            this.serpent.setLunging(false);
        }

        @Override
        public void tick() {
            LivingEntity target = this.serpent.getTarget();
            if (target == null || !target.isAlive()) {
                return;
            }
            this.serpent.getLookControl().setLookAt(target, 30.0F, 30.0F);
            if (this.attackCooldown > 0) {
                this.attackCooldown--;
            }

            double dx = target.getX() - this.serpent.getX();
            double dy = (target.getY() + target.getBbHeight() * 0.5) - this.serpent.getY();
            double dz = target.getZ() - this.serpent.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;
            boolean inFluid = this.serpent.isInAnyFluid();
            if (distSq > 0.0225) {
                double dist = Math.sqrt(distSq);
                double speed = inFluid ? 0.34 : 0.22;
                double scale = speed / dist;
                Vec3 cur = this.serpent.getDeltaMovement();
                double desiredX = dx * scale;
                double desiredY = inFluid ? dy * scale : cur.y;
                double desiredZ = dz * scale;
                double nx = Mth.lerp(0.22, cur.x, desiredX);
                double ny = Mth.lerp(0.22, cur.y, desiredY);
                double nz = Mth.lerp(0.22, cur.z, desiredZ);
                this.serpent.setDeltaMovement(nx, ny, nz);
                this.serpent.faceDirection(nx, nz);
            }

            if (distSq <= 2.35 * 2.35 && this.attackCooldown <= 0) {
                if (this.serpent.level() instanceof ServerLevel serverLevel) {
                    this.serpent.doHurtTarget(serverLevel, target);
                }
                this.attackCooldown = 22;
            }
        }
    }

    /** Graceful sinuous basin patrol goal when no prey is targeted. */
    private static final class SerpentBasinCruiseGoal extends Goal {
        private final ObsidianEelSerpentEntity serpent;
        private boolean hasWaypoint;
        private double waypointX;
        private double waypointY;
        private double waypointZ;
        private int retargetTicks;

        private SerpentBasinCruiseGoal(ObsidianEelSerpentEntity serpent) {
            this.serpent = serpent;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.serpent.getTarget() == null;
        }

        @Override
        public boolean canContinueToUse() {
            return this.serpent.getTarget() == null;
        }

        @Override
        public void start() {
            pickWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.waypointX - this.serpent.getX();
            double dy = this.waypointY - this.serpent.getY();
            double dz = this.waypointZ - this.serpent.getZ();
            double lenSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasWaypoint
                    || this.retargetTicks <= 0
                    || lenSq < 2.25
                    || this.serpent.horizontalCollision) {
                pickWaypoint();
                dx = this.waypointX - this.serpent.getX();
                dy = this.waypointY - this.serpent.getY();
                dz = this.waypointZ - this.serpent.getZ();
                lenSq = dx * dx + dy * dy + dz * dz;
            }
            if (!this.hasWaypoint) {
                return;
            }
            boolean inFluid = this.serpent.isInAnyFluid();
            if (lenSq > 0.01) {
                double len = Math.sqrt(lenSq);
                double speed = inFluid ? 0.18 : 0.12;
                double scale = speed / len;
                Vec3 cur = this.serpent.getDeltaMovement();
                double desiredX = dx * scale;
                double desiredY = inFluid ? dy * scale : cur.y;
                double desiredZ = dz * scale;
                double nx = Mth.lerp(0.14, cur.x, desiredX);
                double ny = Mth.lerp(0.14, cur.y, desiredY);
                double nz = Mth.lerp(0.14, cur.z, desiredZ);
                this.serpent.setDeltaMovement(nx, ny, nz);
                this.serpent.faceDirection(nx, nz);
            }
        }

        private void pickWaypoint() {
            RandomSource rand = this.serpent.getRandom();
            int ox = this.serpent.getBlockX();
            int oy = this.serpent.getBlockY();
            int oz = this.serpent.getBlockZ();
            BlockPos.MutableBlockPos probe = this.serpent.probePos;
            Level lvl = this.serpent.level();
            for (int attempt = 0; attempt < 8; attempt++) {
                int dx = rand.nextInt(15) - 7;
                int dy = rand.nextInt(5) - 2;
                int dz = rand.nextInt(15) - 7;
                probe.set(ox + dx, oy + dy, oz + dz);
                if (!lvl.isOutsideBuildHeight(probe)
                        && lvl.isLoaded(probe)
                        && isSwimmableFluid(lvl.getFluidState(probe))) {
                    this.waypointX = probe.getX() + 0.5;
                    this.waypointY = probe.getY() + 0.5;
                    this.waypointZ = probe.getZ() + 0.5;
                    this.hasWaypoint = true;
                    this.retargetTicks = 45 + rand.nextInt(40);
                    return;
                }
            }
            this.waypointX = this.serpent.getX() + (rand.nextDouble() - 0.5) * 8.0;
            this.waypointY = this.serpent.getY();
            this.waypointZ = this.serpent.getZ() + (rand.nextDouble() - 0.5) * 8.0;
            this.hasWaypoint = true;
            this.retargetTicks = 35 + rand.nextInt(30);
        }
    }
}
