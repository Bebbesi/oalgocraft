package com.latexcraft.v2.mob.v8.mount;

import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v2.fluid.V2LiquidBlock;
import com.latexcraft.v3.audio.LatexSoundThrottle;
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
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.damagesource.DamageTypes;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.PlayerRideableJumping;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.vehicle.DismountHelper;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;
import org.jetbrains.annotations.Nullable;

/**
 * Obsidian Velvet Steed ({@code latexcraft:obsidian_velvet_steed}): sleek obsidian-gold
 * rideable spirit-steed ({@code 44 HP}) featuring fast sprinting, charged high-jumping via
 * {@link PlayerRideableJumping}, full liquid-latex stride immunity (galloping straight across
 * black/white liquid latex and liquid goo surfaces without slowness or hazard damage), smooth
 * zero-GC WASD steering, and summon/recall support via {@code latexcraft:velvet_bridle_whistle}.
 */
public final class ObsidianVelvetSteedEntity extends PathfinderMob implements PlayerRideableJumping {
    public static final String ENTITY_ID = "obsidian_velvet_steed";

    public static final double MAX_HEALTH = 44.0;
    public static final double ARMOR = 6.0;
    public static final double MOVEMENT_SPEED = 0.36;
    public static final double JUMP_STRENGTH = 0.92;
    public static final double STEP_HEIGHT = 1.25;
    public static final double KNOCKBACK_RESISTANCE = 0.55;
    public static final double SAFE_FALL_DISTANCE = 10.0;
    public static final double FALL_DAMAGE_MULTIPLIER = 0.25;
    public static final double FOLLOW_RANGE = 20.0;

    public static final float TREAT_HEAL_AMOUNT = 8.0F;
    private static final int JUMP_COOLDOWN_DURATION = 8;
    private static final int REAR_ANIM_DURATION = 12;

    private static final String TAG_OWNER_UUID = "OwnerUUID";
    private static final String TAG_SUMMONED_MOUNT = "SummonedMount";

    private static final DustParticleOptions OBSIDIAN_GOLD_DUST =
            new DustParticleOptions(0xE8B85C, 0.82F);
    private static final DustParticleOptions VELVET_ROSE_DUST =
            new DustParticleOptions(0xD85CA8, 0.78F);

