package com.latexcraft.v2.entity.drone;

import com.latexcraft.ModIds;
import com.latexcraft.ModSounds;
import com.latexcraft.entity.LatexGooProjectileEntity;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import java.util.Optional;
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
import net.minecraft.world.entity.animal.golem.IronGolem;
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
 * Armored industrial containment automaton patrolling Latex Dimension fortresses and citadels
 * ({@code latexcraft:latex_drone}).
 *
 * <p>Hybrid combat profile: advances relentlessly for armored pincer melee strikes (applying brief
 * {@code rubber_bound} restraint or {@code goo_coated_black}) while firing short-range pressurized
 * black restraint goo spit with an electric spark telegraph when targets try to kite.
 */
public class LatexDroneEntity extends Monster implements RangedAttackMob {

    public static final double BASE_MAX_HEALTH = 36.0;
    public static final double BASE_ARMOR = 6.0;
    public static final double BASE_MOVEMENT_SPEED = 0.26;
    public static final double BASE_ATTACK_DAMAGE = 6.0;
    public static final double BASE_FOLLOW_RANGE = 28.0;
    public static final double BASE_KNOCKBACK_RESISTANCE = 0.45;

    /** Brief 1.5s containment bind applied on melee hit when target is not already bound. */
    public static final int HIT_RUBBER_BOUND_TICKS = 30;
    /** Black goo coating duration applied on melee hit (8s). */
    public static final int HIT_GOO_COATED_TICKS = 160;

    public static final double SPIT_MIN_RANGE = 3.8;
    public static final double SPIT_MAX_RANGE = 11.0;
    public static final double MELEE_FALLBACK_RANGE = 2.8;
    public static final int SPIT_COOLDOWN_TICKS = 90;
    public static final int SPIT_CHARGE_TICKS = 12;
    public static final int ATTACK_ANIM_DURATION_TICKS = 10;
    public static final int MAX_PARTICLE_BURST = 12;

    private static final byte EVENT_ATTACK_LUNGE = 4;
    private static final String TAG_SPIT_COOLDOWN = "SpitCooldown";

    // Pre-allocated particle options (zero per-tick heap allocations across 50+ drones)
    private static final DustParticleOptions VISOR_PATROL_DUST = new DustParticleOptions(0x22E5FF, 0.45F);
    private static final DustParticleOptions VISOR_ALERT_DUST = new DustParticleOptions(0xFF2244, 0.45F);
    private static final DustParticleOptions VISOR_CHARGE_DUST = new DustParticleOptions(0xFF2244, 0.76F);

