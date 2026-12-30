package com.latexcraft.v2.utility;

import java.util.Locale;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.util.StringRepresentable;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.EntityBlock;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityTicker;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.redstone.Orientation;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jspecify.annotations.Nullable;

/**
 * Wall-mounted glossy latex shower ({@code latexcraft:latex_shower}) pulling liquid latex or goo
 * from any nearby v2 {@code LatexTankBlockEntity} or v1 {@code LatexVatBlockEntity} (up to 4
 * blocks orthogonal/vertical).
 *
 * <p>Blockstate properties (coordinated with {@code w5-bb-shower}):
 * <ul>
 *   <li>{@code facing}: {@code north|south|east|west} (default {@code north}, backplate on south wall)</li>
 *   <li>{@code active}: {@code true|false}</li>
 *   <li>{@code liquid}: {@code empty|black|white|goo}</li>
 * </ul>
 */
public class LatexShowerBlock extends Block implements EntityBlock {

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty ACTIVE = BooleanProperty.create("active");
    public static final EnumProperty<ShowerLiquid> LIQUID = EnumProperty.create("liquid", ShowerLiquid.class);

    // Bounds from w5-bb-shower: facing=north -> X=[1..12.2], Y=[1..16], Z=[2..16]
    private static final VoxelShape SHAPE_NORTH = Block.box(1.0, 1.0, 2.0, 12.2, 16.0, 16.0);
    private static final VoxelShape SHAPE_SOUTH = Block.box(3.8, 1.0, 0.0, 15.0, 16.0, 14.0);
    private static final VoxelShape SHAPE_EAST = Block.box(0.0, 1.0, 1.0, 14.0, 16.0, 12.2);
    private static final VoxelShape SHAPE_WEST = Block.box(2.0, 1.0, 3.8, 16.0, 16.0, 15.0);

    public enum ShowerLiquid implements StringRepresentable {
        EMPTY(ShowerBowlLogic.ShowerLiquidType.EMPTY),
        BLACK(ShowerBowlLogic.ShowerLiquidType.BLACK),
        WHITE(ShowerBowlLogic.ShowerLiquidType.WHITE),
        GOO(ShowerBowlLogic.ShowerLiquidType.GOO);

        private final ShowerBowlLogic.ShowerLiquidType logicType;

        ShowerLiquid(ShowerBowlLogic.ShowerLiquidType logicType) {
            this.logicType = logicType;
        }

        public ShowerBowlLogic.ShowerLiquidType toLogic() {
            return logicType;
        }

        public static ShowerLiquid fromLogic(ShowerBowlLogic.ShowerLiquidType type) {
            if (type == null) {
                return EMPTY;
            }
            return switch (type) {
                case EMPTY -> EMPTY;
                case BLACK -> BLACK;
                case WHITE -> WHITE;
                case GOO -> GOO;
            };
        }

        @Override
        public String getSerializedName() {
            return logicType.serializedName();
        }
    }

