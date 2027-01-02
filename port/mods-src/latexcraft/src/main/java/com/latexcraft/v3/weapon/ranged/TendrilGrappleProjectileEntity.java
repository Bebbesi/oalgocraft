package com.latexcraft.v3.weapon.ranged;

import com.latexcraft.ModSounds;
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
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.projectile.throwableitemprojectile.ThrowableItemProjectile;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Elastic latex tendril grapple projectile ({@code latexcraft:v3_wpn_ranged_tendril_grapple})
 * fired via Shift+Right-Click from {@link TendrilGrappleWhipItem}.
 *
 * <p>On hitting a solid block or living entity within {@value RangedWeaponsV3Math#GRAPPLE_MAX_RANGE}m,
 * snaps taut and launches the wielding player cleanly toward the anchor point with fall-damage
 * cushioning. Entity impacts also deal whip damage and coat the target in Black Goo.
 */
public class TendrilGrappleProjectileEntity extends ThrowableItemProjectile {

    private static final EntityDataAccessor<Integer> DATA_SHOOTER_ID =
            SynchedEntityData.defineId(TendrilGrappleProjectileEntity.class, EntityDataSerializers.INT);

    private static final DustParticleOptions MAGENTA_TENDRIL_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.WHIP_COLOR_MAGENTA_RGB, 1.05F);
    private static final DustParticleOptions GLOSSY_LATEX_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.WHIP_COLOR_LATEX_RGB, 0.95F);

    public TendrilGrappleProjectileEntity(
            EntityType<? extends TendrilGrappleProjectileEntity> entityType,
            Level level
    ) {
        super(entityType, level);
    }

    public TendrilGrappleProjectileEntity(Level level, LivingEntity owner, ItemStack stack) {
        super(ModRangedWeaponsV3.TENDRIL_GRAPPLE_PROJECTILE.get(), owner, level, stack);
        this.entityData.set(DATA_SHOOTER_ID, owner.getId());
    }

    public TendrilGrappleProjectileEntity(Level level, double x, double y, double z, ItemStack stack) {
        super(ModRangedWeaponsV3.TENDRIL_GRAPPLE_PROJECTILE.get(), x, y, z, level, stack);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_SHOOTER_ID, -1);
    }

    /** Returns synced shooter entity ID so the client renderer draws the stretching elastic cord. */
    public int getShooterEntityId() {
        return this.entityData.get(DATA_SHOOTER_ID);
    }

    @Override
    protected Item getDefaultItem() {
        return ModRangedWeaponsV3.TENDRIL_GRAPPLE_WHIP.get();
    }

    @Override
    protected double getDefaultGravity() {
        return RangedWeaponsV3Math.GRAPPLE_PROJECTILE_GRAVITY;
    }

    @Override
    public void tick() {
        super.tick();
        if (this.tickCount > RangedWeaponsV3Math.GRAPPLE_PROJECTILE_MAX_TICKS) {
            if (!this.level().isClientSide()) {
                this.discard();
            }
            return;
        }
        Entity owner = this.getOwner();
        if (owner != null && owner.distanceToSqr(this) > RangedWeaponsV3Math.GRAPPLE_MAX_RANGE * RangedWeaponsV3Math.GRAPPLE_MAX_RANGE) {
            if (!this.level().isClientSide()) {
                this.discard();
            }
            return;
        }
        if (this.level().isClientSide() && (this.tickCount & 1) == 0) {
            this.level().addParticle(
                    MAGENTA_TENDRIL_DUST,
                    this.getX(), this.getY(), this.getZ(),
                    0.0, 0.0, 0.0
            );
        }
    }

    @Override
    protected void onHitEntity(EntityHitResult result) {
        super.onHitEntity(result);
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        Entity hit = result.getEntity();
        Entity owner = this.getOwner();
        if (hit == owner) {
            return;
        }

        if (hit instanceof LivingEntity target && target.isAlive()) {
            target.hurtServer(
                    serverLevel,
                    serverLevel.damageSources().thrown(this, owner),
                    RangedWeaponsV3Math.GRAPPLE_MOB_IMPACT_DAMAGE
            );
            ModEffectsV2.applyBlackGooCoating(target, RangedWeaponsV3Math.GRAPPLE_MOB_GOO_TICKS, 0);
            target.addEffect(
                    new MobEffectInstance(MobEffects.SLOWNESS, RangedWeaponsV3Math.WHIP_LASH_SLOWNESS_TICKS, 1, false, true, true),
                    owner
            );
        }

        Vec3 anchor = result.getLocation();
        pullOwnerTowardAnchor(serverLevel, owner, anchor.x, anchor.y, anchor.z);
    }

    @Override
    protected void onHitBlock(BlockHitResult result) {
        super.onHitBlock(result);
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        Vec3 anchor = result.getLocation();
        pullOwnerTowardAnchor(serverLevel, this.getOwner(), anchor.x, anchor.y, anchor.z);
    }

    @Override
    protected void onHit(HitResult result) {
        super.onHit(result);
        if (!this.level().isClientSide()) {
            this.discard();
        }
    }

    private void pullOwnerTowardAnchor(ServerLevel level, Entity owner, double ax, double ay, double az) {
        if (!(owner instanceof Player player) || !player.isAlive() || player.level() != level) {
            return;
        }
        double dx = ax - player.getX();
        double dy = ay - (player.getY() + 0.5);
        double dz = az - player.getZ();

        double vx = RangedWeaponsV3Math.computePlayerGrappleVelocityX(dx, dy, dz);
        double vy = RangedWeaponsV3Math.computePlayerGrappleVelocityY(dx, dy, dz);
        double vz = RangedWeaponsV3Math.computePlayerGrappleVelocityZ(dx, dy, dz);

        player.resetFallDistance();
        player.addEffect(new MobEffectInstance(
                MobEffects.SLOW_FALLING,
                RangedWeaponsV3Math.GRAPPLE_SAFE_FALL_TICKS,
                0,
                false,
                false,
                true
        ));
        RangedWeaponsV3Support.applyAndSyncVelocity(player, vx, vy, vz);

        RangedWeaponsV3Support.spawnParticleLine(
                level,
                MAGENTA_TENDRIL_DUST,
                player.getX(), player.getEyeY() - 0.25, player.getZ(),
                ax, ay, az,
                14,
                0.04
        );
        level.sendParticles(GLOSSY_LATEX_DUST, ax, ay, az, 10, 0.22, 0.22, 0.22, 0.05);
        level.sendParticles(ParticleTypes.WITCH, ax, ay, az, 5, 0.16, 0.16, 0.16, 0.04);

        level.playSound(
                null,
                ax, ay, az,
                ModSoundsV2.ROPE_SNAP.get(),
                SoundSource.PLAYERS,
                0.78F,
                1.22F + level.getRandom().nextFloat() * 0.12F
        );
        level.playSound(
                null,
                player.getX(), player.getY(), player.getZ(),
                ModSounds.RUBBER_BOUNCE.get(),
                SoundSource.PLAYERS,
                0.65F,
                1.18F
        );
    }
}
