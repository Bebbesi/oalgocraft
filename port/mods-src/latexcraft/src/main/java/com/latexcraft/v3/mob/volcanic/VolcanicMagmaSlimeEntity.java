package com.latexcraft.v3.mob.volcanic;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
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
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;

/**
 * Volcanic Magma Slime ({@code latexcraft:v3_volcanic_magma_slime}, {@code 24 HP}, fire &amp;
 * Molten Black Latex immune).
 *
 * <p>Bouncing pitch-black molten-veined latex slime that hops rhythmically across volcanic terrain,
 * squashing elastically on landing and scattering brief hot ember particles (never griefing terrain
 * with lingering fire blocks).
 *
 * <p>Strictly dedicated-server safe and zero-GC in hot paths.
 */
public class VolcanicMagmaSlimeEntity extends Monster {

    public static final String ENTITY_ID = VolcanicMobsIds.V3_VOLCANIC_MAGMA_SLIME;

    public static final double MAX_HEALTH = 24.0;
    public static final double ARMOR = 3.0;
    public static final double MOVEMENT_SPEED = 0.27;
    public static final double ATTACK_DAMAGE = 5.0;
    public static final double KNOCKBACK_RESISTANCE = 0.20;
    public static final double FOLLOW_RANGE = 22.0;

    public static final int SQUASH_DURATION_TICKS = 10;

    private static final DustParticleOptions EMBER_AMBER_DUST = new DustParticleOptions(0xE67E24, 0.85F);
    private static final DustParticleOptions MOLTEN_CRIMSON_DUST = new DustParticleOptions(0xD82852, 0.78F);

    private static final EntityDataAccessor<Integer> DATA_SQUASH_TICKS =
            SynchedEntityData.defineId(VolcanicMagmaSlimeEntity.class, EntityDataSerializers.INT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private boolean wasOnGround = true;

    public VolcanicMagmaSlimeEntity(EntityType<? extends Monster> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 6;
        VolcanicImmunityHelper.configureVolcanicPathing(this);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.0);
    }

