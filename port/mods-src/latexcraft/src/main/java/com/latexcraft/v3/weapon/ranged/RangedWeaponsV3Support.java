package com.latexcraft.v3.weapon.ranged;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.fluid.ModMoltenFluidV3;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.ParticleOptions;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import org.jetbrains.annotations.Nullable;

/**
 * Shared server-safe, zero-GC utility helpers for all 5 V3 Ranged, Grapple &amp; Aquatic Weapons
 * and their projectile entities.
 */
final class RangedWeaponsV3Support {

    private static final ThreadLocal<BlockPos.MutableBlockPos> FLUID_PROBE =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private RangedWeaponsV3Support() {}

    static EquipmentSlot slotForHand(InteractionHand hand) {
        return hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND;
    }

    /** Returns {@code true} when {@code entity} is standing inside any LatexCraft fluid. */
    static boolean isInLatexFluid(Level level, Entity entity) {
        if (level == null || entity == null) {
            return false;
        }
        BlockPos.MutableBlockPos probe = FLUID_PROBE.get();
        probe.set(entity.getBlockX(), entity.getBlockY(), entity.getBlockZ());
        if (level.isOutsideBuildHeight(probe) || !level.isLoaded(probe)) {
            return false;
        }
        FluidState fluidState = level.getFluidState(probe);
        if (fluidState.isEmpty()) {
            return false;
        }
        Fluid fluid = fluidState.getType();
        return ModFluidsV2.isAnyV2Fluid(fluid)
                || FluidRegistry.isLatexFluid(fluid)
                || fluidState.is(ModMoltenFluidV3.FLUID_TAG_MOLTEN_LATEX);
    }

    /** Returns {@code true} when {@code entity} is submerged in water or any LatexCraft liquid. */
    static boolean isSubmergedAquatic(Level level, Entity entity) {
        return entity != null && (entity.isInWater() || isInLatexFluid(level, entity));
    }

    /** Returns {@code true} when {@code entity} is wet from water, rain, or any LatexCraft liquid. */
    static boolean isWetOrAquatic(Level level, Entity entity) {
        return entity != null && (entity.isInWaterOrRain() || isInLatexFluid(level, entity));
    }

    /** Validates whether {@code candidate} may be damaged by an AoE/chain attack from {@code owner}. */
    static boolean isValidHostileAoETarget(@Nullable Entity owner, LivingEntity candidate) {
        if (candidate == null
                || candidate == owner
                || !candidate.isAlive()
                || candidate.isSpectator()) {
            return false;
        }
        if (owner != null && candidate.isAlliedTo(owner)) {
            return false;
        }
        if (owner instanceof Player wielder) {
            if (candidate instanceof Player otherPlayer) {
                return !otherPlayer.isCreative() && wielder.canHarmPlayer(otherPlayer);
            }
            if (candidate instanceof TamableAnimal pet && pet.isOwnedBy(wielder)) {
                return false;
            }
            if (candidate instanceof Enemy || candidate.getType().getCategory() == MobCategory.MONSTER) {
                return true;
            }
            if (candidate instanceof Mob mob && mob.getTarget() == wielder) {
                return true;
            }
            return candidate == wielder.getLastHurtByMob();
        }
        return candidate instanceof Enemy || candidate.getType().getCategory() == MobCategory.MONSTER;
    }

    /** Validates whether a direct targeted lash/hit from {@code player} may strike {@code target}. */
    static boolean isValidDirectTarget(Player player, LivingEntity target) {
        if (target == null
                || target == player
                || !target.isAlive()
                || target.isSpectator()
                || target.isAlliedTo(player)) {
            return false;
        }
        if (target instanceof Player other) {
            return !other.isCreative() && player.canHarmPlayer(other);
        }
        if (target instanceof TamableAnimal pet && pet.isOwnedBy(player)) {
            return false;
        }
        return true;
    }

    /** Applies velocity and synchronizes immediately with remote players for responsive motion. */
    static void applyAndSyncVelocity(LivingEntity entity, double vx, double vy, double vz) {
        entity.setDeltaMovement(vx, vy, vz);
        entity.needsSync = true;
        if (entity instanceof ServerPlayer serverPlayer) {
            serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
        }
    }

    /** Emits a crisp particle beam/tether segment between two world coordinates with zero Vec3 allocs. */
    static void spawnParticleLine(
            ServerLevel level,
            ParticleOptions particle,
            double x0, double y0, double z0,
            double x1, double y1, double z1,
            int steps,
            double jitter
    ) {
        int safeSteps = Math.clamp(steps, 2, 24);
        for (int i = 1; i <= safeSteps; i++) {
            double t = (double) i / safeSteps;
            double x = x0 + (x1 - x0) * t;
            double y = y0 + (y1 - y0) * t;
            double z = z0 + (z1 - z0) * t;
            level.sendParticles(particle, x, y, z, 1, jitter, jitter, jitter, 0.01);
        }
    }
}
