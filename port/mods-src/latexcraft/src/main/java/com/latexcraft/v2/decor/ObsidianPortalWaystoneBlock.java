package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.dimension.ModDimensionV2;
import com.latexcraft.v2.utility.ObsidianResonanceObeliskBlock;
import com.latexcraft.v2.utility.ResonanceReturnShardItem;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jspecify.annotations.Nullable;

/**
 * Interactive Functional Dimension Machine 3: {@code latexcraft:obsidian_portal_waystone}.
 *
 * <p>Ornate sculpted 3D glowing resonance anchor waystone ({@code light=12},
 * {@link SimpleWaterloggedBlock}). Right-clicking binds a held {@link ResonanceReturnShardItem}
 * and persistent player anchor in The Latex Dimension, or displays exact waystone coordinates &amp;
 * emits a glowing violet-cyan arcane glyph ring.
 */
public final class ObsidianPortalWaystoneBlock extends Block implements SimpleWaterloggedBlock {

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(1.5, 0.0, 1.5, 14.5, 3.0, 14.5),
            Block.box(3.5, 3.0, 3.5, 12.5, 13.5, 12.5),
            Block.box(5.0, 13.5, 5.0, 11.0, 16.0, 11.0)
    );

    private static final class WaystoneParticles {
        static final DustParticleOptions GLYPH_VIOLET = new DustParticleOptions(0xAE3CF8, 0.92F);
        static final DustParticleOptions GLYPH_CYAN = new DustParticleOptions(0x3CF4FF, 0.85F);
    }

    public ObsidianPortalWaystoneBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, WATERLOGGED);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(WATERLOGGED, fluid.isSourceOfType(Fluids.WATER));
    }

    @Override
    protected InteractionResult useItemOn(
            ItemStack stack,
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            InteractionHand hand,
            BlockHitResult hitResult
    ) {
        if (stack.getItem() instanceof ResonanceReturnShardItem) {
            return interactWaystone(level, pos, player, stack);
        }
        return InteractionResult.TRY_WITH_EMPTY_HAND;
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        ItemStack shard = findHeldShard(player);
        return interactWaystone(level, pos, player, shard);
    }

    private static @Nullable ItemStack findHeldShard(Player player) {
        if (player.getMainHandItem().getItem() instanceof ResonanceReturnShardItem) {
            return player.getMainHandItem();
        }
        if (player.getOffhandItem().getItem() instanceof ResonanceReturnShardItem) {
            return player.getOffhandItem();
        }
        return null;
    }

    private static InteractionResult interactWaystone(
            Level level,
            BlockPos pos,
            Player player,
            @Nullable ItemStack shard
    ) {
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.PASS;
        }
        if (serverLevel.isOutsideBuildHeight(pos) || !serverLevel.getWorldBorder().isWithinBounds(pos)) {
            return InteractionResult.PASS;
        }

        spawnGlyphRing(serverLevel, pos);
        serverLevel.playSound(null, pos.getX() + 0.5, pos.getY() + 0.7, pos.getZ() + 0.5,
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.85F, 1.10F);
        serverLevel.playSound(null, pos.getX() + 0.5, pos.getY() + 0.7, pos.getZ() + 0.5,
                ModSoundsV2.PORTAL_HUM.get(), SoundSource.BLOCKS, 0.55F, 1.22F);

        boolean inLatexDim = serverLevel.dimension().equals(ModDimensionV2.LATEX_DIMENSION_KEY);
        if (shard != null && inLatexDim) {
            String dimId = ModDimensionV2.LATEX_DIMENSION_KEY.identifier().toString();
            ObsidianResonanceObeliskBlock.savePlayerBinding(player, pos, dimId);
            ResonanceReturnShardItem.writeBinding(shard, pos, dimId);
            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.obsidian_portal_waystone.bound",
                    "Portal Waystone attuned to Return Shard at [%s, %s, %s]!",
                    pos.getX(), pos.getY(), pos.getZ()
            ).withStyle(ChatFormatting.AQUA, ChatFormatting.BOLD));
        } else if (shard != null) {
            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.obsidian_portal_waystone.wrong_dimension",
                    "Waystone [%s, %s, %s] — Return Shards attune inside The Latex Dimension.",
                    pos.getX(), pos.getY(), pos.getZ()
            ).withStyle(ChatFormatting.YELLOW));
        } else {
            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.obsidian_portal_waystone.coords",
                    "Obsidian Portal Waystone [%s, %s, %s] (%s)",
                    pos.getX(), pos.getY(), pos.getZ(), serverLevel.dimension().identifier().getPath()
            ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.BOLD));
        }
        return InteractionResult.SUCCESS;
    }

    private static void spawnGlyphRing(ServerLevel level, BlockPos pos) {
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.75;
        double cz = pos.getZ() + 0.5;
        for (int i = 0; i < 18; i++) {
            double ang = (Math.PI * 2.0 * i) / 18.0;
            double r = 0.95;
            double px = cx + Math.cos(ang) * r;
            double pz = cz + Math.sin(ang) * r;
            double py = cy + Math.sin(ang * 3.0) * 0.18;
            DustParticleOptions dust = (i & 1) == 0 ? WaystoneParticles.GLYPH_VIOLET : WaystoneParticles.GLYPH_CYAN;
            level.sendParticles(dust, px, py, pz, 1, 0.03, 0.04, 0.03, 0.01);
            if (i % 3 == 0) {
                level.sendParticles(ParticleTypes.END_ROD, px, py + 0.2, pz, 1, 0.04, 0.10, 0.04, 0.02);
            }
        }
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(3) == 0) {
            double ang = random.nextDouble() * (Math.PI * 2.0);
            double r = 0.28 + random.nextDouble() * 0.16;
            DustParticleOptions dust = random.nextBoolean()
                    ? WaystoneParticles.GLYPH_VIOLET
                    : WaystoneParticles.GLYPH_CYAN;
            level.addParticle(dust, pos.getX() + 0.5 + Math.cos(ang) * r,
                    pos.getY() + 0.45 + random.nextDouble() * 0.55,
                    pos.getZ() + 0.5 + Math.sin(ang) * r, 0.0, 0.018, 0.0);
        }
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
    }

    @Override
    protected VoxelShape getOcclusionShape(BlockState state) {
        return Shapes.empty();
    }

    @Override
    protected boolean useShapeForLightOcclusion(BlockState state) {
        return false;
    }

    @Override
    protected FluidState getFluidState(BlockState state) {
        return state.getValue(WATERLOGGED) ? Fluids.WATER.getSource() : super.getFluidState(state);
    }

    @Override
    protected BlockState updateShape(
            BlockState state, LevelReader level, ScheduledTickAccess scheduledTickAccess,
            BlockPos pos, Direction direction, BlockPos neighborPos, BlockState neighborState, RandomSource random
    ) {
        if (state.getValue(WATERLOGGED)) {
            scheduledTickAccess.scheduleTick(pos, Fluids.WATER, Fluids.WATER.getTickDelay(level));
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return state.setValue(FACING, rotation.rotate(state.getValue(FACING)));
    }

    @Override
    protected BlockState mirror(BlockState state, Mirror mirror) {
        return state.rotate(mirror.getRotation(state.getValue(FACING)));
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType type) {
        return false;
    }
}
