package com.latexcraft.fluid;

import com.latexcraft.ModSounds;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.BucketItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemUtils;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.EntityBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.IntegerProperty;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.fluids.FluidStack;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import net.neoforged.neoforge.transfer.fluid.FluidUtil;
import org.jspecify.annotations.Nullable;

/**
 * Open-topped collection vat ({@code latexcraft:latex_vat}) holding up to 4000 mB (configurable)
 * of liquid latex (including compatible {@code #c:latex} fluids such as Industrial Foregoing latex).
 *
 * <p>Supports drip collection from a {@link LatexTapBlock} above, right-click bucket and bottle
 * fill/empty interactions, NeoForge 26.4 {@code Capabilities.Fluid.BLOCK} automation, and redstone
 * comparator readout.
 */
public class LatexVatBlock extends Block implements EntityBlock {
    public static final IntegerProperty FILL = IntegerProperty.create("fill", 0, FluidMath.MAX_VAT_FILL_STAGE);

    private static final VoxelShape OUTLINE_SHAPE = Block.box(1.0, 0.0, 1.0, 15.0, 14.0, 15.0);
    private static final VoxelShape COLLISION_SHAPE = Shapes.or(
            Block.box(1.0, 0.0, 1.0, 15.0, 2.0, 15.0),
            Block.box(1.0, 2.0, 1.0, 15.0, 14.0, 3.0),
            Block.box(1.0, 2.0, 13.0, 15.0, 14.0, 15.0),
            Block.box(1.0, 2.0, 3.0, 3.0, 14.0, 13.0),
            Block.box(13.0, 2.0, 3.0, 15.0, 14.0, 13.0)
    );

    private static final DustParticleOptions SURFACE_PARTICLE =
            new DustParticleOptions(LiquidLatexFluidType.CREAMY_TINT_RGB, 0.65f);

