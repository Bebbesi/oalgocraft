package com.latexcraft.v2.entity.weaver;

import com.latexcraft.ModIds;
import com.latexcraft.ModSounds;
import com.latexcraft.entity.LatexGooProjectileEntity;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.monster.RangedAttackMob;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.Vec3;

/**
 * Obsidian Rubber Weaver ({@code latexcraft:rubber_weaver}): 8-legged biomechanical obsidian-latex
 * arachnid predator with pressurized goo-web ranged spit telegraph and venomous melee mandibles.
 */
public class RubberWeaverEntity extends Monster implements RangedAttackMob {
    public static final double MAX_HEALTH = 34.0;
    public static final double ARMOR = 4.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double ATTACK_DAMAGE = 5.5;
    public static final double FOLLOW_RANGE = 30.0;
    public static final double KNOCKBACK_RESISTANCE = 0.30;

    public static final double SPIT_MIN_RANGE = 5.0;
    public static final double SPIT_MAX_RANGE = 14.5;
    public static final double MELEE_FALLBACK_RANGE = 3.8;
    public static final int SPIT_COOLDOWN_TICKS = 95;
    public static final int SPIT_CHARGE_TICKS = 14;
    public static final int BITE_ANIM_DURATION_TICKS = 10;
    public static final int MAX_PARTICLE_BURST = 12;

    public static final int BITE_COATING_TICKS = 180;
    public static final int BITE_SLOWNESS_TICKS = 55;

    private static final byte EVENT_BITE_ATTACK = 4;
    private static final byte EVENT_SPIT_RECOIL = 61;
    private static final int WEAVER_WEB_GOO_ARGB = 0xFF6A20A8;
    private static final String TAG_SPIT_COOLDOWN = "WeaverSpitCooldown";

    private static final DustParticleOptions VIOLET_WEB_PARTICLE =
            new DustParticleOptions(0xC248FF, 0.88F);
    private static final DustParticleOptions CYAN_VENOM_PARTICLE =
            new DustParticleOptions(0x58F2FF, 0.64F);

