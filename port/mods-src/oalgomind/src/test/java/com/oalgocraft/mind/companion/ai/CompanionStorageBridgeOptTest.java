package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.ai.CompanionStorageNetworkBridge.BatchDepositAllocation;
import com.oalgocraft.mind.companion.ai.CompanionStorageNetworkBridge.BatchWithdrawAllocation;
import com.oalgocraft.mind.companion.ai.CompanionStorageNetworkBridge.ReflectClassMeta;
import com.oalgocraft.mind.companion.ai.CompanionStorageNetworkBridge.SpatialEndpointCache;
import com.oalgocraft.mind.companion.ai.CompanionStorageNetworkBridge.StorageEndpointSnapshot;
import java.lang.management.ManagementFactory;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.BlockPos;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Wave 16 Track 3 regression, parity, zero-allocation, {@link ClassValue} {@code MethodHandle},
 * short-TTL spatial cache invalidation, and single-pass batch transfer unit tests for
 * {@link CompanionStorageNetworkBridge}.
 */
class CompanionStorageBridgeOptTest {

    // =========================================================================
    // 1. Zero-Alloc Query Matching Parity & Allocation Proof
    // =========================================================================

    @Test
    void matchesStorageQueryMaintainsExactSemanticParityAcrossAllEdgeCases() {
        // Mixed-case, padded whitespace, wildcards
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("  MINECRAFT:IRON_INGOT ", " Iron Ingot ", "  * "));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:stone", "Stone", "  ALL  "));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:stone", "Stone", "TUTTO"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:stone", "Stone", "Everything"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:stone", "Stone", "   "));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery("   ", "Stone", "stone"));

        // #tag edge cases: double-hash, mixed case, whitespace, null/blank elements in tag set
        Set<String> messyTags = new java.util.HashSet<>();
        messyTags.add(null);
        messyTags.add("  ");
        messyTags.add(" #C:Ingots/Brass ");
        messyTags.add("c:ingots");
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery(
                "create:brass_ingot", "Brass Ingot", messyTags, "##c:ingots/brass"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery(
                "create:brass_ingot", "Brass Ingot", messyTags, "#INGOTS"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery(
                "create:brass_ingot", "Brass Ingot", messyTags, "#"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery(
                "create:brass_ingot", "Brass Ingot", messyTags, "#   "));

        // Heuristic log/ore exclusions (false-positive guards)
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("biomesoplenty:cherry_log", "Cherry Log", null, "#logs"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:crimson_stem", "Crimson Stem", null, "#minecraft:logs"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery("mod:catalog", "Catalog", null, "#minecraft:logs"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery("mod:oak_log_slab", "Oak Log Slab", null, "#minecraft:logs"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery("mod:waterlogged_chest", "Chest", null, "#logs"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:deepslate_iron_ore", "Ore", null, "#c:ores"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:ancient_debris", "Debris", null, "#ores"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery("xenoflux:flux_core", "Flux Core", null, "#c:ores"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery("sophisticatedstorage:chest", "Chest", null, "#ores"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:cobbled_deepslate", "CD", null, "#c:stones"));

        // Bilingual aliases (uppercase, padded, and fallback substring when alias targets miss)
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:iron_ingot", "Iron Ingot", "  FERRO "));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("mymod:ferro_blade", "Ferro Blade", "ferro"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:cooked_beef", "Steak", "CiBo"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:redstone", "Redstone", "PIETRAROSSA"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:obsidian", "Obsidian", "ossidiana"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("create:brass_ingot", "Brass Ingot", "lingotti"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:white_wool", "White Wool", "LANA"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:oak_planks", "Oak Planks", "LEGNO"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:emerald", "Emerald", "smeraldi"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:glass", "Glass", "vetro"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:sand", "Sand", "sabbia"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:dirt", "Dirt", "terra"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:gravel", "Gravel", "ghiaia"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:bread", "Bread", "pane"));

        // Multi-word space/underscore & multi-space token queries
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:oak_planks", "Oak Planks", "oak   planks"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("mekanism:ingot_steel", "Steel Ingot", "steel ingot"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("mymod:widget", "Custom Brass Gear", "gear brass"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:oak_planks", "Oak Planks", "oak diamond"));

        // Non-ASCII Unicode display name matching
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("mymod:sword", "Spada d'\u00c9lite", "\u00e9lite"));
    }

    @Test
    void matchesStorageQueryAllocatesZeroHeapBytesInSteadyState() {
        int itemCount = 256;
        String[] itemIds = new String[itemCount];
        String[] displayNames = new String[itemCount];
        @SuppressWarnings("unchecked")
        Set<String>[] tagSets = new Set[itemCount];
        String[] namespaces = {"minecraft", "create", "mekanism", "ae2", "refinedstorage", "oritech", "latexcraft", "xenoflux"};
        String[] suffixes = {"iron_ingot", "oak_planks", "cobblestone", "diamond", "coal", "brass_sheet", "steel_ingot", "bread",
                "oak_log", "torch", "arrow", "redstone", "copper_ingot", "gold_ingot", "glass", "processor"};
        for (int i = 0; i < itemCount; i++) {
            String ns = namespaces[i % namespaces.length];
            String suf = suffixes[(i / namespaces.length) % suffixes.length];
            itemIds[i] = ns + ":" + suf + (i >= 128 ? "_mk2" : "");
            displayNames[i] = suf.replace('_', ' ');
            tagSets[i] = suf.endsWith("ingot")
                    ? Set.of("c:ingots", "c:ingots/" + suf.replace("_ingot", ""))
                    : (suf.endsWith("planks") ? Set.of("minecraft:planks") : Set.of("oalgocraft:items"));
        }
        String[] queries = {"ferro", "#c:ingots", "oak planks", "minecraft:diamond", "cibo", "netherite_star_miss"};

        // Warmup for C2 JIT & escape analysis
        long warmupHits = 0L;
        for (int w = 0; w < 200; w++) {
            for (String q : queries) {
                for (int i = 0; i < itemCount; i++) {
                    if (CompanionStorageNetworkBridge.matchesStorageQuery(itemIds[i], displayNames[i], tagSets[i], q)) {
                        warmupHits++;
                    }
                }
            }
        }
        assertTrue(warmupHits > 0L);

        // Verify zero-alloc fast path on already-normalized item IDs
        String alreadyNorm = "minecraft:iron_ingot";
        assertSame(alreadyNorm, CompanionStorageNetworkBridge.normalizeItemId(alreadyNorm));
        String alreadyTag = "#c:ingots";
        assertSame(alreadyTag, CompanionStorageNetworkBridge.normalizeItemId(alreadyTag));

        java.lang.management.ThreadMXBean base = ManagementFactory.getThreadMXBean();
        if (base instanceof com.sun.management.ThreadMXBean sun && sun.isThreadAllocatedMemorySupported()) {
            if (!sun.isThreadAllocatedMemoryEnabled()) {
                sun.setThreadAllocatedMemoryEnabled(true);
            }
            long bestBytesPerOp = Long.MAX_VALUE;
            int ops = 40;
            for (int window = 0; window < 5; window++) {
                long before = sun.getCurrentThreadAllocatedBytes();
                long hits = 0L;
                for (int iter = 0; iter < ops; iter++) {
                    for (String q : queries) {
                        for (int i = 0; i < itemCount; i++) {
                            if (CompanionStorageNetworkBridge.matchesStorageQuery(itemIds[i], displayNames[i], tagSets[i], q)) {
                                hits++;
                            }
                        }
                    }
                }
                long after = sun.getCurrentThreadAllocatedBytes();
                assertTrue(hits > 0L);
                long perOp = Math.max(0L, after - before) / ops;
                if (perOp < bestBytesPerOp) {
                    bestBytesPerOp = perOp;
                }
            }
            // Wave 6 baseline was 348,160 B/op (340 KB); Wave 16 target is ~0 B/op
            assertTrue(bestBytesPerOp <= 64L,
                    "Expected ~0 B/op for 256x6 matchesStorageQuery, got " + bestBytesPerOp + " B/op");
        }
    }

    // =========================================================================
    // 2. ClassValue-Cached MethodHandle Reflection Tests (All 5 Mod Families)
    // =========================================================================

    public interface PublicAe2Entry {
        Object getKey();
        long getLongValue();
    }

    public interface PublicRs2Amount {
        Object resource();
        long amount();
    }

    public interface PublicDrawer {
        Object getStoredItemPrototype();
        int getStoredItemCount();
        int getMaxCapacity();
        void setStoredItemCount(int count);
    }

    public interface PublicDrawerGroup {
        int getDrawerCount();
        Object getDrawer(int slot);
    }

    public interface PublicSophHandler {
        int getSlots();
        int getSlotLimit(int slot);
    }

    private static final class HiddenFastUtilAe2Entry implements PublicAe2Entry {
        private final Object key;
        private final long value;

        HiddenFastUtilAe2Entry(Object key, long value) {
            this.key = key;
            this.value = value;
        }

        @Override
        public Object getKey() {
            return key;
        }

        @Override
        public long getLongValue() {
            return value;
        }
    }

    private static final class HiddenRs2ResourceAmount implements PublicRs2Amount {
        private final Object res;
        private final long amt;

        HiddenRs2ResourceAmount(Object res, long amt) {
            this.res = res;
            this.amt = amt;
        }

        @Override
        public Object resource() {
            return res;
        }

        @Override
        public long amount() {
            return amt;
        }
    }

    public static final class FakeAe2CraftingTerminalPart {
        public Object getGridNode() {
            return "ae2_node";
        }
    }

    public static final class FakeAe2StorageBusPart {
        public Object getGridNode() {
            return "ae2_bus_node";
        }
    }

    private static final class HiddenDrawer implements PublicDrawer {
        private int count;

        HiddenDrawer(int count) {
            this.count = count;
        }

        @Override
        public Object getStoredItemPrototype() {
            return "proto_iron";
        }

        @Override
        public int getStoredItemCount() {
            return count;
        }

        @Override
        public int getMaxCapacity() {
            return 2048;
        }

        @Override
        public void setStoredItemCount(int count) {
            this.count = count;
        }
    }

    private static final class HiddenDrawerGroup implements PublicDrawerGroup {
        private final HiddenDrawer[] drawers;

        HiddenDrawerGroup(HiddenDrawer... drawers) {
            this.drawers = drawers;
        }

        @Override
        public int getDrawerCount() {
            return drawers.length;
        }

        @Override
        public Object getDrawer(int slot) {
            return drawers[slot];
        }
    }

    public static final class FakeSsnTile {
        public Object getMain() {
            return this;
        }

        public BlockPos getBlockPos() {
            return new BlockPos(12, 64, -8);
        }

        public List<String> getStacks() {
            return List.of("iron");
        }
    }

    public static final class FakeSophisticatedBlockEntity {
        private final Object wrapper;

        FakeSophisticatedBlockEntity(Object wrapper) {
            this.wrapper = wrapper;
        }

        public Object getStorageWrapper() {
            return wrapper;
        }
    }

    public static final class FakeSophisticatedWrapper {
        private final Object inv;

        FakeSophisticatedWrapper(Object inv) {
            this.inv = inv;
        }

        public Object getInventoryHandler() {
            return inv;
        }
    }

    private static final class HiddenSophHandler implements PublicSophHandler {
        @Override
        public int getSlots() {
            return 81;
        }

        @Override
        public int getSlotLimit(int slot) {
            return 1024;
        }
    }

    @Test
    void classValueCachesMethodHandlesAcrossPrivateInterfaceImplsAndAllModFamilies() throws Throwable {
        // 1. AE2 private inner class implementing public interface (simulates FastUtil MapEntry)
        HiddenFastUtilAe2Entry ae2Entry = new HiddenFastUtilAe2Entry("key_diamond", 123456L);
        ReflectClassMeta ae2Meta1 = CompanionStorageNetworkBridge.reflectMetaFor(ae2Entry.getClass());
        ReflectClassMeta ae2Meta2 = CompanionStorageNetworkBridge.reflectMetaFor(ae2Entry.getClass());
        assertSame(ae2Meta1, ae2Meta2, "ClassValue must return identical cached ReflectClassMeta instance");
        assertNotNull(ae2Meta1.mhGetKey0);
        assertNotNull(ae2Meta1.mhGetLongValue0);
        assertEquals("key_diamond", ae2Meta1.mhGetKey0.invokeExact((Object) ae2Entry));
        assertEquals(123456L, (long) ae2Meta1.mhGetLongValue0.invokeExact((Object) ae2Entry));

        assertTrue(CompanionStorageNetworkBridge.reflectMetaFor(FakeAe2CraftingTerminalPart.class).isAe2CraftingTerminalPart);
        assertFalse(CompanionStorageNetworkBridge.reflectMetaFor(FakeAe2StorageBusPart.class).isAe2CraftingTerminalPart);
        assertEquals("ae2_node", CompanionStorageNetworkBridge.reflectMetaFor(FakeAe2CraftingTerminalPart.class)
                .mhGetGridNode0.invokeExact((Object) new FakeAe2CraftingTerminalPart()));

        // 2. RS2 private inner class implementing public interface
        HiddenRs2ResourceAmount rs2Amt = new HiddenRs2ResourceAmount("res_gold", 4096L);
        ReflectClassMeta rs2Meta = CompanionStorageNetworkBridge.reflectMetaFor(rs2Amt.getClass());
        assertNotNull(rs2Meta.mhResource0);
        assertNotNull(rs2Meta.mhAmount0);
        assertEquals("res_gold", rs2Meta.mhResource0.invokeExact((Object) rs2Amt));
        assertEquals(4096L, (long) rs2Meta.mhAmount0.invokeExact((Object) rs2Amt));

        // 3. SSN tile handles
        FakeSsnTile ssn = new FakeSsnTile();
        ReflectClassMeta ssnMeta = CompanionStorageNetworkBridge.reflectMetaFor(ssn.getClass());
        assertSame(ssn, ssnMeta.mhGetMain0.invokeExact((Object) ssn));
        assertEquals(new BlockPos(12, 64, -8), ssnMeta.mhGetBlockPos0.invokeExact((Object) ssn));
        assertEquals(List.of("iron"), ssnMeta.mhGetStacks0.invokeExact((Object) ssn));

        // 4. Storage Drawers private inner classes (zero-boxing int/void handles)
        HiddenDrawer drawer = new HiddenDrawer(500);
        HiddenDrawerGroup group = new HiddenDrawerGroup(drawer);
        ReflectClassMeta groupMeta = CompanionStorageNetworkBridge.reflectMetaFor(group.getClass());
        ReflectClassMeta drawerMeta = CompanionStorageNetworkBridge.reflectMetaFor(drawer.getClass());
        assertEquals(1, (int) groupMeta.mhGetDrawerCount0.invokeExact((Object) group));
        assertSame(drawer, groupMeta.mhGetDrawer1.invokeExact((Object) group, 0));
        assertEquals("proto_iron", drawerMeta.mhGetStoredItemPrototype0.invokeExact((Object) drawer));
        assertEquals(500, (int) drawerMeta.mhGetStoredItemCount0.invokeExact((Object) drawer));
        assertEquals(2048, (int) drawerMeta.mhGetMaxCapacity0.invokeExact((Object) drawer));
        drawerMeta.mhSetStoredItemCount1.invokeExact((Object) drawer, 320);
        assertEquals(320, (int) drawerMeta.mhGetStoredItemCount0.invokeExact((Object) drawer));

        // 5. Sophisticated Storage wrapper -> handler chain
        HiddenSophHandler sophHandler = new HiddenSophHandler();
        FakeSophisticatedWrapper wrapper = new FakeSophisticatedWrapper(sophHandler);
        FakeSophisticatedBlockEntity sophBe = new FakeSophisticatedBlockEntity(wrapper);
        ReflectClassMeta beMeta = CompanionStorageNetworkBridge.reflectMetaFor(sophBe.getClass());
        ReflectClassMeta wrapMeta = CompanionStorageNetworkBridge.reflectMetaFor(wrapper.getClass());
        ReflectClassMeta hMeta = CompanionStorageNetworkBridge.reflectMetaFor(sophHandler.getClass());
        assertSame(wrapper, beMeta.mhGetStorageWrapper0.invokeExact((Object) sophBe));
        assertSame(sophHandler, wrapMeta.mhGetInventoryHandler0.invokeExact((Object) wrapper));
        assertEquals(81, (int) hMeta.mhGetSlots0.invokeExact((Object) sophHandler));
        assertEquals(1024, (int) hMeta.mhGetSlotLimit1.invokeExact((Object) sophHandler, 0));
    }

    // =========================================================================
    // 3. Short-TTL Spatial Cache & Clean Block-Change Invalidation Tests
    // =========================================================================

    @Test
    void spatialEndpointCacheHandlesHitsOverscanTtlExpiryAndBlockInvalidation() {
        SpatialEndpointCache<String> cache = new SpatialEndpointCache<>(40L, 0L, 4);
        long[] endpointPositions = new long[]{
                BlockPos.asLong(10, 64, 10),
                BlockPos.asLong(14, 64, 12)
        };

        // Initial miss
        assertNull(cache.lookup("minecraft:overworld", 10, 64, 10, 16, 12, 100L, 1000L));
        assertEquals(1L, cache.misses());

        // Populate overscanned region (radius 18 covers radius 16 + 2-block shift)
        cache.put("minecraft:overworld", 10, 64, 10, 18, 12, 100L, 1000L, List.of("chest_a", "ae2_term"), endpointPositions);
        assertEquals(1, cache.size());

        // Exact hit within TTL
        var exactHit = cache.lookup("minecraft:overworld", 10, 64, 10, 16, 12, 120L, 1500L);
        assertNotNull(exactHit);
        assertEquals(List.of("chest_a", "ae2_term"), exactHit.entries);

        // Shifted sub-query hit (companion moved +2 in X, -2 in Z, same Y, radius 16 <= 18 - 2)
        var shiftedHit = cache.lookup("minecraft:overworld", 12, 64, 8, 16, 12, 139L, 1900L);
        assertNotNull(shiftedHit);
        assertEquals(2L, cache.hits());

        // Outside bounds -> miss (shifted +3 in X exceeds 18 - 16)
        assertNull(cache.lookup("minecraft:overworld", 13, 64, 10, 16, 12, 139L, 1900L));

        // Different dimension -> miss
        assertNull(cache.lookup("minecraft:the_nether", 10, 64, 10, 16, 12, 139L, 1900L));

        // Unrelated block change far away or in another dimension does NOT invalidate
        assertEquals(0, cache.invalidateBlock("minecraft:the_nether", 10, 64, 10));
        assertEquals(0, cache.invalidateBlock("minecraft:overworld", 200, 64, 200));
        assertEquals(1, cache.size());

        // hasEndpointNear detects endpoint and adjacent double-chest neighbor, rejects distant redstone
        assertTrue(cache.hasEndpointNear("minecraft:overworld", 10, 64, 10));
        assertTrue(cache.hasEndpointNear("minecraft:overworld", 11, 64, 10));
        assertFalse(cache.hasEndpointNear("minecraft:overworld", 20, 64, 20));

        // Block change on +1 boundary invalidates cleanly (double-chest pairing safety)
        assertEquals(1, cache.invalidateBlock("minecraft:overworld", 10 + 19, 64, 10));
        assertEquals(0, cache.size());

        // TTL expiry & backward time-jump safety (/time set)
        cache.put("minecraft:overworld", 0, 64, 0, 16, 12, 500L, 5000L, List.of("barrel"), new long[]{BlockPos.asLong(0, 64, 0)});
        assertNotNull(cache.lookup("minecraft:overworld", 0, 64, 0, 16, 12, 539L, 5000L));
        assertNull(cache.lookup("minecraft:overworld", 0, 64, 0, 16, 12, 540L, 5000L));
        assertEquals(0, cache.size(), "Expired region should be evicted on lookup");

        cache.put("minecraft:overworld", 0, 64, 0, 16, 12, 500L, 5000L, List.of("barrel"), new long[]{BlockPos.asLong(0, 64, 0)});
        assertNull(cache.lookup("minecraft:overworld", 0, 64, 0, 16, 12, 100L, 5000L),
                "Backward game-time jump must safely expire cached region");

        // Chunk unload & dimension unload isolation
        cache.put("minecraft:overworld", 8, 64, 8, 12, 10, 10L, 100L, List.of("c1"), new long[0]);
        cache.put("minecraft:overworld", 500, 64, 500, 12, 10, 10L, 100L, List.of("c2"), new long[0]);
        cache.put("minecraft:the_nether", 8, 64, 8, 12, 10, 10L, 100L, List.of("n1"), new long[0]);
        assertEquals(1, cache.invalidateChunk("minecraft:overworld", 0, 0));
        assertEquals(2, cache.size());
        assertEquals(1, cache.invalidateDimension("minecraft:the_nether"));
        assertEquals(1, cache.size());

        // Bounded capacity never exceeds maxEntries (4)
        for (int i = 0; i < 10; i++) {
            cache.put("minecraft:overworld", i * 1000, 64, 0, 8, 8, 10L, 100L, List.of("r" + i), new long[0]);
        }
        assertEquals(4, cache.size());

        // Static bridge invalidation APIs are null-safe
        CompanionStorageNetworkBridge.invalidateSpatialCache(null, BlockPos.ZERO);
        CompanionStorageNetworkBridge.invalidateSpatialCache("", 0, 64, 0);
        CompanionStorageNetworkBridge.invalidateSpatialCacheForChunk(null, 0, 0);
        CompanionStorageNetworkBridge.invalidateSpatialCacheForDimension(null);
        CompanionStorageNetworkBridge.clearSpatialCache();
        assertEquals(0, CompanionStorageNetworkBridge.spatialCacheSize());
    }

    // =========================================================================
    // 4. Single-Pass Batch Multi-Item Withdrawal & Deposit Tests
    // =========================================================================

    @Test
    void planBatchWithdrawFromSnapshotsHandlesMultiIngredientsAndOverlappingQueriesInOnePass() {
        List<StorageEndpointSnapshot> endpoints = List.of(
                new StorageEndpointSnapshot(20, 64, 0, CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER,
                        10.0, false, true, Map.of("minecraft:iron_ingot", 15, "minecraft:redstone", 32)),
                new StorageEndpointSnapshot(4, 64, 0, CompanionStorageNetworkBridge.BACKEND_AE2,
                        12.0, true, true, Map.of("minecraft:oak_planks", 64, "minecraft:diamond", 4)),
                new StorageEndpointSnapshot(6, 64, 0, CompanionStorageNetworkBridge.BACKEND_DOUBLE_CHEST,
                        3.0, false, true, Map.of("minecraft:iron_ingot", 8, "minecraft:oak_planks", 16))
        );

        // Multi-ingredient crafting batch: AE2 terminal beats double chest beats vanilla chest
        Map<String, Integer> recipeNeeds = new LinkedHashMap<>();
        recipeNeeds.put("minecraft:oak_planks", 32);
        recipeNeeds.put("minecraft:diamond", 2);
        recipeNeeds.put("ferro", 12);
        recipeNeeds.put("minecraft:redstone", 8);

        List<BatchWithdrawAllocation> plan = CompanionStorageNetworkBridge.planBatchWithdrawFromSnapshots(
                endpoints, recipeNeeds, null);

        // AE2 provides all 32 oak_planks & 2 diamonds; double chest provides 8 iron; vanilla provides 4 iron + 8 redstone
        Map<String, Integer> totalsByQuery = new LinkedHashMap<>();
        for (BatchWithdrawAllocation a : plan) {
            totalsByQuery.merge(a.query(), a.take(), Integer::sum);
        }
        assertEquals(32, totalsByQuery.get("minecraft:oak_planks"));
        assertEquals(2, totalsByQuery.get("minecraft:diamond"));
        assertEquals(12, totalsByQuery.get("ferro"));
        assertEquals(8, totalsByQuery.get("minecraft:redstone"));
        // Verify AE2 was allocated first
        assertEquals(CompanionStorageNetworkBridge.BACKEND_AE2, plan.get(0).backend());

        // Overlapping queries ("ferro" + "minecraft:iron_ingot") must NEVER double-allocate physical stock!
        List<StorageEndpointSnapshot> singleChest = List.of(
                new StorageEndpointSnapshot(1, 64, 1, CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER,
                        2.0, false, true, Map.of("minecraft:iron_ingot", 15))
        );
        Map<String, Integer> overlapping = new LinkedHashMap<>();
        overlapping.put("ferro", 10);
        overlapping.put("minecraft:iron_ingot", 10);
        List<BatchWithdrawAllocation> overlapPlan = CompanionStorageNetworkBridge.planBatchWithdrawFromSnapshots(
                singleChest, overlapping, null);
        assertEquals(2, overlapPlan.size());
        assertEquals("ferro", overlapPlan.get(0).query());
        assertEquals(10, overlapPlan.get(0).take());
        assertEquals("minecraft:iron_ingot", overlapPlan.get(1).query());
        assertEquals(5, overlapPlan.get(1).take(), "Second overlapping query must only take remaining 5 items");
    }

    @Test
    void planBatchDepositToSnapshotsRoutesItemsByPriorityAndRespectsCapacity() {
        BlockPos preferredChest = new BlockPos(30, 64, 30);
        List<StorageEndpointSnapshot> endpoints = List.of(
                new StorageEndpointSnapshot(30, 64, 30, CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER,
                        20.0, false, true, Map.of()),
                new StorageEndpointSnapshot(10, 64, 0, CompanionStorageNetworkBridge.BACKEND_AE2,
                        15.0, true, true, Map.of()),
                new StorageEndpointSnapshot(2, 64, 0, CompanionStorageNetworkBridge.BACKEND_DOUBLE_CHEST,
                        2.0, false, true, Map.of("minecraft:cobblestone", 64)),
                new StorageEndpointSnapshot(4, 64, 0, CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER,
                        4.0, false, true, Map.of("minecraft:iron_ingot", 16))
        );
        Map<Long, Integer> caps = Map.of(
                BlockPos.asLong(30, 64, 30), 20,
                BlockPos.asLong(10, 64, 0), 100,
                BlockPos.asLong(2, 64, 0), 64,
                BlockPos.asLong(4, 64, 0), 64
        );
        Map<String, Integer> depositItems = new LinkedHashMap<>();
        depositItems.put("iron_ingot", 30);
        depositItems.put("minecraft:cobblestone", 50);

        // With preferredPosOpt: first 20 iron go to preferredChest (fills cap 20), remaining 10 + 50 cobble go to AE2
        List<BatchDepositAllocation> withPref = CompanionStorageNetworkBridge.planBatchDepositToSnapshots(
                endpoints, depositItems, caps, preferredChest);
        assertEquals(3, withPref.size());
        assertEquals("minecraft:iron_ingot", withPref.get(0).itemId());
        assertEquals(30, withPref.get(0).x());
        assertEquals(20, withPref.get(0).put());
        assertEquals(CompanionStorageNetworkBridge.BACKEND_AE2, withPref.get(1).backend());
        assertEquals(10, withPref.get(1).put());
        assertEquals(CompanionStorageNetworkBridge.BACKEND_AE2, withPref.get(2).backend());
        assertEquals(50, withPref.get(2).put());

        // Without terminals or preferredPos: items route to the chest ALREADY holding that item!
        List<StorageEndpointSnapshot> chestsOnly = List.of(
                new StorageEndpointSnapshot(2, 64, 0, CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER,
                        2.0, false, true, Map.of("minecraft:cobblestone", 64)),
                new StorageEndpointSnapshot(8, 64, 0, CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER,
                        8.0, false, true, Map.of("minecraft:iron_ingot", 16))
        );
        List<BatchDepositAllocation> sortedChests = CompanionStorageNetworkBridge.planBatchDepositToSnapshots(
                chestsOnly, depositItems, null, null);
        assertEquals(2, sortedChests.size());
        assertEquals(8, sortedChests.get(0).x(), "Iron should route to farther chest that already holds iron");
        assertEquals(2, sortedChests.get(1).x(), "Cobble should route to chest that already holds cobble");
    }

    @Test
    void batchServerApiMethodsHandleNullInputsSafely() {
        JsonObject wErr = CompanionStorageNetworkBridge.withdrawBatchFromNearbyStorage(
                null, Map.of("iron_ingot", 16), 16, null);
        assertFalse(wErr.get("ok").getAsBoolean());

        JsonObject dErr = CompanionStorageNetworkBridge.depositBatchToNearbyStorage(
                null, List.of("cobblestone", "dirt"), 16, null);
        assertFalse(dErr.get("ok").getAsBoolean());
    }
}
