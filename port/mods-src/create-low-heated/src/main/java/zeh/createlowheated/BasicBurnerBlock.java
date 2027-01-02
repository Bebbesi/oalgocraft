package zeh.createlowheated;

import com.simibubi.create.content.equipment.wrench.IWrenchable;
import com.simibubi.create.content.processing.basin.BasinBlockEntity;
import com.simibubi.create.content.processing.burner.BlazeBurnerBlock;
import com.simibubi.create.content.processing.burner.BlazeBurnerBlock.HeatLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Prediction;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Containers;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.BaseEntityBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityTicker;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jspecify.annotations.Nullable;

/**
 * A burner for solid fuel. It uses the heat property of the Blaze Burner, so basins, their recipes and every addon that
 * asks a block for its heat treat it like a Blaze Burner that runs on normal fuel.
 */
public class BasicBurnerBlock extends BaseEntityBlock implements IWrenchable {
    public static final BooleanProperty LIT = BlockStateProperties.LIT;
    private static final VoxelShape SHAPE = Block.box(1, 0, 1, 15, 16, 15);

    public BasicBurnerBlock(Properties properties) {
        super(properties);
        registerDefaultState(defaultBlockState().setValue(LIT, false)
                .setValue(BlazeBurnerBlock.HEAT_LEVEL, HeatLevel.NONE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(LIT, BlazeBurnerBlock.HEAT_LEVEL);
    }

    static BlockState withFire(BlockState state, boolean lit) {
        return state.setValue(LIT, lit).setValue(BlazeBurnerBlock.HEAT_LEVEL, lit ? HeatLevel.KINDLED : HeatLevel.NONE);
    }

    @Override
    protected void onPlace(BlockState state, Level level, BlockPos pos, BlockState oldState, boolean movedByPiston) {
        if (!level.isClientSide() && level.getBlockEntity(pos.above()) instanceof BasinBlockEntity basin) {
            basin.notifyChangeOfContents();
        }
    }

    @Override
    public BlockEntity newBlockEntity(BlockPos pos, BlockState state) {
        return new BasicBurnerBlockEntity(pos, state);
    }

    @Override
    public <T extends BlockEntity> @Nullable BlockEntityTicker<T> getTicker(Level level, BlockState state,
            BlockEntityType<T> type) {
        return level.isClientSide() || !state.getValue(LIT)
                ? null
                : createTickerHelper(type, CreateLowHeated.BASIC_BURNER_ENTITY.get(), BasicBurnerBlockEntity::tick);
    }

    @Override
    protected InteractionResult useItemOn(ItemStack stack, BlockState state, Level level, BlockPos pos, Player player,
            InteractionHand hand, BlockHitResult hit) {
        if (!(level.getBlockEntity(pos) instanceof BasicBurnerBlockEntity burner)) {
            return InteractionResult.PASS;
        }
        if (stack.is(CreateLowHeated.STARTERS)) {
            if (state.getValue(LIT) || !burner.canBeLit()) {
                return InteractionResult.PASS;
            }
            if (!level.isClientSide()) {
                if (!burner.light()) {
                    return InteractionResult.PASS;
                }
                level.playSound(null, pos, starterSound(stack.isDamageableItem()), SoundSource.BLOCKS, 1.0F,
                        level.getRandom().nextFloat() * 0.4F + 0.8F);
                consumeStarter(stack, player, hand);
            }
            return InteractionResult.SUCCESS;
        }
        if (!CreateLowHeated.isFuel(stack) || !burner.canAddFuel(stack)) {
            return InteractionResult.PASS;
        }
        if (!level.isClientSide()) {
            ItemStack displaced = burner.takeNonFuelRemainder();
            int moved = burner.addFuel(stack);
            if (moved <= 0 && displaced.isEmpty()) {
                return InteractionResult.PASS;
            }
            if (moved > 0 && !player.hasInfiniteMaterials()) {
                stack.shrink(moved);
            }
            if (!displaced.isEmpty()) {
                player.getInventory().placeItemBackInInventory(displaced, Prediction.SERVER_ONLY);
            }
        }
        return InteractionResult.SUCCESS;
    }

    static SoundEvent starterSound(boolean damageable) {
        return BurnerLogic.starterAction(damageable) == BurnerLogic.StarterAction.DAMAGE_FLINT_AND_STEEL
                ? SoundEvents.FLINTANDSTEEL_USE
                : SoundEvents.FIRECHARGE_USE;
    }

    static void consumeStarter(ItemStack stack, Player player, InteractionHand hand) {
        if (BurnerLogic.starterAction(stack.isDamageableItem()) == BurnerLogic.StarterAction.DAMAGE_FLINT_AND_STEEL) {
            stack.hurtAndBreak(1, player, hand.asEquipmentSlot());
        } else {
            stack.consume(1, player);
        }
    }

    @Override
    protected InteractionResult useWithoutItem(BlockState state, Level level, BlockPos pos, Player player,
            BlockHitResult hit) {
        if (!(level.getBlockEntity(pos) instanceof BasicBurnerBlockEntity burner) || burner.fuel().isEmpty()) {
            return InteractionResult.PASS;
        }
        if (!level.isClientSide()) {
            player.getInventory().placeItemBackInInventory(burner.takeFuel(), Prediction.SERVER_ONLY);
        }
        return InteractionResult.SUCCESS;
    }

    @Override
    protected void affectNeighborsAfterRemoval(BlockState state, ServerLevel level, BlockPos pos, boolean piston) {
        Containers.updateNeighboursAfterDestroy(state, level, pos);
        if (level.getBlockEntity(pos.above()) instanceof BasinBlockEntity basin) {
            basin.notifyChangeOfContents();
        }
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
    }

    @Override
    protected boolean hasAnalogOutputSignal(BlockState state) {
        return true;
    }

    @Override
    protected int getAnalogOutputSignal(BlockState state, Level level, BlockPos pos, Direction direction) {
        return level.getBlockEntity(pos) instanceof BasicBurnerBlockEntity burner ? burner.redstoneSignal() : 0;
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType type) {
        return false;
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (!state.getValue(LIT)) {
            return;
        }
        if (random.nextInt(10) == 0) {
            level.playLocalSound(pos.getX() + 0.5, pos.getY() + 0.5, pos.getZ() + 0.5, SoundEvents.CAMPFIRE_CRACKLE,
                    SoundSource.BLOCKS, 0.5F + random.nextFloat(), random.nextFloat() * 0.7F + 0.6F, false);
        }
        if (random.nextInt(3) == 0) {
            level.addParticle(ParticleTypes.FLAME, pos.getX() + 0.2 + random.nextDouble() * 0.6,
                    pos.getY() + 0.4 + random.nextDouble() * 0.4, pos.getZ() + 0.2 + random.nextDouble() * 0.6,
                    0, 0.01, 0);
        }
    }
}
