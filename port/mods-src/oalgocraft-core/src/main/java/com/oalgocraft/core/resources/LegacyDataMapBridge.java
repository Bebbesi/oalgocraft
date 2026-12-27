package com.oalgocraft.core.resources;

import com.google.gson.Gson;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.serialization.DataResult;
import com.mojang.serialization.JsonOps;
import com.oalgocraft.core.OalgoCraft;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.component.TypedDataComponent;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.RegistryOps;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.packs.PackLocationInfo;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.metadata.MetadataSectionType;
import net.minecraft.server.packs.repository.PackSource;
import net.minecraft.server.packs.resources.IoSupplier;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.component.Compostable;
import net.minecraft.world.item.component.CookingFuel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.storage.loot.providers.number.floats.ContextFloatProviders;
import net.minecraft.world.level.storage.loot.providers.number.floats.ResolvableFloat;
import net.minecraft.world.level.storage.loot.providers.number.ints.ContextIntProvider;
import net.minecraft.world.level.storage.loot.providers.number.ints.ContextIntProviders;
import net.minecraft.world.level.storage.loot.providers.number.ints.ResolvableInt;
import net.neoforged.fml.ModList;
import net.neoforged.fml.jarcontents.JarContents;
import net.neoforged.neoforge.event.ModifyDefaultComponentsEvent;
import net.neoforged.neoforge.event.TagsUpdatedEvent;
import net.neoforged.neoforge.registries.datamaps.builtin.Transformable;
import net.neoforged.neoforgespi.language.IModFileInfo;
import net.neoforged.neoforgespi.locating.IModFile;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Predicate;

/**
 * Bridges legacy NeoForge 1.21.1/26.2 data maps removed in NeoForge 26.4 without editing mod jars:
 * <ul>
 *   <li>{@code data/neoforge/data_maps/item/compostables.json} -&gt; {@link DataComponents#COMPOSTABLE}
 *       (plus {@code neoforge:villager_compostables} for {@code can_villager_compost: true})</li>
 *   <li>{@code data/neoforge/data_maps/item/furnace_fuels.json} -&gt; {@link DataComponents#COOKING_FUEL}</li>
 *   <li>{@code data/neoforge/data_maps/block/strippables.json} -&gt; {@code neoforge:transformables}
 *       (encoded via {@link Transformable#stripping(Block, Block)} and {@link Transformable#CODEC})</li>
 * </ul>
 *
 * <p>Direct item entries are applied on {@link ModifyDefaultComponentsEvent} at {@code LOWEST} priority
 * only when the item does not already define the component (so native MC 26.4 definitions always win).
 * Tag entries ({@code #namespace:path}) and tag removals (e.g. {@code #minecraft:non_flammable_wood})
 * are resolved on {@link TagsUpdatedEvent}. The three legacy JSON paths are read and then hidden from
 * {@code DataMapLoader} inside {@link MultiPackResourceManagerMixin} so zero missing-data-map warnings
 * are emitted, while a lowest-precedence (index 0) virtual pack serves the bridged
 * {@code transformables.json} and {@code villager_compostables.json}.
 */
public final class LegacyDataMapBridge {
    public static final String PACK_ID = "oalgocraft:legacy_datamap_bridge";
    static final String NEOFORGE_NS = "neoforge";

    static final String PATH_COMPOSTABLES = "data_maps/item/compostables.json";
    static final String PATH_FURNACE_FUELS = "data_maps/item/furnace_fuels.json";
    static final String PATH_STRIPPABLES = "data_maps/block/strippables.json";

    static final Identifier ID_COMPOSTABLES = Identifier.fromNamespaceAndPath(NEOFORGE_NS, PATH_COMPOSTABLES);
    static final Identifier ID_FURNACE_FUELS = Identifier.fromNamespaceAndPath(NEOFORGE_NS, PATH_FURNACE_FUELS);
    static final Identifier ID_STRIPPABLES = Identifier.fromNamespaceAndPath(NEOFORGE_NS, PATH_STRIPPABLES);

    static final Identifier ID_TRANSFORMABLES =
            Identifier.fromNamespaceAndPath(NEOFORGE_NS, "data_maps/block/transformables.json");
    static final Identifier ID_VILLAGER_COMPOSTABLES =
            Identifier.fromNamespaceAndPath(NEOFORGE_NS, "data_maps/item/villager_compostables.json");

    private static final String MOD_FILE_COMPOSTABLES = "data/neoforge/" + PATH_COMPOSTABLES;
    private static final String MOD_FILE_FURNACE_FUELS = "data/neoforge/" + PATH_FURNACE_FUELS;
    private static final String MOD_FILE_STRIPPABLES = "data/neoforge/" + PATH_STRIPPABLES;

    private static final Gson GSON = new Gson();
    private static final PackLocationInfo PACK_LOCATION = new PackLocationInfo(
            PACK_ID,
            Component.literal("OalgoCraft Legacy DataMap Bridge"),
            PackSource.BUILT_IN,
            Optional.empty()
    );

