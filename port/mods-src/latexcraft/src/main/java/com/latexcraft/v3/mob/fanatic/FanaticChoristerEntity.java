package com.latexcraft.v3.mob.fanatic;

import com.latexcraft.ModIds;
import com.latexcraft.entity.LatexGooProjectileEntity;
import com.latexcraft.v2.ModSoundsV2;
import java.util.EnumSet;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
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
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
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
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;

/**
 * {@code latexcraft:v3_fanatic_chorister} — ranged crimson-censer liturgy caster buffing nearby
 * fanatics and lobbing glossy crimson goo orbs (30 HP).
 */
public class FanaticChoristerEntity extends AbstractFanaticMobEntity {

    public static final double MAX_HEALTH = 30.0;
    public static final double ARMOR = 4.0;
    public static final double MOVEMENT_SPEED = 0.27;
    public static final double ATTACK_DAMAGE = 4.5;
    public static final double FOLLOW_RANGE = 32.0;
    public static final double KNOCKBACK_RESISTANCE = 0.20;

    public static final double HYMN_BUFF_RADIUS = 14.0;
    public static final int HYMN_MAX_ALLIES = 6;
    public static final int HYMN_STRENGTH_TICKS = 140;
    public static final int HYMN_SPEED_TICKS = 140;
    public static final int HYMN_RESISTANCE_TICKS = 100;
    public static final int CRIMSON_GOO_ORB_ARGB = 0xFFE02868;

    private static final byte EVENT_CENSER_CAST = 4;
    private static final int CENSER_SWING_TICKS = 16;

    private static final EntityDataAccessor<Boolean> DATA_HYMN_CASTING =
            SynchedEntityData.defineId(FanaticChoristerEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_ORB_CASTING =
            SynchedEntityData.defineId(FanaticChoristerEntity.class, EntityDataSerializers.BOOLEAN);

    private static volatile Item cachedGooBallItem;

    private int censerSwingTicks;

    // Client-side smooth interpolation
    private float hymnAnim;
    private float prevHymnAnim;
    private float orbAnim;
    private float prevOrbAnim;

    public FanaticChoristerEntity(EntityType<? extends Monster> entityType, Level level) {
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

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_HYMN_CASTING, false);
        builder.define(DATA_ORB_CASTING, false);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(2, new ChoristerLiturgicalGoal(this));
        this.goalSelector.addGoal(6, new WaterAvoidingRandomStrollGoal(this, 0.82));
        this.goalSelector.addGoal(7, new LookAtPlayerGoal(this, Player.class, 14.0F));
        this.goalSelector.addGoal(8, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this, AbstractFanaticMobEntity.class).setAlertOthers());
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public void aiStep() {
        super.aiStep();

        if (this.censerSwingTicks > 0) {
            this.censerSwingTicks--;
        }

        if (this.level().isClientSide()) {
            this.prevHymnAnim = this.hymnAnim;
            this.prevOrbAnim = this.orbAnim;
            this.hymnAnim = Mth.lerp(0.24F, this.hymnAnim, isHymnCasting() ? 1.0F : 0.0F);
            this.orbAnim = Mth.lerp(0.28F, this.orbAnim, isOrbCasting() ? 1.0F : 0.0F);

            if (isHymnCasting()) {
                double angle = this.tickCount * 0.34;
                double radius = 0.78;
                this.level().addParticle(
                        CRIMSON_RITE_DUST,
                        this.getX() + Math.cos(angle) * radius,
                        this.getY() + 0.35 + (this.tickCount % 10) * 0.12,
                        this.getZ() + Math.sin(angle) * radius,
                        0.0,
                        0.04,
                        0.0);
                if (this.random.nextInt(3) == 0) {
                    this.level().addParticle(
                            ParticleTypes.ENCHANT,
                            this.getX() + (this.random.nextDouble() - 0.5) * 0.8,
                            this.getY() + 1.5,
                            this.getZ() + (this.random.nextDouble() - 0.5) * 0.8,
                            0.0,
                            0.07,
                            0.0);
                }
            } else if (this.random.nextInt(12) == 0) {
                this.level().addParticle(
                        CRIMSON_RITE_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.5,
                        this.getY() + 1.05,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.5,
                        0.0,
                        0.025,
                        0.0);
            }
        }
    }

    /** Buffs up to {@value #HYMN_MAX_ALLIES} nearby Latex Fanatics with Strength, Speed, and Resistance. */
    int castHymnOfTheLattice(ServerLevel serverLevel) {
        this.censerSwingTicks = CENSER_SWING_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_CENSER_CAST);

