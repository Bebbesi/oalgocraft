package com.latexcraft.v3.weapon.ranged;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.projectile.throwableitemprojectile.ThrowableItemProjectile;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.Vec3;

/**
 * High-velocity vulcanized rubber-steel rail harpoon projectile
 * ({@code latexcraft:v3_wpn_ranged_rail_harpoon_projectile}).
 *
 * <p>Slices cleanly through both air and water/liquid latex with minimal aquatic drag, pierces up
 * to {@value RangedWeaponsV3Math#HARPOON_MAX_PIERCE} targets, deals +25% bonus damage against
 * submerged/wet foes, coats targets in Black Goo, and forcefully reels struck enemies back toward
 * the shooter along a taut elastic steel-rubber tether.
 */
public class RailHarpoonProjectileEntity extends ThrowableItemProjectile {

    private static final EntityDataAccessor<Integer> DATA_SHOOTER_ID =
            SynchedEntityData.defineId(RailHarpoonProjectileEntity.class, EntityDataSerializers.INT);

    private static final DustParticleOptions AMBER_RAIL_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.HARPOON_COLOR_AMBER_RGB, 1.05F);
    private static final DustParticleOptions RUBBER_CABLE_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.HARPOON_COLOR_RUBBER_RGB, 0.90F);

    // Fixed primitive pierce table (zero heap allocations)
    private final int[] piercedEntityIds = new int[RangedWeaponsV3Math.HARPOON_MAX_PIERCE];
    private int pierceCount = 0;

    public RailHarpoonProjectileEntity(
            EntityType<? extends RailHarpoonProjectileEntity> entityType,
            Level level
    ) {
        super(entityType, level);
    }

    public RailHarpoonProjectileEntity(Level level, LivingEntity owner, ItemStack stack) {
        super(ModRangedWeaponsV3.RAIL_HARPOON_PROJECTILE.get(), owner, level, stack);
        this.entityData.set(DATA_SHOOTER_ID, owner.getId());
    }

    public RailHarpoonProjectileEntity(Level level, double x, double y, double z, ItemStack stack) {
        super(ModRangedWeaponsV3.RAIL_HARPOON_PROJECTILE.get(), x, y, z, level, stack);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_SHOOTER_ID, -1);
    }

    /** Returns the synced shooter entity ID for client-side live tether rendering. */
    public int getShooterEntityId() {
        return this.entityData.get(DATA_SHOOTER_ID);
    }

    @Override
    protected Item getDefaultItem() {
        return ModRangedWeaponsV3.VULCANIZED_RAIL_HARPOON.get();
    }

    @Override
    protected double getDefaultGravity() {
        return RangedWeaponsV3Math.HARPOON_GRAVITY;
    }

    @Override
    protected boolean canHitEntity(Entity candidate) {
        if (!super.canHitEntity(candidate)) {
            return false;
        }
        int id = candidate.getId();
        for (int i = 0; i < this.pierceCount; i++) {
            if (this.piercedEntityIds[i] == id) {
                return false;
            }
        }
        return true;
    }

    @Override
    public void tick() {
        boolean wasInWater = this.isInWater();
        super.tick();

        if (this.tickCount > RangedWeaponsV3Math.HARPOON_MAX_FLIGHT_TICKS) {
            if (!this.level().isClientSide()) {
                this.discard();
            }
            return;
        }

        // Compensate vanilla 0.8 underwater projectile drag so the rail harpoon blasts through oceans
        if (wasInWater || this.isInWater() || RangedWeaponsV3Support.isInLatexFluid(this.level(), this)) {
            Vec3 vel = this.getDeltaMovement();
            double speed = vel.length();
            if (speed > 0.05 && speed < RangedWeaponsV3Math.HARPOON_SPEED) {
                double comp = RangedWeaponsV3Math.HARPOON_WATER_DRAG_COMPENSATION;
                this.setDeltaMovement(vel.x * comp, vel.y * comp, vel.z * comp);
            }
        }

        if (this.level().isClientSide()) {
            if (this.isInWater()) {
                this.level().addParticle(
                        ParticleTypes.BUBBLE,
                        this.getX(), this.getY(), this.getZ(),
                        0.0, 0.02, 0.0
                );
            } else if ((this.tickCount & 1) == 0) {
                this.level().addParticle(
                        AMBER_RAIL_DUST,
                        this.getX(), this.getY(), this.getZ(),
                        0.0, 0.0, 0.0
                );
            }
        }
    }

    @Override
    protected void onHitEntity(EntityHitResult result) {
        super.onHitEntity(result);
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        Entity target = result.getEntity();
        Entity owner = this.getOwner();
        int currentPierce = this.pierceCount;

        if (currentPierce < this.piercedEntityIds.length) {
            this.piercedEntityIds[currentPierce] = target.getId();
            this.pierceCount = currentPierce + 1;
        }

        boolean aquaticBonus = this.isInWater()
                || RangedWeaponsV3Support.isWetOrAquatic(serverLevel, target)
                || (owner != null && RangedWeaponsV3Support.isSubmergedAquatic(serverLevel, owner));
        float damage = RangedWeaponsV3Math.computeHarpoonDamage(aquaticBonus, currentPierce);

        boolean hurt = target.hurtServer(
                serverLevel,
                serverLevel.damageSources().thrown(this, owner),
                damage
        );

        if (hurt && target instanceof LivingEntity living && living.isAlive()) {
            ModEffectsV2.applyBlackGooCoating(living, RangedWeaponsV3Math.HARPOON_GOO_COATING_TICKS, 0);
            living.addEffect(
                    new MobEffectInstance(
                            MobEffects.SLOWNESS,
                            RangedWeaponsV3Math.HARPOON_SLOWNESS_TICKS,
                            1,
                            false,
                            true,
                            true
                    ),
                    owner
            );

            // Forcefully reel struck enemy back toward the shooter
            if (owner != null && owner.isAlive() && owner.level() == serverLevel) {
                double dx = owner.getX() - living.getX();
                double dy = (owner.getY() + 0.5) - living.getY();
                double dz = owner.getZ() - living.getZ();
                double kbRes = living.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);

                double rx = RangedWeaponsV3Math.computeHarpoonReelVelocityX(dx, dy, dz, kbRes);
                double ry = RangedWeaponsV3Math.computeHarpoonReelVelocityY(dx, dy, dz, kbRes);
                double rz = RangedWeaponsV3Math.computeHarpoonReelVelocityZ(dx, dy, dz, kbRes);

                Vec3 cur = living.getDeltaMovement();
                RangedWeaponsV3Support.applyAndSyncVelocity(
                        living,
                        cur.x * 0.20 + rx,
                        Math.max(cur.y * 0.25, ry),
                        cur.z * 0.20 + rz
                );

                // Taut elastic tether snap visual back to shooter
                RangedWeaponsV3Support.spawnParticleLine(
                        serverLevel,
                        RUBBER_CABLE_DUST,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.5,
                        living.getZ(),
                        owner.getX(),
                        owner.getY() + owner.getBbHeight() * 0.65,
                        owner.getZ(),
                        10,
                        0.03
                );
            }

            double midY = living.getY() + living.getBbHeight() * 0.55;
            serverLevel.sendParticles(AMBER_RAIL_DUST, living.getX(), midY, living.getZ(), 10, 0.24, 0.22, 0.24, 0.05);
            if (aquaticBonus) {
                serverLevel.sendParticles(ParticleTypes.BUBBLE_POP, living.getX(), midY, living.getZ(), 8, 0.28, 0.25, 0.28, 0.06);
            }
            serverLevel.playSound(
                    null,
                    living.getX(),
                    midY,
                    living.getZ(),
                    ModSoundsV2.ROPE_SNAP.get(),
                    SoundSource.PLAYERS,
                    0.82F,
                    1.08F + serverLevel.getRandom().nextFloat() * 0.14F
            );
        }

        // Discard once max pierce count is exhausted; otherwise keep piercing through!
        if (this.pierceCount >= RangedWeaponsV3Math.HARPOON_MAX_PIERCE) {
            this.discard();
        } else {
            // Slight velocity retention after piercing
            Vec3 vel = this.getDeltaMovement();
            this.setDeltaMovement(vel.x * 0.90, vel.y * 0.90, vel.z * 0.90);
        }
    }

    @Override
    protected void onHitBlock(BlockHitResult result) {
        super.onHitBlock(result);
        if (this.level() instanceof ServerLevel serverLevel) {
            Vec3 loc = result.getLocation();
            serverLevel.playSound(
                    null,
                    loc.x,
                    loc.y,
                    loc.z,
                    ModSoundsV2.ROPE_STAKE_PLANT.get(),
                    SoundSource.NEUTRAL,
                    0.72F,
                    1.05F + serverLevel.getRandom().nextFloat() * 0.15F
            );
            serverLevel.sendParticles(AMBER_RAIL_DUST, loc.x, loc.y + 0.05, loc.z, 8, 0.16, 0.12, 0.16, 0.05);
            serverLevel.sendParticles(ParticleTypes.CRIT, loc.x, loc.y + 0.05, loc.z, 6, 0.15, 0.12, 0.15, 0.08);
            this.discard();
        }
    }
}
