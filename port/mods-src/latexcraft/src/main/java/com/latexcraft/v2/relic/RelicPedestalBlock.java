package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.mob.v3.ModBossTrophiesV3;
import java.util.Objects;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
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
 * Sculpted 3D obsidian-and-chrome boss trophy display pedestal implementing
 * {@link SimpleWaterloggedBlock}, horizontal {@code facing}, subtle zero-allocation ambient aura
 * particles, and live in-world boss trophy mounting/unmounting.
 */
public class RelicPedestalBlock extends Block implements SimpleWaterloggedBlock {
    public static final int LIGHT_LEVEL = 10;
    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    /** Shared stepped plinth shape (Y = 0..9.8). */
    private static final VoxelShape BLANK_SHAPE = Shapes.or(
            Block.box(1.5, 0.0, 1.5, 14.5, 2.6, 14.5),
            Block.box(3.4, 2.6, 3.4, 12.6, 7.2, 12.6),
            Block.box(2.0, 7.2, 2.0, 14.0, 9.8, 14.0)
    );

    /** Mounted relic display shape including sculpted trophy silhouette (Y = 0..15.8). */
    private static final VoxelShape MOUNTED_SHAPE = Shapes.or(
            BLANK_SHAPE,
            Block.box(4.2, 9.8, 4.2, 11.8, 15.8, 11.8)
    );

    /** Static pre-allocated aura dust particles (zero per-tick GC allocations in animateTick). */
    private static final DustParticleOptions BLANK_AURA = new DustParticleOptions(0x5CE8F5, 0.55F);
    private static final DustParticleOptions SOVEREIGN_PRIMARY = new DustParticleOptions(0xA838F4, 0.72F);
    private static final DustParticleOptions SOVEREIGN_SECONDARY = new DustParticleOptions(0xF058B2, 0.58F);
    private static final DustParticleOptions BROODMOTHER_PRIMARY = new DustParticleOptions(0xE858C8, 0.72F);
    private static final DustParticleOptions BROODMOTHER_SECONDARY = new DustParticleOptions(0xA24CE8, 0.58F);
    private static final DustParticleOptions ARCHITECT_PRIMARY = new DustParticleOptions(0x3CF4FF, 0.72F);
    private static final DustParticleOptions ARCHITECT_SECONDARY = new DustParticleOptions(0xA4E8FF, 0.58F);
    private static final DustParticleOptions SERAPH_PRIMARY = new DustParticleOptions(0xF2445C, 0.72F);
    private static final DustParticleOptions SERAPH_SECONDARY = new DustParticleOptions(0xF6B846, 0.60F);

    /** Identifies which boss trophy (if any) is displayed on this pedestal variant. */
    public enum PedestalVariant {
        BLANK(ModRelicPedestalsV3.OBSIDIAN_RELIC_PEDESTAL_ID, null, 0x5CE8F5, 0x3894A8),
        SOVEREIGN_CROWN(
                ModRelicPedestalsV3.SOVEREIGN_CROWN_PEDESTAL_ID,
                ModBossTrophiesV3.SOVEREIGN_ABYSSAL_CROWN_ID,
                0xA838F4,
                0xF058B2
        ),
        BROODMOTHER_HEART(
                ModRelicPedestalsV3.BROODMOTHER_HEART_PEDESTAL_ID,
                ModBossTrophiesV3.BROODMOTHER_CRYSTAL_HEART_ID,
                0xE858C8,
                0xA24CE8
        ),
        ARCHITECT_CORE(
                ModRelicPedestalsV3.ARCHITECT_CORE_PEDESTAL_ID,
                ModBossTrophiesV3.ARCHITECT_PRIME_CORE_ID,
                0x3CF4FF,
                0xA4E8FF
        ),
        SERAPH_HALO(
                ModRelicPedestalsV3.SERAPH_HALO_PEDESTAL_ID,
                ModBossTrophiesV3.CRIMSON_SERAPH_HALO_ID,
                0xF2445C,
                0xF6B846
        );

        private final String blockId;
        private final @Nullable String trophyItemId;
        private final int primaryRgb;
        private final int secondaryRgb;

        PedestalVariant(String blockId, @Nullable String trophyItemId, int primaryRgb, int secondaryRgb) {
            this.blockId = blockId;
            this.trophyItemId = trophyItemId;
            this.primaryRgb = primaryRgb;
            this.secondaryRgb = secondaryRgb;
        }

        public String blockId() {
            return blockId;
        }

        public @Nullable String trophyItemId() {
            return trophyItemId;
        }

        public boolean hasTrophy() {
            return trophyItemId != null;
        }

