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
import net.minecraft.sounds.SoundEvent;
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
 * Waterloggable, non-occluding sculpted 3D interactive luxury, gothic, and containment decor block
 * for Wave {@code v1.0.64} ({@link ModInteractiveDecorV6}).
 *
 * <p>All 8 variants share zero-GC pre-allocated {@link DustParticleOptions}, precomputed 4-way
 * rotated {@link VoxelShape} lookups, dynamic state-driven luminance, redstone comparator output,
 * and 100% dedicated-server safety (zero client-only rendering references).
 */
public final class InteractiveDecorV6Block extends Block implements SimpleWaterloggedBlock {

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;
    public static final IntegerProperty MODE = IntegerProperty.create("mode", 0, 4);

    public static final float CANOPY_BED_SEAT_Y_OFFSET = 0.44F;
    public static final float ARCHIVE_ENCHANT_POWER_BONUS = 2.0F;

    // Pre-allocated static DustParticleOptions (zero per-tick GC allocations)
    private static final DustParticleOptions VELVET_ROSE_DUST = new DustParticleOptions(0xEA5CC4, 0.72F);
    private static final DustParticleOptions VELVET_GOLD_DUST = new DustParticleOptions(0xF6C452, 0.64F);
    private static final DustParticleOptions JUKEBOX_CYAN_DUST = new DustParticleOptions(0x3AF2FF, 0.70F);
    private static final DustParticleOptions JUKEBOX_ROSE_DUST = new DustParticleOptions(0xF258BC, 0.68F);
    private static final DustParticleOptions HEARTH_CRIMSON_DUST = new DustParticleOptions(0xF43E68, 0.80F);
    private static final DustParticleOptions HEARTH_EMBER_DUST = new DustParticleOptions(0xFF9C46, 0.68F);
    private static final DustParticleOptions LAMP_ROSE_DUST = new DustParticleOptions(0xF45AC0, 0.74F);
    private static final DustParticleOptions LAMP_CYAN_DUST = new DustParticleOptions(0x3AF2FF, 0.74F);
    private static final DustParticleOptions LAMP_AMETHYST_DUST = new DustParticleOptions(0xBA5CFF, 0.74F);
    private static final DustParticleOptions LAMP_GOLD_DUST = new DustParticleOptions(0xF8C84A, 0.74F);
    private static final DustParticleOptions FOUNTAIN_ROSE_DUST = new DustParticleOptions(0xE858C8, 0.70F);
    private static final DustParticleOptions FOUNTAIN_CYAN_DUST = new DustParticleOptions(0x46EEFF, 0.66F);
    private static final DustParticleOptions ARCHIVE_GOLD_DUST = new DustParticleOptions(0xF4C458, 0.66F);
    private static final DustParticleOptions MONITOR_BIO_DUST = new DustParticleOptions(0x42F49E, 0.64F);
    private static final DustParticleOptions MONITOR_FLUX_DUST = new DustParticleOptions(0xB85EFF, 0.64F);
    private static final DustParticleOptions MONITOR_GRID_DUST = new DustParticleOptions(0x46E8FF, 0.64F);

    /** Interactive block archetype for Wave v1.0.64. */
    public enum DecorKind {
        VELVET_CANOPY_BED(2, 0),
        CHROME_JUKEBOX_CONSOLE(5, 0),
        OBSIDIAN_FIREPLACE_HEARTH(2, 1),
        CRYSTAL_PRISM_LAMP(4, 0),
        LATEX_FOUNTAIN_BASIN(2, 1),
        GILDED_BOOKSHELF_ARCHIVE(5, 0),
        CHROME_OBSERVATION_MONITOR(4, 0),
        HANGING_VELVET_DRAPE_ARCH(2, 0);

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

    /** 4 cycleable neon colors for {@code crystal_prism_lamp}. */
    public enum PrismLampColor {
        ROSE(0, "block.latexcraft.crystal_prism_lamp.color.rose", 0.90F, LAMP_ROSE_DUST),
        CYAN(1, "block.latexcraft.crystal_prism_lamp.color.cyan", 1.04F, LAMP_CYAN_DUST),
        AMETHYST(2, "block.latexcraft.crystal_prism_lamp.color.amethyst", 1.18F, LAMP_AMETHYST_DUST),
        GOLD(3, "block.latexcraft.crystal_prism_lamp.color.gold", 1.32F, LAMP_GOLD_DUST);

