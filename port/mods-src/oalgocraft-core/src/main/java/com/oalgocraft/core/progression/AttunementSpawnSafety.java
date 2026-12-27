package com.oalgocraft.core.progression;

import net.minecraft.core.BlockPos;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.LightningRodBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Heightmap;

import java.util.Optional;

/**
 * Guarantees safe arrivals when teleporting with OalgoCraft Age Attunement items.
 *
 * <ul>
 *   <li>Targets {@code (0, 0)} in custom {@code oalgocraft:age*} dimensions instead of inheriting
 *       the Overworld's arbitrary respawn X/Z (which strands players in {@code oalgocraft:age16}'s
 *       outer void ring instead of the central Singularity arena).</li>
 *   <li>Searches a bounded spiral around the arrival origin for dry, solid, non-hazardous ground
 *       with two blocks of clear headroom (rejecting void columns, water, lava, fire, magma, and
 *       build-ceiling spires).</li>
 *   <li>Falls back to a 5x5 obsidian landing platform with a cleared 3x3x3 air chamber so players
 *       never fall into the void, spawn in fluids/fire, or suffocate inside terrain.</li>
 * </ul>
 */
public final class AttunementSpawnSafety {
    static final int SEARCH_RADIUS = 16;
    static final int SEARCH_STEP = 4;
    static final int PAD_HALF_WIDTH = 2;

    @FunctionalInterface
    interface ColumnProbe {
        /**
         * Inspects a single {@code (x, z)} column and returns the safe standing Y coordinate (the
         * player's feet position, directly above the floor block), or {@link Integer#MIN_VALUE} if
         * the column is void, fluid, hazardous, too high, or lacks 2-block clear headroom.
         */
        int findSafeStandingY(int x, int z);
    }

    private AttunementSpawnSafety() {
    }

    /**
     * Resolves the horizontal arrival origin. Overworld returns use the world's respawn point;
     * custom frontier dimensions anchor at {@code (0, 0)} so central-island dimensions like
     * {@code oalgocraft:age16} always land on their arena.
     */
    public static BlockPos resolveOrigin(ResourceKey<Level> target, BlockPos respawnPos) {
        if (Level.OVERWORLD.equals(target) && respawnPos != null) {
            return respawnPos;
        }
        return BlockPos.ZERO;
    }

    /**
     * Searches {@code (originX, originZ)} first, then expanding square rings up to
     * {@value #SEARCH_RADIUS} blocks at {@value #SEARCH_STEP}-block spacing, returning the first
     * safe standing position.
     */
    static Optional<BlockPos> findSafeColumn(ColumnProbe probe, int originX, int originZ) {
        int y0 = probe.findSafeStandingY(originX, originZ);
        if (y0 != Integer.MIN_VALUE) {
            return Optional.of(new BlockPos(originX, y0, originZ));
        }
        for (int radius = SEARCH_STEP; radius <= SEARCH_RADIUS; radius += SEARCH_STEP) {
            for (int dx = -radius; dx <= radius; dx += SEARCH_STEP) {
                for (int dz = -radius; dz <= radius; dz += SEARCH_STEP) {
                    if (Math.abs(dx) != radius && Math.abs(dz) != radius) {
                        continue;
                    }
                    int x = originX + dx;
                    int z = originZ + dz;
                    int y = probe.findSafeStandingY(x, z);
                    if (y != Integer.MIN_VALUE) {
                        return Optional.of(new BlockPos(x, y, z));
                    }
                }
            }
        }
        return Optional.empty();
    }

    /**
     * Computes the standing Y coordinate for a fallback obsidian platform, clamped safely inside
     * the dimension's buildable range {@code [minY + 16, maxY - 8]}.
     */
    static int computeFallbackPadY(int minY, int maxY, int seaLevel) {
        int preferred = seaLevel > minY
                ? Math.max(seaLevel + 1, minY + 16)
                : Math.max(minY + 64, 80);
        int lo = minY + 16;
        int hi = Math.max(lo, maxY - 8);
        return Math.max(lo, Math.min(hi, preferred));
    }