    private static volatile ParsedEntries cachedModEntries;
    private static final Object TAGS_UPDATE_LOCK = new Object();
    private static final Set<Identifier> BRIDGED_DIRECT_FUELS = ConcurrentHashMap.newKeySet();
    private static final Set<Identifier> BRIDGED_DIRECT_COMPOSTABLES = ConcurrentHashMap.newKeySet();

    private LegacyDataMapBridge() {
    }

    public static boolean isLegacyDataMapPath(String namespace, String path) {
        if (!NEOFORGE_NS.equals(namespace) || path == null) {
            return false;
        }
        return PATH_COMPOSTABLES.equals(path)
                || PATH_FURNACE_FUELS.equals(path)
                || PATH_STRIPPABLES.equals(path);
    }

    static boolean mayContainLegacyDataMapPath(String namespace, String searchPath) {
        if (!NEOFORGE_NS.equals(namespace) || searchPath == null) {
            return false;
        }
        return searchPath.isEmpty()
                || "data_maps".equals(searchPath)
                || searchPath.startsWith("data_maps/item")
                || searchPath.startsWith("data_maps/block");
    }

    public static void onModifyDefaultComponents(ModifyDefaultComponentsEvent event) {
        ParsedEntries entries = getOrLoadModEntries();
        int compostables = 0;
        for (Map.Entry<Identifier, Float> e : entries.directCompostables.entrySet()) {
            Identifier id = e.getKey();
            if (entries.removedCompostableItems.contains(id)) {
                continue;
            }
            Optional<Item> itemOpt = BuiltInRegistries.ITEM.getOptional(id);
            if (itemOpt.isEmpty()) {
                continue;
            }
            Compostable compostable = toCompostable(e.getValue());
            event.modify(itemOpt.get(), (builder, registries, item) -> {
                if (builder.get(DataComponents.COMPOSTABLE) == null) {
                    builder.set(DataComponents.COMPOSTABLE, compostable);
                    BRIDGED_DIRECT_COMPOSTABLES.add(id);
                }
            });
            compostables++;
        }

        int fuels = 0;
        for (Map.Entry<Identifier, Integer> e : entries.directFuels.entrySet()) {
            Identifier id = e.getKey();
            if (entries.removedFuelItems.contains(id)) {
                continue;
            }
            Optional<Item> itemOpt = BuiltInRegistries.ITEM.getOptional(id);
            if (itemOpt.isEmpty()) {
                continue;
            }
            CookingFuel fuel = toCookingFuel(e.getValue());
            event.modify(itemOpt.get(), (builder, registries, item) -> {
                if (builder.get(DataComponents.COOKING_FUEL) == null) {
                    builder.set(DataComponents.COOKING_FUEL, fuel);
                    BRIDGED_DIRECT_FUELS.add(id);
                }
            });
            fuels++;
        }

        if (compostables > 0 || fuels > 0) {
            OalgoCraft.LOG.info(
                    "[oalgocraft] Queued legacy default components: {} compostables ({} files), {} furnace fuels ({} files)",
                    compostables,
                    entries.compostableFiles,
                    fuels,
                    entries.fuelFiles
            );
        }
    }

    public static void onTagsUpdated(TagsUpdatedEvent event) {
        ParsedEntries entries = getOrLoadModEntries();
        if (entries.tagCompostables.isEmpty()
                && entries.tagFuels.isEmpty()
                && entries.removedCompostableTags.isEmpty()
                && entries.removedFuelTags.isEmpty()) {
            return;
        }

        int removedComp;
        int removedFuel;
        int addedComp = 0;
        int addedFuel = 0;
        synchronized (TAGS_UPDATE_LOCK) {
            Set<Item> removedCompItems = resolveTagItems(entries.removedCompostableTags);
            Set<Item> removedFuelItems = resolveTagItems(entries.removedFuelTags);

            removedComp = stripBridgedComponents(removedCompItems, BRIDGED_DIRECT_COMPOSTABLES, DataComponents.COMPOSTABLE);
            removedFuel = stripBridgedComponents(removedFuelItems, BRIDGED_DIRECT_FUELS, DataComponents.COOKING_FUEL);

            for (Map.Entry<Identifier, Float> e : entries.tagCompostables.entrySet()) {
                TagKey<Item> tagKey = TagKey.create(Registries.ITEM, e.getKey());
                Compostable compostable = toCompostable(e.getValue());
                for (Holder<Item> holder : BuiltInRegistries.ITEM.getTagOrEmpty(tagKey)) {
                    if (holder instanceof Holder.Reference<Item> ref && ref.areComponentsBound()) {
                        Item item = ref.value();
                        Identifier itemId = ref.key().identifier();
                        if (removedCompItems.contains(item)
                                || entries.removedCompostableItems.contains(itemId)
                                || ref.components().get(DataComponents.COMPOSTABLE) != null) {
                            continue;
                        }
                        DataComponentMap updated = DataComponentMap.builder()
                                .addAll(ref.components())
                                .set(DataComponents.COMPOSTABLE, compostable)
                                .build();
                        ref.bindComponents(updated);
                        BRIDGED_DIRECT_COMPOSTABLES.add(itemId);
                        addedComp++;
                    }
                }
            }

            for (Map.Entry<Identifier, Integer> e : entries.tagFuels.entrySet()) {
                TagKey<Item> tagKey = TagKey.create(Registries.ITEM, e.getKey());
                CookingFuel fuel = toCookingFuel(e.getValue());
                for (Holder<Item> holder : BuiltInRegistries.ITEM.getTagOrEmpty(tagKey)) {
                    if (holder instanceof Holder.Reference<Item> ref && ref.areComponentsBound()) {
                        Item item = ref.value();
                        Identifier itemId = ref.key().identifier();
                        if (removedFuelItems.contains(item)
                                || entries.removedFuelItems.contains(itemId)
                                || ref.components().get(DataComponents.COOKING_FUEL) != null) {
                            continue;
                        }
                        DataComponentMap updated = DataComponentMap.builder()
                                .addAll(ref.components())
                                .set(DataComponents.COOKING_FUEL, fuel)
                                .build();
                        ref.bindComponents(updated);
                        BRIDGED_DIRECT_FUELS.add(itemId);
                        addedFuel++;
                    }
                }
            }
        }

        if (addedComp > 0 || addedFuel > 0 || removedComp > 0 || removedFuel > 0) {
            OalgoCraft.LOG.info(
                    "[oalgocraft] Applied legacy tag data maps: +{} compostables (-{}), +{} furnace fuels (-{})",
                    addedComp,
                    removedComp,
                    addedFuel,
                    removedFuel
            );
        }
    }

