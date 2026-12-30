package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.decor.LabFurnitureBlock.BoxBounds;
import java.util.List;
import java.util.Objects;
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
import net.minecraft.world.item.BlockItem;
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
import net.minecraft.world.level.block.state.properties.IntegerProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Waterloggable, non-occluding sculpted 3D Grand Decorative, Lighting &amp; Display block for
 * Wave {@code v1.0.67} ({@link ModGrandDecorV9}).
 *
 * <p>Covers all 6 sculpted interactive archetypes with zero-GC pre-allocated
 * {@link DustParticleOptions}, precomputed 4-way rotated {@link VoxelShape} lookups, state-driven
 * luminance, redstone comparator signals, WorldBorder/height guards, and 100% dedicated-server
 * safety (zero client imports or rendering hooks).
 */
public final class GrandDecorV9Block extends Block implements SimpleWaterloggedBlock {

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;
    public static final IntegerProperty MODE = IntegerProperty.create("mode", 0, 2);

    // Pre-allocated static DustParticleOptions (strictly zero per-tick heap allocations)
    private static final DustParticleOptions CHANDELIER_ROSE_DUST = new DustParticleOptions(0xE674A8, 0.78F);
    private static final DustParticleOptions CHANDELIER_GOLD_DUST = new DustParticleOptions(0xE6BA56, 0.70F);
    private static final DustParticleOptions RUNNER_GOLD_DUST = new DustParticleOptions(0xE4B852, 0.62F);
    private static final DustParticleOptions RUNNER_CRIMSON_DUST = new DustParticleOptions(0xD44888, 0.64F);
    private static final DustParticleOptions SHELF_AMETHYST_DUST = new DustParticleOptions(0xB466E8, 0.66F);
    private static final DustParticleOptions GRATE_CYAN_DUST = new DustParticleOptions(0x4CE2E8, 0.70F);
    private static final DustParticleOptions GRATE_AMETHYST_DUST = new DustParticleOptions(0xAC5EE8, 0.70F);
    private static final DustParticleOptions GRATE_ROSE_DUST = new DustParticleOptions(0xE45CA8, 0.70F);
    private static final DustParticleOptions HOLO_PLANET_DUST = new DustParticleOptions(0x52DCE8, 0.78F);
    private static final DustParticleOptions HOLO_GALAXY_DUST = new DustParticleOptions(0xBE64EC, 0.78F);
    private static final DustParticleOptions HOLO_PANTHEON_DUST = new DustParticleOptions(0xE8BE54, 0.80F);
    private static final DustParticleOptions INCENSE_ROSE_DUST = new DustParticleOptions(0xE482BA, 0.84F);
    private static final DustParticleOptions INCENSE_LAVENDER_DUST = new DustParticleOptions(0xC28CE8, 0.82F);

    /** Wave v1.0.67 sculpted grand decorative archetype. */
    public enum GrandKind {
        OBSIDIAN_ROSE_CHANDELIER_GRAND(2, 1),
        VELVET_CARPET_RUNNER(2, 0),
        OBSIDIAN_TROPHY_DISPLAY_SHELF(2, 1),
        BIOLUMINESCENT_FLOOR_GRATE(3, 0),
        CHROME_HOLOGRAM_GLOBE(3, 0),
        OBSIDIAN_INCENSE_CENSER(2, 1);

        private final int modeCount;
        private final int defaultMode;

        GrandKind(int modeCount, int defaultMode) {
            this.modeCount = modeCount;
            this.defaultMode = defaultMode;
        }

        public int modeCount() {
            return modeCount;
        }

        public int defaultMode() {
            return defaultMode;
        }
    }

    /** 3 holographic celestial projections cycled by {@code chrome_hologram_globe}. */
    public enum HologramProjection {
        PLANET(0, "block.latexcraft.chrome_hologram_globe.mode.planet", 0.96F),
        GALAXY(1, "block.latexcraft.chrome_hologram_globe.mode.galaxy", 1.12F),
        PANTHEON(2, "block.latexcraft.chrome_hologram_globe.mode.pantheon", 1.28F);

        private static final HologramProjection[] VALUES = values();
        private final int mode;
        private final String translationKey;
        private final float pitch;

