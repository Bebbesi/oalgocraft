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
import net.minecraft.world.entity.projectile.Projectile;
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
 * Waterloggable, non-occluding sculpted 3D ceremonial statue, heraldic banner, tentacle fountain,
 * and resonant crystal bell block for Wave v1.0.62 Track L ({@link ModInteractiveDecorV4}).
 *
 * <ul>
 *   <li>{@code velvet_banner_pillar}: Ceremonial obsidian-chrome pillar with plum-velvet banner
 *       and soft rose-violet ambient shimmer.</li>
 *   <li>{@code chrome_eagle_banner}: Sculpted brushed-chrome heraldic eagle standard with crisp
 *       cyan sheen particles.</li>
 *   <li>{@code abyssal_tentacle_fountain}: Obsidian fountain basin encircled by bioluminescent
 *       curling tentacles; emits gentle water/goo mist and splashes vibrantly on right-click.</li>
 *   <li>{@code crystal_resonance_bell}: Suspended rose-amethyst crystal bell that rings a
 *       pentatonic harmonic crystal chime with an expanding luminous resonance ring on right-click
 *       or projectile impact!</li>
 * </ul>
 */
public final class InteractiveStatueBannerBlock extends Block implements SimpleWaterloggedBlock {
    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;
    public static final IntegerProperty RESONANCE_STEP = IntegerProperty.create("note", 0, 4);

    /** Pentatonic harmonic chime pitches (5 resonant intervals) for {@code crystal_resonance_bell}. */
    public static final float[] PENTATONIC_PITCHES = {0.84F, 0.94F, 1.06F, 1.19F, 1.33F};

    // Pre-allocated static DustParticleOptions (zero per-tick GC allocations)
    private static final DustParticleOptions VELVET_ROSE_DUST = new DustParticleOptions(0xE858C8, 0.62F);
    private static final DustParticleOptions CHROME_CYAN_DUST = new DustParticleOptions(0x4CF2FF, 0.56F);
    private static final DustParticleOptions FOUNTAIN_VIOLET_DUST = new DustParticleOptions(0xB84EF4, 0.68F);
    private static final DustParticleOptions FOUNTAIN_CYAN_DUST = new DustParticleOptions(0x3AF0FF, 0.66F);
    private static final DustParticleOptions BELL_AMETHYST_DUST = new DustParticleOptions(0xE466F2, 0.78F);
    private static final DustParticleOptions BELL_GOLD_DUST = new DustParticleOptions(0xF6C452, 0.68F);

    public enum StatueKind {
        VELVET_BANNER_PILLAR,
        CHROME_EAGLE_BANNER,
        ABYSSAL_TENTACLE_FOUNTAIN,
        CRYSTAL_RESONANCE_BELL
    }

    private final StatueKind kind;
    private final VoxelShape shapeNorth;
    private final VoxelShape shapeEast;
    private final VoxelShape shapeSouth;
    private final VoxelShape shapeWest;