    private static Set<Item> resolveTagItems(Set<Identifier> tagIds) {
        if (tagIds.isEmpty()) {
            return Set.of();
        }
        Set<Item> items = Collections.newSetFromMap(new IdentityHashMap<>());
        for (Identifier tagId : tagIds) {
            for (Holder<Item> holder : BuiltInRegistries.ITEM.getTagOrEmpty(TagKey.create(Registries.ITEM, tagId))) {
                items.add(holder.value());
            }
        }
        return items;
    }

    private static int stripBridgedComponents(
            Set<Item> excludedItems,
            Set<Identifier> bridgedIds,
            net.minecraft.core.component.DataComponentType<?> type
    ) {
        if (excludedItems.isEmpty() || bridgedIds.isEmpty()) {
            return 0;
        }
        int removed = 0;
        for (Item item : excludedItems) {
            Identifier id = BuiltInRegistries.ITEM.getKey(item);
            if (!bridgedIds.contains(id)) {
                continue;
            }
            Optional<Holder.Reference<Item>> refOpt = BuiltInRegistries.ITEM.get(id);
            if (refOpt.isEmpty() || !refOpt.get().areComponentsBound()) {
                continue;
            }
            Holder.Reference<Item> ref = refOpt.get();
            if (ref.components().get(type) == null) {
                continue;
            }
            DataComponentMap.Builder builder = DataComponentMap.builder();
            for (TypedDataComponent<?> entry : ref.components()) {
                if (entry.type() != type) {
                    copyTypedComponent(builder, entry);
                }
            }
            ref.bindComponents(builder.build());
            removed++;
        }
        return removed;
    }

    private static <T> void copyTypedComponent(DataComponentMap.Builder builder, TypedDataComponent<T> entry) {
        builder.set(entry.type(), entry.value());
    }

    /**
     * Reads legacy {@code strippables.json} and {@code compostables.json} ({@code can_villager_compost})
     * from active {@link PackType#SERVER_DATA} packs, wraps any pack containing one of the three legacy
     * data map files so {@code DataMapLoader} never sees them, and prepends a lowest-precedence (index 0)
     * virtual pack emitting {@code neoforge:transformables} and {@code neoforge:villager_compostables}.
     */
    public static List<PackResources> prepareServerDataPacks(List<PackResources> packs) {
        return prepareServerDataPacks(packs, LegacyDataMapBridge::isModLoadedSafe);
    }

