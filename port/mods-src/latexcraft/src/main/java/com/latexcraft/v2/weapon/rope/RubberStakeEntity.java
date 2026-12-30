package com.latexcraft.v2.weapon.rope;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.effect.RubberBoundEffect;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;

/**
 * Angled industrial steel ground-anchor stake ({@code latexcraft:rubber_stake_entity}) spawned in
 * radial rings of 4–6 around entities struck by {@link RubberRopeProjectileEntity}.
 *
 * <p>Tracks {@code boundTargetUuid} and {@code lifetimeTicks}, renders a taut quivering glossy-black
 * latex cord to the bound target on the client via {@code RubberStakeRenderer}, resists accidental
 * environmental/self-hit damage, and can be punched by players to snap the cord and free an ally.
 */
public class RubberStakeEntity extends Entity {

    private static final String TAG_TARGET_UUID = "BoundTargetUuid";
    private static final String TAG_LIFETIME = "LifetimeTicks";
    private static final String TAG_STAKE_INDEX = "StakeIndex";
    private static final String TAG_TOTAL_STAKES = "TotalStakes";
    private static final String TAG_OUTWARD_TILT = "OutwardTiltDeg";
    private static final String TAG_ANCHOR_X = "AnchorX";
    private static final String TAG_ANCHOR_Y = "AnchorY";
    private static final String TAG_ANCHOR_Z = "AnchorZ";

