package com.oalgocraft.core.resources;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.serialization.DataResult;
import com.mojang.serialization.JsonOps;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.RegistryOps;
import net.minecraft.server.packs.PackLocationInfo;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.metadata.MetadataSectionType;
import net.minecraft.server.packs.resources.IoSupplier;
import net.minecraft.server.packs.resources.MultiPackResourceManager;
import net.minecraft.world.item.component.Compostable;
import net.minecraft.world.item.component.CookingFuel;
import net.minecraft.world.level.storage.loot.providers.number.ints.ContextIntProviders;
import net.minecraft.world.level.storage.loot.providers.number.ints.ResolvableInt;
import net.neoforged.neoforge.registries.datamaps.builtin.Transformable;
import org.junit.jupiter.api.Test;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.function.Predicate;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class LegacyDataMapBridgeTest {
    private static final Predicate<String> LOADED = Set.of("farmersdelight", "blueprint")::contains;

    @Test
    void parsesValidTagRemovalConditionalAndMalformedJson() {
        LegacyDataMapBridge.ParsedEntries entries = new LegacyDataMapBridge.ParsedEntries();

        // Compostables with BOM, direct, villager flag, tag, invalid ID, zero chance, conditions, bare number.
        entries.parseCompostables("\uFEFF" + """
                {
                  "replace": false,
                  "values": {
                    "farmersdelight:onion": {"chance": 0.65, "can_villager_compost": true},
                    "farmersdelight:rice": 0.3,
                    "#farmersdelight:crops": {"chance": 0.85},
                    "farmersdelight:zero": {"chance": 0.0},
                    "BAD::ID": {"chance": 0.5},
                    "absent:item": {
                      "neoforge:conditions": [{"type": "neoforge:mod_loaded", "modid": "absent"}],
                      "value": {"chance": 0.5}
                    },
                    "farmersdelight:cond_ok": {
                      "neoforge:conditions": [{"type": "neoforge:mod_loaded", "modid": "farmersdelight"}],
                      "value": {"chance": 1.0, "can_villager_compost": true}
                    }
                  },
                  "remove": ["farmersdelight:removed_item", "#farmersdelight:removed_tag"]
                }
                """, LOADED);

        assertEquals(1, entries.compostableFiles);
        assertEquals(0.65f, entries.directCompostables.get(Identifier.fromNamespaceAndPath("farmersdelight", "onion")));
        assertEquals(0.3f, entries.directCompostables.get(Identifier.fromNamespaceAndPath("farmersdelight", "rice")));
        assertEquals(1.0f, entries.directCompostables.get(Identifier.fromNamespaceAndPath("farmersdelight", "cond_ok")));
        assertFalse(entries.directCompostables.containsKey(Identifier.fromNamespaceAndPath("farmersdelight", "zero")));
        assertFalse(entries.directCompostables.containsKey(Identifier.fromNamespaceAndPath("absent", "item")));
        assertEquals(0.85f, entries.tagCompostables.get(Identifier.fromNamespaceAndPath("farmersdelight", "crops")));
        assertEquals(Set.of(
                Identifier.fromNamespaceAndPath("farmersdelight", "onion"),
                Identifier.fromNamespaceAndPath("farmersdelight", "cond_ok")
        ), entries.villagerCompostables);
        assertEquals(Set.of(Identifier.fromNamespaceAndPath("farmersdelight", "removed_item")),
                entries.removedCompostableItems);
        assertEquals(Set.of(Identifier.fromNamespaceAndPath("farmersdelight", "removed_tag")),
                entries.removedCompostableTags);

        // Furnace fuels with tags, Integer.MAX_VALUE, negative ignored, and #minecraft:non_flammable_wood remove.
        entries.parseFurnaceFuels("""
                {
                  "values": {
                    "create:blaze_cake": {"burn_time": 6400},
                    "create:eternal": {"burn_time": 2147483647},
                    "create:bad": {"burn_time": -10},
                    "#blueprint:wooden_chests": {"burn_time": 300}
                  },
                  "remove": ["#minecraft:non_flammable_wood"]
                }
                """, LOADED);

        assertEquals(1, entries.fuelFiles);
        assertEquals(6400, entries.directFuels.get(Identifier.fromNamespaceAndPath("create", "blaze_cake")));
        assertEquals(Integer.MAX_VALUE, entries.directFuels.get(Identifier.fromNamespaceAndPath("create", "eternal")));
        assertFalse(entries.directFuels.containsKey(Identifier.fromNamespaceAndPath("create", "bad")));
        assertEquals(300, entries.tagFuels.get(Identifier.fromNamespaceAndPath("blueprint", "wooden_chests")));
        assertEquals(Set.of(Identifier.fromNamespaceAndPath("minecraft", "non_flammable_wood")),
                entries.removedFuelTags);

        // Strippables + malformed + empty + failing top-level condition.
        entries.parseStrippables("""
                {
                  "values": {
                    "minecraft:oak_log": {"stripped_block": "minecraft:stripped_oak_log"},
                    "minecraft:stone": "minecraft:cobblestone",
                    "missingmod:fake_log": {"stripped_block": "missingmod:stripped_fake_log"},
                    "minecraft:bad_target": {"stripped_block": "NOT VALID"}
                  }
                }
                """, LOADED);
        entries.parseCompostables("{not json", LOADED);
        entries.parseFurnaceFuels("", LOADED);
        entries.parseStrippables("{\"neoforge:conditions\":[{\"type\":\"neoforge:mod_loaded\",\"modid\":\"nope\"}],\"replace\":true,\"values\":{}}", LOADED);

        assertEquals(1, entries.strippableFiles);
        assertEquals(Identifier.fromNamespaceAndPath("minecraft", "stripped_oak_log"),
                entries.strippables.get(Identifier.fromNamespaceAndPath("minecraft", "oak_log")));
        assertEquals(Identifier.fromNamespaceAndPath("minecraft", "cobblestone"),
                entries.strippables.get(Identifier.fromNamespaceAndPath("minecraft", "stone")));
        assertFalse(entries.strippables.containsKey(Identifier.fromNamespaceAndPath("minecraft", "bad_target")));
    }

    @Test
    void removeFollowedByValueOrReplaceRestoresOverrideOrder() {
        LegacyDataMapBridge.ParsedEntries entries = new LegacyDataMapBridge.ParsedEntries();
        Identifier bone = Identifier.fromNamespaceAndPath("farmersdelight", "onion");
        Identifier cropTag = Identifier.fromNamespaceAndPath("farmersdelight", "crops");
        Identifier fuel = Identifier.fromNamespaceAndPath("create", "blaze_cake");
        Identifier fuelTag = Identifier.fromNamespaceAndPath("blueprint", "wooden_chests");

        // File 1 adds, File 2 removes, File 3 re-adds -> File 3 must win (not be blocked by sticky remove set).
        entries.parseCompostables("{\"values\":{\"farmersdelight:onion\":0.5,\"#farmersdelight:crops\":0.4}}", LOADED);
        entries.parseCompostables("{\"remove\":[\"farmersdelight:onion\",\"#farmersdelight:crops\"]}", LOADED);
        assertFalse(entries.directCompostables.containsKey(bone));
        assertFalse(entries.tagCompostables.containsKey(cropTag));
        assertTrue(entries.removedCompostableItems.contains(bone));
        assertTrue(entries.removedCompostableTags.contains(cropTag));

        entries.parseCompostables("{\"values\":{\"farmersdelight:onion\":0.85,\"#farmersdelight:crops\":0.65}}", LOADED);
        assertEquals(0.85f, entries.directCompostables.get(bone));
        assertEquals(0.65f, entries.tagCompostables.get(cropTag));
        assertFalse(entries.removedCompostableItems.contains(bone));
        assertFalse(entries.removedCompostableTags.contains(cropTag));

        // Same contract for furnace fuels plus replace=true clearing removals.
        entries.parseFurnaceFuels("{\"values\":{\"create:blaze_cake\":6400,\"#blueprint:wooden_chests\":300}}", LOADED);
        entries.parseFurnaceFuels("{\"remove\":[\"create:blaze_cake\",\"#blueprint:wooden_chests\"]}", LOADED);
        assertFalse(entries.directFuels.containsKey(fuel));
        assertFalse(entries.tagFuels.containsKey(fuelTag));
        entries.parseFurnaceFuels("{\"replace\":true,\"values\":{\"create:blaze_cake\":3200}}", LOADED);
        assertEquals(3200, entries.directFuels.get(fuel));
        assertTrue(entries.removedFuelItems.isEmpty());
        assertTrue(entries.removedFuelTags.isEmpty());
    }

    @Test
    void mapsCompostableTiersAndCookingFuelTimes() {
        assertEquals(new Compostable(ContextIntProviders.COMPOSTABLE_LOW), LegacyDataMapBridge.toCompostable(0.30f));
        assertEquals(new Compostable(ContextIntProviders.COMPOSTABLE_LOW_MEDIUM), LegacyDataMapBridge.toCompostable(0.50f));
        assertEquals(new Compostable(ContextIntProviders.COMPOSTABLE_MEDIUM), LegacyDataMapBridge.toCompostable(0.65f));
        assertEquals(new Compostable(ContextIntProviders.COMPOSTABLE_MEDIUM_HIGH), LegacyDataMapBridge.toCompostable(0.85f));
        assertEquals(new Compostable(ContextIntProviders.COMPOSTABLE_ALWAYS_ADD_ONE), LegacyDataMapBridge.toCompostable(1.00f));

        CookingFuel standard = LegacyDataMapBridge.toCookingFuel(300);
        assertEquals(ResolvableInt.fromKey(ContextIntProviders.COOKING_TIME_WOOD_BLOCKS), standard.burnTime());

        CookingFuel custom = LegacyDataMapBridge.toCookingFuel(6400);
        assertEquals(new ResolvableInt.Constant(6400), custom.burnTime());

        CookingFuel max = LegacyDataMapBridge.toCookingFuel(Integer.MAX_VALUE);
        assertEquals(new ResolvableInt.Constant(Integer.MAX_VALUE), max.burnTime());
    }

    @Test
    void encodesTransformablesThatRoundTripWithNeoForgeCodecAndSkipsMissingBlocks() {
        HolderLookup.Provider lookup = RegistryAccess.fromRegistryOfRegistries(BuiltInRegistries.REGISTRY);
        LegacyDataMapBridge.EncodedData encoded = LegacyDataMapBridge.encodeTransformablesJson(Map.of(
                Identifier.fromNamespaceAndPath("minecraft", "oak_log"),
                Identifier.fromNamespaceAndPath("minecraft", "stripped_oak_log"),
                Identifier.fromNamespaceAndPath("minecraft", "stone"),
                Identifier.fromNamespaceAndPath("minecraft", "cobblestone"),
                Identifier.fromNamespaceAndPath("missingmod", "fake_log"),
                Identifier.fromNamespaceAndPath("missingmod", "stripped_fake_log")
        ), lookup);
        assertNotNull(encoded);
        assertEquals(2, encoded.count());

        JsonObject root = JsonParser.parseString(new String(encoded.bytes(), StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject values = root.getAsJsonObject("values");
        assertTrue(values.has("minecraft:oak_log"));
        assertTrue(values.has("minecraft:stone"));
        assertFalse(values.has("missingmod:fake_log"));

        RegistryOps<JsonElement> ops = RegistryOps.create(JsonOps.INSTANCE, lookup);
        for (String key : List.of("minecraft:oak_log", "minecraft:stone")) {
            DataResult<Transformable> parsed = Transformable.CODEC.parse(ops, values.get(key));
            assertTrue(parsed.isSuccess(), () -> "Failed parsing " + key + ": " + parsed.error());
        }
    }

    @Test
    void hidesOnlyTheThreeLegacyPathsAndPreservesOtherNeoForgeDataMaps() throws IOException {
        Identifier flammable = Identifier.fromNamespaceAndPath("neoforge", "data_maps/block/flammable.json");
        Identifier other = Identifier.fromNamespaceAndPath("neoforge", "data_maps/item/custom.json");
        Identifier untouchedRecipe = Identifier.fromNamespaceAndPath("create", "recipe/foo.json");

        StubPack legacyMod = new StubPack("mod/legacy", Map.of(
                LegacyDataMapBridge.ID_COMPOSTABLES,
                "{\"values\":{\"minecraft:wheat_seeds\":{\"chance\":0.3,\"can_villager_compost\":true},\"missing:seed\":{\"chance\":0.3,\"can_villager_compost\":true}}}",
                LegacyDataMapBridge.ID_FURNACE_FUELS,
                "{\"values\":{\"minecraft:stick\":{\"burn_time\":100}}}",
                LegacyDataMapBridge.ID_STRIPPABLES,
                "{\"values\":{\"minecraft:oak_log\":{\"stripped_block\":\"minecraft:stripped_oak_log\"}}}",
                flammable,
                "{\"values\":{}}",
                other,
                "{\"values\":{}}"
        ));
        StubPack cleanMod = new StubPack("mod/clean", Map.of(flammable, "{\"values\":{}}", untouchedRecipe, "{}"));

        List<PackResources> prepared = LegacyDataMapBridge.prepareServerDataPacks(List.of(legacyMod, cleanMod), LOADED);
        assertEquals(3, prepared.size());
        LegacyDataMapBridge.LegacyDataMapBridgePack bridgePack =
                assertInstanceOf(LegacyDataMapBridge.LegacyDataMapBridgePack.class, prepared.get(0));
        PackResources wrappedLegacy = prepared.get(1);
        assertSame(cleanMod, prepared.get(2));

        assertEquals(Optional.empty(), bridgePack.knownPackInfo());
        assertTrue(bridgePack.isHidden());
        assertNull(bridgePack.getMetadataSection(null));
        assertEquals(1, bridgePack.strippableCount);
        assertEquals(1, bridgePack.villagerCompostableCount);

        // Hidden via getResource and listResources.
        assertNull(wrappedLegacy.getResource(PackType.SERVER_DATA, LegacyDataMapBridge.ID_COMPOSTABLES));
        assertNull(wrappedLegacy.getResource(PackType.SERVER_DATA, LegacyDataMapBridge.ID_FURNACE_FUELS));
        assertNull(wrappedLegacy.getResource(PackType.SERVER_DATA, LegacyDataMapBridge.ID_STRIPPABLES));
        assertNotNull(wrappedLegacy.getResource(PackType.SERVER_DATA, flammable));
        assertNotNull(wrappedLegacy.getResource(PackType.SERVER_DATA, other));

        Set<Identifier> listed = new HashSet<>();
        wrappedLegacy.listResources(PackType.SERVER_DATA, "neoforge", "data_maps", (id, s) -> listed.add(id));
        assertEquals(Set.of(flammable, other), listed);

        // MultiPackResourceManager exposes bridged transformables + villager_compostables and hides legacy files.
        try (MultiPackResourceManager manager = new MultiPackResourceManager(PackType.SERVER_DATA, prepared)) {
            assertTrue(manager.getResource(LegacyDataMapBridge.ID_COMPOSTABLES).isEmpty());
            assertTrue(manager.getResource(LegacyDataMapBridge.ID_FURNACE_FUELS).isEmpty());
            assertTrue(manager.getResource(LegacyDataMapBridge.ID_STRIPPABLES).isEmpty());
            assertTrue(manager.getResource(LegacyDataMapBridge.ID_TRANSFORMABLES).isPresent());
            assertTrue(manager.getResource(LegacyDataMapBridge.ID_VILLAGER_COMPOSTABLES).isPresent());
            assertTrue(manager.getResource(flammable).isPresent());
        }

        // Clean packs list is returned untouched.
        List<PackResources> cleanOnly = List.of(cleanMod);
        assertSame(cleanOnly, LegacyDataMapBridge.prepareServerDataPacks(cleanOnly, LOADED));
    }

    @Test
    void conditionalRemovalsRespectNeoforgeConditions() {
        LegacyDataMapBridge.ParsedEntries entries = new LegacyDataMapBridge.ParsedEntries();
        Identifier keepItem = Identifier.fromNamespaceAndPath("farmersdelight", "onion");
        Identifier dropItem = Identifier.fromNamespaceAndPath("farmersdelight", "rice");
        Identifier keepTag = Identifier.fromNamespaceAndPath("farmersdelight", "crops");
        Identifier dropTag = Identifier.fromNamespaceAndPath("blueprint", "wooden_chests");

        entries.parseCompostables("""
                {
                  "values": {
                    "farmersdelight:onion": 0.65,
                    "farmersdelight:rice": 0.5,
                    "#farmersdelight:crops": 0.85
                  }
                }
                """, LOADED);
        entries.parseCompostables("""
                {
                  "remove": [
                    {
                      "neoforge:conditions": [{"type": "neoforge:mod_loaded", "modid": "absent_mod"}],
                      "value": "farmersdelight:onion"
                    },
                    {
                      "neoforge:conditions": [{"type": "neoforge:mod_loaded", "modid": "absent_mod"}],
                      "value": "#farmersdelight:crops"
                    },
                    {
                      "neoforge:conditions": [{"type": "neoforge:mod_loaded", "modid": "farmersdelight"}],
                      "value": "farmersdelight:rice"
                    }
                  ]
                }
                """, LOADED);

        assertEquals(0.65f, entries.directCompostables.get(keepItem), "False-condition removal must not strip onion");
        assertEquals(0.85f, entries.tagCompostables.get(keepTag), "False-condition removal must not strip #crops");
        assertFalse(entries.removedCompostableItems.contains(keepItem));
        assertFalse(entries.removedCompostableTags.contains(keepTag));
        assertFalse(entries.directCompostables.containsKey(dropItem), "True-condition removal must strip rice");
        assertTrue(entries.removedCompostableItems.contains(dropItem));

        entries.parseFurnaceFuels("""
                {
                  "values": {
                    "#blueprint:wooden_chests": 300
                  }
                }
                """, LOADED);
        entries.parseFurnaceFuels("""
                {
                  "remove": [
                    {
                      "neoforge:conditions": [{"type": "neoforge:mod_loaded", "modid": "blueprint"}],
                      "value": "#blueprint:wooden_chests"
                    }
                  ]
                }
                """, LOADED);
        assertFalse(entries.tagFuels.containsKey(dropTag));
        assertTrue(entries.removedFuelTags.contains(dropTag));
    }

    private record StubPack(String id, Map<Identifier, String> resources) implements PackResources {
        @Override
        public IoSupplier<InputStream> getRootResource(String... elements) {
            return null;
        }

        @Override
        public IoSupplier<InputStream> getResource(PackType type, Identifier location) {
            if (type != PackType.SERVER_DATA) {
                return null;
            }
            String body = resources.get(location);
            return body == null ? null : () -> new ByteArrayInputStream(body.getBytes(StandardCharsets.UTF_8));
        }

        @Override
        public void listResources(PackType type, String namespace, String path, ResourceOutput output) {
            if (type != PackType.SERVER_DATA) {
                return;
            }
            String prefix = path.isEmpty() ? "" : (path.endsWith("/") ? path : path + "/");
            resources.forEach((resId, body) -> {
                if (resId.getNamespace().equals(namespace) && resId.getPath().startsWith(prefix)) {
                    output.accept(resId, () -> new ByteArrayInputStream(body.getBytes(StandardCharsets.UTF_8)));
                }
            });
        }

        @Override
        public Set<String> getNamespaces(PackType type) {
            if (type != PackType.SERVER_DATA) {
                return Set.of();
            }
            Set<String> namespaces = new HashSet<>();
            resources.keySet().forEach(resId -> namespaces.add(resId.getNamespace()));
            return namespaces;
        }

        @Override
        public <T> T getMetadataSection(MetadataSectionType<T> deserializer) {
            return null;
        }

        @Override
        public PackLocationInfo location() {
            return null;
        }

        @Override
        public String packId() {
            return id;
        }

        @Override
        public void close() {
        }
    }
}
