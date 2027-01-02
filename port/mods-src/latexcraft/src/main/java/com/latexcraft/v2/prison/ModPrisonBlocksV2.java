package com.latexcraft.v2.prison;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.List;
import java.util.function.Function;
import java.util.function.Supplier;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockSetType;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Registers all 18 LatexCraft v2.0 Padded Cell, Prison, Containment, Industrial Fortress, Portal
 * Frame, Leviathan Altar, and Restraint Structural blocks (plus matching {@link BlockItem}s and the
 * {@link LeviathanAltarBlockEntity} type).
 *
 * <p>Registered into mod initialization via {@link #init()} and {@link #register(IEventBus)}.
 */
public final class ModPrisonBlocksV2 {
    /** Clamped ergonomic bounds for {@link ModSoundsV2#GRATE_CLANK} playback. */
    public static final float GRATE_MIN_VOLUME = 0.05F;
    public static final float GRATE_MAX_VOLUME = 0.72F;
    public static final float GRATE_MIN_PITCH = 0.65F;
    public static final float GRATE_MAX_PITCH = 1.35F;
    public static final float GRATE_STEP_VOLUME = 0.24F;
    public static final int GRATE_STEP_INTERVAL_TICKS = 9;
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIdsV2.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);
    public static final DeferredRegister<BlockEntityType<?>> BLOCK_ENTITIES =
            DeferredRegister.create(Registries.BLOCK_ENTITY_TYPE, ModIdsV2.MOD_ID);

    /** Canonical list of all 18 block IDs owned by this module. */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            ModIdsV2.PADDED_CELL_WALL,
            ModIdsV2.PADDED_CELL_FLOOR,
            ModIdsV2.PADDED_CELL_DOOR,
            ModIdsV2.LATEX_PRISON_BARS,
            ModIdsV2.RUBBER_PRISON_BARS,
            ModIdsV2.STEEL_PRISON_BARS,
            ModIdsV2.REINFORCED_PRISON_WALL,
            ModIdsV2.REINFORCED_PRISON_DOOR,
            ModIdsV2.CONTAINMENT_GLASS,
            ModIdsV2.INDUSTRIAL_STEEL_PILLAR,
            ModIdsV2.INDUSTRIAL_CATWALK,
            ModIdsV2.CAUTION_TRIM_BLOCK,
            ModIdsV2.DRAIN_GRATE,
            ModIdsV2.CELL_LIGHT_STRIP,
            ModIdsV2.VULCANIZED_PORTAL_FRAME,
            ModIdsV2.LEVIATHAN_ALTAR,
            ModIdsV2.RUBBER_CAGE,
            ModIdsV2.RUBBER_STAKE
    );

    /** Heavy quiet latch for padded cell security doors (hand-operable, wind-charge resistant). */
    public static final BlockSetType PADDED_CELL_BLOCK_SET = new BlockSetType(
            true,
            false,
            false,
            BlockSetType.PressurePlateSensitivity.MOBS,
            BlockSoundSets.WOOL,
            SoundEvents.COPPER_DOOR_CLOSE,
            SoundEvents.COPPER_DOOR_OPEN,
            SoundEvents.COPPER_TRAPDOOR_CLOSE,
            SoundEvents.COPPER_TRAPDOOR_OPEN,
            SoundEvents.METAL_PRESSURE_PLATE_CLICK_OFF,
            SoundEvents.METAL_PRESSURE_PLATE_CLICK_ON,
            SoundEvents.STONE_BUTTON_CLICK_OFF,
            SoundEvents.STONE_BUTTON_CLICK_ON
    );

    /** Armored steel containment door set (hand + redstone operable, blast/wind-charge resistant). */
    public static final BlockSetType REINFORCED_PRISON_BLOCK_SET = new BlockSetType(
            true,
            false,
            false,
            BlockSetType.PressurePlateSensitivity.MOBS,
            BlockSoundSets.NETHERITE_BLOCK,
            SoundEvents.IRON_DOOR_CLOSE,
            SoundEvents.IRON_DOOR_OPEN,
            SoundEvents.IRON_TRAPDOOR_CLOSE,
            SoundEvents.IRON_TRAPDOOR_OPEN,
            SoundEvents.METAL_PRESSURE_PLATE_CLICK_OFF,
            SoundEvents.METAL_PRESSURE_PLATE_CLICK_ON,
            SoundEvents.STONE_BUTTON_CLICK_OFF,
            SoundEvents.STONE_BUTTON_CLICK_ON
    );

    // -------------------------------------------------------------------------
    // Padded Cell Suite (3)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<PaddedCellWallBlock> PADDED_CELL_WALL = registerBlock(
            ModIdsV2.PADDED_CELL_WALL,
            PaddedCellWallBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.QUARTZ)
                    .strength(2.5F, 18.0F)
                    .speedFactor(PaddedCellWallBlock.SPEED_FACTOR)
                    .sound(BlockSoundSets.WOOL)
    );

    public static final DeferredBlock<PaddedCellFloorBlock> PADDED_CELL_FLOOR = registerBlock(
            ModIdsV2.PADDED_CELL_FLOOR,
            PaddedCellFloorBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.QUARTZ)
                    .strength(2.5F, 18.0F)
                    .bounceRestitution(PaddedCellFloorBlock.BOUNCE_RESTITUTION)
                    .sound(BlockSoundSets.WOOL)
    );

    public static final DeferredBlock<DoorBlock> PADDED_CELL_DOOR = registerBlock(
            ModIdsV2.PADDED_CELL_DOOR,
            props -> nonOccludingDoor(PADDED_CELL_BLOCK_SET, props),
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.QUARTZ)
                    .strength(4.0F, 18.0F)
                    .noOcclusion()
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.WOOL)
    );

    // -------------------------------------------------------------------------
    // Prison Bars Suite (3)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<LatexPrisonBarsBlock> LATEX_PRISON_BARS = registerBlock(
            ModIdsV2.LATEX_PRISON_BARS,
            LatexPrisonBarsBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(5.0F, 10.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.METAL)
    );

    public static final DeferredBlock<IronBarsBlock> RUBBER_PRISON_BARS = registerBlock(
            ModIdsV2.RUBBER_PRISON_BARS,
            props -> nonOccludingBars(props, 0.88F),
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_GRAY)
                    .strength(5.5F, 12.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.COPPER)
    );

    public static final DeferredBlock<IronBarsBlock> STEEL_PRISON_BARS = registerBlock(
            ModIdsV2.STEEL_PRISON_BARS,
            props -> nonOccludingBars(props, 1.06F),
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(10.0F, 24.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.NETHERITE_BLOCK)
    );

    // -------------------------------------------------------------------------
    // Fortress & Containment Architecture (8)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<Block> REINFORCED_PRISON_WALL = registerBlock(
            ModIdsV2.REINFORCED_PRISON_WALL,
            Block::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(14.0F, 60.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.NETHERITE_BLOCK)
    );

    public static final DeferredBlock<DoorBlock> REINFORCED_PRISON_DOOR = registerBlock(
            ModIdsV2.REINFORCED_PRISON_DOOR,
            props -> nonOccludingDoor(REINFORCED_PRISON_BLOCK_SET, props),
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(12.0F, 50.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.NETHERITE_BLOCK)
    );

    public static final DeferredBlock<ContainmentGlassBlock> CONTAINMENT_GLASS = registerBlock(
            ModIdsV2.CONTAINMENT_GLASS,
            ContainmentGlassBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_LIGHT_BLUE)
                    .strength(ContainmentGlassBlock.HARDNESS, ContainmentGlassBlock.BLAST_RESISTANCE)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.GLASS)
                    .isValidSpawn((state, level, pos, entityType) -> false)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    public static final DeferredBlock<RotatedPillarBlock> INDUSTRIAL_STEEL_PILLAR = registerBlock(
            ModIdsV2.INDUSTRIAL_STEEL_PILLAR,
            ModPrisonBlocksV2::nonOccludingPillar,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(10.0F, 32.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.NETHERITE_BLOCK)
    );

    public static final DeferredBlock<IndustrialCatwalkBlock> INDUSTRIAL_CATWALK = registerBlock(
            ModIdsV2.INDUSTRIAL_CATWALK,
            IndustrialCatwalkBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(6.0F, 16.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.COPPER_GRATE)
                    .isValidSpawn((state, level, pos, entityType) -> false)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    public static final DeferredBlock<Block> CAUTION_TRIM_BLOCK = registerBlock(
            ModIdsV2.CAUTION_TRIM_BLOCK,
            ModPrisonBlocksV2::nonOccludingBlock,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_YELLOW)
                    .strength(6.0F, 18.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.STONE)
    );

    public static final DeferredBlock<DrainGrateBlock> DRAIN_GRATE = registerBlock(
            ModIdsV2.DRAIN_GRATE,
            DrainGrateBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(5.0F, 14.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.COPPER_GRATE)
                    .isValidSpawn((state, level, pos, entityType) -> false)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    public static final DeferredBlock<CellLightStripBlock> CELL_LIGHT_STRIP = registerBlock(
            ModIdsV2.CELL_LIGHT_STRIP,
            CellLightStripBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_CYAN)
                    .strength(3.0F, 10.0F)
                    .noOcclusion()
                    .lightLevel(state -> CellLightStripBlock.LIGHT_LEVEL)
                    .sound(BlockSoundSets.GLASS)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    // -------------------------------------------------------------------------
    // Portal Frame, Boss Altar & Structural Restraint Blocks (4)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<VulcanizedPortalFrameBlock> VULCANIZED_PORTAL_FRAME = registerBlock(
            ModIdsV2.VULCANIZED_PORTAL_FRAME,
            VulcanizedPortalFrameBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(20.0F, 1200.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .pushReaction(PushReaction.IMMOVEABLE)
                    .lightLevel(state -> VulcanizedPortalFrameBlock.SUBTLE_LIGHT_LEVEL)
                    .sound(BlockSoundSets.NETHERITE_BLOCK)
    );

    public static final DeferredBlock<LeviathanAltarBlock> LEVIATHAN_ALTAR = registerBlock(
            ModIdsV2.LEVIATHAN_ALTAR,
            LeviathanAltarBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(15.0F, 1200.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .pushReaction(PushReaction.IMMOVEABLE)
                    .lightLevel(state -> state.getValue(LeviathanAltarBlock.ACTIVATED)
                            ? LeviathanAltarBlock.ACTIVATED_LIGHT_LEVEL
                            : LeviathanAltarBlock.IDLE_LIGHT_LEVEL)
                    .sound(BlockSoundSets.NETHERITE_BLOCK)
    );

    public static final DeferredBlock<RubberCageBlock> RUBBER_CAGE = registerBlock(
            ModIdsV2.RUBBER_CAGE,
            RubberCageBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(6.0F, 16.0F)
                    .noOcclusion()
                    .sound(BlockSoundSets.NETHERITE_BLOCK)
                    .isValidSpawn((state, level, pos, entityType) -> false)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    public static final DeferredBlock<RubberStakeBlock> RUBBER_STAKE = registerBlock(
            ModIdsV2.RUBBER_STAKE,
            RubberStakeBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(4.0F, 10.0F)
                    .noOcclusion()
                    .sound(BlockSoundSets.METAL)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    // -------------------------------------------------------------------------
    // BlockEntityType (Leviathan Altar)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<LeviathanAltarBlockEntity>> LEVIATHAN_ALTAR_BE =
            BLOCK_ENTITIES.register(
                    ModIdsV2.BE_LEVIATHAN_ALTAR,
                    () -> new BlockEntityType<>(LeviathanAltarBlockEntity::new, LEVIATHAN_ALTAR.get())
            );

    // -------------------------------------------------------------------------
    // Matching BlockItems (18)
    // -------------------------------------------------------------------------

    public static final DeferredItem<BlockItem> PADDED_CELL_WALL_ITEM = registerItem(PADDED_CELL_WALL);
    public static final DeferredItem<BlockItem> PADDED_CELL_FLOOR_ITEM = registerItem(PADDED_CELL_FLOOR);
    public static final DeferredItem<BlockItem> PADDED_CELL_DOOR_ITEM = registerItem(PADDED_CELL_DOOR);
    public static final DeferredItem<BlockItem> LATEX_PRISON_BARS_ITEM = registerItem(LATEX_PRISON_BARS);
    public static final DeferredItem<BlockItem> RUBBER_PRISON_BARS_ITEM = registerItem(RUBBER_PRISON_BARS);
    public static final DeferredItem<BlockItem> STEEL_PRISON_BARS_ITEM = registerItem(STEEL_PRISON_BARS);
    public static final DeferredItem<BlockItem> REINFORCED_PRISON_WALL_ITEM = registerItem(REINFORCED_PRISON_WALL);
    public static final DeferredItem<BlockItem> REINFORCED_PRISON_DOOR_ITEM = registerItem(REINFORCED_PRISON_DOOR);
    public static final DeferredItem<BlockItem> CONTAINMENT_GLASS_ITEM = registerItem(CONTAINMENT_GLASS);
    public static final DeferredItem<BlockItem> INDUSTRIAL_STEEL_PILLAR_ITEM = registerItem(INDUSTRIAL_STEEL_PILLAR);
    public static final DeferredItem<BlockItem> INDUSTRIAL_CATWALK_ITEM = registerItem(INDUSTRIAL_CATWALK);
    public static final DeferredItem<BlockItem> CAUTION_TRIM_BLOCK_ITEM = registerItem(CAUTION_TRIM_BLOCK);
    public static final DeferredItem<BlockItem> DRAIN_GRATE_ITEM = registerItem(DRAIN_GRATE);
    public static final DeferredItem<BlockItem> CELL_LIGHT_STRIP_ITEM = registerItem(CELL_LIGHT_STRIP);
    public static final DeferredItem<BlockItem> VULCANIZED_PORTAL_FRAME_ITEM = registerItem(VULCANIZED_PORTAL_FRAME);
    public static final DeferredItem<BlockItem> LEVIATHAN_ALTAR_ITEM = registerItem(LEVIATHAN_ALTAR);
    public static final DeferredItem<BlockItem> RUBBER_CAGE_ITEM = registerItem(RUBBER_CAGE);
    public static final DeferredItem<BlockItem> RUBBER_STAKE_ITEM = registerItem(RUBBER_STAKE);

    private ModPrisonBlocksV2() {}

    private static <B extends Block> DeferredBlock<B> registerBlock(
            String id,
            Function<BlockBehaviour.Properties, B> factory,
            Supplier<BlockBehaviour.Properties> properties
    ) {
        return BLOCKS.registerBlock(id, factory, properties);
    }

    private static DeferredItem<BlockItem> registerItem(DeferredBlock<? extends Block> block) {
        return ITEMS.registerSimpleBlockItem(block);
    }

    private static Block nonOccludingBlock(BlockBehaviour.Properties properties) {
        return new Block(properties) {
            @Override
            protected VoxelShape getOcclusionShape(BlockState state) {
                return Shapes.empty();
            }

            @Override
            protected boolean useShapeForLightOcclusion(BlockState state) {
                return false;
            }
        };
    }

    private static RotatedPillarBlock nonOccludingPillar(BlockBehaviour.Properties properties) {
        return new RotatedPillarBlock(properties) {
            @Override
            protected VoxelShape getOcclusionShape(BlockState state) {
                return Shapes.empty();
            }

            @Override
            protected boolean useShapeForLightOcclusion(BlockState state) {
                return false;
            }
        };
    }

    private static DoorBlock nonOccludingDoor(BlockSetType blockSet, BlockBehaviour.Properties properties) {
        return new DoorBlock(blockSet, properties) {
            @Override
            protected VoxelShape getOcclusionShape(BlockState state) {
                return Shapes.empty();
            }

            @Override
            protected boolean useShapeForLightOcclusion(BlockState state) {
                return false;
            }
        };
    }

    private static IronBarsBlock nonOccludingBars(BlockBehaviour.Properties properties, float basePitch) {
        return new IronBarsBlock(properties) {
            @Override
            protected VoxelShape getOcclusionShape(BlockState state) {
                return Shapes.empty();
            }

            @Override
            protected boolean useShapeForLightOcclusion(BlockState state) {
                return false;
            }

            @Override
            public void setPlacedBy(
                    Level level,
                    BlockPos pos,
                    BlockState state,
                    @Nullable LivingEntity placer,
                    ItemStack stack
            ) {
                super.setPlacedBy(level, pos, state, placer, stack);
                playGrateClank(level, pos, 0.52F, basePitch);
            }

            @Override
            protected void attack(BlockState state, Level level, BlockPos pos, Player player) {
                super.attack(state, level, pos, player);
                playGrateClank(level, pos, 0.36F, basePitch);
            }

            @Override
            protected InteractionResult useWithoutItem(
                    BlockState state,
                    Level level,
                    BlockPos pos,
                    Player player,
                    BlockHitResult hitResult
            ) {
                if (!player.isSecondaryUseActive()) {
                    playGrateClank(level, pos, 0.30F, basePitch);
                    return InteractionResult.SUCCESS;
                }
                return super.useWithoutItem(state, level, pos, player, hitResult);
            }

            @Override
            public void stepOn(Level level, BlockPos pos, BlockState state, Entity entity) {
                super.stepOn(level, pos, state, entity);
                playGrateStepClank(level, pos, entity, basePitch);
            }
        };
    }

    /** Clamps grate clank volume into a crisp, non-harsh ergonomic range. */
    public static float clampGrateVolume(float volume) {
        return Math.max(GRATE_MIN_VOLUME, Math.min(GRATE_MAX_VOLUME, volume));
    }

    /** Clamps grate clank pitch into a crisp, natural metallic range. */
    public static float clampGratePitch(float pitch) {
        return Math.max(GRATE_MIN_PITCH, Math.min(GRATE_MAX_PITCH, pitch));
    }

    /** Plays the studio {@link ModSoundsV2#GRATE_CLANK} SFX with subtle pitch variation on server. */
    public static void playGrateClank(Level level, BlockPos pos, float volume, float basePitch) {
        if (level.isClientSide()) {
            return;
        }
        float safeVolume = clampGrateVolume(volume);
        float safePitch = clampGratePitch(basePitch + (level.getRandom().nextFloat() - 0.5F) * 0.10F);
        level.playSound(null, pos, ModSoundsV2.GRATE_CLANK.get(), SoundSource.BLOCKS, safeVolume, safePitch);
    }

    /** Throttled metallic grate/catwalk footstep clank for moving living entities. */
    public static void playGrateStepClank(Level level, BlockPos pos, Entity entity, float basePitch) {
        if (level.isClientSide() || !(entity instanceof LivingEntity) || entity.isSpectator()
                || entity.isSteppingCarefully()) {
            return;
        }
        if (entity.getDeltaMovement().horizontalDistanceSqr() > 0.0025
                && LatexSoundThrottle.tryAcquireEntityCooldown(
                        entity,
                        LatexSoundThrottle.CHANNEL_GRATE_STEP_CLANK,
                        LatexSoundThrottle.GRATE_STEP_COOLDOWN_TICKS)) {
            playGrateClank(level, pos, GRATE_STEP_VOLUME, basePitch);
        }
    }

    /** Metallic impact clank when an entity lands on steel grating or catwalks. */
    public static void playGrateFallClank(Level level, BlockPos pos, double fallDistance, float basePitch) {
        if (level.isClientSide() || fallDistance < 1.25) {
            return;
        }
        float volume = clampGrateVolume(0.28F + (float) fallDistance * 0.07F);
        playGrateClank(level, pos, volume, basePitch * 0.94F);
    }

    /** Ensures all 18 blocks, BlockItems, and the Leviathan Altar BlockEntityType are registered. */
    public static void init() {}

    /** Registers all v2 prison/containment DeferredRegisters on the mod event bus. */
    public static void register(IEventBus modEventBus) {
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        BLOCK_ENTITIES.register(modEventBus);
    }
}
