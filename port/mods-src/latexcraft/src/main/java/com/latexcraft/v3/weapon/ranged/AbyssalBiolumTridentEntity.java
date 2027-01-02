package com.latexcraft.v3.weapon.ranged;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.List;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.damagesource.DamageSource;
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
import net.minecraft.world.phys.Vec3;

/**
 * Thrown glowing deep-sea Abyssal Bioluminescent Trident projectile
 * ({@code latexcraft:v3_wpn_ranged_abyssal_trident}).
 *
 * <p>Cuts through oceans and liquid latex with near-zero water drag, unleashes a glowing
 * bioluminescent lightning burst arcing to up to {@value RangedWeaponsV3Math#TRIDENT_LIGHTNING_MAX_TARGETS}
 * nearby hostiles on impact (applying Glowing, Slowness II, and Black Goo Coating), and then
 * streaks back toward its wielder in a luminous recall arc.
 */
public class AbyssalBiolumTridentEntity extends ThrowableItemProjectile {

    private static final EntityDataAccessor<Boolean> DATA_RETURNING =
            SynchedEntityData.defineId(AbyssalBiolumTridentEntity.class, EntityDataSerializers.BOOLEAN);

    private static final DustParticleOptions BIOLUM_CYAN_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.TRIDENT_COLOR_CYAN_RGB, 1.15F);
    private static final DustParticleOptions BIOLUM_VIOLET_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.TRIDENT_COLOR_VIOLET_RGB, 1.05F);
    private static final DustParticleOptions LIGHTNING_SPARK_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.TRIDENT_COLOR_SPARK_RGB, 1.00F);

    private boolean burstTriggered = false;
    private int recallTicks = 0;

    public AbyssalBiolumTridentEntity(
            EntityType<? extends AbyssalBiolumTridentEntity> entityType,
            Level level
    ) {
        super(entityType, level);
    }

    public AbyssalBiolumTridentEntity(Level level, LivingEntity owner, ItemStack stack) {
        super(ModRangedWeaponsV3.ABYSSAL_TRIDENT_PROJECTILE.get(), owner, level, stack);
    }

    public AbyssalBiolumTridentEntity(Level level, double x, double y, double z, ItemStack stack) {
        super(ModRangedWeaponsV3.ABYSSAL_TRIDENT_PROJECTILE.get(), x, y, z, level, stack);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_RETURNING, false);
    }

    public boolean isReturning() {
        return this.entityData.get(DATA_RETURNING);
    }

    @Override
    protected Item getDefaultItem() {
        return ModRangedWeaponsV3.ABYSSAL_BIOLUM_TRIDENT.get();
    }

    @Override
    protected double getDefaultGravity() {
        return isReturning() ? 0.0 : RangedWeaponsV3Math.TRIDENT_GRAVITY;
    }

    @Override
    protected boolean canHitEntity(Entity candidate) {
        if (isReturning()) {
            return false;
        }
        return super.canHitEntity(candidate);
    }

    @Override
    public void tick() {
        if (isReturning()) {
            tickRecallArc();
            return;
        }

        boolean wasInWater = this.isInWater();
        super.tick();

        if (this.tickCount > RangedWeaponsV3Math.TRIDENT_MAX_FLIGHT_TICKS) {
            if (!this.level().isClientSide()) {
                beginRecall();
            }
            return;
        }

        // Preserve velocity cleanly underwater and inside LatexCraft liquids
        if (wasInWater || this.isInWater() || RangedWeaponsV3Support.isInLatexFluid(this.level(), this)) {
            Vec3 vel = this.getDeltaMovement();
            double speed = vel.length();
            if (speed > 0.05 && speed < RangedWeaponsV3Math.TRIDENT_THROW_SPEED) {
                double comp = RangedWeaponsV3Math.TRIDENT_WATER_DRAG_COMPENSATION;
                this.setDeltaMovement(vel.x * comp, vel.y * comp, vel.z * comp);
            }
        }

        if (this.level().isClientSide()) {
            this.level().addParticle(
                    (this.tickCount & 1) == 0 ? BIOLUM_CYAN_DUST : BIOLUM_VIOLET_DUST,
                    this.getX(), this.getY() + 0.1, this.getZ(),
                    0.0, 0.0, 0.0
            );
            if (this.isInWater() && (this.tickCount & 1) == 0) {
                this.level().addParticle(
                        ParticleTypes.BUBBLE,
                        this.getX(), this.getY() + 0.1, this.getZ(),
                        0.0, 0.02, 0.0
                );
            }
        }
    }

    private void tickRecallArc() {
        this.recallTicks++;
        Entity owner = this.getOwner();
        if (owner == null || !owner.isAlive() || owner.level() != this.level()
                || this.recallTicks > RangedWeaponsV3Math.TRIDENT_RECALL_TICKS) {
            if (!this.level().isClientSide()) {
                this.discard();
            }
            return;
        }

        double tx = owner.getX();
        double ty = owner.getEyeY() - 0.35;
        double tz = owner.getZ();
        double dx = tx - this.getX();
        double dy = ty - this.getY();
        double dz = tz - this.getZ();
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);

        if (dist < 1.35) {
            if (!this.level().isClientSide()) {
                this.discard();
            }
            return;
        }

        double step = Math.min(dist, 2.2);
        double vx = (dx / dist) * step;
        double vy = (dy / dist) * step;
        double vz = (dz / dist) * step;
        this.setDeltaMovement(vx, vy, vz);
        this.setPos(this.getX() + vx, this.getY() + vy, this.getZ() + vz);

        if (this.level().isClientSide()) {
            this.level().addParticle(
                    BIOLUM_CYAN_DUST,
                    this.getX(), this.getY(), this.getZ(),
                    0.0, 0.0, 0.0
            );
        }
    }

    @Override
    protected void onHitEntity(EntityHitResult result) {
        if (isReturning()) {
            return;
        }
        super.onHitEntity(result);
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        Entity target = result.getEntity();
        Entity owner = this.getOwner();
        boolean wet = this.isInWaterOrRain()
                || RangedWeaponsV3Support.isWetOrAquatic(serverLevel, target)
                || RangedWeaponsV3Support.isInLatexFluid(serverLevel, this);

        float directDmg = RangedWeaponsV3Math.computeTridentImpactDamage(wet);
        if (target.hurtServer(serverLevel, serverLevel.damageSources().thrown(this, owner), directDmg)
                && target instanceof LivingEntity living && living.isAlive()) {
            living.addEffect(new MobEffectInstance(MobEffects.GLOWING, RangedWeaponsV3Math.TRIDENT_GLOWING_TICKS, 0), owner);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, RangedWeaponsV3Math.TRIDENT_SLOWNESS_TICKS, 1), owner);
            ModEffectsV2.applyBlackGooCoating(living, RangedWeaponsV3Math.TRIDENT_GOO_TICKS, 0);
        }

        Vec3 loc = result.getLocation();
        triggerBiolumLightningBurst(serverLevel, loc.x, loc.y, loc.z, target, wet);
        beginRecall();
    }

    @Override
    protected void onHitBlock(BlockHitResult result) {
        if (isReturning()) {
            return;
        }
        super.onHitBlock(result);
        if (this.level() instanceof ServerLevel serverLevel) {
            Vec3 loc = result.getLocation();
            boolean wet = this.isInWaterOrRain() || RangedWeaponsV3Support.isInLatexFluid(serverLevel, this);
            triggerBiolumLightningBurst(serverLevel, loc.x, loc.y + 0.2, loc.z, null, wet);
            beginRecall();
        }
    }

    private void beginRecall() {
        this.entityData.set(DATA_RETURNING, true);
        this.noPhysics = true;
        this.recallTicks = 0;
    }

    private void triggerBiolumLightningBurst(
            ServerLevel level,
            double cx,
            double cy,
            double cz,
            Entity directTarget,
            boolean wet
    ) {
        if (this.burstTriggered) {
            return;
        }
        this.burstTriggered = true;

        Entity owner = this.getOwner();
        double r = RangedWeaponsV3Math.TRIDENT_LIGHTNING_RADIUS;
        AABB search = new AABB(cx - r, cy - r, cz - r, cx + r, cy + r, cz + r);

        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                search,
                living -> living != directTarget && RangedWeaponsV3Support.isValidHostileAoETarget(owner, living)
        );

        DamageSource lightningDamage = level.damageSources().indirectMagic(this, owner);
        int struck = 0;
        for (int i = 0; i < candidates.size() && struck < RangedWeaponsV3Math.TRIDENT_LIGHTNING_MAX_TARGETS; i++) {
            LivingEntity victim = candidates.get(i);
            double dx = victim.getX() - cx;
            double dy = (victim.getY() + victim.getBbHeight() * 0.5) - cy;
            double dz = victim.getZ() - cz;
            double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
            boolean targetWet = wet || RangedWeaponsV3Support.isWetOrAquatic(level, victim);
            float dmg = RangedWeaponsV3Math.computeLightningBurstDamage(dist, targetWet);
            if (dmg <= 0.0F) {
                continue;
            }
            if (victim.hurtServer(level, lightningDamage, dmg)) {
                victim.addEffect(new MobEffectInstance(MobEffects.GLOWING, RangedWeaponsV3Math.TRIDENT_GLOWING_TICKS, 0), owner);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, RangedWeaponsV3Math.TRIDENT_SLOWNESS_TICKS, 1), owner);
                ModEffectsV2.applyBlackGooCoating(victim, RangedWeaponsV3Math.TRIDENT_GOO_TICKS, 0);

                // Arcing bioluminescent lightning bolt visual from impact core to each chained target
                double ty = victim.getY() + victim.getBbHeight() * 0.55;
                RangedWeaponsV3Support.spawnParticleLine(
                        level, LIGHTNING_SPARK_DUST,
                        cx, cy + 0.25, cz,
                        victim.getX(), ty, victim.getZ(),
                        9, 0.12
                );
                level.sendParticles(ParticleTypes.ELECTRIC_SPARK, victim.getX(), ty, victim.getZ(), 8, 0.24, 0.24, 0.24, 0.12);
                struck++;
            }
        }

        // Vertical luminous lightning pillar + cyan-violet bioluminescent shockwave ring (zero fire grief)
        RangedWeaponsV3Support.spawnParticleLine(
                level, LIGHTNING_SPARK_DUST,
                cx, cy, cz,
                cx, cy + 6.5, cz,
                14, 0.14
        );
        level.sendParticles(BIOLUM_CYAN_DUST, cx, cy + 0.3, cz, 22, 1.35, 0.55, 1.35, 0.08);
        level.sendParticles(BIOLUM_VIOLET_DUST, cx, cy + 0.4, cz, 14, 1.15, 0.50, 1.15, 0.06);
        level.sendParticles(ParticleTypes.ELECTRIC_SPARK, cx, cy + 0.5, cz, 18, 0.90, 0.65, 0.90, 0.14);

        level.playSound(
                null,
                cx, cy, cz,
                ModSoundsV2.V3_ARC_LANCE_BEAM.get(),
                SoundSource.PLAYERS,
                0.84F,
                1.22F + level.getRandom().nextFloat() * 0.12F
        );
        level.playSound(
                null,
                cx, cy, cz,
                ModSounds.BATON_SHOCK.get(),
                SoundSource.PLAYERS,
                0.76F,
                0.95F + level.getRandom().nextFloat() * 0.14F
        );
    }
}
