package com.latexcraft.v3.boss.kraken;

import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.List;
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
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Bioluminescent Phosphor Orb projectile ({@code latexcraft:v3_kraken_phosphor_orb}) launched by
 * the Abyssal Bioluminescent Kraken-Empress during Phase 2 Phosphor Orb Barrage and Phase 3
 * Radiant Deep-Trench Tempest.
 *
 * <p>Cuts effortlessly through water, liquid latex, liquid goo, and air with zero water-drag stall,
 * gently steers toward nearby targets, explodes in a cyan-violet bioluminescent burst on impact,
 * and coats struck targets in visible glowing bioluminescent goo.
 */
public final class KrakenPhosphorOrbEntity extends ThrowableItemProjectile {

    private static final String TAG_POWER = "KrakenOrbPower";

    private static final DustParticleOptions CYAN_PHOSPHOR_DUST =
            new DustParticleOptions(0x26F6FF, 1.15F);
    private static final DustParticleOptions VIOLET_PHOSPHOR_DUST =
            new DustParticleOptions(0xC258FF, 1.05F);

    private static final EntityDataAccessor<Float> DATA_POWER =
            SynchedEntityData.defineId(KrakenPhosphorOrbEntity.class, EntityDataSerializers.FLOAT);

    private double targetX;
    private double targetY;
    private double targetZ;
    private boolean hasHomingTarget;

    public KrakenPhosphorOrbEntity(EntityType<? extends KrakenPhosphorOrbEntity> entityType, Level level) {
        super(entityType, level);
    }

