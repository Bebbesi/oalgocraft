package com.latexcraft.v2.utility;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.dimension.ModDimensionV2;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.nbt.CompoundTag;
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
import org.jetbrains.annotations.Nullable;

/**
 * Sculpted 3D glowing anchor monolith ({@code latexcraft:obsidian_resonance_obelisk},
 * {@code lightLevel = 12}) implementing {@link SimpleWaterloggedBlock}.
 *
 * <p>Right-clicking binds the player's persistent Latex Dimension return point (surviving death
 * via {@link Player#PERSISTED_NBT_TAG}) and simultaneously attunes any held
 * {@link ResonanceReturnShardItem} so the shard displays the exact bound coordinates.
 */
public final class ObsidianResonanceObeliskBlock extends Block implements SimpleWaterloggedBlock {

    public static final int LIGHT_LEVEL = 12;
    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    // Persistent player & shard NBT keys for bound obelisk coordinates
    public static final String TAG_OBELISK_BOUND = "latexcraft_obelisk_bound";
    public static final String TAG_OBELISK_X = "latexcraft_obelisk_x";
    public static final String TAG_OBELISK_Y = "latexcraft_obelisk_y";
    public static final String TAG_OBELISK_Z = "latexcraft_obelisk_z";
    public static final String TAG_OBELISK_DIM = "latexcraft_obelisk_dim";

