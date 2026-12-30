package com.latexcraft.v2.tree;

import com.latexcraft.v2.LatexV2Contracts;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.LeavesBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Jet-black glossy foliage of the unique Latex Tree ({@code latexcraft:latex_tree_leaves}).
 *
 * <p>Periodically spawns hanging {@link LatexTreeFruitBlock} orbs directly underneath air gaps
 * and emits subtle glossy black shimmer droplets beneath the canopy.
 */
public class LatexTreeLeavesBlock extends LeavesBlock {
    private static final DustParticleOptions BLACK_SHIMMER_PARTICLE =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 0.75f);

    public LatexTreeLeavesBlock(BlockBehaviour.Properties properties) {
        super(Optional.empty(), properties);
    }

    @Override
    protected boolean isRandomlyTicking(BlockState state) {
        // Always allow random ticks on non-persistent canopy leaves so they can spawn hanging fruit.
        return !state.getValue(PERSISTENT) || super.isRandomlyTicking(state);
    }

    @Override
    protected void randomTick(BlockState state, ServerLevel level, BlockPos pos, RandomSource random) {
        super.randomTick(state, level, pos, random);

        // If the leaf decayed away during super.randomTick, stop here.
        BlockState current = level.getBlockState(pos);
        if (!current.is(this) || decaying(current)) {
            return;
        }

        BlockPos belowPos = pos.below();
        if (level.isOutsideBuildHeight(belowPos)) {
            return;
        }
        boolean belowIsAir = level.getBlockState(belowPos).isAir();
        boolean persistent = current.getValue(PERSISTENT);
        if (!LatexTreeMath.shouldSpawnFruitUnderLeaf(
                belowIsAir,
                persistent,
                random.nextDouble(),
                LatexTreeConstants.FRUIT_SPAWN_CHANCE
        )) {
            return;
        }

        // Avoid overcrowding: skip if an adjacent horizontal spot already has a hanging fruit.
        if (hasAdjacentFruit(level, belowPos)) {
            return;
        }

        level.setBlock(
                belowPos,
                ModLatexTreeV2.LATEX_TREE_FRUIT_BLOCK.get().defaultBlockState(),
                Block.UPDATE_ALL
        );
    }

    private static boolean hasAdjacentFruit(ServerLevel level, BlockPos center) {
        Block fruitBlock = ModLatexTreeV2.LATEX_TREE_FRUIT_BLOCK.get();
        BlockPos north = center.north();
        if (level.isLoaded(north) && level.getBlockState(north).is(fruitBlock)) {
            return true;
        }
        BlockPos south = center.south();
        if (level.isLoaded(south) && level.getBlockState(south).is(fruitBlock)) {
            return true;
        }
        BlockPos east = center.east();
        if (level.isLoaded(east) && level.getBlockState(east).is(fruitBlock)) {
            return true;
        }
        BlockPos west = center.west();
        return level.isLoaded(west) && level.getBlockState(west).is(fruitBlock);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        super.animateTick(state, level, pos, random);
        if (random.nextInt(14) == 0 && level.getBlockState(pos.below()).isAir()) {
            double x = pos.getX() + 0.15 + random.nextDouble() * 0.7;
            double y = pos.getY() - 0.05;
            double z = pos.getZ() + 0.15 + random.nextDouble() * 0.7;
            level.addParticle(BLACK_SHIMMER_PARTICLE, x, y, z, 0.0, -0.04, 0.0);
        }
    }
}
