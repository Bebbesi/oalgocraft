package com.latexcraft.v2.tank;

import com.latexcraft.ModIds;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.LatexV2Contracts.TankLiquidType;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.util.StringRepresentable;
import net.minecraft.world.Containers;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.InsideBlockEffectApplier;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.BaseEntityBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.HorizontalDirectionalBlock;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.RenderShape;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jspecify.annotations.Nullable;

/**
 * Cylindrical glass liquid latex storage tank block (Small / Medium / Large / Giant).
 *
 * <p>Blockstate properties (coordinated with {@code w5-bb-tanks-sm} and {@code w5-bb-tanks-lg}):
 * <ul>
 *   <li>{@code part}: {@code single}, {@code bottom}, {@code middle}, {@code top}</li>
 *   <li>{@code liquid}: {@code empty}, {@code black_latex}, {@code white_latex}, {@code goo}</li>
 *   <li>{@code facing}: {@code north}, {@code south}, {@code east}, {@code west}</li>
 * </ul>
 *
 * <p>Features hollow open-top collision geometry so players and mobs can fall inside every tank
 * tier, coating them in glossy black ({@code goo_coated_black}) or glossy white
 * ({@code goo_coated_white}) goo matching the stored liquid, playing directional splash SFX,
 * spawning glossy droplets, and applying viscous buoyancy/slowness.
 */
public class LatexTankBlock extends BaseEntityBlock {
    public static final EnumProperty<Direction> FACING = HorizontalDirectionalBlock.FACING;
    public static final EnumProperty<TankPart> PART = EnumProperty.create("part", TankPart.class);
    public static final EnumProperty<TankLiquidProperty> LIQUID = EnumProperty.create("liquid", TankLiquidProperty.class);

    private static final Identifier BLACK_BUCKET_ID = ModIdsV2.id(ModIdsV2.BLACK_LIQUID_LATEX_BUCKET);
    private static final Identifier WHITE_BUCKET_ID = ModIdsV2.id(ModIdsV2.WHITE_LIQUID_LATEX_BUCKET);
    private static final Identifier GOO_BUCKET_ID = ModIdsV2.id(ModIdsV2.LIQUID_GOO_BUCKET);
    private static final Identifier V1_LATEX_BUCKET_ID = ModIds.id(ModIds.LIQUID_LATEX_BUCKET);
    private static final Identifier EFFECT_GOO_BLACK_ID = ModIdsV2.id(ModIdsV2.GOO_COATED_BLACK);
    private static final Identifier EFFECT_GOO_WHITE_ID = ModIdsV2.id(ModIdsV2.GOO_COATED_WHITE);