    // Pre-allocated static ambient resonance particles (zero per-tick GC allocations)
    private static final DustParticleOptions OBELISK_VIOLET = new DustParticleOptions(0xB442FF, 0.78F);
    private static final DustParticleOptions OBELISK_CYAN = new DustParticleOptions(0x3CF2FF, 0.72F);

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(1.5, 0.0, 1.5, 14.5, 3.4, 14.5),
            Block.box(3.2, 3.4, 3.2, 12.8, 12.6, 12.8),
            Block.box(5.0, 12.6, 5.0, 11.0, 16.0, 11.0)
    );

    public ObsidianResonanceObeliskBlock(Properties properties) {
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
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return state.setValue(FACING, rotation.rotate(state.getValue(FACING)));
    }

    @Override
    protected BlockState mirror(BlockState state, Mirror mirror) {
        return state.setValue(FACING, mirror.mirror(state.getValue(FACING)));
    }

    @Override
    protected FluidState getFluidState(BlockState state) {
        return state.getValue(WATERLOGGED) ? Fluids.WATER.getSource() : super.getFluidState(state);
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
        if (state.getValue(WATERLOGGED)) {
            scheduledTickAccess.scheduleTick(pos, Fluids.WATER, Fluids.WATER.getTickDelay(level));
        }
        return super.updateShape(
                state,
                level,
                scheduledTickAccess,
                pos,
                direction,
                neighborPos,
                neighborState,
                random
        );
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType type) {
        return false;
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
            return bindReturnPoint(level, pos, player, stack);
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
        ItemStack shard = findHeldReturnShard(player);
        return bindReturnPoint(level, pos, player, shard);
    }

    private static @Nullable ItemStack findHeldReturnShard(Player player) {
        if (player.getMainHandItem().getItem() instanceof ResonanceReturnShardItem) {
            return player.getMainHandItem();
        }
        if (player.getOffhandItem().getItem() instanceof ResonanceReturnShardItem) {
            return player.getOffhandItem();
        }
        return null;
    }

    private static InteractionResult bindReturnPoint(
            Level level,
            BlockPos pos,
            Player player,
            @Nullable ItemStack shardStack
    ) {
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.PASS;
        }
        if (!serverLevel.dimension().equals(ModDimensionV2.LATEX_DIMENSION_KEY)) {
            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.obsidian_resonance_obelisk.wrong_dimension",
                    "The Obsidian Resonance Obelisk can only be bound inside The Latex Dimension."
            ).withStyle(ChatFormatting.RED));
            return InteractionResult.SUCCESS;
        }
        if (serverLevel.isOutsideBuildHeight(pos) || !serverLevel.getWorldBorder().isWithinBounds(pos)) {
            return InteractionResult.PASS;
        }

        String dimId = ModDimensionV2.LATEX_DIMENSION_KEY.identifier().toString();
        savePlayerBinding(player, pos, dimId);
        if (shardStack != null && shardStack.getItem() instanceof ResonanceReturnShardItem) {
            ResonanceReturnShardItem.writeBinding(shardStack, pos, dimId);
        }

        serverLevel.playSound(
                null,
                pos.getX() + 0.5,
                pos.getY() + 0.5,
                pos.getZ() + 0.5,
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                SoundSource.BLOCKS,
                0.85F,
                1.08F
        );
        serverLevel.playSound(
                null,
                pos.getX() + 0.5,
                pos.getY() + 0.5,
                pos.getZ() + 0.5,
                ModSoundsV2.PORTAL_HUM.get(),
                SoundSource.BLOCKS,
                0.55F,
                1.20F
        );
        spawnBindingPulse(serverLevel, pos);

        player.sendOverlayMessage(Component.translatableWithFallback(
                "message.latexcraft.obsidian_resonance_obelisk.bound",
                "Resonance Anchor bound at [%s, %s, %s] in The Latex Dimension.",
                pos.getX(),
                pos.getY(),
                pos.getZ()
        ).withStyle(ChatFormatting.AQUA, ChatFormatting.BOLD));
        return InteractionResult.SUCCESS;
    }

    /** Writes the player's bound obelisk coordinates into {@link Player#PERSISTED_NBT_TAG}. */
    public static void savePlayerBinding(Player player, BlockPos pos, String dimensionId) {
        CompoundTag root = player.getPersistentData();
        CompoundTag persisted = root.getCompoundOrEmpty(Player.PERSISTED_NBT_TAG);
        persisted.putBoolean(TAG_OBELISK_BOUND, true);
        persisted.putInt(TAG_OBELISK_X, pos.getX());
        persisted.putInt(TAG_OBELISK_Y, pos.getY());
        persisted.putInt(TAG_OBELISK_Z, pos.getZ());
        persisted.putString(TAG_OBELISK_DIM, dimensionId);
        root.put(Player.PERSISTED_NBT_TAG, persisted);
    }

    /** Reads the player's bound obelisk position from {@link Player#PERSISTED_NBT_TAG}, or {@code null}. */
    public static @Nullable BlockPos readPlayerBinding(Player player) {
        CompoundTag persisted = player.getPersistentData().getCompoundOrEmpty(Player.PERSISTED_NBT_TAG);
        if (!persisted.getBooleanOr(TAG_OBELISK_BOUND, false)) {
            return null;
        }
        String dim = persisted.getStringOr(TAG_OBELISK_DIM, "");
        if (!ModDimensionV2.LATEX_DIMENSION_KEY.identifier().toString().equals(dim)) {
            return null;
        }
        return new BlockPos(
                persisted.getIntOr(TAG_OBELISK_X, 0),
                persisted.getIntOr(TAG_OBELISK_Y, 64),
                persisted.getIntOr(TAG_OBELISK_Z, 0)
        );
    }

    private static void spawnBindingPulse(ServerLevel level, BlockPos pos) {
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.72;
        double cz = pos.getZ() + 0.5;
        int steps = 18;
        for (int i = 0; i < steps; i++) {
            double angle = (Math.PI * 2.0 * i) / steps;
            double r = 0.85;
            double px = cx + Math.cos(angle) * r;
            double pz = cz + Math.sin(angle) * r;
            double py = cy + Math.sin(angle * 2.0) * 0.22;
            DustParticleOptions dust = (i & 1) == 0 ? OBELISK_VIOLET : OBELISK_CYAN;
            level.sendParticles(dust, px, py, pz, 2, 0.04, 0.06, 0.04, 0.01);
            if (i % 3 == 0) {
                level.sendParticles(ParticleTypes.END_ROD, px, py + 0.25, pz, 1, 0.04, 0.12, 0.04, 0.02);
            }
        }
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(3) == 0) {
            double angle = random.nextDouble() * (Math.PI * 2.0);
            double radius = 0.20 + random.nextDouble() * 0.16;
            double x = pos.getX() + 0.50 + Math.cos(angle) * radius;
            double y = pos.getY() + 0.38 + random.nextDouble() * 0.52;
            double z = pos.getZ() + 0.50 + Math.sin(angle) * radius;
            DustParticleOptions dust = random.nextBoolean() ? OBELISK_VIOLET : OBELISK_CYAN;
            level.addParticle(dust, x, y, z, -Math.sin(angle) * 0.008, 0.020, Math.cos(angle) * 0.008);
        }
        if (random.nextInt(7) == 0) {
            double x = pos.getX() + 0.44 + random.nextDouble() * 0.12;
            double y = pos.getY() + 0.82 + random.nextDouble() * 0.22;
            double z = pos.getZ() + 0.44 + random.nextDouble() * 0.12;
            level.addParticle(ParticleTypes.END_ROD, x, y, z, 0.0, 0.016, 0.0);
        }
    }
}
