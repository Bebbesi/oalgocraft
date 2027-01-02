package com.latexcraft.v3.mob.aqua.benthic;

import com.latexcraft.ModIds;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.tags.DamageTypeTags;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.RandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.phys.Vec3;

/**
 * Thermal Vent Pup ({@code latexcraft:v3_thermal_vent_pup}): fire-immune and molten-latex-immune
 * hydrothermal chimney crustacean-amphibian ({@code 26 HP}, neutral) crowned with 3 glowing amber
 * thermal vents.
 *
 * <p>Thrives along abyssal hydrothermal chimneys, submerged seabeds, and molten black-latex vents.
 * Neutral unless provoked (defends with a scalding hydrothermal steam puff), and loves being fed
 * {@code raw_vulcanite} or {@code vulcanite_dust} in exchange for brief Fire Resistance. Strictly
 * dedicated-server safe &amp; zero-GC hot path.
 */
public final class ThermalVentPupEntity extends PathfinderMob {

    public static final String ENTITY_ID = "v3_thermal_vent_pup";

    public static final double MAX_HEALTH = 26.0;
    public static final double ARMOR = 6.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double ATTACK_DAMAGE = 5.0;
    public static final double FOLLOW_RANGE = 18.0;
    public static final double KNOCKBACK_RESISTANCE = 0.45;

    public static final int VENT_PUFF_ANIM_TICKS = 16;

    private static final byte EVENT_VENT_PUFF = 5;

    private static final Identifier RAW_VULCANITE_ID = ModIds.id("raw_vulcanite");
    private static final Identifier VULCANITE_DUST_ID = ModIds.id("vulcanite_dust");

