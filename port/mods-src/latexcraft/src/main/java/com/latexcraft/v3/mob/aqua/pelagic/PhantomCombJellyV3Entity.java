package com.latexcraft.v3.mob.aqua.pelagic;

import com.latexcraft.v2.ModSoundsV2;
import java.util.EnumSet;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.animal.fish.WaterAnimal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;

/**
 * Phantom Comb Jelly ({@code latexcraft:v3_phantom_comb_jelly}): translucent iridescent ctenophore
 * with 8 animated rainbow-cyan bioluminescent rib cilia bands swimming cleanly through BOTH water
 * and liquid latex/goo.
 *
 * <p><strong>Temperament:</strong> Completely peaceful ({@value #MAX_HEALTH} HP). Drifts serenely
 * through pelagic trenches and luminous lagoons; when startled or hurt, flares its iridescent comb
 * rows brightly and glides away without ever retaliating.
 */
public final class PhantomCombJellyV3Entity extends PelagicAquaSwimmerBase {

    public static final String ENTITY_ID = PelagicAquaIdsV3.PHANTOM_COMB_JELLY;

    public static final double MAX_HEALTH = 10.0;
    public static final double MOVEMENT_SPEED = 0.22;
    public static final double FLYING_SPEED = 0.26;
    public static final double FOLLOW_RANGE = 14.0;
    public static final double KNOCKBACK_RESISTANCE = 0.10;

    public static final int AMBIENT_INTERVAL_TICKS = 320;
    public static final float SOUND_VOLUME = 0.40F;
    public static final int STARTLED_DURATION_TICKS = 64;

    private static final DustParticleOptions PRISM_CYAN =
            new DustParticleOptions(0x46E0DC, 0.58F);
    private static final DustParticleOptions PRISM_VIOLET =
            new DustParticleOptions(0x9C72E2, 0.56F);
    private static final DustParticleOptions PRISM_ROSE =
            new DustParticleOptions(0xDE74BC, 0.54F);

    private static final EntityDataAccessor<Boolean> DATA_STARTLED =
            SynchedEntityData.defineId(PhantomCombJellyV3Entity.class, EntityDataSerializers.BOOLEAN);

    private int startledTicks;
    private double fleeDirX;
    private double fleeDirZ;

