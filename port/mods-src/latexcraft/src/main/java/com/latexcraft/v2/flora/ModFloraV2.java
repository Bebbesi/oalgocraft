package com.latexcraft.v2.flora;

import com.latexcraft.v2.ModIdsV2;
import com.mojang.serialization.MapCodec;
import java.util.List;
import net.minecraft.core.registries.Registries;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.levelgen.feature.Feature;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Registry module for all 14 Wave 1 Latex Dimension giant-tree, flora, vine, crystal, and rock
 * blocks + matching BlockItems and custom Wave 2 hero procedural tree features
 * ({@code com.latexcraft.v2.flora}).
 *
 * <p>Call {@link #register(IEventBus)} from {@code ModRegistries.registerAll(modEventBus)}.
 */
public final class ModFloraV2 {
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIdsV2.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);
    public static final DeferredRegister<MapCodec<? extends Feature>> FEATURE_TYPES =
            DeferredRegister.create(Registries.FEATURE_TYPE, ModIdsV2.MOD_ID);

    // -------------------------------------------------------------------------
    // Canonical Block / Item IDs (14)
    // -------------------------------------------------------------------------
    public static final String CHROME_LATEX_LOG_ID = "chrome_latex_log";
    public static final String CHROME_LATEX_LEAVES_ID = "chrome_latex_leaves";
    public static final String CRIMSON_RESIN_LOG_ID = "crimson_resin_log";
    public static final String CRIMSON_RESIN_LEAVES_ID = "crimson_resin_leaves";
    public static final String RUBBER_BUSH_ID = "rubber_bush";
    public static final String GLOWING_RESIN_BUSH_ID = "glowing_resin_bush";
    public static final String GIANT_LATEX_MUSHROOM_STEM_ID = "giant_latex_mushroom_stem";
    public static final String GIANT_LATEX_MUSHROOM_CAP_ID = "giant_latex_mushroom_cap";
    public static final String HANGING_GOO_TENDRIL_ID = "hanging_goo_tendril";
    public static final String METALLIC_FERN_ID = "metallic_fern";
    public static final String GLOSSY_TALL_GRASS_ID = "glossy_tall_grass";
    public static final String RESIN_LOTUS_ID = "resin_lotus";
    public static final String ROSE_CRYSTAL_SPIRE_ID = "rose_crystal_spire";
    public static final String RUBBER_BOULDER_ID = "rubber_boulder";

    public static final List<String> FLORA_BLOCK_IDS = List.of(
            CHROME_LATEX_LOG_ID,
            CHROME_LATEX_LEAVES_ID,
            CRIMSON_RESIN_LOG_ID,
            CRIMSON_RESIN_LEAVES_ID,
            RUBBER_BUSH_ID,
            GLOWING_RESIN_BUSH_ID,
            GIANT_LATEX_MUSHROOM_STEM_ID,
            GIANT_LATEX_MUSHROOM_CAP_ID,
            HANGING_GOO_TENDRIL_ID,
            METALLIC_FERN_ID,
            GLOSSY_TALL_GRASS_ID,
            RESIN_LOTUS_ID,
            ROSE_CRYSTAL_SPIRE_ID,
            RUBBER_BOULDER_ID
    );

    private static final VoxelShape CRYSTAL_SPIRE_SHAPE = Block.box(2.5, 0.0, 2.5, 13.5, 15.0, 13.5);
    private static final VoxelShape RUBBER_BOULDER_SHAPE = Block.box(1.0, 0.0, 1.0, 15.0, 10.5, 15.0);

    // -------------------------------------------------------------------------
    // Blocks (14)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<RotatedPillarBlock> CHROME_LATEX_LOG =
            BLOCKS.registerBlock(
                    CHROME_LATEX_LOG_ID,
                    RotatedPillarBlock::new,
                    props -> props
                            .mapColor(MapColor.METAL)
                            .strength(2.8F, 4.0F)
                            .sound(BlockSoundSets.WOOD)
            );

    public static final DeferredBlock<LatexCanopyLeavesBlock> CHROME_LATEX_LEAVES =
            BLOCKS.registerBlock(
                    CHROME_LATEX_LEAVES_ID,
                    props -> new LatexCanopyLeavesBlock(0xC97AC4, 0.72F, 16, props),
                    props -> props
                            .mapColor(MapColor.COLOR_PURPLE)
                            .strength(0.25F)
                            .randomTicks()
                            .sound(BlockSoundSets.AZALEA_LEAVES)
                            .noOcclusion()
                            .pushReaction(PushReaction.POPPED)
            );

    public static final DeferredBlock<RotatedPillarBlock> CRIMSON_RESIN_LOG =
            BLOCKS.registerBlock(
                    CRIMSON_RESIN_LOG_ID,
                    RotatedPillarBlock::new,
                    props -> props
                            .mapColor(MapColor.CRIMSON_STEM)
                            .strength(2.5F, 3.5F)
                            .lightLevel(state -> 3)
                            .sound(BlockSoundSets.NETHER_WOOD)
            );

    public static final DeferredBlock<LatexCanopyLeavesBlock> CRIMSON_RESIN_LEAVES =
            BLOCKS.registerBlock(
                    CRIMSON_RESIN_LEAVES_ID,
                    props -> new LatexCanopyLeavesBlock(0xF06A8A, 0.75F, 14, props),
                    props -> props
                            .mapColor(MapColor.COLOR_RED)
                            .strength(0.25F)
                            .randomTicks()
                            .lightLevel(state -> 7)
                            .sound(BlockSoundSets.FLOWERING_AZALEA)
                            .noOcclusion()
                            .pushReaction(PushReaction.POPPED)
            );

    public static final DeferredBlock<RubberBushBlock> RUBBER_BUSH =
            BLOCKS.registerBlock(
                    RUBBER_BUSH_ID,
                    props -> new RubberBushBlock(false, props),
                    props -> props
                            .mapColor(MapColor.COLOR_BLACK)
                            .noCollision()
                            .noOcclusion()
                            .strength(0.3F)
                            .sound(BlockSoundSets.AZALEA)
                            .pushReaction(PushReaction.POPPED)
            );

    public static final DeferredBlock<RubberBushBlock> GLOWING_RESIN_BUSH =
            BLOCKS.registerBlock(
                    GLOWING_RESIN_BUSH_ID,
                    props -> new RubberBushBlock(true, props),
                    props -> props
                            .mapColor(MapColor.COLOR_PINK)
                            .noCollision()
                            .noOcclusion()
                            .strength(0.3F)
                            .lightLevel(state -> 10)
                            .sound(BlockSoundSets.FLOWERING_AZALEA)
                            .pushReaction(PushReaction.POPPED)
            );

    public static final DeferredBlock<RotatedPillarBlock> GIANT_LATEX_MUSHROOM_STEM =
            BLOCKS.registerBlock(
                    GIANT_LATEX_MUSHROOM_STEM_ID,
                    RotatedPillarBlock::new,
                    props -> props
                            .mapColor(MapColor.QUARTZ)
                            .strength(1.2F, 2.0F)
                            .sound(BlockSoundSets.WOOD)
            );

    public static final DeferredBlock<Block> GIANT_LATEX_MUSHROOM_CAP =
            BLOCKS.registerBlock(
                    GIANT_LATEX_MUSHROOM_CAP_ID,
                    Block::new,
                    props -> props
                            .mapColor(MapColor.COLOR_MAGENTA)
                            .strength(1.0F, 1.5F)
                            .lightLevel(state -> 8)
                            .sound(BlockSoundSets.SHROOMLIGHT)
            );

    public static final DeferredBlock<HangingGooTendrilBlock> HANGING_GOO_TENDRIL =
            BLOCKS.registerBlock(
                    HANGING_GOO_TENDRIL_ID,
                    HangingGooTendrilBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_MAGENTA)
                            .noCollision()
                            .noOcclusion()
                            .instabreak()
                            .lightLevel(state -> state.getValue(HangingGooTendrilBlock.TIP) ? 7 : 3)
                            .sound(BlockSoundSets.WEEPING_VINES)
                            .pushReaction(PushReaction.POPPED)
            );

    public static final DeferredBlock<LatexPlantBlock> METALLIC_FERN =
            BLOCKS.registerBlock(
                    METALLIC_FERN_ID,
                    LatexPlantBlock::new,
                    props -> props
                            .mapColor(MapColor.METAL)
                            .noCollision()
                            .noOcclusion()
                            .instabreak()
                            .sound(BlockSoundSets.GRASS)
                            .pushReaction(PushReaction.POPPED)
            );

    public static final DeferredBlock<LatexPlantBlock> GLOSSY_TALL_GRASS =
            BLOCKS.registerBlock(
                    GLOSSY_TALL_GRASS_ID,
                    LatexPlantBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_BLACK)
                            .noCollision()
                            .noOcclusion()
                            .instabreak()
                            .sound(BlockSoundSets.GRASS)
                            .pushReaction(PushReaction.POPPED)
            );

    public static final DeferredBlock<ResinLotusBlock> RESIN_LOTUS =
            BLOCKS.registerBlock(
                    RESIN_LOTUS_ID,
                    ResinLotusBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_PINK)
                            .noOcclusion()
                            .instabreak()
                            .lightLevel(state -> 6)
                            .sound(BlockSoundSets.LILY_PAD)
                            .pushReaction(PushReaction.POPPED)
            );

    public static final DeferredBlock<SculptedNaturalPropBlock> ROSE_CRYSTAL_SPIRE =
            BLOCKS.registerBlock(
                    ROSE_CRYSTAL_SPIRE_ID,
                    props -> new SculptedNaturalPropBlock(CRYSTAL_SPIRE_SHAPE, true, props),
                    props -> props
                            .mapColor(MapColor.COLOR_PINK)
                            .strength(2.8F, 8.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> 12)
                            .sound(BlockSoundSets.AMETHYST_CLUSTER)
                            .pushReaction(PushReaction.POPPED)
            );

    public static final DeferredBlock<SculptedNaturalPropBlock> RUBBER_BOULDER =
            BLOCKS.registerBlock(
                    RUBBER_BOULDER_ID,
                    props -> new SculptedNaturalPropBlock(RUBBER_BOULDER_SHAPE, false, props),
                    props -> props
                            .mapColor(MapColor.DEEPSLATE)
                            .strength(2.2F, 6.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .sound(BlockSoundSets.DEEPSLATE)
            );

    // -------------------------------------------------------------------------
    // BlockItems (14)
    // -------------------------------------------------------------------------
    public static final DeferredItem<BlockItem> CHROME_LATEX_LOG_ITEM =
            ITEMS.registerSimpleBlockItem(CHROME_LATEX_LOG);
    public static final DeferredItem<BlockItem> CHROME_LATEX_LEAVES_ITEM =
            ITEMS.registerSimpleBlockItem(CHROME_LATEX_LEAVES);
    public static final DeferredItem<BlockItem> CRIMSON_RESIN_LOG_ITEM =
            ITEMS.registerSimpleBlockItem(CRIMSON_RESIN_LOG);
    public static final DeferredItem<BlockItem> CRIMSON_RESIN_LEAVES_ITEM =
            ITEMS.registerSimpleBlockItem(CRIMSON_RESIN_LEAVES);
    public static final DeferredItem<BlockItem> RUBBER_BUSH_ITEM =
            ITEMS.registerSimpleBlockItem(RUBBER_BUSH);
    public static final DeferredItem<BlockItem> GLOWING_RESIN_BUSH_ITEM =
            ITEMS.registerSimpleBlockItem(GLOWING_RESIN_BUSH);
    public static final DeferredItem<BlockItem> GIANT_LATEX_MUSHROOM_STEM_ITEM =
            ITEMS.registerSimpleBlockItem(GIANT_LATEX_MUSHROOM_STEM);
    public static final DeferredItem<BlockItem> GIANT_LATEX_MUSHROOM_CAP_ITEM =
            ITEMS.registerSimpleBlockItem(GIANT_LATEX_MUSHROOM_CAP);
    public static final DeferredItem<BlockItem> HANGING_GOO_TENDRIL_ITEM =
            ITEMS.registerSimpleBlockItem(HANGING_GOO_TENDRIL);
    public static final DeferredItem<BlockItem> METALLIC_FERN_ITEM =
            ITEMS.registerSimpleBlockItem(METALLIC_FERN);
    public static final DeferredItem<BlockItem> GLOSSY_TALL_GRASS_ITEM =
            ITEMS.registerSimpleBlockItem(GLOSSY_TALL_GRASS);
    public static final DeferredItem<ResinLotusBlockItem> RESIN_LOTUS_ITEM =
            ITEMS.registerItem(
                    RESIN_LOTUS_ID,
                    props -> new ResinLotusBlockItem(RESIN_LOTUS.get(), props),
                    props -> props.useBlockDescriptionPrefix()
            );
    public static final DeferredItem<BlockItem> ROSE_CRYSTAL_SPIRE_ITEM =
            ITEMS.registerSimpleBlockItem(ROSE_CRYSTAL_SPIRE);
    public static final DeferredItem<BlockItem> RUBBER_BOULDER_ITEM =
            ITEMS.registerSimpleBlockItem(RUBBER_BOULDER);

    // -------------------------------------------------------------------------
    // Hero Procedural Tree Feature Types (3)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<MapCodec<? extends Feature>, MapCodec<GiantLatexSequoiaFeature>> GIANT_LATEX_SEQUOIA_FEATURE =
            FEATURE_TYPES.register("giant_latex_sequoia", () -> GiantLatexSequoiaFeature.CODEC);
    public static final DeferredHolder<MapCodec<? extends Feature>, MapCodec<WeepingGooWillowFeature>> WEEPING_GOO_WILLOW_FEATURE =
            FEATURE_TYPES.register("weeping_goo_willow", () -> WeepingGooWillowFeature.CODEC);
    public static final DeferredHolder<MapCodec<? extends Feature>, MapCodec<CrimsonResinTreeFeature>> CRIMSON_RESIN_TREE_FEATURE =
            FEATURE_TYPES.register("crimson_resin_tree", () -> CrimsonResinTreeFeature.CODEC);

    private ModFloraV2() {}

    /** Attaches all 14 flora/tree/natural-prop blocks, items, and 3 hero tree feature types to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        FEATURE_TYPES.register(modEventBus);
    }

    /** Ensures static registry holders initialize cleanly. */
    public static void init() {}
}