        private static final PrismLampColor[] VALUES = values();
        private final int mode;
        private final String translationKey;
        private final float chimePitch;
        private final DustParticleOptions dust;

        PrismLampColor(int mode, String translationKey, float chimePitch, DustParticleOptions dust) {
            this.mode = mode;
            this.translationKey = translationKey;
            this.chimePitch = chimePitch;
            this.dust = dust;
        }

        public int mode() {
            return mode;
        }

        public String translationKey() {
            return translationKey;
        }

        public float chimePitch() {
            return chimePitch;
        }

        public DustParticleOptions dust() {
            return dust;
        }

        public static PrismLampColor byMode(int mode) {
            return VALUES[Math.floorMod(mode, VALUES.length)];
        }
    }

    /** 5 playback states (Standby + 4 Latex Dimension OST tracks) for {@code chrome_jukebox_console}. */
    public enum JukeboxTrack {
        STANDBY(0, "block.latexcraft.chrome_jukebox_console.track.standby"),
        VELVET_TWILIGHT(1, "block.latexcraft.chrome_jukebox_console.track.velvet_twilight"),
        ABYSSAL_DEPTHS(2, "block.latexcraft.chrome_jukebox_console.track.abyssal_depths"),
        OBSIDIAN_CITADEL(3, "block.latexcraft.chrome_jukebox_console.track.obsidian_citadel"),
        BOSS_SOVEREIGNS(4, "block.latexcraft.chrome_jukebox_console.track.boss_sovereigns");

        private static final JukeboxTrack[] VALUES = values();
        private final int mode;
        private final String translationKey;

        JukeboxTrack(int mode, String translationKey) {
            this.mode = mode;
            this.translationKey = translationKey;
        }

        public int mode() {
            return mode;
        }

        public String translationKey() {
            return translationKey;
        }

        public static JukeboxTrack byMode(int mode) {
            return VALUES[Math.floorMod(mode, VALUES.length)];
        }

        public @Nullable SoundEvent resolveSound() {
            return switch (this) {
                case VELVET_TWILIGHT -> ModSoundsV2.MUSIC_VELVET_TWILIGHT.get();
                case ABYSSAL_DEPTHS -> ModSoundsV2.MUSIC_ABYSSAL_DEPTHS.get();
                case OBSIDIAN_CITADEL -> ModSoundsV2.MUSIC_OBSIDIAN_CITADEL.get();
                case BOSS_SOVEREIGNS -> ModSoundsV2.MUSIC_BOSS_SOVEREIGNS.get();
                default -> null;
            };
        }
    }

    /** 4 telemetry displays for {@code chrome_observation_monitor}. */
    public enum MonitorScreen {
        BIOMETRICS(0, "block.latexcraft.chrome_observation_monitor.screen.biometrics", 0.96F, MONITOR_BIO_DUST),
        PORTAL_FLUX(1, "block.latexcraft.chrome_observation_monitor.screen.portal_flux", 1.10F, MONITOR_FLUX_DUST),
        CONTAINMENT(2, "block.latexcraft.chrome_observation_monitor.screen.containment", 1.24F, MONITOR_GRID_DUST),
        STANDBY(3, "block.latexcraft.chrome_observation_monitor.screen.standby", 0.78F, null);

        private static final MonitorScreen[] VALUES = values();
        private final int mode;
        private final String translationKey;
        private final float pitch;
        private final @Nullable DustParticleOptions dust;

        MonitorScreen(int mode, String translationKey, float pitch, @Nullable DustParticleOptions dust) {
            this.mode = mode;
            this.translationKey = translationKey;
            this.pitch = pitch;
            this.dust = dust;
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

        public @Nullable DustParticleOptions dust() {
            return dust;
        }

        public static MonitorScreen byMode(int mode) {
            return VALUES[Math.floorMod(mode, VALUES.length)];
        }
    }

    private final DecorKind kind;
    private final VoxelShape shapeNorth;
    private final VoxelShape shapeEast;
    private final VoxelShape shapeSouth;
    private final VoxelShape shapeWest;
    private final @Nullable VoxelShape altShapeNorth;
    private final @Nullable VoxelShape altShapeEast;
    private final @Nullable VoxelShape altShapeSouth;
    private final @Nullable VoxelShape altShapeWest;

