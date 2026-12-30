package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.decor.GrandDecorV9Block.GrandKind;
import com.latexcraft.v2.decor.LabFurnitureBlock.BoxBounds;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.DyeColor;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.StainedGlassPaneBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Standalone Wave {@code v1.0.67} ("The Eternal Sovereign Masterpiece") registry for the
 * **10 Final Grand Decorative, Lighting &amp; Display Blocks** and matching {@link BlockItem}s:
 *
 * <ol>
 *   <li>{@code latexcraft:obsidian_rose_chandelier_grand} — Grand hanging rose-crystal obsidian chandelier ({@code light = 15})</li>
 *   <li>{@code latexcraft:amethyst_stained_glass_pane} — Translucent leaded amethyst stained glass pane ({@link StainedGlassPaneBlock})</li>
 *   <li>{@code latexcraft:rose_stained_glass_pane} — Translucent leaded rose stained glass pane ({@link StainedGlassPaneBlock})</li>
 *   <li>{@code latexcraft:gilded_obsidian_fence} — Sculpted gilded obsidian palace fence ({@link FenceBlock}, {@code #minecraft:fences})</li>
 *   <li>{@code latexcraft:gilded_obsidian_fence_gate} — Ornate gilded obsidian palace fence gate ({@link FenceGateBlock}, {@code #minecraft:fence_gates})</li>
 *   <li>{@code latexcraft:velvet_carpet_runner} — Royal gilded crimson-velvet carpet runner</li>
 *   <li>{@code latexcraft:obsidian_trophy_display_shelf} — Backlit obsidian &amp; velvet museum trophy display shelf</li>
 *   <li>{@code latexcraft:bioluminescent_floor_grate} — Sculpted openwork luminous floor grate ({@code light = 10}, 3 energy tints)</li>
 *   <li>{@code latexcraft:chrome_hologram_globe} — Interactive brushed-chrome hologram globe ({@code light = 13}, cycles Planet / Galaxy / Pantheon)</li>
 *   <li>{@code latexcraft:obsidian_incense_censer} — Ornate obsidian-gold incense censer ({@code light = 11}, gentle rising rose-lavender smoke)</li>
 * </ol>
 *
 * <p>100% dedicated-server safe (zero client imports): invoke
 * {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during mod bootstrap.
 */
public final class ModGrandDecorV9 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String OBSIDIAN_ROSE_CHANDELIER_GRAND_ID = "obsidian_rose_chandelier_grand";
    public static final String AMETHYST_STAINED_GLASS_PANE_ID = "amethyst_stained_glass_pane";
    public static final String ROSE_STAINED_GLASS_PANE_ID = "rose_stained_glass_pane";
    public static final String GILDED_OBSIDIAN_FENCE_ID = "gilded_obsidian_fence";
    public static final String GILDED_OBSIDIAN_FENCE_GATE_ID = "gilded_obsidian_fence_gate";
    public static final String VELVET_CARPET_RUNNER_ID = "velvet_carpet_runner";
    public static final String OBSIDIAN_TROPHY_DISPLAY_SHELF_ID = "obsidian_trophy_display_shelf";
    public static final String BIOLUMINESCENT_FLOOR_GRATE_ID = "bioluminescent_floor_grate";
    public static final String CHROME_HOLOGRAM_GLOBE_ID = "chrome_hologram_globe";
    public static final String OBSIDIAN_INCENSE_CENSER_ID = "obsidian_incense_censer";

    /** Canonical ordered list of all 10 Wave v1.0.67 Grand Decorative block IDs. */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            OBSIDIAN_ROSE_CHANDELIER_GRAND_ID,
            AMETHYST_STAINED_GLASS_PANE_ID,
            ROSE_STAINED_GLASS_PANE_ID,
            GILDED_OBSIDIAN_FENCE_ID,
            GILDED_OBSIDIAN_FENCE_GATE_ID,
            VELVET_CARPET_RUNNER_ID,
            OBSIDIAN_TROPHY_DISPLAY_SHELF_ID,
            BIOLUMINESCENT_FLOOR_GRATE_ID,
            CHROME_HOLOGRAM_GLOBE_ID,
            OBSIDIAN_INCENSE_CENSER_ID
    );

    public static final List<String> ALL_BLOCK_IDS = REGISTERED_BLOCK_IDS;

    public static final List<String> STAINED_GLASS_PANE_IDS = List.of(
            AMETHYST_STAINED_GLASS_PANE_ID,
            ROSE_STAINED_GLASS_PANE_ID
    );

    public static final List<String> FENCE_IDS = List.of(GILDED_OBSIDIAN_FENCE_ID);
    public static final List<String> FENCE_GATE_IDS = List.of(GILDED_OBSIDIAN_FENCE_GATE_ID);

    /** Peak luminance emitted by each Wave v1.0.67 block. */
    public static final Map<String, Integer> PEAK_LIGHT_LEVELS = Map.of(
            OBSIDIAN_ROSE_CHANDELIER_GRAND_ID, 15,
            AMETHYST_STAINED_GLASS_PANE_ID, 0,
            ROSE_STAINED_GLASS_PANE_ID, 0,
            GILDED_OBSIDIAN_FENCE_ID, 0,
            GILDED_OBSIDIAN_FENCE_GATE_ID, 0,
            VELVET_CARPET_RUNNER_ID, 3,
            OBSIDIAN_TROPHY_DISPLAY_SHELF_ID, 5,
            BIOLUMINESCENT_FLOOR_GRATE_ID, 10,
            CHROME_HOLOGRAM_GLOBE_ID, 13,
            OBSIDIAN_INCENSE_CENSER_ID, 11
    );

    // North-facing pixel-space VoxelShapes (0..16) for the 6 sculpted GrandDecorV9Block variants
    public static final List<BoxBounds> CHANDELIER_BOXES = List.of(
            new BoxBounds(6.0, 11.0, 6.0, 10.0, 16.0, 10.0),
            new BoxBounds(1.5, 3.0, 1.5, 14.5, 11.0, 14.5)
    );

    public static final List<BoxBounds> CARPET_RUNNER_BOXES = List.of(
            new BoxBounds(0.0, 0.0, 0.0, 16.0, 1.5, 16.0)
    );

    public static final List<BoxBounds> TROPHY_SHELF_BOXES = List.of(
            new BoxBounds(0.5, 0.0, 8.0, 15.5, 15.5, 16.0)
    );

    public static final List<BoxBounds> FLOOR_GRATE_BOXES = List.of(
            new BoxBounds(0.0, 0.0, 0.0, 16.0, 16.0, 16.0)
    );

    public static final List<BoxBounds> HOLOGRAM_GLOBE_BOXES = List.of(
            new BoxBounds(3.0, 0.0, 3.0, 13.0, 4.5, 13.0),
            new BoxBounds(2.5, 4.5, 2.5, 13.5, 15.5, 13.5)
    );

    public static final List<BoxBounds> INCENSE_CENSER_BOXES = List.of(
            new BoxBounds(4.0, 0.0, 4.0, 12.0, 5.0, 12.0),
            new BoxBounds(3.5, 5.0, 3.5, 12.5, 13.0, 12.5)
    );

    private static volatile RegisteredGrandDecorV9 registered;

    private ModGrandDecorV9() {}

    /**
     * Registers all 10 Wave v1.0.67 Grand Decorative blocks and matching {@link BlockItem}s into
     * caller-supplied DeferredRegisters and caches the resulting holder bundle.
     */
    public static RegisteredGrandDecorV9 register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<GrandDecorV9Block> chandelier = blocks.registerBlock(
                OBSIDIAN_ROSE_CHANDELIER_GRAND_ID,
                props -> new GrandDecorV9Block(props, GrandKind.OBSIDIAN_ROSE_CHANDELIER_GRAND, CHANDELIER_BOXES),
                () -> dynamicGrandProps(MapColor.GOLD, GrandKind.OBSIDIAN_ROSE_CHANDELIER_GRAND)
                        .strength(3.2F, 14.0F)
                        .sound(BlockSoundSets.LANTERN)
        );

        DeferredBlock<StainedGlassPaneBlock> amethystPane = blocks.registerBlock(
                AMETHYST_STAINED_GLASS_PANE_ID,
                props -> new StainedGlassPaneBlock(DyeColor.PURPLE, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PURPLE)
                        .strength(0.6F, 3.0F)
                        .sound(BlockSoundSets.GLASS)
                        .noOcclusion()
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );

        DeferredBlock<StainedGlassPaneBlock> rosePane = blocks.registerBlock(
                ROSE_STAINED_GLASS_PANE_ID,
                props -> new StainedGlassPaneBlock(DyeColor.PINK, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PINK)
                        .strength(0.6F, 3.0F)
                        .sound(BlockSoundSets.GLASS)
                        .noOcclusion()
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );

        DeferredBlock<FenceBlock> gildedFence = blocks.registerBlock(
                GILDED_OBSIDIAN_FENCE_ID,
                props -> new FenceBlock(props) {
                    @Override
                    protected VoxelShape getOcclusionShape(BlockState state) {
                        return Shapes.empty();
                    }

                    @Override
                    protected boolean useShapeForLightOcclusion(BlockState state) {
                        return false;
                    }
                },
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLACK)
                        .strength(5.5F, 42.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.NETHERITE_BLOCK)
                        .noOcclusion()
        );

        DeferredBlock<FenceGateBlock> gildedFenceGate = blocks.registerBlock(
                GILDED_OBSIDIAN_FENCE_GATE_ID,
                props -> new FenceGateBlock(props, SoundEvents.COPPER_DOOR_OPEN, SoundEvents.COPPER_DOOR_CLOSE) {
                    @Override
                    protected VoxelShape getOcclusionShape(BlockState state) {
                        return Shapes.empty();
                    }

                    @Override
                    protected boolean useShapeForLightOcclusion(BlockState state) {
                        return false;
                    }
                },
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLACK)
                        .strength(5.5F, 42.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.NETHERITE_BLOCK)
                        .noOcclusion()
        );

        DeferredBlock<GrandDecorV9Block> carpetRunner = blocks.registerBlock(
                VELVET_CARPET_RUNNER_ID,
                props -> new GrandDecorV9Block(props, GrandKind.VELVET_CARPET_RUNNER, CARPET_RUNNER_BOXES),
                () -> dynamicGrandProps(MapColor.COLOR_MAGENTA, GrandKind.VELVET_CARPET_RUNNER)
                        .strength(0.8F, 2.0F)
                        .sound(BlockSoundSets.WOOL)
        );

        DeferredBlock<GrandDecorV9Block> trophyShelf = blocks.registerBlock(
                OBSIDIAN_TROPHY_DISPLAY_SHELF_ID,
                props -> new GrandDecorV9Block(props, GrandKind.OBSIDIAN_TROPHY_DISPLAY_SHELF, TROPHY_SHELF_BOXES),
                () -> dynamicGrandProps(MapColor.COLOR_BLACK, GrandKind.OBSIDIAN_TROPHY_DISPLAY_SHELF)
                        .strength(4.2F, 24.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.DEEPSLATE_BRICKS)
        );

        DeferredBlock<GrandDecorV9Block> floorGrate = blocks.registerBlock(
                BIOLUMINESCENT_FLOOR_GRATE_ID,
                props -> new GrandDecorV9Block(props, GrandKind.BIOLUMINESCENT_FLOOR_GRATE, FLOOR_GRATE_BOXES),
                () -> dynamicGrandProps(MapColor.COLOR_CYAN, GrandKind.BIOLUMINESCENT_FLOOR_GRATE)
                        .strength(3.8F, 16.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.METAL)
        );

        DeferredBlock<GrandDecorV9Block> hologramGlobe = blocks.registerBlock(
                CHROME_HOLOGRAM_GLOBE_ID,
                props -> new GrandDecorV9Block(props, GrandKind.CHROME_HOLOGRAM_GLOBE, HOLOGRAM_GLOBE_BOXES),
                () -> dynamicGrandProps(MapColor.METAL, GrandKind.CHROME_HOLOGRAM_GLOBE)
                        .strength(3.4F, 14.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.AMETHYST_BLOCK)
        );

        DeferredBlock<GrandDecorV9Block> incenseCenser = blocks.registerBlock(
                OBSIDIAN_INCENSE_CENSER_ID,
                props -> new GrandDecorV9Block(props, GrandKind.OBSIDIAN_INCENSE_CENSER, INCENSE_CENSER_BOXES),
                () -> dynamicGrandProps(MapColor.COLOR_PURPLE, GrandKind.OBSIDIAN_INCENSE_CENSER)
                        .strength(2.8F, 12.0F)
                        .sound(BlockSoundSets.LANTERN)
        );

        DeferredItem<BlockItem> chandelierItem = items.registerSimpleBlockItem(chandelier);
        DeferredItem<BlockItem> amethystPaneItem = items.registerSimpleBlockItem(amethystPane);
        DeferredItem<BlockItem> rosePaneItem = items.registerSimpleBlockItem(rosePane);
        DeferredItem<BlockItem> gildedFenceItem = items.registerSimpleBlockItem(gildedFence);
        DeferredItem<BlockItem> gildedFenceGateItem = items.registerSimpleBlockItem(gildedFenceGate);
        DeferredItem<BlockItem> carpetRunnerItem = items.registerSimpleBlockItem(carpetRunner);
        DeferredItem<BlockItem> trophyShelfItem = items.registerSimpleBlockItem(trophyShelf);
        DeferredItem<BlockItem> floorGrateItem = items.registerSimpleBlockItem(floorGrate);
        DeferredItem<BlockItem> hologramGlobeItem = items.registerSimpleBlockItem(hologramGlobe);
        DeferredItem<BlockItem> incenseCenserItem = items.registerSimpleBlockItem(incenseCenser);

        RegisteredGrandDecorV9 bundle = new RegisteredGrandDecorV9(
                chandelier,
                amethystPane,
                rosePane,
                gildedFence,
                gildedFenceGate,
                carpetRunner,
                trophyShelf,
                floorGrate,
                hologramGlobe,
                incenseCenser,
                chandelierItem,
                amethystPaneItem,
                rosePaneItem,
                gildedFenceItem,
                gildedFenceGateItem,
                carpetRunnerItem,
                trophyShelfItem,
                floorGrateItem,
                hologramGlobeItem,
                incenseCenserItem
        );
        registered = bundle;
        return bundle;
    }

    public static @Nullable RegisteredGrandDecorV9 getRegistered() {
        return registered;
    }

    private static BlockBehaviour.Properties dynamicGrandProps(MapColor color, GrandKind kind) {
        return BlockBehaviour.Properties.of()
                .mapColor(color)
                .noOcclusion()
                .lightLevel(state -> GrandDecorV9Block.computeLightLevel(
                        kind, state.getValue(GrandDecorV9Block.MODE)))
                .isRedstoneConductor((s, l, p) -> false)
                .isSuffocating((s, l, p) -> false)
                .isViewBlocking((s, l, p, a) -> false);
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredGrandDecorV9(
            DeferredBlock<GrandDecorV9Block> obsidianRoseChandelierGrand,
            DeferredBlock<StainedGlassPaneBlock> amethystStainedGlassPane,
            DeferredBlock<StainedGlassPaneBlock> roseStainedGlassPane,
            DeferredBlock<FenceBlock> gildedObsidianFence,
            DeferredBlock<FenceGateBlock> gildedObsidianFenceGate,
            DeferredBlock<GrandDecorV9Block> velvetCarpetRunner,
            DeferredBlock<GrandDecorV9Block> obsidianTrophyDisplayShelf,
            DeferredBlock<GrandDecorV9Block> bioluminescentFloorGrate,
            DeferredBlock<GrandDecorV9Block> chromeHologramGlobe,
            DeferredBlock<GrandDecorV9Block> obsidianIncenseCenser,
            DeferredItem<BlockItem> obsidianRoseChandelierGrandItem,
            DeferredItem<BlockItem> amethystStainedGlassPaneItem,
            DeferredItem<BlockItem> roseStainedGlassPaneItem,
            DeferredItem<BlockItem> gildedObsidianFenceItem,
            DeferredItem<BlockItem> gildedObsidianFenceGateItem,
            DeferredItem<BlockItem> velvetCarpetRunnerItem,
            DeferredItem<BlockItem> obsidianTrophyDisplayShelfItem,
            DeferredItem<BlockItem> bioluminescentFloorGrateItem,
            DeferredItem<BlockItem> chromeHologramGlobeItem,
            DeferredItem<BlockItem> obsidianIncenseCenserItem
    ) {
        public List<DeferredBlock<? extends Block>> blocksAsList() {
            return List.of(
                    obsidianRoseChandelierGrand,
                    amethystStainedGlassPane,
                    roseStainedGlassPane,
                    gildedObsidianFence,
                    gildedObsidianFenceGate,
                    velvetCarpetRunner,
                    obsidianTrophyDisplayShelf,
                    bioluminescentFloorGrate,
                    chromeHologramGlobe,
                    obsidianIncenseCenser
            );
        }

        public List<DeferredItem<BlockItem>> itemsAsList() {
            return List.of(
                    obsidianRoseChandelierGrandItem,
                    amethystStainedGlassPaneItem,
                    roseStainedGlassPaneItem,
                    gildedObsidianFenceItem,
                    gildedObsidianFenceGateItem,
                    velvetCarpetRunnerItem,
                    obsidianTrophyDisplayShelfItem,
                    bioluminescentFloorGrateItem,
                    chromeHologramGlobeItem,
                    obsidianIncenseCenserItem
            );
        }
    }
}
