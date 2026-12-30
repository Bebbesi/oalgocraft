package com.latexcraft.v2.nature;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.flora.ResinLotusBlockItem;
import java.util.List;
import java.util.function.Function;
import java.util.function.Supplier;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Registers all 26 Phase-3 Latex Dimension natural geology, crystal, geode, exotic flora,
 * bioluminescent plant, sapling, and giant rose mushroom blocks along with their matching
 * {@link BlockItem}s.
 *
 * <p>Suites:
 * <ol>
 *   <li>Geology, Rocks, Geodes &amp; Crystals (12: 8 solid terrain/rock blocks + 4 3D formations)</li>
 *   <li>Exotic Flora, Bioluminescent Plants, Saplings &amp; Giant Rose Mushroom (14: 2 solid
 *       mushroom blocks + 12 non-solid flora/saplings)</li>
 * </ol>
 */
public final class ModNatureExpansionV2 {
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIdsV2.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    /** Canonical list of all 26 block IDs owned by this module. */
    public static final List<String> REGISTERED_BLOCK_IDS = ModIdsV2.NATURE_EXPANSION_BLOCK_IDS;

    private static final VoxelShape PEBBLE_CLUSTER_SHAPE = Block.box(1.0, 0.0, 1.0, 15.0, 2.0, 15.0);
    private static final VoxelShape CHROME_CLUSTER_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 12.0, 14.0);
    private static final VoxelShape CRIMSON_CLUSTER_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 13.0, 14.0);

    private static final VoxelShape BLOSSOM_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 13.0, 14.0);
    private static final VoxelShape CLOVER_CARPET_SHAPE = Block.box(0.0, 0.0, 0.0, 16.0, 1.0, 16.0);
    private static final VoxelShape SPORE_CAP_SHAPE = Block.box(3.0, 0.0, 3.0, 13.0, 10.0, 13.0);
    private static final VoxelShape PITCHER_PLANT_SHAPE = Block.box(2.5, 0.0, 2.5, 13.5, 15.0, 13.5);

    // -------------------------------------------------------------------------
    // 1. Geology, Rocks, Geodes & Crystals (12)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<Block> STRIATED_RUBBER_STRATA = registerBlock(
            ModIdsV2.STRIATED_RUBBER_STRATA,
            Block::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(2.8F, 8.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.DEEPSLATE)
    );

    public static final DeferredBlock<Block> MOSSY_VULCANIZED_COBBLE = registerBlock(
            ModIdsV2.MOSSY_VULCANIZED_COBBLE,
            Block::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(3.0F, 9.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.DEEPSLATE)
    );

    public static final DeferredBlock<Block> RESIN_VEINED_SLATE = registerBlock(
            ModIdsV2.RESIN_VEINED_SLATE,
            Block::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.DEEPSLATE)
                    .strength(3.6F, 10.5F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.DEEPSLATE)
    );

    public static final DeferredBlock<Block> PEARLESCENT_LATEX_SHALE = registerBlock(
            ModIdsV2.PEARLESCENT_LATEX_SHALE,
            Block::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.QUARTZ)
                    .strength(3.1F, 9.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.DEEPSLATE)
    );

    public static final DeferredBlock<Block> CURED_RESIN_AMBER_BLOCK = registerBlock(
            ModIdsV2.CURED_RESIN_AMBER_BLOCK,
            Block::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_ORANGE)
                    .strength(2.6F, 7.5F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.AMETHYST_BLOCK)
    );

    public static final DeferredBlock<Block> AMETHYST_LATEX_GEODE_CORE = registerBlock(
            ModIdsV2.AMETHYST_LATEX_GEODE_CORE,
            Block::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_PURPLE)
                    .strength(3.8F, 11.0F)
                    .requiresCorrectToolForDrops()
                    .lightLevel(state -> 11)
                    .sound(BlockSoundSets.AMETHYST_BLOCK)
    );

    public static final DeferredBlock<Block> GOO_INFUSED_BASALT = registerBlock(
            ModIdsV2.GOO_INFUSED_BASALT,
            Block::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(3.4F, 10.5F)
                    .requiresCorrectToolForDrops()
                    .lightLevel(state -> 7)
                    .sound(BlockSoundSets.BASALT)
    );

    public static final DeferredBlock<CrackedGooVentBlock> CRACKED_GOO_VENT = registerBlock(
            ModIdsV2.CRACKED_GOO_VENT,
            CrackedGooVentBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_PURPLE)
                    .strength(3.2F, 9.5F)
                    .requiresCorrectToolForDrops()
                    .lightLevel(state -> CrackedGooVentBlock.LIGHT_LEVEL)
                    .sound(BlockSoundSets.BASALT)
    );

    public static final DeferredBlock<DrippingLatexStalactiteBlock> DRIPPING_LATEX_STALACTITE = registerBlock(
            ModIdsV2.DRIPPING_LATEX_STALACTITE,
            DrippingLatexStalactiteBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(1.8F, 5.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.POINTED_DRIPSTONE)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    public static final DeferredBlock<GroundFormationBlock> GLOSSY_PEBBLE_CLUSTER = registerBlock(
            ModIdsV2.GLOSSY_PEBBLE_CLUSTER,
            props -> new GroundFormationBlock(PEBBLE_CLUSTER_SHAPE, 0, props),
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(0.6F, 2.0F)
                    .noCollision()
                    .noOcclusion()
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.DEEPSLATE)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    public static final DeferredBlock<GroundFormationBlock> CHROME_MINERAL_CLUSTER = registerBlock(
            ModIdsV2.CHROME_MINERAL_CLUSTER,
            props -> new GroundFormationBlock(CHROME_CLUSTER_SHAPE, 0x9EE8FA, props),
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(2.2F, 6.5F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .lightLevel(state -> 6)
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.AMETHYST_CLUSTER)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    public static final DeferredBlock<GroundFormationBlock> CRIMSON_CRYSTAL_CLUSTER = registerBlock(
            ModIdsV2.CRIMSON_CRYSTAL_CLUSTER,
            props -> new GroundFormationBlock(CRIMSON_CLUSTER_SHAPE, 0xFF6EA0, props),
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_RED)
                    .strength(2.5F, 7.5F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .lightLevel(state -> 10)
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.AMETHYST_CLUSTER)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    // -------------------------------------------------------------------------
    // 2. Exotic Flora, Bioluminescent Plants, Saplings & Giant Rose Mushroom (14)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<RotatedPillarBlock> GIANT_ROSE_MUSHROOM_STEM = registerBlock(
            ModIdsV2.GIANT_ROSE_MUSHROOM_STEM,
            RotatedPillarBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.QUARTZ)
                    .strength(1.2F, 2.0F)
                    .sound(BlockSoundSets.WOOD)
    );

    public static final DeferredBlock<Block> GIANT_ROSE_MUSHROOM_CAP = registerBlock(
            ModIdsV2.GIANT_ROSE_MUSHROOM_CAP,
            Block::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_PINK)
                    .strength(1.0F, 1.5F)
                    .lightLevel(state -> 9)
                    .sound(BlockSoundSets.SHROOMLIGHT)
    );

    public static final DeferredBlock<ExoticLatexPlantBlock> VELVET_RUBBER_BLOSSOM = registerBlock(
            ModIdsV2.VELVET_RUBBER_BLOSSOM,
            props -> new ExoticLatexPlantBlock(BLOSSOM_SHAPE, 0, props),
            () -> floraPlantProps(MapColor.COLOR_MAGENTA, 0)
    );

    public static final DeferredBlock<ExoticLatexPlantBlock> CHROME_ORCHID = registerBlock(
            ModIdsV2.CHROME_ORCHID,
            props -> new ExoticLatexPlantBlock(BLOSSOM_SHAPE, 0, props),
            () -> floraPlantProps(MapColor.METAL, 0)
    );

    public static final DeferredBlock<ExoticLatexPlantBlock> LUMINOUS_GOO_BELL = registerBlock(
            ModIdsV2.LUMINOUS_GOO_BELL,
            props -> new ExoticLatexPlantBlock(BLOSSOM_SHAPE, 0xFF84D6, props),
            () -> floraPlantProps(MapColor.COLOR_PINK, 11)
    );

    public static final DeferredBlock<SpiralLatexVineBlock> SPIRAL_LATEX_VINE = registerBlock(
            ModIdsV2.SPIRAL_LATEX_VINE,
            SpiralLatexVineBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_MAGENTA)
                    .noCollision()
                    .noOcclusion()
                    .instabreak()
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.WEEPING_VINES)
    );

    public static final DeferredBlock<ExoticLatexPlantBlock> RUBBER_CLOVER_CARPET = registerBlock(
            ModIdsV2.RUBBER_CLOVER_CARPET,
            props -> new ExoticLatexPlantBlock(CLOVER_CARPET_SHAPE, 0, props),
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .noCollision()
                    .noOcclusion()
                    .instabreak()
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.MOSS_CARPET)
    );

    public static final DeferredBlock<ExoticLatexPlantBlock> METALLIC_BRAMBLE = registerBlock(
            ModIdsV2.METALLIC_BRAMBLE,
            props -> new ExoticLatexPlantBlock(BLOSSOM_SHAPE, 0, props),
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .noCollision()
                    .noOcclusion()
                    .strength(0.25F)
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.SWEET_BERRY_BUSH)
    );

    public static final DeferredBlock<ExoticLatexPlantBlock> CRIMSON_SPORE_CAP = registerBlock(
            ModIdsV2.CRIMSON_SPORE_CAP,
            props -> new ExoticLatexPlantBlock(SPORE_CAP_SHAPE, 0xF56088, props),
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_RED)
                    .noCollision()
                    .noOcclusion()
                    .instabreak()
                    .lightLevel(state -> 8)
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.FUNGUS)
    );

    public static final DeferredBlock<BioluminescentShelfFungusBlock> BIOLUMINESCENT_SHELF_FUNGUS = registerBlock(
            ModIdsV2.BIOLUMINESCENT_SHELF_FUNGUS,
            BioluminescentShelfFungusBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_PINK)
                    .noCollision()
                    .noOcclusion()
                    .strength(0.3F)
                    .lightLevel(state -> BioluminescentShelfFungusBlock.LIGHT_LEVEL)
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.SHROOMLIGHT)
    );

    public static final DeferredBlock<DimensionSaplingBlock> CHROME_LATEX_SAPLING = registerBlock(
            ModIdsV2.CHROME_LATEX_SAPLING,
            DimensionSaplingBlock::chromeCathedral,
            () -> saplingProps(MapColor.METAL)
    );

    public static final DeferredBlock<DimensionSaplingBlock> CRIMSON_RESIN_SAPLING = registerBlock(
            ModIdsV2.CRIMSON_RESIN_SAPLING,
            DimensionSaplingBlock::crimsonCoralBonsai,
            () -> saplingProps(MapColor.COLOR_RED)
    );

    public static final DeferredBlock<RubberLilyClusterBlock> RUBBER_LILY_CLUSTER = registerBlock(
            ModIdsV2.RUBBER_LILY_CLUSTER,
            RubberLilyClusterBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .noOcclusion()
                    .instabreak()
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.LILY_PAD)
    );

    public static final DeferredBlock<ExoticLatexPlantBlock> LATEX_PITCHER_PLANT = registerBlock(
            ModIdsV2.LATEX_PITCHER_PLANT,
            props -> new ExoticLatexPlantBlock(PITCHER_PLANT_SHAPE, 0xDF78EA, props),
            () -> floraPlantProps(MapColor.COLOR_MAGENTA, 6)
    );

    // -------------------------------------------------------------------------
    // Matching BlockItems (26)
    // -------------------------------------------------------------------------

    public static final DeferredItem<BlockItem> STRIATED_RUBBER_STRATA_ITEM = registerItem(STRIATED_RUBBER_STRATA);
    public static final DeferredItem<BlockItem> MOSSY_VULCANIZED_COBBLE_ITEM = registerItem(MOSSY_VULCANIZED_COBBLE);
    public static final DeferredItem<BlockItem> RESIN_VEINED_SLATE_ITEM = registerItem(RESIN_VEINED_SLATE);
    public static final DeferredItem<BlockItem> PEARLESCENT_LATEX_SHALE_ITEM = registerItem(PEARLESCENT_LATEX_SHALE);
    public static final DeferredItem<BlockItem> CURED_RESIN_AMBER_BLOCK_ITEM = registerItem(CURED_RESIN_AMBER_BLOCK);
    public static final DeferredItem<BlockItem> AMETHYST_LATEX_GEODE_CORE_ITEM = registerItem(AMETHYST_LATEX_GEODE_CORE);
    public static final DeferredItem<BlockItem> GOO_INFUSED_BASALT_ITEM = registerItem(GOO_INFUSED_BASALT);
    public static final DeferredItem<BlockItem> CRACKED_GOO_VENT_ITEM = registerItem(CRACKED_GOO_VENT);
    public static final DeferredItem<BlockItem> DRIPPING_LATEX_STALACTITE_ITEM = registerItem(DRIPPING_LATEX_STALACTITE);
    public static final DeferredItem<BlockItem> GLOSSY_PEBBLE_CLUSTER_ITEM = registerItem(GLOSSY_PEBBLE_CLUSTER);
    public static final DeferredItem<BlockItem> CHROME_MINERAL_CLUSTER_ITEM = registerItem(CHROME_MINERAL_CLUSTER);
    public static final DeferredItem<BlockItem> CRIMSON_CRYSTAL_CLUSTER_ITEM = registerItem(CRIMSON_CRYSTAL_CLUSTER);

    public static final DeferredItem<BlockItem> GIANT_ROSE_MUSHROOM_STEM_ITEM = registerItem(GIANT_ROSE_MUSHROOM_STEM);
    public static final DeferredItem<BlockItem> GIANT_ROSE_MUSHROOM_CAP_ITEM = registerItem(GIANT_ROSE_MUSHROOM_CAP);
    public static final DeferredItem<BlockItem> VELVET_RUBBER_BLOSSOM_ITEM = registerItem(VELVET_RUBBER_BLOSSOM);
    public static final DeferredItem<BlockItem> CHROME_ORCHID_ITEM = registerItem(CHROME_ORCHID);
    public static final DeferredItem<BlockItem> LUMINOUS_GOO_BELL_ITEM = registerItem(LUMINOUS_GOO_BELL);
    public static final DeferredItem<BlockItem> SPIRAL_LATEX_VINE_ITEM = registerItem(SPIRAL_LATEX_VINE);
    public static final DeferredItem<BlockItem> RUBBER_CLOVER_CARPET_ITEM = registerItem(RUBBER_CLOVER_CARPET);
    public static final DeferredItem<BlockItem> METALLIC_BRAMBLE_ITEM = registerItem(METALLIC_BRAMBLE);
    public static final DeferredItem<BlockItem> CRIMSON_SPORE_CAP_ITEM = registerItem(CRIMSON_SPORE_CAP);
    public static final DeferredItem<BlockItem> BIOLUMINESCENT_SHELF_FUNGUS_ITEM = registerItem(BIOLUMINESCENT_SHELF_FUNGUS);
    public static final DeferredItem<BlockItem> CHROME_LATEX_SAPLING_ITEM = registerItem(CHROME_LATEX_SAPLING);
    public static final DeferredItem<BlockItem> CRIMSON_RESIN_SAPLING_ITEM = registerItem(CRIMSON_RESIN_SAPLING);
    public static final DeferredItem<ResinLotusBlockItem> RUBBER_LILY_CLUSTER_ITEM =
            ITEMS.registerItem(
                    ModIdsV2.RUBBER_LILY_CLUSTER,
                    props -> new ResinLotusBlockItem(RUBBER_LILY_CLUSTER.get(), props),
                    props -> props.useBlockDescriptionPrefix()
            );
    public static final DeferredItem<BlockItem> LATEX_PITCHER_PLANT_ITEM = registerItem(LATEX_PITCHER_PLANT);

    private ModNatureExpansionV2() {}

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

    private static BlockBehaviour.Properties floraPlantProps(MapColor color, int lightLevel) {
        BlockBehaviour.Properties props = BlockBehaviour.Properties.of()
                .mapColor(color)
                .noCollision()
                .noOcclusion()
                .instabreak()
                .pushReaction(PushReaction.POPPED)
                .sound(BlockSoundSets.GRASS);
        if (lightLevel > 0) {
            props.lightLevel(state -> lightLevel);
        }
        return props;
    }

    private static BlockBehaviour.Properties saplingProps(MapColor color) {
        return BlockBehaviour.Properties.of()
                .mapColor(color)
                .noCollision()
                .noOcclusion()
                .randomTicks()
                .instabreak()
                .pushReaction(PushReaction.POPPED)
                .sound(BlockSoundSets.GRASS);
    }

    /** Ensures all 26 natural expansion blocks and BlockItems are statically initialized. */
    public static void init() {}

    /** Registers the Phase-3 natural expansion DeferredRegisters on the mod event bus. */
    public static void register(IEventBus modEventBus) {
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
    }
}