    private static final VoxelShape OUTLINE_SHAPE = Block.box(1.0, 0.0, 1.0, 15.0, 16.0, 15.0);
    private static final VoxelShape FLOOR_SHAPE = Block.box(1.0, 0.0, 1.0, 15.0, 2.0, 15.0);
    private static final VoxelShape WALL_NORTH = Block.box(1.0, 0.0, 1.0, 15.0, 16.0, 2.5);
    private static final VoxelShape WALL_SOUTH = Block.box(1.0, 0.0, 13.5, 15.0, 16.0, 15.0);
    private static final VoxelShape WALL_WEST = Block.box(1.0, 0.0, 2.5, 2.5, 16.0, 13.5);
    private static final VoxelShape WALL_EAST = Block.box(13.5, 0.0, 2.5, 15.0, 16.0, 13.5);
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
                .setValue(LIQUID, TankLiquidProperty.EMPTY));
    }

    public LatexTankTier getTier() {
        return tier;
    }

    @Override
    protected RenderShape getRenderShape(BlockState state) {
        return RenderShape.MODEL;
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, PART, LIQUID);
    }

    @Override
    public BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        TankPart part = computeVerticalPart(level, pos);
        TankLiquidProperty liquid = TankLiquidProperty.EMPTY;
        if (level.getBlockState(pos.below()).is(this)
                && level.getBlockEntity(pos.below()) instanceof LatexTankBlockEntity belowTank) {
            liquid = TankLiquidProperty.fromContract(belowTank.getLiquidType());
        }
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(PART, part)
                .setValue(LIQUID, liquid);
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
        if (direction == Direction.UP || direction == Direction.DOWN) {
            return state.setValue(PART, computeVerticalPart(level, pos));
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    private TankPart computeVerticalPart(LevelReader level, BlockPos pos) {
        boolean sameBelow = level.getBlockState(pos.below()).is(this);
        boolean sameAbove = level.getBlockState(pos.above()).is(this);
        if (sameBelow && sameAbove) {
            return TankPart.MIDDLE;
        }
        if (sameBelow) {
            return TankPart.TOP;
        }
        if (sameAbove) {
            return TankPart.BOTTOM;
        }
        return TankPart.SINGLE;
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
        return OUTLINE_SHAPE;
    }

    @Override
    protected VoxelShape getCollisionShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        // Hollow open-top basin so players and mobs can fall inside every tank tier!
        // Adjacent same-tier horizontal blocks merge their interior cavity for 2x2x3 / 3x3x4 vats.
        TankPart part = state.getValue(PART);
        VoxelShape shape = (part == TankPart.SINGLE || part == TankPart.BOTTOM) ? FLOOR_SHAPE : Shapes.empty();
        if (!level.getBlockState(pos.north()).is(this)) {
            shape = Shapes.or(shape, WALL_NORTH);
        }
        if (!level.getBlockState(pos.south()).is(this)) {
            shape = Shapes.or(shape, WALL_SOUTH);
        }
        if (!level.getBlockState(pos.west()).is(this)) {
            shape = Shapes.or(shape, WALL_WEST);
        }
        if (!level.getBlockState(pos.east()).is(this)) {
            shape = Shapes.or(shape, WALL_EAST);
        }
        return shape;
    }

    @Override
    public @Nullable BlockEntity newBlockEntity(BlockPos pos, BlockState state) {
        return new LatexTankBlockEntity(pos, state);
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

        // 1. Pour filled bucket into tank
        TankLiquidType bucketLiquid = resolveBucketLiquid(stack);
        if (bucketLiquid != TankLiquidType.EMPTY) {
            if (!controller.getTier().canAcceptBucket(controller.getLiquidType(), controller.getFillAmount(), bucketLiquid)) {
                return InteractionResult.CONSUME;
            }
            if (!level.isClientSide()) {
                int inserted = controller.fillLiquid(bucketLiquid, LatexV2Contracts.BUCKET_VOLUME_MB);
                if (inserted >= LatexV2Contracts.BUCKET_VOLUME_MB) {
                    if (!player.getAbilities().instabuild) {
                        stack.shrink(1);
                        ItemStack emptyBucket = new ItemStack(Items.BUCKET);
                        if (!player.getInventory().add(emptyBucket)) {
                            Containers.dropItemStack(level, player.getX(), player.getY(), player.getZ(), emptyBucket);
                        }
                    }
                    playSplashSound(level, pos, bucketLiquid, 0.85F);
                    spawnSplashParticles(level, pos, bucketLiquid, 12);
                }
            }
            return InteractionResult.SUCCESS;
        }

        // 2. Scoop 1,000 mB out with an empty bucket
        if (stack.is(Items.BUCKET)) {
            TankLiquidType stored = controller.getLiquidType();
            if (!controller.getTier().canFillEmptyBucket(stored, controller.getFillAmount())) {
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
                        stack.shrink(1);
                        ItemStack filled = new ItemStack(filledBucketItem);
                        if (!player.getInventory().add(filled)) {
                            Containers.dropItemStack(level, player.getX(), player.getY(), player.getZ(), filled);
                        }
                    }
                    playSplashSound(level, pos, stored, 0.75F);
                    spawnSplashParticles(level, pos, stored, 8);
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

        // Viscous immersion physics: cushion fall, apply thick drag + gentle buoyancy
        entity.resetFallDistance();
        entity.makeStuckInBlock(state, VISCOUS_STUCK_MULTIPLIER);
        Vec3 vel = entity.getDeltaMovement();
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
            if (controller.tryConsumeSplashCooldown(level.getGameTime(), 18)) {
                playSplashSound(level, pos, liquid, 0.95F);
                spawnSplashParticles(level, pos, liquid, 18);
            }
        }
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
        if (BLACK_BUCKET_ID.equals(key) || V1_LATEX_BUCKET_ID.equals(key)) {
            return TankLiquidType.BLACK_LATEX;
        }
        if (WHITE_BUCKET_ID.equals(key)) {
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
        // Fallback to v1 liquid_latex_bucket for black latex if v2 fluid module isn't loaded
        if (liquid == TankLiquidType.BLACK_LATEX) {
            return BuiltInRegistries.ITEM.get(V1_LATEX_BUCKET_ID).map(Holder.Reference::value).orElse(null);
        }
        return null;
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

    private static void spawnSplashParticles(Level level, BlockPos pos, TankLiquidType liquid, int count) {
        if (!(level instanceof ServerLevel serverLevel)) {
            return;
        }
        DustParticleOptions particle = new DustParticleOptions(liquid.rgbColor(), 1.35F);
        serverLevel.sendParticles(
                particle,
                pos.getX() + 0.5,
                pos.getY() + 0.75,
                pos.getZ() + 0.5,
                count,
                0.28,
                0.35,
                0.28,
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
