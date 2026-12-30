package com.latexcraft.v2.weapon.bolas;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.UUID;
import javax.annotation.Nullable;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityDimensions;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Pose;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.Vec3;

/**
 * Dynamic vulcanized rubber prison cage entity ({@code latexcraft:rubber_cage_entity}) spawned
 * around a target struck by {@link ChainBolasProjectileEntity}.
 *
 * <p>Features:
 * <ul>
 *   <li>Scales its bounding box and rendered cage bars cleanly to the trapped target's width and
 *       height via {@link BolasCageMath#computeCageDimensions(float, float)}.</li>
 *   <li>Pins the trapped entity inside the cage center, blocking movement and knockback escape
 *       while active.</li>
 *   <li>Can be attacked to break early and rescue a trapped ally (health pool tracked via
 *       {@link #DATA_HEALTH}).</li>
 *   <li>Plays {@link ModSoundsV2#ROPE_SNAP} and bursts dark rubber shards when expiring or broken,
 *       and cleans up immediately if the target dies, logs out, or changes dimension.</li>
 * </ul>
 */
public class RubberCageEntity extends Entity {

    private static final String TAG_TRAPPED_UUID = "TrappedUuid";
    private static final String TAG_ANCHOR_X = "AnchorX";
    private static final String TAG_ANCHOR_Y = "AnchorY";
    private static final String TAG_ANCHOR_Z = "AnchorZ";
    private static final String TAG_CAGE_WIDTH = "CageWidth";
    private static final String TAG_CAGE_HEIGHT = "CageHeight";
    private static final String TAG_AGE_TICKS = "CageAgeTicks";
    private static final String TAG_MAX_DURATION = "MaxDurationTicks";
    private static final String TAG_HEALTH = "CageHealth";
    private static final String TAG_MAX_HEALTH = "CageMaxHealth";

    private static final DustParticleOptions RUBBER_SHARD_DARK =
            new DustParticleOptions(0x191B22, 1.25f);
    private static final DustParticleOptions RUBBER_SHARD_VIOLET =
            new DustParticleOptions(0x4E2460, 0.95f);

