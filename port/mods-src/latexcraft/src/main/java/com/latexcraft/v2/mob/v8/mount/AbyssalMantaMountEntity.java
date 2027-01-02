package com.latexcraft.v2.mob.v8.mount;

import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v2.fluid.V2LiquidBlock;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import java.util.UUID;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.damagesource.DamageTypes;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.MoverType;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.PlayerRideable;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.control.FlyingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.navigation.FlyingPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.vehicle.DismountHelper;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.border.WorldBorder;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.common.Tags;
import org.jetbrains.annotations.Nullable;

/**
 * Abyssal Manta Mount ({@code latexcraft:abyssal_manta_mount}): bioluminescent aquatic &amp;
 * cliff-gliding rideable manta ({@code 40 HP}) capable of swimming in full 3D through vanilla
 * water, black/white liquid latex, and liquid goo while keeping its rider breathing cleanly, AND
 * flaring its wide wings to glide smoothly off cliffs with zero fall damage for mount or rider.
 * Summonable via {@code latexcraft:abyssal_manta_lure}.
 */
public final class AbyssalMantaMountEntity extends PathfinderMob implements PlayerRideable {
    public static final String ENTITY_ID = "abyssal_manta_mount";

    public static final double MAX_HEALTH = 40.0;
    public static final double ARMOR = 4.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FLYING_SPEED = 0.44;
    public static final double WATER_MOVEMENT_EFFICIENCY = 1.0;
    public static final double STEP_HEIGHT = 1.0;
    public static final double KNOCKBACK_RESISTANCE = 0.40;
    public static final double SAFE_FALL_DISTANCE = 64.0;
    public static final double FALL_DAMAGE_MULTIPLIER = 0.0;
    public static final double FOLLOW_RANGE = 22.0;

    public static final float TREAT_HEAL_AMOUNT = 8.0F;
    private static final int WING_HOP_COOLDOWN = 18;
    private static final double WING_HOP_VELOCITY_Y = 0.58;

    private static final String TAG_OWNER_UUID = "OwnerUUID";
    private static final String TAG_SUMMONED_MOUNT = "SummonedMount";

    private static final DustParticleOptions ABYSSAL_CYAN_DUST =
            new DustParticleOptions(0x38E2F4, 0.85F);
    private static final DustParticleOptions ABYSSAL_VIOLET_DUST =
            new DustParticleOptions(0xC664EC, 0.78F);

