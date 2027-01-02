package com.latexcraft.v3.blocks.decor;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.blocks.decor.DecorV3Archetype.ParticleTheme;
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
 * Waterloggable, non-occluding sculpted 3D decorative prop block for LatexCraft v3
 * ({@link ModDecorV3}).
 *
 * <p>Features precomputed 4-way rotated {@link VoxelShape}s, zero-GC pre-allocated static
 * {@link DustParticleOptions}, state-driven luminance, redstone comparator output, optional
 * walkable zero-collision mode, water-douse physics for flame props, subtle bounded-volume
 * interactions, and 100% dedicated-server safety (zero client imports).
 */
public class DecorPropV3Block extends Block implements SimpleWaterloggedBlock {

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;
    public static final IntegerProperty MODE = IntegerProperty.create("mode", 0, 2);

    // Pre-allocated static DustParticleOptions (strictly zero per-tick GC allocations)
    protected static final DustParticleOptions VOID_BLACK_DUST = new DustParticleOptions(0x3B1D5A, 0.84F);
    protected static final DustParticleOptions VOID_VIOLET_DUST = new DustParticleOptions(0xA446F2, 0.72F);
    protected static final DustParticleOptions CRIMSON_FLAME_DUST = new DustParticleOptions(0xE83254, 0.82F);
    protected static final DustParticleOptions CRIMSON_GOLD_DUST = new DustParticleOptions(0xF0A63E, 0.68F);
    protected static final DustParticleOptions CYAN_FLAME_DUST = new DustParticleOptions(0x32E4EC, 0.82F);
    protected static final DustParticleOptions CYAN_MIST_DUST = new DustParticleOptions(0x6C8AF2, 0.68F);
    protected static final DustParticleOptions INCENSE_LAVENDER_DUST = new DustParticleOptions(0xC67AE8, 0.76F);
    protected static final DustParticleOptions RUNE_AMETHYST_DUST = new DustParticleOptions(0xB84EF0, 0.74F);
    protected static final DustParticleOptions RUNE_GOLD_DUST = new DustParticleOptions(0xE6B84C, 0.68F);
    protected static final DustParticleOptions SPECIMEN_CYAN_DUST = new DustParticleOptions(0x42EAEC, 0.72F);
    protected static final DustParticleOptions TELEMETRY_TEAL_DUST = new DustParticleOptions(0x3CE0C8, 0.66F);
    protected static final DustParticleOptions HAZARD_AMBER_DUST = new DustParticleOptions(0xF09628, 0.78F);
    protected static final DustParticleOptions HAZARD_RED_DUST = new DustParticleOptions(0xE6363C, 0.78F);
    protected static final DustParticleOptions VENT_MIST_DUST = new DustParticleOptions(0xB8C6D4, 0.60F);
    protected static final DustParticleOptions MOLTEN_EMBER_DUST = new DustParticleOptions(0xEC4E28, 0.82F);
    protected static final DustParticleOptions BIOLUM_CYAN_DUST = new DustParticleOptions(0x3AECE4, 0.76F);
    protected static final DustParticleOptions BIOLUM_PINK_DUST = new DustParticleOptions(0xE65CC4, 0.68F);
    protected static final DustParticleOptions SONAR_TEAL_DUST = new DustParticleOptions(0x2ED8D2, 0.80F);
    protected static final DustParticleOptions WAYSTONE_ICE_DUST = new DustParticleOptions(0x7EE6FA, 0.76F);

    protected final DecorV3Archetype archetype;
    private final VoxelShape shapeNorth;
    private final VoxelShape shapeEast;
    private final VoxelShape shapeSouth;
    private final VoxelShape shapeWest;

    public DecorPropV3Block(Properties properties, DecorV3Archetype archetype) {
        super(properties);
        this.archetype = Objects.requireNonNull(archetype, "archetype must not be null");
        this.shapeNorth = DecorBoxBounds.composeShape(archetype.northBoxes(), Direction.NORTH);
        this.shapeEast = DecorBoxBounds.composeShape(archetype.northBoxes(), Direction.EAST);
        this.shapeSouth = DecorBoxBounds.composeShape(archetype.northBoxes(), Direction.SOUTH);
        this.shapeWest = DecorBoxBounds.composeShape(archetype.northBoxes(), Direction.WEST);
        registerDefaultBlockState();
    }

