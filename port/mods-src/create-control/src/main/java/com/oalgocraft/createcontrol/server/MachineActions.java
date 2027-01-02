package com.oalgocraft.createcontrol.server;

import com.simibubi.create.Create;
import com.simibubi.create.content.contraptions.AbstractContraptionEntity;
import com.simibubi.create.content.trains.entity.Train;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.function.BiFunction;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.ExperienceOrb;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;

/** Changes the world. Callers have already checked that the player is an admin. */
final class MachineActions {
    /** True while a machine is deleted without drops. Deleting happens within one call on the server thread. */
    private static boolean suppressDrops;

    private MachineActions() {
    }

    static boolean isSuppressed(Entity entity) {
        return suppressDrops && (entity instanceof ItemEntity || entity instanceof ExperienceOrb);
    }

    /** @return false when the machine is no longer there */
    static boolean delete(ServerPlayer admin, MachineTarget target, boolean dropItems) {
        MinecraftServer server = admin.level().getServer();
        // Block entities drop their content themselves when removed, so "no drops" has to stop the items on their way out.
        suppressDrops = !dropItems;
        try {
            return switch (target) {
                case MachineTarget.OfBlock block -> {
                    ServerLevel level = server.getLevel(block.dimension());
                    yield level != null && level.isLoaded(block.pos()) && level.getBlockState(block.pos()).is(block.block())
                            && level.destroyBlock(block.pos(), dropItems, admin, Block.UPDATE_LIMIT);
                }
                case MachineTarget.OfContraption contraption -> {
                    ServerLevel level = server.getLevel(contraption.dimension());
                    if (level != null && level.getEntity(contraption.entity()) instanceof AbstractContraptionEntity entity && entity.isAlive()) {
                        entity.ejectPassengers();
                        entity.discard();
                        yield true;
                    }
                    yield false;
                }
                case MachineTarget.OfTrain ofTrain -> {
                    Train train = Create.RAILWAYS.trains.get(ofTrain.train());
                    if (train == null || train.invalid) {
                        yield false;
                    }
                    // Same as "/create train remove": Create drops the train on its next tick and tells the clients.
                    train.invalid = true;
                    yield true;
                }
            };
        } finally {
            suppressDrops = false;
        }
    }

    static boolean teleport(ServerPlayer admin, MachineTarget target) {
        MinecraftServer server = admin.level().getServer();
        ResourceKey<Level> dimension;
        BlockPos pos;
        boolean projectOutOfSubLevel = false;
        switch (target) {
            case MachineTarget.OfBlock block -> {
                dimension = block.dimension();
                pos = block.pos();
                projectOutOfSubLevel = true;
            }
            case MachineTarget.OfContraption contraption -> {
                dimension = contraption.dimension();
                ServerLevel level = server.getLevel(dimension);
                Entity entity = level == null ? null : level.getEntity(contraption.entity());
                pos = entity == null ? null : entity.blockPosition();
                projectOutOfSubLevel = true;
            }
            case MachineTarget.OfTrain ofTrain -> {
                Train train = Create.RAILWAYS.trains.get(ofTrain.train());
                List<ResourceKey<Level>> dimensions = train == null ? List.of() : train.getPresentDimensions();
                dimension = dimensions.isEmpty() ? null : dimensions.getFirst();
                Optional<BlockPos> position = dimension == null ? Optional.empty() : train.getPositionInDimension(dimension);
                pos = position.orElse(null);
            }
        }
        ServerLevel level = dimension == null ? null : server.getLevel(dimension);
        if (level == null || pos == null) {
            return false;
        }
        BlockPos worldPos = resolveTeleportPos(level, pos, projectOutOfSubLevel, VoidRescue.SABLE,
                VoidRescue.SABLE ? SableMachines::worldPosition : null);
        BlockPos free = freeSpotNear(level, worldPos);
        return admin.teleportTo(level, free.getX() + 0.5, free.getY(), free.getZ() + 0.5, Set.of(), admin.getYRot(), admin.getXRot(), true);
    }

    /**
     * Converts a machine's stored block or contraption position into world space when Sable is installed, so teleporting
     * lands near the ship in the world instead of inside Sable's remote sub-level storage region.
     */
    static BlockPos resolveTeleportPos(Level level, BlockPos pos, boolean projectOutOfSubLevel, boolean sableLoaded,
                                       BiFunction<Level, BlockPos, BlockPos> projector) {
        if (!projectOutOfSubLevel || !sableLoaded || projector == null) {
            return pos;
        }
        BlockPos projected = projector.apply(level, pos);
        return projected != null ? projected : pos;
    }

    /** Two free blocks close to the machine, so an admin does not end up inside a wall. */
    private static BlockPos freeSpotNear(ServerLevel level, BlockPos pos) {
        for (BlockPos spot : BlockPos.withinBoxByManhattanDistance(pos, 3, 4, 3)) {
            if (isFree(level, spot) && isFree(level, spot.above()) && isSolidGround(level, spot.below())) {
                return spot.immutable();
            }
        }
        return clampFallbackPos(pos, level.getMinY(), level.getMaxY());
    }

    static BlockPos clampFallbackPos(BlockPos pos, int minY, int maxY) {
        int clampedY = Math.clamp(pos.getY() + 1, minY + 1, Math.max(minY + 1, maxY - 2));
        return new BlockPos(pos.getX(), clampedY, pos.getZ());
    }

    private static boolean isFree(ServerLevel level, BlockPos pos) {
        return level.isLoaded(pos)
                && level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()
                && level.getFluidState(pos).isEmpty();
    }

    private static boolean isSolidGround(ServerLevel level, BlockPos pos) {
        return level.isLoaded(pos)
                && (!level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()
                || !level.getFluidState(pos).isEmpty());
    }
}
