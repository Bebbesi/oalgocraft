package com.latexcraft.v3.blocks.decor;

import com.latexcraft.ModIds;
import com.latexcraft.v3.blocks.decor.DecorV3Archetype.BlockKind;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.TreeMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Supplier;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Standalone LatexCraft v3 registry for all **42 High-Detail 3D Decorative, Fanatic Temple,
 * Containment Lab &amp; Dungeon/Aquatic Props** and their matching {@link BlockItem}s.
 *
 * <ul>
 *   <li>**Fanatic Temple &amp; Ritual Props (15):** Black/Crimson/Cyan Obsidian-Latex Braziers,
 *       Fanatic Banner Totem, Emissive Rune Pedestal, Hanging Rubber-Steel Chain-Censer,
 *       Gothic Stained-Latex Rose Window, Carved Fanatic Effigy Statue, Ritual Offering Basin,
 *       Glowing Conduit Obelisk, Molten &amp; Bioluminescent Wall Torch-Sconces, Suspended Cage
 *       Lantern, Ornate Temple Lectern, Velvet-Latex Altar Carpet.</li>
 *   <li>**Containment Lab &amp; Industrial Props (15):** 6-Way Connecting Pressurized Latex Pipe,
 *       Straight/Elbow/Valve Pipe Variants, Heavy Steel-Rubber Bulkhead Door, Industrial Floor
 *       Grate, Glowing Specimen Containment Tube, Control Console Desk, Hazard Warning Beacon,
 *       Pressure Gauge Wall Panel, Hanging Hook-Rack, Reinforcing Steel Strut, Vent Fan Louver,
 *       Fluid Manifold Hub, Redstone-Emitting Emergency Shutoff Lever.</li>
 *   <li>**Dungeon, Cavern &amp; Aquatic Props (12):** Multi-fluid-loggable Bioluminescent
 *       Jelly-Lantern, Abyssal Sonar Buoy, Sunken Anchor Pillar, Glowing Tide-Brazier, plus
 *       Crystal Resonance Bell, Molten Crucible Vat-Prop, Petrified Tendril Arch, Ancient Seal
 *       Monolith, Boss Trophy Plinth, Bone-Rubber Chandelier, Cracked Vault Lockbox, Illuminated
 *       Waystone.</li>
 * </ul>
 *
 * <p>100% dedicated-server safe (zero client imports) and bootstrap-free for metadata inspection.
 * Wire into mod bootstrap via {@link #register(IEventBus)}.
 */
public final class ModDecorV3 {

    public static final String MOD_ID = ModIds.MOD_ID;

    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(MOD_ID);

    private static final AtomicBoolean ENTRIES_POPULATED = new AtomicBoolean(false);
    private static final AtomicBoolean BUS_ATTACHED = new AtomicBoolean(false);

    // -------------------------------------------------------------------------
    // Pure-Java Bootstrap-Free ID & Metadata Catalog (42 Blocks)
    // -------------------------------------------------------------------------

    public static final List<String> ALL_BLOCK_IDS = Arrays.stream(DecorV3Archetype.values())
            .map(DecorV3Archetype::id)
            .toList();

    public static final List<String> REGISTERED_BLOCK_IDS = ALL_BLOCK_IDS;

    public static final List<String> TEMPLE_BLOCK_IDS = Arrays.stream(DecorV3Archetype.values())
            .filter(a -> a.category() == DecorV3Category.FANATIC_TEMPLE)
            .map(DecorV3Archetype::id)
            .toList();

    public static final List<String> LAB_BLOCK_IDS = Arrays.stream(DecorV3Archetype.values())
            .filter(a -> a.category() == DecorV3Category.CONTAINMENT_LAB)
            .map(DecorV3Archetype::id)
            .toList();

    public static final List<String> DUNGEON_AQUATIC_BLOCK_IDS = Arrays.stream(DecorV3Archetype.values())
            .filter(a -> a.category() == DecorV3Category.DUNGEON_AQUATIC)
            .map(DecorV3Archetype::id)
            .toList();

    public static final List<String> AQUATIC_FLUIDLOGGED_IDS = Arrays.stream(DecorV3Archetype.values())
            .filter(a -> a.blockKind() == BlockKind.AQUATIC_FLUIDLOGGED)
            .map(DecorV3Archetype::id)
            .toList();

    public static final Map<String, Integer> PEAK_LIGHT_LEVELS = buildPeakLightMap();

    // -------------------------------------------------------------------------
    // Lazily Populated DeferredBlock & DeferredItem Holders (All 42 Props)
    // -------------------------------------------------------------------------

    private static volatile @Nullable RegisteredDecorV3 registered;

    private ModDecorV3() {}

    /** Ensures all 42 DeferredBlock and DeferredItem entries are populated into {@link #BLOCKS}/{@link #ITEMS}. */
    public static synchronized RegisteredDecorV3 ensurePopulated() {
        if (ENTRIES_POPULATED.compareAndSet(false, true)) {
            registered = registerInto(BLOCKS, ITEMS);
        }
        return Objects.requireNonNull(registered, "RegisteredDecorV3 failed to initialize");
    }

    /** Idempotent alias for {@link #ensurePopulated()}. */
    public static void init() {
        ensurePopulated();
    }

    /** Attaches the v3 decor DeferredRegisters to the NeoForge mod event bus (idempotent). */
    public static void register(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        ensurePopulated();
        if (BUS_ATTACHED.compareAndSet(false, true)) {
            BLOCKS.register(modEventBus);
            ITEMS.register(modEventBus);
        }
    }

    /**
     * Registers all 42 v3 decorative props and matching {@link BlockItem}s into caller-supplied
     * {@link DeferredRegister}s and returns an immutable lookup bundle.
     */
    public static RegisteredDecorV3 registerInto(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks must not be null");
        Objects.requireNonNull(items, "items must not be null");

        EnumMap<DecorV3Archetype, DeferredBlock<? extends Block>> blockMap =
                new EnumMap<>(DecorV3Archetype.class);
        EnumMap<DecorV3Archetype, DeferredItem<BlockItem>> itemMap =
                new EnumMap<>(DecorV3Archetype.class);
        List<DeferredBlock<? extends Block>> blockList = new ArrayList<>(DecorV3Archetype.values().length);
        List<DeferredItem<BlockItem>> itemList = new ArrayList<>(DecorV3Archetype.values().length);

        for (DecorV3Archetype archetype : DecorV3Archetype.values()) {
            DeferredBlock<? extends Block> block = registerArchetypeBlock(blocks, archetype);
            DeferredItem<BlockItem> item = items.registerSimpleBlockItem(block);
            blockMap.put(archetype, block);
            itemMap.put(archetype, item);
            blockList.add(block);
            itemList.add(item);
        }

        return new RegisteredDecorV3(
                Collections.unmodifiableMap(blockMap),
                Collections.unmodifiableMap(itemMap),
                List.copyOf(blockList),
                List.copyOf(itemList)
        );
    }

    public static @Nullable RegisteredDecorV3 getRegistered() {
        return registered;
    }

    public static DeferredBlock<? extends Block> blockOf(DecorV3Archetype archetype) {
        return ensurePopulated().blockOf(archetype);
    }

    public static DeferredItem<BlockItem> itemOf(DecorV3Archetype archetype) {
        return ensurePopulated().itemOf(archetype);
    }

    public static List<DeferredBlock<? extends Block>> allBlocks() {
        return ensurePopulated().blocks();
    }

    public static List<DeferredItem<BlockItem>> allItems() {
        return ensurePopulated().items();
    }

    /** Immutable registration bundle holding all 42 v3 decor blocks and matching block items. */
    public record RegisteredDecorV3(
            Map<DecorV3Archetype, DeferredBlock<? extends Block>> blockByArchetype,
            Map<DecorV3Archetype, DeferredItem<BlockItem>> itemByArchetype,
            List<DeferredBlock<? extends Block>> blocks,
            List<DeferredItem<BlockItem>> items
    ) {
        public DeferredBlock<? extends Block> blockOf(DecorV3Archetype archetype) {
            return Objects.requireNonNull(blockByArchetype.get(archetype), "Missing block for " + archetype);
        }

        public DeferredItem<BlockItem> itemOf(DecorV3Archetype archetype) {
            return Objects.requireNonNull(itemByArchetype.get(archetype), "Missing item for " + archetype);
        }
    }

    private static DeferredBlock<? extends Block> registerArchetypeBlock(
            DeferredRegister.Blocks blocks,
            DecorV3Archetype archetype
    ) {
        Supplier<BlockBehaviour.Properties> propsSupplier = () -> createProperties(archetype);
        return switch (archetype.blockKind()) {
            case CONNECTING_PIPE -> blocks.registerBlock(
                    archetype.id(),
                    PressurizedPipeV3Block::new,
                    propsSupplier
            );
            case BULKHEAD_DOOR -> blocks.registerBlock(
                    archetype.id(),
                    BulkheadDoorV3Block::new,
                    propsSupplier
            );
            case SHUTOFF_LEVER -> blocks.registerBlock(
                    archetype.id(),
                    EmergencyShutoffLeverV3Block::new,
                    propsSupplier
            );
            case AQUATIC_FLUIDLOGGED -> blocks.registerBlock(
                    archetype.id(),
                    props -> new AquaticDecorPropV3Block(props, archetype),
                    propsSupplier
            );
            case SCULPTED_WATERLOGGED -> blocks.registerBlock(
                    archetype.id(),
                    props -> new DecorPropV3Block(props, archetype),
                    propsSupplier
            );
        };
    }

    private static BlockBehaviour.Properties createProperties(DecorV3Archetype archetype) {
        BlockBehaviour.Properties props = BlockBehaviour.Properties.of()
                .mapColor(mapColorFor(archetype))
                .noOcclusion()
                .isRedstoneConductor((s, l, p) -> false)
                .isSuffocating((s, l, p) -> false)
                .isViewBlocking((s, l, p, a) -> false);

        switch (archetype.blockKind()) {
            case CONNECTING_PIPE -> props = props
                    .strength(4.5F, 16.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.METAL)
                    .lightLevel(state -> PressurizedPipeV3Block.computeLightLevel(
                            state.getValue(PressurizedPipeV3Block.PRESSURIZED)));
            case BULKHEAD_DOOR -> props = props
                    .strength(6.0F, 36.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.NETHERITE_BLOCK)
                    .pushReaction(PushReaction.POPPED);
            case SHUTOFF_LEVER -> props = props
                    .strength(3.5F, 14.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.METAL)
                    .lightLevel(state -> EmergencyShutoffLeverV3Block.computeLightLevel(
                            state.getValue(EmergencyShutoffLeverV3Block.POWERED)));
            case AQUATIC_FLUIDLOGGED, SCULPTED_WATERLOGGED -> props = applyMaterialTuning(props, archetype)
                    .lightLevel(state -> archetype.computeLightLevel(
                            state.getValue(DecorPropV3Block.MODE)));
        }
        return props;
    }

    private static BlockBehaviour.Properties applyMaterialTuning(
            BlockBehaviour.Properties props,
            DecorV3Archetype archetype
    ) {
        return switch (archetype) {
            case VELVET_ALTAR_CARPET -> props.strength(0.9F, 2.5F).sound(BlockSoundSets.WOOL);
            case ROSE_WINDOW, SPECIMEN_TUBE, JELLY_LANTERN -> props
                    .strength(3.0F, 10.0F)
                    .sound(BlockSoundSets.GLASS)
                    .isValidSpawn((s, l, p, e) -> false);
            case CRYSTAL_RESONANCE_BELL, CONDUIT_OBELISK, ILLUMINATED_WAYSTONE -> props
                    .strength(4.2F, 20.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.AMETHYST_BLOCK);
            case CHAIN_CENSER, SUSPENDED_CAGE_LANTERN, BONE_RUBBER_CHANDELIER,
                 WALL_SCONCE_MOLTEN, WALL_SCONCE_BIOLUM -> props
                    .strength(3.2F, 12.0F)
                    .sound(BlockSoundSets.LANTERN);
            case INDUSTRIAL_FLOOR_GRATE, HANGING_HOOK_RACK, STEEL_STRUT,
                 VENT_FAN_LOUVER, FLUID_MANIFOLD_HUB, CONTROL_CONSOLE,
                 HAZARD_BEACON, PRESSURE_GAUGE_PANEL,
                 PRESSURIZED_PIPE_STRAIGHT, PRESSURIZED_PIPE_ELBOW, PRESSURIZED_PIPE_VALVE -> props
                    .strength(4.5F, 18.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.METAL);
            default -> props
                    .strength(4.8F, 24.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.DEEPSLATE_BRICKS);
        };
    }

    private static MapColor mapColorFor(DecorV3Archetype archetype) {
        return switch (archetype) {
            case OBSIDIAN_BRAZIER_CRIMSON, FANATIC_BANNER_TOTEM, VELVET_ALTAR_CARPET,
                 WALL_SCONCE_MOLTEN, MOLTEN_CRUCIBLE_VAT, EMERGENCY_SHUTOFF_LEVER -> MapColor.COLOR_RED;
            case OBSIDIAN_BRAZIER_CYAN, WALL_SCONCE_BIOLUM, SPECIMEN_TUBE,
                 JELLY_LANTERN, ABYSSAL_SONAR_BUOY, TIDE_BRAZIER, ILLUMINATED_WAYSTONE -> MapColor.COLOR_CYAN;
            case ROSE_WINDOW, CRYSTAL_RESONANCE_BELL, EMISSIVE_RUNE_PEDESTAL,
                 CONDUIT_OBELISK -> MapColor.COLOR_PURPLE;
            case HAZARD_BEACON -> MapColor.COLOR_YELLOW;
            case PRESSURIZED_PIPE, PRESSURIZED_PIPE_STRAIGHT, PRESSURIZED_PIPE_ELBOW,
                 PRESSURIZED_PIPE_VALVE, BULKHEAD_DOOR, INDUSTRIAL_FLOOR_GRATE,
                 CONTROL_CONSOLE, PRESSURE_GAUGE_PANEL, HANGING_HOOK_RACK,
                 STEEL_STRUT, VENT_FAN_LOUVER, FLUID_MANIFOLD_HUB -> MapColor.METAL;
            case SUSPENDED_CAGE_LANTERN, ORNATE_TEMPLE_LECTERN, BOSS_TROPHY_PLINTH -> MapColor.GOLD;
            default -> MapColor.COLOR_BLACK;
        };
    }

    private static Map<String, Integer> buildPeakLightMap() {
        Map<String, Integer> map = new TreeMap<>();
        for (DecorV3Archetype a : DecorV3Archetype.values()) {
            map.put(a.id(), a.peakLight());
        }
        return Collections.unmodifiableMap(map);
    }
}
