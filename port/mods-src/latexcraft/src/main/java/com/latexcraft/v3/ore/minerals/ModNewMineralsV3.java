package com.latexcraft.v3.ore.minerals;

import com.latexcraft.ModIds;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Exclusive LatexCraft V3 registry for all **12 Brand-New LatexCraft-Exclusive Ores &amp; Minerals**.
 *
 * <p>Registers:
 * <ul>
 *   <li>24 seamless dimension ore blocks (12 Vulcanized-rock + 12 Abyssal-rubberstone variants)</li>
 *   <li>12 refined/compacted/polished mineral storage blocks</li>
 *   <li>5 raw metal ore storage blocks</li>
 *   <li>41 matching {@link BlockItem}s</li>
 *   <li>37 standalone mineral items (raw, chunks, crystals, shards, gems, ingots, dusts, nuggets,
 *       sheets, plates, refined silicone &amp; polished obsidian quartz)</li>
 * </ul>
 *
 * <p>Strictly standalone and dedicated-server safe (zero client rendering references). Invoke
 * {@link #register(IEventBus)} from {@code ModV3Bootstrap} during mod construction.
 */
public final class ModNewMineralsV3 {

    public static final String MOD_ID = ModIds.MOD_ID;

    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(MOD_ID);

    public static final List<MineralSpec> ALL_MINERALS = List.of(MineralSpec.values());

    private static final Map<String, DeferredBlock<? extends Block>> BLOCK_BY_ID_MUTABLE = new LinkedHashMap<>();
    private static final Map<String, DeferredItem<? extends Item>> ITEM_BY_ID_MUTABLE = new LinkedHashMap<>();
    private static final Map<MineralSpec, MineralHolders> HOLDERS_BY_SPEC_MUTABLE = new LinkedHashMap<>();

    private static final List<String> VULCANIZED_ORE_IDS_MUTABLE = new ArrayList<>();
    private static final List<String> ABYSSAL_ORE_IDS_MUTABLE = new ArrayList<>();
    private static final List<String> ORE_BLOCK_IDS_MUTABLE = new ArrayList<>();
    private static final List<String> STORAGE_BLOCK_IDS_MUTABLE = new ArrayList<>();
    private static final List<String> RAW_STORAGE_BLOCK_IDS_MUTABLE = new ArrayList<>();
    private static final List<String> ALL_BLOCK_IDS_MUTABLE = new ArrayList<>();
    private static final List<String> STANDALONE_ITEM_IDS_MUTABLE = new ArrayList<>();
    private static final List<String> ALL_ITEM_IDS_MUTABLE = new ArrayList<>();
    private static final List<String> WORLDGEN_FEATURE_IDS_MUTABLE = new ArrayList<>();

    static {
        for (MineralSpec spec : ALL_MINERALS) {
            DeferredBlock<MineralOreBlock> vulcanizedOre = registerOre(spec, MineralSpec.HostRock.VULCANIZED);
            DeferredBlock<MineralOreBlock> abyssalOre = registerOre(spec, MineralSpec.HostRock.ABYSSAL);
            DeferredBlock<Block> storageBlock = registerStorageBlock(spec);

            DeferredItem<BlockItem> vulcanizedOreItem = registerBlockItem(spec.vulcanizedOreId(), vulcanizedOre, spec);
            DeferredItem<BlockItem> abyssalOreItem = registerBlockItem(spec.abyssalOreId(), abyssalOre, spec);
            DeferredItem<BlockItem> storageBlockItem = registerBlockItem(spec.storageBlockId(), storageBlock, spec);

            VULCANIZED_ORE_IDS_MUTABLE.add(spec.vulcanizedOreId());
            ABYSSAL_ORE_IDS_MUTABLE.add(spec.abyssalOreId());
            ORE_BLOCK_IDS_MUTABLE.add(spec.vulcanizedOreId());
            ORE_BLOCK_IDS_MUTABLE.add(spec.abyssalOreId());
            STORAGE_BLOCK_IDS_MUTABLE.add(spec.storageBlockId());
            ALL_BLOCK_IDS_MUTABLE.add(spec.vulcanizedOreId());
            ALL_BLOCK_IDS_MUTABLE.add(spec.abyssalOreId());
            ALL_BLOCK_IDS_MUTABLE.add(spec.storageBlockId());

            DeferredBlock<Block> rawStorageBlock = null;
            DeferredItem<BlockItem> rawStorageBlockItem = null;
            if (spec.hasRawStorageBlock()) {
                String rawBlockId = Objects.requireNonNull(spec.rawStorageBlockId());
                rawStorageBlock = registerRawStorageBlock(spec, rawBlockId);
                rawStorageBlockItem = registerBlockItem(rawBlockId, rawStorageBlock, spec);
                RAW_STORAGE_BLOCK_IDS_MUTABLE.add(rawBlockId);
                ALL_BLOCK_IDS_MUTABLE.add(rawBlockId);
            }

            Map<String, DeferredItem<MineralItem>> specItems = new LinkedHashMap<>();
            for (MineralSpec.ItemEntry entry : spec.standaloneItems()) {
                DeferredItem<MineralItem> itemHolder = registerMineralItem(spec, entry);
                specItems.put(entry.id(), itemHolder);
                STANDALONE_ITEM_IDS_MUTABLE.add(entry.id());
                ALL_ITEM_IDS_MUTABLE.add(entry.id());
            }

            HOLDERS_BY_SPEC_MUTABLE.put(spec, new MineralHolders(
                    spec,
                    vulcanizedOre,
                    abyssalOre,
                    storageBlock,
                    rawStorageBlock,
                    vulcanizedOreItem,
                    abyssalOreItem,
                    storageBlockItem,
                    rawStorageBlockItem,
                    Collections.unmodifiableMap(specItems)
            ));

            WORLDGEN_FEATURE_IDS_MUTABLE.add("v3_ore_" + spec.id());
            WORLDGEN_FEATURE_IDS_MUTABLE.add("v3_ore_" + spec.id() + "_deep");
        }
    }

    public static final Map<String, DeferredBlock<? extends Block>> BLOCKS_BY_ID =
            Collections.unmodifiableMap(BLOCK_BY_ID_MUTABLE);
    public static final Map<String, DeferredItem<? extends Item>> ITEMS_BY_ID =
            Collections.unmodifiableMap(ITEM_BY_ID_MUTABLE);
    public static final Map<MineralSpec, MineralHolders> HOLDERS_BY_SPEC =
            Collections.unmodifiableMap(HOLDERS_BY_SPEC_MUTABLE);

    public static final List<String> VULCANIZED_ORE_IDS = List.copyOf(VULCANIZED_ORE_IDS_MUTABLE);
    public static final List<String> ABYSSAL_ORE_IDS = List.copyOf(ABYSSAL_ORE_IDS_MUTABLE);
    public static final List<String> ORE_BLOCK_IDS = List.copyOf(ORE_BLOCK_IDS_MUTABLE);
    public static final List<String> STORAGE_BLOCK_IDS = List.copyOf(STORAGE_BLOCK_IDS_MUTABLE);
    public static final List<String> RAW_STORAGE_BLOCK_IDS = List.copyOf(RAW_STORAGE_BLOCK_IDS_MUTABLE);
    public static final List<String> ALL_BLOCK_IDS = List.copyOf(ALL_BLOCK_IDS_MUTABLE);
    public static final List<String> STANDALONE_ITEM_IDS = List.copyOf(STANDALONE_ITEM_IDS_MUTABLE);
    public static final List<String> ALL_ITEM_IDS = List.copyOf(ALL_ITEM_IDS_MUTABLE);
    public static final List<String> WORLDGEN_FEATURE_IDS = List.copyOf(WORLDGEN_FEATURE_IDS_MUTABLE);

    public static final List<String> BIOME_MODIFIER_IDS = List.of(
            "v3_minerals_upper_strata",
            "v3_minerals_mid_strata",
            "v3_minerals_deep_abyssal_strata"
    );

    public static final String VULCANIZED_ORE_REPLACEABLES_TAG = "v3_vulcanized_ore_replaceables";
    public static final String ABYSSAL_ORE_REPLACEABLES_TAG = "v3_abyssal_ore_replaceables";

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private ModNewMineralsV3() {}

    /** Triggers class initialization so all static DeferredRegister entries are populated. */
    public static void init() {
        // Static initializer populates BLOCKS and ITEMS deterministically.
    }

    /**
     * Attaches the V3 mineral {@link DeferredRegister}s to the mod event bus (idempotent).
     */
    public static void register(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        if (REGISTERED.compareAndSet(false, true)) {
            BLOCKS.register(modEventBus);
            ITEMS.register(modEventBus);
        }
    }

    public static @Nullable DeferredBlock<? extends Block> getBlock(String id) {
        return BLOCKS_BY_ID.get(id);
    }

    public static @Nullable DeferredItem<? extends Item> getItem(String id) {
        return ITEMS_BY_ID.get(id);
    }

    public static MineralHolders holdersOf(MineralSpec spec) {
        return Objects.requireNonNull(HOLDERS_BY_SPEC.get(spec), "Unknown mineral spec: " + spec);
    }

    private static DeferredBlock<MineralOreBlock> registerOre(
            MineralSpec spec,
            MineralSpec.HostRock hostRock
    ) {
        String blockId = hostRock == MineralSpec.HostRock.VULCANIZED
                ? spec.vulcanizedOreId()
                : spec.abyssalOreId();
        DeferredBlock<MineralOreBlock> holder = BLOCKS.registerBlock(
                blockId,
                props -> new MineralOreBlock(spec, hostRock, props),
                () -> {
                    BlockBehaviour.Properties props = BlockBehaviour.Properties.of()
                            .mapColor(spec.mapColor())
                            .strength(
                                    spec.oreHardness() + hostRock.hardnessBonus(),
                                    spec.oreResistance() + hostRock.resistanceBonus()
                            )
                            .requiresCorrectToolForDrops()
                            .sound(hostRock == MineralSpec.HostRock.ABYSSAL
                                    ? BlockSoundSets.DEEPSLATE
                                    : BlockSoundSets.BASALT);
                    if (spec.oreLight() > 0) {
                        int light = spec.oreLight();
                        props = props.lightLevel(state -> light);
                    }
                    return props;
                }
        );
        BLOCK_BY_ID_MUTABLE.put(blockId, holder);
        return holder;
    }

    private static DeferredBlock<Block> registerStorageBlock(MineralSpec spec) {
        String blockId = spec.storageBlockId();
        DeferredBlock<Block> holder = BLOCKS.registerBlock(
                blockId,
                Block::new,
                () -> {
                    BlockBehaviour.Properties props = BlockBehaviour.Properties.of()
                            .mapColor(spec.mapColor())
                            .strength(spec.blockHardness(), spec.blockResistance())
                            .requiresCorrectToolForDrops()
                            .sound(selectStorageSound(spec));
                    if (spec.blockLight() > 0) {
                        int light = spec.blockLight();
                        props = props.lightLevel(state -> light);
                    }
                    return props;
                }
        );
        BLOCK_BY_ID_MUTABLE.put(blockId, holder);
        return holder;
    }

    private static DeferredBlock<Block> registerRawStorageBlock(MineralSpec spec, String rawBlockId) {
        DeferredBlock<Block> holder = BLOCKS.registerBlock(
                rawBlockId,
                Block::new,
                () -> {
                    BlockBehaviour.Properties props = BlockBehaviour.Properties.of()
                            .mapColor(spec.mapColor())
                            .strength(spec.oreHardness() + 1.0f, spec.oreResistance() + 2.0f)
                            .requiresCorrectToolForDrops()
                            .sound(BlockSoundSets.DEEPSLATE);
                    if (spec.oreLight() > 0) {
                        int light = Math.max(1, spec.oreLight() - 1);
                        props = props.lightLevel(state -> light);
                    }
                    return props;
                }
        );
        BLOCK_BY_ID_MUTABLE.put(rawBlockId, holder);
        return holder;
    }

    private static DeferredItem<BlockItem> registerBlockItem(
            String id,
            DeferredBlock<? extends Block> block,
            MineralSpec spec
    ) {
        DeferredItem<BlockItem> itemHolder = ITEMS.registerSimpleBlockItem(
                block,
                () -> {
                    Item.Properties props = new Item.Properties().rarity(spec.rarity());
                    if (spec.fireResistant()) {
                        props = props.fireResistant();
                    }
                    return props;
                }
        );
        ITEM_BY_ID_MUTABLE.put(id, itemHolder);
        ALL_ITEM_IDS_MUTABLE.add(id);
        return itemHolder;
    }

    private static DeferredItem<MineralItem> registerMineralItem(
            MineralSpec spec,
            MineralSpec.ItemEntry entry
    ) {
        DeferredItem<MineralItem> holder = ITEMS.registerItem(
                entry.id(),
                props -> {
                    Item.Properties configured = props.rarity(spec.rarity());
                    if (spec.fireResistant()) {
                        configured = configured.fireResistant();
                    }
                    return new MineralItem(spec, entry.form(), configured);
                }
        );
        ITEM_BY_ID_MUTABLE.put(entry.id(), holder);
        return holder;
    }

    private static net.minecraft.resources.ResourceKey<net.minecraft.world.level.block.sounds.BlockSoundSet> selectStorageSound(
            MineralSpec spec
    ) {
        return switch (spec) {
            case CARBON_SHALE -> BlockSoundSets.STONE;
            case CINNABAR_RESIN, PHOSPHOR_LATEXITE, OBSIDIAN_QUARTZ, SILICONE_BERYL, PRISMATIC_AMBER ->
                    BlockSoundSets.AMETHYST_BLOCK;
            case AETHER_ELASTOMER, ABYSSAL_LATEXITE, FERRO_POLYMER -> BlockSoundSets.NETHERITE_BLOCK;
            case VULCANITE, ELASTIUM, CHROME_FERRITE -> BlockSoundSets.METAL;
        };
    }

    /** Complete holder bundle for one mineral species. */
    public record MineralHolders(
            MineralSpec spec,
            DeferredBlock<MineralOreBlock> vulcanizedOre,
            DeferredBlock<MineralOreBlock> abyssalOre,
            DeferredBlock<Block> storageBlock,
            @Nullable DeferredBlock<Block> rawStorageBlock,
            DeferredItem<BlockItem> vulcanizedOreItem,
            DeferredItem<BlockItem> abyssalOreItem,
            DeferredItem<BlockItem> storageBlockItem,
            @Nullable DeferredItem<BlockItem> rawStorageBlockItem,
            Map<String, DeferredItem<MineralItem>> standaloneItems
    ) {
    }
}