    static List<PackResources> prepareServerDataPacks(List<PackResources> packs, Predicate<String> isModLoaded) {
        if (packs == null || packs.isEmpty()) {
            return packs;
        }
        boolean alreadyHasBridgePack = false;
        boolean anyWrapped = false;
        ParsedEntries packEntries = new ParsedEntries();
        List<PackResources> updated = new ArrayList<>(packs.size() + 1);

        for (PackResources pack : packs) {
            if (pack == null) {
                updated.add(null);
                continue;
            }
            if (pack instanceof LegacyDataMapBridgePack) {
                alreadyHasBridgePack = true;
                updated.add(pack);
                continue;
            }
            Set<String> namespaces = pack.getNamespaces(PackType.SERVER_DATA);
            if (namespaces == null || !namespaces.contains(NEOFORGE_NS)) {
                updated.add(pack);
                continue;
            }
            IoSupplier<InputStream> compSup = pack.getResource(PackType.SERVER_DATA, ID_COMPOSTABLES);
            IoSupplier<InputStream> fuelSup = pack.getResource(PackType.SERVER_DATA, ID_FURNACE_FUELS);
            IoSupplier<InputStream> stripSup = pack.getResource(PackType.SERVER_DATA, ID_STRIPPABLES);
            if (compSup == null && fuelSup == null && stripSup == null) {
                updated.add(pack);
                continue;
            }
            if (compSup != null) {
                readSupplier(compSup, pack.packId() + ":" + PATH_COMPOSTABLES)
                        .ifPresent(txt -> packEntries.parseCompostables(txt, isModLoaded));
            }
            if (fuelSup != null) {
                packEntries.fuelFiles++;
            }
            if (stripSup != null) {
                readSupplier(stripSup, pack.packId() + ":" + PATH_STRIPPABLES)
                        .ifPresent(txt -> packEntries.parseStrippables(txt, isModLoaded));
            }
            updated.add(OalgoWorldgenPackFilter.hideLegacyDataMaps(pack));
            anyWrapped = true;
        }

        LegacyDataMapBridgePack virtualPack = null;
        if (!alreadyHasBridgePack
                && (!packEntries.strippables.isEmpty() || !packEntries.villagerCompostables.isEmpty())) {
            virtualPack = buildVirtualDataPack(packEntries);
        }

        if (!anyWrapped && virtualPack == null) {
            return packs;
        }
        if (virtualPack != null) {
            updated.add(0, virtualPack);
            OalgoCraft.LOG.info(
                    "[oalgocraft] Bridged {} strippables and {} villager compostables via virtual server data pack",
                    virtualPack.strippableCount,
                    virtualPack.villagerCompostableCount
            );
        }
        return updated;
    }

    private static LegacyDataMapBridgePack buildVirtualDataPack(ParsedEntries entries) {
        Map<Identifier, byte[]> files = new LinkedHashMap<>();
        int strippableCount = 0;
        int villagerCount = 0;
        if (!entries.strippables.isEmpty()) {
            HolderLookup.Provider lookup = RegistryAccess.fromRegistryOfRegistries(BuiltInRegistries.REGISTRY);
            EncodedData encoded = encodeTransformablesJson(entries.strippables, lookup);
            if (encoded != null) {
                files.put(ID_TRANSFORMABLES, encoded.bytes);
                strippableCount = encoded.count;
            }
        }
        if (!entries.villagerCompostables.isEmpty()) {
            EncodedData encoded = encodeVillagerCompostablesJson(entries.villagerCompostables);
            if (encoded != null) {
                files.put(ID_VILLAGER_COMPOSTABLES, encoded.bytes);
                villagerCount = encoded.count;
            }
        }
        return files.isEmpty()
                ? null
                : new LegacyDataMapBridgePack(Collections.unmodifiableMap(files), strippableCount, villagerCount);
    }

    record EncodedData(byte[] bytes, int count) {
    }

    static EncodedData encodeTransformablesJson(
            Map<Identifier, Identifier> strippables,
            HolderLookup.Provider lookup
    ) {
        RegistryOps<JsonElement> ops = RegistryOps.create(JsonOps.INSTANCE, lookup);
        JsonObject values = new JsonObject();
        int count = 0;
        for (Map.Entry<Identifier, Identifier> entry : strippables.entrySet()) {
            Optional<Block> srcOpt = BuiltInRegistries.BLOCK.getOptional(entry.getKey());
            Optional<Block> dstOpt = BuiltInRegistries.BLOCK.getOptional(entry.getValue());
            if (srcOpt.isEmpty() || dstOpt.isEmpty()) {
                continue;
            }
            Transformable transformable = Transformable.stripping(srcOpt.get(), dstOpt.get());
            DataResult<JsonElement> encoded = Transformable.CODEC.encodeStart(ops, transformable);
            Optional<JsonElement> jsonOpt = encoded.result();
            if (jsonOpt.isPresent()) {
                values.add(entry.getKey().toString(), jsonOpt.get());
                count++;
            } else {
                OalgoCraft.LOG.debug(
                        "[oalgocraft] Skipping legacy strippable {} -> {}: {}",
                        entry.getKey(),
                        entry.getValue(),
                        encoded.error().map(DataResult.Error::message).orElse("encode failed")
                );
            }
        }
        if (count == 0) {
            return null;
        }
        JsonObject root = new JsonObject();
        root.add("values", values);
        return new EncodedData(GSON.toJson(root).getBytes(StandardCharsets.UTF_8), count);
    }

