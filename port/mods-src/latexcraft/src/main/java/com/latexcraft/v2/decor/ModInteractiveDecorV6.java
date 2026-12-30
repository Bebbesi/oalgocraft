package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.decor.InteractiveDecorV6Block.DecorKind;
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
 * Standalone Wave {@code v1.0.64} registry for **8 Interactive 3D Sculpted Luxury, Lab, &amp;
 * Gothic Decor Blocks** and matching {@link BlockItem}s:
 *
 * <ol>
 *   <li>{@code latexcraft:velvet_canopy_bed} — Sittable 4-poster gilded velvet canopy bed (shift-click aura toggle)</li>
 *   <li>{@code latexcraft:chrome_jukebox_console} — Interactive 4-track Latex Dimension music console</li>
 *   <li>{@code latexcraft:obsidian_fireplace_hearth} — Toggleable lit rose-crimson crystal flame hearth (light 15)</li>
 *   <li>{@code latexcraft:crystal_prism_lamp} — 4-color cycling neon crystal prism lamp (rose/cyan/amethyst/gold, light 15)</li>
 *   <li>{@code latexcraft:latex_fountain_basin} — Tiered obsidian &amp; luminous latex cascade fountain</li>
 *   <li>{@code latexcraft:gilded_bookshelf_archive} — Enchanting-power-2.0 archive bookcase with 5 readable lore excerpts</li>
 *   <li>{@code latexcraft:chrome_observation_monitor} — 4-screen telemetry observation monitor console</li>
 *   <li>{@code latexcraft:hanging_velvet_drape_arch} — Toggleable walk-through open / drawn closed velvet drape arch</li>
 * </ol>
 *
 * <p>Kept strictly standalone and dedicated-server safe (zero client imports): invoke
 * {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during mod bootstrap without
 * editing shared registry files.
 */
public final class ModInteractiveDecorV6 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String VELVET_CANOPY_BED_ID = "velvet_canopy_bed";
    public static final String CHROME_JUKEBOX_CONSOLE_ID = "chrome_jukebox_console";
    public static final String OBSIDIAN_FIREPLACE_HEARTH_ID = "obsidian_fireplace_hearth";
    public static final String CRYSTAL_PRISM_LAMP_ID = "crystal_prism_lamp";
    public static final String LATEX_FOUNTAIN_BASIN_ID = "latex_fountain_basin";
    public static final String GILDED_BOOKSHELF_ARCHIVE_ID = "gilded_bookshelf_archive";
    public static final String CHROME_OBSERVATION_MONITOR_ID = "chrome_observation_monitor";
    public static final String HANGING_VELVET_DRAPE_ARCH_ID = "hanging_velvet_drape_arch";

    /** Canonical ordered list of all 8 Wave v1.0.64 interactive 3D decor block IDs. */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            VELVET_CANOPY_BED_ID,
            CHROME_JUKEBOX_CONSOLE_ID,
            OBSIDIAN_FIREPLACE_HEARTH_ID,
            CRYSTAL_PRISM_LAMP_ID,
            LATEX_FOUNTAIN_BASIN_ID,
            GILDED_BOOKSHELF_ARCHIVE_ID,
            CHROME_OBSERVATION_MONITOR_ID,
            HANGING_VELVET_DRAPE_ARCH_ID
    );

    public static final List<String> ALL_BLOCK_IDS = REGISTERED_BLOCK_IDS;

    /** Canonical ordered list of all 8 Wave v1.0.64 Latex Dimension painting variant IDs. */
    public static final List<String> PAINTING_VARIANT_IDS = List.of(
            "sovereign_basilica",
            "velvet_twilight_forest",
            "crimson_seraph_altar",
            "abyssal_crown_still_life",
            "obsidian_citadel_panorama",
            "amethyst_geode_heart",
            "chrome_warden_schematic",
            "rose_lotus_emblem"
    );

    /** Peak light levels emitted by each interactive v1.0.64 decor block. */
    public static final Map<String, Integer> PEAK_LIGHT_LEVELS = Map.of(
            VELVET_CANOPY_BED_ID, 8,
            CHROME_JUKEBOX_CONSOLE_ID, 12,
            OBSIDIAN_FIREPLACE_HEARTH_ID, 15,
            CRYSTAL_PRISM_LAMP_ID, 15,
            LATEX_FOUNTAIN_BASIN_ID, 10,
            GILDED_BOOKSHELF_ARCHIVE_ID, 5,
            CHROME_OBSERVATION_MONITOR_ID, 10,
            HANGING_VELVET_DRAPE_ARCH_ID, 0
    );

    // North-facing pixel-space collision & selection VoxelShapes (0..16)
    public static final List<BoxBounds> VELVET_CANOPY_BED_BOXES = List.of(
            new BoxBounds(0.5, 0.0, 0.5, 15.5, 7.5, 15.5),
            new BoxBounds(0.5, 7.5, 0.5, 2.5, 15.8, 2.5),
            new BoxBounds(13.5, 7.5, 0.5, 15.5, 15.8, 2.5),
            new BoxBounds(0.5, 7.5, 13.5, 2.5, 15.8, 15.5),
            new BoxBounds(13.5, 7.5, 13.5, 15.5, 15.8, 15.5),
            new BoxBounds(0.5, 13.8, 0.5, 15.5, 16.0, 15.5)
    );

    public static final List<BoxBounds> CHROME_JUKEBOX_CONSOLE_BOXES = List.of(
            new BoxBounds(1.0, 0.0, 2.0, 15.0, 11.5, 14.5),
            new BoxBounds(1.5, 11.5, 4.0, 14.5, 15.5, 14.0)
    );

    public static final List<BoxBounds> OBSIDIAN_FIREPLACE_HEARTH_BOXES = List.of(
            new BoxBounds(0.5, 0.0, 1.0, 15.5, 3.0, 15.5),
            new BoxBounds(0.5, 3.0, 2.0, 15.5, 15.8, 15.5)
    );

    public static final List<BoxBounds> CRYSTAL_PRISM_LAMP_BOXES = List.of(
            new BoxBounds(3.5, 0.0, 3.5, 12.5, 3.5, 12.5),
            new BoxBounds(4.0, 3.5, 4.0, 12.0, 14.5, 12.0),
            new BoxBounds(5.5, 14.5, 5.5, 10.5, 16.0, 10.5)
    );

    public static final List<BoxBounds> LATEX_FOUNTAIN_BASIN_BOXES = List.of(
            new BoxBounds(1.0, 0.0, 1.0, 15.0, 8.5, 15.0),
            new BoxBounds(5.0, 8.5, 5.0, 11.0, 15.2, 11.0)
    );

    public static final List<BoxBounds> GILDED_BOOKSHELF_ARCHIVE_BOXES = List.of(
            new BoxBounds(0.5, 0.0, 2.0, 15.5, 16.0, 15.5)
    );

    public static final List<BoxBounds> CHROME_OBSERVATION_MONITOR_BOXES = List.of(
            new BoxBounds(1.5, 0.0, 3.0, 14.5, 5.5, 14.5),
            new BoxBounds(0.5, 5.5, 5.0, 15.5, 15.5, 14.5)
    );

    public static final List<BoxBounds> HANGING_VELVET_DRAPE_OPEN_BOXES = List.of(
            new BoxBounds(0.0, 13.0, 5.5, 16.0, 16.0, 10.5),
            new BoxBounds(0.0, 0.0, 6.0, 4.0, 13.0, 10.0),
            new BoxBounds(12.0, 0.0, 6.0, 16.0, 13.0, 10.0)
    );

    public static final List<BoxBounds> HANGING_VELVET_DRAPE_CLOSED_BOXES = List.of(
            new BoxBounds(0.0, 0.0, 5.5, 16.0, 16.0, 10.5)
    );

    private static volatile RegisteredInteractiveDecorV6 registered;

    private ModInteractiveDecorV6() {}

    /**
     * Registers all 8 Wave v1.0.64 interactive sculpted decor blocks and matching {@link BlockItem}s
     * into caller-supplied DeferredRegisters and caches the resulting holder bundle.
     */
    public static RegisteredInteractiveDecorV6 register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<InteractiveDecorV6Block> velvetCanopyBed = blocks.registerBlock(
                VELVET_CANOPY_BED_ID,
                props -> new InteractiveDecorV6Block(props, DecorKind.VELVET_CANOPY_BED, VELVET_CANOPY_BED_BOXES),
                () -> dynamicDecorProps(MapColor.COLOR_PURPLE, DecorKind.VELVET_CANOPY_BED)
                        .strength(2.4F, 8.0F)
                        .sound(BlockSoundSets.WOOL)
        );
        DeferredBlock<InteractiveDecorV6Block> chromeJukeboxConsole = blocks.registerBlock(
                CHROME_JUKEBOX_CONSOLE_ID,
                props -> new InteractiveDecorV6Block(props, DecorKind.CHROME_JUKEBOX_CONSOLE, CHROME_JUKEBOX_CONSOLE_BOXES),
                () -> dynamicDecorProps(MapColor.METAL, DecorKind.CHROME_JUKEBOX_CONSOLE)
                        .strength(3.6F, 12.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.METAL)
        );
        DeferredBlock<InteractiveDecorV6Block> obsidianFireplaceHearth = blocks.registerBlock(
                OBSIDIAN_FIREPLACE_HEARTH_ID,
                props -> new InteractiveDecorV6Block(props, DecorKind.OBSIDIAN_FIREPLACE_HEARTH, OBSIDIAN_FIREPLACE_HEARTH_BOXES),
                () -> dynamicDecorProps(MapColor.COLOR_BLACK, DecorKind.OBSIDIAN_FIREPLACE_HEARTH)
                        .strength(4.8F, 20.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.DEEPSLATE_BRICKS)
        );
        DeferredBlock<InteractiveDecorV6Block> crystalPrismLamp = blocks.registerBlock(
                CRYSTAL_PRISM_LAMP_ID,
                props -> new InteractiveDecorV6Block(props, DecorKind.CRYSTAL_PRISM_LAMP, CRYSTAL_PRISM_LAMP_BOXES),
                () -> dynamicDecorProps(MapColor.COLOR_PINK, DecorKind.CRYSTAL_PRISM_LAMP)
                        .strength(2.8F, 10.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.AMETHYST_BLOCK)
        );
        DeferredBlock<InteractiveDecorV6Block> latexFountainBasin = blocks.registerBlock(
                LATEX_FOUNTAIN_BASIN_ID,
                props -> new InteractiveDecorV6Block(props, DecorKind.LATEX_FOUNTAIN_BASIN, LATEX_FOUNTAIN_BASIN_BOXES),
                () -> dynamicDecorProps(MapColor.COLOR_BLACK, DecorKind.LATEX_FOUNTAIN_BASIN)
                        .strength(4.2F, 16.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.BASALT)
        );
        DeferredBlock<InteractiveDecorV6Block> gildedBookshelfArchive = blocks.registerBlock(
                GILDED_BOOKSHELF_ARCHIVE_ID,
                props -> new InteractiveDecorV6Block(props, DecorKind.GILDED_BOOKSHELF_ARCHIVE, GILDED_BOOKSHELF_ARCHIVE_BOXES),
                () -> dynamicDecorProps(MapColor.GOLD, DecorKind.GILDED_BOOKSHELF_ARCHIVE)
                        .strength(3.0F, 10.0F)
                        .sound(BlockSoundSets.WOOD)
        );
        DeferredBlock<InteractiveDecorV6Block> chromeObservationMonitor = blocks.registerBlock(
                CHROME_OBSERVATION_MONITOR_ID,
                props -> new InteractiveDecorV6Block(props, DecorKind.CHROME_OBSERVATION_MONITOR, CHROME_OBSERVATION_MONITOR_BOXES),
                () -> dynamicDecorProps(MapColor.METAL, DecorKind.CHROME_OBSERVATION_MONITOR)
                        .strength(3.6F, 12.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.METAL)
        );
        DeferredBlock<InteractiveDecorV6Block> hangingVelvetDrapeArch = blocks.registerBlock(
                HANGING_VELVET_DRAPE_ARCH_ID,
                props -> new InteractiveDecorV6Block(
                        props,
                        DecorKind.HANGING_VELVET_DRAPE_ARCH,
                        HANGING_VELVET_DRAPE_OPEN_BOXES,
                        HANGING_VELVET_DRAPE_CLOSED_BOXES
                ),
                () -> dynamicDecorProps(MapColor.COLOR_PURPLE, DecorKind.HANGING_VELVET_DRAPE_ARCH)
                        .strength(1.8F, 6.0F)
                        .sound(BlockSoundSets.WOOL)
        );

        DeferredItem<BlockItem> velvetCanopyBedItem = items.registerSimpleBlockItem(velvetCanopyBed);
        DeferredItem<BlockItem> chromeJukeboxConsoleItem = items.registerSimpleBlockItem(chromeJukeboxConsole);
        DeferredItem<BlockItem> obsidianFireplaceHearthItem = items.registerSimpleBlockItem(obsidianFireplaceHearth);
        DeferredItem<BlockItem> crystalPrismLampItem = items.registerSimpleBlockItem(crystalPrismLamp);
        DeferredItem<BlockItem> latexFountainBasinItem = items.registerSimpleBlockItem(latexFountainBasin);
        DeferredItem<BlockItem> gildedBookshelfArchiveItem = items.registerSimpleBlockItem(gildedBookshelfArchive);
        DeferredItem<BlockItem> chromeObservationMonitorItem = items.registerSimpleBlockItem(chromeObservationMonitor);
        DeferredItem<BlockItem> hangingVelvetDrapeArchItem = items.registerSimpleBlockItem(hangingVelvetDrapeArch);

        RegisteredInteractiveDecorV6 result = new RegisteredInteractiveDecorV6(
                velvetCanopyBed,
                chromeJukeboxConsole,
                obsidianFireplaceHearth,
                crystalPrismLamp,
                latexFountainBasin,
                gildedBookshelfArchive,
                chromeObservationMonitor,
                hangingVelvetDrapeArch,
                velvetCanopyBedItem,
                chromeJukeboxConsoleItem,
                obsidianFireplaceHearthItem,
                crystalPrismLampItem,
                latexFountainBasinItem,
                gildedBookshelfArchiveItem,
                chromeObservationMonitorItem,
                hangingVelvetDrapeArchItem
        );
        registered = result;
        return result;
    }

    public static @Nullable RegisteredInteractiveDecorV6 getRegistered() {
        return registered;
    }

    private static BlockBehaviour.Properties dynamicDecorProps(MapColor color, DecorKind kind) {
        return BlockBehaviour.Properties.of()
                .mapColor(color)
                .noOcclusion()
                .lightLevel(state -> InteractiveDecorV6Block.computeLightLevel(
                        kind, state.getValue(InteractiveDecorV6Block.MODE)))
                .isRedstoneConductor((s, l, p) -> false)
                .isSuffocating((s, l, p) -> false)
                .isViewBlocking((s, l, p, a) -> false);
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredInteractiveDecorV6(
            DeferredBlock<InteractiveDecorV6Block> velvetCanopyBed,
            DeferredBlock<InteractiveDecorV6Block> chromeJukeboxConsole,
            DeferredBlock<InteractiveDecorV6Block> obsidianFireplaceHearth,
            DeferredBlock<InteractiveDecorV6Block> crystalPrismLamp,
            DeferredBlock<InteractiveDecorV6Block> latexFountainBasin,
            DeferredBlock<InteractiveDecorV6Block> gildedBookshelfArchive,
            DeferredBlock<InteractiveDecorV6Block> chromeObservationMonitor,
            DeferredBlock<InteractiveDecorV6Block> hangingVelvetDrapeArch,
            DeferredItem<BlockItem> velvetCanopyBedItem,
            DeferredItem<BlockItem> chromeJukeboxConsoleItem,
            DeferredItem<BlockItem> obsidianFireplaceHearthItem,
            DeferredItem<BlockItem> crystalPrismLampItem,
            DeferredItem<BlockItem> latexFountainBasinItem,
            DeferredItem<BlockItem> gildedBookshelfArchiveItem,
            DeferredItem<BlockItem> chromeObservationMonitorItem,
            DeferredItem<BlockItem> hangingVelvetDrapeArchItem
    ) {
        public List<DeferredBlock<InteractiveDecorV6Block>> blocksAsList() {
            return List.of(
                    velvetCanopyBed,
                    chromeJukeboxConsole,
                    obsidianFireplaceHearth,
                    crystalPrismLamp,
                    latexFountainBasin,
                    gildedBookshelfArchive,
                    chromeObservationMonitor,
                    hangingVelvetDrapeArch
            );
        }

        public List<DeferredItem<BlockItem>> itemsAsList() {
            return List.of(
                    velvetCanopyBedItem,
                    chromeJukeboxConsoleItem,
                    obsidianFireplaceHearthItem,
                    crystalPrismLampItem,
                    latexFountainBasinItem,
                    gildedBookshelfArchiveItem,
                    chromeObservationMonitorItem,
                    hangingVelvetDrapeArchItem
            );
        }
    }
}
