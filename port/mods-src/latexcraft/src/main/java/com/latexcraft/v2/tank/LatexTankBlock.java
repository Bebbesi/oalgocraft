package com.latexcraft.v2.tank;

import com.latexcraft.ModIds;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.LatexV2Contracts.TankLiquidType;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.util.StringRepresentable;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.InsideBlockEffectApplier;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemUtils;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.block.BaseEntityBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.HorizontalDirectionalBlock;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.RenderShape;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.transfer.fluid.FluidUtil;
import org.jspecify.annotations.Nullable;

/**
 * True multi-block cylindrical glass liquid latex storage tank block:
 * <ul>
 *   <li>{@code latex_tank_small}: {@code 1x1x2} ({@code 16,000 mB})</li>
 *   <li>{@code latex_tank_medium}: {@code 2x2x2} ({@code 64,000 mB})</li>
 *   <li>{@code latex_tank_large}: {@code 2x2x3} ({@code 128,000 mB})</li>
 *   <li>{@code latex_tank_giant}: {@code 3x3x4} ({@code 512,000 mB})</li>
 * </ul>
 *
 * <p>Auto-places its full {@code W x H x W} structure when space is unobstructed, cleanly tears
 * down the entire multiblock when any block is broken (dropping exactly 1 item in Survival and 0 in
 * Creative), provides hollow open-top collision across the full interior so players can climb the
 * exterior ladder and dive right into the glossy latex vat, and returns {@link Shapes#empty()} for
 * {@link #getOcclusionShape} to prevent any neighboring face culling.
 */
public final class LatexTankBlock extends BaseEntityBlock {
    public static final EnumProperty<Direction> FACING = HorizontalDirectionalBlock.FACING;
    public static final EnumProperty<TankPart> PART = EnumProperty.create("part", TankPart.class);
    public static final EnumProperty<TankLiquidProperty> LIQUID = EnumProperty.create("liquid", TankLiquidProperty.class);
    public static final BooleanProperty CONTROLLER = BooleanProperty.create("controller");

    private static final ThreadLocal<Boolean> TEARING_DOWN = ThreadLocal.withInitial(() -> Boolean.FALSE);

    private static final Identifier BLACK_BUCKET_ID = ModIdsV2.id(ModIdsV2.BLACK_LIQUID_LATEX_BUCKET);
    private static final Identifier WHITE_BUCKET_ID = ModIdsV2.id(ModIdsV2.WHITE_LIQUID_LATEX_BUCKET);
    private static final Identifier GOO_BUCKET_ID = ModIdsV2.id(ModIdsV2.LIQUID_GOO_BUCKET);
    private static final Identifier V1_LATEX_BUCKET_ID = ModIds.id(ModIds.LIQUID_LATEX_BUCKET);
    private static final Identifier RAW_LATEX_BOTTLE_ID = ModIds.id(ModIds.RAW_LATEX_BOTTLE);
    private static final Identifier EFFECT_GOO_BLACK_ID = ModIdsV2.id(ModIdsV2.GOO_COATED_BLACK);
    private static final Identifier EFFECT_GOO_WHITE_ID = ModIdsV2.id(ModIdsV2.GOO_COATED_WHITE);

    // 1x1x2 Small hollow shell (11x11 px open interior fits player 0.6x0.6 hitbox cleanly)
    private static final VoxelShape SMALL_FLOOR = Block.box(1.0, 0.0, 1.0, 15.0, 2.0, 15.0);
    private static final VoxelShape SMALL_WALL_NORTH = Block.box(1.0, 0.0, 1.0, 15.0, 16.0, 2.5);
    private static final VoxelShape SMALL_WALL_SOUTH = Block.box(1.0, 0.0, 13.5, 15.0, 16.0, 15.0);
    private static final VoxelShape SMALL_WALL_WEST = Block.box(1.0, 0.0, 2.5, 2.5, 16.0, 13.5);
    private static final VoxelShape SMALL_WALL_EAST = Block.box(13.5, 0.0, 2.5, 15.0, 16.0, 13.5);
    private static final VoxelShape SMALL_OUTLINE = Block.box(1.0, 0.0, 1.0, 15.0, 16.0, 15.0);
    private static final VoxelShape SMALL_COLLISION_WALLS_ONLY =
            Shapes.or(SMALL_WALL_NORTH, SMALL_WALL_SOUTH, SMALL_WALL_WEST, SMALL_WALL_EAST);
    private static final VoxelShape SMALL_COLLISION_WITH_FLOOR =
            Shapes.or(SMALL_FLOOR, SMALL_COLLISION_WALLS_ONLY);

    // Multi-block 2x2 / 3x3 perimeter shell pieces (thin 1.5 px outer rim, 100% open interior)
    private static final VoxelShape MULTI_FLOOR = Block.box(0.0, 0.0, 0.0, 16.0, 2.0, 16.0);
    private static final VoxelShape MULTI_WALL_NORTH = Block.box(0.0, 0.0, 0.5, 16.0, 16.0, 2.0);
    private static final VoxelShape MULTI_WALL_SOUTH = Block.box(0.0, 0.0, 14.0, 16.0, 16.0, 15.5);
    private static final VoxelShape MULTI_WALL_WEST = Block.box(0.5, 0.0, 0.0, 2.0, 16.0, 16.0);
    private static final VoxelShape MULTI_WALL_EAST = Block.box(14.0, 0.0, 0.0, 15.5, 16.0, 16.0);

