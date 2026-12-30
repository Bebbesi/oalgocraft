package com.latexcraft.v2.prison;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.dimension.PortalFrameMath;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemUtils;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Rune-grooved vulcanized rubber-steel frame block used to construct and ignite the Latex Dimension
 * portal ({@code latexcraft:latex_portal}).
 *
 * <p>Supports an optional {@link PortalIgnitionHandler} registered by the dimension module, plus
 * a built-in rectangular portal frame scanner fallback so ignition always works cleanly.
 */
public class VulcanizedPortalFrameBlock extends Block {
    public static final int MIN_INTERIOR_WIDTH = 2;
    public static final int MIN_INTERIOR_HEIGHT = 3;
    public static final int MAX_INTERIOR_SIZE = 21;
    public static final int SUBTLE_LIGHT_LEVEL = 4;

    private static final Identifier PROCESSED_LATEX_ORB_ID = ModIdsV2.id(ModIdsV2.PROCESSED_LATEX_ORB);
    private static final Identifier BLACK_LATEX_BUCKET_ID = ModIdsV2.id(ModIdsV2.BLACK_LIQUID_LATEX_BUCKET);
    private static final Identifier LATEX_PORTAL_ID = ModIdsV2.id(ModIdsV2.LATEX_PORTAL);

    @FunctionalInterface
    public interface PortalIgnitionHandler {
        boolean tryIgnite(ServerLevel level, BlockPos framePos, Direction clickedFace, Player player, ItemStack stack);
    }

    private static volatile @Nullable PortalIgnitionHandler ignitionHandler;

    public VulcanizedPortalFrameBlock(Properties properties) {
        super(properties);
    }

    @Override
    protected VoxelShape getOcclusionShape(BlockState state) {
        return Shapes.empty();
    }

    @Override
    protected boolean useShapeForLightOcclusion(BlockState state) {
        return false;
    }

    /** Registers a custom portal ignition handler from the dimension module. */
    public static void setPortalIgnitionHandler(@Nullable PortalIgnitionHandler handler) {
        ignitionHandler = handler;
    }

    public static boolean isValidIgniter(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        if (stack.is(Items.FLINT_AND_STEEL) || stack.is(Items.FIRE_CHARGE)) {
            return true;
        }
        Identifier itemId = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return PROCESSED_LATEX_ORB_ID.equals(itemId) || BLACK_LATEX_BUCKET_ID.equals(itemId);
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
        if (!isValidIgniter(stack)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.SUCCESS;
        }

        PortalIgnitionHandler handler = ignitionHandler;
        boolean ignited = handler != null
                ? handler.tryIgnite(serverLevel, pos, hitResult.getDirection(), player, stack)
                : tryIgniteDefault(serverLevel, pos.relative(hitResult.getDirection()));

        if (!ignited) {
            return InteractionResult.PASS;
        }

        consumeIgniter(stack, player, hand);
        serverLevel.playSound(null, pos, ModSoundsV2.PORTAL_HUM.get(), SoundSource.BLOCKS, 1.0F, 1.0F);
        serverLevel.sendParticles(
                ParticleTypes.PORTAL,
                pos.getX() + 0.5,
                pos.getY() + 0.5,
                pos.getZ() + 0.5,
                24,
                0.5,
                0.5,
                0.5,
                0.15
        );
        return InteractionResult.SUCCESS_SERVER;
    }

    private static void consumeIgniter(ItemStack stack, Player player, InteractionHand hand) {
        if (player.isCreative()) {
            return;
        }
        if (stack.is(Items.FLINT_AND_STEEL)) {
            EquipmentSlot slot = hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND;
            stack.hurtAndBreak(1, player, slot);
        } else if (BLACK_LATEX_BUCKET_ID.equals(BuiltInRegistries.ITEM.getKey(stack.getItem()))) {
            player.setItemInHand(hand, ItemUtils.createFilledResult(stack, player, new ItemStack(Items.BUCKET)));
        } else if (stack.is(Items.FIRE_CHARGE)
                || PROCESSED_LATEX_ORB_ID.equals(BuiltInRegistries.ITEM.getKey(stack.getItem()))) {
            stack.shrink(1);
        }
    }

    /**
     * Built-in rectangular portal scanner fallback delegating to {@link PortalFrameMath} with
     * loaded-chunk and world-height guards so ignition never force-loads chunks or overflows.
     */
    public static boolean tryIgniteDefault(@Nullable ServerLevel level, @Nullable BlockPos interiorSeed) {
        if (level == null || interiorSeed == null || !level.isLoaded(interiorSeed)) {
            return false;
        }
        if (!level.getBlockState(interiorSeed).isAir()) {
            return false;
        }
        Block portalBlock = BuiltInRegistries.BLOCK.getValue(LATEX_PORTAL_ID);
        if (portalBlock == null || portalBlock == Blocks.AIR) {
            return false;
        }
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        Optional<PortalFrameMath.DetectedFrame> detected = PortalFrameMath.detectAnyAxisInBounds(
                interiorSeed.getX(),
                interiorSeed.getY(),
                interiorSeed.getZ(),
                level.getMinY(),
                level.getMaxY(),
                (x, y, z) -> {
                    cursor.set(x, y, z);
                    return level.isLoaded(cursor) && isFrame(level, cursor);
                },
                (x, y, z) -> {
                    cursor.set(x, y, z);
                    if (!level.isLoaded(cursor)) {
                        return false;
                    }
                    BlockState state = level.getBlockState(cursor);
                    return state.isAir() || state.is(portalBlock);
                }
        );
        if (detected.isEmpty()) {
            return false;
        }
        PortalFrameMath.DetectedFrame frame = detected.get();
        Direction.Axis axis = frame.axis() == PortalFrameMath.PortalAxis.Z ? Direction.Axis.Z : Direction.Axis.X;
        BlockState portalState = portalBlock.defaultBlockState();
        if (portalState.hasProperty(BlockStateProperties.HORIZONTAL_AXIS)) {
            portalState = portalState.setValue(BlockStateProperties.HORIZONTAL_AXIS, axis);
        }
        int flags = Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE;
        for (PortalFrameMath.IntPos cell : frame.interiorCells()) {
            cursor.set(cell.x(), cell.y(), cell.z());
            if (level.isLoaded(cursor)) {
                level.setBlock(cursor.immutable(), portalState, flags);
            }
        }
        return true;
    }

    private static boolean isFrame(ServerLevel level, BlockPos pos) {
        return level.getBlockState(pos).getBlock() instanceof VulcanizedPortalFrameBlock;
    }
}
