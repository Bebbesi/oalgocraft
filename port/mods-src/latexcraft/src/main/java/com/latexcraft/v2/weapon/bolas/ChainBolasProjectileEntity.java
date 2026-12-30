package com.latexcraft.v2.weapon.bolas;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.List;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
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
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.common.Tags;

/**
 * Thrown spinning Chain Bolas projectile ({@code latexcraft:chain_bolas_projectile}).
 *
 * <p>On entity hit: deals {@code 5.0F} damage, plays {@link ModSoundsV2#BOLAS_CAGE_SLAM}, applies
 * {@link ModEffectsV2#RUBBER_CAGED} for {@code 5s} ({@code 100} ticks), and spawns (or refreshes)
 * a {@link RubberCageEntity} scaled to the target's bounding box dimensions.
 */
public class ChainBolasProjectileEntity extends ThrowableItemProjectile {

    private static final DustParticleOptions RUBBER_SLAM_PARTICLE =
            new DustParticleOptions(0x2A1838, 1.15f);

    public ChainBolasProjectileEntity(
            EntityType<? extends ChainBolasProjectileEntity> entityType,
            Level level
    ) {
        super(entityType, level);
    }

    public ChainBolasProjectileEntity(Level level, LivingEntity owner, ItemStack stack) {
        super(ModBolasWeaponV2.CHAIN_BOLAS_PROJECTILE.get(), owner, level, stack);
    }

    public ChainBolasProjectileEntity(
            Level level,
            double x,
            double y,
            double z,
            ItemStack stack
    ) {
        super(ModBolasWeaponV2.CHAIN_BOLAS_PROJECTILE.get(), x, y, z, level, stack);
    }

    @Override
    protected Item getDefaultItem() {
        return ModBolasWeaponV2.CHAIN_BOLAS.get();
    }

    @Override
    protected double getDefaultGravity() {
        return BolasCageMath.BOLAS_GRAVITY;
    }

    /** Spin rotation in radians for {@code ChainBolasRenderer}. */
    public float getSpinAngleRad(float partialTick) {
        return BolasCageMath.computeSpinAngleRad(this.tickCount + partialTick);
    }

    @Override
    public void tick() {
        super.tick();
        if (this.tickCount > BolasCageMath.BOLAS_MAX_FLIGHT_TICKS) {
            if (!this.level().isClientSide()) {
                this.discard();
            }
            return;
        }
        if (this.level().isClientSide() && (this.tickCount & 1) == 0) {
            this.level().addParticle(
                    RUBBER_SLAM_PARTICLE,
                    this.getX(),
                    this.getY() + 0.1,
                    this.getZ(),
                    0.0,
                    0.0,
                    0.0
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

        // Allow hitting an existing RubberCageEntity to damage it directly
        if (target instanceof RubberCageEntity cage) {
            cage.hurtServer(
                    serverLevel,
                    serverLevel.damageSources().thrown(this, owner),
                    BolasCageMath.BOLAS_IMPACT_DAMAGE
            );
            return;
        }

        boolean hurt = target.hurtServer(
                serverLevel,
                serverLevel.damageSources().thrown(this, owner),
                BolasCageMath.BOLAS_IMPACT_DAMAGE
        );
        if (!hurt) {
            return;
        }

        if (target instanceof LivingEntity living && living.isAlive()) {
            if (BuiltInRegistries.ENTITY_TYPE.wrapAsHolder(living.getType()).is(Tags.EntityTypes.BOSSES)) {
                // Bosses (#c:bosses) resist full cage lockdown, receiving brief diminished Slowness instead
                living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 40, 1), owner);
            } else {
                if (living.isPassenger()) {
                    living.stopRiding();
                }
                int durationTicks = BolasCageMath.DEFAULT_CAGE_DURATION_TICKS;
                ModEffectsV2.applyRubberCaged(living, durationTicks, 0);

                // Halt horizontal/upward momentum immediately on slam
                Vec3 vel = living.getDeltaMovement();
                living.setDeltaMovement(0.0, Math.min(0.0, vel.y), 0.0);
                living.needsSync = true;

                spawnOrRefreshRubberCage(serverLevel, living, durationTicks);
            }

            serverLevel.playSound(
                    null,
                    living.getX(),
                    living.getY() + living.getBbHeight() * 0.5,
                    living.getZ(),
                    ModSoundsV2.BOLAS_CAGE_SLAM.get(),
                    SoundSource.PLAYERS,
                    1.1f,
                    0.92f + serverLevel.getRandom().nextFloat() * 0.14f
            );

            serverLevel.sendParticles(
                    RUBBER_SLAM_PARTICLE,
                    living.getX(),
                    living.getY() + living.getBbHeight() * 0.5,
                    living.getZ(),
                    22,
                    living.getBbWidth() * 0.55,
                    living.getBbHeight() * 0.45,
                    living.getBbWidth() * 0.55,
                    0.06
            );
            serverLevel.sendParticles(
                    ParticleTypes.SQUID_INK,
                    living.getX(),
                    living.getY() + living.getBbHeight() * 0.4,
                    living.getZ(),
                    10,
                    living.getBbWidth() * 0.45,
                    living.getBbHeight() * 0.35,
                    living.getBbWidth() * 0.45,
                    0.04
            );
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
                    ModSoundsV2.BOLAS_CAGE_SLAM.get(),
                    SoundSource.NEUTRAL,
                    0.65f,
                    1.28f + serverLevel.getRandom().nextFloat() * 0.15f
            );
            serverLevel.sendParticles(
                    RUBBER_SLAM_PARTICLE,
                    loc.x,
                    loc.y + 0.08,
                    loc.z,
                    10,
                    0.22,
                    0.18,
                    0.22,
                    0.05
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

    private static void spawnOrRefreshRubberCage(
            ServerLevel level,
            LivingEntity target,
            int durationTicks
    ) {
        AABB searchBox = target.getBoundingBox().inflate(2.5);
        List<RubberCageEntity> existing = level.getEntitiesOfClass(
                RubberCageEntity.class,
                searchBox,
                cage -> cage.isAlive() && target.getUUID().equals(cage.getTrappedEntityUuid())
        );

        if (!existing.isEmpty()) {
            RubberCageEntity primary = existing.get(0);
            primary.refreshTrap(target, durationTicks);
            for (int i = 1; i < existing.size(); i++) {
                existing.get(i).discard();
            }
            return;
        }

        RubberCageEntity cage = new RubberCageEntity(level, target, durationTicks);
        level.addFreshEntity(cage);
    }
}