    private static final int COLLISION_BIT_FLOOR = 1;
    private static final int COLLISION_BIT_NORTH = 1 << 1;
    private static final int COLLISION_BIT_SOUTH = 1 << 2;
    private static final int COLLISION_BIT_WEST = 1 << 3;
    private static final int COLLISION_BIT_EAST = 1 << 4;
    /** Pre-baked 32-entry multi-block collision table (zero {@code Shapes.or} allocations on hot physics ticks). */
    private static final VoxelShape[] MULTI_COLLISION_SHAPES = buildMultiCollisionShapes();

    private static final ThreadLocal<BlockPos.MutableBlockPos> COLLISION_SCAN_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    /** Lazy holder for pre-allocated bubble &amp; splash dust options (zero per-tick/splash heap allocations). */
    private static final class TankParticles {
        static final DustParticleOptions BUBBLE_BLACK =
                new DustParticleOptions(TankLiquidType.BLACK_LATEX.rgbColor(), 1.15F);
        static final DustParticleOptions BUBBLE_WHITE =
                new DustParticleOptions(TankLiquidType.WHITE_LATEX.rgbColor(), 1.15F);
        static final DustParticleOptions BUBBLE_GOO =
                new DustParticleOptions(TankLiquidType.GOO.rgbColor(), 1.15F);

        static final DustParticleOptions SPLASH_BLACK =
                new DustParticleOptions(TankLiquidType.BLACK_LATEX.rgbColor(), 1.35F);
        static final DustParticleOptions SPLASH_WHITE =
                new DustParticleOptions(TankLiquidType.WHITE_LATEX.rgbColor(), 1.35F);
        static final DustParticleOptions SPLASH_GOO =
                new DustParticleOptions(TankLiquidType.GOO.rgbColor(), 1.35F);

        static DustParticleOptions bubbleFor(TankLiquidType liquid) {
            return switch (liquid) {
                case WHITE_LATEX -> BUBBLE_WHITE;
                case GOO -> BUBBLE_GOO;
                case BLACK_LATEX, EMPTY -> BUBBLE_BLACK;
            };
        }

        static DustParticleOptions splashFor(TankLiquidType liquid) {
            return switch (liquid) {
                case WHITE_LATEX -> SPLASH_WHITE;
                case GOO -> SPLASH_GOO;
                case BLACK_LATEX, EMPTY -> SPLASH_BLACK;
            };
        }
    }

    private static VoxelShape[] buildMultiCollisionShapes() {
        VoxelShape[] table = new VoxelShape[32];
        for (int mask = 0; mask < table.length; mask++) {
            VoxelShape shape = (mask & COLLISION_BIT_FLOOR) != 0 ? MULTI_FLOOR : Shapes.empty();
            if ((mask & COLLISION_BIT_NORTH) != 0) {
                shape = Shapes.or(shape, MULTI_WALL_NORTH);
            }
            if ((mask & COLLISION_BIT_SOUTH) != 0) {
                shape = Shapes.or(shape, MULTI_WALL_SOUTH);
            }
            if ((mask & COLLISION_BIT_WEST) != 0) {
                shape = Shapes.or(shape, MULTI_WALL_WEST);
            }
            if ((mask & COLLISION_BIT_EAST) != 0) {
                shape = Shapes.or(shape, MULTI_WALL_EAST);
            }
            table[mask] = shape;
        }
        return table;
    }

    /** Packs multi-block collision flags into an O(1) lookup bitmask in {@code [0..31]}. */
    public static int computeMultiCollisionMask(
            boolean hasFloor,
            boolean wallNorth,
            boolean wallSouth,
            boolean wallWest,
            boolean wallEast
    ) {
        int mask = hasFloor ? COLLISION_BIT_FLOOR : 0;
        if (wallNorth) {
            mask |= COLLISION_BIT_NORTH;
        }
        if (wallSouth) {
            mask |= COLLISION_BIT_SOUTH;
        }
        if (wallWest) {
            mask |= COLLISION_BIT_WEST;
        }
        if (wallEast) {
            mask |= COLLISION_BIT_EAST;
        }
        return mask;
    }

    private static final Vec3 VISCOUS_STUCK_MULTIPLIER = new Vec3(
            LatexTankTier.VISCOUS_HORIZONTAL_DAMPING,
            LatexTankTier.VISCOUS_VERTICAL_DAMPING,
            LatexTankTier.VISCOUS_HORIZONTAL_DAMPING
    );

    private final LatexTankTier tier;

