package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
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
import org.jspecify.annotations.Nullable;

/**
 * Interactive Functional Dimension Machine 4: {@code latexcraft:velvet_alchemy_cauldron}.
 *
 * <p>Bubbling rose-violet alchemical cauldron ({@code light=10}, {@link SimpleWaterloggedBlock}).
 * Sneak-right-click cycles the active brew formula across {@code luminous_lotus_tea} and all 4
 * Latex Dimension Elixirs; right-clicking with {@code minecraft:glass_bottle} +
 * {@code latexcraft:processed_latex_orb} brews the selected Elixir/Tea with bubbling particles &amp;
 * studio SFX.
 */
public final class VelvetAlchemyCauldronBlock extends Block implements SimpleWaterloggedBlock {

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;
    public static final IntegerProperty BREW_MODE = IntegerProperty.create(
            "brew_mode", 0, FunctionalMachineV7Math.CAULDRON_FORMULA_COUNT - 1);

    private static final Identifier PROCESSED_LATEX_ORB_ID = ModIdsV2.id(ModIdsV2.PROCESSED_LATEX_ORB);

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(1.5, 0.0, 1.5, 14.5, 13.0, 14.5),
            Block.box(1.0, 13.0, 1.0, 15.0, 15.2, 15.0)
    );

    private static final class CauldronParticles {
        static final DustParticleOptions ROSE_BREW = new DustParticleOptions(0xF052B4, 0.95F);
        static final DustParticleOptions VIOLET_BREW = new DustParticleOptions(0xA83AF4, 0.85F);
    }

    public VelvetAlchemyCauldronBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false)
                .setValue(BREW_MODE, 0));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, WATERLOGGED, BREW_MODE);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(WATERLOGGED, fluid.isSourceOfType(Fluids.WATER))
                .setValue(BREW_MODE, 0);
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
        if (hand != InteractionHand.MAIN_HAND) {
            return InteractionResult.PASS;
        }
        return handleCauldronInteract(state, level, pos, player);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        return handleCauldronInteract(state, level, pos, player);
    }

    private static InteractionResult handleCauldronInteract(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player
    ) {
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.PASS;
        }

        // Sneak+Right-Click cycles active alchemy brew formula (0..4)
        if (player.isShiftKeyDown()) {
            int nextMode = FunctionalMachineV7Math.nextBrewFormulaIndex(state.getValue(BREW_MODE));
            level.setBlock(pos, state.setValue(BREW_MODE, nextMode), Block.UPDATE_ALL);
            String formulaId = FunctionalMachineV7Math.brewFormulaItemId(nextMode);
            serverLevel.playSound(null, pos.getX() + 0.5, pos.getY() + 0.8, pos.getZ() + 0.5,
                    ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.BLOCKS, 0.72F, 0.95F + nextMode * 0.08F);
            serverLevel.sendParticles(CauldronParticles.ROSE_BREW,
                    pos.getX() + 0.5, pos.getY() + 0.95, pos.getZ() + 0.5, 6, 0.22, 0.12, 0.22, 0.03);
            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.velvet_alchemy_cauldron.formula_selected",
                    "Cauldron Formula: %s (Glass Bottle + Processed Latex Orb)",
                    Component.translatable("item.latexcraft." + formulaId)
            ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.BOLD));
            return InteractionResult.SUCCESS;
        }

        // Normal Right-Click brews if player has glass_bottle + processed_latex_orb (hand/offhand/inventory)
        ItemStack bottle = findItemStack(player, Items.GLASS_BOTTLE, null);
        ItemStack orb = findItemStack(player, null, PROCESSED_LATEX_ORB_ID);
        int mode = state.getValue(BREW_MODE);
        String formulaId = FunctionalMachineV7Math.brewFormulaItemId(mode);

        if (bottle == null || orb == null) {
            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.velvet_alchemy_cauldron.hint",
                    "Hold Glass Bottle + Processed Latex Orb to brew %s (Sneak+Click to switch formula).",
                    Component.translatable("item.latexcraft." + formulaId)
            ).withStyle(ChatFormatting.LIGHT_PURPLE));
            return InteractionResult.SUCCESS;
        }

        Item brewedItem = BuiltInRegistries.ITEM.getOptional(ModIdsV2.id(formulaId)).orElse(null);
        if (brewedItem == null) {
            return InteractionResult.PASS;
        }

        if (!player.getAbilities().instabuild) {
            bottle.shrink(1);
            orb.shrink(1);
        }
        ItemStack output = new ItemStack(brewedItem);
        if (!player.addItem(output)) {
            Block.popResource(level, pos.above(), output);
        }

        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.98;
        double cz = pos.getZ() + 0.5;
        serverLevel.playSound(null, cx, cy, cz, ModSoundsV2.TANK_DIVE_SPLASH.get(), SoundSource.BLOCKS, 0.78F, 1.18F);
        serverLevel.playSound(null, cx, cy, cz, ModSoundsV2.V5_ELIXIR_DRINK.get(), SoundSource.BLOCKS, 0.80F, 1.08F);
        serverLevel.sendParticles(CauldronParticles.ROSE_BREW, cx, cy, cz, 10, 0.25, 0.16, 0.25, 0.04);
        serverLevel.sendParticles(CauldronParticles.VIOLET_BREW, cx, cy + 0.12, cz, 8, 0.22, 0.18, 0.22, 0.04);
        serverLevel.sendParticles(ParticleTypes.WITCH, cx, cy + 0.18, cz, 6, 0.22, 0.18, 0.22, 0.03);

        player.sendOverlayMessage(Component.translatableWithFallback(
                "message.latexcraft.velvet_alchemy_cauldron.brewed",
                "Brewed %s!",
                output.getHoverName()
        ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.BOLD));
        return InteractionResult.SUCCESS;
    }

    /** Zero-GC search checking mainhand, offhand, then main inventory for a matching reagent stack. */
    private static @Nullable ItemStack findItemStack(
            Player player,
            @Nullable Item exactItem,
            @Nullable Identifier itemId
    ) {
        ItemStack main = player.getMainHandItem();
        if (matchesItem(main, exactItem, itemId)) {
            return main;
        }
        ItemStack off = player.getOffhandItem();
        if (matchesItem(off, exactItem, itemId)) {
            return off;
        }
        Inventory inv = player.getInventory();
        int size = inv.getContainerSize();
        for (int i = 0; i < size; i++) {
            ItemStack candidate = inv.getItem(i);
            if (matchesItem(candidate, exactItem, itemId)) {
                return candidate;
            }
        }
        return null;
    }

    private static boolean matchesItem(ItemStack stack, @Nullable Item exactItem, @Nullable Identifier itemId) {
        if (stack.isEmpty()) {
            return false;
        }
        if (exactItem != null) {
            return stack.is(exactItem);
        }
        return itemId != null && itemId.equals(BuiltInRegistries.ITEM.getKey(stack.getItem()));
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(2) == 0) {
            double x = pos.getX() + 0.26 + random.nextDouble() * 0.48;
            double y = pos.getY() + 0.88 + random.nextDouble() * 0.08;
            double z = pos.getZ() + 0.26 + random.nextDouble() * 0.48;
            DustParticleOptions dust = random.nextBoolean()
                    ? CauldronParticles.ROSE_BREW
                    : CauldronParticles.VIOLET_BREW;
            level.addParticle(dust, x, y, z, 0.0, 0.028, 0.0);
        }
        if (random.nextInt(5) == 0) {
            double x = pos.getX() + 0.30 + random.nextDouble() * 0.40;
            double z = pos.getZ() + 0.30 + random.nextDouble() * 0.40;
            level.addParticle(ParticleTypes.BUBBLE_POP, x, pos.getY() + 0.86, z, 0.0, 0.03, 0.0);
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
        return 3 * (state.getValue(BREW_MODE) + 1);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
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
    protected FluidState getFluidState(BlockState state) {
        return state.getValue(WATERLOGGED) ? Fluids.WATER.getSource() : super.getFluidState(state);
    }

    @Override
    protected BlockState updateShape(
            BlockState state, LevelReader level, ScheduledTickAccess scheduledTickAccess,
            BlockPos pos, Direction direction, BlockPos neighborPos, BlockState neighborState, RandomSource random
    ) {
        if (state.getValue(WATERLOGGED)) {
            scheduledTickAccess.scheduleTick(pos, Fluids.WATER, Fluids.WATER.getTickDelay(level));
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return state.setValue(FACING, rotation.rotate(state.getValue(FACING)));
    }

    @Override
    protected BlockState mirror(BlockState state, Mirror mirror) {
        return state.rotate(mirror.getRotation(state.getValue(FACING)));
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType type) {
        return false;
    }
}