    private static final EntityDataAccessor<Boolean> DATA_SPRINTING =
            SynchedEntityData.defineId(ObsidianVelvetSteedEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_STRIDING_LATEX =
            SynchedEntityData.defineId(ObsidianVelvetSteedEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_REAR_ANIM =
            SynchedEntityData.defineId(ObsidianVelvetSteedEntity.class, EntityDataSerializers.FLOAT);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
    private final BlockPos.MutableBlockPos dismountPos = new BlockPos.MutableBlockPos();

    private float playerJumpPendingScale;
    private int jumpCooldownTicks;
    private int rearTicks;
    private @Nullable UUID ownerUuid;
    private boolean summonedMount;
    private boolean registryVerified;

    public ObsidianVelvetSteedEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 0;
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.JUMP_STRENGTH, JUMP_STRENGTH)
                .add(Attributes.STEP_HEIGHT, STEP_HEIGHT)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.SAFE_FALL_DISTANCE, SAFE_FALL_DISTANCE)
                .add(Attributes.FALL_DAMAGE_MULTIPLIER, FALL_DAMAGE_MULTIPLIER)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE);
    }

    /** Zero-GC wild spawn check on solid Latex Dimension terrain or V2 liquid-latex flats. */
    public static boolean checkSteedSpawnRules(
            EntityType<ObsidianVelvetSteedEntity> entityType,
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
        BlockPos.MutableBlockPos checkPos = SPAWN_CHECK_POS.get();
        checkPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos)) {
            return false;
        }
        BlockState below = level.getBlockState(checkPos);
        FluidState belowFluid = level.getFluidState(checkPos);
        boolean validFloor = below.isSolidRender() || ModFluidsV2.isAnyV2Fluid(belowFluid.getType());
        if (!validFloor) {
            return false;
        }
        checkPos.set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos)) {
            return false;
        }
        return level.getBlockState(pos).isAir() && level.getBlockState(checkPos).isAir();
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_SPRINTING, Boolean.FALSE);
        builder.define(DATA_STRIDING_LATEX, Boolean.FALSE);
        builder.define(DATA_REAR_ANIM, 0.0F);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(4, new WaterAvoidingRandomStrollGoal(this, 0.72));
        this.goalSelector.addGoal(6, new LookAtPlayerGoal(this, Player.class, 10.0F));
        this.goalSelector.addGoal(7, new RandomLookAroundGoal(this));
    }

    public boolean isMountSprinting() {
        return Boolean.TRUE.equals(this.entityData.get(DATA_SPRINTING));
    }

    private void setMountSprinting(boolean sprinting) {
        if (this.isMountSprinting() != sprinting) {
            this.entityData.set(DATA_SPRINTING, sprinting);
        }
    }

    public boolean isStridingLatex() {
        return Boolean.TRUE.equals(this.entityData.get(DATA_STRIDING_LATEX));
    }

    private void setStridingLatex(boolean striding) {
        if (this.isStridingLatex() != striding) {
            this.entityData.set(DATA_STRIDING_LATEX, striding);
        }
    }

    public float getRearAnim() {
        float val = this.entityData.get(DATA_REAR_ANIM);
        return Float.isFinite(val) ? Math.clamp(val, 0.0F, 1.0F) : 0.0F;
    }

    private void setRearAnim(float value) {
        float clamped = Float.isFinite(value) ? Math.clamp(value, 0.0F, 1.0F) : 0.0F;
        float quantized = Math.round(clamped * 20.0F) * 0.05F;
        if (Math.abs(this.entityData.get(DATA_REAR_ANIM) - quantized) >= 0.025F) {
            this.entityData.set(DATA_REAR_ANIM, quantized);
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
    // Liquid-Latex Stride Immunity (Walk & Gallop on Black/White Latex & Liquid Goo)
    // -------------------------------------------------------------------------

    @Override
    public boolean canStandOnFluid(FluidState state) {
        return state != null && ModFluidsV2.isAnyV2Fluid(state.getType());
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
    public boolean isPushedByFluid(Fluid fluid) {
        return !ModFluidsV2.isAnyV2Fluid(fluid);
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        if (amount <= V2LiquidBlock.GOO_HAZARD_DAMAGE
                && source.is(DamageTypes.MAGIC)
                && this.isInOrOnV2Fluid()) {
            return false;
        }
        return super.hurtServer(level, source, amount);
    }

    /** Zero-GC probe checking if the steed's hooves are touching or striding over any V2 latex fluid. */
    public boolean isInOrOnV2Fluid() {
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int by = Mth.floor(this.getY());
        int bz = Mth.floor(this.getZ());

        this.probePos.set(bx, by, bz);
        if (!lvl.isOutsideBuildHeight(this.probePos) && lvl.isLoaded(this.probePos)
                && ModFluidsV2.isAnyV2Fluid(lvl.getFluidState(this.probePos).getType())) {
            return true;
        }
        this.probePos.set(bx, by - 1, bz);
        return !lvl.isOutsideBuildHeight(this.probePos) && lvl.isLoaded(this.probePos)
                && ModFluidsV2.isAnyV2Fluid(lvl.getFluidState(this.probePos).getType());
    }

    private void floatOnLatexLiquid() {
        Level lvl = this.level();
        int bx = Mth.floor(this.getX());
        int by = Mth.floor(this.getY());
        int bz = Mth.floor(this.getZ());
        this.probePos.set(bx, by, bz);
        if (lvl.isOutsideBuildHeight(this.probePos) || !lvl.isLoaded(this.probePos)) {
            return;
        }
        FluidState feetFluid = lvl.getFluidState(this.probePos);
        if (!ModFluidsV2.isAnyV2Fluid(feetFluid.getType())) {
            return;
        }
        CollisionContext ctx = CollisionContext.of(this);
        boolean aboveSurface = ctx.isAbove(this.getLiquidCollisionShape(), this.probePos, true);
        this.probePos.set(bx, by + 1, bz);
        boolean fluidAbove = !lvl.isOutsideBuildHeight(this.probePos)
                && lvl.isLoaded(this.probePos)
                && ModFluidsV2.isAnyV2Fluid(lvl.getFluidState(this.probePos).getType());

        if (aboveSurface && !fluidAbove) {
            this.setOnGround(true);
            Vec3 dm = this.getDeltaMovement();
            if (dm.y < 0.0) {
                this.setDeltaMovement(dm.x, 0.0, dm.z);
            }
        } else {
            Vec3 dm = this.getDeltaMovement();
            this.setDeltaMovement(dm.x * 0.88, Math.max(dm.y * 0.50 + 0.075, 0.065), dm.z * 0.88);
        }
    }

    // -------------------------------------------------------------------------
    // Lifecycle, Healing & Riding Interaction
    // -------------------------------------------------------------------------

    @Override
    public void tick() {
        super.tick();
        this.floatOnLatexLiquid();
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.jumpCooldownTicks > 0) {
            this.jumpCooldownTicks--;
        }
        if (this.rearTicks > 0) {
            this.rearTicks--;
        }

        if (!this.level().isClientSide()) {
            if (this.summonedMount
                    && this.ownerUuid != null
                    && (!this.registryVerified || (this.tickCount % 100) == 0)
                    && this.level() instanceof ServerLevel serverLevel) {
                SummonedMountRegistryV8SavedData registry = SummonedMountRegistryV8SavedData.get(serverLevel);
                this.registryVerified = true;
                if (registry != null && registry.reconcileOnLoad(
                        this.ownerUuid,
                        MountSummonItem.MountKind.OBSIDIAN_VELVET_STEED,
                        this.getUUID())) {
                    this.ejectPassengers();
                    this.discard();
                    return;
                }
            }
            if (this.hasEffect(MobEffects.SLOWNESS)) {
                this.removeEffect(MobEffects.SLOWNESS);
            }
            boolean onLatex = this.isInOrOnV2Fluid();
            this.setStridingLatex(onLatex);
            this.setRearAnim(this.rearTicks > 0 ? (float) this.rearTicks / (float) REAR_ANIM_DURATION : 0.0F);
            if (!this.hasControllingPassenger()) {
                this.setMountSprinting(false);
            }
        } else {
            boolean sprinting = this.isMountSprinting();
            boolean striding = this.isStridingLatex();
            int interval = (sprinting || striding) ? 3 : 16;
            if ((this.tickCount % interval) == 0 && (sprinting || striding || this.random.nextInt(3) == 0)) {
                double rx = (this.random.nextDouble() - 0.5) * 0.9;
                double rz = (this.random.nextDouble() - 0.5) * 0.9;
                this.level().addParticle(
                        ((this.tickCount / interval) & 1) == 0 ? OBSIDIAN_GOLD_DUST : VELVET_ROSE_DUST,
                        this.getX() + rx,
                        this.getY() + (striding ? 0.08 : 0.22),
                        this.getZ() + rz,
                        0.0,
                        0.025,
                        0.0
                );
            }
        }
    }

    /** Returns {@code true} if this steed is unowned or bonded to {@code playerUuid}. */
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
                        ModSoundsV2.GOO_HEAL_PULSE.get(), SoundSource.NEUTRAL, 0.70F, 1.18F
                );
                serverLevel.sendParticles(
                        OBSIDIAN_GOLD_DUST,
                        this.getX(), this.getY() + 1.1, this.getZ(),
                        12, 0.45, 0.35, 0.45, 0.04
                );
                player.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.mount.healed",
                        "%s restored (%s/%s HP).",
                        this.getDisplayName(),
                        Math.round(this.getHealth()),
                        Math.round(this.getMaxHealth())
                ).withStyle(ChatFormatting.GOLD));
            }
            return InteractionResult.SUCCESS;
        }

        if (!player.isSecondaryUseActive() && this.isAlive() && !player.isSpectator() && this.getPassengers().isEmpty()) {
            if (!this.level().isClientSide()) {
                if (this.ownerUuid == null) {
                    this.bindOwner(player.getUUID(), this.summonedMount);
                }
                player.setYRot(this.getYRot());
                player.setXRot(this.getXRot());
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
        return ModIds.LATEX_SHEET.equals(path)
                || ModIdsV2.VELVET_RUBBER_BLOSSOM.equals(path)
                || ModIdsV2.PROCESSED_LATEX_ORB.equals(path);
    }

    // -------------------------------------------------------------------------
    // Zero-GC WASD Riding & Charged High Jump (PlayerRideableJumping)
    // -------------------------------------------------------------------------

    @Override
    public @Nullable LivingEntity getControllingPassenger() {
        Entity first = this.getFirstPassenger();
        return (first instanceof Player player) ? player : null;
    }

    @Override
    protected Vec3 getRiddenInput(Player player, Vec3 travelVector) {
        return MountPhysicsV8Math.resolveSteedRiddenInput(player.xxa, player.zza);
    }

    @Override
    protected float getRiddenSpeed(Player player) {
        double base = this.getAttributeValue(Attributes.MOVEMENT_SPEED);
        boolean sprinting = player.isSprinting() && player.zza > 0.05F;
        return MountPhysicsV8Math.computeSteedRiddenSpeed(base, sprinting, this.isStridingLatex());
    }

    @Override
    protected void tickRidden(Player player, Vec3 travelVector) {
        super.tickRidden(player, travelVector);
        float targetYaw = player.getYRot();
        float targetPitch = Math.clamp(player.getXRot() * 0.45F, -30.0F, 30.0F);
        this.setRot(targetYaw, targetPitch);
        this.yRotO = this.getYRot();
        this.yBodyRot = this.getYRot();
        this.yHeadRot = this.getYRot();

        boolean sprinting = player.isSprinting() && travelVector.z > 0.05;
        if (!this.level().isClientSide()) {
            this.setMountSprinting(sprinting);
        }

        if (this.isLocalInstanceAuthoritative()) {
            if (this.playerJumpPendingScale > 0.0F && (this.onGround() || this.isStridingLatex())) {
                this.executeSteedJump(this.playerJumpPendingScale, travelVector);
                this.playerJumpPendingScale = 0.0F;
                this.jumpCooldownTicks = JUMP_COOLDOWN_DURATION;
            } else if (!this.onGround() && !this.isStridingLatex()) {
                this.playerJumpPendingScale = 0.0F;
            }
        }
    }

    private void executeSteedJump(float jumpScale, Vec3 input) {
        double jumpStrength = this.getAttributeValue(Attributes.JUMP_STRENGTH);
        double vy = MountPhysicsV8Math.computeSteedJumpVelocity(jumpScale, jumpStrength, this.getJumpBoostPower());
        Vec3 dm = this.getDeltaMovement();
        double vx = dm.x;
        double vz = dm.z;
        if (input.z > 0.0) {
            float yawRad = this.getYRot() * Mth.DEG_TO_RAD;
            double lunge = 0.42 * jumpScale;
            vx -= Mth.sin(yawRad) * lunge;
            vz += Mth.cos(yawRad) * lunge;
        }
        this.setDeltaMovement(vx, vy, vz);
        this.needsSync = true;
        this.setOnGround(false);
        this.rearTicks = REAR_ANIM_DURATION;
    }

    @Override
    public void onPlayerJump(int jumpPower) {
        if (jumpPower < 0) {
            jumpPower = 0;
        }
        this.playerJumpPendingScale = MountPhysicsV8Math.computeSteedJumpScale(jumpPower);
    }

    @Override
    public boolean canJump() {
        return this.isAlive() && this.hasControllingPassenger() && this.jumpCooldownTicks <= 0;
    }

    @Override
    public void handleStartJump(int jumpPower) {
        this.rearTicks = REAR_ANIM_DURATION;
        this.playSound(SoundEvents.HORSE_JUMP, 0.55F, 1.15F);
    }

    @Override
    public void handleStopJump() {
        // Handled smoothly on touchdown
    }

    @Override
    public int getJumpCooldown() {
        return this.jumpCooldownTicks;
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
    protected void playStepSound(BlockPos pos, BlockState state) {
        if (this.isStridingLatex()) {
            this.playSound(SoundEvents.SKELETON_HORSE_GALLOP_WATER, 0.28F, 1.25F);
        } else if (this.isMountSprinting()) {
            this.playSound(SoundEvents.HORSE_GALLOP, 0.35F, 1.12F);
        } else {
            this.playSound(SoundEvents.HORSE_STEP, 0.22F, 1.08F);
        }
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return SoundEvents.HORSE_BREATHE;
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
        return ModSoundsV2.HOUND_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.HOUND_DEATH.get();
    }
}