    public PhantomCombJellyV3Entity(
            EntityType<? extends PhantomCombJellyV3Entity> entityType,
            Level level
    ) {
        super(entityType, level, 14);
        this.xpReward = 2;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return WaterAnimal.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_STARTLED, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new CombJellyStartledFleeGoal(this));
        this.goalSelector.addGoal(2, new CombJellySereneDriftGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 10.0F));
    }

    public boolean isStartled() {
        return this.entityData.get(DATA_STARTLED);
    }

    private void setStartled(boolean startled) {
        if (this.entityData.get(DATA_STARTLED) != startled) {
            this.entityData.set(DATA_STARTLED, startled);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt) {
            this.startledTicks = STARTLED_DURATION_TICKS;
            this.setStartled(true);
            if (source.getEntity() != null) {
                double dx = this.getX() - source.getEntity().getX();
                double dz = this.getZ() - source.getEntity().getZ();
                double len = Math.hypot(dx, dz);
                if (len > 0.05) {
                    this.fleeDirX = dx / len;
                    this.fleeDirZ = dz / len;
                } else {
                    double ang = this.random.nextDouble() * Mth.TWO_PI;
                    this.fleeDirX = Math.cos(ang);
                    this.fleeDirZ = Math.sin(ang);
                }
            }
            if (canEmitServerParticleBurst()
                    && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                for (int i = 0; i < 6; i++) {
                    double ang = (Mth.TWO_PI * i) / 6.0;
                    DustParticleOptions dust = (i % 3 == 0)
                            ? PRISM_CYAN
                            : (i % 3 == 1 ? PRISM_VIOLET : PRISM_ROSE);
                    serverLevel.sendParticles(
                            dust,
                            this.getX() + Math.cos(ang) * 0.42,
                            this.getY() + 0.36,
                            this.getZ() + Math.sin(ang) * 0.42,
                            1,
                            0.05,
                            0.06,
                            0.05,
                            0.03
                    );
                }
            }
        }
        return hurt;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnCtenophorePrismMotes();
        }
    }

    @Override
    protected void customServerAiStep(ServerLevel serverLevel) {
        super.customServerAiStep(serverLevel);
        tickDualFluidPhysics(serverLevel, 0.85, 0.94, 0.93, ModSoundsV2.TANK_SPLASH_WHITE.get());

        if (this.startledTicks > 0) {
            this.startledTicks--;
            if (this.startledTicks <= 0) {
                this.setStartled(false);
            }
        }
    }

    private void spawnCtenophorePrismMotes() {
        if (!isSyncedInLiquid()) {
            return;
        }
        int interval = isStartled() ? 5 : 12;
        if ((this.tickCount % interval) != 0) {
            return;
        }
        int phase = (this.tickCount / interval) % 3;
        DustParticleOptions dust = (phase == 0)
                ? PRISM_CYAN
                : (phase == 1 ? PRISM_VIOLET : PRISM_ROSE);
        double ang = this.tickCount * 0.27;
        this.level().addParticle(
                dust,
                this.getX() + Math.cos(ang) * 0.30,
                this.getY() + 0.34,
                this.getZ() + Math.sin(ang) * 0.30,
                0.0,
                0.014,
                0.0
        );
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V3_CORAL_CHIME.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return AMBIENT_INTERVAL_TICKS;
    }

    @Override
    protected float getSoundVolume() {
        return SOUND_VOLUME;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.TANK_SPLASH_WHITE.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.DIM_CRYSTAL_CHIME.get();
    }

    /** Peaceful dart-flee inside liquid when startled. */
    private static final class CombJellyStartledFleeGoal extends Goal {
        private final PhantomCombJellyV3Entity comb;

        private CombJellyStartledFleeGoal(PhantomCombJellyV3Entity comb) {
            this.comb = comb;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.comb.startledTicks > 0 && this.comb.isInSwimmableLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return this.comb.startledTicks > 0 && this.comb.isInSwimmableLiquid();
        }

        @Override
        public void tick() {
            double tx = this.comb.getX() + this.comb.fleeDirX * 3.5;
            double ty = this.comb.getY() - 0.15;
            double tz = this.comb.getZ() + this.comb.fleeDirZ * 3.5;
            if (this.comb.isFluidWaypointValid(this.comb.level(), tx, ty, tz)) {
                this.comb.steerVelocitySmooth(this.comb.fleeDirX * 0.24, -0.02, this.comb.fleeDirZ * 0.24, 0.20, 10.0F);
            }
        }
    }

    /** Gentle ribbon-cilia pelagic cruising inside water and liquid latex/goo. */
    private static final class CombJellySereneDriftGoal extends Goal {
        private final PhantomCombJellyV3Entity comb;
        private double targetX;
        private double targetY;
        private double targetZ;
        private int retargetTicks;
        private boolean hasTarget;

        private CombJellySereneDriftGoal(PhantomCombJellyV3Entity comb) {
            this.comb = comb;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.comb.startledTicks <= 0 && this.comb.isInSwimmableLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return this.comb.startledTicks <= 0 && this.comb.isInSwimmableLiquid();
        }

        @Override
        public void start() {
            pickSereneWaypoint();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.targetX - this.comb.getX();
            double dy = this.targetY - this.comb.getY();
            double dz = this.targetZ - this.comb.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;
            if (!this.hasTarget || this.retargetTicks <= 0 || distSq < 1.44) {
                pickSereneWaypoint();
                dx = this.targetX - this.comb.getX();
                dy = this.targetY - this.comb.getY();
                dz = this.targetZ - this.comb.getZ();
                distSq = dx * dx + dy * dy + dz * dz;
            }
            if (distSq > 0.0025) {
                double scale = 0.12 / Math.sqrt(distSq);
                this.comb.steerVelocitySmooth(dx * scale, dy * scale, dz * scale, 0.10, 6.0F);
            }
        }

        private void pickSereneWaypoint() {
            Level lvl = this.comb.level();
            RandomSource rnd = this.comb.getRandom();
            for (int attempt = 0; attempt < 10; attempt++) {
                double ang = rnd.nextDouble() * Mth.TWO_PI;
                double rad = 3.0 + rnd.nextDouble() * 5.0;
                double cx = this.comb.getX() + Math.cos(ang) * rad;
                double cy = this.comb.getY() + (rnd.nextDouble() - 0.5) * 2.4;
                double cz = this.comb.getZ() + Math.sin(ang) * rad;
                if (this.comb.isFluidWaypointValid(lvl, cx, cy, cz)) {
                    this.targetX = cx;
                    this.targetY = cy;
                    this.targetZ = cz;
                    this.retargetTicks = 60 + rnd.nextInt(55);
                    this.hasTarget = true;
                    return;
                }
            }
            this.targetX = this.comb.getX();
            this.targetY = this.comb.getY() - 0.2;
            this.targetZ = this.comb.getZ();
            this.retargetTicks = 30;
            this.hasTarget = true;
        }
    }
}
