package com.latexcraft.v2.vacbed;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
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
import net.minecraft.world.phys.Vec3;

/**
 * Lightweight invisible seat entity for {@link LatexVacbedBlock}.
 *
 * <p>Holds a single player flat/prone ({@link Pose#SWIMMING}) inside the glossy sealed latex
 * contour, gently healing and restoring minor stamina while refreshing {@code goo_coated_black}
 * and spawning calm vacuum mist particles. Non-persistent ({@link #shouldBeSaved()} returns
 * {@code false}) so disconnects, deaths, chunk unloads, or block breaks NEVER soft-lock a player.
 */
public class VacbedSeatEntity extends Entity {
    private BlockPos headPos = BlockPos.ZERO;
    private BlockPos footPos = BlockPos.ZERO;
    private Direction facing = Direction.NORTH;
    private int ticksSealed = 0;
    private boolean released = false;

    public VacbedSeatEntity(EntityType<? extends VacbedSeatEntity> entityType, Level level) {
        super(entityType, level);
        this.noPhysics = true;
    }

    /** Configures the bed halves and facing direction immediately after spawning. */
    public void configureVacbed(BlockPos headPos, BlockPos footPos, Direction facing) {
        this.headPos = headPos.immutable();
        this.footPos = footPos.immutable();
        this.facing = facing != null && facing.getAxis().isHorizontal() ? facing : Direction.NORTH;
        double[] center = VacbedLogic.mountCenter(
                this.headPos.getX(), this.headPos.getY(), this.headPos.getZ(),
                this.footPos.getX(), this.footPos.getY(), this.footPos.getZ()
        );
        this.setPos(center[0], center[1], center[2]);
        float yaw = VacbedLogic.facingYawDegrees(this.facing.getStepX(), this.facing.getStepZ());
        this.setYRot(yaw);
        this.setXRot(0.0f);
    }

    public BlockPos getHeadPos() {
        return headPos;
    }

    public BlockPos getFootPos() {
        return footPos;
    }

    public boolean ownsBlockPos(BlockPos pos) {
        return pos != null && (pos.equals(headPos) || pos.equals(footPos));
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        // No extra synched fields needed; position & rotation are tracked natively by Entity.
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
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        return false;
    }

    @Override
    protected boolean canAddPassenger(Entity passenger) {
        return this.getPassengers().isEmpty() && passenger instanceof Player;
    }

    @Override
    protected Vec3 getPassengerAttachmentPoint(Entity entity, EntityDimensions dimensions, float partialTick) {
        return Vec3.ZERO;
    }

    @Override
    public void tick() {
        super.tick();
        Entity passenger = this.getFirstPassenger();

        if (this.level().isClientSide()) {
            if (passenger instanceof Player player && player.isAlive()) {
                player.setForcedPose(Pose.SWIMMING);
            }
            return;
        }

        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        // Validate both halves of the vacbed still exist.
        if (!isVacbedIntact(serverLevel)) {
            releaseAndDiscard(serverLevel, true);
            return;
        }

        // Validate passenger is still alive, connected, and mounted.
        if (!(passenger instanceof Player player) || !player.isAlive() || player.isRemoved()) {
            releaseAndDiscard(serverLevel, false);
            return;
        }

        // Keep player cleanly prone inside the vacuum contour with zero fall/suffocation glitches.
        player.setForcedPose(Pose.SWIMMING);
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
    }

    @Override
    protected void removePassenger(Entity passenger) {
        super.removePassenger(passenger);
        if (passenger instanceof Player player) {
            player.setForcedPose(null);
            player.resetFallDistance();
        }
        if (this.level() instanceof ServerLevel serverLevel) {
            releaseAndDiscard(serverLevel, false);
        }
    }

    @Override
    public Vec3 getDismountLocationForPassenger(LivingEntity passenger) {
        Level level = this.level();
        int[][] offsets = VacbedLogic.dismountCandidateOffsets(facing.getStepX(), facing.getStepZ());
        for (int[] off : offsets) {
            BlockPos candidate = headPos.offset(off[0], 0, off[1]);
            if (isSafeDismountSpot(level, candidate)) {
                return new Vec3(candidate.getX() + 0.5, candidate.getY() + 0.05, candidate.getZ() + 0.5);
            }
            BlockPos elevated = candidate.above();
            if (isSafeDismountSpot(level, elevated)) {
                return new Vec3(elevated.getX() + 0.5, elevated.getY() + 0.05, elevated.getZ() + 0.5);
            }
        }
        // Guaranteed non-suffocating fallback directly above the vacbed head.
        double safeY = VacbedLogic.computeSafeDismountY(headPos.getY());
        return new Vec3(headPos.getX() + 0.5, safeY, headPos.getZ() + 0.5);
    }

    /** Cleanly ejects any seated player, resets both vacbed halves, plays release hiss, and discards. */
    public void releaseAndDiscard(ServerLevel serverLevel, boolean ejectPassengers) {
        if (released) {
            if (!this.isRemoved()) {
                this.discard();
            }
            return;
        }
        released = true;

        if (ejectPassengers) {
            for (Entity p : this.getPassengers()) {
                if (p instanceof Player player) {
                    player.setForcedPose(null);
                    player.resetFallDistance();
                }
            }
            this.ejectPassengers();
        }

        LatexVacbedBlock.setVacbedOccupiedState(serverLevel, headPos, footPos, false, false);
        serverLevel.playSound(
                null,
                this.getX(),
                this.getY(),
                this.getZ(),
                ModSoundsV2.VACBED_HISS.get(),
                SoundSource.BLOCKS,
                0.75f,
                1.05f
        );
        this.discard();
    }

    private boolean isVacbedIntact(ServerLevel level) {
        if (headPos.equals(BlockPos.ZERO) && footPos.equals(BlockPos.ZERO)) {
            return false;
        }
        BlockState headState = level.getBlockState(headPos);
        BlockState footState = level.getBlockState(footPos);
        return headState.getBlock() instanceof LatexVacbedBlock
                && footState.getBlock() instanceof LatexVacbedBlock;
    }

    private static boolean isSafeDismountSpot(Level level, BlockPos feetPos) {
        if (!level.getWorldBorder().isWithinBounds(feetPos)) {
            return false;
        }
        BlockPos headSpace = feetPos.above();
        BlockPos floorPos = feetPos.below();

        BlockState feetState = level.getBlockState(feetPos);
        BlockState headState = level.getBlockState(headSpace);
        BlockState floorState = level.getBlockState(floorPos);

        boolean feetOpen = feetState.getCollisionShape(level, feetPos).isEmpty()
                && !feetState.isSuffocating(level, feetPos);
        boolean headOpen = headState.getCollisionShape(level, headSpace).isEmpty()
                && !headState.isSuffocating(level, headSpace);
        boolean floorSafe = !floorState.getCollisionShape(level, floorPos).isEmpty();

        return feetOpen && headOpen && floorSafe;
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
        double cx = this.getX();
        double cy = headPos.getY() + VacbedLogic.SEALED_HEIGHT_PX / 16.0 + 0.04;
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
}
