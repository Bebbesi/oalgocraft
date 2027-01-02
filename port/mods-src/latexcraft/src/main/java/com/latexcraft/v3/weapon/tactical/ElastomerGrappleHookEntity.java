package com.latexcraft.v3.weapon.tactical;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.projectile.throwableitemprojectile.ThrowableItemProjectile;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Elastic rubber grappling hook tether projectile &amp; anchor entity
 * ({@code latexcraft:v3_elastomer_grapple_hook}).
 *
 * <p>Flies at high velocity across spire chasms and tall cavern vaults, embeds into struck terrain
 * (or briefly anchors onto large living targets), reels the owning player smoothly along the taut
 * rubber tether with chasm-clearing lift, and continuously refreshes elastic fall-damage cushioning
 * via {@link TacticalGearEventsV3}.
 */
public final class ElastomerGrappleHookEntity extends ThrowableItemProjectile {

    private static final String TAG_LATCHED = "Latched";
    private static final String TAG_LATCHED_TICKS = "LatchedTicks";

    private static final EntityDataAccessor<Boolean> DATA_LATCHED =
            SynchedEntityData.defineId(ElastomerGrappleHookEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Integer> DATA_OWNER_ENTITY_ID =
            SynchedEntityData.defineId(ElastomerGrappleHookEntity.class, EntityDataSerializers.INT);

    private static final DustParticleOptions TETHER_BLACK =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 0.85F);
    private static final DustParticleOptions TETHER_CYAN =
            new DustParticleOptions(0x38E6F2, 0.85F);

    private int latchedTicks;

    public ElastomerGrappleHookEntity(
            EntityType<? extends ElastomerGrappleHookEntity> entityType,
            Level level
    ) {
        super(entityType, level);
    }