    static EncodedData encodeVillagerCompostablesJson(Set<Identifier> villagerCompostables) {
        JsonObject values = new JsonObject();
        int count = 0;
        for (Identifier id : villagerCompostables) {
            if (!BuiltInRegistries.ITEM.containsKey(id)) {
                continue;
            }
            JsonObject entry = new JsonObject();
            entry.addProperty("can_villager_compost", true);
            values.add(id.toString(), entry);
            count++;
        }
        if (count == 0) {
            return null;
        }
        JsonObject root = new JsonObject();
        root.add("values", values);
        return new EncodedData(GSON.toJson(root).getBytes(StandardCharsets.UTF_8), count);
    }

    static Compostable toCompostable(float chance) {
        ResourceKey<ContextIntProvider> key;
        if (chance <= 0.40f) {
            key = ContextIntProviders.COMPOSTABLE_LOW;
        } else if (chance <= 0.575f) {
            key = ContextIntProviders.COMPOSTABLE_LOW_MEDIUM;
        } else if (chance <= 0.75f) {
            key = ContextIntProviders.COMPOSTABLE_MEDIUM;
        } else if (chance < 0.925f) {
            key = ContextIntProviders.COMPOSTABLE_MEDIUM_HIGH;
        } else {
            key = ContextIntProviders.COMPOSTABLE_ALWAYS_ADD_ONE;
        }
        return new Compostable(key);
    }

    static CookingFuel toCookingFuel(int burnTime) {
        ResourceKey<ContextIntProvider> vanillaKey = switch (burnTime) {
            case 50 -> ContextIntProviders.COOKING_TIME_BAMBOO;
            case 67 -> ContextIntProviders.COOKING_TIME_WOOL_CARPETS;
            case 100 -> ContextIntProviders.COOKING_TIME_WOOD_ITEMS_EXTRA_SMALL;
            case 150 -> ContextIntProviders.COOKING_TIME_WOOD_SLABS;
            case 200 -> ContextIntProviders.COOKING_TIME_WOOD_ITEMS_LARGE;
            case 300 -> ContextIntProviders.COOKING_TIME_WOOD_BLOCKS;
            case 800 -> ContextIntProviders.COOKING_TIME_HANGING_SIGNS;
            case 1200 -> ContextIntProviders.COOKING_TIME_BOATS;
            case 1600 -> ContextIntProviders.COOKING_TIME_COAL;
            case 2400 -> ContextIntProviders.COOKING_TIME_BLAZE_ROD;
            case 4001 -> ContextIntProviders.COOKING_TIME_DRIED_KELP_BLOCK;
            case 16000 -> ContextIntProviders.COOKING_TIME_COAL_BLOCK;
            case 20000 -> ContextIntProviders.COOKING_TIME_LAVA_BUCKET;
            default -> null;
        };
        if (vanillaKey != null) {
            return new CookingFuel(vanillaKey, ContextFloatProviders.COOKING_DEFAULT_SPEED_MULTIPLIER);
        }
        return new CookingFuel(
                new ResolvableInt.Constant(burnTime),
                ResolvableFloat.fromKey(ContextFloatProviders.COOKING_DEFAULT_SPEED_MULTIPLIER)
        );
    }

    private static ParsedEntries getOrLoadModEntries() {
        ParsedEntries existing = cachedModEntries;
        if (existing != null) {
            return existing;
        }
        synchronized (LegacyDataMapBridge.class) {
            if (cachedModEntries != null) {
                return cachedModEntries;
            }
            ParsedEntries loaded = new ParsedEntries();
            try {
                ModList modList = ModList.get();
                if (modList != null) {
                    Set<IModFile> seenFiles = Collections.newSetFromMap(new IdentityHashMap<>());
                    for (IModFileInfo info : modList.getModFiles()) {
                        IModFile file = info.getFile();
                        if (file == null || !seenFiles.add(file)) {
                            continue;
                        }
                        JarContents contents = file.getContents();
                        if (contents == null) {
                            continue;
                        }
                        readModFile(contents, MOD_FILE_COMPOSTABLES, file.getFileName())
                                .ifPresent(txt -> loaded.parseCompostables(txt, LegacyDataMapBridge::isModLoadedSafe));
                        readModFile(contents, MOD_FILE_FURNACE_FUELS, file.getFileName())
                                .ifPresent(txt -> loaded.parseFurnaceFuels(txt, LegacyDataMapBridge::isModLoadedSafe));
                        readModFile(contents, MOD_FILE_STRIPPABLES, file.getFileName())
                                .ifPresent(txt -> loaded.parseStrippables(txt, LegacyDataMapBridge::isModLoadedSafe));
                    }
                }
            } catch (Throwable t) {
                OalgoCraft.LOG.warn("[oalgocraft] Failed scanning mod files for legacy data maps: {}", t.toString());
            }
            cachedModEntries = loaded;
            return loaded;
        }
    }

    private static Optional<String> readModFile(JarContents contents, String path, String source) {
        if (!contents.containsFile(path)) {
            return Optional.empty();
        }
        try (InputStream in = contents.openFile(path)) {
            if (in == null) {
                return Optional.empty();
            }
            return Optional.of(new String(in.readAllBytes(), StandardCharsets.UTF_8));
        } catch (IOException | RuntimeException e) {
            OalgoCraft.LOG.debug("[oalgocraft] Could not read {}:{} ({})", source, path, e.toString());
            return Optional.empty();
        }
    }

