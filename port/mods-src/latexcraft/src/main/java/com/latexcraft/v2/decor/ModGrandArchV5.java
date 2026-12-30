package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Wave v1.0.63 registry for 10 Handcrafted Grand Architectural &amp; Natural Blocks
 * and matching {@link BlockItem}s:
 *
 * <h3>Full Blocks (6 — Seamless 2D Toroidal Wrap, Studio LabPBR 1.3):</h3>
 * <ol>
 *   <li>{@code latexcraft:gilded_obsidian_bricks} — Gilded carved obsidian ashlar masonry</li>
 *   <li>{@code latexcraft:gilded_obsidian_pillar} — Fluted obsidian-and-gold architectural pillar ({@code axis=x|y|z})</li>
 *   <li>{@code latexcraft:chiseled_sovereign_basalt} — Relief-carved royal volcanic basalt keystone</li>
 *   <li>{@code latexcraft:rose_crystal_mosaic_tile} — Interlocking obsidian &amp; rose-quartz crystal mosaic</li>
 *   <li>{@code latexcraft:cyan_circuit_panel_block} — Illuminated titanium-cyan containment conduit cladding (light 6)</li>
 *   <li>{@code latexcraft:glowing_goo_glass_tank_block} — Translucent luminous latex-goo containment glass (light 12)</li>
 * </ol>
 *
 * <h3>Sculpted 3D Non-Full Blocks (4 — {@code SimpleWaterloggedBlock}, Zero Z-Fighting):</h3>
 * <ol start="7">
 *   <li>{@code latexcraft:velvet_curtain_drape} — Royal pleated plum-velvet wall drape w/ gilded rod</li>
 *   <li>{@code latexcraft:obsidian_balustrade_railing} — Sculpted obsidian &amp; gold palace balustrade railing</li>
 *   <li>{@code latexcraft:sculpted_rose_urn} — Classical gilded obsidian amphora w/ luminous rose-crystal bloom (light 6)</li>
 *   <li>{@code latexcraft:obsidian_brazier_obelisk} — Towering obsidian-gold sovereign flame brazier obelisk (light 14)</li>
 * </ol>
 *
 * <p>Kept strictly standalone and dedicated-server safe (zero client rendering imports): invoke
 * {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during mod bootstrap without
 * editing shared registry files.
 */
public final class ModGrandArchV5 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    // Full blocks (6)
    public static final String GILDED_OBSIDIAN_BRICKS_ID = "gilded_obsidian_bricks";
    public static final String GILDED_OBSIDIAN_PILLAR_ID = "gilded_obsidian_pillar";
    public static final String CHISELED_SOVEREIGN_BASALT_ID = "chiseled_sovereign_basalt";
    public static final String ROSE_CRYSTAL_MOSAIC_TILE_ID = "rose_crystal_mosaic_tile";
    public static final String CYAN_CIRCUIT_PANEL_BLOCK_ID = "cyan_circuit_panel_block";
    public static final String GLOWING_GOO_GLASS_TANK_BLOCK_ID = "glowing_goo_glass_tank_block";

    // Sculpted 3D non-full blocks (4 — all SimpleWaterloggedBlock)
    public static final String VELVET_CURTAIN_DRAPE_ID = "velvet_curtain_drape";
    public static final String OBSIDIAN_BALUSTRADE_RAILING_ID = "obsidian_balustrade_railing";
    public static final String SCULPTED_ROSE_URN_ID = "sculpted_rose_urn";
    public static final String OBSIDIAN_BRAZIER_OBELISK_ID = "obsidian_brazier_obelisk";

    /** Canonical ordered list of all 10 Wave v1.0.63 Grand Architectural block IDs. */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            GILDED_OBSIDIAN_BRICKS_ID,
            GILDED_OBSIDIAN_PILLAR_ID,
            CHISELED_SOVEREIGN_BASALT_ID,
            ROSE_CRYSTAL_MOSAIC_TILE_ID,
            CYAN_CIRCUIT_PANEL_BLOCK_ID,
            GLOWING_GOO_GLASS_TANK_BLOCK_ID,
            VELVET_CURTAIN_DRAPE_ID,
            OBSIDIAN_BALUSTRADE_RAILING_ID,
            SCULPTED_ROSE_URN_ID,
            OBSIDIAN_BRAZIER_OBELISK_ID
    );

    public static final List<String> ALL_BLOCK_IDS = REGISTERED_BLOCK_IDS;

    public static final List<String> FULL_BLOCK_IDS = List.of(
            GILDED_OBSIDIAN_BRICKS_ID,
            GILDED_OBSIDIAN_PILLAR_ID,
            CHISELED_SOVEREIGN_BASALT_ID,
            ROSE_CRYSTAL_MOSAIC_TILE_ID,
            CYAN_CIRCUIT_PANEL_BLOCK_ID,
            GLOWING_GOO_GLASS_TANK_BLOCK_ID
    );

    public static final List<String> WATERLOGGED_NON_FULL_IDS = List.of(
            VELVET_CURTAIN_DRAPE_ID,
            OBSIDIAN_BALUSTRADE_RAILING_ID,
            SCULPTED_ROSE_URN_ID,
            OBSIDIAN_BRAZIER_OBELISK_ID
    );

    public static final int CYAN_CIRCUIT_PANEL_LIGHT = 6;
    public static final int GLOWING_GOO_GLASS_TANK_LIGHT = GlowingGooGlassTankBlock.LIGHT_LEVEL;
    public static final int SCULPTED_ROSE_URN_LIGHT = 6;
    public static final int OBSIDIAN_BRAZIER_OBELISK_LIGHT = 14;

    public static final Map<String, Integer> LIGHT_LEVELS = Map.of(
            GILDED_OBSIDIAN_BRICKS_ID, 0,
            GILDED_OBSIDIAN_PILLAR_ID, 0,
            CHISELED_SOVEREIGN_BASALT_ID, 0,
            ROSE_CRYSTAL_MOSAIC_TILE_ID, 0,
            CYAN_CIRCUIT_PANEL_BLOCK_ID, CYAN_CIRCUIT_PANEL_LIGHT,
            GLOWING_GOO_GLASS_TANK_BLOCK_ID, GLOWING_GOO_GLASS_TANK_LIGHT,
            VELVET_CURTAIN_DRAPE_ID, 0,
            OBSIDIAN_BALUSTRADE_RAILING_ID, 0,
            SCULPTED_ROSE_URN_ID, SCULPTED_ROSE_URN_LIGHT,
            OBSIDIAN_BRAZIER_OBELISK_ID, OBSIDIAN_BRAZIER_OBELISK_LIGHT
    );

    // Per-facing collision & selection VoxelShapes (pixel space 0..16)
    private static final VoxelShape CURTAIN_NORTH = Block.box(0.0, 0.0, 12.5, 16.0, 16.0, 16.0);
    private static final VoxelShape CURTAIN_EAST = Block.box(0.0, 0.0, 0.0, 3.5, 16.0, 16.0);
    private static final VoxelShape CURTAIN_SOUTH = Block.box(0.0, 0.0, 0.0, 16.0, 16.0, 3.5);
    private static final VoxelShape CURTAIN_WEST = Block.box(12.5, 0.0, 0.0, 16.0, 16.0, 16.0);

    private static final VoxelShape BALUSTRADE_NS = Block.box(0.0, 0.0, 5.0, 16.0, 15.2, 11.0);
    private static final VoxelShape BALUSTRADE_EW = Block.box(5.0, 0.0, 0.0, 11.0, 15.2, 16.0);

    private static final VoxelShape ROSE_URN_SHAPE = Block.box(2.5, 0.0, 2.5, 13.5, 15.8, 13.5);
    private static final VoxelShape BRAZIER_OBELISK_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 16.0, 14.0);

    private static volatile RegisteredGrandArchV5 registered;

    private ModGrandArchV5() {}

    /**
     * Registers all 10 Wave v1.0.63 Grand Architectural blocks and their matching {@link BlockItem}s
     * into caller-supplied DeferredRegisters and caches the resulting holder bundle.
     */
    public static RegisteredGrandArchV5 register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<Block> gildedObsidianBricks = blocks.registerBlock(
                GILDED_OBSIDIAN_BRICKS_ID,
                Block::new,
                ModGrandArchV5::gildedObsidianProps
        );
        DeferredBlock<RotatedPillarBlock> gildedObsidianPillar = blocks.registerBlock(
                GILDED_OBSIDIAN_PILLAR_ID,
                RotatedPillarBlock::new,
                ModGrandArchV5::gildedObsidianProps
        );
        DeferredBlock<Block> chiseledSovereignBasalt = blocks.registerBlock(
                CHISELED_SOVEREIGN_BASALT_ID,
                Block::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLACK)
                        .strength(5.0F, 20.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.BASALT)
        );
        DeferredBlock<Block> roseCrystalMosaicTile = blocks.registerBlock(
                ROSE_CRYSTAL_MOSAIC_TILE_ID,
                Block::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PINK)
                        .strength(4.5F, 18.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.AMETHYST_BLOCK)
        );
        DeferredBlock<Block> cyanCircuitPanelBlock = blocks.registerBlock(
                CYAN_CIRCUIT_PANEL_BLOCK_ID,
                Block::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_CYAN)
                        .strength(4.5F, 18.0F)
                        .requiresCorrectToolForDrops()
                        .lightLevel(state -> CYAN_CIRCUIT_PANEL_LIGHT)
                        .sound(BlockSoundSets.METAL)
        );
        DeferredBlock<GlowingGooGlassTankBlock> glowingGooGlassTankBlock = blocks.registerBlock(
                GLOWING_GOO_GLASS_TANK_BLOCK_ID,
                GlowingGooGlassTankBlock::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_CYAN)
                        .strength(GlowingGooGlassTankBlock.HARDNESS, GlowingGooGlassTankBlock.BLAST_RESISTANCE)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .lightLevel(state -> GLOWING_GOO_GLASS_TANK_LIGHT)
                        .sound(BlockSoundSets.GLASS)
                        .isValidSpawn((s, l, p, e) -> false)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );

        DeferredBlock<GothicFacingDecorBlock> velvetCurtainDrape = blocks.registerBlock(
                VELVET_CURTAIN_DRAPE_ID,
                props -> new GothicFacingDecorBlock(
                        CURTAIN_NORTH, CURTAIN_EAST, CURTAIN_SOUTH, CURTAIN_WEST, false, props),
                () -> nonOccludingDecorProps(MapColor.COLOR_PURPLE, 0)
                        .strength(1.8F, 6.0F)
                        .sound(BlockSoundSets.WOOL)
        );
        DeferredBlock<GothicFacingDecorBlock> obsidianBalustradeRailing = blocks.registerBlock(
                OBSIDIAN_BALUSTRADE_RAILING_ID,
                props -> new GothicFacingDecorBlock(
                        BALUSTRADE_NS, BALUSTRADE_EW, BALUSTRADE_NS, BALUSTRADE_EW, false, props),
                () -> nonOccludingDecorProps(MapColor.COLOR_BLACK, 0)
                        .strength(4.2F, 16.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.BASALT)
        );
        DeferredBlock<GothicCrystalFixtureBlock> sculptedRoseUrn = blocks.registerBlock(
                SCULPTED_ROSE_URN_ID,
                props -> new GothicCrystalFixtureBlock(ROSE_URN_SHAPE, 0xF274B8, 0.88, false, props),
                () -> nonOccludingDecorProps(MapColor.COLOR_PINK, SCULPTED_ROSE_URN_LIGHT)
                        .strength(3.4F, 12.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.AMETHYST_BLOCK)
        );
        DeferredBlock<GothicCrystalFixtureBlock> obsidianBrazierObelisk = blocks.registerBlock(
                OBSIDIAN_BRAZIER_OBELISK_ID,
                props -> new GothicCrystalFixtureBlock(BRAZIER_OBELISK_SHAPE, 0xFFB85C, 0.84, true, props),
                () -> nonOccludingDecorProps(MapColor.GOLD, OBSIDIAN_BRAZIER_OBELISK_LIGHT)
                        .strength(4.8F, 20.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.BASALT)
        );

        DeferredItem<BlockItem> gildedObsidianBricksItem = items.registerSimpleBlockItem(gildedObsidianBricks);
        DeferredItem<BlockItem> gildedObsidianPillarItem = items.registerSimpleBlockItem(gildedObsidianPillar);
        DeferredItem<BlockItem> chiseledSovereignBasaltItem = items.registerSimpleBlockItem(chiseledSovereignBasalt);
        DeferredItem<BlockItem> roseCrystalMosaicTileItem = items.registerSimpleBlockItem(roseCrystalMosaicTile);
        DeferredItem<BlockItem> cyanCircuitPanelBlockItem = items.registerSimpleBlockItem(cyanCircuitPanelBlock);
        DeferredItem<BlockItem> glowingGooGlassTankBlockItem = items.registerSimpleBlockItem(glowingGooGlassTankBlock);
        DeferredItem<BlockItem> velvetCurtainDrapeItem = items.registerSimpleBlockItem(velvetCurtainDrape);
        DeferredItem<BlockItem> obsidianBalustradeRailingItem = items.registerSimpleBlockItem(obsidianBalustradeRailing);
        DeferredItem<BlockItem> sculptedRoseUrnItem = items.registerSimpleBlockItem(sculptedRoseUrn);
        DeferredItem<BlockItem> obsidianBrazierObeliskItem = items.registerSimpleBlockItem(obsidianBrazierObelisk);

        RegisteredGrandArchV5 result = new RegisteredGrandArchV5(
                gildedObsidianBricks,
                gildedObsidianPillar,
                chiseledSovereignBasalt,
                roseCrystalMosaicTile,
                cyanCircuitPanelBlock,
                glowingGooGlassTankBlock,
                velvetCurtainDrape,
                obsidianBalustradeRailing,
                sculptedRoseUrn,
                obsidianBrazierObelisk,
                gildedObsidianBricksItem,
                gildedObsidianPillarItem,
                chiseledSovereignBasaltItem,
                roseCrystalMosaicTileItem,
                cyanCircuitPanelBlockItem,
                glowingGooGlassTankBlockItem,
                velvetCurtainDrapeItem,
                obsidianBalustradeRailingItem,
                sculptedRoseUrnItem,
                obsidianBrazierObeliskItem
        );
        registered = result;
        return result;
    }

    /** Returns the most recently registered holders, or {@code null} if not yet wired. */
    public static RegisteredGrandArchV5 getRegistered() {
        return registered;
    }

    private static BlockBehaviour.Properties gildedObsidianProps() {
        return BlockBehaviour.Properties.of()
                .mapColor(MapColor.COLOR_BLACK)
                .strength(5.5F, 24.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.DEEPSLATE_BRICKS);
    }

    private static BlockBehaviour.Properties nonOccludingDecorProps(MapColor color, int lightLevel) {
        BlockBehaviour.Properties props = BlockBehaviour.Properties.of()
                .mapColor(color)
                .noOcclusion()
                .isRedstoneConductor((s, l, p) -> false)
                .isSuffocating((s, l, p) -> false)
                .isViewBlocking((s, l, p, a) -> false);
        if (lightLevel > 0) {
            props = props.lightLevel(state -> lightLevel);
        }
        return props;
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredGrandArchV5(
            DeferredBlock<Block> gildedObsidianBricks,
            DeferredBlock<RotatedPillarBlock> gildedObsidianPillar,
            DeferredBlock<Block> chiseledSovereignBasalt,
            DeferredBlock<Block> roseCrystalMosaicTile,
            DeferredBlock<Block> cyanCircuitPanelBlock,
            DeferredBlock<GlowingGooGlassTankBlock> glowingGooGlassTankBlock,
            DeferredBlock<GothicFacingDecorBlock> velvetCurtainDrape,
            DeferredBlock<GothicFacingDecorBlock> obsidianBalustradeRailing,
            DeferredBlock<GothicCrystalFixtureBlock> sculptedRoseUrn,
            DeferredBlock<GothicCrystalFixtureBlock> obsidianBrazierObelisk,
            DeferredItem<BlockItem> gildedObsidianBricksItem,
            DeferredItem<BlockItem> gildedObsidianPillarItem,
            DeferredItem<BlockItem> chiseledSovereignBasaltItem,
            DeferredItem<BlockItem> roseCrystalMosaicTileItem,
            DeferredItem<BlockItem> cyanCircuitPanelBlockItem,
            DeferredItem<BlockItem> glowingGooGlassTankBlockItem,
            DeferredItem<BlockItem> velvetCurtainDrapeItem,
            DeferredItem<BlockItem> obsidianBalustradeRailingItem,
            DeferredItem<BlockItem> sculptedRoseUrnItem,
            DeferredItem<BlockItem> obsidianBrazierObeliskItem
    ) {
        public List<DeferredBlock<? extends Block>> blocks() {
            return List.of(
                    gildedObsidianBricks,
                    gildedObsidianPillar,
                    chiseledSovereignBasalt,
                    roseCrystalMosaicTile,
                    cyanCircuitPanelBlock,
                    glowingGooGlassTankBlock,
                    velvetCurtainDrape,
                    obsidianBalustradeRailing,
                    sculptedRoseUrn,
                    obsidianBrazierObelisk
            );
        }

        public List<DeferredItem<BlockItem>> items() {
            return List.of(
                    gildedObsidianBricksItem,
                    gildedObsidianPillarItem,
                    chiseledSovereignBasaltItem,
                    roseCrystalMosaicTileItem,
                    cyanCircuitPanelBlockItem,
                    glowingGooGlassTankBlockItem,
                    velvetCurtainDrapeItem,
                    obsidianBalustradeRailingItem,
                    sculptedRoseUrnItem,
                    obsidianBrazierObeliskItem
            );
        }
    }
}
