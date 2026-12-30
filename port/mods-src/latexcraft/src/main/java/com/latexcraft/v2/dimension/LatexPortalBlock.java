package com.latexcraft.v2.dimension;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.prison.ModPrisonBlocksV2;
import com.latexcraft.v2.prison.VulcanizedPortalFrameBlock;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.InsideBlockEffectApplier;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.Portal;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.border.WorldBorder;
import net.minecraft.world.level.portal.TeleportTransition;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Swirling glossy obsidian-cyan vortex membrane that links the Overworld and
 * {@code latexcraft:latex_dimension}.
 *
 * <p>Constructed inside a rectangular {@code vulcanized_portal_frame} (minimum {@code 4x5} outer
 * frame, up to {@code 23x23}) and ignited by right-clicking the inner frame with Flint &amp; Steel,
 * Fire Charge, {@code black_liquid_latex_bucket}, or {@code processed_latex_orb}.
 */
public class LatexPortalBlock extends Block implements Portal {

    public static final EnumProperty<Direction.Axis> AXIS = BlockStateProperties.HORIZONTAL_AXIS;

    protected static final VoxelShape X_AXIS_AABB = Block.box(0.0D, 0.0D, 6.0D, 16.0D, 16.0D, 10.0D);
    protected static final VoxelShape Z_AXIS_AABB = Block.box(6.0D, 0.0D, 0.0D, 10.0D, 16.0D, 16.0D);

    /** Horizontal search radius (blocks) to reuse an existing return portal on arrival. */
    private static final int PORTAL_SEARCH_RADIUS = 16;

    /** Glossy cyan vortex dust particle. */
    private static final DustParticleOptions CYAN_VORTEX_DUST = new DustParticleOptions(0x00E5FF, 0.95F);
    /** Deep glossy obsidian dust particle. */
    private static final DustParticleOptions OBSIDIAN_VORTEX_DUST = new DustParticleOptions(0x11131A, 1.05F);

