package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Objects;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Track-H (v1.0.61) registry for all 8 Handcrafted Gothic &amp; Cathedral 3D Decor
 * blocks and matching {@link BlockItem}s.
 *
 * <p>Kept strictly standalone and dedicated-server safe (zero {@code net.minecraft.client.*}
 * references): invoke {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during
 * mod initialization without modifying shared registry classes.
 */
public final class ModGothicDecorV3 {
    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String ROSE_STAINED_GLASS_WINDOW_ID = "rose_stained_glass_window";
    public static final String VIOLET_STAINED_GLASS_WINDOW_ID = "violet_stained_glass_window";
    public static final String OBSIDIAN_GARGOYLE_STATUE_ID = "obsidian_gargoyle_statue";
    public static final String LATEX_CRYSTAL_CHANDELIER_ID = "latex_crystal_chandelier";
    public static final String CRIMSON_CRYSTAL_BRAZIER_ID = "crimson_crystal_brazier";
    public static final String AMETHYST_CRYSTAL_BRAZIER_ID = "amethyst_crystal_brazier";
    public static final String CARVED_OBSIDIAN_ARCH_TRIM_ID = "carved_obsidian_arch_trim";
    public static final String GILDED_BASALT_CANDELABRA_ID = "gilded_basalt_candelabra";

    public static final List<String> GOTHIC_DECOR_BLOCK_IDS = List.of(
            ROSE_STAINED_GLASS_WINDOW_ID,
            VIOLET_STAINED_GLASS_WINDOW_ID,
            OBSIDIAN_GARGOYLE_STATUE_ID,
            LATEX_CRYSTAL_CHANDELIER_ID,
            CRIMSON_CRYSTAL_BRAZIER_ID,
            AMETHYST_CRYSTAL_BRAZIER_ID,
            CARVED_OBSIDIAN_ARCH_TRIM_ID,
            GILDED_BASALT_CANDELABRA_ID
    );

    public static final int CHANDELIER_LIGHT_LEVEL = 15;
    public static final int BRAZIER_LIGHT_LEVEL = 14;
    public static final int CANDELABRA_LIGHT_LEVEL = 14;

    private static final VoxelShape GARGOYLE_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 15.0, 14.0);
    private static final VoxelShape CHANDELIER_SHAPE = Block.box(1.5, 2.5, 1.5, 14.5, 16.0, 14.5);
    private static final VoxelShape BRAZIER_SHAPE = Block.box(2.5, 0.0, 2.5, 13.5, 15.0, 13.5);

    private static final VoxelShape ARCH_TRIM_NORTH = Block.box(0.0, 8.0, 10.0, 16.0, 16.0, 16.0);
    private static final VoxelShape ARCH_TRIM_EAST = Block.box(0.0, 8.0, 0.0, 6.0, 16.0, 16.0);
    private static final VoxelShape ARCH_TRIM_SOUTH = Block.box(0.0, 8.0, 0.0, 16.0, 16.0, 6.0);
    private static final VoxelShape ARCH_TRIM_WEST = Block.box(10.0, 8.0, 0.0, 16.0, 16.0, 16.0);

    private static final VoxelShape CANDELABRA_NS = Block.box(2.0, 0.0, 5.0, 14.0, 15.5, 11.0);
    private static final VoxelShape CANDELABRA_EW = Block.box(5.0, 0.0, 2.0, 11.0, 15.5, 14.0);

    private static volatile RegisteredGothicDecor registered;

    private ModGothicDecorV3() {}

    /**
     * Registers all 8 Gothic &amp; Cathedral 3D decor blocks and matching {@link BlockItem}s into
     * caller-supplied DeferredRegisters and caches the resulting holder bundle.
     */
    public static RegisteredGothicDecor register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<GothicStainedGlassWindowBlock> roseWindow = blocks.registerBlock(
                ROSE_STAINED_GLASS_WINDOW_ID,
                GothicStainedGlassWindowBlock::new,
                () -> stainedGlassProps(MapColor.COLOR_PINK)
        );
        DeferredBlock<GothicStainedGlassWindowBlock> violetWindow = blocks.registerBlock(
                VIOLET_STAINED_GLASS_WINDOW_ID,
                GothicStainedGlassWindowBlock::new,
                () -> stainedGlassProps(MapColor.COLOR_PURPLE)
        );
        DeferredBlock<GothicFacingDecorBlock> gargoyle = blocks.registerBlock(
                OBSIDIAN_GARGOYLE_STATUE_ID,
                props -> new GothicFacingDecorBlock(
                        GARGOYLE_SHAPE, GARGOYLE_SHAPE, GARGOYLE_SHAPE, GARGOYLE_SHAPE, false, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLACK)
                        .strength(4.0F, 14.0F)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .sound(BlockSoundSets.BASALT)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );
        DeferredBlock<GothicCrystalFixtureBlock> chandelier = blocks.registerBlock(
                LATEX_CRYSTAL_CHANDELIER_ID,
                props -> new GothicCrystalFixtureBlock(CHANDELIER_SHAPE, 0xE678DC, 0.42, true, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.METAL)
                        .strength(3.2F, 10.0F)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .lightLevel(state -> CHANDELIER_LIGHT_LEVEL)
                        .sound(BlockSoundSets.METAL)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );
        DeferredBlock<GothicCrystalFixtureBlock> crimsonBrazier = blocks.registerBlock(
                CRIMSON_CRYSTAL_BRAZIER_ID,
                props -> new GothicCrystalFixtureBlock(BRAZIER_SHAPE, 0xFF4C86, 0.86, true, props),
                () -> brazierProps(MapColor.COLOR_RED)
        );
        DeferredBlock<GothicCrystalFixtureBlock> amethystBrazier = blocks.registerBlock(
                AMETHYST_CRYSTAL_BRAZIER_ID,
                props -> new GothicCrystalFixtureBlock(BRAZIER_SHAPE, 0xB862FA, 0.86, true, props),
                () -> brazierProps(MapColor.COLOR_PURPLE)
        );
        DeferredBlock<GothicFacingDecorBlock> archTrim = blocks.registerBlock(
                CARVED_OBSIDIAN_ARCH_TRIM_ID,
                props -> new GothicFacingDecorBlock(
                        ARCH_TRIM_NORTH, ARCH_TRIM_EAST, ARCH_TRIM_SOUTH, ARCH_TRIM_WEST, false, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLACK)
                        .strength(3.8F, 12.0F)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .sound(BlockSoundSets.DEEPSLATE_BRICKS)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );
        DeferredBlock<GothicFacingDecorBlock> candelabra = blocks.registerBlock(
                GILDED_BASALT_CANDELABRA_ID,
                props -> new GothicFacingDecorBlock(
                        CANDELABRA_NS, CANDELABRA_EW, CANDELABRA_NS, CANDELABRA_EW, true, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.GOLD)
                        .strength(3.0F, 9.0F)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .lightLevel(state -> CANDELABRA_LIGHT_LEVEL)
                        .sound(BlockSoundSets.METAL)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );

        DeferredItem<BlockItem> roseWindowItem = items.registerSimpleBlockItem(roseWindow);
        DeferredItem<BlockItem> violetWindowItem = items.registerSimpleBlockItem(violetWindow);
        DeferredItem<BlockItem> gargoyleItem = items.registerSimpleBlockItem(gargoyle);
        DeferredItem<BlockItem> chandelierItem = items.registerSimpleBlockItem(chandelier);
        DeferredItem<BlockItem> crimsonBrazierItem = items.registerSimpleBlockItem(crimsonBrazier);
        DeferredItem<BlockItem> amethystBrazierItem = items.registerSimpleBlockItem(amethystBrazier);
        DeferredItem<BlockItem> archTrimItem = items.registerSimpleBlockItem(archTrim);
        DeferredItem<BlockItem> candelabraItem = items.registerSimpleBlockItem(candelabra);

        RegisteredGothicDecor result = new RegisteredGothicDecor(
                roseWindow, violetWindow, gargoyle, chandelier,
                crimsonBrazier, amethystBrazier, archTrim, candelabra,
                roseWindowItem, violetWindowItem, gargoyleItem, chandelierItem,
                crimsonBrazierItem, amethystBrazierItem, archTrimItem, candelabraItem
        );
        registered = result;
        return result;
    }

    public static RegisteredGothicDecor getRegistered() {
        return registered;
    }

    private static BlockBehaviour.Properties stainedGlassProps(MapColor color) {
        return BlockBehaviour.Properties.of()
                .mapColor(color)
                .strength(3.5F, 12.0F)
                .requiresCorrectToolForDrops()
                .noOcclusion()
                .lightLevel(state -> GothicStainedGlassWindowBlock.LIGHT_LEVEL)
                .sound(BlockSoundSets.GLASS)
                .isValidSpawn((s, l, p, e) -> false)
                .isRedstoneConductor((s, l, p) -> false)
                .isSuffocating((s, l, p) -> false)
                .isViewBlocking((s, l, p, a) -> false);
    }

    private static BlockBehaviour.Properties brazierProps(MapColor color) {
        return BlockBehaviour.Properties.of()
                .mapColor(color)
                .strength(3.6F, 11.0F)
                .requiresCorrectToolForDrops()
                .noOcclusion()
                .lightLevel(state -> BRAZIER_LIGHT_LEVEL)
                .sound(BlockSoundSets.AMETHYST_BLOCK)
                .isRedstoneConductor((s, l, p) -> false)
                .isSuffocating((s, l, p) -> false)
                .isViewBlocking((s, l, p, a) -> false);
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredGothicDecor(
            DeferredBlock<GothicStainedGlassWindowBlock> roseStainedGlassWindow,
            DeferredBlock<GothicStainedGlassWindowBlock> violetStainedGlassWindow,
            DeferredBlock<GothicFacingDecorBlock> obsidianGargoyleStatue,
            DeferredBlock<GothicCrystalFixtureBlock> latexCrystalChandelier,
            DeferredBlock<GothicCrystalFixtureBlock> crimsonCrystalBrazier,
            DeferredBlock<GothicCrystalFixtureBlock> amethystCrystalBrazier,
            DeferredBlock<GothicFacingDecorBlock> carvedObsidianArchTrim,
            DeferredBlock<GothicFacingDecorBlock> gildedBasaltCandelabra,
            DeferredItem<BlockItem> roseStainedGlassWindowItem,
            DeferredItem<BlockItem> violetStainedGlassWindowItem,
            DeferredItem<BlockItem> obsidianGargoyleStatueItem,
            DeferredItem<BlockItem> latexCrystalChandelierItem,
            DeferredItem<BlockItem> crimsonCrystalBrazierItem,
            DeferredItem<BlockItem> amethystCrystalBrazierItem,
            DeferredItem<BlockItem> carvedObsidianArchTrimItem,
            DeferredItem<BlockItem> gildedBasaltCandelabraItem
    ) {
        public List<DeferredBlock<? extends Block>> blocks() {
            return List.of(
                    roseStainedGlassWindow,
                    violetStainedGlassWindow,
                    obsidianGargoyleStatue,
                    latexCrystalChandelier,
                    crimsonCrystalBrazier,
                    amethystCrystalBrazier,
                    carvedObsidianArchTrim,
                    gildedBasaltCandelabra
            );
        }

        public List<DeferredItem<BlockItem>> items() {
            return List.of(
                    roseStainedGlassWindowItem,
                    violetStainedGlassWindowItem,
                    obsidianGargoyleStatueItem,
                    latexCrystalChandelierItem,
                    crimsonCrystalBrazierItem,
                    amethystCrystalBrazierItem,
                    carvedObsidianArchTrimItem,
                    gildedBasaltCandelabraItem
            );
        }
    }
}