    public static boolean isHazardousFloor(BlockState state) {
        if (state.isAir() || !state.getFluidState().isEmpty()) {
            return true;
        }
        if (state.is(BlockTags.FIRE) || state.is(BlockTags.CAMPFIRES)) {
            return true;
        }
        Block block = state.getBlock();
        return block == Blocks.MAGMA_BLOCK
                || block == Blocks.CACTUS
                || block == Blocks.SWEET_BERRY_BUSH
                || block == Blocks.WITHER_ROSE
                || block == Blocks.POWDER_SNOW
                || block == Blocks.POINTED_DRIPSTONE
                || block == Blocks.SCULK_SHRIEKER
                || block instanceof LightningRodBlock
                || block == Blocks.LAVA
                || block == Blocks.WATER;
    }

    public static boolean isSafeHeadroom(ServerLevel level, BlockPos pos, BlockState state) {
        if (!state.getFluidState().isEmpty() || state.is(BlockTags.FIRE) || state.is(BlockTags.CAMPFIRES)) {
            return false;
        }
        Block block = state.getBlock();
        if (block == Blocks.POWDER_SNOW || block == Blocks.CACTUS || block == Blocks.SWEET_BERRY_BUSH
                || block == Blocks.WITHER_ROSE || block == Blocks.COBWEB) {
            return false;
        }
        return state.isAir() || (!state.isSuffocating(level, pos) && state.getCollisionShape(level, pos).isEmpty());
    }

    /**
     * Finds a safe landing coordinate in {@code destination}, generating arrival chunks as needed
     * and constructing an obsidian landing pad + cleared headroom only when no safe natural ground
     * exists nearby.
     */
    public static BlockPos resolveAndPrepareLanding(ServerLevel destination, ResourceKey<Level> target) {
        BlockPos origin = resolveOrigin(target, destination.getRespawnData().pos());
        int minY = destination.getMinY();
        int maxY = minY + destination.getHeight();

        Optional<BlockPos> natural = findSafeColumn((x, z) -> probeServerColumn(destination, x, z, minY, maxY),
                origin.getX(), origin.getZ());
        if (natural.isPresent()) {
            return natural.get();
        }

        int padY = computeFallbackPadY(minY, maxY, destination.getSeaLevel());
        buildSafePad(destination, origin.getX(), padY, origin.getZ());
        return new BlockPos(origin.getX(), padY, origin.getZ());
    }

    private static int probeServerColumn(ServerLevel level, int x, int z, int minY, int maxY) {
        // Level.getHeight returns minY for unloaded chunks: force chunk generation before sampling.
        level.getChunk(x >> 4, z >> 4);
        int y = level.getHeight(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES, x, z);
        if (y <= minY + 2 || y > maxY - 3) {
            return Integer.MIN_VALUE;
        }
        BlockPos floorPos = new BlockPos(x, y - 1, z);
        BlockState floor = level.getBlockState(floorPos);
        if (floor.getCollisionShape(level, floorPos).isEmpty() || isHazardousFloor(floor)) {
            return Integer.MIN_VALUE;
        }
        BlockPos feetPos = new BlockPos(x, y, z);
        BlockPos headPos = new BlockPos(x, y + 1, z);
        if (!isSafeHeadroom(level, feetPos, level.getBlockState(feetPos))
                || !isSafeHeadroom(level, headPos, level.getBlockState(headPos))) {
            return Integer.MIN_VALUE;
        }
        return y;
    }

    private static void buildSafePad(ServerLevel level, int cx, int standY, int cz) {
        BlockState obsidian = Blocks.OBSIDIAN.defaultBlockState();
        BlockState air = Blocks.AIR.defaultBlockState();
        for (int dx = -PAD_HALF_WIDTH; dx <= PAD_HALF_WIDTH; dx++) {
            for (int dz = -PAD_HALF_WIDTH; dz <= PAD_HALF_WIDTH; dz++) {
                int x = cx + dx;
                int z = cz + dz;
                level.getChunk(x >> 4, z >> 4);
                BlockPos floorPos = new BlockPos(x, standY - 1, z);
                BlockState existingFloor = level.getBlockState(floorPos);
                if (existingFloor.getCollisionShape(level, floorPos).isEmpty() || isHazardousFloor(existingFloor)) {
                    level.setBlockAndUpdate(floorPos, obsidian);
                }
            }
        }
        for (int dx = -1; dx <= 1; dx++) {
            for (int dz = -1; dz <= 1; dz++) {
                for (int dy = 0; dy <= 2; dy++) {
                    BlockPos clearPos = new BlockPos(cx + dx, standY + dy, cz + dz);
                    BlockState existing = level.getBlockState(clearPos);
                    if (!existing.isAir()) {
                        level.setBlockAndUpdate(clearPos, air);
                    }
                }
            }
        }
    }
}
