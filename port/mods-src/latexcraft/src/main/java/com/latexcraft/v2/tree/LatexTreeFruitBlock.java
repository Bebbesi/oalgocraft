package com.latexcraft.v2.tree;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModSoundsV2;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.BlockTags;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.BonemealSource;
import net.minecraft.world.level.block.BonemealableBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.IntegerProperty;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Hanging glossy black spherical fruit beneath {@link LatexTreeLeavesBlock}
 * ({@code latexcraft:latex_tree_fruit_block}, {@code age=0..2}).
 *
 * <p>Right-clicking when ripe ({@code age == 2}) pops {@code processed_latex_orb} with
 * {@code latex_tree_fruit_pop} SFX and resets the bud to {@code age == 0}. Breaking when ripe
 * also drops {@code processed_latex_orb} via block loot table and plays the pop SFX.
 */
public class LatexTreeFruitBlock extends Block implements BonemealableBlock {
    public static final IntegerProperty AGE = BlockStateProperties.AGE_2;

    /** Exact hanging pixel bounds coordinated with {@code w5-bb-latex-tree} (#2061). */
    private static final VoxelShape SHAPE_AGE_0 = Block.box(6.0, 10.0, 6.0, 10.0, 16.0, 10.0);
    private static final VoxelShape SHAPE_AGE_1 = Block.box(5.0, 7.0, 5.0, 11.0, 16.0, 11.0);
    private static final VoxelShape SHAPE_AGE_2 = Block.box(4.0, 3.0, 4.0, 12.0, 16.0, 12.0);

    private static final DustParticleOptions POP_PARTICLE =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 0.9f);

    public LatexTreeFruitBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any().setValue(AGE, LatexTreeConstants.FRUIT_MIN_AGE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(AGE);
    }

    @Override
    protected VoxelShape getShape(
            BlockState state,
            BlockGetter level,
            BlockPos pos,
            CollisionContext context
    ) {
        return switch (state.getValue(AGE)) {
            case 0 -> SHAPE_AGE_0;
            case 1 -> SHAPE_AGE_1;
            default -> SHAPE_AGE_2;
        };
    }

    @Override
    protected boolean canSurvive(BlockState state, LevelReader level, BlockPos pos) {
        BlockState above = level.getBlockState(pos.above());
        return above.is(ModLatexTreeV2.LATEX_TREE_LEAVES.get()) || above.is(BlockTags.LEAVES);
    }

    @Override
    protected BlockState updateShape(
            BlockState state,
            LevelReader level,
            ScheduledTickAccess scheduledTickAccess,
            BlockPos pos,
            Direction direction,
            BlockPos neighborPos,
            BlockState neighborState,
            RandomSource random
    ) {
        if (direction == Direction.UP && !canSurvive(state, level, pos)) {
            return Blocks.AIR.defaultBlockState();
        }
        return super.updateShape(
                state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random
        );
    }

    @Override
    protected boolean isRandomlyTicking(BlockState state) {
        return !LatexTreeMath.isFruitRipe(state.getValue(AGE));
    }

    @Override
    protected void randomTick(BlockState state, ServerLevel level, BlockPos pos, RandomSource random) {
        int currentAge = state.getValue(AGE);
        int nextAge = LatexTreeMath.computeNextFruitAge(
                currentAge,
                LatexTreeConstants.FRUIT_MAX_AGE,
                random.nextDouble(),
                LatexTreeConstants.FRUIT_MATURE_CHANCE
        );
        if (nextAge != currentAge) {
            level.setBlock(pos, state.setValue(AGE, nextAge), Block.UPDATE_CLIENTS);
        }
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        if (!LatexTreeMath.isFruitRipe(state.getValue(AGE))) {
            return InteractionResult.PASS;
        }

        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }

        int dropCount = 1 + (level.getRandom().nextInt(3) == 0 ? 1 : 0);
        popResource(level, pos, new ItemStack(ModLatexTreeV2.PROCESSED_LATEX_ORB.get(), dropCount));
        level.playSound(
                null,
                pos,
                ModSoundsV2.LATEX_TREE_FRUIT_POP.get(),
                SoundSource.BLOCKS,
                0.9f,
                0.95f + level.getRandom().nextFloat() * 0.15f
        );
        if (level instanceof ServerLevel serverLevel) {
            serverLevel.sendParticles(
                    POP_PARTICLE,
                    pos.getX() + 0.5,
                    pos.getY() + 0.45,
                    pos.getZ() + 0.5,
                    8,
                    0.18,
                    0.18,
                    0.18,
                    0.02
            );
        }
        level.setBlock(pos, state.setValue(AGE, LatexTreeConstants.FRUIT_MIN_AGE), Block.UPDATE_CLIENTS);
        return InteractionResult.SUCCESS_SERVER;
    }

    @Override
    public BlockState playerWillDestroy(Level level, BlockPos pos, BlockState state, Player player) {
        if (!level.isClientSide() && LatexTreeMath.isFruitRipe(state.getValue(AGE))) {
            level.playSound(
                    null,
                    pos,
                    ModSoundsV2.LATEX_TREE_FRUIT_POP.get(),
                    SoundSource.BLOCKS,
                    0.85f,
                    1.0f
            );
        }
        return super.playerWillDestroy(level, pos, state, player);
    }

    @Override
    public boolean isValidBonemealTarget(
            LevelReader level,
            BlockPos pos,
            BlockState state,
            BonemealSource source
    ) {
        return !LatexTreeMath.isFruitRipe(state.getValue(AGE));
    }

    @Override
    public boolean isBonemealSuccess(
            Level level,
            RandomSource random,
            BlockPos pos,
            BlockState state,
            BonemealSource source
    ) {
        return true;
    }

    @Override
    public void performBonemeal(
            ServerLevel level,
            RandomSource random,
            BlockPos pos,
            BlockState state,
            BonemealSource source
    ) {
        int nextAge = Math.min(LatexTreeConstants.FRUIT_MAX_AGE, state.getValue(AGE) + 1);
        level.setBlock(pos, state.setValue(AGE, nextAge), Block.UPDATE_CLIENTS);
    }
}
