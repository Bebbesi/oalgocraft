package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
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
 * Waterloggable, non-occluding sculpted 3D Luxury, Cathedral, and Laboratory decor block for
 * Wave {@code v1.0.66} ({@link ModDecorV8}).
 *
 * <p>All 10 variants use zero-GC pre-allocated {@link DustParticleOptions}, precomputed 4-way
 * rotated {@link VoxelShape} lookups, state-driven luminance, redstone comparator output, and
 * 100% dedicated-server safety (zero client-only imports or rendering hooks).
 */
public final class DecorV8Block extends Block implements SimpleWaterloggedBlock {

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;
    public static final IntegerProperty MODE = IntegerProperty.create("mode", 0, 4);

    public static final float OTTOMAN_SEAT_Y_OFFSET = 0.48F;

    // Pre-allocated static DustParticleOptions (strictly zero per-tick GC allocations)
    private static final DustParticleOptions ORGAN_VIOLET_DUST = new DustParticleOptions(0xA64CE8, 0.78F);
    private static final DustParticleOptions ORGAN_GOLD_DUST = new DustParticleOptions(0xE8BA54, 0.72F);
    private static final DustParticleOptions VELVET_CRIMSON_DUST = new DustParticleOptions(0xD8488E, 0.66F);
    private static final DustParticleOptions VELVET_GOLD_DUST = new DustParticleOptions(0xE8BC52, 0.64F);
    private static final DustParticleOptions GLOBE_AMETHYST_DUST = new DustParticleOptions(0xB862EC, 0.76F);
    private static final DustParticleOptions GLOBE_STAR_DUST = new DustParticleOptions(0x78DCE8, 0.68F);
    private static final DustParticleOptions SPECIMEN_CYAN_DUST = new DustParticleOptions(0x4EE2EC, 0.70F);
    private static final DustParticleOptions SPECIMEN_ROSE_DUST = new DustParticleOptions(0xE460B4, 0.70F);
    private static final DustParticleOptions SCONCE_ROSE_DUST = new DustParticleOptions(0xE678A8, 0.74F);
    private static final DustParticleOptions SCONCE_AMBER_DUST = new DustParticleOptions(0xE8B458, 0.68F);
    private static final DustParticleOptions WINDOW_TWILIGHT_DUST = new DustParticleOptions(0xA46CE6, 0.64F);
    private static final DustParticleOptions BONSAI_CYAN_DUST = new DustParticleOptions(0x52DCE6, 0.68F);
    private static final DustParticleOptions BONSAI_ROSE_DUST = new DustParticleOptions(0xDF68B8, 0.66F);
    private static final DustParticleOptions CONSOLE_TELEMETRY_DUST = new DustParticleOptions(0x4ADCE8, 0.66F);
    private static final DustParticleOptions CONSOLE_ALERT_DUST = new DustParticleOptions(0xD868E8, 0.66F);
    private static final DustParticleOptions QUARTZ_SHIMMER_DUST = new DustParticleOptions(0xE48EC0, 0.66F);

    /** Wave v1.0.66 sculpted decor block archetype. */
    public enum DecorKind {
        OBSIDIAN_PIPE_ORGAN(5, 0),
        VELVET_ROYAL_RUG_CARPET(2, 0),
        AMETHYST_CRYSTAL_GLOBE(3, 0),
        CHROME_SPECIMEN_DISPLAY_CASE(4, 1),
        GILDED_WALL_SCONCE(2, 1),
        OBSIDIAN_ARCHED_WINDOW_FRAME(2, 0),
        BIOLUMINESCENT_BONSAI_POT(2, 0),
        VELVET_CUSHION_OTTOMAN(2, 0),
        CHROME_CONTROL_CONSOLE_DESK(4, 1),
        ROSE_QUARTZ_PEDESTAL_TABLE(2, 0);

        private final int modeCount;
        private final int defaultMode;