    private static final EntityDataAccessor<Boolean> DATA_SCANNER_ALERT =
            SynchedEntityData.defineId(LatexDroneEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_SPIT_CHARGING =
            SynchedEntityData.defineId(LatexDroneEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_SPIT_CHARGE_PROGRESS =
            SynchedEntityData.defineId(LatexDroneEntity.class, EntityDataSerializers.FLOAT);

    private int spitCooldownTicks;
    private int attackAnimTicks;
    private int lastBurstTick = -10;

    public LatexDroneEntity(EntityType<? extends LatexDroneEntity> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 8;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, BASE_MAX_HEALTH)
                .add(Attributes.ARMOR, BASE_ARMOR)
                .add(Attributes.MOVEMENT_SPEED, BASE_MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, BASE_ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, BASE_FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, BASE_KNOCKBACK_RESISTANCE);
    }

    /**
     * Spawn rule enabling containment drones to patrol Latex Dimension fortresses and twilight biomes.
     */
    public static boolean checkDroneSpawnRules(
            EntityType<LatexDroneEntity> entityType,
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
        builder.define(DATA_SCANNER_ALERT, Boolean.FALSE);
        builder.define(DATA_SPIT_CHARGING, Boolean.FALSE);
        builder.define(DATA_SPIT_CHARGE_PROGRESS, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new FloatGoal(this));
        this.goalSelector.addGoal(2, new DroneRestraintSpitGoal(this));
        this.goalSelector.addGoal(3, new MeleeAttackGoal(this, 1.12, true));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 10.0f));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, 12, true, false, null));
        this.targetSelector.addGoal(3, new NearestAttackableTargetGoal<>(this, IronGolem.class, 20, true, false, null));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isScannerAlert() {
        return this.entityData.get(DATA_SCANNER_ALERT);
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

    public int getAttackAnimTicks() {
        return this.attackAnimTicks;
    }

    /** Normalized attack-lunge progress in {@code [0, 1]} for client model rendering. */
    public float getAttackAnimProgress(float partialTick) {
        if (this.attackAnimTicks <= 0) {
            return 0.0f;
        }
        float remaining = Math.max(0.0f, this.attackAnimTicks - partialTick);
        return Math.clamp(1.0f - (remaining / (float) ATTACK_ANIM_DURATION_TICKS), 0.0f, 1.0f);
    }

    private void startAttackAnimation(ServerLevel serverLevel) {
        this.attackAnimTicks = ATTACK_ANIM_DURATION_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_ATTACK_LUNGE);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_ATTACK_LUNGE) {
            this.attackAnimTicks = ATTACK_ANIM_DURATION_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.attackAnimTicks > 0) {
            this.attackAnimTicks--;
        }
        if (!this.level().isClientSide()) {
            if ((this.tickCount & 3) == 0) {
                LivingEntity target = this.getTarget();
                boolean alert = target != null && target.isAlive();
                if (this.entityData.get(DATA_SCANNER_ALERT) != alert) {
                    this.entityData.set(DATA_SCANNER_ALERT, alert);
                }
            }
            if (this.spitCooldownTicks > 0) {
                this.spitCooldownTicks--;
            }
        } else {
            spawnVisorScannerParticles();
        }
    }

    private void spawnVisorScannerParticles() {
        boolean alert = isScannerAlert();
        boolean charging = isSpitCharging();
        int interval = charging ? 3 : (alert ? 5 : 12);
        if ((this.tickCount % interval) != 0) {
            return;
        }
        float yawRad = this.yHeadRot * Mth.DEG_TO_RAD;
        double forwardX = -Mth.sin(yawRad);
        double forwardZ = Mth.cos(yawRad);
        double sideSweep = Mth.sin(this.tickCount * (alert ? 0.35f : 0.14f)) * 0.18;
        double px = this.getX() + forwardX * 0.32 + forwardZ * sideSweep;
        double py = this.getEyeY() + 0.02;
        double pz = this.getZ() + forwardZ * 0.32 - forwardX * sideSweep;

        DustParticleOptions dust = charging ? VISOR_CHARGE_DUST : (alert ? VISOR_ALERT_DUST : VISOR_PATROL_DUST);
        this.level().addParticle(dust, px, py, pz, 0.0, 0.01, 0.0);

        if (charging && (this.tickCount % 6) == 0) {
            this.level().addParticle(
                    ParticleTypes.ELECTRIC_SPARK,
                    px,
                    py - 0.12,
                    pz,
                    forwardX * 0.06,
                    -0.02,
                    forwardZ * 0.06
            );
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
    public boolean doHurtTarget(ServerLevel level, Entity target) {
        if (level == null || target == null) {
            return false;
        }
        startAttackAnimation(level);
        boolean hit = super.doHurtTarget(level, target);
        if (hit && target instanceof LivingEntity living) {
            if (!ModEffectsV2.isRubberBound(living)) {
                ModEffectsV2.applyRubberBound(living, HIT_RUBBER_BOUND_TICKS, 0, living.position());
                ModEffectsV2.applyBlackGooCoating(living, HIT_GOO_COATED_TICKS / 2, 0);
                this.playSound(ModSounds.BATON_SHOCK.get(), 0.75f, 1.15f);
                if (canEmitServerBurst()) {
                    level.sendParticles(
                            ParticleTypes.ELECTRIC_SPARK,
                            living.getX(),
                            living.getY() + living.getBbHeight() * 0.55,
                            living.getZ(),
                            8,
                            0.32,
                            0.30,
                            0.32,
                            0.08
                    );
                }
            } else {
                ModEffectsV2.applyBlackGooCoating(living, HIT_GOO_COATED_TICKS, 0);
                this.playSound(ModSounds.GOO_SQUELCH.get(), 0.70f, 0.95f);
            }
        }
        return hit;
    }

    @Override
    public void performRangedAttack(LivingEntity target, float velocity) {
        if (target == null || !(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        startAttackAnimation(serverLevel);
        ItemStack ammo = BuiltInRegistries.ITEM
                .getOptional(ModIds.id(ModIds.LATEX_GOO_BALL))
                .map(ItemStack::new)
                .orElseGet(() -> new ItemStack(Items.SLIME_BALL));

        LatexGooProjectileEntity spit = new LatexGooProjectileEntity(serverLevel, this, ammo);
        spit.setGooColorArgb(LatexV2Contracts.COLOR_BLACK_LATEX_ARGB);
        spit.setPos(this.getX(), this.getEyeY() - 0.18, this.getZ());

        Vec3 targetCenter = target.getBoundingBox().getCenter();
        double dx = targetCenter.x - this.getX();
        double dy = targetCenter.y - spit.getY();
        double dz = targetCenter.z - this.getZ();
        double horizDist = Math.sqrt(dx * dx + dz * dz);

        float speed = Math.clamp(1.15f + velocity * 0.25f, 1.0f, 1.45f);
        spit.shoot(dx, dy + horizDist * 0.12, dz, speed, 3.0f);
        serverLevel.addFreshEntity(spit);

        if (canEmitServerBurst()) {
            serverLevel.sendParticles(
                    ParticleTypes.ELECTRIC_SPARK,
                    this.getX(),
                    this.getEyeY() - 0.12,
                    this.getZ(),
                    6,
                    0.22,
                    0.18,
                    0.22,
                    0.06
            );
        }
        this.playSound(ModSoundsV2.ROPE_LAUNCH.get(), 0.85f, 1.25f);
        this.playSound(ModSounds.GOO_SQUELCH.get(), 0.75f, 0.9f);
    }

    @Override
    protected void dropCustomDeathLoot(ServerLevel level, DamageSource damageSource, boolean recentlyHit) {
        super.dropCustomDeathLoot(level, damageSource, recentlyHit);
        if (!recentlyHit || level == null) {
            return;
        }
        if (this.random.nextFloat() < 0.60f) {
            this.spawnAtLocation(level, new ItemStack(Items.IRON_NUGGET, 1 + this.random.nextInt(2)));
        }
        if (this.random.nextFloat() < 0.30f) {
            Optional<Item> sheet = BuiltInRegistries.ITEM.getOptional(ModIds.id(ModIds.LATEX_SHEET));
            sheet.ifPresent(item -> this.spawnAtLocation(level, new ItemStack(item, 1)));
        }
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
        return ModSoundsV2.TANK_HUM.get();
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
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.GRATE_CLANK.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.VACBED_SEAL.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.45f, 0.94f + this.random.nextFloat() * 0.14f);
    }

    @Override
    protected float getSoundVolume() {
        return 0.62f;
    }

    @Override
    public float getVoicePitch() {
        return (this.random.nextFloat() - this.random.nextFloat()) * 0.12f + 1.18f;
    }

    /**
     * Short-range restraint goo spit goal that runs alongside {@link MeleeAttackGoal} without
     * locking movement, letting the drone lock on with its visor scanner and fire pressurised goo
     * when targets stay at mid-range ({@value #SPIT_MIN_RANGE}..{@value #SPIT_MAX_RANGE} blocks).
     */
    private static final class DroneRestraintSpitGoal extends Goal {
        private final LatexDroneEntity drone;
        private int chargeTicks;

        private DroneRestraintSpitGoal(LatexDroneEntity drone) {
            this.drone = drone;
            this.setFlags(EnumSet.of(Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if ((this.drone.tickCount & 3) != 0 || this.drone.spitCooldownTicks > 0) {
                return false;
            }
            LivingEntity target = this.drone.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.drone.distanceToSqr(target);
            return distSq >= SPIT_MIN_RANGE * SPIT_MIN_RANGE
                    && distSq <= SPIT_MAX_RANGE * SPIT_MAX_RANGE
                    && this.drone.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.drone.getTarget();
            if (target == null || !target.isAlive() || this.chargeTicks <= 0) {
                return false;
            }
            double distSq = this.drone.distanceToSqr(target);
            if (distSq < MELEE_FALLBACK_RANGE * MELEE_FALLBACK_RANGE) {
                return false;
            }
            return distSq <= (SPIT_MAX_RANGE + 2.0) * (SPIT_MAX_RANGE + 2.0)
                    && this.drone.getSensing().hasLineOfSight(target);
        }

        @Override
        public void start() {
            this.chargeTicks = SPIT_CHARGE_TICKS;
            this.drone.setSpitCharging(true);
            this.drone.setSpitChargeProgress(0.25F);
            this.drone.playSound(ModSoundsV2.CROSS_LATCH.get(), 0.60f, 1.38f);
        }

        @Override
        public void stop() {
            this.chargeTicks = 0;
            this.drone.setSpitCharging(false);
        }

        @Override
        public void tick() {
            LivingEntity target = this.drone.getTarget();
            if (target == null || !target.isAlive()) {
                this.chargeTicks = 0;
                return;
            }
            this.drone.getLookControl().setLookAt(target, 30.0f, 30.0f);
            this.chargeTicks--;
            float progress = 1.0F - ((float) Math.max(0, this.chargeTicks) / (float) SPIT_CHARGE_TICKS);
            this.drone.setSpitChargeProgress(progress);
            if (this.chargeTicks <= 0) {
                double dist = Math.sqrt(this.drone.distanceToSqr(target));
                float velocityFactor = (float) Math.clamp(dist / SPIT_MAX_RANGE, 0.2, 1.0);
                this.drone.performRangedAttack(target, velocityFactor);
                this.drone.spitCooldownTicks = SPIT_COOLDOWN_TICKS;
                this.drone.setSpitCharging(false);
            }
        }
    }
}
