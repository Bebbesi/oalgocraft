package com.latexcraft.v2.entity.weaver;

import com.latexcraft.ModIds;
import com.latexcraft.ModSounds;
import com.latexcraft.entity.LatexGooProjectileEntity;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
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

    public static final int BITE_COATING_TICKS = 180;
    public static final int BITE_SLOWNESS_TICKS = 55;

    public static final String SOUND_IDLE = "weaver_idle";
    public static final String SOUND_SPIT = "weaver_spit";
    public static final String SOUND_HURT = "weaver_hurt";
    public static final String SOUND_DEATH = "weaver_death";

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
    private static final EntityDataAccessor<Integer> DATA_BITE_TICKS =
            SynchedEntityData.defineId(RubberWeaverEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_SPIT_RECOIL_TICKS =
            SynchedEntityData.defineId(RubberWeaverEntity.class, EntityDataSerializers.INT);

    private int spitCooldownTicks;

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
        if (level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_SPIT_CHARGING, Boolean.FALSE);
        builder.define(DATA_SPIT_CHARGE_PROGRESS, 0.0F);
        builder.define(DATA_BITE_TICKS, 0);
        builder.define(DATA_SPIT_RECOIL_TICKS, 0);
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

    public boolean isSpitCharging() {
        return this.entityData.get(DATA_SPIT_CHARGING);
    }

    public float getSpitChargeProgress() {
        return Math.clamp(this.entityData.get(DATA_SPIT_CHARGE_PROGRESS), 0.0F, 1.0F);
    }

    public float getBiteProgress(float partialTick) {
        int ticks = this.entityData.get(DATA_BITE_TICKS);
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) BITE_ANIM_DURATION_TICKS), 0.0F, 1.0F);
    }

    public float getSpitRecoilProgress(float partialTick) {
        int ticks = this.entityData.get(DATA_SPIT_RECOIL_TICKS);
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / 10.0F), 0.0F, 1.0F);
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (!this.level().isClientSide()) {
            if (this.spitCooldownTicks > 0) {
                this.spitCooldownTicks--;
            }
            int bite = this.entityData.get(DATA_BITE_TICKS);
            if (bite > 0) {
                this.entityData.set(DATA_BITE_TICKS, bite - 1);
            }
            int recoil = this.entityData.get(DATA_SPIT_RECOIL_TICKS);
            if (recoil > 0) {
                this.entityData.set(DATA_SPIT_RECOIL_TICKS, recoil - 1);
            }
        } else {
            spawnWeaverParticles();
        }
    }

    private void spawnWeaverParticles() {
        boolean charging = isSpitCharging();
        if (charging) {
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
            if ((this.tickCount & 1) == 0) {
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
            return;
        }
        if ((this.tickCount % 12) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.9;
            double py = this.getY() + 0.45 + this.random.nextDouble() * 0.35;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.9;
            this.level().addParticle(VIOLET_WEB_PARTICLE, px, py, pz, 0.0, 0.015, 0.0);
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        this.entityData.set(DATA_BITE_TICKS, BITE_ANIM_DURATION_TICKS);
        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, BITE_COATING_TICKS, 0);
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, BITE_SLOWNESS_TICKS, 0), this);
            serverLevel.sendParticles(
                    VIOLET_WEB_PARTICLE,
                    living.getX(),
                    living.getY() + living.getBbHeight() * 0.5,
                    living.getZ(),
                    14,
                    0.40,
                    0.30,
                    0.40,
                    0.08
            );
            serverLevel.sendParticles(
                    CYAN_VENOM_PARTICLE,
                    living.getX(),
                    living.getY() + living.getBbHeight() * 0.55,
                    living.getZ(),
                    6,
                    0.28,
                    0.22,
                    0.28,
                    0.05
            );
            serverLevel.sendParticles(
                    ParticleTypes.ITEM_SLIME,
                    living.getX(),
                    living.getY() + living.getBbHeight() * 0.4,
                    living.getZ(),
                    6,
                    0.32,
                    0.20,
                    0.32,
                    0.06
            );
            this.playSound(ModSounds.GOO_SQUELCH.get(), 0.80F, 0.82F + this.random.nextFloat() * 0.2F);
        }
        return hurt;
    }

    @Override
    public void performRangedAttack(LivingEntity target, float velocity) {
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        this.entityData.set(DATA_BITE_TICKS, BITE_ANIM_DURATION_TICKS);
        this.entityData.set(DATA_SPIT_RECOIL_TICKS, 10);

        ItemStack ammo = BuiltInRegistries.ITEM
                .getOptional(ModIds.id(ModIds.LATEX_GOO_BALL))
                .map(ItemStack::new)
                .orElseGet(() -> new ItemStack(Items.SLIME_BALL));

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

        serverLevel.sendParticles(VIOLET_WEB_PARTICLE, this.getX(), this.getEyeY(), this.getZ(), 12, 0.30, 0.22, 0.30, 0.07);
        serverLevel.sendParticles(CYAN_VENOM_PARTICLE, this.getX(), this.getEyeY(), this.getZ(), 6, 0.24, 0.18, 0.24, 0.05);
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
        this.spitCooldownTicks = Math.max(0, input.getIntOr(TAG_SPIT_COOLDOWN, 0));
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.WEAVER_IDLE.get();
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
            // Clean melee fallback if target rushes inside close biting distance
            if (distSq < MELEE_FALLBACK_RANGE * MELEE_FALLBACK_RANGE) {
                return false;
            }
            return distSq <= (SPIT_MAX_RANGE + 2.5) * (SPIT_MAX_RANGE + 2.5)
                    && this.weaver.getSensing().hasLineOfSight(target);
        }

        @Override
        public void start() {
            this.chargeTicks = SPIT_CHARGE_TICKS;
            this.weaver.entityData.set(DATA_SPIT_CHARGING, Boolean.TRUE);
            this.weaver.entityData.set(DATA_SPIT_CHARGE_PROGRESS, 0.05F);
            this.weaver.playSound(ModSoundsV2.VACBED_HISS.get(), 0.36F, 1.48F);
        }

        @Override
        public void stop() {
            this.chargeTicks = 0;
            this.weaver.entityData.set(DATA_SPIT_CHARGING, Boolean.FALSE);
            this.weaver.entityData.set(DATA_SPIT_CHARGE_PROGRESS, 0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.weaver.getTarget();
            if (target == null) {
                this.chargeTicks = 0;
                return;
            }
            this.weaver.getLookControl().setLookAt(target, 32.0F, 32.0F);
            this.chargeTicks--;
            float progress = 1.0F - ((float) Math.max(0, this.chargeTicks) / (float) SPIT_CHARGE_TICKS);
            this.weaver.entityData.set(DATA_SPIT_CHARGE_PROGRESS, Math.clamp(progress, 0.0F, 1.0F));
            if (this.chargeTicks <= 0) {
                double dist = Math.sqrt(this.weaver.distanceToSqr(target));
                float velocity = (float) Math.clamp(dist / SPIT_MAX_RANGE, 0.25, 1.0);
                this.weaver.performRangedAttack(target, velocity);
                this.weaver.spitCooldownTicks = SPIT_COOLDOWN_TICKS;
                this.weaver.entityData.set(DATA_SPIT_CHARGING, Boolean.FALSE);
                this.weaver.entityData.set(DATA_SPIT_CHARGE_PROGRESS, 0.0F);
            }
        }
    }
}
