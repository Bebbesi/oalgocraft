package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import java.util.Objects;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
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
import org.jspecify.annotations.Nullable;

/**
 * Sculpted 3D obsidian-and-chrome Wave v1.0.66 (V8) Boss 9 &amp; Boss 10 trophy display pedestal
 * implementing {@link SimpleWaterloggedBlock}, horizontal {@code facing}, {@code light=10},
 * zero-allocation ambient aura particles, and sneak-right-click trophy unmounting back to
 * {@code latexcraft:obsidian_relic_pedestal}.
 */
public class RelicPedestalV8Block extends Block implements SimpleWaterloggedBlock {
    public static final int LIGHT_LEVEL = 10;
    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    /** Mounted relic display shape matching V3/V5/V6 stepped plinth + sculpted apex relic (Y = 0..15.8). */
    private static final VoxelShape MOUNTED_SHAPE = Shapes.or(
            Block.box(1.5, 0.0, 1.5, 14.5, 2.6, 14.5),
            Block.box(3.4, 2.6, 3.4, 12.6, 7.2, 12.6),
            Block.box(2.0, 7.2, 2.0, 14.0, 9.8, 14.0),
            Block.box(4.0, 9.8, 4.0, 12.0, 15.8, 12.0)
    );

    /** Lazy bootstrap-safe particle cache (zero per-tick allocations in animateTick). */
    private static final class AuraParticles {
        static final DustParticleOptions ARCHON_PRIMARY =
                new DustParticleOptions(PantheonV8Math.SCYTHE_GOLD_RGB, 0.74F);
        static final DustParticleOptions ARCHON_SECONDARY =
                new DustParticleOptions(PantheonV8Math.SCYTHE_VIOLET_RGB, 0.62F);
        static final DustParticleOptions HYDRA_PRIMARY =
                new DustParticleOptions(PantheonV8Math.GLAIVE_VELVET_RGB, 0.74F);
        static final DustParticleOptions HYDRA_SECONDARY =
                new DustParticleOptions(PantheonV8Math.GLAIVE_CYAN_RGB, 0.62F);

        static DustParticleOptions primary(PedestalV8Variant variant) {
            return variant == PedestalV8Variant.ARCHON_HALO ? ARCHON_PRIMARY : HYDRA_PRIMARY;
        }

        static DustParticleOptions secondary(PedestalV8Variant variant) {
            return variant == PedestalV8Variant.ARCHON_HALO ? ARCHON_SECONDARY : HYDRA_SECONDARY;
        }
    }

    /** Identifies which Wave v1.0.66 Boss 9/10 trophy is displayed on this sculpted pedestal. */
    public enum PedestalV8Variant {
        ARCHON_HALO(
                ModRelicPantheonV8.ARCHON_HALO_PEDESTAL_ID,
                ModRelicPantheonV8.ARCHON_ECLIPSE_HALO_ID,
                PantheonV8Math.SCYTHE_GOLD_RGB,
                PantheonV8Math.SCYTHE_VIOLET_RGB
        ),
        HYDRA_CROWN(
                ModRelicPantheonV8.HYDRA_CROWN_PEDESTAL_ID,
                ModRelicPantheonV8.HYDRA_VELVET_CROWN_ID,
                PantheonV8Math.GLAIVE_VELVET_RGB,
                PantheonV8Math.GLAIVE_CYAN_RGB
        );

        private final String blockId;
        private final String trophyItemId;
        private final int primaryRgb;
        private final int secondaryRgb;

        PedestalV8Variant(String blockId, String trophyItemId, int primaryRgb, int secondaryRgb) {
            this.blockId = blockId;
            this.trophyItemId = trophyItemId;
            this.primaryRgb = primaryRgb;
            this.secondaryRgb = secondaryRgb;
        }

        public String blockId() {
            return blockId;
        }

        public String trophyItemId() {
            return trophyItemId;
        }

        public int primaryRgb() {
            return primaryRgb;
        }

        public int secondaryRgb() {
            return secondaryRgb;
        }
    }

    private final PedestalV8Variant variant;

    public RelicPedestalV8Block(Properties properties, PedestalV8Variant variant) {
        super(properties);
        this.variant = Objects.requireNonNull(variant, "variant must not be null");
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false));
    }

    public PedestalV8Variant getVariant() {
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
        return MOUNTED_SHAPE;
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
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        if (!player.isShiftKeyDown()) {
            return InteractionResult.PASS;
        }
        Item trophyItem = ModRelicPantheonV8.resolveTrophyItemForVariant(this.variant);
        Block blankBlock = resolveBlankPedestalBlock();
        if (trophyItem == null || blankBlock == null) {
            return InteractionResult.PASS;
        }
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.isLoaded(pos)) {
            return InteractionResult.PASS;
        }
        BlockState reverted = blankBlock.defaultBlockState()
                .setValue(FACING, state.getValue(FACING))
                .setValue(WATERLOGGED, state.getValue(WATERLOGGED));
        level.setBlock(pos, reverted, Block.UPDATE_ALL);
        ItemStack returned = new ItemStack(trophyItem);
        if (!player.addItem(returned)) {
            Block.popResource(level, pos.above(), returned);
        }
        level.playSound(null, pos, ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.65F, 0.90F);
        return InteractionResult.SUCCESS;
    }

    private static @Nullable Block resolveBlankPedestalBlock() {
        ModRelicPedestalsV3.RegisteredPedestals v3 = ModRelicPedestalsV3.getRegistered();
        if (v3 != null && v3.obsidianRelicPedestal().isBound()) {
            return v3.obsidianRelicPedestal().get();
        }
        return BuiltInRegistries.BLOCK
                .getOptional(ModIdsV2.id(ModRelicPedestalsV3.OBSIDIAN_RELIC_PEDESTAL_ID))
                .orElse(null);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(3) != 0) {
            return;
        }
        double angle = random.nextDouble() * (Math.PI * 2.0);
        double radius = 0.24 + random.nextDouble() * 0.14;
        double x = pos.getX() + 0.5 + Math.cos(angle) * radius;
        double y = pos.getY() + 0.64 + random.nextDouble() * 0.34;
        double z = pos.getZ() + 0.5 + Math.sin(angle) * radius;
        DustParticleOptions particle = random.nextBoolean()
                ? AuraParticles.primary(this.variant)
                : AuraParticles.secondary(this.variant);
        level.addParticle(particle, x, y, z, 0.0, 0.018, 0.0);
    }
}
