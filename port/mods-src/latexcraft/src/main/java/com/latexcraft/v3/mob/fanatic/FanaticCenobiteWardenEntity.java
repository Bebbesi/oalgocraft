package com.latexcraft.v3.mob.fanatic;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.EnumSet;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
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
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * {@code latexcraft:v3_fanatic_cenobite_warden} — heavy rubber-steel armored temple guardian with
 * telegraphed rubber-chain ground slam shockwave (56 HP, heavy biome {@code spawn_costs}).
 */
public class FanaticCenobiteWardenEntity extends AbstractFanaticMobEntity {

    public static final double MAX_HEALTH = 56.0;
    public static final double ARMOR = 10.0;
    public static final double ARMOR_TOUGHNESS = 4.0;
    public static final double MOVEMENT_SPEED = 0.22;
    public static final double ATTACK_DAMAGE = 9.5;
    public static final double ATTACK_KNOCKBACK = 1.25;
    public static final double FOLLOW_RANGE = 28.0;
    public static final double KNOCKBACK_RESISTANCE = 0.75;

    public static final double SLAM_RADIUS = 4.6;
    public static final float SLAM_BASE_DAMAGE = 11.0F;
    public static final int SLAM_WINDUP_TICKS = 22;
    public static final int SLAM_GOO_COATING_TICKS = 90;

    private static final byte EVENT_MELEE_SWING = 4;
    private static final byte EVENT_CHAIN_SLAM = 5;
    private static final int MELEE_ANIM_TICKS = 14;
    private static final int SLAM_IMPACT_ANIM_TICKS = 16;

    private static final EntityDataAccessor<Boolean> DATA_SLAM_WINDUP =
            SynchedEntityData.defineId(FanaticCenobiteWardenEntity.class, EntityDataSerializers.BOOLEAN);

    private int meleeAnimTicks;
    private int slamImpactAnimTicks;

    // Client-side smooth interpolation
    private float windupAnim;
    private float prevWindupAnim;

    public FanaticCenobiteWardenEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 18;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, ARMOR_TOUGHNESS)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.ATTACK_KNOCKBACK, ATTACK_KNOCKBACK)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_SLAM_WINDUP, false);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new WardenChainSlamGoal(this));
        this.goalSelector.addGoal(3, new MeleeAttackGoal(this, 1.0, true));
        this.goalSelector.addGoal(6, new WaterAvoidingRandomStrollGoal(this, 0.78));
        this.goalSelector.addGoal(7, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(8, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this, AbstractFanaticMobEntity.class).setAlertOthers());
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public void aiStep() {
        super.aiStep();

        if (this.meleeAnimTicks > 0) {
            this.meleeAnimTicks--;
        }
        if (this.slamImpactAnimTicks > 0) {
            this.slamImpactAnimTicks--;
        }

        if (this.level().isClientSide()) {
            this.prevWindupAnim = this.windupAnim;
            this.windupAnim = Mth.lerp(0.24F, this.windupAnim, isSlamWindup() ? 1.0F : 0.0F);

            if (isSlamWindup() && this.random.nextInt(2) == 0) {
                double angle = this.random.nextDouble() * Math.PI * 2.0;
                double r = 0.9 + this.random.nextDouble() * 0.6;
                this.level().addParticle(
                        CRIMSON_RITE_DUST,
                        this.getX() + Math.cos(angle) * r,
                        this.getY() + 0.25,
                        this.getZ() + Math.sin(angle) * r,
                        0.0,
                        0.06,
                        0.0);
            }
        }
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        this.meleeAnimTicks = MELEE_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_MELEE_SWING);

        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 35, 0), this);
            serverLevel.playSound(
                    null,
                    this.getX(),
                    this.getEyeY(),
                    this.getZ(),
                    ModSoundsV2.GRATE_CLANK.get(),
                    SoundSource.HOSTILE,
                    0.75F,
                    0.78F + this.random.nextFloat() * 0.12F);
        }
        return hurt;
    }

    /** Executes the heavy radial rubber-chain slam impact. */
    void executeChainSlamImpact(ServerLevel serverLevel) {
        this.slamImpactAnimTicks = SLAM_IMPACT_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_CHAIN_SLAM);

        serverLevel.playSound(
                null,
                this.getX(),
                this.getY() + 0.6,
                this.getZ(),
                ModSoundsV2.JUGGERNAUT_SLAM.get(),
                SoundSource.HOSTILE,
                0.96F,
                0.84F + this.random.nextFloat() * 0.12F);

        // Expanding shockwave ring particles
        for (int i = 0; i < 24; i++) {
            double angle = (Math.PI * 2.0 * i) / 24.0;
            double rx = this.getX() + Math.cos(angle) * (SLAM_RADIUS * 0.65);
            double rz = this.getZ() + Math.sin(angle) * (SLAM_RADIUS * 0.65);
            serverLevel.sendParticles(BLACK_LATEX_DUST, rx, this.getY() + 0.25, rz, 2, 0.15, 0.1, 0.15, 0.04);
            if ((i & 1) == 0) {
                serverLevel.sendParticles(CRIMSON_RITE_DUST, rx, this.getY() + 0.35, rz, 1, 0.12, 0.12, 0.12, 0.05);
            }
        }
        serverLevel.sendParticles(
                ParticleTypes.ASH,
                this.getX(),
                this.getY() + 0.3,
                this.getZ(),
                18,
                1.6,
                0.25,
                1.6,
                0.04);

        AABB shockBox = this.getBoundingBox().inflate(SLAM_RADIUS, 2.2, SLAM_RADIUS);
        List<LivingEntity> victims = serverLevel.getEntitiesOfClass(
                LivingEntity.class,
                shockBox,
                e -> e != this && e.isAlive() && !isFanaticAlly(e));

        for (LivingEntity victim : victims) {
            if (victim instanceof Player p && (p.isCreative() || p.isSpectator())) {
                continue;
            }
            double dist = Math.hypot(victim.getX() - this.getX(), victim.getZ() - this.getZ());
            float dmg = computeSlamFalloffDamage(SLAM_BASE_DAMAGE, dist, SLAM_RADIUS);
            if (dmg <= 0.0F) {
                continue;
            }
            if (victim.hurtServer(serverLevel, this.damageSources().mobAttack(this), dmg)) {
                double dx = victim.getX() - this.getX();
                double dz = victim.getZ() - this.getZ();
                double len = Math.max(0.15, Math.hypot(dx, dz));
                Vec3 push = new Vec3((dx / len) * 0.62, 0.36, (dz / len) * 0.62);
                victim.setDeltaMovement(victim.getDeltaMovement().add(push));
                ModEffectsV2.applyBlackGooCoating(victim, SLAM_GOO_COATING_TICKS, 0);
                victim.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 50, 1), this);
            }
        }
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_MELEE_SWING) {
            this.meleeAnimTicks = MELEE_ANIM_TICKS;
        } else if (id == EVENT_CHAIN_SLAM) {
            this.slamImpactAnimTicks = SLAM_IMPACT_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    public boolean isSlamWindup() {
        return this.entityData.get(DATA_SLAM_WINDUP);
    }

    public void setSlamWindup(boolean windup) {
        setBoolData(DATA_SLAM_WINDUP, windup);
    }

    public float getWindupProgress(float partialTick) {
        return Mth.lerp(partialTick, this.prevWindupAnim, this.windupAnim);
    }

    public float getMeleeProgress(float partialTick) {
        if (this.meleeAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.meleeAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) MELEE_ANIM_TICKS), 0.0F, 1.0F);
    }

    public float getSlamImpactProgress(float partialTick) {
        if (this.slamImpactAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.slamImpactAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SLAM_IMPACT_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.JUGGERNAUT_IDLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 340;
    }

    @Override
    protected float getSoundVolume() {
        return 0.72F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.JUGGERNAUT_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.JUGGERNAUT_DEATH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.38F, 0.72F + this.random.nextFloat() * 0.12F);
    }

    /**
     * Telegraphed rubber-chain ground slam goal: hoists the spiked rubber-steel chain flail
     * overhead for 22 ticks before shattering the floor around the Warden.
     */
    private static final class WardenChainSlamGoal extends Goal {
        private static final double MIN_DIST_SQ = 4.0; // 2 blocks
        private static final double MAX_DIST_SQ = 42.25; // 6.5 blocks
        private static final int MIN_COOLDOWN = 95;
        private static final int MAX_COOLDOWN = 130;

        private final FanaticCenobiteWardenEntity warden;
        private int cooldownTicks = 45;
        private int windupRemaining;

        private WardenChainSlamGoal(FanaticCenobiteWardenEntity warden) {
            this.warden = warden;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.cooldownTicks > 0) {
                this.cooldownTicks--;
                return false;
            }
            if (!this.warden.onGround()) {
                return false;
            }
            LivingEntity target = this.warden.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.warden.distanceToSqr(target);
            return distSq >= MIN_DIST_SQ
                    && distSq <= MAX_DIST_SQ
                    && this.warden.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            return this.windupRemaining > 0 && this.warden.isAlive();
        }

        @Override
        public void start() {
            this.windupRemaining = SLAM_WINDUP_TICKS;
            this.warden.setSlamWindup(true);
            this.warden.getNavigation().stop();
            if (this.warden.level() instanceof ServerLevel serverLevel) {
                serverLevel.playSound(
                        null,
                        this.warden.getX(),
                        this.warden.getEyeY(),
                        this.warden.getZ(),
                        ModSoundsV2.GRATE_CLANK.get(),
                        SoundSource.HOSTILE,
                        0.82F,
                        0.68F);
            }
        }

        @Override
        public void tick() {
            LivingEntity target = this.warden.getTarget();
            if (target != null && target.isAlive()) {
                this.warden.getLookControl().setLookAt(target, 28.0F, 28.0F);
            }
            this.windupRemaining--;
            if (this.windupRemaining == 0 && this.warden.level() instanceof ServerLevel serverLevel) {
                this.warden.setSlamWindup(false);
                this.warden.executeChainSlamImpact(serverLevel);
            }
        }

        @Override
        public void stop() {
            this.warden.setSlamWindup(false);
            this.cooldownTicks = MIN_COOLDOWN
                    + this.warden.getRandom().nextInt(MAX_COOLDOWN - MIN_COOLDOWN + 1);
        }
    }
}
