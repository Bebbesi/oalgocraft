package com.latexcraft.block;

import com.latexcraft.ModIds;
import com.latexcraft.ModRegistries;
import java.util.List;
import java.util.function.Function;
import java.util.function.Supplier;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;

/**
 * Registers all 17 decorative, functional, trap, and tether blocks (plus matching {@link BlockItem}s)
 * owned by {@code com.latexcraft.block}.
 *
 * <p>Note: {@code latex_tap}, {@code latex_vat}, and {@code vulcanizer} are owned by
 * {@code com.latexcraft.fluid} and {@code com.latexcraft.machine} and are intentionally not
 * registered here.
 */
public final class BlockRegistry {
    /** Canonical list of the 17 block IDs registered by this class. */
    public static final List<String> REGISTERED_BLOCK_IDS = BlockTrapMath.BLOCK_SUITE_IDS;

    // --- 9 Glossy Decorative Latex & Industrial Rubber Blocks ---
    public static final DeferredBlock<LatexDecorativeBlock> BLACK_LATEX_BLOCK = registerBlockWithItem(
            ModIds.BLACK_LATEX_BLOCK,
            LatexDecorativeBlock::new,
            () -> decorativeLatexProperties(MapColor.COLOR_BLACK, 2.0F, 6.0F)
    );

    public static final DeferredBlock<LatexDecorativeBlock> CRIMSON_LATEX_BLOCK = registerBlockWithItem(
            ModIds.CRIMSON_LATEX_BLOCK,
            LatexDecorativeBlock::new,
            () -> decorativeLatexProperties(MapColor.COLOR_RED, 2.0F, 6.0F)
    );

    public static final DeferredBlock<LatexDecorativeBlock> PINK_LATEX_BLOCK = registerBlockWithItem(
            ModIds.PINK_LATEX_BLOCK,
            LatexDecorativeBlock::new,
            () -> decorativeLatexProperties(MapColor.COLOR_PINK, 2.0F, 6.0F)
    );

    public static final DeferredBlock<LatexDecorativeBlock> CYAN_LATEX_BLOCK = registerBlockWithItem(
            ModIds.CYAN_LATEX_BLOCK,
            LatexDecorativeBlock::new,
            () -> decorativeLatexProperties(MapColor.COLOR_CYAN, 2.0F, 6.0F)
    );

    public static final DeferredBlock<LatexDecorativeBlock> WHITE_LATEX_BLOCK = registerBlockWithItem(
            ModIds.WHITE_LATEX_BLOCK,
            LatexDecorativeBlock::new,
            () -> decorativeLatexProperties(MapColor.SNOW, 2.0F, 6.0F)
    );

    public static final DeferredBlock<LatexDecorativeBlock> SMOKED_LATEX_BLOCK = registerBlockWithItem(
            ModIds.SMOKED_LATEX_BLOCK,
            LatexDecorativeBlock::new,
            () -> decorativeLatexProperties(MapColor.COLOR_GRAY, 2.0F, 6.0F)
    );

    public static final DeferredBlock<LatexDecorativeBlock> LATEX_PANEL = registerBlockWithItem(
            ModIds.LATEX_PANEL,
            LatexDecorativeBlock::new,
            () -> decorativeLatexProperties(MapColor.COLOR_BLACK, 2.5F, 8.0F)
    );

    public static final DeferredBlock<LatexDecorativeBlock> LATEX_TILES = registerBlockWithItem(
            ModIds.LATEX_TILES,
            LatexDecorativeBlock::new,
            () -> decorativeLatexProperties(MapColor.TERRACOTTA_BLACK, 2.5F, 8.0F)
    );

    public static final DeferredBlock<LatexDecorativeBlock> HAZARD_RUBBER_BLOCK = registerBlockWithItem(
            ModIds.HAZARD_RUBBER_BLOCK,
            LatexDecorativeBlock::new,
            () -> decorativeLatexProperties(MapColor.COLOR_YELLOW, 3.0F, 9.0F)
    );

    // --- Cushion & Bounce Functional Blocks ---
    public static final DeferredBlock<PaddedLatexBlock> PADDED_LATEX_BLOCK = registerBlockWithItem(
            ModIds.PADDED_LATEX_BLOCK,
            PaddedLatexBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(1.5F, 4.0F)
                    .speedFactor(PaddedLatexBlock.SPEED_FACTOR)
                    .jumpFactor(PaddedLatexBlock.JUMP_FACTOR)
                    .sound(BlockSoundSets.WOOL)
    );

    public static final DeferredBlock<BounceRubberBlock> RUBBER_BLOCK = registerBlockWithItem(
            ModIds.RUBBER_BLOCK,
            BounceRubberBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(2.5F, 8.0F)
                    .friction(BounceRubberBlock.FRICTION)
                    .bounceRestitution(BounceRubberBlock.BOUNCE_RESTITUTION)
                    .sound(BlockSoundSets.SLIME_BLOCK)
    );

