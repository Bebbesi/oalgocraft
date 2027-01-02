package com.latexcraft.v3.blocks.structure;

import com.latexcraft.ModIds;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Function;
import java.util.function.Supplier;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * V3 Architectural Building &amp; Structural Block Palette ({@code 48} blocks + matching
 * {@link BlockItem}s, all prefixed {@code v3_struct_}) crafted for Wave 2 Small, Medium, Large,
 * and Colossal structures, Latex Fanatic Cathedrals, Industrial Citadels, Abyssal Sanctuaries,
 * Underground Dungeons, and 6 Boss Mega-Arenas.
 *
 * <p>Four cohesive architectural suites:
 * <ol>
 *   <li><b>Vulcanized Temple Masonry Set (16):</b> Ashlar bricks (+stairs/slabs/wall), Monolith
 *       blocks (+stairs/slabs/wall), Carved Fanatic Relief, Cracked/Weathered/Molten-Grouted
 *       bricks, Fluted Temple Column, Gothic Arch Trim, Chiseled Sovereign Keystone, Flagstone
 *       Paving.</li>
 *   <li><b>Rubber-Steel Industrial Citadel Set (14):</b> Ribbed Bulkhead (+stairs/slabs/wall),
 *       Riveted Ferro-Polymer Plating (+stairs/slabs), Chrome-Trimmed Deck Tile, Matte-Black
 *       Acoustic Rubber Panel, Hazard-Edged Steel Girder, Armored Blast-Window Glass, Recessed
 *       Cyan &amp; Crimson LED Strip Paneling, Citadel Reinforced Column.</li>
 *   <li><b>Abyssal &amp; Bioluminescent Sanctuary Set (9):</b> Sunken Phosphor Bricks
 *       (+stairs/slabs/wall), Teal-Veined Coral Masonry, Opalescent Tile, Deep-Sea Reinforced
 *       Dome Glass, Luminous Mosaic Floor, Abyssal Sanctuary Pillar.</li>
 *   <li><b>Volcanic Caldera &amp; Boss Arena Set (9):</b> Obsidian-Latex Fortress Brick
 *       (+stairs/slabs/wall), Molten-Veined Basalt Brick, Scorched Chrome Grating, Crimson
 *       Emissive Rune-Tile, Indestructible-While-Sealed Arena Trim, Caldera Arena Pillar.</li>
 * </ol>
 *
 * <p>Strictly dedicated-server safe (zero client-only imports). Call
 * {@link #register(IEventBus)} from {@code ModV3Bootstrap}.
 */
public final class ModStructureBlocksV3 {
    public static final String MOD_ID = ModIds.MOD_ID;
    public static final String PREFIX = "v3_struct_";

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    // =========================================================================
    // SET 1: Vulcanized Temple Masonry Set (16)
    // =========================================================================
    public static final String VULCANIZED_ASHLAR_BRICKS_ID = "v3_struct_vulcanized_ashlar_bricks";
    public static final String VULCANIZED_ASHLAR_STAIRS_ID = "v3_struct_vulcanized_ashlar_stairs";
    public static final String VULCANIZED_ASHLAR_SLAB_ID = "v3_struct_vulcanized_ashlar_slab";
    public static final String VULCANIZED_ASHLAR_WALL_ID = "v3_struct_vulcanized_ashlar_wall";
    public static final String TEMPLE_MONOLITH_BLOCK_ID = "v3_struct_temple_monolith_block";
    public static final String TEMPLE_MONOLITH_STAIRS_ID = "v3_struct_temple_monolith_stairs";
    public static final String TEMPLE_MONOLITH_SLAB_ID = "v3_struct_temple_monolith_slab";
    public static final String TEMPLE_MONOLITH_WALL_ID = "v3_struct_temple_monolith_wall";
    public static final String CARVED_FANATIC_RELIEF_BRICKS_ID = "v3_struct_carved_fanatic_relief_bricks";
    public static final String CRACKED_TEMPLE_BRICKS_ID = "v3_struct_cracked_temple_bricks";
    public static final String WEATHERED_TEMPLE_BRICKS_ID = "v3_struct_weathered_temple_bricks";
    public static final String MOLTEN_GROUTED_TEMPLE_BRICKS_ID = "v3_struct_molten_grouted_temple_bricks";
    public static final String FLUTED_TEMPLE_COLUMN_ID = "v3_struct_fluted_temple_column";
    public static final String GOTHIC_ARCH_TRIM_ID = "v3_struct_gothic_arch_trim";
    public static final String CHISELED_SOVEREIGN_KEYSTONE_ID = "v3_struct_chiseled_sovereign_keystone";
    public static final String TEMPLE_FLAGSTONE_PAVING_ID = "v3_struct_temple_flagstone_paving";

    // =========================================================================
    // SET 2: Rubber-Steel Industrial Citadel Set (14)
    // =========================================================================
    public static final String RIBBED_BULKHEAD_ID = "v3_struct_ribbed_bulkhead";
    public static final String RIBBED_BULKHEAD_STAIRS_ID = "v3_struct_ribbed_bulkhead_stairs";
    public static final String RIBBED_BULKHEAD_SLAB_ID = "v3_struct_ribbed_bulkhead_slab";
    public static final String RIBBED_BULKHEAD_WALL_ID = "v3_struct_ribbed_bulkhead_wall";
    public static final String RIVETED_FERRO_PLATING_ID = "v3_struct_riveted_ferro_plating";
    public static final String RIVETED_FERRO_STAIRS_ID = "v3_struct_riveted_ferro_stairs";
    public static final String RIVETED_FERRO_SLAB_ID = "v3_struct_riveted_ferro_slab";
    public static final String CHROME_DECK_TILE_ID = "v3_struct_chrome_deck_tile";
    public static final String ACOUSTIC_RUBBER_PANEL_ID = "v3_struct_acoustic_rubber_panel";
    public static final String HAZARD_STEEL_GIRDER_ID = "v3_struct_hazard_steel_girder";
    public static final String ARMORED_BLAST_WINDOW_ID = "v3_struct_armored_blast_window";
    public static final String LED_STRIP_PANELING_ID = "v3_struct_led_strip_paneling";
    public static final String CRIMSON_LED_PANELING_ID = "v3_struct_crimson_led_paneling";
    public static final String CITADEL_REINFORCED_COLUMN_ID = "v3_struct_citadel_reinforced_column";

    // =========================================================================
    // SET 3: Abyssal & Bioluminescent Sanctuary Set (9)
    // =========================================================================
    public static final String SUNKEN_PHOSPHOR_BRICKS_ID = "v3_struct_sunken_phosphor_bricks";
    public static final String SUNKEN_PHOSPHOR_STAIRS_ID = "v3_struct_sunken_phosphor_stairs";
    public static final String SUNKEN_PHOSPHOR_SLAB_ID = "v3_struct_sunken_phosphor_slab";
    public static final String SUNKEN_PHOSPHOR_WALL_ID = "v3_struct_sunken_phosphor_wall";
    public static final String CORAL_VEINED_MASONRY_ID = "v3_struct_coral_veined_masonry";
    public static final String OPALESCENT_TILE_ID = "v3_struct_opalescent_tile";
    public static final String ABYSSAL_DOME_GLASS_ID = "v3_struct_abyssal_dome_glass";
    public static final String LUMINOUS_MOSAIC_FLOOR_ID = "v3_struct_luminous_mosaic_floor";
    public static final String ABYSSAL_SANCTUARY_PILLAR_ID = "v3_struct_abyssal_sanctuary_pillar";

    // =========================================================================
    // SET 4: Volcanic Caldera & Boss Arena Set (9)
    // =========================================================================
    public static final String OBSIDIAN_LATEX_FORTRESS_BRICK_ID = "v3_struct_obsidian_latex_fortress_brick";
    public static final String OBSIDIAN_FORTRESS_STAIRS_ID = "v3_struct_obsidian_fortress_stairs";
    public static final String OBSIDIAN_FORTRESS_SLAB_ID = "v3_struct_obsidian_fortress_slab";
    public static final String OBSIDIAN_FORTRESS_WALL_ID = "v3_struct_obsidian_fortress_wall";
    public static final String MOLTEN_VEINED_BASALT_BRICK_ID = "v3_struct_molten_veined_basalt_brick";
    public static final String SCORCHED_CHROME_GRATING_ID = "v3_struct_scorched_chrome_grating";
    public static final String CRIMSON_RUNE_TILE_ID = "v3_struct_crimson_rune_tile";
    public static final String ARENA_SEALED_TRIM_ID = "v3_struct_arena_sealed_trim";
    public static final String CALDERA_ARENA_PILLAR_ID = "v3_struct_caldera_arena_pillar";

    // =========================================================================
    // Canonical Suite & Shape Catalogs (Pure-Java, Safe in JUnit Without Bootstrap)
    // =========================================================================
    public static final List<String> TEMPLE_MASONRY_IDS = List.of(
            VULCANIZED_ASHLAR_BRICKS_ID,
            VULCANIZED_ASHLAR_STAIRS_ID,
            VULCANIZED_ASHLAR_SLAB_ID,
            VULCANIZED_ASHLAR_WALL_ID,
            TEMPLE_MONOLITH_BLOCK_ID,
            TEMPLE_MONOLITH_STAIRS_ID,
            TEMPLE_MONOLITH_SLAB_ID,
            TEMPLE_MONOLITH_WALL_ID,
            CARVED_FANATIC_RELIEF_BRICKS_ID,
            CRACKED_TEMPLE_BRICKS_ID,
            WEATHERED_TEMPLE_BRICKS_ID,
            MOLTEN_GROUTED_TEMPLE_BRICKS_ID,
            FLUTED_TEMPLE_COLUMN_ID,
            GOTHIC_ARCH_TRIM_ID,
            CHISELED_SOVEREIGN_KEYSTONE_ID,
            TEMPLE_FLAGSTONE_PAVING_ID
    );

    public static final List<String> INDUSTRIAL_CITADEL_IDS = List.of(
            RIBBED_BULKHEAD_ID,
            RIBBED_BULKHEAD_STAIRS_ID,
            RIBBED_BULKHEAD_SLAB_ID,
            RIBBED_BULKHEAD_WALL_ID,
            RIVETED_FERRO_PLATING_ID,
            RIVETED_FERRO_STAIRS_ID,
            RIVETED_FERRO_SLAB_ID,
            CHROME_DECK_TILE_ID,
            ACOUSTIC_RUBBER_PANEL_ID,
            HAZARD_STEEL_GIRDER_ID,
            ARMORED_BLAST_WINDOW_ID,
            LED_STRIP_PANELING_ID,
            CRIMSON_LED_PANELING_ID,
            CITADEL_REINFORCED_COLUMN_ID
    );

    public static final List<String> ABYSSAL_SANCTUARY_IDS = List.of(
            SUNKEN_PHOSPHOR_BRICKS_ID,
            SUNKEN_PHOSPHOR_STAIRS_ID,
            SUNKEN_PHOSPHOR_SLAB_ID,
            SUNKEN_PHOSPHOR_WALL_ID,
            CORAL_VEINED_MASONRY_ID,
            OPALESCENT_TILE_ID,
            ABYSSAL_DOME_GLASS_ID,
            LUMINOUS_MOSAIC_FLOOR_ID,
            ABYSSAL_SANCTUARY_PILLAR_ID
    );

    public static final List<String> VOLCANIC_ARENA_IDS = List.of(
            OBSIDIAN_LATEX_FORTRESS_BRICK_ID,
            OBSIDIAN_FORTRESS_STAIRS_ID,
            OBSIDIAN_FORTRESS_SLAB_ID,
            OBSIDIAN_FORTRESS_WALL_ID,
            MOLTEN_VEINED_BASALT_BRICK_ID,
            SCORCHED_CHROME_GRATING_ID,
            CRIMSON_RUNE_TILE_ID,
            ARENA_SEALED_TRIM_ID,
            CALDERA_ARENA_PILLAR_ID
    );

    /** Canonical ordered list of all 48 V3 Architectural Building &amp; Structural block IDs. */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            // Set 1: Vulcanized Temple Masonry (16)
            VULCANIZED_ASHLAR_BRICKS_ID,
            VULCANIZED_ASHLAR_STAIRS_ID,
            VULCANIZED_ASHLAR_SLAB_ID,
            VULCANIZED_ASHLAR_WALL_ID,
            TEMPLE_MONOLITH_BLOCK_ID,
            TEMPLE_MONOLITH_STAIRS_ID,
            TEMPLE_MONOLITH_SLAB_ID,
            TEMPLE_MONOLITH_WALL_ID,
            CARVED_FANATIC_RELIEF_BRICKS_ID,
            CRACKED_TEMPLE_BRICKS_ID,
            WEATHERED_TEMPLE_BRICKS_ID,
            MOLTEN_GROUTED_TEMPLE_BRICKS_ID,
            FLUTED_TEMPLE_COLUMN_ID,
            GOTHIC_ARCH_TRIM_ID,
            CHISELED_SOVEREIGN_KEYSTONE_ID,
            TEMPLE_FLAGSTONE_PAVING_ID,
            // Set 2: Rubber-Steel Industrial Citadel (14)
            RIBBED_BULKHEAD_ID,
            RIBBED_BULKHEAD_STAIRS_ID,
            RIBBED_BULKHEAD_SLAB_ID,
            RIBBED_BULKHEAD_WALL_ID,
            RIVETED_FERRO_PLATING_ID,
            RIVETED_FERRO_STAIRS_ID,
            RIVETED_FERRO_SLAB_ID,
            CHROME_DECK_TILE_ID,
            ACOUSTIC_RUBBER_PANEL_ID,
            HAZARD_STEEL_GIRDER_ID,
            ARMORED_BLAST_WINDOW_ID,
            LED_STRIP_PANELING_ID,
            CRIMSON_LED_PANELING_ID,
            CITADEL_REINFORCED_COLUMN_ID,
            // Set 3: Abyssal & Bioluminescent Sanctuary (9)
            SUNKEN_PHOSPHOR_BRICKS_ID,
            SUNKEN_PHOSPHOR_STAIRS_ID,
            SUNKEN_PHOSPHOR_SLAB_ID,
            SUNKEN_PHOSPHOR_WALL_ID,
            CORAL_VEINED_MASONRY_ID,
            OPALESCENT_TILE_ID,
            ABYSSAL_DOME_GLASS_ID,
            LUMINOUS_MOSAIC_FLOOR_ID,
            ABYSSAL_SANCTUARY_PILLAR_ID,
            // Set 4: Volcanic Caldera & Boss Arena (9)
            OBSIDIAN_LATEX_FORTRESS_BRICK_ID,
            OBSIDIAN_FORTRESS_STAIRS_ID,
            OBSIDIAN_FORTRESS_SLAB_ID,
            OBSIDIAN_FORTRESS_WALL_ID,
            MOLTEN_VEINED_BASALT_BRICK_ID,
            SCORCHED_CHROME_GRATING_ID,
            CRIMSON_RUNE_TILE_ID,
            ARENA_SEALED_TRIM_ID,
            CALDERA_ARENA_PILLAR_ID
    );

    public static final List<String> STAIRS_IDS = List.of(
            VULCANIZED_ASHLAR_STAIRS_ID,
            TEMPLE_MONOLITH_STAIRS_ID,
            RIBBED_BULKHEAD_STAIRS_ID,
            RIVETED_FERRO_STAIRS_ID,
            SUNKEN_PHOSPHOR_STAIRS_ID,
            OBSIDIAN_FORTRESS_STAIRS_ID
    );

    public static final List<String> SLAB_IDS = List.of(
            VULCANIZED_ASHLAR_SLAB_ID,
            TEMPLE_MONOLITH_SLAB_ID,
            RIBBED_BULKHEAD_SLAB_ID,
            RIVETED_FERRO_SLAB_ID,
            SUNKEN_PHOSPHOR_SLAB_ID,
            OBSIDIAN_FORTRESS_SLAB_ID
    );

    public static final List<String> WALL_IDS = List.of(
            VULCANIZED_ASHLAR_WALL_ID,
            TEMPLE_MONOLITH_WALL_ID,
            RIBBED_BULKHEAD_WALL_ID,
            SUNKEN_PHOSPHOR_WALL_ID,
            OBSIDIAN_FORTRESS_WALL_ID
    );

    public static final List<String> PILLAR_IDS = List.of(
            FLUTED_TEMPLE_COLUMN_ID,
            HAZARD_STEEL_GIRDER_ID,
            CITADEL_REINFORCED_COLUMN_ID,
            ABYSSAL_SANCTUARY_PILLAR_ID,
            CALDERA_ARENA_PILLAR_ID
    );

    public static final List<String> GLASS_AND_GRATING_IDS = List.of(
            ARMORED_BLAST_WINDOW_ID,
            ABYSSAL_DOME_GLASS_ID,
            SCORCHED_CHROME_GRATING_ID
    );

    /**
     * Multi-tile weighted blockstate variant counts (2–4 mutually edge-compatible seamless tile
     * variants per broad wall/floor material so colossal temples and citadels never display a
     * repetitive stamp grid).
     */
    public static final Map<String, Integer> MULTI_TILE_VARIANT_COUNTS = buildVariantCountMap();

    /** Base light levels for emissive structural blocks (0 = non-emissive; sealed arena trim glows 10 when sealed). */
    public static final Map<String, Integer> LIGHT_LEVELS = buildLightLevelMap();

    private static Map<String, Integer> buildVariantCountMap() {
        Map<String, Integer> m = new LinkedHashMap<>();
        // Set 1
        m.put(VULCANIZED_ASHLAR_BRICKS_ID, 4);
        m.put(TEMPLE_MONOLITH_BLOCK_ID, 4);
        m.put(CARVED_FANATIC_RELIEF_BRICKS_ID, 3);
        m.put(CRACKED_TEMPLE_BRICKS_ID, 4);
        m.put(WEATHERED_TEMPLE_BRICKS_ID, 4);
        m.put(MOLTEN_GROUTED_TEMPLE_BRICKS_ID, 3);
        m.put(FLUTED_TEMPLE_COLUMN_ID, 2);
        m.put(GOTHIC_ARCH_TRIM_ID, 2);
        m.put(CHISELED_SOVEREIGN_KEYSTONE_ID, 2);
        m.put(TEMPLE_FLAGSTONE_PAVING_ID, 4);
        // Set 2
        m.put(RIBBED_BULKHEAD_ID, 3);
        m.put(RIVETED_FERRO_PLATING_ID, 4);
        m.put(CHROME_DECK_TILE_ID, 4);
        m.put(ACOUSTIC_RUBBER_PANEL_ID, 3);
        m.put(LED_STRIP_PANELING_ID, 2);
        m.put(CRIMSON_LED_PANELING_ID, 2);
        // Set 3
        m.put(SUNKEN_PHOSPHOR_BRICKS_ID, 4);
        m.put(CORAL_VEINED_MASONRY_ID, 4);
        m.put(OPALESCENT_TILE_ID, 4);
        m.put(LUMINOUS_MOSAIC_FLOOR_ID, 3);
        // Set 4
        m.put(OBSIDIAN_LATEX_FORTRESS_BRICK_ID, 4);
        m.put(MOLTEN_VEINED_BASALT_BRICK_ID, 4);
        m.put(CRIMSON_RUNE_TILE_ID, 3);
        return Collections.unmodifiableMap(m);
    }

    private static Map<String, Integer> buildLightLevelMap() {
        Map<String, Integer> m = new LinkedHashMap<>();
        for (String id : REGISTERED_BLOCK_IDS) {
            m.put(id, 0);
        }
        m.put(MOLTEN_GROUTED_TEMPLE_BRICKS_ID, 7);
        m.put(CHISELED_SOVEREIGN_KEYSTONE_ID, 4);
        m.put(LED_STRIP_PANELING_ID, 13);
        m.put(CRIMSON_LED_PANELING_ID, 10);
        m.put(SUNKEN_PHOSPHOR_BRICKS_ID, 4);
        m.put(CORAL_VEINED_MASONRY_ID, 8);
        m.put(ABYSSAL_DOME_GLASS_ID, AbyssalDomeGlassBlock.LIGHT_LEVEL);
        m.put(LUMINOUS_MOSAIC_FLOOR_ID, 7);
        m.put(ABYSSAL_SANCTUARY_PILLAR_ID, 6);
        m.put(MOLTEN_VEINED_BASALT_BRICK_ID, 9);
        m.put(CRIMSON_RUNE_TILE_ID, 11);
        m.put(ARENA_SEALED_TRIM_ID, ArenaSealedTrimBlock.SEALED_LIGHT_LEVEL);
        m.put(CALDERA_ARENA_PILLAR_ID, 6);
        return Collections.unmodifiableMap(m);
    }

    private ModStructureBlocksV3() {}

    /**
     * Attaches the V3 structure block &amp; item {@link DeferredRegister}s to {@code modEventBus}.
     * Safe against accidental double invocation; keeps pure-Java ID catalogs on the outer class
     * free of FML static initialization for fast headless JUnit verification.
     */
    public static void register(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        if (REGISTERED.compareAndSet(false, true)) {
            Registry.BLOCKS.register(modEventBus);
            Registry.ITEMS.register(modEventBus);
        }
    }

    /**
     * Lazily loaded NeoForge {@link DeferredRegister} holders for all 48 V3 structure blocks and
     * matching {@link BlockItem}s. Initialized when {@link #register(IEventBus)} runs during mod
     * bootstrap.
     */
    public static final class Registry {
        public static final DeferredRegister.Blocks BLOCKS = DeferredRegister.createBlocks(MOD_ID);
        public static final DeferredRegister.Items ITEMS = DeferredRegister.createItems(MOD_ID);

        // --- Set 1: Vulcanized Temple Masonry (16) ---
        public static final DeferredBlock<Block> VULCANIZED_ASHLAR_BRICKS = registerBlock(
                VULCANIZED_ASHLAR_BRICKS_ID, Block::new, Registry::templeMasonryProps);
        public static final DeferredBlock<StairBlock> VULCANIZED_ASHLAR_STAIRS = registerBlock(
                VULCANIZED_ASHLAR_STAIRS_ID,
                props -> new StairBlock(safeState(VULCANIZED_ASHLAR_BRICKS), props),
                Registry::templeMasonryProps);
        public static final DeferredBlock<SlabBlock> VULCANIZED_ASHLAR_SLAB = registerBlock(
                VULCANIZED_ASHLAR_SLAB_ID, SlabBlock::new, Registry::templeMasonryProps);
        public static final DeferredBlock<WallBlock> VULCANIZED_ASHLAR_WALL = registerBlock(
                VULCANIZED_ASHLAR_WALL_ID, WallBlock::new, Registry::templeMasonryProps);

        public static final DeferredBlock<Block> TEMPLE_MONOLITH_BLOCK = registerBlock(
                TEMPLE_MONOLITH_BLOCK_ID, Block::new, Registry::templeMonolithProps);
        public static final DeferredBlock<StairBlock> TEMPLE_MONOLITH_STAIRS = registerBlock(
                TEMPLE_MONOLITH_STAIRS_ID,
                props -> new StairBlock(safeState(TEMPLE_MONOLITH_BLOCK), props),
                Registry::templeMonolithProps);
        public static final DeferredBlock<SlabBlock> TEMPLE_MONOLITH_SLAB = registerBlock(
                TEMPLE_MONOLITH_SLAB_ID, SlabBlock::new, Registry::templeMonolithProps);
        public static final DeferredBlock<WallBlock> TEMPLE_MONOLITH_WALL = registerBlock(
                TEMPLE_MONOLITH_WALL_ID, WallBlock::new, Registry::templeMonolithProps);

        public static final DeferredBlock<Block> CARVED_FANATIC_RELIEF_BRICKS = registerBlock(
                CARVED_FANATIC_RELIEF_BRICKS_ID, Block::new, Registry::templeMasonryProps);
        public static final DeferredBlock<Block> CRACKED_TEMPLE_BRICKS = registerBlock(
                CRACKED_TEMPLE_BRICKS_ID, Block::new, () -> templeMasonryProps().strength(4.2F, 18.0F));
        public static final DeferredBlock<Block> WEATHERED_TEMPLE_BRICKS = registerBlock(
                WEATHERED_TEMPLE_BRICKS_ID, Block::new, () -> templeMasonryProps().strength(4.5F, 20.0F));
        public static final DeferredBlock<Block> MOLTEN_GROUTED_TEMPLE_BRICKS = registerBlock(
                MOLTEN_GROUTED_TEMPLE_BRICKS_ID, Block::new,
                () -> templeMasonryProps().lightLevel(state -> 7));
        public static final DeferredBlock<RotatedPillarBlock> FLUTED_TEMPLE_COLUMN = registerBlock(
                FLUTED_TEMPLE_COLUMN_ID, RotatedPillarBlock::new, Registry::templeMonolithProps);
        public static final DeferredBlock<Block> GOTHIC_ARCH_TRIM = registerBlock(
                GOTHIC_ARCH_TRIM_ID, Block::new, Registry::templeMasonryProps);
        public static final DeferredBlock<Block> CHISELED_SOVEREIGN_KEYSTONE = registerBlock(
                CHISELED_SOVEREIGN_KEYSTONE_ID, Block::new,
                () -> templeMonolithProps().lightLevel(state -> 4));
        public static final DeferredBlock<Block> TEMPLE_FLAGSTONE_PAVING = registerBlock(
                TEMPLE_FLAGSTONE_PAVING_ID, Block::new, Registry::templeMasonryProps);

        // --- Set 2: Rubber-Steel Industrial Citadel (14) ---
        public static final DeferredBlock<Block> RIBBED_BULKHEAD = registerBlock(
                RIBBED_BULKHEAD_ID, Block::new, Registry::industrialCitadelProps);
        public static final DeferredBlock<StairBlock> RIBBED_BULKHEAD_STAIRS = registerBlock(
                RIBBED_BULKHEAD_STAIRS_ID,
                props -> new StairBlock(safeState(RIBBED_BULKHEAD), props),
                Registry::industrialCitadelProps);
        public static final DeferredBlock<SlabBlock> RIBBED_BULKHEAD_SLAB = registerBlock(
                RIBBED_BULKHEAD_SLAB_ID, SlabBlock::new, Registry::industrialCitadelProps);
        public static final DeferredBlock<WallBlock> RIBBED_BULKHEAD_WALL = registerBlock(
                RIBBED_BULKHEAD_WALL_ID, WallBlock::new, Registry::industrialCitadelProps);

        public static final DeferredBlock<Block> RIVETED_FERRO_PLATING = registerBlock(
                RIVETED_FERRO_PLATING_ID, Block::new, Registry::ferroPlatingProps);
        public static final DeferredBlock<StairBlock> RIVETED_FERRO_STAIRS = registerBlock(
                RIVETED_FERRO_STAIRS_ID,
                props -> new StairBlock(safeState(RIVETED_FERRO_PLATING), props),
                Registry::ferroPlatingProps);
        public static final DeferredBlock<SlabBlock> RIVETED_FERRO_SLAB = registerBlock(
                RIVETED_FERRO_SLAB_ID, SlabBlock::new, Registry::ferroPlatingProps);

        public static final DeferredBlock<Block> CHROME_DECK_TILE = registerBlock(
                CHROME_DECK_TILE_ID, Block::new, Registry::industrialCitadelProps);
        public static final DeferredBlock<Block> ACOUSTIC_RUBBER_PANEL = registerBlock(
                ACOUSTIC_RUBBER_PANEL_ID, Block::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLACK)
                        .strength(3.0F, 12.0F)
                        .sound(BlockSoundSets.WOOL));
        public static final DeferredBlock<RotatedPillarBlock> HAZARD_STEEL_GIRDER = registerBlock(
                HAZARD_STEEL_GIRDER_ID, RotatedPillarBlock::new, Registry::ferroPlatingProps);
        public static final DeferredBlock<BlastWindowGlassBlock> ARMORED_BLAST_WINDOW = registerBlock(
                ARMORED_BLAST_WINDOW_ID, BlastWindowGlassBlock::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLUE)
                        .strength(BlastWindowGlassBlock.HARDNESS, BlastWindowGlassBlock.BLAST_RESISTANCE)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .sound(BlockSoundSets.GLASS)
                        .isValidSpawn((s, l, p, e) -> false)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false));
        public static final DeferredBlock<Block> LED_STRIP_PANELING = registerBlock(
                LED_STRIP_PANELING_ID, Block::new,
                () -> industrialCitadelProps().lightLevel(state -> 13));
        public static final DeferredBlock<Block> CRIMSON_LED_PANELING = registerBlock(
                CRIMSON_LED_PANELING_ID, Block::new,
                () -> industrialCitadelProps().lightLevel(state -> 10));
        public static final DeferredBlock<RotatedPillarBlock> CITADEL_REINFORCED_COLUMN = registerBlock(
                CITADEL_REINFORCED_COLUMN_ID, RotatedPillarBlock::new, Registry::ferroPlatingProps);

        // --- Set 3: Abyssal & Bioluminescent Sanctuary (9) ---
        public static final DeferredBlock<Block> SUNKEN_PHOSPHOR_BRICKS = registerBlock(
                SUNKEN_PHOSPHOR_BRICKS_ID, Block::new,
                () -> abyssalSanctuaryProps().lightLevel(state -> 4));
        public static final DeferredBlock<StairBlock> SUNKEN_PHOSPHOR_STAIRS = registerBlock(
                SUNKEN_PHOSPHOR_STAIRS_ID,
                props -> new StairBlock(safeState(SUNKEN_PHOSPHOR_BRICKS), props),
                Registry::abyssalSanctuaryProps);
        public static final DeferredBlock<SlabBlock> SUNKEN_PHOSPHOR_SLAB = registerBlock(
                SUNKEN_PHOSPHOR_SLAB_ID, SlabBlock::new, Registry::abyssalSanctuaryProps);
        public static final DeferredBlock<WallBlock> SUNKEN_PHOSPHOR_WALL = registerBlock(
                SUNKEN_PHOSPHOR_WALL_ID, WallBlock::new, Registry::abyssalSanctuaryProps);

        public static final DeferredBlock<Block> CORAL_VEINED_MASONRY = registerBlock(
                CORAL_VEINED_MASONRY_ID, Block::new,
                () -> abyssalSanctuaryProps().lightLevel(state -> 8));
        public static final DeferredBlock<Block> OPALESCENT_TILE = registerBlock(
                OPALESCENT_TILE_ID, Block::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_LIGHT_BLUE)
                        .strength(4.0F, 18.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.AMETHYST_BLOCK));
        public static final DeferredBlock<AbyssalDomeGlassBlock> ABYSSAL_DOME_GLASS = registerBlock(
                ABYSSAL_DOME_GLASS_ID, AbyssalDomeGlassBlock::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_CYAN)
                        .strength(AbyssalDomeGlassBlock.HARDNESS, AbyssalDomeGlassBlock.BLAST_RESISTANCE)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .lightLevel(state -> AbyssalDomeGlassBlock.LIGHT_LEVEL)
                        .sound(BlockSoundSets.GLASS)
                        .isValidSpawn((s, l, p, e) -> false)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false));
        public static final DeferredBlock<Block> LUMINOUS_MOSAIC_FLOOR = registerBlock(
                LUMINOUS_MOSAIC_FLOOR_ID, Block::new,
                () -> abyssalSanctuaryProps().lightLevel(state -> 7));
        public static final DeferredBlock<RotatedPillarBlock> ABYSSAL_SANCTUARY_PILLAR = registerBlock(
                ABYSSAL_SANCTUARY_PILLAR_ID, RotatedPillarBlock::new,
                () -> abyssalSanctuaryProps().lightLevel(state -> 6));

        // --- Set 4: Volcanic Caldera & Boss Arena (9) ---
        public static final DeferredBlock<Block> OBSIDIAN_LATEX_FORTRESS_BRICK = registerBlock(
                OBSIDIAN_LATEX_FORTRESS_BRICK_ID, Block::new, Registry::volcanicFortressProps);
        public static final DeferredBlock<StairBlock> OBSIDIAN_FORTRESS_STAIRS = registerBlock(
                OBSIDIAN_FORTRESS_STAIRS_ID,
                props -> new StairBlock(safeState(OBSIDIAN_LATEX_FORTRESS_BRICK), props),
                Registry::volcanicFortressProps);
        public static final DeferredBlock<SlabBlock> OBSIDIAN_FORTRESS_SLAB = registerBlock(
                OBSIDIAN_FORTRESS_SLAB_ID, SlabBlock::new, Registry::volcanicFortressProps);
        public static final DeferredBlock<WallBlock> OBSIDIAN_FORTRESS_WALL = registerBlock(
                OBSIDIAN_FORTRESS_WALL_ID, WallBlock::new, Registry::volcanicFortressProps);

        public static final DeferredBlock<Block> MOLTEN_VEINED_BASALT_BRICK = registerBlock(
                MOLTEN_VEINED_BASALT_BRICK_ID, Block::new,
                () -> volcanicFortressProps().lightLevel(state -> 9));
        public static final DeferredBlock<ScorchedChromeGratingBlock> SCORCHED_CHROME_GRATING = registerBlock(
                SCORCHED_CHROME_GRATING_ID, ScorchedChromeGratingBlock::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.METAL)
                        .strength(ScorchedChromeGratingBlock.HARDNESS, ScorchedChromeGratingBlock.BLAST_RESISTANCE)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .sound(BlockSoundSets.COPPER_GRATE)
                        .isValidSpawn((s, l, p, e) -> false)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false));
        public static final DeferredBlock<Block> CRIMSON_RUNE_TILE = registerBlock(
                CRIMSON_RUNE_TILE_ID, Block::new,
                () -> volcanicFortressProps().lightLevel(state -> 11));
        public static final DeferredBlock<ArenaSealedTrimBlock> ARENA_SEALED_TRIM = registerBlock(
                ARENA_SEALED_TRIM_ID, ArenaSealedTrimBlock::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLACK)
                        .strength(ArenaSealedTrimBlock.HARDNESS, ArenaSealedTrimBlock.UNSEALED_BLAST_RESISTANCE)
                        .requiresCorrectToolForDrops()
                        .pushReaction(PushReaction.IMMOVEABLE)
                        .lightLevel(ArenaSealedTrimBlock::lightLevelForState)
                        .sound(BlockSoundSets.NETHERITE_BLOCK));
        public static final DeferredBlock<RotatedPillarBlock> CALDERA_ARENA_PILLAR = registerBlock(
                CALDERA_ARENA_PILLAR_ID, RotatedPillarBlock::new,
                () -> volcanicFortressProps().lightLevel(state -> 6));

        // --- Matching BlockItems (48) ---
        public static final DeferredItem<BlockItem> VULCANIZED_ASHLAR_BRICKS_ITEM = registerItem(VULCANIZED_ASHLAR_BRICKS);
        public static final DeferredItem<BlockItem> VULCANIZED_ASHLAR_STAIRS_ITEM = registerItem(VULCANIZED_ASHLAR_STAIRS);
        public static final DeferredItem<BlockItem> VULCANIZED_ASHLAR_SLAB_ITEM = registerItem(VULCANIZED_ASHLAR_SLAB);
        public static final DeferredItem<BlockItem> VULCANIZED_ASHLAR_WALL_ITEM = registerItem(VULCANIZED_ASHLAR_WALL);
        public static final DeferredItem<BlockItem> TEMPLE_MONOLITH_BLOCK_ITEM = registerItem(TEMPLE_MONOLITH_BLOCK);
        public static final DeferredItem<BlockItem> TEMPLE_MONOLITH_STAIRS_ITEM = registerItem(TEMPLE_MONOLITH_STAIRS);
        public static final DeferredItem<BlockItem> TEMPLE_MONOLITH_SLAB_ITEM = registerItem(TEMPLE_MONOLITH_SLAB);
        public static final DeferredItem<BlockItem> TEMPLE_MONOLITH_WALL_ITEM = registerItem(TEMPLE_MONOLITH_WALL);
        public static final DeferredItem<BlockItem> CARVED_FANATIC_RELIEF_BRICKS_ITEM = registerItem(CARVED_FANATIC_RELIEF_BRICKS);
        public static final DeferredItem<BlockItem> CRACKED_TEMPLE_BRICKS_ITEM = registerItem(CRACKED_TEMPLE_BRICKS);
        public static final DeferredItem<BlockItem> WEATHERED_TEMPLE_BRICKS_ITEM = registerItem(WEATHERED_TEMPLE_BRICKS);
        public static final DeferredItem<BlockItem> MOLTEN_GROUTED_TEMPLE_BRICKS_ITEM = registerItem(MOLTEN_GROUTED_TEMPLE_BRICKS);
        public static final DeferredItem<BlockItem> FLUTED_TEMPLE_COLUMN_ITEM = registerItem(FLUTED_TEMPLE_COLUMN);
        public static final DeferredItem<BlockItem> GOTHIC_ARCH_TRIM_ITEM = registerItem(GOTHIC_ARCH_TRIM);
        public static final DeferredItem<BlockItem> CHISELED_SOVEREIGN_KEYSTONE_ITEM = registerItem(CHISELED_SOVEREIGN_KEYSTONE);
        public static final DeferredItem<BlockItem> TEMPLE_FLAGSTONE_PAVING_ITEM = registerItem(TEMPLE_FLAGSTONE_PAVING);

        public static final DeferredItem<BlockItem> RIBBED_BULKHEAD_ITEM = registerItem(RIBBED_BULKHEAD);
        public static final DeferredItem<BlockItem> RIBBED_BULKHEAD_STAIRS_ITEM = registerItem(RIBBED_BULKHEAD_STAIRS);
        public static final DeferredItem<BlockItem> RIBBED_BULKHEAD_SLAB_ITEM = registerItem(RIBBED_BULKHEAD_SLAB);
        public static final DeferredItem<BlockItem> RIBBED_BULKHEAD_WALL_ITEM = registerItem(RIBBED_BULKHEAD_WALL);
        public static final DeferredItem<BlockItem> RIVETED_FERRO_PLATING_ITEM = registerItem(RIVETED_FERRO_PLATING);
        public static final DeferredItem<BlockItem> RIVETED_FERRO_STAIRS_ITEM = registerItem(RIVETED_FERRO_STAIRS);
        public static final DeferredItem<BlockItem> RIVETED_FERRO_SLAB_ITEM = registerItem(RIVETED_FERRO_SLAB);
        public static final DeferredItem<BlockItem> CHROME_DECK_TILE_ITEM = registerItem(CHROME_DECK_TILE);
        public static final DeferredItem<BlockItem> ACOUSTIC_RUBBER_PANEL_ITEM = registerItem(ACOUSTIC_RUBBER_PANEL);
        public static final DeferredItem<BlockItem> HAZARD_STEEL_GIRDER_ITEM = registerItem(HAZARD_STEEL_GIRDER);
        public static final DeferredItem<BlockItem> ARMORED_BLAST_WINDOW_ITEM = registerItem(ARMORED_BLAST_WINDOW);
        public static final DeferredItem<BlockItem> LED_STRIP_PANELING_ITEM = registerItem(LED_STRIP_PANELING);
        public static final DeferredItem<BlockItem> CRIMSON_LED_PANELING_ITEM = registerItem(CRIMSON_LED_PANELING);
        public static final DeferredItem<BlockItem> CITADEL_REINFORCED_COLUMN_ITEM = registerItem(CITADEL_REINFORCED_COLUMN);

        public static final DeferredItem<BlockItem> SUNKEN_PHOSPHOR_BRICKS_ITEM = registerItem(SUNKEN_PHOSPHOR_BRICKS);
        public static final DeferredItem<BlockItem> SUNKEN_PHOSPHOR_STAIRS_ITEM = registerItem(SUNKEN_PHOSPHOR_STAIRS);
        public static final DeferredItem<BlockItem> SUNKEN_PHOSPHOR_SLAB_ITEM = registerItem(SUNKEN_PHOSPHOR_SLAB);
        public static final DeferredItem<BlockItem> SUNKEN_PHOSPHOR_WALL_ITEM = registerItem(SUNKEN_PHOSPHOR_WALL);
        public static final DeferredItem<BlockItem> CORAL_VEINED_MASONRY_ITEM = registerItem(CORAL_VEINED_MASONRY);
        public static final DeferredItem<BlockItem> OPALESCENT_TILE_ITEM = registerItem(OPALESCENT_TILE);
        public static final DeferredItem<BlockItem> ABYSSAL_DOME_GLASS_ITEM = registerItem(ABYSSAL_DOME_GLASS);
        public static final DeferredItem<BlockItem> LUMINOUS_MOSAIC_FLOOR_ITEM = registerItem(LUMINOUS_MOSAIC_FLOOR);
        public static final DeferredItem<BlockItem> ABYSSAL_SANCTUARY_PILLAR_ITEM = registerItem(ABYSSAL_SANCTUARY_PILLAR);

        public static final DeferredItem<BlockItem> OBSIDIAN_LATEX_FORTRESS_BRICK_ITEM = registerItem(OBSIDIAN_LATEX_FORTRESS_BRICK);
        public static final DeferredItem<BlockItem> OBSIDIAN_FORTRESS_STAIRS_ITEM = registerItem(OBSIDIAN_FORTRESS_STAIRS);
        public static final DeferredItem<BlockItem> OBSIDIAN_FORTRESS_SLAB_ITEM = registerItem(OBSIDIAN_FORTRESS_SLAB);
        public static final DeferredItem<BlockItem> OBSIDIAN_FORTRESS_WALL_ITEM = registerItem(OBSIDIAN_FORTRESS_WALL);
        public static final DeferredItem<BlockItem> MOLTEN_VEINED_BASALT_BRICK_ITEM = registerItem(MOLTEN_VEINED_BASALT_BRICK);
        public static final DeferredItem<BlockItem> SCORCHED_CHROME_GRATING_ITEM = registerItem(SCORCHED_CHROME_GRATING);
        public static final DeferredItem<BlockItem> CRIMSON_RUNE_TILE_ITEM = registerItem(CRIMSON_RUNE_TILE);
        public static final DeferredItem<BlockItem> ARENA_SEALED_TRIM_ITEM = registerItem(ARENA_SEALED_TRIM);
        public static final DeferredItem<BlockItem> CALDERA_ARENA_PILLAR_ITEM = registerItem(CALDERA_ARENA_PILLAR);

        private Registry() {}

        private static BlockState safeState(DeferredBlock<? extends Block> block) {
            return block.isBound() ? block.get().defaultBlockState() : Blocks.BLACKSTONE.defaultBlockState();
        }

        private static BlockBehaviour.Properties templeMasonryProps() {
            return BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(5.2F, 26.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.DEEPSLATE_BRICKS);
        }

        private static BlockBehaviour.Properties templeMonolithProps() {
            return BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(6.0F, 36.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.BASALT);
        }

        private static BlockBehaviour.Properties industrialCitadelProps() {
            return BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(5.8F, 32.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.METAL);
        }

        private static BlockBehaviour.Properties ferroPlatingProps() {
            return BlockBehaviour.Properties.of()
                    .mapColor(MapColor.METAL)
                    .strength(6.5F, 48.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.NETHERITE_BLOCK);
        }

        private static BlockBehaviour.Properties abyssalSanctuaryProps() {
            return BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_CYAN)
                    .strength(4.8F, 24.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.DEEPSLATE_BRICKS);
        }

        private static BlockBehaviour.Properties volcanicFortressProps() {
            return BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(8.0F, 120.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.NETHERITE_BLOCK);
        }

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
    }
}