    private static Optional<String> readSupplier(IoSupplier<InputStream> supplier, String source) {
        try (InputStream in = supplier.get()) {
            if (in == null) {
                return Optional.empty();
            }
            return Optional.of(new String(in.readAllBytes(), StandardCharsets.UTF_8));
        } catch (IOException | RuntimeException e) {
            OalgoCraft.LOG.debug("[oalgocraft] Could not read {} ({})", source, e.toString());
            return Optional.empty();
        }
    }

    private static boolean isModLoadedSafe(String modId) {
        try {
            ModList list = ModList.get();
            return list != null && list.isLoaded(modId);
        } catch (Throwable ignored) {
            return false;
        }
    }

    static final class ParsedEntries {
        final Map<Identifier, Float> directCompostables = new LinkedHashMap<>();
        final Map<Identifier, Float> tagCompostables = new LinkedHashMap<>();
        final Set<Identifier> villagerCompostables = new LinkedHashSet<>();
        final Set<Identifier> removedCompostableItems = new HashSet<>();
        final Set<Identifier> removedCompostableTags = new HashSet<>();

        final Map<Identifier, Integer> directFuels = new LinkedHashMap<>();
        final Map<Identifier, Integer> tagFuels = new LinkedHashMap<>();
        final Set<Identifier> removedFuelItems = new HashSet<>();
        final Set<Identifier> removedFuelTags = new HashSet<>();

        final Map<Identifier, Identifier> strippables = new LinkedHashMap<>();

        int compostableFiles;
        int fuelFiles;
        int strippableFiles;

        void parseCompostables(String rawJson, Predicate<String> isModLoaded) {
            JsonObject root = parseRoot(rawJson, isModLoaded);
            if (root == null) {
                return;
            }
            compostableFiles++;
            if (isReplace(root)) {
                directCompostables.clear();
                tagCompostables.clear();
                villagerCompostables.clear();
                removedCompostableItems.clear();
                removedCompostableTags.clear();
            }
            Set<Identifier> localRemovedItems = new HashSet<>();
            Set<Identifier> localRemovedTags = new HashSet<>();
            parseRemovals(root, localRemovedItems, localRemovedTags, isModLoaded);
            for (Identifier rem : localRemovedItems) {
                directCompostables.remove(rem);
                villagerCompostables.remove(rem);
                removedCompostableItems.add(rem);
            }
            for (Identifier remTag : localRemovedTags) {
                tagCompostables.remove(remTag);
                removedCompostableTags.add(remTag);
            }
            JsonObject values = getObject(root, "values");
            if (values == null) {
                return;
            }
            for (Map.Entry<String, JsonElement> entry : values.entrySet()) {
                JsonElement val = unwrapConditional(entry.getValue(), isModLoaded);
                if (val == null) {
                    continue;
                }
                float chance = Float.NaN;
                boolean canVillager = false;
                if (val.isJsonPrimitive() && val.getAsJsonPrimitive().isNumber()) {
                    chance = val.getAsFloat();
                } else if (val.isJsonObject()) {
                    JsonObject obj = val.getAsJsonObject();
                    JsonElement chanceEl = obj.get("chance");
                    if (chanceEl != null && chanceEl.isJsonPrimitive() && chanceEl.getAsJsonPrimitive().isNumber()) {
                        chance = chanceEl.getAsFloat();
                    }
                    JsonElement villagerEl = obj.get("can_villager_compost");
                    if (villagerEl != null && villagerEl.isJsonPrimitive() && villagerEl.getAsJsonPrimitive().isBoolean()) {
                        canVillager = villagerEl.getAsBoolean();
                    }
                }
                if (!Float.isFinite(chance) || chance <= 0.0f) {
                    continue;
                }
                String key = entry.getKey();
                boolean isTag = key.startsWith("#");
                Identifier id = Identifier.tryParse(isTag ? key.substring(1) : key);
                if (id == null) {
                    continue;
                }
                if (isTag) {
                    removedCompostableTags.remove(id);
                    tagCompostables.put(id, chance);
                } else {
                    removedCompostableItems.remove(id);
                    directCompostables.put(id, chance);
                    if (canVillager) {
                        villagerCompostables.add(id);
                    }
                }
            }
        }