        HologramProjection(int mode, String translationKey, float pitch) {
            this.mode = mode;
            this.translationKey = translationKey;
            this.pitch = pitch;
        }

        public int mode() {
            return mode;
        }

        public String translationKey() {
            return translationKey;
        }

        public float pitch() {
            return pitch;
        }

        public static HologramProjection byMode(int mode) {
            return VALUES[Math.floorMod(mode, VALUES.length)];
        }
    }

    /** 3 bioluminescent conduit energy tints for {@code bioluminescent_floor_grate}. */
    public enum GrateEnergyTint {
        CYAN(0, "block.latexcraft.bioluminescent_floor_grate.tint.cyan", 0.94F),
        AMETHYST(1, "block.latexcraft.bioluminescent_floor_grate.tint.amethyst", 1.08F),
        ROSE(2, "block.latexcraft.bioluminescent_floor_grate.tint.rose", 1.22F);

        private static final GrateEnergyTint[] VALUES = values();
        private final int mode;
        private final String translationKey;
        private final float pitch;

        GrateEnergyTint(int mode, String translationKey, float pitch) {
            this.mode = mode;
            this.translationKey = translationKey;
            this.pitch = pitch;
        }

        public int mode() {
            return mode;
        }

        public String translationKey() {
            return translationKey;
        }

        public float pitch() {
            return pitch;
        }

        public static GrateEnergyTint byMode(int mode) {
            return VALUES[Math.floorMod(mode, VALUES.length)];
        }
    }

    private final GrandKind kind;
    private final VoxelShape shapeNorth;
    private final VoxelShape shapeEast;
    private final VoxelShape shapeSouth;
    private final VoxelShape shapeWest;

