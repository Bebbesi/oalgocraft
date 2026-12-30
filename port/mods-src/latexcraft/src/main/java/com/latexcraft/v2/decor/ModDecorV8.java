package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.decor.DecorV8Block.DecorKind;
import com.latexcraft.v2.decor.LabFurnitureBlock.BoxBounds;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Standalone Wave {@code v1.0.66} ("The Grand Sovereign Apotheosis") registry for
 * **10 Sculpted 3D Luxury, Cathedral, &amp; Laboratory Decor Blocks** and matching {@link BlockItem}s,
 * paired with **+4 Original MC 26.4 Latex Dimension Painting Variants** (12 total across v64 + v66):
 *
 * <ol>
 *   <li>{@code latexcraft:obsidian_pipe_organ} — Gothic pipe organ (right-click plays 5 layered minor cathedral chords)</li>
 *   <li>{@code latexcraft:velvet_royal_rug_carpet} — Plush gilded crimson-velvet royal carpet runner</li>
 *   <li>{@code latexcraft:amethyst_crystal_globe} — Celestial amethyst armillary globe ({@code light = 12})</li>
 *   <li>{@code latexcraft:chrome_specimen_display_case} — Brushed-chrome containment specimen display case</li>
 *   <li>{@code latexcraft:gilded_wall_sconce} — Gilded obsidian gothic lantern wall sconce ({@code light = 14})</li>
 *   <li>{@code latexcraft:obsidian_arched_window_frame} — Pointed-arch obsidian stained-glass gothic window frame</li>
 *   <li>{@code latexcraft:bioluminescent_bonsai_pot} — Glowing rose-cyan bonsai planter ({@code light = 8})</li>
 *   <li>{@code latexcraft:velvet_cushion_ottoman} — Plush royal ottoman sittable via {@link DecorSeatEntity}</li>
 *   <li>{@code latexcraft:chrome_control_console_desk} — Futuristic chrome telemetry console desk</li>
 *   <li>{@code latexcraft:rose_quartz_pedestal_table} — Sculpted rose-quartz &amp; gilded obsidian pedestal table</li>
 * </ol>
 *
 * <p>Kept strictly standalone and dedicated-server safe (zero client imports): invoke
 * {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during mod bootstrap.
 */
public final class ModDecorV8 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String OBSIDIAN_PIPE_ORGAN_ID = "obsidian_pipe_organ";
    public static final String VELVET_ROYAL_RUG_CARPET_ID = "velvet_royal_rug_carpet";
    public static final String AMETHYST_CRYSTAL_GLOBE_ID = "amethyst_crystal_globe";
    public static final String CHROME_SPECIMEN_DISPLAY_CASE_ID = "chrome_specimen_display_case";
    public static final String GILDED_WALL_SCONCE_ID = "gilded_wall_sconce";
    public static final String OBSIDIAN_ARCHED_WINDOW_FRAME_ID = "obsidian_arched_window_frame";
    public static final String BIOLUMINESCENT_BONSAI_POT_ID = "bioluminescent_bonsai_pot";
    public static final String VELVET_CUSHION_OTTOMAN_ID = "velvet_cushion_ottoman";
    public static final String CHROME_CONTROL_CONSOLE_DESK_ID = "chrome_control_console_desk";
    public static final String ROSE_QUARTZ_PEDESTAL_TABLE_ID = "rose_quartz_pedestal_table";

    /** Canonical ordered list of all 10 Wave v1.0.66 sculpted 3D decor block IDs. */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            OBSIDIAN_PIPE_ORGAN_ID,
            VELVET_ROYAL_RUG_CARPET_ID,
            AMETHYST_CRYSTAL_GLOBE_ID,
            CHROME_SPECIMEN_DISPLAY_CASE_ID,
            GILDED_WALL_SCONCE_ID,
            OBSIDIAN_ARCHED_WINDOW_FRAME_ID,
            BIOLUMINESCENT_BONSAI_POT_ID,
            VELVET_CUSHION_OTTOMAN_ID,
            CHROME_CONTROL_CONSOLE_DESK_ID,
            ROSE_QUARTZ_PEDESTAL_TABLE_ID
    );

    public static final List<String> ALL_BLOCK_IDS = REGISTERED_BLOCK_IDS;

    /** Canonical ordered list of the +4 new Wave v1.0.66 Latex Dimension painting variants (12 total). */
    public static final List<String> PAINTING_VARIANT_IDS = List.of(
            "eclipse_archon_monolith",
            "velvet_hydra_depths",
            "amethyst_fox_moonlight",
            "floating_citadel_spires"
    );

    /** Peak luminance emitted by each Wave v1.0.66 decor block. */
    public static final Map<String, Integer> PEAK_LIGHT_LEVELS = Map.of(
            OBSIDIAN_PIPE_ORGAN_ID, 9,
            VELVET_ROYAL_RUG_CARPET_ID, 3,
            AMETHYST_CRYSTAL_GLOBE_ID, 12,
            CHROME_SPECIMEN_DISPLAY_CASE_ID, 7,
            GILDED_WALL_SCONCE_ID, 14,
            OBSIDIAN_ARCHED_WINDOW_FRAME_ID, 6,
            BIOLUMINESCENT_BONSAI_POT_ID, 8,
            VELVET_CUSHION_OTTOMAN_ID, 4,
            CHROME_CONTROL_CONSOLE_DESK_ID, 8,
            ROSE_QUARTZ_PEDESTAL_TABLE_ID, 6
    );

    // North-facing pixel-space collision & selection VoxelShapes (0..16)
    public static final List<BoxBounds> OBSIDIAN_PIPE_ORGAN_BOXES = List.of(
            new BoxBounds(0.5, 0.0, 2.0, 15.5, 10.0, 15.5),
            new BoxBounds(1.0, 10.0, 8.0, 15.0, 16.0, 15.5)
    );

    public static final List<BoxBounds> VELVET_ROYAL_RUG_CARPET_BOXES = List.of(
            new BoxBounds(0.0, 0.0, 0.0, 16.0, 1.25, 16.0)
    );

    public static final List<BoxBounds> AMETHYST_CRYSTAL_GLOBE_BOXES = List.of(
            new BoxBounds(3.5, 0.0, 3.5, 12.5, 4.0, 12.5),
            new BoxBounds(3.0, 4.0, 3.0, 13.0, 15.5, 13.0)
    );

    public static final List<BoxBounds> CHROME_SPECIMEN_DISPLAY_CASE_BOXES = List.of(
            new BoxBounds(1.5, 0.0, 1.5, 14.5, 5.0, 14.5),
            new BoxBounds(2.0, 5.0, 2.0, 14.0, 15.5, 14.0)
    );

    public static final List<BoxBounds> GILDED_WALL_SCONCE_BOXES = List.of(
            new BoxBounds(4.0, 2.5, 7.5, 12.0, 14.5, 16.0)
    );

    public static final List<BoxBounds> OBSIDIAN_ARCHED_WINDOW_FRAME_BOXES = List.of(
            new BoxBounds(0.0, 0.0, 5.5, 16.0, 16.0, 10.5)
    );

    public static final List<BoxBounds> BIOLUMINESCENT_BONSAI_POT_BOXES = List.of(
            new BoxBounds(3.0, 0.0, 3.0, 13.0, 5.5, 13.0),
            new BoxBounds(2.0, 5.5, 2.0, 14.0, 15.0, 14.0)
    );

    public static final List<BoxBounds> VELVET_CUSHION_OTTOMAN_BOXES = List.of(
            new BoxBounds(2.0, 0.0, 2.0, 14.0, 8.5, 14.0)
    );

    public static final List<BoxBounds> CHROME_CONTROL_CONSOLE_DESK_BOXES = List.of(
            new BoxBounds(0.5, 0.0, 1.5, 15.5, 10.5, 15.0),
            new BoxBounds(1.0, 10.5, 6.0, 15.0, 15.5, 15.0)
    );

    public static final List<BoxBounds> ROSE_QUARTZ_PEDESTAL_TABLE_BOXES = List.of(
            new BoxBounds(3.5, 0.0, 3.5, 12.5, 11.5, 12.5),
            new BoxBounds(0.5, 11.5, 0.5, 15.5, 14.5, 15.5)
    );

    private static volatile RegisteredDecorV8 registered;

    private ModDecorV8() {}

    /**
     * Registers all 10 Wave v1.0.66 sculpted decor blocks and matching {@link BlockItem}s into
     * caller-supplied DeferredRegisters and caches the resulting holder bundle.
     */
    public static RegisteredDecorV8 register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<DecorV8Block> obsidianPipeOrgan = blocks.registerBlock(
                OBSIDIAN_PIPE_ORGAN_ID,
                props -> new DecorV8Block(props, DecorKind.OBSIDIAN_PIPE_ORGAN, OBSIDIAN_PIPE_ORGAN_BOXES),
                () -> dynamicDecorProps(MapColor.COLOR_BLACK, DecorKind.OBSIDIAN_PIPE_ORGAN)
                        .strength(4.5F, 18.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.DEEPSLATE_BRICKS)
        );
        DeferredBlock<DecorV8Block> velvetRoyalRugCarpet = blocks.registerBlock(
                VELVET_ROYAL_RUG_CARPET_ID,
                props -> new DecorV8Block(props, DecorKind.VELVET_ROYAL_RUG_CARPET, VELVET_ROYAL_RUG_CARPET_BOXES),
                () -> dynamicDecorProps(MapColor.COLOR_MAGENTA, DecorKind.VELVET_ROYAL_RUG_CARPET)
                        .strength(0.8F, 2.0F)
                        .sound(BlockSoundSets.WOOL)
        );
        DeferredBlock<DecorV8Block> amethystCrystalGlobe = blocks.registerBlock(
                AMETHYST_CRYSTAL_GLOBE_ID,
                props -> new DecorV8Block(props, DecorKind.AMETHYST_CRYSTAL_GLOBE, AMETHYST_CRYSTAL_GLOBE_BOXES),
                () -> dynamicDecorProps(MapColor.COLOR_PURPLE, DecorKind.AMETHYST_CRYSTAL_GLOBE)
                        .strength(3.0F, 12.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.AMETHYST_BLOCK)
        );
        DeferredBlock<DecorV8Block> chromeSpecimenDisplayCase = blocks.registerBlock(
                CHROME_SPECIMEN_DISPLAY_CASE_ID,
                props -> new DecorV8Block(props, DecorKind.CHROME_SPECIMEN_DISPLAY_CASE, CHROME_SPECIMEN_DISPLAY_CASE_BOXES),
                () -> dynamicDecorProps(MapColor.METAL, DecorKind.CHROME_SPECIMEN_DISPLAY_CASE)
                        .strength(3.6F, 12.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.METAL)
        );
        DeferredBlock<DecorV8Block> gildedWallSconce = blocks.registerBlock(
                GILDED_WALL_SCONCE_ID,
                props -> new DecorV8Block(props, DecorKind.GILDED_WALL_SCONCE, GILDED_WALL_SCONCE_BOXES),
                () -> dynamicDecorProps(MapColor.GOLD, DecorKind.GILDED_WALL_SCONCE)
                        .strength(2.4F, 10.0F)
                        .sound(BlockSoundSets.LANTERN)
        );
        DeferredBlock<DecorV8Block> obsidianArchedWindowFrame = blocks.registerBlock(
                OBSIDIAN_ARCHED_WINDOW_FRAME_ID,
                props -> new DecorV8Block(props, DecorKind.OBSIDIAN_ARCHED_WINDOW_FRAME, OBSIDIAN_ARCHED_WINDOW_FRAME_BOXES),
                () -> dynamicDecorProps(MapColor.COLOR_BLACK, DecorKind.OBSIDIAN_ARCHED_WINDOW_FRAME)
                        .strength(4.0F, 16.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.GLASS)
        );
        DeferredBlock<DecorV8Block> bioluminescentBonsaiPot = blocks.registerBlock(
                BIOLUMINESCENT_BONSAI_POT_ID,
                props -> new DecorV8Block(props, DecorKind.BIOLUMINESCENT_BONSAI_POT, BIOLUMINESCENT_BONSAI_POT_BOXES),
                () -> dynamicDecorProps(MapColor.COLOR_CYAN, DecorKind.BIOLUMINESCENT_BONSAI_POT)
                        .strength(2.0F, 8.0F)
                        .sound(BlockSoundSets.DECORATED_POT)
        );
        DeferredBlock<DecorV8Block> velvetCushionOttoman = blocks.registerBlock(
                VELVET_CUSHION_OTTOMAN_ID,
                props -> new DecorV8Block(props, DecorKind.VELVET_CUSHION_OTTOMAN, VELVET_CUSHION_OTTOMAN_BOXES),
                () -> dynamicDecorProps(MapColor.COLOR_PURPLE, DecorKind.VELVET_CUSHION_OTTOMAN)
                        .strength(1.8F, 6.0F)
                        .sound(BlockSoundSets.WOOL)
        );
        DeferredBlock<DecorV8Block> chromeControlConsoleDesk = blocks.registerBlock(
                CHROME_CONTROL_CONSOLE_DESK_ID,
                props -> new DecorV8Block(props, DecorKind.CHROME_CONTROL_CONSOLE_DESK, CHROME_CONTROL_CONSOLE_DESK_BOXES),
                () -> dynamicDecorProps(MapColor.METAL, DecorKind.CHROME_CONTROL_CONSOLE_DESK)
                        .strength(3.8F, 14.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.METAL)
        );
        DeferredBlock<DecorV8Block> roseQuartzPedestalTable = blocks.registerBlock(
                ROSE_QUARTZ_PEDESTAL_TABLE_ID,
                props -> new DecorV8Block(props, DecorKind.ROSE_QUARTZ_PEDESTAL_TABLE, ROSE_QUARTZ_PEDESTAL_TABLE_BOXES),
                () -> dynamicDecorProps(MapColor.COLOR_PINK, DecorKind.ROSE_QUARTZ_PEDESTAL_TABLE)
                        .strength(3.4F, 12.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.CALCITE)
        );

        DeferredItem<BlockItem> obsidianPipeOrganItem = items.registerSimpleBlockItem(obsidianPipeOrgan);
        DeferredItem<BlockItem> velvetRoyalRugCarpetItem = items.registerSimpleBlockItem(velvetRoyalRugCarpet);
        DeferredItem<BlockItem> amethystCrystalGlobeItem = items.registerSimpleBlockItem(amethystCrystalGlobe);
        DeferredItem<BlockItem> chromeSpecimenDisplayCaseItem = items.registerSimpleBlockItem(chromeSpecimenDisplayCase);
        DeferredItem<BlockItem> gildedWallSconceItem = items.registerSimpleBlockItem(gildedWallSconce);
        DeferredItem<BlockItem> obsidianArchedWindowFrameItem = items.registerSimpleBlockItem(obsidianArchedWindowFrame);
        DeferredItem<BlockItem> bioluminescentBonsaiPotItem = items.registerSimpleBlockItem(bioluminescentBonsaiPot);
        DeferredItem<BlockItem> velvetCushionOttomanItem = items.registerSimpleBlockItem(velvetCushionOttoman);
        DeferredItem<BlockItem> chromeControlConsoleDeskItem = items.registerSimpleBlockItem(chromeControlConsoleDesk);
        DeferredItem<BlockItem> roseQuartzPedestalTableItem = items.registerSimpleBlockItem(roseQuartzPedestalTable);

        RegisteredDecorV8 result = new RegisteredDecorV8(
                obsidianPipeOrgan,
                velvetRoyalRugCarpet,
                amethystCrystalGlobe,
                chromeSpecimenDisplayCase,
                gildedWallSconce,
                obsidianArchedWindowFrame,
                bioluminescentBonsaiPot,
                velvetCushionOttoman,
                chromeControlConsoleDesk,
                roseQuartzPedestalTable,
                obsidianPipeOrganItem,
                velvetRoyalRugCarpetItem,
                amethystCrystalGlobeItem,
                chromeSpecimenDisplayCaseItem,
                gildedWallSconceItem,
                obsidianArchedWindowFrameItem,
                bioluminescentBonsaiPotItem,
                velvetCushionOttomanItem,
                chromeControlConsoleDeskItem,
                roseQuartzPedestalTableItem
        );
        registered = result;
        return result;
    }

    public static @Nullable RegisteredDecorV8 getRegistered() {
        return registered;
    }

    private static BlockBehaviour.Properties dynamicDecorProps(MapColor color, DecorKind kind) {
        return BlockBehaviour.Properties.of()
                .mapColor(color)
                .noOcclusion()
                .lightLevel(state -> DecorV8Block.computeLightLevel(
                        kind, state.getValue(DecorV8Block.MODE)))
                .isRedstoneConductor((s, l, p) -> false)
                .isSuffocating((s, l, p) -> false)
                .isViewBlocking((s, l, p, a) -> false);
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredDecorV8(
            DeferredBlock<DecorV8Block> obsidianPipeOrgan,
            DeferredBlock<DecorV8Block> velvetRoyalRugCarpet,
            DeferredBlock<DecorV8Block> amethystCrystalGlobe,
            DeferredBlock<DecorV8Block> chromeSpecimenDisplayCase,
            DeferredBlock<DecorV8Block> gildedWallSconce,
            DeferredBlock<DecorV8Block> obsidianArchedWindowFrame,
            DeferredBlock<DecorV8Block> bioluminescentBonsaiPot,
            DeferredBlock<DecorV8Block> velvetCushionOttoman,
            DeferredBlock<DecorV8Block> chromeControlConsoleDesk,
            DeferredBlock<DecorV8Block> roseQuartzPedestalTable,
            DeferredItem<BlockItem> obsidianPipeOrganItem,
            DeferredItem<BlockItem> velvetRoyalRugCarpetItem,
            DeferredItem<BlockItem> amethystCrystalGlobeItem,
            DeferredItem<BlockItem> chromeSpecimenDisplayCaseItem,
            DeferredItem<BlockItem> gildedWallSconceItem,
            DeferredItem<BlockItem> obsidianArchedWindowFrameItem,
            DeferredItem<BlockItem> bioluminescentBonsaiPotItem,
            DeferredItem<BlockItem> velvetCushionOttomanItem,
            DeferredItem<BlockItem> chromeControlConsoleDeskItem,
            DeferredItem<BlockItem> roseQuartzPedestalTableItem
    ) {
        public List<DeferredBlock<DecorV8Block>> blocksAsList() {
            return List.of(
                    obsidianPipeOrgan,
                    velvetRoyalRugCarpet,
                    amethystCrystalGlobe,
                    chromeSpecimenDisplayCase,
                    gildedWallSconce,
                    obsidianArchedWindowFrame,
                    bioluminescentBonsaiPot,
                    velvetCushionOttoman,
                    chromeControlConsoleDesk,
                    roseQuartzPedestalTable
            );
        }

        public List<DeferredItem<BlockItem>> itemsAsList() {
            return List.of(
                    obsidianPipeOrganItem,
                    velvetRoyalRugCarpetItem,
                    amethystCrystalGlobeItem,
                    chromeSpecimenDisplayCaseItem,
                    gildedWallSconceItem,
                    obsidianArchedWindowFrameItem,
                    bioluminescentBonsaiPotItem,
                    velvetCushionOttomanItem,
                    chromeControlConsoleDeskItem,
                    roseQuartzPedestalTableItem
            );
        }
    }
}