    private static final EntityDataAccessor<Integer> DATA_TRAPPED_ENTITY_ID =
            SynchedEntityData.defineId(RubberCageEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Float> DATA_CAGE_WIDTH =
            SynchedEntityData.defineId(RubberCageEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Float> DATA_CAGE_HEIGHT =
            SynchedEntityData.defineId(RubberCageEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Integer> DATA_AGE_TICKS =
            SynchedEntityData.defineId(RubberCageEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_MAX_DURATION =
            SynchedEntityData.defineId(RubberCageEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Float> DATA_HEALTH =
            SynchedEntityData.defineId(RubberCageEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Float> DATA_MAX_HEALTH =
            SynchedEntityData.defineId(RubberCageEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Integer> DATA_HURT_FLASH_TICKS =
            SynchedEntityData.defineId(RubberCageEntity.class, EntityDataSerializers.INT);

    @Nullable
    private UUID trappedEntityUuid;
    private double anchorX;
    private double anchorY;
    private double anchorZ;
    private int missingTargetTicks;
    private boolean snapped;

    public RubberCageEntity(EntityType<? extends RubberCageEntity> entityType, Level level) {
        super(entityType, level);
        this.blocksBuilding = true;
        this.noPhysics = true;
    }

    public RubberCageEntity(Level level, LivingEntity target, int durationTicks) {
        this(ModBolasWeaponV2.RUBBER_CAGE_ENTITY.get(), level);
        bindToTarget(target, durationTicks);
    }

    private void bindToTarget(LivingEntity target, int durationTicks) {
        if (target.isPassenger()) {
            target.stopRiding();
        }
        BolasCageMath.CageDimensions dims =
                BolasCageMath.computeCageDimensions(target.getBbWidth(), target.getBbHeight());
        int clampedDuration = BolasCageMath.clampCageDurationTicks(durationTicks);

        this.trappedEntityUuid = target.getUUID();
        this.anchorX = target.getX();
        this.anchorY = target.getY();
        this.anchorZ = target.getZ();
        this.missingTargetTicks = 0;

        this.setPos(anchorX, anchorY, anchorZ);
        this.setYRot(target.getYRot());
        this.entityData.set(DATA_TRAPPED_ENTITY_ID, target.getId());
        this.entityData.set(DATA_CAGE_WIDTH, dims.width());
        this.entityData.set(DATA_CAGE_HEIGHT, dims.height());
        this.entityData.set(DATA_AGE_TICKS, 0);
        this.entityData.set(DATA_MAX_DURATION, clampedDuration);
        this.entityData.set(DATA_HEALTH, BolasCageMath.DEFAULT_CAGE_MAX_HEALTH);
        this.entityData.set(DATA_MAX_HEALTH, BolasCageMath.DEFAULT_CAGE_MAX_HEALTH);
        this.entityData.set(DATA_HURT_FLASH_TICKS, 0);
        this.refreshDimensions();
    }

    /** Refreshes duration and health when a trapped target is hit by another Chain Bolas. */
    public void refreshTrap(LivingEntity target, int durationTicks) {
        if (target.isPassenger()) {
            target.stopRiding();
        }
        BolasCageMath.CageDimensions dims =
                BolasCageMath.computeCageDimensions(target.getBbWidth(), target.getBbHeight());
        this.anchorX = target.getX();
        this.anchorY = target.getY();
        this.anchorZ = target.getZ();
        this.setPos(anchorX, anchorY, anchorZ);
        this.entityData.set(DATA_TRAPPED_ENTITY_ID, target.getId());
        this.entityData.set(DATA_CAGE_WIDTH, dims.width());
        this.entityData.set(DATA_CAGE_HEIGHT, dims.height());
        this.entityData.set(DATA_AGE_TICKS, 0);
        this.entityData.set(DATA_MAX_DURATION, BolasCageMath.clampCageDurationTicks(durationTicks));
        this.entityData.set(DATA_HEALTH, BolasCageMath.DEFAULT_CAGE_MAX_HEALTH);
        this.refreshDimensions();
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        builder.define(DATA_TRAPPED_ENTITY_ID, -1);
        builder.define(DATA_CAGE_WIDTH, 1.10f);
        builder.define(DATA_CAGE_HEIGHT, 2.15f);
        builder.define(DATA_AGE_TICKS, 0);
        builder.define(DATA_MAX_DURATION, BolasCageMath.DEFAULT_CAGE_DURATION_TICKS);
        builder.define(DATA_HEALTH, BolasCageMath.DEFAULT_CAGE_MAX_HEALTH);
        builder.define(DATA_MAX_HEALTH, BolasCageMath.DEFAULT_CAGE_MAX_HEALTH);
        builder.define(DATA_HURT_FLASH_TICKS, 0);
    }

    @Override
    public void onSyncedDataUpdated(EntityDataAccessor<?> key) {
        super.onSyncedDataUpdated(key);
        if (DATA_CAGE_WIDTH.equals(key) || DATA_CAGE_HEIGHT.equals(key)) {
            this.refreshDimensions();
        }
    }

    @Override
    public EntityDimensions getDimensions(Pose pose) {
        return EntityDimensions.fixed(getCageWidth(), getCageHeight());
    }

    @Override
    public boolean isPickable() {
        return !this.isRemoved();
    }

    @Override
    public boolean isAttackable() {
        return true;
    }

    @Override
    public boolean isPushable() {
        return false;
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        input.getString(TAG_TRAPPED_UUID).ifPresent(raw -> {
            try {
                this.trappedEntityUuid = UUID.fromString(raw);
            } catch (IllegalArgumentException ignored) {
                this.trappedEntityUuid = null;
            }
        });
        this.anchorX = input.getDoubleOr(TAG_ANCHOR_X, this.getX());
        this.anchorY = input.getDoubleOr(TAG_ANCHOR_Y, this.getY());
        this.anchorZ = input.getDoubleOr(TAG_ANCHOR_Z, this.getZ());
        this.entityData.set(DATA_CAGE_WIDTH, input.getFloatOr(TAG_CAGE_WIDTH, 1.10f));
        this.entityData.set(DATA_CAGE_HEIGHT, input.getFloatOr(TAG_CAGE_HEIGHT, 2.15f));
        this.entityData.set(DATA_AGE_TICKS, input.getIntOr(TAG_AGE_TICKS, 0));
        this.entityData.set(
                DATA_MAX_DURATION,
                BolasCageMath.clampCageDurationTicks(
                        input.getIntOr(TAG_MAX_DURATION, BolasCageMath.DEFAULT_CAGE_DURATION_TICKS)
                )
        );
        this.entityData.set(
                DATA_HEALTH,
                input.getFloatOr(TAG_HEALTH, BolasCageMath.DEFAULT_CAGE_MAX_HEALTH)
        );
        this.entityData.set(
                DATA_MAX_HEALTH,
                input.getFloatOr(TAG_MAX_HEALTH, BolasCageMath.DEFAULT_CAGE_MAX_HEALTH)
        );
        this.refreshDimensions();
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        if (this.trappedEntityUuid != null) {
            output.putString(TAG_TRAPPED_UUID, this.trappedEntityUuid.toString());
        }
        output.putDouble(TAG_ANCHOR_X, this.anchorX);
        output.putDouble(TAG_ANCHOR_Y, this.anchorY);
        output.putDouble(TAG_ANCHOR_Z, this.anchorZ);
        output.putFloat(TAG_CAGE_WIDTH, getCageWidth());
        output.putFloat(TAG_CAGE_HEIGHT, getCageHeight());
        output.putInt(TAG_AGE_TICKS, getCageAgeTicks());
        output.putInt(TAG_MAX_DURATION, getMaxDurationTicks());
        output.putFloat(TAG_HEALTH, getCageHealth());
        output.putFloat(TAG_MAX_HEALTH, getCageMaxHealth());
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        if (this.isRemoved() || this.snapped || amount <= 0.0f) {
            return false;
        }

        // Prevent trapped target from accidentally one-shotting from inside with tiny self-damage?
        // Allies AND enemies (and struggling attacks) can break the cage to rescue!
        float nextHealth = BolasCageMath.applyCageRescueDamage(getCageHealth(), amount);
        this.entityData.set(DATA_HEALTH, nextHealth);
        this.entityData.set(DATA_HURT_FLASH_TICKS, 6);

        if (nextHealth <= 0.0f) {
            LivingEntity trapped = resolveTrappedEntity(level);
            snapAndDiscard(level, trapped, true);
            return true;
        }

        level.playSound(
                null,
                this.getX(),
                this.getY() + getCageHeight() * 0.5,
                this.getZ(),
                ModSoundsV2.BOLAS_CAGE_SLAM.get(),
                SoundSource.NEUTRAL,
                0.70f,
                1.35f + level.getRandom().nextFloat() * 0.2f
        );
        spawnRubberShardParticles(level, 8);
        return true;
    }

    @Override
    public void tick() {
        super.tick();

        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        int flash = getHurtFlashTicks();
        if (flash > 0) {
            this.entityData.set(DATA_HURT_FLASH_TICKS, flash - 1);
        }

        int age = getCageAgeTicks() + 1;
        this.entityData.set(DATA_AGE_TICKS, age);

        LivingEntity trapped = resolveTrappedEntity(serverLevel);
        if (trapped == null) {
            this.missingTargetTicks++;
            if (this.missingTargetTicks >= 4) {
                // Target logged out, changed dimension, or was removed — clean up silently/cleanly
                this.discard();
            }
            return;
        }
        this.missingTargetTicks = 0;

        if (!trapped.isAlive() || trapped.isRemoved()) {
            snapAndDiscard(serverLevel, null, false);
            return;
        }

        if (age >= getMaxDurationTicks()) {
            snapAndDiscard(serverLevel, trapped, true);
            return;
        }

        // Sync entity ID and anchor cage securely around the target
        if (getTrappedEntityId() != trapped.getId()) {
            this.entityData.set(DATA_TRAPPED_ENTITY_ID, trapped.getId());
        }

        // Allow gravity settle vertically if target is airborne, but lock XZ strictly to anchor
        if (trapped.getY() < this.anchorY && !trapped.onGround()) {
            this.anchorY = trapped.getY();
        }
        this.setPos(this.anchorX, this.anchorY, this.anchorZ);

        // Enforce movement & knockback containment inside the vulcanized rubber cage
        double dx = trapped.getX() - this.anchorX;
        double dz = trapped.getZ() - this.anchorZ;
        double dy = trapped.getY() - this.anchorY;
        if (dx * dx + dz * dz > BolasCageMath.ESCAPE_SNAP_DISTANCE_SQ || dy > 0.25) {
            if (trapped.isPassenger()) {
                trapped.stopRiding();
            }
            trapped.teleportTo(this.anchorX, this.anchorY, this.anchorZ);
        }

        Vec3 vel = trapped.getDeltaMovement();
        if (Math.abs(vel.x) > 1.0e-4 || Math.abs(vel.z) > 1.0e-4 || vel.y > 1.0e-4) {
            trapped.setDeltaMovement(0.0, Math.min(0.0, vel.y), 0.0);
            trapped.needsSync = true;
            if (trapped instanceof ServerPlayer serverPlayer) {
                serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
            }
        }
        if (trapped.isSprinting()) {
            trapped.setSprinting(false);
        }

        // Keep rubber_caged active for the remaining cage lifetime
        int remaining = Math.max(20, getMaxDurationTicks() - age + 5);
        if (!ModEffectsV2.isRubberCaged(trapped)) {
            ModEffectsV2.applyRubberCaged(trapped, remaining, 0);
        }
    }

    private void snapAndDiscard(
            ServerLevel level,
            @Nullable LivingEntity trapped,
            boolean clearEffect
    ) {
        if (this.snapped) {
            return;
        }
        this.snapped = true;

        if (clearEffect && trapped != null && trapped.isAlive()) {
            trapped.removeEffect(ModEffectsV2.RUBBER_CAGED);
        }

        level.playSound(
                null,
                this.getX(),
                this.getY() + getCageHeight() * 0.5,
                this.getZ(),
                ModSoundsV2.ROPE_SNAP.get(),
                SoundSource.NEUTRAL,
                1.0f,
                0.88f + level.getRandom().nextFloat() * 0.22f
        );
        spawnRubberShardParticles(level, 26);
        this.discard();
    }

    private void spawnRubberShardParticles(ServerLevel level, int count) {
        double cx = this.getX();
        double cy = this.getY() + getCageHeight() * 0.5;
        double cz = this.getZ();
        double rx = getCageWidth() * 0.52;
        double ry = getCageHeight() * 0.45;

        level.sendParticles(RUBBER_SHARD_DARK, cx, cy, cz, count, rx, ry, rx, 0.12);
        level.sendParticles(RUBBER_SHARD_VIOLET, cx, cy, cz, Math.max(4, count / 2), rx * 0.85, ry * 0.85, rx * 0.85, 0.08);
        level.sendParticles(ParticleTypes.SQUID_INK, cx, cy, cz, Math.max(4, count / 3), rx * 0.7, ry * 0.7, rx * 0.7, 0.06);
    }

    @Nullable
    private LivingEntity resolveTrappedEntity(ServerLevel level) {
        if (this.trappedEntityUuid == null) {
            return null;
        }
        Entity entity = level.getEntity(this.trappedEntityUuid);
        return entity instanceof LivingEntity living ? living : null;
    }

    // -------------------------------------------------------------------------
    // Public accessors (for renderers, tests, and cross-module hooks)
    // -------------------------------------------------------------------------

    @Nullable
    public UUID getTrappedEntityUuid() {
        return this.trappedEntityUuid;
    }

    public int getTrappedEntityId() {
        return this.entityData.get(DATA_TRAPPED_ENTITY_ID);
    }

    public float getCageWidth() {
        return this.entityData.get(DATA_CAGE_WIDTH);
    }

    public float getCageHeight() {
        return this.entityData.get(DATA_CAGE_HEIGHT);
    }

    public int getCageAgeTicks() {
        return this.entityData.get(DATA_AGE_TICKS);
    }

    public int getMaxDurationTicks() {
        return this.entityData.get(DATA_MAX_DURATION);
    }

    public float getCageHealth() {
        return this.entityData.get(DATA_HEALTH);
    }

    public float getCageMaxHealth() {
        return this.entityData.get(DATA_MAX_HEALTH);
    }

    public int getHurtFlashTicks() {
        return this.entityData.get(DATA_HURT_FLASH_TICKS);
    }
}