    private static final EntityDataAccessor<Boolean> DATA_SPIT_CHARGING =
            SynchedEntityData.defineId(RubberWeaverEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_SPIT_CHARGE_PROGRESS =
            SynchedEntityData.defineId(RubberWeaverEntity.class, EntityDataSerializers.FLOAT);

    private static volatile Item cachedGooBallItem;

    private int spitCooldownTicks;
    private int biteAnimTicks;
    private int spitRecoilAnimTicks;
    private int lastBurstTick = -10;

    public RubberWeaverEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 9;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.STEP_HEIGHT, 1.0);
    }

    public static boolean checkWeaverSpawnRules(
            EntityType<RubberWeaverEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_SPIT_CHARGING, Boolean.FALSE);
        builder.define(DATA_SPIT_CHARGE_PROGRESS, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new WeaverGooWebSpitGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.12, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 12, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isSpitCharging() {
        return this.entityData.get(DATA_SPIT_CHARGING);
    }

    private void setSpitCharging(boolean charging) {
        if (this.entityData.get(DATA_SPIT_CHARGING) != charging) {
            this.entityData.set(DATA_SPIT_CHARGING, charging);
        }
        if (!charging) {
            setSpitChargeProgress(0.0F);
        }
    }

    public float getSpitChargeProgress() {
        return Math.clamp(this.entityData.get(DATA_SPIT_CHARGE_PROGRESS), 0.0F, 1.0F);
    }

    private void setSpitChargeProgress(float progress) {
        float clamped = Math.clamp(progress, 0.0F, 1.0F);
        float quantized = clamped == 0.0F ? 0.0F : (clamped >= 0.99F ? 1.0F : Math.round(clamped * 4.0F) * 0.25F);
        if (Math.abs(this.entityData.get(DATA_SPIT_CHARGE_PROGRESS) - quantized) >= 0.01F) {
            this.entityData.set(DATA_SPIT_CHARGE_PROGRESS, quantized);
        }
    }

    public float getBiteProgress(float partialTick) {
        if (this.biteAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.biteAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) BITE_ANIM_DURATION_TICKS), 0.0F, 1.0F);
    }

    public float getSpitRecoilProgress(float partialTick) {
        if (this.spitRecoilAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.spitRecoilAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / 10.0F), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_BITE_ATTACK) {
            this.biteAnimTicks = BITE_ANIM_DURATION_TICKS;
        } else if (id == EVENT_SPIT_RECOIL) {
            this.biteAnimTicks = BITE_ANIM_DURATION_TICKS;
            this.spitRecoilAnimTicks = 10;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.biteAnimTicks > 0) {
            this.biteAnimTicks--;
        }
        if (this.spitRecoilAnimTicks > 0) {
            this.spitRecoilAnimTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.spitCooldownTicks > 0) {
                this.spitCooldownTicks--;
            }
        } else {
            spawnWeaverParticles();
        }
    }

    private void spawnWeaverParticles() {
        boolean charging = isSpitCharging();
        if (charging) {
            if ((this.tickCount & 1) == 0) {
                float prog = getSpitChargeProgress();
                float yawRad = this.yHeadRot * Mth.DEG_TO_RAD;
                double fx = -Mth.sin(yawRad) * 0.55;
                double fz = Mth.cos(yawRad) * 0.55;
                double ang = this.tickCount * 0.65;
                double rad = 0.42 * (1.0 - prog * 0.5);
                this.level().addParticle(
                        VIOLET_WEB_PARTICLE,
                        this.getX() + fx + Math.cos(ang) * rad,
                        this.getEyeY() + 0.05 + Math.sin(ang) * 0.14,
                        this.getZ() + fz + Math.sin(ang) * rad,
                        0.0,
                        0.015,
                        0.0
                );
                if ((this.tickCount & 3) == 0) {
                    this.level().addParticle(
                            CYAN_VENOM_PARTICLE,
                            this.getX() + fx,
                            this.getEyeY() + 0.02,
                            this.getZ() + fz,
                            0.0,
                            0.02,
                            0.0
                    );
                }
            }
            return;
        }
        if ((this.tickCount % 14) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.9;
            double py = this.getY() + 0.45 + this.random.nextDouble() * 0.35;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.9;
            this.level().addParticle(VIOLET_WEB_PARTICLE, px, py, pz, 0.0, 0.015, 0.0);
        }
    }

    private boolean canEmitServerBurst() {
        if (this.tickCount - this.lastBurstTick < 4) {
            return false;
        }
        this.lastBurstTick = this.tickCount;
        return true;
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.biteAnimTicks = BITE_ANIM_DURATION_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_BITE_ATTACK);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, BITE_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, BITE_SLOWNESS_TICKS, 0), this);
            if (canEmitServerBurst()) {
                // Capped <= 12 particles per burst
                serverLevel.sendParticles(VIOLET_WEB_PARTICLE, living.getX(), living.getY() + living.getBbHeight() * 0.5, living.getZ(), 6, 0.38, 0.28, 0.38, 0.08);
                serverLevel.sendParticles(CYAN_VENOM_PARTICLE, living.getX(), living.getY() + living.getBbHeight() * 0.55, living.getZ(), 3, 0.26, 0.20, 0.26, 0.05);
                serverLevel.sendParticles(ParticleTypes.ITEM_SLIME, living.getX(), living.getY() + living.getBbHeight() * 0.4, living.getZ(), 3, 0.30, 0.20, 0.30, 0.06);
            }
            this.playSound(ModSounds.GOO_SQUELCH.get(), 0.80F, 0.82F + this.random.nextFloat() * 0.2F);
        }
        return hurt;
    }

    @Override
    public void performRangedAttack(LivingEntity target, float velocity) {
        if (target == null || !(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        this.biteAnimTicks = BITE_ANIM_DURATION_TICKS;
        this.spitRecoilAnimTicks = 10;
        serverLevel.broadcastEntityEvent(this, EVENT_SPIT_RECOIL);

        Item gooBallItem = cachedGooBallItem;
        if (gooBallItem == null) {
            gooBallItem = BuiltInRegistries.ITEM
                    .getOptional(ModIds.id(ModIds.LATEX_GOO_BALL))
                    .orElse(Items.SLIME_BALL);
            cachedGooBallItem = gooBallItem;
        }
        ItemStack ammo = new ItemStack(gooBallItem);

        LatexGooProjectileEntity glob = new LatexGooProjectileEntity(serverLevel, this, ammo);
        glob.setGooColorArgb(WEAVER_WEB_GOO_ARGB);
        glob.setPos(this.getX(), this.getEyeY() + 0.05, this.getZ());

        Vec3 targetCenter = target.getBoundingBox().getCenter();
        double dx = targetCenter.x - this.getX();
        double dy = targetCenter.y - glob.getY();
        double dz = targetCenter.z - this.getZ();
        double horizDist = Math.sqrt(dx * dx + dz * dz);

        float speed = Math.clamp(1.18F + velocity * 0.28F, 1.05F, 1.52F);
        glob.shoot(dx, dy + horizDist * 0.14, dz, speed, 2.6F);
        serverLevel.addFreshEntity(glob);

        if (canEmitServerBurst()) {
            // Capped <= 10 particles per burst
            serverLevel.sendParticles(VIOLET_WEB_PARTICLE, this.getX(), this.getEyeY(), this.getZ(), 6, 0.28, 0.20, 0.28, 0.07);
            serverLevel.sendParticles(CYAN_VENOM_PARTICLE, this.getX(), this.getEyeY(), this.getZ(), 4, 0.22, 0.16, 0.22, 0.05);
        }
        this.playSound(ModSoundsV2.WEAVER_SPIT.get(), 0.90F, 0.88F + this.random.nextFloat() * 0.18F);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_SPIT_COOLDOWN, this.spitCooldownTicks);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.spitCooldownTicks = Math.clamp(input.getIntOr(TAG_SPIT_COOLDOWN, 0), 0, SPIT_COOLDOWN_TICKS * 2);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.WEAVER_IDLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 260;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.62F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.WEAVER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.WEAVER_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSounds.HEEL_CLICK.get(), 0.22F, 1.48F + this.random.nextFloat() * 0.22F);
    }

    /**
     * Pressurized goo-web spit attack goal firing snaring latex globs when prey stays at mid-range
     * while broadcasting a clear arachnid threat wind-up telegraph.
     */
    private static final class WeaverGooWebSpitGoal extends Goal {
        private final RubberWeaverEntity weaver;
        private int chargeTicks;

        private WeaverGooWebSpitGoal(RubberWeaverEntity weaver) {
            this.weaver = weaver;
            this.setFlags(EnumSet.of(Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.weaver.tickCount & 3) != 0 || this.weaver.spitCooldownTicks > 0) {
                return false;
            }
            LivingEntity target = this.weaver.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.weaver.distanceToSqr(target);
            return distSq >= SPIT_MIN_RANGE * SPIT_MIN_RANGE
                    && distSq <= SPIT_MAX_RANGE * SPIT_MAX_RANGE
                    && this.weaver.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.weaver.getTarget();
            if (target == null || !target.isAlive() || this.chargeTicks <= 0) {
                return false;
            }
            double distSq = this.weaver.distanceToSqr(target);
            if (distSq < MELEE_FALLBACK_RANGE * MELEE_FALLBACK_RANGE) {
                return false;
            }
            return distSq <= (SPIT_MAX_RANGE + 2.5) * (SPIT_MAX_RANGE + 2.5)
                    && this.weaver.getSensing().hasLineOfSight(target);
        }

        @Override
        public void start() {
            this.chargeTicks = SPIT_CHARGE_TICKS;
            this.weaver.setSpitCharging(true);
            this.weaver.setSpitChargeProgress(0.25F);
            this.weaver.playSound(ModSoundsV2.VACBED_HISS.get(), 0.36F, 1.48F);
        }

        @Override
        public void stop() {
            this.chargeTicks = 0;
            this.weaver.setSpitCharging(false);
        }

        @Override
        public void tick() {
            LivingEntity target = this.weaver.getTarget();
            if (target == null || !target.isAlive()) {
                this.chargeTicks = 0;
                return;
            }
            this.weaver.getLookControl().setLookAt(target, 32.0F, 32.0F);
            this.chargeTicks--;
            float progress = 1.0F - ((float) Math.max(0, this.chargeTicks) / (float) SPIT_CHARGE_TICKS);
            this.weaver.setSpitChargeProgress(progress);
            if (this.chargeTicks <= 0) {
                double dist = Math.sqrt(this.weaver.distanceToSqr(target));
                float velocity = (float) Math.clamp(dist / SPIT_MAX_RANGE, 0.25, 1.0);
                this.weaver.performRangedAttack(target, velocity);
                this.weaver.spitCooldownTicks = SPIT_COOLDOWN_TICKS;
                this.weaver.setSpitCharging(false);
            }
        }
    }
}
