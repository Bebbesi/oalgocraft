package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModSoundsV2;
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
    public static final IntegerProperty INTERACTION_MODE = IntegerProperty.create("mode", 0, 3);

    public static final float SOFA_SEAT_Y_OFFSET = 0.45F;
    public static final float THRONE_SEAT_Y_OFFSET = 0.40F;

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

    // Boss hologram twin-color dust palettes (Sovereign / Broodmother / Warden / Hydra)
    private static final DustParticleOptions HOLO_SOVEREIGN_A = new DustParticleOptions(0xA838F4, 0.76F);
    private static final DustParticleOptions HOLO_SOVEREIGN_B = new DustParticleOptions(0xF058B2, 0.68F);
    private static final DustParticleOptions HOLO_BROODMOTHER_A = new DustParticleOptions(0xE858C8, 0.76F);
    private static final DustParticleOptions HOLO_BROODMOTHER_B = new DustParticleOptions(0x8E3CE8, 0.68F);
    private static final DustParticleOptions HOLO_WARDEN_A = HOLO_CYAN_DUST;
    private static final DustParticleOptions HOLO_WARDEN_B = new DustParticleOptions(0xA4E8FF, 0.68F);
    private static final DustParticleOptions HOLO_HYDRA_A = new DustParticleOptions(0xF2445C, 0.76F);
    private static final DustParticleOptions HOLO_HYDRA_B = new DustParticleOptions(0xF6B846, 0.68F);
    private static final DustParticleOptions THRONE_ROYAL_DUST = new DustParticleOptions(0xD85CF2, 0.68F);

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

    /** Right-click interactive behavior assigned to a {@link LabFurnitureBlock}. */
    public enum InteractionMode {
        NONE,
        SITTABLE_SOFA,
        SITTABLE_THRONE,
        HOLO_BOSS_CYCLE,
        SPECIMEN_BUBBLE_TOGGLE
    }

    /** 4 Boss hologram projection modes cycled on {@code latex_holo_projector}. */
    public enum BossHoloPreset {
        SOVEREIGN(0, "block.latexcraft.latex_holo_projector.boss.sovereign", 0.88F),
        BROODMOTHER(1, "block.latexcraft.latex_holo_projector.boss.broodmother", 1.00F),
        WARDEN(2, "block.latexcraft.latex_holo_projector.boss.warden", 1.14F),
        HYDRA(3, "block.latexcraft.latex_holo_projector.boss.hydra", 1.28F);

        private static final BossHoloPreset[] VALUES = values();

        private final int modeValue;
        private final String translationKey;
        private final float chimePitch;

        BossHoloPreset(int modeValue, String translationKey, float chimePitch) {
            this.modeValue = modeValue;
            this.translationKey = translationKey;
            this.chimePitch = chimePitch;
        }

        public int modeValue() {
            return modeValue;
        }

        public String translationKey() {
            return translationKey;
        }

        public float chimePitch() {
            return chimePitch;
        }

        public static BossHoloPreset byMode(int mode) {
            return VALUES[Math.floorMod(mode, VALUES.length)];
        }

        public BossHoloPreset next() {
            return byMode(this.modeValue + 1);
        }

        public DustParticleOptions primaryDust() {
            return switch (this) {
                case SOVEREIGN -> HOLO_SOVEREIGN_A;
                case BROODMOTHER -> HOLO_BROODMOTHER_A;
                case WARDEN -> HOLO_WARDEN_A;
                case HYDRA -> HOLO_HYDRA_A;
            };
        }

        public DustParticleOptions secondaryDust() {
            return switch (this) {
                case SOVEREIGN -> HOLO_SOVEREIGN_B;
                case BROODMOTHER -> HOLO_BROODMOTHER_B;
                case WARDEN -> HOLO_WARDEN_B;
                case HYDRA -> HOLO_HYDRA_B;
            };
        }
    }

    /** 3 Bubble intensity tiers toggled on {@code bubbling_specimen_tube}. */
    public enum BubbleIntensity {
        CALM(0, "block.latexcraft.bubbling_specimen_tube.intensity.calm", 0.88F),
        ACTIVE(1, "block.latexcraft.bubbling_specimen_tube.intensity.active", 1.04F),
        OVERDRIVE(2, "block.latexcraft.bubbling_specimen_tube.intensity.overdrive", 1.24F);

        private static final BubbleIntensity[] VALUES = values();

        private final int modeValue;
        private final String translationKey;
        private final float pulsePitch;

        BubbleIntensity(int modeValue, String translationKey, float pulsePitch) {
            this.modeValue = modeValue;
            this.translationKey = translationKey;
            this.pulsePitch = pulsePitch;
        }

        public int modeValue() {
            return modeValue;
        }

        public String translationKey() {
            return translationKey;
        }

        public float pulsePitch() {
            return pulsePitch;
        }

        public static BubbleIntensity byMode(int mode) {
            return VALUES[Math.floorMod(mode, VALUES.length)];
        }

        public BubbleIntensity next() {
            return byMode(this.modeValue + 1);
        }
    }

    private final boolean preferWallFacing;
    private final ParticleProfile particleProfile;
    private final InteractionMode interactionMode;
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
        this(properties, northBoxes, preferWallFacing, particleProfile, inferInteractionMode(particleProfile));
    }

    public LabFurnitureBlock(
            Properties properties,
            List<BoxBounds> northBoxes,
            boolean preferWallFacing,
            ParticleProfile particleProfile,
            InteractionMode interactionMode
    ) {
        super(properties);
        Objects.requireNonNull(northBoxes, "northBoxes must not be null");
        if (northBoxes.isEmpty()) {
            throw new IllegalArgumentException("northBoxes must contain at least one box");
        }
        this.preferWallFacing = preferWallFacing;
        this.particleProfile = Objects.requireNonNull(particleProfile, "particleProfile must not be null");
        this.interactionMode = Objects.requireNonNull(interactionMode, "interactionMode must not be null");
        this.shapeNorth = composeShape(northBoxes, Direction.NORTH);
        this.shapeEast = composeShape(northBoxes, Direction.EAST);
        this.shapeSouth = composeShape(northBoxes, Direction.SOUTH);
        this.shapeWest = composeShape(northBoxes, Direction.WEST);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false)
                .setValue(INTERACTION_MODE, 0));
    }

    private static InteractionMode inferInteractionMode(ParticleProfile profile) {
        return switch (profile) {
            case HOLO_PROJECTOR -> InteractionMode.HOLO_BOSS_CYCLE;
            case BUBBLING_SPECIMEN -> InteractionMode.SPECIMEN_BUBBLE_TOGGLE;
            default -> InteractionMode.NONE;
        };
    }

    public boolean prefersWallFacing() {
        return preferWallFacing;
    }

    public ParticleProfile getParticleProfile() {
        return particleProfile;
    }

    public InteractionMode getInteractionMode() {
        return interactionMode;
    }

    public boolean isSittable() {
        return interactionMode == InteractionMode.SITTABLE_SOFA
                || interactionMode == InteractionMode.SITTABLE_THRONE;
    }

    public float seatYOffset() {
        return interactionMode == InteractionMode.SITTABLE_THRONE
                ? THRONE_SEAT_Y_OFFSET
                : SOFA_SEAT_Y_OFFSET;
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
        builder.add(FACING, WATERLOGGED, INTERACTION_MODE);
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
                .setValue(WATERLOGGED, fluid.isSourceOfType(Fluids.WATER))
                .setValue(INTERACTION_MODE, 0);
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
        if (interactionMode == InteractionMode.NONE || stack.getItem() instanceof BlockItem) {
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
        if (interactionMode == InteractionMode.NONE) {
            return InteractionResult.PASS;
        }
        return handleInteraction(state, level, pos, player);
    }

    private InteractionResult handleInteraction(BlockState state, Level level, BlockPos pos, Player player) {
        if (player == null || player.isSpectator() || !player.isAlive() || player.isRemoved()) {
            return InteractionResult.PASS;
        }
        return switch (interactionMode) {
            case SITTABLE_SOFA, SITTABLE_THRONE -> trySitPlayer(state, level, pos, player);
            case HOLO_BOSS_CYCLE -> cycleHoloBossMode(state, level, pos, player);
            case SPECIMEN_BUBBLE_TOGGLE -> toggleSpecimenBubbleIntensity(state, level, pos, player);
            default -> InteractionResult.PASS;
        };
    }

    private InteractionResult trySitPlayer(BlockState state, Level level, BlockPos pos, Player player) {
        if (player.isShiftKeyDown()) {
            return InteractionResult.PASS;
        }
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.CONSUME;
        }

        // Clean any stale seats and check for an active occupant.
        List<DecorSeatEntity> existing = DecorSeatEntity.findSeatsAt(serverLevel, pos);
        for (DecorSeatEntity seat : existing) {
            if (seat.getFirstPassenger() == player) {
                return InteractionResult.CONSUME;
            }
            if (DecorSeatEntity.isValidActivePassenger(seat.getFirstPassenger())) {
                player.sendOverlayMessage(Component.translatable("block.latexcraft.decor_seat.occupied"));
                return InteractionResult.CONSUME;
            }
            seat.releaseAndDiscard(serverLevel, !seat.getPassengers().isEmpty());
        }

        if (player.isPassenger()) {
            player.stopRiding();
        }

        Direction facing = state.getValue(FACING);
        DecorSeatEntity seat = DecorSeatEntity.createForSeat(serverLevel, pos, facing, seatYOffset());
        if (seat == null || !serverLevel.addFreshEntity(seat)) {
            return InteractionResult.CONSUME;
        }

        if (player.startRiding(seat, true, true)) {
            float yaw = DecorSeatEntity.facingToYawDeg(facing);
            player.setYBodyRot(yaw);
            player.resetFallDistance();
            if (interactionMode == InteractionMode.SITTABLE_THRONE) {
                serverLevel.playSound(null, pos, ModSoundsV2.V3_THRONE_CHIME.get(), SoundSource.BLOCKS, 0.70F, 1.0F);
                serverLevel.sendParticles(
                        THRONE_ROYAL_DUST,
                        pos.getX() + 0.5, pos.getY() + 0.85, pos.getZ() + 0.5,
                        8, 0.30, 0.25, 0.30, 0.02
                );
                player.sendOverlayMessage(Component.translatable("block.latexcraft.obsidian_sovereign_throne.seated"));
            } else {
                serverLevel.playSound(null, pos, ModSoundsV2.VACBED_HISS.get(), SoundSource.BLOCKS, 0.28F, 1.38F);
                player.sendOverlayMessage(Component.translatable("block.latexcraft.velvet_lounge_sofa.seated"));
            }
        } else {
            seat.releaseAndDiscard(serverLevel, false);
        }
        return InteractionResult.CONSUME;
    }

    private InteractionResult cycleHoloBossMode(BlockState state, Level level, BlockPos pos, Player player) {
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        BossHoloPreset next = BossHoloPreset.byMode(state.getValue(INTERACTION_MODE)).next();
        level.setBlock(pos, state.setValue(INTERACTION_MODE, next.modeValue()), Block.UPDATE_CLIENTS);
        level.playSound(null, pos, ModSoundsV2.V3_HOLO_HUM.get(), SoundSource.BLOCKS, 0.72F, next.chimePitch());
        level.playSound(null, pos, ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.55F, next.chimePitch());

        if (level instanceof ServerLevel sl) {
            double cx = pos.getX() + 0.5;
            double cy = pos.getY() + 0.72;
            double cz = pos.getZ() + 0.5;
            sl.sendParticles(next.primaryDust(), cx, cy, cz, 10, 0.22, 0.24, 0.22, 0.02);
            sl.sendParticles(next.secondaryDust(), cx, cy + 0.10, cz, 8, 0.20, 0.22, 0.20, 0.02);
            sl.sendParticles(ParticleTypes.END_ROD, cx, cy + 0.16, cz, 4, 0.14, 0.18, 0.14, 0.02);
        }
        player.sendOverlayMessage(Component.translatable(
                "block.latexcraft.latex_holo_projector.mode_changed",
                Component.translatable(next.translationKey())
        ));
        return InteractionResult.CONSUME;
    }

    private InteractionResult toggleSpecimenBubbleIntensity(BlockState state, Level level, BlockPos pos, Player player) {
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        BubbleIntensity next = BubbleIntensity.byMode(state.getValue(INTERACTION_MODE)).next();
        level.setBlock(pos, state.setValue(INTERACTION_MODE, next.modeValue()), Block.UPDATE_CLIENTS);
        level.playSound(null, pos, ModSoundsV2.SPECIMEN_JAR_PULSE.get(), SoundSource.BLOCKS, 0.75F, next.pulsePitch());

        if (level instanceof ServerLevel sl) {
            int burst = 4 + next.modeValue() * 5;
            double cx = pos.getX() + 0.5;
            double cy = pos.getY() + 0.62;
            double cz = pos.getZ() + 0.5;
            sl.sendParticles(ParticleTypes.BUBBLE_POP, cx, cy, cz, burst, 0.18, 0.20, 0.18, 0.03);
            sl.sendParticles(SPECIMEN_CYAN_DUST, cx, cy, cz, burst, 0.16, 0.22, 0.16, 0.02);
        }
        player.sendOverlayMessage(Component.translatable(
                "block.latexcraft.bubbling_specimen_tube.intensity_changed",
                Component.translatable(next.translationKey())
        ));
        return InteractionResult.CONSUME;
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (particleProfile == ParticleProfile.NONE) {
            return;
        }
        int mode = state.getValue(INTERACTION_MODE);
        if (particleProfile == ParticleProfile.BUBBLING_SPECIMEN) {
            emitBubblingSpecimenParticles(level, pos, random, BubbleIntensity.byMode(mode));
        } else if (particleProfile == ParticleProfile.HOLO_PROJECTOR) {
            emitHoloProjectorParticles(level, pos, random, BossHoloPreset.byMode(mode));
        }
    }

    private static void emitBubblingSpecimenParticles(
            Level level,
            BlockPos pos,
            RandomSource random,
            BubbleIntensity intensity
    ) {
        int dustChance = switch (intensity) {
            case CALM -> 5;
            case ACTIVE -> 3;
            case OVERDRIVE -> 1;
        };
        int bubbleChance = switch (intensity) {
            case CALM -> 10;
            case ACTIVE -> 5;
            case OVERDRIVE -> 2;
        };
        int count = intensity == BubbleIntensity.OVERDRIVE ? 2 : 1;

        for (int i = 0; i < count; i++) {
            if (random.nextInt(dustChance) == 0) {
                double x = pos.getX() + 0.36 + random.nextDouble() * 0.28;
                double y = pos.getY() + 0.28 + random.nextDouble() * 0.44;
                double z = pos.getZ() + 0.36 + random.nextDouble() * 0.28;
                double vx = (random.nextDouble() - 0.5) * 0.006;
                double vy = 0.024 + random.nextDouble() * 0.020;
                double vz = (random.nextDouble() - 0.5) * 0.006;
                DustParticleOptions dust = random.nextInt(3) == 0 ? SPECIMEN_ROSE_DUST : SPECIMEN_CYAN_DUST;
                level.addParticle(dust, x, y, z, vx, vy, vz);
            }
        }
        if (random.nextInt(bubbleChance) == 0) {
            double bx = pos.getX() + 0.40 + random.nextDouble() * 0.20;
            double by = pos.getY() + 0.62 + random.nextDouble() * 0.16;
            double bz = pos.getZ() + 0.40 + random.nextDouble() * 0.20;
            level.addParticle(ParticleTypes.BUBBLE_POP, bx, by, bz, 0.0, 0.015, 0.0);
        }
        if (intensity == BubbleIntensity.OVERDRIVE && random.nextInt(4) == 0) {
            double ex = pos.getX() + 0.42 + random.nextDouble() * 0.16;
            double ey = pos.getY() + 0.54 + random.nextDouble() * 0.28;
            double ez = pos.getZ() + 0.42 + random.nextDouble() * 0.16;
            level.addParticle(ParticleTypes.END_ROD, ex, ey, ez, 0.0, 0.022, 0.0);
        }
    }

    private static void emitHoloProjectorParticles(
            Level level,
            BlockPos pos,
            RandomSource random,
            BossHoloPreset preset
    ) {
        if (random.nextInt(2) == 0) {
            double angle = random.nextDouble() * (Math.PI * 2.0);
            double radius = 0.08 + random.nextDouble() * 0.16;
            double x = pos.getX() + 0.50 + Math.cos(angle) * radius;
            double y = pos.getY() + 0.44 + random.nextDouble() * 0.48;
            double z = pos.getZ() + 0.50 + Math.sin(angle) * radius;
            double vx = -Math.sin(angle) * 0.010;
            double vy = 0.018 + random.nextDouble() * 0.016;
            double vz = Math.cos(angle) * 0.010;
            DustParticleOptions dust = random.nextBoolean() ? preset.primaryDust() : preset.secondaryDust();
            level.addParticle(dust, x, y, z, vx, vy, vz);
        }
        if (random.nextInt(6) == 0) {
            double x = pos.getX() + 0.42 + random.nextDouble() * 0.16;
            double y = pos.getY() + 0.60 + random.nextDouble() * 0.28;
            double z = pos.getZ() + 0.42 + random.nextDouble() * 0.16;
            level.addParticle(ParticleTypes.END_ROD, x, y, z, 0.0, 0.014, 0.0);
        }
    }
}
