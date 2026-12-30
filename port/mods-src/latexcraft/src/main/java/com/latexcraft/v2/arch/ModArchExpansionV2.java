package com.latexcraft.v2.arch;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.prison.ModPrisonBlocksV2;
import java.util.List;
import java.util.function.Function;
import java.util.function.Supplier;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Registers all 45 Phase-2 LatexCraft architectural, industrial lab, pipeline, neon lighting, and
 * Latex Dimension timber blocks along with their matching {@link BlockItem}s.
 *
 * <p>Suites:
 * <ol>
 *   <li>Basalt &amp; Citadel Masonry (12)</li>
 *   <li>Glossy Latex &amp; Ribbed Rubber Architecture (12)</li>
 *   <li>Industrial Lab, Pipeline, Terminal &amp; Neon Lighting (12)</li>
 *   <li>Latex Timber &amp; Woodwork Sets (9)</li>
 * </ol>
 */
public final class ModArchExpansionV2 {
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIdsV2.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    /** Canonical list of all 45 block IDs owned by this module. */
    public static final List<String> REGISTERED_BLOCK_IDS = ModIdsV2.ARCH_EXPANSION_BLOCK_IDS;

    // -------------------------------------------------------------------------
    // 1. Basalt & Citadel Masonry (12)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<Block> POLISHED_VULCANIZED_BASALT = registerBlock(
            ModIdsV2.POLISHED_VULCANIZED_BASALT,
            Block::new,
            ModArchExpansionV2::basaltProps
    );

    public static final DeferredBlock<Block> VULCANIZED_BASALT_BRICKS = registerBlock(
            ModIdsV2.VULCANIZED_BASALT_BRICKS,
            Block::new,
            ModArchExpansionV2::basaltProps
    );

    public static final DeferredBlock<Block> CRACKED_VULCANIZED_BASALT_BRICKS = registerBlock(
            ModIdsV2.CRACKED_VULCANIZED_BASALT_BRICKS,
            Block::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(2.8F, 8.5F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.BASALT)
    );

    public static final DeferredBlock<Block> CHISELED_VULCANIZED_BASALT = registerBlock(
            ModIdsV2.CHISELED_VULCANIZED_BASALT,
            Block::new,
            ModArchExpansionV2::basaltProps
    );

    public static final DeferredBlock<RotatedPillarBlock> VULCANIZED_BASALT_PILLAR = registerBlock(
            ModIdsV2.VULCANIZED_BASALT_PILLAR,
            RotatedPillarBlock::new,
            ModArchExpansionV2::basaltProps
    );

    public static final DeferredBlock<StairBlock> VULCANIZED_BASALT_STAIRS = registerBlock(
            ModIdsV2.VULCANIZED_BASALT_STAIRS,
            props -> new StairBlock(VULCANIZED_BASALT_BRICKS.get().defaultBlockState(), props),
            ModArchExpansionV2::basaltProps
    );

    public static final DeferredBlock<SlabBlock> VULCANIZED_BASALT_SLAB = registerBlock(
            ModIdsV2.VULCANIZED_BASALT_SLAB,
            SlabBlock::new,
            ModArchExpansionV2::basaltProps
    );

    public static final DeferredBlock<WallBlock> VULCANIZED_BASALT_WALL = registerBlock(
            ModIdsV2.VULCANIZED_BASALT_WALL,
            WallBlock::new,
            ModArchExpansionV2::basaltProps
    );

    public static final DeferredBlock<Block> POLISHED_CITADEL_SLATE = registerBlock(
            ModIdsV2.POLISHED_CITADEL_SLATE,
            Block::new,
            ModArchExpansionV2::citadelSlateProps
    );

    public static final DeferredBlock<Block> CITADEL_SLATE_TILES = registerBlock(
            ModIdsV2.CITADEL_SLATE_TILES,
            Block::new,
            ModArchExpansionV2::citadelSlateProps
    );

    public static final DeferredBlock<StairBlock> CITADEL_SLATE_STAIRS = registerBlock(
            ModIdsV2.CITADEL_SLATE_STAIRS,
            props -> new StairBlock(CITADEL_SLATE_TILES.get().defaultBlockState(), props),
            ModArchExpansionV2::citadelSlateProps
    );

    public static final DeferredBlock<SlabBlock> CITADEL_SLATE_SLAB = registerBlock(
            ModIdsV2.CITADEL_SLATE_SLAB,
            SlabBlock::new,
            ModArchExpansionV2::citadelSlateProps
    );

    // -------------------------------------------------------------------------
    // 2. Glossy Latex & Ribbed Rubber Architecture (12)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<Block> RIBBED_BLACK_LATEX_PANEL = registerBlock(
            ModIdsV2.RIBBED_BLACK_LATEX_PANEL,
            Block::new,
            () -> latexPanelProps(MapColor.COLOR_BLACK)
    );

    public static final DeferredBlock<Block> RIBBED_WHITE_LATEX_PANEL = registerBlock(
            ModIdsV2.RIBBED_WHITE_LATEX_PANEL,
            Block::new,
            () -> latexPanelProps(MapColor.SNOW)
    );

    public static final DeferredBlock<Block> QUILTED_OBSIDIAN_LATEX = registerBlock(
            ModIdsV2.QUILTED_OBSIDIAN_LATEX,
            Block::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(2.4F, 7.0F)
                    .sound(BlockSoundSets.WOOL)
    );

    public static final DeferredBlock<Block> GLOSSY_LATEX_TILE = registerBlock(
            ModIdsV2.GLOSSY_LATEX_TILE,
            Block::new,
            () -> latexPanelProps(MapColor.COLOR_BLACK)
    );

    public static final DeferredBlock<Block> CRIMSON_LATEX_PANEL = registerBlock(
            ModIdsV2.CRIMSON_LATEX_PANEL,
            Block::new,
            () -> latexPanelProps(MapColor.CRIMSON_HYPHAE)
    );

    public static final DeferredBlock<Block> AMETHYST_LATEX_PANEL = registerBlock(
            ModIdsV2.AMETHYST_LATEX_PANEL,
            Block::new,
            () -> latexPanelProps(MapColor.COLOR_PURPLE)
    );

    public static final DeferredBlock<Block> LATEX_TRIM_MOLDING = registerBlock(
            ModIdsV2.LATEX_TRIM_MOLDING,
            Block::new,
            () -> latexPanelProps(MapColor.COLOR_GRAY)
    );

    public static final DeferredBlock<StairBlock> VULCANIZED_RUBBER_STAIRS = registerBlock(
            ModIdsV2.VULCANIZED_RUBBER_STAIRS,
            props -> new StairBlock(RIBBED_BLACK_LATEX_PANEL.get().defaultBlockState(), props),
            ModArchExpansionV2::vulcanizedRubberProps
    );

    public static final DeferredBlock<SlabBlock> VULCANIZED_RUBBER_SLAB = registerBlock(
            ModIdsV2.VULCANIZED_RUBBER_SLAB,
            SlabBlock::new,
            ModArchExpansionV2::vulcanizedRubberProps
    );

    public static final DeferredBlock<RubberBumperBlock> RUBBER_BUMPER_BLOCK = registerBlock(
            ModIdsV2.RUBBER_BUMPER_BLOCK,
            RubberBumperBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(2.5F, 10.0F)
                    .bounceRestitution(RubberBumperBlock.BOUNCE_RESTITUTION)
                    .sound(BlockSoundSets.WOOL)
    );

    public static final DeferredBlock<IronBarsBlock> REINFORCED_LATEX_GLASS_PANE = registerBlock(
            ModIdsV2.REINFORCED_LATEX_GLASS_PANE,
            ModArchExpansionV2::nonOccludingGlassPane,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_LIGHT_BLUE)
                    .strength(6.0F, 36.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.GLASS)
                    .isValidSpawn((state, level, pos, entityType) -> false)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    public static final DeferredBlock<TintedContainmentGlassBlock> TINTED_CONTAINMENT_GLASS = registerBlock(
            ModIdsV2.TINTED_CONTAINMENT_GLASS,
            TintedContainmentGlassBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(TintedContainmentGlassBlock.HARDNESS, TintedContainmentGlassBlock.BLAST_RESISTANCE)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.GLASS)
                    .isValidSpawn((state, level, pos, entityType) -> false)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    // -------------------------------------------------------------------------
    // 3. Industrial Lab, Pipeline, Terminal & Neon Lighting (12)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<Block> INDUSTRIAL_VENT_BLOCK = registerBlock(
            ModIdsV2.INDUSTRIAL_VENT_BLOCK,
            Block::new,
            ModArchExpansionV2::industrialSteelProps
    );

    public static final DeferredBlock<Block> HAZARD_STRIPED_CONCRETE = registerBlock(
            ModIdsV2.HAZARD_STRIPED_CONCRETE,
            Block::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_YELLOW)
                    .strength(4.0F, 12.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.STONE)
    );

    public static final DeferredBlock<StairBlock> INDUSTRIAL_STEEL_STAIRS = registerBlock(
            ModIdsV2.INDUSTRIAL_STEEL_STAIRS,
            props -> new StairBlock(INDUSTRIAL_VENT_BLOCK.get().defaultBlockState(), props),
            ModArchExpansionV2::industrialSteelProps
    );

    public static final DeferredBlock<SlabBlock> INDUSTRIAL_STEEL_SLAB = registerBlock(
            ModIdsV2.INDUSTRIAL_STEEL_SLAB,
            SlabBlock::new,
            ModArchExpansionV2::industrialSteelProps
    );

    public static final DeferredBlock<IronBarsBlock> INDUSTRIAL_STEEL_RAILING = registerBlock(
            ModIdsV2.INDUSTRIAL_STEEL_RAILING,
            ModArchExpansionV2::nonOccludingSteelRailing,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(5.5F, 16.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.METAL)
                    .isRedstoneConductor((state, level, pos) -> false)
    );

    public static final DeferredBlock<PressurizedLatexPipeBlock> PRESSURIZED_LATEX_PIPE = registerBlock(
            ModIdsV2.PRESSURIZED_LATEX_PIPE,
            PressurizedLatexPipeBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(4.5F, 12.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.METAL)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    public static final DeferredBlock<LatexValveWheelBlock> LATEX_VALVE_WHEEL = registerBlock(
            ModIdsV2.LATEX_VALVE_WHEEL,
            LatexValveWheelBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_RED)
                    .strength(3.5F, 10.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .sound(BlockSoundSets.METAL)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    public static final DeferredBlock<NeonTubeBlock> ROSE_NEON_TUBE = registerBlock(
            ModIdsV2.ROSE_NEON_TUBE,
            NeonTubeBlock::new,
            () -> neonTubeProps(MapColor.COLOR_PINK)
    );

    public static final DeferredBlock<NeonTubeBlock> CYAN_NEON_TUBE = registerBlock(
            ModIdsV2.CYAN_NEON_TUBE,
            NeonTubeBlock::new,
            () -> neonTubeProps(MapColor.COLOR_CYAN)
    );

    public static final DeferredBlock<NeonTubeBlock> VIOLET_NEON_TUBE = registerBlock(
            ModIdsV2.VIOLET_NEON_TUBE,
            NeonTubeBlock::new,
            () -> neonTubeProps(MapColor.COLOR_PURPLE)
    );

    public static final DeferredBlock<ContainmentMonitorTerminalBlock> CONTAINMENT_MONITOR_TERMINAL = registerBlock(
            ModIdsV2.CONTAINMENT_MONITOR_TERMINAL,
            ContainmentMonitorTerminalBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(4.5F, 12.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .lightLevel(state -> ContainmentMonitorTerminalBlock.LIGHT_LEVEL)
                    .sound(BlockSoundSets.METAL)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    public static final DeferredBlock<LatexSpecimenJarBlock> LATEX_SPECIMEN_JAR = registerBlock(
            ModIdsV2.LATEX_SPECIMEN_JAR,
            LatexSpecimenJarBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_MAGENTA)
                    .strength(2.5F, 6.0F)
                    .noOcclusion()
                    .lightLevel(state -> LatexSpecimenJarBlock.LIGHT_LEVEL)
                    .sound(BlockSoundSets.GLASS)
                    .isRedstoneConductor((state, level, pos) -> false)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    // -------------------------------------------------------------------------
    // 4. Latex Timber & Woodwork Sets (9)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<Block> LATEX_TREE_PLANKS = registerBlock(
            ModIdsV2.LATEX_TREE_PLANKS,
            Block::new,
            () -> timberProps(MapColor.COLOR_BLACK, 2.2F, 3.5F)
    );

    public static final DeferredBlock<StairBlock> LATEX_TREE_STAIRS = registerBlock(
            ModIdsV2.LATEX_TREE_STAIRS,
            props -> new StairBlock(LATEX_TREE_PLANKS.get().defaultBlockState(), props),
            () -> timberProps(MapColor.COLOR_BLACK, 2.2F, 3.5F)
    );

    public static final DeferredBlock<SlabBlock> LATEX_TREE_SLAB = registerBlock(
            ModIdsV2.LATEX_TREE_SLAB,
            SlabBlock::new,
            () -> timberProps(MapColor.COLOR_BLACK, 2.2F, 3.5F)
    );

    public static final DeferredBlock<Block> CHROME_LATEX_PLANKS = registerBlock(
            ModIdsV2.CHROME_LATEX_PLANKS,
            Block::new,
            () -> timberProps(MapColor.METAL, 2.6F, 4.5F)
    );

    public static final DeferredBlock<StairBlock> CHROME_LATEX_STAIRS = registerBlock(
            ModIdsV2.CHROME_LATEX_STAIRS,
            props -> new StairBlock(CHROME_LATEX_PLANKS.get().defaultBlockState(), props),
            () -> timberProps(MapColor.METAL, 2.6F, 4.5F)
    );

    public static final DeferredBlock<SlabBlock> CHROME_LATEX_SLAB = registerBlock(
            ModIdsV2.CHROME_LATEX_SLAB,
            SlabBlock::new,
            () -> timberProps(MapColor.METAL, 2.6F, 4.5F)
    );

    public static final DeferredBlock<Block> CRIMSON_RESIN_PLANKS = registerBlock(
            ModIdsV2.CRIMSON_RESIN_PLANKS,
            Block::new,
            () -> timberProps(MapColor.CRIMSON_STEM, 2.4F, 4.0F)
    );

    public static final DeferredBlock<StairBlock> CRIMSON_RESIN_STAIRS = registerBlock(
            ModIdsV2.CRIMSON_RESIN_STAIRS,
            props -> new StairBlock(CRIMSON_RESIN_PLANKS.get().defaultBlockState(), props),
            () -> timberProps(MapColor.CRIMSON_STEM, 2.4F, 4.0F)
    );

    public static final DeferredBlock<SlabBlock> CRIMSON_RESIN_SLAB = registerBlock(
            ModIdsV2.CRIMSON_RESIN_SLAB,
            SlabBlock::new,
            () -> timberProps(MapColor.CRIMSON_STEM, 2.4F, 4.0F)
    );

    // -------------------------------------------------------------------------
    // Matching BlockItems (45)
    // -------------------------------------------------------------------------

    public static final DeferredItem<BlockItem> POLISHED_VULCANIZED_BASALT_ITEM = registerItem(POLISHED_VULCANIZED_BASALT);
    public static final DeferredItem<BlockItem> VULCANIZED_BASALT_BRICKS_ITEM = registerItem(VULCANIZED_BASALT_BRICKS);
    public static final DeferredItem<BlockItem> CRACKED_VULCANIZED_BASALT_BRICKS_ITEM = registerItem(CRACKED_VULCANIZED_BASALT_BRICKS);
    public static final DeferredItem<BlockItem> CHISELED_VULCANIZED_BASALT_ITEM = registerItem(CHISELED_VULCANIZED_BASALT);
    public static final DeferredItem<BlockItem> VULCANIZED_BASALT_PILLAR_ITEM = registerItem(VULCANIZED_BASALT_PILLAR);
    public static final DeferredItem<BlockItem> VULCANIZED_BASALT_STAIRS_ITEM = registerItem(VULCANIZED_BASALT_STAIRS);
    public static final DeferredItem<BlockItem> VULCANIZED_BASALT_SLAB_ITEM = registerItem(VULCANIZED_BASALT_SLAB);
    public static final DeferredItem<BlockItem> VULCANIZED_BASALT_WALL_ITEM = registerItem(VULCANIZED_BASALT_WALL);
    public static final DeferredItem<BlockItem> POLISHED_CITADEL_SLATE_ITEM = registerItem(POLISHED_CITADEL_SLATE);
    public static final DeferredItem<BlockItem> CITADEL_SLATE_TILES_ITEM = registerItem(CITADEL_SLATE_TILES);
    public static final DeferredItem<BlockItem> CITADEL_SLATE_STAIRS_ITEM = registerItem(CITADEL_SLATE_STAIRS);
    public static final DeferredItem<BlockItem> CITADEL_SLATE_SLAB_ITEM = registerItem(CITADEL_SLATE_SLAB);

    public static final DeferredItem<BlockItem> RIBBED_BLACK_LATEX_PANEL_ITEM = registerItem(RIBBED_BLACK_LATEX_PANEL);
    public static final DeferredItem<BlockItem> RIBBED_WHITE_LATEX_PANEL_ITEM = registerItem(RIBBED_WHITE_LATEX_PANEL);
    public static final DeferredItem<BlockItem> QUILTED_OBSIDIAN_LATEX_ITEM = registerItem(QUILTED_OBSIDIAN_LATEX);
    public static final DeferredItem<BlockItem> GLOSSY_LATEX_TILE_ITEM = registerItem(GLOSSY_LATEX_TILE);
    public static final DeferredItem<BlockItem> CRIMSON_LATEX_PANEL_ITEM = registerItem(CRIMSON_LATEX_PANEL);
    public static final DeferredItem<BlockItem> AMETHYST_LATEX_PANEL_ITEM = registerItem(AMETHYST_LATEX_PANEL);
    public static final DeferredItem<BlockItem> LATEX_TRIM_MOLDING_ITEM = registerItem(LATEX_TRIM_MOLDING);
    public static final DeferredItem<BlockItem> VULCANIZED_RUBBER_STAIRS_ITEM = registerItem(VULCANIZED_RUBBER_STAIRS);
    public static final DeferredItem<BlockItem> VULCANIZED_RUBBER_SLAB_ITEM = registerItem(VULCANIZED_RUBBER_SLAB);
    public static final DeferredItem<BlockItem> RUBBER_BUMPER_BLOCK_ITEM = registerItem(RUBBER_BUMPER_BLOCK);
    public static final DeferredItem<BlockItem> REINFORCED_LATEX_GLASS_PANE_ITEM = registerItem(REINFORCED_LATEX_GLASS_PANE);
    public static final DeferredItem<BlockItem> TINTED_CONTAINMENT_GLASS_ITEM = registerItem(TINTED_CONTAINMENT_GLASS);

    public static final DeferredItem<BlockItem> INDUSTRIAL_VENT_BLOCK_ITEM = registerItem(INDUSTRIAL_VENT_BLOCK);
    public static final DeferredItem<BlockItem> HAZARD_STRIPED_CONCRETE_ITEM = registerItem(HAZARD_STRIPED_CONCRETE);
    public static final DeferredItem<BlockItem> INDUSTRIAL_STEEL_STAIRS_ITEM = registerItem(INDUSTRIAL_STEEL_STAIRS);
    public static final DeferredItem<BlockItem> INDUSTRIAL_STEEL_SLAB_ITEM = registerItem(INDUSTRIAL_STEEL_SLAB);
    public static final DeferredItem<BlockItem> INDUSTRIAL_STEEL_RAILING_ITEM = registerItem(INDUSTRIAL_STEEL_RAILING);
    public static final DeferredItem<BlockItem> PRESSURIZED_LATEX_PIPE_ITEM = registerItem(PRESSURIZED_LATEX_PIPE);
    public static final DeferredItem<BlockItem> LATEX_VALVE_WHEEL_ITEM = registerItem(LATEX_VALVE_WHEEL);
    public static final DeferredItem<BlockItem> ROSE_NEON_TUBE_ITEM = registerItem(ROSE_NEON_TUBE);
    public static final DeferredItem<BlockItem> CYAN_NEON_TUBE_ITEM = registerItem(CYAN_NEON_TUBE);
    public static final DeferredItem<BlockItem> VIOLET_NEON_TUBE_ITEM = registerItem(VIOLET_NEON_TUBE);
    public static final DeferredItem<BlockItem> CONTAINMENT_MONITOR_TERMINAL_ITEM = registerItem(CONTAINMENT_MONITOR_TERMINAL);
    public static final DeferredItem<BlockItem> LATEX_SPECIMEN_JAR_ITEM = registerItem(LATEX_SPECIMEN_JAR);

    public static final DeferredItem<BlockItem> LATEX_TREE_PLANKS_ITEM = registerItem(LATEX_TREE_PLANKS);
    public static final DeferredItem<BlockItem> LATEX_TREE_STAIRS_ITEM = registerItem(LATEX_TREE_STAIRS);
    public static final DeferredItem<BlockItem> LATEX_TREE_SLAB_ITEM = registerItem(LATEX_TREE_SLAB);
    public static final DeferredItem<BlockItem> CHROME_LATEX_PLANKS_ITEM = registerItem(CHROME_LATEX_PLANKS);
    public static final DeferredItem<BlockItem> CHROME_LATEX_STAIRS_ITEM = registerItem(CHROME_LATEX_STAIRS);
    public static final DeferredItem<BlockItem> CHROME_LATEX_SLAB_ITEM = registerItem(CHROME_LATEX_SLAB);
    public static final DeferredItem<BlockItem> CRIMSON_RESIN_PLANKS_ITEM = registerItem(CRIMSON_RESIN_PLANKS);
    public static final DeferredItem<BlockItem> CRIMSON_RESIN_STAIRS_ITEM = registerItem(CRIMSON_RESIN_STAIRS);
    public static final DeferredItem<BlockItem> CRIMSON_RESIN_SLAB_ITEM = registerItem(CRIMSON_RESIN_SLAB);

    private ModArchExpansionV2() {}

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

    private static BlockBehaviour.Properties basaltProps() {
        return BlockBehaviour.Properties.of()
                .mapColor(MapColor.COLOR_BLACK)
                .strength(3.2F, 9.5F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.BASALT);
    }

    private static BlockBehaviour.Properties citadelSlateProps() {
        return BlockBehaviour.Properties.of()
                .mapColor(MapColor.DEEPSLATE)
                .strength(4.0F, 12.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.DEEPSLATE_BRICKS);
    }

    private static BlockBehaviour.Properties latexPanelProps(MapColor color) {
        return BlockBehaviour.Properties.of()
                .mapColor(color)
                .strength(2.0F, 6.0F)
                .sound(BlockSoundSets.WOOL);
    }

    private static BlockBehaviour.Properties vulcanizedRubberProps() {
        return BlockBehaviour.Properties.of()
                .mapColor(MapColor.COLOR_BLACK)
                .strength(2.5F, 8.0F)
                .sound(BlockSoundSets.WOOL);
    }

    private static BlockBehaviour.Properties industrialSteelProps() {
        return BlockBehaviour.Properties.of()
                .mapColor(MapColor.METAL)
                .strength(5.5F, 16.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.METAL);
    }

    private static BlockBehaviour.Properties neonTubeProps(MapColor color) {
        return BlockBehaviour.Properties.of()
                .mapColor(color)
                .strength(2.0F, 6.0F)
                .noOcclusion()
                .lightLevel(state -> NeonTubeBlock.LIGHT_LEVEL)
                .sound(BlockSoundSets.GLASS)
                .isRedstoneConductor((state, level, pos) -> false)
                .isSuffocating((state, level, pos) -> false)
                .isViewBlocking((state, level, pos, aabb) -> false);
    }

    private static BlockBehaviour.Properties timberProps(MapColor color, float hardness, float resistance) {
        return BlockBehaviour.Properties.of()
                .mapColor(color)
                .strength(hardness, resistance)
                .sound(BlockSoundSets.WOOD);
    }

    private static IronBarsBlock nonOccludingGlassPane(BlockBehaviour.Properties properties) {
        return new IronBarsBlock(properties) {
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

    private static IronBarsBlock nonOccludingSteelRailing(BlockBehaviour.Properties properties) {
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
                ModPrisonBlocksV2.playGrateClank(level, pos, 0.48F, 1.04F);
            }

            @Override
            public void stepOn(Level level, BlockPos pos, BlockState state, Entity entity) {
                super.stepOn(level, pos, state, entity);
                ModPrisonBlocksV2.playGrateStepClank(level, pos, entity, 1.04F);
            }
        };
    }

    /** Ensures all 45 architectural expansion blocks and BlockItems are statically initialized. */
    public static void init() {}

    /** Registers the Phase-2 architectural expansion DeferredRegisters on the mod event bus. */
    public static void register(IEventBus modEventBus) {
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
    }
}