    public LatexTankBlock(LatexTankTier tier, BlockBehaviour.Properties properties) {
        super(properties);
        this.tier = tier;
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(PART, TankPart.SINGLE)
                .setValue(LIQUID, TankLiquidProperty.EMPTY)
                .setValue(CONTROLLER, true));
    }

    public LatexTankTier getTier() {
        return tier;
    }

    @Override
    protected RenderShape getRenderShape(BlockState state) {
        // Particle-only empty block model so break/step particles work while BER renders the seamless 3D cylinder.
        return RenderShape.MODEL;
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, PART, LIQUID, CONTROLLER);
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
    protected boolean propagatesSkylightDown(BlockState state) {
        return true;
    }

    @Override
    protected float getShadeBrightness(BlockState state, BlockGetter level, BlockPos pos) {
        return 1.0F;
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos clickedPos = context.getClickedPos();
        Direction playerDir = context.getHorizontalDirection();
        Direction tankFacing = playerDir.getOpposite();

        int w = tier.widthBlocks();
        int h = tier.heightBlocks();
        int[] originOff = tier.computeOriginOffset(playerDir.getStepX(), playerDir.getStepZ());
        BlockPos origin = clickedPos.offset(originOff[0], 0, originOff[1]);

        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int dy = 0; dy < h; dy++) {
            for (int dx = 0; dx < w; dx++) {
                for (int dz = 0; dz < w; dz++) {
                    cursor.set(origin.getX() + dx, origin.getY() + dy, origin.getZ() + dz);
                    if (level.isOutsideBuildHeight(cursor) || !level.getWorldBorder().isWithinBounds(cursor)) {
                        notifyPlacementObstructed(context, w, h);
                        return null;
                    }
                    if (!cursor.equals(clickedPos) && !level.getBlockState(cursor).canBeReplaced(context)) {
                        notifyPlacementObstructed(context, w, h);
                        return null;
                    }
                }
            }
        }

        int clickedLocalX = clickedPos.getX() - origin.getX();
        int clickedLocalZ = clickedPos.getZ() - origin.getZ();
        boolean isOrigin = (clickedLocalX == 0 && clickedLocalZ == 0);
        return this.defaultBlockState()
                .setValue(FACING, tankFacing)
                .setValue(PART, TankPart.BOTTOM)
                .setValue(LIQUID, TankLiquidProperty.EMPTY)
                .setValue(CONTROLLER, isOrigin);
    }

    private static void notifyPlacementObstructed(BlockPlaceContext context, int w, int h) {
        Player player = context.getPlayer();
        if (player != null && !context.getLevel().isClientSide()) {
            player.sendOverlayMessage(Component.literal(
                    "Not enough clear space for " + w + "x" + h + "x" + w + " Latex Tank!"
            ));
        }
    }

    @Override
    public void setPlacedBy(
            Level level,
            BlockPos clickedPos,
            BlockState placedState,
            @Nullable LivingEntity placer,
            ItemStack stack
    ) {
        super.setPlacedBy(level, clickedPos, placedState, placer, stack);
        if (level.isClientSide()) {
            return;
        }
        Direction tankFacing = placedState.getValue(FACING);
        Direction playerDir = tankFacing.getOpposite();
        int w = tier.widthBlocks();
        int h = tier.heightBlocks();
        int[] originOff = tier.computeOriginOffset(playerDir.getStepX(), playerDir.getStepZ());
        BlockPos origin = clickedPos.offset(originOff[0], 0, originOff[1]);

        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int dy = 0; dy < h; dy++) {
            TankPart part = computePartForY(dy, h);
            for (int dx = 0; dx < w; dx++) {
                for (int dz = 0; dz < w; dz++) {
                    cursor.set(origin.getX() + dx, origin.getY() + dy, origin.getZ() + dz);
                    boolean isMaster = (dx == 0 && dy == 0 && dz == 0);
                    BlockState partState = this.defaultBlockState()
                            .setValue(FACING, tankFacing)
                            .setValue(PART, part)
                            .setValue(LIQUID, TankLiquidProperty.EMPTY)
                            .setValue(CONTROLLER, isMaster);
                    if (!cursor.equals(clickedPos) || !level.getBlockState(cursor).equals(partState)) {
                        level.setBlock(cursor, partState, Block.UPDATE_ALL | Block.UPDATE_KNOWN_SHAPE);
                    }
                    if (level.getBlockEntity(cursor) instanceof LatexTankBlockEntity tankBe) {
                        tankBe.configureMultiblockPart(origin, dx, dy, dz);
                    }
                }
            }
        }
        level.updateNeighborsAt(origin, this);
    }

    private static TankPart computePartForY(int dy, int height) {
        if (height <= 1) {
            return TankPart.SINGLE;
        }
        if (dy <= 0) {
            return TankPart.BOTTOM;
        }
        if (dy >= height - 1) {
            return TankPart.TOP;
        }
        return TankPart.MIDDLE;
    }

    @Override
    public BlockState playerWillDestroy(Level level, BlockPos pos, BlockState state, Player player) {
        if (level instanceof ServerLevel serverLevel
                && serverLevel.getBlockEntity(pos) instanceof LatexTankBlockEntity tankBe
                && tankBe.isAssembled()) {
            dismantleMultiblockFromPart(serverLevel, pos, tankBe.getMasterPos(), tier, this);
        }
        return super.playerWillDestroy(level, pos, state, player);
    }

    /**
     * Cleanly removes all sibling blocks of an assembled {@code W x H x W} multiblock tank except
     * {@code brokenPos}, using {@link Block#UPDATE_SUPPRESS_DROPS} so breaking any block yields
     * exactly 1 drop in Survival and 0 drops in Creative (and 0 orphan blocks on explosions).
     */
    static void dismantleMultiblockFromPart(
            Level level,
            BlockPos brokenPos,
            BlockPos origin,
            LatexTankTier tier,
            Block expectedBlock
    ) {
        if (level.isClientSide() || TEARING_DOWN.get()) {
            return;
        }
        TEARING_DOWN.set(Boolean.TRUE);
        try {
            int w = tier.widthBlocks();
            int h = tier.heightBlocks();
            BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
            for (int dy = 0; dy < h; dy++) {
                for (int dx = 0; dx < w; dx++) {
                    for (int dz = 0; dz < w; dz++) {
                        cursor.set(origin.getX() + dx, origin.getY() + dy, origin.getZ() + dz);
                        if (cursor.equals(brokenPos) || !level.isLoaded(cursor)) {
                            continue;
                        }
                        BlockState cur = level.getBlockState(cursor);
                        if (cur.is(expectedBlock)) {
                            level.setBlock(
                                    cursor,
                                    Blocks.AIR.defaultBlockState(),
                                    Block.UPDATE_ALL | Block.UPDATE_SUPPRESS_DROPS
                            );
                            level.invalidateCapabilities(cursor);
                            level.updateNeighbourForOutputSignal(cursor, expectedBlock);
                        }
                    }
                }
            }
        } finally {
            TEARING_DOWN.set(Boolean.FALSE);
        }
    }

    @Override
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return state.setValue(FACING, rotation.rotate(state.getValue(FACING)));
    }

    @Override
    protected BlockState mirror(BlockState state, Mirror mirror) {
        return this.rotate(state, mirror.getRotation(state.getValue(FACING)));
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        if (tier.widthBlocks() <= 1) {
            return SMALL_OUTLINE;
        }
        if (level.getBlockEntity(pos) instanceof LatexTankBlockEntity tank && tank.isAssembled()) {
            if (tier.isInteriorColumn(tank.getLocalX(), tank.getLocalZ()) && tank.getLocalY() > 0) {
                return state.getValue(LIQUID) != TankLiquidProperty.EMPTY ? Shapes.block() : Shapes.empty();
            }
        }
        return Shapes.block();
    }

    @Override
    protected VoxelShape getCollisionShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        int w = tier.widthBlocks();
        if (w <= 1) {
            TankPart part = state.getValue(PART);
            return (part == TankPart.SINGLE || part == TankPart.BOTTOM)
                    ? SMALL_COLLISION_WITH_FLOOR
                    : SMALL_COLLISION_WALLS_ONLY;
        }

        if (level.getBlockEntity(pos) instanceof LatexTankBlockEntity tank && tank.isAssembled()) {
            int lx = tank.getLocalX();
            int ly = tank.getLocalY();
            int lz = tank.getLocalZ();
            int mask = computeMultiCollisionMask(ly == 0, lz == 0, lz == w - 1, lx == 0, lx == w - 1);
            return MULTI_COLLISION_SHAPES[mask];
        }

        // Fallback for legacy un-assembled structure blocks: merge horizontal same-tier neighbors (zero alloc)
        TankPart part = state.getValue(PART);
        int bx = pos.getX();
        int by = pos.getY();
        int bz = pos.getZ();
        BlockPos.MutableBlockPos cursor = COLLISION_SCAN_CURSOR.get();
        boolean wallNorth = !level.getBlockState(cursor.set(bx, by, bz - 1)).is(this);
        boolean wallSouth = !level.getBlockState(cursor.set(bx, by, bz + 1)).is(this);
        boolean wallWest = !level.getBlockState(cursor.set(bx - 1, by, bz)).is(this);
        boolean wallEast = !level.getBlockState(cursor.set(bx + 1, by, bz)).is(this);
        int mask = computeMultiCollisionMask(
                part == TankPart.SINGLE || part == TankPart.BOTTOM,
                wallNorth, wallSouth, wallWest, wallEast
        );
        return MULTI_COLLISION_SHAPES[mask];
    }

    @Override
    public boolean isLadder(BlockState state, LevelReader level, BlockPos pos, LivingEntity entity) {
        if (!tier.hasAccessLadder()) {
            return false;
        }
        if (level.getBlockEntity(pos) instanceof LatexTankBlockEntity tank && tank.isAssembled()) {
            Direction facing = state.getValue(FACING);
            return tier.isFrontLadderColumn(tank.getLocalX(), tank.getLocalZ(), facing.getStepX(), facing.getStepZ());
        }
        return false;
    }

    @Override
    public @Nullable BlockEntity newBlockEntity(BlockPos pos, BlockState state) {
        return new LatexTankBlockEntity(pos, state);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (level.getBlockEntity(pos) instanceof LatexTankBlockEntity tank) {
            sendTankStatusOverlay(player, tank.getController());
            return InteractionResult.CONSUME;
        }
        return InteractionResult.PASS;
    }

    private void sendTankStatusOverlay(Player player, LatexTankBlockEntity controller) {
        TankLiquidType liquid = controller.getLiquidType();
        int amount = controller.getFillAmount();
        int cap = controller.getCapacity();
        String liquidLabel = switch (liquid) {
            case BLACK_LATEX -> "Black Liquid Latex";
            case WHITE_LATEX -> "White Liquid Latex";
            case GOO -> "Liquid Goo";
            case EMPTY -> "Empty";
        };
        player.sendOverlayMessage(Component.literal(
                tier.widthBlocks() + "x" + tier.heightBlocks() + "x" + tier.widthBlocks()
                        + " Tank: " + liquidLabel + " (" + amount + " / " + cap + " mB)"
        ));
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
        if (!(level.getBlockEntity(pos) instanceof LatexTankBlockEntity tank)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }
        LatexTankBlockEntity controller = tank.getController();

        // 1. Pour filled bucket into tank (works on ANY block of the WxHxW multiblock)
        TankLiquidType bucketLiquid = resolveBucketLiquid(stack);
        if (bucketLiquid != TankLiquidType.EMPTY) {
            if (!controller.getTier().canAcceptBucketMultiblock(
                    controller.getLiquidType(), controller.getFillAmount(), bucketLiquid)) {
                if (!level.isClientSide()) {
                    sendTankStatusOverlay(player, controller);
                }
                return InteractionResult.CONSUME;
            }
            if (!level.isClientSide()) {
                int inserted = controller.fillLiquid(bucketLiquid, LatexV2Contracts.BUCKET_VOLUME_MB);
                if (inserted >= LatexV2Contracts.BUCKET_VOLUME_MB) {
                    if (!player.getAbilities().instabuild) {
                        player.setItemInHand(hand, ItemUtils.createFilledResult(stack, player, new ItemStack(Items.BUCKET)));
                    }
                    playSplashSound(level, pos, bucketLiquid, 0.85F);
                    spawnSplashParticles(level, controller, bucketLiquid, 14);
                }
            }
            return InteractionResult.SUCCESS;
        }

        // 2. Scoop 1,000 mB out with an empty bucket (works on ANY block of the WxHxW multiblock)
        if (stack.is(Items.BUCKET)) {
            TankLiquidType stored = controller.getLiquidType();
            if (!controller.getTier().canFillEmptyBucketMultiblock(stored, controller.getFillAmount())) {
                if (!level.isClientSide()) {
                    sendTankStatusOverlay(player, controller);
                }
                return InteractionResult.CONSUME;
            }
            Item filledBucketItem = resolveBucketItemForLiquid(stored);
            if (filledBucketItem == null) {
                return InteractionResult.PASS;
            }
            if (!level.isClientSide()) {
                int drained = controller.drainLiquid(LatexV2Contracts.BUCKET_VOLUME_MB);
                if (drained >= LatexV2Contracts.BUCKET_VOLUME_MB) {
                    if (!player.getAbilities().instabuild) {
                        player.setItemInHand(hand, ItemUtils.createFilledResult(stack, player, new ItemStack(filledBucketItem)));
                    }
                    playSplashSound(level, pos, stored, 0.75F);
                    spawnSplashParticles(level, controller, stored, 10);
                }
            }
            return InteractionResult.SUCCESS;
        }

        // 3. Pour 250 mB raw_latex_bottle into tank (works on ANY block of the WxHxW multiblock)
        TankLiquidType bottleLiquid = resolveBottleLiquid(stack);
        if (bottleLiquid != TankLiquidType.EMPTY) {
            if (!controller.getTier().canAcceptBottleMultiblock(
                    controller.getLiquidType(), controller.getFillAmount(), bottleLiquid)) {
                if (!level.isClientSide()) {
                    sendTankStatusOverlay(player, controller);
                }
                return InteractionResult.CONSUME;
            }
            if (!level.isClientSide()) {
                int inserted = controller.fillLiquid(bottleLiquid, LatexTankTier.BOTTLE_VOLUME_MB);
                if (inserted >= LatexTankTier.BOTTLE_VOLUME_MB) {
                    if (!player.getAbilities().instabuild) {
                        player.setItemInHand(hand, ItemUtils.createFilledResult(stack, player, new ItemStack(Items.GLASS_BOTTLE)));
                    }
                    playBottleSplashSound(level, pos, bottleLiquid, true);
                    spawnSplashParticles(level, controller, bottleLiquid, 6);
                }
            }
            return InteractionResult.SUCCESS;
        }

        // 4. Scoop 250 mB out with an empty glass bottle (raw_latex_bottle for BLACK_LATEX)
        if (stack.is(Items.GLASS_BOTTLE)) {
            TankLiquidType stored = controller.getLiquidType();
            if (!controller.getTier().canFillEmptyBottleMultiblock(stored, controller.getFillAmount())) {
                if (!level.isClientSide()) {
                    sendTankStatusOverlay(player, controller);
                }
                return InteractionResult.CONSUME;
            }
            Item filledBottleItem = resolveBottleItemForLiquid(stored);
            if (filledBottleItem == null) {
                return InteractionResult.PASS;
            }
            if (!level.isClientSide()) {
                int drained = controller.drainLiquid(LatexTankTier.BOTTLE_VOLUME_MB);
                if (drained >= LatexTankTier.BOTTLE_VOLUME_MB) {
                    if (!player.getAbilities().instabuild) {
                        player.setItemInHand(hand, ItemUtils.createFilledResult(stack, player, new ItemStack(filledBottleItem)));
                    }
                    playBottleSplashSound(level, pos, stored, false);
                    spawnSplashParticles(level, controller, stored, 5);
                }
            }
            return InteractionResult.SUCCESS;
        }

        // 5. Generic NeoForge Transfer API fluid containers (modded tanks, canisters, #c:latex buckets)
        int beforeMb = controller.getFillAmount();
        TankLiquidType beforeLiquid = controller.getLiquidType();
        if (FluidUtil.interactWithFluidHandler(player, hand, level, pos, hitResult.getDirection(), null)) {
            if (!level.isClientSide() && controller.getFillAmount() != beforeMb) {
                TankLiquidType active = controller.getLiquidType().isFilled() ? controller.getLiquidType() : beforeLiquid;
                if (active.isFilled()) {
                    playSplashSound(level, pos, active, 0.75F);
                    spawnSplashParticles(level, controller, active, 10);
                }
            }
            return InteractionResult.SUCCESS;
        }

        return InteractionResult.TRY_WITH_EMPTY_HAND;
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
        if (!(level.getBlockEntity(pos) instanceof LatexTankBlockEntity tank)) {
            return;
        }
        LatexTankBlockEntity controller = tank.getController();
        TankLiquidType liquid = controller.getLiquidType();
        int storedMb = controller.getFillAmount();
        if (!liquid.isFilled() || storedMb <= 0) {
            return;
        }

        BlockPos origin = controller.getBlockPos();
        double relX = entity.getX() - origin.getX();
        double relY = entity.getY() - origin.getY();
        double relZ = entity.getZ() - origin.getZ();

        // Only engage viscous buoyancy when the entity has actually entered the liquid volume!
        boolean inLiquid = tank.isAssembled()
                ? tier.isInsideMultiblockLiquid(relX, relY, relZ, storedMb)
                : tier.isInsideLiquidColumn(entity.getX() - pos.getX(), entity.getY() - pos.getY(), entity.getZ() - pos.getZ(), storedMb);
        if (!inLiquid) {
            return;
        }

        // Detect diving / falling plunge BEFORE resetting fall distance!
        Vec3 vel = entity.getDeltaMovement();
        boolean isDivePlunge = vel.y < -0.16 || entity.fallDistance > 0.75F;

        // Viscous immersion physics: cushion fall, apply thick drag + gentle buoyancy
        entity.resetFallDistance();
        entity.makeStuckInBlock(state, VISCOUS_STUCK_MULTIPLIER);
        double nextY = LatexTankTier.applyViscousBuoyancyY(vel.y, true);
        entity.setDeltaMovement(
                vel.x * LatexTankTier.VISCOUS_HORIZONTAL_DAMPING,
                nextY,
                vel.z * LatexTankTier.VISCOUS_HORIZONTAL_DAMPING
        );

        if (!level.isClientSide()) {
            if (entity instanceof LivingEntity living) {
                applyTankCoatingEffect(living, liquid);
                MobEffectInstance slow = living.getEffect(MobEffects.SLOWNESS);
                if (slow == null || slow.getDuration() < 20) {
                    living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 40, 1, false, true, true));
                }
            }
            long now = level.getGameTime();
            if (isDivePlunge && controller.tryConsumeDiveSplashCooldown(now, 20)) {
                playDiveSplashSound(level, pos, 1.0F);
                spawnSplashParticles(level, controller, liquid, 24);
            } else if (controller.tryConsumeSplashCooldown(now, 18)) {
                playSplashSound(level, pos, liquid, 0.90F);
                spawnSplashParticles(level, controller, liquid, 16);
            }
        }
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (!state.getValue(CONTROLLER)) {
            return;
        }
        if (!(level.getBlockEntity(pos) instanceof LatexTankBlockEntity tank) || !tank.isController()) {
            return;
        }
        TankLiquidType liquid = tank.getDirectLiquidType();
        int storedMb = tank.getDirectFillAmount();
        if (!liquid.isFilled() || storedMb <= 0) {
            return;
        }

        boolean assembled = tank.isAssembled();
        double cx = pos.getX() + (assembled ? tier.multiblockCenterXZ() : 0.5);
        double cz = pos.getZ() + (assembled ? tier.multiblockCenterXZ() : 0.5);
        double innerR = assembled ? tier.multiblockInnerRadiusBlocks() * 0.78 : 0.25;
        double minY = pos.getY() + LatexTankTier.MULTIBLOCK_BASE_FLOOR_Y + 0.08;
        double surfaceY = pos.getY() + (assembled
                ? tier.multiblockLiquidSurfaceY(storedMb)
                : tier.liquidSurfaceY(storedMb));
        if (surfaceY <= minY + 0.04) {
            return;
        }

        // 1. Rising viscous latex bubbles inside the hollow cylindrical liquid column
        DustParticleOptions bubbleDrop = TankParticles.bubbleFor(liquid);
        int count = tier.bubbleBurstCount();
        for (int i = 0; i < count; i++) {
            double theta = random.nextDouble() * Math.PI * 2.0;
            double r = innerR * Math.sqrt(random.nextDouble());
            double px = cx + Math.cos(theta) * r;
            double pz = cz + Math.sin(theta) * r;
            double py = minY + random.nextDouble() * (surfaceY - minY);
            double vy = 0.045 + random.nextDouble() * 0.035;
            level.addParticle(bubbleDrop, px, py, pz, 0.0, vy, 0.0);
        }

        // 2. Occasional glossy surface bubble pop at the animated meniscus
        if (random.nextInt(2) == 0) {
            double theta = random.nextDouble() * Math.PI * 2.0;
            double r = innerR * Math.sqrt(random.nextDouble());
            double px = cx + Math.cos(theta) * r;
            double pz = cz + Math.sin(theta) * r;
            level.addParticle(ParticleTypes.BUBBLE_POP, px, surfaceY + 0.04, pz, 0.0, 0.02, 0.0);
        }

        // 3. Soft pressurized ambient hum (TANK_HUM 3.20s loop, per-tank & regional spatial throttle >= 96 ticks)
        if (random.nextInt(4) == 0
                && tank.tryConsumeAmbientHumCooldown(level.getGameTime(), (int) LatexSoundThrottle.TANK_HUM_COOLDOWN_TICKS)
                && LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                        level, pos, 3, LatexSoundThrottle.CHANNEL_TANK_HUM, LatexSoundThrottle.TANK_HUM_COOLDOWN_TICKS)) {
            double midY = pos.getY() + (assembled ? tier.heightBlocks() * 0.5 : 0.5);
            float pitch = tier.ambientHumPitch() + (random.nextFloat() - 0.5F) * 0.04F;
            level.playLocalSound(
                    cx, midY, cz,
                    ModSoundsV2.TANK_HUM.get(),
                    SoundSource.BLOCKS,
                    tier.ambientHumVolume() * 0.72F,
                    pitch,
                    false
            );
        }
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
        if (level.getBlockEntity(pos) instanceof LatexTankBlockEntity tank) {
            return tank.getComparatorSignal();
        }
        return 0;
    }

    /** Resolves which v2 {@link TankLiquidType} a bucket item represents. */
    public static TankLiquidType resolveBucketLiquid(ItemStack stack) {
        if (stack.isEmpty()) {
            return TankLiquidType.EMPTY;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        if (BLACK_BUCKET_ID.equals(key)) {
            return TankLiquidType.BLACK_LATEX;
        }
        if (WHITE_BUCKET_ID.equals(key) || V1_LATEX_BUCKET_ID.equals(key)) {
            return TankLiquidType.WHITE_LATEX;
        }
        if (GOO_BUCKET_ID.equals(key)) {
            return TankLiquidType.GOO;
        }
        return TankLiquidType.EMPTY;
    }

    /** Resolves the registered bucket {@link Item} for a given {@link TankLiquidType}. */
    public static @Nullable Item resolveBucketItemForLiquid(TankLiquidType liquid) {
        Identifier target = switch (liquid) {
            case BLACK_LATEX -> BLACK_BUCKET_ID;
            case WHITE_LATEX -> WHITE_BUCKET_ID;
            case GOO -> GOO_BUCKET_ID;
            case EMPTY -> null;
        };
        if (target == null) {
            return null;
        }
        Optional<Holder.Reference<Item>> holder = BuiltInRegistries.ITEM.get(target);
        if (holder.isPresent()) {
            return holder.get().value();
        }
        if (liquid == TankLiquidType.WHITE_LATEX) {
            return BuiltInRegistries.ITEM.get(V1_LATEX_BUCKET_ID).map(Holder.Reference::value).orElse(null);
        }
        return null;
    }

    /** Resolves which v2 {@link TankLiquidType} a bottle item represents ({@code raw_latex_bottle}). */
    public static TankLiquidType resolveBottleLiquid(ItemStack stack) {
        if (stack.isEmpty()) {
            return TankLiquidType.EMPTY;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return RAW_LATEX_BOTTLE_ID.equals(key) ? TankLiquidType.WHITE_LATEX : TankLiquidType.EMPTY;
    }

    /** Resolves the registered bottle {@link Item} for a bottlable {@link TankLiquidType}. */
    public static @Nullable Item resolveBottleItemForLiquid(TankLiquidType liquid) {
        if (liquid != TankLiquidType.WHITE_LATEX) {
            return null;
        }
        return BuiltInRegistries.ITEM.get(RAW_LATEX_BOTTLE_ID).map(Holder.Reference::value).orElse(null);
    }

    private static void applyTankCoatingEffect(LivingEntity living, TankLiquidType liquid) {
        Identifier applyId = (liquid == TankLiquidType.WHITE_LATEX) ? EFFECT_GOO_WHITE_ID : EFFECT_GOO_BLACK_ID;
        Identifier oppositeId = (liquid == TankLiquidType.WHITE_LATEX) ? EFFECT_GOO_BLACK_ID : EFFECT_GOO_WHITE_ID;

        BuiltInRegistries.MOB_EFFECT.get(oppositeId).ifPresent(living::removeEffect);
        BuiltInRegistries.MOB_EFFECT.get(applyId).ifPresent(effectHolder -> {
            MobEffectInstance current = living.getEffect(effectHolder);
            if (current == null || current.getDuration() < LatexV2Contracts.GOO_COATED_DURATION_TICKS - 40) {
                living.addEffect(new MobEffectInstance(
                        effectHolder,
                        LatexV2Contracts.GOO_COATED_DURATION_TICKS,
                        0,
                        false,
                        true,
                        true
                ));
            }
        });
    }

    private static void playSplashSound(Level level, BlockPos pos, TankLiquidType liquid, float volume) {
        SoundEvent sound = (liquid == TankLiquidType.WHITE_LATEX)
                ? ModSoundsV2.TANK_SPLASH_WHITE.get()
                : ModSoundsV2.TANK_SPLASH_BLACK.get();
        float pitch = 0.88F + level.getRandom().nextFloat() * 0.24F;
        level.playSound(null, pos, sound, SoundSource.BLOCKS, volume, pitch);
    }

    private static void playBottleSplashSound(Level level, BlockPos pos, TankLiquidType liquid, boolean pouring) {
        SoundEvent bottleSfx = pouring ? SoundEvents.BOTTLE_EMPTY : SoundEvents.BOTTLE_FILL;
        float pitch = (pouring ? 1.08F : 1.16F) + level.getRandom().nextFloat() * 0.12F;
        level.playSound(null, pos, bottleSfx, SoundSource.BLOCKS, 0.55F, 0.96F);
        SoundEvent splash = (liquid == TankLiquidType.WHITE_LATEX)
                ? ModSoundsV2.TANK_SPLASH_WHITE.get()
                : ModSoundsV2.TANK_SPLASH_BLACK.get();
        level.playSound(null, pos, splash, SoundSource.BLOCKS, 0.50F, pitch);
    }

    private static void playDiveSplashSound(Level level, BlockPos pos, float volume) {
        float pitch = 0.90F + level.getRandom().nextFloat() * 0.18F;
        level.playSound(null, pos, ModSoundsV2.TANK_DIVE_SPLASH.get(), SoundSource.BLOCKS, volume, pitch);
    }

    private static void spawnSplashParticles(Level level, LatexTankBlockEntity controller, TankLiquidType liquid, int count) {
        if (!(level instanceof ServerLevel serverLevel)) {
            return;
        }
        LatexTankTier tier = controller.getTier();
        BlockPos origin = controller.getBlockPos();
        double centerX = origin.getX() + (controller.isAssembled() ? tier.multiblockCenterXZ() : 0.5);
        double centerZ = origin.getZ() + (controller.isAssembled() ? tier.multiblockCenterXZ() : 0.5);
        double surfaceY = origin.getY() + (controller.isAssembled()
                ? Math.max(0.35, tier.multiblockLiquidSurfaceY(controller.getDirectFillAmount()))
                : 0.75);
        double spread = controller.isAssembled() ? tier.multiblockInnerRadiusBlocks() * 0.55 : 0.28;

        DustParticleOptions particle = TankParticles.splashFor(liquid);
        serverLevel.sendParticles(
                particle,
                centerX,
                surfaceY,
                centerZ,
                count,
                spread,
                0.28,
                spread,
                0.08
        );
    }

    /** Vertical multi-block part property ({@code single}, {@code bottom}, {@code middle}, {@code top}). */
    public enum TankPart implements StringRepresentable {
        SINGLE("single"),
        BOTTOM("bottom"),
        MIDDLE("middle"),
        TOP("top");

        private final String serializedName;

        TankPart(String serializedName) {
            this.serializedName = serializedName;
        }

        @Override
        public String getSerializedName() {
            return serializedName;
        }
    }

    /** Blockstate mirror of {@link TankLiquidType} ({@code empty}, {@code black_latex}, {@code white_latex}, {@code goo}). */
    public enum TankLiquidProperty implements StringRepresentable {
        EMPTY("empty", TankLiquidType.EMPTY),
        BLACK_LATEX("black_latex", TankLiquidType.BLACK_LATEX),
        WHITE_LATEX("white_latex", TankLiquidType.WHITE_LATEX),
        GOO("goo", TankLiquidType.GOO);

        private final String serializedName;
        private final TankLiquidType contractType;

        TankLiquidProperty(String serializedName, TankLiquidType contractType) {
            this.serializedName = serializedName;
            this.contractType = contractType;
        }

        @Override
        public String getSerializedName() {
            return serializedName;
        }

        public TankLiquidType toContract() {
            return contractType;
        }

        public static TankLiquidProperty fromContract(TankLiquidType type) {
            if (type == null) {
                return EMPTY;
            }
            return switch (type) {
                case BLACK_LATEX -> BLACK_LATEX;
                case WHITE_LATEX -> WHITE_LATEX;
                case GOO -> GOO;
                case EMPTY -> EMPTY;
            };
        }
    }
}