        DecorKind(int modeCount, int defaultMode) {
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

    /** 5 Gothic Cathedral Pipe-Organ minor harmonic chords played on right-click. */
    public enum PipeOrganChord {
        D_MINOR_CATHEDRAL(0, "block.latexcraft.obsidian_pipe_organ.chord.d_minor", 0.595F, 0.749F, 0.891F, 1.122F),
        A_MINOR_ABYSS(1, "block.latexcraft.obsidian_pipe_organ.chord.a_minor", 0.530F, 0.667F, 0.794F, 1.000F),
        G_MINOR_TWILIGHT(2, "block.latexcraft.obsidian_pipe_organ.chord.g_minor", 0.630F, 0.794F, 0.944F, 1.189F),
        E_MINOR_SOVEREIGN(3, "block.latexcraft.obsidian_pipe_organ.chord.e_minor", 0.667F, 0.841F, 1.000F, 1.260F),
        C_MINOR_APOTHEOSIS(4, "block.latexcraft.obsidian_pipe_organ.chord.c_minor", 0.561F, 0.707F, 0.841F, 1.059F);

        private static final PipeOrganChord[] VALUES = values();
        private final int mode;
        private final String translationKey;
        private final float pedalPitch;
        private final float rootPitch;
        private final float minorThirdPitch;
        private final float fifthPitch;

        PipeOrganChord(
                int mode,
                String translationKey,
                float pedalPitch,
                float rootPitch,
                float minorThirdPitch,
                float fifthPitch
        ) {
            this.mode = mode;
            this.translationKey = translationKey;
            this.pedalPitch = pedalPitch;
            this.rootPitch = rootPitch;
            this.minorThirdPitch = minorThirdPitch;
            this.fifthPitch = fifthPitch;
        }

        public int mode() {
            return mode;
        }

        public String translationKey() {
            return translationKey;
        }

        public float pedalPitch() {
            return pedalPitch;
        }

        public float rootPitch() {
            return rootPitch;
        }

        public float minorThirdPitch() {
            return minorThirdPitch;
        }

        public float fifthPitch() {
            return fifthPitch;
        }

        public static PipeOrganChord byMode(int mode) {
            return VALUES[Math.floorMod(mode, VALUES.length)];
        }
    }

    /** 3 celestial orbit alignments for {@code amethyst_crystal_globe}. */
    public enum GlobeAlignment {
        CELESTIAL_DRIFT(0, "block.latexcraft.amethyst_crystal_globe.mode.celestial", 0.94F),
        ABYSSAL_ORBIT(1, "block.latexcraft.amethyst_crystal_globe.mode.abyssal", 1.08F),
        ECLIPSE_ALIGNMENT(2, "block.latexcraft.amethyst_crystal_globe.mode.eclipse", 1.22F);

        private static final GlobeAlignment[] VALUES = values();
        private final int mode;
        private final String translationKey;
        private final float chimePitch;

        GlobeAlignment(int mode, String translationKey, float chimePitch) {
            this.mode = mode;
            this.translationKey = translationKey;
            this.chimePitch = chimePitch;
        }

        public String translationKey() {
            return translationKey;
        }

        public float chimePitch() {
            return chimePitch;
        }

        public static GlobeAlignment byMode(int mode) {
            return VALUES[Math.floorMod(mode, VALUES.length)];
        }
    }

    /** 4 display specimens cycled in {@code chrome_specimen_display_case}. */
    public enum SpecimenPreset {
        STANDBY(0, "block.latexcraft.chrome_specimen_display_case.sample.standby", 0.82F),
        ROSE_CRYSTAL_CORE(1, "block.latexcraft.chrome_specimen_display_case.sample.rose_core", 1.00F),
        ABYSSAL_PEARL(2, "block.latexcraft.chrome_specimen_display_case.sample.abyssal_pearl", 1.14F),
        ECLIPSE_SHARD(3, "block.latexcraft.chrome_specimen_display_case.sample.eclipse_shard", 1.26F);

        private static final SpecimenPreset[] VALUES = values();
        private final int mode;
        private final String translationKey;
        private final float pitch;

        SpecimenPreset(int mode, String translationKey, float pitch) {
            this.mode = mode;
            this.translationKey = translationKey;
            this.pitch = pitch;
        }

        public String translationKey() {
            return translationKey;
        }

        public float pitch() {
            return pitch;
        }

        public static SpecimenPreset byMode(int mode) {
            return VALUES[Math.floorMod(mode, VALUES.length)];
        }
    }

    /** 4 laboratory console telemetry displays for {@code chrome_control_console_desk}. */
    public enum ConsoleChannel {
        STANDBY(0, "block.latexcraft.chrome_control_console_desk.channel.standby", 0.78F),
        REACTOR_OUTPUT(1, "block.latexcraft.chrome_control_console_desk.channel.reactor", 0.98F),
        DIMENSION_ARRAY(2, "block.latexcraft.chrome_control_console_desk.channel.dimension", 1.12F),
        BIOSPECIMEN_LOG(3, "block.latexcraft.chrome_control_console_desk.channel.biospecimen", 1.24F);

        private static final ConsoleChannel[] VALUES = values();
        private final int mode;
        private final String translationKey;
        private final float pitch;

        ConsoleChannel(int mode, String translationKey, float pitch) {
            this.mode = mode;
            this.translationKey = translationKey;
            this.pitch = pitch;
        }

        public String translationKey() {
            return translationKey;
        }

        public float pitch() {
            return pitch;
        }

        public static ConsoleChannel byMode(int mode) {
            return VALUES[Math.floorMod(mode, VALUES.length)];
        }
    }

    private final DecorKind kind;
    private final VoxelShape shapeNorth;
    private final VoxelShape shapeEast;
    private final VoxelShape shapeSouth;
    private final VoxelShape shapeWest;

    public DecorV8Block(Properties properties, DecorKind kind, List<BoxBounds> northBoxes) {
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

    public DecorKind getKind() {
        return kind;
    }

    /** Returns true for sittable Wave v1.0.66 furniture anchored by {@link DecorSeatEntity}. */
    public boolean isSittable() {
        return kind == DecorKind.VELVET_CUSHION_OTTOMAN;
    }

    /** Pure deterministic mode step helper for cycling interactions and unit testing. */
    public static int nextMode(DecorKind kind, int currentMode) {
        Objects.requireNonNull(kind, "kind must not be null");
        return Math.floorMod(currentMode + 1, kind.modeCount());
    }

    /** Pure deterministic luminance helper matching blockstate lighting. */
    public static int computeLightLevel(DecorKind kind, int mode) {
        return switch (kind) {
            case OBSIDIAN_PIPE_ORGAN -> Math.floorMod(mode, 5) == 0 ? 4 : 9;
            case VELVET_ROYAL_RUG_CARPET -> (mode & 1) == 1 ? 3 : 0;
            case AMETHYST_CRYSTAL_GLOBE -> 12;
            case CHROME_SPECIMEN_DISPLAY_CASE -> Math.floorMod(mode, 4) == 0 ? 2 : 7;
            case GILDED_WALL_SCONCE -> (mode & 1) == 1 ? 14 : 0;
            case OBSIDIAN_ARCHED_WINDOW_FRAME -> (mode & 1) == 1 ? 6 : 0;
            case BIOLUMINESCENT_BONSAI_POT -> 8;
            case VELVET_CUSHION_OTTOMAN -> (mode & 1) == 1 ? 4 : 0;
            case CHROME_CONTROL_CONSOLE_DESK -> Math.floorMod(mode, 4) == 0 ? 2 : 8;
            case ROSE_QUARTZ_PEDESTAL_TABLE -> (mode & 1) == 1 ? 6 : 0;
        };
    }

    /** Pure deterministic redstone comparator output helper (0..15). */
    public static int computeComparatorSignal(DecorKind kind, int mode) {
        return switch (kind) {
            case OBSIDIAN_PIPE_ORGAN -> 3 + Math.floorMod(mode, 5) * 3;
            case VELVET_ROYAL_RUG_CARPET, OBSIDIAN_ARCHED_WINDOW_FRAME,
                 BIOLUMINESCENT_BONSAI_POT, VELVET_CUSHION_OTTOMAN,
                 ROSE_QUARTZ_PEDESTAL_TABLE -> (mode & 1) == 1 ? 12 : 0;
            case AMETHYST_CRYSTAL_GLOBE -> 5 + Math.floorMod(mode, 3) * 5;
            case CHROME_SPECIMEN_DISPLAY_CASE, CHROME_CONTROL_CONSOLE_DESK -> switch (Math.floorMod(mode, 4)) {
                case 1 -> 5;
                case 2 -> 10;
                case 3 -> 15;
                default -> 0;
            };
            case GILDED_WALL_SCONCE -> (mode & 1) == 1 ? 14 : 0;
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
        if (kind == DecorKind.GILDED_WALL_SCONCE && waterlogged) {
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
        if (kind == DecorKind.VELVET_ROYAL_RUG_CARPET) {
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
            if (kind == DecorKind.GILDED_WALL_SCONCE && state.getValue(MODE) != 0) {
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
        return kind == DecorKind.VELVET_ROYAL_RUG_CARPET;
    }

    @Override
    public BlockState playerWillDestroy(Level level, BlockPos pos, BlockState state, Player player) {
        if (!level.isClientSide() && isSittable()) {
            DecorSeatEntity.releaseSeatsAt(level, pos);
        }
        return super.playerWillDestroy(level, pos, state, player);
    }

    @Override
    protected void affectNeighborsAfterRemoval(
            BlockState state,
            ServerLevel level,
            BlockPos pos,
            boolean movedByPiston
    ) {
        if (isSittable()) {
            DecorSeatEntity.releaseSeatsAt(level, pos);
        }
        super.affectNeighborsAfterRemoval(state, level, pos, movedByPiston);
        level.updateNeighbourForOutputSignal(pos, state.getBlock());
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
            case OBSIDIAN_PIPE_ORGAN -> interactPipeOrgan(state, sl, pos, player);
            case VELVET_ROYAL_RUG_CARPET -> interactRoyalRug(state, sl, pos, player);
            case AMETHYST_CRYSTAL_GLOBE -> interactCrystalGlobe(state, sl, pos, player);
            case CHROME_SPECIMEN_DISPLAY_CASE -> interactSpecimenCase(state, sl, pos, player);
            case GILDED_WALL_SCONCE -> interactWallSconce(state, sl, pos, player);
            case OBSIDIAN_ARCHED_WINDOW_FRAME -> interactArchedWindow(state, sl, pos, player);
            case BIOLUMINESCENT_BONSAI_POT -> interactBonsaiPot(state, sl, pos, player);
            case VELVET_CUSHION_OTTOMAN -> interactCushionOttoman(state, sl, pos, player);
            case CHROME_CONTROL_CONSOLE_DESK -> interactControlConsole(state, sl, pos, player);
            case ROSE_QUARTZ_PEDESTAL_TABLE -> interactQuartzTable(state, sl, pos, player);
        };
    }

    private InteractionResult interactPipeOrgan(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        PipeOrganChord chord = PipeOrganChord.byMode(next);

        // Layered 4-voice gothic pipe-organ minor triad + sub-octave bass pedal (rate-limited to prevent chord stacking)
        if (LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                sl, pos, 2, LatexSoundThrottle.CHANNEL_DECOR_INTERACT, LatexSoundThrottle.DECOR_INTERACT_COOLDOWN_TICKS)) {
            sl.playSound(null, pos, ModSoundsV2.CAVE_DEEP_RESONANCE.get(), SoundSource.BLOCKS, 0.36F, chord.pedalPitch());
            sl.playSound(null, pos, ModSoundsV2.V3_THRONE_CHIME.get(), SoundSource.BLOCKS, 0.42F, chord.rootPitch());
            sl.playSound(null, pos, ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.36F, chord.minorThirdPitch());
            sl.playSound(null, pos, ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.BLOCKS, 0.34F, chord.fifthPitch());
        }

        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 1.02;
        double cz = pos.getZ() + 0.5;
        sl.sendParticles(ParticleTypes.NOTE, cx, cy, cz, 5, 0.28, 0.18, 0.28, next / 5.0);
        sl.sendParticles(ORGAN_VIOLET_DUST, cx, cy - 0.15, cz, 8, 0.26, 0.24, 0.26, 0.02);
        sl.sendParticles(ORGAN_GOLD_DUST, cx, cy - 0.10, cz, 6, 0.24, 0.20, 0.24, 0.02);

        player.sendOverlayMessage(Component.translatable(
                "block.latexcraft.obsidian_pipe_organ.playing",
                Component.translatable(chord.translationKey())
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactRoyalRug(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        sl.playSound(null, pos, ModSoundsV2.V4_MOTH_FLUTTER.get(), SoundSource.BLOCKS, 0.58F, next == 1 ? 1.10F : 0.88F);
        sl.sendParticles(next == 1 ? VELVET_GOLD_DUST : VELVET_CRIMSON_DUST,
                pos.getX() + 0.5, pos.getY() + 0.14, pos.getZ() + 0.5, 8, 0.30, 0.06, 0.30, 0.015);
        player.sendOverlayMessage(Component.translatable(
                next == 1
                        ? "block.latexcraft.velvet_royal_rug_carpet.shimmer_on"
                        : "block.latexcraft.velvet_royal_rug_carpet.shimmer_off"
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactCrystalGlobe(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        GlobeAlignment align = GlobeAlignment.byMode(next);
        sl.playSound(null, pos, ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.76F, align.chimePitch());
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.68;
        double cz = pos.getZ() + 0.5;
        sl.sendParticles(GLOBE_AMETHYST_DUST, cx, cy, cz, 10, 0.24, 0.22, 0.24, 0.02);
        sl.sendParticles(ParticleTypes.END_ROD, cx, cy, cz, 4, 0.18, 0.18, 0.18, 0.02);
        player.sendOverlayMessage(Component.translatable(
                "block.latexcraft.amethyst_crystal_globe.rotated",
                Component.translatable(align.translationKey())
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactSpecimenCase(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        SpecimenPreset sample = SpecimenPreset.byMode(next);
        sl.playSound(null, pos, ModSoundsV2.SPECIMEN_JAR_PULSE.get(), SoundSource.BLOCKS, 0.70F, sample.pitch());
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.58;
        double cz = pos.getZ() + 0.5;
        sl.sendParticles(next % 2 == 0 ? SPECIMEN_CYAN_DUST : SPECIMEN_ROSE_DUST, cx, cy, cz, 8, 0.20, 0.22, 0.20, 0.02);
        player.sendOverlayMessage(Component.translatable(
                "block.latexcraft.chrome_specimen_display_case.selected",
                Component.translatable(sample.translationKey())
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactWallSconce(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        if (state.getValue(WATERLOGGED)) {
            sl.playSound(null, pos, ModSoundsV2.GOO_VENT_HISS.get(), SoundSource.BLOCKS, 0.62F, 1.12F);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.gilded_wall_sconce.submerged"));
            return InteractionResult.CONSUME;
        }
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.68;
        double cz = pos.getZ() + 0.5;
        if (next == 1) {
            sl.playSound(null, pos, ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.BLOCKS, 0.68F, 1.18F);
            sl.sendParticles(SCONCE_ROSE_DUST, cx, cy, cz, 8, 0.14, 0.16, 0.14, 0.02);
            sl.sendParticles(ParticleTypes.FLAME, cx, cy + 0.06, cz, 4, 0.08, 0.08, 0.08, 0.01);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.gilded_wall_sconce.lit"));
        } else {
            sl.playSound(null, pos, ModSoundsV2.GOO_VENT_HISS.get(), SoundSource.BLOCKS, 0.55F, 1.02F);
            sl.sendParticles(ParticleTypes.SMOKE, cx, cy + 0.06, cz, 6, 0.10, 0.10, 0.10, 0.015);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.gilded_wall_sconce.doused"));
        }
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactArchedWindow(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        sl.playSound(null, pos, ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.BLOCKS, 0.62F, next == 1 ? 1.16F : 0.90F);
        sl.sendParticles(WINDOW_TWILIGHT_DUST, pos.getX() + 0.5, pos.getY() + 0.55, pos.getZ() + 0.5, 8, 0.24, 0.26, 0.24, 0.015);
        player.sendOverlayMessage(Component.translatable(
                next == 1
                        ? "block.latexcraft.obsidian_arched_window_frame.glow_on"
                        : "block.latexcraft.obsidian_arched_window_frame.glow_off"
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactBonsaiPot(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        sl.playSound(null, pos, ModSoundsV2.V4_WISP_CHIME.get(), SoundSource.BLOCKS, 0.68F, next == 1 ? 1.18F : 0.96F);
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.72;
        double cz = pos.getZ() + 0.5;
        sl.sendParticles(BONSAI_CYAN_DUST, cx, cy, cz, 8, 0.24, 0.22, 0.24, 0.02);
        sl.sendParticles(BONSAI_ROSE_DUST, cx, cy + 0.08, cz, 6, 0.22, 0.20, 0.22, 0.02);
        player.sendOverlayMessage(Component.translatable(
                next == 1
                        ? "block.latexcraft.bioluminescent_bonsai_pot.bloom"
                        : "block.latexcraft.bioluminescent_bonsai_pot.calm"
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactCushionOttoman(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        if (player.isShiftKeyDown()) {
            int next = nextMode(kind, state.getValue(MODE));
            sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
            sl.playSound(null, pos, ModSoundsV2.V3_THRONE_CHIME.get(), SoundSource.BLOCKS, 0.56F, next == 1 ? 1.14F : 0.90F);
            sl.sendParticles(VELVET_GOLD_DUST, pos.getX() + 0.5, pos.getY() + 0.55, pos.getZ() + 0.5, 8, 0.24, 0.16, 0.24, 0.015);
            player.sendOverlayMessage(Component.translatable(
                    next == 1
                            ? "block.latexcraft.velvet_cushion_ottoman.trim_lit"
                            : "block.latexcraft.velvet_cushion_ottoman.trim_calm"
            ));
            return InteractionResult.CONSUME;
        }

        List<DecorSeatEntity> existing = DecorSeatEntity.findSeatsAt(sl, pos);
        for (DecorSeatEntity seat : existing) {
            if (seat.getFirstPassenger() == player) {
                return InteractionResult.CONSUME;
            }
            if (DecorSeatEntity.isValidActivePassenger(seat.getFirstPassenger())) {
                player.sendOverlayMessage(Component.translatable("block.latexcraft.decor_seat.occupied"));
                return InteractionResult.CONSUME;
            }
            seat.releaseAndDiscard(sl, !seat.getPassengers().isEmpty());
        }
        if (player.isPassenger()) {
            player.stopRiding();
        }
        Direction facing = state.getValue(FACING);
        DecorSeatEntity seat = DecorSeatEntity.createForSeat(sl, pos, facing, OTTOMAN_SEAT_Y_OFFSET);
        if (seat != null && sl.addFreshEntity(seat) && player.startRiding(seat, true, true)) {
            player.setYBodyRot(DecorSeatEntity.facingToYawDeg(facing));
            player.resetFallDistance();
            sl.playSound(null, pos, ModSoundsV2.V3_THRONE_CHIME.get(), SoundSource.BLOCKS, 0.50F, 1.06F);
            sl.sendParticles(VELVET_CRIMSON_DUST, pos.getX() + 0.5, pos.getY() + 0.56, pos.getZ() + 0.5, 6, 0.22, 0.14, 0.22, 0.015);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.velvet_cushion_ottoman.seated"));
        } else if (seat != null) {
            seat.releaseAndDiscard(sl, false);
        }
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactControlConsole(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        ConsoleChannel channel = ConsoleChannel.byMode(next);
        sl.playSound(null, pos, ModSoundsV2.MONITOR_TERMINAL_HUM.get(), SoundSource.BLOCKS, 0.72F, channel.pitch());
        if (next > 0) {
            sl.sendParticles(next == 3 ? CONSOLE_ALERT_DUST : CONSOLE_TELEMETRY_DUST,
                    pos.getX() + 0.5, pos.getY() + 0.78, pos.getZ() + 0.5, 8, 0.24, 0.16, 0.24, 0.02);
        }
        player.sendOverlayMessage(Component.translatable(
                "block.latexcraft.chrome_control_console_desk.switched",
                Component.translatable(channel.translationKey())
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactQuartzTable(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        sl.playSound(null, pos, ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.BLOCKS, 0.64F, next == 1 ? 1.15F : 0.92F);
        sl.sendParticles(QUARTZ_SHIMMER_DUST, pos.getX() + 0.5, pos.getY() + 0.88, pos.getZ() + 0.5, 8, 0.26, 0.12, 0.26, 0.015);
        player.sendOverlayMessage(Component.translatable(
                next == 1
                        ? "block.latexcraft.rose_quartz_pedestal_table.luminous"
                        : "block.latexcraft.rose_quartz_pedestal_table.matte"
        ));
        return InteractionResult.CONSUME;
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        int mode = state.getValue(MODE);
        switch (kind) {
            case OBSIDIAN_PIPE_ORGAN -> {
                if (mode > 0 && random.nextInt(5) == 0) {
                    double x = pos.getX() + 0.24 + random.nextDouble() * 0.52;
                    double y = pos.getY() + 0.86 + random.nextDouble() * 0.18;
                    double z = pos.getZ() + 0.24 + random.nextDouble() * 0.52;
                    level.addParticle(random.nextBoolean() ? ORGAN_VIOLET_DUST : ORGAN_GOLD_DUST, x, y, z, 0.0, 0.016, 0.0);
                }
            }
            case AMETHYST_CRYSTAL_GLOBE -> {
                if (random.nextInt(3) == 0) {
                    double x = pos.getX() + 0.28 + random.nextDouble() * 0.44;
                    double y = pos.getY() + 0.44 + random.nextDouble() * 0.44;
                    double z = pos.getZ() + 0.28 + random.nextDouble() * 0.44;
                    level.addParticle(random.nextInt(3) == 0 ? GLOBE_STAR_DUST : GLOBE_AMETHYST_DUST, x, y, z, 0.0, 0.014, 0.0);
                }
            }
            case CHROME_SPECIMEN_DISPLAY_CASE -> {
                if (mode > 0 && random.nextInt(4) == 0) {
                    double x = pos.getX() + 0.34 + random.nextDouble() * 0.32;
                    double y = pos.getY() + 0.38 + random.nextDouble() * 0.40;
                    double z = pos.getZ() + 0.34 + random.nextDouble() * 0.32;
                    level.addParticle(mode == 2 ? SPECIMEN_CYAN_DUST : SPECIMEN_ROSE_DUST, x, y, z, 0.0, 0.012, 0.0);
                }
            }
            case GILDED_WALL_SCONCE -> {
                if ((mode & 1) == 1 && !state.getValue(WATERLOGGED) && random.nextInt(2) == 0) {
                    double x = pos.getX() + 0.38 + random.nextDouble() * 0.24;
                    double y = pos.getY() + 0.68 + random.nextDouble() * 0.16;
                    double z = pos.getZ() + 0.38 + random.nextDouble() * 0.24;
                    level.addParticle(random.nextInt(3) == 0 ? SCONCE_AMBER_DUST : SCONCE_ROSE_DUST, x, y, z, 0.0, 0.016, 0.0);
                }
            }
            case BIOLUMINESCENT_BONSAI_POT -> {
                if (random.nextInt((mode & 1) == 1 ? 3 : 6) == 0) {
                    double x = pos.getX() + 0.24 + random.nextDouble() * 0.52;
                    double y = pos.getY() + 0.54 + random.nextDouble() * 0.38;
                    double z = pos.getZ() + 0.24 + random.nextDouble() * 0.52;
                    level.addParticle(random.nextBoolean() ? BONSAI_CYAN_DUST : BONSAI_ROSE_DUST, x, y, z, 0.0, 0.012, 0.0);
                }
            }
            case CHROME_CONTROL_CONSOLE_DESK -> {
                if (mode > 0 && random.nextInt(5) == 0) {
                    double x = pos.getX() + 0.24 + random.nextDouble() * 0.52;
                    double y = pos.getY() + 0.68 + random.nextDouble() * 0.22;
                    double z = pos.getZ() + 0.24 + random.nextDouble() * 0.52;
                    level.addParticle(mode == 3 ? CONSOLE_ALERT_DUST : CONSOLE_TELEMETRY_DUST, x, y, z, 0.0, 0.010, 0.0);
                }
            }
            case OBSIDIAN_ARCHED_WINDOW_FRAME -> {
                if ((mode & 1) == 1 && random.nextInt(6) == 0) {
                    double x = pos.getX() + 0.24 + random.nextDouble() * 0.52;
                    double y = pos.getY() + 0.30 + random.nextDouble() * 0.56;
                    double z = pos.getZ() + 0.36 + random.nextDouble() * 0.28;
                    level.addParticle(WINDOW_TWILIGHT_DUST, x, y, z, 0.0, 0.010, 0.0);
                }
            }
            case VELVET_ROYAL_RUG_CARPET, VELVET_CUSHION_OTTOMAN -> {
                if ((mode & 1) == 1 && random.nextInt(6) == 0) {
                    double x = pos.getX() + 0.22 + random.nextDouble() * 0.56;
                    double y = pos.getY() + (kind == DecorKind.VELVET_ROYAL_RUG_CARPET ? 0.12 : 0.56);
                    double z = pos.getZ() + 0.22 + random.nextDouble() * 0.56;
                    level.addParticle(VELVET_GOLD_DUST, x, y, z, 0.0, 0.010, 0.0);
                }
            }
            case ROSE_QUARTZ_PEDESTAL_TABLE -> {
                if ((mode & 1) == 1 && random.nextInt(6) == 0) {
                    double x = pos.getX() + 0.22 + random.nextDouble() * 0.56;
                    double y = pos.getY() + 0.86;
                    double z = pos.getZ() + 0.22 + random.nextDouble() * 0.56;
                    level.addParticle(QUARTZ_SHIMMER_DUST, x, y, z, 0.0, 0.010, 0.0);
                }
            }
        }
    }
}
