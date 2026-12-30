package com.latexcraft.v2.decor;

import java.util.List;
import java.util.Objects;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.util.RandomSource;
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
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Directional, waterloggable, non-occluding 3D furniture block for Phase v1.0.61 Lab, Containment,
 * and Lounge decor ({@link ModLabFurnitureV3}).
 *
 * <p>Features:
 * <ul>
 *   <li>Precomputed 4-way rotated {@link VoxelShape} lookup matching blockstate
 *       {@code facing=north|east|south|west} ({@code y=0/90/180/270}).</li>
 *   <li>Full {@link SimpleWaterloggedBlock} support with scheduled fluid ticks.</li>
 *   <li>Zero-culling occlusion overrides ({@code Shapes.empty()}, {@code useShapeForLightOcclusion=false})
 *       so adjacent full blocks never suffer black faces.</li>
 *   <li>Optional zero-GC {@link #animateTick} particle emitters using static pre-allocated
 *       {@link DustParticleOptions} for {@code bubbling_specimen_tube} and
 *       {@code latex_holo_projector}.</li>
 *   <li>100% dedicated-server side-safe (zero client imports).</li>
 * </ul>
 */
public final class LabFurnitureBlock extends Block implements SimpleWaterloggedBlock {
    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    // Pre-allocated static DustParticleOptions (zero per-tick GC allocations)
    public static final int SPECIMEN_CYAN_RGB = 0x38F2FF;
    public static final int SPECIMEN_ROSE_RGB = 0xF252C8;
    public static final int HOLO_CYAN_RGB = 0x42F5FF;
    public static final int HOLO_VIOLET_RGB = 0xB85CFF;

    private static final DustParticleOptions SPECIMEN_CYAN_DUST =
            new DustParticleOptions(SPECIMEN_CYAN_RGB, 0.72F);
    private static final DustParticleOptions SPECIMEN_ROSE_DUST =
            new DustParticleOptions(SPECIMEN_ROSE_RGB, 0.66F);
    private static final DustParticleOptions HOLO_CYAN_DUST =
            new DustParticleOptions(HOLO_CYAN_RGB, 0.76F);
    private static final DustParticleOptions HOLO_VIOLET_DUST =
            new DustParticleOptions(HOLO_VIOLET_RGB, 0.66F);

    /** Pure-Java pixel-space (0..16) axis-aligned bounding box for north-facing block geometry. */
    public record BoxBounds(
            double minX,
            double minY,
            double minZ,
            double maxX,
            double maxY,
            double maxZ
    ) {
        public BoxBounds {
            if (minX < 0.0 || minY < 0.0 || minZ < 0.0
                    || maxX > 16.0 || maxY > 16.0 || maxZ > 16.0
                    || minX >= maxX || minY >= maxY || minZ >= maxZ) {
                throw new IllegalArgumentException(
                        "Invalid BoxBounds [" + minX + "," + minY + "," + minZ
                                + " -> " + maxX + "," + maxY + "," + maxZ + "]");
            }
        }

        /**
         * Rotates a north-facing ({@code y=0}) pixel-space box clockwise around block center
         * {@code (8, 8)} to match Minecraft's blockstate {@code y=0/90/180/270} facing convention.
         */
        public BoxBounds rotateFromNorth(Direction facing) {
            return switch (facing) {
                case EAST -> new BoxBounds(16.0 - maxZ, minY, minX, 16.0 - minZ, maxY, maxX);
                case SOUTH -> new BoxBounds(16.0 - maxX, minY, 16.0 - maxZ, 16.0 - minX, maxY, 16.0 - minZ);
                case WEST -> new BoxBounds(minZ, minY, 16.0 - maxX, maxZ, maxY, 16.0 - minX);
                default -> this;
            };
        }

        public VoxelShape toVoxelShape() {
            return Block.box(minX, minY, minZ, maxX, maxY, maxZ);
        }
    }

    /** Subtle ambient particle profile emitted by {@link #animateTick} (zero GC per tick). */
    public enum ParticleProfile {
        NONE,
        BUBBLING_SPECIMEN,
        HOLO_PROJECTOR
    }

    private final boolean preferWallFacing;
    private final ParticleProfile particleProfile;
    private final VoxelShape shapeNorth;
    private final VoxelShape shapeEast;
    private final VoxelShape shapeSouth;
    private final VoxelShape shapeWest;

    public LabFurnitureBlock(
            Properties properties,
            List<BoxBounds> northBoxes,
            boolean preferWallFacing,
            ParticleProfile particleProfile
    ) {
        super(properties);
        Objects.requireNonNull(northBoxes, "northBoxes must not be null");
        if (northBoxes.isEmpty()) {
            throw new IllegalArgumentException("northBoxes must contain at least one box");
        }
        this.preferWallFacing = preferWallFacing;
        this.particleProfile = Objects.requireNonNull(particleProfile, "particleProfile must not be null");
        this.shapeNorth = composeShape(northBoxes, Direction.NORTH);
        this.shapeEast = composeShape(northBoxes, Direction.EAST);
        this.shapeSouth = composeShape(northBoxes, Direction.SOUTH);
        this.shapeWest = composeShape(northBoxes, Direction.WEST);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false));
    }

    public boolean prefersWallFacing() {
        return preferWallFacing;
    }

    public ParticleProfile getParticleProfile() {
        return particleProfile;
    }

    public VoxelShape getShapeForFacing(Direction facing) {
        return switch (facing) {
            case EAST -> shapeEast;
            case SOUTH -> shapeSouth;
            case WEST -> shapeWest;
            default -> shapeNorth;
        };
    }

    private static VoxelShape composeShape(List<BoxBounds> northBoxes, Direction facing) {
        VoxelShape shape = Shapes.empty();
        for (BoxBounds box : northBoxes) {
            shape = Shapes.or(shape, box.rotateFromNorth(facing).toVoxelShape());
        }
        return shape;
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, WATERLOGGED);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        Direction clickedFace = context.getClickedFace();
        Direction facing = (preferWallFacing && clickedFace.getAxis().isHorizontal())
                ? clickedFace
                : context.getHorizontalDirection().getOpposite();
        return this.defaultBlockState()
                .setValue(FACING, facing)
                .setValue(WATERLOGGED, fluid.getType() == Fluids.WATER);
    }

    @Override
    protected VoxelShape getShape(
            BlockState state,
            BlockGetter level,
            BlockPos pos,
            CollisionContext context
    ) {
        return getShapeForFacing(state.getValue(FACING));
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
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (particleProfile == ParticleProfile.NONE) {
            return;
        }
        if (particleProfile == ParticleProfile.BUBBLING_SPECIMEN) {
            emitBubblingSpecimenParticles(level, pos, random);
        } else if (particleProfile == ParticleProfile.HOLO_PROJECTOR) {
            emitHoloProjectorParticles(level, pos, random);
        }
    }

    private static void emitBubblingSpecimenParticles(Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(3) == 0) {
            double x = pos.getX() + 0.36 + random.nextDouble() * 0.28;
            double y = pos.getY() + 0.28 + random.nextDouble() * 0.44;
            double z = pos.getZ() + 0.36 + random.nextDouble() * 0.28;
            double vx = (random.nextDouble() - 0.5) * 0.006;
            double vy = 0.024 + random.nextDouble() * 0.020;
            double vz = (random.nextDouble() - 0.5) * 0.006;
            DustParticleOptions dust = random.nextInt(3) == 0 ? SPECIMEN_ROSE_DUST : SPECIMEN_CYAN_DUST;
            level.addParticle(dust, x, y, z, vx, vy, vz);
        }
        if (random.nextInt(6) == 0) {
            double bx = pos.getX() + 0.40 + random.nextDouble() * 0.20;
            double by = pos.getY() + 0.62 + random.nextDouble() * 0.16;
            double bz = pos.getZ() + 0.40 + random.nextDouble() * 0.20;
            level.addParticle(ParticleTypes.BUBBLE_POP, bx, by, bz, 0.0, 0.015, 0.0);
        }
    }

    private static void emitHoloProjectorParticles(Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(3) == 0) {
            double angle = random.nextDouble() * (Math.PI * 2.0);
            double radius = 0.08 + random.nextDouble() * 0.14;
            double x = pos.getX() + 0.50 + Math.cos(angle) * radius;
            double y = pos.getY() + 0.44 + random.nextDouble() * 0.44;
            double z = pos.getZ() + 0.50 + Math.sin(angle) * radius;
            double vx = -Math.sin(angle) * 0.008;
            double vy = 0.018 + random.nextDouble() * 0.016;
            double vz = Math.cos(angle) * 0.008;
            DustParticleOptions dust = random.nextBoolean() ? HOLO_CYAN_DUST : HOLO_VIOLET_DUST;
            level.addParticle(dust, x, y, z, vx, vy, vz);
        }
        if (random.nextInt(7) == 0) {
            double x = pos.getX() + 0.42 + random.nextDouble() * 0.16;
            double y = pos.getY() + 0.60 + random.nextDouble() * 0.28;
            double z = pos.getZ() + 0.42 + random.nextDouble() * 0.16;
            level.addParticle(ParticleTypes.END_ROD, x, y, z, 0.0, 0.014, 0.0);
        }
    }
}
