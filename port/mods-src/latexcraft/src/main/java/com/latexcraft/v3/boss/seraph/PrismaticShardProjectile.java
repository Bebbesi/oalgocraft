package com.latexcraft.v3.boss.seraph;

import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import net.minecraft.core.particles.DustParticleOptions;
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
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;

/**
 * Zero-gravity crystalline projectile ({@code latexcraft:v3_seraph_shard}) fired in multi-shard
 * fan barrages by the Prismatic Resin Seraph.
 */
public final class PrismaticShardProjectile extends ThrowableItemProjectile {

    public static final int MAX_LIFETIME_TICKS = 70;
    private static final String TAG_HUE = "SeraphShardHue";
    private static final String TAG_DAMAGE = "SeraphShardDamage";

    private static final DustParticleOptions[] PRISM_TRAIL_DUST = {
            new DustParticleOptions(PrismaticSeraphMath.PRISM_VIOLET_RGB, 0.95F),
            new DustParticleOptions(PrismaticSeraphMath.PRISM_CYAN_RGB, 0.95F),
            new DustParticleOptions(PrismaticSeraphMath.PRISM_ROSE_RGB, 0.95F),
            new DustParticleOptions(PrismaticSeraphMath.PRISM_GOLD_RGB, 0.95F)
    };

    private static final EntityDataAccessor<Integer> DATA_HUE_INDEX =
            SynchedEntityData.defineId(PrismaticShardProjectile.class, EntityDataSerializers.INT);

    private float shardDamage = 9.0F;

    public PrismaticShardProjectile(EntityType<? extends PrismaticShardProjectile> entityType, Level level) {
        super(entityType, level);
        this.setNoGravity(true);
    }

    public PrismaticShardProjectile(Level level, LivingEntity owner, double x, double y, double z, int hueIndex, float damage) {
        super(ModPrismaticSeraphBossV3.PRISMATIC_SHARD.get(), x, y, z, level, new ItemStack(Items.AMETHYST_SHARD));
        this.setOwner(owner);
        this.setNoGravity(true);
        setHueIndex(hueIndex);
        this.shardDamage = Math.clamp(Float.isFinite(damage) ? damage : 9.0F, 2.0F, 30.0F);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_HUE_INDEX, 0);
    }

    public int getHueIndex() {
        return Math.floorMod(this.entityData.get(DATA_HUE_INDEX), PRISM_TRAIL_DUST.length);
    }

    public void setHueIndex(int index) {
        int norm = Math.floorMod(index, PRISM_TRAIL_DUST.length);
        if (this.entityData.get(DATA_HUE_INDEX) != norm) {
            this.entityData.set(DATA_HUE_INDEX, norm);
        }
    }

    @Override
    protected Item getDefaultItem() {
        return Items.AMETHYST_SHARD;
    }

    @Override
    protected double getDefaultGravity() {
        return 0.0;
    }

    @Override
    protected boolean canHitEntity(Entity target) {
        if (target == this.getOwner() || target instanceof PrismaticSeraphEntity) {
            return false;
        }
        return super.canHitEntity(target);
    }

    @Override
    public void tick() {
        super.tick();
        if (this.tickCount > MAX_LIFETIME_TICKS) {
            if (!this.level().isClientSide()) {
                this.discard();
            }
            return;
        }
        if (this.level().isClientSide() && (this.tickCount & 1) == 0) {
            this.level().addParticle(
                    PRISM_TRAIL_DUST[getHueIndex()],
                    this.getX(),
                    this.getY(),
                    this.getZ(),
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
        if (target == owner || target instanceof PrismaticSeraphEntity) {
            return;
        }
        if (target instanceof Player player && (player.isCreative() || player.isSpectator())) {
            return;
        }
        boolean hurt = target.hurtServer(
                serverLevel,
                serverLevel.damageSources().indirectMagic(this, owner),
                this.shardDamage
        );
        if (hurt && target instanceof LivingEntity living && living.isAlive()) {
            living.addEffect(new MobEffectInstance(MobEffects.GLOWING, 60, 0), owner);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 40, 0), owner);
            ModEffectsV2.applyWhiteGooCoating(living, 100, 0);
        }
    }

    @Override
    protected void onHit(HitResult result) {
        super.onHit(result);
        if (this.level() instanceof ServerLevel serverLevel) {
            double hx = result.getLocation().x;
            double hy = result.getLocation().y;
            double hz = result.getLocation().z;
            if (LatexSoundThrottle.tryAcquireServerSpatialCooldown(
                    serverLevel.dimension().identifier().hashCode(),
                    (int) Math.floor(hx),
                    (int) Math.floor(hy),
                    (int) Math.floor(hz),
                    3,
                    LatexSoundThrottle.CHANNEL_MOB_ABILITY_TELEGRAPH,
                    serverLevel.getGameTime(),
                    8L)) {
                serverLevel.playSound(
                        null,
                        hx, hy, hz,
                        ModPrismaticSeraphBossV3.SOUND_HURT.get(),
                        SoundSource.HOSTILE,
                        LatexSoundThrottle.clampBossVolume(0.55F),
                        1.18F + serverLevel.getRandom().nextFloat() * 0.22F
                );
            }
            if (serverLevel.hasNearbyAlivePlayer(hx, hy, hz, 64.0)) {
                serverLevel.sendParticles(
                        PRISM_TRAIL_DUST[getHueIndex()],
                        hx, hy, hz,
                        6, 0.22, 0.22, 0.22, 0.06
                );
            }
            this.discard();
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_HUE, getHueIndex());
        output.putFloat(TAG_DAMAGE, this.shardDamage);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        setHueIndex(input.getIntOr(TAG_HUE, 0));
        this.shardDamage = Math.clamp(input.getFloatOr(TAG_DAMAGE, 9.0F), 2.0F, 30.0F);
    }
}