    public InteractiveStatueBannerBlock(
            Properties properties,
            StatueKind kind,
            List<BoxBounds> northBoxes
    ) {
        super(properties);
        this.kind = Objects.requireNonNull(kind, "kind must not be null");
        Objects.requireNonNull(northBoxes, "northBoxes must not be null");
        if (northBoxes.isEmpty()) {
            throw new IllegalArgumentException("northBoxes must contain at least one box");
        }
        this.shapeNorth = composeShape(northBoxes, Direction.NORTH);
        this.shapeEast = composeShape(northBoxes, Direction.EAST);
        this.shapeSouth = composeShape(northBoxes, Direction.SOUTH);
        this.shapeWest = composeShape(northBoxes, Direction.WEST);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false)
                .setValue(RESONANCE_STEP, 0));
    }

    public StatueKind getKind() {
        return kind;
    }

    public static int nextResonanceStep(int currentStep) {
        return Math.floorMod(currentStep + 1, PENTATONIC_PITCHES.length);
    }

    public static float resonancePitchForStep(int step) {
        return PENTATONIC_PITCHES[Math.floorMod(step, PENTATONIC_PITCHES.length)];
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
        builder.add(FACING, WATERLOGGED, RESONANCE_STEP);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(WATERLOGGED, fluid.isSourceOfType(Fluids.WATER))
                .setValue(RESONANCE_STEP, 0);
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
        return triggerInteraction(state, level, pos, player);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        return triggerInteraction(state, level, pos, player);
    }

    @Override
    protected void onProjectileHit(Level level, BlockState state, BlockHitResult hit, Projectile projectile) {
        super.onProjectileHit(level, state, hit, projectile);
        if (kind == StatueKind.CRYSTAL_RESONANCE_BELL && !level.isClientSide() && level instanceof ServerLevel sl) {
            ringCrystalBell(sl, hit.getBlockPos(), state, null);
        }
    }

    private InteractionResult triggerInteraction(
            BlockState state,
            Level level,
            BlockPos pos,
            @Nullable Player player
    ) {
        if (kind == StatueKind.CRYSTAL_RESONANCE_BELL) {
            if (level.isClientSide()) {
                return InteractionResult.SUCCESS;
            }
            if (level instanceof ServerLevel sl) {
                ringCrystalBell(sl, pos, state, player);
            }
            return InteractionResult.CONSUME;
        }
        if (kind == StatueKind.ABYSSAL_TENTACLE_FOUNTAIN) {
            if (level.isClientSide()) {
                return InteractionResult.SUCCESS;
            }
            if (level instanceof ServerLevel sl) {
                splashFountain(sl, pos);
            }
            return InteractionResult.CONSUME;
        }
        return InteractionResult.PASS;
    }

    private static void ringCrystalBell(
            ServerLevel level,
            BlockPos pos,
            BlockState state,
            @Nullable Player player
    ) {
        int step = state.getValue(RESONANCE_STEP);
        float pitch = resonancePitchForStep(step);
        int nextStep = nextResonanceStep(step);
        level.setBlock(pos, state.setValue(RESONANCE_STEP, nextStep), Block.UPDATE_CLIENTS);

        if (LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                level, pos, 2, LatexSoundThrottle.CHANNEL_DECOR_INTERACT, LatexSoundThrottle.DECOR_INTERACT_COOLDOWN_TICKS)) {
            level.playSound(null, pos, ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.BLOCKS, 0.58F, pitch);
            level.playSound(null, pos, ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.42F, pitch * 1.12F);
        }

        // Emit luminous 12-point radial crystal resonance wave (zero DustParticleOptions allocations)
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.58;
        double cz = pos.getZ() + 0.5;
        for (int i = 0; i < 12; i++) {
            double ang = (Math.PI * 2.0 * i) / 12.0;
            double rx = cx + Math.cos(ang) * 0.42;
            double rz = cz + Math.sin(ang) * 0.42;
            DustParticleOptions dust = (i & 1) == 0 ? BELL_AMETHYST_DUST : BELL_GOLD_DUST;
            level.sendParticles(dust, rx, cy, rz, 1, 0.04, 0.04, 0.04, 0.02);
        }
        level.sendParticles(ParticleTypes.NOTE, cx, cy + 0.34, cz, 1, 0.0, 0.0, 0.0, step / 5.0);
        level.sendParticles(ParticleTypes.END_ROD, cx, cy + 0.14, cz, 4, 0.22, 0.16, 0.22, 0.025);

        if (player != null) {
            player.sendOverlayMessage(Component.translatable("block.latexcraft.crystal_resonance_bell.rung"));
        }
    }

    private static void splashFountain(ServerLevel level, BlockPos pos) {
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.62;
        double cz = pos.getZ() + 0.5;
        if (LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                level, pos, 2, LatexSoundThrottle.CHANNEL_DECOR_INTERACT, LatexSoundThrottle.DECOR_INTERACT_COOLDOWN_TICKS)) {
            level.playSound(null, pos, ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get(), SoundSource.BLOCKS, 0.55F, 1.08F);
        }
        level.sendParticles(ParticleTypes.SPLASH, cx, cy, cz, 10, 0.26, 0.14, 0.26, 0.06);
        level.sendParticles(FOUNTAIN_CYAN_DUST, cx, cy + 0.16, cz, 6, 0.24, 0.18, 0.24, 0.02);
        level.sendParticles(FOUNTAIN_VIOLET_DUST, cx, cy + 0.12, cz, 5, 0.24, 0.16, 0.24, 0.02);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        switch (kind) {
            case VELVET_BANNER_PILLAR -> {
                if (random.nextInt(6) == 0) {
                    double x = pos.getX() + 0.32 + random.nextDouble() * 0.36;
                    double y = pos.getY() + 0.45 + random.nextDouble() * 0.45;
                    double z = pos.getZ() + 0.32 + random.nextDouble() * 0.36;
                    level.addParticle(VELVET_ROSE_DUST, x, y, z, 0.0, 0.012, 0.0);
                }
            }
            case CHROME_EAGLE_BANNER -> {
                if (random.nextInt(6) == 0) {
                    double x = pos.getX() + 0.26 + random.nextDouble() * 0.48;
                    double y = pos.getY() + 0.60 + random.nextDouble() * 0.32;
                    double z = pos.getZ() + 0.26 + random.nextDouble() * 0.48;
                    level.addParticle(CHROME_CYAN_DUST, x, y, z, 0.0, 0.012, 0.0);
                }
            }
            case ABYSSAL_TENTACLE_FOUNTAIN -> {
                if (random.nextInt(3) == 0) {
                    double x = pos.getX() + 0.34 + random.nextDouble() * 0.32;
                    double y = pos.getY() + 0.56 + random.nextDouble() * 0.24;
                    double z = pos.getZ() + 0.34 + random.nextDouble() * 0.32;
                    DustParticleOptions dust = random.nextBoolean() ? FOUNTAIN_CYAN_DUST : FOUNTAIN_VIOLET_DUST;
                    level.addParticle(dust, x, y, z, 0.0, 0.022, 0.0);
                }
                if (random.nextInt(5) == 0) {
                    double x = pos.getX() + 0.40 + random.nextDouble() * 0.20;
                    double y = pos.getY() + 0.64 + random.nextDouble() * 0.14;
                    double z = pos.getZ() + 0.40 + random.nextDouble() * 0.20;
                    level.addParticle(ParticleTypes.BUBBLE_POP, x, y, z, 0.0, 0.018, 0.0);
                }
            }
            case CRYSTAL_RESONANCE_BELL -> {
                if (random.nextInt(5) == 0) {
                    double x = pos.getX() + 0.34 + random.nextDouble() * 0.32;
                    double y = pos.getY() + 0.40 + random.nextDouble() * 0.36;
                    double z = pos.getZ() + 0.34 + random.nextDouble() * 0.32;
                    DustParticleOptions dust = random.nextInt(3) == 0 ? BELL_GOLD_DUST : BELL_AMETHYST_DUST;
                    level.addParticle(dust, x, y, z, 0.0, 0.012, 0.0);
                }
            }
        }
    }
}