    private static final EntityDataAccessor<Boolean> DATA_IN_LIQUID =
            SynchedEntityData.defineId(AbyssalMantaMountEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_GLIDING =
            SynchedEntityData.defineId(AbyssalMantaMountEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_SPRINTING =
            SynchedEntityData.defineId(AbyssalMantaMountEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_BANK_ROLL =
            SynchedEntityData.defineId(AbyssalMantaMountEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Float> DATA_PITCH_TILT =
            SynchedEntityData.defineId(AbyssalMantaMountEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private final BlockPos.MutableBlockPos dismountPos = new BlockPos.MutableBlockPos();

    private double cachedSurfaceY = Double.NaN;
    private float prevRideYaw;
    private int wingHopCooldownTicks;
    private @Nullable UUID ownerUuid;
    private boolean summonedMount;
    private boolean registryVerified;

    public AbyssalMantaMountEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 0;
        this.moveControl = new FlyingMoveControl<>(this, 20, true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.WATER_MOVEMENT_EFFICIENCY, WATER_MOVEMENT_EFFICIENCY)
                .add(Attributes.STEP_HEIGHT, STEP_HEIGHT)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.SAFE_FALL_DISTANCE, SAFE_FALL_DISTANCE)
                .add(Attributes.FALL_DAMAGE_MULTIPLIER, FALL_DAMAGE_MULTIPLIER)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    /** Returns {@code true} for vanilla water and all V2 latex/goo fluids (never lava or foreign modded fluids). */
    public static boolean isSwimmableFluid(@Nullable FluidState fs) {
        if (fs == null || fs.isEmpty() || fs.is(Tags.Fluids.LAVA) || fs.is(FluidTags.LAVA)) {
            return false;
        }
        return ModFluidsV2.isAnyV2Fluid(fs.getType()) || fs.is(FluidTags.WATER);
    }

    /** Zero-GC aquatic/lagoon spawn check supporting water, black/white liquid latex, and liquid goo. */
    public static boolean checkMantaMountSpawnRules(
            EntityType<AbyssalMantaMountEntity> entityType,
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
        if (isSwimmableFluid(level.getFluidState(pos))) {
            return true;
        }
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos checkPos = SPAWN_CHECK_POS.get();
        checkPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos)) {
            return false;
        }
        return isSwimmableFluid(level.getFluidState(checkPos));
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        FlyingPathNavigation nav = new FlyingPathNavigation(this, level);
        nav.setCanOpenDoors(false);
        nav.setCanFloat(true);
        return nav;
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_IN_LIQUID, Boolean.FALSE);
        builder.define(DATA_GLIDING, Boolean.FALSE);
        builder.define(DATA_SPRINTING, Boolean.FALSE);
        builder.define(DATA_BANK_ROLL, 0.0F);
        builder.define(DATA_PITCH_TILT, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(2, new AbyssalMantaPatrolGoal(this));
    }

    // -------------------------------------------------------------------------
    // Synced State Accessors
    // -------------------------------------------------------------------------

    public boolean isSyncedInLiquid() {
        return Boolean.TRUE.equals(this.entityData.get(DATA_IN_LIQUID));
    }

    private void setSyncedInLiquid(boolean inLiquid) {
        if (this.isSyncedInLiquid() != inLiquid) {
            this.entityData.set(DATA_IN_LIQUID, inLiquid);
        }
    }

    public boolean isGliding() {
        return Boolean.TRUE.equals(this.entityData.get(DATA_GLIDING));
    }

    private void setGliding(boolean gliding) {
        if (this.isGliding() != gliding) {
            this.entityData.set(DATA_GLIDING, gliding);
        }
    }

    public boolean isMountSprinting() {
        return Boolean.TRUE.equals(this.entityData.get(DATA_SPRINTING));
    }

    private void setMountSprinting(boolean sprinting) {
        if (this.isMountSprinting() != sprinting) {
            this.entityData.set(DATA_SPRINTING, sprinting);
        }
    }

    public float getBankRoll() {
        float val = this.entityData.get(DATA_BANK_ROLL);
        return Float.isFinite(val) ? Math.clamp(val, -MountPhysicsV8Math.MAX_BANK_ROLL, MountPhysicsV8Math.MAX_BANK_ROLL) : 0.0F;
    }

    private void setBankRoll(float roll) {
        float clamped = Float.isFinite(roll)
                ? Math.clamp(roll, -MountPhysicsV8Math.MAX_BANK_ROLL, MountPhysicsV8Math.MAX_BANK_ROLL)
                : 0.0F;
        float quantized = Math.round(clamped * 20.0F) * 0.05F;
        if (Math.abs(this.entityData.get(DATA_BANK_ROLL) - quantized) >= 0.025F) {
            this.entityData.set(DATA_BANK_ROLL, quantized);
        }
    }

    public float getPitchTilt() {
        float val = this.entityData.get(DATA_PITCH_TILT);
        return Float.isFinite(val) ? Math.clamp(val, -MountPhysicsV8Math.MAX_PITCH_TILT, MountPhysicsV8Math.MAX_PITCH_TILT) : 0.0F;
    }

    private void setPitchTilt(float tilt) {
        float clamped = Float.isFinite(tilt)
                ? Math.clamp(tilt, -MountPhysicsV8Math.MAX_PITCH_TILT, MountPhysicsV8Math.MAX_PITCH_TILT)
                : 0.0F;
        float quantized = Math.round(clamped * 20.0F) * 0.05F;
        if (Math.abs(this.entityData.get(DATA_PITCH_TILT) - quantized) >= 0.025F) {
            this.entityData.set(DATA_PITCH_TILT, quantized);
        }
    }

    public @Nullable UUID getOwnerUuid() {
        return this.ownerUuid;
    }

    public void bindOwner(@Nullable UUID uuid, boolean summoned) {
        this.ownerUuid = uuid;
        this.summonedMount = summoned;
        if (summoned || uuid != null) {
            this.setPersistenceRequired();
        }
    }

    public boolean isSummonedMount() {
        return this.summonedMount;
    }

    // -------------------------------------------------------------------------
    // Fluid, Air & Fall Immunities
    // -------------------------------------------------------------------------

    /** Zero-GC probe detecting vanilla water or any V2 latex/goo fluid around the manta body. */
    public boolean isInAnyLiquid() {
        if (this.isInWater()) {
            return true;
        }
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int by = Mth.floor(this.getY() + 0.32);
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return false;
        }
        return isSwimmableFluid(lvl.getFluidState(this.probePos));
    }

    @Override
    public boolean canBreatheUnderwater() {
        return true;
    }

    @Override
    public boolean isPushedByFluid(Fluid fluid) {
        return false;
    }

    @Override
    public void makeStuckInBlock(BlockState state, Vec3 motionMultiplier) {
        if (state != null && (state.getBlock() instanceof V2LiquidBlock
                || ModFluidsV2.isAnyV2Fluid(state.getFluidState().getType()))) {
            return;
        }
        super.makeStuckInBlock(state, motionMultiplier);
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Gliding abyssal manta never suffers fall damage.
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        if (amount <= V2LiquidBlock.GOO_HAZARD_DAMAGE
                && source.is(DamageTypes.MAGIC)
                && this.isInAnyLiquid()) {
            return false;
        }
        return super.hurtServer(level, source, amount);
    }

    // -------------------------------------------------------------------------
    // Lifecycle, Healing & Riding Interaction
    // -------------------------------------------------------------------------

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.wingHopCooldownTicks > 0) {
            this.wingHopCooldownTicks--;
        }
        if (this.getAirSupply() < this.getMaxAirSupply()) {
            this.setAirSupply(this.getMaxAirSupply());
        }