    private static final DustParticleOptions VENT_AMBER_DUST =
            new DustParticleOptions(0xF09B2A, 0.78F);
    private static final DustParticleOptions VENT_GOLD_DUST =
            new DustParticleOptions(0xF6C652, 0.68F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(ThermalVentPupEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_VENT_PRESSURE =
            SynchedEntityData.defineId(ThermalVentPupEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private int ventPuffTicks;
    private int steamCooldownTicks;
    private int happyTicks;

    public ThermalVentPupEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 7;
        this.setPathfindingMalus(PathType.WATER, 0.0F);
        this.setPathfindingMalus(PathType.WATER_BORDER, 0.0F);
        this.setPathfindingMalus(PathType.LAVA, 0.0F);
        this.setPathfindingMalus(PathType.FIRE_IN_NEIGHBOR, 0.0F);
        this.setPathfindingMalus(PathType.FIRE, 0.0F);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.STEP_HEIGHT, 1.0);
    }

    /** Returns {@code true} for any fluid — water, liquid latex, liquid goo, lava, or molten black latex. */
    public static boolean isNavigableFluid(FluidState fs) {
        return fs != null && !fs.isEmpty();
    }

    /** Checks whether an item is a favorite vulcanite treat for the Thermal Vent Pup. */
    public static boolean isVulcaniteTreat(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return RAW_VULCANITE_ID.equals(key) || VULCANITE_DUST_ID.equals(key);
    }

    /** Hydrothermal seabed, chimney, and molten-vent tolerant spawn predicate. */
    public static boolean checkThermalVentPupSpawnRules(
            EntityType<ThermalVentPupEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null) {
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
        FluidState atPos = level.getFluidState(pos);
        return isNavigableFluid(atPos) || level.getBlockState(pos).isAir();
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_IN_LIQUID, Boolean.FALSE);
        builder.define(DATA_VENT_PRESSURE, 0.25F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new MeleeAttackGoal(this, 1.15, true));
        this.goalSelector.addGoal(3, new ThermalChimneyPatrolGoal(this));
        this.goalSelector.addGoal(5, new RandomStrollGoal(this, 0.90));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 12.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));

        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
    }

    /** Completely immune to fire, lava, magma, and Molten Black Latex vulcanizing heat. */
    @Override
    public boolean fireImmune() {
        return true;
    }

    @Override
    public boolean canBreatheUnderFluid(Fluid fluid) {
        return true;
    }

    @Override
    public boolean shouldTakeDrowningDamage() {
        return false;
    }

    @Override
    protected int decreaseAirSupply(int currentAir) {
        return currentAir;
    }

    @Override
    public boolean isPushedByFluid() {
        return false;
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isInAnyLiquid() {
        if (this.isInWater() || this.isInLava()) {
            return true;
        }
        Level lvl = this.level();
        this.probePos.set(Mth.floor(this.getX()), Mth.floor(this.getY() + 0.22), Mth.floor(this.getZ()));
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return false;
        }
        return isNavigableFluid(lvl.getFluidState(this.probePos));
    }

    public boolean isSyncedInLiquid() {
        return this.entityData.get(DATA_IN_LIQUID);
    }

    public float getVentPressure() {
        return Math.clamp(this.entityData.get(DATA_VENT_PRESSURE), 0.0F, 1.0F);
    }

    public void setVentPressure(float pressure) {
        float clamped = Math.clamp(pressure, 0.0F, 1.0F);
        float quantized = Math.round(clamped * 4.0F) * 0.25F;
        if (Math.abs(this.entityData.get(DATA_VENT_PRESSURE) - quantized) >= 0.01F) {
            this.entityData.set(DATA_VENT_PRESSURE, quantized);
        }
    }

    public float getVentPuffProgress(float partialTick) {
        if (this.ventPuffTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.ventPuffTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) VENT_PUFF_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_VENT_PUFF) {
            this.ventPuffTicks = VENT_PUFF_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        if (source.is(DamageTypeTags.IS_FIRE) || source.is(DamageTypeTags.BURN_FROM_STEPPING)) {
            return false;
        }
        boolean hurt = super.hurtServer(level, source, amount);
        if (hurt && this.steamCooldownTicks <= 0) {
            this.steamCooldownTicks = 60;
            this.ventPuffTicks = VENT_PUFF_ANIM_TICKS;
            setVentPressure(1.0F);
            level.broadcastEntityEvent(this, EVENT_VENT_PUFF);
            this.playSound(ModSoundsV2.GOO_VENT_HISS.get(), 0.62F, 1.24F + this.random.nextFloat() * 0.14F);
            if (source.getEntity() instanceof LivingEntity attacker && this.distanceToSqr(attacker) <= 12.25) {
                attacker.igniteForSeconds(2.5F);
            }
            if (level.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                level.sendParticles(
                        VENT_AMBER_DUST,
                        this.getX(),
                        this.getY() + 0.58,
                        this.getZ(),
                        6,
                        0.32,
                        0.22,
                        0.32,
                        0.05
                );
            }
        }
        return hurt;
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        boolean hit = super.doHurtTarget(serverLevel, target);
        if (hit && target instanceof LivingEntity living) {
            living.igniteForSeconds(2.5F);
            this.ventPuffTicks = VENT_PUFF_ANIM_TICKS;
            serverLevel.broadcastEntityEvent(this, EVENT_VENT_PUFF);
            this.playSound(ModSoundsV2.GOO_VENT_HISS.get(), 0.58F, 1.28F);
        }
        return hit;
    }

    @Override
    protected InteractionResult mobInteract(Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (!isVulcaniteTreat(stack)) {
            return super.mobInteract(player, hand);
        }
        if (this.level().isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!player.getAbilities().instabuild) {
            stack.shrink(1);
        }
        this.heal(6.0F);
        this.happyTicks = 100;
        this.ventPuffTicks = VENT_PUFF_ANIM_TICKS;
        setVentPressure(1.0F);
        player.addEffect(new MobEffectInstance(MobEffects.FIRE_RESISTANCE, 300, 0, false, true, true));
        this.playSound(ModSoundsV2.V4_PUP_SQUEAK.get(), 0.62F, 1.15F);
        if (this.level() instanceof ServerLevel sl) {
            sl.broadcastEntityEvent(this, EVENT_VENT_PUFF);
            sl.sendParticles(ParticleTypes.HEART, this.getX(), this.getY() + 0.62, this.getZ(), 4, 0.25, 0.18, 0.25, 0.02);
            sl.sendParticles(VENT_GOLD_DUST, this.getX(), this.getY() + 0.55, this.getZ(), 6, 0.28, 0.20, 0.28, 0.03);
        }
        return InteractionResult.CONSUME;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }
        if (this.ventPuffTicks > 0) {
            this.ventPuffTicks--;
        }
        if (!this.level().isClientSide()) {
            if (this.steamCooldownTicks > 0) {
                this.steamCooldownTicks--;
            }
            if (this.happyTicks > 0) {
                this.happyTicks--;
            }
            if ((this.tickCount % 5) == 0) {
                boolean liquid = isInAnyLiquid();
                if (this.entityData.get(DATA_IN_LIQUID) != liquid) {
                    this.entityData.set(DATA_IN_LIQUID, liquid);
                }
                float cycle = 0.30F + 0.30F * (0.5F + 0.5F * Mth.sin(this.tickCount * 0.06F));
                float desired = (this.happyTicks > 0 || this.getTarget() != null) ? 1.0F : cycle;
                setVentPressure(desired);
            }
            if (isSyncedInLiquid() && !this.onGround()) {
                Vec3 v = this.getDeltaMovement();
                this.setDeltaMovement(v.x, Math.min(v.y, -0.04), v.z);
            }
        } else {
            int interval = getVentPressure() > 0.75F ? 4 : 11;
            if ((this.tickCount % interval) == 0) {
                boolean inLiquid = isSyncedInLiquid();
                this.level().addParticle(
                        ((this.tickCount / interval) & 1) == 0 ? VENT_AMBER_DUST : VENT_GOLD_DUST,
                        this.getX() + (this.random.nextDouble() - 0.5) * 0.38,
                        this.getY() + 0.56,
                        this.getZ() + (this.random.nextDouble() - 0.5) * 0.38,
                        0.0,
                        0.032,
                        0.0
                );
                if (inLiquid) {
                    this.level().addParticle(
                            ParticleTypes.BUBBLE,
                            this.getX() + (this.random.nextDouble() - 0.5) * 0.30,
                            this.getY() + 0.58,
                            this.getZ() + (this.random.nextDouble() - 0.5) * 0.30,
                            0.0,
                            0.06,
                            0.0
                    );
                }
            }
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.GOO_VENT_HISS.get();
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
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.V4_PUP_SQUEAK.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.V9_MAGMA_SALAMANDER_HISS.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSoundsV2.GRATE_CLANK.get(), 0.18F, 1.38F + this.random.nextFloat() * 0.16F);
    }

    @Override
    protected float getSoundVolume() {
        return 0.58F;
    }

    /** Hydrothermal seabed &amp; chimney swimming/foraging patrol when submerged. */
    private static final class ThermalChimneyPatrolGoal extends Goal {
        private final ThermalVentPupEntity pup;
        private double targetX;
        private double targetZ;
        private int retargetTicks;

        private ThermalChimneyPatrolGoal(ThermalVentPupEntity pup) {
            this.pup = pup;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.pup.getTarget() == null && this.pup.isSyncedInLiquid();
        }

        @Override
        public boolean canContinueToUse() {
            return this.pup.getTarget() == null && this.pup.isSyncedInLiquid() && this.retargetTicks > 0;
        }

        @Override
        public void start() {
            pickTarget();
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            double dx = this.targetX - this.pup.getX();
            double dz = this.targetZ - this.pup.getZ();
            double dSq = dx * dx + dz * dz;
            if (dSq < 1.2 || this.pup.horizontalCollision) {
                pickTarget();
                return;
            }
            double len = Math.sqrt(dSq);
            double spd = 0.14;
            Vec3 cur = this.pup.getDeltaMovement();
            double nx = Mth.lerp(0.18, cur.x, (dx / len) * spd);
            double nz = Mth.lerp(0.18, cur.z, (dz / len) * spd);
            this.pup.setDeltaMovement(nx, cur.y, nz);
            float yaw = (float) (Mth.atan2(nz, nx) * (180.0 / Math.PI)) - 90.0F;
            this.pup.setYRot(yaw);
            this.pup.yBodyRot = yaw;
            this.pup.yHeadRot = yaw;
        }

        private void pickTarget() {
            RandomSource rand = this.pup.getRandom();
            double ang = rand.nextDouble() * Mth.TWO_PI;
            double dist = 3.0 + rand.nextDouble() * 5.0;
            this.targetX = this.pup.getX() + Math.cos(ang) * dist;
            this.targetZ = this.pup.getZ() + Math.sin(ang) * dist;
            this.retargetTicks = 45 + rand.nextInt(45);
        }
    }
}
