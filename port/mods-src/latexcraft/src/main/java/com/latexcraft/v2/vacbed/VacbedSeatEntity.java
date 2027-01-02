package com.latexcraft.v2.vacbed;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityDimensions;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Pose;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;

/**
 * Lightweight invisible seat entity for {@link LatexVacbedBlock}.
 *
 * <p>Anchors a single player smoothly inside the glossy sealed latex contour without fighting
 * vanilla riding pose/dimensions, gently healing and restoring minor stamina while refreshing
 * {@code goo_coated_black} and spawning calm vacuum mist particles. Non-persistent
 * ({@link #shouldBeSaved()} returns {@code false}) so disconnects, deaths, chunk unloads, or
 * block breaks NEVER soft-lock a player.
 */
public class VacbedSeatEntity extends Entity {
    private static final EntityDataAccessor<BlockPos> DATA_HEAD_POS =
            SynchedEntityData.defineId(VacbedSeatEntity.class, EntityDataSerializers.BLOCK_POS);
    private static final EntityDataAccessor<BlockPos> DATA_FOOT_POS =
            SynchedEntityData.defineId(VacbedSeatEntity.class, EntityDataSerializers.BLOCK_POS);
    private static final EntityDataAccessor<Integer> DATA_FACING_2D =
            SynchedEntityData.defineId(VacbedSeatEntity.class, EntityDataSerializers.INT);

    private static final DustParticleOptions GAUGE_PULSE_DUST =
            new DustParticleOptions(VacbedLogic.GAUGE_PULSE_COLOR_RGB, 0.55f);
    private static final DustParticleOptions RELEASE_SHEEN_DUST =
            new DustParticleOptions(0x222733, 0.6f);

    private int ticksSealed = 0;
    private int emptyTicks = 0;
    private boolean configured = false;
    private boolean hadPassenger = false;
    private boolean released = false;

    public VacbedSeatEntity(EntityType<? extends VacbedSeatEntity> entityType, Level level) {
        super(entityType, level);
        this.noPhysics = true;
        this.setNoGravity(true);
        this.setInvisible(true);
    }

    /** Configures the bed halves and facing direction immediately after spawning. */
    public void configureVacbed(BlockPos headPos, BlockPos footPos, Direction facing) {
        BlockPos safeHead = headPos != null ? headPos.immutable() : BlockPos.ZERO;
        BlockPos safeFoot = footPos != null ? footPos.immutable() : BlockPos.ZERO;
        Direction safeFacing = facing != null && facing.getAxis().isHorizontal() ? facing : Direction.NORTH;

        this.configured = (headPos != null && footPos != null);
        this.entityData.set(DATA_HEAD_POS, safeHead);
        this.entityData.set(DATA_FOOT_POS, safeFoot);
        this.entityData.set(DATA_FACING_2D, safeFacing.get2DDataValue());

        double[] center = VacbedLogic.mountCenter(
                safeHead.getX(), safeHead.getY(), safeHead.getZ(),
                safeFoot.getX(), safeFoot.getY(), safeFoot.getZ()
        );
        this.setPos(center[0], center[1], center[2]);
        float yaw = VacbedLogic.facingYawDegrees(safeFacing.getStepX(), safeFacing.getStepZ());
        this.setYRot(yaw);
        this.setXRot(0.0f);
    }

    public BlockPos getHeadPos() {
        return this.entityData.get(DATA_HEAD_POS);
    }

    public BlockPos getFootPos() {
        return this.entityData.get(DATA_FOOT_POS);
    }

    public Direction getVacbedFacing() {
        Direction dir = Direction.from2DDataValue(this.entityData.get(DATA_FACING_2D));
        return dir.getAxis().isHorizontal() ? dir : Direction.NORTH;
    }

    public boolean ownsBlockPos(BlockPos pos) {
        if (pos == null) {
            return false;
        }
        return pos.equals(getHeadPos()) || pos.equals(getFootPos());
    }