        boolean inLiquid = this.isInAnyLiquid();
        boolean ridden = this.hasControllingPassenger();
        boolean gliding = !inLiquid && !this.onGround();

        if (!this.level().isClientSide()) {
            if (this.summonedMount
                    && this.ownerUuid != null
                    && (!this.registryVerified || (this.tickCount % 100) == 0)
                    && this.level() instanceof ServerLevel serverLevel) {
                SummonedMountRegistryV8SavedData registry = SummonedMountRegistryV8SavedData.get(serverLevel);
                this.registryVerified = true;
                if (registry != null && registry.reconcileOnLoad(
                        this.ownerUuid,
                        MountSummonItem.MountKind.ABYSSAL_MANTA_MOUNT,
                        this.getUUID())) {
                    this.ejectPassengers();
                    this.discard();
                    return;
                }
            }
            if (this.hasEffect(MobEffects.SLOWNESS)) {
                this.removeEffect(MobEffects.SLOWNESS);
            }
            this.setSyncedInLiquid(inLiquid);
            this.setGliding(gliding);
            if (!ridden) {
                this.setNoGravity(inLiquid || !this.onGround());
                this.setMountSprinting(false);
                this.setPitchTilt(0.0F);
            }
        } else {
            int interval = (gliding || this.isMountSprinting()) ? 4 : 12;
            if ((this.tickCount % interval) == 0 && (gliding || inLiquid || this.random.nextInt(2) == 0)) {
                double rx = (this.random.nextDouble() - 0.5) * 1.65;
                double rz = (this.random.nextDouble() - 0.5) * 1.35;
                this.level().addParticle(
                        ((this.tickCount / interval) & 1) == 0 ? ABYSSAL_CYAN_DUST : ABYSSAL_VIOLET_DUST,
                        this.getX() + rx,
                        this.getY() + 0.25,
                        this.getZ() + rz,
                        0.0,
                        inLiquid ? 0.015 : -0.015,
                        0.0
                );
            }
        }
    }

    /** Returns {@code true} if this manta mount is unowned or bonded to {@code playerUuid}. */
    public boolean isOwnedByOrUnowned(@Nullable UUID playerUuid) {
        return this.ownerUuid == null || (playerUuid != null && this.ownerUuid.equals(playerUuid));
    }

    @Override
    protected InteractionResult mobInteract(Player player, InteractionHand hand) {
        if (!this.isOwnedByOrUnowned(player.getUUID())) {
            if (!this.level().isClientSide()) {
                player.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.mount.not_owner",
                        "This %s is bonded to another rider.",
                        this.getDisplayName()
                ).withStyle(ChatFormatting.RED));
            }
            return InteractionResult.FAIL;
        }
        ItemStack held = player.getItemInHand(hand);
        if (player.isSecondaryUseActive() && isHealingTreat(held) && this.getHealth() < this.getMaxHealth()) {
            if (this.level() instanceof ServerLevel serverLevel) {
                this.heal(TREAT_HEAL_AMOUNT);
                if (!player.getAbilities().instabuild) {
                    held.shrink(1);
                }
                serverLevel.playSound(
                        null, this.getX(), this.getY(), this.getZ(),
                        ModSoundsV2.GOO_HEAL_PULSE.get(), SoundSource.NEUTRAL, 0.70F, 1.24F
                );
                serverLevel.sendParticles(
                        ABYSSAL_CYAN_DUST,
                        this.getX(), this.getY() + 0.55, this.getZ(),
                        12, 0.55, 0.25, 0.55, 0.04
                );
                player.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.mount.healed",
                        "%s restored (%s/%s HP).",
                        this.getDisplayName(),
                        Math.round(this.getHealth()),
                        Math.round(this.getMaxHealth())
                ).withStyle(ChatFormatting.AQUA));
            }
            return InteractionResult.SUCCESS;
        }

        if (!player.isSecondaryUseActive() && this.isAlive() && !player.isSpectator() && this.getPassengers().isEmpty()) {
            if (!this.level().isClientSide()) {
                if (this.ownerUuid == null) {
                    this.bindOwner(player.getUUID(), this.summonedMount);
                }
                this.prevRideYaw = this.getYRot();
                player.setYRot(this.getYRot());
                player.startRiding(this);
            }
            return InteractionResult.SUCCESS;
        }
        return super.mobInteract(player, hand);
    }

    public static boolean isHealingTreat(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        if (key == null || !ModIdsV2.MOD_ID.equals(key.getNamespace())) {
            return false;
        }
        String path = key.getPath();
        return ModIdsV2.GLOWING_LATEX_CORAL_FAN.equals(path)
                || ModIds.LATEX_SHEET.equals(path)
                || ModIdsV2.PROCESSED_LATEX_ORB.equals(path);
    }

    // -------------------------------------------------------------------------
    // Zero-GC 3D Aquatic Swimming + Smooth Cliff-Glide Riding
    // -------------------------------------------------------------------------

    @Override
    public @Nullable LivingEntity getControllingPassenger() {
        Entity first = this.getFirstPassenger();
        return (first instanceof Player player) ? player : null;
    }

    private static boolean isRiderPressingJump(Player player) {
        if (player.isJumping()) {
            return true;
        }
        return player instanceof ServerPlayer sp && sp.getLastClientInput().jump();
    }

    @Override
    protected Vec3 getRiddenInput(Player player, Vec3 travelVector) {
        if (this.isInAnyLiquid()) {
            return MountPhysicsV8Math.resolveMantaAquaticInput(
                    player.xxa,
                    player.zza,
                    player.getXRot(),
                    isRiderPressingJump(player),
                    false
            );
        }
        if (!this.onGround()) {
            return MountPhysicsV8Math.resolveMantaGlideInput(player.xxa, player.zza);
        }
        return MountPhysicsV8Math.resolveMantaGroundInput(player.xxa, player.zza);
    }

    @Override
    protected float getRiddenSpeed(Player player) {
        boolean sprinting = player.isSprinting() && player.zza > 0.05F;
        if (this.isInAnyLiquid()) {
            return (float) (sprinting
                    ? MountPhysicsV8Math.MANTA_AQUATIC_SPRINT_SPEED
                    : MountPhysicsV8Math.MANTA_AQUATIC_BASE_SPEED);
        }
        if (!this.onGround()) {
            return (float) (sprinting
                    ? MountPhysicsV8Math.MANTA_GLIDE_SPRINT_SPEED
                    : MountPhysicsV8Math.MANTA_GLIDE_BASE_SPEED);
        }
        return (float) MountPhysicsV8Math.MANTA_GROUND_SKIM_SPEED;
    }

    @Override
    protected void tickRidden(Player player, Vec3 travelVector) {
        super.tickRidden(player, travelVector);
        float prevYaw = this.prevRideYaw;
        float nextYaw = MountPhysicsV8Math.computeSmoothYawStep(this.getYRot(), player.getYRot(), 0.30F);
        boolean inLiquid = this.isInAnyLiquid();
        boolean gliding = !inLiquid && !this.onGround();
        float pitchDeg = (inLiquid || gliding) ? Math.clamp(player.getXRot(), -48.0F, 48.0F) : 0.0F;

        this.setRot(nextYaw, pitchDeg * 0.55F);
        this.yRotO = this.getYRot();
        this.yBodyRot = this.getYRot();
        this.yHeadRot = this.getYRot();
        this.prevRideYaw = nextYaw;

        // Protect rider from cliff-glide fall damage
        player.resetFallDistance();
        this.resetFallDistance();

        boolean sprinting = player.isSprinting() && player.zza > 0.05F;
        if (!this.level().isClientSide()) {
            this.setMountSprinting(sprinting);
            this.setBankRoll(MountPhysicsV8Math.computeMantaBankRoll(prevYaw, nextYaw, player.xxa));
            this.setPitchTilt(MountPhysicsV8Math.computeMantaPitchTilt(pitchDeg));

            // Keep rider breathing effortlessly while exploring deep water or liquid latex trenches
            if (inLiquid && (this.tickCount % 20) == 0) {
                MobEffectInstance existing = player.getEffect(MobEffects.WATER_BREATHING);
                if (existing == null || existing.getDuration() < 30) {
                    player.addEffect(new MobEffectInstance(
                            MobEffects.WATER_BREATHING, 60, 0, true, false, true));
                }
            }
        }

        // Shoreline / cliff-edge graceful wing-flap hop to launch into a glide
        if (this.isLocalInstanceAuthoritative()
                && this.onGround()
                && !inLiquid
                && this.wingHopCooldownTicks <= 0
                && isRiderPressingJump(player)) {
            Vec3 dm = this.getDeltaMovement();
            this.setDeltaMovement(dm.x, WING_HOP_VELOCITY_Y, dm.z);
            this.needsSync = true;
            this.setOnGround(false);
            this.wingHopCooldownTicks = WING_HOP_COOLDOWN;
            this.playSound(SoundEvents.PHANTOM_FLAP, 0.52F, 1.18F);
        }
    }

    @Override
    public void travel(Vec3 travelVector) {
        if (this.hasControllingPassenger() && this.isLocalInstanceAuthoritative()) {
            LivingEntity controller = this.getControllingPassenger();
            Player rider = (controller instanceof Player p) ? p : null;
            boolean inLiquid = this.isInAnyLiquid();

            if (inLiquid) {
                // Full 3D bioluminescent swim through water & V2 liquid latex/goo
                this.setNoGravity(true);
                float swimAccel = this.getSpeed() * 0.22F;
                this.moveRelative(swimAccel, travelVector);
                this.move(MoverType.SELF, this.getDeltaMovement());
                Vec3 dm = this.getDeltaMovement();
                this.setDeltaMovement(dm.x * 0.88, dm.y * 0.85, dm.z * 0.88);
                this.calculateEntityAnimation(false);
                return;
            }

            if (!this.onGround()) {
                // Smooth aerodynamic cliff-glide soaring!
                this.setNoGravity(false);
                float glideAccel = this.getSpeed() * 0.16F;
                this.moveRelative(glideAccel, travelVector);
                Vec3 dm = this.getDeltaMovement();
                float pitchDeg = rider != null ? rider.getXRot() : 0.0F;
                boolean sprinting = rider != null && rider.isSprinting();
                boolean forwardPressed = rider != null && rider.zza > 0.05F;
                double nextVy = MountPhysicsV8Math.computeMantaGlideVerticalVelocity(
                        dm.y, pitchDeg, sprinting, forwardPressed);
                this.setDeltaMovement(dm.x * 0.95, nextVy, dm.z * 0.95);
                this.move(MoverType.SELF, this.getDeltaMovement());
                this.calculateEntityAnimation(false);
                return;
            }

            // Ground shoreline skim
            this.setNoGravity(false);
            super.travel(travelVector);
            return;
        }

        // Unridden wild movement
        if (this.isInAnyLiquid()) {
            this.setNoGravity(true);
            this.moveRelative(0.055F, travelVector);
            this.move(MoverType.SELF, this.getDeltaMovement());
            Vec3 dm = this.getDeltaMovement();
            this.setDeltaMovement(dm.x * 0.86, dm.y * 0.82, dm.z * 0.86);
            this.calculateEntityAnimation(false);
            return;
        }
        super.travel(travelVector);
    }

    @Override
    public Vec3 getDismountLocationForPassenger(LivingEntity passenger) {
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int by = Mth.floor(this.getY());
        int bz = Mth.floor(this.getZ());
        for (int[] off : MountPhysicsV8Math.DISMOUNT_OFFSETS) {
            this.dismountPos.set(bx + off[0], by, bz + off[1]);
            if (lvl.isOutsideBuildHeight(this.dismountPos)
                    || !lvl.getWorldBorder().isWithinBounds(this.dismountPos)
                    || !lvl.isLoaded(this.dismountPos)) {
                continue;
            }
            Vec3 candidate = DismountHelper.findSafeDismountLocation(
                    passenger.getType(), lvl, this.dismountPos, true);
            if (candidate != null) {
                return candidate;
            }
        }
        return super.getDismountLocationForPassenger(passenger);
    }

    private double probeSurfaceY(double x, double z) {
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        Level lvl = this.level();
        int minY = lvl.getMinY();
        int maxY = lvl.getMaxY() - 1;
        if (minY + 1 > maxY
                || !lvl.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return Double.isFinite(this.cachedSurfaceY) ? this.cachedSurfaceY : this.getY();
        }
        int startY = Math.clamp(Mth.floor(this.getY()) + 6, minY + 1, maxY);
        int stopY = Math.max(minY, startY - 18);
        for (int y = startY; y >= stopY; y--) {
            this.probePos.set(bx, y, bz);
            if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
                break;
            }
            if (isSwimmableFluid(lvl.getFluidState(this.probePos)) || !lvl.getBlockState(this.probePos).isAir()) {
                this.cachedSurfaceY = y + 1.0;
                return this.cachedSurfaceY;
            }
        }
        this.cachedSurfaceY = this.getY();
        return this.cachedSurfaceY;
    }

    private static double clampToBorderX(Level level, double x) {
        WorldBorder border = level.getWorldBorder();
        double minX = border.getMinX() + 4.0;
        double maxX = border.getMaxX() - 4.0;
        return minX <= maxX ? Math.clamp(x, minX, maxX) : border.getCenterX();
    }

    private static double clampToBorderZ(Level level, double z) {
        WorldBorder border = level.getWorldBorder();
        double minZ = border.getMinZ() + 4.0;
        double maxZ = border.getMaxZ() - 4.0;
        return minZ <= maxZ ? Math.clamp(z, minZ, maxZ) : border.getCenterZ();
    }

    @Override
    protected boolean shouldDropLoot(ServerLevel level) {
        return !this.summonedMount && super.shouldDropLoot(level);
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired() && !this.summonedMount && this.ownerUuid == null;
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        if (this.ownerUuid != null) {
            output.putString(TAG_OWNER_UUID, this.ownerUuid.toString());
        }
        output.putBoolean(TAG_SUMMONED_MOUNT, this.summonedMount);
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        String rawUuid = input.getStringOr(TAG_OWNER_UUID, "");
        if (!rawUuid.isEmpty()) {
            try {
                this.ownerUuid = UUID.fromString(rawUuid);
            } catch (IllegalArgumentException ignored) {
                this.ownerUuid = null;
            }
        }
        this.summonedMount = input.getBooleanOr(TAG_SUMMONED_MOUNT, false);
        if (this.summonedMount || this.ownerUuid != null) {
            this.setPersistenceRequired();
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return this.isSyncedInLiquid() ? SoundEvents.DOLPHIN_SWIM : ModSoundsV2.SWOOPER_IDLE.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 320;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.50F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource source) {
        return ModSoundsV2.SWOOPER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.SWOOPER_DEATH.get();
    }

    /** Zero-GC graceful lagoon/surface patrol goal active only when unridden. */
    private static final class AbyssalMantaPatrolGoal extends Goal {
        private final AbyssalMantaMountEntity manta;
        private double anchorX;
        private double anchorZ;
        private float orbitAngle;
        private float orbitDir = 1.0F;
        private double orbitRadius = 8.0;
        private int retargetTicks;

        private AbyssalMantaPatrolGoal(AbyssalMantaMountEntity manta) {
            this.manta = manta;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return !this.manta.hasControllingPassenger();
        }

        @Override
        public boolean canContinueToUse() {
            return !this.manta.hasControllingPassenger();
        }

        @Override
        public void start() {
            this.anchorX = this.manta.getX();
            this.anchorZ = this.manta.getZ();
            this.orbitAngle = this.manta.random.nextFloat() * Mth.TWO_PI;
            this.orbitDir = this.manta.random.nextBoolean() ? 1.0F : -1.0F;
            this.orbitRadius = 6.5 + this.manta.random.nextDouble() * 5.0;
            this.retargetTicks = 0;
        }

        @Override
        public void tick() {
            this.retargetTicks--;
            this.orbitAngle += 0.045F * this.orbitDir;
            if (this.orbitAngle > Mth.TWO_PI) {
                this.orbitAngle -= Mth.TWO_PI;
            } else if (this.orbitAngle < 0.0F) {
                this.orbitAngle += Mth.TWO_PI;
            }

            if (this.retargetTicks <= 0) {
                this.retargetTicks = 24;
                if (this.manta.random.nextInt(6) == 0) {
                    this.orbitDir = -this.orbitDir;
                }
                Level lvl = this.manta.level();
                double targetX = clampToBorderX(lvl, this.anchorX + Mth.cos(this.orbitAngle) * this.orbitRadius);
                double targetZ = clampToBorderZ(lvl, this.anchorZ + Mth.sin(this.orbitAngle) * this.orbitRadius);

                double surfaceY = this.manta.probeSurfaceY(targetX, targetZ);
                double desiredY = surfaceY + Mth.sin(this.orbitAngle * 2.0F) * 1.4;
                double clampedY = MountPhysicsV8Math.clampPatrolAltitude(
                        desiredY, surfaceY, lvl.getMinY(), lvl.getMaxY());
                this.manta.getMoveControl().setWantedPosition(targetX, clampedY, targetZ, 0.85);
                this.manta.setBankRoll(this.orbitDir * 0.22F);
            }
        }
    }
}