    public LatexShowerBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(ACTIVE, Boolean.FALSE)
                .setValue(LIQUID, ShowerLiquid.EMPTY));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, ACTIVE, LIQUID);
    }

    @Override
    public BlockState getStateForPlacement(BlockPlaceContext context) {
        Direction clicked = context.getClickedFace();
        Direction facing = clicked.getAxis().isHorizontal()
                ? clicked
                : context.getHorizontalDirection().getOpposite();
        return this.defaultBlockState()
                .setValue(FACING, facing)
                .setValue(ACTIVE, Boolean.FALSE)
                .setValue(LIQUID, ShowerLiquid.EMPTY);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return switch (state.getValue(FACING)) {
            case SOUTH -> SHAPE_SOUTH;
            case EAST -> SHAPE_EAST;
            case WEST -> SHAPE_WEST;
            default -> SHAPE_NORTH;
        };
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
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        if (!(level.getBlockEntity(pos) instanceof LatexShowerBlockEntity shower)) {
            return InteractionResult.PASS;
        }
        if (!level.isClientSide()) {
            boolean nowOn = shower.toggleUserSwitch();
            float pitch = nowOn ? 1.15f : 0.85f;
            level.playSound(null, pos, SoundEvents.LEVER_CLICK, SoundSource.BLOCKS, 0.7f, pitch);
            shower.refreshImmediate(level, pos, state);
        }
        return InteractionResult.SUCCESS;
    }

    @Override
    protected void neighborChanged(
            BlockState state,
            Level level,
            BlockPos pos,
            Block neighborBlock,
            @Nullable Orientation orientation,
            boolean movedByPiston
    ) {
        super.neighborChanged(state, level, pos, neighborBlock, orientation, movedByPiston);
        if (!level.isClientSide() && level.getBlockEntity(pos) instanceof LatexShowerBlockEntity shower) {
            shower.refreshImmediate(level, pos, state);
        }
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (!state.getValue(ACTIVE)) {
            return;
        }
        ShowerLiquid liquid = state.getValue(LIQUID);
        if (liquid == ShowerLiquid.EMPTY) {
            return;
        }
        spawnCurtainParticles(level, pos, state.getValue(FACING), liquid, random, 7);
    }

    /** Spawns a downward glossy latex droplet curtain centered on the rotated showerhead nozzle. */
    public static void spawnCurtainParticles(
            Level level,
            BlockPos pos,
            Direction facing,
            ShowerLiquid liquid,
            RandomSource random,
            int count
    ) {
        double[] local = ShowerBowlLogic.rotateNozzlePxToBlockLocal(
                ShowerBowlLogic.NOZZLE_PX_X,
                ShowerBowlLogic.NOZZLE_PX_Y,
                ShowerBowlLogic.NOZZLE_PX_Z,
                facing.getSerializedName().toLowerCase(Locale.ROOT)
        );
        double cx = pos.getX() + local[0];
        double cy = pos.getY() + local[1];
        double cz = pos.getZ() + local[2];
        double radius = ShowerBowlLogic.NOZZLE_SPRAY_RADIUS_BLOCKS;
        DustParticleOptions droplet = new DustParticleOptions(liquid.toLogic().rgbColor(), 0.72f);

        for (int i = 0; i < count; i++) {
            double angle = random.nextDouble() * Math.PI * 2.0;
            double r = Math.sqrt(random.nextDouble()) * radius;
            double px = cx + Math.cos(angle) * r;
            double pz = cz + Math.sin(angle) * r;
            double py = cy - random.nextDouble() * 1.4;
            level.addParticle(droplet, px, py, pz, 0.0, -0.22 - random.nextDouble() * 0.08, 0.0);
        }

        if (random.nextInt(2) == 0) {
            double ox = (random.nextDouble() - 0.5) * radius * 1.4;
            double oz = (random.nextDouble() - 0.5) * radius * 1.4;
            level.addParticle(ParticleTypes.FALLING_WATER, cx + ox, cy - 0.04, cz + oz, 0.0, -0.28, 0.0);
        }
    }

    @Nullable
    @Override
    public BlockEntity newBlockEntity(BlockPos pos, BlockState state) {
        return new LatexShowerBlockEntity(pos, state);
    }

    @Nullable
    @Override
    public <T extends BlockEntity> BlockEntityTicker<T> getTicker(
            Level level,
            BlockState state,
            BlockEntityType<T> blockEntityType
    ) {
        if (blockEntityType != ModUtilityV2.LATEX_SHOWER_BE.get()) {
            return null;
        }
        if (level.isClientSide()) {
            return (lvl, pos, st, be) -> {
                if (be instanceof LatexShowerBlockEntity shower) {
                    LatexShowerBlockEntity.clientTick(lvl, pos, st, shower);
                }
            };
        }
        return (lvl, pos, st, be) -> {
            if (be instanceof LatexShowerBlockEntity shower) {
                LatexShowerBlockEntity.serverTick(lvl, pos, st, shower);
            }
        };
    }
}