    public ElastomerGrappleHookEntity(Level level, LivingEntity owner) {
        super(
                ModTacticalGearV3.ELASTOMER_GRAPPLE_HOOK_ENTITY.get(),
                owner,
                level,
                new ItemStack(ModTacticalGearV3.ELASTOMER_GRAPPLING_HOOK.get())
        );
        this.entityData.set(DATA_OWNER_ENTITY_ID, owner.getId());
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_LATCHED, false);
        builder.define(DATA_OWNER_ENTITY_ID, -1);
    }

    @Override
    protected Item getDefaultItem() {
        return ModTacticalGearV3.ELASTOMER_GRAPPLING_HOOK.get();
    }

    @Override
    protected double getDefaultGravity() {
        return isLatched() ? 0.0 : TacticalGearMath.GRAPPLE_GRAVITY;
    }

    public boolean isLatched() {
        return this.entityData.get(DATA_LATCHED);
    }

    public int getOwnerEntityId() {
        return this.entityData.get(DATA_OWNER_ENTITY_ID);
    }

    @Override
    protected boolean canHitEntity(Entity candidate) {
        if (candidate == this.getOwner() || candidate instanceof ElastomerGrappleHookEntity) {
            return false;
        }
        return super.canHitEntity(candidate);
    }

    @Override
    public void tick() {
        Entity owner = this.getOwner();

        if (!this.level().isClientSide()) {
            if (!(owner instanceof Player player)
                    || !player.isAlive()
                    || player.isRemoved()
                    || player.level() != this.level()) {
                discardAndUnregister(owner);
                return;
            }
            if (this.entityData.get(DATA_OWNER_ENTITY_ID) != player.getId()) {
                this.entityData.set(DATA_OWNER_ENTITY_ID, player.getId());
            }

            double dist = player.position().distanceTo(this.position());
            if (!isLatched()) {
                if (this.tickCount > TacticalGearMath.GRAPPLE_MAX_FLIGHT_TICKS
                        || dist > TacticalGearMath.GRAPPLE_MAX_RANGE) {
                    discardAndUnregister(player);
                    return;
                }
            } else {
                this.setDeltaMovement(Vec3.ZERO);
                latchedTicks++;
                // Sneak releases tether cleanly mid-swing with fall cushioning preserved
                if (player.isShiftKeyDown()
                        || latchedTicks > TacticalGearMath.GRAPPLE_MAX_LATCHED_TICKS
                        || dist > TacticalGearMath.GRAPPLE_BREAK_DISTANCE) {
                    releaseWithVault(player, true);
                    return;
                }

                // Arrival near anchor -> smooth ledge vault & detach
                if (dist <= TacticalGearMath.GRAPPLE_ARRIVAL_RELEASE_DISTANCE) {
                    releaseWithVault(player, true);
                    return;
                }

                // Reel player smoothly along the elastic rubber tether
                Vec3 curVel = player.getDeltaMovement();
                TacticalGearMath.Vec3d pull = TacticalGearMath.computeGrapplePullVelocity(
                        player.getX(),
                        player.getY() + player.getBbHeight() * 0.45,
                        player.getZ(),
                        this.getX(),
                        this.getY(),
                        this.getZ(),
                        curVel.x,
                        curVel.y,
                        curVel.z
                );
                player.setDeltaMovement(pull.x(), pull.y(), pull.z());
                player.resetFallDistance();
                player.needsSync = true;
                if (player instanceof ServerPlayer serverPlayer) {
                    serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
                }
                TacticalGearEventsV3.grantGrappleCushion(player);

                if (latchedTicks % 3 == 0 && this.level() instanceof ServerLevel serverLevel) {
                    serverLevel.sendParticles(
                            TETHER_CYAN,
                            player.getX(),
                            player.getY() + 0.35,
                            player.getZ(),
                            1,
                            0.18,
                            0.12,
                            0.18,
                            0.01
                    );
                }
                return;
            }
        } else {
            if (isLatched()) {
                this.setDeltaMovement(Vec3.ZERO);
                return;
            }
            if ((this.tickCount & 1) == 0) {
                this.level().addParticle(
                        (this.tickCount & 2) == 0 ? TETHER_BLACK : TETHER_CYAN,
                        this.getX(),
                        this.getY(),
                        this.getZ(),
                        0.0,
                        0.0,
                        0.0
                );
            }
        }

        super.tick();
    }

    @Override
    protected void onHitBlock(BlockHitResult result) {
        if (isLatched()) {
            return;
        }
        Vec3 hitPos = result.getLocation();
        this.setPos(hitPos.x, hitPos.y, hitPos.z);
        this.setDeltaMovement(Vec3.ZERO);
        this.noPhysics = true;
        this.entityData.set(DATA_LATCHED, true);
        this.latchedTicks = 0;

        if (this.level() instanceof ServerLevel serverLevel) {
            serverLevel.playSound(
                    null,
                    hitPos.x,
                    hitPos.y,
                    hitPos.z,
                    ModSoundsV2.ROPE_STAKE_PLANT.get(),
                    SoundSource.PLAYERS,
                    0.72F,
                    1.08F + serverLevel.getRandom().nextFloat() * 0.14F
            );
            serverLevel.sendParticles(ParticleTypes.CRIT, hitPos.x, hitPos.y, hitPos.z, 6, 0.14, 0.14, 0.14, 0.08);
            serverLevel.sendParticles(TETHER_CYAN, hitPos.x, hitPos.y, hitPos.z, 6, 0.16, 0.16, 0.16, 0.03);
            if (this.getOwner() instanceof Player player) {
                TacticalGearEventsV3.grantGrappleCushion(player);
            }
        }
    }

    @Override
    protected void onHitEntity(EntityHitResult result) {
        if (isLatched()) {
            return;
        }
        Entity hit = result.getEntity();
        Entity owner = this.getOwner();
        if (hit instanceof LivingEntity target && owner instanceof Player player && isValidZipTarget(player, target)) {
            Vec3 anchor = target.position().add(0.0, target.getBbHeight() * 0.65, 0.0);
            this.setPos(anchor.x, anchor.y, anchor.z);
            this.setDeltaMovement(Vec3.ZERO);
            this.noPhysics = true;
            this.entityData.set(DATA_LATCHED, true);
            this.latchedTicks = 0;
            if (this.level() instanceof ServerLevel serverLevel) {
                serverLevel.playSound(
                        null,
                        anchor.x,
                        anchor.y,
                        anchor.z,
                        ModSoundsV2.ROPE_STAKE_PLANT.get(),
                        SoundSource.PLAYERS,
                        0.68F,
                        1.18F
                );
                serverLevel.sendParticles(TETHER_CYAN, anchor.x, anchor.y, anchor.z, 8, 0.22, 0.22, 0.22, 0.04);
                TacticalGearEventsV3.grantGrappleCushion(player);
            }
        } else if (!this.level().isClientSide()) {
            discardAndUnregister(owner);
        }
    }

    /**
     * Releases an active grapple hook, optionally applying a controlled vault boost and refreshing
     * elastic fall-damage cushioning.
     */
    public void releaseWithVault(Player owner, boolean applyVaultBoost) {
        if (this.level() instanceof ServerLevel serverLevel && owner != null) {
            TacticalGearEventsV3.grantGrappleCushion(owner);
            if (applyVaultBoost && isLatched()) {
                Vec3 vel = owner.getDeltaMovement();
                TacticalGearMath.Vec3d boost = TacticalGearMath.computeGrappleVaultBoost(vel.x, vel.y, vel.z);
                owner.setDeltaMovement(boost.x(), boost.y(), boost.z());
                owner.resetFallDistance();
                owner.needsSync = true;
                if (owner instanceof ServerPlayer serverPlayer) {
                    serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
                }
            }
            serverLevel.playSound(
                    null,
                    owner.getX(),
                    owner.getY(),
                    owner.getZ(),
                    ModSoundsV2.ROPE_SNAP.get(),
                    SoundSource.PLAYERS,
                    0.62F,
                    1.15F
            );
        }
        discardAndUnregister(owner);
    }

    private void discardAndUnregister(Entity owner) {
        if (owner instanceof Player player) {
            TacticalGearEventsV3.clearActiveHookIfMatches(player.getUUID(), this.getId());
        }
        this.discard();
    }

    private static boolean isValidZipTarget(Player player, LivingEntity candidate) {
        if (candidate == player || !candidate.isAlive()) {
            return false;
        }
        if (candidate.isAlliedTo(player)) {
            return false;
        }
        if (candidate instanceof TamableAnimal pet && pet.isOwnedBy(player)) {
            return false;
        }
        if (candidate instanceof Player other) {
            return !other.isCreative() && !other.isSpectator() && player.canHarmPlayer(other);
        }
        return true;
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putBoolean(TAG_LATCHED, isLatched());
        output.putInt(TAG_LATCHED_TICKS, latchedTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        boolean latched = input.getBooleanOr(TAG_LATCHED, false);
        this.entityData.set(DATA_LATCHED, latched);
        this.noPhysics = latched;
        this.latchedTicks = Math.max(0, input.getIntOr(TAG_LATCHED_TICKS, 0));
    }
}