    public LatexVatBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any().setValue(FILL, 0));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FILL);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return OUTLINE_SHAPE;
    }

    @Override
    protected VoxelShape getCollisionShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return COLLISION_SHAPE;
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
    protected InteractionResult useItemOn(
            ItemStack stack,
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            InteractionHand hand,
            BlockHitResult hitResult
    ) {
        if (!(level.getBlockEntity(pos) instanceof LatexVatBlockEntity vat)) {
            return InteractionResult.PASS;
        }

        Optional<Item> rawBottleOpt = BuiltInRegistries.ITEM.getOptional(FluidRegistry.RAW_LATEX_BOTTLE_ID);

        // 1. Empty Glass Bottle -> fill raw_latex_bottle (250 mB)
        if (stack.is(Items.GLASS_BOTTLE) && rawBottleOpt.isPresent()) {
            if (!FluidMath.canFillBottle(vat.getFluidAmount())) {
                return InteractionResult.PASS;
            }
            if (!level.isClientSide()) {
                FluidStack drained = vat.extractFluid(FluidMath.BOTTLE_VOLUME_MB, false);
                if (drained.getAmount() < FluidMath.BOTTLE_VOLUME_MB) {
                    return InteractionResult.PASS;
                }
                player.setItemInHand(hand, ItemUtils.createFilledResult(stack, player, new ItemStack(rawBottleOpt.get())));
                level.playSound(null, pos, SoundEvents.BOTTLE_FILL, SoundSource.BLOCKS, 0.9f, 0.95f);
                level.playSound(null, pos, ModSounds.GOO_SQUELCH.get(), SoundSource.BLOCKS, 0.35f, 1.2f);
            }
            return InteractionResult.SUCCESS;
        }

        // 2. Raw Latex Bottle -> pour 250 mB into vat -> empty Glass Bottle
        if (rawBottleOpt.isPresent() && stack.is(rawBottleOpt.get())) {
            if (!FluidMath.canAcceptBottle(vat.getFluidAmount(), vat.getCapacity())) {
                return InteractionResult.PASS;
            }
            if (!level.isClientSide()) {
                int inserted = vat.insertLatex(FluidMath.BOTTLE_VOLUME_MB, false);
                if (inserted < FluidMath.BOTTLE_VOLUME_MB) {
                    return InteractionResult.PASS;
                }
                player.setItemInHand(hand, ItemUtils.createFilledResult(stack, player, new ItemStack(Items.GLASS_BOTTLE)));
                level.playSound(null, pos, SoundEvents.BOTTLE_EMPTY, SoundSource.BLOCKS, 0.9f, 0.95f);
                level.playSound(null, pos, ModSounds.GOO_SQUELCH.get(), SoundSource.BLOCKS, 0.35f, 0.9f);
            }
            return InteractionResult.SUCCESS;
        }

        // 3. Empty Bucket -> drain 1000 mB into matching latex bucket
        if (stack.is(Items.BUCKET)) {
            if (!FluidMath.canFillBucket(vat.getFluidAmount())) {
                return InteractionResult.PASS;
            }
            if (!level.isClientSide()) {
                FluidStack drained = vat.extractFluid(FluidMath.BUCKET_VOLUME_MB, false);
                if (drained.getAmount() < FluidMath.BUCKET_VOLUME_MB) {
                    return InteractionResult.PASS;
                }
                ItemStack bucketOut = drained.getFluid().getBucket(drained);
                if (bucketOut.isEmpty()) {
                    bucketOut = new ItemStack(FluidRegistry.LIQUID_LATEX_BUCKET.get());
                }
                player.setItemInHand(hand, ItemUtils.createFilledResult(stack, player, bucketOut));
                level.playSound(null, pos, SoundEvents.BUCKET_FILL, SoundSource.BLOCKS, 1.0f, 0.9f);
                level.playSound(null, pos, ModSounds.GOO_SQUELCH.get(), SoundSource.BLOCKS, 0.45f, 1.1f);
            }
            return InteractionResult.SUCCESS;
        }

        // 4. Liquid Latex Bucket (or any #c:latex bucket such as IF's latex_bucket) -> insert 1000 mB
        if (stack.getItem() instanceof BucketItem bucketItem) {
            Fluid content = bucketItem.getContent();
            if (FluidRegistry.isLatexFluid(content)) {
                if (!FluidMath.canAcceptBucket(vat.getFluidAmount(), vat.getCapacity())) {
                    return InteractionResult.CONSUME;
                }
                if (!level.isClientSide()) {
                    int inserted = vat.insertFluid(FluidResource.of(content), FluidMath.BUCKET_VOLUME_MB, false);
                    if (inserted < FluidMath.BUCKET_VOLUME_MB) {
                        return InteractionResult.CONSUME;
                    }
                    player.setItemInHand(hand, ItemUtils.createFilledResult(stack, player, new ItemStack(Items.BUCKET)));
                    level.playSound(null, pos, SoundEvents.BUCKET_EMPTY, SoundSource.BLOCKS, 1.0f, 0.9f);
                    level.playSound(null, pos, ModSounds.GOO_SQUELCH.get(), SoundSource.BLOCKS, 0.45f, 0.85f);
                }
                return InteractionResult.SUCCESS;
            }
        }

        // 5. Generic NeoForge Transfer API fluid containers (modded tanks, canisters, etc.)
        if (FluidUtil.interactWithFluidHandler(player, hand, level, pos, hitResult.getDirection(), null)) {
            return InteractionResult.SUCCESS;
        }

        return InteractionResult.TRY_WITH_EMPTY_HAND;
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        int fill = state.getValue(FILL);
        if (fill <= 0 || random.nextInt(24) != 0) {
            return;
        }
        double surfaceY = pos.getY() + 0.2 + (fill / (double) FluidMath.MAX_VAT_FILL_STAGE) * 0.62;
        double x = pos.getX() + 0.25 + random.nextDouble() * 0.5;
        double z = pos.getZ() + 0.25 + random.nextDouble() * 0.5;
        level.addParticle(SURFACE_PARTICLE, x, surfaceY, z, 0.0, 0.01, 0.0);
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
        if (level.getBlockEntity(pos) instanceof LatexVatBlockEntity vat) {
            return vat.getComparatorSignal();
        }
        return 0;
    }

    @Nullable
    @Override
    public BlockEntity newBlockEntity(BlockPos pos, BlockState state) {
        return new LatexVatBlockEntity(pos, state);
    }
}