    // --- Reinforced Rubber-Steel Blocks ---
    public static final DeferredBlock<RubberSteelBlock> RUBBER_STEEL_BLOCK = registerBlockWithItem(
            ModIds.RUBBER_STEEL_BLOCK,
            RubberSteelBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(RubberSteelBlock.HARDNESS, RubberSteelBlock.BLAST_RESISTANCE)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.NETHERITE_BLOCK)
    );

    public static final DeferredBlock<RubberSteelGrateBlock> RUBBER_STEEL_GRATE = registerBlockWithItem(
            ModIds.RUBBER_STEEL_GRATE,
            RubberSteelGrateBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(RubberSteelGrateBlock.HARDNESS, RubberSteelGrateBlock.BLAST_RESISTANCE)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.COPPER_GRATE)
                    .isValidSpawn((state, level, pos, entityType) -> false)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    // --- Goo Traps & Viscous Hazard Blocks ---
    public static final DeferredBlock<LatexGooTrapBlock> LATEX_GOO_TRAP = registerBlockWithItem(
            ModIds.LATEX_GOO_TRAP,
            LatexGooTrapBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.TERRACOTTA_WHITE)
                    .noCollision()
                    .noOcclusion()
                    .strength(0.3F)
                    .replaceable()
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.HONEY_BLOCK)
    );

    public static final DeferredBlock<PressureGooMineBlock> PRESSURE_GOO_MINE = registerBlockWithItem(
            ModIds.PRESSURE_GOO_MINE,
            PressureGooMineBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .noCollision()
                    .noOcclusion()
                    .strength(1.0F, 3.0F)
                    .pushReaction(PushReaction.POPPED)
                    .sound(BlockSoundSets.METAL)
    );

    public static final DeferredBlock<SolidGooBlock> SOLID_GOO_BLOCK = registerBlockWithItem(
            ModIds.SOLID_GOO_BLOCK,
            SolidGooBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.TERRACOTTA_WHITE)
                    .strength(1.2F, 2.0F)
                    .dynamicShape()
                    .sound(BlockSoundSets.HONEY_BLOCK)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    // --- Leash Anchor Post ---
    public static final DeferredBlock<TetherPostBlock> TETHER_POST = registerBlockWithItem(
            ModIds.TETHER_POST,
            TetherPostBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(4.0F, 12.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.METAL)
    );

    // Matching BlockItem holders for convenient direct reference if needed
    public static final DeferredItem<BlockItem> BLACK_LATEX_BLOCK_ITEM = registerItem(BLACK_LATEX_BLOCK);
    public static final DeferredItem<BlockItem> CRIMSON_LATEX_BLOCK_ITEM = registerItem(CRIMSON_LATEX_BLOCK);
    public static final DeferredItem<BlockItem> PINK_LATEX_BLOCK_ITEM = registerItem(PINK_LATEX_BLOCK);
    public static final DeferredItem<BlockItem> CYAN_LATEX_BLOCK_ITEM = registerItem(CYAN_LATEX_BLOCK);
    public static final DeferredItem<BlockItem> WHITE_LATEX_BLOCK_ITEM = registerItem(WHITE_LATEX_BLOCK);
    public static final DeferredItem<BlockItem> SMOKED_LATEX_BLOCK_ITEM = registerItem(SMOKED_LATEX_BLOCK);
    public static final DeferredItem<BlockItem> LATEX_PANEL_ITEM = registerItem(LATEX_PANEL);
    public static final DeferredItem<BlockItem> LATEX_TILES_ITEM = registerItem(LATEX_TILES);
    public static final DeferredItem<BlockItem> HAZARD_RUBBER_BLOCK_ITEM = registerItem(HAZARD_RUBBER_BLOCK);
    public static final DeferredItem<BlockItem> PADDED_LATEX_BLOCK_ITEM = registerItem(PADDED_LATEX_BLOCK);
    public static final DeferredItem<BlockItem> RUBBER_BLOCK_ITEM = registerItem(RUBBER_BLOCK);
    public static final DeferredItem<BlockItem> RUBBER_STEEL_BLOCK_ITEM = registerItem(RUBBER_STEEL_BLOCK);
    public static final DeferredItem<BlockItem> RUBBER_STEEL_GRATE_ITEM = registerItem(RUBBER_STEEL_GRATE);
    public static final DeferredItem<BlockItem> LATEX_GOO_TRAP_ITEM = registerItem(LATEX_GOO_TRAP);
    public static final DeferredItem<BlockItem> PRESSURE_GOO_MINE_ITEM = registerItem(PRESSURE_GOO_MINE);
    public static final DeferredItem<BlockItem> SOLID_GOO_BLOCK_ITEM = registerItem(SOLID_GOO_BLOCK);
    public static final DeferredItem<BlockItem> TETHER_POST_ITEM = registerItem(TETHER_POST);

    private BlockRegistry() {}

    private static BlockBehaviour.Properties decorativeLatexProperties(
            MapColor mapColor,
            float destroyTime,
            float explosionResistance
    ) {
        return BlockBehaviour.Properties.of()
                .mapColor(mapColor)
                .strength(destroyTime, explosionResistance)
                .friction(0.65F)
                .sound(BlockSoundSets.WOOL);
    }

    private static <B extends Block> DeferredBlock<B> registerBlockWithItem(
            String id,
            Function<BlockBehaviour.Properties, B> factory,
            Supplier<BlockBehaviour.Properties> properties
    ) {
        return ModRegistries.BLOCKS.registerBlock(id, factory, properties);
    }

    private static DeferredItem<BlockItem> registerItem(DeferredBlock<? extends Block> block) {
        return ModRegistries.ITEMS.registerSimpleBlockItem(block);
    }

    /** Ensures all 17 blocks and BlockItems are registered during mod initialization. */
    public static void init() {}
}