    public GrandDecorV9Block(Properties properties, GrandKind kind, List<BoxBounds> northBoxes) {
        super(properties);
        this.kind = Objects.requireNonNull(kind, "kind must not be null");
        Objects.requireNonNull(northBoxes, "northBoxes must not be null");
        if (northBoxes.isEmpty()) {
            throw new IllegalArgumentException("northBoxes must not be empty");
        }
        this.shapeNorth = composeShape(northBoxes, Direction.NORTH);
        this.shapeEast = composeShape(northBoxes, Direction.EAST);
        this.shapeSouth = composeShape(northBoxes, Direction.SOUTH);
        this.shapeWest = composeShape(northBoxes, Direction.WEST);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false)
                .setValue(MODE, kind.defaultMode()));
    }

    public GrandKind getKind() {
        return kind;
    }

    /** Pure deterministic mode step helper for cycling interactions and unit testing. */
    public static int nextMode(GrandKind kind, int currentMode) {
        Objects.requireNonNull(kind, "kind must not be null");
        return Math.floorMod(currentMode + 1, kind.modeCount());
    }

    /** Pure deterministic luminance helper matching blockstate lighting. */
    public static int computeLightLevel(GrandKind kind, int mode) {
        return switch (kind) {
            case OBSIDIAN_ROSE_CHANDELIER_GRAND -> (mode & 1) == 1 ? 15 : 9;
            case VELVET_CARPET_RUNNER -> (mode & 1) == 1 ? 3 : 0;
            case OBSIDIAN_TROPHY_DISPLAY_SHELF -> (mode & 1) == 1 ? 5 : 0;
            case BIOLUMINESCENT_FLOOR_GRATE -> 10;
            case CHROME_HOLOGRAM_GLOBE -> 13;
            case OBSIDIAN_INCENSE_CENSER -> (mode & 1) == 1 ? 11 : 0;
        };
    }

    /** Pure deterministic redstone comparator output helper (0..15). */
    public static int computeComparatorSignal(GrandKind kind, int mode) {
        return switch (kind) {
            case OBSIDIAN_ROSE_CHANDELIER_GRAND -> (mode & 1) == 1 ? 15 : 8;
            case VELVET_CARPET_RUNNER, OBSIDIAN_TROPHY_DISPLAY_SHELF -> (mode & 1) == 1 ? 12 : 0;
            case BIOLUMINESCENT_FLOOR_GRATE, CHROME_HOLOGRAM_GLOBE -> 5 + Math.floorMod(mode, 3) * 5;
            case OBSIDIAN_INCENSE_CENSER -> (mode & 1) == 1 ? 11 : 0;
        };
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
        builder.add(FACING, WATERLOGGED, MODE);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        boolean waterlogged = fluid.isSourceOfType(Fluids.WATER);
        int initialMode = kind.defaultMode();
        if (kind == GrandKind.OBSIDIAN_INCENSE_CENSER && waterlogged) {
            initialMode = 0;
        }
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(WATERLOGGED, waterlogged)
                .setValue(MODE, initialMode);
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
    protected VoxelShape getCollisionShape(
            BlockState state,
            BlockGetter level,
            BlockPos pos,
            CollisionContext context
    ) {
        if (kind == GrandKind.VELVET_CARPET_RUNNER) {
            return Shapes.empty();
        }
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
    protected void affectNeighborsAfterRemoval(
            BlockState state, ServerLevel level, BlockPos pos, boolean movedByPiston
    ) {
        super.affectNeighborsAfterRemoval(state, level, pos, movedByPiston);
        level.updateNeighbourForOutputSignal(pos, state.getBlock());
    }

    @Override
    protected boolean hasAnalogOutputSignal(BlockState state) {
        return true;
    }

    @Override
    protected int getAnalogOutputSignal(BlockState state, Level level, BlockPos pos, Direction direction) {
        return computeComparatorSignal(kind, state.getValue(MODE));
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
            if (kind == GrandKind.OBSIDIAN_INCENSE_CENSER && state.getValue(MODE) != 0) {
                return state.setValue(MODE, 0);
            }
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
        return kind == GrandKind.VELVET_CARPET_RUNNER;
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
        if (stack.getItem() instanceof BlockItem) {
            return InteractionResult.PASS;
        }
        return handleInteraction(state, level, pos, player);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        return handleInteraction(state, level, pos, player);
    }

    private InteractionResult handleInteraction(BlockState state, Level level, BlockPos pos, Player player) {
        if (player == null || player.isSpectator() || !player.isAlive() || player.isRemoved()) {
            return InteractionResult.PASS;
        }
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!(level instanceof ServerLevel sl)) {
            return InteractionResult.CONSUME;
        }
        if (sl.isOutsideBuildHeight(pos) || !sl.getWorldBorder().isWithinBounds(pos) || !sl.isLoaded(pos)) {
            return InteractionResult.PASS;
        }

        return switch (kind) {
            case OBSIDIAN_ROSE_CHANDELIER_GRAND -> interactChandelier(state, sl, pos, player);
            case VELVET_CARPET_RUNNER -> interactCarpetRunner(state, sl, pos, player);
            case OBSIDIAN_TROPHY_DISPLAY_SHELF -> interactTrophyShelf(state, sl, pos, player);
            case BIOLUMINESCENT_FLOOR_GRATE -> interactFloorGrate(state, sl, pos, player);
            case CHROME_HOLOGRAM_GLOBE -> interactHologramGlobe(state, sl, pos, player);
            case OBSIDIAN_INCENSE_CENSER -> interactIncenseCenser(state, sl, pos, player);
        };
    }

    private InteractionResult interactChandelier(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        sl.playSound(null, pos, ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.BLOCKS, 0.72F, next == 1 ? 1.18F : 0.88F);
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.45;
        double cz = pos.getZ() + 0.5;
        sl.sendParticles(CHANDELIER_ROSE_DUST, cx, cy, cz, 10, 0.34, 0.20, 0.34, 0.02);
        sl.sendParticles(CHANDELIER_GOLD_DUST, cx, cy + 0.14, cz, 6, 0.28, 0.16, 0.28, 0.02);
        player.sendOverlayMessage(Component.translatable(
                next == 1
                        ? "block.latexcraft.obsidian_rose_chandelier_grand.radiant"
                        : "block.latexcraft.obsidian_rose_chandelier_grand.dimmed"
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactCarpetRunner(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        sl.playSound(null, pos, ModSoundsV2.V4_MOTH_FLUTTER.get(), SoundSource.BLOCKS, 0.56F, next == 1 ? 1.12F : 0.88F);
        sl.sendParticles(next == 1 ? RUNNER_GOLD_DUST : RUNNER_CRIMSON_DUST,
                pos.getX() + 0.5, pos.getY() + 0.12, pos.getZ() + 0.5, 8, 0.30, 0.05, 0.30, 0.015);
        player.sendOverlayMessage(Component.translatable(
                next == 1
                        ? "block.latexcraft.velvet_carpet_runner.shimmer_on"
                        : "block.latexcraft.velvet_carpet_runner.shimmer_off"
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactTrophyShelf(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        sl.playSound(null, pos, ModSoundsV2.V3_PEDESTAL_PLACE.get(), SoundSource.BLOCKS, 0.64F, next == 1 ? 1.15F : 0.90F);
        sl.sendParticles(SHELF_AMETHYST_DUST,
                pos.getX() + 0.5, pos.getY() + 0.62, pos.getZ() + 0.5, 8, 0.28, 0.22, 0.24, 0.018);
        player.sendOverlayMessage(Component.translatable(
                next == 1
                        ? "block.latexcraft.obsidian_trophy_display_shelf.backlit_on"
                        : "block.latexcraft.obsidian_trophy_display_shelf.backlit_off"
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactFloorGrate(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        GrateEnergyTint tint = GrateEnergyTint.byMode(next);
        sl.playSound(null, pos, ModSoundsV2.V3_HOLO_HUM.get(), SoundSource.BLOCKS, 0.68F, tint.pitch());
        DustParticleOptions dust = switch (tint) {
            case CYAN -> GRATE_CYAN_DUST;
            case AMETHYST -> GRATE_AMETHYST_DUST;
            case ROSE -> GRATE_ROSE_DUST;
        };
        sl.sendParticles(dust, pos.getX() + 0.5, pos.getY() + 0.22, pos.getZ() + 0.5, 10, 0.32, 0.08, 0.32, 0.02);
        player.sendOverlayMessage(Component.translatable(
                "block.latexcraft.bioluminescent_floor_grate.tuned",
                Component.translatable(tint.translationKey())
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactHologramGlobe(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        HologramProjection proj = HologramProjection.byMode(next);
        sl.playSound(null, pos, ModSoundsV2.V3_HOLO_HUM.get(), SoundSource.BLOCKS, 0.66F, proj.pitch());
        sl.playSound(null, pos, ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.72F, proj.pitch());
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.68;
        double cz = pos.getZ() + 0.5;
        DustParticleOptions dust = switch (proj) {
            case PLANET -> HOLO_PLANET_DUST;
            case GALAXY -> HOLO_GALAXY_DUST;
            case PANTHEON -> HOLO_PANTHEON_DUST;
        };
        sl.sendParticles(dust, cx, cy, cz, 14, 0.24, 0.22, 0.24, 0.025);
        sl.sendParticles(ParticleTypes.END_ROD, cx, cy + 0.05, cz, 5, 0.18, 0.18, 0.18, 0.02);
        player.sendOverlayMessage(Component.translatable(
                "block.latexcraft.chrome_hologram_globe.cycled",
                Component.translatable(proj.translationKey())
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactIncenseCenser(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        if (state.getValue(WATERLOGGED)) {
            sl.playSound(null, pos, ModSoundsV2.GOO_VENT_HISS.get(), SoundSource.BLOCKS, 0.60F, 1.10F);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.obsidian_incense_censer.submerged"));
            return InteractionResult.CONSUME;
        }
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.72;
        double cz = pos.getZ() + 0.5;
        if (next == 1) {
            sl.playSound(null, pos, ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.68F, 1.12F);
            sl.sendParticles(INCENSE_ROSE_DUST, cx, cy, cz, 10, 0.16, 0.18, 0.16, 0.02);
            sl.sendParticles(INCENSE_LAVENDER_DUST, cx, cy + 0.12, cz, 8, 0.16, 0.22, 0.16, 0.02);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.obsidian_incense_censer.lit"));
        } else {
            sl.playSound(null, pos, ModSoundsV2.GOO_VENT_HISS.get(), SoundSource.BLOCKS, 0.54F, 0.96F);
            sl.sendParticles(ParticleTypes.SMOKE, cx, cy, cz, 8, 0.14, 0.14, 0.14, 0.02);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.obsidian_incense_censer.doused"));
        }
        return InteractionResult.CONSUME;
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        int mode = state.getValue(MODE);
        switch (kind) {
            case OBSIDIAN_ROSE_CHANDELIER_GRAND -> {
                if (random.nextInt((mode & 1) == 1 ? 2 : 5) == 0) {
                    double x = pos.getX() + 0.18 + random.nextDouble() * 0.64;
                    double y = pos.getY() + 0.22 + random.nextDouble() * 0.42;
                    double z = pos.getZ() + 0.18 + random.nextDouble() * 0.64;
                    level.addParticle(random.nextInt(3) == 0 ? CHANDELIER_GOLD_DUST : CHANDELIER_ROSE_DUST,
                            x, y, z, 0.0, -0.010, 0.0);
                }
            }
            case VELVET_CARPET_RUNNER -> {
                if ((mode & 1) == 1 && random.nextInt(6) == 0) {
                    double x = pos.getX() + 0.20 + random.nextDouble() * 0.60;
                    double y = pos.getY() + 0.10;
                    double z = pos.getZ() + 0.20 + random.nextDouble() * 0.60;
                    level.addParticle(RUNNER_GOLD_DUST, x, y, z, 0.0, 0.010, 0.0);
                }
            }
            case OBSIDIAN_TROPHY_DISPLAY_SHELF -> {
                if ((mode & 1) == 1 && random.nextInt(6) == 0) {
                    double x = pos.getX() + 0.26 + random.nextDouble() * 0.48;
                    double y = pos.getY() + 0.44 + random.nextDouble() * 0.36;
                    double z = pos.getZ() + 0.26 + random.nextDouble() * 0.48;
                    level.addParticle(SHELF_AMETHYST_DUST, x, y, z, 0.0, 0.010, 0.0);
                }
            }
            case BIOLUMINESCENT_FLOOR_GRATE -> {
                if (random.nextInt(4) == 0) {
                    double x = pos.getX() + 0.20 + random.nextDouble() * 0.60;
                    double y = pos.getY() + 0.18 + random.nextDouble() * 0.10;
                    double z = pos.getZ() + 0.20 + random.nextDouble() * 0.60;
                    GrateEnergyTint tint = GrateEnergyTint.byMode(mode);
                    DustParticleOptions dust = switch (tint) {
                        case CYAN -> GRATE_CYAN_DUST;
                        case AMETHYST -> GRATE_AMETHYST_DUST;
                        case ROSE -> GRATE_ROSE_DUST;
                    };
                    level.addParticle(dust, x, y, z, 0.0, 0.014, 0.0);
                }
            }
            case CHROME_HOLOGRAM_GLOBE -> {
                if (random.nextInt(2) == 0) {
                    double x = pos.getX() + 0.26 + random.nextDouble() * 0.48;
                    double y = pos.getY() + 0.48 + random.nextDouble() * 0.44;
                    double z = pos.getZ() + 0.26 + random.nextDouble() * 0.48;
                    HologramProjection proj = HologramProjection.byMode(mode);
                    DustParticleOptions dust = switch (proj) {
                        case PLANET -> HOLO_PLANET_DUST;
                        case GALAXY -> HOLO_GALAXY_DUST;
                        case PANTHEON -> HOLO_PANTHEON_DUST;
                    };
                    level.addParticle(dust, x, y, z, 0.0, 0.015, 0.0);
                }
            }
            case OBSIDIAN_INCENSE_CENSER -> {
                if ((mode & 1) == 1 && !state.getValue(WATERLOGGED)) {
                    double x = pos.getX() + 0.44 + random.nextDouble() * 0.12;
                    double y = pos.getY() + 0.78 + random.nextDouble() * 0.10;
                    double z = pos.getZ() + 0.44 + random.nextDouble() * 0.12;
                    double driftX = (random.nextDouble() - 0.5) * 0.008;
                    double driftZ = (random.nextDouble() - 0.5) * 0.008;
                    level.addParticle(random.nextBoolean() ? INCENSE_ROSE_DUST : INCENSE_LAVENDER_DUST,
                            x, y, z, driftX, 0.028, driftZ);
                    if (random.nextInt(3) == 0) {
                        level.addParticle(ParticleTypes.CAMPFIRE_COSY_SMOKE,
                                x, y + 0.06, z, driftX, 0.022, driftZ);
                    }
                }
            }
        }
    }
}