    public static boolean checkMagmaSlimeSpawnRules(
            EntityType<VolcanicMagmaSlimeEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        BlockPos.MutableBlockPos below = SPAWN_CHECK_POS.get().set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(below)) {
            return false;
        }
        if (level.getBlockState(below).getCollisionShape(level, below).isEmpty()) {
            return false;
        }
        return checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_SQUASH_TICKS, 0);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new VolcanicSlimeBounceGoal(this));
        this.goalSelector.addGoal(2, new MeleeAttackGoal(this, 1.10, false));
        this.goalSelector.addGoal(5, new WaterAvoidingRandomStrollGoal(this, 0.85));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
        this.targetSelector.addGoal(2, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public boolean fireImmune() {
        return true;
    }

    @Override
    public boolean isInvulnerableTo(ServerLevel level, DamageSource source) {
        return VolcanicImmunityHelper.isFireOrMoltenDamage(source) || super.isInvulnerableTo(level, source);
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return false;
    }

    public int getSquashTicks() {
        return Math.max(0, this.entityData.get(DATA_SQUASH_TICKS));
    }

    private void setSquashTicks(int ticks) {
        int clamped = Math.max(0, ticks);
        if (this.entityData.get(DATA_SQUASH_TICKS) != clamped) {
            this.entityData.set(DATA_SQUASH_TICKS, clamped);
        }
    }

    /** Normalized landing squash pulse in {@code [0..1]}. */
    public float getSquashProgress(float partialTick) {
        int ticks = getSquashTicks();
        if (ticks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) ticks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SQUASH_DURATION_TICKS), 0.0F, 1.0F);
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        boolean hit = super.doHurtTarget(serverLevel, target);
        if (hit && target instanceof LivingEntity living) {
            ModEffectsV2.applyBlackGooCoating(living, 120, 0);
            living.igniteForSeconds(2.0F);
            if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                serverLevel.sendParticles(
                        EMBER_AMBER_DUST,
                        living.getX(),
                        living.getY() + 0.50,
                        living.getZ(),
                        5, 0.25, 0.20, 0.25, 0.05
                );
            }
        }
        return hit;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        boolean grounded = this.onGround();

        if (!this.level().isClientSide()) {
            int sq = getSquashTicks();
            if (sq > 0) {
                setSquashTicks(sq - 1);
            }
            if (!this.wasOnGround && grounded) {
                setSquashTicks(SQUASH_DURATION_TICKS);
                if (this.level() instanceof ServerLevel serverLevel
                        && serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 40.0)) {
                    // Brief hot ember landing burst (zero lingering terrain fire)
                    serverLevel.sendParticles(
                            ParticleTypes.FLAME,
                            this.getX(),
                            this.getY() + 0.08,
                            this.getZ(),
                            3, 0.32, 0.06, 0.32, 0.025
                    );
                    serverLevel.sendParticles(
                            EMBER_AMBER_DUST,
                            this.getX(),
                            this.getY() + 0.10,
                            this.getZ(),
                            3, 0.35, 0.08, 0.35, 0.03
                    );
                }
            }
            this.wasOnGround = grounded;
            return;
        }

        // Client-side brief hot ember trail particles while bouncing or sliding
        boolean active = !grounded || getSquashTicks() > 0
                || this.getDeltaMovement().horizontalDistanceSqr() > 0.005;
        int stride = active ? 5 : 14;
        if ((this.tickCount % stride) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.65;
            double py = this.getY() + 0.08 + this.random.nextDouble() * 0.24;
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.65;
            if ((this.tickCount % (stride * 2)) == 0) {
                this.level().addParticle(ParticleTypes.FLAME, px, py, pz, 0.0, 0.018, 0.0);
            } else {
                DustParticleOptions dust = (this.tickCount & 4) == 0 ? EMBER_AMBER_DUST : MOLTEN_CRIMSON_DUST;
                this.level().addParticle(dust, px, py, pz, 0.0, 0.020, 0.0);
            }
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.DIM_AMBIENT_DRIP.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 290;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.46F;
    }

    @Override
    public float getVoicePitch() {
        return 0.84F + this.random.nextFloat() * 0.16F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.GOO_RAIN_SPLASH.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_SPLASH_BLACK.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        // Bouncing slime emits bounce SFX on hop rather than footstep spam
    }

    /** Rhythmic volcanic rubber-slime hopping goal toward target or current heading. */
    private static final class VolcanicSlimeBounceGoal extends Goal {
        private final VolcanicMagmaSlimeEntity slime;
        private int hopCooldown = 18;

        private VolcanicSlimeBounceGoal(VolcanicMagmaSlimeEntity slime) {
            this.slime = slime;
            this.setFlags(EnumSet.noneOf(Flag.class));
        }

        @Override
        public boolean canUse() {
            if (this.hopCooldown > 0) {
                this.hopCooldown--;
                return false;
            }
            return this.slime.onGround() && !this.slime.isInWater();
        }

        @Override
        public boolean canContinueToUse() {
            return false;
        }

        @Override
        public void start() {
            LivingEntity target = this.slime.getTarget();
            double vx;
            double vz;
            double hopY;
            if (target != null && target.isAlive()) {
                double dx = target.getX() - this.slime.getX();
                double dz = target.getZ() - this.slime.getZ();
                double len = Math.max(0.25, Math.hypot(dx, dz));
                vx = (dx / len) * 0.44;
                vz = (dz / len) * 0.44;
                hopY = 0.52;
                this.hopCooldown = 16 + this.slime.getRandom().nextInt(12);
            } else {
                Vec3 vel = this.slime.getDeltaMovement();
                double ang = this.slime.getRandom().nextDouble() * (Math.PI * 2.0);
                vx = vel.x * 0.4 + Math.cos(ang) * 0.24;
                vz = vel.z * 0.4 + Math.sin(ang) * 0.24;
                hopY = 0.44;
                this.hopCooldown = 28 + this.slime.getRandom().nextInt(26);
            }
            this.slime.setDeltaMovement(vx, hopY, vz);
            this.slime.playSound(
                    ModSounds.RUBBER_BOUNCE.get(),
                    0.46F,
                    0.82F + this.slime.getRandom().nextFloat() * 0.20F
            );
        }
    }
}