    /** Returns {@code true} only if {@code entity} is a live, connected, non-spectator player. */
    public static boolean isValidActivePassenger(@Nullable Entity entity) {
        if (!(entity instanceof Player player)) {
            return false;
        }
        boolean disconnected = player instanceof ServerPlayer sp && sp.hasDisconnected();
        return VacbedLogic.isSeatPassengerValid(
                true,
                player.isAlive(),
                player.isRemoved(),
                player.isSpectator(),
                disconnected
        );
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        builder.define(DATA_HEAD_POS, BlockPos.ZERO);
        builder.define(DATA_FOOT_POS, BlockPos.ZERO);
        builder.define(DATA_FACING_2D, Direction.NORTH.get2DDataValue());
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        // Non-persistent seat entity; auto-clears on reload.
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        // Non-persistent seat entity; never serialized to chunk NBT.
    }

    @Override
    public boolean shouldBeSaved() {
        return false;
    }

    @Override
    public boolean isPickable() {
        return false;
    }

    @Override
    public boolean isPushable() {
        return false;
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        return false;
    }

    @Override
    protected boolean canAddPassenger(Entity passenger) {
        return this.getPassengers().isEmpty() && isValidActivePassenger(passenger);
    }

    @Override
    protected Vec3 getPassengerAttachmentPoint(Entity entity, EntityDimensions dimensions, float partialTick) {
        return Vec3.ZERO;
    }

    @Override
    protected void positionRider(Entity passenger, Entity.MoveFunction callback) {
        if (!this.hasPassenger(passenger)) {
            return;
        }
        BlockPos head = getHeadPos();
        BlockPos foot = getFootPos();
        if (!head.equals(foot)) {
            double mx = (head.getX() + foot.getX()) * 0.5 + 0.5;
            double my = Math.min(head.getY(), foot.getY()) + VacbedLogic.MOUNT_Y_OFFSET;
            double mz = (head.getZ() + foot.getZ()) * 0.5 + 0.5;
            callback.accept(passenger, mx, my, mz);
        } else {
            callback.accept(passenger, this.getX(), this.getY(), this.getZ());
        }
        if (passenger instanceof LivingEntity living) {
            Direction dir = getVacbedFacing();
            living.setYBodyRot(VacbedLogic.facingYawDegrees(dir.getStepX(), dir.getStepZ()));
        }
    }

