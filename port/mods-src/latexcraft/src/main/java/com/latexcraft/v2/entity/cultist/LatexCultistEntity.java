package com.latexcraft.v2.entity.cultist;

import com.latexcraft.ModIds;
import com.latexcraft.entity.LatexGooProjectileEntity;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.weapon.bolas.ChainBolasProjectileEntity;
import com.latexcraft.v2.weapon.bolas.ModBolasWeaponV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import java.util.List;
import javax.annotation.Nullable;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.DifficultyInstance;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.SpawnGroupData;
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
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;

/**
 * Fanatic cultist dressed head-to-toe in glossy black latex, patrolling
 * {@code latex_cult_outpost} and {@code latex_prison_fortress} across the Latex Dimension.
 *
 * <p>Spawns armed with a {@code cult_goo_glaive} in its main hand, fights with sweeping goo-coated
 * melee strikes, chants ({@code cultist_chant}) to hurl mini goo bolts or {@code chain_bolas}
 * restraint attacks, and rallies all fellow cultists within {@value #ALLY_ALERT_RADIUS} blocks
 * when attacked.
 */
public class LatexCultistEntity extends Monster {
    public static final double MAX_HEALTH = 40.0;
    public static final double ARMOR = 4.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double ATTACK_DAMAGE = 7.0;
    public static final double FOLLOW_RANGE = 32.0;
    public static final double KNOCKBACK_RESISTANCE = 0.25;

    /** Radius (in blocks) within which attacked cultists alert and rally nearby cultists. */
    public static final double ALLY_ALERT_RADIUS = 16.0;
    public static final int MAX_ALLIES_PER_RALLY = 8;
    public static final int ALLY_ALERT_COOLDOWN_TICKS = 60;

    public static final int MELEE_COATING_TICKS = 120;
    public static final int MELEE_SLOWNESS_TICKS = 40;
    public static final float RARE_BOLAS_DROP_CHANCE = 0.12F;

    private static final byte EVENT_GLAIVE_ATTACK = 4;
    private static final int ATTACK_ANIM_DURATION_TICKS = 12;

