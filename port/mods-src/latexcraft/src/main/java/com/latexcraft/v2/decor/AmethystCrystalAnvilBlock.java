package com.latexcraft.v2.decor;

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
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jspecify.annotations.Nullable;

/**
 * Interactive Functional Dimension Machine 2: {@code latexcraft:amethyst_crystal_anvil}.
 *
 * <p>Sculpted 3D obsidian-chrome-amethyst forging anvil ({@link SimpleWaterloggedBlock}).
 * Right-clicking while holding a damaged LatexCraft weapon, tool, or armor piece in one hand and
 * {@code latexcraft:rubber_steel_ingot} or {@code latexcraft:obsidian_latex_crystal} in the other
 * restores 35% max durability for 0 XP with crystalline chimes and violet sparks.
 */
public final class AmethystCrystalAnvilBlock extends Block implements SimpleWaterloggedBlock {

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    private static final VoxelShape SHAPE_NS = Shapes.or(
            Block.box(2.0, 0.0, 2.0, 14.0, 4.0, 14.0),
            Block.box(4.0, 4.0, 4.0, 12.0, 10.0, 12.0),
            Block.box(1.5, 10.0, 3.0, 14.5, 16.0, 13.0)
    );
    private static final VoxelShape SHAPE_EW = Shapes.or(
            Block.box(2.0, 0.0, 2.0, 14.0, 4.0, 14.0),
            Block.box(4.0, 4.0, 4.0, 12.0, 10.0, 12.0),
            Block.box(3.0, 10.0, 1.5, 13.0, 16.0, 14.5)
    );

    private static final class AnvilParticles {
        static final DustParticleOptions AMETHYST_SPARK = new DustParticleOptions(0xBA52FF, 0.95F);
        static final DustParticleOptions ROSE_SPARK = new DustParticleOptions(0xF064C0, 0.85F);
    }

    public AmethystCrystalAnvilBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, WATERLOGGED);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(WATERLOGGED, fluid.isSourceOfType(Fluids.WATER));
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
        if (hand != InteractionHand.MAIN_HAND || stack.getItem() instanceof BlockItem) {
            return InteractionResult.PASS;
        }
        ItemStack off = player.getOffhandItem();
        if (!isRepairableLatexCraftStack(stack)
                && !isValidReagentStack(stack)
                && !isRepairableLatexCraftStack(off)
                && !isValidReagentStack(off)) {
            return InteractionResult.PASS;
        }
        return attemptZeroXpCrystalRepair(level, pos, player);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        return attemptZeroXpCrystalRepair(level, pos, player);
    }

    private static InteractionResult attemptZeroXpCrystalRepair(Level level, BlockPos pos, Player player) {
        ItemStack main = player.getMainHandItem();
        ItemStack off = player.getOffhandItem();

        ItemStack gear = null;
        ItemStack reagent = null;
        if (isRepairableLatexCraftStack(main) && isValidReagentStack(off)) {
            gear = main;
            reagent = off;
        } else if (isRepairableLatexCraftStack(off) && isValidReagentStack(main)) {
            gear = off;
            reagent = main;
        }

        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.PASS;
        }

        if (gear == null || reagent == null) {
            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.amethyst_crystal_anvil.hint",
                    "Hold damaged LatexCraft gear + Rubber-Steel Ingot or Obsidian Latex Crystal in offhand to repair 35%% (0 XP)."
            ).withStyle(ChatFormatting.LIGHT_PURPLE));
            return InteractionResult.SUCCESS;
        }

        int currentDamage = gear.getDamageValue();
        int maxDamage = gear.getMaxDamage();
        int nextDamage = FunctionalMachineV7Math.computeRepairedDamageValue(currentDamage, maxDamage);
        int restored = currentDamage - nextDamage;
        if (restored <= 0) {
            return InteractionResult.SUCCESS;
        }

        gear.setDamageValue(nextDamage);
        if (!player.getAbilities().instabuild) {
            reagent.shrink(1);
        }

        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 1.05;
        double cz = pos.getZ() + 0.5;
        serverLevel.playSound(null, cx, cy, cz,
                ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.BLOCKS, 0.90F, 1.15F);
        serverLevel.playSound(null, cx, cy, cz,
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.72F, 1.32F);
        serverLevel.sendParticles(AnvilParticles.AMETHYST_SPARK, cx, cy, cz, 10, 0.32, 0.18, 0.32, 0.05);
        serverLevel.sendParticles(AnvilParticles.ROSE_SPARK, cx, cy + 0.1, cz, 6, 0.25, 0.15, 0.25, 0.04);
        serverLevel.sendParticles(ParticleTypes.END_ROD, cx, cy + 0.12, cz, 5, 0.22, 0.22, 0.22, 0.04);

        player.sendOverlayMessage(Component.translatableWithFallback(
                "message.latexcraft.amethyst_crystal_anvil.repaired",
                "Crystal Anvil restored +%s durability (0 XP)!",
                restored
        ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.BOLD));
        return InteractionResult.SUCCESS;
    }

    private static boolean isRepairableLatexCraftStack(ItemStack stack) {
        if (stack.isEmpty() || !stack.isDamageableItem() || stack.getDamageValue() <= 0) {
            return false;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return FunctionalMachineV7Math.isRepairableLatexCraftItem(
                key.getNamespace(), true, stack.getDamageValue());
    }

    private static boolean isValidReagentStack(ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return FunctionalMachineV7Math.isCrystalAnvilReagent(key.getNamespace(), key.getPath());
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(5) == 0) {
            double x = pos.getX() + 0.28 + random.nextDouble() * 0.44;
            double y = pos.getY() + 1.02 + random.nextDouble() * 0.12;
            double z = pos.getZ() + 0.28 + random.nextDouble() * 0.44;
            level.addParticle(AnvilParticles.AMETHYST_SPARK, x, y, z, 0.0, 0.015, 0.0);
        }
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        Direction dir = state.getValue(FACING);
        return (dir == Direction.EAST || dir == Direction.WEST) ? SHAPE_EW : SHAPE_NS;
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
