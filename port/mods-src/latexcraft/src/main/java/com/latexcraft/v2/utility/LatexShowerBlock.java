package com.latexcraft.v2.utility;

import com.latexcraft.v2.prison.DrainGrateBlock;
import com.latexcraft.v2.tank.LatexTankBlock;
import java.util.Locale;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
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
 * <p>Blockstate properties:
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

    // Oriented wall-mount bounds: facing=north -> X=[1..12.2], Y=[1..16], Z=[2..16]
    private static final VoxelShape SHAPE_NORTH = Block.box(1.0, 1.0, 2.0, 12.2, 16.0, 16.0);
    private static final VoxelShape SHAPE_SOUTH = Block.box(3.8, 1.0, 0.0, 15.0, 16.0, 14.0);
    private static final VoxelShape SHAPE_EAST = Block.box(0.0, 1.0, 1.0, 14.0, 16.0, 12.2);
    private static final VoxelShape SHAPE_WEST = Block.box(2.0, 1.0, 3.8, 16.0, 16.0, 15.0);

    // Pre-allocated color-matched latex/goo droplets & floor splash particles (zero vanilla water, zero alloc)
    private static final DustParticleOptions DROPLET_BLACK =
            new DustParticleOptions(ShowerBowlLogic.DROPLET_BLACK_RGB, 0.72f);
    private static final DustParticleOptions DROPLET_WHITE =
            new DustParticleOptions(ShowerBowlLogic.DROPLET_WHITE_RGB, 0.72f);
    private static final DustParticleOptions DROPLET_GOO_MAGENTA =
            new DustParticleOptions(ShowerBowlLogic.DROPLET_GOO_PRIMARY_RGB, 0.76f);
    private static final DustParticleOptions DROPLET_GOO_CYAN =
            new DustParticleOptions(ShowerBowlLogic.DROPLET_GOO_ACCENT_RGB, 0.68f);

    private static final DustParticleOptions SPLASH_BLACK =
            new DustParticleOptions(ShowerBowlLogic.DROPLET_BLACK_RGB, 0.54f);
    private static final DustParticleOptions SPLASH_WHITE =
            new DustParticleOptions(ShowerBowlLogic.DROPLET_WHITE_RGB, 0.54f);
    private static final DustParticleOptions SPLASH_GOO_MAGENTA =
            new DustParticleOptions(ShowerBowlLogic.DROPLET_GOO_PRIMARY_RGB, 0.58f);
    private static final DustParticleOptions SPLASH_GOO_CYAN =
            new DustParticleOptions(ShowerBowlLogic.DROPLET_GOO_ACCENT_RGB, 0.52f);

    private static final ThreadLocal<BlockPos.MutableBlockPos> PARTICLE_SCAN_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    // Pre-computed block-local nozzle coordinates per horizontal facing (zero String/double[] alloc per tick)
    private static final double[] NOZZLE_LOCAL_X = new double[4];
    private static final double[] NOZZLE_LOCAL_Z = new double[4];
    private static final double NOZZLE_LOCAL_Y = ShowerBowlLogic.NOZZLE_STREAM_TOP_PX_Y / 16.0;

    static {
        for (Direction dir : Direction.Plane.HORIZONTAL) {
            int idx = dir.get2DDataValue();
            double[] local = ShowerBowlLogic.rotateNozzlePxToBlockLocal(
                    ShowerBowlLogic.NOZZLE_PX_X,
                    ShowerBowlLogic.NOZZLE_STREAM_TOP_PX_Y,
                    ShowerBowlLogic.NOZZLE_PX_Z,
                    dir.getSerializedName().toLowerCase(Locale.ROOT)
            );
            NOZZLE_LOCAL_X[idx] = local[0];
            NOZZLE_LOCAL_Z[idx] = local[2];
        }
    }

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
        if (level.getBlockEntity(pos) instanceof LatexShowerBlockEntity shower) {
            double nozzleY = pos.getY() + NOZZLE_LOCAL_Y;
            double floorY = shower.resolveCachedFloorSurfaceY(level, pos, nozzleY, PARTICLE_SCAN_CURSOR.get());
            spawnCurtainParticlesAtFloor(level, pos, state.getValue(FACING), liquid, floorY, random, 7);
        } else {
            spawnCurtainParticles(level, pos, state.getValue(FACING), liquid, random, 7);
        }
    }

    /**
     * Scans {@code 1..6} blocks downward from {@code showerPos} using {@code cursor} (zero alloc)
     * and returns the exact world-space top Y of the first floor drain, pet bowl, latex tank, or
     * solid collision surface, falling back to {@code nozzleWorldY - 3.5} over open void.
     */
    public static double resolveFloorSurfaceY(
            Level level,
            BlockPos showerPos,
            double nozzleWorldY,
            BlockPos.MutableBlockPos cursor
    ) {
        if (level == null || showerPos == null) {
            return ShowerBowlLogic.clampShowerFloorY(
                    nozzleWorldY, nozzleWorldY - ShowerBowlLogic.SHOWER_FALLBACK_STREAM_DROP);
        }
        int bx = showerPos.getX();
        int by = showerPos.getY();
        int bz = showerPos.getZ();
        for (int dy = 1; dy <= ShowerBowlLogic.SHOWER_MAX_STREAM_SCAN_BLOCKS; dy++) {
            cursor.set(bx, by - dy, bz);
            if (level.isOutsideBuildHeight(cursor) || !level.isLoaded(cursor)) {
                break;
            }
            BlockState belowState = level.getBlockState(cursor);
            if (belowState.isAir()) {
                continue;
            }
            Block block = belowState.getBlock();
            if (block instanceof DrainGrateBlock
                    || block instanceof PetBowlBlock
                    || block instanceof LatexTankBlock) {
                VoxelShape shape = belowState.getCollisionShape(level, cursor);
                if (shape.isEmpty()) {
                    shape = belowState.getShape(level, cursor);
                }
                double topY = shape.isEmpty()
                        ? (cursor.getY() + 1.0)
                        : (cursor.getY() + shape.max(Direction.Axis.Y));
                return ShowerBowlLogic.clampShowerFloorY(nozzleWorldY, topY);
            }
            VoxelShape collision = belowState.getCollisionShape(level, cursor);
            if (!collision.isEmpty()) {
                double topY = cursor.getY() + collision.max(Direction.Axis.Y);
                return ShowerBowlLogic.clampShowerFloorY(nozzleWorldY, topY);
            }
        }
        return ShowerBowlLogic.clampShowerFloorY(
                nozzleWorldY, nozzleWorldY - ShowerBowlLogic.SHOWER_FALLBACK_STREAM_DROP);
    }

    /**
     * Spawns color-matched falling latex/goo droplets along the full jet height down to the
     * resolved floor plus subtle outward splash droplets at the floor impact ring.
     */
    public static void spawnCurtainParticles(
            Level level,
            BlockPos pos,
            Direction facing,
            ShowerLiquid liquid,
            RandomSource random,
            int count
    ) {
        if (liquid == null || liquid == ShowerLiquid.EMPTY) {
            return;
        }
        double cy = pos.getY() + NOZZLE_LOCAL_Y;
        double floorY = resolveFloorSurfaceY(level, pos, cy, PARTICLE_SCAN_CURSOR.get());
        spawnCurtainParticlesAtFloor(level, pos, facing, liquid, floorY, random, count);
    }

    /**
     * Emits falling droplets and floor splash particles using an already-resolved floor surface Y
     * (zero redundant downward block/VoxelShape scans when called with a cached BE floorY).
     */
    public static void spawnCurtainParticlesAtFloor(
            Level level,
            BlockPos pos,
            Direction facing,
            ShowerLiquid liquid,
            double floorY,
            RandomSource random,
            int count
    ) {
        if (liquid == null || liquid == ShowerLiquid.EMPTY) {
            return;
        }
        int dirIdx = facing.get2DDataValue();
        double cx = pos.getX() + NOZZLE_LOCAL_X[dirIdx];
        double cy = pos.getY() + NOZZLE_LOCAL_Y;
        double cz = pos.getZ() + NOZZLE_LOCAL_Z[dirIdx];
        double streamDrop = Math.max(ShowerBowlLogic.SHOWER_MIN_STREAM_DROP, cy - floorY);
        double radius = ShowerBowlLogic.NOZZLE_SPRAY_RADIUS_BLOCKS * 0.92;

        // 1. Falling glossy droplets distributed smoothly along the full jet down to floorY
        for (int i = 0; i < count; i++) {
            double angle = random.nextDouble() * Math.PI * 2.0;
            double frac = random.nextDouble();
            double r = Math.sqrt(random.nextDouble()) * (radius + frac * 0.03);
            double px = cx + Math.cos(angle) * r;
            double pz = cz + Math.sin(angle) * r;
            double py = cy - frac * streamDrop;
            DustParticleOptions droplet = selectDropletOptions(liquid, (i & 1) == 1 && random.nextInt(3) == 0);
            level.addParticle(droplet, px, py, pz, 0.0, -0.22 - random.nextDouble() * 0.08, 0.0);
        }

        // 2. Subtle outward splash droplets directly at the resolved floor/drain/bowl/tank surface
        int splashCount = Math.max(1, count / 2);
        for (int i = 0; i < splashCount; i++) {
            double angle = random.nextDouble() * Math.PI * 2.0;
            double ringR = 0.08 + random.nextDouble() * 0.22;
            double cos = Math.cos(angle);
            double sin = Math.sin(angle);
            double sx = cx + cos * ringR;
            double sz = cz + sin * ringR;
            double sy = floorY + ShowerBowlLogic.SHOWER_PUDDLE_Y_OFFSET + 0.025;
            DustParticleOptions splash = selectSplashOptions(liquid, random.nextInt(3) == 0);
            level.addParticle(
                    splash,
                    sx, sy, sz,
                    cos * (0.02 + random.nextDouble() * 0.025),
                    0.04 + random.nextDouble() * 0.03,
                    sin * (0.02 + random.nextDouble() * 0.025)
            );
        }
    }

    private static DustParticleOptions selectDropletOptions(ShowerLiquid liquid, boolean gooAccent) {
        return switch (liquid) {
            case WHITE -> DROPLET_WHITE;
            case GOO -> gooAccent ? DROPLET_GOO_CYAN : DROPLET_GOO_MAGENTA;
            default -> DROPLET_BLACK;
        };
    }

    private static DustParticleOptions selectSplashOptions(ShowerLiquid liquid, boolean gooAccent) {
        return switch (liquid) {
            case WHITE -> SPLASH_WHITE;
            case GOO -> gooAccent ? SPLASH_GOO_CYAN : SPLASH_GOO_MAGENTA;
            default -> SPLASH_BLACK;
        };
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