    public LatexPortalBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any().setValue(AXIS, Direction.Axis.X));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(AXIS);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return state.getValue(AXIS) == Direction.Axis.Z ? Z_AXIS_AABB : X_AXIS_AABB;
    }

    @Override
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return switch (rotation) {
            case COUNTERCLOCKWISE_90, CLOCKWISE_90 -> switch (state.getValue(AXIS)) {
                case Z -> state.setValue(AXIS, Direction.Axis.X);
                case X -> state.setValue(AXIS, Direction.Axis.Z);
                default -> state;
            };
            default -> state;
        };
    }

    @Override
    protected ItemStack getCloneItemStack(LevelReader level, BlockPos pos, BlockState state, boolean includeData) {
        return ItemStack.EMPTY;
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
        Direction.Axis portalAxis = state.getValue(AXIS);
        Direction.Axis neighborAxis = direction.getAxis();
        boolean alongPortalPlane = neighborAxis == Direction.Axis.Y || neighborAxis == portalAxis;
        if (!alongPortalPlane) {
            return state;
        }
        if (neighborState.is(this) || isPortalFrame(neighborState)) {
            return state;
        }

        // Verify whether the enclosing frame is still intact along this portal's axis.
        PortalFrameMath.PortalAxis mathAxis = toMathAxis(portalAxis);
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        Optional<PortalFrameMath.DetectedFrame> intact = PortalFrameMath.detectFrame(
                pos.getX(),
                pos.getY(),
                pos.getZ(),
                mathAxis,
                (x, y, z) -> isPortalFrame(level.getBlockState(cursor.set(x, y, z))),
                (x, y, z) -> level.getBlockState(cursor.set(x, y, z)).is(this)
        );
        return intact.isPresent() ? state : Blocks.AIR.defaultBlockState();
    }

    @Override
    protected void entityInside(
            BlockState state,
            Level level,
            BlockPos pos,
            Entity entity,
            InsideBlockEffectApplier effectApplier,
            boolean isPrecise
    ) {
        if (entity.canUsePortal(false)) {
            entity.setAsInsidePortal(this, pos);
        }
    }

    @Override
    public int getPortalTransitionTime(ServerLevel level, Entity entity) {
        if (entity instanceof Player player) {
            return player.getAbilities().invulnerable ? 1 : 40;
        }
        return 10;
    }

    @Override
    public Portal.Transition getLocalTransition() {
        return Portal.Transition.CONFUSION;
    }

    @Override
    @Nullable
    public TeleportTransition getPortalDestination(ServerLevel sourceLevel, Entity entity, BlockPos portalPos) {
        BlockState state = sourceLevel.getBlockState(portalPos);
        Direction.Axis axis = state.hasProperty(AXIS) ? state.getValue(AXIS) : Direction.Axis.X;
        return createSafeTransition(sourceLevel, entity, portalPos, axis);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(90) == 0) {
            level.playLocalSound(
                    pos.getX() + 0.5D,
                    pos.getY() + 0.5D,
                    pos.getZ() + 0.5D,
                    ModSoundsV2.PORTAL_HUM.get(),
                    SoundSource.BLOCKS,
                    0.45F,
                    0.85F + random.nextFloat() * 0.30F,
                    false
            );
        }

        Direction.Axis axis = state.getValue(AXIS);
        for (int i = 0; i < 3; i++) {
            double px = pos.getX() + random.nextDouble();
            double py = pos.getY() + random.nextDouble();
            double pz = pos.getZ() + random.nextDouble();

            double vx = (random.nextDouble() - 0.5D) * 0.35D;
            double vy = (random.nextDouble() - 0.5D) * 0.35D;
            double vz = (random.nextDouble() - 0.5D) * 0.35D;

            int sign = random.nextBoolean() ? 1 : -1;
            if (axis == Direction.Axis.X) {
                pz = pos.getZ() + 0.5D + 0.22D * sign;
                vz = sign * (0.04D + random.nextDouble() * 0.08D);
            } else {
                px = pos.getX() + 0.5D + 0.22D * sign;
                vx = sign * (0.04D + random.nextDouble() * 0.08D);
            }

            if (i == 0) {
                level.addParticle(CYAN_VORTEX_DUST, px, py, pz, vx * 0.15D, vy * 0.15D, vz * 0.15D);
            } else if (i == 1) {
                level.addParticle(OBSIDIAN_VORTEX_DUST, px, py, pz, vx * 0.12D, vy * 0.12D, vz * 0.12D);
            } else {
                level.addParticle(ParticleTypes.PORTAL, px, py, pz, vx, vy, vz);
            }
        }
    }

    // -------------------------------------------------------------------------
    // Portal Ignition (wired to VulcanizedPortalFrameBlock)
    // -------------------------------------------------------------------------

    /**
     * Attempts to ignite a Latex Dimension portal from a clicked {@code vulcanized_portal_frame}
     * block. Checks the clicked face interior first, then directly above the clicked frame block.
     */
    public static boolean tryIgnitePortal(
            ServerLevel level,
            BlockPos framePos,
            Direction clickedFace,
            Player player,
            ItemStack stack
    ) {
        BlockPos primarySeed = framePos.relative(clickedFace);
        if (tryIgniteAt(level, primarySeed)) {
            return true;
        }
        if (clickedFace != Direction.UP) {
            return tryIgniteAt(level, framePos.above());
        }
        return false;
    }

    /**
     * Detects a valid {@code vulcanized_portal_frame} rectangle containing {@code interiorSeed}
     * and fills its interior with {@code latexcraft:latex_portal}.
     */
    public static boolean tryIgniteAt(ServerLevel level, BlockPos interiorSeed) {
        LatexPortalBlock portalBlock = ModDimensionV2.LATEX_PORTAL.get();
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        Optional<PortalFrameMath.DetectedFrame> detected = PortalFrameMath.detectAnyAxis(
                interiorSeed.getX(),
                interiorSeed.getY(),
                interiorSeed.getZ(),
                (x, y, z) -> isPortalFrame(level.getBlockState(cursor.set(x, y, z))),
                (x, y, z) -> {
                    BlockState s = level.getBlockState(cursor.set(x, y, z));
                    return s.isAir() || s.is(portalBlock);
                }
        );
        if (detected.isEmpty()) {
            return false;
        }

        PortalFrameMath.DetectedFrame frame = detected.get();
        BlockState portalState = portalBlock.defaultBlockState()
                .setValue(AXIS, toMcAxis(frame.axis()));
        int flags = Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE;
        for (PortalFrameMath.IntPos cell : frame.interiorCells()) {
            level.setBlock(new BlockPos(cell.x(), cell.y(), cell.z()), portalState, flags);
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // Safe Cross-Dimension Teleportation & Return Platform Builder
    // -------------------------------------------------------------------------

    /**
     * Builds a safe {@link TeleportTransition} toggling between the Overworld and
     * {@code latexcraft:latex_dimension}. Reuses a nearby existing return portal if present, or
     * constructs a solid {@code vulcanized_cobble} 5x5 landing platform with a matching
     * {@code vulcanized_portal_frame} return portal and cleared headroom.
     */
    @Nullable
    public static TeleportTransition createSafeTransition(
            ServerLevel sourceLevel,
            Entity entity,
            BlockPos originPos,
            Direction.Axis preferredAxis
    ) {
        ResourceKey<Level> targetKey = sourceLevel.dimension().equals(ModDimensionV2.LATEX_DIMENSION_KEY)
                ? Level.OVERWORLD
                : ModDimensionV2.LATEX_DIMENSION_KEY;
        ServerLevel targetLevel = sourceLevel.getServer().getLevel(targetKey);
        if (targetLevel == null) {
            return null;
        }

        WorldBorder border = targetLevel.getWorldBorder();
        int minBorderX = Mth.floor(border.getMinX()) + 16;
        int maxBorderX = Mth.floor(border.getMaxX()) - 16;
        int minBorderZ = Mth.floor(border.getMinZ()) + 16;
        int maxBorderZ = Mth.floor(border.getMaxZ()) - 16;
        int targetX = minBorderX <= maxBorderX
                ? Math.clamp(originPos.getX(), minBorderX, maxBorderX)
                : originPos.getX();
        int targetZ = minBorderZ <= maxBorderZ
                ? Math.clamp(originPos.getZ(), minBorderZ, maxBorderZ)
                : originPos.getZ();

        // 1. Try reusing an existing LatexPortalBlock within PORTAL_SEARCH_RADIUS.
        Optional<BlockPos> existingPortal = findExistingPortal(targetLevel, targetX, originPos.getY(), targetZ);
        if (existingPortal.isPresent()) {
            BlockPos found = existingPortal.get();
            BlockState foundState = targetLevel.getBlockState(found);
            Direction.Axis foundAxis = foundState.hasProperty(AXIS) ? foundState.getValue(AXIS) : preferredAxis;
            Vec3 arrival = ensureSafeArrivalBesidePortal(targetLevel, found, foundAxis);
            return new TeleportTransition(
                    targetLevel,
                    arrival,
                    Vec3.ZERO,
                    entity.getYRot(),
                    entity.getXRot(),
                    TeleportTransition.PLAY_PORTAL_SOUND.then(TeleportTransition.PLACE_PORTAL_TICKET)
            );
        }

        // 2. No nearby portal found: pick safe Y and build a solid cobble pad + return portal.
        int minY = targetLevel.getMinY();
        int maxY = targetLevel.getMaxY();
        BlockPos.MutableBlockPos landingCursor = new BlockPos.MutableBlockPos();
        int safeY = PortalFrameMath.calculateSafeLandingY(
                originPos.getY(),
                minY,
                maxY,
                y -> isSolidWalkableSupport(targetLevel, landingCursor, targetX, y - 1, targetZ),
                y -> isHeadroomClear(targetLevel, landingCursor, targetX, y, targetZ)
        );

        PortalFrameMath.PortalAxis mathAxis = toMathAxis(preferredAxis);
        PortalFrameMath.SafeLandingPlan plan = PortalFrameMath.computeLandingPlan(
                targetX,
                safeY,
                targetZ,
                mathAxis
        );
        buildLandingPlatformAndPortal(targetLevel, plan);

        return new TeleportTransition(
                targetLevel,
                new Vec3(plan.spawnX(), plan.spawnY(), plan.spawnZ()),
                Vec3.ZERO,
                entity.getYRot(),
                entity.getXRot(),
                TeleportTransition.PLAY_PORTAL_SOUND.then(TeleportTransition.PLACE_PORTAL_TICKET)
        );
    }

    private static Optional<BlockPos> findExistingPortal(ServerLevel level, int centerX, int preferredY, int centerZ) {
        LatexPortalBlock portalBlock = ModDimensionV2.LATEX_PORTAL.get();
        int minX = centerX - PORTAL_SEARCH_RADIUS;
        int maxX = centerX + PORTAL_SEARCH_RADIUS;
        int minZ = centerZ - PORTAL_SEARCH_RADIUS;
        int maxZ = centerZ + PORTAL_SEARCH_RADIUS;
        int minY = level.getMinY() + 1;
        int maxY = level.getMaxY() - 2;
        int minChunkX = minX >> 4;
        int maxChunkX = maxX >> 4;
        int minChunkZ = minZ >> 4;
        int maxChunkZ = maxZ >> 4;
        int levelMinY = level.getMinY();

        BlockPos best = null;
        double bestDistSq = Double.MAX_VALUE;
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();

        // Scan only already-loaded chunks and only 16x16x16 sections containing portal blocks.
        for (int chunkX = minChunkX; chunkX <= maxChunkX; chunkX++) {
            int chunkMinX = Math.max(minX, chunkX << 4);
            int chunkMaxX = Math.min(maxX, (chunkX << 4) + 15);
            for (int chunkZ = minChunkZ; chunkZ <= maxChunkZ; chunkZ++) {
                net.minecraft.world.level.chunk.LevelChunk chunk = level.getChunkSource().getChunkNow(chunkX, chunkZ);
                if (chunk == null) {
                    continue;
                }
                int chunkMinZ = Math.max(minZ, chunkZ << 4);
                int chunkMaxZ = Math.min(maxZ, (chunkZ << 4) + 15);
                net.minecraft.world.level.chunk.LevelChunkSection[] sections = chunk.getSections();
                for (int sIdx = 0; sIdx < sections.length; sIdx++) {
                    net.minecraft.world.level.chunk.LevelChunkSection section = sections[sIdx];
                    if (section == null || section.hasOnlyAir() || !section.maybeHas(s -> s.is(portalBlock))) {
                        continue;
                    }
                    int secBaseY = levelMinY + (sIdx << 4);
                    int secMinY = Math.max(minY, secBaseY);
                    int secMaxY = Math.min(maxY, secBaseY + 15);
                    for (int y = secMinY; y <= secMaxY; y++) {
                        int localY = y & 15;
                        for (int x = chunkMinX; x <= chunkMaxX; x++) {
                            int localX = x & 15;
                            int dx = x - centerX;
                            for (int z = chunkMinZ; z <= chunkMaxZ; z++) {
                                if (!section.getBlockState(localX, localY, z & 15).is(portalBlock)) {
                                    continue;
                                }
                                // Prefer bottom-most portal block in this column so player arrives at floor level.
                                cursor.set(x, y - 1, z);
                                if (chunk.getBlockState(cursor).is(portalBlock)) {
                                    continue;
                                }
                                int dz = z - centerZ;
                                int dy = y - preferredY;
                                double dSq = (double) dx * dx + (double) dz * dz + (double) dy * dy;
                                if (dSq < bestDistSq) {
                                    bestDistSq = dSq;
                                    best = new BlockPos(x, y, z);
                                }
                            }
                        }
                    }
                }
            }
        }
        return Optional.ofNullable(best);
    }

    private static Vec3 ensureSafeArrivalBesidePortal(ServerLevel level, BlockPos portalBase, Direction.Axis axis) {
        PortalFrameMath.PortalAxis mathAxis = toMathAxis(axis);
        BlockPos front = portalBase.offset(mathAxis.normalX(), 0, mathAxis.normalZ());
        BlockState cobble = resolveVulcanizedCobbleState();

        // Ensure solid floor beneath arrival spot so player never drops into void or liquid.
        BlockPos below = front.below();
        if (!isSolidWalkableSupport(level, below.getX(), below.getY(), below.getZ())) {
            level.setBlock(below, cobble, Block.UPDATE_ALL);
        }
        // Clear 2 blocks of headroom so player never suffocates.
        clearIfBreakable(level, front);
        clearIfBreakable(level, front.above());

        return new Vec3(front.getX() + 0.5D, front.getY(), front.getZ() + 0.5D);
    }

    private static void buildLandingPlatformAndPortal(ServerLevel level, PortalFrameMath.SafeLandingPlan plan) {
        BlockState cobble = resolveVulcanizedCobbleState();
        BlockState frameState = ModPrisonBlocksV2.VULCANIZED_PORTAL_FRAME.get().defaultBlockState();
        BlockState portalState = ModDimensionV2.LATEX_PORTAL.get().defaultBlockState()
                .setValue(AXIS, toMcAxis(plan.returnPortal().axis()));

        for (PortalFrameMath.IntPos p : plan.platformFloorCells()) {
            level.setBlock(new BlockPos(p.x(), p.y(), p.z()), cobble, Block.UPDATE_ALL);
        }
        for (PortalFrameMath.IntPos p : plan.clearAirCells()) {
            clearIfBreakable(level, new BlockPos(p.x(), p.y(), p.z()));
        }
        for (PortalFrameMath.IntPos p : plan.frameCells()) {
            level.setBlock(new BlockPos(p.x(), p.y(), p.z()), frameState, Block.UPDATE_ALL);
        }
        int portalFlags = Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE;
        for (PortalFrameMath.IntPos p : plan.portalInteriorCells()) {
            level.setBlock(new BlockPos(p.x(), p.y(), p.z()), portalState, portalFlags);
        }
    }

    private static void clearIfBreakable(ServerLevel level, BlockPos pos) {
        BlockState existing = level.getBlockState(pos);
        if (!existing.isAir() && existing.getDestroySpeed(level, pos) >= 0.0F) {
            level.setBlock(pos, Blocks.AIR.defaultBlockState(), Block.UPDATE_ALL);
        }
    }

    private static boolean isSolidWalkableSupport(ServerLevel level, BlockPos.MutableBlockPos cursor, int x, int y, int z) {
        cursor.set(x, y, z);
        BlockState state = level.getBlockState(cursor);
        return !state.isAir()
                && state.getFluidState().isEmpty()
                && !state.getCollisionShape(level, cursor).isEmpty();
    }

    private static boolean isSolidWalkableSupport(ServerLevel level, int x, int y, int z) {
        return isSolidWalkableSupport(level, new BlockPos.MutableBlockPos(), x, y, z);
    }

    private static boolean isHeadroomClear(ServerLevel level, BlockPos.MutableBlockPos cursor, int x, int y, int z) {
        for (int dy = 0; dy < 4; dy++) {
            cursor.set(x, y + dy, z);
            BlockState state = level.getBlockState(cursor);
            if (!state.isAir() && !state.getCollisionShape(level, cursor).isEmpty()) {
                return false;
            }
        }
        return true;
    }

    private static BlockState resolveVulcanizedCobbleState() {
        return ModDimensionV2.VULCANIZED_COBBLE.get().defaultBlockState();
    }

    private static boolean isPortalFrame(BlockState state) {
        return state.getBlock() instanceof VulcanizedPortalFrameBlock
                || state.is(ModPrisonBlocksV2.VULCANIZED_PORTAL_FRAME.get());
    }

    private static PortalFrameMath.PortalAxis toMathAxis(Direction.Axis axis) {
        return axis == Direction.Axis.Z ? PortalFrameMath.PortalAxis.Z : PortalFrameMath.PortalAxis.X;
    }

    private static Direction.Axis toMcAxis(PortalFrameMath.PortalAxis axis) {
        return axis == PortalFrameMath.PortalAxis.Z ? Direction.Axis.Z : Direction.Axis.X;
    }
}