        AABB box = this.getBoundingBox().inflate(HYMN_BUFF_RADIUS, 8.0, HYMN_BUFF_RADIUS);
        List<Mob> allies = serverLevel.getEntitiesOfClass(
                Mob.class,
                box,
                mob -> mob.isAlive() && isFanaticAlly(mob));

        int buffed = 0;
        double radiusSq = HYMN_BUFF_RADIUS * HYMN_BUFF_RADIUS;
        for (Mob ally : allies) {
            if (buffed >= HYMN_MAX_ALLIES) {
                break;
            }
            if (ally.distanceToSqr(this) <= radiusSq) {
                ally.addEffect(new MobEffectInstance(MobEffects.STRENGTH, HYMN_STRENGTH_TICKS, 0), this);
                ally.addEffect(new MobEffectInstance(MobEffects.SPEED, HYMN_SPEED_TICKS, 0), this);
                ally.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, HYMN_RESISTANCE_TICKS, 0), this);
                serverLevel.sendParticles(
                        CRIMSON_RITE_DUST,
                        ally.getX(),
                        ally.getY() + ally.getBbHeight() * 0.65,
                        ally.getZ(),
                        9,
                        0.38,
                        0.42,
                        0.38,
                        0.05);
                buffed++;
            }
        }

        serverLevel.playSound(
                null,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                ModSoundsV2.V5_ALTAR_RITUAL.get(),
                SoundSource.HOSTILE,
                0.78F,
                1.08F + this.random.nextFloat() * 0.10F);
        serverLevel.sendParticles(
                VIOLET_GOO_DUST,
                this.getX(),
                this.getY() + 1.4,
                this.getZ(),
                12,
                0.55,
                0.4,
                0.55,
                0.05);
        return buffed;
    }

    /** Lobs an arched glossy crimson goo orb toward {@code target}. */
    void lobCrimsonGooOrb(ServerLevel serverLevel, LivingEntity target) {
        this.censerSwingTicks = CENSER_SWING_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_CENSER_CAST);

        Item gooBallItem = cachedGooBallItem;
        if (gooBallItem == null) {
            gooBallItem = BuiltInRegistries.ITEM.getOptional(ModIds.id(ModIds.LATEX_GOO_BALL))
                    .orElse(Items.SLIME_BALL);
            cachedGooBallItem = gooBallItem;
        }
        LatexGooProjectileEntity orb =
                new LatexGooProjectileEntity(serverLevel, this, new ItemStack(gooBallItem));
        orb.setGooColorArgb(CRIMSON_GOO_ORB_ARGB);
        orb.setPos(this.getX(), this.getEyeY() - 0.12, this.getZ());

        double dx = target.getX() - this.getX();
        double dy = (target.getY() + target.getBbHeight() * 0.5) - orb.getY();
        double dz = target.getZ() - this.getZ();
        double horiz = Math.hypot(dx, dz);
        orb.shoot(dx, dy + horiz * 0.16, dz, 1.32F, 3.2F);
        serverLevel.addFreshEntity(orb);

        serverLevel.playSound(
                null,
                this.getX(),
                this.getEyeY(),
                this.getZ(),
                ModSoundsV2.TANK_SPLASH_BLACK.get(),
                SoundSource.HOSTILE,
                0.78F,
                1.18F + this.random.nextFloat() * 0.16F);
        serverLevel.sendParticles(
                CRIMSON_RITE_DUST,
                this.getX(),
                this.getEyeY() - 0.1,
                this.getZ(),
                8,
                0.28,
                0.25,
                0.28,
                0.05);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_CENSER_CAST) {
            this.censerSwingTicks = CENSER_SWING_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    public boolean isHymnCasting() {
        return this.entityData.get(DATA_HYMN_CASTING);
    }

    public void setHymnCasting(boolean casting) {
        setBoolData(DATA_HYMN_CASTING, casting);
    }

    public boolean isOrbCasting() {
        return this.entityData.get(DATA_ORB_CASTING);
    }

    public void setOrbCasting(boolean casting) {
        setBoolData(DATA_ORB_CASTING, casting);
    }

    public float getHymnProgress(float partialTick) {
        return Mth.lerp(partialTick, this.prevHymnAnim, this.hymnAnim);
    }

    public float getOrbProgress(float partialTick) {
        return Mth.lerp(partialTick, this.prevOrbAnim, this.orbAnim);
    }

    public float getCenserSwingProgress(float partialTick) {
        if (this.censerSwingTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.censerSwingTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) CENSER_SWING_TICKS), 0.0F, 1.0F);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.CULTIST_CHANT.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 300;
    }

    @Override
    protected float getSoundVolume() {
        return 0.64F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.VACBED_HISS.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V7_WRAITH_CHIME.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GOO_RAIN_SPLASH.get(), 0.24F, 0.84F + this.random.nextFloat() * 0.14F);
    }

    /**
     * Ranged liturgical caster AI: keeps optimal 6–16 block spacing, retreats if pressured at
     * point-blank range, periodically chants Hymn of the Lattice to empower nearby fanatic allies,
     * and lobs glossy crimson goo orbs at foes.
     */
    private static final class ChoristerLiturgicalGoal extends Goal {
        private static final double RETREAT_DIST_SQ = 20.25; // 4.5 blocks
        private static final double MAX_RANGE_SQ = 484.0; // 22 blocks
        private static final double IDEAL_DIST_SQ = 144.0; // 12 blocks

        private final FanaticChoristerEntity chorister;
        private int orbCooldown = 30;
        private int hymnCooldown = 50;
        private int castWindup;
        private boolean castingHymn;
        private int repathTicks;

        private ChoristerLiturgicalGoal(FanaticChoristerEntity chorister) {
            this.chorister = chorister;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.chorister.getTarget();
            return target != null && target.isAlive() && this.chorister.distanceToSqr(target) <= 1024.0;
        }

        @Override
        public boolean canContinueToUse() {
            LivingEntity target = this.chorister.getTarget();
            return target != null && target.isAlive() && this.chorister.distanceToSqr(target) <= 1156.0;
        }

        @Override
        public void start() {
            this.repathTicks = 0;
        }

        @Override
        public void tick() {
            LivingEntity target = this.chorister.getTarget();
            if (target == null) {
                return;
            }
            this.chorister.getLookControl().setLookAt(target, 30.0F, 30.0F);

            if (this.orbCooldown > 0) {
                this.orbCooldown--;
            }
            if (this.hymnCooldown > 0) {
                this.hymnCooldown--;
            }

            if (this.castWindup > 0) {
                this.chorister.getNavigation().stop();
                this.castWindup--;
                if (this.castWindup == 0 && this.chorister.level() instanceof ServerLevel serverLevel) {
                    if (this.castingHymn) {
                        this.chorister.castHymnOfTheLattice(serverLevel);
                        this.chorister.setHymnCasting(false);
                        this.hymnCooldown = 135 + this.chorister.getRandom().nextInt(36);
                    } else {
                        this.chorister.lobCrimsonGooOrb(serverLevel, target);
                        this.chorister.setOrbCasting(false);
                        this.orbCooldown = 55 + this.chorister.getRandom().nextInt(26);
                    }
                }
                return;
            }

            double distSq = this.chorister.distanceToSqr(target);
            boolean hasLos = this.chorister.getSensing().hasLineOfSight(target);

            if (this.hymnCooldown <= 0 && this.chorister.level() instanceof ServerLevel serverLevel) {
                this.castingHymn = true;
                this.castWindup = 20;
                this.chorister.setHymnCasting(true);
                serverLevel.playSound(
                        null,
                        this.chorister.getX(),
                        this.chorister.getEyeY(),
                        this.chorister.getZ(),
                        ModSoundsV2.CULTIST_CHANT.get(),
                        SoundSource.HOSTILE,
                        0.86F,
                        0.98F + this.chorister.getRandom().nextFloat() * 0.12F);
                return;
            }

            if (this.orbCooldown <= 0 && hasLos && distSq <= MAX_RANGE_SQ) {
                this.castingHymn = false;
                this.castWindup = 14;
                this.chorister.setOrbCasting(true);
                return;
            }

            if (--this.repathTicks <= 0) {
                this.repathTicks = 10;
                if (distSq < RETREAT_DIST_SQ) {
                    double dx = this.chorister.getX() - target.getX();
                    double dz = this.chorister.getZ() - target.getZ();
                    double len = Math.max(0.1, Math.hypot(dx, dz));
                    double rx = this.chorister.getX() + (dx / len) * 6.0;
                    double rz = this.chorister.getZ() + (dz / len) * 6.0;
                    this.chorister.getNavigation().moveTo(rx, this.chorister.getY(), rz, 1.05);
                } else if (distSq > IDEAL_DIST_SQ || !hasLos) {
                    this.chorister.getNavigation().moveTo(target, 1.0);
                } else {
                    this.chorister.getNavigation().stop();
                }
            }
        }

        @Override
        public void stop() {
            this.castWindup = 0;
            this.chorister.setHymnCasting(false);
            this.chorister.setOrbCasting(false);
            this.chorister.getNavigation().stop();
        }
    }
}