    private static final EntityDataAccessor<Boolean> DATA_CHANTING =
            SynchedEntityData.defineId(LatexCultistEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_ARM_RAISED =
            SynchedEntityData.defineId(LatexCultistEntity.class, EntityDataSerializers.BOOLEAN);

    private static final DustParticleOptions BLACK_LATEX_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.0F);
    private static final DustParticleOptions VIOLET_GOO_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_LIQUID_GOO_RGB, 0.95F);
    private static final DustParticleOptions CYAN_SIGIL_DUST =
            new DustParticleOptions(0x20E0F0, 0.72F);

    private int attackAnimTicks;
    private int rallyChantTicks;
    private int alertCooldownTicks;

    // Client-side smooth interpolation for chanting & casting arm-raise poses
    private float chantAnim;
    private float prevChantAnim;
    private float armRaiseAnim;
    private float prevArmRaiseAnim;

    public LatexCultistEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 12;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    /**
     * Spawn rule allowing cultists to patrol outposts, fortresses, and twilight dimension grounds.
     */
    public static boolean checkCultistSpawnRules(
            EntityType<LatexCultistEntity> entityType,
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
        builder.define(DATA_CHANTING, false);
        builder.define(DATA_ARM_RAISED, false);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new CultistRitualAttackGoal(this));
        this.goalSelector.addGoal(3, new MeleeAttackGoal(this, 1.08, true));
        this.goalSelector.addGoal(6, new WaterAvoidingRandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(7, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(8, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this).setAlertOthers(LatexCultistEntity.class));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    protected void populateDefaultEquipmentSlots(RandomSource random, DifficultyInstance difficulty) {
        super.populateDefaultEquipmentSlots(random, difficulty);
        this.setItemSlot(EquipmentSlot.MAINHAND, new ItemStack(ModBolasWeaponV2.CULT_GOO_GLAIVE.get()));
        // Loot table already handles rare cult_goo_glaive drop (12%); avoid double-drop inflation
        this.setDropChance(EquipmentSlot.MAINHAND, 0.0F);
    }

    @Override
    @Nullable
    public SpawnGroupData finalizeSpawn(
            ServerLevelAccessor level,
            DifficultyInstance difficulty,
            EntitySpawnReason spawnReason,
            @Nullable SpawnGroupData spawnGroupData) {
        SpawnGroupData data = super.finalizeSpawn(level, difficulty, spawnReason, spawnGroupData);
        this.populateDefaultEquipmentSlots(level.getRandom(), difficulty);
        return data;
    }

    @Override
    public void aiStep() {
        super.aiStep();

        if (this.attackAnimTicks > 0) {
            this.attackAnimTicks--;
        }

        if (!this.level().isClientSide()) {
            if (this.alertCooldownTicks > 0) {
                this.alertCooldownTicks--;
            }
            if (this.rallyChantTicks > 0) {
                this.rallyChantTicks--;
                if (this.rallyChantTicks == 0 && !this.isArmRaised()) {
                    this.setChanting(false);
                }
            }
            // Ensure cultists spawned via NBT or commands still wield their signature glaive
            if (this.tickCount == 1 && this.getMainHandItem().isEmpty()) {
                this.setItemSlot(EquipmentSlot.MAINHAND, new ItemStack(ModBolasWeaponV2.CULT_GOO_GLAIVE.get()));
                this.setDropChance(EquipmentSlot.MAINHAND, 0.0F);
            }
        } else {
            this.prevChantAnim = this.chantAnim;
            this.prevArmRaiseAnim = this.armRaiseAnim;
            float chantTarget = this.isChanting() ? 1.0F : 0.0F;
            float armTarget = this.isArmRaised() ? 1.0F : 0.0F;
            this.chantAnim = Mth.lerp(0.25F, this.chantAnim, chantTarget);
            this.armRaiseAnim = Mth.lerp(0.28F, this.armRaiseAnim, armTarget);

            spawnAmbientRitualParticles();
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt && this.isAlive() && source.getEntity() instanceof LivingEntity attacker) {
            if (!(attacker instanceof LatexCultistEntity)) {
                alertNearbyCultists(serverLevel, attacker);
            }
        }
        return hurt;
    }

    /**
     * Calls all fellow {@link LatexCultistEntity} fanatics within {@value #ALLY_ALERT_RADIUS}
     * blocks to converge on {@code attacker}, triggering a synchronized cultist chant.
     */
    public void alertNearbyCultists(ServerLevel serverLevel, LivingEntity attacker) {
        if (this.alertCooldownTicks > 0 || attacker == null || !attacker.isAlive()) {
            return;
        }
        if (attacker instanceof Player player && (player.isCreative() || player.isSpectator())) {
            return;
        }

        this.alertCooldownTicks = ALLY_ALERT_COOLDOWN_TICKS;
        AABB rallyBox = this.getBoundingBox().inflate(ALLY_ALERT_RADIUS, 8.0, ALLY_ALERT_RADIUS);
        List<LatexCultistEntity> allies = serverLevel.getEntitiesOfClass(
                LatexCultistEntity.class,
                rallyBox,
                ally -> ally != this && ally.isAlive() && !ally.isAlliedTo(attacker));

        int ralliedCount = 0;
        for (LatexCultistEntity ally : allies) {
            if (ralliedCount >= MAX_ALLIES_PER_RALLY) {
                break;
            }
            if (ally.distanceToSqr(this) <= ALLY_ALERT_RADIUS * ALLY_ALERT_RADIUS) {
                if (ally.getTarget() == null || !ally.getTarget().isAlive()) {
                    ally.setTarget(attacker);
                }
                ally.alertCooldownTicks = Math.max(ally.alertCooldownTicks, ALLY_ALERT_COOLDOWN_TICKS);
                ally.triggerRallyChant(28);
                ralliedCount++;
            }
        }

        if (ralliedCount > 0) {
            this.triggerRallyChant(24);
            serverLevel.playSound(
                    null,
                    this.getX(),
                    this.getY() + 1.2,
                    this.getZ(),
                    ModSoundsV2.CULTIST_CHANT.get(),
                    SoundSource.HOSTILE,
                    0.77F,
                    0.92F + this.random.nextFloat() * 0.16F);
            serverLevel.sendParticles(
                    VIOLET_GOO_DUST,
                    this.getX(),
                    this.getY() + 1.35,
                    this.getZ(),
                    14,
                    0.65,
                    0.45,
                    0.65,
                    0.06);
        }
    }

    private void triggerRallyChant(int ticks) {
        this.rallyChantTicks = Math.max(this.rallyChantTicks, ticks);
        this.setChanting(true);
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        this.attackAnimTicks = ATTACK_ANIM_DURATION_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_GLAIVE_ATTACK);

        boolean hurt = super.doHurtTarget(serverLevel, target);
        if (hurt && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, MELEE_COATING_TICKS, 0);
            living.addEffect(
                    new MobEffectInstance(MobEffects.SLOWNESS, MELEE_SLOWNESS_TICKS, 0), this);
            serverLevel.sendParticles(
                    BLACK_LATEX_DUST,
                    living.getX(),
                    living.getY() + living.getBbHeight() * 0.55,
                    living.getZ(),
                    10,
                    0.35,
                    0.30,
                    0.35,
                    0.06);
            serverLevel.sendParticles(
                    VIOLET_GOO_DUST,
                    living.getX(),
                    living.getY() + living.getBbHeight() * 0.55,
                    living.getZ(),
                    6,
                    0.30,
                    0.25,
                    0.30,
                    0.04);
        }
        return hurt;
    }

    @Override
    public void die(DamageSource damageSource) {
        super.die(damageSource);
        if (this.level() instanceof ServerLevel serverLevel
                && damageSource.getEntity() instanceof Player
                && this.random.nextFloat() < RARE_BOLAS_DROP_CHANCE) {
            this.spawnAtLocation(serverLevel, new ItemStack(ModBolasWeaponV2.CHAIN_BOLAS.get()));
        }
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_GLAIVE_ATTACK) {
            this.attackAnimTicks = ATTACK_ANIM_DURATION_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    public boolean isChanting() {
        return this.entityData.get(DATA_CHANTING);
    }

    public void setChanting(boolean chanting) {
        if (this.entityData.get(DATA_CHANTING) != chanting) {
            this.entityData.set(DATA_CHANTING, chanting);
        }
    }

    public boolean isArmRaised() {
        return this.entityData.get(DATA_ARM_RAISED);
    }

    public void setArmRaised(boolean raised) {
        if (this.entityData.get(DATA_ARM_RAISED) != raised) {
            this.entityData.set(DATA_ARM_RAISED, raised);
        }
    }

    /** Normalized glaive attack swing progress in {@code [0, 1]} for {@code LatexCultistModel}. */
    public float getAttackProgress(float partialTick) {
        if (this.attackAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.attackAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) ATTACK_ANIM_DURATION_TICKS), 0.0F, 1.0F);
    }

    /** Smooth client chanting pose intensity in {@code [0, 1]}. */
    public float getChantProgress(float partialTick) {
        return Mth.lerp(partialTick, this.prevChantAnim, this.chantAnim);
    }

    /** Smooth client ritual arm-raise intensity in {@code [0, 1]}. */
    public float getArmRaiseProgress(float partialTick) {
        return Mth.lerp(partialTick, this.prevArmRaiseAnim, this.armRaiseAnim);
    }

    private static volatile Item cachedGooBallItem;

    /** Fires a fast glossy mini goo bolt toward {@code target}. */
    private void launchMiniGooBolt(ServerLevel serverLevel, LivingEntity target) {
        Item gooBallItem = cachedGooBallItem;
        if (gooBallItem == null) {
            gooBallItem = BuiltInRegistries.ITEM.getOptional(ModIds.id(ModIds.LATEX_GOO_BALL))
                    .orElse(Items.SLIME_BALL);
            cachedGooBallItem = gooBallItem;
        }
        LatexGooProjectileEntity bolt =
                new LatexGooProjectileEntity(serverLevel, this, new ItemStack(gooBallItem));
        bolt.setGooColorArgb(LatexV2Contracts.COLOR_LIQUID_GOO_ARGB);
        bolt.setPos(this.getX(), this.getEyeY() - 0.15, this.getZ());

        double dx = target.getX() - this.getX();
        double dy = (target.getY() + target.getBbHeight() * 0.5) - bolt.getY();
        double dz = target.getZ() - this.getZ();
        double horizDist = Math.sqrt(dx * dx + dz * dz);
        bolt.shoot(dx, dy + horizDist * 0.12, dz, 1.45F, 3.5F);
        serverLevel.addFreshEntity(bolt);

        serverLevel.playSound(
                null,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                ModSoundsV2.TANK_SPLASH_BLACK.get(),
                SoundSource.HOSTILE,
                0.85F,
                1.25F + this.random.nextFloat() * 0.2F);
        serverLevel.sendParticles(
                VIOLET_GOO_DUST,
                this.getX(),
                this.getEyeY() - 0.15,
                this.getZ(),
                10,
                0.28,
                0.25,
                0.28,
                0.05);
    }

    /** Throws a spinning {@link ChainBolasProjectileEntity} restraint attack toward {@code target}. */
    private void launchChainBolas(ServerLevel serverLevel, LivingEntity target) {
        ItemStack bolasStack = new ItemStack(ModBolasWeaponV2.CHAIN_BOLAS.get());
        ChainBolasProjectileEntity bolas = new ChainBolasProjectileEntity(serverLevel, this, bolasStack);
        bolas.setPos(this.getX(), this.getEyeY() - 0.12, this.getZ());

        double dx = target.getX() - this.getX();
        double dy = (target.getY() + target.getBbHeight() * 0.45) - bolas.getY();
        double dz = target.getZ() - this.getZ();
        double horizDist = Math.sqrt(dx * dx + dz * dz);
        bolas.shoot(dx, dy + horizDist * 0.18, dz, 1.35F, 4.0F);
        serverLevel.addFreshEntity(bolas);

        serverLevel.playSound(
                null,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                ModSoundsV2.BOLAS_THROW.get(),
                SoundSource.HOSTILE,
                0.76F,
                0.92F + this.random.nextFloat() * 0.16F);
        serverLevel.sendParticles(
                CYAN_SIGIL_DUST,
                this.getX(),
                this.getEyeY() - 0.1,
                this.getZ(),
                8,
                0.28,
                0.25,
                0.28,
                0.04);
    }

    private void spawnAmbientRitualParticles() {
        boolean channeling = this.isChanting() || this.isArmRaised();
        if (channeling) {
            // Orbiting arcane levitation sigil ring around feet & levitating ritual staff
            double angle = (this.tickCount * 0.35) + this.random.nextDouble() * Math.PI * 2.0;
            double radius = 0.68;
            double ox = this.getX() + Math.cos(angle) * radius;
            double oz = this.getZ() + Math.sin(angle) * radius;
            this.level().addParticle(CYAN_SIGIL_DUST, ox, this.getY() + 0.18, oz, 0.0, 0.045, 0.0);
            if (this.random.nextInt(2) == 0) {
                double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.9;
                double py = this.getY() + 1.15 + this.random.nextDouble() * 0.75;
                double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.9;
                this.level().addParticle(VIOLET_GOO_DUST, px, py, pz, 0.0, 0.03, 0.0);
            }
            if (this.random.nextInt(3) == 0) {
                double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.65;
                double py = this.getY() + 1.45 + this.random.nextDouble() * 0.55;
                double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.65;
                this.level().addParticle(ParticleTypes.ENCHANT, px, py, pz, 0.0, 0.08, 0.0);
            }
        } else if (this.random.nextInt(14) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.65;
            double py = this.getY() + 0.4 + this.random.nextDouble() * 1.1;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.65;
            this.level().addParticle(BLACK_LATEX_DUST, px, py, pz, 0.0, -0.02, 0.0);
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.CULTIST_CHANT.get();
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
    public int getAmbientSoundInterval() {
        return 260;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.VACBED_HISS.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.CULTIST_CHANT.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GOO_RAIN_SPLASH.get(), 0.22F, 0.78F + this.random.nextFloat() * 0.14F);
    }

    /**
     * Mid-range cultist casting goal: chants with {@link ModSoundsV2#CULTIST_CHANT}, raises arms
     * briefly, and fires either a mini goo bolt or a {@link ChainBolasProjectileEntity} restraint.
     */
    private static final class CultistRitualAttackGoal extends Goal {
        private static final double MIN_CAST_DIST_SQ = 28.0; // ~5.3 blocks
        private static final double MAX_CAST_DIST_SQ = 324.0; // 18 blocks
        private static final int WINDUP_TICKS = 18;
        private static final int MIN_COOLDOWN_TICKS = 75;
        private static final int MAX_COOLDOWN_TICKS = 115;

        private final LatexCultistEntity cultist;
        private int cooldownTicks = 40;
        private int windupRemaining;
        private boolean throwBolasNext;
        private int castsSinceBolas;

        private CultistRitualAttackGoal(LatexCultistEntity cultist) {
            this.cultist = cultist;
            this.setFlags(EnumSet.of(Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (this.cooldownTicks > 0) {
                this.cooldownTicks--;
                return false;
            }
            LivingEntity target = this.cultist.getTarget();
            if (target == null || !target.isAlive()) {
                return false;
            }
            double distSq = this.cultist.distanceToSqr(target);
            if (distSq < MIN_CAST_DIST_SQ || distSq > MAX_CAST_DIST_SQ) {
                return false;
            }
            return this.cultist.getSensing().hasLineOfSight(target);
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.cultist.getTarget();
            return this.windupRemaining > 0
                    && target != null
                    && target.isAlive()
                    && this.cultist.distanceToSqr(target) <= MAX_CAST_DIST_SQ + 36.0;
        }

        @Override
        public void start() {
            LivingEntity target = this.cultist.getTarget();
            this.windupRemaining = WINDUP_TICKS;

            boolean targetAlreadyCaged = target != null && ModEffectsV2.isRubberCaged(target);
            this.throwBolasNext = !targetAlreadyCaged
                    && (this.castsSinceBolas >= 2 || this.cultist.getRandom().nextFloat() < 0.35F);

            this.cultist.setChanting(true);
            this.cultist.setArmRaised(true);
            this.cultist.getNavigation().stop();

            if (this.cultist.level() instanceof ServerLevel serverLevel) {
                serverLevel.playSound(
                        null,
                        this.cultist.getX(),
                        this.cultist.getEyeY(),
                        this.cultist.getZ(),
                        ModSoundsV2.CULTIST_CHANT.get(),
                        SoundSource.HOSTILE,
                        0.95F,
                        this.throwBolasNext ? 0.86F : 1.04F);
                serverLevel.sendParticles(
                        ParticleTypes.SQUID_INK,
                        this.cultist.getX(),
                        this.cultist.getEyeY(),
                        this.cultist.getZ(),
                        5,
                        0.3,
                        0.2,
                        0.3,
                        0.03);
            }
        }

        @Override
        public void tick() {
            LivingEntity target = this.cultist.getTarget();
            if (target == null) {
                this.windupRemaining = 0;
                return;
            }
            this.cultist.getLookControl().setLookAt(target, 30.0F, 30.0F);
            this.windupRemaining--;

            if (this.windupRemaining == 0 && this.cultist.level() instanceof ServerLevel serverLevel) {
                this.cultist.attackAnimTicks = ATTACK_ANIM_DURATION_TICKS;
                serverLevel.broadcastEntityEvent(this.cultist, EVENT_GLAIVE_ATTACK);
                if (this.throwBolasNext) {
                    this.cultist.launchChainBolas(serverLevel, target);
                    this.castsSinceBolas = 0;
                } else {
                    this.cultist.launchMiniGooBolt(serverLevel, target);
                    this.castsSinceBolas++;
                }
            }
        }

        @Override
        public void stop() {
            this.cultist.setArmRaised(false);
            if (this.cultist.rallyChantTicks <= 0) {
                this.cultist.setChanting(false);
            }
            this.cooldownTicks = MIN_COOLDOWN_TICKS
                    + this.cultist.getRandom().nextInt(MAX_COOLDOWN_TICKS - MIN_COOLDOWN_TICKS + 1);
        }
    }
}
