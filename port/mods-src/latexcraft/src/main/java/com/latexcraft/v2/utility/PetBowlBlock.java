package com.latexcraft.v2.utility;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.util.StringRepresentable;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.BucketItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemUtils;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.component.UseRemainder;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.EntityBlock;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jspecify.annotations.Nullable;

/**
 * Glossy interactive pet bowl ({@code latexcraft:pet_bowl}) with front {@code "PET"} nameplate.
 *
 * <p>Blockstate properties:
 * <ul>
 *   <li>{@code facing}: {@code north|south|east|west} (nameplate faces placing player)</li>
 *   <li>{@code fill}: {@code empty|water|milk|black_latex|white_latex|kibble}</li>
 * </ul>
 */
public class PetBowlBlock extends Block implements EntityBlock {

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final EnumProperty<BowlFill> FILL = EnumProperty.create("fill", BowlFill.class);

    // Bowl footprint bounds: X=[2..14], Y=[0..6], Z=[2..14]
    private static final VoxelShape SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 6.0, 14.0);

    public enum BowlFill implements StringRepresentable {
        EMPTY(ShowerBowlLogic.BowlFillType.EMPTY),
        WATER(ShowerBowlLogic.BowlFillType.WATER),
        MILK(ShowerBowlLogic.BowlFillType.MILK),
        BLACK_LATEX(ShowerBowlLogic.BowlFillType.BLACK_LATEX),
        WHITE_LATEX(ShowerBowlLogic.BowlFillType.WHITE_LATEX),
        KIBBLE(ShowerBowlLogic.BowlFillType.KIBBLE);

        private final ShowerBowlLogic.BowlFillType logicType;

        BowlFill(ShowerBowlLogic.BowlFillType logicType) {
            this.logicType = logicType;
        }

        public ShowerBowlLogic.BowlFillType toLogic() {
            return logicType;
        }

        public static BowlFill fromLogic(ShowerBowlLogic.BowlFillType type) {
            if (type == null) {
                return EMPTY;
            }
            return switch (type) {
                case EMPTY -> EMPTY;
                case WATER -> WATER;
                case MILK -> MILK;
                case BLACK_LATEX -> BLACK_LATEX;
                case WHITE_LATEX -> WHITE_LATEX;
                case KIBBLE -> KIBBLE;
            };
        }

        @Override
        public String getSerializedName() {
            return logicType.serializedName();
        }
    }

    public PetBowlBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(FILL, BowlFill.EMPTY));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, FILL);
    }

    @Override
    public BlockState getStateForPlacement(BlockPlaceContext context) {
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(FILL, BowlFill.EMPTY);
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
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return state.setValue(FACING, rotation.rotate(state.getValue(FACING)));
    }

    @Override
    protected BlockState mirror(BlockState state, Mirror mirror) {
        return state.rotate(mirror.getRotation(state.getValue(FACING)));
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
        if (player.isShiftKeyDown()) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }
        if (!(level.getBlockEntity(pos) instanceof PetBowlBlockEntity bowl)) {
            return InteractionResult.PASS;
        }

        ShowerBowlLogic.BowlFillType incoming = classifyFillItem(stack);
        if (incoming == null) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }

        ShowerBowlLogic.BowlFillType current = state.getValue(FILL).toLogic();
        if (!ShowerBowlLogic.canFillBowl(current, bowl.getUsesRemaining(), incoming)) {
            // If already filled to max with the same fill (or holding a bucket), consume click so
            // BucketItem.use() never falls through and spills fluid onto the floor.
            if (isBucketFill(stack)
                    || (current == incoming && bowl.getUsesRemaining() >= ShowerBowlLogic.PET_BOWL_MAX_USES)) {
                return InteractionResult.CONSUME;
            }
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }

        if (!level.isClientSide()) {
            if (!bowl.tryFill(incoming)) {
                return isBucketFill(stack) ? InteractionResult.CONSUME : InteractionResult.PASS;
            }
            if (isBucketFill(stack)) {
                player.setItemInHand(hand, ItemUtils.createFilledResult(stack, player, new ItemStack(Items.BUCKET)));
                if (incoming == ShowerBowlLogic.BowlFillType.BLACK_LATEX) {
                    level.playSound(null, pos, ModSoundsV2.TANK_SPLASH_BLACK.get(), SoundSource.BLOCKS, 0.7f, 1.15f);
                } else if (incoming == ShowerBowlLogic.BowlFillType.WHITE_LATEX) {
                    level.playSound(null, pos, ModSoundsV2.TANK_SPLASH_WHITE.get(), SoundSource.BLOCKS, 0.7f, 1.15f);
                } else {
                    level.playSound(null, pos, SoundEvents.BUCKET_EMPTY, SoundSource.BLOCKS, 0.85f, 1.05f);
                }
            } else {
                UseRemainder remainder = stack.get(DataComponents.USE_REMAINDER);
                if (remainder != null) {
                    player.setItemInHand(hand, ItemUtils.createFilledResult(stack, player, remainder.convertInto().create()));
                } else if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                }
                level.playSound(null, pos, SoundEvents.ITEM_PICKUP, SoundSource.BLOCKS, 0.7f, 0.9f);
            }
            spawnLapParticles(level, pos, incoming);
        }
        return InteractionResult.SUCCESS;
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        if (!(level.getBlockEntity(pos) instanceof PetBowlBlockEntity bowl)) {
            return InteractionResult.PASS;
        }
        ShowerBowlLogic.BowlFillType current = state.getValue(FILL).toLogic();
        if (!current.isFilled() || bowl.getUsesRemaining() <= 0) {
            return InteractionResult.PASS;
        }

        if (!level.isClientSide()) {
            TamableAnimal pet = player.isShiftKeyDown() ? null : findNearbyHungryOrOwnedPet(level, pos, player);
            if (!bowl.trySip()) {
                return InteractionResult.PASS;
            }

            level.playSound(
                    null,
                    pos,
                    ModSoundsV2.PET_BOWL_LAP.get(),
                    SoundSource.BLOCKS,
                    0.85f,
                    0.95f + level.getRandom().nextFloat() * 0.15f
            );

            if (pet != null) {
                pet.heal(current.petHeal());
                applyPlayfulLatexCoating(pet, current);
                spawnLapParticles(level, pos, current);
                if (level instanceof ServerLevel serverLevel) {
                    serverLevel.sendParticles(
                            ParticleTypes.HEART,
                            pet.getX(),
                            pet.getY() + pet.getBbHeight() * 0.75,
                            pet.getZ(),
                            4,
                            0.25,
                            0.2,
                            0.25,
                            0.02
                    );
                }
            } else {
                player.getFoodData().eat(current.foodRestore(), current.saturation());
                if (current == ShowerBowlLogic.BowlFillType.MILK) {
                    player.removeAllEffects();
                } else if (player.getHealth() < player.getMaxHealth()) {
                    player.heal(1.0f);
                }
                applyPlayfulLatexCoating(player, current);
                spawnLapParticles(level, pos, current);
            }
        }
        return InteractionResult.SUCCESS;
    }

    private static void applyPlayfulLatexCoating(net.minecraft.world.entity.LivingEntity entity, ShowerBowlLogic.BowlFillType fill) {
        if (fill == ShowerBowlLogic.BowlFillType.BLACK_LATEX) {
            ModEffectsV2.applyBlackGooCoating(entity, ShowerBowlLogic.PET_BOWL_LATEX_COATING_TICKS, 0);
        } else if (fill == ShowerBowlLogic.BowlFillType.WHITE_LATEX) {
            ModEffectsV2.applyWhiteGooCoating(entity, ShowerBowlLogic.PET_BOWL_LATEX_COATING_TICKS, 0);
        }
    }

    private static final DustParticleOptions BLACK_LATEX_LAP_DUST =
            new DustParticleOptions(ShowerBowlLogic.ShowerLiquidType.BLACK.rgbColor(), 0.65f);
    private static final DustParticleOptions WHITE_LATEX_LAP_DUST =
            new DustParticleOptions(ShowerBowlLogic.ShowerLiquidType.WHITE.rgbColor(), 0.65f);

    private static void spawnLapParticles(Level level, BlockPos pos, ShowerBowlLogic.BowlFillType fill) {
        if (!(level instanceof ServerLevel serverLevel)) {
            return;
        }
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.35;
        double cz = pos.getZ() + 0.5;
        if (fill == ShowerBowlLogic.BowlFillType.BLACK_LATEX) {
            serverLevel.sendParticles(BLACK_LATEX_LAP_DUST, cx, cy, cz, 5, 0.18, 0.08, 0.18, 0.02);
        } else if (fill == ShowerBowlLogic.BowlFillType.WHITE_LATEX) {
            serverLevel.sendParticles(WHITE_LATEX_LAP_DUST, cx, cy, cz, 5, 0.18, 0.08, 0.18, 0.02);
        } else if (fill == ShowerBowlLogic.BowlFillType.WATER || fill == ShowerBowlLogic.BowlFillType.MILK) {
            serverLevel.sendParticles(ParticleTypes.SPLASH, cx, cy, cz, 6, 0.18, 0.08, 0.18, 0.04);
        } else {
            serverLevel.sendParticles(ParticleTypes.HAPPY_VILLAGER, cx, cy, cz, 4, 0.2, 0.1, 0.2, 0.02);
        }
    }

    @Nullable
    private static TamableAnimal findNearbyHungryOrOwnedPet(Level level, BlockPos pos, Player player) {
        AABB search = new AABB(pos).inflate(4.0, 2.0, 4.0);
        List<TamableAnimal> pets = level.getEntitiesOfClass(
                TamableAnimal.class,
                search,
                pet -> pet.isAlive() && pet.isTame() && pet.isOwnedBy(player)
        );
        if (pets.isEmpty()) {
            return null;
        }
        double cx = pos.getX() + 0.5;
        double cy = pos.getY();
        double cz = pos.getZ() + 0.5;
        TamableAnimal bestInjured = null;
        double bestInjuredDistSq = Double.MAX_VALUE;
        TamableAnimal bestNearby = null;
        double bestNearbyDistSq = 2.5 * 2.5;
        for (int i = 0; i < pets.size(); i++) {
            TamableAnimal pet = pets.get(i);
            double dSq = pet.distanceToSqr(cx, cy, cz);
            if (pet.getHealth() < pet.getMaxHealth()) {
                if (dSq < bestInjuredDistSq) {
                    bestInjuredDistSq = dSq;
                    bestInjured = pet;
                }
            } else if (!player.getFoodData().needsFood() && dSq < bestNearbyDistSq) {
                bestNearbyDistSq = dSq;
                bestNearby = pet;
            }
        }
        return bestInjured != null ? bestInjured : bestNearby;
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        BowlFill fill = state.getValue(FILL);
        if ((fill != BowlFill.BLACK_LATEX && fill != BowlFill.WHITE_LATEX) || random.nextInt(8) != 0) {
            return;
        }
        DustParticleOptions dust = fill == BowlFill.WHITE_LATEX ? WHITE_LATEX_LAP_DUST : BLACK_LATEX_LAP_DUST;
        double x = pos.getX() + 0.5 + (random.nextDouble() - 0.5) * 0.34;
        double y = pos.getY() + 0.28;
        double z = pos.getZ() + 0.5 + (random.nextDouble() - 0.5) * 0.34;
        level.addParticle(dust, x, y, z, 0.0, 0.008, 0.0);
    }

    private static ShowerBowlLogic.@Nullable BowlFillType classifyFillItem(ItemStack stack) {
        if (stack.isEmpty()) {
            return null;
        }
        if (stack.is(Items.WATER_BUCKET)) {
            return ShowerBowlLogic.BowlFillType.WATER;
        }
        if (stack.is(Items.MILK_BUCKET)) {
            return ShowerBowlLogic.BowlFillType.MILK;
        }
        if (stack.is(ModFluidsV2.BLACK_LIQUID_LATEX_BUCKET.get())) {
            return ShowerBowlLogic.BowlFillType.BLACK_LATEX;
        }
        if (stack.is(ModFluidsV2.WHITE_LIQUID_LATEX_BUCKET.get())
                || stack.is(FluidRegistry.LIQUID_LATEX_BUCKET.get())) {
            return ShowerBowlLogic.BowlFillType.WHITE_LATEX;
        }
        if (stack.getItem() instanceof BucketItem bucketItem) {
            Fluid fluid = bucketItem.getContent();
            if (fluid == Fluids.WATER) {
                return ShowerBowlLogic.BowlFillType.WATER;
            }
            if (ModFluidsV2.isBlackLatexFluid(fluid)) {
                return ShowerBowlLogic.BowlFillType.BLACK_LATEX;
            }
            if (ModFluidsV2.isWhiteLatexFluid(fluid) || FluidRegistry.isLatexFluid(fluid)) {
                return ShowerBowlLogic.BowlFillType.WHITE_LATEX;
            }
            return null;
        }
        if (stack.has(DataComponents.FOOD) || stack.is(Items.BONE)) {
            return ShowerBowlLogic.BowlFillType.KIBBLE;
        }
        return null;
    }

    private static boolean isBucketFill(ItemStack stack) {
        return stack.is(Items.MILK_BUCKET) || stack.getItem() instanceof BucketItem;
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
        if (level.getBlockEntity(pos) instanceof PetBowlBlockEntity bowl) {
            return bowl.getComparatorSignal();
        }
        return 0;
    }

    @Nullable
    @Override
    public BlockEntity newBlockEntity(BlockPos pos, BlockState state) {
        return new PetBowlBlockEntity(pos, state);
    }
}