        public int primaryRgb() {
            return primaryRgb;
        }

        public int secondaryRgb() {
            return secondaryRgb;
        }

        public DustParticleOptions primaryParticle() {
            return switch (this) {
                case BLANK -> BLANK_AURA;
                case SOVEREIGN_CROWN -> SOVEREIGN_PRIMARY;
                case BROODMOTHER_HEART -> BROODMOTHER_PRIMARY;
                case ARCHITECT_CORE -> ARCHITECT_PRIMARY;
                case SERAPH_HALO -> SERAPH_PRIMARY;
            };
        }

        public DustParticleOptions secondaryParticle() {
            return switch (this) {
                case BLANK -> BLANK_AURA;
                case SOVEREIGN_CROWN -> SOVEREIGN_SECONDARY;
                case BROODMOTHER_HEART -> BROODMOTHER_SECONDARY;
                case ARCHITECT_CORE -> ARCHITECT_SECONDARY;
                case SERAPH_HALO -> SERAPH_SECONDARY;
            };
        }
    }

    private final PedestalVariant variant;

    public RelicPedestalBlock(Properties properties, PedestalVariant variant) {
        super(properties);
        this.variant = Objects.requireNonNull(variant, "variant must not be null");
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false));
    }

    public PedestalVariant getVariant() {
        return this.variant;
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, WATERLOGGED);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluidState = context.getClickedFluidState();
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(WATERLOGGED, fluidState.isSourceOfType(Fluids.WATER));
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
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return this.variant.hasTrophy() ? MOUNTED_SHAPE : BLANK_SHAPE;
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
        return state.rotate(mirror.getRotation(state.getValue(FACING)));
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
        if (this.variant != PedestalVariant.BLANK || stack.isEmpty()) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }
        Block mountedBlock = ModRelicPedestalsV3.resolveMountedPedestalForTrophy(stack.getItem());
        if (mountedBlock == null) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        BlockState nextState = mountedBlock.defaultBlockState()
                .setValue(FACING, state.getValue(FACING))
                .setValue(WATERLOGGED, state.getValue(WATERLOGGED));
        level.setBlock(pos, nextState, Block.UPDATE_ALL);
        if (!player.getAbilities().instabuild) {
            stack.shrink(1);
        }
        level.playSound(null, pos, ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.72F, 1.15F);
        return InteractionResult.SUCCESS;
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        if (!this.variant.hasTrophy() || !player.isShiftKeyDown()) {
            return InteractionResult.PASS;
        }
        Item trophyItem = ModRelicPedestalsV3.resolveTrophyItemForVariant(this.variant);
        Block blankBlock = ModRelicPedestalsV3.resolveBlankPedestalBlock();
        if (trophyItem == null || blankBlock == null) {
            return InteractionResult.PASS;
        }
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        BlockState reverted = blankBlock.defaultBlockState()
                .setValue(FACING, state.getValue(FACING))
                .setValue(WATERLOGGED, state.getValue(WATERLOGGED));
        level.setBlock(pos, reverted, Block.UPDATE_ALL);
        ItemStack returned = new ItemStack(trophyItem);
        if (!player.addItem(returned)) {
            Block.popResource(level, pos.above(), returned);
        }
        level.playSound(null, pos, ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.65F, 0.86F);
        return InteractionResult.SUCCESS;
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (this.variant == PedestalVariant.BLANK) {
            // Subtle idle rune shimmer on blank pedestal
            if (random.nextInt(5) != 0) {
                return;
            }
            double x = pos.getX() + 0.35 + random.nextDouble() * 0.30;
            double y = pos.getY() + 0.64 + random.nextDouble() * 0.08;
            double z = pos.getZ() + 0.35 + random.nextDouble() * 0.30;
            level.addParticle(BLANK_AURA, x, y, z, 0.0, 0.012, 0.0);
            return;
        }
        // Subtle rising bioluminescent relic aura motes around the mounted boss trophy
        if (random.nextInt(3) != 0) {
            return;
        }
        double angle = random.nextDouble() * (Math.PI * 2.0);
        double radius = 0.24 + random.nextDouble() * 0.14;
        double x = pos.getX() + 0.5 + Math.cos(angle) * radius;
        double y = pos.getY() + 0.62 + random.nextDouble() * 0.34;
        double z = pos.getZ() + 0.5 + Math.sin(angle) * radius;
        DustParticleOptions particle = random.nextBoolean()
                ? this.variant.primaryParticle()
                : this.variant.secondaryParticle();
        level.addParticle(particle, x, y, z, 0.0, 0.018, 0.0);
    }
}