    public InteractiveDecorV6Block(
            Properties properties,
            DecorKind kind,
            List<BoxBounds> northBoxes
    ) {
        this(properties, kind, northBoxes, null);
    }

    public InteractiveDecorV6Block(
            Properties properties,
            DecorKind kind,
            List<BoxBounds> northBoxes,
            @Nullable List<BoxBounds> altModeNorthBoxes
    ) {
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
        if (altModeNorthBoxes != null && !altModeNorthBoxes.isEmpty()) {
            this.altShapeNorth = composeShape(altModeNorthBoxes, Direction.NORTH);
            this.altShapeEast = composeShape(altModeNorthBoxes, Direction.EAST);
            this.altShapeSouth = composeShape(altModeNorthBoxes, Direction.SOUTH);
            this.altShapeWest = composeShape(altModeNorthBoxes, Direction.WEST);
        } else {
            this.altShapeNorth = null;
            this.altShapeEast = null;
            this.altShapeSouth = null;
            this.altShapeWest = null;
        }
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false)
                .setValue(MODE, kind.defaultMode()));
    }

    public DecorKind getKind() {
        return kind;
    }

    /** Pure deterministic mode step helper for unit testing and state cycling. */
    public static int nextMode(DecorKind kind, int currentMode) {
        Objects.requireNonNull(kind, "kind must not be null");
        return Math.floorMod(currentMode + 1, kind.modeCount());
    }

    /** Pure deterministic luminance helper matching blockstate lighting. */
    public static int computeLightLevel(DecorKind kind, int mode) {
        return switch (kind) {
            case VELVET_CANOPY_BED -> (mode & 1) == 1 ? 8 : 3;
            case CHROME_JUKEBOX_CONSOLE -> Math.floorMod(mode, 5) == 0 ? 4 : 12;
            case OBSIDIAN_FIREPLACE_HEARTH -> (mode & 1) == 1 ? 15 : 0;
            case CRYSTAL_PRISM_LAMP -> 15;
            case LATEX_FOUNTAIN_BASIN -> (mode & 1) == 1 ? 10 : 6;
            case GILDED_BOOKSHELF_ARCHIVE -> 5;
            case CHROME_OBSERVATION_MONITOR -> Math.floorMod(mode, 4) == 3 ? 2 : 10;
            case HANGING_VELVET_DRAPE_ARCH -> 0;
        };
    }

    /** Pure deterministic redstone comparator output helper (0..15). */
    public static int computeComparatorSignal(DecorKind kind, int mode) {
        return switch (kind) {
            case VELVET_CANOPY_BED -> (mode & 1) == 1 ? 10 : 0;
            case CHROME_JUKEBOX_CONSOLE -> switch (Math.floorMod(mode, 5)) {
                case 1 -> 4;
                case 2 -> 8;
                case 3 -> 12;
                case 4 -> 15;
                default -> 0;
            };
            case OBSIDIAN_FIREPLACE_HEARTH -> (mode & 1) == 1 ? 15 : 0;
            case CRYSTAL_PRISM_LAMP -> switch (Math.floorMod(mode, 4)) {
                case 0 -> 4;
                case 1 -> 8;
                case 2 -> 12;
                default -> 15;
            };
            case LATEX_FOUNTAIN_BASIN -> (mode & 1) == 1 ? 15 : 5;
            case GILDED_BOOKSHELF_ARCHIVE -> 3 + Math.floorMod(mode, 5) * 3;
            case CHROME_OBSERVATION_MONITOR -> switch (Math.floorMod(mode, 4)) {
                case 0 -> 15;
                case 1 -> 11;
                case 2 -> 7;
                default -> 0;
            };
            case HANGING_VELVET_DRAPE_ARCH -> (mode & 1) == 1 ? 15 : 0;
        };
    }

    /** Translation key for the 5 ancient Latex Dimension archive excerpts on {@code gilded_bookshelf_archive}. */
    public static String archiveExcerptKey(int mode) {
        return "block.latexcraft.gilded_bookshelf_archive.excerpt." + Math.floorMod(mode, 5);
    }

