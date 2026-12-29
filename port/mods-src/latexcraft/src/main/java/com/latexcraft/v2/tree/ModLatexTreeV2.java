package com.latexcraft.v2.tree;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Registry module for the unique Latex Tree system:
 * {@code latex_tree_log}, {@code latex_tree_leaves}, {@code latex_tree_sapling},
 * {@code latex_tree_fruit_block}, {@code latex_tree_seeds}, and {@code processed_latex_orb}.
 */
public final class ModLatexTreeV2 {
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    // -------------------------------------------------------------------------
    // Blocks (4)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<LatexTreeLogBlock> LATEX_TREE_LOG =
            BLOCKS.registerBlock(
                    ModIdsV2.LATEX_TREE_LOG,
                    LatexTreeLogBlock::new,
                    props -> props
                            .mapColor(MapColor.QUARTZ)
                            .strength(2.4f, 3.0f)
                            .sound(BlockSoundSets.WOOD)
            );

    public static final DeferredBlock<LatexTreeLeavesBlock> LATEX_TREE_LEAVES =
            BLOCKS.registerBlock(
                    ModIdsV2.LATEX_TREE_LEAVES,
                    LatexTreeLeavesBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_BLACK)
                            .strength(0.25f)
                            .randomTicks()
                            .sound(BlockSoundSets.GRASS)
                            .noOcclusion()
                            .pushReaction(PushReaction.POPPED)
            );

    public static final DeferredBlock<LatexTreeSaplingBlock> LATEX_TREE_SAPLING =
            BLOCKS.registerBlock(
                    ModIdsV2.LATEX_TREE_SAPLING,
                    LatexTreeSaplingBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_BLACK)
                            .noCollision()
                            .randomTicks()
                            .instabreak()
                            .sound(BlockSoundSets.GRASS)
                            .noOcclusion()
                            .pushReaction(PushReaction.POPPED)
            );

    public static final DeferredBlock<LatexTreeFruitBlock> LATEX_TREE_FRUIT_BLOCK =
            BLOCKS.registerBlock(
                    ModIdsV2.LATEX_TREE_FRUIT_BLOCK,
                    LatexTreeFruitBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_BLACK)
                            .strength(0.4f)
                            .randomTicks()
                            .sound(BlockSoundSets.SLIME_BLOCK)
                            .noOcclusion()
                            .pushReaction(PushReaction.POPPED)
            );

    // -------------------------------------------------------------------------
    // BlockItems (4) & Standalone Items (2)
    // -------------------------------------------------------------------------

    public static final DeferredItem<BlockItem> LATEX_TREE_LOG_ITEM =
            ITEMS.registerSimpleBlockItem(LATEX_TREE_LOG);

    public static final DeferredItem<BlockItem> LATEX_TREE_LEAVES_ITEM =
            ITEMS.registerSimpleBlockItem(LATEX_TREE_LEAVES);

    public static final DeferredItem<BlockItem> LATEX_TREE_SAPLING_ITEM =
            ITEMS.registerSimpleBlockItem(LATEX_TREE_SAPLING);

    public static final DeferredItem<BlockItem> LATEX_TREE_FRUIT_BLOCK_ITEM =
            ITEMS.registerSimpleBlockItem(LATEX_TREE_FRUIT_BLOCK);

    public static final DeferredItem<LatexTreeSeedsItem> LATEX_TREE_SEEDS =
            ITEMS.registerItem(
                    ModIdsV2.LATEX_TREE_SEEDS,
                    LatexTreeSeedsItem::new,
                    props -> props.rarity(Rarity.RARE)
            );

    public static final DeferredItem<ProcessedLatexOrbItem> PROCESSED_LATEX_ORB =
            ITEMS.registerItem(
                    ModIdsV2.PROCESSED_LATEX_ORB,
                    ProcessedLatexOrbItem::new,
                    props -> props.rarity(Rarity.UNCOMMON)
            );

    private ModLatexTreeV2() {}

    /** Attaches Latex Tree blocks and items to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
    }

    /** Attaches {@link LatexTreeAuraHandler} to {@code NeoForge.EVENT_BUS}. */
    public static void registerEvents(IEventBus gameEventBus) {
        LatexTreeAuraHandler.register(gameEventBus);
    }

    /** Ensures static registry holders initialize cleanly. */
    public static void init() {}
}