    protected void registerDefaultBlockState() {
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false)
                .setValue(MODE, archetype.defaultMode()));
    }

    public DecorV3Archetype getArchetype() {
        return archetype;
    }

    public VoxelShape getShapeForFacing(Direction facing) {
        return switch (facing) {
            case EAST -> shapeEast;
            case SOUTH -> shapeSouth;
            case WEST -> shapeWest;
            default -> shapeNorth;
        };
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, WATERLOGGED, MODE);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        boolean waterlogged = fluid.isSourceOfType(Fluids.WATER);
        Direction clickedFace = context.getClickedFace();
        Direction facing = (archetype.preferWallFacing() && clickedFace.getAxis().isHorizontal())
                ? clickedFace
                : context.getHorizontalDirection().getOpposite();
        int initialMode = (archetype.waterDousesFlame() && waterlogged) ? 0 : archetype.defaultMode();
        return this.defaultBlockState()
                .setValue(FACING, facing)
                .setValue(WATERLOGGED, waterlogged)
                .setValue(MODE, initialMode);
    }

    @Override
    protected VoxelShape getShape(
            BlockState state, BlockGetter level, BlockPos pos, CollisionContext context
    ) {
        return getShapeForFacing(state.getValue(FACING));
    }

    @Override
    protected VoxelShape getCollisionShape(
            BlockState state, BlockGetter level, BlockPos pos, CollisionContext context
    ) {
        if (archetype.walkableNoCollision()) {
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
        return archetype.computeComparatorSignal(state.getValue(MODE));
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
            if (archetype.waterDousesFlame() && state.getValue(MODE) != 0) {
                return state.setValue(MODE, 0);
            }
        }
        return super.updateShape(
                state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random
        );
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType type) {
        return archetype.walkableNoCollision();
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
        return interactCycleMode(state, level, pos, player);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        return interactCycleMode(state, level, pos, player);
    }

    protected InteractionResult interactCycleMode(
            BlockState state, Level level, BlockPos pos, Player player
    ) {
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

        if (archetype.waterDousesFlame() && state.getValue(WATERLOGGED)) {
            sl.playSound(null, pos, ModSoundsV2.GOO_VENT_HISS.get(), SoundSource.BLOCKS, 0.45F, 1.08F);
            player.sendOverlayMessage(Component.translatable("block.latexcraft.v3_decor.submerged"));
            return InteractionResult.CONSUME;
        }

        int nextMode = archetype.nextMode(state.getValue(MODE));
        sl.setBlock(pos, state.setValue(MODE, nextMode), Block.UPDATE_ALL);
        sl.updateNeighbourForOutputSignal(pos, this);
        playInteractionFeedback(sl, pos, nextMode);
        String stateKey = nextMode == 0
                ? "block.latexcraft.v3_decor.mode.standby"
                : (nextMode == 1
                        ? "block.latexcraft.v3_decor.mode.active"
                        : "block.latexcraft.v3_decor.mode.overdrive");
        player.sendOverlayMessage(Component.translatable(
                "block.latexcraft.v3_decor.state_switched",
                Component.translatable("block.latexcraft." + archetype.id()),
                Component.translatable(stateKey)
        ));
        return InteractionResult.CONSUME;
    }

    protected void playInteractionFeedback(ServerLevel sl, BlockPos pos, int nextMode) {
        float pitch = 0.88F + nextMode * 0.14F;
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.65;
        double cz = pos.getZ() + 0.5;

        if (archetype == DecorV3Archetype.CRYSTAL_RESONANCE_BELL) {
            sl.playSound(null, pos, ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.62F, 0.92F + nextMode * 0.16F);
            sl.playSound(null, pos, ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.BLOCKS, 0.50F, 1.18F + nextMode * 0.12F);
            sl.sendParticles(BIOLUM_CYAN_DUST, cx, cy, cz, 10, 0.28, 0.24, 0.28, 0.02);
            sl.sendParticles(ParticleTypes.END_ROD, cx, cy + 0.1, cz, 4, 0.20, 0.20, 0.20, 0.02);
            return;
        }

        SoundEvent sound = switch (archetype.category()) {
            case FANATIC_TEMPLE -> nextMode == 0
                    ? ModSoundsV2.GOO_VENT_HISS.get()
                    : ModSoundsV2.DIM_CRYSTAL_CHIME.get();
            case CONTAINMENT_LAB -> switch (archetype) {
                case PRESSURIZED_PIPE_VALVE, FLUID_MANIFOLD_HUB -> ModSoundsV2.VALVE_WHEEL_TURN.get();
                case SPECIMEN_TUBE -> ModSoundsV2.SPECIMEN_JAR_PULSE.get();
                case CONTROL_CONSOLE, PRESSURE_GAUGE_PANEL -> ModSoundsV2.MONITOR_TERMINAL_HUM.get();
                default -> ModSoundsV2.GRATE_CLANK.get();
            };
            case DUNGEON_AQUATIC -> switch (archetype) {
                case ABYSSAL_SONAR_BUOY -> ModSoundsV2.V6_BEHEMOTH_SONAR.get();
                case JELLY_LANTERN, TIDE_BRAZIER -> ModSoundsV2.V3_CORAL_CHIME.get();
                default -> ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get();
            };
        };

        sl.playSound(null, pos, sound, SoundSource.BLOCKS, 0.52F, pitch);
        DustParticleOptions dust = selectThemeDust(archetype.particleTheme(), nextMode);
        if (dust != null && nextMode > 0) {
            sl.sendParticles(dust, cx, cy, cz, 7, 0.22, 0.20, 0.22, 0.018);
        }
    }

    protected static @Nullable DustParticleOptions selectThemeDust(ParticleTheme theme, int mode) {
        return switch (theme) {
            case NONE -> null;
            case VOID_FLAME -> (mode & 1) == 1 ? VOID_BLACK_DUST : VOID_VIOLET_DUST;
            case CRIMSON_FLAME -> (mode & 1) == 1 ? CRIMSON_FLAME_DUST : CRIMSON_GOLD_DUST;
            case CYAN_FLAME -> (mode & 1) == 1 ? CYAN_FLAME_DUST : CYAN_MIST_DUST;
            case INCENSE_SMOKE -> INCENSE_LAVENDER_DUST;
            case RUNE_MOTE -> mode == 2 ? RUNE_GOLD_DUST : RUNE_AMETHYST_DUST;
            case SPECIMEN_BUBBLE -> SPECIMEN_CYAN_DUST;
            case TELEMETRY_PULSE -> TELEMETRY_TEAL_DUST;
            case HAZARD_SPARK -> mode == 2 ? HAZARD_RED_DUST : HAZARD_AMBER_DUST;
            case VENT_AIRFLOW -> VENT_MIST_DUST;
            case MOLTEN_EMBER -> MOLTEN_EMBER_DUST;
            case JELLY_BIOLUM -> (mode & 1) == 1 ? BIOLUM_CYAN_DUST : BIOLUM_PINK_DUST;
            case SONAR_PING -> SONAR_TEAL_DUST;
            case RESONANCE_CHIME -> BIOLUM_CYAN_DUST;
            case WAYSTONE_AURA -> WAYSTONE_ICE_DUST;
        };
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        int mode = state.getValue(MODE);
        if (mode == 0 && archetype.dimLight() == 0) {
            return;
        }
        if (archetype.waterDousesFlame() && state.getValue(WATERLOGGED)) {
            return;
        }
        ParticleTheme theme = archetype.particleTheme();
        if (theme == ParticleTheme.NONE) {
            return;
        }
        int chance = mode >= 2 ? 2 : 4;
        if (random.nextInt(chance) != 0) {
            return;
        }

        double cx = pos.getX() + 0.30 + random.nextDouble() * 0.40;
        double cy = pos.getY() + 0.50 + random.nextDouble() * 0.36;
        double cz = pos.getZ() + 0.30 + random.nextDouble() * 0.40;

        switch (theme) {
            case VOID_FLAME -> {
                level.addParticle(random.nextBoolean() ? VOID_BLACK_DUST : VOID_VIOLET_DUST, cx, cy, cz, 0.0, 0.024, 0.0);
                if (random.nextInt(3) == 0) {
                    level.addParticle(ParticleTypes.SMOKE, cx, cy + 0.12, cz, 0.0, 0.018, 0.0);
                }
            }
            case CRIMSON_FLAME -> {
                level.addParticle(random.nextInt(3) == 0 ? CRIMSON_GOLD_DUST : CRIMSON_FLAME_DUST, cx, cy, cz, 0.0, 0.026, 0.0);
                if (random.nextInt(3) == 0) {
                    level.addParticle(ParticleTypes.FLAME, cx, cy + 0.08, cz, 0.0, 0.012, 0.0);
                }
            }
            case CYAN_FLAME -> {
                level.addParticle(random.nextInt(3) == 0 ? CYAN_MIST_DUST : CYAN_FLAME_DUST, cx, cy, cz, 0.0, 0.026, 0.0);
                if (random.nextInt(3) == 0) {
                    level.addParticle(ParticleTypes.SOUL_FIRE_FLAME, cx, cy + 0.08, cz, 0.0, 0.012, 0.0);
                }
            }
            case INCENSE_SMOKE -> {
                level.addParticle(INCENSE_LAVENDER_DUST, cx, cy, cz, 0.0, 0.024, 0.0);
                if (random.nextInt(3) == 0) {
                    level.addParticle(ParticleTypes.CAMPFIRE_COSY_SMOKE, cx, cy + 0.08, cz, 0.0, 0.018, 0.0);
                }
            }
            case RUNE_MOTE -> level.addParticle(
                    random.nextInt(3) == 0 ? RUNE_GOLD_DUST : RUNE_AMETHYST_DUST, cx, cy, cz, 0.0, 0.014, 0.0);
            case SPECIMEN_BUBBLE -> {
                level.addParticle(SPECIMEN_CYAN_DUST, cx, cy, cz, 0.0, 0.022, 0.0);
                if (random.nextInt(3) == 0) {
                    level.addParticle(ParticleTypes.BUBBLE_POP, cx, cy + 0.12, cz, 0.0, 0.014, 0.0);
                }
            }
            case TELEMETRY_PULSE -> level.addParticle(TELEMETRY_TEAL_DUST, cx, cy, cz, 0.0, 0.010, 0.0);
            case HAZARD_SPARK -> level.addParticle(
                    mode == 2 ? HAZARD_RED_DUST : HAZARD_AMBER_DUST, cx, cy + 0.14, cz, 0.0, 0.018, 0.0);
            case VENT_AIRFLOW -> {
                Direction facing = state.getValue(FACING);
                level.addParticle(
                        VENT_MIST_DUST,
                        cx, cy, cz,
                        facing.getStepX() * 0.035, 0.004, facing.getStepZ() * 0.035
                );
            }
            case MOLTEN_EMBER -> {
                level.addParticle(MOLTEN_EMBER_DUST, cx, cy, cz, 0.0, 0.024, 0.0);
                if (random.nextInt(4) == 0) {
                    level.addParticle(ParticleTypes.LAVA, cx, cy + 0.05, cz, 0.0, 0.01, 0.0);
                }
            }
            case JELLY_BIOLUM -> level.addParticle(
                    random.nextInt(3) == 0 ? BIOLUM_PINK_DUST : BIOLUM_CYAN_DUST, cx, cy, cz, 0.0, 0.014, 0.0);
            case SONAR_PING -> {
                level.addParticle(SONAR_TEAL_DUST, cx, cy + 0.12, cz, 0.0, 0.016, 0.0);
                if (random.nextInt(4) == 0) {
                    level.addParticle(ParticleTypes.END_ROD, cx, cy + 0.18, cz, 0.0, 0.014, 0.0);
                }
            }
            case RESONANCE_CHIME -> {
                level.addParticle(BIOLUM_CYAN_DUST, cx, cy, cz, 0.0, 0.014, 0.0);
                if (random.nextInt(4) == 0) {
                    level.addParticle(ParticleTypes.END_ROD, cx, cy + 0.1, cz, 0.0, 0.012, 0.0);
                }
            }
            case WAYSTONE_AURA -> {
                level.addParticle(WAYSTONE_ICE_DUST, cx, cy + 0.14, cz, 0.0, 0.018, 0.0);
                if (random.nextInt(4) == 0) {
                    level.addParticle(ParticleTypes.END_ROD, cx, cy + 0.22, cz, 0.0, 0.015, 0.0);
                }
            }
            case NONE -> {
                // No-op
            }
        }
    }
}
