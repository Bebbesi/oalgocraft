package com.latexcraft.v2.weapon.rope;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.projectile.throwableitemprojectile.ThrowableItemProjectile;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Fast glossy-black rubber rope projectile ({@code latexcraft:rubber_rope_projectile}) fired by
 * {@link RubberRopeLauncherItem}.
 *
 * <p>On hitting a {@link LivingEntity}: deals {@code 6.0F} direct impact damage, applies
 * {@code rubber_bound} ({@code 6s} default), and plants a radial ring of 5 angled steel
 * {@link RubberStakeEntity} anchors onto nearby solid terrain around the target!
 */
public class RubberRopeProjectileEntity extends ThrowableItemProjectile {

    private static final DustParticleOptions BLACK_LATEX_DUST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 0.85f);
    private static final ThreadLocal<BlockPos.MutableBlockPos> FLOOR_PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);
    private static final ThreadLocal<BlockPos.MutableBlockPos> ABOVE_PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    public RubberRopeProjectileEntity(
            EntityType<? extends RubberRopeProjectileEntity> entityType,
            Level level
    ) {
        super(entityType, level);
    }

    public RubberRopeProjectileEntity(Level level, LivingEntity owner) {
        super(
                ModRopeWeaponV2.RUBBER_ROPE_PROJECTILE.get(),
                owner,
                level,
                new ItemStack(ModRopeWeaponV2.RUBBER_ROPE_LAUNCHER.get())
        );
    }

    public RubberRopeProjectileEntity(Level level, double x, double y, double z) {
        super(
                ModRopeWeaponV2.RUBBER_ROPE_PROJECTILE.get(),
                x,
                y,
                z,
                level,
                new ItemStack(ModRopeWeaponV2.RUBBER_ROPE_LAUNCHER.get())
        );
    }

    @Override
    protected Item getDefaultItem() {
        return ModRopeWeaponV2.RUBBER_ROPE_LAUNCHER.get();
    }

    @Override
    protected double getDefaultGravity() {
        return RopeStakeMath.PROJECTILE_GRAVITY;
    }

    @Override
    protected boolean canHitEntity(Entity candidate) {
        if (candidate instanceof RubberStakeEntity) {
            return false;
        }
        return super.canHitEntity(candidate);
    }

    @Override
    public void tick() {
        super.tick();
        if (this.tickCount > RopeStakeMath.PROJECTILE_MAX_LIFETIME_TICKS) {
            if (!this.level().isClientSide()) {
                this.discard();
            }
            return;
        }
        if (this.level().isClientSide()) {
            this.level().addParticle(
                    BLACK_LATEX_DUST,
                    this.getX(),
                    this.getY(),
                    this.getZ(),
                    0.0,
                    -0.01,
                    0.0
            );
        }
    }

    @Override
    protected void onHitEntity(EntityHitResult result) {
        super.onHitEntity(result);
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        Entity hit = result.getEntity();
        Entity owner = this.getOwner();

        boolean hurt = hit.hurtServer(
                serverLevel,
                serverLevel.damageSources().thrown(this, owner),
                RopeStakeMath.DEFAULT_IMPACT_DAMAGE
        );
        if (!hurt) {
            return;
        }

        if (hit instanceof LivingEntity living && living.isAlive()) {
            Vec3 anchorCenter = living.position();
            int duration = RopeStakeMath.DEFAULT_BOUND_DURATION_TICKS;

            // Apply rubber_bound (pins/pulls near hit position + periodic tension damage ticks)
            ModEffectsV2.applyRubberBound(living, duration, 0, anchorCenter);

            // Dampen horizontal momentum immediately on rope snare impact
            Vec3 vel = living.getDeltaMovement();
            living.setDeltaMovement(vel.x * 0.25, Math.min(vel.y, 0.08), vel.z * 0.25);
            living.needsSync = true;

            // Spawn deterministic radial ring of 5 angled steel ground-anchor stakes around target
            spawnStakeRing(serverLevel, living, anchorCenter, duration);
        }
    }

    @Override
    protected void onHitBlock(BlockHitResult result) {
        super.onHitBlock(result);
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        Vec3 loc = result.getLocation();
        serverLevel.playSound(
                null,
                loc.x,
                loc.y,
                loc.z,
                ModSoundsV2.ROPE_STAKE_PLANT.get(),
                SoundSource.NEUTRAL,
                0.75f,
                0.85f + serverLevel.getRandom().nextFloat() * 0.15f
        );
        serverLevel.sendParticles(BLACK_LATEX_DUST, loc.x, loc.y + 0.05, loc.z, 8, 0.18, 0.12, 0.18, 0.04);
        serverLevel.sendParticles(ParticleTypes.CRIT, loc.x, loc.y + 0.05, loc.z, 5, 0.14, 0.10, 0.14, 0.08);
    }

    @Override
    protected void onHit(HitResult result) {
        super.onHit(result);
        if (!this.level().isClientSide()) {
            this.discard();
        }
    }

    private void spawnStakeRing(
            ServerLevel serverLevel,
            LivingEntity target,
            Vec3 anchorCenter,
            int lifetimeTicks
    ) {
        // Discard any existing stake ring bound to this target so re-binding refreshes cleanly
        AABB existingSearch = target.getBoundingBox().inflate(RopeStakeMath.MAX_TETHER_BREAK_DISTANCE + 2.0);
        List<RubberStakeEntity> existingStakes = serverLevel.getEntitiesOfClass(
                RubberStakeEntity.class,
                existingSearch,
                stake -> !stake.isRemoved() && target.getUUID().equals(stake.getBoundTargetUuid())
        );
        for (RubberStakeEntity oldStake : existingStakes) {
            oldStake.discard();
        }

        double startAngle = Math.toRadians(target.getYRot()) + 0.314159;
        List<RopeStakeMath.StakePlacement> placements = RopeStakeMath.computeStakeRing(
                anchorCenter.x,
                anchorCenter.z,
                RopeStakeMath.DEFAULT_STAKE_COUNT,
                RopeStakeMath.DEFAULT_RING_RADIUS,
                startAngle
        );

        int[] scanDeltas = RopeStakeMath.groundScanDeltas(
                RopeStakeMath.DEFAULT_GROUND_SCAN_UP,
                RopeStakeMath.DEFAULT_GROUND_SCAN_DOWN
        );
        int baseBlockY = Mth.floor(anchorCenter.y);
        int total = placements.size();

        for (RopeStakeMath.StakePlacement placement : placements) {
            int px = Mth.floor(placement.x());
            int pz = Mth.floor(placement.z());
            if (!serverLevel.getWorldBorder().isWithinBounds(placement.x(), placement.z())
                    || !serverLevel.hasChunk(px >> 4, pz >> 4)) {
                continue;
            }
            double groundY = resolveGroundY(serverLevel, placement.x(), baseBlockY, placement.z(), anchorCenter.y, scanDeltas);
            RubberStakeEntity stake = RubberStakeEntity.createPlanted(
                    serverLevel,
                    placement.x(),
                    groundY,
                    placement.z(),
                    placement.yawDeg(),
                    placement.outwardTiltDeg(),
                    target,
                    placement.index(),
                    total,
                    lifetimeTicks,
                    anchorCenter
            );
            serverLevel.addFreshEntity(stake);

            // Spark & glossy black goo puff at each planted steel stake
            serverLevel.sendParticles(
                    ParticleTypes.CRIT,
                    placement.x(),
                    groundY + 0.15,
                    placement.z(),
                    5,
                    0.16,
                    0.12,
                    0.16,
                    0.10
            );
            serverLevel.sendParticles(
                    BLACK_LATEX_DUST,
                    placement.x(),
                    groundY + 0.25,
                    placement.z(),
                    6,
                    0.18,
                    0.16,
                    0.18,
                    0.04
            );
        }

        // Crisp metallic stake-plant clang SFX centered on the ring
        serverLevel.playSound(
                null,
                anchorCenter.x,
                anchorCenter.y,
                anchorCenter.z,
                ModSoundsV2.ROPE_STAKE_PLANT.get(),
                SoundSource.NEUTRAL,
                1.05f,
                0.96f + serverLevel.getRandom().nextFloat() * 0.12f
        );
    }

    /**
     * Scans nearby vertical Y deltas for a sturdy solid floor with non-solid space above so each
     * steel stake plants flush onto uneven terrain without crossing build height, unloaded chunks,
     * or the world border.
     */
    private static double resolveGroundY(
            ServerLevel level,
            double x,
            int baseBlockY,
            double z,
            double fallbackY,
            int[] scanDeltas
    ) {
        if (!level.getWorldBorder().isWithinBounds(x, z)) {
            return fallbackY;
        }
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        BlockPos.MutableBlockPos floorPos = FLOOR_PROBE_POS.get();
        BlockPos.MutableBlockPos abovePos = ABOVE_PROBE_POS.get();

        for (int dy : scanDeltas) {
            int candidateY = baseBlockY + dy;
            floorPos.set(bx, candidateY - 1, bz);
            abovePos.set(bx, candidateY, bz);
            if (level.isOutsideBuildHeight(floorPos)
                    || level.isOutsideBuildHeight(abovePos)
                    || !level.isLoaded(floorPos)
                    || !level.isLoaded(abovePos)) {
                continue;
            }

            BlockState floorState = level.getBlockState(floorPos);
            BlockState aboveState = level.getBlockState(abovePos);
            if (floorState.isFaceSturdy(level, floorPos, Direction.UP)
                    && aboveState.getCollisionShape(level, abovePos).isEmpty()) {
                return candidateY;
            }
        }
        return fallbackY;
    }
}