    public VoxelShape getShapeForFacing(Direction facing, int mode) {
        boolean useAlt = altShapeNorth != null && (mode & 1) == 1;
        if (useAlt) {
            return switch (facing) {
                case EAST -> altShapeEast;
                case SOUTH -> altShapeSouth;
                case WEST -> altShapeWest;
                default -> altShapeNorth;
            };
        }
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
        if (kind == DecorKind.OBSIDIAN_FIREPLACE_HEARTH && waterlogged) {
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
        return getShapeForFacing(state.getValue(FACING), state.getValue(MODE));
    }

    @Override
    protected VoxelShape getCollisionShape(
            BlockState state,
            BlockGetter level,
            BlockPos pos,
            CollisionContext context
    ) {
        // Open velvet drape arch lets players walk freely underneath while retaining crisp outline selection
        if (kind == DecorKind.HANGING_VELVET_DRAPE_ARCH && (state.getValue(MODE) & 1) == 0) {
            return Shapes.empty();
        }
        return getShapeForFacing(state.getValue(FACING), state.getValue(MODE));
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
    public float getEnchantPowerBonus(BlockState state, BlockGetter level, BlockPos pos) {
        return kind == DecorKind.GILDED_BOOKSHELF_ARCHIVE ? ARCHIVE_ENCHANT_POWER_BONUS : 0.0F;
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
            if (kind == DecorKind.OBSIDIAN_FIREPLACE_HEARTH && state.getValue(MODE) != 0) {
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
        return kind == DecorKind.HANGING_VELVET_DRAPE_ARCH && (state.getValue(MODE) & 1) == 0;
    }

    @Override
    public BlockState playerWillDestroy(Level level, BlockPos pos, BlockState state, Player player) {
        if (!level.isClientSide() && kind == DecorKind.VELVET_CANOPY_BED) {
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
        if (kind == DecorKind.VELVET_CANOPY_BED) {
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

        return switch (kind) {
            case VELVET_CANOPY_BED -> interactCanopyBed(state, sl, pos, player);
            case CHROME_JUKEBOX_CONSOLE -> interactJukebox(state, sl, pos, player);
            case OBSIDIAN_FIREPLACE_HEARTH -> interactFireplace(state, sl, pos, player);
            case CRYSTAL_PRISM_LAMP -> interactPrismLamp(state, sl, pos, player);
            case LATEX_FOUNTAIN_BASIN -> interactFountainBasin(state, sl, pos, player);
            case GILDED_BOOKSHELF_ARCHIVE -> interactBookshelfArchive(state, sl, pos, player);
            case CHROME_OBSERVATION_MONITOR -> interactMonitor(state, sl, pos, player);
            case HANGING_VELVET_DRAPE_ARCH -> interactDrapeArch(state, sl, pos, player);
        };
    }

    private InteractionResult interactCanopyBed(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        if (player.isShiftKeyDown()) {
            int next = nextMode(kind, state.getValue(MODE));
            sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
            sl.playSound(null, pos, ModSoundsV2.V3_THRONE_CHIME.get(), SoundSource.BLOCKS, 0.60F, next == 1 ? 1.12F : 0.88F);
            sl.sendParticles(VELVET_ROSE_DUST, pos.getX() + 0.5, pos.getY() + 0.82, pos.getZ() + 0.5, 10, 0.30, 0.22, 0.30, 0.02);
            player.sendOverlayMessage(Component.translatable(
                    next == 1
                            ? "block.latexcraft.velvet_canopy_bed.aura_on"
                            : "block.latexcraft.velvet_canopy_bed.aura_off"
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
        DecorSeatEntity seat = DecorSeatEntity.createForSeat(sl, pos, facing, CANOPY_BED_SEAT_Y_OFFSET);
        if (seat != null && sl.addFreshEntity(seat) && player.startRiding(seat, true, true)) {
            player.setYBodyRot(DecorSeatEntity.facingToYawDeg(facing));
            player.resetFallDistance();
            sl.playSound(null, pos, ModSoundsV2.V3_THRONE_CHIME.get(), SoundSource.BLOCKS, 0.52F, 1.04F);
            sl.sendParticles(VELVET_ROSE_DUST, pos.getX() + 0.5, pos.getY() + 0.65, pos.getZ() + 0.5, 8, 0.28, 0.18, 0.28, 0.02);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.velvet_canopy_bed.resting"));
        } else if (seat != null) {
            seat.releaseAndDiscard(sl, false);
        }
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactJukebox(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        JukeboxTrack track = JukeboxTrack.byMode(next);
        SoundEvent music = track.resolveSound();
        if (music != null) {
            sl.playSound(null, pos, music, SoundSource.RECORDS, 0.90F, 1.0F);
            sl.playSound(null, pos, ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.BLOCKS, 0.45F, 0.92F + next * 0.08F);
            sl.sendParticles(ParticleTypes.NOTE, pos.getX() + 0.5, pos.getY() + 1.05, pos.getZ() + 0.5, 4, 0.22, 0.14, 0.22, next / 5.0);
            sl.sendParticles(JUKEBOX_CYAN_DUST, pos.getX() + 0.5, pos.getY() + 0.85, pos.getZ() + 0.5, 8, 0.24, 0.16, 0.24, 0.02);
            player.sendOverlayMessage(Component.translatable(
                    "block.latexcraft.chrome_jukebox_console.playing",
                    Component.translatable(track.translationKey())
            ));
        } else {
            sl.playSound(null, pos, ModSoundsV2.MONITOR_TERMINAL_HUM.get(), SoundSource.BLOCKS, 0.55F, 0.82F);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.chrome_jukebox_console.stopped"));
        }
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactFireplace(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        if (state.getValue(WATERLOGGED)) {
            sl.playSound(null, pos, ModSoundsV2.GOO_VENT_HISS.get(), SoundSource.BLOCKS, 0.65F, 1.15F);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.obsidian_fireplace_hearth.submerged"));
            return InteractionResult.CONSUME;
        }
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.46;
        double cz = pos.getZ() + 0.5;
        if (next == 1) {
            sl.playSound(null, pos, ModSoundsV2.V5_ALTAR_RITUAL.get(), SoundSource.BLOCKS, 0.62F, 1.32F);
            sl.sendParticles(ParticleTypes.FLAME, cx, cy, cz, 10, 0.18, 0.16, 0.18, 0.02);
            sl.sendParticles(HEARTH_CRIMSON_DUST, cx, cy + 0.08, cz, 10, 0.20, 0.18, 0.20, 0.02);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.obsidian_fireplace_hearth.lit"));
        } else {
            sl.playSound(null, pos, ModSoundsV2.GOO_VENT_HISS.get(), SoundSource.BLOCKS, 0.60F, 1.05F);
            sl.sendParticles(ParticleTypes.SMOKE, cx, cy + 0.10, cz, 8, 0.16, 0.14, 0.16, 0.02);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.obsidian_fireplace_hearth.extinguished"));
        }
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactPrismLamp(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        PrismLampColor color = PrismLampColor.byMode(next);
        sl.playSound(null, pos, ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.BLOCKS, 0.78F, color.chimePitch());
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.58;
        double cz = pos.getZ() + 0.5;
        sl.sendParticles(color.dust(), cx, cy, cz, 12, 0.22, 0.24, 0.22, 0.02);
        sl.sendParticles(ParticleTypes.END_ROD, cx, cy, cz, 4, 0.14, 0.18, 0.14, 0.02);
        player.sendOverlayMessage(Component.translatable(
                "block.latexcraft.crystal_prism_lamp.color_changed",
                Component.translatable(color.translationKey())
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactFountainBasin(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.68;
        double cz = pos.getZ() + 0.5;
        sl.playSound(null, pos, ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get(), SoundSource.BLOCKS, 0.80F, next == 1 ? 1.12F : 0.86F);
        if (next == 1) {
            sl.playSound(null, pos, ModSoundsV2.TANK_SPLASH_BLACK.get(), SoundSource.BLOCKS, 0.48F, 1.20F);
            sl.sendParticles(ParticleTypes.SPLASH, cx, cy, cz, 12, 0.24, 0.18, 0.24, 0.05);
            sl.sendParticles(FOUNTAIN_ROSE_DUST, cx, cy + 0.10, cz, 8, 0.22, 0.20, 0.22, 0.02);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.latex_fountain_basin.cascade"));
        } else {
            sl.sendParticles(ParticleTypes.BUBBLE_POP, cx, cy - 0.08, cz, 6, 0.18, 0.10, 0.18, 0.02);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.latex_fountain_basin.tranquil"));
        }
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactBookshelfArchive(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        sl.playSound(null, pos, ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.65F, 0.94F + next * 0.06F);
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.65;
        double cz = pos.getZ() + 0.5;
        sl.sendParticles(ParticleTypes.ENCHANT, cx, cy, cz, 10, 0.30, 0.28, 0.30, 0.12);
        sl.sendParticles(ARCHIVE_GOLD_DUST, cx, cy, cz, 6, 0.24, 0.24, 0.24, 0.02);
        player.sendOverlayMessage(Component.translatable(archiveExcerptKey(next)));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactMonitor(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        MonitorScreen screen = MonitorScreen.byMode(next);
        sl.playSound(null, pos, ModSoundsV2.MONITOR_TERMINAL_HUM.get(), SoundSource.BLOCKS, 0.72F, screen.pitch());
        if (screen.dust() != null) {
            sl.sendParticles(screen.dust(), pos.getX() + 0.5, pos.getY() + 0.62, pos.getZ() + 0.5, 8, 0.22, 0.18, 0.22, 0.02);
        }
        player.sendOverlayMessage(Component.translatable(
                "block.latexcraft.chrome_observation_monitor.screen_changed",
                Component.translatable(screen.translationKey())
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult interactDrapeArch(BlockState state, ServerLevel sl, BlockPos pos, Player player) {
        int next = nextMode(kind, state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, next), Block.UPDATE_ALL);
        sl.playSound(null, pos, ModSoundsV2.V4_MOTH_FLUTTER.get(), SoundSource.BLOCKS, 0.72F, next == 1 ? 0.78F : 0.98F);
        sl.sendParticles(VELVET_GOLD_DUST, pos.getX() + 0.5, pos.getY() + 0.70, pos.getZ() + 0.5, 6, 0.28, 0.24, 0.28, 0.015);
        player.sendOverlayMessage(Component.translatable(
                next == 1
                        ? "block.latexcraft.hanging_velvet_drape_arch.drawn"
                        : "block.latexcraft.hanging_velvet_drape_arch.opened"
        ));
        return InteractionResult.CONSUME;
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        int mode = state.getValue(MODE);
        switch (kind) {
            case VELVET_CANOPY_BED -> {
                if ((mode & 1) == 1 && random.nextInt(4) == 0) {
                    double x = pos.getX() + 0.18 + random.nextDouble() * 0.64;
                    double y = pos.getY() + 0.42 + random.nextDouble() * 0.48;
                    double z = pos.getZ() + 0.18 + random.nextDouble() * 0.64;
                    level.addParticle(random.nextInt(3) == 0 ? VELVET_GOLD_DUST : VELVET_ROSE_DUST, x, y, z, 0.0, 0.012, 0.0);
                }
            }
            case CHROME_JUKEBOX_CONSOLE -> {
                int track = Math.floorMod(mode, 5);
                if (track > 0) {
                    if (random.nextInt(5) == 0) {
                        double x = pos.getX() + 0.30 + random.nextDouble() * 0.40;
                        double y = pos.getY() + 0.88 + random.nextDouble() * 0.16;
                        double z = pos.getZ() + 0.30 + random.nextDouble() * 0.40;
                        level.addParticle(ParticleTypes.NOTE, x, y, z, track / 5.0, 0.0, 0.0);
                    }
                    if (random.nextInt(3) == 0) {
                        double x = pos.getX() + 0.24 + random.nextDouble() * 0.52;
                        double y = pos.getY() + 0.56 + random.nextDouble() * 0.34;
                        double z = pos.getZ() + 0.24 + random.nextDouble() * 0.52;
                        level.addParticle(random.nextBoolean() ? JUKEBOX_CYAN_DUST : JUKEBOX_ROSE_DUST, x, y, z, 0.0, 0.016, 0.0);
                    }
                }
            }
            case OBSIDIAN_FIREPLACE_HEARTH -> {
                if ((mode & 1) == 1 && !state.getValue(WATERLOGGED)) {
                    if (random.nextInt(2) == 0) {
                        double x = pos.getX() + 0.34 + random.nextDouble() * 0.32;
                        double y = pos.getY() + 0.30 + random.nextDouble() * 0.24;
                        double z = pos.getZ() + 0.34 + random.nextDouble() * 0.32;
                        level.addParticle(ParticleTypes.FLAME, x, y, z, 0.0, 0.014, 0.0);
                    }
                    if (random.nextInt(2) == 0) {
                        double x = pos.getX() + 0.30 + random.nextDouble() * 0.40;
                        double y = pos.getY() + 0.34 + random.nextDouble() * 0.32;
                        double z = pos.getZ() + 0.30 + random.nextDouble() * 0.40;
                        level.addParticle(random.nextInt(3) == 0 ? HEARTH_EMBER_DUST : HEARTH_CRIMSON_DUST, x, y, z, 0.0, 0.022, 0.0);
                    }
                    if (random.nextInt(5) == 0) {
                        double x = pos.getX() + 0.40 + random.nextDouble() * 0.20;
                        double y = pos.getY() + 0.68;
                        double z = pos.getZ() + 0.40 + random.nextDouble() * 0.20;
                        level.addParticle(ParticleTypes.SMOKE, x, y, z, 0.0, 0.018, 0.0);
                    }
                }
            }
            case CRYSTAL_PRISM_LAMP -> {
                if (random.nextInt(3) == 0) {
                    PrismLampColor color = PrismLampColor.byMode(mode);
                    double x = pos.getX() + 0.32 + random.nextDouble() * 0.36;
                    double y = pos.getY() + 0.36 + random.nextDouble() * 0.44;
                    double z = pos.getZ() + 0.32 + random.nextDouble() * 0.36;
                    level.addParticle(color.dust(), x, y, z, 0.0, 0.014, 0.0);
                }
                if (random.nextInt(7) == 0) {
                    level.addParticle(ParticleTypes.END_ROD, pos.getX() + 0.5, pos.getY() + 0.62, pos.getZ() + 0.5, 0.0, 0.012, 0.0);
                }
            }
            case LATEX_FOUNTAIN_BASIN -> {
                boolean active = (mode & 1) == 1;
                if (random.nextInt(active ? 2 : 6) == 0) {
                    double x = pos.getX() + 0.34 + random.nextDouble() * 0.32;
                    double y = pos.getY() + (active ? 0.64 : 0.46) + random.nextDouble() * 0.24;
                    double z = pos.getZ() + 0.34 + random.nextDouble() * 0.32;
                    level.addParticle(random.nextBoolean() ? FOUNTAIN_ROSE_DUST : FOUNTAIN_CYAN_DUST, x, y, z, 0.0, active ? 0.024 : 0.010, 0.0);
                }
                if (active && random.nextInt(3) == 0) {
                    double x = pos.getX() + 0.38 + random.nextDouble() * 0.24;
                    double y = pos.getY() + 0.72 + random.nextDouble() * 0.14;
                    double z = pos.getZ() + 0.38 + random.nextDouble() * 0.24;
                    level.addParticle(ParticleTypes.BUBBLE_POP, x, y, z, 0.0, 0.018, 0.0);
                }
            }
            case GILDED_BOOKSHELF_ARCHIVE -> {
                if (random.nextInt(6) == 0) {
                    double x = pos.getX() + 0.24 + random.nextDouble() * 0.52;
                    double y = pos.getY() + 0.30 + random.nextDouble() * 0.58;
                    double z = pos.getZ() + 0.24 + random.nextDouble() * 0.52;
                    level.addParticle(ARCHIVE_GOLD_DUST, x, y, z, 0.0, 0.010, 0.0);
                }
            }
            case CHROME_OBSERVATION_MONITOR -> {
                MonitorScreen screen = MonitorScreen.byMode(mode);
                if (screen.dust() != null && random.nextInt(5) == 0) {
                    double x = pos.getX() + 0.26 + random.nextDouble() * 0.48;
                    double y = pos.getY() + 0.46 + random.nextDouble() * 0.36;
                    double z = pos.getZ() + 0.26 + random.nextDouble() * 0.48;
                    level.addParticle(screen.dust(), x, y, z, 0.0, 0.010, 0.0);
                }
            }
            case HANGING_VELVET_DRAPE_ARCH -> {
                if (random.nextInt(10) == 0) {
                    double x = pos.getX() + 0.22 + random.nextDouble() * 0.56;
                    double y = pos.getY() + 0.76 + random.nextDouble() * 0.18;
                    double z = pos.getZ() + 0.38 + random.nextDouble() * 0.24;
                    level.addParticle(VELVET_GOLD_DUST, x, y, z, 0.0, -0.008, 0.0);
                }
            }
        }
    }
}