    public KrakenPhosphorOrbEntity(Level level, LivingEntity owner, float powerScale) {
        super(ModKrakenBossV3.KRAKEN_PHOSPHOR_ORB.get(), owner, level, new ItemStack(ModKrakenBossV3.KRAKEN_ABYSSAL_PEARL.get()));
        setPowerScale(powerScale);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_POWER, 1.0F);
    }

    public float getPowerScale() {
        return Math.clamp(this.entityData.get(DATA_POWER), 0.5F, 2.0F);
    }

    public void setPowerScale(float power) {
        this.entityData.set(DATA_POWER, Math.clamp(Float.isFinite(power) ? power : 1.0F, 0.5F, 2.0F));
    }

    /** Records an optional soft-homing aim point so underwater volleys curve dramatically. */
    public void setSoftHomingTarget(double tx, double ty, double tz) {
        this.targetX = tx;
        this.targetY = ty;
        this.targetZ = tz;
        this.hasHomingTarget = true;
    }

    public float getPulsePhase(float partialTick) {
        return (this.tickCount + partialTick) * 0.42F;
    }

    @Override
    protected Item getDefaultItem() {
        return ModKrakenBossV3.KRAKEN_ABYSSAL_PEARL.get();
    }

    @Override
    protected double getDefaultGravity() {
        return 0.004;
    }

    @Override
    public void tick() {
        Vec3 preMotion = this.getDeltaMovement();
        super.tick();
        if (this.tickCount > KrakenEmpressMath.ORB_MAX_FLIGHT_TICKS) {
            if (!this.level().isClientSide()) {
                this.discard();
            }
            return;
        }

        // Preserve smooth hydro-dynamic velocity inside water/liquid latex (no vanilla 0.8x stall)
        if (this.isInWater() || !this.level().getFluidState(this.blockPosition()).isEmpty()) {
            double speed = preMotion.length();
            if (speed > 0.15) {
                Vec3 cur = this.getDeltaMovement();
                double curLen = cur.length();
                if (curLen > 1.0E-4 && curLen < speed * 0.96) {
                    double restore = (speed * 0.985) / curLen;
                    this.setDeltaMovement(cur.x * restore, cur.y * restore, cur.z * restore);
                }
            }
        }

        // Gentle predictive homing during early flight
        if (!this.level().isClientSide() && this.hasHomingTarget && this.tickCount <= 36) {
            double dx = this.targetX - this.getX();
            double dy = this.targetY - this.getY();
            double dz = this.targetZ - this.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;
            if (distSq > 1.5 && distSq < 40.0 * 40.0) {
                double inv = 1.0 / Math.sqrt(distSq);
                Vec3 vel = this.getDeltaMovement();
                double speed = Math.max(0.75, vel.length());
                double steer = 0.065;
                double nx = vel.x + (dx * inv * speed - vel.x) * steer;
                double ny = vel.y + (dy * inv * speed - vel.y) * steer;
                double nz = vel.z + (dz * inv * speed - vel.z) * steer;
                this.setDeltaMovement(nx, ny, nz);
            }
        }

        if (this.level().isClientSide() && (this.tickCount & 1) == 0) {
            DustParticleOptions dust = (this.tickCount & 2) == 0 ? CYAN_PHOSPHOR_DUST : VIOLET_PHOSPHOR_DUST;
            this.level().addParticle(dust, this.getX(), this.getY(), this.getZ(), 0.0, 0.01, 0.0);
        }
    }

    @Override
    protected boolean canHitEntity(Entity entity) {
        if (entity instanceof AbyssalKrakenEmpressEntity || entity instanceof KrakenPhosphorOrbEntity) {
            return false;
        }
        return super.canHitEntity(entity);
    }

    @Override
    protected void onHitEntity(EntityHitResult result) {
        super.onHitEntity(result);
        if (this.level() instanceof ServerLevel serverLevel) {
            detonatePhosphorBurst(serverLevel, result.getLocation(), result.getEntity());
        }
    }

    @Override
    protected void onHitBlock(BlockHitResult result) {
        super.onHitBlock(result);
        if (this.level() instanceof ServerLevel serverLevel) {
            detonatePhosphorBurst(serverLevel, result.getLocation(), null);
        }
    }

    @Override
    protected void onHit(HitResult result) {
        super.onHit(result);
        if (!this.level().isClientSide()) {
            this.discard();
        }
    }

    private void detonatePhosphorBurst(ServerLevel serverLevel, Vec3 impactPos, Entity directHit) {
        Entity owner = this.getOwner();
        float power = getPowerScale();
        float directDmg = KrakenEmpressMath.ORB_IMPACT_DAMAGE * power;

        if (directHit != null && directHit != owner && !(directHit instanceof AbyssalKrakenEmpressEntity)) {
            directHit.hurtServer(serverLevel, serverLevel.damageSources().indirectMagic(this, owner), directDmg);
            if (directHit instanceof LivingEntity living && living.isAlive()) {
                applyBiolumPhosphorCoating(living, owner);
            }
        }

        double splashR = KrakenEmpressMath.ORB_SPLASH_RADIUS;
        AABB splashBox = new AABB(
                impactPos.x - splashR, impactPos.y - splashR, impactPos.z - splashR,
                impactPos.x + splashR, impactPos.y + splashR, impactPos.z + splashR
        );
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(
                LivingEntity.class,
                splashBox,
                e -> e.isAlive()
                        && e != owner
                        && e != directHit
                        && !(e instanceof AbyssalKrakenEmpressEntity)
                        && !e.isSpectator()
                        && !(e instanceof Player p && p.isCreative())
        );
        for (LivingEntity victim : victims) {
            double dist = Math.sqrt(victim.distanceToSqr(impactPos));
            if (dist <= splashR) {
                float splashDmg = (float) (directDmg * 0.62 * (1.0 - 0.35 * (dist / splashR)));
                victim.hurtServer(serverLevel, serverLevel.damageSources().indirectMagic(this, owner), splashDmg);
                applyBiolumPhosphorCoating(victim, owner);
            }
        }

        serverLevel.playSound(
                null,
                impactPos.x,
                impactPos.y,
                impactPos.z,
                ModKrakenBossV3.SOUND_ORB.get(),
                SoundSource.HOSTILE,
                0.76F,
                0.92F + serverLevel.getRandom().nextFloat() * 0.24F
        );

        if (serverLevel.hasNearbyAlivePlayer(impactPos.x, impactPos.y, impactPos.z, 64.0)) {
            serverLevel.sendParticles(CYAN_PHOSPHOR_DUST, impactPos.x, impactPos.y, impactPos.z, 6, 0.45, 0.45, 0.45, 0.08);
            serverLevel.sendParticles(VIOLET_PHOSPHOR_DUST, impactPos.x, impactPos.y, impactPos.z, 4, 0.38, 0.38, 0.38, 0.06);
            serverLevel.sendParticles(ParticleTypes.GLOW, impactPos.x, impactPos.y, impactPos.z, 4, 0.35, 0.35, 0.35, 0.05);
        }
    }

    private static void applyBiolumPhosphorCoating(LivingEntity victim, Entity source) {
        // Black goo coating + Glowing triggers V3 GooCoatingVariant.BIOLUMINESCENT visibly on vanilla & FBX models!
        ModEffectsV2.applyBlackGooCoating(victim, 180, 0);
        victim.addEffect(new MobEffectInstance(MobEffects.GLOWING, 180, 0, false, true, true), source);
        victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 60, 0), source);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putFloat(TAG_POWER, getPowerScale());
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        setPowerScale(input.getFloatOr(TAG_POWER, 1.0F));
    }
}