    private static final EntityDataAccessor<Integer> DATA_TARGET_ENTITY_ID =
            SynchedEntityData.defineId(RubberStakeEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_STAKE_INDEX =
            SynchedEntityData.defineId(RubberStakeEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_TOTAL_STAKES =
            SynchedEntityData.defineId(RubberStakeEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Float> DATA_OUTWARD_TILT =
            SynchedEntityData.defineId(RubberStakeEntity.class, EntityDataSerializers.FLOAT);

    private static final DustParticleOptions BLACK_LATEX_DROPLET =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 0.9f);

    private @Nullable UUID boundTargetUuid;
    private int lifetimeTicks = RopeStakeMath.DEFAULT_BOUND_DURATION_TICKS;
    private double anchorX;
    private double anchorY;
    private double anchorZ;
    private boolean hasAnchor;
    private boolean snapped;
    private final double[] scratchPull = new double[3];

    public RubberStakeEntity(EntityType<? extends RubberStakeEntity> entityType, Level level) {
        super(entityType, level);
        this.noPhysics = true;
    }

    public static RubberStakeEntity createPlanted(
            ServerLevel level,
            double x,
            double y,
            double z,
            float yawDeg,
            float outwardTiltDeg,
            LivingEntity boundTarget,
            int stakeIndex,
            int totalStakes,
            int lifetimeTicks,
            Vec3 anchorCenter
    ) {
        RubberStakeEntity stake = new RubberStakeEntity(ModRopeWeaponV2.RUBBER_STAKE_ENTITY.get(), level);
        stake.setPos(x, y, z);
        stake.setYRot(yawDeg);
        stake.setXRot(0.0f);
        stake.setBoundTarget(boundTarget);
        stake.setStakeIndex(stakeIndex);
        stake.setTotalStakes(RopeStakeMath.clampStakeCount(totalStakes));
        stake.setOutwardTiltDeg(outwardTiltDeg);
        stake.setLifetimeTicks(Math.max(20, lifetimeTicks));
        if (anchorCenter != null) {
            stake.anchorX = anchorCenter.x;
            stake.anchorY = anchorCenter.y;
            stake.anchorZ = anchorCenter.z;
            stake.hasAnchor = true;
        }
        return stake;
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        builder.define(DATA_TARGET_ENTITY_ID, -1);
        builder.define(DATA_STAKE_INDEX, 0);
        builder.define(DATA_TOTAL_STAKES, RopeStakeMath.DEFAULT_STAKE_COUNT);
        builder.define(DATA_OUTWARD_TILT, RopeStakeMath.STAKE_OUTWARD_TILT_DEGREES);
    }

    public void setBoundTarget(@Nullable LivingEntity target) {
        if (target != null) {
            this.boundTargetUuid = target.getUUID();
            this.entityData.set(DATA_TARGET_ENTITY_ID, target.getId());
        } else {
            this.boundTargetUuid = null;
            this.entityData.set(DATA_TARGET_ENTITY_ID, -1);
        }
    }

    public @Nullable UUID getBoundTargetUuid() {
        return this.boundTargetUuid;
    }

    public int getBoundTargetEntityId() {
        return this.entityData.get(DATA_TARGET_ENTITY_ID);
    }

    public int getStakeIndex() {
        return this.entityData.get(DATA_STAKE_INDEX);
    }

    public void setStakeIndex(int index) {
        this.entityData.set(DATA_STAKE_INDEX, Math.max(0, index));
    }

    public int getTotalStakes() {
        return this.entityData.get(DATA_TOTAL_STAKES);
    }

    public void setTotalStakes(int total) {
        this.entityData.set(DATA_TOTAL_STAKES, RopeStakeMath.clampStakeCount(total));
    }

    public float getOutwardTiltDeg() {
        return this.entityData.get(DATA_OUTWARD_TILT);
    }

    public void setOutwardTiltDeg(float tiltDeg) {
        this.entityData.set(DATA_OUTWARD_TILT, Float.isFinite(tiltDeg) ? tiltDeg : RopeStakeMath.STAKE_OUTWARD_TILT_DEGREES);
    }

    public int getLifetimeTicks() {
        return this.lifetimeTicks;
    }

    public void setLifetimeTicks(int ticks) {
        this.lifetimeTicks = Math.max(0, ticks);
    }

    @Override
    public boolean isPickable() {
        // Players can punch the stake directly to snap the cord and free an ally
        return true;
    }

    @Override
    public boolean isPushable() {
        return false;
    }

    @Override
    public boolean canBeCollidedWith(@Nullable Entity other) {
        // Non-colliding decorative/anchor entity
        return false;
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        if (this.isRemoved() || this.snapped) {
            return false;
        }
        // Only direct player punches/melee breaks the stake (invulnerable to accidental AoE/self-hit/env)
        Entity direct = source.getDirectEntity();
        Entity attacker = source.getEntity();
        if (direct instanceof Player || attacker instanceof Player) {
            // Avoid accidental break from another RubberRopeProjectileEntity
            if (direct instanceof RubberRopeProjectileEntity) {
                return false;
            }
            snapAndDiscard(serverLevel, true);
            return true;
        }
        return false;
    }

    @Override
    public void tick() {
        super.tick();
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        if (this.snapped) {
            this.discard();
            return;
        }

        this.lifetimeTicks--;
        if (this.lifetimeTicks <= 0) {
            snapAndDiscard(serverLevel, false);
            return;
        }

        if (this.boundTargetUuid == null) {
            snapAndDiscard(serverLevel, false);
            return;
        }

        Entity targetEntity = serverLevel.getEntity(this.boundTargetUuid);
        if (!(targetEntity instanceof LivingEntity target) || !target.isAlive()) {
            snapAndDiscard(serverLevel, false);
            return;
        }

        // Keep client-synced target entity ID up to date (e.g. after chunk reload)
        if (this.entityData.get(DATA_TARGET_ENTITY_ID) != target.getId()) {
            this.entityData.set(DATA_TARGET_ENTITY_ID, target.getId());
        }

        // If target lost rubber_bound (e.g. milk/cleanse/freed) after initial spawn grace, snap cleanly
        if (this.tickCount > 6 && !ModEffectsV2.isRubberBound(target)) {
            snapAndDiscard(serverLevel, false);
            return;
        }

        // If target somehow teleported/escaped far beyond tether break distance, snap cleanly (zero sqrt)
        if (target.distanceToSqr(this) > RopeStakeMath.MAX_TETHER_BREAK_DISTANCE_SQ) {
            snapAndDiscard(serverLevel, false);
            return;
        }

        // Lead stake (index 0) reinforces elastic pin-pull & periodic tension ticks once per ring (zero alloc)
        if (getStakeIndex() == 0 && this.hasAnchor) {
            if (RopeStakeMath.computePinPullVectorInto(
                    target.getX(), target.getY(), target.getZ(),
                    this.anchorX, this.anchorY, this.anchorZ,
                    RopeStakeMath.PIN_PULL_RADIUS,
                    this.scratchPull
            )) {
                Vec3 vel = target.getDeltaMovement();
                target.setDeltaMovement(
                        vel.x * 0.55 + this.scratchPull[0],
                        vel.y * 0.75 + this.scratchPull[1],
                        vel.z * 0.55 + this.scratchPull[2]
                );
                target.needsSync = true;
            }
        }
    }

    /**
     * Gracefully snaps the taut latex cord with {@code rope_snap} SFX + elastic recoil droplets
     * and removes this stake. If broken by a player and no other stakes remain on the target,
     * frees the target from {@code rubber_bound} immediately.
     */
    private void snapAndDiscard(ServerLevel serverLevel, boolean brokenByPlayer) {
        if (this.snapped) {
            return;
        }
        this.snapped = true;

        // Play rope snap SFX on lead stake or when manually punched (avoid 5x deafening stack)
        if (brokenByPlayer || getStakeIndex() == 0) {
            serverLevel.playSound(
                    null,
                    this.getX(),
                    this.getY() + RopeStakeMath.STAKE_EYE_HEIGHT_OFFSET,
                    this.getZ(),
                    ModSoundsV2.ROPE_SNAP.get(),
                    SoundSource.NEUTRAL,
                    brokenByPlayer ? 0.95f : 0.80f,
                    0.92f + serverLevel.getRandom().nextFloat() * 0.18f
            );
        }

        // Elastic recoil droplets + metallic spark
        serverLevel.sendParticles(
                BLACK_LATEX_DROPLET,
                this.getX(),
                this.getY() + RopeStakeMath.STAKE_EYE_HEIGHT_OFFSET,
                this.getZ(),
                8,
                0.22,
                0.20,
                0.22,
                0.08
        );
        serverLevel.sendParticles(
                ParticleTypes.CRIT,
                this.getX(),
                this.getY() + RopeStakeMath.STAKE_EYE_HEIGHT_OFFSET,
                this.getZ(),
                4,
                0.15,
                0.15,
                0.15,
                0.12
        );

        // If a player punched this stake to free an ally, check if any other stakes still hold them
        if (brokenByPlayer && this.boundTargetUuid != null) {
            Entity targetEntity = serverLevel.getEntity(this.boundTargetUuid);
            if (targetEntity instanceof LivingEntity target && target.isAlive()) {
                AABB search = target.getBoundingBox().inflate(RopeStakeMath.MAX_TETHER_BREAK_DISTANCE + 2.0);
                List<RubberStakeEntity> remaining = serverLevel.getEntitiesOfClass(
                        RubberStakeEntity.class,
                        search,
                        other -> other != this
                                && !other.isRemoved()
                                && !other.snapped
                                && this.boundTargetUuid.equals(other.boundTargetUuid)
                );
                if (remaining.isEmpty()) {
                    target.removeEffect(ModEffectsV2.RUBBER_BOUND);
                    RubberBoundEffect.clearAnchor(target.getUUID());
                }
            }
        }

        this.discard();
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        if (this.boundTargetUuid != null) {
            output.putString(TAG_TARGET_UUID, this.boundTargetUuid.toString());
        }
        output.putInt(TAG_LIFETIME, this.lifetimeTicks);
        output.putInt(TAG_STAKE_INDEX, getStakeIndex());
        output.putInt(TAG_TOTAL_STAKES, getTotalStakes());
        output.putFloat(TAG_OUTWARD_TILT, getOutwardTiltDeg());
        if (this.hasAnchor) {
            output.putDouble(TAG_ANCHOR_X, this.anchorX);
            output.putDouble(TAG_ANCHOR_Y, this.anchorY);
            output.putDouble(TAG_ANCHOR_Z, this.anchorZ);
        }
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        Optional<String> uuidStr = input.getString(TAG_TARGET_UUID);
        if (uuidStr.isPresent() && !uuidStr.get().isBlank()) {
            try {
                this.boundTargetUuid = UUID.fromString(uuidStr.get());
            } catch (IllegalArgumentException ignored) {
                this.boundTargetUuid = null;
            }
        } else {
            this.boundTargetUuid = null;
        }
        this.lifetimeTicks = input.getInt(TAG_LIFETIME).orElse(RopeStakeMath.DEFAULT_BOUND_DURATION_TICKS);
        setStakeIndex(input.getInt(TAG_STAKE_INDEX).orElse(0));
        setTotalStakes(input.getInt(TAG_TOTAL_STAKES).orElse(RopeStakeMath.DEFAULT_STAKE_COUNT));
        setOutwardTiltDeg(input.getFloatOr(TAG_OUTWARD_TILT, RopeStakeMath.STAKE_OUTWARD_TILT_DEGREES));
        double ax = input.getDoubleOr(TAG_ANCHOR_X, Double.NaN);
        double ay = input.getDoubleOr(TAG_ANCHOR_Y, Double.NaN);
        double az = input.getDoubleOr(TAG_ANCHOR_Z, Double.NaN);
        if (Double.isFinite(ax) && Double.isFinite(ay) && Double.isFinite(az)) {
            this.anchorX = ax;
            this.anchorY = ay;
            this.anchorZ = az;
            this.hasAnchor = true;
        } else {
            this.hasAnchor = false;
        }
    }
}
