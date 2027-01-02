package com.latexcraft.v3.weapon.ranged;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.effect.ModEffectsV2;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.projectile.throwableitemprojectile.ThrowableItemProjectile;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Pressurized chrome-polymer crossbow bolt projectile
 * ({@code latexcraft:v3_wpn_ranged_pressurized_bolt}).
 *
 * <p>Fired in crisp 3-bolt repeating bursts by {@link ChromePolymerCrossbowItem}. Clears short
 * invulnerability frames cleanly between burst hits so all 3 bolts register full impact damage,
 * applying brief Slowness and glossy Black Goo Coating.
 */
public class PressurizedBoltProjectileEntity extends ThrowableItemProjectile {

    private static final DustParticleOptions CYAN_PRESSURE_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.CROSSBOW_COLOR_CYAN_RGB, 0.85F);
    private static final DustParticleOptions CHROME_SPARK_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.CROSSBOW_COLOR_CHROME_RGB, 0.78F);

    public PressurizedBoltProjectileEntity(
            EntityType<? extends PressurizedBoltProjectileEntity> entityType,
            Level level
    ) {
        super(entityType, level);
    }

    public PressurizedBoltProjectileEntity(Level level, LivingEntity owner, ItemStack stack) {
        super(ModRangedWeaponsV3.PRESSURIZED_BOLT_PROJECTILE.get(), owner, level, stack);
    }

    public PressurizedBoltProjectileEntity(Level level, double x, double y, double z, ItemStack stack) {
        super(ModRangedWeaponsV3.PRESSURIZED_BOLT_PROJECTILE.get(), x, y, z, level, stack);
    }

    @Override
    protected Item getDefaultItem() {
        return ModRangedWeaponsV3.CHROME_POLYMER_CROSSBOW.get();
    }

    @Override
    protected double getDefaultGravity() {
        return RangedWeaponsV3Math.CROSSBOW_BOLT_GRAVITY;
    }

    @Override
    public void tick() {
        super.tick();
        if (this.tickCount > RangedWeaponsV3Math.CROSSBOW_BOLT_MAX_FLIGHT_TICKS) {
            if (!this.level().isClientSide()) {
                this.discard();
            }
            return;
        }
        if (this.level().isClientSide() && (this.tickCount & 1) == 0) {
            this.level().addParticle(
                    CYAN_PRESSURE_DUST,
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

        Entity target = result.getEntity();
        Entity owner = this.getOwner();

        // Allow all 3 rapid burst bolts to land cleanly without vanilla i-frames eating bolts #2 & #3
        if (target instanceof LivingEntity living
                && living.getInvulnerableTime() > 0
                && living.getInvulnerableTime() <= 10) {
            living.setInvulnerableTime(0);
        }

        boolean hurt = target.hurtServer(
                serverLevel,
                serverLevel.damageSources().thrown(this, owner),
                RangedWeaponsV3Math.CROSSBOW_BOLT_DAMAGE
        );
        if (hurt && target instanceof LivingEntity living && living.isAlive()) {
            ModEffectsV2.applyBlackGooCoating(living, RangedWeaponsV3Math.CROSSBOW_BOLT_GOO_TICKS, 0);
            living.addEffect(
                    new MobEffectInstance(
                            MobEffects.SLOWNESS,
                            RangedWeaponsV3Math.CROSSBOW_BOLT_SLOWNESS_TICKS,
                            0,
                            false,
                            true,
                            true
                    ),
                    owner
            );

            double midY = living.getY() + living.getBbHeight() * 0.55;
            serverLevel.sendParticles(CYAN_PRESSURE_DUST, living.getX(), midY, living.getZ(), 6, 0.18, 0.18, 0.18, 0.04);
            serverLevel.sendParticles(ParticleTypes.CRIT, living.getX(), midY, living.getZ(), 4, 0.16, 0.16, 0.16, 0.08);
            serverLevel.playSound(
                    null,
                    living.getX(),
                    midY,
                    living.getZ(),
                    ModSounds.BATON_SHOCK.get(),
                    SoundSource.PLAYERS,
                    0.58F,
                    1.38F + serverLevel.getRandom().nextFloat() * 0.14F
            );
        }
    }

    @Override
    protected void onHitBlock(BlockHitResult result) {
        super.onHitBlock(result);
        if (this.level() instanceof ServerLevel serverLevel) {
            Vec3 loc = result.getLocation();
            serverLevel.sendParticles(CHROME_SPARK_DUST, loc.x, loc.y + 0.04, loc.z, 5, 0.10, 0.10, 0.10, 0.04);
            serverLevel.playSound(
                    null,
                    loc.x,
                    loc.y,
                    loc.z,
                    ModSounds.BATON_SHOCK.get(),
                    SoundSource.NEUTRAL,
                    0.42F,
                    1.55F + serverLevel.getRandom().nextFloat() * 0.15F
            );
        }
    }

    @Override
    protected void onHit(HitResult result) {
        super.onHit(result);
        if (!this.level().isClientSide()) {
            this.discard();
        }
    }
}