    @Override
    public void tick() {
        super.tick();
        if (this.level().isClientSide()) {
            return;
        }

        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        // Validate both halves of the vacbed are loaded and intact.
        if (!isVacbedIntact(serverLevel)) {
            releaseAndDiscard(serverLevel, true);
            return;
        }

        Entity passenger = this.getFirstPassenger();
        boolean passengerPresent = passenger != null;
        boolean passengerValid = isValidActivePassenger(passenger);
        if (!passengerValid) {
            if (!passengerPresent) {
                emptyTicks++;
            }
            if (VacbedLogic.shouldReleaseSeat(
                    true,
                    passengerPresent,
                    false,
                    hadPassenger,
                    emptyTicks,
                    VacbedLogic.SEAT_EMPTY_GRACE_TICKS
            )) {
                releaseAndDiscard(serverLevel, passengerPresent);
            }
            return;
        }

        Player player = (Player) passenger;
        hadPassenger = true;
        emptyTicks = 0;
        if (player.getForcedPose() != null) {
            player.setForcedPose(null);
        }
        player.resetFallDistance();
        ticksSealed++;

        if (VacbedLogic.shouldHealThisTick(ticksSealed) && player.getHealth() < player.getMaxHealth()) {
            player.heal(VacbedLogic.HEAL_AMOUNT);
        }

        if (VacbedLogic.shouldFeedThisTick(ticksSealed) && player.getFoodData().needsFood()) {
            player.getFoodData().eat(VacbedLogic.FEED_NUTRITION, VacbedLogic.FEED_SATURATION);
        }

        if (VacbedLogic.shouldRefreshCoatingThisTick(ticksSealed)) {
            applyGlossyCoating(player);
        }

        if (VacbedLogic.shouldSpawnParticlesThisTick(ticksSealed)) {
            spawnCalmVacuumParticles(serverLevel);
        }

        if (VacbedLogic.shouldEmitGaugePulseThisTick(ticksSealed)) {
            spawnVacuumGaugePulse(serverLevel);
        }

        if (VacbedLogic.shouldPlayPumpHumThisTick(ticksSealed)
                && LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                        serverLevel, this.blockPosition(), 3, LatexSoundThrottle.CHANNEL_VACBED_PUMP, LatexSoundThrottle.VACBED_PUMP_COOLDOWN_TICKS)) {
            float pitch = 0.97f + ((ticksSealed / VacbedLogic.PUMP_SOUND_INTERVAL_TICKS) % 3) * 0.03f;
            serverLevel.playSound(
                    null,
                    this.getX(),
                    this.getY(),
                    this.getZ(),
                    ModSoundsV2.VACBED_PUMP.get(),
                    SoundSource.BLOCKS,
                    0.24f,
                    pitch
            );
        }
    }

    @Override
    protected void removePassenger(Entity passenger) {
        super.removePassenger(passenger);
        if (passenger instanceof Player player) {
            if (player.getForcedPose() != null) {
                player.setForcedPose(null);
            }
            player.resetFallDistance();
        }
        if (this.level() instanceof ServerLevel serverLevel) {
            releaseAndDiscard(serverLevel, false);
        }
    }

    @Override
    public Vec3 getDismountLocationForPassenger(LivingEntity passenger) {
        Level level = this.level();
        BlockPos head = getHeadPos();
        Direction dir = getVacbedFacing();
        int[][] offsets = VacbedLogic.dismountCandidateOffsets(dir.getStepX(), dir.getStepZ());
        for (int[] off : offsets) {
            BlockPos candidate = head.offset(off[0], 0, off[1]);
            if (isSafeDismountSpot(level, candidate, passenger)) {
                return new Vec3(candidate.getX() + 0.5, candidate.getY() + 0.05, candidate.getZ() + 0.5);
            }
            BlockPos elevated = candidate.above();
            if (isSafeDismountSpot(level, elevated, passenger)) {
                return new Vec3(elevated.getX() + 0.5, elevated.getY() + 0.05, elevated.getZ() + 0.5);
            }
        }
        // Guaranteed non-suffocating fallback directly above the vacbed head.
        double safeY = VacbedLogic.computeSafeDismountY(head.getY());
        return new Vec3(head.getX() + 0.5, safeY, head.getZ() + 0.5);
    }

    @Override
    public void onRemoval(Entity.RemovalReason reason) {
        super.onRemoval(reason);
        if (!released && this.level() instanceof ServerLevel serverLevel) {
            released = true;
            for (Entity p : this.getPassengers()) {
                if (p instanceof Player player) {
                    if (player.getForcedPose() != null) {
                        player.setForcedPose(null);
                    }
                    player.resetFallDistance();
                }
            }
            // Only touches loaded chunks (LatexVacbedBlock.setVacbedOccupiedState checks isLoaded),
            // so chunk unload never force-reloads while player disconnect / /kill clears state immediately.
            LatexVacbedBlock.setVacbedOccupiedState(serverLevel, getHeadPos(), getFootPos(), false, false);
        }
    }

    /** Cleanly ejects any seated player, resets both vacbed halves, plays release hiss, and discards. */
    public void releaseAndDiscard(@Nullable ServerLevel serverLevel, boolean ejectPassengers) {
        if (released) {
            if (!this.isRemoved()) {
                this.discard();
            }
            return;
        }
        released = true;

        for (Entity p : this.getPassengers()) {
            if (p instanceof Player player) {
                if (player.getForcedPose() != null) {
                    player.setForcedPose(null);
                }
                player.resetFallDistance();
            }
        }
        if (ejectPassengers && !this.getPassengers().isEmpty()) {
            this.ejectPassengers();
        }

        if (serverLevel != null) {
            BlockPos head = getHeadPos();
            BlockPos foot = getFootPos();
            LatexVacbedBlock.setVacbedOccupiedState(serverLevel, head, foot, false, false);
            if (serverLevel.isLoaded(head)) {
                serverLevel.playSound(
                        null,
                        this.getX(),
                        this.getY(),
                        this.getZ(),
                        ModSoundsV2.VACBED_HISS.get(),
                        SoundSource.BLOCKS,
                        0.65f,
                        1.05f
                );
                // Crisp decompression hiss mist & sheen burst on deflate/exit.
                double py = head.getY() + VacbedLogic.UNSEALED_HEIGHT_PX / 16.0 + 0.08;
                serverLevel.sendParticles(ParticleTypes.WHITE_SMOKE, this.getX(), py, this.getZ(), 5, 0.34, 0.06, 0.34, 0.015);
                serverLevel.sendParticles(RELEASE_SHEEN_DUST, this.getX(), py, this.getZ(), 3, 0.28, 0.05, 0.28, 0.01);
            }
        }
        if (!this.isRemoved()) {
            this.discard();
        }
    }

    public boolean isConfigured() {
        return this.configured;
    }

    private boolean isVacbedIntact(ServerLevel level) {
        if (!this.configured) {
            return false;
        }
        BlockPos head = getHeadPos();
        BlockPos foot = getFootPos();
        if (level.isOutsideBuildHeight(head)
                || level.isOutsideBuildHeight(foot)
                || !level.isLoaded(head)
                || !level.isLoaded(foot)) {
            return false;
        }
        BlockState headState = level.getBlockState(head);
        BlockState footState = level.getBlockState(foot);
        return headState.getBlock() instanceof LatexVacbedBlock
                && footState.getBlock() instanceof LatexVacbedBlock;
    }

    private static boolean isSafeDismountSpot(Level level, BlockPos feetPos, LivingEntity passenger) {
        BlockPos headSpace = feetPos.above();
        BlockPos floorPos = feetPos.below();
        if (level.isOutsideBuildHeight(feetPos)
                || level.isOutsideBuildHeight(headSpace)
                || !level.getWorldBorder().isWithinBounds(feetPos)
                || !level.isLoaded(feetPos)
                || !level.isLoaded(headSpace)
                || !level.isLoaded(floorPos)) {
            return false;
        }

        BlockState feetState = level.getBlockState(feetPos);
        BlockState headState = level.getBlockState(headSpace);
        BlockState floorState = level.getBlockState(floorPos);

        boolean feetOpen = feetState.getCollisionShape(level, feetPos).isEmpty()
                && !feetState.isSuffocating(level, feetPos);
        boolean headOpen = headState.getCollisionShape(level, headSpace).isEmpty()
                && !headState.isSuffocating(level, headSpace);
        boolean floorSafe = !floorState.getCollisionShape(level, floorPos).isEmpty();
        if (!feetOpen || !headOpen || !floorSafe) {
            return false;
        }
        Vec3 target = new Vec3(feetPos.getX() + 0.5, feetPos.getY() + 0.05, feetPos.getZ() + 0.5);
        AABB standingBox = passenger.getDimensions(Pose.STANDING).makeBoundingBox(target);
        return level.noCollision(passenger, standingBox);
    }

    private static void applyGlossyCoating(Player player) {
        Optional<Holder.Reference<MobEffect>> effectOpt =
                BuiltInRegistries.MOB_EFFECT.get(ModIdsV2.id(ModIdsV2.GOO_COATED_BLACK));
        effectOpt.ifPresent(holder -> player.addEffect(new MobEffectInstance(
                holder,
                VacbedLogic.COATING_DURATION_TICKS,
                0,
                true,
                false,
                true
        )));
    }

    private void spawnCalmVacuumParticles(ServerLevel serverLevel) {
        BlockPos head = getHeadPos();
        double cx = this.getX();
        double cy = head.getY() + VacbedLogic.SEALED_HEIGHT_PX / 16.0 + 0.04;
        double cz = this.getZ();
        serverLevel.sendParticles(
                ParticleTypes.WHITE_SMOKE,
                cx, cy, cz,
                1,
                0.28, 0.04, 0.28,
                0.005
        );
        serverLevel.sendParticles(
                ParticleTypes.SQUID_INK,
                cx, cy - 0.04, cz,
                1,
                0.22, 0.03, 0.22,
                0.003
        );
    }

    private void spawnVacuumGaugePulse(ServerLevel serverLevel) {
        BlockPos head = getHeadPos();
        BlockPos foot = getFootPos();
        boolean headEnd = ((ticksSealed / VacbedLogic.GAUGE_PULSE_INTERVAL_TICKS) & 1) == 0;
        double[] gPos = VacbedLogic.gaugeParticlePosition(
                head.getX(), head.getY(), head.getZ(),
                foot.getX(), foot.getY(), foot.getZ(),
                headEnd
        );
        serverLevel.sendParticles(
                GAUGE_PULSE_DUST,
                gPos[0], gPos[1], gPos[2],
                1,
                0.03, 0.02, 0.03,
                0.004
        );
    }
}