        void parseFurnaceFuels(String rawJson, Predicate<String> isModLoaded) {
            JsonObject root = parseRoot(rawJson, isModLoaded);
            if (root == null) {
                return;
            }
            fuelFiles++;
            if (isReplace(root)) {
                directFuels.clear();
                tagFuels.clear();
                removedFuelItems.clear();
                removedFuelTags.clear();
            }
            Set<Identifier> localRemovedItems = new HashSet<>();
            Set<Identifier> localRemovedTags = new HashSet<>();
            parseRemovals(root, localRemovedItems, localRemovedTags, isModLoaded);
            for (Identifier rem : localRemovedItems) {
                directFuels.remove(rem);
                removedFuelItems.add(rem);
            }
            for (Identifier remTag : localRemovedTags) {
                tagFuels.remove(remTag);
                removedFuelTags.add(remTag);
            }
            JsonObject values = getObject(root, "values");
            if (values == null) {
                return;
            }
            for (Map.Entry<String, JsonElement> entry : values.entrySet()) {
                JsonElement val = unwrapConditional(entry.getValue(), isModLoaded);
                if (val == null) {
                    continue;
                }
                int burnTime = 0;
                if (val.isJsonPrimitive() && val.getAsJsonPrimitive().isNumber()) {
                    burnTime = val.getAsInt();
                } else if (val.isJsonObject()) {
                    JsonElement btEl = val.getAsJsonObject().get("burn_time");
                    if (btEl != null && btEl.isJsonPrimitive() && btEl.getAsJsonPrimitive().isNumber()) {
                        burnTime = btEl.getAsInt();
                    }
                }
                if (burnTime <= 0) {
                    continue;
                }
                String key = entry.getKey();
                boolean isTag = key.startsWith("#");
                Identifier id = Identifier.tryParse(isTag ? key.substring(1) : key);
                if (id == null) {
                    continue;
                }
                if (isTag) {
                    removedFuelTags.remove(id);
                    tagFuels.put(id, burnTime);
                } else {
                    removedFuelItems.remove(id);
                    directFuels.put(id, burnTime);
                }
            }
        }

        void parseStrippables(String rawJson, Predicate<String> isModLoaded) {
            JsonObject root = parseRoot(rawJson, isModLoaded);
            if (root == null) {
                return;
            }
            strippableFiles++;
            if (isReplace(root)) {
                strippables.clear();
            }
            Set<Identifier> removedBlocks = new HashSet<>();
            parseRemovals(root, removedBlocks, new HashSet<>(), isModLoaded);
            removedBlocks.forEach(strippables::remove);
            JsonObject values = getObject(root, "values");
            if (values == null) {
                return;
            }
            for (Map.Entry<String, JsonElement> entry : values.entrySet()) {
                String key = entry.getKey();
                if (key.startsWith("#")) {
                    continue;
                }
                Identifier srcId = Identifier.tryParse(key);
                if (srcId == null) {
                    continue;
                }
                JsonElement val = unwrapConditional(entry.getValue(), isModLoaded);
                if (val == null) {
                    continue;
                }
                String dstStr = null;
                if (val.isJsonPrimitive() && val.getAsJsonPrimitive().isString()) {
                    dstStr = val.getAsString();
                } else if (val.isJsonObject()) {
                    JsonElement sb = val.getAsJsonObject().get("stripped_block");
                    if (sb != null && sb.isJsonPrimitive() && sb.getAsJsonPrimitive().isString()) {
                        dstStr = sb.getAsString();
                    }
                }
                if (dstStr == null) {
                    continue;
                }
                Identifier dstId = Identifier.tryParse(dstStr);
                if (dstId != null) {
                    strippables.put(srcId, dstId);
                }
            }
        }

        private static JsonObject parseRoot(String rawJson, Predicate<String> isModLoaded) {
            if (rawJson == null || rawJson.isBlank()) {
                return null;
            }
            String text = rawJson.charAt(0) == '\uFEFF' ? rawJson.substring(1) : rawJson;
            try {
                JsonElement el = JsonParser.parseString(text);
                if (!el.isJsonObject()) {
                    return null;
                }
                JsonObject root = el.getAsJsonObject();
                if (!conditionsPass(root.get("neoforge:conditions"), isModLoaded)) {
                    return null;
                }
                return root;
            } catch (RuntimeException ignored) {
                return null;
            }
        }

        private static boolean isReplace(JsonObject root) {
            JsonElement el = root.get("replace");
            return el != null && el.isJsonPrimitive() && el.getAsJsonPrimitive().isBoolean() && el.getAsBoolean();
        }

        private static JsonObject getObject(JsonObject root, String key) {
            JsonElement el = root.get(key);
            return el != null && el.isJsonObject() ? el.getAsJsonObject() : null;
        }

        private static JsonElement unwrapConditional(JsonElement element, Predicate<String> isModLoaded) {
            if (element == null || element.isJsonNull()) {
                return null;
            }
            if (element.isJsonObject()) {
                JsonObject obj = element.getAsJsonObject();
                if (obj.has("neoforge:conditions")) {
                    if (!conditionsPass(obj.get("neoforge:conditions"), isModLoaded)) {
                        return null;
                    }
                    return obj.has("value") ? obj.get("value") : obj;
                }
            }
            return element;
        }

        private static void parseRemovals(
                JsonObject root,
                Set<Identifier> items,
                Set<Identifier> tags,
                Predicate<String> isModLoaded) {
            JsonElement remEl = root.get("remove");
            if (remEl == null || !remEl.isJsonArray()) {
                return;
            }
            JsonArray arr = remEl.getAsJsonArray();
            for (JsonElement el : arr) {
                JsonElement unwrapped = unwrapConditional(el, isModLoaded);
                if (unwrapped == null) {
                    continue;
                }
                String raw = null;
                if (unwrapped.isJsonPrimitive() && unwrapped.getAsJsonPrimitive().isString()) {
                    raw = unwrapped.getAsString();
                } else if (unwrapped.isJsonObject()) {
                    JsonObject obj = unwrapped.getAsJsonObject();
                    JsonElement idEl = obj.has("id") ? obj.get("id") : obj.get("value");
                    if (idEl != null && idEl.isJsonPrimitive() && idEl.getAsJsonPrimitive().isString()) {
                        raw = idEl.getAsString();
                    }
                }
                if (raw == null || raw.isEmpty()) {
                    continue;
                }
                boolean isTag = raw.startsWith("#");
                Identifier id = Identifier.tryParse(isTag ? raw.substring(1) : raw);
                if (id != null) {
                    (isTag ? tags : items).add(id);
                }
            }
        }

        static boolean conditionsPass(JsonElement conditionsEl, Predicate<String> isModLoaded) {
            if (conditionsEl == null || conditionsEl.isJsonNull()) {
                return true;
            }
            if (!conditionsEl.isJsonArray()) {
                return evalCondition(conditionsEl, isModLoaded);
            }
            for (JsonElement el : conditionsEl.getAsJsonArray()) {
                if (!evalCondition(el, isModLoaded)) {
                    return false;
                }
            }
            return true;
        }

        private static boolean evalCondition(JsonElement el, Predicate<String> isModLoaded) {
            if (el == null || !el.isJsonObject()) {
                return false;
            }
            JsonObject obj = el.getAsJsonObject();
            JsonElement typeEl = obj.get("type");
            if (typeEl == null || !typeEl.isJsonPrimitive() || !typeEl.getAsJsonPrimitive().isString()) {
                return false;
            }
            String type = typeEl.getAsString();
            return switch (type) {
                case "neoforge:mod_loaded" -> {
                    JsonElement modId = obj.get("modid");
                    yield modId != null && modId.isJsonPrimitive()
                            && modId.getAsJsonPrimitive().isString()
                            && isModLoaded.test(modId.getAsString());
                }
                case "neoforge:not" -> !evalCondition(obj.get("value"), isModLoaded);
                case "neoforge:and" -> conditionsPass(obj.get("values"), isModLoaded);
                case "neoforge:or" -> {
                    JsonElement vals = obj.get("values");
                    if (vals == null || !vals.isJsonArray()) {
                        yield false;
                    }
                    for (JsonElement child : vals.getAsJsonArray()) {
                        if (evalCondition(child, isModLoaded)) {
                            yield true;
                        }
                    }
                    yield false;
                }
                case "neoforge:true" -> true;
                case "neoforge:false" -> false;
                default -> false;
            };
        }
    }

    static final class LegacyDataMapBridgePack implements PackResources {
        private final Map<Identifier, byte[]> files;
        final int strippableCount;
        final int villagerCompostableCount;

        LegacyDataMapBridgePack(Map<Identifier, byte[]> files, int strippableCount, int villagerCompostableCount) {
            this.files = files;
            this.strippableCount = strippableCount;
            this.villagerCompostableCount = villagerCompostableCount;
        }

        @Override
        public IoSupplier<InputStream> getRootResource(String... elements) {
            return null;
        }

        @Override
        public IoSupplier<InputStream> getResource(PackType type, Identifier location) {
            if (type != PackType.SERVER_DATA || location == null) {
                return null;
            }
            byte[] bytes = files.get(location);
            return bytes == null ? null : () -> new ByteArrayInputStream(bytes);
        }

        @Override
        public void listResources(PackType type, String namespace, String path, ResourceOutput resourceOutput) {
            if (type != PackType.SERVER_DATA || !NEOFORGE_NS.equals(namespace) || path == null || resourceOutput == null) {
                return;
            }
            String prefix = path.isEmpty() ? "" : (path.endsWith("/") ? path : path + "/");
            for (Map.Entry<Identifier, byte[]> entry : files.entrySet()) {
                if (entry.getKey().getPath().startsWith(prefix)) {
                    byte[] bytes = entry.getValue();
                    resourceOutput.accept(entry.getKey(), () -> new ByteArrayInputStream(bytes));
                }
            }
        }

        @Override
        public Set<String> getNamespaces(PackType type) {
            return type == PackType.SERVER_DATA ? Set.of(NEOFORGE_NS) : Set.of();
        }

        @Override
        public <T> T getMetadataSection(MetadataSectionType<T> deserializer) {
            return null;
        }

        @Override
        public PackLocationInfo location() {
            return PACK_LOCATION;
        }

        @Override
        public boolean isHidden() {
            return true;
        }

        @Override
        public void close() {
            // Virtual in-memory pack.
        }
    }
}
